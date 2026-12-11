// A face of its own, alive (1.74). A picture or a drawing has no rig to pose, so the character itself says how its
// whole figure moves in each moment (look.moves; the names are the engine's peers.MOVE_LOOPS / MOVE_ONCE / MOVE_TRAILS,
// and the Windows page plays the same ones from web/agent.css). Here: where the figure is at a time.
import 'dart:math' as math;

import 'package:flutter/material.dart';

/// Where the figure is: [dx], [dy] in parts of its size (up is negative), [rot] and [turn] in radians ([turn] is about
/// its upright axis), [sx], [sy] its stretch. [mid]: it turns about its middle (a loop, a flip), not its feet.
class Pose {
  const Pose({this.dx = 0, this.dy = 0, this.rot = 0, this.sx = 1, this.sy = 1, this.turn = 0, this.mid = false});
  final double dx, dy, rot, sx, sy, turn;
  final bool mid;
  static const rest = Pose();
}

/// The moves that go on for as long as the moment lasts, and how long one round takes (seconds).
const moveLoops = <String, double>{
  'still': 0,
  'breathe': 3.4,
  'bob': 2.4,
  'sway': 3,
  'hover': 3.2,
  'fly': 4.2,
  'float': 6,
  'hop': 1.3,
  'bounce': .9,
  'wobble': .9,
  'shiver': .16,
  'nod': .8,
  'tilt': 3,
  'lean': 2.6,
  'pace': 5,
  'spin': 2.6,
  'pulse': 1.3,
  'droop': 4,
  'dash': .55,
  'orbit': 2.8,
};

/// The moves played once (joy, oops, hello), and how long each takes (milliseconds).
const moveOnce = <String, int>{'jump': 700, 'loop': 1200, 'twirl': 900, 'zoom': 900, 'wave': 1100, 'flip': 800, 'shake': 600, 'sag': 1400, 'burst': 700, 'bow': 900};
const moveTrails = ['none', 'jet', 'sparkles', 'bubbles', 'smoke', 'hearts', 'stars'];

/// In the air: the jet burns.
const moveAir = {'hover', 'fly', 'float', 'orbit', 'dash'};

const _d = math.pi / 180;

/// The figure at [t] seconds into a move that goes on.
Pose loopPose(String name, double t) {
  final period = moveLoops[name] ?? 0;
  if (period <= 0) return Pose.rest;
  final a = t / period * 2 * math.pi;
  final h = (1 - math.cos(a)) / 2; // 0 → 1 → 0, eased
  final c = math.cos(a);
  switch (name) {
    case 'breathe':
      return Pose(sx: 1 + .025 * h, sy: 1 - .025 * h);
    case 'bob':
      return Pose(dy: -.035 * h);
    case 'sway':
      return Pose(rot: -4 * _d * c);
    case 'hover':
      return Pose(dy: -.02 - .07 * h, rot: -1.5 * _d * c);
    case 'fly':
      return Pose(dx: -.08 * c, dy: -.065 - .045 * math.sin(a), rot: -7 * _d * c);
    case 'float':
      return Pose(dy: -.03 - .07 * h, rot: -2 * _d * c);
    case 'hop':
      final p = (t % period) / period;
      if (p > .55) return Pose.rest;
      final u = p / .55;
      final up = math.sin(math.pi * u);
      return Pose(dy: -.09 * up * up, sx: 1 + .04 * math.sin(math.pi * 2 * u) * (1 - u), sy: 1 - .05 * math.sin(math.pi * 2 * u) * (1 - u));
    case 'bounce':
      return Pose(dy: -.10 * h, sx: 1.06 - .10 * h, sy: .93 + .12 * h);
    case 'wobble':
      return Pose(rot: -7 * _d * c);
    case 'shiver':
      return Pose(dx: -.012 * c);
    case 'nod':
      return Pose(dy: .02 * h, rot: 3 * _d * h, sx: 1 + .01 * h, sy: 1 - .015 * h);
    case 'tilt':
      return Pose(rot: (-8 + 2 * h) * _d, dy: -.01 * h);
    case 'lean':
      return Pose(sx: 1.05 + .015 * h, sy: 1.05 + .015 * h, dy: .02 + .005 * h);
    case 'pace':
      return Pose(dx: -.09 * c, rot: -2 * _d * c);
    case 'spin':
      return Pose(turn: a);
    case 'pulse':
      return Pose(sx: 1 + .06 * h, sy: 1 + .06 * h);
    case 'droop':
      return Pose(rot: -9 * _d, dy: .04 + .01 * h, sx: 1 + .01 * h, sy: .97 - .015 * h);
    case 'dash':
      return Pose(dx: -.06 * c, rot: -5 * _d * c);
    case 'orbit':
      return Pose(dx: .05 * c, dy: -.06 - .05 * math.sin(a));
  }
  return Pose.rest;
}

/// The figure at [p] (0..1) of a move played once.
Pose oncePose(String name, double p) {
  p = p.clamp(0.0, 1.0);
  final arc = math.sin(math.pi * p);
  final e = Curves.easeInOut.transform(p);
  switch (name) {
    case 'jump':
      final sq = math.sin(math.pi * 2 * p) * (1 - p);
      return Pose(dy: -.18 * math.pow(arc, 1.4).toDouble(), sx: 1 + .06 * sq, sy: 1 - .07 * sq);
    case 'loop':
      final a = e * 2 * math.pi;
      return Pose(dx: .10 * math.sin(a), dy: -.12 * (1 - math.cos(a)), rot: -a, mid: true);
    case 'twirl':
      return Pose(turn: e * 4 * math.pi);
    case 'zoom':
      final s = 1 + .38 * math.sin(math.pi * math.min(1.0, p / .8)) * (1 - p * .5);
      return Pose(sx: s, sy: s, dy: .04 * arc);
    case 'wave':
      return Pose(rot: 11 * _d * math.sin(p * 6 * math.pi) * (1 - p * .3));
    case 'flip':
      return Pose(rot: e * 2 * math.pi, mid: true);
    case 'shake':
      return Pose(dx: -.05 * math.sin(p * 5 * math.pi) * (1 - p * .2));
    case 'sag':
      final k = math.pow(arc, .6).toDouble();
      return Pose(dy: .05 * k, rot: -7 * _d * k, sx: 1 + .03 * k, sy: 1 - .07 * k);
    case 'burst':
      final s = 1 + .3 * arc * (1 - p * .6);
      return Pose(sx: s, sy: s);
    case 'bow':
      final k = math.pow(arc, .7).toDouble();
      return Pose(rot: 16 * _d * k, dy: .03 * k);
  }
  return Pose.rest;
}

/// Which of its moves a moment calls for: [state] as the page has it (awake, working, waiting, asleep, lost).
String momentOf(String state, {bool listening = false, bool talking = false, String act = ''}) {
  if (state == 'asleep' || state == 'lost') return 'sleep';
  if (talking) return 'talk';
  if (state == 'waiting') return 'wait';
  if (state == 'working') return act == 'think' || act.isEmpty ? 'think' : 'work';
  return listening ? 'listen' : 'idle';
}

/// What follows it: a jet while it is in the air, or small things rising from under it while it is awake.
class TrailPainter extends CustomPainter {
  TrailPainter(this.kind, this.t, {required this.air, required this.awake});
  final String kind;
  final double t;
  final bool air, awake;

  @override
  void paint(Canvas canvas, Size size) {
    final s = size.width;
    if (kind == 'jet') {
      if (!air) return;
      final f = .85 + .2 * math.sin(t * 31);
      final c = Offset(s / 2, s * 1.0);
      canvas.drawOval(Rect.fromCenter(center: c.translate(0, s * .05 * f), width: s * .14, height: s * .22 * f), Paint()..color = const Color(0xF2FFAB3D));
      canvas.drawOval(Rect.fromCenter(center: c.translate(0, s * .02 * f), width: s * .075, height: s * .13 * f), Paint()..color = const Color(0xF2FFF1B8));
      return;
    }
    if (!awake) return;
    const spots = [(.28, .90), (.70, .93), (.48, .97), (.18, .80), (.82, .82)];
    final color = switch (kind) {
      'sparkles' => const Color(0xFFFFD66B),
      'stars' => const Color(0xFFFFE08A),
      'hearts' => const Color(0xFFFF6F91),
      'bubbles' => const Color(0xFF9FD4FF),
      'smoke' => const Color(0xFF9AA0AD),
      _ => null,
    };
    if (color == null) return;
    for (var i = 0; i < spots.length; i++) {
      final p = ((t / 2.8) + i * .2) % 1; // each rises in turn
      final fade = p < .18 ? p / .18 * .9 : .9 * (1 - (p - .18) / .82);
      final at = Offset(spots[i].$1 * s, spots[i].$2 * s - p * s * .32);
      final r = s * (.016 + .022 * p);
      final paint = Paint()..color = color.withValues(alpha: fade.clamp(0, 1));
      switch (kind) {
        case 'bubbles':
          canvas.drawCircle(at, r * 1.3, paint..style = PaintingStyle.stroke..strokeWidth = s * .012);
        case 'smoke':
          canvas.drawCircle(at, r * 1.6, paint);
        case 'hearts':
          final h = Path()
            ..moveTo(at.dx, at.dy + r * 1.3)
            ..cubicTo(at.dx - r * 2.4, at.dy - r * .3, at.dx - r * 1.1, at.dy - r * 1.9, at.dx, at.dy - r * .6)
            ..cubicTo(at.dx + r * 1.1, at.dy - r * 1.9, at.dx + r * 2.4, at.dy - r * .3, at.dx, at.dy + r * 1.3);
          canvas.drawPath(h, paint);
        default:
          // a four-point spark (a star is the same, a little larger)
          final k = kind == 'stars' ? r * 1.9 : r * 1.5;
          final star = Path()
            ..moveTo(at.dx, at.dy - k)
            ..lineTo(at.dx + k * .3, at.dy - k * .3)
            ..lineTo(at.dx + k, at.dy)
            ..lineTo(at.dx + k * .3, at.dy + k * .3)
            ..lineTo(at.dx, at.dy + k)
            ..lineTo(at.dx - k * .3, at.dy + k * .3)
            ..lineTo(at.dx - k, at.dy)
            ..lineTo(at.dx - k * .3, at.dy - k * .3)
            ..close();
          canvas.drawPath(star, paint);
      }
    }
  }

  @override
  bool shouldRepaint(TrailPainter old) => old.t != t || old.kind != kind || old.air != air || old.awake != awake;
}
