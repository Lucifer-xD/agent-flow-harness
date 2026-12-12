// Antigravity on the phone. Antigravity, Google's own agent app, runs on one of the user's computers with AFH, signed
// in there with the user's own Google account; the phone then uses its models in that computer's threads, like any
// other model. From here: see whether it is installed and signed in there, open its window there to sign in, turn it
// on, and see what the plan has left.
//
// The sign-in never goes through AFH: it happens in Antigravity's own window on that computer, on Google's own page.
import 'dart:async';

import 'package:flutter/material.dart';

import '../core/l10n.dart';
import '../core/line.dart';
import '../core/relay.dart';
import '../ui/badge.dart';
import '../ui/zero.dart';
import 'claude_code.dart' show ClaudePlace, claudePlaces;

const _download = 'https://antigravity.google/download';

class AntigravityAppScreen extends StatefulWidget {
  const AntigravityAppScreen({super.key});
  @override
  State<AntigravityAppScreen> createState() => _AntigravityAppScreenState();
}

class _AntigravityAppScreenState extends State<AntigravityAppScreen> {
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
    // Antigravity is a desktop app: computers of the account only, not servers on the phone's own line
    setState(() => _places = [for (final x in claudePlaces()) if (x.line == null) x]);
    await Future.wait(_places.map(_check));
  }

  Future<void> _check(ClaudePlace x) async {
    try {
      x.status = asMap(await x.pc.get('/api/antigravity-app/status'));
      x.error = null;
    } on ApiError catch (e) {
      x.error = e.status == 404 ? t('This AFH is too old for Antigravity. Update it first.') : e.message;
    } catch (e) {
      x.error = '$e';
    }
    x.loading = false;
    if (mounted) setState(() {});
  }

  void _watch(ClaudePlace x, bool Function(Map<String, dynamic>) done) {
    _poll?.cancel();
    var n = 0;
    _poll = Timer.periodic(const Duration(seconds: 3), (tm) async {
      if (++n > 200) return tm.cancel();
      await _check(x);
      if (x.status != null && done(x.status!)) tm.cancel();
    });
  }

  Future<void> _do(ClaudePlace x, Future<void> Function() fn) async {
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

  Future<void> _open(ClaudePlace x) => _do(x, () async {
    final r = asMap(await x.pc.post('/api/antigravity-app/open'));
    if (!mounted) return;
    if (r['window'] == true) {
      toast(context, t("Antigravity's window opened on {}. Sign in there with your own Google account.", x.name));
      _watch(x, (s) => s['signedIn'] == true);
    } else {
      toast(context, t("Couldn't open Antigravity on {}. Open it there yourself.", x.name), bad: true);
    }
  });

  Future<void> _connect(ClaudePlace x) => _do(x, () async {
    await x.pc.call('POST', '/api/antigravity-app/connect', body: const {}, timeout: const Duration(minutes: 2));
    await _check(x);
    if (mounted) toast(context, t('Antigravity is ready on {}. Pick it in the model list of that computer\'s threads.', x.name));
  });

  @override
  Widget build(BuildContext context) {
    return AppPage(
      title: t('Antigravity app'),
      sub: t('Your Google AI plan, through Google\'s own Antigravity on one of your computers.'),
      onRefresh: _load,
      slivers: [
        pad([
          Note(t('Antigravity can\'t run on a phone. It runs on a computer with AFH, signed in there with your own Google account. Then its models show in the model list of that computer\'s threads here.'),
              icon: LucideIcons.info),
          if (_places.isEmpty)
            Empty(LucideIcons.monitor, t('No computer yet'), t('Install AFH on your computer and sign in with the same AFH account.'))
          else
            Group(title: t('Your computers'), children: [for (final x in _places) _row(x)]),
        ]),
      ],
    );
  }

  Widget _row(ClaudePlace x) {
    final p = context.p;
    final s = x.status ?? const {};
    final busy = _busy.contains(x.name);
    final quota = '${s['quotaLine'] ?? ''}';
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
      sub = t('Antigravity is not installed there. Get it on that computer from Google\'s own page.');
      trail = Pill(t('Copy link'), dense: true, onTap: () => copyText(context, _download, t('Copied')));
    } else if (s['signedIn'] != true) {
      sub = t('Installed · not signed in');
      trail = busy ? const Busy(size: 14) : Pill(t('Sign in'), dense: true, onTap: () => _open(x));
    } else if (s['connected'] != true) {
      sub = [t('Signed in'), if (quota.isNotEmpty) quota].join(' · ');
      trail = busy ? const Busy(size: 14) : Pill(t('Use it'), dense: true, onTap: () => _connect(x));
    } else {
      sub = [t('Ready'), if (quota.isNotEmpty) quota, if ('${s['version'] ?? ''}'.isNotEmpty) 'Antigravity ${s['version']}'].join(' · ');
      trail = Dot(p.good);
      tap = () => _more(x);
    }
    return Tile(x.name, sub: sub, subMax: 3, lead: const LogoBox('antigravity', name: 'Antigravity'), trail: trail, arrow: tap != null, onTap: tap);
  }

  Future<void> _more(ClaudePlace x) => actions(context, [
    Act(t('Open Antigravity there'), LucideIcons.externalLink, () => _open(x)),
    Act(t('Look again'), LucideIcons.refreshCw, () => _check(x)),
  ], title: x.name);
}
