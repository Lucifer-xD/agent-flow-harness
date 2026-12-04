// Rafiq's body: a soft, glossy little character drawn by hand, alive. It breathes, blinks, follows a finger,
// hops when it has something to say, looks around while it works and sleeps when its computer is off.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/physics.dart';
import 'package:flutter_svg/flutter_svg.dart';

import '../core/rafiq.dart';
import 'motion.dart';

Color _mix(Color a, Color b, double t) => Color.lerp(a, b, t)!;

class RafiqFace extends StatefulWidget {
  const RafiqFace(this.look, {super.key, this.size = 120, this.state = 'awake', this.alive = true, this.joy = 0, this.floor = true, this.touch = false, this.talk});
  final RafiqLook look;
  final double size;

  /// awake | working | waiting | asleep | lost
  final String state;

  /// Breathing and blinking (off for the many small ones in a list).
  final bool alive;

  /// Hops each time this number changes.
  final int joy;
  final bool floor, touch;

  /// How far its mouth is open while it speaks aloud (0..1), on a call.
  final ValueListenable<double>? talk;

  @override
  State<RafiqFace> createState() => _RafiqFaceState();
}

class _RafiqFaceState extends State<RafiqFace> with TickerProviderStateMixin {
  late final _breath = AnimationController(vsync: this, duration: const Duration(milliseconds: 3800));
  late final _blink = AnimationController(vsync: this, duration: const Duration(milliseconds: 150));
  late final _hop = AnimationController(vsync: this, duration: const Duration(milliseconds: 1050));
  late final _think = AnimationController(vsync: this, duration: const Duration(milliseconds: 2600));
  late final _gaze = AnimationController.unbounded(vsync: this);
  Offset _look = Offset.zero, _from = Offset.zero;
  Timer? _next;
  final _rnd = math.Random();

  @override
  void initState() {
    super.initState();
    _gaze.addListener(() => setState(() => _look = Offset.lerp(_from, Offset.zero, _gaze.value.clamp(0, 1.2))!));
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _run();
  }

  @override
  void didUpdateWidget(RafiqFace old) {
    super.didUpdateWidget(old);
    if (old.joy != widget.joy && widget.state != 'asleep') {
      _hop.forward(from: 0);
      Tap.light();
    }
    if (old.state != widget.state || old.alive != widget.alive) _run();
  }

  void _run() {
    final calm = calmOf(context);
    final awake = widget.state != 'asleep' && widget.state != 'lost';
    if (widget.alive && !calm) {
      if (!_breath.isAnimating) _breath.repeat(reverse: true);
    } else {
      _breath.stop();
    }
    if (widget.alive && !calm && widget.state == 'working') {
      if (!_think.isAnimating) _think.repeat();
    } else {
      _think.stop();
      _think.value = 0;
    }
    _next?.cancel();
    if (widget.alive && awake && !calm) _blinkLater();
  }

  void _blinkLater() {
    _next = Timer(Duration(milliseconds: 1800 + _rnd.nextInt(3600)), () async {
      if (!mounted) return;
      await _blink.forward();
      if (!mounted) return;
      await _blink.reverse();
      if (mounted && _rnd.nextInt(5) == 0) {
        await _blink.forward();
        if (mounted) await _blink.reverse();
      }
      if (mounted) _blinkLater();
    });
  }

  @override
  void dispose() {
    _next?.cancel();
    for (final c in [_breath, _blink, _hop, _think, _gaze]) {
      c.dispose();
    }
    super.dispose();
  }

  void _drag(Offset local) {
    final s = widget.size;
    _gaze.stop();
    setState(() => _look = Offset(((local.dx - s / 2) / (s * .7)).clamp(-1, 1), ((local.dy - s / 2) / (s * .7)).clamp(-1, 1)));
  }

  void _letGo() {
    _from = _look;
    _gaze.value = 0;
    _gaze.animateWith(SpringSimulation(const SpringDescription(mass: 1, stiffness: 120, damping: 9), 0, 1, 0));
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.size;
    final own = widget.look.avatar.isNotEmpty;
    Widget body = RepaintBoundary(
      child: AnimatedBuilder(
        animation: Listenable.merge([_blink, _hop, _think, ?widget.talk]),
        builder: (_, _) {
          final hop = _hop.isAnimating ? _hop.value : 0.0;
          // a hop: down a little, up high, land, settle
          final up = hop == 0 ? 0.0 : math.sin(hop * math.pi) * (1 - hop * .35) * math.sin(hop * math.pi * 2.2).abs();
          final squash = hop == 0 ? 0.0 : math.sin(hop * math.pi * 4) * (1 - hop) * .07;
          final think = _think.isAnimating ? _think.value : 0.0;
          final glance = widget.state == 'working' ? Offset(math.sin(think * math.pi * 2) * .55, math.sin(think * math.pi * 4) * .12 - .1) : Offset.zero;
          final talk = widget.talk?.value ?? 0.0;
          return Transform.translate(
            offset: Offset(0, -up * s * .2),
            child: Transform(
              alignment: Alignment.bottomCenter,
              transform: Matrix4.diagonal3Values(1 + squash, 1 - squash, 1),
              child: own
                  ? Padding(
                      padding: EdgeInsets.all(s * (.04 - .012 * talk)), // a face it drew itself has no mouth to move: it swells a little with each word
                      child: SvgPicture.string(widget.look.avatar, width: s, height: s, fit: BoxFit.contain, placeholderBuilder: (_) => SizedBox(width: s, height: s)),
                    )
                  : CustomPaint(
                      size: Size.square(s),
                      painter: _BodyPainter(
                        widget.look,
                        state: widget.state,
                        blink: _blink.value,
                        happy: hop > 0 && hop < .8,
                        talk: talk,
                        look: _look + glance,
                        floor: widget.floor,
                        dark: Theme.of(context).brightness == Brightness.dark,
                      ),
                    ),
            ),
          );
        },
      ),
    );
    // breathing moves the finished picture only: nothing is drawn again for it
    body = AnimatedBuilder(
      animation: _breath,
      child: body,
      builder: (_, child) {
        final b = Curves.easeInOut.transform(_breath.value);
        final asleep = widget.state == 'asleep' || widget.state == 'lost';
        return Transform.translate(
          offset: Offset(0, (asleep ? 1.2 : -3.2) * b * s / 120),
          child: Transform.scale(scaleY: 1 + (asleep ? .018 : .012) * b, alignment: Alignment.bottomCenter, child: child),
        );
      },
    );
    final marks = SizedBox(
      width: s,
      height: s,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          body,
          if (widget.state == 'waiting') PositionedDirectional(top: s * .02, end: s * .02, child: _Badge(size: s * .26, text: '?', color: const Color(0xFFFFB020))),
          if (widget.state == 'asleep') PositionedDirectional(top: -s * .02, end: s * .04, child: _Zzz(size: s * .3, on: widget.alive)),
        ],
      ),
    );
    if (!widget.touch) return marks;
    return GestureDetector(
      onPanDown: (d) => _drag(d.localPosition),
      onPanUpdate: (d) => _drag(d.localPosition),
      onPanEnd: (_) => _letGo(),
      onPanCancel: _letGo,
      onTap: () {
        _letGo();
        if (widget.state != 'asleep') {
          _hop.forward(from: 0);
          Tap.light();
        }
      },
      child: marks,
    );
  }
}

class _Badge extends StatefulWidget {
  const _Badge({required this.size, required this.text, required this.color});
  final double size;
  final String text;
  final Color color;
  @override
  State<_Badge> createState() => _BadgeState();
}

class _BadgeState extends State<_Badge> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 900))..repeat(reverse: true);
  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: _c,
    builder: (_, child) => Transform.translate(offset: Offset(0, -widget.size * .16 * Curves.easeInOut.transform(_c.value)), child: child),
    child: Container(
      width: widget.size,
      height: widget.size,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: widget.color,
        shape: BoxShape.circle,
        boxShadow: [BoxShadow(color: widget.color.withValues(alpha: .5), blurRadius: widget.size * .5)],
      ),
      child: Text(
        widget.text,
        style: TextStyle(fontSize: widget.size * .62, height: 1, fontWeight: FontWeight.w800, color: const Color(0xFF1A1206)),
      ),
    ),
  );
}

class _Zzz extends StatefulWidget {
  const _Zzz({required this.size, required this.on});
  final double size;
  final bool on;
  @override
  State<_Zzz> createState() => _ZzzState();
}

class _ZzzState extends State<_Zzz> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 2600));
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    widget.on && !calmOf(context) ? _c.repeat() : _c.value = .45;
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).brightness == Brightness.dark ? Colors.white : const Color(0xFF20262B);
    return SizedBox(
      width: widget.size,
      height: widget.size,
      child: AnimatedBuilder(
        animation: _c,
        builder: (_, _) => Stack(
          clipBehavior: Clip.none,
          children: [
            for (final (i, k) in const [0.0, .33, .66].indexed)
              () {
                final t = (_c.value + k) % 1;
                return Positioned(
                  left: widget.size * (.05 + t * .55),
                  top: widget.size * (.7 - t * .8),
                  child: Opacity(
                    opacity: (math.sin(t * math.pi) * .8).clamp(0, 1),
                    child: Text(
                      'z',
                      style: TextStyle(fontSize: widget.size * (.3 + i * .08 + t * .2), height: 1, fontWeight: FontWeight.w800, color: c.withValues(alpha: .75)),
                    ),
                  ),
                );
              }(),
          ],
        ),
      ),
    );
  }
}

/// The character, on a 120 × 120 sheet (the same sheet the desktop draws its flat face on).
class _BodyPainter extends CustomPainter {
  _BodyPainter(this.l, {required this.state, required this.blink, required this.happy, required this.look, required this.floor, required this.dark, this.talk = 0});
  final RafiqLook l;
  final String state;
  final double blink, talk;
  final bool happy, floor, dark;
  final Offset look;

  @override
  void paint(Canvas canvas, Size size) {
    final k = size.width / 120;
    canvas.save();
    canvas.scale(k);
    final asleep = state == 'asleep' || state == 'lost';
    var c1 = Color(l.body), c2 = Color(l.body2);
    if (asleep) {
      const grey = Color(0xFF7C8791);
      c1 = _mix(c1, grey, .55);
      c2 = _mix(c2, const Color(0xFF4A535C), .55);
    }
    final hi = _mix(c1, Colors.white, .42), deep = _mix(c2, Colors.black, .28);
    final (x, y, w, h, r) = switch (l.shape) {
      'round' => (16.0, 24.0, 88.0, 84.0, 42.0),
      'square' => (17.0, 28.0, 86.0, 80.0, 21.0),
      _ => (14.0, 28.0, 92.0, 80.0, 34.0),
    };
    final body = RRect.fromRectAndRadius(Rect.fromLTWH(x, y, w, h), Radius.circular(r));
    final dx = look.dx, dy = look.dy;

    // the floor under it
    if (floor) {
      canvas.drawOval(
        Rect.fromCenter(center: const Offset(60, 114.5), width: 70, height: 9),
        Paint()
          ..color = Colors.black.withValues(alpha: dark ? .5 : .2)
          ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 5),
      );
    }

    // on top of its head
    switch (l.extra) {
      case 'antenna':
        canvas.drawLine(
          Offset(60, y + 4),
          Offset(60 + dx * 2, 13),
          Paint()
            ..color = c2
            ..strokeWidth = 4
            ..strokeCap = StrokeCap.round,
        );
        _ball(canvas, Offset(60 + dx * 2, 10), 6.2, hi, c1, deep);
      case 'halo':
        final ring = Rect.fromCenter(center: Offset(60, y - 8), width: 50, height: 13);
        canvas.drawOval(
          ring,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 4.4
            ..shader = LinearGradient(colors: [hi, c1, c2]).createShader(ring),
        );
      case 'none':
        break;
      default:
        final tuft = Path()
          ..moveTo(57, y + 6)
          ..cubicTo(53, y - 7, 60, y - 16, 73 + dx * 2, y - 15);
        canvas.drawPath(
          tuft,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 8
            ..strokeCap = StrokeCap.round
            ..shader = LinearGradient(begin: Alignment.bottomLeft, end: Alignment.topRight, colors: [c2, c1, hi]).createShader(Rect.fromLTWH(50, y - 18, 28, 26)),
        );
        _ball(canvas, Offset(73 + dx * 2, y - 15), 4.6, hi, c1, c2);
    }

    // feet and arms, behind the body
    for (final fx in const [41.0, 79.0]) {
      _ball(canvas, Offset(fx, y + h - 1.5), 10.5, c1, c2, deep, squash: .72);
    }
    _ball(canvas, Offset(x + 1.5, y + h * .56), 8.2, hi, c1, c2, squash: 1.12);
    _ball(canvas, Offset(x + w - 1.5, y + h * .56), 8.2, c1, c2, deep, squash: 1.12);

    // the body: lit from the upper left
    final box = body.outerRect;
    canvas.drawRRect(
      body,
      Paint()
        ..shader = RadialGradient(center: const Alignment(-.45, -.6), radius: 1.15, colors: [hi, c1, c2, deep], stops: const [0, .34, .78, 1]).createShader(box),
    );
    canvas.save();
    canvas.clipRRect(body);
    // the shade down its right side and under it
    canvas.drawRRect(
      body.shift(const Offset(-9, -11)),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 16
        ..color = deep.withValues(alpha: .5)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 9),
    );
    // the light along its top left edge
    canvas.drawRRect(
      body.shift(const Offset(5, 6)),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 7
        ..color = Colors.white.withValues(alpha: .34)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 5),
    );
    // a gloss
    canvas.drawOval(
      Rect.fromLTWH(x + w * .14, y + h * .07, w * .42, h * .16),
      Paint()
        ..color = Colors.white.withValues(alpha: .38)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 4.5),
    );
    canvas.restore();

    // its face: a dark glass plate that turns a little with where it looks
    final plate = l.face != 'bare';
    final fx = dx * 4.5, fy = dy * 3;
    final glass = RRect.fromRectAndRadius(Rect.fromLTWH(27 + fx, 48 + fy, 66, 40), const Radius.circular(20));
    if (plate) {
      canvas.drawRRect(
        glass.inflate(1.6),
        Paint()
          ..color = deep.withValues(alpha: .55)
          ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 1.6),
      );
      canvas.drawRRect(
        glass,
        Paint()..shader = const LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color(0xFF242C33), Color(0xFF0B0F13), Color(0xFF05070A)], stops: [0, .55, 1]).createShader(glass.outerRect),
      );
      canvas.save();
      canvas.clipRRect(glass);
      final shine = Path()
        ..moveTo(glass.left - 4, glass.top + 30)
        ..lineTo(glass.left + 26, glass.top - 4)
        ..lineTo(glass.left + 40, glass.top - 4)
        ..lineTo(glass.left + 6, glass.top + 34)
        ..close();
      canvas.drawPath(shine, Paint()..color = Colors.white.withValues(alpha: .075));
      canvas.restore();
      canvas.drawRRect(
        glass,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = .9
          ..color = Colors.white.withValues(alpha: .13),
      );
    }

    // eyes and mouth
    final fg = plate ? Colors.white : const Color(0xFF10151A);
    final glow = Paint()
      ..color = (plate ? _mix(Colors.white, c1, .35) : Colors.transparent).withValues(alpha: plate && !asleep ? .55 : 0)
      ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 3.2);
    final ink = Paint()..color = asleep && plate ? Colors.white.withValues(alpha: .55) : fg;
    final line = Paint()
      ..color = ink.color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3.4
      ..strokeCap = StrokeCap.round;
    final ex = fx + dx * 5, ey = fy + dy * 3.5;
    final open = (1 - blink).clamp(0.08, 1.0);
    for (final cx in const [47.0, 73.0]) {
      final c = Offset(cx + ex, 64 + ey);
      if (asleep) {
        canvas.drawPath(
          Path()
            ..moveTo(c.dx - 6, c.dy)
            ..quadraticBezierTo(c.dx, c.dy + 5, c.dx + 6, c.dy),
          line,
        );
      } else if (happy || l.eyes == 'happy') {
        final arc = Path()
          ..moveTo(c.dx - 6, c.dy + 3)
          ..quadraticBezierTo(c.dx, c.dy - 6, c.dx + 6, c.dy + 3);
        if (plate) canvas.drawPath(arc, Paint()..color = glow.color..style = PaintingStyle.stroke..strokeWidth = 5..strokeCap = StrokeCap.round..maskFilter = glow.maskFilter);
        canvas.drawPath(arc, line);
      } else {
        final (ew, eh) = switch (l.eyes) {
          'round' => (12.4, 12.4),
          'dot' => (8.4, 8.4),
          _ => (9.0, 16.0),
        };
        final wide = state == 'waiting' ? 1.12 : 1.0;
        final eye = RRect.fromRectAndRadius(Rect.fromCenter(center: c, width: ew * wide, height: math.max(2.2, eh * wide * open)), Radius.circular(ew / 2));
        if (plate) canvas.drawRRect(eye.inflate(1.4), glow);
        canvas.drawRRect(eye, ink);
      }
    }
    final m = Offset(60 + ex * .9, 80 + ey * .9);
    if (asleep) {
      canvas.drawCircle(m.translate(0, 1), 2.1, ink);
    } else if (talk > .01) {
      // speaking aloud: its mouth opens and shuts with the words
      canvas.drawRRect(RRect.fromRectAndRadius(Rect.fromCenter(center: m.translate(0, .6), width: 10.5 - talk * 2.2, height: 2.6 + talk * 7.4), const Radius.circular(5)), ink);
    } else if (happy) {
      canvas.drawPath(
        Path()
          ..moveTo(m.dx - 6.5, m.dy - 1.5)
          ..quadraticBezierTo(m.dx, m.dy + 7.5, m.dx + 6.5, m.dy - 1.5)
          ..close(),
        ink,
      );
    } else if (l.mouth == 'open' || state == 'waiting') {
      canvas.drawOval(Rect.fromCenter(center: m, width: 8, height: 6.4), ink);
    } else if (l.mouth != 'none') {
      canvas.drawPath(
        Path()
          ..moveTo(m.dx - 5, m.dy - 1)
          ..quadraticBezierTo(m.dx, m.dy + 2.8, m.dx + 5, m.dy - 1),
        line..strokeWidth = 2.6,
      );
    }
    canvas.restore();
  }

  void _ball(Canvas canvas, Offset c, double r, Color hi, Color mid, Color low, {double squash = 1}) {
    final rect = Rect.fromCenter(center: c, width: r * 2, height: r * 2 * squash);
    canvas.drawOval(rect, Paint()..shader = RadialGradient(center: const Alignment(-.4, -.5), radius: 1.1, colors: [hi, mid, low], stops: const [0, .5, 1]).createShader(rect));
  }

  @override
  bool shouldRepaint(_BodyPainter o) => o.blink != blink || o.talk != talk || o.happy != happy || o.look != look || o.state != state || o.l.key != l.key || o.dark != dark || o.floor != floor;
}

/// Its name, drawn as an outline behind it on the stage.
class OutlineName extends StatelessWidget {
  const OutlineName(this.text, {super.key, required this.color, this.size = 120});
  final String text;
  final Color color;
  final double size;
  @override
  Widget build(BuildContext context) => FittedBox(
    fit: BoxFit.scaleDown,
    child: Text(
      text,
      maxLines: 1,
      style: TextStyle(
        fontSize: size,
        height: 1,
        fontWeight: FontWeight.w800,
        letterSpacing: -size * .04,
        foreground: Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.4
          ..color = color,
      ),
    ),
  );
}
