// Speaking and listening: dictation into a message, reading a reply aloud, and the two together.
//
// Dictation records the microphone and has ChatGPT's own dictation (the one behind chatgpt.com's mic button) write it
// down, with this phone's "ChatGPT (chat)" sign-in: a free account works, in any language, Egyptian Arabic included.
// It only writes down what was said: it is not a model here and takes part in nothing else. Without that sign-in the
// phone's own recogniser listens, which hears far less well.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:http/http.dart' as http;
import 'package:http_parser/http_parser.dart';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';
import 'package:speech_to_text/speech_to_text.dart';

import 'ai.dart';
import 'l10n.dart';
import 'signin.dart';
import 'store.dart';

class Voice extends ChangeNotifier {
  Voice._();
  static final Voice i = Voice._();

  final _stt = SpeechToText();
  final _tts = FlutterTts();
  AudioRecorder? _rec;
  bool _sttReady = false, _ttsReady = false;

  bool listening = false;

  /// The recording is with ChatGPT, being written down.
  bool writing = false;
  bool get busy => listening || writing;
  String heard = '';
  double level = 0; // how loud, 0..1
  String? error;

  String? speaking; // id of what is being read aloud
  Completer<void>? _spoke;

  /// The signed-in ChatGPT (chat) that writes speech down, or null: then the phone's own recogniser listens.
  static Provider? get ears => providers.where((p) => p.login == 'chatgpt-web' && Settings.i.auth[p.id]?['type'] == 'chatgpt-web').firstOrNull;

  /// Starts listening; [onText] gets the words (as they come with the phone's recogniser, once at the end with
  /// ChatGPT's dictation), [onDone] the final ones. It ends by itself after [pause] of silence.
  Future<bool> listen({required void Function(String) onText, void Function(String)? onDone, Duration pause = const Duration(seconds: 3)}) async {
    await hush();
    error = null;
    _take++; // whatever was still being written down is no longer wanted
    writing = false;
    final p = ears;
    if (p != null) return _record(p, onText, onDone, pause);
    return _listenOs(onText: onText, onDone: onDone, pause: pause);
  }

  // ---- ChatGPT's dictation: record, then have it written down ----

  Provider? _ears;
  String? _file;
  StreamSubscription<Amplitude>? _amp;
  void Function(String)? _onText;
  DateTime _startAt = DateTime.now(), _spokeAt = DateTime.now();
  bool _said = false;
  double _floor = 0;
  int _take = 0;

  Future<bool> _record(Provider p, void Function(String) onText, void Function(String)? onDone, Duration pause) async {
    final rec = _rec ??= AudioRecorder();
    try {
      if (!await rec.hasPermission()) {
        error = t('AFH needs the microphone. Allow it in the phone\'s settings.');
        notifyListeners();
        return false;
      }
      if (await rec.isRecording()) await rec.cancel();
      final dir = await getTemporaryDirectory();
      _file = '${dir.path}/dictation-${DateTime.now().millisecondsSinceEpoch}.m4a';
      await rec.start(const RecordConfig(encoder: AudioEncoder.aacLc, bitRate: 64000, sampleRate: 44100, numChannels: 1, autoGain: true, noiseSuppress: true), path: _file!);
    } catch (e) {
      debugLog('record: $e');
      error = t('The microphone could not start. Try again.');
      notifyListeners();
      return false;
    }
    heard = '';
    listening = true;
    _ears = p;
    _onText = onText;
    _done = onDone;
    _said = false;
    _floor = 0;
    _startAt = _spokeAt = DateTime.now();
    notifyListeners();
    _amp = rec.onAmplitudeChanged(const Duration(milliseconds: 120)).listen((a) {
      if (!listening || _ears == null) return;
      // dBFS: around -50 in a quiet room, -30 and up while someone speaks. The room's own noise is the floor, so a
      // loud room does not count as speech; the floor creeps up slowly to follow a room that got louder.
      final db = a.current.isFinite ? a.current.clamp(-80.0, 0.0) : -80.0;
      _floor = _floor == 0 ? db : (db < _floor ? db : _floor + .04);
      level = ((db + 50) / 40).clamp(0.0, 1.0);
      final now = DateTime.now();
      if (db > _floor + 9 && db > -45) {
        _said = true;
        _spokeAt = now;
      }
      final quiet = now.difference(_said ? _spokeAt : _startAt);
      if ((_said && quiet >= pause) || (!_said && quiet >= const Duration(seconds: 8)) || now.difference(_startAt) >= const Duration(minutes: 2)) {
        _finish();
      } else {
        notifyListeners();
      }
    });
    return true;
  }

  Future<void> _finish({bool cancel = false, bool byUser = false}) async {
    final p = _ears;
    if (!listening || p == null) return;
    _ears = null;
    final mine = _take;
    unawaited(_amp?.cancel());
    _amp = null;
    final onText = _onText, done = _done;
    _onText = _done = null;
    final long = DateTime.now().difference(_startAt) > const Duration(milliseconds: 700);
    final worth = !cancel && long && (_said || byUser);
    listening = false;
    level = 0;
    writing = worth;
    notifyListeners();
    String? path;
    try {
      path = await _rec?.stop();
    } catch (_) {}
    path ??= _file;
    if (!worth || path == null) {
      _drop(path);
      if (!cancel) done?.call('');
      return;
    }
    var text = '';
    String? failed;
    try {
      final audio = await File(path).readAsBytes();
      if (audio.length > 1500) text = await _write(p, audio);
    } on AiError catch (e) {
      failed = e.message;
    } catch (e) {
      debugLog('dictation: $e');
      failed = t('Couldn\'t write that down. Check your connection.');
    }
    _drop(path);
    if (mine != _take) return; // closed, or listening again already
    error = failed;
    heard = text;
    if (text.isNotEmpty) onText?.call(text);
    writing = false;
    notifyListeners();
    done?.call(text);
  }

  static void _drop(String? path) {
    if (path == null) return;
    try {
      final f = File(path);
      if (f.existsSync()) f.deleteSync();
    } catch (_) {}
  }

  /// ChatGPT's own dictation with this phone's sign-in. It writes the recording down and does nothing else.
  static Future<String> _write(Provider p, Uint8List audio) async {
    Future<http.Response> go(bool force) async {
      final (base, h) = await signedRequest(p, force: force);
      final req = http.MultipartRequest('POST', Uri.parse('$base/backend-api/transcribe'))
        ..headers.addAll({...h, 'accept': '*/*'}..remove('content-type')) // the form sets its own
        ..files.add(http.MultipartFile.fromBytes('file', audio, filename: 'speech.m4a', contentType: MediaType('audio', 'mp4')));
      return http.Response.fromStream(await req.send().timeout(const Duration(seconds: 90)));
    }

    final http.Response r;
    try {
      var first = await go(false);
      if (first.statusCode == 401 || first.statusCode == 403) first = await go(true);
      r = first;
    } on AiError {
      rethrow;
    } on TimeoutException {
      throw AiError(t('ChatGPT took too long to write that down. Try again.'));
    } catch (_) {
      throw AiError(t('Couldn\'t reach ChatGPT to write that down. Check your connection.'));
    }
    if (r.statusCode == 401 || r.statusCode == 403) throw AiError(t('Sign in to ChatGPT again in You → Models: dictation uses it.'));
    if (r.statusCode == 429) throw AiError(t('ChatGPT\'s dictation is used up on this account for now. Try again in a while.'));
    if (r.statusCode >= 300) throw AiError(t('ChatGPT\'s dictation failed ({}).', r.statusCode));
    try {
      final d = jsonDecode(utf8.decode(r.bodyBytes));
      return d is Map ? '${d['text'] ?? ''}'.trim() : '';
    } catch (_) {
      return '';
    }
  }

  // ---- the phone's own recogniser: only when ChatGPT (chat) is not signed in ----

  Future<bool> _listenOs({required void Function(String) onText, void Function(String)? onDone, required Duration pause}) async {
    if (!_sttReady) {
      try {
        _sttReady = await _stt.initialize(
          onStatus: (s) {
            // the end of the session before this one can arrive after this one was asked for: only a session that
            // has really begun can end
            if (s == 'listening') _begun = true;
            if ((s == 'done' || s == 'notListening') && listening && _begun) _ended();
          },
          onError: (e) {
            final quiet = e.errorMsg == 'error_no_match' || e.errorMsg == 'error_speech_timeout';
            if (quiet && !_begun) return; // "nothing was said" from the session before this one
            if (!quiet) error = e.errorMsg;
            if (listening) _ended();
          },
        );
      } catch (_) {
        _sttReady = false;
      }
    }
    if (!_sttReady) {
      error = t('Speech isn\'t available on this phone. Check the microphone permission.');
      notifyListeners();
      return false;
    }
    if (_stt.isListening) {
      try {
        await _stt.stop();
      } catch (_) {}
    }
    heard = '';
    listening = true;
    _begun = false;
    _done = onDone;
    notifyListeners();
    final lang = Settings.i.str('voice.lang');
    // a phone that never says it began still gets its ending heard
    final mine = ++_session;
    Timer(const Duration(milliseconds: 1500), () {
      if (_session == mine) _begun = true;
    });
    await _stt.listen(
      onResult: (r) {
        heard = r.recognizedWords;
        onText(heard);
        notifyListeners();
      },
      onSoundLevelChange: (v) {
        level = ((v + 2) / 12).clamp(0, 1);
        notifyListeners();
      },
      listenOptions: SpeechListenOptions(
        partialResults: true,
        listenMode: ListenMode.dictation,
        pauseFor: pause,
        listenFor: const Duration(minutes: 2),
        localeId: lang.isEmpty ? (arabic ? 'ar-EG' : null) : lang,
      ),
    );
    return true;
  }

  void Function(String)? _done;
  bool _begun = false;
  int _session = 0;
  void _ended() {
    listening = false;
    level = 0;
    final d = _done;
    _done = null;
    notifyListeners();
    d?.call(heard);
  }

  Future<void> stopListening({bool cancel = false}) async {
    if (writing && cancel) {
      _take++;
      writing = false;
      notifyListeners();
      return;
    }
    if (!listening) return;
    if (_ears != null) return _finish(cancel: cancel, byUser: true);
    if (cancel) _done = null;
    await _stt.stop();
    if (listening) _ended();
  }

  Future<List<LocaleName>> locales() async {
    if (!_sttReady) {
      try {
        _sttReady = await _stt.initialize();
      } catch (_) {}
    }
    return _sttReady ? await _stt.locales() : const [];
  }

  Future<void> _tts_() async {
    if (!_ttsReady) {
      _ttsReady = true;
      await _tts.awaitSpeakCompletion(true);
      if (defaultTargetPlatform == TargetPlatform.iOS) await _tts.setSharedInstance(true);
    }
    // every time: a recording before this left the iPhone's sound set up for the microphone
    if (defaultTargetPlatform == TargetPlatform.iOS) {
      await _tts.setIosAudioCategory(IosTextToSpeechAudioCategory.playback, [IosTextToSpeechAudioCategoryOptions.duckOthers]);
    }
  }

  /// Reads text aloud; ends when it's done or hushed.
  Future<void> speak(String id, String text) async {
    await hush();
    await _tts_();
    speaking = id;
    notifyListeners();
    final clean = plain(text);
    try {
      await _tts.setLanguage(isRtl(clean) ? 'ar' : 'en-US');
      await _tts.setSpeechRate(Settings.i.dbl('voice.rate', .5));
      final mine = _spoke = Completer<void>();
      for (final chunk in _chunks(clean)) {
        if (mine.isCompleted || speaking != id) break;
        await Future.any([_tts.speak(chunk), mine.future]);
      }
    } catch (e) {
      debugLog('tts: $e');
    }
    if (speaking == id) {
      speaking = null;
      notifyListeners();
    }
  }

  Future<void> hush() async {
    final s = _spoke;
    _spoke = null;
    if (s != null && !s.isCompleted) s.complete();
    if (speaking != null) {
      speaking = null;
      notifyListeners();
    }
    if (_ttsReady) await _tts.stop();
  }

  static Iterable<String> _chunks(String s) sync* {
    final buf = StringBuffer();
    for (final part in s.split(RegExp(r'(?<=[.!?؟\n])\s+'))) {
      if (buf.length + part.length > 600 && buf.isNotEmpty) {
        yield buf.toString();
        buf.clear();
      }
      buf.write('$part ');
    }
    if (buf.toString().trim().isNotEmpty) yield buf.toString();
  }

  /// Markdown as it should be said.
  static String plain(String s) => s
      .replaceAll(RegExp(r'```[\s\S]*?```'), t(' (code) '))
      .replaceAllMapped(RegExp(r'\[([^\]]+)\]\([^)]+\)'), (m) => m[1]!)
      .replaceAll(RegExp(r'^\s*\|?[-:| ]+\|\s*$', multiLine: true), '')
      .replaceAll(RegExp(r'[*_`#>|~]+'), ' ')
      .replaceAll(RegExp(r'https?://\S+'), t('a link'))
      // emoji are not read out
      .replaceAll(RegExp(r'[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE0F}\u{200D}]', unicode: true), '')
      .replaceAll(RegExp(r'[ \t]+'), ' ')
      .trim();
}
