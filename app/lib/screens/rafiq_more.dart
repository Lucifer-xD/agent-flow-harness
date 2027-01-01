// Rafiq with no computer at all (its own line from this phone to the user's server), Sync, and how it lives with
// the user (AFH 1.55): rules, quiet hours, the morning brief, its chat memory, the health of its computer, starting over.
import 'dart:async';

import 'package:flutter/material.dart';

import '../core/l10n.dart';
import '../core/line.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';
import 'account.dart';
import 'claude_setup.dart';
import 'rafiq.dart';
import 'rafiq_original.dart';

void _oops(BuildContext context, Object e) => toast(context, e is ApiError ? e.message : '$e', bad: true);

// ---- putting it on a server from the phone ----------------------------------------------------------------

Future<void> openRafiqServer(BuildContext context, Color accent, {bool connect = false}) => sheet<void>(
  context,
  (ctx) => Look(pal: ctx.p.withAccent(rafiqInk(accent, ctx.p)), child: _ServerSheet(connect: connect)),
  full: true,
  title: connect ? t('Connect to {} on a server', Rafiq.i.name) : t('Put {} on your server', Rafiq.i.name),
);

class _ServerSheet extends StatefulWidget {
  const _ServerSheet({required this.connect});
  final bool connect;
  @override
  State<_ServerSheet> createState() => _ServerSheetState();
}

class _ServerSheetState extends State<_ServerSheet> {
  final _host = TextEditingController(), _port = TextEditingController(), _pw = TextEditingController(), _name = TextEditingController();
  bool _claude = false; // also set up the Claude subscription there, right after
  LineRow? _there; // it is installed: what is left is Claude's sign-in

  @override
  void dispose() {
    for (final c in [_host, _port, _pw, _name]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _go() async {
    var host = _host.text.trim();
    if (!RegExp(r'^([A-Za-z0-9._-]{1,64}@)?[A-Za-z0-9][A-Za-z0-9.:-]{0,252}$').hasMatch(host)) {
      toast(context, t('Write it as user@address, like root@203.0.113.7'), bad: true);
      return;
    }
    if (!host.contains('@')) host = 'root@$host';
    final port = int.tryParse(_port.text.trim()) ?? 22;
    final name = _name.text.trim().isEmpty ? host.split('@').last : _name.text.trim();
    final pw = _pw.text;
    _pw.clear(); // used once, kept nowhere
    FocusScope.of(context).unfocus();
    final row = await ServerSetup.i.run(host: host, port: port, password: pw, name: name, connect: widget.connect);
    if (!mounted || row == null) return;
    await Rafiq.i.useLine(row);
    if (!mounted) return;
    toast(context, t('{} lives on {} now', Rafiq.i.name, row.name), icon: LucideIcons.check);
    if (_claude && !widget.connect) {
      setState(() => _there = row); // the same sheet goes on with Claude's sign-in
      return;
    }
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: ServerSetup.i,
    builder: (context, _) {
      final p = context.p;
      final job = ServerSetup.i;
      final r = Rafiq.i;
      final there = _there;
      if (there != null) {
        return ListView(
          padding: EdgeInsets.fromLTRB(gutter, 4, gutter, 24 + MediaQuery.paddingOf(context).bottom),
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          children: [
            Text(t('{} is on {}. Now your Claude plan there: three short steps.', r.name, there.name), style: T.small.copyWith(color: p.text2)),
            const SizedBox(height: 14),
            ClaudeSetup(LinePc(there), name: there.name),
            const SizedBox(height: 8),
            Btn(t('Done'), kind: Kind.soft, onTap: () => Navigator.of(context).pop()),
          ],
        );
      }
      return ListView(
        padding: EdgeInsets.fromLTRB(gutter, 4, gutter, 24 + MediaQuery.paddingOf(context).bottom),
        children: [
          Text(
            widget.connect
                ? t('{} is already on that server (put there from AFH on a computer, or from another phone). This phone gets a line of its own to it.', r.name)
                : t('{} lives on your server, always on, and this phone talks to it straight over SSH. No computer and no AFH account needed.', r.name),
            style: T.small.copyWith(color: p.text2),
          ),
          const SizedBox(height: 16),
          Field(_host, label: t('Server'), hint: 'root@203.0.113.7', icon: LucideIcons.server, type: TextInputType.url, code: true),
          const SizedBox(height: 10),
          Row(
            children: [
              SizedBox(width: 110, child: Field(_port, label: t('Port'), hint: '22', type: TextInputType.number, code: true)),
              const SizedBox(width: 10),
              Expanded(child: Field(_name, label: t('Its name here'), hint: t('My server'))),
            ],
          ),
          const SizedBox(height: 10),
          Field(_pw, label: t('Password'), hint: t('Only if the server asks for one'), icon: LucideIcons.keyRound, secret: true, onDone: _go),
          const SizedBox(height: 8),
          Text(
            t('The password is used once, to let this phone in with its own key. It is not kept anywhere. Root, or a user with passwordless sudo. Ubuntu or Debian, 1 GB of memory or more.'),
            style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400),
          ),
          if (!widget.connect) ...[
            const SizedBox(height: 12),
            Group(
              children: [
                ToggleTile(
                  t('Set up my Claude plan there too'),
                  _claude,
                  (v) => setState(() => _claude = v),
                  icon: LucideIcons.sparkles,
                  sub: t('Right after the install: Anthropic\'s Claude Code goes on the server and you sign in from here with a link and a code.'),
                ),
              ],
            ),
          ],
          const SizedBox(height: 16),
          Btn(widget.connect ? t('Connect') : t('Put it there'), icon: widget.connect ? LucideIcons.link : LucideIcons.serverCog, busy: job.running, onTap: job.running ? null : _go),
          if (job.steps.isNotEmpty) ...[
            const SizedBox(height: 18),
            for (final (i, s) in job.steps.indexed)
              Rise(
                i,
                child: Padding(
                  padding: const EdgeInsets.only(bottom: 9),
                  child: Row(
                    children: [
                      SizedBox(
                        width: 20,
                        height: 20,
                        child: i == job.steps.length - 1 && job.running
                            ? CircularProgressIndicator(strokeWidth: 2.2, color: p.accent)
                            : Icon(job.error != null && i == job.steps.length - 1 ? LucideIcons.x : LucideIcons.check, size: 17, color: job.error != null && i == job.steps.length - 1 ? p.bad : p.good),
                      ),
                      const SizedBox(width: 11),
                      Expanded(child: Text(s, style: T.small.copyWith(color: p.text2))),
                    ],
                  ),
                ),
              ),
          ],
          if (job.error != null) ...[const SizedBox(height: 8), Text(job.error!, style: T.small.copyWith(color: p.bad))],
          for (final n in job.notes) Padding(padding: const EdgeInsets.only(top: 6), child: Text(n, style: T.tiny.copyWith(color: p.text3))),
        ],
      );
    },
  );
}

// ---- where it lives, and Sync -------------------------------------------------------------------------------

/// The "Lives on" and "Sync" parts of its settings.
List<Widget> rafiqHomeSections(BuildContext context, Color accent) {
  final p = context.p;
  final r = Rafiq.i;
  final here = r.host?.id;
  final computers = Account.i.sync ? [for (final c in Account.i.computers) if (c.online && c.id != here) c] : <Computer>[];
  final lines = [for (final l in Lines.i.rows) if (l.id != here) l];
  Future<void> forget(String id, String name) async {
    if (!await confirm(context, t('Forget {}?', name), t('{} stays on the server. This phone stops talking to it until you connect again.', r.name), t('Forget'))) return;
    await r.forgetLine(id);
  }

  return [
    Head(t('Lives on')),
    Group(
      note: r.onLine ? t('This phone talks to it straight over SSH: no computer, no AFH account.') : null,
      children: [
        Tile(
          r.host?.name ?? t('Nowhere yet'),
          sub: r.host == null ? t('Put it on a server, or open AFH on a computer') : '${r.onLine ? r.line?.host ?? '' : t('A computer of yours')} · ${r.online ? t('Online') : t('Offline')}',
          lead: Dot(r.online ? accent : p.text3, size: 10),
          trail: r.onLine
              ? IconButton(icon: Icon(LucideIcons.x, size: 18, color: p.text3), tooltip: t('Forget'), onPressed: () => forget(here!, r.host!.name))
              : null,
        ),
        for (final l in lines)
          Tile(l.name, sub: '${l.host} · ${t('Talk to the one there instead')}', icon: LucideIcons.server, onTap: () => r.useLine(l)),
        for (final c in computers) Tile(c.name, sub: t('Talk to the one here instead'), icon: LucideIcons.arrowLeftRight, onTap: () => r.moveTo(c)),
        Tile(t('Put it on a server'), sub: t('From this phone: your server\'s address and password'), icon: LucideIcons.serverCog, arrow: true, onTap: () => openRafiqServer(context, accent)),
        Tile(t('Connect to one already on a server'), icon: LucideIcons.link, arrow: true, onTap: () => openRafiqServer(context, accent, connect: true)),
        if (r.pc != null && r.online)
          Tile(
            t('Claude subscription there'),
            sub: t('Your Pro or Max plan for {}: install, sign in, done', r.name),
            icon: LucideIcons.sparkles,
            arrow: true,
            onTap: () => openClaudeSetup(context, r.pc!, r.host?.name ?? r.name),
          ),
      ],
    ),
    // one account, one Rafiq: nothing to switch here. The account page says what is in sync, and is the one place to turn it off
    Group(
      children: [
        if (Account.i.signedIn)
          Tile(
            Account.i.sync ? t('One {} on all your devices', r.name) : t('Sync is off for your account'),
            sub: Account.i.sync ? t('Your phone and your computers talk to the same one, in the same conversation. Nothing to press.') : t('Each device keeps its own. Turn Sync on in your AFH account.'),
            icon: LucideIcons.refreshCw,
            arrow: true,
            onTap: () => go(context, const AccountScreen()),
          )
        else
          Tile(t('Sign in to have it on all your devices'), sub: t('Optional: {} works without an account', r.name), icon: LucideIcons.userRound, arrow: true, onTap: () => go(context, const SignInScreen())),
      ],
    ),
  ];
}

// ---- how it lives with you ----------------------------------------------------------------------------------

const _rules = [
  ('shell', 'Run commands', 'Commands on its computer'),
  ('files', 'Change files', 'Write, edit and move files'),
  ('web', 'Browse the web', 'Open pages, search, use its browser'),
  ('apps', 'Use your apps', 'Read and work in the apps you connected'),
  ('send', 'Send for you', 'Mail, messages, posts, comments, invites, shares'),
  ('delete', 'Delete things', 'Mail, files, events, anything in your apps'),
  ('money', 'Spend money', 'Buy, pay, order, subscribe'),
  ('computers', 'Use your other computers', 'Hand work to another AFH of yours'),
];
const _ways = ['allow', 'ask', 'block'];
const _caps = [0, 1, 2, 4, 8, 99];
const _drives = ['calm', 'normal', 'high', 'max'];
const _driveSay = {
  'calm': 'Only what you ask, its routines and the check-in',
  'normal': 'Now and then: a find of its own every 8 hours, a follow-up when something is left open',
  'high': 'Often: a find of its own every 4 hours, follow-ups, news from your computers',
  'max': 'As much as is useful: every 2 hours, no daily limit',
};

String _hm(TimeOfDay d) => '${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
TimeOfDay _tod(String s, String fallback) {
  final m = RegExp(r'^(\d{1,2}):(\d{2})$').firstMatch(s) ?? RegExp(r'^(\d{1,2}):(\d{2})$').firstMatch(fallback)!;
  return TimeOfDay(hour: int.parse(m[1]!), minute: int.parse(m[2]!));
}

/// Rules, when it writes first, its chat memory, its computer's health, starting over (AFH 1.55 and later).
List<Widget> rafiqCompanionSections(BuildContext context, Color accent) {
  final r = Rafiq.i;
  if (!r.hasCompanion) return const [];
  final p = context.p;
  final c = r.companion;
  final rules = asMap(c['rules']);
  final quiet = asMap(c['quiet']);
  final brief = '${c['brief'] ?? ''}';
  final memory = '${c['memory'] ?? 'balanced'}';
  final cap = (c['cap'] as num?)?.toInt() ?? 4;
  Future<void> set(J patch) async {
    Tap.tick();
    try {
      await r.setCompanion(patch);
    } catch (e) {
      if (context.mounted) _oops(context, e);
    }
  }

  Future<String?> time(String now, String fallback) async {
    final d = await showTimePicker(context: context, initialTime: _tod(now, fallback));
    return d == null ? null : _hm(d);
  }

  String clock(String hm) => MaterialLocalizations.of(context).formatTimeOfDay(_tod(hm, '08:00'));
  return [
    Head(t('Rules')),
    Group(
      note: t('What {} may do on its own. "Ask" puts a card in the chat and waits for your yes; "Never" stops it.', r.name),
      children: [
        for (final (key, title, sub) in _rules)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 12, 10),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(t(title), style: T.body.copyWith(color: p.text)),
                      Text(t(sub), maxLines: 2, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                    ],
                  ),
                ),
                const SizedBox(width: 10),
                SizedBox(
                  width: 168,
                  child: Seg([t('Allow'), t('Ask'), t('Never')], _ways.indexOf('${rules[key] ?? 'allow'}').clamp(0, 2), (i) => set({'rules': {key: _ways[i]}}), height: 34),
                ),
              ],
            ),
          ),
      ],
    ),
    Head(t('When it writes first')),
    Group(
      children: [
        ToggleTile(t('Quiet hours'), quiet['on'] == true, (v) => set({'quiet': {'on': v}}), icon: LucideIcons.moon, sub: t('What it would tell you on its own waits until they end')),
        if (quiet['on'] == true) ...[
          Tile(t('From'), value: clock('${quiet['from'] ?? '23:00'}'), icon: LucideIcons.clock, onTap: () async {
            final v = await time('${quiet['from'] ?? ''}', '23:00');
            if (v != null) await set({'quiet': {'from': v}});
          }),
          Tile(t('To'), value: clock('${quiet['to'] ?? '08:00'}'), icon: LucideIcons.clock, onTap: () async {
            final v = await time('${quiet['to'] ?? ''}', '08:00');
            if (v != null) await set({'quiet': {'to': v}});
          }),
        ],
        Tile(
          t('At most'),
          sub: t('Check-ins and nudges a day. Your routines and triggers always run.'),
          value: cap == 0 ? t('Never') : cap >= 99 ? t('Any') : '$cap',
          icon: LucideIcons.bell,
          arrow: true,
          onTap: () async {
            final v = await sheet<int>(
              context,
              (ctx) => Padding(
                padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 16 + MediaQuery.paddingOf(ctx).bottom),
                child: Group(children: [for (final n in _caps) Tile(n == 0 ? t('Never') : n >= 99 ? t('Any') : t('{} a day', '$n'), trail: n == cap ? Icon(LucideIcons.check, size: 18, color: ctx.p.accent) : null, onTap: () => Navigator.of(ctx).pop(n))]),
              ),
              title: t('At most'),
            );
            if (v != null) await set({'cap': v});
          },
        ),
        ToggleTile(t('Morning brief'), brief.isNotEmpty, (v) => set({'brief': v ? '08:00' : ''}), icon: LucideIcons.sunrise, sub: t('Your day, what waits, what came in overnight, one thing it can take off your hands')),
        if (brief.isNotEmpty)
          Tile(t('At'), value: clock(brief), icon: LucideIcons.clock, onTap: () async {
            final v = await time(brief, '08:00');
            if (v != null) await set({'brief': v});
          }),
      ],
    ),
    if (r.hasInitiative || c['drive'] != null) ..._initiative(context, r, c, set, time, clock),
    Head(t('Its memory of the chat')),
    Group(
      note: t('{} keeps one conversation forever. When it grows past this size, the oldest part is folded into its own notes (promises, what waits, who is who) and what it learned about you goes to Memory. Nothing is deleted: you still see every message, and the notes open from the line in the chat.', r.name),
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
          child: Seg([t('Short'), t('Balanced'), t('Long')], ['short', 'balanced', 'long'].indexOf(memory).clamp(0, 2), (i) => set({'memory': ['short', 'balanced', 'long'][i]})),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 2, 16, 8),
          child: Text(
            t('Keeps about {} tokens word for word', {'short': '32k', 'balanced': '64k', 'long': '128k'}[memory] ?? '64k'),
            style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400),
          ),
        ),
        Tile(t('Fold older messages now'), icon: LucideIcons.foldVertical, onTap: () async {
          try {
            await r.foldNow();
            if (context.mounted) toast(context, t('Folded into its notes'), icon: LucideIcons.check);
          } catch (e) {
            if (context.mounted) _oops(context, e);
          }
        }),
        ToggleTile(t('Learns about you'), c['learn'] != false, (v) => set({'learn': v}), icon: LucideIcons.brain, sub: t('From your own words only. What it learns by itself stays "not sure" until you say it\'s right.')),
        ToggleTile(t('Quick replies'), c['chips'] != false, (v) => set({'chips': v}), icon: LucideIcons.messageSquareReply, sub: t('Buttons under its message when you\'d likely answer with a few words')),
      ],
    ),
    Head(t('Health of its computer')),
    Group(
      children: [
        _HealthCard(accent: accent),
        ToggleTile(t('Tell me when something is wrong'), c['health'] != false, (v) => set({'health': v}), icon: LucideIcons.heartPulse, sub: t('A full disk, no memory left, its model failing')),
      ],
    ),
    // its browser: a plain Chrome it uses like a person (sites see an ordinary browser), or DevTools (faster, seen as automated)
    if (c['browser'] is Map) ...[
      Head(t('Its browser')),
      Group(
        children: [
          if (asMap(c['browser'])['normal'] == true) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Seg([t('Normal'), t('DevTools')], asMap(c['browser'])['mode'] == 'devtools' ? 1 : 0, (i) => set({'browser': i == 0 ? 'normal' : 'devtools'})),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 2, 16, 12),
              child: Text(
                asMap(c['browser'])['mode'] == 'devtools'
                    ? t('Faster, and it can read a page\'s code, network and storage. Sites can tell the browser is automated, and some refuse it (Google\'s sign-in, Cloudflare\'s checks).')
                    : t('A plain Chrome it uses with the mouse and keyboard, like a person. Sites see an ordinary browser. Slower: it works from what it sees.'),
                style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400),
              ),
            ),
          ] else
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
              child: Text(t('Its browser here is driven over DevTools. The normal browser, which sites see as an ordinary Chrome, runs when {} lives on a server.', r.name), style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
            ),
        ],
      ),
    ],
    Head(t('Start over')),
    Group(
      children: [
        if (r.original != null)
          Tile(
            t('Back to the original'),
            sub: r.notOriginal.isEmpty
                ? t('His name, face, colours and page are as he came. Nothing to put back.')
                : t('His name, face, colours, page and what he kept about them: put any back on its own. Your conversation and what he knows about you stay.'),
            subMax: 4,
            icon: LucideIcons.undo2,
            arrow: r.notOriginal.isNotEmpty,
            onTap: () => openRafiqOriginal(context, accent),
          ),
        Tile(t('Reset its browser'), sub: t('Signs {}\'s browser out of every site and clears its cookies and history.', r.name), subMax: 3, icon: LucideIcons.globe, onTap: () async {
          if (!await confirm(context, t('Reset its browser?'), t('{} is signed out of every site in its browser. Your own browser is not touched.', r.name), t('Reset'))) return;
          try {
            await r.resetBrowser();
            if (context.mounted) toast(context, t('Its browser is new: signed out everywhere'), icon: LucideIcons.check);
          } catch (e) {
            if (context.mounted) _oops(context, e);
          }
        }),
        Tile(
          t('Reset {}', r.name),
          sub: t('Everything it knows goes: the conversation, its memory, name and look, model choice, rules and settings, routines, triggers, Telegram, vault and its browser. What it runs on stays.'),
          subMax: 4,
          icon: LucideIcons.rotateCcw,
          danger: true,
          onTap: () async {
            if (!await confirm(context, t('Start {} over?', r.name), t('It will be there at once, as on its first day. This can\'t be undone.'), t('Start over'), danger: true)) return;
            if (!context.mounted) return;
            final apps = await confirm(context, t('Sign it out of its apps too?'), t('Gmail, Drive and the other apps it was connected to.'), t('Sign out'));
            try {
              await r.resetAll(apps: apps);
              if (context.mounted) {
                toast(context, t('{} starts over', r.name), icon: LucideIcons.check);
                Navigator.of(context).maybePop();
              }
            } catch (e) {
              if (context.mounted) _oops(context, e);
            }
          },
        ),
      ],
    ),
  ];
}

String _issue(J i) => switch ('${i['key']}') {
  'disk' => t('The disk is {}% full.', '${i['value']}'),
  'memory' => t('Memory is {}% used.', '${i['value']}'),
  'load' => t('The processor is busy ({} per core).', '${i['value']}'),
  'model' => t('Its model keeps failing: {}', '${i['value']}'),
  _ => '${i['value']}',
};

class _HealthCard extends StatefulWidget {
  const _HealthCard({required this.accent});
  final Color accent;
  @override
  State<_HealthCard> createState() => _HealthCardState();
}

class _HealthCardState extends State<_HealthCard> {
  J? _h;
  String? _err;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      _h = await Rafiq.i.health();
      _err = null;
    } catch (e) {
      _err = e is ApiError ? e.message : '$e';
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final h = _h;
    Widget bar(String label, String value, num used, String level) {
      final c = level == 'bad' ? p.bad : level == 'warn' ? const Color(0xFFF2B33D) : widget.accent;
      return Padding(
        padding: const EdgeInsets.only(top: 10),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Text(label, style: T.small.copyWith(color: p.text)),
                const SizedBox(width: 8),
                Expanded(child: Text(value, style: T.tiny.copyWith(color: p.text3))),
                Text('${used.round()}%', style: T.tiny.copyWith(color: p.text2)),
              ],
            ),
            const SizedBox(height: 5),
            ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: TweenAnimationBuilder<double>(
                tween: Tween(begin: 0, end: (used / 100).clamp(0, 1).toDouble()),
                duration: const Duration(milliseconds: 900),
                curve: Curves.easeOutCubic,
                builder: (_, v, _) => LinearProgressIndicator(value: v, minHeight: 7, color: c, backgroundColor: p.fill),
              ),
            ),
          ],
        ),
      );
    }

    String level(String key) => '${asList(h?['issues']).where((i) => i['key'] == key).firstOrNull?['level'] ?? 'ok'}';
    final state = '${h?['state'] ?? ''}';
    final disk = asMap(h?['disk']), mem = asMap(h?['memory']);
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 12, 14),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Dot(state == 'bad' ? p.bad : state == 'warn' ? const Color(0xFFF2B33D) : h == null ? p.text3 : p.good, size: 9),
              const SizedBox(width: 9),
              Expanded(
                child: Text(
                  _err ?? (h == null ? t('Looking…') : state == 'bad' ? t('Needs you') : state == 'warn' ? t('Keep an eye on it') : t('All good')),
                  style: T.body.copyWith(color: _err != null ? p.bad : p.text),
                ),
              ),
              IconButton(onPressed: _busy ? null : _load, icon: Icon(LucideIcons.rotateCw, size: 17, color: p.text3), tooltip: t('Look again')),
            ],
          ),
          if (h != null) ...[
            if (disk.isNotEmpty) bar(t('Disk'), t('{} GB free', '${disk['free'] ?? '?'}'), (disk['used'] as num?) ?? 0, level('disk')),
            if (mem.isNotEmpty) bar(t('Memory'), t('{} GB', '${mem['total'] ?? '?'}'), (mem['used'] as num?) ?? 0, level('memory')),
            for (final i in asList(h['issues']))
              if (i['key'] == 'load' || i['key'] == 'model')
                Padding(padding: const EdgeInsets.only(top: 8), child: Text('• ${_issue(i)}', style: T.tiny.copyWith(color: i['level'] == 'bad' ? p.bad : p.text2))),
            if (h['browser'] is String)
              Padding(padding: const EdgeInsets.only(top: 10), child: Text(t('Its browser: {}', h['browser'] == 'on' ? t('open') : t('closed until it needs it')), style: T.tiny.copyWith(color: p.text3))),
          ],
        ],
      ),
    );
  }
}

/// On its own (AFH 1.82): how much, the night review, what it watches, and calls.
List<Widget> _initiative(BuildContext context, Rafiq r, J c, Future<void> Function(J) set, Future<String?> Function(String, String) time, String Function(String) clock) {
  final p = context.p;
  final iv = r.initiative;
  final drive = _drives.contains('${iv['drive'] ?? c['drive']}') ? '${iv['drive'] ?? c['drive']}' : 'high';
  final review = '${c['review'] ?? ''}';
  final took = asMap(iv['took']);
  final plan = [for (final x in (iv['plan'] as List? ?? const [])) '$x'];
  final bad = {for (final i in (iv['issues'] as List? ?? const [])) '${asMap(i)['key']}'.replaceFirst('site:', '')};
  final items = [
    for (final s in (iv['sites'] as List? ?? const [])) (LucideIcons.globe, '$s'),
    for (final s in (iv['repos'] as List? ?? const [])) (LucideIcons.gitBranch, '$s'),
  ];
  return [
    Head(t('On its own')),
    Group(
      note: t('What is safe and can be undone (looking things up, a draft, a picture, code in a new branch) {} does first and brings back done. Sending, paying and deleting still follow the rules above.', r.name),
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
          child: Seg([t('Calm'), t('Normal'), t('High'), t('Max')], _drives.indexOf(drive), (i) => set({'drive': _drives[i]})),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 2, 16, 10),
          child: Text(t(_driveSay[drive]!), style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
        ),
        if ((took['spoke'] as num? ?? 0) > 0)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
            child: Text(t('Of its last {} messages of its own you answered {}. What you let pass, it brings less often.', '${took['spoke']}', '${took['answered'] ?? 0}'),
                style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
          ),
        ToggleTile(t('Night review'), review.isNotEmpty, (v) => set({'review': v ? '23:30' : ''}), icon: LucideIcons.moonStar, sub: t('At the end of the day it writes down what it learned and plans what to offer tomorrow')),
        if (review.isNotEmpty)
          Tile(t('At'), value: clock(review), icon: LucideIcons.clock, onTap: () async {
            final v = await time(review, '23:30');
            if (v != null) await set({'review': v});
          }),
        for (final x in plan) Tile(x, icon: LucideIcons.listTodo, sub: t('Planned for today'), titleMax: 3),
        ToggleTile(t('Watch your sites and repositories'), c['watch'] != false, (v) => set({'watch': v}), icon: LucideIcons.radar,
            sub: t('Every 10 minutes. A site that is down or a run that failed wakes {} to find out why and fix what it safely can. Tell it which ones in the chat.', r.name)),
        if (c['watch'] != false)
          for (final (icon, name) in items)
            Tile(name, icon: icon, trail: bad.contains(name) ? Icon(LucideIcons.triangleAlert, size: 18, color: p.bad) : null, sub: bad.contains(name) ? t('Not answering now') : null),
        ToggleTile(t("Calls when it can't wait"), c['call'] != false, (v) => set({'call': v}), icon: LucideIcons.phoneCall,
            sub: t('Your site down, a deadline, someone who needs you now: it rings this window and your phones. Twice a day at most.')),
      ],
    ),
  ];
}
