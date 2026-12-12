// The Claude subscription on the phone. Claude Code, Anthropic's own program, can't run on a phone, so it runs on one
// of the user's computers or servers with AFH, signed in there with the user's own Claude account; the phone then uses
// Claude in that computer's threads, like any of its models. From here: install it there, sign in there, turn it on,
// and bring its earlier sessions into AFH.
//
// The sign-in never goes through AFH. On a computer with a screen, Claude Code's own window opens on that computer.
// On a server reached by the phone's own SSH line, the phone runs `claude auth login` down that line itself: the
// sign-in page opens in the phone's browser and the code goes straight back to the server, phone to server, nothing
// in between. On a server reached only through AFH's relay, the phone shows the command to run in a terminal there.
import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dartssh2/dartssh2.dart';
import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/line.dart';
import '../core/relay.dart';
import '../ui/zero.dart';
import 'thread.dart' show openThread;

/// One place Claude Code can run for this phone: a computer of the account, or a server on the phone's own line.
class ClaudePlace {
  ClaudePlace(this.name, this.pc, {this.line});
  final String name;
  final Pc pc;
  final LineRow? line;
  Map<String, dynamic>? status;
  String? error;
  bool loading = true;
}

List<ClaudePlace> claudePlaces() {
  final lines = Lines.i.rows;
  final out = <ClaudePlace>[for (final r in lines) ClaudePlace(r.name, LinePc(r), line: r)];
  for (final c in Account.i.computers) {
    if (!c.online || lines.any((r) => r.name == c.name || r.id == c.id)) continue;
    out.add(ClaudePlace(c.name, Pc(c)));
  }
  return out;
}

class ClaudeCodeScreen extends StatefulWidget {
  const ClaudeCodeScreen({super.key});
  @override
  State<ClaudeCodeScreen> createState() => _ClaudeCodeScreenState();
}

class _ClaudeCodeScreenState extends State<ClaudeCodeScreen> {
  List<ClaudePlace> _places = [];
  final _busy = <String>{};
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    await Lines.i.load();
    if (Account.i.signedIn && !Account.i.loaded) await Account.i.refresh();
    if (!mounted) return;
    setState(() => _places = claudePlaces());
    await Future.wait(_places.map(_check));
  }

  Future<void> _check(ClaudePlace x) async {
    try {
      x.status = asMap(await x.pc.get('/api/claude-code/status'));
      x.error = null;
    } on ApiError catch (e) {
      x.error = e.status == 404 ? t('This AFH is too old for the Claude subscription. Update it first.') : e.message;
    } catch (e) {
      x.error = '$e';
    }
    x.loading = false;
    if (mounted) setState(() {});
  }

  /// While something is under way on the computer (an installer, a sign-in window), look again now and then.
  void _watch(ClaudePlace x, bool Function(Map<String, dynamic>) done) {
    _poll?.cancel();
    var n = 0;
    _poll = Timer.periodic(const Duration(seconds: 3), (tm) async {
      if (++n > 200) return tm.cancel();
      await _check(x);
      if (x.status != null && done(x.status!)) tm.cancel();
    });
  }

  Future<void> _do(ClaudePlace x, String what, Future<void> Function() fn) async {
    if (_busy.contains(x.name)) return;
    setState(() => _busy.add(x.name));
    try {
      await fn();
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, bad: true);
    } catch (e) {
      if (mounted) toast(context, '$e', bad: true);
    }
    if (mounted) setState(() => _busy.remove(x.name));
  }

  Future<void> _install(ClaudePlace x) => _do(x, 'install', () async {
    final r = asMap(await x.pc.call('POST', '/api/claude-code/install', body: const {}, timeout: const Duration(minutes: 12)));
    if (!mounted) return;
    if (r['window'] == true) {
      toast(context, t("Claude Code's installer opened on {}. Follow it there.", x.name));
      _watch(x, (s) => s['installed'] == true);
    } else {
      toast(context, r['code'] == 0 ? t('Claude Code is installed on {}', x.name) : t('The installer stopped with an error'), bad: r['code'] != 0);
      await _check(x);
    }
  });

  Future<void> _signIn(ClaudePlace x) async {
    final headless = x.status?['headless'] == true;
    if (!headless) {
      return _do(x, 'sign-in', () async {
        await x.pc.post('/api/claude-code/sign-in');
        if (!mounted) return;
        toast(context, t("Claude Code's sign-in opened on {}. Finish it there with your own Claude account.", x.name));
        _watch(x, (s) => s['signedIn'] == true);
      });
    }
    if (x.line != null) {
      final ok = await sheet<bool>(context, (c) => _SignInSheet(x.line!), full: true, title: t('Sign in to Claude Code'));
      if (ok == true) await _check(x);
      return;
    }
    // reached only through the relay: the code must not pass through AFH, so the user runs the command there
    await sheet<void>(context, (c) => _CommandSheet(name: x.name, command: '${x.status?['signIn'] ?? 'claude auth login'}'), title: t('Sign in to Claude Code'));
    _watch(x, (s) => s['signedIn'] == true);
  }

  Future<void> _connect(ClaudePlace x) => _do(x, 'connect', () async {
    await x.pc.call('POST', '/api/claude-code/connect', body: const {}, timeout: const Duration(minutes: 2));
    await _check(x);
    if (mounted) toast(context, t('Claude is ready on {}. Pick it in the model list of that computer\'s threads.', x.name));
  });

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return AppPage(
      title: t('Claude subscription'),
      sub: t('Your Pro or Max plan, through Anthropic\'s own Claude Code on one of your computers or servers.'),
      onRefresh: _load,
      slivers: [
        pad([
          Note(t('Claude Code can\'t run on a phone. It runs on a computer or server with AFH, signed in there with your own Claude account. Then Claude shows in the model list of that computer\'s threads here.'),
              icon: LucideIcons.info),
          const SizedBox(height: 10),
          Note(t('One Claude account is for one person. Never let someone else sign in with yours: Anthropic can limit or ban accounts that are shared.'),
              icon: LucideIcons.shieldAlert, color: p.warn),
          if (_places.isEmpty)
            Empty(LucideIcons.monitor, t('No computer yet'), t('Install AFH on your computer or a server and sign in with the same AFH account, or add a server on its own line from Rafiq.'))
          else
            Group(title: t('Your computers and servers'), children: [for (final x in _places) _row(x)]),
        ]),
      ],
    );
  }

  Widget _row(ClaudePlace x) {
    final p = context.p;
    final s = x.status ?? const {};
    final busy = _busy.contains(x.name);
    final String sub;
    Widget? trail;
    VoidCallback? tap;
    if (x.loading) {
      sub = t('Looking…');
      trail = const Busy(size: 14);
    } else if (x.error != null) {
      sub = x.error!;
      trail = Pill(t('Try again'), dense: true, onTap: () => _check(x));
    } else if (s['installed'] != true) {
      sub = t('Claude Code is not installed there');
      trail = busy ? const Busy(size: 14) : Pill(t('Install'), dense: true, onTap: () => _install(x));
    } else if (s['signedIn'] != true) {
      sub = t('Installed · not signed in');
      trail = busy ? const Busy(size: 14) : Pill(t('Sign in'), dense: true, onTap: () => _signIn(x));
    } else if (s['connected'] != true) {
      sub = [t('Signed in'), if ('${s['plan'] ?? ''}'.isNotEmpty) '${s['plan']}'].join(' · ');
      trail = busy ? const Busy(size: 14) : Pill(t('Use it'), dense: true, onTap: () => _connect(x));
    } else {
      sub = [t('Ready'), if ('${s['plan'] ?? ''}'.isNotEmpty) '${s['plan']}', if ('${s['version'] ?? ''}'.isNotEmpty) 'Claude Code ${s['version']}'].join(' · ');
      trail = Dot(p.good);
      tap = () => _more(x);
    }
    return Tile(x.name, sub: sub, subMax: 3, lead: Square(x.line != null ? LucideIcons.server : LucideIcons.monitor), trail: trail, arrow: tap != null, onTap: tap);
  }

  Future<void> _more(ClaudePlace x) => actions(context, [
    Act(t('Bring Claude Code sessions'), LucideIcons.download, () => sheet<void>(context, (c) => ClaudeSessionsSheet(x), full: true, title: t('Claude Code sessions'))),
    Act(t('Look again'), LucideIcons.refreshCw, () => _check(x)),
  ], title: x.name);
}

/// The command to run in a terminal on a server the phone reaches only through the relay.
class _CommandSheet extends StatelessWidget {
  const _CommandSheet({required this.name, required this.command});
  final String name, command;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(t('On {}, open a terminal and run this. Claude Code shows a link: open it, sign in with your own Claude account, and paste the code it gives you back in that terminal.', name),
              style: T.sub.copyWith(color: p.text2, height: 1.55)),
          const SizedBox(height: 14),
          Panel(
            onTap: () => copyText(context, command, t('Copied')),
            child: Row(children: [
              Expanded(child: Text(command, style: T.code.copyWith(color: p.text))),
              Icon(LucideIcons.copy, size: 16, color: p.text3),
            ]),
          ),
          const SizedBox(height: 12),
          Text(t('AFH never sees this sign-in: it only asks Claude Code afterwards whether it is signed in. To sign in from the phone instead, add the server on its own line.'),
              style: T.small.copyWith(color: p.text3, height: 1.5)),
        ],
      ),
    );
  }
}

// ---- the sign-in on a server, down the phone's own SSH line ---------------------------------------------------------

final _ansi = RegExp(r'\x1B\[[0-9;?]*[ -/]*[@-~]|\x1B\][^\x07\x1B]*(\x07|\x1B\\)|\x1B[()][A-Z0-9]|\x1B[=>]');
final _link = RegExp(r'https://[^\s"<>]+');

class _SignInSheet extends StatefulWidget {
  const _SignInSheet(this.row);
  final LineRow row;
  @override
  State<_SignInSheet> createState() => _SignInSheetState();
}

class _SignInSheetState extends State<_SignInSheet> {
  SSHClient? _c;
  SSHSession? _s;
  final _out = StringBuffer();
  final _code = TextEditingController();
  String? _url, _error;
  bool _done = false, _sent = false;

  @override
  void initState() {
    super.initState();
    _start();
  }

  @override
  void dispose() {
    _s?.close();
    _c?.close();
    _code.dispose();
    super.dispose();
  }

  Future<void> _start() async {
    try {
      final r = widget.row;
      _c = await sshOpen(r.host, r.port, knownHostKey: r.hostKey);
      // Claude Code's own sign-in, in a terminal of its own on the server (wide, so its long link stays on one line)
      _s = await _c!.execute(r'sh -lc '"'"r'C=$(command -v claude || echo "$HOME/.local/bin/claude"); exec "$C" auth login'"'",
          pty: const SSHPtyConfig(width: 1000, height: 40));
      _s!.stdout.cast<List<int>>().transform(utf8.decoder).listen(_saw, onError: (Object _) {});
      _s!.stderr.cast<List<int>>().transform(utf8.decoder).listen(_saw, onError: (Object _) {});
      unawaited(_s!.done.then((_) {
        if (!mounted) return;
        setState(() => _done = true);
        Navigator.of(context).pop(true);
      }));
    } catch (e) {
      if (mounted) setState(() => _error = e is SshError ? e.message : '$e');
    }
  }

  void _saw(String chunk) {
    final clean = chunk.replaceAll(_ansi, '').replaceAll('\r', '');
    _out.write(clean);
    final all = _out.toString();
    final links = _link.allMatches(all).map((m) => m.group(0)!).where((u) => u.contains('oauth') || u.contains('claude.ai') || u.contains('anthropic.com'));
    if (mounted) setState(() => _url = links.isEmpty ? _url : links.last);
  }

  void _send() {
    final code = _code.text.trim();
    if (code.isEmpty || _s == null) return;
    _s!.stdin.add(Uint8List.fromList(utf8.encode('$code\r')));
    _code.clear();
    setState(() => _sent = true);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final text = _out.toString().trim();
    final tail = text.length > 1500 ? text.substring(text.length - 1500) : text;
    return ListView(
      padding: const EdgeInsets.fromLTRB(20, 4, 20, 28),
      children: [
        Text(t('Claude Code\'s own sign-in runs on {}, down this phone\'s own line to it. Sign in with your own Claude account; AFH never sees it.', widget.row.name),
            style: T.sub.copyWith(color: p.text2, height: 1.55)),
        const SizedBox(height: 16),
        if (_error != null)
          Note(_error!, icon: LucideIcons.triangleAlert, color: p.bad)
        else if (_url == null && !_done)
          Row(children: [const Busy(size: 14), const SizedBox(width: 10), Text(t('Starting Claude Code there…'), style: T.sub.copyWith(color: p.text2))])
        else ...[
          Btn(t('1. Open the sign-in page'), icon: LucideIcons.externalLink, onTap: _url == null ? null : () => launchUrl(Uri.parse(_url!), mode: LaunchMode.externalApplication)),
          const SizedBox(height: 14),
          Text(t('2. After you sign in, the page shows a code. Paste it here:'), style: T.sub.copyWith(color: p.text2)),
          const SizedBox(height: 8),
          Field(_code, hint: t('Code from the sign-in page'), icon: LucideIcons.keyRound, onDone: _send),
          const SizedBox(height: 10),
          Btn(_sent ? t('Sent. Waiting for Claude Code…') : t('3. Send the code'), kind: Kind.soft, busy: _sent && !_done, onTap: _send),
        ],
        if (tail.isNotEmpty) ...[
          const SizedBox(height: 18),
          Panel(child: Text(tail, style: T.code.copyWith(color: p.text3, fontSize: 11.5))),
        ],
      ],
    );
  }
}

// ---- bringing Claude Code sessions into AFH on that computer --------------------------------------------------------

class ClaudeSessionsSheet extends StatefulWidget {
  const ClaudeSessionsSheet(this.place, {super.key});
  final ClaudePlace place;
  @override
  State<ClaudeSessionsSheet> createState() => _ClaudeSessionsSheetState();
}

class _ClaudeSessionsSheetState extends State<ClaudeSessionsSheet> {
  List<Map<String, dynamic>>? _all;
  final _picked = <String>{};
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final r = asMap(await widget.place.pc.call('GET', '/api/claude-code/sessions', timeout: const Duration(minutes: 2)));
      if (mounted) setState(() => _all = [for (final x in (r['sessions'] as List? ?? const [])) asMap(x)]);
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _import() async {
    if (_picked.isEmpty || _busy) return;
    setState(() => _busy = true);
    try {
      final r = asMap(await widget.place.pc.call('POST', '/api/claude-code/import', body: {'ids': [..._picked]}, timeout: const Duration(minutes: 10)));
      final done = [for (final x in (r['imported'] as List? ?? const [])) asMap(x)];
      final failed = (r['failed'] as List? ?? const []).length;
      if (!mounted) return;
      toast(context, failed > 0 ? t('{} imported, {} not', done.length, failed) : t('{} imported', done.length));
      final h = Hubs.i.of(widget.place.pc.computer.id);
      Navigator.of(context).pop();
      if (done.isNotEmpty && h != null && widget.place.line == null) openThread(context, h, '${done.first['thread']}');
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final all = _all;
    if (_error != null) return Padding(padding: const EdgeInsets.all(20), child: Note(_error!, icon: LucideIcons.triangleAlert, color: p.bad));
    if (all == null) return const Padding(padding: EdgeInsets.all(40), child: Center(child: Busy(size: 18)));
    if (all.isEmpty) return Empty(LucideIcons.inbox, t('No Claude Code sessions there yet'), '');
    final free = [for (final s in all) if (s['thread'] == null) '${s['id']}'];
    final every = free.isNotEmpty && free.every(_picked.contains);
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 10),
          child: Row(children: [
            Expanded(child: Text(t('Pick the sessions to carry on in AFH. Each one opens as a thread in its folder and goes on in the same Claude Code session.'),
                style: T.small.copyWith(color: p.text2, height: 1.5))),
            const SizedBox(width: 10),
            Pill(every ? t('None') : t('All'), dense: true, onTap: () => setState(() => every ? _picked.clear() : _picked.addAll(free))),
          ]),
        ),
        Expanded(
          child: ListView(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            children: [
              for (final s in all)
                Tile(
                  '${s['title'] ?? s['id']}',
                  sub: [
                    '${s['directory'] ?? ''}'.split(RegExp(r'[\\/]')).where((x) => x.isNotEmpty).lastOrNull ?? '',
                    s['app'] == 'desktop' ? t('Claude app') : (s['app'] == 'terminal' ? t('Terminal') : ''),
                    if (s['thread'] != null) t('Already in AFH'),
                    if (s['exists'] == false) t('Folder gone'),
                  ].where((x) => x.isNotEmpty).join(' · '),
                  lead: Square(_picked.contains('${s['id']}') ? LucideIcons.circleCheck : LucideIcons.circle, color: _picked.contains('${s['id']}') ? p.accent : null),
                  onTap: s['thread'] != null ? null : () => setState(() => _picked.contains('${s['id']}') ? _picked.remove('${s['id']}') : _picked.add('${s['id']}')),
                ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 10, 20, 20),
          child: Btn(_picked.length > 1 ? t('Import {} sessions', _picked.length) : t('Import'), busy: _busy, onTap: _picked.isEmpty ? null : _import),
        ),
      ],
    );
  }
}
