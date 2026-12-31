// Rafiq's body: a soft little character drawn by hand, alive. It breathes, blinks, follows a finger, hops when it
// has something to say, looks around while it works and sleeps when its computer is off. It can be one of eight bodies
// with things to wear; it feels with its whole body (a laugh jumps, love pulses, sad shrinks), moves the way its
// personality does when idle, and leans in to read along while you type.
// Since 3.9.0 his own look is an ink stone with an open face, bone-white eyes and a crest: three strands in the colours of
// AFH's mark, each ending in a point (the same lines as the Windows app's). The crest says what he is doing: still when
// he is awake, its points swelling in turn while he thinks, a light running along it while he works, raised when he
// waits for you, down when he sleeps. A look that keeps its visor thinks in AFH's own mark, working across the glass.
import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/physics.dart';
import 'package:flutter_svg/flutter_svg.dart';

import '../core/rafiq.dart';
import 'mark.dart';
import 'motion.dart';
import 'rafiq_cast.dart';
import 'rafiq_moves.dart';

Color _mix(Color a, Color b, double t) => Color.lerp(a, b, t)!;

/// A feeling to show: an emoji (or a mood name), how strongly (below 1 a hint, while you are still typing), and a number
/// that changes each time it should play.
typedef Feel = (String what, double strength, int n);

final _pictures = <int, Uint8List?>{};

/// One clear pixel: what shows for a picture that can't be read.
final kTransparentImage = base64Decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==');

/// The bytes of a face that is a real picture (`data:image/…;base64,`), null when the face is a drawing.
Uint8List? facePicture(String avatar) {
  if (!avatar.startsWith('data:image/')) return null;
  final key = Object.hash(avatar.length, avatar.hashCode);
  if (_pictures.containsKey(key)) return _pictures[key];
  if (_pictures.length > 6) _pictures.clear();
  Uint8List? bytes;
  try {
    bytes = base64Decode(avatar.substring(avatar.indexOf(',') + 1));
  } catch (_) {}
  return _pictures[key] = bytes;
}

class RafiqFace extends StatefulWidget {
  const RafiqFace(
    this.look, {
    super.key,
    this.size = 120,
    this.state = 'awake',
    this.alive = true,
    this.joy = 0,
    this.floor = true,
    this.touch = false,
    this.talk,
    this.feel,
    this.gaze,
    this.lean = 0,
    this.idle = false,
    this.act = '',
  });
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

  /// Plays with the whole body each time its number changes.
  final Feel? feel;

  /// Where it looks (-1..1 each way), while it reads along; null = its own way.
  final Offset? gaze;

  /// Leaning in (0..1), while you type.
  final double lean;

  /// Moves the way its personality does now and then, when nothing else is going on.
  final bool idle;

  /// What it is doing while it works, played with its eyes and its body: search | read | write | run | think |
  /// browse | wait. Empty: its eyes wander the way they always did.
  final String act;

  @override
  State<RafiqFace> createState() => _RafiqFaceState();
}

class _RafiqFaceState extends State<RafiqFace> with TickerProviderStateMixin {
  late final _breath = AnimationController(vsync: this, duration: const Duration(milliseconds: 3800));
  late final _blink = AnimationController(vsync: this, duration: const Duration(milliseconds: 150));
  late final _hop = AnimationController(vsync: this, duration: const Duration(milliseconds: 1050));
  late final _think = AnimationController(vsync: this, duration: const Duration(milliseconds: 2600));
  // his crest's beat while he works: the beat of AFH's mark
  late final _crest = AnimationController(vsync: this, duration: const Duration(milliseconds: 3200));
  late final _feel = AnimationController(vsync: this, duration: const Duration(milliseconds: 1500));
  late final _idle = AnimationController(vsync: this, duration: const Duration(milliseconds: 1700));
  late final _lean = AnimationController(vsync: this, duration: const Duration(milliseconds: 420));
  late final _gaze = AnimationController.unbounded(vsync: this);
  // a face of its own, alive: the clock its character's moves run on, and the one being played once
  late final _clock = AnimationController(vsync: this, duration: const Duration(hours: 1));
  late final _once = AnimationController(vsync: this, duration: const Duration(milliseconds: 900));
  String _onceMove = '';
  bool get _hasMoves => widget.look.avatar.isNotEmpty && widget.look.moves.isNotEmpty;

  /// Plays the move its character has for joy, oops or hello. False when it has none (the built-in one plays).
  bool _playOnce(String moment) {
    final m = _hasMoves ? widget.look.moves[moment] : null;
    if (m == null || !moveOnce.containsKey(m) || calmOf(context)) return false;
    _onceMove = m;
    _once.duration = Duration(milliseconds: moveOnce[m]!);
    _once.forward(from: 0);
    return true;
  }

  Offset _look = Offset.zero, _from = Offset.zero;
  Timer? _next, _nextIdle;
  String _feelWhat = '', _mood = '', _move = '';
  double _strength = 1;
  final _rnd = math.Random();

  @override
  void initState() {
    super.initState();
    _gaze.addListener(() => setState(() => _look = Offset.lerp(_from, Offset.zero, _gaze.value.clamp(0, 1.2))!));
    _lean.value = widget.lean;
  }

  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _run();
    // born feeling something (a picture of it feeling, say): play it once
    final f = widget.feel;
    if (!_started && f != null && f.$1.isNotEmpty) _play(f.$1, f.$2);
    if (!_started && widget.idle && widget.state != 'asleep' && widget.state != 'lost') {
      // the page just opened: its signature move, once
      Timer(const Duration(milliseconds: 450), () => mounted ? _playOnce('hello') : null);
    }
    _started = true;
  }

  @override
  void didUpdateWidget(RafiqFace old) {
    super.didUpdateWidget(old);
    if (old.joy != widget.joy && widget.state != 'asleep') {
      if (!_playOnce('joy')) _hop.forward(from: 0);
      Tap.light();
    }
    if (old.state != 'lost' && widget.state == 'lost') _playOnce('oops');
    final f = widget.feel;
    if (f != null && f.$3 != old.feel?.$3 && f.$1.isNotEmpty && widget.state != 'asleep' && widget.state != 'lost') _play(f.$1, f.$2);
    if (old.lean != widget.lean) {
      calmOf(context) ? _lean.value = widget.lean : _lean.animateTo(widget.lean, curve: Curves.easeOutBack);
    }
    if (old.state != widget.state || old.alive != widget.alive || old.idle != widget.idle || old.look.persona != widget.look.persona || old.look.key != widget.look.key) _run();
  }

  void _play(String what, double strength) {
    final mood = const {'laugh', 'love', 'surprise', 'sad', 'wink', 'hype', 'agree', 'bow', 'think'}.contains(what) ? what : moodOf(what);
    if (mood.isEmpty) return;
    _feelWhat = what;
    _mood = mood;
    _strength = strength.clamp(.2, 1);
    _feel.duration = Duration(milliseconds: strength < 1 ? 1300 : (mood == 'laugh' || mood == 'hype' ? 1500 : 1700));
    if (calmOf(context)) {
      // still: only its face says it, for a moment
      _feel.value = .5;
      Timer(const Duration(milliseconds: 1200), () => mounted ? setState(() => _feel.value = 0) : null);
    } else {
      _feel.forward(from: 0);
    }
    if (strength >= 1) Tap.light();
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
      if (!_crest.isAnimating) _crest.repeat();
    } else {
      _think.stop();
      _think.value = 0;
      _crest.stop();
      _crest.value = 0;
    }
    if (_hasMoves && widget.alive && !calm) {
      if (!_clock.isAnimating) _clock.repeat();
    } else {
      _clock.stop();
    }
    _next?.cancel();
    if (widget.alive && awake && !calm) _blinkLater();
    _nextIdle?.cancel();
    if (widget.idle && widget.alive && awake && !calm && widget.state != 'working') _idleLater(first: true);
  }

  void _idleLater({bool first = false}) {
    final p = personaOf(widget.look);
    final wait = (first ? p.every * .5 : p.every * (.7 + _rnd.nextDouble() * .6)).round();
    _nextIdle = Timer(Duration(milliseconds: wait), () {
      if (!mounted) return;
      // nothing else is going on: not feeling something, not reading along, not touched
      if (!_feel.isAnimating && widget.lean < .1 && !_hop.isAnimating) {
        _move = p.idle[_rnd.nextInt(p.idle.length)];
        _idle.duration = Duration(milliseconds: _move == 'doze' || _move == 'stretch' ? 2400 : 1700);
        _idle.forward(from: 0);
      }
      _idleLater();
    });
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
    _nextIdle?.cancel();
    for (final c in [_breath, _blink, _hop, _think, _crest, _feel, _idle, _lean, _gaze, _clock, _once]) {
      c.dispose();
    }
    super.dispose();
  }

  /// A real picture it took as its face (who it was asked to look like), or a face it drew.
  Widget _ownFace(double s, double talk) => Padding(
    padding: EdgeInsets.all(s * (.04 - .012 * talk)), // no mouth of its own to move: it swells a little with each word
    child: widget.look.avatar.startsWith('data:image/')
        ? Image.memory(facePicture(widget.look.avatar) ?? kTransparentImage, width: s, height: s, fit: BoxFit.contain, alignment: Alignment.bottomCenter, gaplessPlayback: true, filterQuality: FilterQuality.medium)
        : SvgPicture.string(widget.look.avatar, width: s, height: s, fit: BoxFit.contain, placeholderBuilder: (_) => SizedBox(width: s, height: s)),
  );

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
        animation: Listenable.merge([_blink, _hop, _think, _crest, _feel, _idle, _lean, _clock, _once, ?widget.talk]),
        builder: (_, _) {
          final hop = _hop.isAnimating ? _hop.value : 0.0;
          // a hop: down a little, up high, land, settle
          var up = hop == 0 ? 0.0 : math.sin(hop * math.pi) * (1 - hop * .35) * math.sin(hop * math.pi * 2.2).abs();
          var squash = hop == 0 ? 0.0 : math.sin(hop * math.pi * 4) * (1 - hop) * .07;
          final think = _think.isAnimating ? _think.value : 0.0;
          var glance = widget.state == 'working' ? Offset(math.sin(think * math.pi * 2) * .55, math.sin(think * math.pi * 4) * .12 - .1) : Offset.zero;
          final talk = widget.talk?.value ?? 0.0;
          var rot = 0.0, dx = 0.0, flip = 1.0, grow = 0.0, arm = 0.0, sleepy = 0.0;
          var mood = '';

          // at work: its eyes and its body play what it is doing
          if (widget.state == 'working' && think > 0 && widget.act.isNotEmpty) {
            final a = think * math.pi * 2;
            switch (widget.act) {
              case 'search':
                // looking for it: a wide sweep, its head following
                glance = Offset(math.sin(a) * .95, -.05 + math.sin(a * 2) * .1);
                rot += math.sin(a) * .06;
              case 'read':
                // reading: along a line, then down to the next
                final line = (think * 3) % 1;
                glance = Offset((line * 2 - 1) * .8, .3 + (think * 3).floor() * .14);
              case 'write':
                // writing: eyes down on its words, tapping away
                glance = Offset(math.sin(a * 4) * .3, .75);
                up += math.sin(a * 6).abs() * .035;
              case 'run':
                // something is running: it bobs to it
                glance = const Offset(0, .15);
                up += math.sin(a * 2).abs() * .11;
                squash += math.sin(a * 4) * .03;
              case 'think':
                // thinking it through: head tilted, eyes up and away
                rot -= .1 + math.sin(a) * .02;
                glance = Offset(-.55 + math.sin(a) * .18, -.7);
              case 'browse':
                // around a page
                glance = Offset(math.sin(a) * .8, math.cos(a) * .45);
              case 'wait':
                // it needs you: a wave now and then
                arm = math.max(0.0, math.sin(a)) * (.75 + .25 * math.sin(a * 8));
            }
          }

          // the whole body feels it
          final f = _feel.value;
          if (f > 0 && f < 1) {
            final k = _strength, hint = k < 1;
            final env = math.min(1.0, math.min(f * 6, (1 - f) * 5));
            final m = hint ? .4 * k : 1.0;
            mood = _mood;
            switch (_mood) {
              case 'laugh':
                up += math.sin(f * math.pi * 4).abs() * (1 - f) * .3 * m;
                rot += math.sin(f * math.pi * 8) * (1 - f) * .13 * m;
                arm = env * m;
              case 'love':
                grow += math.sin(f * math.pi * 3).abs() * .07 * env * m;
                up += .05 * env * m;
              case 'surprise':
                up += (f < .2 ? f / .2 : math.max(0.0, 1 - (f - .2) / .35)) * .32 * m;
                grow += .05 * env * m;
              case 'sad':
                squash += .08 * env * m;
                dx += math.sin(f * math.pi * 26) * 1.4 * env * m;
                glance += Offset(0, .5 * env);
              case 'wink':
                rot += .12 * env * m;
              case 'hype':
                up += math.sin(f * math.pi * 2).abs() * .42 * (1 - f * .4) * m;
                if (!hint && f < .5) flip = math.cos(f * 4 * math.pi);
                arm = env * m;
              case 'agree':
                squash += math.sin(f * math.pi * 5) * (1 - f) * .06 * m;
                rot += math.sin(f * math.pi * 5) * (1 - f) * .03 * m;
              case 'bow':
                squash += .1 * env * m;
                rot += .06 * env * m;
              case 'think':
                rot -= .12 * env * m;
                glance += Offset(-.6 * env, -.7 * env);
            }
          }

          // its personality, when idle
          final i = _idle.value;
          if (i > 0 && i < 1 && _move.isNotEmpty) {
            final e = math.sin(i * math.pi);
            switch (_move) {
              case 'bounce':
                up += math.sin(i * math.pi * 2).abs() * .12;
              case 'wiggle':
                rot += math.sin(i * math.pi * 6) * .09 * (1 - i);
              case 'spin':
                flip = math.cos(i * 2 * math.pi);
                up += .06 * e;
              case 'lookaround':
                glance += Offset(math.sin(i * math.pi * 2) * .9, -.15 * e);
              case 'float':
                up += .1 * e;
              case 'squish':
                squash += math.sin(i * math.pi * 3) * .09 * (1 - i);
              case 'stretch':
                squash -= .09 * e;
                arm = e;
              case 'doze':
                sleepy = .75 * e;
                rot += .07 * e;
              case 'scan':
                glance += Offset((i * 2 - 1) * .95, -.1);
              case 'proud':
                grow += .07 * e;
                up += .03 * e;
                rot -= .03 * e;
              case 'groove':
                rot += math.sin(i * math.pi * 4) * .1;
                dx += math.sin(i * math.pi * 4) * 3;
              case 'wave':
                arm = e * (.75 + .25 * math.sin(i * math.pi * 8));
            }
          }

          // reading along while you type: leaning in, eyes on your words
          final lean = _lean.value;
          if (widget.gaze != null) glance = Offset.lerp(glance, widget.gaze!, math.min(1.0, lean.abs() + .3))!;
          final scale = 1 + grow + .05 * lean;
          // a face of its own: where its character's move puts it right now (rafiq_moves.dart)
          var pose = Pose.rest;
          var moment = '';
          final seconds = _clock.value * 3600;
          if (_hasMoves && _clock.isAnimating) {
            moment = momentOf(widget.state, listening: lean > .1, talking: talk > .05, act: widget.act);
            pose = _once.isAnimating ? oncePose(_onceMove, _once.value) : loopPose(widget.look.moves[moment] ?? 'still', seconds);
          }
          final trail = _hasMoves ? (widget.look.moves['trail'] ?? 'none') : 'none';
          return Transform.translate(
            offset: Offset(dx * s / 120 + pose.dx * s, -up * s * .2 + lean * s * .03 + pose.dy * s),
            child: Transform(
              alignment: pose.mid ? Alignment.center : Alignment.bottomCenter,
              transform: Matrix4.identity()
                ..setEntry(3, 2, pose.turn == 0 ? 0 : .0012)
                ..rotateZ(rot + pose.rot)
                ..rotateY(pose.turn)
                ..scaleByDouble((1 + squash) * scale * flip * pose.sx, (1 - squash) * scale * pose.sy, 1, 1),
              child: own && trail != 'none' && _clock.isAnimating
                  ? Stack(
                      clipBehavior: Clip.none,
                      children: [
                        Positioned.fill(
                          child: CustomPaint(
                            painter: TrailPainter(trail, seconds, air: moveAir.contains(widget.look.moves[moment]), awake: widget.state != 'asleep' && widget.state != 'lost'),
                          ),
                        ),
                        _ownFace(s, talk),
                      ],
                    )
                  : own
                  ? _ownFace(s, talk)
                  : CustomPaint(
                      size: Size.square(s),
                      painter: _BodyPainter(
                        widget.look,
                        state: widget.state,
                        blink: math.max(_blink.value, sleepy),
                        happy: hop > 0 && hop < .8,
                        talk: talk,
                        look: _look + glance,
                        floor: widget.floor,
                        dark: Theme.of(context).brightness == Brightness.dark,
                        mood: mood,
                        arm: arm,
                        pulse: _crest.isAnimating ? _crest.value : -1,
                        sign: widget.act == 'wait' ? '' : (widget.act == 'think' || widget.act.isEmpty ? 'think' : 'work'),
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
          // what it feels floats up off it
          if (s >= 40 && !calmOf(context))
            Positioned.fill(
              child: IgnorePointer(
                child: AnimatedBuilder(
                  animation: _feel,
                  builder: (_, _) {
                    final f = _feel.value;
                    if (f <= 0 || f >= 1 || _strength < 1 || _feelWhat.isEmpty) return const SizedBox.shrink();
                    final glyph = _feelWhat.length > 8 ? '✨' : _feelWhat; // a mood name has no glyph of its own
                    return Stack(
                      clipBehavior: Clip.none,
                      children: [
                        for (final (j, (x, d)) in const [(-.34, 0.0), (.36, .12), (.02, .24)].indexed)
                          () {
                            final t = ((f - d) / .76).clamp(0.0, 1.0);
                            return Positioned(
                              left: s * (.5 + x * (.6 + t * .6)) - s * .09,
                              top: s * (.32 - t * .55),
                              child: Opacity(
                                opacity: (math.sin(t * math.pi) * 1.2).clamp(0.0, 1.0),
                                child: Transform.scale(
                                  scale: .55 + t * .6 + j * .08,
                                  child: Text(glyph, style: TextStyle(fontSize: s * .18, height: 1)),
                                ),
                              ),
                            );
                          }(),
                      ],
                    );
                  },
                ),
              ),
            ),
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
  _BodyPainter(
    this.l, {
    required this.state,
    required this.blink,
    required this.happy,
    required this.look,
    required this.floor,
    required this.dark,
    this.talk = 0,
    this.mood = '',
    this.arm = 0,
    this.pulse = -1,
    this.sign = '',
  });
  final RafiqLook l;
  final String state, mood;
  final double blink, talk, arm;

  /// Where his crest is in its beat while he works (0..1), below 0 when it is still; and what the beat says:
  /// think (its points swell in turn; on a visor AFH's mark works) | work (a light runs along it) | '' (nothing).
  final double pulse;
  final String sign;
  final bool happy, floor, dark;
  final Offset look;

  static Paint _stroke(Color c, double w) => Paint()
    ..color = c
    ..style = PaintingStyle.stroke
    ..strokeWidth = w
    ..strokeCap = StrokeCap.round
    ..strokeJoin = StrokeJoin.round;

  @override
  void paint(Canvas canvas, Size size) {
    final k = size.width / 120;
    canvas.save();
    canvas.scale(k);
    final asleep = state == 'asleep' || state == 'lost';
    var c1 = Color(l.body), c2 = Color(l.body2), cw = Color(l.wear2);
    if (asleep) {
      const grey = Color(0xFF7C8791);
      c1 = _mix(c1, grey, .55);
      c2 = _mix(c2, const Color(0xFF4A535C), .55);
      cw = _mix(cw, grey, .5);
    }
    // an ink body with an open face is a soft stone, not a glossy toy: its lights are low
    final soft = l.face == 'bare' && l.darkBody;
    final hi = _mix(c1, Colors.white, soft ? .2 : .42), deep = _mix(c2, Colors.black, .28);
    final kind = l.kind;
    // its frame on the sheet, by shape
    var (x, y, w, h, r) = switch (l.shape) {
      'round' => (16.0, 24.0, 88.0, 84.0, 42.0),
      'square' => (17.0, 28.0, 86.0, 80.0, 21.0),
      'tall' => (24.0, 16.0, 72.0, 92.0, 30.0),
      'wide' => (8.0, 38.0, 104.0, 70.0, 32.0),
      'stone' => (21.0, 40.0, 78.0, 66.0, 27.0),
      _ => (14.0, 28.0, 92.0, 80.0, 34.0),
    };
    if (kind == 'robot') {
      // on legs: a shorter, squarer box
      h -= 16;
      r = math.min(r, 15);
    }
    final cx = x + w / 2, top = y, bot = y + h, left = x, right = x + w;
    final frame = Rect.fromLTWH(x, y, w, h);

    // its outline
    final Path body;
    switch (kind) {
      case 'ball':
        body = Path()..addOval(frame);
      case 'egg' || 'pear':
        final nar = kind == 'pear' ? .2 : .34, at = kind == 'pear' ? .68 : .6;
        body = Path()
          ..moveTo(cx, top)
          ..cubicTo(cx + w * nar, top, right, top + h * (at - .26), right, top + h * at)
          ..cubicTo(right, top + h * .92, cx + w * .3, bot, cx, bot)
          ..cubicTo(cx - w * .3, bot, left, top + h * .92, left, top + h * at)
          ..cubicTo(left, top + h * (at - .26), cx - w * nar, top, cx, top)
          ..close();
      case 'ghost':
        final rad = math.min(w / 2, h * .6);
        body = Path()
          ..moveTo(left, bot - 4)
          ..lineTo(left, top + rad)
          ..arcToPoint(Offset(right, top + rad), radius: Radius.elliptical(w / 2, rad))
          ..lineTo(right, bot - 4);
        const n = 4;
        final seg = w / n;
        for (var j = 0; j < n; j++) {
          final x0 = right - seg * j;
          body.quadraticBezierTo(x0 - seg * .25, bot + 5, x0 - seg * .5, bot - 2);
          body.quadraticBezierTo(x0 - seg * .75, bot - 9, x0 - seg, bot - 4);
        }
        body.close();
      case 'cloud':
        var p = Path()..addRRect(RRect.fromRectAndRadius(Rect.fromLTWH(left + w * .04, top + h * .42, w * .92, h * .58), Radius.circular(h * .29)));
        for (final (ox, oy, rr) in const [(-.26, .5, .3), (0.0, .34, .4), (.26, .48, .32)]) {
          p = Path.combine(PathOperation.union, p, Path()..addOval(Rect.fromCircle(center: Offset(cx + w * ox, top + h * oy), radius: h * rr)));
        }
        body = p;
      case 'mushroom':
        // the stem is its body; the cap goes on after
        body = Path()..addRRect(RRect.fromRectAndRadius(Rect.fromLTRB(cx - w * .32, top + h * .4, cx + w * .32, bot), Radius.circular(w * .2)));
      default:
        body = Path()..addRRect(RRect.fromRectAndRadius(frame, Radius.circular(r)));
    }
    final box = body.getBounds();
    // its head: the top of what is drawn, where things sit
    final head = switch (kind) {
      'cloud' => top - h * .06,
      'mushroom' => top - 4,
      _ => top,
    };
    // its face, by body
    final fcy = switch (kind) {
      'egg' || 'pear' => top + h * .6,
      'ghost' => top + h * .45,
      'cloud' => top + h * .6,
      'mushroom' => top + h * .7,
      _ => top + h * (l.shape == 'stone' ? .59 : .5),
    };
    final half = switch (kind) {
      'mushroom' => w * .32,
      'egg' => w * .46,
      'pear' => w * .44,
      _ => w / 2,
    };
    final pw = math.min(66.0, half * 2 - 14), ph = kind == 'mushroom' ? 32.0 : 40.0;
    final dx = look.dx, dy = look.dy;
    // his crest needs room over his head: with it on, the whole figure stands a little smaller, so it stays in the picture
    final fit = l.wearsCrest ? math.min(1.0, 110 / (149 - head)) : 1.0;
    if (fit < 1) {
      canvas.translate(60, 114);
      canvas.scale(fit);
      canvas.translate(-60, -114);
    }

    // the floor under it
    if (floor) {
      canvas.drawOval(
        Rect.fromCenter(center: const Offset(60, 114.5), width: kind == 'ghost' || kind == 'cloud' ? 52 : 70, height: 9),
        Paint()
          ..color = Colors.black.withValues(alpha: (dark ? .5 : .2) * (kind == 'ghost' ? .6 : 1))
          ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 5),
      );
    }

    // on top of its head, behind it
    switch (l.extra) {
      case 'halo':
        final ring = Rect.fromCenter(center: Offset(cx, head - 8), width: 50, height: 13);
        canvas.drawOval(
          ring,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 4.4
            ..shader = const LinearGradient(colors: [Color(0xFFFFF4B8), Color(0xFFFFD34D), Color(0xFFE0A100)]).createShader(ring),
        );
      case 'cat':
        for (final sgn in const [-1.0, 1.0]) {
          final ear = Path()
            ..moveTo(cx + sgn * 10, head + 8)
            ..lineTo(cx + sgn * 30, head - 14)
            ..lineTo(cx + sgn * 34, head + 16)
            ..close();
          canvas.drawPath(ear, Paint()..shader = LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [c1, c2]).createShader(ear.getBounds()));
          final inner = Path()
            ..moveTo(cx + sgn * 16, head + 8)
            ..lineTo(cx + sgn * 29, head - 6)
            ..lineTo(cx + sgn * 30, head + 12)
            ..close();
          canvas.drawPath(inner, Paint()..color = const Color(0xFFFFB3C1).withValues(alpha: .85));
        }
      case 'bunny':
        for (final sgn in const [-1.0, 1.0]) {
          canvas.save();
          canvas.translate(cx + sgn * 13, head - 12);
          canvas.rotate(sgn * .16 + dx * .05);
          final ear = Rect.fromCenter(center: Offset.zero, width: 15, height: 40);
          canvas.drawOval(ear, Paint()..shader = LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [hi, c1]).createShader(ear));
          canvas.drawOval(Rect.fromCenter(center: const Offset(0, 1), width: 7, height: 28), Paint()..color = const Color(0xFFFF9EB5).withValues(alpha: .8));
          canvas.restore();
        }
      case 'bear':
        for (final sgn in const [-1.0, 1.0]) {
          final c = Offset(cx + sgn * w * .34, head + 6);
          _ball(canvas, c, 11, hi, c1, c2);
          canvas.drawCircle(c.translate(0, 1), 5.5, Paint()..color = deep.withValues(alpha: .7));
        }
      case 'horns':
        for (final sgn in const [-1.0, 1.0]) {
          final horn = Path()
            ..moveTo(cx + sgn * 12, head + 8)
            ..quadraticBezierTo(cx + sgn * 20, head - 4, cx + sgn * 30, head - 16)
            ..quadraticBezierTo(cx + sgn * 30, head + 2, cx + sgn * 26, head + 10)
            ..close();
          canvas.drawPath(horn, Paint()..shader = const LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [Color(0xFFFFF1D6), Color(0xFFD9B98A)]).createShader(horn.getBounds()));
        }
      case 'none':
        break;
      default:
        // his crest: the three strands of AFH's mark (what an older AFH calls a tuft or an antenna is the crest too)
        _crestOn(canvas, cx, head, dx, asleep);
    }

    // feet or legs, behind the body
    switch (kind) {
      case 'ghost' || 'cloud':
        break;
      case 'robot':
        for (final sgn in const [-1.0, 1.0]) {
          final lx = cx + sgn * 16;
          canvas.drawRRect(RRect.fromRectAndRadius(Rect.fromLTWH(lx - 4, bot - 4, 8, 112 - bot), const Radius.circular(4)), Paint()..color = deep);
          _ball(canvas, Offset(lx + sgn * 2, 111), 8, c1, c2, deep, squash: .55);
        }
      default:
        final spread = math.min(l.shape == 'stone' ? 15.0 : 19.0, half * .5);
        for (final sgn in const [-1.0, 1.0]) {
          _ball(canvas, Offset(cx + sgn * spread, bot - 1.5), kind == 'mushroom' ? 8.5 : 10.5, c1, c2, deep, squash: .72);
        }
    }
    // arms: the right one lifts when it laughs, cheers or waves
    if (kind != 'cloud') {
      final ay = fcy + (l.shape == 'stone' ? 1 : 6), ar = kind == 'ghost' ? 6.5 : (kind == 'mushroom' ? 6.5 : (l.shape == 'stone' ? 7.5 : 8.2));
      final ax = cx - half + 1.5, bx = cx + half - 1.5;
      _ball(canvas, Offset(ax, ay), ar, hi, c1, c2, squash: 1.12);
      _ball(canvas, Offset(bx + arm * 6, ay - arm * 26), ar, c1, c2, deep, squash: 1.12 - arm * .2);
    }

    // the body: lit from the upper left
    canvas.drawPath(
      body,
      Paint()..shader = RadialGradient(center: const Alignment(-.45, -.6), radius: 1.15, colors: [hi, c1, c2, deep], stops: const [0, .34, .78, 1]).createShader(box),
    );
    canvas.save();
    canvas.clipPath(body);
    // the shade down its right side and under it
    canvas.drawPath(
      body.shift(const Offset(-9, -11)),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 16
        ..color = deep.withValues(alpha: .5)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 9),
    );
    // the light along its top left edge
    canvas.drawPath(
      body.shift(const Offset(5, 6)),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 7
        ..color = Colors.white.withValues(alpha: soft ? .13 : .34)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 5),
    );
    // a gloss
    canvas.drawOval(
      Rect.fromLTWH(box.left + box.width * .14, box.top + box.height * .07, box.width * .42, box.height * .16),
      Paint()
        ..color = Colors.white.withValues(alpha: soft ? .12 : .38)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 4.5),
    );
    if (kind == 'robot') {
      // a panel line and two lights
      canvas.drawLine(Offset(left + 8, bot - 12), Offset(right - 8, bot - 12), _stroke(deep.withValues(alpha: .45), 1.4));
      canvas.drawCircle(Offset(right - 16, bot - 6.5), 2.2, Paint()..color = const Color(0xFF7CFFB2));
      canvas.drawCircle(Offset(right - 23, bot - 6.5), 2.2, Paint()..color = const Color(0xFFFFC15E));
    }
    canvas.restore();

    if (kind == 'mushroom') {
      // its cap, with spots
      final capR = Rect.fromLTRB(left - 6, head, right + 6, top + h * .5);
      final cap = Path()
        ..moveTo(capR.left, capR.bottom - 4)
        ..cubicTo(capR.left, capR.top - 6, capR.right, capR.top - 6, capR.right, capR.bottom - 4)
        ..quadraticBezierTo(cx, capR.bottom + 7, capR.left, capR.bottom - 4)
        ..close();
      final chi = _mix(cw, Colors.white, .35), cdeep = _mix(cw, Colors.black, .3);
      canvas.drawPath(cap, Paint()..shader = RadialGradient(center: const Alignment(-.4, -.6), radius: 1.1, colors: [chi, cw, cdeep]).createShader(capR));
      canvas.save();
      canvas.clipPath(cap);
      for (final (sx, sy, sr) in const [(-.28, .45, 6.5), (.05, .22, 5.0), (.3, .5, 7.0), (-.02, .66, 4.0)]) {
        canvas.drawCircle(Offset(cx + capR.width * sx, capR.top + capR.height * sy), sr, Paint()..color = Colors.white.withValues(alpha: .9));
      }
      canvas.restore();
    }

    // its face: a dark glass plate that turns a little with where it looks
    final plate = l.face != 'bare';
    final fx = dx * 4.5, fy = dy * 3;
    final glass = RRect.fromRectAndRadius(Rect.fromCenter(center: Offset(cx + fx, fcy + fy), width: pw, height: ph), Radius.circular(ph / 2));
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
      canvas.drawRRect(glass, _stroke(Colors.white.withValues(alpha: .13), .9));
    }

    // eyes and mouth
    // on an ink body dark eyes would be lost: they are lit in bone white
    final fg = plate ? Colors.white : (l.darkBody ? const Color(0xFFFFF1DF) : const Color(0xFF10151A));
    final glow = Paint()
      ..color = (plate ? _mix(Colors.white, c1, .35) : Colors.transparent).withValues(alpha: plate && !asleep ? .55 : 0)
      ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 3.2);
    final ink = Paint()..color = asleep && (plate || l.darkBody) ? fg.withValues(alpha: .55) : fg;
    final line = _stroke(ink.color, 3.4);
    final ex = fx + dx * 5, ey = fy + dy * 3.5;
    final open = (1 - blink).clamp(0.08, 1.0);
    final gap = l.shape == 'stone' && !plate ? 13.5 : math.min(13.0, pw * .2);
    final ecy = fcy - 4;
    final glad = happy || mood == 'laugh' || mood == 'hype' || mood == 'bow';
    final shades = l.wear == 'shades';
    // a look that keeps its visor thinks in AFH's own mark, working across the glass (one mark everywhere: no dots, no bars)
    final marked = plate && !shades && !asleep && state == 'working' && sign == 'think' && pulse >= 0;
    if (marked) {
      canvas.save();
      final ms = math.min((pw - 16) / 178, (ph - 12) / 114);
      canvas.translate(glass.center.dx - 120 * ms, glass.center.dy - 70 * ms);
      canvas.scale(ms);
      paintAfhMark(canvas, pulse);
      canvas.restore();
    }
    for (final (n, side) in const [(0, -1.0), (1, 1.0)]) {
      final c = Offset(cx + side * gap + ex, ecy + ey);
      if (shades || marked) continue;
      if (asleep) {
        canvas.drawPath(
          Path()
            ..moveTo(c.dx - 6, c.dy)
            ..quadraticBezierTo(c.dx, c.dy + 5, c.dx + 6, c.dy),
          line,
        );
      } else if (mood == 'love') {
        // hearts
        final hp = Path()
          ..moveTo(c.dx, c.dy + 6)
          ..cubicTo(c.dx - 9, c.dy - 1, c.dx - 5, c.dy - 8, c.dx, c.dy - 3)
          ..cubicTo(c.dx + 5, c.dy - 8, c.dx + 9, c.dy - 1, c.dx, c.dy + 6)
          ..close();
        canvas.drawPath(hp, Paint()..color = const Color(0xFFFF4D6D));
      } else if (glad || l.eyes == 'happy' || (mood == 'wink' && n == 1)) {
        final arc = Path()
          ..moveTo(c.dx - 6, c.dy + 3)
          ..quadraticBezierTo(c.dx, c.dy - 6, c.dx + 6, c.dy + 3);
        if (plate) canvas.drawPath(arc, Paint()..color = glow.color..style = PaintingStyle.stroke..strokeWidth = 5..strokeCap = StrokeCap.round..maskFilter = glow.maskFilter);
        canvas.drawPath(arc, line);
      } else {
        var (ew, eh) = switch (l.eyes) {
          'round' => (12.4, 12.4),
          'dot' => (8.4, 8.4),
          _ => (9.0, 16.0),
        };
        var wide = state == 'waiting' ? 1.12 : 1.0;
        if (mood == 'surprise') wide = 1.3;
        if (mood == 'sad') eh *= .7;
        final eye = RRect.fromRectAndRadius(Rect.fromCenter(center: c, width: ew * wide, height: math.max(2.2, eh * wide * open)), Radius.circular(ew / 2));
        if (plate) canvas.drawRRect(eye.inflate(1.4), glow);
        canvas.drawRRect(eye, ink);
        if (mood == 'sad') {
          // brows up in the middle
          canvas.drawLine(Offset(c.dx - side * 6, c.dy - 13), Offset(c.dx + side * 4, c.dy - 9), _stroke(ink.color, 2.2));
        }
      }
    }
    final m = Offset(cx + ex * .9, ecy + (l.shape == 'stone' && !plate ? 12 : 16) + ey * .9);
    if (marked) {
      // the mark stands where his face was
    } else if (asleep) {
      canvas.drawCircle(m.translate(0, 1), 2.1, ink);
    } else if (talk > .01) {
      // speaking aloud: its mouth opens and shuts with the words
      canvas.drawRRect(RRect.fromRectAndRadius(Rect.fromCenter(center: m.translate(0, .6), width: 10.5 - talk * 2.2, height: 2.6 + talk * 7.4), const Radius.circular(5)), ink);
    } else if (mood == 'surprise') {
      canvas.drawOval(Rect.fromCenter(center: m.translate(0, 1), width: 8, height: 9), ink);
    } else if (mood == 'sad') {
      canvas.drawPath(
        Path()
          ..moveTo(m.dx - 5, m.dy + 2)
          ..quadraticBezierTo(m.dx, m.dy - 2.5, m.dx + 5, m.dy + 2),
        _stroke(ink.color, 2.6),
      );
    } else if (mood == 'think') {
      canvas.drawLine(m.translate(-4, 1), m.translate(4, -1), _stroke(ink.color, 2.6));
    } else if (glad || mood == 'love') {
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
        _stroke(ink.color, 2.6),
      );
    }

    // what it wears
    _wear(canvas, cx: cx, head: head, half: half, gap: gap, eye: Offset(ex, ecy + ey), mouthY: m.dy, bot: bot, cw: cw, w: w, h: h);
    canvas.restore();
  }

  void _wear(Canvas canvas, {required double cx, required double head, required double half, required double gap, required Offset eye, required double mouthY, required double bot, required Color cw, required double w, required double h}) {
    final chi = _mix(cw, Colors.white, .38), cdeep = _mix(cw, Colors.black, .3);
    switch (l.wear) {
      case 'glasses':
        final frame = _stroke(cw, 2.6);
        for (final side in const [-1.0, 1.0]) {
          canvas.drawCircle(Offset(cx + side * gap + eye.dx, eye.dy), 9.5, frame);
        }
        canvas.drawLine(Offset(cx - gap + 9.5 + eye.dx, eye.dy - 1), Offset(cx + gap - 9.5 + eye.dx, eye.dy - 1), frame);
      case 'shades':
        final lens = Paint()..shader = const LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [Color(0xFF2B2F36), Color(0xFF050608)]).createShader(Rect.fromLTWH(cx - 30, eye.dy - 8, 60, 16));
        for (final side in const [-1.0, 1.0]) {
          final g = RRect.fromRectAndCorners(
            Rect.fromCenter(center: Offset(cx + side * gap + eye.dx, eye.dy), width: 20, height: 13),
            topLeft: const Radius.circular(3),
            topRight: const Radius.circular(3),
            bottomLeft: const Radius.circular(9),
            bottomRight: const Radius.circular(9),
          );
          canvas.drawRRect(g, lens);
          canvas.drawLine(g.outerRect.topLeft.translate(4, 3), g.outerRect.topLeft.translate(9, 3), _stroke(Colors.white.withValues(alpha: .5), 1.6));
        }
        canvas.drawLine(Offset(cx - gap + 10 + eye.dx, eye.dy - 3), Offset(cx + gap - 10 + eye.dx, eye.dy - 3), _stroke(const Color(0xFF111316), 2.4));
      case 'cap':
        final dome = Rect.fromLTRB(cx - half * .86, head - 9, cx + half * .86, head + 22);
        final cap = Path()
          ..moveTo(dome.left, dome.bottom - 6)
          ..cubicTo(dome.left, dome.top, dome.right, dome.top, dome.right, dome.bottom - 6)
          ..close();
        canvas.drawPath(cap, Paint()..shader = RadialGradient(center: const Alignment(-.4, -.6), radius: 1.1, colors: [chi, cw, cdeep]).createShader(dome));
        canvas.drawOval(Rect.fromLTWH(cx + half * .2, dome.bottom - 10, half * 1.05, 9), Paint()..color = cdeep);
        canvas.drawCircle(Offset(cx, dome.top + 3.5), 2.6, Paint()..color = chi);
      case 'headphones':
        final band = Rect.fromLTRB(cx - half - 2, head - 6, cx + half + 2, head + h * .9);
        canvas.drawArc(band, math.pi * 1.08, math.pi * .84, false, _stroke(const Color(0xFF23262B), 5.5));
        for (final side in const [-1.0, 1.0]) {
          final cup = RRect.fromRectAndRadius(Rect.fromCenter(center: Offset(cx + side * (half - 1), eye.dy + 2), width: 13, height: 26), const Radius.circular(6.5));
          canvas.drawRRect(cup, Paint()..shader = LinearGradient(colors: [chi, cw, cdeep]).createShader(cup.outerRect));
        }
      case 'bowtie':
        final c = Offset(cx, math.min(mouthY + 15, bot - 7));
        for (final side in const [-1.0, 1.0]) {
          final wing = Path()
            ..moveTo(c.dx, c.dy)
            ..lineTo(c.dx + side * 13, c.dy - 7)
            ..lineTo(c.dx + side * 13, c.dy + 7)
            ..close();
          canvas.drawPath(wing, Paint()..color = side < 0 ? cw : cdeep);
        }
        canvas.drawCircle(c, 3.6, Paint()..color = chi);
      case 'crown':
        final base = head + 6, cw2 = 40.0;
        final crown = Path()..moveTo(cx - cw2 / 2, base);
        for (var j = 0; j < 5; j++) {
          final x0 = cx - cw2 / 2 + cw2 / 4 * j;
          crown.lineTo(x0, base - (j.isEven ? 22 : 14));
          if (j < 4) crown.lineTo(x0 + cw2 / 8, base - 8);
        }
        crown
          ..lineTo(cx + cw2 / 2, base)
          ..close();
        canvas.drawPath(crown, Paint()..shader = const LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [Color(0xFFFFE680), Color(0xFFFFC21A), Color(0xFFC98A00)]).createShader(Rect.fromLTWH(cx - 20, base - 22, 40, 22)));
        for (final gx in const [-10.0, 0.0, 10.0]) {
          canvas.drawCircle(Offset(cx + gx, base - 5), 2.4, Paint()..color = cw);
        }
      case 'partyhat':
        final hat = Path()
          ..moveTo(cx - 15, head + 6)
          ..lineTo(cx + 15, head + 6)
          ..lineTo(cx + 4, head - 30)
          ..close();
        canvas.drawPath(hat, Paint()..shader = LinearGradient(colors: [chi, cw, cdeep]).createShader(hat.getBounds()));
        canvas.save();
        canvas.clipPath(hat);
        for (final sy in const [-22.0, -10.0, 2.0]) {
          canvas.drawLine(Offset(cx - 20, head + sy + 6), Offset(cx + 20, head + sy - 2), _stroke(Colors.white.withValues(alpha: .8), 3.2));
        }
        canvas.restore();
        canvas.drawCircle(Offset(cx + 4, head - 31), 4.6, Paint()..color = Colors.white);
      case 'flower':
        final c = Offset(cx + half * .55, head + 8);
        for (var j = 0; j < 5; j++) {
          final a = j * math.pi * 2 / 5 - math.pi / 2;
          canvas.drawCircle(c + Offset(math.cos(a), math.sin(a)) * 6, 5, Paint()..color = cw);
        }
        canvas.drawCircle(c, 4, Paint()..color = const Color(0xFFFFD34D));
    }
  }

  // His crest on the 120 sheet, as it stands on a head whose top is at 40: each strand's curve from where it is planted
  // to its point (the lines of the Windows app's flat face), and its two colours, which are those of AFH's mark.
  static const _strandLines = [
    [66.0, 44.0, 70.0, 24.0, 60.0, 9.0, 43.5, 14.5],
    [58.0, 44.0, 61.5, 28.0, 47.0, 28.5, 33.5, 22.5],
    [50.0, 44.0, 49.7, 33.0, 38.5, 38.5, 27.0, 32.5],
  ];
  static const _strandInk = [(Color(0xFFFFB11F), Color(0xFFFF7A3D)), (Color(0xFFFF7747), Color(0xFFFF4A68)), (Color(0xFFFF3D8A), Color(0xFFE0169A))];

  void _crestOn(Canvas canvas, double cx, double head, double dx, bool asleep) {
    canvas.save();
    canvas.translate(cx - 60, head - 40);
    // raised when he waits for you, down when he sleeps: it turns about where it is planted
    final waiting = state == 'waiting';
    if (waiting || asleep) {
      canvas.translate(58, 44);
      canvas.rotate(waiting ? .157 : -.227);
      canvas.scale(waiting ? 1.06 : .94);
      canvas.translate(-58, -44);
    }
    // it follows his head a beat late: the further along a strand, the more it swings
    final sway = dx * 2.4;
    for (final i in const [0, 2, 1]) {
      final q = _strandLines[i];
      var (a, b) = _strandInk[i];
      if (asleep) {
        a = _mix(a, const Color(0xFF7C8791), .62);
        b = _mix(b, const Color(0xFF7C8791), .62);
      }
      final p0 = Offset(q[0], q[1]), p1 = Offset(q[2] + sway * .12, q[3]), p2 = Offset(q[4] + sway * .55, q[5]), tip = Offset(q[6] + sway, q[7]);
      canvas.drawPath(
        Path()
          ..moveTo(p0.dx, p0.dy)
          ..cubicTo(p1.dx, p1.dy, p2.dx, p2.dy, tip.dx, tip.dy),
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 6.6
          ..strokeCap = StrokeCap.round
          ..shader = ui.Gradient.linear(Offset(q[0], 42), tip, [a, b]),
      );
      var grow = happy ? .22 : 0.0; // a job of his ended, or he was poked: its points beat once with his hop
      if (pulse >= 0 && sign == 'think') {
        // thinking: its points swell one after another, in the beat of AFH's mark
        final u = ((pulse - i / 3) % 1) * 3;
        if (u < 1) grow += .36 * math.sin(u * math.pi);
      } else if (pulse >= 0 && sign == 'work') {
        // working: a light runs along each strand, from where it is planted to its point
        final u = (pulse + i / 3) % 1, v = 1 - u;
        final at = p0 * (v * v * v) + p1 * (3 * v * v * u) + p2 * (3 * v * u * u) + tip * (u * u * u);
        canvas.drawCircle(at, 2.6, Paint()..color = Colors.white.withValues(alpha: .9 * math.sin(u * math.pi)));
        if (u > .8) grow += .3 * math.sin((u - .8) / .2 * math.pi);
      }
      canvas.drawCircle(tip, 5.8 * (1 + grow), Paint()..color = b);
    }
    canvas.restore();
  }

  void _ball(Canvas canvas, Offset c, double r, Color hi, Color mid, Color low, {double squash = 1}) {
    final rect = Rect.fromCenter(center: c, width: r * 2, height: r * 2 * squash);
    canvas.drawOval(rect, Paint()..shader = RadialGradient(center: const Alignment(-.4, -.5), radius: 1.1, colors: [hi, mid, low], stops: const [0, .5, 1]).createShader(rect));
  }

  @override
  bool shouldRepaint(_BodyPainter o) =>
      o.blink != blink || o.talk != talk || o.happy != happy || o.look != look || o.state != state || o.l.key != l.key || o.dark != dark || o.floor != floor || o.mood != mood || o.arm != arm || o.pulse != pulse || o.sign != sign;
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
