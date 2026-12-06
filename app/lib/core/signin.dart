// Sign in to a provider instead of pasting an API key, the same ways as the desktop app
// (afh/engine/auth.py):
//
//   openrouter    browser (OAuth PKCE); OpenRouter hands back an ordinary API key
//   chatgpt       browser (OAuth PKCE, the Codex CLI client); a ChatGPT plan pays for the tokens,
//                 requests go to the Codex backend's Responses API
//   chatgpt-web   the normal ChatGPT chat: the session of chatgpt.com itself, signed in to inside the
//                 app (screens/chatgpt_signin.dart) or brought from a computer with a share code
//   gemini-web    the Gemini chat (gemini.google.com): the Google cookies of a browser, brought from a computer
//                 with a share code or pasted (Google refuses its sign-in page inside an app's web view)
//   copilot       GitHub device code; the GitHub token buys short-lived Copilot tokens
//   antigravity   browser (Google OAuth with Antigravity's client); the Google account's Antigravity
//                 quota pays for Gemini and Claude models through Google's Cloud Code backend
//   xai           device code; a SuperGrok or X Premium+ plan pays, on xAI's Grok CLI endpoint
//   minimax       device code (+ PKCE); a MiniMax Token Plan pays. minimax-cn is the China site
//   poe           browser (OAuth PKCE); Poe hands back an API key that may expire
//   digitalocean  browser (implicit grant); the access token is the key
//
// The browser ones redirect to http://localhost:<port>/…, so the app listens on the phone's own
// loopback while the sign-in page is open. Tokens live in the keystore (Settings.auth).
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:url_launcher/url_launcher.dart';

import 'ai.dart';
import 'crypt.dart' show uuid4;
import 'relay.dart' show Pc;
import 'store.dart';

// OpenAI's sign-in for open-source agents ("Sign in with ChatGPT", token sharing): AFH registers under its own name,
// the user approves it on OpenAI's page; requests go to the public Responses API with the plan paying.
const _planAuth = 'https://auth.openai.com/api/accounts/authorize';
const _planToken = 'https://auth.openai.com/api/accounts/oauth/token';
const planBase = 'https://api.openai.com/v1';
const _planScope = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct';
const _planName = 'Agent Flow Harness';

const _chatgptClient = 'app_EMoamEEZ73f0CkXaXp7hrann';
const _chatgptAuth = 'https://auth.openai.com/oauth/authorize';
const _chatgptToken = 'https://auth.openai.com/oauth/token';
const _chatgptPort = 1455; // the redirect URI registered for this client
const chatgptBase = 'https://chatgpt.com/backend-api/codex';

const chatgptWebBase = 'https://chatgpt.com';
const geminiWebBase = 'https://gemini.google.com';
const _chromeUa = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const _sessionCookie = '__Secure-next-auth.session-token';

const _copilotClient = 'Iv1.b507a08c87ecfe98';
const copilotBase = 'https://api.githubcopilot.com';
const _copilotHeaders = {
  'editor-version': 'vscode/1.99.0',
  'editor-plugin-version': 'copilot-chat/0.26.0',
  'copilot-integration-id': 'vscode-chat',
  'user-agent': 'GitHubCopilotChat/0.26.0',
};

const _antigravityClient = '1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com';
const _antigravitySecret = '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'; // an installed-app client: the secret is public
const _antigravityScopes =
    'https://www.googleapis.com/auth/cloud-platform https://www.googleapis.com/auth/userinfo.email '
    'https://www.googleapis.com/auth/userinfo.profile https://www.googleapis.com/auth/cclog https://www.googleapis.com/auth/experimentsandconfigs';
const _antigravityPort = 51121; // the redirect URI registered for this client
const antigravityBase = 'https://daily-cloudcode-pa.googleapis.com';
const _antigravityVersion = '2.24.0';
const antigravityUa = 'antigravity/hub/$_antigravityVersion (aidev_client; os_type=darwin; arch=arm64; cl=1000335682)';
const _googleToken = 'https://oauth2.googleapis.com/token';

const _deviceGrant = 'urn:ietf:params:oauth:grant-type:device_code';
const _afhUa = 'agent-flow-harness';
const _agent = {'accept': 'application/json', 'user-agent': _afhUa};

const _xaiClient = 'b1a00492-073a-47ea-816f-4c329264a828';
const _xaiIssuer = 'https://auth.x.ai/oauth2';
const _xaiScope = 'openid profile email offline_access grok-cli:access api:access';
const xaiBase = 'https://cli-chat-proxy.grok.com/v1'; // the subscription's endpoint; api.x.ai answers 0/0 for it
const _grokCli = '1.0.13'; // the oldest Grok CLI the endpoint accepts; raised from its 426 answer when needed

const _minimaxClient = '78257093-7e40-4613-99e0-527b14b39113';
const _minimaxScope = 'group_id profile model.completion';
const _minimaxSites = {'minimax': 'https://account.minimax.io', 'minimax-cn': 'https://account.minimaxi.com'};

const _poeClient = 'client_728290227fc048cc9262091a1ea197ea';
const _poeIssuer = 'https://poe.com';

const _digitaloceanClient = 'b1a6c5158156caac821fd1b30253ca8acb52454a48fa744420e41889cb589f82';
const _digitaloceanPort = 1456; // the redirect URI registered for this client

/// Sign-ins that keep refreshable tokens (the others end in an ordinary API key).
const signedTypes = {'chatgpt-plan', 'chatgpt', 'copilot', 'antigravity', 'chatgpt-web', 'gemini-web', 'muse-web', 'xai', 'minimax'};

/// Sign-ins that end in an ordinary API key, which may run out.
const keyLogins = {'openrouter': 'OpenRouter', 'poe': 'Poe', 'digitalocean': 'DigitalOcean'};

const _timeout = Duration(minutes: 10);
const _short = Duration(seconds: 30);

String _b64url(List<int> raw) => base64Url.encode(raw).replaceAll('=', '');

List<int> _random(int n) {
  final r = Random.secure();
  return List.generate(n, (_) => r.nextInt(256));
}

(String, String) _pkce() {
  final verifier = _b64url(_random(48));
  return (verifier, _b64url(sha256.convert(ascii.encode(verifier)).bytes));
}

Map<String, dynamic> _claims(String token) {
  try {
    final part = token.split('.')[1];
    return jsonDecode(utf8.decode(base64Url.decode(base64Url.normalize(part)))) as Map<String, dynamic>;
  } catch (_) {
    return {};
  }
}

Map<String, dynamic> _j(http.Response res) {
  try {
    final v = jsonDecode(utf8.decode(res.bodyBytes));
    return v is Map<String, dynamic> ? v : {};
  } catch (_) {
    return {};
  }
}

double _now() => DateTime.now().millisecondsSinceEpoch / 1000;

/// Epoch seconds: from a lifetime in seconds, an epoch in seconds or milliseconds, or the token's own exp.
double _expiry(Map<String, dynamic> tokens, [String field = 'expires_in']) {
  final n = double.tryParse('${tokens[field] ?? ''}') ?? 0;
  if (n > 1e12) return n / 1000;
  if (n > 1e9) return n;
  if (n > 0) return _now() + n;
  final exp = _claims('${tokens['access_token'] ?? ''}')['exp'];
  return exp is num && exp > 1e9 ? exp.toDouble() : _now() + 3600;
}

class _Cancelled implements Exception {}

/// One sign-in in progress. [code] is set for a device flow: the user types it on the service's page.
class SignIn {
  SignIn(this.provider);
  final Provider provider;
  final _cancel = Completer<void>();
  String? code;
  String? codeUrl;
  String codeSite = 'GitHub';
  void Function()? onCode;

  bool get cancelled => _cancel.isCompleted;
  void cancel() {
    if (!_cancel.isCompleted) _cancel.complete();
  }

  /// Runs the whole sign-in; returns the account it signed in to, or null when cancelled.
  Future<String?> run() async {
    try {
      return switch (provider.login) {
        'openrouter' => await _openrouter(),
        'chatgpt-plan' => await _chatgptPlan(),
        'chatgpt' => await _chatgpt(),
        'copilot' => await _copilot(),
        'antigravity' => await _antigravity(),
        'xai' => await _xai(),
        'minimax' || 'minimax-cn' => await _minimax(),
        'poe' => await _poe(),
        'digitalocean' => await _digitalocean(),
        _ => throw AiError('${provider.name} has no sign-in.'),
      };
    } on _Cancelled {
      return null;
    } on AiError {
      rethrow;
    } on TimeoutException {
      throw AiError('The sign-in took too long. Try again.');
    } on SocketException {
      throw AiError('Couldn\'t reach ${provider.name}. Check your connection.');
    } on http.ClientException {
      throw AiError('Couldn\'t reach ${provider.name}. Check your connection.');
    }
  }

  Future<T> _wait<T>(Future<T> f) => Future.any([f, _cancel.future.then<T>((_) => throw _Cancelled())]).timeout(_timeout);

  Future<void> _open(Uri url) => openSignInPage(url);

  void _showCode(Map<String, dynamic> dev, String site, String fallback) {
    code = '${dev['user_code'] ?? ''}';
    codeUrl = '${dev['verification_uri_complete'] ?? dev['verification_uri'] ?? fallback}';
    codeSite = site;
    onCode?.call();
  }

  /// Asks an RFC 8628 token endpoint until the person approves the code (or it runs out).
  Future<Map<String, dynamic>> _pollDevice(Uri url, Map<String, String> form, double interval, double lifetime) async {
    final deadline = _now() + lifetime;
    while (_now() < deadline) {
      await _wait(Future<void>.delayed(Duration(milliseconds: (interval * 1000).round())));
      final res = await http.post(url, headers: _agent, body: form).timeout(_short);
      final data = _j(res);
      if (res.statusCode < 300 && data['access_token'] != null) return data;
      final err = data['error'];
      if (err == 'authorization_pending') continue;
      if (err == 'slow_down') {
        interval += 5;
        continue;
      }
      if (err == 'access_denied' || err == 'authorization_denied') throw AiError('The sign-in was declined.');
      if (err == 'expired_token') break;
      throw AiError('${data['error_description'] ?? err ?? 'The sign-in failed (${res.statusCode})'}');
    }
    throw AiError('The code expired before it was approved. Start the sign-in again.');
  }

  Future<String> _openrouter() async {
    final (verifier, challenge) = _pkce();
    final cb = await _Callback.open('/callback');
    final Map<String, String> query;
    try {
      await _open(
        Uri.https('openrouter.ai', '/auth', {
          'callback_url': 'http://localhost:${cb.port}/callback',
          'code_challenge': challenge,
          'code_challenge_method': 'S256',
        }),
      );
      query = await _wait(cb.result);
    } finally {
      await cb.close();
    }
    if (query['code'] == null) throw AiError(query['error_description'] ?? query['error'] ?? 'OpenRouter returned no code.');
    final res = await http
        .post(
          Uri.parse('https://openrouter.ai/api/v1/auth/keys'),
          headers: {'content-type': 'application/json'},
          body: jsonEncode({'code': query['code'], 'code_verifier': verifier, 'code_challenge_method': 'S256'}),
        )
        .timeout(_short);
    if (res.statusCode >= 300) throw AiError('OpenRouter refused the sign-in (${res.statusCode}).');
    final key = _j(res)['key'] as String?;
    if (key == null || key.isEmpty) throw AiError('OpenRouter returned no key.');
    await Settings.i.setKey(provider.id, key);
    return 'OpenRouter account';
  }

  Future<String> _chatgptPlan() async {
    final (verifier, challenge) = _pkce();
    final state = _b64url(_random(24)), nonce = _b64url(_random(24));
    final cb = await _Callback.open('/auth/callback');
    final redirect = 'http://127.0.0.1:${cb.port}/auth/callback'; // 127.0.0.1, never localhost (OpenAI's rule)
    final Map<String, String> query;
    try {
      await _open(
        Uri.parse(_planAuth).replace(
          queryParameters: {
            'client_id': 'dynamic_agent_client',
            'agent_name_hint': _planName,
            'ext_agent_host_id': await Settings.i.openaiHost(),
            'response_type': 'code',
            'redirect_uri': redirect,
            'scope': _planScope,
            'resource': planBase,
            'state': state,
            'nonce': nonce,
            'code_challenge_method': 'S256',
            'code_challenge': challenge,
          },
        ),
      );
      query = await _wait(cb.result);
    } finally {
      await cb.close();
    }
    if (query['state'] != state) throw AiError('The sign-in answer did not match this request. Try again.');
    if (query['error'] != null) throw AiError(query['error_description'] ?? (query['error'] == 'access_denied' ? 'You said no on OpenAI\'s page.' : '${query['error']}'));
    final client = query['client_id'] ?? '';
    if (query['code'] == null || !client.startsWith('oaiapp_')) throw AiError('OpenAI didn\'t finish registering AFH. Try again.');
    final res = await http
        .post(
          Uri.parse(_planToken),
          headers: _agent,
          body: {'grant_type': 'authorization_code', 'client_id': client, 'code': query['code']!, 'code_verifier': verifier, 'redirect_uri': redirect, 'resource': planBase},
        )
        .timeout(_short);
    final data = _j(res);
    if (res.statusCode >= 300 || data['access_token'] == null) throw AiError('OpenAI refused the sign-in (${res.statusCode}).');
    if (!'${data['scope'] ?? ''}'.split(' ').contains('chatgpt.tokens.use.direct')) {
      throw AiError('Signed in, but this account can\'t share its ChatGPT plan with apps (Go, Plus, Pro or Business needed, and a Business admin must allow it).');
    }
    final claims = _claims('${data['id_token'] ?? ''}');
    if (claims['nonce'] != null && claims['nonce'] != nonce) throw AiError('The sign-in answer did not match this request. Try again.');
    final auth = _planTokens(data, const {}, client);
    await Settings.i.setAuth(provider.id, auth);
    return '${auth['account']}';
  }

  Future<String> _chatgpt() async {
    final (verifier, challenge) = _pkce();
    final state = _b64url(_random(24));
    const redirect = 'http://localhost:$_chatgptPort/auth/callback';
    final cb = await _Callback.open('/auth/callback', port: _chatgptPort);
    final Map<String, String> query;
    try {
      await _open(
        Uri.parse(_chatgptAuth).replace(
          queryParameters: {
            'response_type': 'code',
            'client_id': _chatgptClient,
            'redirect_uri': redirect,
            'scope': 'openid profile email offline_access',
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'id_token_add_organizations': 'true',
            'codex_cli_simplified_flow': 'true',
            'state': state,
            'originator': 'codex_cli_rs',
          },
        ),
      );
      query = await _wait(cb.result);
    } finally {
      await cb.close();
    }
    if (query['state'] != state) throw AiError('The sign-in answer did not match this request. Try again.');
    if (query['code'] == null) throw AiError(query['error_description'] ?? 'OpenAI returned no code.');
    final res = await http
        .post(
          Uri.parse(_chatgptToken),
          body: {
            'grant_type': 'authorization_code',
            'code': query['code']!,
            'redirect_uri': redirect,
            'client_id': _chatgptClient,
            'code_verifier': verifier,
          },
        )
        .timeout(_short);
    if (res.statusCode >= 300) throw AiError('OpenAI refused the sign-in (${res.statusCode}).');
    final auth = _chatgptTokens(_j(res), const {});
    if ((auth['account_id'] as String).isEmpty) throw AiError('This OpenAI account has no ChatGPT plan attached.');
    await Settings.i.setAuth(provider.id, auth);
    return auth['account'] as String;
  }

  Future<String> _copilot() async {
    final c = http.Client();
    try {
      final res = await c
          .post(
            Uri.parse('https://github.com/login/device/code'),
            headers: {'accept': 'application/json', 'content-type': 'application/json'},
            body: jsonEncode({'client_id': _copilotClient, 'scope': 'read:user'}),
          )
          .timeout(_short);
      if (res.statusCode >= 300) throw AiError('GitHub refused the sign-in (${res.statusCode}).');
      final dev = _j(res);
      _showCode(dev, 'GitHub', 'https://github.com/login/device');
      var interval = (dev['interval'] as num?)?.toInt() ?? 5;
      final deadline = DateTime.now().add(_timeout);
      String gh;
      while (true) {
        await _wait(Future<void>.delayed(Duration(seconds: interval)));
        if (DateTime.now().isAfter(deadline)) throw TimeoutException('device code');
        final r = await c.post(
          Uri.parse('https://github.com/login/oauth/access_token'),
          headers: {'accept': 'application/json', 'content-type': 'application/json'},
          body: jsonEncode({'client_id': _copilotClient, 'device_code': dev['device_code'], 'grant_type': _deviceGrant}),
        );
        final data = _j(r);
        if (data['access_token'] != null) {
          gh = data['access_token'] as String;
          break;
        }
        final err = data['error'];
        if (err == 'slow_down') {
          interval += 5;
        } else if (err != 'authorization_pending') {
          throw AiError(data['error_description'] as String? ?? '$err');
        }
      }
      final user = await c.get(Uri.parse('https://api.github.com/user'), headers: {'authorization': 'token $gh'});
      final login = user.statusCode < 300 ? (_j(user)['login'] as String? ?? '') : '';
      // fails here, not on the first message, when the account has no Copilot
      final auth = await _copilotToken({'type': 'copilot', 'github': gh, 'account': login});
      await Settings.i.setAuth(provider.id, auth);
      return login;
    } finally {
      c.close();
    }
  }

  Future<String> _antigravity() async {
    final (verifier, challenge) = _pkce();
    final state = _b64url(_random(24));
    const redirect = 'http://localhost:$_antigravityPort/oauth-callback';
    final cb = await _Callback.open('/oauth-callback', port: _antigravityPort);
    final Map<String, String> query;
    try {
      await _open(
        Uri.https('accounts.google.com', '/o/oauth2/v2/auth', {
          'client_id': _antigravityClient,
          'response_type': 'code',
          'redirect_uri': redirect,
          'scope': _antigravityScopes,
          'code_challenge': challenge,
          'code_challenge_method': 'S256',
          'state': state,
          'access_type': 'offline',
          'prompt': 'select_account consent',
        }),
      );
      query = await _wait(cb.result);
    } finally {
      await cb.close();
    }
    if (query['state'] != state) throw AiError('The sign-in answer did not match this request. Try again.');
    if (query['code'] == null) throw AiError(query['error_description'] ?? query['error'] ?? 'Google returned no code.');
    final res = await http
        .post(
          Uri.parse(_googleToken),
          body: {
            'client_id': _antigravityClient,
            'client_secret': _antigravitySecret,
            'code': query['code']!,
            'grant_type': 'authorization_code',
            'redirect_uri': redirect,
            'code_verifier': verifier,
          },
        )
        .timeout(_short);
    if (res.statusCode >= 300) throw AiError('Google refused the sign-in (${res.statusCode}).');
    final tokens = _j(res);
    if ('${tokens['refresh_token'] ?? ''}'.isEmpty) throw AiError('Google returned no refresh token. Try again.');
    final access = '${tokens['access_token']}';
    final info = await http.get(Uri.parse('https://www.googleapis.com/oauth2/v1/userinfo?alt=json'), headers: {'authorization': 'Bearer $access'}).timeout(_short);
    final account = info.statusCode < 300 ? '${_j(info)['email'] ?? ''}' : '';
    final project = await antigravityProject(access);
    await Settings.i.setAuth(provider.id, {
      'type': 'antigravity',
      'access': access,
      'refresh': tokens['refresh_token'],
      'expires': _now() + ((tokens['expires_in'] as num?) ?? 3600),
      'account': account,
      'project': project,
    });
    return account;
  }

  Future<String> _xai() async {
    final res = await http.post(Uri.parse('$_xaiIssuer/device/code'), headers: _agent, body: {'client_id': _xaiClient, 'scope': _xaiScope, 'referrer': _afhUa}).timeout(_short);
    if (res.statusCode >= 300) throw AiError('xAI refused the sign-in (${res.statusCode}).');
    final dev = _j(res);
    _showCode(dev, 'xAI', 'https://accounts.x.ai/oauth2/device');
    final tokens = await _pollDevice(
      Uri.parse('$_xaiIssuer/token'),
      {'grant_type': _deviceGrant, 'client_id': _xaiClient, 'device_code': '${dev['device_code']}'},
      max(((dev['interval'] as num?) ?? 5).toDouble(), 1),
      ((dev['expires_in'] as num?) ?? 900).toDouble(),
    );
    if ('${tokens['refresh_token'] ?? ''}'.isEmpty) throw AiError('xAI returned no refresh token. Try again.');
    var account = '${_claims('${tokens['id_token'] ?? ''}')['email'] ?? ''}';
    if (account.isEmpty) {
      final info = await http.get(Uri.parse('$_xaiIssuer/userinfo'), headers: {..._agent, 'authorization': 'Bearer ${tokens['access_token']}'}).timeout(_short);
      account = info.statusCode < 300 ? '${_j(info)['email'] ?? ''}' : '';
    }
    await Settings.i.setAuth(provider.id, _xaiAuth(tokens, {'account': account}));
    return account;
  }

  Future<String> _minimax() async {
    final site = _minimaxSites[provider.login]!;
    final (verifier, challenge) = _pkce();
    final state = _b64url(_random(16));
    final res = await http
        .post(
          Uri.parse('$site/oauth2/device/code'),
          headers: {..._agent, 'x-request-id': uuid4()},
          body: {'response_type': 'code', 'client_id': _minimaxClient, 'scope': _minimaxScope, 'code_challenge': challenge, 'code_challenge_method': 'S256', 'state': state},
        )
        .timeout(_short);
    final dev = _j(res);
    if (res.statusCode >= 300 || '${dev['user_code'] ?? ''}'.isEmpty) throw AiError('MiniMax refused the sign-in: ${_minimaxError(dev, res)}');
    if (dev['state'] != state) throw AiError('The sign-in answer did not match this request. Try again.');
    _showCode(dev, 'MiniMax', site);
    final deadline = dev['expired_in'] != null ? _expiry(dev, 'expired_in') : _now() + 600;
    final interval = max((((dev['interval'] as num?) ?? 2000) / 1000).toDouble(), 2.0);
    Map<String, dynamic> tokens;
    while (true) {
      if (_now() >= deadline) throw AiError('The code expired before it was approved. Start the sign-in again.');
      await _wait(Future<void>.delayed(Duration(milliseconds: (interval * 1000).round())));
      final poll = await http
          .post(
            Uri.parse('$site/oauth2/token'),
            headers: _agent,
            body: {'grant_type': 'urn:ietf:params:oauth:grant-type:user_code', 'client_id': _minimaxClient, 'user_code': '${dev['user_code']}', 'code_verifier': verifier},
          )
          .timeout(_short);
      tokens = _j(poll);
      if (poll.statusCode >= 300 || tokens['status'] == 'error') throw AiError('MiniMax sign-in failed: ${_minimaxError(tokens, poll)}');
      if (tokens['status'] == 'success') break;
    }
    if ('${tokens['access_token'] ?? ''}'.isEmpty || '${tokens['refresh_token'] ?? ''}'.isEmpty) throw AiError('MiniMax returned an incomplete sign-in. Try again.');
    await Settings.i.setAuth(provider.id, _minimaxAuth(tokens, {'account': 'MiniMax account', 'token_url': '$site/oauth2/token'}));
    return 'MiniMax account';
  }

  Future<String> _poe() async {
    final (verifier, challenge) = _pkce();
    final state = _b64url(_random(24));
    final cb = await _Callback.open('/callback');
    final redirect = 'http://127.0.0.1:${cb.port}/callback';
    final Map<String, String> query;
    try {
      await _open(
        Uri.parse('$_poeIssuer/oauth/authorize').replace(
          queryParameters: {
            'response_type': 'code',
            'client_id': _poeClient,
            'redirect_uri': redirect,
            'scope': 'apikey:create',
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'state': state,
          },
        ),
      );
      query = await _wait(cb.result);
    } finally {
      await cb.close();
    }
    if (query['error'] != null && query['state'] == state) throw AiError(query['error_description'] ?? query['error']!);
    if (query['state'] != state || (query['iss'] != null && query['iss'] != _poeIssuer)) throw AiError('The sign-in answer did not match this request. Try again.');
    if (query['code'] == null) throw AiError(query['error_description'] ?? query['error'] ?? 'Poe returned no code.');
    final res = await http
        .post(
          Uri.parse('https://api.poe.com/token'),
          headers: {'accept': 'application/json'},
          body: {'grant_type': 'authorization_code', 'client_id': _poeClient, 'code': query['code']!, 'redirect_uri': redirect, 'code_verifier': verifier},
        )
        .timeout(_short);
    final data = _j(res);
    final key = '${data['api_key'] ?? ''}'.trim();
    if (res.statusCode >= 300 || key.isEmpty) throw AiError('Poe refused the sign-in: ${data['error_description'] ?? data['error'] ?? res.statusCode}');
    final life = (data['api_key_expires_in'] as num?)?.toDouble() ?? 0;
    await Settings.i.setKey(provider.id, key);
    await Settings.i.setAuth(provider.id, {'type': 'poe', 'account': 'Poe account', 'expires': life > 0 ? _now() + life : 0});
    return 'Poe account';
  }

  Future<String> _digitalocean() async {
    final state = _b64url(_random(24));
    const redirect = 'http://localhost:$_digitaloceanPort/auth/callback';
    final cb = await _Callback.open('/auth/callback', port: _digitaloceanPort, postPath: '/auth/token');
    final Map<String, String> data;
    try {
      await _open(
        Uri.https('cloud.digitalocean.com', '/v1/oauth/authorize', {
          'response_type': 'token',
          'client_id': _digitaloceanClient,
          'redirect_uri': redirect,
          'scope': 'genai:read inference:query',
          'state': state,
        }),
      );
      data = await _wait(cb.result);
    } finally {
      await cb.close();
    }
    if (data['error'] != null) throw AiError(data['error_description'] ?? data['error']!);
    if (data['state'] != state) throw AiError('The sign-in answer did not match this request. Try again.');
    final token = data['access_token'] ?? '';
    if (token.isEmpty) throw AiError('DigitalOcean returned no token.');
    final life = double.tryParse(data['expires_in'] ?? '') ?? 0;
    await Settings.i.setKey(provider.id, token);
    await Settings.i.setAuth(provider.id, {'type': 'digitalocean', 'account': 'DigitalOcean account', 'expires': _now() + (life > 0 ? life : 30 * 86400)});
    return 'DigitalOcean account';
  }
}

String _minimaxError(Map<String, dynamic> data, http.Response res) {
  final base = data['base_resp'];
  return '${(base is Map ? base['status_msg'] : null) ?? data['error_description'] ?? data['error'] ?? res.statusCode}';
}

Map<String, dynamic> _planTokens(Map<String, dynamic> tokens, Map<String, dynamic> old, String client) => {
  ...old,
  'type': 'chatgpt-plan',
  'client_id': client,
  'access': tokens['access_token'] ?? old['access'] ?? '',
  'refresh': tokens['refresh_token'] ?? old['refresh'] ?? '',
  'id_token': tokens['id_token'] ?? old['id_token'] ?? '',
  'expires': _now() + ((tokens['expires_in'] as num?) ?? 3600),
  'account': _claims('${tokens['id_token'] ?? ''}')['email'] ?? old['account'] ?? '',
};

Map<String, dynamic> _chatgptTokens(Map<String, dynamic> tokens, Map<String, dynamic> old) {
  var claims = _claims(tokens['id_token'] as String? ?? '');
  if (claims.isEmpty) claims = _claims(tokens['access_token'] as String? ?? '');
  final info = claims['https://api.openai.com/auth'] as Map? ?? {};
  return {
    'type': 'chatgpt',
    'access': tokens['access_token'] ?? old['access'] ?? '',
    'refresh': tokens['refresh_token'] ?? old['refresh'] ?? '',
    'id_token': tokens['id_token'] ?? old['id_token'] ?? '',
    'expires': _now() + ((tokens['expires_in'] as num?) ?? 3600),
    'account_id': info['chatgpt_account_id'] ?? old['account_id'] ?? '',
    'plan': info['chatgpt_plan_type'] ?? old['plan'] ?? '',
    'account': claims['email'] ?? old['account'] ?? '',
  };
}

Map<String, dynamic> _xaiAuth(Map<String, dynamic> tokens, Map<String, dynamic> old) => {
  ...old,
  'type': 'xai',
  'access': tokens['access_token'] ?? old['access'] ?? '',
  'refresh': tokens['refresh_token'] ?? old['refresh'] ?? '',
  'expires': _expiry(tokens),
  'account': old['account'] ?? '',
};

Map<String, dynamic> _minimaxAuth(Map<String, dynamic> tokens, Map<String, dynamic> old) => {
  'type': 'minimax',
  'access': tokens['access_token'] ?? old['access'] ?? '',
  'refresh': tokens['refresh_token'] ?? old['refresh'] ?? '',
  'expires': _expiry(tokens, 'expired_in'),
  'token_url': old['token_url'] ?? '',
  'account': old['account'] ?? '',
};

Future<Map<String, dynamic>> _copilotToken(Map<String, dynamic> auth) async {
  final res = await http
      .get(
        Uri.parse('https://api.github.com/copilot_internal/v2/token'),
        headers: {'authorization': 'token ${auth['github']}', 'accept': 'application/json', ..._copilotHeaders},
      )
      .timeout(_short);
  if (res.statusCode == 401) throw AiError('GitHub sign-in expired. Sign in to Copilot again in You → Models.');
  if (res.statusCode >= 300) throw AiError('This GitHub account has no Copilot access (${res.statusCode}).');
  final data = _j(res);
  final api = ((data['endpoints'] as Map?)?['api'] as String? ?? copilotBase).replaceAll(RegExp(r'/+$'), '');
  return {...auth, 'access': data['token'] ?? '', 'expires': (data['expires_at'] as num?)?.toDouble() ?? _now() + 1500, 'api': api};
}

// ---- Google Antigravity: the project the account's quota lives in ----

String _projectId(dynamic v) {
  final id = v is Map ? v['id'] : v;
  return id is String ? id.trim() : '';
}

String _googleError(http.Response res) {
  final e = _j(res)['error'];
  return '${(e is Map ? e['message'] : null) ?? res.statusCode}';
}

/// From loadCodeAssist, or made by onboardUser for an account that never opened Antigravity.
Future<String> antigravityProject(String access) async {
  final h = {'authorization': 'Bearer $access', 'content-type': 'application/json', 'user-agent': antigravityUa};
  final res = await http
      .post(
        Uri.parse('$antigravityBase/v1internal:loadCodeAssist'),
        headers: h,
        body: jsonEncode({
          'metadata': {'ideType': 'ANTIGRAVITY'},
        }),
      )
      .timeout(_short);
  if (res.statusCode == 403) throw AiError('Google refused Antigravity for this account: ${_googleError(res)}');
  final data = res.statusCode < 300 ? _j(res) : <String, dynamic>{};
  final found = _projectId(data['cloudaicompanionProject']);
  if (found.isNotEmpty) return found;
  final tiers = [for (final t in (data['allowedTiers'] as List? ?? const [])) if (t is Map) t];
  final tier =
      tiers.where((t) => t['isDefault'] == true && t['id'] != null).map((t) => '${t['id']}').firstOrNull ??
      (tiers.isNotEmpty && tiers.first['id'] != null ? '${tiers.first['id']}' : null) ??
      (data['currentTier'] is Map ? (data['currentTier'] as Map)['id'] as String? : null) ??
      'free-tier';
  final body = jsonEncode({
    'tier_id': tier,
    'metadata': {'ide_type': 'ANTIGRAVITY', 'ide_version': _antigravityVersion, 'ide_name': 'antigravity'},
  });
  for (var i = 0; i < 10; i++) {
    final r = await http.post(Uri.parse('$antigravityBase/v1internal:onboardUser'), headers: h, body: body).timeout(_short);
    if (r.statusCode >= 300) throw AiError('Google could not set up Antigravity for this account: ${_googleError(r)}');
    final payload = _j(r);
    if (payload['done'] == true) {
      final made = _projectId((payload['response'] as Map?)?['cloudaicompanionProject']);
      if (made.isNotEmpty) return made;
      break;
    }
    await Future<void>.delayed(const Duration(seconds: 3));
  }
  throw AiError('Google did not finish setting up Antigravity for this account. Open Antigravity once, then sign in again.');
}

/// Google moved the account's quota to another project: ask again which. True when it changed (and is saved).
Future<bool> recheckAntigravityProject(Provider p) async {
  final auth = Settings.i.auth[p.id];
  if (auth == null) return false;
  try {
    final project = await antigravityProject('${auth['access'] ?? ''}');
    if (project.isEmpty || project == auth['project']) return false;
    await Settings.i.setAuth(p.id, {...auth, 'project': project}, quiet: true);
    return true;
  } catch (_) {
    return false;
  }
}

/// Grok's endpoint answers 426 "update to version X or later" when it wants a newer Grok CLI:
/// remember that version; true when the request should be sent again.
Future<bool> noteGrokVersion(Provider p, int status, String body) async {
  final auth = Settings.i.auth[p.id];
  if (status != 426 || auth == null || auth['type'] != 'xai') return false;
  final found = RegExp(r'version\s+v?(\d+(?:\.\d+){1,3})').firstMatch(body);
  if (found == null || found[1] == (auth['client_version'] ?? _grokCli)) return false;
  await Settings.i.setAuth(p.id, {...auth, 'client_version': found[1]}, quiet: true);
  return true;
}

// ---- ChatGPT (chat): the session of chatgpt.com ----

double _webExpiry(dynamic expires) {
  final at = expires is String && expires.isNotEmpty ? DateTime.tryParse(expires) : null;
  return at != null ? at.millisecondsSinceEpoch / 1000 : _now() + 9 * 86400;
}

/// /api/auth/session hands back the session cookie with a later expiry; keep that one, so the
/// sign-in lasts as long as it does in the browser.
String _freshSession(Map<String, dynamic> data, String old) {
  final next = data['sessionToken'];
  return next is String && next.length > 20 ? next : old;
}

Map<String, dynamic> _webAuth(Map<String, dynamic> data, Map<String, dynamic> old) {
  final account = data['account'] is Map ? data['account'] as Map : const {};
  final workspace = account['structure'] == 'workspace' && '${account['id'] ?? ''}'.isNotEmpty ? '${account['id']}' : '';
  final plan = '${account['planType'] ?? (account['plan'] is Map ? (account['plan'] as Map)['type'] : null) ?? old['plan'] ?? ''}';
  return {
    ...old,
    'type': 'chatgpt-web',
    'access': data['accessToken'] ?? '',
    'expires': _webExpiry(data['expires']),
    'session_token': _freshSession(data, '${old['session_token'] ?? ''}'),
    'account_id': workspace.isNotEmpty ? workspace : (old['account_id'] ?? ''),
    'account': (data['user'] is Map ? (data['user'] as Map)['email'] : null) ?? old['account'] ?? '',
    'plan': plan,
  };
}

/// Saves a ChatGPT web session as this provider's sign-in. [session] is what chatgpt.com's own
/// /api/auth/session answered inside the sign-in page; without it, [sessionToken] is checked first.
Future<String> saveChatgptWeb(Provider p, {Map<String, dynamic>? session, String sessionToken = '', String deviceId = '', required String ua}) async {
  final old = {'device_id': deviceId.isNotEmpty ? deviceId : uuid4(), 'ua': ua, 'session_token': sessionToken};
  var data = session;
  if (data == null) {
    if (sessionToken.length < 20) throw AiError('No ChatGPT session was found. Sign in at chatgpt.com first.');
    final res = await http
        .get(
          Uri.parse('$chatgptWebBase/api/auth/session'),
          headers: {'user-agent': ua, 'accept': '*/*', 'cookie': '$_sessionCookie=$sessionToken', 'oai-device-id': '${old['device_id']}'},
        )
        .timeout(_short);
    if (res.statusCode != 200) throw AiError('ChatGPT did not accept that session (${res.statusCode}). Sign in to chatgpt.com again.');
    data = _j(res);
  }
  if ('${data['accessToken'] ?? ''}'.length < 20) throw AiError('That session is not signed in to ChatGPT.');
  final auth = _webAuth(data, old);
  await Settings.i.setAuth(p.id, auth);
  return '${auth['account']}';
}

// ---- Gemini (web): the Google cookies of gemini.google.com ----

const _geminiKeep = {
  '__Secure-1PSID', '__Secure-1PSIDTS', '__Secure-1PSIDCC', '__Secure-1PAPISID', '__Secure-3PSID', '__Secure-3PSIDTS', '__Secure-3PSIDCC',
  '__Secure-3PAPISID', 'SID', 'HSID', 'SSID', 'APISID', 'SAPISID', 'NID', 'AEC', 'SIDCC', '__Secure-ENID', 'SOCS', 'OSID', '__Secure-OSID',
};

/// The Google cookies in a paste: a Cookie line, name=value lines, DevTools rows or a cookie-export JSON.
Map<String, String> geminiCookies(String text) {
  final jar = <String, String>{};
  final s = text.trim();
  if (s.startsWith('[') || s.startsWith('{')) {
    try {
      final d = jsonDecode(s);
      if (d is List) {
        for (final c in d) {
          if (c is Map && _geminiKeep.contains('${c['name']}')) jar['${c['name']}'] = '${c['value'] ?? ''}';
        }
      } else if (d is Map) {
        d.forEach((k, v) => _geminiKeep.contains('$k') && v is String ? jar['$k'] = v : null);
      }
    } catch (_) {}
  }
  if (jar.isEmpty) {
    for (var line in s.split(RegExp(r'[\r\n]+'))) {
      line = line.trim();
      if (line.toLowerCase().startsWith('cookie:')) line = line.substring(7).trim();
      final cells = line.split('\t');
      if (cells.length > 1 && _geminiKeep.contains(cells[0].trim())) {
        jar[cells[0].trim()] = cells[1].trim();
        continue;
      }
      for (final part in line.split(';')) {
        final i = part.indexOf('=');
        if (i > 0 && _geminiKeep.contains(part.substring(0, i).trim())) jar[part.substring(0, i).trim()] = part.substring(i + 1).trim().replaceAll('"', '');
      }
    }
  }
  return jar;
}

String _cookieLine(Map jar) => jar.entries.where((e) => '${e.value}'.isNotEmpty).map((e) => '${e.key}=${e.value}').join('; ');

String _wiz(String page, String key) => RegExp('"$key":\\s*"(.*?)"').firstMatch(page)?.group(1) ?? '';

/// The saved cookies as [name, value, domain] rows (older sign-ins kept only {name: value}).
List<List<String>> _geminiRows(Map<String, dynamic> auth) {
  final rows = <List<String>>[
    for (final r in (auth['jar'] as List? ?? const []))
      if (r is List && r.length >= 3) ['${r[0]}', '${r[1]}', '${r[2]}'],
  ];
  if (rows.isEmpty) {
    (auth['cookies'] as Map? ?? const {}).forEach((k, v) => rows.add(['$k', '$v', '$k' == 'OSID' || '$k' == '__Secure-OSID' ? 'gemini.google.com' : '.google.com']));
  }
  return rows;
}

bool _cookieFits(String domain, String host) => domain.startsWith('.') ? host == domain.substring(1) || host.endsWith(domain) : host == domain;

/// Opens gemini.google.com/app with the cookies and reads the page's request values (SNlM0e and friends). When
/// Gemini's own session (OSID) is old, Gemini sends the request through accounts.google.com's passive sign-in for a
/// fresh one: each hop is followed by hand, with each cookie sent only to its own domain, and every cookie Google
/// sets on the way is kept. Only a page that ends on gemini.google.com counts.
Future<Map<String, dynamic>> _geminiSession(Map<String, dynamic> auth, {int? index}) async {
  final rows = _geminiRows(auth);
  final ua = '${auth['ua'] ?? _chromeUa}';
  final at0 = index ?? ((auth['authuser'] as num?)?.toInt() ?? 0);
  final client = HttpClient()..userAgent = ua;
  var url = Uri.parse('$geminiWebBase${geminiPath(at0)}/app');
  var page = '';
  try {
    for (var hop = 0; hop < 8; hop++) {
      final req = await client.getUrl(url).timeout(_short);
      req.followRedirects = false;
      req.headers.set('cookie', rows.where((r) => _cookieFits(r[2], url.host)).map((r) => '${r[0]}=${r[1]}').join('; '));
      req.headers.set('accept-language', 'en-US,en;q=0.9');
      final res = await req.close().timeout(_short);
      for (final line in res.headers['set-cookie'] ?? const <String>[]) {
        final parts = line.split(';');
        final eq = parts.first.indexOf('=');
        if (eq <= 0) continue;
        final name = parts.first.substring(0, eq).trim(), value = parts.first.substring(eq + 1).trim();
        var domain = url.host;
        for (final a in parts.skip(1)) {
          final kv = a.trim();
          if (kv.toLowerCase().startsWith('domain=')) domain = '.${kv.substring(7).trim().replaceFirst(RegExp(r'^\.'), '')}';
        }
        rows.removeWhere((r) => r[0] == name && r[2] == domain);
        if (value.isNotEmpty) rows.add([name, value, domain]);
      }
      if (res.isRedirect) {
        final loc = res.headers.value('location');
        await res.drain<void>();
        if (loc == null) break;
        url = url.resolve(loc);
        continue;
      }
      page = await res.transform(utf8.decoder).join().timeout(_short);
      break;
    }
  } finally {
    client.close(force: true);
  }
  final at = _wiz(page, 'SNlM0e'), bl = _wiz(page, 'cfb2h');
  if (at.isEmpty || url.host != 'gemini.google.com' || !(bl.startsWith('boq_assistant') || bl.startsWith('boq_gemini')) ||
      (at0 > 0 && !url.path.startsWith('/u/$at0/'))) {
    throw AiError('Gemini didn\'t accept that Google sign-in. Make sure you are signed in at gemini.google.com, then connect Gemini (web) again.');
  }
  final cookies = <String, String>{};
  for (final r in [...rows.where((r) => r[2] != 'gemini.google.com'), ...rows.where((r) => r[2] == 'gemini.google.com')]) {
    if (_cookieFits(r[2], 'gemini.google.com')) cookies[r[0]] = r[1];
  }
  return {
    ...auth,
    'type': 'gemini-web',
    'ua': ua,
    'jar': rows,
    'cookies': cookies,
    'access': at,
    'bl': bl,
    'fsid': _wiz(page, 'FdrFJe'),
    'lang': _wiz(page, 'TuX5cc').isEmpty ? 'en' : _wiz(page, 'TuX5cc'),
    'account': _wiz(page, 'oPEP7c').isEmpty ? (auth['account'] ?? '') : _wiz(page, 'oPEP7c'),
    'authuser': at0,
    'expires': _now() + 30 * 60,
  };
}

/// Google keeps up to eight accounts signed in at once in one browser: /u/0 … /u/7.
const geminiAccounts = 8;

/// The address prefix of the Google account at that place in the browser's list ('' for the first).
String geminiPath(Object? index) {
  final n = index is num ? index.toInt() : int.tryParse('${index ?? ''}') ?? 0;
  return n > 0 && n < geminiAccounts ? '/u/$n' : '';
}

/// Every Google account the pasted cookies are signed in to that opens Gemini, in the browser's order. The first is
/// opened first (it renews Gemini's own session), the rest together; the same address twice is kept once.
Future<List<Map<String, dynamic>>> geminiWebAccounts(String pasted) async {
  final jar = geminiCookies(pasted);
  if ((jar['__Secure-1PSID'] ?? '').length < 20) throw AiError('No __Secure-1PSID cookie found. Copy it (and __Secure-1PSIDTS) from gemini.google.com.');
  final first = await _geminiSession({
    'jar': [
      for (final e in jar.entries) [e.key, e.value, e.key == 'OSID' || e.key == '__Secure-OSID' ? 'gemini.google.com' : '.google.com'],
    ],
    'ua': _chromeUa,
  }, index: 0);
  final rest = await Future.wait([
    for (var n = 1; n < geminiAccounts; n++)
      _geminiSession({'jar': first['jar'], 'ua': first['ua']}, index: n).then<Map<String, dynamic>?>((a) => a, onError: (_) => null),
  ]);
  final seen = <String>{};
  return [
    for (final a in [first, ...rest])
      if (a != null && seen.add('${a['account']}'.toLowerCase().isEmpty ? '#${a['authuser']}' : '${a['account']}'.toLowerCase())) a,
  ];
}

/// Saves the chosen Google accounts as this provider's accounts (the same account again only renews it). The phone
/// moves to the next one when one runs out.
Future<void> saveGeminiWebAccounts(Provider p, List<Map<String, dynamic>> chosen) async {
  await Settings.i.addAccounts(p.id, [
    for (final a in chosen) {'auth': a, if ('${a['account'] ?? ''}'.isNotEmpty) 'label': '${a['account']}'},
  ]);
}

const _webSignIn = MethodChannel('afh/websignin');

/// Opens a sign-in page where the person is already signed in. iPhone: Safari's own sign-in sheet
/// (it shares Safari's cookies, unlike an in-app browser, and keeps AFH awake to hear the redirect).
/// Android: a Custom Tab of the default browser, which shares that browser's cookies.
Future<void> openSignInPage(Uri url) async {
  if (Platform.isIOS) {
    try {
      if (await _webSignIn.invokeMethod<bool>('open', {'url': '$url'}) == true) return;
    } catch (_) {}
  }
  if (!await launchUrl(url, mode: LaunchMode.inAppBrowserView)) {
    await launchUrl(url, mode: LaunchMode.externalApplication);
  }
}

/// Closes the sign-in sheet once the sign-in is done.
Future<void> closeSignInPage() async {
  if (Platform.isIOS) {
    try {
      await _webSignIn.invokeMethod<void>('close');
    } catch (_) {}
  }
  try {
    await closeInAppWebView();
  } catch (_) {}
}

/// Opens Google's "Verify your account" page in the phone's browser.
Future<void> openVerify(String url) async {
  final uri = Uri.tryParse(url);
  if (uri == null || uri.scheme != 'https' || !RegExp(r'^(accounts|support|myaccount)\.google\.com$').hasMatch(uri.host)) return;
  await launchUrl(uri, mode: LaunchMode.externalApplication);
}

/// Saves pasted gemini.google.com cookies as this provider's sign-in, once Gemini has accepted them.
Future<String> saveGeminiWeb(Provider p, String pasted) async {
  final jar = geminiCookies(pasted);
  if ((jar['__Secure-1PSID'] ?? '').length < 20) throw AiError('No __Secure-1PSID cookie found. Copy it (and __Secure-1PSIDTS) from gemini.google.com.');
  final auth = await _geminiSession({
    'jar': [
      for (final e in jar.entries) [e.key, e.value, e.key == 'OSID' || e.key == '__Secure-OSID' ? 'gemini.google.com' : '.google.com'],
    ],
    'ua': _chromeUa,
  });
  await Settings.i.setAuth(p.id, auth);
  return '${auth['account']}';
}

/// Google's answer once it has turned Antigravity off for an account.
bool antigravitySuspended(String body) =>
    RegExp(r'disabled in this account for violation of Terms of Service|submit an appeal to continue', caseSensitive: false).hasMatch(body);

const antigravityBlocked =
    'Google turned Antigravity off for this account, so AFH stopped using it (another try could make it permanent). Appeal on Google\'s form if you want it back, then remove this account and sign in again. For Rafiq, use the ChatGPT plan (official sign-in) or a free model.';

/// Never call this sign-in again until it is made afresh.
Future<void> blockSignIn(Provider p, String why) async {
  final auth = Settings.i.auth[p.id];
  if (auth == null) return;
  await Settings.i.setAuth(p.id, {...auth, 'blocked': _now().round(), 'blocked_why': why.length > 300 ? why.substring(0, 300) : why});
}

final _refreshing = <String, Future<Map<String, dynamic>>>{};

Future<Map<String, dynamic>> _refresh(Provider p, Map<String, dynamic> auth) async {
  switch (auth['type']) {
    case 'chatgpt-plan':
      final res = await http
          .post(
            Uri.parse(_planToken),
            headers: _agent,
            body: {'grant_type': 'refresh_token', 'client_id': '${auth['client_id'] ?? ''}', 'refresh_token': '${auth['refresh'] ?? ''}', 'resource': planBase},
          )
          .timeout(_short);
      final data = _j(res);
      if (res.statusCode >= 500 || res.statusCode == 429) throw AiError('OpenAI\'s sign-in is busy. Try again in a minute.');
      if (res.statusCode >= 300 || data['access_token'] == null) {
        throw AiError('Your ChatGPT plan sign-in ended (signed out, or AFH was disconnected on chatgpt.com). Sign in again in You → Models.');
      }
      return _planTokens(data, auth, '${auth['client_id'] ?? ''}');
    case 'chatgpt':
      final res = await http
          .post(
            Uri.parse(_chatgptToken),
            headers: {'content-type': 'application/json'},
            body: jsonEncode({'client_id': _chatgptClient, 'grant_type': 'refresh_token', 'refresh_token': auth['refresh'] ?? '', 'scope': 'openid profile email'}),
          )
          .timeout(_short);
      if (res.statusCode >= 300) throw AiError('ChatGPT sign-in expired. Sign in again in You → Models.');
      return _chatgptTokens(_j(res), auth);
    case 'gemini-web':
      return _geminiSession(auth);
    case 'chatgpt-web':
      const gone = 'ChatGPT session expired. Sign in to ChatGPT again in You → Models.';
      if ('${auth['session_token'] ?? ''}'.length < 20) throw AiError(gone);
      final res = await http
          .get(
            Uri.parse('$chatgptWebBase/api/auth/session'),
            headers: {'user-agent': '${auth['ua'] ?? ''}', 'accept': '*/*', 'cookie': '$_sessionCookie=${auth['session_token']}', 'oai-device-id': '${auth['device_id'] ?? ''}'},
          )
          .timeout(_short);
      final data = res.statusCode == 200 ? _j(res) : <String, dynamic>{};
      if ('${data['accessToken'] ?? ''}'.length < 20) throw AiError(gone);
      return _webAuth(data, auth);
    case 'xai':
      final res = await http.post(Uri.parse('$_xaiIssuer/token'), headers: _agent, body: {'grant_type': 'refresh_token', 'refresh_token': '${auth['refresh'] ?? ''}', 'client_id': _xaiClient}).timeout(_short);
      if (res.statusCode >= 300) throw AiError('xAI sign-in expired. Sign in again in You → Models.');
      return _xaiAuth(_j(res), auth);
    case 'minimax':
      const gone = 'MiniMax sign-in expired. Sign in again in You → Models.';
      final url = '${auth['token_url'] ?? ''}';
      if (!_minimaxSites.values.any(url.startsWith)) throw AiError(gone); // the refresh token only goes back where it came from
      final res = await http.post(Uri.parse(url), headers: _agent, body: {'grant_type': 'refresh_token', 'client_id': _minimaxClient, 'refresh_token': '${auth['refresh'] ?? ''}'}).timeout(_short);
      final data = _j(res);
      if (res.statusCode >= 300 || (data['status'] != null && data['status'] != 'success') || '${data['access_token'] ?? ''}'.isEmpty) throw AiError(gone);
      return _minimaxAuth(data, auth);
    case 'antigravity':
      final res = await http
          .post(Uri.parse(_googleToken), body: {'client_id': _antigravityClient, 'client_secret': _antigravitySecret, 'grant_type': 'refresh_token', 'refresh_token': '${auth['refresh'] ?? ''}'})
          .timeout(_short);
      if (res.statusCode >= 300) throw AiError('Antigravity sign-in expired. Sign in again in You → Models.');
      final data = _j(res);
      return {...auth, 'access': data['access_token'] ?? '', 'expires': _now() + ((data['expires_in'] as num?) ?? 3600), 'refresh': data['refresh_token'] ?? auth['refresh'] ?? ''};
    default:
      return _copilotToken(auth);
  }
}

/// Address and headers for a signed-in provider; refreshes a token that is about to expire.
/// [force] refreshes anyway: the server just said 401 to a token we thought was fine.
Future<(String, Map<String, String>)> signedRequest(Provider p, {bool force = false}) async {
  var auth = Settings.i.auth[p.id];
  if (auth == null || !signedTypes.contains(auth['type'])) throw AiError('Sign in to ${p.name} first in You → Models.');
  if (auth['blocked'] != null) throw AiError(antigravityBlocked);
  if (force || (auth['access'] as String? ?? '').isEmpty || ((auth['expires'] as num?) ?? 0) < _now() + 120) {
    final pending = _refreshing[p.id] ??= _refresh(p, auth).whenComplete(() => _refreshing.remove(p.id));
    auth = await pending;
    await Settings.i.setAuth(p.id, auth, quiet: true);
  }
  final base = {'content-type': 'application/json', 'authorization': 'Bearer ${auth['access']}'};
  switch (auth['type']) {
    case 'chatgpt-plan':
      return (planBase, base);
    case 'chatgpt':
      return (chatgptBase, {...base, 'chatgpt-account-id': '${auth['account_id']}', 'openai-beta': 'responses=experimental', 'originator': 'codex_cli_rs'});
    case 'chatgpt-web':
      return (
        chatgptWebBase,
        {
          ...base,
          'oai-device-id': '${auth['device_id'] ?? ''}',
          'user-agent': '${auth['ua'] ?? ''}',
          'oai-language': 'en-US',
          'origin': chatgptWebBase,
          'referer': '$chatgptWebBase/',
          if ('${auth['account_id'] ?? ''}'.isNotEmpty) 'chatgpt-account-id': '${auth['account_id']}',
        },
      );
    case 'gemini-web':
      final gbase = '$geminiWebBase${geminiPath(auth['authuser'])}'; // /u/N: the Google account's place in the browser
      return (gbase, {'cookie': _cookieLine(auth['cookies'] as Map? ?? const {}), 'user-agent': '${auth['ua'] ?? _chromeUa}', 'origin': geminiWebBase, 'referer': '$gbase/', 'x-same-domain': '1'});
    case 'antigravity':
      return (antigravityBase, {...base, 'user-agent': antigravityUa});
    case 'xai':
      return (xaiBase, {...base, 'x-grok-client-version': '${auth['client_version'] ?? _grokCli}', 'x-grok-req-id': uuid4()});
    case 'minimax': // Bearer on MiniMax's Anthropic-style endpoint, in place of x-api-key
      return (p.baseUrl(), {...base, 'anthropic-version': '2023-06-01'});
    default:
      return ((auth['api'] as String?) ?? copilotBase, {...base, 'openai-intent': 'conversation-edits', ..._copilotHeaders});
  }
}

/// Signs Rafiq's own machine (a server with no browser) in to the ChatGPT plan, in this phone's browser: that machine
/// starts the sign-in with this phone's loopback port as the way back, and the phone passes the page's answer on. The
/// tokens are made for that machine and stay there: nothing is copied between devices, so neither one's refresh
/// spoils the other's (OpenAI's plan sharing is one sign-in per host).
class HostPlanSignIn {
  final _cancel = Completer<void>();
  bool get cancelled => _cancel.isCompleted;
  void cancel() {
    if (!_cancel.isCompleted) _cancel.complete();
  }

  Future<T> _wait<T>(Future<T> f) => Future.any([f, _cancel.future.then<T>((_) => throw _Cancelled())]).timeout(_timeout);

  /// The account it signed in to, or null when cancelled.
  Future<String?> run(Pc pc) async {
    final cb = await _Callback.open('/auth/callback');
    String lid = '';
    try {
      final started = await pc.post('/api/auth/login', {'method': 'chatgpt-plan', 'port': cb.port});
      lid = '${started is Map ? started['id'] ?? '' : ''}';
      final url = '${started is Map ? started['url'] ?? '' : ''}';
      if (lid.isEmpty || !url.startsWith('https://auth.openai.com/')) {
        throw AiError('Rafiq\'s machine needs AFH 1.55 or newer for this. Update it first.');
      }
      await openSignInPage(Uri.parse(url));
      final query = await _wait(cb.result);
      await pc.post('/api/auth/login/$lid/callback', query);
      for (var i = 0; i < 90; i++) {
        await _wait(Future<void>.delayed(const Duration(seconds: 1)));
        final st = await pc.get('/api/auth/login/$lid');
        final status = '${st is Map ? st['status'] ?? '' : ''}';
        if (status == 'done') return '${st['account'] ?? ''}';
        if (status == 'error') throw AiError('${st['error'] ?? 'The sign-in failed.'}');
        if (status == 'cancelled') return null;
      }
      throw TimeoutException('sign-in');
    } on _Cancelled {
      if (lid.isNotEmpty) pc.delete('/api/auth/login/$lid').ignore();
      return null;
    } on TimeoutException {
      throw AiError('The sign-in took too long. Try again.');
    } finally {
      await cb.close();
    }
  }
}

/// The phone's own loopback, waiting for the sign-in page to redirect back with a code. With
/// [postPath] the page posts the address's fragment back instead (an implicit grant).
class _Callback {
  _Callback._(this.path, this.postPath, this.servers);
  final String path;
  final String? postPath;
  final List<HttpServer> servers;
  final _result = Completer<Map<String, String>>();
  Future<Map<String, String>> get result => _result.future;
  int get port => servers.first.port;

  static Future<_Callback> open(String path, {int port = 0, String? postPath}) async {
    final HttpServer v4;
    try {
      v4 = await HttpServer.bind(InternetAddress.loopbackIPv4, port);
    } on SocketException {
      throw AiError('Port $port is busy on this phone. Close other apps signing in and try again.');
    }
    final servers = [v4];
    try {
      servers.add(await HttpServer.bind(InternetAddress.loopbackIPv6, v4.port, v6Only: true)); // "localhost" may be ::1
    } catch (_) {}
    final cb = _Callback._(path, postPath, servers);
    for (final s in servers) {
      s.listen(cb._handle, onError: (_) {});
    }
    return cb;
  }

  static const _style =
      '<style>body{font:17px/1.5 system-ui,sans-serif;background:#0e0d0d;color:#eee;display:grid;place-items:center;min-height:90vh;margin:0;text-align:center;padding:24px}'
      'h1{font-size:22px;margin:0 0 8px}.b{display:inline-block;margin-top:14px;padding:12px 22px;border-radius:999px;background:#f2a65a;color:#111;text-decoration:none;font-weight:600}</style>';
  static const _head = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AFH</title>';
  String get _back => Platform.isAndroid
      ? '<p><a class="b" href="intent:#Intent;action=android.intent.action.MAIN;category=android.intent.category.LAUNCHER;package=com.agentflowharness.app;end">Back to AFH</a></p>'
      : '';

  Future<void> _handle(HttpRequest req) async {
    final res = req.response;
    if (postPath != null && req.method == 'POST' && req.uri.path == postPath) {
      Map<String, String> posted = {};
      try {
        final raw = jsonDecode(await utf8.decoder.bind(req.take(64)).join());
        if (raw is Map) posted = {for (final e in raw.entries) '${e.key}': '${e.value}'};
      } catch (_) {}
      res.headers.contentType = ContentType.json;
      res.write('{}');
      await res.close();
      if (!_result.isCompleted) _result.complete(posted);
      unawaited(closeSignInPage());
      return;
    }
    if (req.uri.path != path) {
      res.statusCode = 404;
      await res.close();
      return;
    }
    res.headers.contentType = ContentType.html;
    if (postPath != null) {
      // the token is in the address's fragment, which never reaches a server: the page hands it over
      res.headers.set('cache-control', 'no-store');
      res.write(
        '$_head$_style<div><h1 id="t">Finishing sign-in</h1><p id="p"></p>$_back</div><script>'
        'const q=Object.fromEntries(new URLSearchParams(location.hash.slice(1)||location.search.slice(1)));history.replaceState(null,"",location.pathname);'
        'fetch("$postPath",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(q)}).then(r=>r.ok,()=>false).then(ok=>{'
        'const good=ok&&q.access_token;document.getElementById("t").textContent=good?"Signed in":"Sign-in failed";'
        'document.getElementById("p").textContent=good?"Go back to AFH.":(q.error_description||q.error||"No token was returned.");});</script>',
      );
      await res.close();
      return;
    }
    final q = req.uri.queryParameters;
    final ok = q['code'] != null;
    final text = ok ? 'You\'re signed in. Go back to AFH.' : (q['error_description'] ?? q['error'] ?? 'No code was returned.');
    res.write('$_head$_style<div><h1>${ok ? 'Signed in' : 'Sign-in failed'}</h1><p>${const HtmlEscape().convert(text)}</p>$_back</div>');
    await res.close();
    if (!_result.isCompleted) _result.complete(Map.of(q));
    unawaited(closeSignInPage()); // iPhone: closes the sign-in sheet
  }

  Future<void> close() async {
    for (final s in servers) {
      await s.close(force: true);
    }
  }
}
