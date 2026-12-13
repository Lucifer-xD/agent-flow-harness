// The Claude subscription on one of the user's machines, set up from the phone a step at a time: Anthropic's own
// installer, Claude Code's own sign-in, then the plan's models in AFH there. On a machine with a screen the sign-in
// opens in Claude Code's own window on it. On one without (a server) AFH there runs the same sign-in, this page shows
// its link, and the code its page gives goes back to Claude Code on that machine and nowhere else.
// Data: POST /api/claude-code/setup (engine/claudecode.py setup).
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/l10n.dart';
import '../core/relay.dart';
import '../ui/zero.dart';

class ClaudeSetup extends StatefulWidget {
  const ClaudeSetup(this.pc, {super.key, required this.name, this.onReady, this.first});
  final Pc pc;
  final String name;
  final VoidCallback? onReady;

  /// What the machine answered already (a picture test gives it); null looks by itself.
  final J? first;
  @override
  State<ClaudeSetup> createState() => _ClaudeSetupState();
}

class _ClaudeSetupState extends State<ClaudeSetup> {
  final _code = TextEditingController();
  J? _st;
  String? _error;
  String _busy = '';
  Timer? _timer;
  bool _told = false;

  @override
  void initState() {
    super.initState();
    _st = widget.first;
    if (_st == null) _run({'op': 'status'}, 'look');
  }

  @override
  void dispose() {
    _timer?.cancel();
    _code.dispose();
    super.dispose();
  }

  Future<void> _run(J body, String label) async {
    if (_busy.isNotEmpty) return;
    setState(() {
      _busy = label;
      _error = null;
    });
    try {
      _st = asMap(await widget.pc.call('POST', '/api/claude-code/setup', body: body, timeout: const Duration(minutes: 2)));
    } on ApiError catch (e) {
      _error = e.status == 404 ? t('AFH on {} is too old for this. Update it first.', widget.name) : e.message;
    } catch (e) {
      _error = '$e';
    }
    if (!mounted) return;
    setState(() => _busy = '');
    _plan();
  }

  /// While something is under way there, look again by itself.
  void _plan() {
    _timer?.cancel();
    final st = _st;
    if (st == null || !mounted) return;
    final lg = '${asMap(st['login'])['state'] ?? ''}';
    final fast = st['installing'] == true || st['window'] == true || lg == 'starting' || lg == 'checking';
    final slow = lg == 'link' || (st['installed'] == true && st['signedIn'] != true && lg.isEmpty);
    if (st['signedIn'] == true && st['connected'] == true && !_told) {
      _told = true;
      widget.onReady?.call();
    }
    if (!fast && !slow) return;
    _timer = Timer(Duration(milliseconds: fast ? 1500 : 4000), () async {
      if (!mounted) return;
      if (_busy.isEmpty) {
        try {
          final got = asMap(await widget.pc.call('POST', '/api/claude-code/setup', body: const {'op': 'status'}));
          if (mounted) setState(() => _st = got);
        } catch (_) {} // the next look
      }
      _plan();
    });
  }

  void _send() {
    final code = _code.text.trim();
    if (code.isEmpty) return;
    _code.clear(); // it leaves the page as soon as it is sent
    FocusScope.of(context).unfocus();
    _run({'op': 'code', 'code': code}, 'code');
  }

  Widget _wait(String text) => Row(
    children: [
      const Busy(size: 14),
      const SizedBox(width: 10),
      Expanded(child: Text(text, style: T.small.copyWith(color: context.p.text2))),
    ],
  );

  Widget _step(int n, String title, bool done, [List<Widget> more = const []]) {
    final p = context.p;
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(22)),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 26,
            height: 26,
            alignment: Alignment.center,
            decoration: BoxDecoration(color: done ? p.good.withValues(alpha: .16) : p.fill, shape: BoxShape.circle),
            child: done ? Icon(LucideIcons.check, size: 15, color: p.good) : Text('$n', style: T.small.copyWith(color: p.text2, fontWeight: FontWeight.w600)),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Padding(padding: const EdgeInsets.only(top: 3), child: Text(title, style: T.h3.copyWith(color: done ? p.text2 : p.text))),
                for (final w in more) Padding(padding: const EdgeInsets.only(top: 10), child: w),
              ],
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final st = _st;
    final name = widget.name;
    Widget sub(String s) => Text(s, style: T.small.copyWith(color: p.text2, height: 1.5));
    Widget bad(String s) => Text(s, style: T.small.copyWith(color: p.bad, height: 1.45));
    if (st == null) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (_error == null) _wait(t('Looking at {}…', name)) else ...[bad(_error!), const SizedBox(height: 12), Btn(t('Try again'), kind: Kind.soft, onTap: () => _run({'op': 'status'}, 'look'))],
        ],
      );
    }
    final installed = st['installed'] == true, signed = installed && st['signedIn'] == true, ready = signed && st['connected'] == true;
    final lg = asMap(st['login']);
    final state = '${lg['state'] ?? ''}', url = '${lg['url'] ?? ''}', said = '${lg['error'] ?? ''}';
    final plan = '${st['plan'] ?? ''}', version = '${st['version'] ?? ''}';

    final one = installed
        ? _step(1, [t('Claude Code is on {}', name), if (version.isNotEmpty) version].join(' · '), true)
        : _step(1, t('Put Claude Code on {}', name), false, [
            sub(t("Anthropic's own installer, straight from claude.ai. Nothing is changed in it.")),
            if (st['installing'] == true || _busy == 'install') _wait(t('Installing Claude Code. A minute or two…')) else Btn(t('Install Claude Code'), icon: LucideIcons.download, onTap: () => _run({'op': 'install'}, 'install')),
            if ('${st['installError'] ?? ''}'.isNotEmpty) bad('${st['installError']}'),
          ]);

    final Widget two;
    if (signed) {
      two = _step(2, [t('Signed in'), if (plan.isNotEmpty) plan].join(' · '), true, [if (st['subscription'] == false) sub(t('Signed in with an API key: your Console account pays, not a plan.'))]);
    } else if (!installed) {
      two = _step(2, t('Sign in to Claude'), false);
    } else if (state == 'link' || state == 'checking') {
      two = _step(2, t('Sign in to Claude'), false, [
        sub(t('Open Claude\'s sign-in page and sign in with your own account. The page then shows a code.')),
        Btn(t('Open the sign-in page'), icon: LucideIcons.externalLink, onTap: url.isEmpty ? null : () => launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication)),
        Align(alignment: AlignmentDirectional.centerStart, child: Pill(t('Copy the link instead'), icon: LucideIcons.copy, dense: true, onTap: () => copyText(context, url, t('Link copied')))),
        Field(_code, hint: t('Paste the code here'), icon: LucideIcons.keyRound, code: true, onDone: _send),
        if (state == 'checking' || _busy == 'code') _wait(t('Claude Code is checking the code…')) else Btn(t('Finish'), kind: Kind.soft, onTap: _send),
        if (said.isNotEmpty) bad(said),
        Text(t('The code goes to Claude Code on {} and nowhere else. AFH doesn\'t keep it.', name), style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400, height: 1.45)),
      ]);
    } else if (state == 'starting' || _busy == 'start') {
      two = _step(2, t('Sign in to Claude'), false, [_wait(t('Starting Claude Code\'s sign-in…'))]);
    } else if (st['window'] == true) {
      two = _step(2, t('Sign in to Claude'), false, [_wait(t('Claude Code\'s sign-in opened on {}. Finish it there; this goes on by itself.', name))]);
    } else {
      two = _step(2, t('Sign in to Claude'), false, [
        sub(st['headless'] == true ? t('You get a link to Claude\'s own sign-in page, and bring back the code it shows.') : t('Claude Code\'s own sign-in opens on {}, on its screen.', name)),
        if (state == 'failed' && said.isNotEmpty) bad(said),
        Btn(state == 'failed' ? t('Start again') : t('Sign in'), icon: LucideIcons.logIn, onTap: () => _run({'op': 'start'}, 'start')),
      ]);
    }

    final three = ready
        ? _step(3, t('Claude is in the model list of {}', name), true)
        : _step(3, t('Add the Claude models'), false, [
            if (signed) (_busy == 'connect' ? _wait(t('Adding the Claude models…')) : Btn(t('Add them'), icon: LucideIcons.check, onTap: () => _run({'op': 'connect'}, 'connect'))),
          ]);

    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [one, two, three, if (_error != null) bad(_error!)]);
  }
}

/// The set-up in a sheet of its own.
Future<void> openClaudeSetup(BuildContext context, Pc pc, String name, {VoidCallback? onReady}) => sheet<void>(
  context,
  full: true,
  title: t('Claude on {}', name),
  (c) => ListView(
    padding: EdgeInsets.fromLTRB(gutter, 4, gutter, 24 + MediaQuery.paddingOf(c).bottom),
    keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
    children: [
      Text(
        t('Your Pro or Max plan, through Anthropic\'s own Claude Code on {}. You sign in on Anthropic\'s page with your own account; every message is billed to your own plan.', name),
        style: T.small.copyWith(color: c.p.text2, height: 1.5),
      ),
      const SizedBox(height: 14),
      ClaudeSetup(pc, name: name, onReady: onReady),
    ],
  ),
);
