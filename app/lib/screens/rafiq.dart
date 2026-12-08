// Rafiq's place on the phone, "beside you": its one conversation on the whole screen with him sitting on the box you
// write in, a small capsule up top, and his cards, live, that grow into his pages.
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
import '../core/voice.dart';
import '../ui/composer.dart';
import '../ui/duo.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/md.dart';
import '../ui/media.dart';
import '../ui/motion.dart';
import '../ui/rafiq_cast.dart';
import '../ui/rafiq_face.dart';
import 'account.dart';
import 'asks.dart';
import 'pick.dart' show effortName;
import 'rafiq_call.dart';
import 'rafiq_device.dart';
import 'rafiq_pages.dart';
import 'rafiq_more.dart';
import 'rafiq_office.dart';
import 'rafiq_people.dart';
import 'rafiq_vault.dart';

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
    'people': 'Writing to another agent',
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

class _RafiqScreenState extends State<RafiqScreen> {
  /// 0 the chat · 1 browser · 2 apps · 3 routines · 4 memory · 5 settings · 6 vault · 7 people · 8 his office · 9 his cards.
  late int _page = widget.page;

  /// Where back goes from one of his pages: to his cards when it was opened from them, else to the chat.
  int _back = 0;

  /// Where the card you touched was on the screen: its page grows out of it, and shrinks back into it.
  Alignment _from = Alignment.center;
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

  /// It is writing to you now: only while it really writes (an older AFH there doesn't say: then while it works).
  bool _typingNow(bool reading) {
    if (reading) return false;
    final msgs = r.messages;
    final lastLive = msgs.isNotEmpty && msgs.last['live'] == true && '${msgs.last['text'] ?? ''}'.isNotEmpty;
    return r.typing != null ? r.state == 'working' && r.typing! && !lastLive : (r.state == 'working' && !lastLive) || (r.sending.isNotEmpty && r.state != 'waiting');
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
    r.watch(true);
    Notify.rafiqOpen = true;
    _focus.addListener(_changed);
    _focus.addListener(_typed);
    _text.addListener(_typed);
    // what was added in AFH on this phone is there for Rafiq too (and the other way round)
    Timer(const Duration(seconds: 2), () => r.shareProviders());
  }

  @override
  void dispose() {
    r.removeListener(_changed);
    r.watch(false);
    Notify.rafiqOpen = false;
    _readTimer?.cancel();
    _text.dispose();
    _focus.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _changed() {
    if (!mounted) return;
    _noticeReaction();
    setState(() {});
  }

  /// To one of his places. A page opened from his cards goes back to them; one opened from the chat, to the chat.
  void _go(int i, {Alignment? from}) {
    if (i == _page) return;
    Tap.tick();
    _focus.unfocus();
    setState(() {
      if (i >= 1 && i <= 8) _back = _page == 9 ? 9 : (_page == 0 ? 0 : _back);
      _from = from ?? (i == 9 && _page >= 1 && _page <= 8 ? _from : Alignment.center);
      _page = i;
    });
  }

  /// One step back: a page to where it was opened from, his cards to the chat.
  void _up() => _go(_page == 9 ? 0 : _back, from: _from);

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

  /// A touch on him where he sits: he answers it with his body, a different way each time.
  void _poke() {
    Tap.light();
    _feelIt(const ['wave', 'bounce', 'wink', 'wiggle', 'love', 'proud'][_feelN % 6]);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final look = r.look;
    final accent = rafiqAccent(look);
    final mq = MediaQuery.paddingOf(context);
    final ready = r.host != null && r.online;
    final here = ready || r.loaded;
    // out at work on a session: he looks away at it and says so, quiet, no dots
    final out = ready && r.state == 'idle' ? r.outJobs : const <J>[];
    final rtl = Directionality.of(context) == TextDirection.rtl;
    final reading = _reading;
    final typing = ready && _typingNow(reading);
    final state = out.isNotEmpty ? 'working' : r.state;
    final status = r.line != null && Lines.i.updating[r.line!.id] != null
        ? t('Updating to AFH {}…', Lines.i.updating[r.line!.id]!)
        : out.isNotEmpty && !reading
        ? t('Busy · {}', '${out.last['title'] ?? ''}')
        : reading
        ? t('Reading…')
        : r.state == 'working' && r.typing == null && r.doing.isEmpty
        ? t('Typing…')
        : rafiqStatus(r);
    final titles = [r.name, t('Browser'), t('Apps'), t('Routines'), t('Memory'), t('Settings'), t('Vault'), t('People'), t("{}'s office", r.name), r.name];
    final onPage = _page >= 1 && _page <= 8;
    final calm = calmOf(context);
    final body = switch (_page) {
      1 => RafiqBrowserPage(accent: p.text),
      2 => RafiqAppsPage(accent: p.text),
      3 => RafiqRoutinesPage(accent: p.text, onAsk: _ask),
      4 => RafiqMemoryPage(accent: p.text),
      5 => RafiqSettingsPage(accent: p.text),
      6 => RafiqVaultPage(accent: p.text),
      7 => RafiqPeoplePage(accent: p.text),
      8 => _OfficePage(accent: accent),
      9 => _Cards(accent: accent, onOpen: (i, from) => i == 10 ? pickRafiqModel(context, accent) : _go(i, from: from)),
      _ => _Chat(accent: accent, scroll: _scroll, onApp: (id) => _go(2), reading: reading),
    };
    return Look(
      pal: p,
      child: PopScope(
        // a page of his is a step in: back goes where it was opened from, then to the conversation
        canPop: _page == 0,
        onPopInvokedWithResult: (did, _) {
          if (!did) _up();
        },
        child: Scaffold(
          backgroundColor: p.bg,
          body: Column(
            children: [
              SizedBox(height: mq.top),
              AnimatedSwitcher(
                duration: const Duration(milliseconds: 300),
                switchInCurve: Curves.easeOutCubic,
                switchOutCurve: Curves.easeInCubic,
                layoutBuilder: (now, old) => Stack(alignment: Alignment.topCenter, children: [...old, ?now]),
                transitionBuilder: (child, a) => FadeTransition(opacity: a, child: child),
                child: _page == 0 || !here
                    ? _Capsule(
                        key: const ValueKey('capsule'),
                        name: r.name,
                        state: state,
                        status: status,
                        accent: accent,
                        out: out.isNotEmpty,
                        working: ready && (r.state == 'working' || out.isNotEmpty),
                        onBack: () => Navigator.of(context).maybePop(),
                        onCards: here ? () => _go(9) : null,
                        onOffice: here ? () => _go(8) : null,
                        onCall: ready
                            ? (from) {
                                _focus.unfocus();
                                callRafiq(context, from: from);
                              }
                            : null,
                      )
                    : _Head(
                        key: ValueKey('head$_page'),
                        title: titles[_page],
                        toChat: _page == 9 || _back == 0,
                        waiting: r.waiting.length,
                        onBack: _up,
                        onChat: _page != 9 && _back != 0 ? () => _go(0) : null,
                      ),
              ),
              if (ready && (r.check != null || r.working)) _NowBar(accent: accent, onScreen: () => _go(1)),
              if (ready) const WorkStrip(),
              Expanded(
                child: !here
                    ? _Away(accent: accent)
                    : Stack(
                        children: [
                          Positioned.fill(
                            child: AnimatedSwitcher(
                              duration: const Duration(milliseconds: 460),
                              reverseDuration: const Duration(milliseconds: 240),
                              switchInCurve: const Cubic(.16, 1, .3, 1),
                              switchOutCurve: Curves.easeInCubic,
                              transitionBuilder: (child, a) => calm
                                  ? FadeTransition(opacity: a, child: child)
                                  : AnimatedBuilder(
                                      animation: a,
                                      child: child,
                                      // a page grows out of the card you touched, its corners rounding off as it fills the screen
                                      builder: (context, child) => Opacity(
                                        opacity: a.value.clamp(0.0, 1.0),
                                        child: Transform.scale(
                                          scale: .92 + .08 * a.value,
                                          alignment: _from,
                                          child: ClipRRect(borderRadius: BorderRadius.circular(30 * (1 - a.value)), child: child),
                                        ),
                                      ),
                                    ),
                              child: KeyedSubtree(
                                key: ValueKey(_page),
                                // on his pages he waits in the corner: their ends scroll clear of him
                                child: onPage && _page != 1
                                    ? MediaQuery(
                                        data: MediaQuery.of(context).copyWith(padding: mq.copyWith(bottom: mq.bottom + 70)),
                                        child: body,
                                      )
                                    : body,
                              ),
                            ),
                          ),
                          if (onPage && _page != 1)
                            PositionedDirectional(
                              end: 12,
                              bottom: 10 + mq.bottom,
                              child: _Corner(
                                key: ValueKey('corner$_page'),
                                look: look,
                                state: state,
                                joy: r.joy,
                                waiting: r.waiting.length,
                                name: r.name,
                                onTap: () => _go(0),
                              ),
                            ),
                        ],
                      ),
              ),
              if (_page == 0 && here)
                Stack(
                  clipBehavior: Clip.none,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(top: _Perch.room),
                      child: _Island(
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
                      ),
                    ),
                    // he sits on the box you write in, beside your words: leans in while you write, tilts back to read,
                    // and his dots come out beside him while he answers
                    PositionedDirectional(
                      start: _Perch.start,
                      end: 14,
                      top: _Perch.room - _Perch.size + _Perch.sink,
                      child: _Perch(
                        look: look,
                        accent: accent,
                        state: state,
                        joy: r.joy,
                        feel: _feel,
                        gaze: _gazeAt ?? (out.isNotEmpty ? Offset(rtl ? .85 : -.85, .55) : (reading ? const Offset(0, -.9) : null)),
                        lean: _lean,
                        writing: _text.text.trim().isNotEmpty || _files.isNotEmpty,
                        reading: reading,
                        typing: typing,
                        doing: r.doing,
                        busy: ready && (r.state == 'working' || out.isNotEmpty) && !typing && !reading,
                        onTap: _poke,
                        onHold: () => _go(9),
                      ),
                    ),
                  ],
                ),
            ],
          ),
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

// ---- "beside you": a small capsule up top and the whole screen for the conversation; he sits on the box you write in.
// One key opens his cards, live and large; a card grows into its page, and he waits in that page's corner ----

/// Up top in the chat: back, and a capsule with his cards, his name and how he is (a touch opens his office), his call.
class _Capsule extends StatelessWidget {
  const _Capsule({
    super.key,
    required this.name,
    required this.state,
    required this.status,
    required this.accent,
    required this.onBack,
    this.out = false,
    this.working = false,
    this.onCards,
    this.onOffice,
    this.onCall,
  });
  final String name, state, status;
  final Color accent;
  final bool out, working;
  final VoidCallback onBack;
  final VoidCallback? onCards, onOffice;

  /// Rings him; gets where the button is, so the call opens out of it.
  final void Function(Offset from)? onCall;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final amber = p.dark ? officeAmber : const Color(0xFFB4650F);
    final light = out
        ? amber
        : switch (state) {
            'working' => strand1,
            'waiting' => amber,
            'asleep' || 'lost' => p.text3,
            _ => const Color(0xFF3FCF8E),
          };
    final pill = Container(
      padding: const EdgeInsets.all(4),
      decoration: GlassBox(p, r: 24),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _Mini('cards', tip: t('Everything of {}', name), onTap: onCards),
          Flexible(
            child: Press(
              onTap: onOffice,
              scale: .97,
              dim: false,
              label: t("{}'s office", name),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 10),
                child: SizedBox(
                  height: 36,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      working && !calmOf(context) ? _LiveDot(color: light) : Dot(light, size: 7),
                      const SizedBox(width: 7),
                      Text(name, maxLines: 1, style: T.h3.copyWith(fontSize: 14.5, fontWeight: FontWeight.w700, color: p.text)),
                      const SizedBox(width: 5),
                      Flexible(
                        child: ClipRect(
                          child: AnimatedSwitcher(
                            duration: const Duration(milliseconds: 280),
                            switchInCurve: Curves.easeOutCubic,
                            switchOutCurve: Curves.easeInCubic,
                            layoutBuilder: (now, old) => Stack(alignment: AlignmentDirectional.centerStart, children: [...old, ?now]),
                            transitionBuilder: (child, a) => FadeTransition(
                              opacity: a,
                              child: SlideTransition(position: Tween(begin: const Offset(0, .7), end: Offset.zero).animate(a), child: child),
                            ),
                            child: Text('· $status', key: ValueKey(status), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(fontSize: 12.5, color: p.text2)),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
          if (onCall != null)
            Builder(
              builder: (here) => _Mini(
                'call',
                tip: t('Call {}', name),
                onTap: () {
                  final box = here.findRenderObject() as RenderBox?;
                  onCall!(box == null ? Offset.zero : box.localToGlobal(box.size.center(Offset.zero)));
                },
              ),
            ),
        ],
      ),
    );
    return Padding(
      padding: const EdgeInsets.fromLTRB(14, 8, 14, 6),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              _Key('back', tip: t('Back'), onTap: onBack),
              const SizedBox(width: 8),
              Expanded(child: Center(child: calmOf(context) ? pill : pill.animate().fadeIn(duration: 260.ms).scaleXY(begin: .82, end: 1, duration: 600.ms, curve: Curves.easeOutBack))),
              const SizedBox(width: 50),
            ],
          ),
          // the strand runs under him while he works
          if (working && !calmOf(context)) const Padding(padding: EdgeInsets.fromLTRB(40, 8, 40, 0), child: StrandLine(height: 2)),
        ],
      ),
    );
  }
}

/// A small round key inside the capsule.
class _Mini extends StatelessWidget {
  const _Mini(this.icon, {required this.tip, this.onTap});
  final String icon, tip;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      scale: .86,
      label: tip,
      child: Container(
        width: 36,
        height: 36,
        decoration: BoxDecoration(color: p.fill, shape: BoxShape.circle),
        child: Center(child: Duo(icon, size: 18, color: onTap == null ? p.text3 : null)),
      ),
    );
  }
}

/// Over his cards and his pages: back (to his cards, or to the chat), the page's name, and the chat when it is a step away.
class _Head extends StatelessWidget {
  const _Head({super.key, required this.title, required this.onBack, required this.toChat, this.onChat, this.waiting = 0});
  final String title;
  final VoidCallback onBack;
  final VoidCallback? onChat;

  /// Back goes straight to the conversation.
  final bool toChat;

  /// Questions waiting in the conversation: counted on the way back to it.
  final int waiting;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: const EdgeInsets.fromLTRB(14, 8, 14, 8),
      child: Row(
        children: [
          _Key('back', tip: toChat ? t('Back to the chat') : t('Back'), n: toChat ? waiting : 0, onTap: onBack),
          const SizedBox(width: 8),
          Expanded(
            child: Text(title, textAlign: TextAlign.center, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.h2.copyWith(fontSize: 17, fontWeight: FontWeight.w700, color: p.text)),
          ),
          const SizedBox(width: 8),
          onChat == null ? const SizedBox(width: 42) : _Key('chat', tip: t('Back to the chat'), n: waiting, onTap: onChat!),
        ],
      ),
    );
  }
}

/// Him, sitting on the box you write in.
class _Perch extends StatelessWidget {
  const _Perch({
    required this.look,
    required this.accent,
    required this.state,
    required this.joy,
    required this.onTap,
    required this.onHold,
    this.feel,
    this.gaze,
    this.lean = 0,
    this.writing = false,
    this.reading = false,
    this.typing = false,
    this.busy = false,
    this.doing = '',
  });

  /// How tall he is, how far in from the start he sits, the room over the box he needs, and how far he sinks onto it.
  static const size = 84.0, start = 66.0, room = 54.0, sink = 16.0;
  final RafiqLook look;
  final Color accent;
  final String state, doing;
  final ValueListenable<int> joy;
  final Feel? feel;
  final Offset? gaze;
  final double lean;
  final bool writing, reading, typing, busy;
  final VoidCallback onTap, onHold;

  @override
  Widget build(BuildContext context) {
    final rtl = Directionality.of(context) == TextDirection.rtl;
    final asleep = state == 'asleep' || state == 'lost';
    // how he sits: leaning over your words, tilted back to read, up a little while he answers, low while he is busy, slumped asleep
    final (double dy, double deg, double s, double o) = asleep
        ? (8, 8, 1, .85)
        : reading
        ? (-10, 5, 1, 1)
        : writing
        ? (-8, -6, 1, 1)
        : typing
        ? (-4, 0, 1, 1)
        : busy
        ? (5, 0, .93, 1)
        : (0, 0, 1, 1);
    final turn = (rtl ? deg : -deg) * math.pi / 180;
    final calm = calmOf(context);
    Widget him = ValueListenableBuilder<int>(
      valueListenable: joy,
      builder: (_, j, _) => RafiqFace(look, size: size, state: state, joy: j, floor: false, feel: feel, gaze: gaze, lean: lean, idle: true),
    );
    him = Press(
      onTap: onTap,
      onLong: onHold,
      scale: .92,
      dim: false,
      label: t('Everything of {}', Rafiq.i.name),
      child: AnimatedOpacity(
        opacity: o,
        duration: const Duration(milliseconds: 400),
        child: AnimatedContainer(
          duration: calm ? Duration.zero : const Duration(milliseconds: 560),
          curve: Curves.easeOutBack,
          transformAlignment: Alignment.bottomCenter,
          transform: Matrix4.translationValues(0, dy, 0)
            ..rotateZ(turn)
            ..scaleByDouble(s, s, 1, 1),
          child: SizedBox(width: size, height: size, child: him),
        ),
      ),
    );
    if (!calm) him = him.animate().slideY(begin: .75, end: 0, delay: 200.ms, duration: 800.ms, curve: Curves.easeOutBack).fadeIn(delay: 200.ms, duration: 300.ms);
    return Row(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        him,
        Flexible(
          child: Padding(
            padding: const EdgeInsetsDirectional.only(start: 2, top: 10),
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 380),
              reverseDuration: const Duration(milliseconds: 200),
              switchInCurve: Curves.easeOutBack,
              switchOutCurve: Curves.easeInCubic,
              layoutBuilder: (now, old) => Stack(alignment: AlignmentDirectional.topStart, children: [...old, ?now]),
              transitionBuilder: (child, a) => FadeTransition(
                opacity: a,
                child: ScaleTransition(scale: Tween(begin: .6, end: 1.0).animate(a), alignment: AlignmentDirectional.bottomStart.resolve(Directionality.of(context)), child: child),
              ),
              child: typing ? _Say(accent: accent, doing: doing, key: const ValueKey('say')) : const SizedBox.shrink(key: ValueKey('quiet')),
            ),
          ),
        ),
      ],
    );
  }
}

/// On his pages he waits in the corner, peeking: a touch takes you back to the conversation.
class _Corner extends StatelessWidget {
  const _Corner({super.key, required this.look, required this.state, required this.joy, required this.name, required this.onTap, this.waiting = 0});
  final RafiqLook look;
  final String state, name;
  final ValueListenable<int> joy;
  final int waiting;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final him = Press(
      onTap: onTap,
      scale: .9,
      dim: false,
      label: t('Back to the chat'),
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          ValueListenableBuilder<int>(
            valueListenable: joy,
            builder: (_, j, _) => RafiqFace(look, size: 64, state: state, joy: j, floor: false, idle: true),
          ),
          if (waiting > 0) PositionedDirectional(top: 2, end: 0, child: Count(waiting, ring: p.bg)),
        ],
      ),
    );
    return calmOf(context) ? him : him.animate().slideY(begin: .9, end: 0, delay: 260.ms, duration: 800.ms, curve: Curves.easeOutBack).fadeIn(delay: 260.ms, duration: 260.ms);
  }
}

/// His office as a page: where he sits and what he sees, the model he thinks with, and what is left on its plans.
class _OfficePage extends StatelessWidget {
  const _OfficePage({required this.accent});
  final Color accent;
  @override
  Widget build(BuildContext context) => ListView(
    padding: EdgeInsets.fromLTRB(gutter, 6, gutter, 30 + MediaQuery.paddingOf(context).bottom),
    children: [OfficeBody(accent: accent, onModel: () => pickRafiqModel(context, accent))],
  );
}

/// His cards: everything of his, each one live, large enough to read from here. A touch grows a card into its page.
class _Cards extends StatelessWidget {
  const _Cards({required this.accent, required this.onOpen});
  final Color accent;

  /// Opens a page (10 = the model picker), from where the card is on the screen.
  final void Function(int page, Alignment from) onOpen;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final ink = rafiqInk(accent, p);
    const green = Color(0xFF3FCF8E);
    // his office: the computer he lives on, the others he sees, this phone; what is on his desk and what waits for you
    final host = r.host;
    final others = [for (final c in Account.i.computers) if (c.id != host?.id) c];
    final out = r.outJobs;
    final waits = r.waiting.length;
    final devices = <(IconData, bool)>[
      (host == null ? LucideIcons.serverOff : (r.onLine ? LucideIcons.server : LucideIcons.monitor), r.online),
      for (final c in others.take(3)) (LucideIcons.monitor, c.online),
      (LucideIcons.smartphone, true),
    ];
    final desk = [if (out.isNotEmpty) t('{} at work', out.length), if (waits > 0) t('{} waiting for you', waits)];
    // his routines: the next one that runs, and when
    final on = [for (final x in r.routines) if (x['enabled'] != false) x];
    J? next;
    for (final x in on) {
      if (x['next'] is! num) continue;
      if (next == null || (x['next'] as num) < (next['next'] as num)) next = x;
    }
    final apps = r.apps;
    final people = [for (final c in r.peopleNow?['contacts'] is List ? r.peopleNow!['contacts'] as List : const []) if (c is Map) asMap(c)];
    final vault = r.vaultNow;
    final m = r.model;
    final model = '${m['name'] ?? ''}', effort = '${m['variant'] ?? ''}';
    var n = 0;
    Widget card(int page, String icon, String title, List<Widget> body, {String sub = '', bool live = false}) => _Card(
      at: n++,
      icon: icon,
      title: title,
      accent: ink,
      live: live,
      onTap: (from) => onOpen(page, from),
      children: [
        ...body,
        if (sub.isNotEmpty) Text(sub, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(fontSize: 12, height: 1.45, color: p.text2)),
      ],
    );
    Widget pair(Widget a, Widget b) => IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [Expanded(child: a), const SizedBox(width: 10), Expanded(child: b)],
      ),
    );
    // a count or a time, large: what the card is about at a glance
    final mark = TextStyle(fontFamily: mono, fontFamilyFallback: T.code.fontFamilyFallback, fontSize: 34, height: 1, fontWeight: FontWeight.w600, letterSpacing: -1, color: p.text);
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 4, gutter, 30 + MediaQuery.paddingOf(context).bottom),
      children: [
        card(8, 'server', t("{}'s office", r.name), [
          Row(
            children: [
              for (final (i, (icon, lit)) in devices.indexed) ...[
                if (i > 0) const SizedBox(width: 6),
                Container(
                  width: 40,
                  height: 40,
                  decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(13)),
                  child: Icon(icon, size: 19, color: lit ? ink : p.text3),
                ),
              ],
            ],
          ),
        ], sub: desk.isEmpty ? t('Nothing on his desk') : desk.join(' · '), live: out.isNotEmpty),
        const SizedBox(height: 10),
        pair(
          card(1, 'web', t('Browser'), [
            AspectRatio(
              aspectRatio: 16 / 10,
              child: Container(
                padding: const EdgeInsets.fromLTRB(10, 18, 10, 8),
                decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(13)),
                child: Stack(
                  clipBehavior: Clip.none,
                  children: [
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        for (final w in const [.9, .6, .75, .45]) ...[
                          FractionallySizedBox(
                            widthFactor: w,
                            child: Container(height: 5, decoration: BoxDecoration(color: p.fill2, borderRadius: BorderRadius.circular(3))),
                          ),
                          const SizedBox(height: 6),
                        ],
                      ],
                    ),
                    if (r.browser)
                      PositionedDirectional(
                        top: -12,
                        start: -4,
                        child: Container(
                          padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                          decoration: BoxDecoration(color: p.bad, borderRadius: BorderRadius.circular(6)),
                          child: Text('LIVE', style: T.tiny.copyWith(fontSize: 9, fontWeight: FontWeight.w700, color: Colors.white, letterSpacing: .6)),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ], sub: r.browser ? t('Open now') : t('Closed'), live: r.browser),
          card(3, 'clock', t('Routines'), [
            _Time(next != null ? clockOf(context, (next['next'] as num).toInt()) : (r.checkin.isNotEmpty ? r.checkin : '—'), style: mark),
          ], sub: next != null ? '${next['title'] ?? ''}' : (r.checkin.isNotEmpty ? t('Daily check-in') : t('None yet'))),
        ),
        const SizedBox(height: 10),
        pair(
          card(2, 'apps', t('Apps'), [
            SizedBox(
              height: 36,
              child: apps.isEmpty
                  ? Align(alignment: AlignmentDirectional.centerStart, child: Duo('plus', size: 22, color: p.text3))
                  : Stack(
                      children: [
                        for (final (i, a) in apps.take(4).indexed)
                          PositionedDirectional(
                            start: i * 26.0,
                            child: Container(
                              decoration: BoxDecoration(borderRadius: BorderRadius.circular(12), border: Border.all(color: p.surface, width: 2.5)),
                              child: AppMark(a, size: 32),
                            ),
                          ),
                      ],
                    ),
            ),
          ], sub: apps.isEmpty ? t('Connect your apps') : t('{} connected', apps.length)),
          card(4, 'mem', t('Memory'), [
            Text('${r.memory.length}', style: mark),
          ], sub: t('things it knows about you')),
        ),
        const SizedBox(height: 10),
        pair(
          card(6, 'vault', t('Vault'), [
            vault == null ? SizedBox(height: 34, child: Align(alignment: AlignmentDirectional.centerStart, child: Duo('vault', size: 26, color: p.text3))) : Text('${vault.length}', style: mark),
          ], sub: t('accounts locked away')),
          card(7, 'people', t('People'), [
            SizedBox(
              height: 36,
              child: people.isEmpty
                  ? Align(alignment: AlignmentDirectional.centerStart, child: Duo('people', size: 26, color: p.text3))
                  : Stack(
                      children: [
                        for (final (i, c) in people.take(4).indexed)
                          PositionedDirectional(
                            start: i * 24.0,
                            child: Container(
                              width: 34,
                              height: 34,
                              alignment: Alignment.center,
                              decoration: BoxDecoration(
                                shape: BoxShape.circle,
                                border: Border.all(color: p.surface, width: 2.5),
                                gradient: LinearGradient(colors: const [[Color(0xFFFFB11F), Color(0xFFFF5F5A)], [Color(0xFF7C8CFF), Color(0xFFFF3D8A)], [Color(0xFF3FCF8E), Color(0xFF1FA0FF)]][i % 3]),
                              ),
                              child: Text('${c['owner'] ?? '?'}'.characters.firstOrNull ?? '?', style: T.label.copyWith(color: Colors.white, fontWeight: FontWeight.w700)),
                            ),
                          ),
                      ],
                    ),
            ),
          ], sub: people.isEmpty ? t('Other people\'s agents') : people.map((c) => '${c['owner'] ?? ''}').take(3).join('، ')),
        ),
        const SizedBox(height: 10),
        pair(
          card(5, 'person', t('His look'), [
            Center(child: RafiqFace(r.look, size: 62, state: 'awake', alive: false, floor: false)),
          ]),
          card(10, 'spark', t('Thinks with'), [
            Text(model.isEmpty ? t('Pick a model') : model, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.code.copyWith(fontSize: 15, fontWeight: FontWeight.w600, height: 1.3, color: p.text)),
          ], sub: effort.isEmpty ? '' : effortName(effort)),
        ),
        const SizedBox(height: 10),
        pair(
          card(5, 'set', t('Settings'), const [], sub: t('Who he is and how he works')),
          card(8, 'gauge', t('Lives on'), [
            Row(
              children: [
                Dot(r.online ? green : p.text3, size: 8),
                const SizedBox(width: 7),
                Expanded(child: Text(host?.name ?? t('Nowhere yet'), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(fontSize: 14.5, fontWeight: FontWeight.w600, color: p.text))),
              ],
            ),
          ], sub: r.online ? t('Online') : t('Asleep')),
        ),
      ],
    );
  }
}

/// A time, large: the hours and minutes big, the AM / PM (ص / م) small beside them.
class _Time extends StatelessWidget {
  const _Time(this.text, {required this.style});
  final String text;
  final TextStyle style;
  @override
  Widget build(BuildContext context) {
    final at = text.indexOf(' ');
    final digits = at < 0 ? text : text.substring(0, at), half = at < 0 ? '' : text.substring(at + 1);
    final p = context.p;
    return FittedBox(
      fit: BoxFit.scaleDown,
      alignment: AlignmentDirectional.centerStart,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.baseline,
        textBaseline: TextBaseline.alphabetic,
        children: [
          Text(digits, maxLines: 1, textDirection: TextDirection.ltr, style: style),
          if (half.isNotEmpty) ...[const SizedBox(width: 5), Text(half, maxLines: 1, style: T.label.copyWith(color: p.text2, fontWeight: FontWeight.w600))],
        ],
      ),
    );
  }
}

/// One of his cards: a glass tile with its sign, its name and what is in it now. They come in one after the other.
class _Card extends StatelessWidget {
  const _Card({required this.at, required this.icon, required this.title, required this.accent, required this.children, required this.onTap, this.live = false});
  final int at;
  final String icon, title;
  final Color accent;
  final bool live;
  final List<Widget> children;
  final void Function(Alignment from) onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final card = Builder(
      builder: (here) => Press(
        onTap: () {
          // where the card is, as a place on the screen: its page grows out of there
          final box = here.findRenderObject() as RenderBox?;
          final size = MediaQuery.sizeOf(here);
          var from = Alignment.center;
          if (box != null && size.width > 0) {
            final c = box.localToGlobal(box.size.center(Offset.zero));
            from = Alignment((c.dx / size.width * 2 - 1).clamp(-1, 1), (c.dy / size.height * 2 - 1).clamp(-1, 1));
          }
          onTap(from);
        },
        scale: .96,
        label: title,
        child: Container(
          constraints: const BoxConstraints(minHeight: 128),
          padding: const EdgeInsets.all(14),
          decoration: GlassBox(p, r: 24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Duo(icon, size: 20, color: accent),
                  const SizedBox(width: 8),
                  Expanded(child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.h3.copyWith(fontSize: 14.5, fontWeight: FontWeight.w700, color: p.text))),
                  if (live) _LiveDot(color: accent),
                ],
              ),
              for (final c in children) ...[const SizedBox(height: 9), c],
            ],
          ),
        ),
      ),
    );
    return calmOf(context)
        ? card
        : card
              .animate()
              .fadeIn(delay: (40 * at).ms, duration: 300.ms)
              .scaleXY(begin: .9, end: 1, delay: (40 * at).ms, duration: 600.ms, curve: Curves.easeOutBack)
              .slideY(begin: .12, end: 0, delay: (40 * at).ms, duration: 600.ms, curve: const Cubic(.16, 1, .3, 1));
  }
}

/// A round glass key on the stage.
class _Key extends StatelessWidget {
  const _Key(this.icon, {required this.tip, required this.onTap, this.n = 0});
  final String icon, tip;
  final int n;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      scale: .88,
      label: tip,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Container(width: 42, height: 42, decoration: GlassBox(p, r: 21), child: Center(child: Duo(icon, size: 20))),
          if (n > 0) PositionedDirectional(top: -3, end: -4, child: Count(n, ring: p.bg)),
        ],
      ),
    );
  }
}

/// His office: where he sits and what he sees, the model he thinks with, and what is left on its plans.
void rafiqOffice(BuildContext outer, Color accent) {
  final r = Rafiq.i;
  sheet<void>(
    outer,
    title: t("{}'s office", r.name),
    (context) => SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 18 + MediaQuery.paddingOf(context).bottom),
      child: OfficeBody(
        accent: accent,
        onModel: () {
          Navigator.of(context).pop();
          pickRafiqModel(outer, accent);
        },
      ),
    ),
  );
}

/// What is in his office: his desk, the model he thinks with (a touch changes it), and what is left on his plans.
class OfficeBody extends StatelessWidget {
  const OfficeBody({super.key, required this.accent, required this.onModel});
  final Color accent;
  final VoidCallback onModel;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final m = r.model;
    final name = '${m['name'] ?? ''}', effort = '${m['variant'] ?? ''}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        OfficeBoard(accent: accent, bare: true),
        const SizedBox(height: 10),
        Press(
          onTap: onModel,
          scale: .98,
          child: Container(
            padding: const EdgeInsets.all(14),
            decoration: GlassBox(p, r: 20),
            child: Row(
              children: [
                Container(
                  width: 36,
                  height: 36,
                  decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(12)),
                  child: Center(child: Duo('spark', size: 20, color: rafiqInk(accent, p))),
                ),
                const SizedBox(width: 11),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(t('Thinks with'), style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                      Text(name.isEmpty ? t('Pick a model') : name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600, fontSize: 15)),
                    ],
                  ),
                ),
                if (effort.isNotEmpty) ...[
                  const SizedBox(width: 8),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
                    decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(10)),
                    child: Text(effortName(effort), style: T.tiny.copyWith(color: p.text2, fontSize: 11)),
                  ),
                ],
                const SizedBox(width: 6),
                Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 17, color: p.text3),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        const RafiqUsage(),
      ],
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
                    color: p.fill2,
                    borderRadius: const BorderRadiusDirectional.only(topStart: Radius.circular(22), topEnd: Radius.circular(22), bottomStart: Radius.circular(22), bottomEnd: Radius.circular(7)),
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
                  'lesson' => LucideIcons.bookOpen,
                  'memory' => LucideIcons.pin,
                  'people' => LucideIcons.users,
                  _ => LucideIcons.info,
                },
                size: 13,
                color: kind == 'health' ? const Color(0xFFF2B33D) : kind == 'lesson' ? const Color(0xFFFF5F5A) : p.text3,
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
      padding: const EdgeInsetsDirectional.fromSTEB(gutter - 4, 5, 30, 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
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
                      constraints: BoxConstraints(maxWidth: w * .84),
                      padding: const EdgeInsets.fromLTRB(15, 9, 15, 10),
                      decoration: BoxDecoration(
                        gradient: LinearGradient(
                          begin: Alignment.topCenter,
                          end: Alignment.bottomCenter,
                          colors: [
                            Color.alphaBlend(widget.accent.withValues(alpha: p.dark ? .24 : .2), p.surface),
                            Color.alphaBlend(widget.accent.withValues(alpha: p.dark ? .15 : .13), p.surface),
                          ],
                        ),
                        borderRadius: const BorderRadiusDirectional.only(topStart: Radius.circular(7), topEnd: Radius.circular(22), bottomEnd: Radius.circular(22), bottomStart: Radius.circular(22)),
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
                      decoration: BoxDecoration(color: p.fill2, borderRadius: BorderRadius.circular(12), border: Border.all(color: p.bg, width: 2)),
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
                              padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 9),
                              decoration: i == 0 ? BoxDecoration(color: p.inv, borderRadius: BorderRadius.circular(18)) : GlassBox(p, r: 18),
                              child: Text(c, style: T.label.copyWith(color: i == 0 ? p.onInv : p.text, fontWeight: FontWeight.w600)),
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
/// What a step is, as a small sign.
IconData stepIcon(String tool) => switch (tool.toLowerCase()) {
  'browser' => LucideIcons.globe,
  'bash' || 'shell' => LucideIcons.squareTerminal,
  'websearch' || 'web_search' => LucideIcons.search,
  'webfetch' || 'web_fetch' => LucideIcons.bookOpen,
  'memory' => LucideIcons.bookmark,
  'read' => LucideIcons.fileText,
  'write' => LucideIcons.filePen,
  'edit' => LucideIcons.pencilLine,
  'routine' => LucideIcons.alarmClock,
  'trigger' => LucideIcons.zap,
  'identity' => LucideIcons.smile,
  'vault' => LucideIcons.keyRound,
  'people' => LucideIcons.users,
  'agent' => LucideIcons.send,
  'computer' => LucideIcons.mousePointerClick,
  'todo' || 'todowrite' => LucideIcons.listChecks,
  'question' => LucideIcons.messageCircleQuestionMark,
  _ => LucideIcons.sparkle,
};

/// What it did before it answered, as a trail: a small sign for each step, strung together on a soft pill. A touch
/// unrolls the trail into the steps themselves, one under the other on their thread.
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
    final ink = rafiqInk(accent, p);
    final tint = Color.alphaBlend(accent.withValues(alpha: p.dark ? .1 : .09), p.surface);
    final head = live ? stepWords(steps.last) : (n == 1 ? stepWords(steps.first) : t('{} steps', n));
    final calm = calmOf(context);
    // on the pill: the first signs, and a count of the rest
    final shown = n > 4 ? 3 : n;
    Widget bead(String s, double size, {bool now = false, String? more}) => Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: Color.alphaBlend(accent.withValues(alpha: p.dark ? .26 : .2), p.surface),
        shape: BoxShape.circle,
        border: Border.all(color: tint, width: 2),
      ),
      child: Center(
        child: more != null
            ? Text(more, style: T.tiny.copyWith(fontSize: size * .36, fontWeight: FontWeight.w700, color: ink, height: 1))
            : now
            ? Pulse(size: size * .44)
            : Icon(stepIcon(s), size: size * .46, color: ink),
      ),
    );
    return Padding(
      padding: const EdgeInsetsDirectional.only(bottom: 6, top: 2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Press(
            onTap: onTap,
            scale: .96,
            dim: false,
            child: Container(
              height: 36,
              padding: const EdgeInsetsDirectional.fromSTEB(4, 0, 11, 0),
              decoration: BoxDecoration(color: tint, borderRadius: BorderRadius.circular(18)),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SizedBox(
                    width: 28 + (shown + (n > shown ? 1 : 0) - 1) * 19.0,
                    height: 28,
                    child: Stack(
                      children: [
                        for (var i = 0; i < shown; i++) PositionedDirectional(start: i * 19.0, child: bead(steps[i], 28, now: live && i == n - 1)),
                        if (n > shown) PositionedDirectional(start: shown * 19.0, child: bead('', 28, more: '+${n - shown}')),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Flexible(
                    child: live
                        ? Shine(head, style: T.label.copyWith(color: p.text2, fontSize: 12.5))
                        : Text(head, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text2, fontSize: 12.5, fontWeight: FontWeight.w600)),
                  ),
                  const SizedBox(width: 5),
                  AnimatedRotation(
                    turns: open ? .5 : 0,
                    duration: med,
                    curve: Curves.easeOutBack,
                    child: Duo('down', size: 12, color: p.text3),
                  ),
                ],
              ),
            ),
          ),
          Fold(
            open: open,
            child: Padding(
              padding: const EdgeInsets.only(top: 7),
              child: Container(
                padding: const EdgeInsetsDirectional.fromSTEB(10, 10, 16, 0),
                decoration: BoxDecoration(color: tint, borderRadius: BorderRadius.circular(20)),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    for (final (i, s) in steps.indexed)
                      () {
                        final row = IntrinsicHeight(
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              SizedBox(
                                width: 30,
                                child: Column(
                                  children: [
                                    bead(s, 30, now: live && i == n - 1),
                                    // the thread the signs hang on
                                    if (i < n - 1)
                                      Expanded(
                                        child: Container(
                                          width: 2,
                                          margin: const EdgeInsets.symmetric(vertical: 1),
                                          decoration: BoxDecoration(color: accent.withValues(alpha: p.dark ? .34 : .4), borderRadius: BorderRadius.circular(1)),
                                        ),
                                      ),
                                  ],
                                ),
                              ),
                              const SizedBox(width: 10),
                              Flexible(
                                child: Padding(
                                  padding: const EdgeInsets.only(top: 5, bottom: 12),
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(stepWords(s), style: T.small.copyWith(color: p.text, fontWeight: FontWeight.w600, height: 1.3)),
                                      if (i < did.length && did[i].isNotEmpty)
                                        Padding(
                                          padding: const EdgeInsets.only(top: 2),
                                          child: Text(did[i], maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, style: T.code.copyWith(fontSize: 11, height: 1.3, color: p.text3)),
                                        ),
                                    ],
                                  ),
                                ),
                              ),
                            ],
                          ),
                        );
                        // they drop in one after the other as the trail unrolls
                        return calm
                            ? row
                            : row.animate(target: open ? 1 : 0).fadeIn(delay: (55 * i).ms, duration: 220.ms).slideY(begin: -.25, end: 0, delay: (55 * i).ms, duration: 420.ms, curve: Curves.easeOutBack);
                      }(),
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

/// His dots while he writes to you, in a small bubble beside him where he sits; what he is doing comes after them.
class _Say extends StatefulWidget {
  const _Say({super.key, required this.accent, required this.doing});
  final Color accent;
  final String doing;
  @override
  State<_Say> createState() => _SayState();
}

class _SayState extends State<_Say> with SingleTickerProviderStateMixin {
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
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Flexible(
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            decoration: BoxDecoration(
              color: Color.alphaBlend(widget.accent.withValues(alpha: p.dark ? .24 : .2), p.surface),
              borderRadius: const BorderRadiusDirectional.only(topStart: Radius.circular(16), topEnd: Radius.circular(16), bottomEnd: Radius.circular(16), bottomStart: Radius.circular(4)),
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
                  Flexible(child: Shine(stepWords(widget.doing), style: T.small.copyWith(color: p.text2))),
                ],
              ],
            ),
          ),
        ),
      ],
    );
  }
}

/// Where you write to it: an island with its colour around the edge.
class _Island extends StatefulWidget {
  const _Island({required this.controller, required this.focus, required this.accent, required this.hint, required this.working, required this.enabled, required this.files, required this.onAdd, required this.onRemove, required this.onSend, required this.onStop});
  final TextEditingController controller;
  final FocusNode focus;
  final Color accent;
  final String hint;
  final bool working, enabled;
  final List<Att> files;
  final void Function(Att) onRemove;
  final VoidCallback onAdd, onSend, onStop;
  @override
  State<_Island> createState() => _IslandState();
}

class _IslandState extends State<_Island> {
  // speaking instead of typing: your words are written down in the box (ChatGPT's dictation when you are signed in to
  // it, else the phone's own), to read and correct before they go
  bool _dictating = false;
  String _before = '';

  @override
  void initState() {
    super.initState();
    widget.controller.addListener(_changed);
    Voice.i.addListener(_voice);
  }

  @override
  void dispose() {
    widget.controller.removeListener(_changed);
    if (_dictating) Voice.i.stopListening(cancel: true);
    Voice.i.removeListener(_voice);
    super.dispose();
  }

  void _changed() => setState(() {});

  void _voice() {
    if (!mounted) return;
    if (_dictating && !Voice.i.busy) {
      _dictating = false;
      if (Voice.i.error != null) toast(context, Voice.i.error!, bad: true);
    }
    setState(() {});
  }

  Future<void> _mic() async {
    if (_dictating) {
      await Voice.i.stopListening();
      return;
    }
    final c = widget.controller;
    _before = c.text.trim();
    _dictating = true;
    Tap.mid();
    setState(() {});
    final ok = await Voice.i.listen(
      onText: (said) {
        if (!_dictating || !mounted) return;
        final text = [_before, said].where((x) => x.isNotEmpty).join(' ');
        c.value = TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length));
      },
    );
    if (!ok) {
      _dictating = false;
      if (mounted && Voice.i.error != null) toast(context, Voice.i.error!, bad: true);
    }
    if (mounted) setState(() {});
  }

  Future<void> _go() async {
    if (_dictating) await Voice.i.stopListening();
    widget.onSend();
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final a = widget.accent;
    final has = widget.controller.text.trim().isNotEmpty || widget.files.isNotEmpty;
    final focused = widget.focus.hasFocus;
    final kb = MediaQuery.viewInsetsOf(context).bottom;
    final stop = widget.working && !has && !_dictating;
    // the one key: it listens while nothing is written, sends what is, and stops him while he works
    final what = _dictating ? 'hear' : (stop ? 'stop' : (has ? 'send' : 'mic'));
    return Padding(
      padding: EdgeInsets.fromLTRB(14, 4, 14, (kb > 0 ? 8 : MediaQuery.paddingOf(context).bottom + 10)),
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
                child: Center(child: Duo('plus', size: 22, color: widget.files.isEmpty ? p.text : rafiqInk(a, p))),
              ),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: AnimatedContainer(
              duration: med,
              curve: Curves.easeOut,
              constraints: const BoxConstraints(minHeight: 50),
              padding: EdgeInsetsDirectional.only(start: 18, end: what == 'send' || what == 'stop' ? 6 : 18),
              decoration: GlassBox(p, r: 25, edge: _dictating ? p.accent.withValues(alpha: .7) : (focused ? p.line2 : null)),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (widget.files.isNotEmpty) Padding(padding: const EdgeInsetsDirectional.fromSTEB(0, 10, 0, 0), child: AttStrip(widget.files, onRemove: widget.onRemove)),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Expanded(
                        child: TextField(
                          controller: widget.controller,
                          focusNode: widget.focus,
                          // always writable: switching it off while its computer blinks on the line would drop the keyboard mid-word;
                          // the send button is what waits for it
                          minLines: 1,
                          maxLines: 5,
                          textCapitalization: TextCapitalization.sentences,
                          keyboardAppearance: p.dark ? Brightness.dark : Brightness.light,
                          style: T.body.copyWith(color: p.text, height: 1.35),
                          cursorColor: p.text,
                          decoration: InputDecoration(
                            isCollapsed: true,
                            contentPadding: const EdgeInsets.symmetric(vertical: 14),
                            border: InputBorder.none,
                            hintText: _dictating ? (Voice.i.writing ? t('Writing it down…') : t('Listening…')) : widget.hint,
                            hintStyle: T.body.copyWith(color: p.text3, height: 1.35),
                          ),
                        ),
                      ),
                      // with words in the box (or him at work) the key is taken: the mic waits here, to add to what is written
                      if (what == 'send' || what == 'stop')
                        Padding(
                          padding: const EdgeInsets.only(bottom: 6),
                          child: Press(
                            onTap: widget.enabled ? _mic : null,
                            scale: .86,
                            label: t('Dictate'),
                            child: SizedBox(width: 38, height: 38, child: Center(child: Duo('mic', size: 20, color: p.text2))),
                          ),
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(width: 8),
          if (what == 'hear')
            MicBtn(on: true, onTap: _mic, size: 50)
          else
            Press(
              onTap: !widget.enabled ? null : (what == 'stop' ? widget.onStop : (what == 'send' ? _go : _mic)),
              scale: .88,
              label: what == 'stop' ? t('Stop') : (what == 'send' ? t('Send') : t('Dictate')),
              child: Container(
                width: 50,
                height: 50,
                decoration: BoxDecoration(
                  color: widget.enabled ? p.inv : p.fill2,
                  borderRadius: BorderRadius.circular(25),
                  boxShadow: widget.enabled ? [BoxShadow(color: Color(p.dark ? 0x52000000 : 0x1F0A0A0C), blurRadius: 8, offset: const Offset(0, 3))] : null,
                ),
                child: Swap(
                  child: Duo(
                    what,
                    key: ValueKey(what),
                    size: what == 'stop' ? 20 : 22,
                    weight: what == 'send' ? 2.6 : 2.2,
                    color: widget.enabled ? p.onInv : p.text3,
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
              child: CChip(r.paused ? t('Resume') : t('Pause after this step'), max: 260, icon: r.paused ? LucideIcons.play : LucideIcons.pause, on: r.paused, onTap: () => r.pause(!r.paused).catchError((_) {})),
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
