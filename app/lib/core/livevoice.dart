// A live voice call carried by a real speech-to-speech model: ChatGPT's own live voice, through the user's
// "ChatGPT (chat)" sign-in. The phone talks to it the way chatgpt.com does: one WebRTC connection (the
// microphone goes up, its voice comes down, and a data channel carries what was said as text), opened by
// posting the offer to /realtime/wm.
//
// That model is not the agent. It lives in a saved chat that is first told who to be (the brief the agent's
// computer writes), and a result of real work reaches it as a written message in that same chat (tell).
// The chat leaves the user's ChatGPT history when the call ends.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_timezone/flutter_timezone.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:http/http.dart' as http;

import 'ai.dart';
import 'chatgpt_web.dart';
import 'crypt.dart' show uuid4;
import 'l10n.dart';
import 'signin.dart';
import 'store.dart';

enum LiveState { connecting, listening, thinking, speaking, over }

/// Why a live call stopped by itself.
enum LiveEnd { limit, dropped, closed }

class LiveVoice {
  LiveVoice({required this.onState, required this.onLine, required this.onEnd});

  /// The state changed (also: muted, the speaker).
  final VoidCallback onState;

  /// Words on the call: whose ('user' or 'agent'), the message they belong to, all of its words so far, and
  /// whether it is finished.
  final void Function(String who, String id, String text, bool done) onLine;

  /// The call stopped by itself, with a line for the user when there is one.
  final void Function(LiveEnd why, String? note) onEnd;

  /// The signed-in "ChatGPT (chat)" on this phone, if there is one: the live voice goes through it.
  static Provider? get provider => providers.where((p) => p.login == 'chatgpt-web' && Settings.i.auth[p.id]?['type'] == 'chatgpt-web').firstOrNull;

  LiveState state = LiveState.connecting;
  bool muted = false, speaker = true;

  /// How loud its voice and the microphone are right now, 0..1.
  double level = 0, mic = 0;

  String? chat;
  String? _parent;
  RTCPeerConnection? _pc;
  RTCDataChannel? _dc;
  MediaStream? _stream;
  Timer? _meter, _lost;
  bool _closed = false;
  final Provider _p = provider!;

  // the message being written, and the ones already given out whole
  String _curId = '', _curRole = '', _cur = '';
  final _given = <String>{};

  static List<String>? _voices;

  /// The voices this account's ChatGPT can speak with.
  static Future<List<String>> voices() async {
    final known = _voices;
    if (known != null) return known;
    final p = provider;
    if (p == null) return const [];
    final (base, h) = await signedRequest(p);
    final res = await http
        .get(Uri.parse('$base/backend-api/settings/voices?voice_mode=wingman&spoken_language=${arabic ? 'ar' : 'en'}'), headers: {...h, 'accept': '*/*'})
        .timeout(const Duration(seconds: 20));
    final out = <String>[];
    try {
      for (final v in (jsonDecode(utf8.decode(res.bodyBytes)) as Map)['voices'] as List) {
        if (v is Map && '${v['voice'] ?? ''}'.isNotEmpty) out.add('${v['voice']}');
      }
    } catch (_) {}
    if (out.isNotEmpty) _voices = out;
    return out;
  }

  /// Chats an earlier call left behind (the app was closed in the middle) are taken out of the history now.
  static void tidy() {
    final p = provider;
    final left = Settings.i.strings('live.chats');
    if (p == null || left.isEmpty) return;
    unawaited(() async {
      for (final id in left) {
        try {
          await webHide(p, id);
        } catch (_) {
          return;
        }
      }
      Settings.i.put('live.chats', <String>[], quiet: true);
    }());
  }

  /// Opens the call: the chat is told who to be, then the connection is made. Throws an [AiError] with the
  /// reason when it cannot ([LimitError] when this account's voice time is used up).
  Future<void> start(String brief) async {
    tidy();
    final seed = await webSay(_p, brief);
    if (_closed) return unawaited(webHide(_p, seed.chat).catchError((_) {}));
    chat = seed.chat;
    _parent = seed.last;
    Settings.i.put('live.chats', {...Settings.i.strings('live.chats'), seed.chat}.toList(), quiet: true);

    var voice = Settings.i.str('rafiq.voice');
    if (voice.isEmpty) {
      try {
        voice = (await voices()).firstOrNull ?? '';
      } catch (_) {}
    }
    final pc = _pc = await createPeerConnection({'bundlePolicy': 'max-bundle', 'sdpSemantics': 'unified-plan'});
    final dc = _dc = await pc.createDataChannel(
      '',
      RTCDataChannelInit()
        ..negotiated = true
        ..id = 0
        ..protocol = '',
    );
    dc.onDataChannelState = (s) {
      if (s == RTCDataChannelState.RTCDataChannelOpen) _track();
    };
    dc.onMessage = (m) {
      if (!m.isBinary) _frame(m.text);
    };
    final MediaStream stream;
    try {
      stream = _stream = await navigator.mediaDevices.getUserMedia({
        'audio': {'echoCancellation': true, 'noiseSuppression': true, 'autoGainControl': true},
        'video': false,
      });
    } catch (_) {
      throw AiError(t('The microphone isn\'t allowed. Allow it for AFH in the phone\'s settings.'));
    }
    await pc.addTransceiver(
      track: stream.getAudioTracks().first,
      kind: RTCRtpMediaType.RTCRtpMediaTypeAudio,
      init: RTCRtpTransceiverInit(direction: TransceiverDirection.SendRecv, streams: [stream]),
    );
    await pc.addTransceiver(kind: RTCRtpMediaType.RTCRtpMediaTypeVideo, init: RTCRtpTransceiverInit(direction: TransceiverDirection.SendOnly));
    pc.onConnectionState = (s) {
      if (_closed) return;
      if (s == RTCPeerConnectionState.RTCPeerConnectionStateConnected) {
        _lost?.cancel();
      } else if (s == RTCPeerConnectionState.RTCPeerConnectionStateFailed || s == RTCPeerConnectionState.RTCPeerConnectionStateDisconnected) {
        // a short gap heals by itself; a long one is the end of this connection
        _lost ??= Timer(Duration(seconds: s == RTCPeerConnectionState.RTCPeerConnectionStateFailed ? 1 : 8), () => _stop(LiveEnd.dropped, null));
      }
    };
    await pc.setLocalDescription(await pc.createOffer());
    // the phone's own addresses are found in a moment; the offer goes out with them
    for (var i = 0; i < 8 && pc.iceGatheringState != RTCIceGatheringState.RTCIceGatheringStateComplete; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 90));
    }
    final offer = (await pc.getLocalDescription())?.sdp ?? '';
    if (_closed) return;

    final sid = uuid4();
    var place = 'UTC';
    try {
      place = (await FlutterTimezone.getLocalTimezone()).identifier;
    } catch (_) {}
    final zone = DateTime.now().timeZoneOffset.inMinutes;
    final session = jsonEncode({
      'model_slug': '',
      'voice': voice,
      'voice_mode': 'wingman',
      'voice_session_id': sid,
      'voice_status_request_id': sid,
      'language_code': 'auto',
      'user_locale': arabic ? 'ar-EG' : 'en-US',
      'backend_reasoning_effort': 'instant',
      'conversation_mode': {'kind': 'primary_assistant'},
      'history_and_training_disabled': false, // a temporary chat connects and never answers
      'chat_mode': 'chat',
      'enable_message_streaming': true,
      'timezone': place,
      'timezone_offset_min': -zone,
      'conversation_id': seed.chat,
      'parent_message_id': seed.last,
    });
    http.Response? res;
    for (var attempt = 0; attempt < 2; attempt++) {
      final (base, h) = await signedRequest(_p, force: attempt > 0);
      final req = http.MultipartRequest('POST', Uri.parse('$base/realtime/wm?dcid=0'))
        ..headers.addAll({
          for (final e in h.entries)
            if (e.key != 'content-type') e.key: e.value,
          'accept': '*/*',
        })
        ..fields['sdp'] = offer
        ..fields['session'] = session;
      try {
        res = await http.Response.fromStream(await req.send().timeout(const Duration(seconds: 40)));
      } on TimeoutException {
        throw AiError(t('{} didn\'t answer in time.', _p.name));
      } catch (_) {
        throw AiError(t('Couldn\'t reach {}. Check your connection.', _p.name));
      }
      if (res.statusCode != 401) break;
    }
    if (_closed) return;
    if (res == null || res.statusCode >= 300) {
      final body = res?.body ?? '';
      final words = _said(body);
      if (res?.statusCode == 429 || RegExp('limit|quota|exceed', caseSensitive: false).hasMatch(body)) {
        throw LimitError(words ?? t('ChatGPT\'s live voice is used up on this account for now.'));
      }
      throw AiError(words ?? t('ChatGPT didn\'t open the live voice ({}).', res?.statusCode ?? 0));
    }
    await pc.setRemoteDescription(RTCSessionDescription(res.body, 'answer'));
    try {
      await Helper.setSpeakerphoneOn(speaker);
    } catch (_) {}
    state = LiveState.listening;
    debugLog('live voice: connected');
    _meter = Timer.periodic(const Duration(milliseconds: 140), (_) => _levels());
    onState();
  }

  static String? _said(String body) {
    try {
      final j = jsonDecode(body);
      final d = j is Map ? (j['detail'] ?? j['error'] ?? j['message']) : null;
      final m = d is Map ? (d['message'] ?? d['code']) : d;
      if (m != null && '$m'.trim().isNotEmpty) return '$m';
    } catch (_) {}
    return null;
  }

  void _send(String type, Map<String, dynamic> payload) {
    final dc = _dc;
    if (dc == null || dc.state != RTCDataChannelState.RTCDataChannelOpen) return;
    unawaited(
      dc
          .send(RTCDataChannelMessage(jsonEncode({'type': 'data_message', 'data': jsonEncode({'type': type, 'payload': payload})})))
          .catchError((_) {}),
    );
  }

  void _track() => _send('track_state', {'type': 'track_state', 'track_id': 'microphone', 'media_type': 'audio', 'media_source': 'microphone', 'state': muted ? 'muted' : 'live'});

  // ---- what comes down the data channel ----

  void _frame(String raw) {
    if (_closed) return;
    Map m;
    try {
      m = jsonDecode(raw) as Map;
      if (m['type'] == 'data_message') m = jsonDecode('${m['data']}') as Map;
    } catch (_) {
      return;
    }
    final p = m['payload'] is Map ? m['payload'] as Map : const {};
    switch (m['type']) {
      case 'state_update':
        final s = '${p['new_state'] ?? p['state'] ?? ''}';
        debugLog('live voice: state $s');
        final next = s.contains('speak')
            ? LiveState.speaking
            : (s.contains('listen') ? LiveState.listening : (s.contains('think') || s.contains('process') ? LiveState.thinking : state));
        if (next != state) {
          state = next;
          onState();
        }
      // (thinking_update only names the model that answers: the state comes from state_update alone)
      case 'user_transcription_text':
        final text = '${p['text'] ?? ''}'.trim();
        if (text.isNotEmpty) onLine('user', '${p['message_id'] ?? ''}', text, true);
      case 'chat_message_delta':
        final d = p['delta'];
        if (d is! Map) return;
        final ops = d['v'] is List ? d['v'] as List : [d];
        for (final op in ops) {
          if (op is Map) _op(op);
        }
      case 'full_chat_message':
        if (p['message'] is Map) _whole(p['message'] as Map);
      case 'conversation_update':
        if ('${p['conversation_id'] ?? ''}'.isNotEmpty) chat = '${p['conversation_id']}';
        if ('${p['parent_message_id'] ?? ''}'.isNotEmpty) _parent = '${p['parent_message_id']}';
      case 'usage_update':
        final note = _usedUp(p);
        if (note != null) _stop(LiveEnd.limit, note.isEmpty ? null : note);
      case 'error':
        final code = '${p['code'] ?? m['code'] ?? ''}';
        _stop(code.contains('limit') ? LiveEnd.limit : LiveEnd.dropped, '${p['message'] ?? ''}'.trim().isEmpty ? null : '${p['message']}');
      case 'goodbye' || 'close_request':
        _stop(LiveEnd.closed, null);
    }
  }

  static String _textOf(Map message) {
    final parts = (message['content'] as Map?)?['parts'];
    return parts is List ? parts.whereType<String>().join() : '';
  }

  void _op(Map op) {
    final v = op['v'], path = '${op['p'] ?? ''}';
    if (v is Map && v['message'] is Map) {
      final msg = v['message'] as Map;
      _curId = '${msg['id'] ?? ''}';
      _curRole = '${(msg['author'] as Map?)?['role'] ?? ''}';
      _cur = _textOf(msg);
      if (_spoken && _cur.isNotEmpty) onLine('agent', _curId, _cur, false);
    } else if (path.endsWith('/text') && (op['o'] == 'append' || op['o'] == null) && v is String) {
      _cur += v;
      if (_spoken) onLine('agent', _curId, _cur, false);
    } else if (path == '/message/status' && v == 'finished_successfully') {
      if (_spoken && _cur.trim().isNotEmpty && _given.add(_curId)) onLine('agent', _curId, _cur.trim(), true);
    }
  }

  bool get _spoken => _curRole == 'assistant' && !_given.contains(_curId);

  void _whole(Map msg) {
    final id = '${msg['id'] ?? ''}', text = _textOf(msg).trim();
    if ('${(msg['author'] as Map?)?['role']}' != 'assistant' || text.isEmpty) return;
    if ('${msg['status'] ?? 'finished_successfully'}' != 'finished_successfully') return;
    if (_given.add(id)) onLine('agent', id, text, true);
  }

  /// The words ChatGPT gives when this account's voice time is used up (null: it is not; '': it gave none).
  static String? _usedUp(Map p) {
    final limits = p['limits'] is Map ? p['limits'] as Map : const {};
    final notes = [
      for (final k in const ['audio', 'session'])
        if (limits[k] is Map) (limits[k] as Map)['message'],
    ];
    if (notes.isEmpty) notes.add(p['rate_limit_message']);
    String? title;
    for (final n in notes) {
      final over = n is Map ? n['exceed_limit_message'] : null;
      if (over is Map && '${over['title'] ?? ''}'.trim().isNotEmpty) title = '${over['title']}'.trim();
    }
    final ins = p['instructions'];
    final hangUp = ins is Map ? ins['hang_up'] == true : title != null;
    return hangUp ? (title ?? '') : null;
  }

  Future<void> _levels() async {
    final pc = _pc;
    if (pc == null || _closed) return;
    try {
      double? down, up;
      for (final r in await pc.getStats()) {
        final v = r.values;
        if (v['kind'] != 'audio' && v['mediaType'] != 'audio') continue;
        final l = v['audioLevel'];
        if (l is! num) continue;
        if (r.type == 'inbound-rtp') down = l.toDouble();
        if (r.type == 'media-source') up = l.toDouble();
      }
      level = ((down ?? 0) * 2.4).clamp(0.0, 1.0);
      mic = muted ? 0 : ((up ?? 0) * 2.4).clamp(0.0, 1.0);
    } catch (_) {}
  }

  // ---- what the call screen does ----

  void mute(bool on) {
    muted = on;
    for (final t in _stream?.getAudioTracks() ?? const <MediaStreamTrack>[]) {
      t.enabled = !on;
    }
    _track();
    onState();
  }

  void loud(bool on) {
    speaker = on;
    unawaited(Helper.setSpeakerphoneOn(on).catchError((_) {}));
    onState();
  }

  Future<void>? _telling;

  /// A written message into the call's chat (the result of work it handed over): the voice knows it from its
  /// next turn on. One at a time, in order.
  Future<void> tell(String text) {
    final before = _telling ?? Future<void>.value();
    return _telling = before.catchError((_) {}).then((_) async {
      if (_closed || chat == null) return;
      final got = await webSay(_p, text, chat: chat, parent: _parent);
      if (got.last.isNotEmpty) _parent = got.last;
      // the written answer to it is done: the call is back to listening
      if (!_closed && state == LiveState.thinking) {
        state = LiveState.listening;
        onState();
      }
      debugLog('live voice: told ${text.length} characters');
    });
  }

  void _stop(LiveEnd why, String? note) {
    if (_closed) return;
    unawaited(end());
    onEnd(why, note);
  }

  /// Hangs up: the connection closes, the microphone is let go, and the chat leaves the ChatGPT history.
  Future<void> end() async {
    if (_closed) return;
    _closed = true;
    state = LiveState.over;
    _meter?.cancel();
    _lost?.cancel();
    final id = chat;
    try {
      for (final t in _stream?.getTracks() ?? const <MediaStreamTrack>[]) {
        await t.stop();
      }
      await _stream?.dispose();
      await _dc?.close();
      await _pc?.close();
      await _pc?.dispose();
    } catch (e) {
      debugLog('live voice: $e');
    }
    if (id == null) return;
    try {
      await (_telling ?? Future<void>.value()).catchError((_) {});
      await webHide(_p, id);
      debugLog('live voice: the call\'s chat left the history');
      Settings.i.put('live.chats', [for (final x in Settings.i.strings('live.chats')) if (x != id) x], quiet: true);
    } catch (_) {}
  }
}
