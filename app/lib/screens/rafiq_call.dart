// A call with Rafiq: you ring it, it picks up, you talk and it talks back. What is said lands in its one
// conversation like any other message, so the call leaves a record.
//
// With a ChatGPT (chat) sign-in on the phone the call is carried by a real speech-to-speech model (ChatGPT's
// live voice, core/livevoice.dart) that speaks as Rafiq, hears you as you talk and can be cut in on; what needs
// Rafiq's own hands (the browser, your apps, files) it hands over with "On it", and the result goes back into the
// call. Without that sign-in, or when the live voice can't be reached, the phone's own listening and speaking
// carry the call as before.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../core/ai.dart';
import '../core/l10n.dart';
import '../core/livevoice.dart';
import '../core/native.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/store.dart';
import '../core/voice.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';
import '../ui/rafiq_face.dart';
import 'rafiq.dart';

/// Rings Rafiq, growing out of the button that was pressed.
Future<void> callRafiq(BuildContext context, {Offset? from}) {
  final size = MediaQuery.sizeOf(context);
  return Navigator.of(context, rootNavigator: true).push(_CallRoute(from ?? Offset(size.width - 40, size.height - 60), rafiqAccent(Rafiq.i.look)));
}

class _CallRoute extends PageRouteBuilder<void> {
  _CallRoute(Offset from, Color color)
    : super(
        transitionDuration: const Duration(milliseconds: 560),
        reverseTransitionDuration: const Duration(milliseconds: 340),
        pageBuilder: (_, _, _) => const RafiqCallScreen(),
        transitionsBuilder: (context, a, _, child) {
          if (calmOf(context)) return FadeTransition(opacity: a, child: child);
          final grow = CurvedAnimation(parent: a, curve: Curves.easeInOutCubic, reverseCurve: Curves.easeInCubic);
          return AnimatedBuilder(
            animation: grow,
            child: child,
            builder: (context, child) {
              final size = MediaQuery.sizeOf(context);
              final far = math.sqrt(math.pow(math.max(from.dx, size.width - from.dx), 2) + math.pow(math.max(from.dy, size.height - from.dy), 2));
              return ClipPath(
                clipper: _Round(from, 22 + (far - 22) * grow.value),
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

class _Round extends CustomClipper<Path> {
  _Round(this.c, this.r);
  final Offset c;
  final double r;
  @override
  Path getClip(Size size) => Path()..addOval(Rect.fromCircle(center: c, radius: r));
  @override
  bool shouldReclip(_Round o) => o.r != r || o.c != c;
}

/// ringing: it has not picked up yet · listening: the microphone is open · thinking: it has your words ·
/// speaking: it is answering · held: the microphone is closed (muted, or it waits for you) · failed: it can't pick up
enum _P { ringing, listening, thinking, speaking, held, failed }

/// Words for a test build to "hear" (flutter build --dart-define=AFH_CALL_SAYS=…); empty in every real build.
const _benchSays = String.fromEnvironment('AFH_CALL_SAYS');
bool _benchSaid = false;

class RafiqCallScreen extends StatefulWidget {
  const RafiqCallScreen({super.key});
  @override
  State<RafiqCallScreen> createState() => _RafiqCallScreenState();
}

class _RafiqCallScreenState extends State<RafiqCallScreen> with SingleTickerProviderStateMixin {
  _P _p = _P.ringing;
  bool _over = false, _muted = false, _needsYou = false;
  String _said = '', _answer = '';
  String? _note; // a line about the call itself (nothing heard, the microphone, a failure)
  int _silent = 0, _blinks = 0, _hop = 0, _turn = 0;
  DateTime _opened = DateTime.now(); // when the microphone was last opened
  DateTime? _since;
  Timer? _clock;

  /// The message of mine its words answer, and how much of each of its messages was already read aloud.
  String _after = '';
  final Map<String, String> _read = {};
  final Map<String, (String, DateTime)> _still = {};

  // the real voice, while this call has it
  LiveVoice? _live;
  String? _mine; // what I said last that is not kept in the chat yet
  String? _why; // why the live voice could not be used
  bool _task = false, _fresh = false, _handNext = false; // the agent works on what was asked · its result just came
  int _lastWho = 0, _job = 0, _moves = 0, _drops = 0;

  late final _wave = AnimationController(vsync: this, duration: const Duration(seconds: 4));
  final _mouth = ValueNotifier<double>(0);
  final _watch = Stopwatch()..start();

  Rafiq get r => Rafiq.i;

  @override
  void initState() {
    super.initState();
    r.addListener(_redraw);
    Voice.i.addListener(_redraw);
    _wave.addListener(_talk);
    // the phone's own call screen (the Dynamic Island, the lock screen, a headset) can hang up and mute
    CallLine.onHangUp = () {
      if (mounted && !_over) _end();
    };
    CallLine.onMute = (m) {
      final live = _live;
      if (live != null && live.muted != m) live.mute(m);
    };
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!calmOf(context)) _wave.repeat();
      _ring();
    });
  }

  @override
  void dispose() {
    _over = true;
    CallLine.onHangUp = null;
    CallLine.onMute = null;
    _clock?.cancel();
    r.removeListener(_redraw);
    Voice.i.removeListener(_redraw);
    Voice.i.stopListening(cancel: true);
    Voice.i.hush();
    _hangUp();
    _wave.dispose();
    _mouth.dispose();
    super.dispose();
  }

  void _redraw() {
    if (mounted) setState(() {});
  }

  /// Its mouth while it speaks: open and shut the way talking looks, not a steady beat.
  void _talk() {
    if (_p != _P.speaking) {
      if (_mouth.value != 0) _mouth.value = 0;
      return;
    }
    final live = _live;
    if (live != null) {
      // its real voice moves its mouth
      _mouth.value = (_mouth.value + ((.1 + live.level * .9) - _mouth.value) * .4).clamp(0.0, 1.0);
      return;
    }
    final t = _watch.elapsedMilliseconds / 1000;
    _mouth.value = (.18 + .82 * (math.sin(t * 19.5) * math.sin(t * 7.3 + 1) * .5 + .5) * (math.sin(t * 3.1) * .25 + .75)).clamp(0.0, 1.0);
  }

  void _set(_P p) {
    if (!mounted || _over) return;
    setState(() => _p = p);
  }

  bool _is(int turn) => !_over && mounted && turn == _turn;

  // ---- ringing ----

  Future<void> _ring() async {
    final turn = ++_turn;
    _set(_P.ringing);
    final rang = Stopwatch()..start();
    unawaited(() async {
      // two rings under the finger
      for (var i = 0; i < 2 && _is(turn) && _p == _P.ringing; i++) {
        Tap.mid();
        await Future<void>.delayed(const Duration(milliseconds: 160));
        Tap.light();
        await Future<void>.delayed(const Duration(milliseconds: 900));
      }
    }());
    try {
      await r.refresh().timeout(const Duration(seconds: 12));
    } catch (_) {}
    final left = 1900 - rang.elapsedMilliseconds;
    if (left > 0) await Future<void>.delayed(Duration(milliseconds: left));
    if (!_is(turn)) return;
    if (r.host == null || !r.online) {
      _note = r.host == null ? t('No computer of yours has {} yet.', r.name) : t('{} can\'t pick up: {} is off.', r.name, r.host!.name);
      Tap.heavy();
      return _set(_P.failed);
    }
    // the real voice first: it rings until that is connected
    if (LiveVoice.provider != null && await _goLive(turn)) return;
    if (!_is(turn)) return;
    // it picked up
    Tap.heavy();
    Native.awake(true);
    _since = DateTime.now();
    _clock = Timer.periodic(const Duration(seconds: 1), (_) => _redraw());
    if (mounted && _why != null) {
      toast(context, t('No live voice this time: {}', _why!), icon: LucideIcons.audioLines);
    } else if (mounted && LiveVoice.provider == null && !Settings.i.flag('live.hinted')) {
      // once: how to get the real voice
      Settings.i.put('live.hinted', true, quiet: true);
      toast(context, t('For a live voice, sign in to ChatGPT (chat) in You → Models.'), icon: LucideIcons.audioLines);
    }
    _after = r.lastId;
    setState(() => _hop++);
    final hello = t('Hello! I\'m here.');
    _answer = hello;
    _set(_P.speaking);
    await Voice.i.speak('call', hello);
    if (!_is(turn)) return;
    _listen();
  }

  // ---- the real voice ----

  /// The call with a real speech-to-speech model: ChatGPT's live voice, speaking as it. It rings until that is
  /// connected. False when this call goes on with the phone's own voice instead ([_why] says why).
  Future<bool> _goLive(int turn) async {
    final live = LiveVoice(onState: _liveState, onLine: _liveLine, onEnd: _liveEnd);
    _live = live; // a hang-up while it connects closes it
    try {
      // the phone hears of the call first, so it can go on behind other apps
      await CallLine.ringing(r.name);
      if (!_is(turn)) {
        CallLine.end();
        return true;
      }
      await r.keepCall();
      final brief = await r.callBrief().timeout(const Duration(seconds: 25));
      if (!_is(turn)) return true;
      await live.start(brief).timeout(const Duration(seconds: 50));
    } catch (e) {
      unawaited(live.end());
      if (_live == live) _live = null;
      if (!_is(turn)) return true;
      if (e is LimitError && _moves < 4) {
        // this account's voice time is used up: the next account picks up the same call
        final next = await Settings.i.switchAccount(LiveVoice.provider?.id ?? '', restSeconds: e.restSeconds);
        if (next != null && _is(turn)) {
          _moves++;
          if (mounted) toast(context, t('{} reached its limit. Now using {}.', 'ChatGPT', next), icon: LucideIcons.refreshCw);
          return _goLive(turn);
        }
      }
      _why = e is AiError ? e.message : (e is ApiError ? e.message : (e is TimeoutException ? t('ChatGPT didn\'t answer in time.') : null));
      CallLine.end(); // the phone's own voice carries the call: that one lives on the screen
      return false;
    }
    if (!_is(turn) || _live != live) {
      unawaited(live.end());
      return true;
    }
    // it picked up
    Tap.heavy();
    Native.awake(true);
    CallLine.pickedUp();
    _since ??= DateTime.now();
    _clock ??= Timer.periodic(const Duration(seconds: 1), (_) => _redraw());
    _after = r.lastId;
    _note = null;
    _muted = false;
    setState(() => _hop++);
    _liveState();
    if (_benchSays.isNotEmpty && !_benchSaid) {
      // the bench has no voice: these words are "heard" and handed over once, so the hand-off can be watched on an emulator
      _benchSaid = true;
      unawaited(() async {
        await Future<void>.delayed(const Duration(milliseconds: 2600));
        _liveLine('user', 'bench-1', _benchSays, true);
        await Future<void>.delayed(const Duration(milliseconds: 1400));
        _liveLine('agent', 'bench-2', isRtl(_benchSays) ? 'حاضر، ثواني وأقولك.' : 'On it, one moment.', true);
      }());
    }
    return true;
  }

  void _liveState() {
    final live = _live;
    if (live == null || _over || !mounted || _since == null || live.state == LiveState.connecting || live.state == LiveState.over) return;
    setState(() {
      _muted = live.muted;
      _p = live.muted
          ? _P.held
          : switch (live.state) {
              LiveState.speaking => _P.speaking,
              LiveState.thinking => _P.thinking,
              _ => _P.listening,
            };
      if (_p == _P.speaking) _fresh = false;
    });
  }

  /// "On it" in its own words: the voice hands what I asked to the agent itself.
  static bool _handsOver(String said) {
    final s = said.replaceAll(RegExp('[\u064B-\u0652\u0640]'), '').replaceFirst(RegExp(r'''^[\s"'«“‘(\[-]+'''), '').toLowerCase();
    return s.startsWith('حاضر') || s.startsWith('on it');
  }

  void _liveLine(String who, String id, String text, bool done) {
    if (_over || !mounted) return;
    _note = null;
    if (who == 'user') {
      // what I said before this one got no answer: it is kept as it is
      if (_mine != null && _mine != text) r.callSaid('user', _mine!);
      _mine = text;
      _said = text;
      _lastWho = 1;
      if (_handNext) {
        _handNext = false;
        unawaited(_handOff());
      }
    } else {
      _answer = text;
      _lastWho = 2;
      if (done) {
        if (_handsOver(text)) {
          _mine == null ? _handNext = true : unawaited(_handOff());
        } else {
          if (_mine != null) r.callSaid('user', _mine!);
          _mine = null;
          r.callSaid('agent', text);
        }
      }
    }
    setState(() {});
  }

  /// What I asked goes to the agent as a message said on the call; its answer goes back into the call as a result,
  /// and the voice tells it the next time it speaks.
  Future<void> _handOff() async {
    final ask = _mine;
    if (ask == null) return;
    _mine = null;
    Tap.light();
    if (_task) {
      // it is already on something: this joins it
      unawaited(r.send(ask, voice: true).catchError((_) {}));
      return;
    }
    final job = ++_job;
    setState(() {
      _task = true;
      _fresh = false;
    });
    bool mine() => !_over && mounted && job == _job;
    String result;
    try {
      await r.keepCall();
      final before = r.lastId;
      await r.send(ask, voice: true);
      final at = r.messages.lastIndexWhere((m) => m['role'] == 'user' && '${m['text'] ?? ''}'.trim() == ask.trim());
      final after = at >= 0 ? '${r.messages[at]['id']}' : before;
      var idle = 0, began = false;
      final since = DateTime.now();
      var asked = false;
      while (true) {
        if (!mine()) return;
        final busy = r.working || r.sending.isNotEmpty;
        if (r.state == 'waiting' && !asked) {
          // it asks something only the chat can answer (a choice, a yes or no to a step)
          asked = true;
          Tap.mid();
          unawaited(_live?.tell('[Result] ${r.name} needs my answer in the chat before it can go on. Tell me that in one sentence.').catchError((_) {}));
          setState(() => _note = t('{} needs your answer in the chat.', r.name));
        }
        if (busy) {
          began = true;
          idle = 0;
        } else if (++idle >= (began ? 4 : 30)) {
          break;
        }
        if (!began && DateTime.now().difference(since).inSeconds > 25) break;
        await Future<void>.delayed(const Duration(milliseconds: 300));
      }
      final all = r.messages;
      final from = after.isEmpty ? -1 : all.lastIndexWhere((m) => '${m['id']}' == after);
      final words = [
        for (final m in all.skip(from + 1))
          if (m['role'] == 'agent' && '${m['text'] ?? ''}'.trim().isNotEmpty) '${m['text']}'.trim(),
      ];
      final failed = all.isEmpty ? '' : '${all.last['error'] ?? ''}';
      result = words.isNotEmpty ? words.last : (failed.isNotEmpty ? failed : t('{} didn\'t answer. Say it again.', r.name));
    } catch (e) {
      if (!mine()) return;
      result = e is ApiError ? e.message : '$e';
    }
    if (!mine()) return;
    var plain = Voice.plain(result);
    if (plain.length > 1600) plain = '${plain.substring(0, 1600)}…';
    Tap.heavy();
    setState(() {
      _task = false;
      _answer = result;
      _lastWho = 2;
      _fresh = true;
      _note = null;
      _hop++;
    });
    try {
      await _live?.tell('[Result] $plain');
    } catch (_) {}
  }

  /// The live voice stopped by itself: the next account takes the call, or the connection is made again, or the
  /// phone's own voice carries on.
  Future<void> _liveEnd(LiveEnd why, String? note) async {
    if (_over || !mounted) return;
    final turn = ++_turn;
    _live = null;
    setState(() => _p = _P.ringing);
    if (why == LiveEnd.limit) {
      final next = _moves < 4 ? await Settings.i.switchAccount(LiveVoice.provider?.id ?? '', restSeconds: 3600) : null;
      if (!_is(turn) || !mounted) return;
      if (next != null) {
        _moves++;
        toast(context, t('{} reached its limit. Now using {}.', 'ChatGPT', next), icon: LucideIcons.refreshCw);
        if (await _goLive(turn)) return;
      }
    } else if (_drops++ < 3) {
      if (await _goLive(turn)) return;
    }
    if (!_is(turn)) return;
    _toClassic(turn, note ?? _why ?? (why == LiveEnd.limit ? t('ChatGPT\'s live voice is used up for now.') : null));
  }

  /// The call goes on with the phone's own voice.
  void _toClassic(int turn, String? why) {
    CallLine.end();
    _live = null;
    _task = false;
    _job++;
    _muted = false;
    _lastWho = 0;
    _after = r.lastId;
    _listen(note: why == null ? t('{} goes on with the phone\'s own voice.', r.name) : t('{} {} goes on with the phone\'s own voice.', why, r.name));
  }

  /// Another voice for it: chosen from the ones this ChatGPT account has; the call connects again with it.
  Future<void> _voices() async {
    final live = _live;
    if (live == null) return;
    final now = Settings.i.str('rafiq.voice');
    final picked = await sheet<String>(
      context,
      (c) => FutureBuilder<List<String>>(
        future: LiveVoice.voices(),
        builder: (c, snap) {
          final list = snap.data ?? const <String>[];
          if (snap.connectionState != ConnectionState.done) return const Padding(padding: EdgeInsets.all(40), child: Center(child: Pulse(size: 22)));
          if (list.isEmpty) return Padding(padding: const EdgeInsets.all(28), child: Text(t('ChatGPT listed no voices for this account.'), textAlign: TextAlign.center, style: T.body.copyWith(color: c.p.text2)));
          final ink = rafiqInk(rafiqAccent(r.look), c.p);
          return ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 22),
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(6, 0, 6, 14),
                child: Text(t('The voices of your ChatGPT account. The call connects again with the one you pick.'), style: T.small.copyWith(color: c.p.text2, height: 1.4)),
              ),
              Wrap(
                spacing: 10,
                runSpacing: 10,
                children: [
                  for (final (i, v) in list.indexed)
                    Builder(
                      builder: (c) {
                        final on = v == now || (now.isEmpty && i == 0);
                        return Press(
                          onTap: () => Navigator.of(c).pop(v),
                          scale: .95,
                          child: AnimatedContainer(
                            duration: med,
                            padding: const EdgeInsets.fromLTRB(13, 11, 15, 11),
                            decoration: BoxDecoration(
                              color: on ? ink.withValues(alpha: c.p.dark ? .18 : .12) : c.p.fill2,
                              borderRadius: BorderRadius.circular(16),
                              border: Border.all(color: on ? ink.withValues(alpha: .55) : c.p.line),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(on ? LucideIcons.audioLines : LucideIcons.audioWaveform, size: 17, color: on ? ink : c.p.text3),
                                const SizedBox(width: 9),
                                Text('${v[0].toUpperCase()}${v.substring(1)}', style: T.body.copyWith(color: on ? ink : c.p.text, fontWeight: on ? FontWeight.w600 : FontWeight.w500)),
                              ],
                            ),
                          ),
                        );
                      },
                    ),
                ],
              ),
            ],
          );
        },
      ),
      title: t('{}\'s voice', r.name),
    );
    if (picked == null || picked == now || _over || !mounted || _live != live) return;
    Settings.i.put('rafiq.voice', picked);
    final turn = ++_turn;
    _live = null;
    unawaited(live.end());
    setState(() => _p = _P.ringing);
    if (await _goLive(turn)) return;
    if (_is(turn)) _toClassic(turn, _why);
  }

  // ---- your turn ----

  Future<void> _listen({String? note}) async {
    if (_over || !mounted) return;
    _note = note;
    if (_muted || _needsYou) return _set(_P.held);
    final turn = ++_turn;
    _said = '';
    _opened = DateTime.now();
    _set(_P.listening);
    if (_benchSays.isNotEmpty && !_benchSaid) {
      // the bench has no microphone: these words are "heard" once, so the whole call can be watched on an emulator
      _benchSaid = true;
      await Future<void>.delayed(const Duration(milliseconds: 1400));
      if (_is(turn)) setState(() => _said = _benchSays);
      await Future<void>.delayed(const Duration(milliseconds: 1200));
      return _heard(_benchSays, turn);
    }
    final ok = await Voice.i.listen(onText: (s) => _said = s, onDone: (s) => _heard(s, turn), pause: const Duration(milliseconds: 1800));
    if (!ok && _is(turn)) {
      _note = Voice.i.error;
      _muted = true;
      _set(_P.held);
    }
  }

  Future<void> _heard(String text, int turn) async {
    if (!_is(turn) || _p != _P.listening) return;
    text = text.trim();
    if (text.isEmpty) {
      if (Voice.i.error != null) {
        _note = t('The microphone stopped. Tap it to go on.');
        _muted = true;
        return _set(_P.held);
      }
      // a microphone that closes the moment it opens is not listening at all
      final blink = DateTime.now().difference(_opened).inMilliseconds < 900;
      if (blink ? ++_blinks < 4 : ++_silent < 8) {
        // a pause in a call is ordinary: the phone gives up on silence early, so open the microphone again
        if (!blink) _blinks = 0;
        await Future<void>.delayed(Duration(milliseconds: blink ? 900 : 750)); // the phone's "nothing was said" trails its ending by half a second
        if (_is(turn) && _p == _P.listening) return _listen();
        return;
      }
      _silent = 0;
      _note = blink ? t('The microphone stopped. Tap it to go on.') : t('Still there? Tap the microphone to go on.');
      _blinks = 0;
      _muted = true;
      return _set(_P.held);
    }
    _silent = 0;
    _blinks = 0;
    _said = text;
    _answer = '';
    _set(_P.thinking);
    Tap.light();
    try {
      await r.send(text, voice: true);
    } catch (e) {
      if (!_is(turn)) return;
      _note = e is ApiError ? e.message : '$e';
      _muted = true;
      return _set(_P.held);
    }
    if (!_is(turn)) return;
    // its words from here on are the answer
    final mine = r.messages.lastIndexWhere((m) => m['role'] == 'user' && '${m['text'] ?? ''}'.trim() == text);
    if (mine >= 0) _after = '${r.messages[mine]['id']}';
    await _answerOut(turn);
  }

  // ---- its turn ----

  /// What it has said since my words that was not read aloud yet: (message id, the new part).
  (String, String)? _next() {
    final all = r.messages;
    final at = _after.isEmpty ? -1 : all.lastIndexWhere((m) => '${m['id']}' == _after);
    for (final m in all.skip(at + 1)) {
      if (m['role'] != 'agent') continue;
      final id = '${m['id']}', text = '${m['text'] ?? ''}'.trim();
      if (text.isEmpty) continue;
      if (m['live'] == true) {
        // still being written: its words count once it has moved on to doing something and they have stopped changing
        if ((m['steps'] as List? ?? const []).isEmpty) continue;
        final was = _still[id];
        if (was == null || was.$1 != text) {
          _still[id] = (text, DateTime.now());
          continue;
        }
        if (DateTime.now().difference(was.$2).inMilliseconds < 1500) continue;
      }
      final done = _read[id] ?? '';
      if (text == done) continue;
      final fresh = done.isNotEmpty && text.startsWith(done) ? text.substring(done.length).trim() : text;
      _read[id] = text;
      if (fresh.isNotEmpty) return (id, fresh);
    }
    return null;
  }

  /// Reads its answer aloud as it comes (a quick "on it" first, the result when it is done), then hands the call back.
  Future<void> _answerOut(int turn) async {
    var idle = 0, spoke = false;
    final began = DateTime.now();
    while (_is(turn)) {
      final next = _next();
      if (next != null) {
        spoke = true;
        idle = 0;
        _answer = next.$2;
        _set(_P.speaking);
        setState(() => _hop++);
        await Voice.i.speak('call', next.$2);
        if (!_is(turn)) return;
        if (r.working || r.sending.isNotEmpty) _set(_P.thinking);
        continue;
      }
      if (r.state == 'waiting') {
        // it asks something only the chat can answer (a choice, a yes or no to a step)
        _needsYou = true;
        _note = t('{} needs your answer in the chat.', r.name);
        _set(_P.held);
        Tap.mid();
        await Voice.i.speak('call', _note!);
        return;
      }
      final busy = r.working || r.sending.isNotEmpty;
      if (!busy && ++idle >= (spoke ? 3 : 8)) break; // done; a little longer when nothing came yet (the turn is just starting)
      if (busy) idle = 0;
      if (_p != _P.thinking) _set(_P.thinking);
      await Future<void>.delayed(const Duration(milliseconds: 280));
      if (!spoke && !busy && DateTime.now().difference(began).inSeconds > 20) break;
    }
    if (!_is(turn)) return;
    if (spoke) return _listen();
    final last = r.messages.isEmpty ? const <String, dynamic>{} : r.messages.last;
    final why = '${last['error'] ?? ''}';
    _listen(note: why.isEmpty ? t('{} didn\'t answer. Say it again.', r.name) : why);
  }

  // ---- the buttons ----

  void _mute() {
    Tap.tick();
    if (_p == _P.ringing || _p == _P.failed) return;
    if (_live != null) return _live!.mute(!_live!.muted);
    if (_needsYou) return;
    setState(() => _muted = !_muted);
    if (_muted) {
      if (_p == _P.listening) {
        _turn++;
        Voice.i.stopListening(cancel: true);
        _set(_P.held);
      }
    } else if (_p == _P.held) {
      _silent = 0;
      _listen();
    }
  }

  /// The button on the right: send now, stop it, or skip what it is saying.
  Future<void> _act() async {
    Tap.mid();
    final live = _live;
    if (live != null) {
      if (!_task) return live.loud(!live.speaker);
      // stop what it is doing
      _job++;
      setState(() => _task = false);
      unawaited(r.stop().catchError((_) {}));
      unawaited(live.tell('[Result] I stopped it before it was done.').catchError((_) {}));
      return;
    }
    switch (_p) {
      case _P.listening:
        _silent = 9;
        if (_said.trim().isEmpty) {
          // nothing said yet: close the microphone
          _mute();
        } else {
          await Voice.i.stopListening();
        }
      case _P.thinking:
        _turn++;
        unawaited(r.stop().catchError((_) {}));
        _listen(note: t('Stopped.'));
      case _P.speaking:
        await _skip();
      case _P.held:
        if (_needsYou) return _end();
        _muted = false;
        _silent = 0;
        _listen();
      case _P.ringing || _P.failed:
        break;
    }
  }

  /// Cuts in on what it is saying: the rest of it stays in the chat.
  Future<void> _skip() async {
    if (_p != _P.speaking || _live != null) return; // the live voice is cut in on by talking
    final turn = ++_turn;
    for (final m in r.messages) {
      if (m['role'] == 'agent' && m['live'] != true) _read['${m['id']}'] = '${m['text'] ?? ''}'.trim();
    }
    await Voice.i.hush();
    if (!_is(turn)) return;
    if (r.working || r.sending.isNotEmpty) {
      _set(_P.thinking);
      return _answerOut(turn);
    }
    _listen();
  }

  void _end() {
    if (_over) return;
    Tap.heavy();
    _over = true;
    Voice.i.stopListening(cancel: true);
    Voice.i.hush();
    _hangUp();
    final took = _since == null ? null : DateTime.now().difference(_since!);
    if (took != null && took.inSeconds >= 3) toast(context, t('Call ended · {}', _clockText(took)), icon: LucideIcons.phoneOff);
    Navigator.of(context).pop(); // not maybePop: the page itself holds the back button, to hang up first
  }

  /// The live voice is let go and what was said last is kept.
  void _hangUp() {
    Native.awake(false);
    CallLine.end();
    final live = _live;
    _live = null;
    if (live != null) unawaited(live.end());
    if (_mine != null) r.callSaid('user', _mine!);
    _mine = null;
    unawaited(r.keepCall());
  }

  static String _clockText(Duration d) {
    final m = d.inMinutes, s = d.inSeconds % 60;
    return '${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final look = r.look;
    final accent = rafiqAccent(look);
    final ink = rafiqInk(accent, p);
    final size = MediaQuery.sizeOf(context);
    final short = size.height < 700;
    final face = short ? 150.0 : 190.0;
    final ring = math.min(size.width - 24, short ? 300.0 : 372.0);
    final live = _since != null;
    final real = _live != null && live; // the real voice carries the call
    final status = switch (_p) {
      _P.ringing => live ? t('Reconnecting…') : t('Calling…'),
      _P.failed => t('No answer'),
      _P.listening => t('Listening'),
      _P.thinking => r.doing.isEmpty ? t('Thinking') : stepWords(r.doing),
      _P.speaking => t('Speaking'),
      _P.held => _needsYou ? t('Waiting for you') : t('Muted'),
    };
    // whose words are on the screen: a line about the call (0), yours (1) or its own (2)
    final who = real
        ? (_note != null ? 0 : (_lastWho == 0 ? 1 : _lastWho))
        : _note != null && (_p == _P.held || _p == _P.failed || (_p == _P.listening && _said.isEmpty))
        ? 0
        : (_p == _P.listening || (_p == _P.thinking && _answer.isEmpty) ? 1 : 2);
    final words = switch (who) {
      0 => _note!,
      1 => _said,
      _ => Voice.plain(_answer),
    };
    final hint = real
        ? (_task
              ? (r.doing.isEmpty ? t('{} is on it…', r.name) : '${stepWords(r.doing)}…')
              : (_fresh
                    ? t('Say anything and {} tells you', r.name)
                    : switch (_p) {
                        _P.listening => words.isEmpty ? t('Say something…') : '',
                        _P.speaking => t('Just talk to cut in'),
                        _ => '',
                      }))
        : switch (_p) {
            _P.listening => _said.isEmpty ? t('Say something…') : '',
            _P.speaking => t('Tap {} to cut in', r.name),
            _ => '',
          };
    return PopScope(
      canPop: _over,
      onPopInvokedWithResult: (did, _) {
        if (!did) _end();
      },
      child: Look(
        pal: p.withAccent(ink),
        child: Scaffold(
          backgroundColor: p.bg,
          body: Stack(
            fit: StackFit.expand,
            children: [
              // its light fills the room, brighter while someone speaks
              RepaintBoundary(
                child: AnimatedBuilder(
                  animation: _wave,
                  builder: (_, _) {
                    final loud = _p == _P.listening ? (_live?.mic ?? Voice.i.level) : (_p == _P.speaking ? _mouth.value * .7 : 0.0);
                    final beat = math.sin(_wave.value * math.pi * 2) * .5 + .5;
                    return DecoratedBox(
                      decoration: BoxDecoration(
                        gradient: RadialGradient(
                          center: const Alignment(0, -.32),
                          radius: 1.05 + .1 * beat + .25 * loud,
                          colors: [accent.withValues(alpha: (p.dark ? .30 : .24) + .14 * loud), accent.withValues(alpha: p.dark ? .07 : .05), accent.withValues(alpha: 0)],
                          stops: const [0, .55, 1],
                        ),
                      ),
                    );
                  },
                ),
              ),
              SafeArea(
                child: Column(
                  children: [
                    const SizedBox(height: 18),
                    Text(r.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.title.copyWith(color: p.text)),
                    // the real voice: its own sign, which opens the choice of voices
                    AnimatedSize(
                      duration: med,
                      curve: Curves.easeOutCubic,
                      child: real
                          ? Padding(
                              padding: const EdgeInsets.only(top: 8),
                              child: _LivePill(wave: _wave, level: () => _p == _P.speaking ? _mouth.value : (_p == _P.listening ? _live?.mic ?? 0 : 0), color: ink, onTap: _voices),
                            )
                          : const SizedBox(width: double.infinity),
                    ),
                    const SizedBox(height: 6),
                    SizedBox(
                      height: 22,
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          if (live) ...[
                            Text(_clockText(DateTime.now().difference(_since!)), style: T.label.copyWith(color: p.text2, fontFeatures: const [FontFeature.tabularFigures()])),
                            Padding(padding: const EdgeInsets.symmetric(horizontal: 8), child: Dot(_p == _P.held ? p.text3 : ink, size: 5)),
                          ],
                          Swap(
                            child: _p == _P.ringing || _p == _P.thinking
                                ? Shine(status, key: ValueKey(status), style: T.label.copyWith(color: p.text2))
                                : Text(status, key: ValueKey(status), style: T.label.copyWith(color: _p == _P.failed ? p.bad : p.text2)),
                          ),
                        ],
                      ),
                    ),
                    Expanded(
                      flex: 6,
                      child: Center(
                        child: SizedBox(
                          width: ring,
                          height: ring,
                          child: Stack(
                            alignment: Alignment.center,
                            clipBehavior: Clip.none,
                            children: [
                              Positioned.fill(
                                child: IgnorePointer(
                                  child: Opacity(
                                    opacity: .5,
                                    child: Center(child: OutlineName(r.name, color: accent.withValues(alpha: p.dark ? .5 : .7), size: 150)),
                                  ),
                                ),
                              ),
                              Positioned.fill(
                                child: RepaintBoundary(
                                  child: CustomPaint(painter: _Rings(_wave, _watch, _p, () => _live?.mic ?? Voice.i.level, _mouth, accent, face / 2)),
                                ),
                              ),
                              Press(
                                onTap: _p == _P.speaking && !real ? _skip : null,
                                scale: .95,
                                dim: false,
                                child: RafiqFace(
                                  look,
                                  size: face,
                                  state: switch (_p) {
                                    _P.failed => 'asleep',
                                    _P.thinking => 'working',
                                    _ => 'awake',
                                  },
                                  joy: _hop,
                                  talk: _mouth,
                                  touch: _p != _P.speaking && _p != _P.failed,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                    Expanded(
                      flex: 4,
                      child: Column(
                        children: [
                          SizedBox(
                            height: 24,
                            child: Swap(
                              child: Text(
                                words.isEmpty || who == 0 ? '' : (who == 1 ? t('You') : (real && _fresh ? t('{} · result', r.name) : r.name)).toUpperCase(),
                                key: ValueKey(words.isEmpty ? 0 : (real && _fresh ? 3 : who)),
                                style: T.tiny.copyWith(color: who == 1 ? p.text3 : ink, letterSpacing: 1.4, fontWeight: FontWeight.w700),
                              ),
                            ),
                          ),
                          Expanded(
                            child: SingleChildScrollView(
                              reverse: words.length > 150,
                              padding: const EdgeInsets.symmetric(horizontal: 28),
                              child: AnimatedSwitcher(
                                duration: med,
                                child: Text(
                                  words.isEmpty ? hint : words,
                                  key: ValueKey(words.isEmpty ? 'hint$hint' : (who == 1 ? 'me' : 'it$who${words.hashCode}')),
                                  textAlign: TextAlign.center,
                                  textDirection: isRtl(words.isEmpty ? hint : words) ? TextDirection.rtl : TextDirection.ltr,
                                  style: T.h1.copyWith(
                                    color: words.isEmpty ? p.text3 : (who == 0 ? p.text2 : p.text),
                                    fontWeight: words.isEmpty ? FontWeight.w400 : FontWeight.w500,
                                    height: 1.45,
                                  ),
                                ),
                              ),
                            ),
                          ),
                          SizedBox(
                            height: 22,
                            child: Swap(
                              child: Text(words.isEmpty ? '' : hint, key: ValueKey(words.isEmpty ? '' : hint), style: T.small.copyWith(color: p.text3)),
                            ),
                          ),
                        ],
                      ),
                    ),
                    Padding(
                      padding: EdgeInsets.fromLTRB(24, 10, 24, short ? 14 : 26),
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        crossAxisAlignment: CrossAxisAlignment.center,
                        children: [
                          _Side(
                            show: live && !_needsYou,
                            icon: _muted ? LucideIcons.micOff : LucideIcons.mic,
                            label: _muted ? t('Unmute') : t('Mute'),
                            on: _muted,
                            onTap: _mute,
                          ),
                          const SizedBox(width: 26),
                          Press(
                            onTap: _end,
                            scale: .9,
                            label: t('End the call'),
                            child: Container(
                              width: 76,
                              height: 76,
                              decoration: BoxDecoration(
                                color: const Color(0xFFE5484D),
                                shape: BoxShape.circle,
                                boxShadow: [BoxShadow(color: const Color(0xFFE5484D).withValues(alpha: .45), blurRadius: 26, offset: const Offset(0, 8))],
                              ),
                              child: const Icon(LucideIcons.phoneOff, color: Colors.white, size: 30),
                            ),
                          ),
                          const SizedBox(width: 26),
                          if (real)
                            _Side(
                              show: _p != _P.ringing,
                              icon: _task ? LucideIcons.square : (_live!.speaker ? LucideIcons.volume2 : LucideIcons.ear),
                              label: _task ? t('Stop') : (_live!.speaker ? t('Speaker') : t('Earpiece')),
                              on: !_task && _live!.speaker,
                              onTap: _act,
                            )
                          else
                          _Side(
                            show: live && _p != _P.failed && !(_p == _P.held && !_needsYou) && !(_p == _P.listening && _said.trim().isEmpty),
                            icon: switch (_p) {
                              _P.listening => LucideIcons.arrowUp,
                              _P.thinking => LucideIcons.square,
                              _P.speaking => LucideIcons.skipForward,
                              _ => LucideIcons.messageCircle,
                            },
                            label: switch (_p) {
                              _P.listening => t('Send'),
                              _P.thinking => t('Stop'),
                              _P.speaking => t('Skip'),
                              _ => t('Chat'),
                            },
                            accent: _p == _P.listening && _said.trim().isNotEmpty || _needsYou ? accent : null,
                            onTap: _act,
                          ),
                        ],
                      ),
                    ),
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

/// The sign of the real voice under its name: bars that move with whoever is speaking. A tap opens the voices.
class _LivePill extends StatelessWidget {
  const _LivePill({required this.wave, required this.level, required this.color, required this.onTap});
  final Animation<double> wave;
  final double Function() level;
  final Color color;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      scale: .94,
      label: t('Live voice'),
      child: Container(
        padding: const EdgeInsets.fromLTRB(11, 6, 12, 6),
        decoration: BoxDecoration(color: color.withValues(alpha: p.dark ? .16 : .12), borderRadius: BorderRadius.circular(99), border: Border.all(color: color.withValues(alpha: .28))),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            RepaintBoundary(
              child: SizedBox(
                width: 18,
                height: 14,
                child: AnimatedBuilder(
                  animation: wave,
                  builder: (_, _) {
                    final v = level().clamp(0.0, 1.0), a = wave.value * math.pi * 2;
                    return Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        for (var i = 0; i < 4; i++)
                          Container(
                            width: 3,
                            height: 4 + 10 * ((.18 + .82 * v) * (math.sin(a * (3 + i) + i * 1.7) * .5 + .5)).clamp(0.0, 1.0),
                            decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(2)),
                          ),
                      ],
                    );
                  },
                ),
              ),
            ),
            const SizedBox(width: 8),
            Text(t('Live voice'), style: T.tiny.copyWith(color: color, fontWeight: FontWeight.w700, letterSpacing: .4)),
            const SizedBox(width: 4),
            Icon(LucideIcons.chevronDown, size: 13, color: color.withValues(alpha: .8)),
          ],
        ),
      ),
    );
  }
}

/// A round button beside the red one, with its word under it.
class _Side extends StatelessWidget {
  const _Side({required this.show, required this.icon, required this.label, required this.onTap, this.on = false, this.accent});
  final bool show, on;
  final IconData icon;
  final String label;
  final Color? accent;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final fill = accent ?? (on ? p.inv : p.fill2);
    final fg = accent != null ? onRafiq(accent!) : (on ? p.onInv : p.text);
    return AnimatedOpacity(
      duration: med,
      opacity: show ? 1 : 0,
      child: IgnorePointer(
        ignoring: !show,
        child: SizedBox(
          width: 76,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Press(
                onTap: onTap,
                scale: .88,
                label: label,
                haptic: false,
                child: AnimatedContainer(
                  duration: med,
                  width: 58,
                  height: 58,
                  decoration: BoxDecoration(color: fill, shape: BoxShape.circle),
                  child: Swap(child: Icon(icon, key: ValueKey(icon), size: 23, color: fg)),
                ),
              ),
              const SizedBox(height: 7),
              Swap(child: Text(label, key: ValueKey(label), maxLines: 1, style: T.tiny.copyWith(color: p.text2))),
            ],
          ),
        ),
      ),
    );
  }
}

/// What moves around it: rings going out while it rings and while it speaks, a soft shape that swells with your
/// voice while it listens, three lights going round while it thinks.
class _Rings extends CustomPainter {
  _Rings(this.wave, this.watch, this.phase, this.level, this.mouth, this.color, this.inner) : super(repaint: Listenable.merge([wave, mouth]));
  final Animation<double> wave;
  final Stopwatch watch;
  final _P phase;
  final double Function() level;
  final ValueListenable<double> mouth;
  final Color color;
  final double inner; // where its body ends

  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero);
    final outer = size.width / 2;
    final t = watch.elapsedMilliseconds / 1000;
    final stroke = Paint()
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round;
    switch (phase) {
      case _P.ringing || _P.speaking:
        // rings leaving it, one after another
        final speed = phase == _P.ringing ? .55 : .42;
        final push = phase == _P.speaking ? mouth.value : 0.0;
        for (var i = 0; i < 4; i++) {
          final k = (t * speed + i / 4) % 1;
          final r = inner * .92 + (outer - inner * .92) * Curves.easeOut.transform(k);
          canvas.drawCircle(
            c,
            r + push * 5,
            stroke
              ..strokeWidth = 2.6 - 1.6 * k + push * 1.4
              ..color = color.withValues(alpha: (1 - k) * (phase == _P.ringing ? .55 : .34 + .3 * push)),
          );
        }
      case _P.listening:
        // a soft shape around it that swells and ripples with the voice
        final v = level().clamp(0.0, 1.0);
        for (var layer = 0; layer < 3; layer++) {
          final base = inner * (1.1 + layer * .16) + v * (16 + layer * 12);
          final path = Path();
          const n = 72;
          for (var i = 0; i <= n; i++) {
            final a = i / n * math.pi * 2;
            final wob = math.sin(a * 3 + t * (1.6 + layer * .5)) * (2.5 + v * 12) + math.sin(a * 5 - t * 2.3 + layer) * (1.5 + v * 7);
            final r = base + wob;
            final pt = c + Offset(math.cos(a), math.sin(a)) * r;
            i == 0 ? path.moveTo(pt.dx, pt.dy) : path.lineTo(pt.dx, pt.dy);
          }
          path.close();
          if (layer == 0) canvas.drawPath(path, Paint()..color = color.withValues(alpha: .07 + .1 * v));
          canvas.drawPath(
            path,
            stroke
              ..strokeWidth = 2.2 - layer * .5
              ..color = color.withValues(alpha: (.62 - layer * .2) * (.55 + .45 * v)),
          );
        }
      case _P.thinking:
        // three lights going round it, each with a tail
        canvas.drawCircle(
          c,
          inner * 1.26,
          stroke
            ..strokeWidth = 1
            ..color = color.withValues(alpha: .16),
        );
        for (var i = 0; i < 3; i++) {
          final a0 = t * 2.1 + i * math.pi * 2 / 3;
          for (var s = 0; s < 14; s++) {
            final a = a0 - s * .06;
            final pt = c + Offset(math.cos(a), math.sin(a)) * inner * 1.26;
            canvas.drawCircle(pt, 5.2 * (1 - s / 14), Paint()..color = color.withValues(alpha: .9 * (1 - s / 14)));
          }
        }
      case _P.held || _P.failed:
        canvas.drawCircle(
          c,
          inner * 1.22,
          stroke
            ..strokeWidth = 1.4
            ..color = color.withValues(alpha: phase == _P.failed ? .12 : .24),
        );
    }
  }

  @override
  bool shouldRepaint(_Rings o) => o.phase != phase || o.color != color || o.inner != inner;
}

/// The app's own navigator, so his ring can open the call from wherever the user is (AFH 1.82).
final appNav = GlobalKey<NavigatorState>();

/// He is calling: a card drops in over whatever is open, his face shaking a little, with Decline and Answer. It goes
/// away on its own when he stops ringing (three minutes).
class RafiqRingHost extends StatefulWidget {
  const RafiqRingHost({super.key});
  @override
  State<RafiqRingHost> createState() => _RafiqRingHostState();
}

class _RafiqRingHostState extends State<RafiqRingHost> with SingleTickerProviderStateMixin {
  late final AnimationController _shake = AnimationController(vsync: this, duration: const Duration(milliseconds: 1600));
  Timer? _gone;

  @override
  void initState() {
    super.initState();
    Rafiq.i.ring.addListener(_changed);
  }

  @override
  void dispose() {
    Rafiq.i.ring.removeListener(_changed);
    _gone?.cancel();
    _shake.dispose();
    super.dispose();
  }

  void _changed() {
    final c = Rafiq.i.ring.value;
    _gone?.cancel();
    if (c != null) {
      Tap.heavy();
      if (!calmOf(context)) _shake.repeat();
      final at = ((c['at'] as num?)?.toDouble() ?? 0) * 1000;
      final left = 180000 - (DateTime.now().millisecondsSinceEpoch - at);
      _gone = Timer(Duration(milliseconds: left.clamp(5000, 180000).toInt()), () => Rafiq.i.ring.value = null);
    } else {
      _shake.stop();
    }
    if (mounted) setState(() {});
  }

  Future<void> _answer(bool yes) async {
    unawaited(Rafiq.i.answerRing(yes));
    final ctx = appNav.currentContext;
    if (yes && ctx != null && ctx.mounted) await callRafiq(ctx);
  }

  @override
  Widget build(BuildContext context) {
    final c = Rafiq.i.ring.value;
    final p = context.p;
    final top = MediaQuery.paddingOf(context).top;
    return Positioned(
      left: 12,
      right: 12,
      top: top + 8,
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 380),
        switchInCurve: Curves.easeOutBack,
        transitionBuilder: (child, a) => SlideTransition(position: Tween(begin: const Offset(0, -1.2), end: Offset.zero).animate(a), child: FadeTransition(opacity: a, child: child)),
        child: c == null
            ? const SizedBox.shrink()
            : Material(
                key: ValueKey(c['id']),
                color: Colors.transparent,
                child: Container(
                  padding: const EdgeInsetsDirectional.fromSTEB(12, 10, 10, 10),
                  decoration: BoxDecoration(
                    color: p.raised,
                    borderRadius: BorderRadius.circular(28),
                    border: Border.all(color: p.line),
                    boxShadow: [BoxShadow(color: Colors.black.withValues(alpha: .28), blurRadius: 40, offset: const Offset(0, 18))],
                  ),
                  child: Row(
                    children: [
                      AnimatedBuilder(
                        animation: _shake,
                        builder: (_, child) {
                          final v = _shake.value;
                          final turn = v < .6 ? math.sin(v / .6 * math.pi * 5) * .14 : 0.0;
                          return Transform.rotate(angle: turn, child: child);
                        },
                        child: RafiqFace(Rafiq.i.look, size: 52, floor: false, idle: true),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text(t('{} is calling', Rafiq.i.name), style: T.h3.copyWith(color: p.text)),
                            if ('${c['reason'] ?? ''}'.isNotEmpty)
                              Text('${c['reason']}', maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text2)),
                          ],
                        ),
                      ),
                      const SizedBox(width: 8),
                      _RingButton(color: p.bad, icon: Icons.call_end_rounded, label: t('Decline'), onTap: () => _answer(false)),
                      const SizedBox(width: 8),
                      _RingButton(color: p.good, icon: Icons.call_rounded, label: t('Answer'), onTap: () => _answer(true)),
                    ],
                  ),
                ),
              ),
      ),
    );
  }
}

class _RingButton extends StatelessWidget {
  const _RingButton({required this.color, required this.icon, required this.label, required this.onTap});
  final Color color;
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) => Press(
    onTap: onTap,
    label: label,
    child: Container(
      width: 48,
      height: 48,
      decoration: BoxDecoration(color: color, shape: BoxShape.circle),
      child: Icon(icon, color: Colors.white, size: 22),
    ),
  );
}
