// Rafiq's chat, design A "The Office": he works like a person you employ. When he hands work to an AFH session he
// says one line and goes out to do it: a strip under his face says where he went and for how long, the chat marks
// when he left and when he came back, and his report carries the session itself, to open it or carry it on at your
// other computer. Every piece moves in: the strip drops down with a light running along it, the marks draw their
// lines out from the middle, the card rises with its buttons one after the other, and a move fills its button.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_animate/flutter_animate.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/duo.dart';
import '../ui/motion.dart';
import '../ui/usage.dart';
import 'rafiq.dart';
import 'thread.dart';

/// The colour of "out at work".
const officeAmber = Color(0xFFF4A23B);

/// Where the session of a job is, to open it: his own machine, or one of your computers on the account. A computer
/// he reaches down its line from his server is not on the phone: null.
Hub? jobHub(J j) => switch ('${j['via']}') {
  'self' => rafiqHub(),
  'line' => null,
  _ => Hubs.i.of('${j['computer']}'),
};

String jobWhere(J j) => '${j['via']}' == 'self' ? (Rafiq.i.host?.name ?? t('its server')) : '${j['name'] ?? ''}';

IconData _whereIcon(J j) => '${j['via']}' == 'self' ? LucideIcons.server : LucideIcons.monitor;

String _elapsed(int fromMs) {
  final s = ((DateTime.now().millisecondsSinceEpoch - fromMs) / 1000).floor().clamp(0, 359999);
  String two(int n) => n.toString().padLeft(2, '0');
  return s >= 3600 ? '${s ~/ 3600}:${two(s % 3600 ~/ 60)}:${two(s % 60)}' : '${two(s ~/ 60)}:${two(s % 60)}';
}

/// Under his face while he is out at work: what on, where, and for how long. Tap it to watch the session.
class WorkStrip extends StatelessWidget {
  const WorkStrip({super.key});

  @override
  Widget build(BuildContext context) {
    final out = Rafiq.i.outJobs;
    return AnimatedSize(
      duration: slow,
      curve: Curves.easeOutCubic,
      alignment: Alignment.topCenter,
      child: out.isEmpty ? const SizedBox(width: double.infinity) : _Strip(out.last, more: out.length - 1, key: ValueKey('strip${out.last['id']}')),
    );
  }
}

class _Strip extends StatefulWidget {
  const _Strip(this.job, {super.key, this.more = 0});
  final J job;
  final int more;
  @override
  State<_Strip> createState() => _StripState();
}

class _StripState extends State<_Strip> with SingleTickerProviderStateMixin {
  // a light runs along its edge only while it is there (it is there only while he works)
  late final _run = AnimationController(vsync: this, duration: const Duration(milliseconds: 2400))..repeat();
  late final Timer _tick = Timer.periodic(const Duration(seconds: 1), (_) => mounted ? setState(() {}) : null);

  @override
  void initState() {
    super.initState();
    _tick;
  }

  @override
  void dispose() {
    _tick.cancel();
    _run.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final j = widget.job;
    final sent = (j['sent'] as num?)?.toInt() ?? DateTime.now().millisecondsSinceEpoch;
    final ink = p.dark ? officeAmber : const Color(0xFFB4650F);
    final calm = calmOf(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(14, 0, 14, 6),
      child: Press(
        scale: .98,
        onTap: () {
          final h = jobHub(j);
          if (h == null) return toast(context, t('Open it from that computer'));
          openThread(context, h, '${j['id']}');
        },
        child: ClipRRect(
          borderRadius: BorderRadius.circular(14),
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: officeAmber.withValues(alpha: p.dark ? .13 : .16),
              border: Border.all(color: officeAmber.withValues(alpha: .32)),
              borderRadius: BorderRadius.circular(14),
            ),
            child: Stack(
              children: [
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
                  child: Row(
                    children: [
                      Icon(_whereIcon(j), size: 17, color: ink)
                          .animate(onPlay: (c) => calm ? null : c.repeat(reverse: true))
                          .scaleXY(begin: 1, end: 1.12, duration: 900.ms, curve: Curves.easeInOut),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text.rich(
                              TextSpan(children: [
                                TextSpan(text: t('Out working'), style: TextStyle(fontWeight: FontWeight.w700, color: ink)),
                                TextSpan(text: '  ${'${j['title'] ?? ''}'}', style: TextStyle(color: p.text)),
                              ]),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: T.small,
                            ),
                            Text(
                              widget.more > 0 ? '${t('on {}', jobWhere(j))} · +${widget.more}' : t('on {}', jobWhere(j)),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: T.tiny.copyWith(color: p.text3),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 8),
                      Text(_elapsed(sent), style: T.small.copyWith(color: ink, fontFeatures: const [FontFeature.tabularFigures()], fontWeight: FontWeight.w600)),
                    ],
                  ),
                ),
                if (!calm)
                  Positioned(
                    left: 0,
                    right: 0,
                    bottom: 0,
                    height: 2,
                    child: AnimatedBuilder(
                      animation: _run,
                      builder: (_, _) => FractionalTranslation(
                        translation: Offset(_run.value * 2 - 1, 0),
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            gradient: LinearGradient(colors: [officeAmber.withValues(alpha: 0), officeAmber, officeAmber.withValues(alpha: 0)]),
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    ).animate().fadeIn(duration: 260.ms).slideY(begin: -.5, end: 0, duration: 460.ms, curve: Curves.easeOutBack);
  }
}

/// In the chat: when he left to work on something, and when he came back. The lines draw out from the words.
class GapLine extends StatelessWidget {
  const GapLine(this.text, {super.key, required this.color, this.icon});
  final String text;
  final Color color;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 12, horizontal: gutter),
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: calmOf(context) ? 1 : 0, end: 1),
        duration: const Duration(milliseconds: 700),
        curve: Curves.easeOutCubic,
        builder: (_, v, _) => Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Container(width: 52 * v, height: 1, color: p.line),
            const SizedBox(width: 9),
            Opacity(
              opacity: v,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (icon != null) ...[Icon(icon, size: 13, color: color), const SizedBox(width: 5)],
                  Text(text, style: T.tiny.copyWith(color: color, fontWeight: FontWeight.w600)),
                ],
              ),
            ),
            const SizedBox(width: 9),
            Container(width: 52 * v, height: 1, color: p.line),
          ],
        ),
      ),
    );
  }
}

/// Under his report: the session he worked in. Open it, or carry it on at another of your computers with its files
/// and its chat (Continue on…).
class JobCard extends StatefulWidget {
  const JobCard(this.job, {super.key, required this.accent});
  final J job;
  final Color accent;
  @override
  State<JobCard> createState() => _JobCardState();
}

class _JobCardState extends State<JobCard> with SingleTickerProviderStateMixin {
  late final _fill = AnimationController(vsync: this, duration: const Duration(seconds: 14));
  String? _movedTo;
  bool _moving = false;

  @override
  void dispose() {
    _fill.dispose();
    super.dispose();
  }

  Future<void> _move() async {
    final h = jobHub(widget.job);
    if (h == null) return toast(context, t('Open it from that computer'));
    if (_moving) return;
    setState(() => _moving = true);
    unawaited(_fill.animateTo(.92, curve: Curves.easeOutCubic));
    final got = await moveSession(context, h, '${widget.job['id']}');
    if (!mounted) return;
    if (got != null) {
      await _fill.animateTo(1, duration: const Duration(milliseconds: 260));
      Tap.mid();
    } else {
      _fill.value = 0;
    }
    if (mounted) {
      setState(() {
        _moving = false;
        _movedTo = got ?? _movedTo;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final j = widget.job;
    final a = widget.accent;
    final where = _movedTo ?? jobWhere(j);
    final failed = const {'failed', 'stopped'}.contains('${j['state']}');
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(gutter + 36, 6, gutter + 24, 2),
      child: Container(
        padding: const EdgeInsets.all(11),
        decoration: BoxDecoration(
          color: p.surface,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: a.withValues(alpha: .28)),
          boxShadow: [BoxShadow(color: a.withValues(alpha: p.dark ? .10 : .08), blurRadius: 18, offset: const Offset(0, 6))],
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Container(
                  width: 34,
                  height: 34,
                  decoration: BoxDecoration(color: (failed ? p.bad : a).withValues(alpha: .15), borderRadius: BorderRadius.circular(10)),
                  child: Swap(child: Icon(_movedTo != null ? LucideIcons.monitor : _whereIcon(j), key: ValueKey(where), size: 17, color: failed ? p.bad : a)),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('${j['title'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text)),
                      Swap(
                        align: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                        child: Text(
                          _movedTo != null ? t('On {} now', where) : t('AFH session · on {}', where),
                          key: ValueKey(where),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: T.tiny.copyWith(color: p.text3),
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: Rise(
                    1,
                    child: _CardBtn(
                      icon: LucideIcons.externalLink,
                      label: t('Open it'),
                      fill: a,
                      ink: onRafiq(a),
                      onTap: () {
                        final h = _movedTo != null ? null : jobHub(j);
                        if (h == null) return toast(context, _movedTo != null ? t('It continues on {}', _movedTo!) : t('Open it from that computer'));
                        openThread(context, h, '${j['id']}');
                      },
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Rise(
                    2,
                    child: AnimatedBuilder(
                      animation: _fill,
                      builder: (_, child) => _CardBtn(
                        icon: _movedTo != null ? LucideIcons.check : LucideIcons.send,
                        label: _moving ? t('Moving…') : _movedTo != null ? t('On {} now', _movedTo!) : t('Continue on…'),
                        fill: p.fill,
                        ink: p.text,
                        progress: _fill.value,
                        progressColor: a,
                        onTap: _movedTo != null ? null : _move,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    ).animate().fadeIn(duration: 320.ms).slideY(begin: .18, end: 0, duration: 520.ms, curve: Curves.easeOutQuint).scaleXY(begin: .96, end: 1, duration: 520.ms, curve: Curves.easeOutBack);
  }
}

class _CardBtn extends StatelessWidget {
  const _CardBtn({required this.icon, required this.label, required this.fill, required this.ink, this.onTap, this.progress = 0, this.progressColor});
  final IconData icon;
  final String label;
  final Color fill, ink;
  final Color? progressColor;
  final double progress;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Press(
    onTap: onTap,
    scale: .95,
    child: ClipRRect(
      borderRadius: BorderRadius.circular(11),
      child: Stack(
        children: [
          Positioned.fill(child: ColoredBox(color: fill)),
          if (progress > 0)
            Positioned.fill(
              child: FractionallySizedBox(
                alignment: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                widthFactor: progress,
                child: ColoredBox(color: (progressColor ?? ink).withValues(alpha: .28)),
              ),
            ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 9),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(icon, size: 15, color: ink),
                const SizedBox(width: 6),
                Flexible(
                  child: Swap(child: Text(label, key: ValueKey(label), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: ink, fontWeight: FontWeight.w600))),
                ),
              ],
            ),
          ),
        ],
      ),
    ),
  );
}

// ---- every day at the office: his door plate and his desk ----

/// What he is doing, on a small plate under his name: green at his desk, his colour while he types or works,
/// amber while he is out on a session, grey asleep. A change slides the old words up and out and the plate's light
/// blinks once (nothing moves while nothing changes).
class StatusPlate extends StatelessWidget {
  const StatusPlate({super.key, required this.state, required this.status, required this.accent, this.out = false});
  final String state, status;
  final Color accent;
  final bool out;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final (Color ink, IconData icon) = out
        ? (p.dark ? officeAmber : const Color(0xFFB4650F), LucideIcons.briefcase)
        : switch (state) {
            'working' => (accent, LucideIcons.penLine),
            'waiting' => (p.dark ? officeAmber : const Color(0xFFB4650F), LucideIcons.hand),
            'asleep' || 'lost' => (p.text3, LucideIcons.moon),
            _ => (const Color(0xFF3FCF8E), LucideIcons.coffee),
          };
    final key = '$out$state$status';
    return AnimatedContainer(
      duration: med,
      curve: Curves.easeOutCubic,
      height: 22,
      padding: const EdgeInsetsDirectional.fromSTEB(7, 0, 9, 0),
      decoration: BoxDecoration(color: ink.withValues(alpha: p.dark ? .14 : .12), borderRadius: BorderRadius.circular(11)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 12, color: ink)
              .animate(key: ValueKey('i$key'))
              .scale(begin: const Offset(.3, .3), duration: 420.ms, curve: Curves.elasticOut)
              .then()
              .shimmer(duration: 700.ms, color: Colors.white),
          const SizedBox(width: 5),
          Flexible(
            child: ClipRect(
              child: AnimatedSwitcher(
                duration: const Duration(milliseconds: 280),
                switchInCurve: Curves.easeOutCubic,
                switchOutCurve: Curves.easeInCubic,
                layoutBuilder: (cur, prev) => Stack(alignment: AlignmentDirectional.centerStart, children: [...prev, ?cur]),
                transitionBuilder: (child, a) {
                  final coming = child.key == ValueKey(key);
                  return FadeTransition(
                    opacity: a,
                    child: SlideTransition(position: Tween(begin: Offset(0, coming ? .8 : -.8), end: Offset.zero).animate(a), child: child),
                  );
                },
                child: Text(status, key: ValueKey(key), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: ink, fontSize: 12, fontWeight: FontWeight.w600)),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// His desk, always in view under the bar: where his desk is, which of your computers he can see from it, and what is
/// on it now. Three small tiles that come in one after the other; a light blinks when what it shows changes.
class OfficeBoard extends StatelessWidget {
  const OfficeBoard({super.key, required this.accent, this.bare = false});
  final Color accent;

  /// Inside a sheet, which has its own margins.
  final bool bare;

  @override
  Widget build(BuildContext context) {
    final r = Rafiq.i;
    final p = context.p;
    final green = const Color(0xFF3FCF8E);
    final amber = p.dark ? officeAmber : const Color(0xFFB4650F);
    final here = r.host;
    final others = [for (final c in Account.i.computers) if (c.id != here?.id) c];
    final seen = [for (final c in others) if (c.online) c];
    final out = r.outJobs;
    final tiles = <Widget>[
      _Tile(
        icon: here == null ? LucideIcons.serverOff : LucideIcons.server,
        label: t('His desk'),
        value: here?.name ?? t('Nowhere yet'),
        light: r.online ? green : p.text3,
        onTap: null,
      ),
      _Tile(
        icon: LucideIcons.monitor,
        label: t('He sees'),
        value: others.isEmpty
            ? (Account.i.signedIn ? t('No other computer') : t('Sign in to AFH'))
            : seen.isEmpty
            ? t('{} asleep', '${others.length}')
            : seen.length == 1
            ? seen.first.name
            : t('{} computers', '${seen.length}'),
        light: seen.isNotEmpty ? green : p.text3,
        onTap: others.isEmpty ? null : () => _seeing(context, others),
      ),
      _Tile(
        icon: out.isEmpty ? LucideIcons.coffee : LucideIcons.briefcase,
        label: t('On his desk'),
        value: out.isEmpty ? t('Nothing, free') : '${out.last['title'] ?? t('A session')}',
        light: out.isEmpty ? green : amber,
        onTap: out.isEmpty
            ? null
            : () {
                final h = jobHub(out.last);
                if (h == null) return toast(context, t('Open it from that computer'));
                openThread(context, h, '${out.last['id']}');
              },
      ),
    ];
    return Padding(
      padding: bare ? EdgeInsets.zero : const EdgeInsets.fromLTRB(14, 2, 14, 8),
      child: Row(
        children: [
          for (final (i, w) in tiles.indexed) ...[
            if (i > 0) const SizedBox(width: 8),
            Expanded(
              child: calmOf(context)
                  ? w
                  : w.animate().fadeIn(delay: (80 * i).ms, duration: 320.ms).slideY(begin: .35, end: 0, delay: (80 * i).ms, duration: 420.ms, curve: Curves.easeOutBack),
            ),
          ],
        ],
      ),
    );
  }

  void _seeing(BuildContext context, List<Computer> cs) {
    Tap.light();
    sheet<void>(
      context,
      title: t('What {} sees', Rafiq.i.name),
      (context) {
        final p = context.p;
        return Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (final (i, c) in cs.indexed)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Icon(LucideIcons.monitor, size: 18, color: p.text2),
                    const SizedBox(width: 10),
                    Expanded(child: Text(c.name, style: T.body.copyWith(color: p.text))),
                    Dot(c.online ? const Color(0xFF3FCF8E) : p.text3, size: 8),
                    const SizedBox(width: 6),
                    Text(c.online ? t('Online') : t('Asleep'), style: T.small.copyWith(color: p.text2)),
                  ],
                ),
              ).animate().fadeIn(delay: (60 * i).ms).slideX(begin: .08, end: 0),
            const SizedBox(height: 6),
            Text(t('He can send work to these and move sessions between them.'), style: T.small.copyWith(color: p.text3)),
          ],
        );
      },
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile({required this.icon, required this.label, required this.value, required this.light, this.onTap});
  final IconData icon;
  final String label, value;
  final Color light;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      scale: .96,
      child: Container(
        height: 82,
        padding: const EdgeInsets.fromLTRB(13, 11, 13, 10),
        decoration: GlassBox(p, r: 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // its sign: comes in once when what it shows changes
            Icon(icon, size: 18, color: light)
                .animate(key: ValueKey('$value$light'))
                .scale(begin: const Offset(1.5, 1.5), end: const Offset(1, 1), duration: 520.ms, curve: Curves.easeOutBack)
                .fadeIn(duration: 200.ms),
            const Spacer(),
            Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text2, fontSize: 11.5, height: 1.2)),
            const SizedBox(height: 1),
            AnimatedSwitcher(
              duration: const Duration(milliseconds: 300),
              layoutBuilder: (now, old) => Stack(alignment: AlignmentDirectional.centerStart, children: [...old, ?now]),
              transitionBuilder: (child, a) => FadeTransition(
                opacity: a,
                child: SlideTransition(position: Tween(begin: const Offset(0, .5), end: Offset.zero).animate(a), child: child),
              ),
              child: Text(value, key: ValueKey(value), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600, fontSize: 14.5, height: 1.25)),
            ),
          ],
        ),
      ),
    );
  }
}

// ---- what is left on his plans: the sign-ins on the machine he lives on, his own model's first ----

class RafiqUsage extends StatefulWidget {
  const RafiqUsage({super.key, this.mine = false});

  /// Only the sign-in his own model runs on (the model page); else every sign-in there that tells its limits.
  final bool mine;
  @override
  State<RafiqUsage> createState() => _RafiqUsageState();
}

class _RafiqUsageState extends State<RafiqUsage> {
  bool _busy = false;
  String _error = '';

  @override
  void initState() {
    super.initState();
    _load(false);
  }

  Future<void> _load(bool force) async {
    if (_busy || Rafiq.i.pc == null) return;
    setState(() => _busy = true);
    try {
      await Rafiq.i.usage(force: force);
      _error = '';
    } catch (e) {
      // an AFH there from before 1.66 has no such page
      _error = e is ApiError && e.status == 404 ? t('{} is on an older AFH there. Update it to see this.', Rafiq.i.name) : (e is ApiError ? e.message : '$e');
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final accent = rafiqAccent(r.look);
    var rows = asList(r.usageNow['usage']);
    if (widget.mine) rows = [for (final x in rows) if (x['current'] == true) x];
    if (widget.mine && rows.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Duo('gauge', size: 19, color: p.text2),
            const SizedBox(width: 8),
            Expanded(child: Text(t('Plan usage'), style: T.label.copyWith(color: p.text2, fontWeight: FontWeight.w600))),
            Press(
              onTap: () => _load(true),
              scale: .86,
              label: t('Read again'),
              child: SizedBox(
                width: 34,
                height: 34,
                child: Center(child: _busy ? const Pulse(size: 13) : Icon(LucideIcons.refreshCw, size: 15, color: p.text3)),
              ),
            ),
          ],
        ),
        const SizedBox(height: 4),
        if (rows.isEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4, bottom: 6),
            child: Text(
              _error.isNotEmpty
                  ? _error
                  : _busy
                  ? t('Reading the plans…')
                  : t('No plan here tells its limits yet. Sign in to ChatGPT (the plan or the chat) and it shows here.'),
              style: T.small.copyWith(color: _error.isNotEmpty ? p.bad : p.text3),
            ),
          )
        else
          for (final (i, x) in rows.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: calmOf(context)
                  ? UsageCard(x, tag: x['current'] == true ? t('{} is on it', r.name) : '', tint: x['current'] == true ? accent : null)
                  : UsageCard(x, tag: x['current'] == true ? t('{} is on it', r.name) : '', tint: x['current'] == true ? accent : null)
                        .animate()
                        .fadeIn(delay: (70 * i).ms, duration: 280.ms)
                        .slideY(begin: .12, end: 0, delay: (70 * i).ms, duration: 420.ms, curve: Curves.easeOutCubic),
            ),
      ],
    );
  }
}
