// Speaking and listening: dictation into a message, reading a reply aloud, and the two together.
//
// Dictation: with claude.ai signed in (You → Voice), Claude's own live dictation writes the words while you talk
// (claude_voice.dart). Otherwise it records the microphone and has ChatGPT's own dictation (the one behind chatgpt.com's mic button) write it
// down, with this phone's "ChatGPT (chat)" sign-in: a free account works, in any language, Egyptian Arabic included.
// It only writes down what was said: it is not a model here and takes part in nothing else. Without that sign-in the
// phone's own recogniser listens, which hears far less well.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:http/http.dart' as http;
import 'package:http_parser/http_parser.dart';
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';
import 'package:speech_to_text/speech_to_text.dart';

import 'ai.dart';
import 'claude_voice.dart';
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

  /// Starts listening; [onText] gets everything said so far each time more of it is written down (as it comes with
  /// the phone's recogniser, at every pause with ChatGPT's dictation), [onDone] the final words. It ends by itself
  /// after [pause] of silence.
  Future<bool> listen({required void Function(String) onText, void Function(String)? onDone, Duration pause = const Duration(seconds: 3)}) async {
    await hush();
    error = null;
    _take++; // whatever was still being written down is no longer wanted
    writing = false;
    if (ClaudeVoice.on) {
      final went = await _claude(onText, onDone, pause);
      if (went != null) return went;
    }
    final p = ears;
    if (p != null) return _record(p, onText, onDone, pause);
    return _listenOs(onText: onText, onDone: onDone, pause: pause);
  }

  // ---- Claude's dictation: the words appear while you talk ----

  StreamSubscription<Uint8List>? _pcm;
  bool _claudeOn = false;

  /// Null when Claude can't take this dictation (then ChatGPT or the phone's own recogniser listens).
  Future<bool?> _claude(void Function(String) onText, void Function(String)? onDone, Duration pause) async {
    final rec = _rec ??= AudioRecorder();
    try {
      if (!await rec.hasPermission()) {
        error = t('AFH needs the microphone. Allow it in the phone\'s settings.');
        notifyListeners();
        return false;
      }
      if (await rec.isRecording()) await rec.cancel();
    } catch (e) {
      debugLog('claude dictation: $e');
      return null;
    }
    final mine = _take;
    final Stream<Uint8List> stream;
    try {
      stream = await rec.startStream(const RecordConfig(encoder: AudioEncoder.pcm16bits, sampleRate: 16000, numChannels: 1, autoGain: true, noiseSuppress: true, echoCancel: true));
    } catch (e) {
      debugLog('claude dictation: $e');
      return null;
    }
    heard = '';
    listening = true;
    writing = false;
    _claudeOn = true;
    _onText = onText;
    _done = onDone;
    notifyListeners();
    final held = <Uint8List>[];
    final buf = BytesBuilder(copy: false);
    var open = false, said = false;
    var floor = 0.0;
    final started = DateTime.now();
    var spoke = started, checked = started;
    _pcm = stream.listen((data) {
      if (!_claudeOn || mine != _take) return;
      // how loud: drives the mic's ring, and the end after a pause (the room's noise is the floor, as in _record)
      final n = data.length ~/ 2;
      if (n > 0) {
        final v = ByteData.sublistView(data);
        var sum = 0.0;
        for (var k = 0; k < n; k++) {
          final x = v.getInt16(k * 2, Endian.little) / 32768.0;
          sum += x * x;
        }
        final rms = math.sqrt(sum / n);
        final db = rms > 0 ? (20 * math.log(rms) / math.ln10).clamp(-80.0, 0.0) : -80.0;
        final speech = floor != 0 && db > floor + 9 && db > -45;
        floor = floor == 0 ? db : (db < floor ? db : floor + (speech ? .006 : .05));
        level = ((db + 50) / 40).clamp(0.0, 1.0);
        final now = DateTime.now();
        if (speech) {
          said = true;
          spoke = now;
        }
        if (now.difference(checked) >= const Duration(milliseconds: 100)) {
          checked = now;
          final quiet = now.difference(said ? spoke : started);
          if ((said && quiet >= pause) || (!said && quiet >= const Duration(seconds: 8)) || now.difference(started) >= const Duration(minutes: 5)) {
            unawaited(_claudeFinish());
          } else {
            notifyListeners();
          }
        }
      }
      if (!open) {
        if (held.length < 150) held.add(data);
        return;
      }
      buf.add(data);
      if (buf.length >= 6400) ClaudeVoice.i.push(buf.takeBytes()); // about 0.2 s at a time
    });
    final r = await ClaudeVoice.i.start((ev) {
      if (mine != _take) return;
      switch (ev['type']) {
        case 'text':
          heard = '${ev['text'] ?? ''}';
          if (heard.isNotEmpty) _onText?.call(heard);
          notifyListeners();
        case 'error':
          final why = '${ev['reason'] ?? ''}';
          if (why == 'signed-out') {
            error = t('Claude\'s sign-in for voice notes ended. Sign in again in You → Voice.');
          } else if (heard.isEmpty) {
            error = t('Claude\'s dictation stopped. Try again.');
          }
          notifyListeners();
        case 'end':
          final text = '${ev['text'] ?? ''}';
          if (text.isNotEmpty) heard = text;
          _claudeSettled(mine);
      }
    });
    if (mine != _take) return true;
    if (r != 'started') {
      await _pcm?.cancel();
      _pcm = null;
      try {
        await rec.stop();
      } catch (_) {}
      _claudeOn = false;
      listening = false;
      level = 0;
      _onText = _done = null;
      notifyListeners();
      debugLog('claude dictation: $r');
      return null;
    }
    open = true;
    for (final h in held) {
      ClaudeVoice.i.push(h);
    }
    held.clear();
    return true;
  }

  /// The microphone stops; the last words still come back, then the stream ends.
  Future<void> _claudeFinish({bool cancel = false}) async {
    if (!_claudeOn || !listening) return;
    final mine = _take;
    listening = false;
    level = 0;
    writing = !cancel;
    notifyListeners();
    await _pcm?.cancel();
    _pcm = null;
    try {
      await _rec?.stop();
    } catch (_) {}
    ClaudeVoice.i.stop(cancel: cancel);
    if (cancel) {
      _take++;
      _claudeOn = false;
      writing = false;
      _onText = _done = null;
      notifyListeners();
      return;
    }
    // if the stream never says it ended, settle with what came back
    Timer(const Duration(seconds: 6), () => _claudeSettled(mine));
  }

  void _claudeSettled(int mine) {
    if (mine != _take || !_claudeOn) return;
    if (listening) {
      // the stream ended on its own while the mic was still open (a dropped connection): stop the mic too
      unawaited(_claudeFinish());
    }
    _claudeOn = false;
    writing = false;
    final done = _done;
    _onText = _done = null;
    if (heard.isEmpty && error == null) error = t('Didn\'t catch any words. Try again.');
    notifyListeners();
    done?.call(heard);
  }

  // ---- ChatGPT's dictation: record, then have it written down ----

  Provider? _ears;
  String? _file;
  StreamSubscription<Amplitude>? _amp;
  void Function(String)? _onText;
  DateTime _startAt = DateTime.now(), _spokeAt = DateTime.now(), _pieceAt = DateTime.now();
  bool _said = false, _pieceSaid = false;
  double _floor = 0;
  int _take = 0;

  // What was said so far, piece by piece. Every pause sends the words before it to be written down while the
  // recording goes on, so the text grows as you talk and only the last few words are left to wait for at the end.
  final List<String?> _pieces = [];
  int _writingNow = 0;
  Future<void>? _cutting;
  String? _failed;

  static const _config = RecordConfig(encoder: AudioEncoder.aacLc, bitRate: 64000, sampleRate: 44100, numChannels: 1, autoGain: true, noiseSuppress: true);

  static Future<String> _newFile() async {
    final dir = await getTemporaryDirectory();
    return '${dir.path}/dictation-${DateTime.now().microsecondsSinceEpoch}.m4a';
  }

  String get _soFar => _pieces.whereType<String>().where((x) => x.isNotEmpty).join(' ');

  Future<bool> _record(Provider p, void Function(String) onText, void Function(String)? onDone, Duration pause) async {
    final rec = _rec ??= AudioRecorder();
    try {
      if (!await rec.hasPermission()) {
        error = t('AFH needs the microphone. Allow it in the phone\'s settings.');
        notifyListeners();
        return false;
      }
      if (await rec.isRecording()) await rec.cancel();
      _file = await _newFile();
      await rec.start(_config, path: _file!);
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
    _said = _pieceSaid = false;
    _floor = 0;
    _pieces.clear();
    _writingNow = 0;
    _failed = null;
    _cutting = null;
    _startAt = _spokeAt = _pieceAt = DateTime.now();
    notifyListeners();
    _amp = rec.onAmplitudeChanged(const Duration(milliseconds: 100)).listen((a) {
      if (!listening || _ears == null) return;
      // dBFS: around -50 in a quiet room, -30 and up while someone speaks. The room's own noise is the floor, so a
      // loud room does not count as speech. The floor follows a quieter room at once and a louder one slowly, and
      // hardly moves while someone is speaking (or a long sentence would lift it until the voice no longer counted).
      final db = a.current.isFinite ? a.current.clamp(-80.0, 0.0) : -80.0;
      final speech = _floor != 0 && db > _floor + 9 && db > -45;
      _floor = _floor == 0 ? db : (db < _floor ? db : _floor + (speech ? .006 : .05));
      level = ((db + 50) / 40).clamp(0.0, 1.0);
      final now = DateTime.now();
      if (speech) {
        _said = _pieceSaid = true;
        _spokeAt = now;
      }
      final quiet = now.difference(_said ? _spokeAt : _startAt);
      final piece = now.difference(_pieceAt);
      if ((_said && quiet >= pause) || (!_said && quiet >= const Duration(seconds: 8)) || now.difference(_startAt) >= const Duration(minutes: 5)) {
        _finish();
      } else if (_cutting == null &&
          _pieceSaid &&
          ((quiet >= const Duration(milliseconds: 750) && piece >= const Duration(milliseconds: 1500)) || // between two sentences
              (quiet >= const Duration(milliseconds: 350) && piece >= const Duration(seconds: 20)) || // a long one: the next breath
              piece >= const Duration(seconds: 45))) {
        _cutting = _cut().whenComplete(() => _cutting = null);
      } else {
        notifyListeners();
      }
    });
    return true;
  }

  /// A pause: what was said before it goes to be written down now, and the recording carries on in a new file.
  Future<void> _cut() async {
    final rec = _rec, p = _ears;
    if (rec == null || p == null) return;
    final mine = _take;
    String? path;
    try {
      path = await rec.stop() ?? _file;
      _file = null;
      if (_ears != null && mine == _take) {
        final next = await _newFile();
        await rec.start(_config, path: next);
        _file = next;
      }
    } catch (e) {
      debugLog('dictation: $e');
    }
    _pieceAt = DateTime.now();
    final said = _pieceSaid;
    _pieceSaid = false;
    if (path != null && mine == _take && said) {
      _send(p, path, mine);
    } else {
      _drop(path);
    }
    // the microphone did not come back: end here with what there is
    if (_file == null && _ears != null && mine == _take) unawaited(_finish(byUser: true));
  }

  /// One piece of the recording goes to ChatGPT; its words take their place when they come back.
  void _send(Provider p, String path, int mine) {
    final at = _pieces.length;
    _pieces.add(null);
    _writingNow++;
    () async {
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
      if (at < _pieces.length) _pieces[at] = text;
      _writingNow--;
      _failed = failed ?? _failed;
      heard = _soFar;
      if (text.isNotEmpty) _onText?.call(heard);
      _settled();
    }();
  }

  /// The microphone is closed and every piece is back: the words are final.
  void _settled() {
    if (listening || _writingNow > 0) {
      notifyListeners();
      return;
    }
    final done = _done;
    _onText = _done = null;
    error = _failed;
    writing = false;
    notifyListeners();
    done?.call(heard);
  }

  Future<void> _finish({bool cancel = false, bool byUser = false}) async {
    final p = _ears;
    if (!listening || p == null) return;
    _ears = null;
    final mine = _take;
    unawaited(_amp?.cancel());
    _amp = null;
    final long = DateTime.now().difference(_pieceAt) > const Duration(milliseconds: 500);
    final worth = !cancel && long && (_pieceSaid || (byUser && _pieces.isEmpty));
    listening = false;
    level = 0;
    writing = !cancel && (worth || _writingNow > 0);
    notifyListeners();
    final cutting = _cutting;
    if (cutting != null) await cutting;
    String? path;
    try {
      path = await _rec?.stop();
    } catch (_) {}
    path ??= _file;
    _file = null;
    if (mine != _take) return _drop(path);
    if (cancel) {
      _take++; // the pieces still on their way are no longer wanted
      _drop(path);
      _onText = _done = null;
      writing = false;
      notifyListeners();
      return;
    }
    if (worth && path != null) {
      _send(p, path, mine);
    } else {
      _drop(path);
    }
    _settled();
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
      _claudeOn = false;
      writing = false;
      notifyListeners();
      return;
    }
    if (!listening) return;
    if (_claudeOn) return _claudeFinish(cancel: cancel);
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
