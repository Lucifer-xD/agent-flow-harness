// Claude's own dictation for voice notes: the live speech-to-text behind the mic on claude.ai, with the user's
// own claude.ai sign-in. claude.ai only answers a real browser, so the phone does not call it itself: a hidden
// web view sits on a small claude.ai page (its organizations list, which also names the account) and opens
// claude.ai's stream from there, as claude.ai would. The microphone goes in as 16 kHz PCM; the whole text so far
// comes back each time it grows. The user signs in on claude.ai itself (ClaudeSignInScreen): AFH never sees the
// password, and never reads the cookie either; it only asks the page whether it is signed in.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:webview_flutter/webview_flutter.dart';

import 'l10n.dart';
import 'store.dart';

const _page = 'https://claude.ai/api/organizations';

// Runs inside the claude.ai page. cvStart(lang) opens the stream, cvPush(base64 PCM) feeds it, cvStop(cancel) ends it;
// every event goes back through the AFHCV channel as JSON.
const _js = r'''
(() => {
  if (window.__afhcv) return 'ok';
  window.__afhcv = true;
  const say = (o) => { try { AFHCV.postMessage(JSON.stringify(o)); } catch (e) {} };
  let ws = null, queue = [], full = '', afterEnd = false, alive = null, closing = null, ended = true;
  const org = () => {
    let list = null;
    try { list = JSON.parse(document.body.innerText); } catch (e) {}
    if (!Array.isArray(list) || !list.length) return '';
    const active = (document.cookie.match(/(?:^|;\s*)lastActiveOrg=([^;]+)/) || [])[1];
    const o = list.find((x) => x && x.uuid === active) || list.find((x) => (x.capabilities || []).includes('chat')) || list[0];
    return String(o.uuid || '');
  };
  const end = (extra) => {
    if (ended) return;
    ended = true;
    clearInterval(alive); clearTimeout(closing);
    try { if (ws && ws.readyState <= 1) ws.close(); } catch (e) {}
    ws = null; queue = [];
    say(Object.assign({ type: 'end', text: full }, extra || {}));
  };
  window.cvState = () => (org() ? 'in' : (/just a moment/i.test(document.title) ? 'check' : 'out'));
  window.cvStart = (lang) => {
    if (ws) end({ cancelled: true });
    const o = org();
    if (!o) { say({ type: 'error', reason: 'signed-out' }); return 'out'; }
    const p = new URLSearchParams({ encoding: 'linear16', sample_rate: '16000', channels: '1', endpointing_ms: '300', utterance_end_ms: '1000',
      language: lang || 'en-US', use_conversation_engine: 'true', stt_provider: 'deepgram-nova3', keepalive_ack: 'true', client_platform: 'web_claude_ai', organization_uuid: o });
    full = ''; afterEnd = false; ended = false; queue = [];
    const sock = new WebSocket('wss://claude.ai/api/ws/speech_to_text/voice_stream?' + p);
    ws = sock;
    sock.binaryType = 'arraybuffer';
    sock.onopen = () => {
      if (ws !== sock) return;
      sock.send(JSON.stringify({ type: 'KeepAlive' }));
      queue.forEach((b) => sock.send(b)); queue = [];
      alive = setInterval(() => { if (sock.readyState === 1) sock.send(JSON.stringify({ type: 'KeepAlive' })); }, 5000);
      say({ type: 'open' });
    };
    sock.onmessage = (m) => {
      if (ws !== sock || typeof m.data !== 'string') return;
      let msg; try { msg = JSON.parse(m.data); } catch (e) { return; }
      if (msg.type === 'TranscriptText') {
        const d = String(msg.data || '');
        if (afterEnd && full && !d.startsWith(full.slice(0, Math.min(full.length, 12)))) full = (full + ' ' + d).trim(); else full = d;
        afterEnd = false;
        say({ type: 'text', text: full });
      } else if (msg.type === 'TranscriptEndpoint') afterEnd = true;
      else if (msg.type === 'TranscriptStreamEnd') end({ outcome: String(msg.outcome || '') });
      else if (msg.type === 'Error' || msg.type === 'error') { say({ type: 'error', reason: String(msg.message || 'stopped') }); end(); }
    };
    sock.onerror = () => { if (ws === sock) say({ type: 'error', reason: 'unreachable' }); };
    sock.onclose = (e) => { if (ws !== sock) return; if (!ended && e.code !== 1000 && !full) say({ type: 'error', reason: 'closed ' + e.code }); end(); };
    return 'started';
  };
  window.cvPush = (b64) => {
    if (!ws || ended) return;
    const s = atob(b64), b = new Uint8Array(s.length);
    for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i);
    if (ws.readyState === 1) ws.send(b.buffer); else if (ws.readyState === 0 && queue.length < 200) queue.push(b.buffer);
  };
  window.cvStop = (cancel) => {
    if (!ws || ended) return;
    if (cancel) return end({ cancelled: true });
    try { if (ws.readyState === 1) ws.send(JSON.stringify({ type: 'CloseStream' })); } catch (e) {}
    closing = setTimeout(() => end(), 4000);
  };
  return 'ok';
})();
''';

class ClaudeVoice {
  ClaudeVoice._();
  static final ClaudeVoice i = ClaudeVoice._();

  /// Signed in on claude.ai in this app (as last seen), and not switched off in You → Voice.
  static bool get on => Settings.i.flag('voice.claudeIn') && Settings.i.flag('voice.claude', true);

  /// The spoken language for Claude: the one picked in You → Voice, else the app's language.
  static String get language {
    final l = Settings.i.str('voice.lang').toLowerCase();
    if (l.startsWith('ar')) return 'ar';
    if (l.startsWith('en')) return 'en-US';
    return arabic ? 'ar' : 'en-US';
  }

  WebViewController? _c;
  Future<String>? _loading; // 'in', 'out' or 'check'
  void Function(Map<String, dynamic>)? _listener;

  /// The hidden web view, to keep in the widget tree while dictating (a web view runs best when it is attached).
  final ValueNotifier<WebViewController?> host = ValueNotifier(null);

  Future<String> _load() {
    final c = _c ??= WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..addJavaScriptChannel('AFHCV', onMessageReceived: (m) {
        try {
          _listener?.call(Map<String, dynamic>.from(jsonDecode(m.message) as Map));
        } catch (_) {}
      });
    host.value = c;
    return _loading ??= () async {
      final loaded = Completer<void>();
      await c.setNavigationDelegate(NavigationDelegate(onPageFinished: (_) {
        if (!loaded.isCompleted) loaded.complete();
      }));
      await c.loadRequest(Uri.parse(_page));
      await loaded.future.timeout(const Duration(seconds: 20), onTimeout: () {});
      for (var n = 0; n < 6; n++) {
        try {
          await c.runJavaScript(_js);
          final s = '${await c.runJavaScriptReturningResult('cvState()')}'.replaceAll('"', '');
          if (s != 'check') return s;
        } catch (e) {
          debugLog('claude voice: $e');
        }
        await Future<void>.delayed(const Duration(seconds: 2)); // Cloudflare's check passes by itself in a moment
      }
      return 'check';
    }();
  }

  /// Starts a dictation; [onEvent] gets {type: text|end|error|open, ...}. Returns 'started', or why not.
  Future<String> start(void Function(Map<String, dynamic>) onEvent) async {
    final state = await _load();
    if (state != 'in') {
      _loading = null; // look again next time
      if (state == 'out') Settings.i.put('voice.claudeIn', null);
      return state;
    }
    _listener = onEvent;
    try {
      final r = '${await _c!.runJavaScriptReturningResult('cvStart(${jsonEncode(language)})')}'.replaceAll('"', '');
      if (r == 'out') {
        _loading = null;
        Settings.i.put('voice.claudeIn', null);
      }
      return r;
    } catch (e) {
      debugLog('claude voice: $e');
      return 'error';
    }
  }

  void push(Uint8List pcm) {
    final c = _c;
    if (c == null || pcm.isEmpty) return;
    c.runJavaScript('cvPush("${base64Encode(pcm)}")').catchError((_) {});
  }

  void stop({bool cancel = false}) {
    _c?.runJavaScript('cvStop(${cancel ? 'true' : 'false'})').catchError((_) {});
  }

  /// After signing in or out: the page is loaded again on the next dictation.
  void reset() {
    _loading = null;
  }

  /// What the screens say about it.
  static String get status => on ? t('Claude writes what you say, live as you talk') : t('Sign in to claude.ai and Claude writes what you say, live as you talk');
}

/// Keeps Claude's hidden web view in the widget tree (1×1, out of sight) so it runs while the phone dictates.
class ClaudeVoiceHost extends StatelessWidget {
  const ClaudeVoiceHost({super.key});

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<WebViewController?>(
      valueListenable: ClaudeVoice.i.host,
      builder: (_, c, _) => c == null
          ? const SizedBox.shrink()
          : Positioned(
              left: -10,
              top: -10,
              width: 1,
              height: 1,
              child: IgnorePointer(child: Opacity(opacity: 0.01, child: WebViewWidget(controller: c))),
            ),
    );
  }
}
