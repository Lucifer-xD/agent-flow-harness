// The Claude subscription on the phone. Claude Code, Anthropic's own program, can't run on a phone, so it runs on one
// of the user's computers or servers with AFH, signed in there with the user's own Claude account; the phone then uses
// Claude in that computer's threads, like any of its models. From here: set it up there a step at a time
// (claude_setup.dart: install, sign in, turn it on), and bring its earlier sessions into AFH.
import 'dart:async';

import 'package:flutter/material.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/line.dart';
import '../core/relay.dart';
import '../ui/zero.dart';
import 'claude_setup.dart';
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

  @override
  void initState() {
    super.initState();
    _load();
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

  /// Everything left to do there, in one sheet: install, sign in (a link and a code where there is no screen), turn on.
  Future<void> _setUp(ClaudePlace x) async {
    await openClaudeSetup(context, x.pc, x.name, onReady: () {
      if (mounted) toast(context, t('Claude is ready on {}', x.name));
    });
    if (mounted) await _check(x);
  }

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
    final String sub;
    Widget? trail;
    VoidCallback? tap = () => _setUp(x);
    if (x.loading) {
      sub = t('Looking…');
      trail = const Busy(size: 14);
      tap = null;
    } else if (x.error != null) {
      sub = x.error!;
      trail = Pill(t('Try again'), dense: true, onTap: () => _check(x));
      tap = null;
    } else if (s['installed'] != true) {
      sub = t('Claude Code is not installed there');
      trail = Pill(t('Set up'), dense: true, onTap: tap);
    } else if (s['signedIn'] != true) {
      sub = t('Installed · not signed in');
      trail = Pill(t('Sign in'), dense: true, onTap: tap);
    } else if (s['connected'] != true) {
      sub = [t('Signed in'), if ('${s['plan'] ?? ''}'.isNotEmpty) '${s['plan']}'].join(' · ');
      trail = Pill(t('Use it'), dense: true, onTap: tap);
    } else {
      sub = [t('Ready'), if ('${s['plan'] ?? ''}'.isNotEmpty) '${s['plan']}', if ('${s['version'] ?? ''}'.isNotEmpty) 'Claude Code ${s['version']}'].join(' · ');
      trail = Dot(p.good);
      tap = () => _more(x);
    }
    return Tile(x.name, sub: sub, subMax: 3, lead: Square(x.line != null ? LucideIcons.server : LucideIcons.monitor), trail: trail, arrow: tap != null, onTap: tap);
  }

  Future<void> _more(ClaudePlace x) => actions(context, [
    Act(t('Sign in again'), LucideIcons.logIn, () => _setUp(x)),
    Act(t('Bring Claude Code sessions'), LucideIcons.download, () => sheet<void>(context, (c) => ClaudeSessionsSheet(x), full: true, title: t('Claude Code sessions'))),
    Act(t('Look again'), LucideIcons.refreshCw, () => _check(x)),
  ], title: x.name);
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
