// Signing in to claude.ai inside the app, for voice notes (Claude's own live dictation, core/claude_voice.dart).
// The user signs in on claude.ai itself, in a web view; once the page answers with the account's organizations,
// the app remembers that this phone is signed in there. The password goes to claude.ai and nothing else, and the
// app never reads the cookie: it only asks the page whether it is signed in.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../core/claude_voice.dart';
import '../core/l10n.dart';
import '../core/store.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';

// Asks claude.ai's own organizations endpoint, as the site does; answers only when signed in.
const _probe = '''
(async () => {
  try {
    if (location.hostname !== 'claude.ai' || /\\/(login|magic-link)/.test(location.pathname)) return;
    const r = await fetch('/api/organizations', {credentials: 'include'});
    if (!r.ok) return;
    const list = await r.json();
    if (Array.isArray(list) && list.length) AFH.postMessage('in');
  } catch (e) {}
})();
''';

/// Pops true once signed in, or null when closed.
class ClaudeSignInScreen extends StatefulWidget {
  const ClaudeSignInScreen({super.key});

  @override
  State<ClaudeSignInScreen> createState() => _ClaudeSignInScreenState();
}

class _ClaudeSignInScreenState extends State<ClaudeSignInScreen> {
  late final WebViewController _c;
  Timer? _tick;
  bool _loading = true, _done = false;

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
      ..loadRequest(Uri.parse('https://claude.ai/login'));
    _tick = Timer.periodic(const Duration(seconds: 2), (_) => _ask());
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  void _ask() {
    if (!_done && mounted) _c.runJavaScript(_probe).catchError((_) {});
  }

  void _got(String message) {
    if (_done || message != 'in') return;
    _done = true;
    Settings.i.put('voice.claudeIn', true);
    ClaudeVoice.i.reset();
    Tap.mid();
    if (mounted) Navigator.of(context).pop(true);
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
                        Text(t('Sign in to Claude'), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.h3.copyWith(color: p.text)),
                        Text(
                          t('For voice notes: Claude writes what you say. You sign in on claude.ai itself; AFH never sees your password. With Google, use "Continue with email" and the code claude.ai sends you.'),
                          maxLines: 3,
                          overflow: TextOverflow.ellipsis,
                          style: T.small.copyWith(color: p.text3),
                        ),
                      ],
                    ),
                  ),
                  if (_loading) ...[const SizedBox(width: 10), const Pulse(size: 16)],
                ],
              ),
            ),
            Expanded(child: WebViewWidget(controller: _c)),
          ],
        ),
      ),
    );
  }
}
