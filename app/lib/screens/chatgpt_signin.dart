// Signing in to the normal ChatGPT chat inside the app. The user signs in on chatgpt.com itself, in a
// web view; once the page has a session, the app keeps that session as this phone's sign-in. The
// password is typed into chatgpt.com and nothing else: AFH never sees it.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../core/ai.dart';
import '../core/l10n.dart';
import '../core/signin.dart';
import '../core/store.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';

// Asks the page's own session endpoint, the way chatgpt.com does; answers only when signed in.
const _probe = '''
(async () => {
  try {
    if (location.hostname !== 'chatgpt.com') return;
    const r = await fetch('/api/auth/session', {credentials: 'include'});
    if (!r.ok) return;
    const s = await r.json();
    if (!s || !s.accessToken) return;
    const d = (document.cookie.match(/(?:^|; )oai-did=([^;]+)/) || [])[1] || '';
    AFH.postMessage(JSON.stringify({session: s, did: decodeURIComponent(d)}));
  } catch (e) {}
})();
''';

/// Pops with the account's name once signed in, or null when closed.
class ChatgptSignInScreen extends StatefulWidget {
  const ChatgptSignInScreen(this.p, {super.key});
  final Provider p;

  /// Forgets the session chatgpt.com keeps in the app's web view (signing out, or to use another account).
  static Future<void> forget() async {
    try {
      await WebViewCookieManager().clearCookies();
    } catch (_) {}
    Settings.i.put('voice.claudeIn', null); // the web view's cookies were claude.ai's too
  }

  @override
  State<ChatgptSignInScreen> createState() => _ChatgptSignInScreenState();
}

class _ChatgptSignInScreenState extends State<ChatgptSignInScreen> {
  late final WebViewController _c;
  Timer? _tick;
  bool _loading = true, _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _c = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..addJavaScriptChannel('AFH', onMessageReceived: (m) => _got(m.message))
      ..setNavigationDelegate(
        NavigationDelegate(
          onPageStarted: (_) => mounted ? setState(() => _loading = true) : null,
          onPageFinished: (_) {
            if (mounted) setState(() => _loading = false);
            _ask();
          },
        ),
      )
      ..loadRequest(Uri.parse('https://chatgpt.com/'));
    _tick = Timer.periodic(const Duration(seconds: 2), (_) => _ask());
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  void _ask() {
    if (!_saving && mounted) _c.runJavaScript(_probe).catchError((_) {});
  }

  Future<void> _got(String message) async {
    if (_saving) return;
    final Map<String, dynamic> session;
    final String did;
    try {
      final j = jsonDecode(message) as Map<String, dynamic>;
      session = Map<String, dynamic>.from(j['session'] as Map);
      did = '${j['did'] ?? ''}';
    } catch (_) {
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final ua = await _c.getUserAgent() ?? '';
      final account = await saveChatgptWeb(widget.p, session: session, deviceId: did, ua: ua);
      Tap.mid();
      if (mounted) Navigator.of(context).pop(account);
    } on AiError catch (e) {
      if (mounted) {
        setState(() {
          _saving = false;
          _error = e.message;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Scaffold(
      backgroundColor: p.bg,
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 6, 16, 6),
              child: Row(
                children: [
                  const BackBtn(icon: LucideIcons.x),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(t('Sign in to ChatGPT'), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.h3.copyWith(color: p.text)),
                        Text(
                          _error ??
                              (Platform.isIOS
                                  ? t('This page has its own sign-in. Already signed in to ChatGPT in Safari? Use the ChatGPT plan (official) instead: it opens Safari, so you are already in.')
                                  : t('You sign in on chatgpt.com itself. AFH never sees your password.')),
                          maxLines: 3,
                          overflow: TextOverflow.ellipsis,
                          style: T.small.copyWith(color: _error != null ? p.bad : p.text3),
                        ),
                      ],
                    ),
                  ),
                  if (_loading || _saving) ...[const SizedBox(width: 10), const Pulse(size: 16)],
                ],
              ),
            ),
            Expanded(
              child: Stack(
                fit: StackFit.expand,
                children: [
                  WebViewWidget(controller: _c),
                  if (_saving)
                    ColoredBox(
                      color: p.bg.withValues(alpha: .92),
                      child: Center(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            const Pulse(size: 26),
                            const SizedBox(height: 14),
                            Text(t('Signed in. Getting your models…'), style: T.sub.copyWith(color: p.text2)),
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
    );
  }
}
