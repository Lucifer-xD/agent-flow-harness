// The scene (AFH Next). Home is its ground: what waits for you, what is running, what ended (home.dart). Over it,
// the same everywhere: a round key at each end ("You" and search) and Rafiq between them with his plate. At the
// bottom, the one box: "new" asks where and which project by their names, what you write goes to Rafiq, and the
// ink key sends it, or listens while you hold it. Everything that is set once is in the "You" sheet.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:quick_actions/quick_actions.dart';

import '../core/ai.dart';
import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/native.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/runs.dart';
import '../core/store.dart';
import '../core/voice.dart';
import '../ui/duo.dart';
import '../ui/next.dart';
import '../ui/rafiq_face.dart';
import '../ui/zero.dart';
import 'account.dart';
import 'assistants.dart';
import 'chat.dart';
import 'compose.dart';
import 'computer.dart';
import 'home.dart';
import 'lists.dart';
import 'new_work.dart';
import 'pick.dart';
import 'providers.dart';
import 'rafiq.dart';
import 'scene.dart';
import 'search.dart';
import 'talk.dart';
import 'thread.dart';
import 'you.dart';

class Shell extends StatefulWidget {
  const Shell({super.key});
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  final _scroll = ScrollController();
  Timer? _poll;
  int _asks = 0;
  Set<String> _running = {};

  @override
  void initState() {
    super.initState();
    Runs.i.confirm = (title, text, action) async => mounted && await confirm(context, title, text, action);
    Notify.onOpen = (cid, sid) => _thread(cid, sid);
    Notify.onOpenChat = (id) {
      final c = Chats.i.byId(id);
      if (c != null) _open(ChatScreen(c));
    };
    Notify.onOpenRafiq = () {
      if (mounted && !Notify.rafiqOpen) openRafiq(context);
    };
    Native.onShared = (s) {
      if (mounted) compose(context, text: s.text.isEmpty ? null : s.text, files: s.files);
    };
    Native.listen();
    _asks = Hubs.i.asks.length;
    _running = _runningNow();
    Hubs.i.addListener(_hear);
    unawaited(Notify.init());
    unawaited(Account.i.refresh());
    _poll = Timer.periodic(const Duration(seconds: 45), (_) {
      if (Notify.inFront && Account.i.signedIn) Account.i.refresh();
    });
    const QuickActions().initialize((id) {
      if (!mounted) return;
      switch (id) {
        case 'chat':
          _open(ChatScreen(newChat(), focus: true));
        case 'work':
          compose(context, where: 1);
        case 'talk':
          _talk();
      }
    });
    const QuickActions().setShortcutItems([
      ShortcutItem(type: 'chat', localizedTitle: t('New chat'), icon: 'ic_s_chat'),
      ShortcutItem(type: 'work', localizedTitle: t('New thread'), icon: 'ic_s_work'),
      ShortcutItem(type: 'talk', localizedTitle: t('Talk'), icon: 'ic_s_talk'),
    ]);
  }

  void _open(Widget w) {
    if (mounted) go(context, w);
  }

  Set<String> _runningNow() => {
    for (final (h, s) in Hubs.i.threads(running: true))
      if (s['parentID'] == null) '${h.computer.id}/${s['id']}',
  };

  /// One sound when something new needs you, another when work you could see running is done.
  void _hear() {
    final asks = Hubs.i.asks.length, running = _runningNow();
    if (Notify.inFront) {
      if (asks > _asks) {
        Snd.need();
      } else if (_running.difference(running).isNotEmpty && asks <= _asks) {
        Snd.done();
      }
    }
    _asks = asks;
    _running = running;
  }

  void _talk() => firstModel() == null ? _open(const ProvidersScreen()) : go(context, TalkScreen(newChat()), over: true);

  Future<void> _thread(String cid, String sid) async {
    for (var i = 0; i < 20 && Hubs.i.of(cid) == null; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 300));
    }
    final h = Hubs.i.of(cid);
    if (h == null || !mounted || Notify.openThread == '$cid/$sid') return;
    openThread(context, h, sid);
  }

  @override
  void dispose() {
    _poll?.cancel();
    Hubs.i.removeListener(_hear);
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ShellFrame(scroll: _scroll);
}

/// The scene with nothing wired to it. Home is its ground. Over it, the same on every page: a round key at each
/// end and Rafiq between them, big while you are at the top of home and small in a ring once you scroll, with his
/// plate hanging under him. At the bottom, the one box.
class ShellFrame extends StatefulWidget {
  const ShellFrame({super.key, this.scroll});
  final ScrollController? scroll;
  @override
  State<ShellFrame> createState() => _ShellFrameState();
}

class _ShellFrameState extends State<ShellFrame> with TickerProviderStateMixin {
  late final ScrollController _scroll = widget.scroll ?? ScrollController();
  final _text = TextEditingController();
  final _focus = FocusNode();
  final _go = GlobalKey();

  /// Where Rafiq looks: at your finger for a moment, then his own way again.
  final _gaze = ValueNotifier<Offset?>(null);
  Timer? _gazeOff;

  /// Hold and talk: the layer that grows out of the key, what was heard so far, and whether the finger has gone
  /// far enough up to throw it away.
  late final _listen = SpringCtl(this, k: 210, c: 25);
  bool _hearing = false, _drop = false, _held = false;
  String _heard = '';
  Timer? _hold;
  double _downY = 0;

  bool get _rafiq => Rafiq.i.host != null && Rafiq.i.online;

  @override
  void initState() {
    super.initState();
    _text.addListener(_redraw);
    _focus.addListener(_redraw);
  }

  void _redraw() => mounted ? setState(() {}) : null;

  @override
  void dispose() {
    _hold?.cancel();
    _gazeOff?.cancel();
    if (_hearing) Voice.i.stopListening(cancel: true);
    if (widget.scroll == null) _scroll.dispose();
    _text.dispose();
    _focus.dispose();
    _gaze.dispose();
    _listen.dispose();
    super.dispose();
  }

  void _look(Offset at) {
    final size = MediaQuery.sizeOf(context);
    final me = Offset(size.width / 2, MediaQuery.paddingOf(context).top + 130);
    _gaze.value = Offset(((at.dx - me.dx) / (size.width / 2)).clamp(-1.0, 1.0), ((at.dy - me.dy) / (size.height * .5)).clamp(-1.0, 1.0));
    _gazeOff?.cancel();
    _gazeOff = Timer(const Duration(milliseconds: 1600), () => mounted ? _gaze.value = null : null);
  }

  /// What you wrote goes to Rafiq, in his conversation. Without him, it starts something new.
  Future<void> _send([String? said]) async {
    final text = (said ?? _text.text).trim();
    if (text.isEmpty) return;
    _text.clear();
    _focus.unfocus();
    Tap.mid();
    Snd.send();
    if (!_rafiq) {
      await openNew(context, text: text);
      return;
    }
    unawaited(openRafiq(context));
    try {
      await Rafiq.i.send(text);
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  // ---- hold and talk ----

  void _down(PointerDownEvent e) {
    if (_text.text.trim().isNotEmpty) return;
    _downY = e.position.dy;
    _held = false;
    _hold?.cancel();
    _hold = Timer(const Duration(milliseconds: 170), _hear);
  }

  Future<void> _hear() async {
    if (!mounted) return;
    _held = true;
    Tap.mid();
    _focus.unfocus();
    setState(() {
      _hearing = true;
      _drop = false;
      _heard = '';
    });
    _listen.to(1);
    final ok = await Voice.i.listen(
      pause: const Duration(seconds: 30),
      onText: (s) {
        if (_hearing && mounted) setState(() => _heard = s);
      },
      onDone: (s) {
        if (!mounted) return;
        final had = _hearing || _wait;
        final dropped = _drop;
        _close();
        if (had && !dropped && s.trim().isNotEmpty) _send(s);
      },
    );
    if (!ok && mounted) {
      _close();
      if (Voice.i.error != null) toast(context, Voice.i.error!, bad: true);
    }
  }

  /// The finger is up and the words are still being written down.
  bool _wait = false;

  void _move(PointerMoveEvent e) {
    if (!_hearing) return;
    final drop = _downY - e.position.dy > 70;
    if (drop != _drop) {
      Tap.tick();
      setState(() => _drop = drop);
    }
  }

  void _up(PointerEvent e) {
    _hold?.cancel();
    if (_hearing) {
      if (_drop) {
        Voice.i.stopListening(cancel: true);
        Snd.no();
        _close();
        toast(context, t('Thrown away'));
      } else {
        // let go: what was said is written down, then sent
        setState(() {
          _hearing = false;
          _wait = true;
        });
        Voice.i.stopListening();
        Timer(const Duration(seconds: 25), () => mounted && _wait ? _close() : null);
      }
      return;
    }
    if (_held || e is PointerCancelEvent) return;
    if (_text.text.trim().isNotEmpty) {
      _send();
    } else {
      Tap.tick();
      toast(context, t('Hold and talk'));
    }
  }

  void _close() {
    if (!mounted) return;
    setState(() {
      _hearing = false;
      _wait = false;
    });
    _listen.to(0, k: 300, c: 32);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final mq = MediaQuery.paddingOf(context);
    final kb = MediaQuery.viewInsetsOf(context).bottom;
    final typed = _text.text.trim().isNotEmpty;
    final scene = Stack(
      fit: StackFit.expand,
      children: [
        Positioned.fill(child: HomeList(controller: _scroll, top: mq.top + 262, bottom: 124 + mq.bottom, onNew: () => openNew(context))),
        // what scrolls goes under the top and under the box, fading
        Positioned(top: 0, left: 0, right: 0, height: mq.top + 96, child: IgnorePointer(child: _Fade(top: true, clear: (mq.top + 40) / (mq.top + 96)))),
        Positioned(bottom: 0, left: 0, right: 0, height: 122 + mq.bottom + kb, child: IgnorePointer(child: _Fade(top: false, clear: (56 + mq.bottom + kb) / (122 + mq.bottom + kb)))),
        // hold and talk: a layer that grows out of the key, under the keys, Rafiq and the box
        Positioned.fill(
          child: AnimatedBuilder(
            animation: _listen.a,
            builder: (context, _) {
              final v = _listen.v.clamp(0.0, 1.2);
              if (v <= .001) return const SizedBox.shrink();
              final box = _go.currentContext?.findRenderObject() as RenderBox?;
              final size = MediaQuery.sizeOf(context);
              final from = box == null ? Offset(size.width - 40, size.height - 60) : box.localToGlobal(box.size.center(Offset.zero));
              return ClipPath(
                clipper: _Circle(from, 22 + (size.longestSide * 1.25 - 22) * v),
                child: _Listening(heard: _heard, drop: _drop, writing: _wait, v: v),
              );
            },
          ),
        ),
        Positioned(top: 0, left: 0, right: 0, child: _Hero(scroll: _scroll, gaze: _gaze, listening: _hearing || _wait, onTap: () => openRafiq(context))),
        // the two keys: you, and one search
        PositionedDirectional(top: mq.top + 10, start: 14, child: SceneKey('person', tip: t('You'), onTap: () => openYou(context))),
        PositionedDirectional(top: mq.top + 10, end: 14, child: SceneKey('', lucide: LucideIcons.search, tip: t('Search'), onTap: () => go(context, const SearchScreen()))),
        // the one box
        Positioned(
          left: 12,
          right: 12,
          bottom: 14 + (kb > 0 ? kb - 4 : mq.bottom),
          child: Glassy(
            r: 29,
            child: SizedBox(
              height: 58,
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 7),
                child: Row(
                  children: [
                    // "new" asks where, then which project, by their names
                    AnimatedSize(
                      duration: const Duration(milliseconds: 420),
                      curve: ease,
                      alignment: AlignmentDirectional.centerStart,
                      child: typed || _hearing || _wait
                          ? const SizedBox(height: 40)
                          : Press(
                              onTap: () => openNew(context),
                              scale: .94,
                              label: t('New'),
                              child: Container(
                                height: 40,
                                padding: const EdgeInsetsDirectional.fromSTEB(10, 0, 13, 0),
                                decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(20)),
                                child: Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Duo('plus', size: 18, color: p.text),
                                    const SizedBox(width: 5),
                                    Text(t('New'), style: T.label.copyWith(fontSize: 13.5, fontWeight: FontWeight.w600, color: p.text)),
                                  ],
                                ),
                              ),
                            ),
                    ),
                    const SizedBox(width: 6),
                    Expanded(
                      child: TextField(
                        controller: _text,
                        focusNode: _focus,
                        maxLines: 1,
                        textInputAction: TextInputAction.send,
                        onSubmitted: (_) => _send(),
                        textCapitalization: TextCapitalization.sentences,
                        textDirection: writeDir(_text.text),
                        cursorColor: p.text,
                        style: T.body.copyWith(color: p.text, fontSize: 15, fontWeight: FontWeight.w500, height: 1.3),
                        decoration: InputDecoration(
                          isDense: true,
                          border: InputBorder.none,
                          contentPadding: const EdgeInsets.symmetric(horizontal: 8, vertical: 14),
                          hintText: _hearing ? t('Listening…') : (_wait ? t('Writing it down…') : (_rafiq ? t('Tell {}…', Rafiq.i.name) : t('Say what you want done…'))),
                          hintMaxLines: 1,
                          hintStyle: T.body.copyWith(color: p.text3, fontSize: 15, fontWeight: FontWeight.w500, height: 1.3),
                        ),
                      ),
                    ),
                    const SizedBox(width: 6),
                    // the ink key: send what you wrote, or hold it and talk
                    Listener(
                      onPointerDown: _down,
                      onPointerMove: _move,
                      onPointerUp: _up,
                      onPointerCancel: _up,
                      child: Semantics(
                        button: true,
                        label: typed ? t('Send') : t('Hold and talk'),
                        child: AnimatedScale(
                          scale: _hearing ? 1.26 : 1,
                          duration: const Duration(milliseconds: 300),
                          curve: const Cubic(.2, .9, .25, 1.4),
                          child: Container(
                            key: _go,
                            width: 44,
                            height: 44,
                            alignment: Alignment.center,
                            decoration: BoxDecoration(color: _drop ? p.fill2 : p.inv, shape: BoxShape.circle),
                            child: AnimatedSwitcher(
                              duration: const Duration(milliseconds: 280),
                              switchInCurve: const Cubic(.2, .9, .25, 1.4),
                              transitionBuilder: (c, a) => FadeTransition(
                                opacity: a,
                                child: SlideTransition(position: Tween(begin: const Offset(0, .4), end: Offset.zero).animate(a), child: ScaleTransition(scale: Tween(begin: .5, end: 1.0).animate(a), child: c)),
                              ),
                              child: Duo(typed ? 'send' : 'mic', key: ValueKey(typed), size: 22, color: _drop ? p.text2 : p.onInv),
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
        ),
      ],
    );
    return PopScope(
      canPop: isIOS,
      onPopInvokedWithResult: (did, _) {
        if (!did) Native.background();
      },
      child: Scaffold(
        backgroundColor: p.bg,
        resizeToAvoidBottomInset: false,
        body: Listener(
          behavior: HitTestBehavior.translucent,
          onPointerDown: (e) => _look(e.position),
          onPointerMove: (e) => _look(e.position),
          // home steps back and dims while something is open over it, and comes forward as that closes
          child: AnimatedBuilder(
            animation: sceneDepth,
            child: scene,
            builder: (context, child) {
              final d = sceneDepth.value.clamp(0.0, 1.0);
              // the same shape of tree whatever the depth: home keeps its place in the list and what it holds
              return Stack(
                fit: StackFit.expand,
                children: [
                  Transform.scale(scale: 1 - .06 * d, alignment: const Alignment(0, -.32), child: child),
                  if (d > 0) IgnorePointer(child: ColoredBox(color: p.bg.withValues(alpha: .7 * d))),
                ],
              );
            },
          ),
        ),
      ),
    );
  }
}

/// The ground's own colour over what scrolls: whole at the edge, gone by the other end.
class _Fade extends StatelessWidget {
  const _Fade({required this.top, required this.clear});
  final bool top;

  /// How much of it (0..1, from the edge) hides everything.
  final double clear;
  @override
  Widget build(BuildContext context) {
    final bg = context.p.bg;
    return DecoratedBox(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: top ? Alignment.topCenter : Alignment.bottomCenter,
          end: top ? Alignment.bottomCenter : Alignment.topCenter,
          colors: [bg, bg, bg.withValues(alpha: 0)],
          stops: [0, clear.clamp(0.0, .95), 1],
        ),
      ),
    );
  }
}

class _Circle extends CustomClipper<Path> {
  _Circle(this.c, this.r);
  final Offset c;
  final double r;
  @override
  Path getClip(Size size) => Path()..addOval(Rect.fromCircle(center: c, radius: r));
  @override
  bool shouldReclip(_Circle o) => o.r != r || o.c != c;
}

/// Rafiq up top with his plate. At the top of home he is big; as the page scrolls he rises into a ring of glass
/// between the two keys and the plate lets go.
class _Hero extends StatelessWidget {
  const _Hero({required this.scroll, required this.gaze, required this.onTap, this.listening = false});
  final ScrollController scroll;
  final ValueListenable<Offset?> gaze;
  final VoidCallback onTap;
  final bool listening;

  @override
  Widget build(BuildContext context) {
    final top = MediaQuery.paddingOf(context).top;
    return ListenableBuilder(
      listenable: Listenable.merge([scroll, Rafiq.i, Hubs.i, Runs.i, gaze]),
      builder: (context, _) {
        final p = context.p;
        final r = Rafiq.i;
        final off = scroll.positions.isEmpty ? 0.0 : scroll.positions.last.pixels;
        final sp = (off / 150).clamp(0.0, 1.0), e = smooth(sp);
        // pulled down past the top, he comes down a little with the page
        final pullDown = off < 0 ? math.min(-off * .35, 40.0) : 0.0;
        final asks = Hubs.i.asks.length + rafiqWaits().length;
        final busy = workingNow().length + Runs.i.live.values.where((x) => !x.chat.temporary).length + (rafiqWork() == null ? 0 : 1);
        final said = listening
            ? t('Listening')
            : asks == 0 && busy == 0
            ? t('All quiet')
            : [
                if (busy > 0) busy == 1 ? t('One running') : t('{} running', busy),
                if (asks > 0) asks == 1 ? t('One waiting on you') : t('{} waiting on you', asks),
              ].join(' · ');
        final state = listening ? 'awake' : (busy > 0 && r.state == 'awake' ? 'working' : (r.state == 'lost' ? 'awake' : r.state));
        return SizedBox(
          height: top + 262,
          child: Stack(
            children: [
              if (e > 0)
                Positioned(
                  top: top + 5,
                  left: 0,
                  right: 0,
                  child: Center(child: Opacity(opacity: e, child: const Glassy(r: 27, shadow: false, child: SizedBox(width: 54, height: 54)))),
                ),
              Positioned(
                top: top + 30,
                left: 0,
                right: 0,
                child: Center(
                  child: Transform(
                    alignment: Alignment.topCenter,
                    transform: Matrix4.translationValues(0, -24 * e + pullDown, 0)..scaleByDouble(1 - .72 * e, 1 - .72 * e, 1, 1),
                    child: Press(
                      onTap: onTap,
                      scale: .94,
                      dim: false,
                      label: r.name,
                      child: SizedBox(
                        width: 184,
                        height: 184,
                        child: Center(
                          child: Hero(
                            tag: rafiqHero,
                            flightShuttleBuilder: rafiqFlight,
                            child: ValueListenableBuilder<int>(
                              valueListenable: r.joy,
                              builder: (_, joy, _) => RafiqFace(r.look, size: 170, state: state, joy: joy, floor: false, idle: true, gaze: listening ? const Offset(0, .5) : gaze.value),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
              if (sp < .42)
                Positioned(
                  top: top + 208 - 70 * e + pullDown,
                  left: 0,
                  right: 0,
                  child: Center(
                    child: Opacity(
                      opacity: (1 - sp * 2.4).clamp(0.0, 1.0),
                      child: Plate(said, working: (busy > 0 || listening) && !calmOf(context), onTap: onTap, tone: asks > 0 && busy == 0 ? p.text : null),
                    ),
                  ),
                ),
            ],
          ),
        );
      },
    );
  }
}

/// What the screen shows while you hold the key and talk: AFH's mark listening, your words as they are heard,
/// and how to send or throw away.
class _Listening extends StatelessWidget {
  const _Listening({required this.heard, required this.drop, required this.writing, required this.v});
  final String heard;
  final bool drop, writing;
  final double v;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final words = heard.trim().split(RegExp(r'\s+')).where((w) => w.isNotEmpty).toList();
    return ColoredBox(
      color: p.bg,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(30, 150, 30, 110),
        child: Opacity(
          opacity: ((v - .25) / .5).clamp(0.0, 1.0),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              AfhLogo(width: 96, intro: false, working: !calmOf(context), fast: !writing),
              const SizedBox(height: 20),
              ConstrainedBox(
                constraints: const BoxConstraints(minHeight: 84),
                child: AnimatedOpacity(
                  opacity: drop ? .35 : 1,
                  duration: const Duration(milliseconds: 200),
                  child: Wrap(
                    alignment: WrapAlignment.center,
                    spacing: 8,
                    children: [
                      for (final (i, w) in words.indexed)
                        _Word(w, key: ValueKey('$i$w'), style: Z.big.copyWith(fontSize: 27, fontWeight: FontWeight.w600, height: 1.55, color: p.text, decoration: drop ? TextDecoration.lineThrough : null)),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 20),
              Text(
                writing ? t('Writing it down…') : (drop ? t('Let go to throw it away') : t('Let go to send · slide up to throw away')),
                textAlign: TextAlign.center,
                style: T.small.copyWith(fontSize: 13, color: p.text3),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// One heard word, arriving.
class _Word extends StatefulWidget {
  const _Word(this.text, {super.key, required this.style});
  final String text;
  final TextStyle style;
  @override
  State<_Word> createState() => _WordState();
}

class _WordState extends State<_Word> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 400))..forward();
  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: _c,
    builder: (context, _) {
      final v = const Cubic(.2, .9, .25, 1.2).transform(_c.value);
      return Opacity(
        opacity: _c.value.clamp(0.0, 1.0),
        child: Transform.translate(offset: Offset(0, 12 * (1 - v)), child: Transform.scale(scale: .94 + .06 * v, child: Text(widget.text, style: widget.style))),
      );
    },
  );
}

/// "You": everything that is set once lives here, away from every day's work. Your account, how AFH looks and
/// sounds, your models, your devices by name, and the long lists.
Future<void> openYou(BuildContext from) => sheet<void>(
  from,
  title: t('You'),
  (context) => ListenableBuilder(
    listenable: Listenable.merge([Account.i, Hubs.i, Settings.i, Chats.i]),
    builder: (context, _) {
      final p = context.p;
      final a = Account.i;
      final ready = [for (final x in providers) if (x.ready) x].length;
      final asks = Hubs.i.asks;
      void to(Widget page) {
        Navigator.pop(context);
        if (from.mounted) go(from, page);
      }

      Widget row(String label, VoidCallback onTap, {String? value, Widget? lead, Widget? trail, bool last = false, bool quiet = false}) => Press(
        onTap: onTap,
        scale: .985,
        child: Container(
          constraints: const BoxConstraints(minHeight: 56),
          padding: const EdgeInsets.symmetric(horizontal: 6),
          decoration: BoxDecoration(border: last ? null : Border(bottom: BorderSide(color: p.line))),
          child: Row(
            children: [
              if (lead != null) ...[lead, const SizedBox(width: 12)],
              Expanded(child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(fontSize: 15, fontWeight: FontWeight.w500, color: quiet ? p.text3 : p.text))),
              if (value != null) Text(value, maxLines: 1, style: T.small.copyWith(color: p.text3)),
              ?trail,
            ],
          ),
        ),
      );
      Widget label(String s) => Padding(
        padding: const EdgeInsetsDirectional.fromSTEB(6, 18, 6, 4),
        child: Text(s, style: T.label.copyWith(fontSize: 12.5, fontWeight: FontWeight.w600, color: p.text3)),
      );
      final mode = Settings.i.themeMode;
      return ListView(
        shrinkWrap: true,
        padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 20 + MediaQuery.paddingOf(context).bottom),
        children: [
          row(
            t('Look'),
            () {},
            trail: _Seg(
              [t('Light'), t('Dark'), t('Auto')],
              const ['light', 'dark', 'system'].indexOf(mode).clamp(0, 2),
              (i) => Settings.i.put('look.mode', const ['light', 'dark', 'system'][i]),
            ),
          ),
          ToggleRow(t('Sounds'), Settings.i.flag('look.sounds', true), (v) {
            Settings.i.put('look.sounds', v);
            if (v) Snd.hear('yes');
          }),
          row(
            a.signedIn ? t('Account') : t('Sign in to AFH'),
            () => to(a.signedIn ? const AccountScreen() : const SignInScreen()),
            value: a.signedIn ? a.email : null,
          ),
          row(t('Models and subscriptions'), () => to(const ProvidersScreen()), value: ready > 0 ? '$ready' : null),
          row(t('Assistants'), () => to(const AssistantsScreen()), value: Settings.i.assistants.isEmpty ? null : '${Settings.i.assistants.length}'),
          row(t('Automations'), () async {
            // they run on a computer: the one online, or the one you choose
            final h = Hubs.i.online.length == 1 ? Hubs.i.online.first : await pickComputer(context);
            if (!context.mounted) return;
            if (h != null) return to(AutomationsScreen(h));
            if (Hubs.i.online.isEmpty) toast(context, t('No computer is online'), bad: true);
          }),
          row(t('All threads'), () => to(const AllWorkScreen())),
          row(t('Archive'), () => to(const ArchiveScreen())),
          row(t('Settings'), () => to(const SettingsScreen()), last: true),
          // your devices, by their names
          label(t('Devices')),
          row(
            t('This phone'),
            () => to(const PhoneScreen()),
            lead: Icon(LucideIcons.smartphone, size: 19, color: p.text2),
            value: Chats.i.shown.isEmpty ? t('No chats yet') : (Chats.i.shown.length == 1 ? t('1 chat') : t('{} chats', Chats.i.shown.length)),
          ),
          for (final c in a.computers)
            Builder(
              builder: (context) {
                final (state, tone) = deviceState(context, c);
                final waits = asks.where((x) => x.hub.computer.id == c.id).length;
                return row(
                  c.name,
                  () => to(ComputerScreen(c)),
                  lead: Icon(deviceIcon(c), size: 19, color: p.text2),
                  trail: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Dot(tone, size: 7),
                      const SizedBox(width: 6),
                      Text(waits > 0 ? (waits == 1 ? t('One waiting on you') : t('{} waiting on you', waits)) : state, style: T.small.copyWith(color: p.text3)),
                    ],
                  ),
                );
              },
            ),
          row(t('Add a device'), () => to(a.signedIn ? const AccountScreen() : const SignInScreen()), lead: Icon(LucideIcons.plus, size: 19, color: p.text2), last: true),
          const SizedBox(height: 18),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 6),
            child: Row(
              children: [
                const AfhLogo(width: 30, intro: false),
                const SizedBox(width: 10),
                Text('AFH $appVersion', style: T.small.copyWith(color: p.text3)),
              ],
            ),
          ),
        ],
      );
    },
  ),
);

/// A row of the "You" sheet that is a switch.
class ToggleRow extends StatelessWidget {
  const ToggleRow(this.label, this.value, this.onChanged, {super.key});
  final String label;
  final bool value;
  final ValueChanged<bool> onChanged;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: () => onChanged(!value),
      scale: .985,
      child: Container(
        constraints: const BoxConstraints(minHeight: 56),
        padding: const EdgeInsets.symmetric(horizontal: 6),
        decoration: BoxDecoration(border: Border(bottom: BorderSide(color: p.line))),
        child: Row(
          children: [
            Expanded(child: Text(label, style: T.row.copyWith(fontSize: 15, fontWeight: FontWeight.w500, color: p.text))),
            Toggle(value, onChanged: onChanged),
          ],
        ),
      ),
    );
  }
}

/// A choice of a few, side by side, in the sheet's own soft fill.
class _Seg extends StatelessWidget {
  const _Seg(this.labels, this.at, this.onPick);
  final List<String> labels;
  final int at;
  final ValueChanged<int> onPick;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Container(
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(14)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (final (i, l) in labels.indexed)
            GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: () {
                if (i != at) {
                  Tap.tick();
                  Snd.tap();
                }
                onPick(i);
              },
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 240),
                curve: ease,
                height: 32,
                padding: const EdgeInsets.symmetric(horizontal: 14),
                alignment: Alignment.center,
                decoration: BoxDecoration(color: i == at ? p.raised : p.raised.withValues(alpha: 0), borderRadius: BorderRadius.circular(11), boxShadow: i == at ? p.edge : null),
                child: Text(l, style: T.label.copyWith(fontSize: 13, fontWeight: FontWeight.w600, color: i == at ? p.text : p.text2)),
              ),
            ),
        ],
      ),
    );
  }
}
