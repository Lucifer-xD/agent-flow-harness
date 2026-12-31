// The AFH mark: six points joined by three strands, the same drawing as the Windows app and the app icon.
// It is the one sign AFH has. Still when nothing happens; while something thinks, loads, runs or listens each
// strand connects to its end point, holds, then lets go (the motion the Windows app has), one after another.
import 'dart:ui' as ui;

import 'package:flutter/material.dart';

class AfhLogo extends StatefulWidget {
  const AfhLogo({super.key, this.width = 96, this.intro = true, this.working = false, this.fast = false, this.knock = 0, this.mono, this.inStep = false});
  final double width;

  /// Draws itself once when it first shows.
  final bool intro;

  /// Something is going on: the strands connect and let go until it ends.
  final bool working;

  /// A quicker beat, for listening to a voice.
  final bool fast;

  /// Changes when something starts waiting for the user: the three end points knock, three times, then rest.
  final int knock;

  /// One flat colour instead of the logo's own (on a coloured ground).
  final Color? mono;

  /// Starts its working beat where the clock is, so a mark that takes the place of another carries on its motion
  /// instead of starting over (the plate under Rafiq, redrawn at each of his steps).
  final bool inStep;

  @override
  State<AfhLogo> createState() => _AfhLogoState();
}

class _AfhLogoState extends State<AfhLogo> with TickerProviderStateMixin {
  late final AnimationController _draw = AnimationController(vsync: this, duration: const Duration(milliseconds: 1500));
  late final AnimationController _flow = AnimationController(vsync: this, duration: Duration(milliseconds: widget.fast ? 2200 : 3200));
  late final AnimationController _knock = AnimationController(vsync: this, duration: const Duration(milliseconds: 3300));

  @override
  void initState() {
    super.initState();
    if (widget.intro) {
      _draw.forward();
    } else {
      _draw.value = 1;
    }
    if (widget.working) {
      if (widget.inStep) _flow.value = (DateTime.now().millisecondsSinceEpoch % _flow.duration!.inMilliseconds) / _flow.duration!.inMilliseconds;
      _flow.repeat();
    }
  }

  @override
  void didUpdateWidget(AfhLogo old) {
    super.didUpdateWidget(old);
    if (widget.working && !_flow.isAnimating) _flow.repeat();
    if (!widget.working && _flow.isAnimating) {
      // finish the beat it is in, then rest connected
      _flow.forward().whenComplete(() {
        if (mounted && !widget.working) _flow.value = 0;
      });
    }
    if (widget.knock != old.knock && widget.knock > 0) _knock.forward(from: 0);
  }

  @override
  void dispose() {
    _draw.dispose();
    _flow.dispose();
    _knock.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return RepaintBoundary(
      child: CustomPaint(
        size: Size(widget.width, widget.width * 140 / 240),
        painter: _MarkPainter(_draw, _flow, _knock, widget.mono),
      ),
    );
  }
}

class _Strand {
  _Strand(List<double> p, this.from, this.to, this.phase) : a = Offset(p[0], p[1]), b = Offset(p[p.length - 2], p[p.length - 1]) {
    path = Path()..moveTo(p[0], p[1]);
    for (var k = 2; k + 5 < p.length; k += 6) {
      path.cubicTo(p[k], p[k + 1], p[k + 2], p[k + 3], p[k + 4], p[k + 5]);
    }
    metric = path.computeMetrics().first;
  }
  final Color from, to;
  final Offset a, b;

  /// Where in the beat this strand starts, so the three never move together.
  final double phase;
  late final Path path;
  late final ui.PathMetric metric;
}

// drawn back to front: pink, coral, amber
final _strands = [
  _Strand([46, 112, 108, 112, 116, 66, 146, 66, 172, 66, 170, 112, 194, 112], const Color(0xFFFF3D8A), const Color(0xFFE0169A), 0),
  _Strand([46, 70, 92, 70, 98, 58, 120, 60, 150, 63, 152, 82, 194, 70], const Color(0xFFFF7747), const Color(0xFFFF4A68), 1.05 / 3.2),
  _Strand([46, 28, 104, 28, 108, 74, 134, 74, 160, 74, 164, 28, 194, 28], const Color(0xFFFFB11F), const Color(0xFFFF7A3D), 2.1 / 3.2),
];

const _ease = Cubic(.65, 0, .35, 1);

/// Where one strand is in its working beat ([k] 0..1): how much of it is drawn (from, to), and how big its first and
/// last points are, and how solid the last one is. It connects, holds, then lets go from its first point.
(double, double, double, double, double) _beat(double k) {
  var from = 0.0, to = 1.0, right = 1.0, rightOp = 1.0;
  if (k < .38) {
    to = _ease.transform(k / .38); // connects
  } else if (k > .58) {
    from = _ease.transform((k - .58) / .42); // lets go from its first point
  }
  final left = k < .06 ? 1 + .25 * (k / .06) : (k < .2 ? 1.25 - .25 * ((k - .06) / .14) : 1.0);
  if (k < .3) {
    right = .85;
    rightOp = .6;
  } else if (k < .4) {
    final u = (k - .3) / .1;
    right = .85 + .45 * u;
    rightOp = .6 + .4 * u;
  } else if (k < .58) {
    right = 1.3 - .3 * ((k - .4) / .18);
  } else {
    final u = (k - .58) / .42;
    right = 1 - .15 * u;
    rightOp = 1 - .4 * u;
  }
  return (from, to, left, right, rightOp);
}

void _strandOn(Canvas canvas, _Strand st, double from, double to, double left, double right, double rightOp, Color? mono) {
  final len = st.metric.length;
  if (to > from) {
    canvas.drawPath(
      st.metric.extractPath(len * from, len * to),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 18
        ..strokeCap = StrokeCap.round
        ..shader = mono != null ? null : ui.Gradient.linear(const Offset(46, 0), const Offset(194, 0), [st.from, st.to])
        ..color = mono ?? const Color(0xFFFFFFFF),
    );
  }
  canvas.drawCircle(st.a, 15 * left, Paint()..color = mono ?? st.from);
  canvas.drawCircle(st.b, 15 * right, Paint()..color = (mono ?? st.to).withValues(alpha: rightOp));
}

/// The mark at one moment of its working beat ([flow] 0..1), on its own 240 × 140 sheet: for where it works inside
/// another drawing (Rafiq's visor while he thinks). The very same strands and beat as [AfhLogo]: never a second drawing.
void paintAfhMark(Canvas canvas, double flow, {Color? mono}) {
  for (final st in _strands) {
    final (from, to, left, right, rightOp) = _beat((flow + st.phase) % 1.0);
    _strandOn(canvas, st, from, to, left, right, rightOp, mono);
  }
}

class _MarkPainter extends CustomPainter {
  _MarkPainter(this.draw, this.flow, this.knock, this.mono) : super(repaint: Listenable.merge([draw, flow, knock]));
  final Animation<double> draw, flow, knock;
  final Color? mono;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 240);
    final t = Curves.easeInOutCubic.transform(draw.value);
    final moving = flow.value > 0 || flow.status == AnimationStatus.forward;
    for (var i = 0; i < _strands.length; i++) {
      final st = _strands[i];
      var from = 0.0, to = 1.0, left = 1.0, right = 1.0, rightOp = 1.0;
      if (draw.value < 1) {
        // the first time: each strand draws across, a little after the one before; its points pop in
        to = ((t * 1.35) - i * .12).clamp(0.0, 1.0);
        left = Curves.easeOutBack.transform(((t * 3) - i * .25).clamp(0.0, 1.0));
        right = Curves.easeOutBack.transform(((to - .85) / .15).clamp(0.0, 1.0));
      } else if (moving) {
        (from, to, left, right, rightOp) = _beat((flow.value + st.phase) % 1.0);
      }
      if (knock.isAnimating) {
        // three knocks of 1.1 s, each end point a moment after the one above it
        final u = ((knock.value * 3 - (2 - i) * .11) % 1.0).clamp(0.0, 1.0);
        right *= 1 + .45 * (u < .4 ? Curves.easeOut.transform(u / .4) : 1 - Curves.easeOut.transform((u - .4) / .6));
      }
      _strandOn(canvas, st, from, to, left, right, rightOp, mono);
    }
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.mono != mono;
}
