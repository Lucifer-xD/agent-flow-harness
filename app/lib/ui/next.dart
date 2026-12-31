// AFH Next: the pieces of the one scene. Nothing is pushed in from the side: a thing opens out of the place it
// lives in and goes back there, on springs you can catch half way. Rafiq stays up top, between two round keys,
// with a plate hanging under him that says how things stand.
import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/material.dart';
import 'package:flutter/physics.dart';

import '../core/l10n.dart';
import '../core/store.dart';
import 'look.dart';
import 'mark.dart';
import 'motion.dart';
import 'zero.dart' show Glassy;

/// The curve the scene moves on: quick to leave, long to settle, no bounce.
const ease = Cubic(.2, .9, .25, 1);

extension NextPal on Pal {
  /// The one warm colour that says "Rafiq" (a dot beside his own work, a switch that is on).
  Color get ember => const Color(0xFFFF5F4E);

  /// A hairline of shadow and edge under what is raised off the ground.
  List<BoxShadow> get edge => dark
      ? const [BoxShadow(color: Color(0x0EFFFFFF), spreadRadius: 1)]
      : const [BoxShadow(color: Color(0x0D281E0A), blurRadius: 2, offset: Offset(0, 1)), BoxShadow(color: Color(0x0918140C), spreadRadius: 1)];
}

/// Type the scene uses beside the shared scale.
class N {
  static TextStyle get sec => T.label.copyWith(fontSize: 13, fontWeight: FontWeight.w600);
  static TextStyle get title => T.row.copyWith(fontSize: 15.5, fontWeight: FontWeight.w600, height: 1.5);
  static TextStyle get big => T.title.copyWith(fontSize: 24, fontWeight: FontWeight.w700, height: 1.35, letterSpacing: arabic ? 0 : -.5);
  static TextStyle get step => T.small.copyWith(fontSize: 13, height: 21 / 13);
  static TextStyle get tag => const TextStyle(fontFamily: mono, fontFamilyFallback: ['PlexArabic'], fontSize: 11, fontWeight: FontWeight.w500, height: 1.4);
  static TextStyle get time => const TextStyle(fontFamily: mono, fontSize: 11.5, fontWeight: FontWeight.w500, height: 1.3, fontFeatures: [FontFeature.tabularFigures()]);
  static TextStyle get count => const TextStyle(fontFamily: mono, fontSize: 12, fontWeight: FontWeight.w500, height: 1.3, fontFeatures: [FontFeature.tabularFigures()]);
  static TextStyle get code => const TextStyle(fontFamily: mono, fontFamilyFallback: ['PlexArabic'], fontSize: 12.5, fontWeight: FontWeight.w500, height: 1.5);
}

/// A number on a spring: send it somewhere new at any moment and it turns from where it is, with the speed it has.
class SpringCtl {
  SpringCtl(TickerProvider vsync, {double value = 0, this.k = 260, this.c = 26}) : a = AnimationController.unbounded(vsync: vsync, value: value);
  final AnimationController a;
  final double k, c;
  double get v => a.value;
  set v(double x) => a.value = x;

  TickerFuture to(double target, {double? velocity, double? k, double? c}) =>
      a.animateWith(SpringSimulation(SpringDescription(mass: 1, stiffness: k ?? this.k, damping: c ?? this.c), a.value, target, velocity ?? a.velocity));
  void dispose() => a.dispose();
}

double smooth(double x) {
  final t = x.clamp(0.0, 1.0);
  return t * t * (3 - 2 * t);
}

// ---- rows that move to their new place ----

/// Holds where each row last was, so a row that changes place (a job that starts, one that ends, an approval that
/// becomes running work) glides there instead of jumping.
class FlipScope extends StatefulWidget {
  const FlipScope({super.key, required this.child});
  final Widget child;
  static _FlipScopeState? _of(BuildContext c) => c.findAncestorStateOfType<_FlipScopeState>();
  @override
  State<FlipScope> createState() => _FlipScopeState();
}

class _FlipScopeState extends State<FlipScope> {
  final last = <String, Offset>{};

  /// False for the first frames: what is there when the page opens does not "arrive".
  bool warm = false;

  @override
  void initState() {
    super.initState();
    Future<void>.delayed(const Duration(milliseconds: 500), () => warm = true);
  }

  RenderBox? get box => context.findRenderObject() as RenderBox?;
  @override
  Widget build(BuildContext context) => widget.child;
}

/// One row inside a [FlipScope]. Rows with the same [id] are one thing in two shapes: the second starts where
/// the first was.
class Flip extends StatefulWidget {
  const Flip(this.id, {super.key, required this.child});
  final String id;
  final Widget child;
  @override
  State<Flip> createState() => _FlipState();
}

class _FlipState extends State<Flip> with TickerProviderStateMixin {
  late final _move = SpringCtl(this, k: 240, c: 27);
  late final _in = AnimationController(vsync: this, duration: const Duration(milliseconds: 420), value: 1);
  Offset _delta = Offset.zero;

  /// It takes the place of another shape of the same thing: unseen for the one frame it takes to learn where it is.
  bool _hold = false;

  @override
  void initState() {
    super.initState();
    final scope = FlipScope._of(context);
    if (scope == null || !scope.warm || Settings.i.calm) return;
    if (scope.last.containsKey(widget.id)) {
      _hold = true;
    } else {
      // new on the page: it arrives (never what was already there when the page opened)
      _in.value = 0;
      _in.forward();
    }
  }

  @override
  void dispose() {
    _move.dispose();
    _in.dispose();
    super.dispose();
  }

  void _measure() {
    if (!mounted) return;
    final scope = FlipScope._of(context);
    final me = context.findRenderObject() as RenderBox?, root = scope?.box;
    if (scope == null || me == null || root == null || !me.attached || !me.hasSize || !root.attached) return;
    final at = me.localToGlobal(Offset.zero, ancestor: root);
    final was = scope.last[widget.id];
    scope.last[widget.id] = at;
    if (was != null && (was - at).distance > 1.5 && !calmOf(context)) {
      _delta = (was - at) + _delta * _move.v;
      _move.v = 1;
      _move.to(0);
    }
    if (_hold) setState(() => _hold = false);
  }

  @override
  Widget build(BuildContext context) {
    WidgetsBinding.instance.addPostFrameCallback((_) => _measure());
    if (_hold) return Opacity(opacity: 0, child: widget.child);
    return AnimatedBuilder(
      animation: Listenable.merge([_move.a, _in]),
      child: widget.child,
      builder: (context, child) {
        final e = ease.transform(_in.value);
        Widget out = Transform.translate(offset: _delta * _move.v + Offset(0, 14 * (1 - e)), child: child);
        if (e < 1) out = Opacity(opacity: e.clamp(0.0, 1.0), child: Transform.scale(scale: .97 + .03 * e, child: out));
        return out;
      },
    );
  }
}

// ---- small things ----

/// A line of words that rolls: the old line goes up and out, the new one comes up from under it.
class Roll extends StatelessWidget {
  const Roll(this.text, {super.key, required this.style, this.height = 21});
  final String text;
  final TextStyle style;
  final double height;
  @override
  Widget build(BuildContext context) {
    final line = Text(text, key: ValueKey(text), maxLines: 1, overflow: TextOverflow.ellipsis, style: style);
    if (calmOf(context)) return SizedBox(height: height, child: Align(alignment: AlignmentDirectional.centerStart, child: line));
    return SizedBox(
      height: height,
      child: ClipRect(
        child: AnimatedSwitcher(
          duration: const Duration(milliseconds: 440),
          switchInCurve: ease,
          switchOutCurve: ease.flipped,
          layoutBuilder: (now, old) => Stack(alignment: AlignmentDirectional.centerStart, fit: StackFit.expand, children: [...old, ?now]),
          transitionBuilder: (child, a) {
            final coming = child.key == ValueKey(text);
            return SlideTransition(
              position: Tween(begin: Offset(0, coming ? .85 : -.85), end: Offset.zero).animate(a),
              child: FadeTransition(opacity: a, child: Align(alignment: AlignmentDirectional.centerStart, child: child)),
            );
          },
          child: line,
        ),
      ),
    );
  }
}

/// A small mono label: where a piece of work is. With [own], an ember dot says it is Rafiq's own.
class Tag extends StatelessWidget {
  const Tag(this.text, {super.key, this.own = false, this.color});
  final String text;
  final bool own;
  final Color? color;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (own) ...[Container(width: 6, height: 6, decoration: BoxDecoration(color: p.ember, shape: BoxShape.circle)), const SizedBox(width: 5)],
        Flexible(child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: N.tag.copyWith(color: color ?? p.text3))),
      ],
    );
  }
}

/// The name over a part of home, with how many are in it.
class Sec extends StatelessWidget {
  const Sec(this.title, {super.key, this.count, this.first = false, this.trail});
  final String title;
  final int? count;
  final bool first;
  final Widget? trail;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: EdgeInsetsDirectional.fromSTEB(8, first ? 6 : 22, 8, 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.baseline,
        textBaseline: TextBaseline.alphabetic,
        children: [
          Text(title, style: N.sec.copyWith(color: p.text2)),
          if (count != null) ...[const SizedBox(width: 8), Text('$count', style: N.count.copyWith(color: p.text3))],
          const Spacer(),
          ?trail,
        ],
      ),
    );
  }
}

/// A command, exactly as it will run: left to right, in mono, with the mark's three colours down its edge.
class CmdBlock extends StatelessWidget {
  const CmdBlock(this.text, {super.key, this.lines = 3});
  final String text;
  final int lines;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(8, 9, 12, 9),
      decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(14)),
      child: Directionality(
        textDirection: TextDirection.ltr,
        child: IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Container(
                width: 3,
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(2),
                  gradient: const LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [Color(0xFFFFB11F), Color(0xFFFF4A68), Color(0xFFE0169A)], stops: [0, .55, 1]),
                ),
              ),
              const SizedBox(width: 9),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 2),
                  child: Text(text, maxLines: lines, overflow: TextOverflow.ellipsis, style: N.code.copyWith(color: p.text)),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// One of two things on the same key: the old turns away as the new turns in.
class KeySwap extends StatelessWidget {
  const KeySwap({super.key, required this.child});
  final Widget child;
  @override
  Widget build(BuildContext context) => AnimatedSwitcher(
    duration: const Duration(milliseconds: 400),
    switchInCurve: const Cubic(.2, .9, .25, 1.15),
    switchOutCurve: Curves.easeIn,
    transitionBuilder: (c, a) => FadeTransition(
      opacity: a,
      child: RotationTransition(turns: Tween(begin: -.19, end: 0.0).animate(a), child: ScaleTransition(scale: Tween(begin: .5, end: 1.0).animate(a), child: c)),
    ),
    child: child,
  );
}

/// The plate that hangs under Rafiq by two hairlines: AFH's own mark (moving while anything works) and one line
/// that says how things stand.
class Plate extends StatelessWidget {
  const Plate(this.text, {super.key, this.working = false, this.mark = true, this.onTap, this.tone});
  final String text;
  final bool working, mark;
  final VoidCallback? onTap;
  final Color? tone;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final wire = Container(width: 1, height: 8, color: p.text3.withValues(alpha: .55));
    return Press(
      onTap: onTap,
      scale: .95,
      dim: false,
      label: text,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          SizedBox(width: 44, child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [wire, wire])),
          Glassy(
            r: 17,
            shadow: false,
            child: Container(
              height: 34,
              padding: const EdgeInsets.symmetric(horizontal: 13),
              child: AnimatedSize(
                duration: const Duration(milliseconds: 300),
                curve: ease,
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (mark) ...[AfhLogo(width: 26, intro: false, working: working && !calmOf(context), inStep: true), const SizedBox(width: 9)],
                    AnimatedSwitcher(
                      duration: const Duration(milliseconds: 220),
                      switchInCurve: ease,
                      transitionBuilder: (c, a) => FadeTransition(
                        opacity: a,
                        child: SlideTransition(position: Tween(begin: const Offset(0, -.3), end: Offset.zero).animate(a), child: c),
                      ),
                      child: Text(text, key: ValueKey(text), maxLines: 1, textScaler: TextScaler.noScaling, style: T.small.copyWith(fontSize: 13, fontWeight: FontWeight.w500, height: 1.25, color: tone ?? p.text)),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

// ---- a thing that opens out of its own row ----

/// How far the page under has stepped back: 0 at rest, 1 with something open over it. Home listens and gives way.
final sceneDepth = ValueNotifier<double>(0);

/// Where each row of home is right now, by the id of what it shows: a thing that closes goes back to where its row
/// is at that moment, not to where it was when it opened.
final rowSpots = <String, GlobalKey>{};
GlobalKey rowSpot(String id) => rowSpots.putIfAbsent(id, () => GlobalKey(debugLabel: id));

/// The first of [ids] that is on screen now.
Rect? spotRect(List<String> ids) {
  for (final id in ids) {
    final box = rowSpots[id]?.currentContext?.findRenderObject() as RenderBox?;
    if (box != null && box.attached && box.hasSize) return box.localToGlobal(Offset.zero) & box.size;
  }
  return null;
}

/// A page that opens out of a row and is put back into it. [from] is the row on screen (none: it rises from the
/// bottom edge), [title] the words that travel from the row to the page's own title.
class RowRoute<R> extends PageRoute<R> {
  RowRoute({required this.builder, this.from, this.spots = const [], this.radius = 22, this.title, this.titleFrom, this.titleTo, this.veil = true, this.under = false, super.settings});
  final WidgetBuilder builder;
  final Rect? from;

  /// The names its row may have on home when it closes (an approval's card first, then the thread's own row).
  final List<String> spots;
  final double radius;
  final bool veil;

  /// It has no row: it rises a little from under and fades in (Rafiq's conversation, under him).
  final bool under;

  /// The row's title: its words, where they start in the row (the start edge and the top), and where the page's
  /// own title starts.
  final String? title;
  final Offset? titleFrom;
  final Offset Function(BuildContext)? titleTo;

  static final _open = <RowRoute<dynamic>>{};
  static void _tell() => sceneDepth.value = _open.fold(0.0, (m, r) => math.max(m, r._depth));

  /// How far the finger has pulled the page down, before letting go.
  final pull = ValueNotifier<double>(0);
  bool _pulling = false;
  double get _depth => ease.transform((animation?.value ?? 0).clamp(0.0, 1.0)) * (1 - (pull.value / 500).clamp(0.0, .5));

  @override
  Color? get barrierColor => null;
  @override
  String? get barrierLabel => null;
  @override
  bool get maintainState => true;
  @override
  bool get opaque => true;
  @override
  Duration get transitionDuration => const Duration(milliseconds: 560);
  @override
  Duration get reverseTransitionDuration => const Duration(milliseconds: 420);

  @override
  void install() {
    super.install();
    _open.add(this);
    animation!.addListener(_tell);
    pull.addListener(_tell);
  }

  @override
  void dispose() {
    _open.remove(this);
    pull.dispose();
    WidgetsBinding.instance.addPostFrameCallback((_) => _tell());
    super.dispose();
  }

  static RowRoute<dynamic>? of(BuildContext context) {
    final r = ModalRoute.of(context);
    return r is RowRoute ? r : null;
  }

  // The finger pulls the page down by its top: it follows, and past a point it goes back into its row.
  void pullStart() {
    if (_pulling || !isActive) return;
    _pulling = true;
    // what is under it is drawn again while the finger holds it
    if (overlayEntries.isNotEmpty) overlayEntries.first.opaque = false;
    navigator?.didStartUserGesture();
  }

  void pullBy(double dy) {
    if (_pulling) pull.value = math.max(0, pull.value + dy);
  }

  void pullEnd(double velocity) {
    if (!_pulling) return;
    _pulling = false;
    final go = pull.value > 110 || velocity > 700;
    navigator?.didStopUserGesture();
    if (go && isCurrent) {
      navigator?.pop();
    } else {
      _settle();
    }
  }

  void _settle() {
    void whole() {
      if (isActive && !_pulling && animation?.status == AnimationStatus.completed && overlayEntries.isNotEmpty) overlayEntries.first.opaque = true;
    }

    final from = pull.value;
    if (from <= 0 || navigator == null) return whole();
    final c = AnimationController(vsync: navigator!, duration: const Duration(milliseconds: 320));
    c.addListener(() {
      if (isActive) pull.value = from * (1 - ease.transform(c.value));
    });
    c.forward().whenComplete(() {
      c.dispose();
      whole();
    });
  }

  @override
  Widget buildPage(BuildContext context, Animation<double> animation, Animation<double> secondaryAnimation) => builder(context);

  @override
  Widget buildTransitions(BuildContext context, Animation<double> animation, Animation<double> secondaryAnimation, Widget child) {
    if (calmOf(context)) return FadeTransition(opacity: animation, child: child);
    return AnimatedBuilder(
      animation: Listenable.merge([animation, pull]),
      child: child,
      builder: (context, child) {
        final size = MediaQuery.sizeOf(context);
        final v = animation.value.clamp(0.0, 1.0);
        final t = animation.status == AnimationStatus.reverse ? Curves.easeInOutCubic.transform(v) : ease.transform(v);
        final dy = pull.value;
        if (under) {
          if (t >= 1 && dy <= 0) return child!;
          return Opacity(
            opacity: (t * (1 - (dy / 420).clamp(0.0, .7))).clamp(0.0, 1.0),
            child: Transform.translate(offset: Offset(0, 46 * (1 - t) + dy * .8), child: child),
          );
        }
        // the whole page, as the finger holds it
        final k = 1 - (dy / 2400).clamp(0.0, .12);
        final full = Rect.fromLTWH(size.width * (1 - k) / 2, dy * .8, size.width * k, size.height * k);
        final row = spotRect(spots) ?? from ?? Rect.fromLTWH(12, size.height - 8, size.width - 24, 64);
        if (t >= 1 && dy <= 0) return child!;
        final rect = Rect.lerp(row, full, t)!;
        final rad = lerpDouble(radius, dy > 0 ? 34 : 0, t)!;
        final p = context.p;
        final to = titleTo?.call(context);
        final rtl = Directionality.of(context) == TextDirection.rtl;
        return Stack(
          children: [
            ClipPath(
              clipper: _Round(rect, rad),
              child: Stack(
                fit: StackFit.expand,
                children: [
                  Transform(transform: Matrix4.translationValues(full.left, full.top, 0)..scaleByDouble(k, k, 1, 1), child: child),
                  if (veil && t < .62) IgnorePointer(child: ColoredBox(color: p.raised.withValues(alpha: 1 - t / .62))),
                ],
              ),
            ),
            // the row's title goes with it: from its place in the row to the page's own title
            if (title != null && titleFrom != null && to != null && t < 1)
              Positioned(
                top: lerpDouble(titleFrom!.dy, to.dy, t)! + (dy > 0 ? full.top : 0),
                left: rtl ? 22 : lerpDouble(titleFrom!.dx, to.dx, t),
                right: rtl ? lerpDouble(size.width - titleFrom!.dx, size.width - to.dx, t) : 22,
                child: IgnorePointer(
                  child: Opacity(
                    opacity: t > .97 ? 0 : 1,
                    child: Text(title!, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle.lerp(N.title, N.big, t)!.copyWith(color: p.text, decoration: TextDecoration.none)),
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}

class _Round extends CustomClipper<Path> {
  _Round(this.rect, this.r);
  final Rect rect;
  final double r;
  @override
  Path getClip(Size size) => Path()..addRRect(RRect.fromRectAndRadius(rect, Radius.circular(r)));
  @override
  bool shouldReclip(_Round o) => o.rect != rect || o.r != r;
}

/// The top of a page that opened out of a row: pull it down to put the page back. A swipe in from the start edge
/// does the same, as a phone's own back swipe would.
class PullTop extends StatelessWidget {
  const PullTop({super.key, required this.child});
  final Widget child;
  @override
  Widget build(BuildContext context) {
    final route = RowRoute.of(context);
    if (route == null) return child;
    return GestureDetector(
      behavior: HitTestBehavior.translucent,
      onVerticalDragStart: (_) => route.pullStart(),
      onVerticalDragUpdate: (d) => route.pullBy(d.delta.dy),
      onVerticalDragEnd: (d) => route.pullEnd(d.primaryVelocity ?? 0),
      onVerticalDragCancel: () => route.pullEnd(0),
      child: child,
    );
  }
}

/// A strip down the start edge of such a page: a swipe in from it goes back.
class EdgeBack extends StatelessWidget {
  const EdgeBack({super.key});
  @override
  Widget build(BuildContext context) {
    final route = RowRoute.of(context);
    if (route == null) return const SizedBox.shrink();
    final rtl = Directionality.of(context) == TextDirection.rtl;
    var far = 0.0;
    return PositionedDirectional(
      start: 0,
      top: 0,
      bottom: 0,
      width: 20,
      child: GestureDetector(
        behavior: HitTestBehavior.translucent,
        onHorizontalDragStart: (_) {
          far = 0;
          route.pullStart();
        },
        onHorizontalDragUpdate: (d) {
          final dx = rtl ? -d.delta.dx : d.delta.dx;
          far += dx;
          route.pullBy(dx * .9);
        },
        onHorizontalDragEnd: (d) => route.pullEnd(far > 70 ? 800 : (rtl ? -1 : 1) * (d.primaryVelocity ?? 0)),
        onHorizontalDragCancel: () => route.pullEnd(0),
      ),
    );
  }
}

/// Opens [page] out of a row: the first of [spots] that is on screen, else the widget [context] belongs to.
Future<R?> openFromRow<R>(BuildContext context, Widget page, {String? spot, List<String>? spots, String? title, Offset Function(Rect row, bool rtl)? titleAt, Offset Function(BuildContext)? titleTo, double radius = 22}) {
  final names = spots ?? [?spot];
  var rect = spotRect(names);
  if (rect == null) {
    final box = context.findRenderObject() as RenderBox?;
    if (box != null && box.attached && box.hasSize) rect = box.localToGlobal(Offset.zero) & box.size;
    // pressed nothing in particular (a notification opened it): it rises from the bottom edge
    if (rect != null && rect.height > MediaQuery.sizeOf(context).height * .7) rect = null;
  }
  final rtl = Directionality.of(context) == TextDirection.rtl;
  return Navigator.of(context).push(
    RowRoute<R>(
      builder: (_) => page,
      from: rect,
      spots: names,
      radius: radius,
      title: rect == null ? null : title,
      titleFrom: rect == null || titleAt == null ? null : titleAt(rect, rtl),
      titleTo: titleTo,
    ),
  );
}
