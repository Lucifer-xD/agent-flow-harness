// Rafiq's place on the phone: three places along the bottom in a floating pill (Chat, Tasks, Made; rafiq_day.dart),
// round glass keys up top with him in the middle, and a drawer with every page of his.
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
import '../ui/badge.dart' show Logo;
import '../ui/composer.dart';
import '../ui/convo.dart' show selectSheet;
import '../ui/duo.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/mark.dart';
import '../ui/md.dart';
import '../ui/media.dart';
import '../ui/motion.dart';
import '../ui/rafiq_cast.dart';
import '../ui/rafiq_face.dart';
import '../ui/rafiq_mark.dart';
import '../ui/sent.dart';
import 'account.dart';
import 'asks.dart';
import 'pick.dart' show effortName;
import 'rafiq_call.dart';
import 'rafiq_device.dart';
import 'rafiq_pages.dart';
import 'rafiq_day.dart';
import 'rafiq_more.dart';
import 'rafiq_office.dart';
import 'rafiq_people.dart';
import 'rafiq_vault.dart';

/// Rafiq's colour, and what reads on it.
Color rafiqAccent(RafiqLook l) => Color(l.accent);

/// He still has the name he came with (in either writing), so his drawn name can stand for it.
bool ownName(String name) => RegExp(r'^(rafiq|رفيق)$', caseSensitive: false).hasMatch(name.trim());
/// Its colour where it is drawn as words and thin lines: a pale one is deepened on a light page so it can be read.
/// The colour of his crest has its two written shades, one for each page (the Windows app's --hi).
Color rafiqInk(Color c, Pal p) => c.toARGB32() == RafiqLook.crest
    ? Color(p.dark ? 0xFFFF8A5C : 0xFFBC3B15)
    : (p.dark || c.computeLuminance() < .4 ? c : HSLColor.fromColor(c).withLightness(.36).toColor());

Color onRafiq(Color c) => c.toARGB32() == RafiqLook.crest ? const Color(0xFF19181B) : (c.computeLuminance() > .42 ? const Color(0xFF06140E) : Colors.white);

/// What you say to him, when his page takes its colour from his crest: the ground of your bubble and the words on it.
(Color, Color) crestBubble(Pal p) => p.dark ? (const Color(0xFF3A2018), const Color(0xFFFFE2D5)) : (const Color(0xFFFFE4D6), const Color(0xFF4D1B09));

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
  'working' => r.doingLine.isNotEmpty ? r.doingLine : (r.doing.isEmpty ? t('Working') : stepWords(r.doing)),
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
  /// 0 the chat · 1 browser · 2 apps · 3 routines · 4 memory · 5 settings · 6 vault · 7 people · 8 his office ·
  /// 11 tasks · 12 made. Three of them are his places along the bottom (0, 11, 12); the rest are pages of his,
  /// opened from the drawer.
  late int _page = widget.page;
  static const _places = [0, 11, 12];
  bool get _place => _places.contains(_page);

  /// Where back goes from one of his pages: to the place it was opened from.
  int _back = 0;

  /// The drawer with every page of his is open.
  bool _drawer = false;

  /// What waits for you, and the answer that can still be taken back.
  final _pile = Pile();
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
    _pile.addListener(_changed);
    _text.addListener(_typed);
    // what was added in AFH on this phone is there for Rafiq too (and the other way round)
    Timer(const Duration(seconds: 2), () => r.shareProviders());
  }

  @override
  void dispose() {
    r.removeListener(_changed);
    r.watch(false);
    Notify.rafiqOpen = false;
    _pile.removeListener(_changed);
    _pile.dispose();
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

  /// To one of his places, or to a page of his (which goes back to the place it was opened from).
  void _go(int i) {
    if (i == _page && !_drawer) return;
    Tap.tick();
    _focus.unfocus();
    setState(() {
      if (!_places.contains(i) && _place) _back = _page;
      _drawer = false;
      _page = i;
    });
  }

  /// One step back: a page of his to where it was opened from, Tasks and Made to the chat.
  void _up() => _go(_place ? 0 : _back);

  void _menu() {
    Tap.tick();
    _focus.unfocus();
    setState(() => _drawer = !_drawer);
  }

  /// To the chat with words waiting in the box, for you to finish.
  void _say([String text = '']) {
    _go(0);
    if (text.isEmpty) return;
    _text.value = TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length));
    _focus.requestFocus();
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

  /// Going back in his conversation. What you wrote returns to the box, to change and send, and for a moment it can all
  /// be put back.
  Future<void> _rewind(String op, {String id = '', bool files = false}) async {
    Tap.light();
    try {
      final back = await r.rewind(op, id: id, files: files);
      if (!mounted || op != 'back') return;
      final said = '${back['text'] ?? ''}';
      if (said.isNotEmpty && _text.text.trim().isEmpty) _say(said);
      toast(context, t(files && (back['files'] as num? ?? 0) > 0 ? 'Went back, and the files too' : 'Went back to before that message'),
          icon: LucideIcons.undo2, action: t('Put it back'), onTap: () {
        if (_text.text == said) _text.clear();
        unawaited(_rewind('undo'));
      });
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  List<Act?> _rewinds(String id) => [
    Act(t('Rewind the chat only'), LucideIcons.undo2, () => _rewind('back', id: id), sub: t('{} forgets this message and what came after', r.name)),
    Act(t('Rewind chat and files'), LucideIcons.fileX, () => _rewind('back', id: id, files: true), sub: t('And the files it changed since go back too')),
  ];

  /// Hold one of your messages.
  void _mineMenu(J m) {
    final text = '${m['text'] ?? ''}', id = '${m['id']}';
    unawaited(actions(context, [
      if (text.isNotEmpty) Act(t('Copy'), LucideIcons.copy, () => copyText(context, text)),
      if (text.isNotEmpty) Act(t('Select text'), LucideIcons.textSelect, () => selectSheet(context, text)),
      if (r.canRewind) ...[
        Act(t('Send it again'), LucideIcons.refreshCw, () => _rewind('again', id: id), sub: t('For another answer')),
        null,
        ..._rewinds(id),
      ],
    ]));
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

  /// A touch on what he says he is doing: a robot check opens his screen, a session he is out at opens as a task,
  /// and while he works here it is where he is held after this step, stopped, or watched.
  void _onPlate(String words) {
    Tap.light();
    if (r.check != null) return _go(1);
    final out = r.state == 'awake' ? r.outJobs : const <J>[];
    if (out.isNotEmpty) return rafiqTask(context, '${out.last['id']}');
    if (r.state == 'waiting') {
      if (_scroll.hasClients) unawaited(_scroll.animateTo(0, duration: med, curve: Curves.easeOutCubic));
      return;
    }
    if (r.state != 'working') return;
    actions(context, [
      Act(r.paused ? t('Let it go on') : t('Pause after this step'), r.paused ? LucideIcons.play : LucideIcons.pause, () => r.pause(!r.paused).catchError((_) {})),
      Act(t('Stop'), LucideIcons.square, () => r.stop().catchError((_) {})),
      Act(t('Open its screen'), LucideIcons.monitor, () => _go(1)),
    ], title: words);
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
    // out at work on a session: he looks away at it and says so
    final out = ready && r.state == 'awake' ? r.outJobs : const <J>[];
    final rtl = Directionality.of(context) == TextDirection.rtl;
    final reading = _reading;
    final typing = ready && _typingNow(reading);
    final state = out.isNotEmpty ? 'working' : r.state;
    // its computer went quiet (asleep, off, offline): he waits for it, he is not working (AFH 1.82.1)
    final lostAt = out.isEmpty ? null : (out.last['lost'] as num?)?.toInt();
    final lostOn = '${out.isEmpty ? '' : out.last['name'] ?? t('its computer')}';
    final status = r.line != null && Lines.i.updating[r.line!.id] != null
        ? t('Updating to AFH {}…', Lines.i.updating[r.line!.id]!)
        : out.isNotEmpty && !reading
        ? (lostAt != null && lostAt > 0 ? t('Waiting for {}', lostOn) : t('Busy · {}', '${out.last['title'] ?? ''}'))
        : reading
        ? t('Reading…')
        : typing || (r.state == 'working' && r.typing == null && r.doing.isEmpty)
        ? t('Typing…')
        : r.state == 'working' && r.doing.isNotEmpty
        ? (r.doingLine.isNotEmpty ? r.doingLine : stepWords(r.doing))
        : rafiqStatus(r);
    // what he says on the plate under himself, and what his face plays. Awake with nothing going on, he says nothing
    final updating = r.line != null && Lines.i.updating[r.line!.id] != null;
    final away = out.isNotEmpty && !reading && !updating;
    final quietJob = away && lostAt != null && lostAt > 0;
    final writing = typing || (r.state == 'working' && r.typing == null && r.doing.isEmpty);
    final check = ready && r.check != null;
    final held = ready && r.state == 'working' && r.paused;
    final still = !const {'working', 'waiting', 'asleep', 'lost'}.contains(state) && !reading && !typing && !updating;
    final plate = check ? t('A robot check') : held ? t('Paused') : quietJob ? t('Waiting for {}', lostOn) : away ? '${out.last['title'] ?? t('A session')}' : still ? '' : status;
    final plateIcon = check
        ? LucideIcons.shieldAlert
        : held
        ? LucideIcons.pause
        : updating
        ? LucideIcons.download
        : quietJob
        ? LucideIcons.moon
        : away
        ? LucideIcons.arrowUpRight
        : reading
        ? LucideIcons.eye
        : writing
        ? LucideIcons.pencilLine
        : switch (r.state) {
            'working' => stepIcon(r.doing),
            'waiting' => LucideIcons.hand,
            'asleep' => LucideIcons.moon,
            _ => null,
          };
    final plateTone = check || (r.state == 'waiting' && !away) ? 'warn' : quietJob || (held || r.state == 'asleep' || r.state == 'lost') && !away ? 'quiet' : '';
    final act = reading ? 'read' : writing ? 'write' : quietJob ? 'wait' : away ? 'run' : r.state == 'waiting' ? 'wait' : actOf(r.doing);
    // while he works the sign on his plate is AFH's own mark, working (one mark everywhere: no dots, no bars); asleep, paused,
    // waiting for you or for a computer, the plate keeps its plain sign
    final plateMark = !check && !held && !updating && !quietJob && (away || reading || writing || r.state == 'working');
    final chat = _page == 0 && here;
    final titles = {1: t('Browser'), 2: t('Apps'), 3: t('Routines'), 4: t('Memory'), 5: t('Settings'), 6: t('Vault'), 7: t('People'), 8: t("{}'s office", r.name), 11: t('Tasks'), 12: t('Made')};
    final queue = r.hasBoard ? _pile.queue(r).length : r.waiting.length;
    final keys = MediaQuery.viewInsetsOf(context).bottom > 0;
    final calm = calmOf(context);
    final busy = ready && (r.state == 'working' || out.isNotEmpty);
    final width = MediaQuery.sizeOf(context).width;
    final drawerW = math.min(330.0, width * .84);
    final body = switch (_page) {
      1 => RafiqBrowserPage(accent: p.text),
      2 => RafiqAppsPage(accent: p.text),
      3 => RafiqRoutinesPage(accent: p.text, onAsk: _ask),
      4 => RafiqMemoryPage(accent: p.text),
      5 => RafiqSettingsPage(accent: p.text),
      6 => RafiqVaultPage(accent: p.text),
      7 => RafiqPeoplePage(accent: p.text),
      8 => _OfficePage(accent: accent),
      11 => RafiqTasksPage(pile: _pile, onChat: () => _go(0), onSay: _say, onScreen: () => _go(1), onRoutines: () => _go(3)),
      12 => RafiqMadePage(onAsk: _say),
      _ => _Chat(accent: accent, scroll: _scroll, onApp: (id) => _go(2), reading: reading, pile: _pile, onWrite: _focus.requestFocus, onScreen: () => _go(1),
          onMine: _mineMenu, onBack: (m) => unawaited(actions(context, title: t('Rewind from here'), _rewinds('${m['id']}'))), onAgain: (id) => unawaited(_rewind('again', id: id))),
    };
    return Look(
      pal: p,
      child: PopScope(
        // back closes the drawer, then steps out of a page of his, then goes from Tasks and Made to the chat
        canPop: _page == 0 && !_drawer,
        onPopInvokedWithResult: (did, _) {
          if (did) return;
          _drawer ? _menu() : _up();
        },
        child: Scaffold(
          backgroundColor: p.bg,
          body: Stack(
            children: [
              Column(
                children: [
                  // the chat runs up under him and fades there; a page of his starts under its name
                  SizedBox(height: mq.top + (chat ? 0 : 58)),
                  Expanded(
                    child: !here
                        ? _Away(accent: accent)
                        : AnimatedSwitcher(
                            duration: const Duration(milliseconds: 320),
                            reverseDuration: const Duration(milliseconds: 160),
                            switchInCurve: Curves.easeOutCubic,
                            switchOutCurve: Curves.easeInCubic,
                            transitionBuilder: (child, a) => FadeTransition(
                              opacity: a,
                              child: calm ? child : SlideTransition(position: Tween(begin: const Offset(0, .018), end: Offset.zero).animate(a), child: child),
                            ),
                            child: KeyedSubtree(key: ValueKey(_page), child: body),
                          ),
                  ),
                  // Keyed: the line above and the dock below leave while the keyboard is up, and without keys the box
                  // between them would be built anew at that moment, lose its focus and close the keyboard it opened.
                  if (_page == 0 && here && !keys) _BrainLine(key: const ValueKey('brain'), accent: accent),
                  if (_page == 0 && here)
                    _Island(
                      key: const ValueKey('island'),
                      controller: _text,
                      focus: _focus,
                      accent: accent,
                      hint: ready ? t('Message {}', r.name) : t('{} is asleep', r.name),
                      working: r.state == 'working' || r.state == 'waiting',
                      enabled: ready,
                      files: _files,
                      onAdd: _attach,
                      onRemove: (a) => setState(() => _files.remove(a)),
                      onSend: _send,
                      onStop: () => r.stop().catchError((_) {}),
                    ),
                  // his three places, floating; the keyboard takes its room while you write
                  if (here && _place && !keys)
                    RafiqDock(
                      key: const ValueKey('dock'),
                      at: _places.indexOf(_page),
                      onGo: (i) => _go(_places[i]),
                      onScreen: () => _go(1),
                      waiting: queue,
                      working: asList(r.board['working']).length,
                      live: r.browser,
                    ),
                ],
              ),
              if (chat)
                Positioned(
                  top: 0,
                  left: 0,
                  right: 0,
                  height: mq.top + 132,
                  child: IgnorePointer(
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        // the page is whole behind his picture and the round keys, and only then lets the chat through:
                        // a message never shows through them
                        gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [p.bg, p.bg, p.bg.withValues(alpha: 0)], stops: const [0, .74, 1]),
                      ),
                    ),
                  ),
                ),
              Positioned(
                top: mq.top,
                left: 0,
                right: 0,
                child: _Top(
                  title: titles[_page],
                  place: _place || !here,
                  waiting: r.waiting.length,
                  onBack: _place || !here ? () => Navigator.of(context).maybePop() : _up,
                  onMenu: here ? _menu : null,
                  onChat: !_place && here ? () => _go(0) : null,
                  onModel: here ? () => pickRafiqModel(context, accent) : null,
                  onCall: ready
                      ? (from) {
                          _focus.unfocus();
                          callRafiq(context, from: from);
                        }
                      : null,
                  orb: chat
                      ? _Orb(
                          look: look,
                          state: state,
                          joy: r.joy,
                          feel: _feel,
                          gaze: _gazeAt ?? (out.isNotEmpty ? Offset(rtl ? .85 : -.85, .55) : (reading ? const Offset(0, .9) : null)),
                          lean: _lean,
                          busy: busy,
                          act: act,
                          onTap: _poke,
                          onHold: _menu,
                        )
                      : null,
                  plate: chat ? _Plate(text: plate, icon: plateIcon, tone: plateTone, mark: plateMark, since: quietJob ? lostAt : away ? (out.last['sent'] as num?)?.toInt() : null, onTap: () => _onPlate(plate)) : null,
                ),
              ),
              if (here) ...[
                Positioned.fill(
                  child: IgnorePointer(
                    ignoring: !_drawer,
                    child: GestureDetector(
                      onTap: _menu,
                      behavior: HitTestBehavior.opaque,
                      child: AnimatedOpacity(opacity: _drawer ? 1 : 0, duration: med, child: const ColoredBox(color: Color(0x80000000))),
                    ),
                  ),
                ),
                AnimatedPositionedDirectional(
                  duration: calm ? Duration.zero : const Duration(milliseconds: 380),
                  curve: const Cubic(.16, 1, .3, 1),
                  start: _drawer ? 0 : -drawerW - 50,
                  top: 0,
                  bottom: 0,
                  width: drawerW,
                  child: TickerMode(
                    enabled: _drawer,
                    child: RafiqDrawer(status: status, state: state, onOpen: _go, onModel: () => pickRafiqModel(context, accent), onLeave: () => Navigator.of(context).pop()),
                  ),
                ),
              ],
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

// ---- His place, laid out like a quiet desk: round glass keys float up top (back, and the drawer with his pages),
// he lives in the round in the middle, and his call and his brain sit in a glass pill at the end. Along the bottom
// float the box you write in and his three places ----

/// Up top: back and the drawer, then him (in the chat) or the page's name, then his call and his brain.
class _Top extends StatelessWidget {
  const _Top({required this.place, required this.onBack, this.title, this.orb, this.plate, this.onMenu, this.onChat, this.onCall, this.onModel, this.waiting = 0});

  /// One of his three places (the chat, Tasks, Made): the drawer and the pill show. A page of his has back and the chat.
  final bool place;
  final String? title;

  /// Him, and the plate under him that says what he is doing (the chat only).
  final Widget? orb, plate;
  final VoidCallback onBack;
  final VoidCallback? onMenu, onChat, onModel;

  /// Questions waiting in the conversation: counted on the way back to it.
  final int waiting;

  /// Rings him; gets where the button is, so the call opens out of it.
  final void Function(Offset from)? onCall;

  @override
  Widget build(BuildContext context) {
    final p = context.p, name = Rafiq.i.name;
    // the keys sit level with the middle of his round
    final top = orb == null ? 8.0 : 13.0;
    final pill = Container(
      padding: const EdgeInsets.all(3),
      decoration: GlassBox(p, r: 21),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Builder(
            builder: (here) => _Mini(
              Duo('call', size: 19, color: onCall == null ? p.text3 : null),
              tip: t('Call {}', name),
              onTap: onCall == null
                  ? null
                  : () {
                      final box = here.findRenderObject() as RenderBox?;
                      onCall!(box == null ? Offset.zero : box.localToGlobal(box.size.center(Offset.zero)));
                    },
            ),
          ),
          _Mini(Icon(LucideIcons.brain, size: 18, color: onModel == null ? p.text3 : p.text), tip: t('Brain'), onTap: onModel),
        ],
      ),
    );
    return SizedBox(
      height: orb == null ? 58 : 92,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          PositionedDirectional(
            start: 14,
            top: top,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                _Key('back', tip: t('Back'), onTap: onBack),
                if (place && onMenu != null) ...[const SizedBox(width: 8), _Key('', lucide: LucideIcons.menu, tip: t('Its pages'), onTap: onMenu!)],
              ],
            ),
          ),
          PositionedDirectional(
            end: 14,
            top: top,
            child: place ? pill : (onChat == null ? const SizedBox.shrink() : _Key('chat', tip: t('Back to the chat'), n: waiting, onTap: onChat!)),
          ),
          Positioned.fill(
            left: 112,
            right: 112,
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 260),
              switchInCurve: Curves.easeOutCubic,
              switchOutCurve: Curves.easeInCubic,
              layoutBuilder: (now, old) => Stack(alignment: Alignment.topCenter, children: [...old, ?now]),
              child: orb != null
                  // on its way out it keeps its own height
                  ? OverflowBox(key: const ValueKey('orb'), alignment: Alignment.topCenter, minHeight: 0, maxHeight: 68, child: orb!)
                  : Padding(
                      key: ValueKey(title),
                      padding: const EdgeInsets.only(top: 8),
                      child: SizedBox(
                        height: 42,
                        child: Center(
                          child: Text(title ?? name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.h2.copyWith(fontSize: 17, fontWeight: FontWeight.w700, color: p.text)),
                        ),
                      ),
                    ),
            ),
          ),
          // what he is doing hangs from his round, over its lower edge
          if (plate != null) Positioned(top: 58, left: 28, right: 28, child: Center(child: plate!)),
        ],
      ),
    );
  }
}

/// A plain round key inside the glass pill.
class _Mini extends StatelessWidget {
  const _Mini(this.icon, {required this.tip, this.onTap});
  final Widget icon;
  final String tip;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) => Press(
    onTap: onTap,
    scale: .86,
    label: tip,
    child: SizedBox(width: 38, height: 36, child: Center(child: icon)),
  );
}

/// Him, up top in the chat: his live face in a round of glass, a ring of his colour turning around it while he
/// works. He plays what he is doing with his eyes and his body, and says it on a small plate that hangs from the
/// round. A touch and he answers with his body; a hold opens his pages.
class _Orb extends StatelessWidget {
  const _Orb({required this.look, required this.state, required this.joy, required this.onTap, required this.onHold, this.feel, this.gaze, this.lean = 0, this.busy = false, this.act = ''});
  final RafiqLook look;
  final String state;

  /// What he is doing, for his face to play: search | read | write | run | think | browse | wait.
  final String act;
  final ValueListenable<int> joy;
  final Feel? feel;
  final Offset? gaze;
  final double lean;

  /// At work: the ring turns.
  final bool busy;
  final VoidCallback onTap, onHold;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final asleep = state == 'asleep' || state == 'lost';
    Widget him = Press(
      onTap: onTap,
      onLong: onHold,
      scale: .9,
      dim: false,
      label: Rafiq.i.name,
      child: SizedBox(
        width: 68,
        height: 68,
        child: Stack(
          alignment: Alignment.center,
          clipBehavior: Clip.none,
          children: [
            Container(width: 62, height: 62, decoration: GlassBox(p, r: 31)),
            if (busy) const StateRing('working', size: 68, stroke: 2.2),
            AnimatedOpacity(
              opacity: asleep ? .7 : 1,
              duration: const Duration(milliseconds: 400),
              child: ValueListenableBuilder<int>(
                valueListenable: joy,
                builder: (_, j, _) => RafiqFace(look, size: 50, state: state, joy: j, floor: false, feel: feel, gaze: gaze, lean: lean, idle: true, act: act),
              ),
            ),
          ],
        ),
      ),
    );
    if (!calmOf(context)) him = him.animate().scaleXY(begin: .7, end: 1, duration: 520.ms, curve: Curves.easeOutBack).fadeIn(duration: 220.ms);
    return him;
  }
}

/// What he says he is doing, on a small plate that hangs from his round: a sign, a few words, and how long he has
/// been out when he is away at a session. Nothing to say, no plate. A touch opens what it is about.
class _Plate extends StatelessWidget {
  const _Plate({required this.text, this.icon, this.since, this.tone = '', this.mark = false, this.onTap});
  final String text;
  final IconData? icon;

  /// He is at work: AFH's mark, working, stands where the icon would.
  final bool mark;

  /// Out at a session since then (ms): the time runs beside the words.
  final int? since;

  /// '' | warn | quiet
  final String tone;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final ink = tone == 'warn' ? p.warn : (tone == 'quiet' ? p.text3 : p.text);
    final words = T.small.copyWith(color: ink, fontWeight: FontWeight.w700, fontSize: 12.5, height: 1.2);
    return AnimatedSwitcher(
      duration: const Duration(milliseconds: 280),
      switchInCurve: Curves.easeOutBack,
      switchOutCurve: Curves.easeInCubic,
      transitionBuilder: (child, a) => FadeTransition(
        opacity: a,
        child: ScaleTransition(scale: Tween(begin: .82, end: 1.0).animate(a), alignment: Alignment.topCenter, child: child),
      ),
      child: text.isEmpty
          ? const SizedBox(key: ValueKey('none'), height: 28)
          : Press(
              key: ValueKey('$text$tone'),
              onTap: onTap,
              scale: .95,
              dim: false,
              label: text,
              child: Container(
                height: 28,
                padding: const EdgeInsets.symmetric(horizontal: 12),
                decoration: BoxDecoration(
                  color: p.dark ? p.raised : p.surface,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: p.line2),
                  boxShadow: [BoxShadow(color: Colors.black.withValues(alpha: p.dark ? .32 : .08), blurRadius: 12, offset: const Offset(0, 4))],
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (mark) ...[AfhLogo(width: 22, intro: false, working: !calmOf(context), inStep: true), const SizedBox(width: 7)] else if (icon != null) ...[Icon(icon, size: 13, color: tone == 'warn' ? p.warn : p.text2), const SizedBox(width: 6)],
                    Flexible(
                      child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: words),
                    ),
                    if (since != null) ...[const SizedBox(width: 7), _Out(since!)],
                  ],
                ),
              ),
            ),
    );
  }
}

/// How long he has been out, counting.
class _Out extends StatefulWidget {
  const _Out(this.since);
  final int since;
  @override
  State<_Out> createState() => _OutState();
}

class _OutState extends State<_Out> {
  late final Timer _tick = Timer.periodic(const Duration(seconds: 1), (_) => mounted ? setState(() {}) : null);
  @override
  void initState() {
    super.initState();
    _tick;
  }

  @override
  void dispose() {
    _tick.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ((DateTime.now().millisecondsSinceEpoch - widget.since) / 1000).floor().clamp(0, 359999);
    String two(int n) => n.toString().padLeft(2, '0');
    return Text(
      s >= 3600 ? '${s ~/ 3600}:${two(s % 3600 ~/ 60)}:${two(s % 60)}' : '${two(s ~/ 60)}:${two(s % 60)}',
      textDirection: TextDirection.ltr,
      style: T.tiny.copyWith(color: context.p.text3, fontFeatures: const [FontFeature.tabularFigures()], fontSize: 11.5),
    );
  }
}

/// What his face plays for a step: where his eyes go and how his body moves.
String actOf(String tool) => switch (tool.toLowerCase()) {
  'websearch' || 'web_search' => 'search',
  'webfetch' || 'web_fetch' || 'read' => 'read',
  'write' || 'edit' || 'memory' || 'routine' || 'trigger' || 'identity' => 'write',
  'bash' || 'shell' || 'computer' || 'agent' || 'people' => 'run',
  'browser' => 'browse',
  'question' => 'wait',
  _ => 'think',
};

/// He went out to a session, or came back from it: its name hangs on a small curved thread. A touch opens the task.
class _Thread extends StatelessWidget {
  const _Thread({super.key, required this.title, required this.word, required this.kind, required this.onTap});
  final String title, word;

  /// out | back | bad | ask (it waits for the user) | said (what the user answered)
  final String kind;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final ink = kind == 'bad' ? p.bad : kind == 'ask' ? p.warn : kind == 'said' ? p.good : rafiqInk(rafiqAccent(Rafiq.i.look), p);
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(26, 4, 20, 4),
      child: Press(
        onTap: onTap,
        scale: .98,
        dim: false,
        child: Row(
          children: [
            CustomPaint(size: const Size(16, 26), painter: _Curve(p.line2, Directionality.of(context) == TextDirection.rtl)),
            const SizedBox(width: 9),
            Icon(switch (kind) { 'out' => LucideIcons.arrowUpRight, 'bad' => LucideIcons.circleAlert, 'ask' => LucideIcons.hand, 'said' => LucideIcons.check, _ => LucideIcons.cornerDownLeft }, size: 14, color: ink),
            const SizedBox(width: 7),
            if (kind == 'ask' || kind == 'said')
              // it waits for you, or what you answered: the name over a line of its own, so neither is cut short
              Flexible(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(title, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text2, fontWeight: FontWeight.w500, fontSize: 13.5, height: 1.35)),
                    Text(word, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                  ],
                ),
              )
            else ...[
              Flexible(
                child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text2, fontWeight: FontWeight.w500, fontSize: 13.5)),
              ),
              const SizedBox(width: 8),
              Text(word, maxLines: 1, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
            ],
          ],
        ),
      ),
    );
  }
}

/// The thread a session's name hangs on: down, then round the corner to its words.
class _Curve extends CustomPainter {
  _Curve(this.color, this.rtl);
  final Color color;
  final bool rtl;
  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height, m = h / 2, x = rtl ? w - 1 : 1.0, to = rtl ? 0.0 : w, r = rtl ? -8.0 : 8.0;
    canvas.drawPath(
      Path()
        ..moveTo(x, 0)
        ..lineTo(x, m - 8)
        ..quadraticBezierTo(x, m, x + r, m)
        ..lineTo(to, m),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.6
        ..strokeCap = StrokeCap.round
        ..color = color,
    );
  }

  @override
  bool shouldRepaint(_Curve old) => old.color != color || old.rtl != rtl;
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

/// A round glass key on the stage.
class _Key extends StatelessWidget {
  const _Key(this.icon, {required this.tip, required this.onTap, this.n = 0, this.lucide});
  final String icon, tip;
  final IconData? lucide;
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
          Container(width: 42, height: 42, decoration: GlassBox(p, r: 21), child: Center(child: lucide != null ? Icon(lucide, size: 19, color: p.text) : Duo(icon, size: 20))),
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
  const _Chat({required this.accent, required this.scroll, required this.onApp, required this.pile, required this.onWrite, required this.onScreen, this.reading = false, this.onMine, this.onBack, this.onAgain});
  final Color accent;

  /// Hold a message of yours; the rewind key under your newest one; another try at a reply of his.
  final ValueChanged<J>? onMine, onBack;
  final ValueChanged<String>? onAgain;

  /// What you answered here (a question of his, a step that wants a yes), and the ways out of his card.
  final Pile pile;
  final VoidCallback onWrite, onScreen;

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
    // he goes out to a session and comes back, like a person: its name hangs on a thread where he left and where he
    // returned, right over his report. A touch on it opens the task, with the session and the way to carry it on
    final marks = <(int, Widget)>[];
    for (final j in r.jobs) {
      final sent = (j['sent'] as num?)?.toInt(), ended = (j['ended'] as num?)?.toInt();
      final name = '${j['title'] ?? t('A session')}';
      void open() => rafiqTask(context, '${j['id']}');
      if (sent != null) marks.add((sent, _Thread(key: ValueKey('go${j['id']}'), title: name, word: t('started {}', clockOf(context, sent)), kind: 'out', onTap: open)));
      if (ended == null) continue;
      final bad = '${j['state']}' == 'failed';
      marks.add((ended, _Thread(key: ValueKey('back${j['id']}'), title: name, word: t(bad ? 'failed {}' : 'came back {}', clockOf(context, ended)), kind: bad ? 'bad' : 'back', onTap: open)));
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
            onMenu: onMine == null ? null : () => onMine!(m),
            onBack: onBack == null || !r.canRewind ? null : () => onBack!(m),
            key: ValueKey('u${m['id']}'),
          ),
        );
      } else if (role == 'note') {
        final kind = '${m['kind'] ?? ''}';
        if (kind == 'fold') {
          items.add(_FoldLine(m, accent: accent, key: ValueKey('f${m['id']}')));
        } else if (kind == 'task') {
          // one of a sent task's marks. That it came back is already said by its own mark, with the time
          final j = asMap(m['task']);
          final state = '${j['state']}', at = (m['at'] as num?)?.toInt();
          if (state != 'waiting' && state != 'answered') continue;
          final when = at == null ? '' : clockOf(context, at);
          final wants = switch ('${j['wants']}') {
            'design' => t('brought designs for you to choose from'),
            'question' => t('has a question for you'),
            'step' => t('needs your yes for a step'),
            _ => t('is waiting for your answer'),
          };
          // what you answered, said in this phone's language; your own words stay as you wrote them
          final s = asMap(j['said']);
          final note = '${s['notes'] ?? ''}'.isEmpty ? '' : ' “${s['notes']}”';
          final mine = switch ('${s['kind']}') {
            'design' => '${t('You chose design {}', '${s['letter']}')}${'${s['name'] ?? ''}'.isEmpty ? '' : ' · ${s['name']}'}$note',
            'new' => '${t('You asked for new options')}$note',
            'dismiss' => t('You left the choice to the session'),
            'question' => '${t('You answered')}: ${asList(s['answers']).join(' · ')}',
            _ => t('You {}', '${j['words'] ?? t('answered')}'),
          };
          items.add(
            _Thread(
              key: ValueKey('n${m['id']}'),
              title: state == 'answered' ? mine : '${j['title'] ?? t('A session')}',
              word: state == 'answered' ? when : '$wants $when'.trim(),
              kind: state == 'answered' ? 'said' : 'ask',
              onTap: () {
                if ('${j['id'] ?? ''}'.isNotEmpty) rafiqTask(context, '${j['id']}');
              },
            ),
          );
        } else if (kind == 'lesson') {
          items.add(_Lesson('${m['text'] ?? ''}', key: ValueKey('n${m['id']}')));
        } else {
          items.add(_NoteLine('${m['text'] ?? ''}', kind: kind, key: ValueKey('n${m['id']}')));
        }
      } else {
        final faced = next == null ? !(r.state == 'working' && m['live'] != true) : next['role'] != 'agent';
        items.add(_Theirs(m, accent: accent, faced: faced || m['live'] == true, onApp: onApp, onAgain: r.canRewind ? onAgain : null, chips: '${m['id']}' == chipsFor, key: ValueKey('a${m['id']}')));
      }
    }
    flush(1 << 52);
    for (final (n, (id, text, files)) in r.sending.indexed) {
      items.add(_Mine(text, accent: accent, waiting: true, tick: 'sending', newest: n == r.sending.length - 1, files: [for (final f in files) Shot.local(f)], key: ValueKey('s$id')));
    }
    final hub = rafiqHub();
    for (final w in r.waiting) {
      // his own card for it, when his board tells what it is; an older AFH there gets the plain one
      final x = r.hasBoard ? asList(r.board['queue']).where((q) => '${q['rid']}' == '${w['id']}').firstOrNull : null;
      if (x != null) {
        if (pile.gone.contains('${x['id']}')) continue;
        items.add(
          Padding(
            key: ValueKey('w${w['id']}'),
            padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
            child: Rise(0, child: RafiqAsk(x, pile: pile, now: true, onChat: onWrite, onTask: (id) => rafiqTask(context, id), onScreen: onScreen)),
          ),
        );
        continue;
      }
      if (hub == null) continue;
      final ask = hub.asks['${w['id']}'] ?? Ask(hub, {...w, 'sessionID': r.thread});
      items.add(
        Padding(
          key: ValueKey('w${w['id']}'),
          padding: const EdgeInsets.fromLTRB(gutter, 10, gutter, 4),
          child: Rise(0, child: AskCard(ask, key: ValueKey('ask${w['id']}'))),
        ),
      );
    }
    // a task he sent that stopped to ask you something: its designs or its questions are shown here, in his chat, and
    // answered here. Nobody has to go and open that session
    if (r.hasBoard) {
      for (final x in asList(r.board['queue']).where((q) => '${q['kind']}' == 'session' && !pile.gone.contains('${q['id']}'))) {
        items.add(
          Padding(
            key: ValueKey('ws${x['id']}'),
            padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
            child: Rise(0, child: RafiqAsk(x, pile: pile, now: true, onChat: onWrite, onTask: (id) => rafiqTask(context, id), onScreen: onScreen)),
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
    // the list runs up under him: the screen fades it there
    return ListView.builder(
      controller: scroll,
      reverse: true,
      physics: const BouncingScrollPhysics(parent: AlwaysScrollableScrollPhysics()),
      padding: const EdgeInsets.only(top: 104, bottom: 10),
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      itemCount: items.length,
      itemBuilder: (_, i) => items[items.length - 1 - i],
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
    // in the middle of the page, under him: a word, and a few things to open with
    return Center(
      child: ListView(
      shrinkWrap: true,
      padding: const EdgeInsets.fromLTRB(gutter, 14, gutter, 40),
      children: [
        // his name as it is signed, while he still has the one he came with: Rafiq, from AFH
        if (ownName(r.name)) ...[Rise(0, child: Center(child: RafiqSign(height: 34, color: p.text))), const SizedBox(height: 18)],
        Rise(
          0,
          child: Text(
            r.state == 'asleep' ? t('{} is asleep', r.name) : t('Hi, I\'m {}.', r.name),
            textAlign: TextAlign.center,
            style: T.display.copyWith(fontSize: 28, color: p.text),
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
                r: 20,
                color: p.dark ? p.raised : p.fill,
                border: p.text.withValues(alpha: 0),
                pad: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                onTap: r.online ? () => r.send(text).catchError((e) => context.mounted ? toast(context, '$e', bad: true) : null) : null,
                child: Row(
                  children: [
                    Icon(icon, size: 18, color: rafiqInk(accent, p)),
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
      ),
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
      this.newest = false, this.at, this.seenAt, this.onMenu, this.onBack});
  final String text, react;

  /// Held: what can be done with it. The small key under the newest one goes back to before it.
  final VoidCallback? onMenu, onBack;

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
                GestureDetector(onLongPress: onMenu, child: AnimatedOpacity(duration: med, opacity: waiting ? .6 : 1, child: _Pop(child: SentFiles(files)))),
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
            if (onBack != null) ...[
              Ic(LucideIcons.undo2, size: 26, icon_: 13.5, color: p.text3, tip: t('Rewind from here'), onTap: onBack),
              const SizedBox(width: 4),
            ],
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
    final own = Rafiq.i.look.mine;
    final on = own == null ? (Rafiq.i.look.crestColoured ? crestBubble(p).$2 : p.text) : p.on(Color(own)).text;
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
          onLong: onMenu ?? () => copyText(context, text),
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
                    color: Rafiq.i.look.mine != null
                        ? Color(Rafiq.i.look.mine!)
                        : (Rafiq.i.look.crestColoured ? crestBubble(p).$1 : Color.alphaBlend(accent.withValues(alpha: p.dark ? .26 : .3), p.dark ? p.raised : p.surface)),
                    borderRadius: const BorderRadiusDirectional.only(topStart: Radius.circular(22), topEnd: Radius.circular(22), bottomStart: Radius.circular(22), bottomEnd: Radius.circular(8)),
                  ),
                  child: Stamped(
                    stamp: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        if (at != null) Text(clockOf(context, at!), style: T.tiny.copyWith(color: Rafiq.i.look.mine != null ? on.withValues(alpha: .62) : p.text3, fontSize: 10.5)),
                        const SizedBox(width: 3),
                        Icon(
                          tick == 'sending' ? LucideIcons.clock3 : LucideIcons.checkCheck,
                          size: 13,
                          color: Rafiq.i.look.mine != null ? on.withValues(alpha: tick == 'seen' ? 1 : .55) : (tick == 'seen' ? rafiqInk(accent, p) : p.text3),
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
    final words = kind == 'checkin' ? t('Daily check-in') : kind == 'brief' ? t('Morning brief') : t(text);
    // a quiet line between the messages: a small mark and the words, on the page itself (no chip around it)
    return Padding(
      padding: const EdgeInsets.fromLTRB(34, 9, 34, 9),
      child: Text.rich(
        TextSpan(
          children: [
            WidgetSpan(
              alignment: PlaceholderAlignment.middle,
              child: Padding(
                padding: const EdgeInsetsDirectional.only(end: 6),
                child: Icon(
                  switch (kind) {
                    'checkin' || 'brief' => LucideIcons.sunrise,
                    'routine' => LucideIcons.calendarClock,
                    'trigger' || 'watch' => LucideIcons.radar,
                    'own' => LucideIcons.sparkles,
                    'follow' => LucideIcons.cornerDownRight,
                    'review' => LucideIcons.moonStar,
                    'device' => LucideIcons.monitor,
                    'call' => LucideIcons.phoneCall,
                    'health' => LucideIcons.triangleAlert,
                    'memory' => LucideIcons.pin,
                    'people' => LucideIcons.users,
                    _ => LucideIcons.info,
                  },
                  size: 13,
                  color: kind == 'health' ? p.warn : p.text3,
                ),
              ),
            ),
            TextSpan(text: words),
          ],
        ),
        textAlign: TextAlign.center,
        maxLines: 3,
        overflow: TextOverflow.ellipsis,
        style: T.tiny.copyWith(color: p.text3, fontSize: 12.5, height: 1.45, fontWeight: FontWeight.w400),
      ),
    );
  }
}

/// A lesson he gave a session, kept in that project's book: a soft card of its own on his side, not a chip.
class _Lesson extends StatelessWidget {
  const _Lesson(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final words = text.replaceFirst(RegExp(r'^Lesson\s*·\s*'), '');
    final ink = rafiqInk(rafiqAccent(Rafiq.i.look), p);
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(gutter - 4, 8, 44, 6),
      child: Align(
        alignment: AlignmentDirectional.centerStart,
        child: Container(
          padding: const EdgeInsetsDirectional.fromSTEB(11, 11, 16, 12),
          decoration: BoxDecoration(color: p.dark ? p.raised : p.fill, borderRadius: BorderRadius.circular(22)),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 30,
                height: 30,
                decoration: BoxDecoration(color: p.fill2, shape: BoxShape.circle),
                child: Icon(LucideIcons.bookOpen, size: 15, color: ink),
              ),
              const SizedBox(width: 10),
              Flexible(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(t('Lesson kept for this project'), style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w600, fontSize: 11.5)),
                    const SizedBox(height: 2),
                    Text(words, textDirection: isRtl(words) ? TextDirection.rtl : TextDirection.ltr, style: T.body.copyWith(color: p.text, fontSize: 14, height: 1.45)),
                  ],
                ),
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

/// Long press on its message: a reaction (it sees it, and it is kept in mind for the next answers), copy, or another try.
Future<void> _feel(BuildContext context, J m, String text, {VoidCallback? onAgain}) async {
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
          Group(
            children: [
              Tile(t('Copy'), icon: LucideIcons.copy, onTap: () => Navigator.of(ctx).pop('copy')),
              Tile(t('Select text'), icon: LucideIcons.textSelect, onTap: () => Navigator.of(ctx).pop('select')),
              if (onAgain != null) Tile(t('Try again'), icon: LucideIcons.refreshCw, onTap: () => Navigator.of(ctx).pop('again')),
            ],
          ),
        ],
      ),
    ),
  );
  if (got == null || !context.mounted) return;
  if (got == 'copy') return copyText(context, text);
  if (got == 'select') return selectSheet(context, text);
  if (got == 'again') return onAgain?.call();
  Tap.tick();
  try {
    await Rafiq.i.react('${m['id']}', m['felt'] == got ? '' : got);
  } catch (e) {
    if (context.mounted) toast(context, '$e', bad: true);
  }
}

class _Theirs extends StatefulWidget {
  const _Theirs(this.m, {super.key, required this.accent, required this.faced, required this.onApp, this.chips = false, this.onAgain});
  final ValueChanged<String>? onAgain;
  final J m;
  final Color accent;
  final bool faced, chips;
  final ValueChanged<String> onApp;
  @override
  State<_Theirs> createState() => _TheirsState();
}

class _TheirsState extends State<_Theirs> {
  bool _open = false;

  /// A table, a list, a fenced block, a heading: as wide as the page. Plain words are as wide as what they say.
  static final _wide = RegExp(r'^\s*(```|~~~|\||#|>|[-*+]\s|\d+[.)]\s|\$\$)|\n\s*(\||```|~~~|[-*+]\s|\d+[.)]\s)');

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final m = widget.m;
    final text = '${m['text'] ?? ''}';
    final live = m['live'] == true;
    final steps = [for (final s in (m['steps'] as List? ?? const [])) '$s'];
    final did = [for (final s in (m['did'] as List? ?? const [])) '$s'];
    final lines = [for (final l in asList(m['lines'])) stepLine(l)];
    final apps = asList(m['apps']);
    final sent = SentFile.of(m['files']);
    final failed = '${m['error'] ?? ''}';
    final parts = text.isEmpty ? const <String>[] : Md.parts(text);
    final words = T.body.copyWith(color: p.text, height: 1.45, fontSize: 15.5);
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(14, 5, 14, 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Flexible(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // what it does on the way: one line while it works, folded over its words once they come
                if (steps.isNotEmpty) _Steps(steps: steps, did: did, lines: lines, live: live, open: _open, accent: widget.accent, onTap: () => setState(() => _open = !_open)),
                // his words, a thought to a bubble
                for (final (i, b) in parts.indexed)
                  Padding(
                    key: ValueKey('b$i'),
                    padding: EdgeInsets.only(top: i == 0 ? 0 : 6),
                    child: Press(
                      onLong: () => Rafiq.i.hasCompanion && !live ? _feel(context, m, text, onAgain: widget.onAgain == null ? null : () => widget.onAgain!('${m['id']}')) : copyText(context, text),
                      scale: .99,
                      haptic: false,
                      dim: false,
                      child: Container(
                        width: _wide.hasMatch(b) ? double.infinity : null,
                        padding: const EdgeInsets.fromLTRB(16, 10, 16, 11),
                        decoration: BoxDecoration(color: Rafiq.i.look.reply != null ? Color(Rafiq.i.look.reply!) : (p.dark ? p.raised : p.fill), borderRadius: BorderRadius.circular(22)),
                        child: () {
                          final said = _wide.hasMatch(b) ? Md(b, live: live && i == parts.length - 1, style: words) : IntrinsicWidth(child: Md(b, live: live && i == parts.length - 1, style: words));
                          final own = Rafiq.i.look.reply;
                          return own == null ? said : Look(pal: p.on(Color(own)), child: said);
                        }(),
                      ),
                    ),
                  ),
                // what he sent: a song plays here, anything opens, saves or goes on from here
                if (sent.isNotEmpty) SentCards(sent, key: const ValueKey('sent')),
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

/// What it does on the way to its answer, as one quiet line: a ring that turns and the step it is on while it works,
/// "6 steps" once it answered. A touch opens the steps themselves, one under the other on a thin thread, each with
/// its sign and what it touched.
class _Steps extends StatelessWidget {
  const _Steps({required this.steps, required this.did, this.lines = const [], required this.live, required this.open, required this.accent, required this.onTap});
  final List<String> steps, did;

  /// Each step in words (stepLine): his own, or what it did. Empty from an AFH before 1.81: then the tool's name and
  /// what it touched, as before.
  final List<String> lines;
  final bool live, open;
  final Color accent;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final n = steps.length;
    final ink = rafiqInk(accent, p);
    String words(int i) => i < lines.length && lines[i].isNotEmpty ? lines[i] : stepWords(steps[i]);
    bool said(int i) => i < lines.length && lines[i].isNotEmpty;
    // while he works: the step he is on, as he put it; once he answered, how many there were
    final head = live ? words(n - 1) : (n == 1 ? words(0) : t('{} steps', n));
    final touched = live && !said(n - 1) && did.length >= n && did[n - 1].isNotEmpty ? did[n - 1] : '';
    final calm = calmOf(context);
    final type = T.label.copyWith(fontSize: 13.5, fontWeight: FontWeight.w600);
    return Padding(
      padding: const EdgeInsetsDirectional.only(start: 6, end: 6, top: 2, bottom: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Press(
            onTap: onTap,
            scale: .98,
            dim: false,
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 4),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  live ? const StateRing('working', size: 16) : Icon(LucideIcons.listChecks, size: 15, color: p.text3),
                  const SizedBox(width: 9),
                  Flexible(
                    child: live && !calm
                        ? Shine(head, max: 2, style: type.copyWith(color: p.text))
                        : Text(head, maxLines: 2, overflow: TextOverflow.ellipsis, style: type.copyWith(color: live ? p.text : p.text2)),
                  ),
                  if (touched.isNotEmpty) ...[
                    const SizedBox(width: 8),
                    Flexible(
                      child: Text(touched, maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, style: T.code.copyWith(fontSize: 11.5, height: 1.3, color: p.text3)),
                    ),
                  ],
                  const SizedBox(width: 5),
                  AnimatedRotation(
                    turns: open ? .5 : 0,
                    duration: med,
                    curve: Curves.easeOutCubic,
                    child: Duo('down', size: 13, color: p.text3),
                  ),
                ],
              ),
            ),
          ),
          Fold(
            open: open,
            child: Padding(
              padding: const EdgeInsetsDirectional.only(top: 8, start: 0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (final (i, s) in steps.indexed)
                    () {
                      final now = live && i == n - 1;
                      final row = IntrinsicHeight(
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            SizedBox(
                              width: 16,
                              child: Column(
                                children: [
                                  Padding(
                                    padding: const EdgeInsets.only(top: 1),
                                    child: Icon(stepIcon(s), size: 15, color: now ? ink : p.text3),
                                  ),
                                  // the thread the signs hang on
                                  if (i < n - 1)
                                    Expanded(
                                      child: Container(width: 1.4, margin: const EdgeInsets.symmetric(vertical: 4), color: p.line2),
                                    ),
                                ],
                              ),
                            ),
                            const SizedBox(width: 11),
                            Flexible(
                              child: Padding(
                                padding: const EdgeInsets.only(bottom: 11),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(words(i), style: T.small.copyWith(color: now ? p.text : p.text2, fontWeight: now ? FontWeight.w600 : FontWeight.w500, height: 1.3)),
                                    if (!said(i) && i < did.length && did[i].isNotEmpty)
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
                      // they come in one after the other as the list opens
                      return calm ? row : row.animate(target: open ? 1 : 0).fadeIn(delay: (40 * i).ms, duration: 200.ms).slideY(begin: -.2, end: 0, delay: (40 * i).ms, duration: 320.ms, curve: Curves.easeOutCubic);
                    }(),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Where you write to it: an island with its colour around the edge.
/// What he thinks with, in the chat itself: his model, and how hard he thinks. A touch on either changes it, with no
/// trip to his office.
class _BrainLine extends StatelessWidget {
  const _BrainLine({super.key, required this.accent});
  final Color accent;

  Future<void> _effort(BuildContext context, J m, List<String> efforts, String now) async {
    final r = Rafiq.i;
    String? picked;
    await actions(context, title: t('How hard {} thinks', r.name), [
      for (final e in efforts) Act(effortName(e), LucideIcons.brain, () => picked = e, on: e == now),
    ]);
    if (picked == null || picked == now) return;
    try {
      await r.setModel({'providerID': m['provider'], 'id': m['id'], 'variant': picked});
      r.joy.value++;
      Tap.mid();
    } catch (e) {
      if (context.mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final m = Rafiq.i.model;
    final name = '${m['name'] ?? ''}';
    if (name.isEmpty || m['ready'] == false) return const SizedBox.shrink();
    final efforts = [for (final v in (m['variants'] as List? ?? const [])) '$v'];
    final effort = '${m['variant'] ?? ''}';
    final style = T.small.copyWith(color: p.text2, fontSize: 12.5);
    return Padding(
      padding: const EdgeInsets.fromLTRB(22, 2, 22, 6),
      child: Row(
        children: [
          Flexible(
            child: Press(
              onTap: () => pickRafiqModel(context, accent),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Logo('${m['provider'] ?? ''}', name: '${m['providerName'] ?? ''}', model: '${m['id'] ?? ''}', size: 14, family: true),
                  const SizedBox(width: 6),
                  Flexible(child: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis, style: style)),
                  if (efforts.isEmpty) ...[const SizedBox(width: 2), Icon(LucideIcons.chevronDown, size: 13, color: p.text3)],
                ],
              ),
            ),
          ),
          if (efforts.isNotEmpty) ...[
            Padding(padding: const EdgeInsets.symmetric(horizontal: 7), child: Text('·', style: style.copyWith(color: p.text3))),
            Press(
              onTap: () => _effort(context, m, efforts, effort),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(effort.isEmpty ? t('Default') : effortName(effort), style: style),
                  const SizedBox(width: 2),
                  Icon(LucideIcons.chevronDown, size: 13, color: p.text3),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _Island extends StatefulWidget {
  const _Island({super.key, required this.controller, required this.focus, required this.accent, required this.hint, required this.working, required this.enabled, required this.files, required this.onAdd, required this.onRemove, required this.onSend, required this.onStop});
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
      padding: EdgeInsets.fromLTRB(14, 4, 14, kb > 0 ? 8 : 2),
      // one floating box: add, your words, the mic and the key, all inside it
      child: AnimatedContainer(
        duration: med,
        curve: Curves.easeOut,
        constraints: const BoxConstraints(minHeight: 54),
        padding: const EdgeInsets.all(6),
        decoration: GlassBox(p, r: 27, lift: true, edge: _dictating ? rafiqInk(a, p).withValues(alpha: .8) : (focused ? p.line2 : null)),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (widget.files.isNotEmpty) Padding(padding: const EdgeInsetsDirectional.fromSTEB(8, 8, 8, 2), child: AttStrip(widget.files, onRemove: widget.onRemove)),
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Press(
                  onTap: widget.enabled ? widget.onAdd : null,
                  scale: .86,
                  label: t('Add a photo or a file'),
                  child: SizedBox(
                    width: 42,
                    height: 42,
                    child: AnimatedRotation(
                      turns: widget.files.isEmpty ? 0 : .125,
                      duration: med,
                      curve: Curves.easeOutBack,
                      child: Center(child: Duo('plus', size: 21, color: widget.files.isEmpty ? p.text2 : rafiqInk(a, p))),
                    ),
                  ),
                ),
                const SizedBox(width: 2),
                Expanded(
                  child: TextField(
                    controller: widget.controller,
                    focusNode: widget.focus,
                    // Arabic starts from the right even when the app is in English
                    textDirection: writeDir(widget.controller.text),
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
                      contentPadding: const EdgeInsets.symmetric(vertical: 10.5),
                      border: InputBorder.none,
                      hintText: _dictating ? (Voice.i.writing ? t('Writing it down…') : t('Listening…')) : widget.hint,
                      hintStyle: T.body.copyWith(color: p.text3, height: 1.35),
                    ),
                  ),
                ),
                // with words in the box (or him at work) the key is taken: the mic waits here, to add to what is written
                if (what == 'send' || what == 'stop')
                  Press(
                    onTap: widget.enabled ? _mic : null,
                    scale: .86,
                    label: t('Dictate'),
                    child: SizedBox(width: 38, height: 42, child: Center(child: Duo('mic', size: 20, color: p.text2))),
                  ),
                const SizedBox(width: 4),
                if (what == 'hear')
                  MicBtn(on: true, onTap: _mic, size: 42)
                else
                  Press(
                    onTap: !widget.enabled ? null : (what == 'stop' ? widget.onStop : (what == 'send' ? _go : _mic)),
                    scale: .88,
                    label: what == 'stop' ? t('Stop') : (what == 'send' ? t('Send') : t('Dictate')),
                    child: Container(
                      width: 42,
                      height: 42,
                      decoration: BoxDecoration(color: widget.enabled ? p.inv : p.fill2, shape: BoxShape.circle),
                      child: Swap(
                        child: Duo(
                          what,
                          key: ValueKey(what),
                          size: what == 'stop' ? 18 : 20,
                          weight: what == 'send' ? 2.6 : 2.2,
                          color: widget.enabled ? p.onInv : p.text3,
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ],
        ),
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
