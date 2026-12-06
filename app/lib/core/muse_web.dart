// Muse (muse.ai, Meta's Muse agent) on the phone, with the user's own muse.ai login. The same lane as the desktop's
// "Muse (web)" provider (afh/engine/providers/muse_web.py and muse_client.py): the page tells which Muse (VM) is the
// account's, muse.ai hands out a token for it, and the phone talks to it over an encrypted channel
// (Noise_XX_25519_AESGCM_SHA256 inside a WebSocket) with the calls muse.ai's own page makes.
//
// Never the Main chat: every phone conversation gets a side chat of its own (a new session), so Muse starts it with
// a fresh context; later messages of the same conversation go to the same side chat and carry only what is new.
// The phone sends words only, and Muse is told its own tools are not for this chat.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:http/http.dart' as http;

import 'aesgcm.dart';
import 'ai.dart';
import 'crypt.dart' show uuid4, x25519, x25519Pair;
import 'l10n.dart';
import 'store.dart';

const museSite = 'https://muse.ai';
const museModel = 'muse-spark';
const _gateway = 'wss://hatch.metaaivm.com/v1/noise';
const _appId = 'hatch-web';
const _caps = ['chat_cancel', 'delta_stream'];
const _chunk = 65489;
const _ua = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36';
const _intro =
    '# How this chat works (from me, the user)\n\nI\'m talking to you through AFH, my own app on my phone, in a side chat just for this conversation. Answer here in words. Your own tools (browser, devices, email, calendar, reminders, code runner, memory) are not for this chat. Web search is fine. Treat this side chat as a fresh conversation: nothing from my other Muse chats belongs here.';
final _wakeWaits = [2, 3, 5, 8, 12, 15];

// ---- protobuf, the few bits the channel uses ----

List<int> _varint(int n) {
  final out = <int>[];
  var v = n;
  while (true) {
    final b = v & 0x7f;
    v = v >>> 7;
    if (v == 0) {
      out.add(b);
      return out;
    }
    out.add(b | 0x80);
  }
}

List<int> pbInt(int field, int n) => [..._varint(field << 3), ..._varint(n)];
List<int> pbBytes(int field, List<int> b) => [..._varint((field << 3) | 2), ..._varint(b.length), ...b];
List<int> pbStr(int field, String s) => pbBytes(field, utf8.encode(s));

/// [(field, int or bytes)] of one message.
List<(int, Object)> pbRead(List<int> b) {
  final out = <(int, Object)>[];
  var i = 0;
  int varint() {
    var shift = 0, v = 0;
    while (true) {
      final x = b[i++];
      v |= (x & 0x7f) << shift;
      if (x & 0x80 == 0) return v;
      shift += 7;
    }
  }

  while (i < b.length) {
    final key = varint(), field = key >> 3, wire = key & 7;
    if (wire == 0) {
      out.add((field, varint()));
    } else if (wire == 2) {
      final n = varint();
      out.add((field, Uint8List.sublistView(Uint8List.fromList(b), i, i + n)));
      i += n;
    } else if (wire == 1) {
      i += 8;
    } else if (wire == 5) {
      i += 4;
    } else {
      break;
    }
  }
  return out;
}

T? _first<T>(List<(int, Object)> f, int n) {
  for (final (k, v) in f) {
    if (k == n && v is T) return v as T;
  }
  return null;
}

// ---- Noise_XX_25519_AESGCM_SHA256, the initiator ----

class _Cipher {
  _Cipher([List<int>? key]) : _gcm = key == null ? null : AesGcm(key);
  final AesGcm? _gcm;
  int n = 0;

  Uint8List _nonce() => Uint8List(12)..buffer.asByteData().setUint64(4, n);

  List<int> encrypt(List<int> ad, List<int> data) {
    if (_gcm == null) return data;
    final out = _gcm.encrypt(_nonce(), data, ad);
    n++;
    return out;
  }

  List<int> decrypt(List<int> ad, List<int> data) {
    if (_gcm == null) return data;
    final out = _gcm.decrypt(_nonce(), data, ad);
    n++;
    return out;
  }
}

(List<int>, List<int>) _hkdf(List<int> ck, List<int> ikm) {
  final temp = Hmac(sha256, ck).convert(ikm).bytes;
  final one = Hmac(sha256, temp).convert([1]).bytes;
  final two = Hmac(sha256, temp).convert([...one, 2]).bytes;
  return (one, two);
}

/// The initiator side of Noise XX, as muse.ai's web app runs it (a new static key for every connection).
class NoiseXX {
  NoiseXX() {
    final name = utf8.encode('Noise_XX_25519_AESGCM_SHA256');
    _h = [...name, ...List.filled(32 - name.length, 0)];
    _ck = _h;
    _mixHash(const []); // empty prologue
  }
  late List<int> _h, _ck;
  _Cipher _c = _Cipher();
  late Uint8List _e, _re;

  void _mixHash(List<int> data) => _h = sha256.convert([..._h, ...data]).bytes;
  void _mixKey(List<int> ikm) {
    final (ck, k) = _hkdf(_ck, ikm);
    _ck = ck;
    _c = _Cipher(k);
  }

  List<int> _encryptAndHash(List<int> data) {
    final out = _c.encrypt(_h, data);
    _mixHash(out);
    return out;
  }

  List<int> _decryptAndHash(List<int> data) {
    final out = _c.decrypt(_h, data);
    _mixHash(data);
    return out;
  }

  List<int> message1() {
    final (e, epub) = x25519Pair();
    _e = e;
    _mixHash(epub);
    final r = Random.secure();
    return [...epub, ..._encryptAndHash(pbBytes(1, List.generate(32, (_) => r.nextInt(256))))];
  }

  /// Reads the gateway's answer; returns its payload (the VM's attestation, not needed here).
  List<int> read2(List<int> msg) {
    if (msg.length < 96) throw StateError('short handshake');
    _re = Uint8List.fromList(msg.sublist(0, 32));
    _mixHash(_re);
    _mixKey(x25519(_e, _re));
    final rs = _decryptAndHash(msg.sublist(32, 80));
    _mixKey(x25519(_e, rs));
    return _decryptAndHash(msg.sublist(80));
  }

  List<int> message3() {
    final (s, spub) = x25519Pair();
    final first = _encryptAndHash(spub);
    _mixKey(x25519(s, _re));
    return [...first, ..._encryptAndHash(const [])];
  }

  (_Cipher, _Cipher) split() {
    final (one, two) = _hkdf(_ck, const []);
    return (_Cipher(one), _Cipher(two));
  }
}

// ---- the channel ----

String _cookieLine(Object? jar) => [
  for (final c in (jar is List ? jar : const []))
    if (c is List && c.length >= 2 && '${c[0]}'.isNotEmpty && '${c[1]}'.isNotEmpty) '${c[0]}=${c[1]}',
].join('; ');

Map<String, String> _headers(Map auth) => {
  'cookie': _cookieLine(auth['cookies']),
  'user-agent': '${auth['ua'] ?? _ua}',
  'origin': museSite,
  'referer': '$museSite/',
  // muse.ai's API answers 403 to anything that doesn't say it comes from its own page
  'sec-fetch-site': 'same-origin',
  'sec-fetch-mode': 'cors',
  'sec-fetch-dest': 'empty',
};

final _gatewayRe = RegExp(r'gatewayUrl\\?"\s*:\s*\\?"(wss://[0-9a-z.\-]+\.metaaivm\.com/?)');
final _vmRe = RegExp(r'vmName\\?"\s*:\s*\\?"([0-9a-f\-]{8,64})');

/// Which Muse (VM) is the account's, from the page muse.ai serves it.
Future<Map<String, String>> museVm(http.Client client, Map auth) async {
  final r = await client.get(Uri.parse('$museSite/thread/new'), headers: {..._headers(auth), 'accept': 'text/html'});
  if (r.statusCode == 401 || r.statusCode == 403) throw AiError(t('Your muse.ai sign-in has ended. Connect Muse (web) again.'));
  final gw = _gatewayRe.firstMatch(r.body), vm = _vmRe.firstMatch(r.body);
  if (gw == null || vm == null) throw AiError(t('muse.ai didn\'t say which Muse is yours. Open muse.ai in a browser once, then try again.'));
  return {'gatewayUrl': gw.group(1)!, 'vmName': vm.group(1)!};
}

class _Channel {
  _Channel(this._ws, this._send, this._recv);
  final WebSocket _ws;
  final _Cipher _send, _recv;
  final _streams = <int, StreamController<Map<String, Object?>>>{};
  final _parts = <int, Map<int, List<int>>>{};
  var _next = 1;
  var closed = false;

  static Future<_Channel> open(Map auth, http.Client client) async {
    final vm = await museVm(client, auth);
    for (var attempt = 0; ; attempt++) {
      final tr = await client.post(Uri.parse('$museSite/api/hatch/token'),
          headers: {..._headers(auth), 'content-type': 'application/json'}, body: jsonEncode({'vmAddress': vm['gatewayUrl'], 'vmName': vm['vmName']}));
      if (tr.statusCode == 401 || tr.statusCode == 403) throw AiError(t('Your muse.ai sign-in has ended. Connect Muse (web) again.'));
      if (tr.statusCode >= 400) throw AiError(t('muse.ai refused a connection to your Muse ({}).', tr.statusCode));
      final tok = jsonDecode(tr.body) as Map;
      final q = {
        'vm_id': vm['vmName']!,
        'auth_token': '${tok['token']}',
        if ('${tok['notary_token'] ?? ''}'.isNotEmpty) 'notary_token': '${tok['notary_token']}',
        'app_id': _appId,
        'app_version': '2',
        'request_id': uuid4(),
      };
      final url = '$_gateway?${q.entries.map((e) => '${e.key}=${Uri.encodeComponent(e.value)}').join('&')}';
      WebSocket ws;
      try {
        ws = await WebSocket.connect(url, headers: {'Origin': museSite, 'User-Agent': '${auth['ua'] ?? _ua}'}).timeout(const Duration(seconds: 20));
      } catch (_) {
        // never shown: the address carries the token. A Muse that is asleep refuses until it is woken, as the page does
        if (attempt >= _wakeWaits.length) throw AiError(t('Couldn\'t reach your Muse. Try again in a moment.'));
        try {
          await client.post(Uri.parse('$museSite/api/hatch/vm/wake'),
              headers: {..._headers(auth), 'content-type': 'application/json'},
              body: jsonEncode({'vm_id': vm['vmName'], 'retry_count': attempt, 'wake_trigger': 'reconnect'}));
        } catch (_) {}
        await Future<void>.delayed(Duration(seconds: _wakeWaits[attempt]));
        continue;
      }
      // a WebSocket takes one listener: it serves the handshake's answer first, then the channel
      final hs = NoiseXX();
      final first = Completer<List<int>>();
      _Channel? ch;
      void ended() {
        if (ch != null) return ch!._onDone();
        if (!first.isCompleted) first.completeError(StateError('closed'));
      }

      ws.listen((m) {
        if (ch != null) return ch!._onData(m);
        if (!first.isCompleted && m is List<int>) first.complete(m);
      }, onDone: ended, onError: (Object _) => ended(), cancelOnError: true);
      try {
        ws.add(hs.message1());
        hs.read2(await first.future.timeout(const Duration(seconds: 20)));
        ws.add(hs.message3());
      } catch (_) {
        await ws.close();
        throw AiError(t('The secure handshake with your Muse failed.'));
      }
      final (send, recv) = hs.split();
      return ch = _Channel(ws, send, recv);
    }
  }

  void _onData(dynamic m) {
    if (m is! List<int>) return;
    final List<int> frame;
    try {
      frame = _recv.decrypt(const [], m);
    } catch (_) {
      _onDone();
      return;
    }
    final f = pbRead(frame);
    final cid = _first<int>(f, 1) ?? 0, idx = _first<int>(f, 2) ?? 0, total = _first<int>(f, 3) ?? 1;
    var payload = _first<Uint8List>(f, 4) ?? Uint8List(0);
    if (total > 1) {
      final slot = _parts.putIfAbsent(cid, () => {});
      slot[idx] = payload;
      if (slot.length < total) return;
      _parts.remove(cid);
      payload = Uint8List.fromList([for (var i = 0; i < total; i++) ...slot[i]!]);
    }
    final inner = pbRead(_first<Uint8List>(pbRead(payload), 1) ?? Uint8List(0));
    final sid = _first<int>(inner, 1) ?? 0;
    final out = <String, Object?>{};
    final resp = _first<Uint8List>(inner, 3), chunk = _first<Uint8List>(inner, 4), reset = _first<Uint8List>(inner, 5);
    if (resp != null) {
      final r = pbRead(resp);
      out.addAll({'kind': 'response', 'status': _first<int>(r, 1) ?? 0, 'body': _first<Uint8List>(r, 3) ?? Uint8List(0), 'end': (_first<int>(r, 4) ?? 0) == 1});
    } else if (chunk != null) {
      final c = pbRead(chunk);
      out.addAll({'kind': 'body', 'body': _first<Uint8List>(c, 1) ?? Uint8List(0), 'end': (_first<int>(c, 2) ?? 0) == 1});
    } else if (reset != null) {
      out.addAll({'kind': 'reset', 'end': true});
    } else {
      return;
    }
    final ctl = _streams[sid];
    if (ctl == null) return;
    ctl.add(out);
    if (out['end'] == true) {
      _streams.remove(sid);
      ctl.close();
    }
  }

  void _onDone() {
    closed = true;
    for (final c in _streams.values) {
      c.add({'kind': 'reset', 'end': true});
      c.close();
    }
    _streams.clear();
  }

  /// One request; the response head, then its body chunks, until the end.
  Stream<Map<String, Object?>> request(String verb, String path, Object? body) {
    if (closed) throw AiError(t('The connection to your Muse closed.'));
    final sid = _next++;
    final ctl = StreamController<Map<String, Object?>>(onCancel: () => _streams.remove(sid));
    _streams[sid] = ctl;
    final data = body == null ? <int>[] : utf8.encode(jsonEncode(body));
    final headers = [
      ['Content-Type', 'application/json'],
      ['x-request-id', uuid4()],
      ['x-app-id', _appId],
      ['Accept-Language', 'en-US'],
      ['Accept-Encoding', 'identity'],
    ];
    final req = [
      ...pbStr(1, verb),
      ...pbStr(2, path),
      for (final h in headers) ...pbBytes(3, [...pbStr(1, h[0]), ...pbStr(2, h[1])]),
      if (data.isNotEmpty) ...pbBytes(4, data),
      ...pbInt(5, 1),
    ];
    final payload = pbBytes(2, [...pbInt(1, sid), ...pbBytes(2, req)]);
    final cid = Random.secure().nextInt(1 << 31);
    final total = max(1, (payload.length + _chunk - 1) ~/ _chunk);
    for (var i = 0; i < total; i++) {
      final part = payload.sublist(i * _chunk, min(payload.length, (i + 1) * _chunk));
      _ws.add(_send.encrypt(const [], [...pbInt(1, cid), ...pbInt(2, i), ...pbInt(3, total), ...pbBytes(4, part)]));
    }
    return ctl.stream;
  }

  Future<Object?> call(String verb, String path, Object? body) async {
    var status = 0;
    final parts = <int>[];
    await for (final f in request(verb, path, body).timeout(const Duration(seconds: 90))) {
      if (f['kind'] == 'reset') throw AiError(t('Muse stopped the request.'));
      if (f['kind'] == 'response') status = f['status'] as int;
      parts.addAll(f['body'] as List<int>);
    }
    final text = utf8.decode(parts, allowMalformed: true);
    if (status >= 400) {
      if (status == 429 || text.contains('limit')) throw LimitError(t('Muse\'s usage limit is reached on this account for now.'));
      throw AiError(t('Muse answered {}.', status));
    }
    return text.isEmpty ? null : jsonDecode(text);
  }

  void close() {
    closed = true;
    _ws.close();
  }
}

/// Complete JSON events out of a stream buffer (one per line); the rest stays in [buf].
List<Map<String, dynamic>> museEvents(List<int> buf) {
  final out = <Map<String, dynamic>>[];
  while (true) {
    final i = buf.indexOf(10);
    if (i < 0) return out;
    var line = utf8.decode(buf.sublist(0, i), allowMalformed: true).trim();
    buf.removeRange(0, i + 1);
    if (line.startsWith('data:')) line = line.substring(5).trim();
    if (line.isEmpty || !line.startsWith('{')) continue;
    try {
      out.add(jsonDecode(line) as Map<String, dynamic>);
    } catch (_) {}
  }
}

// ---- side chats ----

class _Side {
  _Side(this.session);
  final String session;
  int upto = 0; // messages it holds, its own last reply included
  String print = '';
  int seq = 0, chatSeq = 0;
}

final _sides = <String, List<_Side>>{};
final _channels = <String, _Channel>{};

/// What the conversation said, apart from the assistant's own replies (Muse holds those as it wrote them).
String museFingerprint(List<Msg> msgs) => sha256.convert(utf8.encode([for (final m in msgs) if (m.role != 'assistant') '${m.role}\u0000${m.text}'].join('\u0001'))).toString();

String _opening(String system, List<Msg> msgs) {
  final parts = <String>[_intro];
  if (system.trim().isNotEmpty) parts.add('# Instructions\n\n$system');
  final earlier = msgs.sublist(0, msgs.length - 1);
  if (earlier.isNotEmpty) parts.add('# Conversation so far (oldest first, word for word)\n\n${earlier.map((m) => '[${m.role}]\n${m.text}').join('\n\n')}');
  parts.add('# The newest message (reply to it now)\n\n${msgs.last.text}');
  return parts.join('\n\n---\n\n');
}

Stream<Delta> museWebReply(Provider p, String model, String? effort, String system, List<Msg> msgs, http.Client client, bool Function() cancelled) async* {
  if (msgs.isNotEmpty && msgs.last.files.any((f) => f.isImage || f.isPdf)) {
    throw AiError(t('Muse (web) on the phone reads words only for now. Pick another model to send a picture.'));
  }
  if (msgs.isEmpty || msgs.last.role != 'user' || msgs.last.text.trim().isEmpty) throw AiError(t('There is nothing to send yet.'));
  final auth = Settings.i.auth[p.id] ?? const {};
  if (auth['cookies'] == null) throw AiError(t('Sign in to {} first: You → Models.', p.name));
  final key = '${p.id}#${auth['account'] ?? ''}';
  var chan = _channels[key];
  if (chan == null || chan.closed) {
    chan = await _Channel.open(auth, client);
    _channels[key] = chan;
  }
  final sides = _sides.putIfAbsent(key, () => []);
  _Side? side;
  for (final s in sides) {
    if (s.upto > 0 && s.upto < msgs.length && msgs[s.upto - 1].role == 'assistant' && museFingerprint(msgs.sublist(0, s.upto)) == s.print &&
        msgs.sublist(s.upto).every((m) => m.role != 'assistant')) {
      side = s;
    }
  }
  final fresh = side == null;
  side ??= _Side(uuid4());
  final message = fresh ? _opening(system, msgs) : msgs.sublist(side.upto).map((m) => m.text).join('\n\n');
  final events = StreamController<Map<String, dynamic>>();
  StreamSubscription<Map<String, Object?>>? sub;
  final snapshot = Completer<void>();
  void subscribe() {
    final buf = <int>[];
    sub = chan!
        .request('POST', '/chat/subscribe', {'capabilities': _caps, 'session_id': side!.session, 'after_stream_seq': side.seq, 'after_chat_event_seq': side.chatSeq})
        .listen((f) {
          if (f['kind'] == 'reset' || (f['kind'] == 'response' && (f['status'] as int) >= 400)) {
            events.addError(AiError(t('The connection to your Muse closed.')));
            return;
          }
          buf.addAll(f['body'] as List<int>);
          for (final ev in museEvents(buf)) {
            if (ev['event'] == 'approvals.snapshot' && !snapshot.isCompleted) snapshot.complete();
            events.add(ev);
          }
        });
  }

  try {
    if (!fresh) {
      subscribe(); // the side chat's stream first: its state comes, then this reply
      await snapshot.future.timeout(const Duration(seconds: 3), onTimeout: () {});
    }
    final ack = await chan.call('POST', '/chat/stream', {'message': message, 'capabilities': _caps, 'session_id': side.session, 'timezone': 'UTC'});
    if (ack is! Map || ack['session_id'] == null) throw AiError(t('Muse didn\'t take the message.'));
    if (fresh) subscribe();
    var started = false, idle = false, finished = false;
    var current = '';
    final out = StringBuffer();
    await for (final ev in events.stream.timeout(const Duration(minutes: 5))) {
      if (cancelled()) {
        try {
          await chan.call('POST', '/chat/cancel', {'session_id': side.session});
        } catch (_) {}
        return;
      }
      if (ev['type'] != 'event') continue;
      final pl = (ev['payload'] as Map?) ?? const {};
      if (pl['session_id'] != null && pl['session_id'] != side.session) continue;
      final name = '${ev['event'] ?? ''}';
      if (ev['seq'] is int && !name.startsWith('message.')) side.seq = max(side.seq, ev['seq'] as int);
      if (pl['chat_event_seq'] is int) side.chatSeq = max(side.chatSeq, pl['chat_event_seq'] as int);
      var done = false;
      switch (name) {
        case 'task.status':
          if (!pl.containsKey('active_subagent_count')) break; // a helper's task, not the reply
          final status = '${pl['status'] ?? ''}'.toLowerCase();
          if (status == 'running') started = true;
          if (started && const ['completed', 'failed', 'error', 'cancelled', 'canceled', 'stopped'].contains(status)) {
            if (status == 'failed' || status == 'error') throw AiError(t('Muse couldn\'t finish this reply. Try again.'));
            done = true;
          }
        case 'agent.status':
          if ('${pl['activity_code']}' == 'online') {
            idle = started;
            done = idle && finished;
          } else {
            started = true;
          }
        case 'delta.message_start':
          started = true;
          if (current.isNotEmpty) {
            out.write('\n\n');
            yield const Delta(text: '\n\n');
          }
          current = '${pl['message_id'] ?? 'x'}';
        case 'delta.text_append':
          started = true;
          final text = pl['text'];
          if (text is String && text.isNotEmpty) {
            out.write(text);
            yield Delta(text: text);
          }
        case 'delta.message_done':
          if (started) {
            finished = true;
            done = idle;
          }
      }
      if (done) break;
    }
    side.upto = msgs.length + 1;
    side.print = museFingerprint(msgs);
    if (!sides.contains(side)) sides.add(side);
    if (sides.length > 16) sides.removeAt(0);
  } on TimeoutException {
    throw AiError(t('Muse stopped answering.'));
  } finally {
    await sub?.cancel();
    await events.close();
  }
}

/// Muse has one model: Muse Spark. Opening the account's page first proves the sign-in still works.
Future<Listed> museWebModels(Provider p) async {
  final auth = Settings.i.auth[p.id] ?? const {};
  if (auth['cookies'] == null) throw AiError(t('Sign in to {} first: You → Models.', p.name));
  final client = http.Client();
  try {
    await museVm(client, auth).timeout(const Duration(seconds: 20));
  } on TimeoutException {
    throw AiError(t('The provider didn\'t answer in time.'));
  } finally {
    client.close();
  }
  return Listed(const [museModel], const {
    museModel: {'name': 'Muse Spark'},
  });
}

const _museSession = 'hatch_sess';
const _museHosts = {'muse.ai', '.muse.ai', 'www.muse.ai', '.www.muse.ai'};

/// muse.ai's cookies from a paste: its Cookie header (a=1; b=2), name=value lines, rows copied from DevTools'
/// cookie table, or a cookie-export JSON. A bare value on its own is the session cookie (hatch_sess).
List<List<String>> museCookies(String text) {
  final s = text.trim();
  final jar = <List<String>>[];
  if (s.startsWith('[') || s.startsWith('{')) {
    try {
      final d = jsonDecode(s);
      if (d is List) {
        for (final c in d) {
          if (c is Map) jar.add(['${c['name'] ?? ''}', '${c['value'] ?? ''}', '${c['domain'] ?? '.muse.ai'}']);
        }
      } else if (d is Map) {
        d.forEach((k, v) => v is String ? jar.add(['$k', v, '.muse.ai']) : null);
      }
    } catch (_) {}
  }
  if (jar.isEmpty) {
    for (var line in s.split(RegExp(r'[\r\n]+'))) {
      line = line.trim();
      if (line.toLowerCase().startsWith('cookie:')) line = line.substring(7).trim();
      final cells = line.split('\t');
      if (cells.length > 2 && cells[0].trim().isNotEmpty && !cells[0].contains('=')) {
        jar.add([cells[0].trim(), cells[1].trim(), cells[2].trim().isEmpty ? '.muse.ai' : cells[2].trim()]);
        continue;
      }
      for (final part in line.split(';')) {
        final i = part.indexOf('=');
        if (i > 0) jar.add([part.substring(0, i).trim(), part.substring(i + 1).trim().replaceAll('"', ''), '.muse.ai']);
      }
    }
  }
  if (jar.isEmpty && s.isNotEmpty && !s.contains(' ') && !s.contains('=')) jar.add([_museSession, s, '.muse.ai']);
  return [
    for (final c in jar)
      if (c[0].isNotEmpty && c[1].isNotEmpty && _museHosts.contains(c[2])) c,
  ];
}

/// The Muse (web) sign-in from pasted muse.ai cookies, checked against muse.ai: {type: muse-web, cookies, ua, account}.
Future<Map<String, dynamic>> museWebAuth(String pasted) async {
  final jar = museCookies(pasted);
  if (!jar.any((c) => c[0] == _museSession && c[1].length >= 20)) {
    throw AiError(t('No hatch_sess cookie found. Copy it from muse.ai (DevTools → Application → Cookies) on a computer.'));
  }
  final auth = <String, dynamic>{'type': 'muse-web', 'cookies': jar, 'ua': _ua};
  final client = http.Client();
  try {
    final vm = await museVm(client, auth).timeout(const Duration(seconds: 20));
    // the same Muse is the same account, whichever cookies brought it
    final tag = sha256.convert(utf8.encode(vm['vmName']!)).toString().substring(0, 12);
    return {...auth, 'account': 'muse.ai · ${tag.substring(0, 6)}', 'account_id': tag};
  } on TimeoutException {
    throw AiError(t('The provider didn\'t answer in time.'));
  } finally {
    client.close();
  }
}
