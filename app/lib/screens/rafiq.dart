// Rafiq's place on the phone: a stage it stands on, a dock of its pages, and its one conversation.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_animate/flutter_animate.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/line.dart';
import '../core/native.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/signin.dart' show openVerify;
import '../core/store.dart';
import '../ui/composer.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/md.dart';
import '../ui/media.dart';
import '../ui/motion.dart';
import '../ui/rafiq_cast.dart';
import '../ui/rafiq_face.dart';
import 'account.dart';
import 'asks.dart';
import 'rafiq_call.dart';
import 'rafiq_device.dart';
import 'rafiq_pages.dart';
import 'rafiq_more.dart';
import 'rafiq_office.dart';

/// Rafiq's colour, and what reads on it.
Color rafiqAccent(RafiqLook l) => Color(l.accent);
/// Its colour where it is drawn as words and thin lines: a pale one is deepened on a light page so it can be read.
Color rafiqInk(Color c, Pal p) => p.dark || c.computeLuminance() < .4 ? c : HSLColor.fromColor(c).withLightness(.36).toColor();

Color onRafiq(Color c) => c.computeLuminance() > .42 ? const Color(0xFF06140E) : Colors.white;

/// Opens Rafiq's place, growing out of where the finger was.
Future<void> openRafiq(BuildContext context, {Offset? from, int page = 0}) {
  final size = MediaQuery.sizeOf(context);
  return Navigator.of(context, rootNavigator: true).push(_RafiqRoute(from ?? Offset(size.width / 2, size.height - 60), rafiqAccent(Rafiq.i.look), page));
}

class _RafiqRoute extends PageRouteBuilder<void> {
  _RafiqRoute(Offset from, Color color, int page)
    : super(
        transitionDuration: const Duration(milliseconds: 620),
        reverseTransitionDuration: const Duration(milliseconds: 380),
        pageBuilder: (_, _, _) => RafiqScreen(page: page),
        transitionsBuilder: (context, a, _, child) {
          if (calmOf(context)) return FadeTransition(opacity: a, child: child);
          final grow = CurvedAnimation(parent: a, curve: Curves.easeInOutCubic, reverseCurve: Curves.easeInCubic);
          return AnimatedBuilder(
            animation: grow,
            child: child,
            builder: (context, child) {
              final size = MediaQuery.sizeOf(context);
              final far = math.sqrt(math.pow(math.max(from.dx, size.width - from.dx), 2) + math.pow(math.max(from.dy, size.height - from.dy), 2));
              final r = 26 + (far - 26) * grow.value;
              return ClipPath(
                clipper: _Hole(from, r),
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    child!,
                    if (grow.value < .7) IgnorePointer(child: ColoredBox(color: color.withValues(alpha: (1 - grow.value / .7).clamp(0, 1)))),
                  ],
                ),
              );
            },
          );
        },
      );
}

class _Hole extends CustomClipper<Path> {
  _Hole(this.c, this.r);
  final Offset c;
  final double r;
  @override
  Path getClip(Size size) => Path()..addOval(Rect.fromCircle(center: c, radius: r));
  @override
  bool shouldReclip(_Hole o) => o.r != r || o.c != c;
}

String rafiqStatus(Rafiq r) => switch (r.state) {
  'working' when r.typing != null => r.typing! ? t('Typing…') : t('Busy'),
  'working' => r.doing.isEmpty ? t('Working') : stepWords(r.doing),
  'waiting' => t('Waiting for you'),
  'asleep' => t('Asleep'),
  'lost' => t('Not set up'),
  _ => t('Awake'),
};

/// A tool's name as a few words.
String stepWords(String tool) {
  final k = tool.toLowerCase();
  final known = <String, String>{
    'browser': 'Using its browser',
    'bash': 'Running a command',
    'shell': 'Running a command',
    'websearch': 'Searching the web',
    'web_search': 'Searching the web',
    'webfetch': 'Reading a page',
    'web_fetch': 'Reading a page',
    'memory': 'Remembering',
    'read': 'Reading a file',
    'write': 'Writing a file',
    'edit': 'Editing a file',
    'routine': 'Setting a routine',
    'trigger': 'Setting a trigger',
    'identity': 'Changing its look',
    'vault': 'Opening its vault',
    'agent': 'Handing work on',
    'computer': 'Using the computer',
    'todo': 'Planning',
    'todowrite': 'Planning',
    'question': 'Asking you',
  };
  if (known[k] != null) return t(known[k]!);
  final words = tool.replaceAll(RegExp(r'[_\-]+'), ' ').replaceAllMapped(RegExp(r'([a-z])([A-Z])'), (m) => '${m[1]} ${m[2]}').trim();
  return words.isEmpty ? t('Working') : '${words[0].toUpperCase()}${words.substring(1)}';
}

class RafiqScreen extends StatefulWidget {
  const RafiqScreen({super.key, this.page = 0});
  final int page;
  @override
  State<RafiqScreen> createState() => _RafiqScreenState();
}

class _RafiqScreenState extends State<RafiqScreen> with TickerProviderStateMixin {
  late int _page = widget.page;
  late final _big = AnimationController(vsync: this, duration: const Duration(milliseconds: 560), value: 1);
  bool _peek = false, _entered = false;
  final _text = TextEditingController();
  final _focus = FocusNode();
  final _scroll = ScrollController();

  // alive like a person: what it feels (its whole body plays it), leaning in to read while you type, and reading your
  // message for a moment before it starts typing
  Feel? _feel;
  int _feelN = 0;
  double _lean = 0;
  Offset? _gazeAt;
  String _guessed = '', _lastReact = '';
  bool _reactSeeded = false;
  DateTime? _sentAt;
  Timer? _readTimer;
  static const _readFor = Duration(milliseconds: 1300);

  Rafiq get r => Rafiq.i;

  String _readId = '';
  DateTime _readAt = DateTime.fromMillisecondsSinceEpoch(0);
  bool _readSeeded = false;

  /// It is reading your newest message: for a moment after it really started on it (the server's seen time), until
  /// its first words come. An older AFH there says nothing about it: then, for a moment after you sent it.
  bool get _reading {
    final msgs = r.messages;
    if (!msgs.any((m) => m['role'] == 'user' && m['seen'] != null)) {
      return _sentAt != null && DateTime.now().difference(_sentAt!) < _readFor && (r.working || r.sending.isNotEmpty);
    }
    final i = msgs.lastIndexWhere((m) => m['role'] == 'user');
    if (i < 0 || r.sending.isNotEmpty || msgs[i]['seen'] == null) return false;
    final id = '${msgs[i]['id']}';
    if (!_readSeeded || id == _readId) {
      if (!_readSeeded) {
        _readSeeded = true;
        _readId = id;
        return false; // read before this screen opened
      }
    } else {
      _readId = id;
      _readAt = DateTime.now();
      _readTimer?.cancel();
      _readTimer = Timer(_readFor + const Duration(milliseconds: 30), () => mounted ? setState(() {}) : null);
    }
    if (msgs.skip(i + 1).any((m) => m['role'] == 'agent' && '${m['text'] ?? ''}'.isNotEmpty)) return false;
    return DateTime.now().difference(_readAt) < _readFor;
  }

  void _feelIt(String what, [double strength = 1]) => setState(() => _feel = (what, strength, ++_feelN));

  /// While you type it leans in, its eyes follow the end of your line, and it already feels what you are saying.
  void _typed() {
    if (!mounted) return;
    final text = _text.text;
    final on = _focus.hasFocus && text.trim().isNotEmpty;
    final w = MediaQuery.sizeOf(context).width;
    final run = (text.length * 8.5 / math.max(120.0, w - 120)).clamp(0.0, 1.0);
    final x = (isRtl(text) ? 1 - run : run) * 1.6 - .8;
    final lean = on ? 1.0 : 0.0, gaze = on ? Offset(x, .9) : null;
    if (lean != _lean || gaze != _gazeAt) {
      setState(() {
        _lean = lean;
        _gazeAt = gaze;
      });
    }
    final g = on ? guessFeel(text) : '';
    if (g.isNotEmpty && g != _guessed) _feelIt(g, .65);
    _guessed = g;
  }

  /// A new reaction of its on your message: its body plays it as it lands.
  void _noticeReaction() {
    final last = r.messages.lastWhere((m) => m['role'] == 'user', orElse: () => const {});
    final react = '${last['react'] ?? ''}';
    final key = '${last['id']}:$react';
    if (!_reactSeeded) {
      if (r.loaded) {
        _reactSeeded = true;
        _lastReact = key;
      }
      return;
    }
    if (key == _lastReact) return;
    _lastReact = key;
    if (react.isNotEmpty) _feel = (styled(r.look, react), 1, ++_feelN);
  }

  @override
  void initState() {
    super.initState();
    r.addListener(_changed);
    _scroll.addListener(_scrolled);
    r.watch(true);
    Notify.rafiqOpen = true;
    _focus.addListener(_changed);
    _focus.addListener(_typed);
    _text.addListener(_typed);
    // what was added in AFH on this phone is there for Rafiq too (and the other way round)
    Timer(const Duration(seconds: 2), () => r.shareProviders());
    // it greets you standing tall, then steps up into the bar when there is a conversation to show
    Timer(const Duration(milliseconds: 1250), () {
      _entered = true;
      if (mounted) _settle();
    });
  }

  @override
  void dispose() {
    r.removeListener(_changed);
    r.watch(false);
    Notify.rafiqOpen = false;
    _readTimer?.cancel();
    _big.dispose();
    _text.dispose();
    _focus.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _changed() {
    if (!mounted) return;
    _noticeReaction();
    setState(() {});
    _settle();
  }

  bool get _wantBig {
    if (!_entered) return true;
    if (_focus.hasFocus) return false;
    if (_peek) return true;
    if (r.state == 'lost' || (r.state == 'asleep' && !r.loaded)) return true;
    // he stands in his scene over the conversation, and steps up into the bar when you read back through it
    return _page == 0 && !_back;
  }

  /// You scrolled back through the conversation: the room is for the words then.
  bool _back = false;
  void _scrolled() {
    final back = _scroll.hasClients && _scroll.offset > 80;
    if (back == _back) return;
    _back = back;
    _settle();
  }

  void _settle() {
    final to = _wantBig ? 1.0 : 0.0;
    if (_big.status == AnimationStatus.forward && to == 1 || _big.status == AnimationStatus.reverse && to == 0) return;
    if ((_big.value - to).abs() < .001) return;
    calmOf(context) ? _big.value = to : _big.animateTo(to, curve: Curves.easeInOutCubicEmphasized);
  }

  void _go(int i) {
    if (i == _page) return;
    Tap.tick();
    _focus.unfocus();
    setState(() {
      _page = i;
      _peek = false;
    });
    _settle();
  }

  final List<Att> _files = [];

  Future<void> _send() async {
    final text = _text.text.trim();
    final files = List<Att>.of(_files);
    if (text.isEmpty && files.isEmpty) return;
    _text.clear();
    Tap.light();
    _readTimer?.cancel();
    _readTimer = Timer(_readFor + const Duration(milliseconds: 30), () => mounted ? setState(() {}) : null);
    setState(() {
      _peek = false;
      _files.clear();
      _sentAt = DateTime.now();
    });
    try {
      await r.send(text, files: files);
    } catch (e) {
      if (!mounted) return;
      _text.text = text;
      setState(() => _files.addAll(files));
      toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  /// Photos, the camera, files or what is on the clipboard: they wait in the box until the message goes.
  Future<void> _attach() async {
    _focus.unfocus();
    final got = await addSheet(context);
    if (!mounted || got.isEmpty) return;
    final room = 10 - _files.length;
    if (got.length > room) toast(context, t('Ten files at a time'));
    setState(() => _files.addAll(got.take(room < 0 ? 0 : room)));
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final look = r.look;
    final accent = rafiqAccent(look);
    final mq = MediaQuery.paddingOf(context);
    final ready = r.host != null && r.online;
    // out at work on a session: he looks away at it and says so, quiet, no dots
    final out = ready && r.state == 'idle' ? r.outJobs : const <J>[];
    final rtl = Directionality.of(context) == TextDirection.rtl;
    return Look(
      pal: p.withAccent(rafiqInk(accent, p)),
      child: Scaffold(
        backgroundColor: p.bg,
        body: Column(
          children: [
            _Stage(
              big: _big,
              look: look,
              accent: accent,
              top: mq.top,
              name: r.name,
              state: out.isNotEmpty ? 'working' : r.state,
              status: r.line != null && Lines.i.updating[r.line!.id] != null
                  ? t('Updating to AFH {}…', Lines.i.updating[r.line!.id]!)
                  : out.isNotEmpty && !_reading
                  ? t('Busy · {}', '${out.last['title'] ?? ''}')
                  : _reading
                  ? t('Reading…')
                  : r.state == 'working' && r.typing == null && r.doing.isEmpty
                  ? t('Typing…')
                  : rafiqStatus(r),
              where: r.host?.name ?? '',
              joy: r.joy,
              feel: _feel,
              gaze: _gazeAt ?? (out.isNotEmpty ? Offset(rtl ? .85 : -.85, .55) : null),
              lean: _lean,
              out: out.isNotEmpty,
              scene: r.messages.isNotEmpty || r.sending.isNotEmpty,
              onFace: () {
                Tap.light();
                setState(() => _peek = !_peek && !_wantBig);
                _settle();
              },
              trailing: ready ? _ModelChip(accent: accent) : null,
            ),
            if (ready && (r.check != null || r.working)) _NowBar(accent: accent, onScreen: () => _go(1)),
            if (ready) const WorkStrip(),
            if (ready && _page == 0) OfficeBoard(accent: accent),
            if (ready || r.loaded)
              Padding(
                padding: const EdgeInsets.only(top: 4, bottom: 6),
                child: _PageDock(
                  at: _page,
                  accent: accent,
                  onPick: _go,
                  items: [
                    (LucideIcons.messageCircle, t('Chat'), r.waiting.length, false),
                    (LucideIcons.globe, t('Browser'), 0, r.browser),
                    (LucideIcons.layoutGrid, t('Apps'), 0, false),
                    (LucideIcons.clock, t('Routines'), 0, false),
                    (LucideIcons.brain, t('Memory'), 0, false),
                    (LucideIcons.settings2, t('Settings'), 0, false),
                  ],
                ),
              ),
            Expanded(
              child: !ready && !r.loaded
                  ? _Away(accent: accent)
                  : AnimatedSwitcher(
                      duration: const Duration(milliseconds: 320),
                      switchInCurve: Curves.easeOutCubic,
                      switchOutCurve: Curves.easeInCubic,
                      transitionBuilder: (child, a) => FadeTransition(
                        opacity: a,
                        child: SlideTransition(position: Tween(begin: const Offset(0, .025), end: Offset.zero).animate(a), child: child),
                      ),
                      child: KeyedSubtree(
                        key: ValueKey(_page),
                        child: switch (_page) {
                          1 => RafiqBrowserPage(accent: accent),
                          2 => RafiqAppsPage(accent: accent),
                          3 => RafiqRoutinesPage(accent: accent, onAsk: _ask),
                          4 => RafiqMemoryPage(accent: accent),
                          5 => RafiqSettingsPage(accent: accent),
                          _ => _Chat(accent: accent, scroll: _scroll, onApp: (id) => _go(2), reading: _reading),
                        },
                      ),
                    ),
            ),
            if (_page == 0 && (ready || r.loaded))
              _Island(
                controller: _text,
                focus: _focus,
                accent: accent,
                hint: ready ? t('Say anything to {}…', r.name) : t('{} is asleep', r.name),
                working: r.state == 'working' || r.state == 'waiting',
                enabled: ready,
                files: _files,
                onAdd: _attach,
                onRemove: (a) => setState(() => _files.remove(a)),
                onSend: _send,
                onStop: () => r.stop().catchError((_) {}),
                onCall: (from) {
                  _focus.unfocus();
                  callRafiq(context, from: from);
                },
              ),
          ],
        ),
      ),
    );
  }

  /// Another page hands words to the conversation (a new routine is asked for in plain words).
  void _ask(String text) {
    _go(0);
    _text.text = text;
    _send();
  }
}

// ---- the stage: Rafiq standing tall, or stepped up into the bar ----

class _Stage extends StatelessWidget {
  const _Stage({
    required this.big,
    required this.look,
    required this.accent,
    required this.top,
    required this.name,
    required this.state,
    required this.status,
    required this.where,
    required this.joy,
    required this.onFace,
    this.trailing,
    this.feel,
    this.gaze,
    this.lean = 0,
    this.out = false,
    this.scene = false,
  });
  final bool out;

  /// There is a conversation under him: he stands in a shorter scene, his name and state in the bar above.
  final bool scene;
  final Feel? feel;
  final Offset? gaze;
  final double lean;
  final Animation<double> big;
  final RafiqLook look;
  final Color accent;
  final double top;
  final String name, state, status, where;
  final ValueListenable<int> joy;
  final VoidCallback onFace;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final w = MediaQuery.sizeOf(context).width;
    final rtl = Directionality.of(context) == TextDirection.rtl;
    final short = MediaQuery.sizeOf(context).height < 700;
    final tall = short ? 250.0 : 300.0;
    final dot = switch (state) {
      'working' => accent,
      'waiting' => const Color(0xFFFFB020),
      'asleep' || 'lost' => p.text3,
      _ => accent,
    };
    return TweenAnimationBuilder<double>(
      tween: Tween(end: scene ? 1 : 0),
      duration: const Duration(milliseconds: 460),
      curve: const Cubic(.16, 1, .3, 1),
      builder: (context, s, _) => AnimatedBuilder(
      animation: big,
      builder: (context, _) {
        final v = big.value;
        double mix(double a, double b) => a + (b - a) * s;
        final h = top + 60 + (mix(tall, short ? 176 : 206) - 60) * v;
        final face = 46 + (mix(short ? 150 : 184, short ? 96 : 118) - 46) * v;
        final leftSmall = 64.0, leftBig = (w - face) / 2;
        var left = leftSmall + (leftBig - leftSmall) * v;
        if (rtl) left = w - left - face;
        final faceTop = top + 7 + (mix(62, 56) - 7) * v;
        final small = (1 - v * 2.2).clamp(0.0, 1.0), large = ((v - .45) / .55).clamp(0.0, 1.0);
        // with a conversation the bar keeps his name and his state, tall or not
        final bar = small + (1 - small) * s;
        return SizedBox(
          height: h,
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              // its light
              Positioned(
                left: 0,
                right: 0,
                top: 0,
                height: h + 40,
                child: IgnorePointer(
                  child: DecoratedBox(
                    position: DecorationPosition.foreground,
                    decoration: BoxDecoration(
                      gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [p.bg.withValues(alpha: 0), p.bg], stops: const [.52, 1]),
                    ),
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        gradient: RadialGradient(
                          center: Alignment(rtl ? .55 - .55 * v : -.55 + .55 * v, -.1 + .25 * v),
                          radius: .55 + .5 * v,
                          colors: [accent.withValues(alpha: (p.dark ? .2 : .16) + .12 * v), accent.withValues(alpha: 0)],
                        ),
                      ),
                      child: const SizedBox.expand(),
                    ),
                  ),
                ),
              ),
              // his name behind him, in his colour, fading into the floor
              if (large > 0)
                Positioned(
                  left: 14,
                  right: 14,
                  top: top + mix(46, 40),
                  height: mix(132, 112),
                  child: IgnorePointer(
                    child: Opacity(
                      opacity: large,
                      child: Transform.translate(
                        offset: Offset(0, (1 - large) * 24),
                        child: ShaderMask(
                          blendMode: BlendMode.dstIn,
                          shaderCallback: (r) => const LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [Colors.white, Color(0x00FFFFFF)], stops: [.28, .96]).createShader(r),
                          child: FittedBox(
                            fit: BoxFit.contain,
                            child: Text(name, maxLines: 1, style: T.h1.copyWith(fontSize: 108, height: 1.1, letterSpacing: 0, fontWeight: FontWeight.w700, color: accent.withValues(alpha: p.dark ? .26 : .3))),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              Positioned(
                left: left,
                top: faceTop,
                child: ValueListenableBuilder<int>(
                  valueListenable: joy,
                  builder: (_, j, _) => Press(
                    onTap: v > .9 ? null : onFace,
                    scale: .94,
                    dim: false,
                    child: RafiqFace(look, size: face, state: state, joy: j, floor: v > .5, touch: v > .9, feel: feel, gaze: gaze, lean: lean, idle: true),
                  ),
                ),
              ),
              // stepped up: its name and what it is doing, beside it
              if (bar > 0)
                PositionedDirectional(
                  start: 64 + (46 + 10) * (1 - v),
                  end: 12,
                  top: top + 5,
                  height: 52,
                  child: Opacity(
                    opacity: bar,
                    child: Row(
                      children: [
                        Expanded(
                          child: Press(
                            onTap: onFace,
                            scale: .98,
                            dim: false,
                            child: Column(
                              mainAxisAlignment: MainAxisAlignment.center,
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.h2.copyWith(color: p.text)),
                                const SizedBox(height: 3),
                                StatusPlate(state: state, status: status, accent: accent, out: out),
                              ],
                            ),
                          ),
                        ),
                        ?trailing,
                      ],
                    ),
                  ),
                ),
              // standing tall: where it is and how it is
              if (large * (1 - s) > 0)
                Positioned(
                  left: 0,
                  right: 0,
                  bottom: 6,
                  child: Opacity(
                    opacity: large * (1 - s),
                    child: Center(
                      child: Glass(
                        r: BorderRadius.circular(18),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 7),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Dot(dot, size: 8),
                              const SizedBox(width: 8),
                              Text(status, style: T.label.copyWith(color: p.text)),
                              if (where.isNotEmpty && state != 'lost') ...[
                                const SizedBox(width: 6),
                                Flexible(
                                  child: Text(t('on {}', where), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              PositionedDirectional(
                start: 12,
                top: top + 8,
                child: Ic(rtl ? LucideIcons.chevronRight : LucideIcons.chevronLeft, tip: t('Back'), color: p.text, glass: true, size: 42, icon_: 19, onTap: () => Navigator.of(context).maybePop()),
              ),
              if (large * (1 - s) > 0 && trailing != null)
                PositionedDirectional(
                  end: 12,
                  top: top + 8,
                  height: 44,
                  child: Opacity(opacity: large * (1 - s), child: Center(child: trailing)),
                ),
            ],
          ),
        );
      },
      ),
    );
  }
}

/// The model it thinks with: a small chip that opens its picker.
class _ModelChip extends StatelessWidget {
  const _ModelChip({required this.accent});
  final Color accent;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final m = Rafiq.i.model;
    final name = '${m['name'] ?? ''}';
    if (name.isEmpty) return const SizedBox.shrink();
    return Press(
      onTap: () => pickRafiqModel(context, accent),
      child: Container(
        height: 34,
        constraints: const BoxConstraints(maxWidth: 150),
        padding: const EdgeInsets.symmetric(horizontal: 11),
        decoration: GlassBox(p, r: 17),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(LucideIcons.sparkles, size: 14, color: p.text2),
            const SizedBox(width: 6),
            Flexible(
              child: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text, fontSize: 12)),
            ),
          ],
        ),
      ),
    );
  }
}

/// Its pages: a row of small doors; the open one grows to say its name.
class _PageDock extends StatelessWidget {
  const _PageDock({required this.at, required this.items, required this.onPick, required this.accent});
  final int at;
  final List<(IconData, String, int, bool)> items;
  final ValueChanged<int> onPick;
  final Color accent;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 14),
      child: Container(
        height: 60,
        padding: const EdgeInsets.all(4),
        decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(22), border: Border.all(color: p.line)),
        child: LayoutBuilder(
          builder: (context, box) {
            final w = box.maxWidth / items.length;
            return Stack(
              children: [
                AnimatedPositionedDirectional(
                  duration: const Duration(milliseconds: 420),
                  curve: const Cubic(.16, 1, .3, 1),
                  start: w * at,
                  top: 0,
                  bottom: 0,
                  width: w,
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      color: p.dark ? p.fill2 : p.surface,
                      borderRadius: BorderRadius.circular(18),
                      border: p.dark ? Border(top: BorderSide(color: p.hi)) : null,
                      boxShadow: [BoxShadow(color: Color(p.dark ? 0x4D000000 : 0x1F0A0A0C), blurRadius: 3, offset: const Offset(0, 1))],
                    ),
                  ),
                ),
                Row(
                  children: [
                    for (final (i, (icon, label, n, live)) in items.indexed)
                      Expanded(
                        child: Press(
                          onTap: () => onPick(i),
                          scale: .92,
                          label: label,
                          dim: false,
                          child: SizedBox(
                            height: 52,
                            child: Column(
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                Stack(
                                  clipBehavior: Clip.none,
                                  children: [
                                    Icon(icon, size: 19, color: i == at ? p.text : p.text3),
                                    if (n > 0) PositionedDirectional(top: -6, end: -9, child: Count(n, ring: p.dark ? p.fill2 : p.surface)),
                                    if (live && n == 0) PositionedDirectional(top: -2, end: -4, child: _LiveDot(color: accent)),
                                  ],
                                ),
                                const SizedBox(height: 5),
                                Padding(
                                  padding: const EdgeInsets.symmetric(horizontal: 2),
                                  child: FittedBox(
                                    fit: BoxFit.scaleDown,
                                    child: Text(label, maxLines: 1, style: T.tiny.copyWith(fontSize: 11, height: 1.15, color: i == at ? p.text : p.text3, fontWeight: i == at ? FontWeight.w600 : FontWeight.w500)),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _LiveDot extends StatefulWidget {
  const _LiveDot({required this.color});
  final Color color;
  @override
  State<_LiveDot> createState() => _LiveDotState();
}

class _LiveDotState extends State<_LiveDot> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400));
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    calmOf(context) ? _c.value = 0 : _c.repeat();
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => SizedBox(
    width: 8,
    height: 8,
    child: AnimatedBuilder(
      animation: _c,
      builder: (_, _) => Stack(
        clipBehavior: Clip.none,
        alignment: Alignment.center,
        children: [
          Transform.scale(
            scale: 1 + _c.value * 1.6,
            child: Opacity(opacity: (1 - _c.value) * .6, child: Dot(widget.color, size: 8)),
          ),
          Dot(widget.color, size: 7),
        ],
      ),
    ),
  );
}

/// No computer is holding it right now.
class _Away extends StatelessWidget {
  const _Away({required this.accent});
  final Color accent;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final signed = Account.i.signedIn;
    final any = (Account.i.sync && Account.i.computers.isNotEmpty) || Lines.i.rows.isNotEmpty;
    final title = !any ? t('Meet {}', r.name) : t('{} is asleep', r.name);
    final text = !any
        ? t('Your own agent: it chats, remembers, uses a browser and your apps, and works while you are away. It lives on your server, always on: put it there from this phone, no computer and no account needed.')
        : r.onLine
        ? t("Your server isn't answering. Is it on? {} wakes up with it.", r.name)
        : t('The computer it lives on is off or offline. Open AFH there, or move it to a server that is always on (AFH on your computer → {} → Lives on).', r.name);
    return ListView(
      padding: const EdgeInsets.fromLTRB(28, 18, 28, 40),
      children: [
        Rise(0, child: Text(title, textAlign: TextAlign.center, style: T.title.copyWith(color: p.text))),
        const SizedBox(height: 10),
        Rise(1, child: Text(text, textAlign: TextAlign.center, style: T.sub.copyWith(color: p.text2))),
        const SizedBox(height: 26),
        if (!any) ...[
          Rise(2, child: Btn(t('Put it on my server'), icon: LucideIcons.serverCog, onTap: () => openRafiqServer(context, accent))),
          const SizedBox(height: 10),
          Rise(3, child: Btn(t('Connect to one already on a server'), icon: LucideIcons.link, kind: Kind.soft, onTap: () => openRafiqServer(context, accent, connect: true))),
          const SizedBox(height: 10),
          if (!signed)
            Rise(4, child: Btn(t('Reach the one on my computer'), icon: LucideIcons.userRound, kind: Kind.ghost, onTap: () => go(context, const SignInScreen()))),
        ],
        if (any || signed)
          Rise(
            5,
            child: Btn(
              t('Look again'),
              icon: LucideIcons.rotateCw,
              kind: any ? Kind.soft : Kind.ghost,
              busy: r.finding,
              onTap: () async {
                if (signed) await Account.i.refresh();
                await r.find(force: true);
                if (r.line != null) await Lines.i.check(r.line!);
                await r.refresh();
              },
            ),
          ),
      ],
    );
  }
}

// ---- the conversation ----

Hub? _lineHub; // the one Hub for a Rafiq on a line, so what is waiting stays put between frames

/// The AFH where Rafiq lives, to answer what it waits on and to open the sessions it started there. A Rafiq on a line
/// (its own server) is answered down the line, never through the AFH server, which does not know that computer and
/// refused every answer with "Sign in again".
Hub? rafiqHub() {
  final r = Rafiq.i;
  if (r.host == null) return null;
  return (r.line == null ? Hubs.i.of(r.host!.id) : null) ?? (_lineHub?.computer.id == r.host!.id ? _lineHub : _lineHub = Hub(r.host!, pc: r.pc));
}

class _Chat extends StatelessWidget {
  const _Chat({required this.accent, required this.scroll, required this.onApp, this.reading = false});
  final Color accent;

  /// It is still reading your newest message (then it starts typing).
  final bool reading;
  final ScrollController scroll;
  final ValueChanged<String> onApp;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final msgs = r.messages;
    final items = <Widget>[];
    // quick replies go under its newest words, while nothing came after them (a note after them doesn't count)
    final tail = msgs.lastWhere((m) => m['role'] == 'user' || m['role'] == 'agent', orElse: () => const {});
    final chipsFor = tail['role'] == 'agent' && tail['live'] != true && !r.working && r.sending.isEmpty ? '${tail['id']}' : '';
    // ticks on every message of yours: delivered (it is on its computer), then seen once it really started on it, with
    // the time it did; "Seen 10:42" and its face go under your newest one
    final lastMine = r.sending.isNotEmpty ? -1 : msgs.lastIndexWhere((m) => m['role'] == 'user');
    final real = msgs.any((m) => m['role'] == 'user' && m['seen'] != null);
    final answered = lastMine >= 0 && msgs.skip(lastMine + 1).any((m) => m['role'] == 'agent');
    bool seenAt(int i) => real ? msgs[i]['seen'] != null : i < lastMine || (i == lastMine && !reading && (answered || r.state == 'working' || r.state == 'waiting'));
    // design A: he goes out to work and comes back, like a person; his report carries the session he worked in
    final marks = <(int, Widget)>[];
    final cardAfter = <String, J>{};
    for (final j in r.jobs) {
      final sent = (j['sent'] as num?)?.toInt(), ended = (j['ended'] as num?)?.toInt();
      if (sent != null) marks.add((sent, GapLine(t('Out working · {}', clockOf(context, sent)), color: officeAmber, icon: LucideIcons.briefcase, key: ValueKey('go${j['id']}'))));
      if (ended == null) continue;
      marks.add((ended, GapLine(t('Back · {}', clockOf(context, ended)), color: accent, icon: LucideIcons.cornerDownLeft, key: ValueKey('back${j['id']}'))));
      final report = msgs.firstWhere((m) => m['role'] == 'agent' && m['live'] != true && ((m['at'] as num?)?.toInt() ?? 0) >= ended, orElse: () => const {});
      if (report.isNotEmpty && !cardAfter.containsKey('${report['id']}')) cardAfter['${report['id']}'] = j;
    }
    marks.sort((a, b) => a.$1.compareTo(b.$1));
    var mi = 0;
    void flush(int upTo) {
      while (mi < marks.length && marks[mi].$1 <= upTo) {
        items.add(marks[mi++].$2);
      }
    }
    for (final (i, m) in msgs.indexed) {
      final next = i + 1 < msgs.length ? msgs[i + 1] : null;
      final role = '${m['role']}';
      if ((m['at'] as num?)?.toInt() case final at?) flush(at);
      if (role == 'user') {
        items.add(
          _Mine(
            '${m['text'] ?? ''}',
            accent: accent,
            react: styled(r.look, '${m['react'] ?? ''}'),
            files: _shots(m['files']),
            voice: m['voice'] == true,
            tick: seenAt(i) ? 'seen' : 'delivered',
            newest: i == lastMine,
            at: (m['at'] as num?)?.toInt(),
            seenAt: (m['seen'] as num?)?.toInt(),
            key: ValueKey('u${m['id']}'),
          ),
        );
      } else if (role == 'note') {
        items.add(m['kind'] == 'fold' ? _FoldLine(m, accent: accent, key: ValueKey('f${m['id']}')) : _NoteLine('${m['text'] ?? ''}', kind: '${m['kind'] ?? ''}', key: ValueKey('n${m['id']}')));
      } else {
        final faced = next == null ? !(r.state == 'working' && m['live'] != true) : next['role'] != 'agent';
        items.add(_Theirs(m, accent: accent, faced: faced || m['live'] == true, onApp: onApp, chips: '${m['id']}' == chipsFor, key: ValueKey('a${m['id']}')));
        if (cardAfter['${m['id']}'] case final j?) items.add(JobCard(j, accent: accent, key: ValueKey('job${j['id']}')));
      }
    }
    flush(1 << 52);
    for (final (n, (id, text, files)) in r.sending.indexed) {
      items.add(_Mine(text, accent: accent, waiting: true, tick: 'sending', newest: n == r.sending.length - 1, files: [for (final f in files) Shot.local(f)], key: ValueKey('s$id')));
    }
    final lastLive = msgs.isNotEmpty && msgs.last['live'] == true && '${msgs.last['text'] ?? ''}'.isNotEmpty;
    // the dots: only while it really writes (an older AFH there doesn't say: then while it works)
    if (!reading && (r.typing != null ? r.state == 'working' && r.typing! && !lastLive : (r.state == 'working' && !lastLive) || (r.sending.isNotEmpty && r.state != 'waiting'))) {
      items.add(_Typing(accent: accent, doing: r.doing, key: const ValueKey('typing')));
    }
    final hub = rafiqHub();
    if (hub != null) {
      for (final w in r.waiting) {
        final ask = hub.asks['${w['id']}'] ?? Ask(hub, {...w, 'sessionID': r.thread});
        items.add(
          Padding(
            key: ValueKey('w${w['id']}'),
            padding: const EdgeInsets.fromLTRB(gutter, 10, gutter, 4),
            child: Rise(0, child: AskCard(ask, key: ValueKey('ask${w['id']}'))),
          ),
        );
      }
    }
    if (r.loaded && r.online && r.model['ready'] == false) {
      // a fresh Rafiq (on a new server, say) has no model yet: say so where its reply would be, with the way to give it one
      items.add(
        Padding(
          key: const ValueKey('nomodel'),
          padding: const EdgeInsets.fromLTRB(gutter, 10, gutter, 0),
          child: Rise(
            0,
            child: Press(
              onTap: () => pickRafiqModel(context, accent), // the whole card, not only its action
              child: Note(
                t('{} has no model to think with yet, so it can\'t answer. Give it one: your ChatGPT plan, or a free model.', r.name),
                icon: LucideIcons.sparkles,
                color: accent,
                action: t('Choose a model'),
                onTap: () => pickRafiqModel(context, accent),
              ),
            ),
          ),
        ),
      );
    }
    if (r.error != null && r.loaded && r.online) {
      items.add(Padding(padding: const EdgeInsets.fromLTRB(gutter, 10, gutter, 0), child: Note(r.error!, icon: LucideIcons.circleAlert, color: p.bad)));
    }
    if (items.isEmpty) {
      return r.loaded ? _Hello(accent: accent) : const Center(child: Pulse(size: 22));
    }
    return ShaderMask(
      shaderCallback: (rect) => const LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [Colors.transparent, Colors.white], stops: [0, .04]).createShader(rect),
      blendMode: BlendMode.dstIn,
      child: ListView.builder(
        controller: scroll,
        reverse: true,
        physics: const BouncingScrollPhysics(parent: AlwaysScrollableScrollPhysics()),
        padding: const EdgeInsets.only(top: 18, bottom: 10),
        keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
        itemCount: items.length,
        itemBuilder: (_, i) => items[items.length - 1 - i],
      ),
    );
  }
}

/// Nothing said yet: a few things to open with.
class _Hello extends StatelessWidget {
  const _Hello({required this.accent});
  final Color accent;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final ideas = [
      (LucideIcons.sun, t('What can you do for me?')),
      (LucideIcons.globe, t('Open your browser and find me today\'s top tech news')),
      (LucideIcons.clock, t('Every morning at 8, tell me what is on my plate')),
    ];
    return ListView(
      padding: const EdgeInsets.fromLTRB(gutter, 14, gutter, 20),
      children: [
        Rise(
          0,
          child: Text(
            r.state == 'asleep' ? t('{} is asleep', r.name) : t('Hi, I\'m {}.', r.name),
            textAlign: TextAlign.center,
            style: T.title.copyWith(color: p.text),
          ),
        ),
        const SizedBox(height: 6),
        Rise(
          1,
          child: Text(
            r.look.character.isNotEmpty ? r.look.character : t('Yours, always on. Ask me for anything.'),
            textAlign: TextAlign.center,
            style: T.sub.copyWith(color: p.text2),
          ),
        ),
        const SizedBox(height: 22),
        for (final (i, (icon, text)) in ideas.indexed)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Rise(
              i + 2,
              child: Panel(
                r: 18,
                pad: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
                onTap: r.online ? () => r.send(text).catchError((e) => context.mounted ? toast(context, '$e', bad: true) : null) : null,
                child: Row(
                  children: [
                    Icon(icon, size: 18, color: accent),
                    const SizedBox(width: 12),
                    Expanded(child: Text(text, style: T.sub.copyWith(color: p.text))),
                    const SizedBox(width: 10),
                    Icon(LucideIcons.arrowUp, size: 16, color: p.text3),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }
}

/// What went with a message of the user's: a picture is asked from the agent's computer (small in the chat, larger
/// when opened), any other file is shown by its name.
List<Shot> _shots(dynamic files) {
  final pc = Rafiq.i.pc;
  final out = <Shot>[];
  for (final f in asList(files)) {
    final m = asMap(f);
    final path = '${m['path'] ?? ''}';
    final name = '${m['name'] ?? ''}'.isEmpty ? baseName(path) : '${m['name']}';
    final pic = pc != null && path.isNotEmpty && RegExp(r'\.(png|jpe?g|gif|webp)$', caseSensitive: false).hasMatch(path);
    out.add(pic
        ? Shot(name, image: NetworkImage(pc.agentFileUrl(path), headers: pc.headers), full: NetworkImage(pc.agentFileUrl(path, full: true), headers: pc.headers))
        : Shot(name));
  }
  return out;
}

class _Mine extends StatelessWidget {
  const _Mine(this.text, {super.key, required this.accent, this.react = '', this.waiting = false, this.files = const [], this.voice = false, this.tick = '',
      this.newest = false, this.at, this.seenAt});
  final String text, react;

  /// sending | delivered | seen: in the corner of every message, and spelled out under the [newest] one.
  final String tick;
  final bool newest;

  /// When you sent it, and when it read it (ms since the epoch, from its computer).
  final int? at, seenAt;
  final Color accent;

  /// [voice]: said on a call.
  final bool waiting, voice;
  final List<Shot> files;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    if (files.isNotEmpty) {
      // photos and files stand above the words, in the same corner; a message that is only a photo has no bubble
      return Padding(
        padding: EdgeInsetsDirectional.fromSTEB(56, 7, gutter - 4, 0),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Stack(
              clipBehavior: Clip.none,
              children: [
                AnimatedOpacity(duration: med, opacity: waiting ? .6 : 1, child: _Pop(child: SentFiles(files))),
                if (text.isEmpty && react.isNotEmpty)
                  PositionedDirectional(
                    start: -8,
                    bottom: -13,
                    child: _Pop(
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
                        decoration: BoxDecoration(color: p.raised, borderRadius: BorderRadius.circular(14), border: Border.all(color: p.bg, width: 2)),
                        child: Text(react, style: const TextStyle(fontSize: 14, height: 1.15)),
                      ),
                    ),
                  ),
              ],
            ),
            if (text.isNotEmpty)
              Transform.translate(
                offset: const Offset(0, -1),
                child: _bubble(context, flush: true),
              )
            else ...[
              SizedBox(height: react.isEmpty ? 5 : 15),
              if (newest) _meta(context),
            ],
          ],
        ),
      );
    }
    return _bubble(context);
  }

  /// Sending, delivered, or seen with its face beside it.
  Widget _meta(BuildContext context) {
    final p = context.p;
    final seen = tick == 'seen';
    return Padding(
      padding: const EdgeInsetsDirectional.only(top: 1, end: 2, bottom: 2),
      child: Swap(
        align: AlignmentDirectional.centerEnd.resolve(Directionality.of(context)),
        child: Row(
          key: ValueKey(tick),
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              tick == 'sending' ? LucideIcons.clock3 : LucideIcons.checkCheck,
              size: 13,
              color: seen ? rafiqInk(accent, p) : p.text3,
            ),
            if (seen) ...[
              const SizedBox(width: 5),
              RafiqFace(Rafiq.i.look, size: 15, alive: false, floor: false),
              const SizedBox(width: 3),
              Text(seenAt == null ? t('Seen') : t('Seen {}', clockOf(context, seenAt!)), style: T.tiny.copyWith(color: p.text3, fontSize: 11)),
            ] else if (tick == 'delivered') ...[
              const SizedBox(width: 4),
              Text(t('Delivered'), style: T.tiny.copyWith(color: p.text3, fontSize: 11)),
            ] else if (tick == 'sending') ...[
              const SizedBox(width: 4),
              Text(t('Sending'), style: T.tiny.copyWith(color: p.text3, fontSize: 11)),
            ],
          ],
        ),
      ),
    );
  }

  Widget _bubble(BuildContext context, {bool flush = false}) {
    final p = context.p;
    final on = p.text;
    final w = MediaQuery.sizeOf(context).width;
    final bubble = _bubbleOnly(context, p, on, w);
    return Padding(
      padding: flush ? EdgeInsetsDirectional.fromSTEB(0, 6, 0, !newest ? (react.isEmpty ? 5 : 15) : 3) : EdgeInsetsDirectional.fromSTEB(56, 7, gutter - 4, !newest ? (react.isEmpty ? 5 : 15) : 3),
      child: !newest
          ? bubble
          : Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                bubble,
                SizedBox(height: react.isEmpty ? 2 : 10),
                _meta(context),
              ],
            ),
    );
  }

  Widget _bubbleOnly(BuildContext context, Pal p, Color on, double w) {
    return Builder(
      builder: (context) => Align(
        alignment: AlignmentDirectional.centerEnd,
        child: Press(
          onLong: () => copyText(context, text),
          scale: .985,
          haptic: false,
          dim: false,
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              AnimatedOpacity(
                duration: med,
                opacity: waiting ? .6 : 1,
                child: Container(
                  constraints: BoxConstraints(maxWidth: w * .78),
                  padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 10),
                  decoration: BoxDecoration(
                    color: p.dark ? p.fill : p.fill2,
                    borderRadius: const BorderRadiusDirectional.only(topStart: Radius.circular(22), topEnd: Radius.circular(22), bottomStart: Radius.circular(22), bottomEnd: Radius.circular(7)),
                    border: Border.all(color: p.line),
                  ),
                  child: Stamped(
                    stamp: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (at != null) Text(clockOf(context, at!), style: T.tiny.copyWith(color: p.text3, fontSize: 10.5)),
                        const SizedBox(width: 3),
                        Icon(
                          tick == 'sending' ? LucideIcons.clock3 : LucideIcons.checkCheck,
                          size: 13,
                          color: tick == 'seen' ? rafiqInk(accent, p) : p.text3,
                        ),
                      ],
                    ),
                    child: () {
                      final dir = isRtl(text) ? TextDirection.rtl : TextDirection.ltr;
                      final words = Text(text, textDirection: dir, style: T.body.copyWith(color: on, height: 1.42, fontSize: 15.5));
                      if (!voice) return words;
                      // said on a call: a small phone before the words, on the side they start from
                      return Row(
                        mainAxisSize: MainAxisSize.min,
                        textDirection: dir,
                        children: [
                          Icon(LucideIcons.phone, size: 14, color: on.withValues(alpha: .72)),
                          const SizedBox(width: 7),
                          Flexible(child: words),
                        ],
                      );
                    }(),
                  ),
                ),
              ),
              if (react.isNotEmpty)
                PositionedDirectional(
                  start: -8,
                  bottom: -13,
                  child: _Pop(
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
                      decoration: BoxDecoration(color: p.raised, borderRadius: BorderRadius.circular(14), border: Border.all(color: p.bg, width: 2)),
                      child: Text(react, style: const TextStyle(fontSize: 14, height: 1.15)),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Lands with a small bounce, once.
class _Pop extends StatefulWidget {
  const _Pop({required this.child});
  final Widget child;
  @override
  State<_Pop> createState() => _PopState();
}

class _PopState extends State<_Pop> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 520))..forward();
  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ScaleTransition(scale: CurvedAnimation(parent: _c, curve: Curves.elasticOut), child: widget.child);
}

class _NoteLine extends StatelessWidget {
  const _NoteLine(this.text, {super.key, this.kind = ''});
  final String text, kind;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10, horizontal: gutter),
      child: Center(
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 5),
          decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(13)),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                switch (kind) {
                  'checkin' || 'brief' => LucideIcons.sunrise,
                  'routine' => LucideIcons.calendarClock,
                  'trigger' => LucideIcons.radar,
                  'health' => LucideIcons.triangleAlert,
                  _ => LucideIcons.info,
                },
                size: 13,
                color: kind == 'health' ? const Color(0xFFF2B33D) : p.text3,
              ),
              const SizedBox(width: 6),
              Flexible(
                child: Text(kind == 'checkin' ? t('Daily check-in') : kind == 'brief' ? t('Morning brief') : text, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text2)),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Where it folded older messages into its notes: tap to read the notes.
class _FoldLine extends StatefulWidget {
  const _FoldLine(this.m, {super.key, required this.accent});
  final J m;
  final Color accent;
  @override
  State<_FoldLine> createState() => _FoldLineState();
}

class _FoldLineState extends State<_FoldLine> {
  bool _open = false;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final m = widget.m;
    final learned = (m['learned'] as num?)?.toInt() ?? 0;
    final notes = '${m['notes'] ?? ''}';
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10, horizontal: gutter),
      child: Column(
        children: [
          Press(
            onTap: notes.isEmpty ? null : () => setState(() => _open = !_open),
            scale: .97,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(14), border: Border.all(color: widget.accent.withValues(alpha: _open ? .5 : .18))),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(LucideIcons.foldVertical, size: 13, color: widget.accent),
                  const SizedBox(width: 6),
                  Flexible(child: Text('${m['text'] ?? t('Folded older messages into its notes')}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text2))),
                  if (learned > 0) ...[const SizedBox(width: 6), Text(t('+{} to memory', learned), style: T.tiny.copyWith(color: widget.accent, fontWeight: FontWeight.w600))],
                  if (notes.isNotEmpty) ...[
                    const SizedBox(width: 3),
                    AnimatedRotation(turns: _open ? .5 : 0, duration: med, child: Icon(LucideIcons.chevronDown, size: 14, color: p.text3)),
                  ],
                ],
              ),
            ),
          ),
          Fold(
            open: _open,
            child: Container(
              margin: const EdgeInsets.only(top: 8),
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
              decoration: BoxDecoration(color: p.surface, borderRadius: BorderRadius.circular(16), border: Border.all(color: p.line)),
              child: Md(notes, style: T.small.copyWith(color: p.text2, height: 1.45)),
            ),
          ),
        ],
      ),
    );
  }
}

const _feels = ['❤️', '😂', '👍', '🔥', '😮', '🙏'];

/// Long press on its message: a reaction (it sees it, and it is kept in mind for the next answers), or copy.
Future<void> _feel(BuildContext context, J m, String text) async {
  final got = await sheet<String>(
    context,
    (ctx) => Padding(
      padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 16 + MediaQuery.paddingOf(ctx).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceEvenly,
            children: [
              for (final (i, e) in _feels.indexed)
                Rise(
                  i,
                  child: Press(
                    onTap: () => Navigator.of(ctx).pop(e),
                    scale: .8,
                    child: AnimatedContainer(
                      duration: med,
                      width: 50,
                      height: 50,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(color: m['felt'] == e ? ctx.p.accent.withValues(alpha: .22) : ctx.p.fill, shape: BoxShape.circle),
                      child: Text(e, style: const TextStyle(fontSize: 25)),
                    ),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 14),
          Group(children: [Tile(t('Copy'), icon: LucideIcons.copy, onTap: () => Navigator.of(ctx).pop('copy'))]),
        ],
      ),
    ),
  );
  if (got == null || !context.mounted) return;
  if (got == 'copy') return copyText(context, text);
  Tap.tick();
  try {
    await Rafiq.i.react('${m['id']}', m['felt'] == got ? '' : got);
  } catch (e) {
    if (context.mounted) toast(context, '$e', bad: true);
  }
}

class _Theirs extends StatefulWidget {
  const _Theirs(this.m, {super.key, required this.accent, required this.faced, required this.onApp, this.chips = false});
  final J m;
  final Color accent;
  final bool faced, chips;
  final ValueChanged<String> onApp;
  @override
  State<_Theirs> createState() => _TheirsState();
}

class _TheirsState extends State<_Theirs> {
  bool _open = false;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final m = widget.m;
    final text = '${m['text'] ?? ''}';
    final live = m['live'] == true;
    final steps = [for (final s in (m['steps'] as List? ?? const [])) '$s'];
    final did = [for (final s in (m['did'] as List? ?? const [])) '$s'];
    final apps = asList(m['apps']);
    final failed = '${m['error'] ?? ''}';
    final w = MediaQuery.sizeOf(context).width;
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(gutter - 8, 5, 34, 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          SizedBox(
            width: 34,
            height: 34,
            child: widget.faced ? RafiqFace(Rafiq.i.look, size: 34, state: live ? 'working' : 'awake', alive: live, floor: false) : null,
          ),
          const SizedBox(width: 6),
          Flexible(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // while it works it is away, like a person doing what you asked: what it did shows (folded) once its words come
                if (steps.isNotEmpty && !live) _Steps(steps: steps, did: did, live: live, open: _open, accent: widget.accent, onTap: () => setState(() => _open = !_open)),
                if (text.isNotEmpty)
                  Press(
                    onLong: () => Rafiq.i.hasCompanion && !live ? _feel(context, m, text) : copyText(context, text),
                    scale: .99,
                    haptic: false,
                    dim: false,
                    child: Container(
                      constraints: BoxConstraints(maxWidth: w * .8),
                      padding: const EdgeInsets.fromLTRB(15, 9, 15, 10),
                      decoration: BoxDecoration(
                        color: p.surface,
                        borderRadius: const BorderRadiusDirectional.only(topStart: Radius.circular(22), topEnd: Radius.circular(22), bottomEnd: Radius.circular(22), bottomStart: Radius.circular(7)),
                        border: Border.all(color: p.line),
                      ),
                      child: live || m['at'] == null
                          ? Md(text, live: live, style: T.body.copyWith(color: p.text, height: 1.45, fontSize: 15.5))
                          : Stamped(
                              stamp: Text(clockOf(context, (m['at'] as num).toInt()), style: T.tiny.copyWith(color: p.text3, fontSize: 10.5)),
                              child: Md(text, style: T.body.copyWith(color: p.text, height: 1.45, fontSize: 15.5)),
                            ),
                    ),
                  ),
                if ('${m['felt'] ?? ''}'.isNotEmpty)
                  Transform.translate(
                    offset: const Offset(10, -7),
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                      decoration: BoxDecoration(color: p.surface, borderRadius: BorderRadius.circular(12), border: Border.all(color: p.line)),
                      child: Text('${m['felt']}', style: const TextStyle(fontSize: 13)),
                    ).animate().scale(begin: const Offset(.4, .4), duration: 380.ms, curve: Curves.elasticOut),
                  ),
                if (failed.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 6),
                    child: Note(failed, icon: LucideIcons.circleAlert, color: p.bad),
                  ),
                if (failed.isNotEmpty && '${asMap(m['verify'])['url'] ?? ''}'.startsWith('https://'))
                  Padding(
                    padding: const EdgeInsets.only(top: 6),
                    child: Btn(t('Verify your account'), icon: LucideIcons.externalLink, kind: Kind.soft, small: true, wide: false,
                        onTap: () => openVerify('${asMap(m['verify'])['url']}')),
                  ),
                if (m['stopped'] == true)
                  Padding(
                    padding: const EdgeInsetsDirectional.only(top: 5, start: 6),
                    child: Text(t('Stopped'), style: T.tiny.copyWith(color: p.text3)),
                  ),
                if (widget.chips && (m['chips'] as List? ?? const []).isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final (i, c) in [for (final c in m['chips'] as List) '$c'].indexed)
                          Press(
                            onTap: () {
                              Tap.tick();
                              unawaited(Rafiq.i.send(c));
                            },
                            child: Container(
                              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                              decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(18), border: Border.all(color: p.line)),
                              child: Text(c, style: T.label.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                            ),
                          ).animate().fadeIn(delay: (120 + i * 70).ms, duration: 260.ms).slideY(begin: .4, end: 0, curve: Curves.easeOutBack),
                      ],
                    ),
                  ),
                if (apps.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final a in apps)
                          Press(
                            onTap: () => widget.onApp('${a['id'] ?? ''}'),
                            child: Container(
                              padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 9),
                              decoration: BoxDecoration(color: widget.accent.withValues(alpha: .14), borderRadius: BorderRadius.circular(16), border: Border.all(color: widget.accent.withValues(alpha: .5))),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Icon(LucideIcons.plug, size: 15, color: widget.accent),
                                  const SizedBox(width: 7),
                                  Text(t('Connect {}', '${a['name']}'), style: T.label.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                                ],
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// What it did on the way to its answer: a cable with a tick on every step.
class _Steps extends StatelessWidget {
  const _Steps({required this.steps, required this.did, required this.live, required this.open, required this.accent, required this.onTap});
  final List<String> steps, did;
  final bool live, open;
  final Color accent;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final n = steps.length;
    final head = live ? stepWords(steps.last) : (n == 1 ? stepWords(steps.first) : t('{} steps', n));
    return Padding(
      padding: const EdgeInsetsDirectional.only(start: 4, bottom: 6, top: 2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Press(
            onTap: onTap,
            scale: .98,
            dim: false,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                live ? const Pulse(size: 13) : _Tick(accent: accent, size: 15),
                const SizedBox(width: 8),
                Flexible(
                  child: live
                      ? Shine(head, style: T.label.copyWith(color: p.text2))
                      : Text(head, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text2)),
                ),
                const SizedBox(width: 4),
                AnimatedRotation(
                  turns: open ? .5 : 0,
                  duration: med,
                  child: Icon(LucideIcons.chevronDown, size: 15, color: p.text3),
                ),
              ],
            ),
          ),
          Fold(
            open: open,
            child: Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (final (i, s) in steps.indexed)
                    IntrinsicHeight(
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          SizedBox(
                            width: 15,
                            child: Column(
                              children: [
                                live && i == n - 1 ? const Padding(padding: EdgeInsets.only(top: 1), child: Pulse(size: 12)) : _Tick(accent: accent, size: 13),
                                if (i < n - 1) Expanded(child: Container(width: 1.6, margin: const EdgeInsets.symmetric(vertical: 2), decoration: BoxDecoration(color: accent.withValues(alpha: .45), borderRadius: BorderRadius.circular(1)))),
                              ],
                            ),
                          ),
                          const SizedBox(width: 9),
                          Flexible(
                            child: Padding(
                              padding: const EdgeInsets.only(bottom: 9),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(stepWords(s), style: T.small.copyWith(color: p.text, fontWeight: FontWeight.w500, height: 1.2)),
                                  if (i < did.length && did[i].isNotEmpty)
                                    Text(did[i], maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                                ],
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _Tick extends StatelessWidget {
  const _Tick({required this.accent, required this.size});
  final Color accent;
  final double size;
  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(color: accent, shape: BoxShape.circle),
    child: Icon(LucideIcons.check, size: size * .68, color: onRafiq(accent)),
  );
}

/// It is on it: three dots that take turns, and what it is doing in a few words.
class _Typing extends StatefulWidget {
  const _Typing({super.key, required this.accent, required this.doing});
  final Color accent;
  final String doing;
  @override
  State<_Typing> createState() => _TypingState();
}

class _TypingState extends State<_Typing> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1150));
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    calmOf(context) ? _c.value = .3 : _c.repeat();
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(gutter - 8, 5, 34, 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          RafiqFace(Rafiq.i.look, size: 34, state: 'working', floor: false),
          const SizedBox(width: 6),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 13),
            decoration: BoxDecoration(
              color: p.surface,
              borderRadius: const BorderRadiusDirectional.only(topStart: Radius.circular(22), topEnd: Radius.circular(22), bottomEnd: Radius.circular(22), bottomStart: Radius.circular(7)),
              border: Border.all(color: p.line),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                AnimatedBuilder(
                  animation: _c,
                  builder: (_, _) => Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      for (var i = 0; i < 3; i++)
                        Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 2.5),
                          child: Transform.translate(
                            offset: Offset(0, -4.5 * math.max(0, math.sin((_c.value - i * .16) * math.pi * 2))),
                            child: Dot(Color.lerp(p.text3, widget.accent, math.max(0, math.sin((_c.value - i * .16) * math.pi * 2)))!, size: 7),
                          ),
                        ),
                    ],
                  ),
                ),
                if (widget.doing.isNotEmpty) ...[
                  const SizedBox(width: 9),
                  Shine(stepWords(widget.doing), style: T.small.copyWith(color: p.text2)),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Where you write to it: an island with its colour around the edge.
class _Island extends StatefulWidget {
  const _Island({required this.controller, required this.focus, required this.accent, required this.hint, required this.working, required this.enabled, required this.files, required this.onAdd, required this.onRemove, required this.onSend, required this.onStop, required this.onCall});
  final TextEditingController controller;
  final FocusNode focus;
  final Color accent;
  final String hint;
  final bool working, enabled;
  final List<Att> files;
  final void Function(Att) onRemove;
  final VoidCallback onAdd, onSend, onStop;

  /// Rings it; gets where the button is, so the call opens out of it.
  final void Function(Offset from) onCall;
  @override
  State<_Island> createState() => _IslandState();
}

class _IslandState extends State<_Island> {
  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_changed);
  }

  @override
  void dispose() {
    widget.controller.removeListener(_changed);
    super.dispose();
  }

  void _changed() => setState(() {});

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final a = widget.accent;
    final has = widget.controller.text.trim().isNotEmpty || widget.files.isNotEmpty;
    final focused = widget.focus.hasFocus;
    final kb = MediaQuery.viewInsetsOf(context).bottom;
    final stop = widget.working && !has;
    final call = !has && !stop; // nothing written: the button rings it instead
    return Padding(
      padding: EdgeInsets.fromLTRB(12, 4, 12, (kb > 0 ? 8 : MediaQuery.paddingOf(context).bottom + 10)),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Press(
            onTap: widget.enabled ? widget.onAdd : null,
            scale: .86,
            label: t('Add a photo or a file'),
            child: Container(
              width: 50,
              height: 50,
              decoration: GlassBox(p, r: 25, color: widget.files.isEmpty ? null : Color.alphaBlend(a.withValues(alpha: .16), p.surface)),
              child: AnimatedRotation(
                turns: widget.files.isEmpty ? 0 : .125,
                duration: med,
                curve: Curves.easeOutBack,
                child: Icon(LucideIcons.plus, size: 21, color: widget.files.isEmpty ? p.text : a),
              ),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: AnimatedContainer(
              duration: med,
              curve: Curves.easeOut,
              constraints: const BoxConstraints(minHeight: 50),
              padding: const EdgeInsets.symmetric(horizontal: 18),
              decoration: BoxDecoration(
                color: p.surface,
                borderRadius: BorderRadius.circular(25),
                border: Border.all(color: focused ? a.withValues(alpha: .7) : p.line, width: focused ? 1.3 : 1),
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (widget.files.isNotEmpty) Padding(padding: const EdgeInsetsDirectional.fromSTEB(0, 10, 0, 0), child: AttStrip(widget.files, onRemove: widget.onRemove)),
                  TextField(
                    controller: widget.controller,
                    focusNode: widget.focus,
                    // always writable: switching it off while its computer blinks on the line would drop the keyboard mid-word;
                    // the send button is what waits for it
                    minLines: 1,
                    maxLines: 5,
                    textCapitalization: TextCapitalization.sentences,
                    keyboardAppearance: p.dark ? Brightness.dark : Brightness.light,
                    style: T.body.copyWith(color: p.text, height: 1.35),
                    cursorColor: a,
                    decoration: InputDecoration(
                      isCollapsed: true,
                      contentPadding: const EdgeInsets.symmetric(vertical: 14),
                      border: InputBorder.none,
                      hintText: widget.hint,
                      hintStyle: T.body.copyWith(color: p.text3, height: 1.35),
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(width: 8),
          Builder(
            builder: (here) => Press(
              onTap: !widget.enabled
                  ? null
                  : (stop
                        ? widget.onStop
                        : (has
                              ? widget.onSend
                              : () {
                                  final box = here.findRenderObject() as RenderBox?;
                                  widget.onCall(box == null ? Offset.zero : box.localToGlobal(box.size.center(Offset.zero)));
                                })),
              scale: .88,
              label: stop ? t('Stop') : (call ? t('Call {}', Rafiq.i.name) : t('Send')),
              // words to send: the ink key. Nothing written: a glass key that rings him.
              child: AnimatedContainer(
                duration: med,
                width: 50,
                height: 50,
                decoration: has || stop
                    ? BoxDecoration(
                        color: p.inv,
                        borderRadius: BorderRadius.circular(25),
                        border: Border.all(color: p.inv),
                        boxShadow: [BoxShadow(color: Color(p.dark ? 0x52000000 : 0x1F0A0A0C), blurRadius: 8, offset: const Offset(0, 3))],
                      )
                    : BoxDecoration(color: p.surface, borderRadius: BorderRadius.circular(25), border: Border.all(color: p.line)),
                child: Swap(
                  child: Icon(
                    stop ? LucideIcons.square : (call ? LucideIcons.phone : LucideIcons.arrowUp),
                    key: ValueKey(stop ? 0 : (call ? 1 : 2)),
                    size: stop ? 15 : (call ? 19 : 21),
                    color: has || stop ? p.onInv : (widget.enabled ? p.text : p.text3),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Under its face while it works: pause / resume, and "it needs you" when a "not a robot" check stopped it.
class _NowBar extends StatelessWidget {
  const _NowBar({required this.accent, required this.onScreen});
  final Color accent;
  final VoidCallback onScreen;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final c = r.check;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 6),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (c != null)
            Press(
              onTap: onScreen,
              child: Container(
                width: double.infinity,
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                decoration: BoxDecoration(color: const Color(0xFFF59E0B).withValues(alpha: .16), borderRadius: BorderRadius.circular(14), border: Border.all(color: const Color(0xFFF59E0B).withValues(alpha: .6))),
                child: Row(
                  children: [
                    const Icon(LucideIcons.shieldAlert, size: 18, color: Color(0xFFF59E0B)),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(t('{} needs you: {} on {}. Tap here, then pass it on its screen.', r.name, '${c['kind']}', '${c['site']}'), style: T.small.copyWith(color: p.text)),
                    ),
                  ],
                ),
              ),
            ),
          if (c != null && r.working) const SizedBox(height: 6),
          if (r.working)
            Align(
              child: CChip(r.paused ? t('Resume') : t('Pause after this step'), icon: r.paused ? LucideIcons.play : LucideIcons.pause, on: r.paused, onTap: () => r.pause(!r.paused).catchError((_) {})),
            ),
        ],
      ),
    );
  }
}


/// A time of day the way this phone shows them (12 or 24 hours, its own digits): 10:42 PM, ١٠:٤٢ م.
String clockOf(BuildContext context, int ms) => MaterialLocalizations.of(context).formatTimeOfDay(
  TimeOfDay.fromDateTime(DateTime.fromMillisecondsSinceEpoch(ms)),
  alwaysUse24HourFormat: MediaQuery.alwaysUse24HourFormatOf(context),
);

/// A message with its time (and ticks) tucked in its bottom corner, like a chat app: under the words, at the end.
class Stamped extends StatelessWidget {
  const Stamped({super.key, required this.child, required this.stamp});
  final Widget child, stamp;
  @override
  Widget build(BuildContext context) => Stack(
    clipBehavior: Clip.none,
    children: [
      ConstrainedBox(
        constraints: const BoxConstraints(minWidth: 76),
        child: Padding(padding: const EdgeInsets.only(bottom: 15), child: child),
      ),
      PositionedDirectional(end: -4, bottom: -3, child: stamp),
    ],
  );
}
