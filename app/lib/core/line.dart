// A line of the phone's own to a Rafiq on the user's server: no computer, no AFH account, no AFH server in between.
//
// Rafiq on a server listens on 127.0.0.1:8850 there and nowhere else. The phone reaches it the way AFH on a computer
// does (afh/engine/line.py): an SSH connection with the phone's own key, a port on this phone (127.0.0.1) that
// goes down that connection to the server's 8850, and a key of that AFH's own API made for this phone. The phone
// also puts Rafiq there in the first place (ServerSetup): the user gives user@address and the password once, the
// phone adds its key, and runs the same install script AFH on a computer runs (assets/rafiq/, kept the same as
// afh/engine/data/ by a test).
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:dartssh2/dartssh2.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart' show rootBundle;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import 'package:pinenacl/ed25519.dart' as ed;

import 'l10n.dart';
import 'relay.dart';
import 'store.dart';

const linePrefix = 'line:';
const _remotePort = 8850;
const _secure = FlutterSecureStorage();
const _repo = 'https://github.com/Lucifer-xD/agent-flow-harness';

/// The phone's own SSH key: made once, kept in the phone's keychain, never sent anywhere (only its public half).
class PhoneKey {
  static OpenSSHEd25519KeyPair? _pair;

  static Future<OpenSSHEd25519KeyPair> get() async {
    if (_pair != null) return _pair!;
    var raw = await _secure.read(key: 'ssh.ed25519');
    if (raw == null) {
      final sk = ed.SigningKey.generate();
      raw = base64.encode(sk.asTypedList); // 64 bytes: the seed and the public key
      await _secure.write(key: 'ssh.ed25519', value: raw);
    }
    final priv = Uint8List.fromList(base64.decode(raw));
    return _pair = OpenSSHEd25519KeyPair(Uint8List.fromList(priv.sublist(32)), priv, 'afh-phone');
  }

  /// The line that goes into the server's ~/.ssh/authorized_keys.
  static Future<String> publicLine() async {
    final k = await get();
    return 'ssh-ed25519 ${base64.encode(k.toPublicKey().encode())} afh-phone';
  }
}

/// user@host (and the port) a line goes to, its key to that AFH, its name.
class LineRow {
  LineRow({required this.host, required this.port, required this.key, required this.name, this.hostKey = '', this.version = ''});
  final String host, key, name;
  final int port;
  String hostKey, version;

  String get id => linePrefix + host + (port == 22 ? '' : ':$port');
  String get user => host.contains('@') ? host.split('@').first : 'root';
  String get address => host.contains('@') ? host.split('@').last : host;

  Computer computer({bool online = true}) => Computer(id, name, online, null, version.isEmpty ? null : version);

  J toJson() => {'host': host, 'port': port, 'key': key, 'name': name, 'hostKey': hostKey, 'version': version};
  static LineRow? fromJson(Object? v) {
    final j = asMap(v);
    if ('${j['host'] ?? ''}'.isEmpty || '${j['key'] ?? ''}'.isEmpty) return null;
    return LineRow(host: '${j['host']}', port: (j['port'] as num?)?.toInt() ?? 22, key: '${j['key']}', name: '${j['name'] ?? j['host']}',
        hostKey: '${j['hostKey'] ?? ''}', version: '${j['version'] ?? ''}');
  }
}

/// The phone's lines, and whether each is there now.
class Lines extends ChangeNotifier {
  Lines._();
  static final Lines i = Lines._();

  List<LineRow> rows = [];
  final Map<String, bool> online = {};
  final Map<String, String> errors = {};
  final Map<String, String> updating = {}; // line id → the AFH version Rafiq there is being brought up to now
  final Map<String, String> updated = {}; // line id → the AFH version Rafiq there was brought up to this run
  final Map<String, _Tunnel> _tunnels = {};
  bool _loaded = false;

  Future<void> load() async {
    if (_loaded) return;
    _loaded = true;
    try {
      rows = [for (final r in (jsonDecode(await _secure.read(key: 'lines') ?? '[]') as List)) ?LineRow.fromJson(r)];
    } catch (_) {
      rows = [];
    }
    for (final r in rows) {
      unawaited(_tunnel(r).ready);
    }
    notifyListeners();
  }

  void _changed() => notifyListeners();

  Future<void> _save() => _secure.write(key: 'lines', value: jsonEncode([for (final r in rows) r.toJson()]));

  LineRow? find(String id) => rows.where((r) => r.id == id).firstOrNull;

  Future<LineRow> add(LineRow row) async {
    rows = [for (final r in rows) if (r.id != row.id) r, row];
    _tunnels.remove(row.id)?.close();
    online[row.id] = true;
    await _save();
    notifyListeners();
    return row;
  }

  /// Forgets a line on this phone. Rafiq stays on the server; the key it gave this phone stops being used.
  Future<void> remove(String id) async {
    rows = [for (final r in rows) if (r.id != id) r];
    _tunnels.remove(id)?.close();
    online.remove(id);
    await _save();
    notifyListeners();
  }

  _Tunnel _tunnel(LineRow r) => _tunnels.putIfAbsent(r.id, () => _Tunnel(r));

  /// The port on this phone that goes to that server's Rafiq (0 while it is being opened).
  int portOf(LineRow r) => _tunnel(r).port;
  Future<int> open(LineRow r) => _tunnel(r).ready;
  void drop(LineRow r) => _tunnels.remove(r.id)?.close();

  /// Is that Rafiq there: asks it, quickly.
  Future<bool> check(LineRow r) async {
    try {
      final p = asMap(await LinePc(r).call('GET', '/api/agent/pulse', timeout: const Duration(seconds: 20)));
      online[r.id] = true;
      errors.remove(r.id);
      if ('${p['version'] ?? ''}'.isNotEmpty && p['version'] != r.version) r.version = '${p['version']}';
      unawaited(keepRafiqNew(r));
      return true;
    } catch (e) {
      online[r.id] = false;
      errors[r.id] = '$e';
      return false;
    } finally {
      notifyListeners();
    }
  }
}

/// The AFH version main has now (read once a run; '' when GitHub can't be reached).
Future<String>? _newest;
Future<String> newestAfh() => _newest ??= () async {
      try {
        final r = await http.get(Uri.parse('https://raw.githubusercontent.com/Lucifer-xD/agent-flow-harness/main/afh/__init__.py')).timeout(const Duration(seconds: 15));
        final m = RegExp(r'__version__ = "(\d+\.\d+\.\d+)"').firstMatch(r.body);
        if (r.statusCode == 200 && m != null) return m.group(1)!;
      } catch (_) {}
      _newest = null; // try again on the next look
      return '';
    }();

bool olderAfh(String a, String b) {
  final x = a.split('.').map((s) => int.tryParse(s) ?? 0).toList(), y = b.split('.').map((s) => int.tryParse(s) ?? 0).toList();
  for (var i = 0; i < 3 && i < x.length && i < y.length; i++) {
    if (x[i] != y[i]) return x[i] < y[i];
  }
  return false;
}

/// A Rafiq on a server is kept on the newest AFH by the phones that reach it, down their own SSH line: nobody
/// updates it by hand, and one that was installed from an older AFH catches up (a new user never sees two AFHs
/// that don't know each other). Once a run per line; it keeps everything Rafiq has.
final _updating = <String>{};

Future<void> keepRafiqNew(LineRow r) async {
  if (r.version.isEmpty || _updating.contains(r.id)) return;
  final newest = await newestAfh();
  if (newest.isEmpty || !olderAfh(r.version, newest)) return;
  _updating.add(r.id);
  Lines.i.updating[r.id] = newest;
  Lines.i._changed();
  try {
    final script = (await rootBundle.loadString('assets/rafiq/rafiq-update.sh')).replaceAll('__TARBALL__', 'https://github.com/Lucifer-xD/agent-flow-harness/archive/refs/heads/main.tar.gz');
    final c = await Lines.i._tunnel(r)._ssh();
    final (code, out) = await sshRun(c, 'bash -s', input: script, timeout: const Duration(minutes: 10));
    final v = RegExp(r'"version": "([^"]*)"').firstMatch(out)?.group(1) ?? '';
    if (code == 0 && v.isNotEmpty) {
      r.version = v;
      await Lines.i._save();
      Lines.i.updated[r.id] = v;
    } else {
      debugPrint('update Rafiq: $code ${out.trim().split('\n').last}');
    }
  } catch (e) {
    debugPrint('update Rafiq: $e');
  } finally {
    Lines.i.updating.remove(r.id);
    Lines.i._changed();
  }
}

/// A port on 127.0.0.1 of this phone: each connection to it goes down one SSH connection to the server's 8850.
class _Tunnel {
  _Tunnel(this.row) {
    ready = _bind();
  }
  final LineRow row;
  late final Future<int> ready;
  ServerSocket? _server;
  SSHClient? _client;
  Future<SSHClient>? _opening;
  int port = 0;
  bool _closed = false;

  Future<int> _bind() async {
    final s = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    _server = s;
    port = s.port;
    s.listen(_serve);
    return port;
  }

  Future<SSHClient> _ssh() {
    final c = _client;
    if (c != null && !c.isClosed) return Future.value(c);
    return _opening ??= sshOpen(row.host, row.port, knownHostKey: row.hostKey).then((c) {
      _client = c;
      c.done.whenComplete(() {
        if (identical(_client, c)) _client = null;
      });
      return c;
    }).whenComplete(() => _opening = null);
  }

  Future<void> _serve(Socket sock) async {
    try {
      final ch = await (await _ssh()).forwardLocal('127.0.0.1', _remotePort);
      unawaited(ch.stream.cast<List<int>>().pipe(sock).catchError((Object _) {}));
      unawaited(sock.cast<List<int>>().pipe(ch.sink).catchError((Object _) {}));
    } catch (_) {
      sock.destroy();
    }
  }

  void close() {
    if (_closed) return;
    _closed = true;
    _server?.close();
    _client?.close();
  }
}

/// Talks to a Rafiq down its line, as Pc talks to a computer through the AFH server.
/// One account, nothing to link by hand: a Rafiq this phone reaches by its line, and that is on no account yet, joins
/// the phone's own. It asks the AFH server for a link code and this phone approves it with its sign-in (which never goes
/// to the server). Then the user's computers on the account see that Rafiq, and it sees them. Once per line and account
/// while the app runs; a failure is tried again on the next look.
final _joined = <String>{};

Future<void> joinAccount(LineRow row) async {
  if (!Account.i.signedIn) return;
  final key = '${row.id}|${Settings.i.relayEmail ?? ''}';
  if (_joined.contains(key)) return;
  _joined.add(key);
  try {
    final pc = LinePc(row);
    final st = asMap(await pc.get('/api/cloud'));
    if (st['signedIn'] == true) return;
    // a fresh code each time: one asked for earlier may have run out
    final code = '${asMap(asMap(await pc.post('/api/cloud/link', {'name': row.name.isEmpty ? 'Rafiq' : row.name}))['link'])['code'] ?? ''}';
    if (code.isEmpty) throw ApiError('no link code', 0);
    await Account.i.approveLink(code);
    unawaited(Future<void>.delayed(const Duration(seconds: 8), Account.i.refresh));
  } catch (e) {
    _joined.remove(key);
    debugPrint('join account: $e');
  }
}

class LinePc extends Pc {
  LinePc(this.row) : super(row.computer());
  final LineRow row;

  int get _port => Lines.i.portOf(row);

  @override
  String url(String path) => 'http://127.0.0.1:$_port$path';

  @override
  Map<String, String> get headers => {'authorization': 'Bearer ${row.key}', 'x-afh-via': 'line'};

  @override
  Future<dynamic> call(String method, String path, {Object? body, Duration timeout = const Duration(seconds: 40)}) async {
    await Lines.i.open(row);
    final req = http.Request(method, Uri.parse(url(path)))..headers.addAll(headers);
    if (body != null) {
      req.headers['content-type'] = 'application/json';
      req.body = jsonEncode(body);
    }
    try {
      return await answer(req, path, timeout);
    } on ApiError catch (e) {
      if (e.status == 401) throw ApiError(t("{} doesn't know this phone's key any more (was Rafiq installed again?). Connect it again.", row.name), 401);
      if (e.status == 0) Lines.i.drop(row); // the line broke: the next request opens it again
      rethrow;
    }
  }
}

// ---- SSH -------------------------------------------------------------------------------------------------

String _hex(List<int> b) => b.map((x) => x.toRadixString(16).padLeft(2, '0')).join();

class SshError implements Exception {
  SshError(this.message, {this.needPassword = false});
  final String message;
  final bool needPassword;
  @override
  String toString() => message;
}

/// Signs in to a server with the phone's key (and the [password] when one is given). [knownHostKey]: the server's
/// identity as it was the first time; another one is refused. [sawHostKey] gets it the first time.
Future<SSHClient> sshOpen(String host, int port, {String? password, String knownHostKey = '', void Function(String)? sawHostKey}) async {
  final user = host.contains('@') ? host.split('@').first : 'root';
  final addr = host.contains('@') ? host.split('@').last : host;
  final SSHSocket socket;
  try {
    socket = await SSHSocket.connect(addr, port, timeout: const Duration(seconds: 20));
  } catch (e) {
    throw SshError(t("Couldn't reach {}. Check the address and that the server is on.", addr));
  }
  var changed = false;
  final client = SSHClient(
    socket,
    username: user,
    identities: [await PhoneKey.get()],
    onPasswordRequest: password == null || password.isEmpty ? null : () => password,
    onVerifyHostKey: (type, fp) {
      final seen = '$type:${_hex(fp)}';
      if (knownHostKey.isNotEmpty && knownHostKey != seen) {
        changed = true;
        return false;
      }
      sawHostKey?.call(seen);
      return true;
    },
    keepAliveInterval: const Duration(seconds: 20),
  );
  try {
    await client.authenticated.timeout(const Duration(seconds: 40));
    return client;
  } catch (e) {
    client.close();
    if (changed) throw SshError(t("This isn't the same server as before (its identity changed), so the phone stopped. If you reinstalled the server, forget it here and connect again."));
    if (e is SSHAuthFailError || '$e'.toLowerCase().contains('auth')) {
      throw SshError(password == null || password.isEmpty ? t('The server asks for a password') : t("The server didn't take that password."), needPassword: true);
    }
    if (e is TimeoutException) throw SshError(t("The server didn't answer in time."));
    throw SshError('$e');
  }
}

/// Runs a command there; [input] goes to it, every line it prints goes to [onLine]. Returns its exit code and output.
Future<(int, String)> sshRun(SSHClient c, String command, {String input = '', void Function(String)? onLine, Duration timeout = const Duration(minutes: 30)}) async {
  final s = await c.execute(command);
  final out = StringBuffer();
  final read = Completer<void>();
  s.stdout.cast<List<int>>().transform(utf8.decoder).transform(const LineSplitter()).listen((l) {
    out.writeln(l);
    onLine?.call(l);
  }, onDone: () => read.isCompleted ? null : read.complete(), onError: (Object _) => read.isCompleted ? null : read.complete());
  final errs = s.stderr.cast<List<int>>().transform(utf8.decoder).listen(out.write, onError: (Object _) {});
  if (input.isNotEmpty) s.stdin.add(Uint8List.fromList(utf8.encode(input)));
  await s.stdin.close();
  await s.done.timeout(timeout);
  await read.future.timeout(const Duration(seconds: 5), onTimeout: () {});
  await errs.cancel();
  return (s.exitCode ?? 1, out.toString());
}

const _check = 'echo AFH-OK; id -u; (sudo -n true 2>/dev/null && echo SUDO-YES || echo SUDO-NO); . /etc/os-release 2>/dev/null; echo "OS=\$PRETTY_NAME"; '
    'echo "ARCH=\$(uname -m)"; echo "MEM=\$(awk \'/MemTotal/{print int(\$2/1024)}\' /proc/meminfo)"; echo "AGENT=\$(systemctl is-active afh-agent 2>/dev/null)"';

const _letIn = 'umask 077; mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && IFS= read -r KEY && '
    '(grep -qxF "\$KEY" ~/.ssh/authorized_keys || printf "%s\\n" "\$KEY" >> ~/.ssh/authorized_keys) && '
    'chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys && '
    '(command -v restorecon >/dev/null 2>&1 && restorecon -R ~/.ssh >/dev/null 2>&1; echo AFH-KEY-OK)';

// ---- putting Rafiq on a server, or connecting to the one there --------------------------------------------

/// One run of "put Rafiq on my server" (or "connect to the Rafiq already there"), followed by the screen.
class ServerSetup extends ChangeNotifier {
  ServerSetup._();
  static final ServerSetup i = ServerSetup._();

  bool running = false, done = false;
  String? error;
  final List<String> steps = [], notes = [];
  LineRow? row;

  void _step(String s) {
    steps.add(s);
    notifyListeners();
  }

  void _line(String l) {
    if (l.startsWith('@@STEP ')) _step(l.substring(7));
    if (l.startsWith('@@NOTE ')) notes.add(l.substring(7));
    if (l.startsWith('@@FAIL ')) error = l.substring(7);
  }

  static String _device() => base64.encode(utf8.encode(Platform.isIOS ? 'iPhone' : 'Android phone'));

  /// The newest AFH there is (what main has now): a new Rafiq gets it, not the last release that was published.
  Future<String> _version() => newestAfh();

  /// [host] is user@address (root, or a user with passwordless sudo). The password is used once, to let the
  /// phone's key in, and kept nowhere.
  Future<LineRow?> run({required String host, int port = 22, String password = '', required String name, bool connect = false}) async {
    if (running) return null;
    running = true;
    done = false;
    error = null;
    steps.clear();
    notes.clear();
    row = null;
    notifyListeners();
    SSHClient? c;
    var hostKey = '';
    try {
      _step(t('Reaching {}', host.split('@').last));
      try {
        c = await sshOpen(host, port, sawHostKey: (k) => hostKey = k);
      } on SshError catch (e) {
        if (!e.needPassword || password.isEmpty) rethrow;
        _step(t('Signing in with your password, once'));
        final withPw = await sshOpen(host, port, password: password, knownHostKey: hostKey, sawHostKey: (k) => hostKey = k);
        final (_, out) = await sshRun(withPw, "sh -c '$_letIn'", input: '${await PhoneKey.publicLine()}\n', timeout: const Duration(seconds: 40));
        withPw.close();
        if (!out.contains('AFH-KEY-OK')) throw SshError(t("Signed in, but couldn't let this phone in from now on."));
        _step(t('Letting this phone in from now on'));
        c = await sshOpen(host, port, knownHostKey: hostKey);
      }
      password = '';
      final (_, chk) = await sshRun(c, _check, timeout: const Duration(seconds: 40));
      final lines = chk.split('\n');
      final i = lines.indexOf('AFH-OK');
      final root = i >= 0 && lines.length > i + 1 && lines[i + 1].trim() == '0';
      if (!root && !chk.contains('SUDO-YES')) throw SshError(t("That user can't install software: sign in as root, or give the user passwordless sudo."));
      final J result;
      if (connect) {
        if (!chk.contains('AGENT=active') && !chk.contains('AGENT=activating')) throw SshError(t("Rafiq isn't on this server yet."));
        _step(t('Asking Rafiq there for a key of this phone\'s own'));
        final script = (await rootBundle.loadString('assets/rafiq/rafiq-pair.sh')).replaceAll('__DEVICE__', _device());
        final (code, out) = await sshRun(c, 'bash -s', input: script, onLine: _line, timeout: const Duration(minutes: 3));
        result = _json(out);
        if (code != 0 || '${result['key'] ?? ''}'.isEmpty) throw SshError(error ?? t("Rafiq there didn't give this phone a key."));
      } else {
        final version = await _version();
        _step(t('Installing Rafiq (a few minutes)'));
        const tag = '$_repo/archive/refs/heads/main.tar.gz';
        final script = (await rootBundle.loadString('assets/rafiq/rafiq-install.sh'))
            .replaceAll('__NAME__', base64.encode(utf8.encode(name)))
            .replaceAll('__VERSION__', version.isEmpty ? '' : version)
            .replaceAll('__TARBALL__', tag)
            .replaceAll('__FALLBACK__', '$_repo/archive/refs/heads/main.tar.gz')
            .replaceAll('__CODES__', '') // the phone's sign-ins go down the line afterwards, sealed (provshare.dart)
            .replaceAll('__LINK__', '0')
            .replaceAll('__DEVICE__', _device());
        final (code, out) = await sshRun(c, 'bash -s', input: script, onLine: _line);
        result = _json(out);
        if (code != 0) throw SshError(error ?? t('The install stopped: {}', out.trim().split('\n').last));
        if ('${result['key'] ?? ''}'.isEmpty) throw SshError(t("AFH started there but didn't give this phone a key; try again in a minute."));
      }
      c.close();
      c = null;
      _step(t('Opening its line'));
      final r = await Lines.i.add(LineRow(host: host, port: port, key: '${result['key']}', name: name, hostKey: hostKey, version: '${result['version'] ?? ''}'));
      var ok = false;
      for (var n = 0; n < 6 && !ok; n++) {
        ok = await Lines.i.check(r);
        if (!ok) await Future<void>.delayed(const Duration(seconds: 3));
      }
      if (!ok) throw SshError(Lines.i.errors[r.id] ?? t("It's there but the line to it didn't open. Look again in a minute."));
      if (Account.i.signedIn) {
        _step(t('Adding it to your AFH account'));
        await joinAccount(r);
      }
      row = r;
      done = true;
      return r;
    } on SshError catch (e) {
      error = e.message;
      return null;
    } catch (e) {
      error = '$e';
      return null;
    } finally {
      c?.close();
      running = false;
      notifyListeners();
    }
  }

  static J _json(String out) {
    for (final l in out.split('\n').reversed) {
      if (l.startsWith('@@JSON ')) {
        try {
          return asMap(jsonDecode(l.substring(7)));
        } catch (_) {}
      }
    }
    return {};
  }
}
