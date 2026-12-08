// Direct chat: the phone talks to the model provider itself with the user's own key or sign-in.
// The provider list is the desktop's (assets/providers.json, written by scripts/app-providers.py);
// six wire formats cover everyone: OpenAI-compatible chat completions, OpenAI Responses (ChatGPT
// sign-in), Anthropic messages, Gemini, Google Antigravity (Gemini bodies wrapped for Google's Cloud
// Code backend) and the ChatGPT web chat (chatgpt_web.dart).
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;

import 'chatgpt_web.dart';
import 'gemini_web.dart';
import 'muse_web.dart';
import 'crypt.dart' show uuid4;
import 'relay.dart' show ApiError;
import 'signin.dart';
import 'l10n.dart';
import 'store.dart';
import 'tools.dart';

enum Wire { openai, anthropic, gemini, responses, antigravity, chatgptWeb, geminiWeb, museWeb }

/// The desktop's name for a wire format ("kind" in its providers.json); null for one the phone can't speak.
Wire? wireOf(String kind) => switch (kind) {
  'openai' => Wire.openai,
  'anthropic' => Wire.anthropic,
  'gemini' => Wire.gemini,
  'responses' => Wire.responses,
  'antigravity' => Wire.antigravity,
  'chatgpt-web' => Wire.chatgptWeb,
  'gemini-web' => Wire.geminiWeb,
  'muse-web' => Wire.museWeb,
  _ => null,
};

String wireName(Wire w) => switch (w) {
  Wire.chatgptWeb => 'chatgpt-web',
  Wire.geminiWeb => 'gemini-web',
  Wire.museWeb => 'muse-web',
  _ => w.name,
};

/// A field the provider's address is built from, like Azure's resource name.
class Param {
  const Param(this.name, this.label, this.fallback);
  final String name, label, fallback;
}

class Provider {
  Provider({
    required this.id,
    required this.name,
    required this.wire,
    required this.base,
    this.docs = '',
    this.featured = false,
    this.fallback = const [],
    this.login,
    this.loginOnly = false,
    this.noKey = false,
    this.free = false,
    this.notice = '',
    this.local = false,
    this.noFetch = false,
    this.params = const [],
    this.hint = '',
    this.headers = const {},
    this.authHeader = 'authorization',
    this.authPrefix = 'Bearer ',
    this.own = false,
  });

  factory Provider.fromJson(Map<String, dynamic> j) => Provider(
    id: j['id'] as String,
    name: j['name'] as String,
    wire: wireOf(j['wire'] as String) ?? Wire.openai,
    base: j['base'] as String? ?? '',
    docs: j['docs'] as String? ?? '',
    featured: j['featured'] == true,
    fallback: List<String>.from(j['models'] as List? ?? const []),
    login: j['login'] as String?,
    loginOnly: j['loginOnly'] == true,
    noKey: j['noKey'] == true,
    free: j['free'] == true,
    notice: j['notice'] as String? ?? '',
    local: j['local'] == true,
    noFetch: j['noFetch'] == true,
    params: [for (final p in (j['params'] as List? ?? const [])) Param(p['name'] as String, p['label'] as String, p['default'] as String? ?? '')],
    hint: j['hint'] as String? ?? '',
    headers: Map<String, String>.from(j['headers'] as Map? ?? const {}),
    authHeader: (j['authHeader'] as String? ?? 'authorization').toLowerCase(),
    authPrefix: j['authPrefix'] as String? ?? 'Bearer ',
    own: j['own'] == true,
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'name': name,
    'wire': wireName(wire),
    'base': base,
    'docs': docs,
    'models': fallback,
    'login': ?login,
    if (loginOnly) 'loginOnly': true,
    if (noKey) 'noKey': true,
    if (free) 'free': true,
    if (notice.isNotEmpty) 'notice': notice,
    if (noFetch) 'noFetch': true,
    if (headers.isNotEmpty) 'headers': headers,
    'authHeader': authHeader,
    'authPrefix': authPrefix,
    if (own) 'own': true,
  };

  final String id;
  final String name;
  final Wire wire;
  final String base;
  final String docs;
  final bool featured;
  final List<String> fallback; // shown before the model list has been fetched
  final String? login; // 'chatgpt' | 'copilot' | 'openrouter' | 'antigravity'…: the sign-in it takes (signin.dart)
  final bool loginOnly; // a subscription pays, there's no key to paste
  final bool noKey; // local servers that take any key, or none
  final bool free; // a gateway that gives models away: connects with no account and no key
  final String notice; // what free costs: said before connecting
  final bool local; // the default address is the desktop's own machine: the phone needs a LAN address
  final bool noFetch; // no usable /models: the built-in list is the list
  final List<Param> params;
  final String hint;
  final Map<String, String> headers;
  final String authHeader, authPrefix;
  final bool own; // not in the built-in list: shared from a computer or another phone

  _Look get _look => _looks[id] ?? _Look(_hashColor(id), _defaultBlurb);
  Color get color => _look.color;
  String get blurb => t(_look.blurb);
  String get keysUrl => _look.keys.isNotEmpty ? _look.keys : docs;
  String get keyHint => _look.keyHint;
  String get _defaultBlurb => switch (wire) {
    Wire.anthropic => 'Anthropic-compatible API',
    Wire.gemini => 'Gemini API',
    _ => local ? 'A server on your own network' : 'OpenAI-compatible API',
  };

  String get initials {
    final letters = name.replaceAll(RegExp(r'[^A-Za-z0-9]'), '');
    return letters.isEmpty ? '?' : letters.substring(0, 1).toUpperCase();
  }

  bool get custom => id == 'custom';
  bool get needsAddress => custom || local || own;

  /// Signed in with tokens that are refreshed (a sign-in that ends in an ordinary key counts as a key).
  bool get signedIn => signedTypes.contains(Settings.i.auth[id]?['type']);

  /// Something the user set up: a key, a sign-in, or (for local servers) an address.
  bool get ready {
    if (signedIn) return true;
    if (loginOnly) return false;
    if ((Settings.i.keys[id] ?? '').isNotEmpty) return true;
    if (free && Settings.i.strings('free.on').contains(id)) return true;
    return needsAddress && (Settings.i.baseUrl(id) ?? '').isNotEmpty;
  }

  /// Switched on. One that is off stays set up, with its keys, but offers no model (the same on every device of the account).
  bool get on => !Settings.i.strings('prov.off').contains(id);

  /// Set up, and its models are on offer. ChatGPT (chat) kept only for dictation (You → Voice) is set up but offers none.
  bool get offers => ready && on && !(login == 'chatgpt-web' && Settings.i.flag('voice.chatgptOnly'));

  /// Connected for its free models only: no key, so only what the gateway gives away is listed.
  bool get keyless => free && !signedIn && (Settings.i.keys[id] ?? '').isEmpty;

  /// The address requests go to: the user's own, or the built-in one with its fields filled in.
  String baseUrl() {
    var url = Settings.i.baseUrl(id) ?? (local ? '' : base);
    url = url.replaceAllMapped(RegExp(r'\$\{([A-Z0-9_]+)\}'), (m) {
      final p = params.where((p) => p.name == m[1]).firstOrNull;
      final v = Settings.i.param(id, m[1]!) ?? p?.fallback ?? '';
      return v.isEmpty ? m[0]! : v;
    });
    url = url.replaceAll(RegExp(r'/+$'), '');
    if (url.isEmpty) return url;
    // the desktop keeps the bare host for these two and adds the version per request
    if (wire == Wire.anthropic && !url.endsWith('/v1')) url = '$url/v1';
    if (wire == Wire.gemini && !RegExp(r'/v1(beta)?$').hasMatch(url)) url = '$url/v1beta';
    return url;
  }

  /// Fields still showing ${VAR}: the user hasn't filled them in.
  bool get missingParams => RegExp(r'\$\{').hasMatch(baseUrl());

  /// What the picker offers: the provider's models, without the ones the user switched off.
  List<String> get models {
    final off = Settings.i.modelsOff[id];
    return off == null || off.isEmpty ? allModels : [for (final m in allModels) if (!off.contains(m)) m];
  }

  List<String> get allModels {
    final got = Settings.i.models[id];
    return got != null && got.isNotEmpty ? got : fallback;
  }
}

class _Look {
  const _Look(this.color, this.blurb, {this.keys = '', this.keyHint = ''});
  final Color color;
  final String blurb, keys, keyHint;
}

// Brand colours, blurbs and key pages for the providers people pick most.
const _looks = <String, _Look>{
  'openai': _Look(Color(0xFF10A37F), 'GPT models', keys: 'https://platform.openai.com/api-keys', keyHint: 'sk-…'),
  'anthropic': _Look(Color(0xFFD97757), 'Claude Opus, Sonnet and Haiku', keys: 'https://console.anthropic.com/settings/keys', keyHint: 'sk-ant-…'),
  'gemini': _Look(Color(0xFF4F8DF7), 'Gemini Pro and Flash', keys: 'https://aistudio.google.com/apikey', keyHint: 'AIza…'),
  'chatgpt-plan': _Look(Color(0xFF10A37F), 'OpenAI\'s own sign-in for apps: your ChatGPT plan pays'),
  'chatgpt': _Look(Color(0xFF10A37F), 'Use your ChatGPT Plus, Pro or Team plan'),
  'chatgpt-chat': _Look(Color(0xFF10A37F), 'The normal ChatGPT chat, on your own account'),
  'muse-chat': _Look(Color(0xFF7B61FF), "Muse Spark, Meta's agent model, on your muse.ai account"),
  'antigravity': _Look(Color(0xFF4F8DF7), 'Gemini and Claude on your Google account'),
  'github-copilot': _Look(Color(0xFF8B949E), 'Use your GitHub Copilot plan'),
  'openrouter': _Look(Color(0xFF8B7CF6), 'Hundreds of models with one account', keys: 'https://openrouter.ai/keys', keyHint: 'sk-or-…'),
  'kilo': _Look(Color(0xFFE8D44D), 'Free models with no account and no key', keys: 'https://kilo.ai/docs/gateway'),
  'kimi': _Look(Color(0xFF3B82F6), 'Kimi coding plan', keys: 'https://platform.kimi.ai'),
  'moonshot': _Look(Color(0xFF6366F1), 'Kimi models', keys: 'https://platform.moonshot.ai/console/api-keys', keyHint: 'sk-…'),
  'zai': _Look(Color(0xFF2563EB), 'GLM models', keys: 'https://z.ai/manage-apikey/apikey-list'),
  'zai-coding': _Look(Color(0xFF1D4ED8), 'GLM coding plan', keys: 'https://z.ai/manage-apikey/apikey-list'),
  'deepseek': _Look(Color(0xFF4D6BFE), 'DeepSeek chat and reasoner', keys: 'https://platform.deepseek.com/api_keys', keyHint: 'sk-…'),
  'groq': _Look(Color(0xFFF55036), 'Very fast open models', keys: 'https://console.groq.com/keys', keyHint: 'gsk_…'),
  'mistral': _Look(Color(0xFFFF7000), 'Mistral Large, Medium and Codestral', keys: 'https://console.mistral.ai/api-keys'),
  'xai': _Look(Color(0xFFA3A3A3), 'Grok models', keys: 'https://console.x.ai', keyHint: 'xai-…'),
  'together': _Look(Color(0xFF0F6FFF), 'Open models in the cloud', keys: 'https://api.together.ai/settings/api-keys'),
  'fireworks': _Look(Color(0xFF7C3AED), 'Fast open models', keys: 'https://fireworks.ai/account/api-keys', keyHint: 'fw_…'),
  'cerebras': _Look(Color(0xFFF97316), 'The fastest open models', keys: 'https://cloud.cerebras.ai', keyHint: 'csk-…'),
  'perplexity': _Look(Color(0xFF20B8CD), 'Sonar models that search the web', keys: 'https://www.perplexity.ai/settings/api', keyHint: 'pplx-…'),
  'ollama': _Look(Color(0xFF9CA3AF), 'Ollama on a computer on your network'),
  'lmstudio': _Look(Color(0xFF6D28D9), 'LM Studio on a computer on your network'),
  'vllm': _Look(Color(0xFF0EA5E9), 'vLLM on a server you run'),
  'custom': _Look(Color(0xFFBDB0A5), 'Any other OpenAI-compatible server'),
};

Color _hashColor(String id) {
  var h = 0;
  for (final c in id.codeUnits) {
    h = (h * 31 + c) & 0x7fffffff;
  }
  return HSLColor.fromAHSL(1, (h % 360).toDouble(), 0.55, 0.55).toColor();
}

/// Every provider, in the desktop's order; filled by [loadProviders] before the app starts.
List<Provider> providers = [];

Future<void> loadProviders() async {
  final j = jsonDecode(await rootBundle.loadString('assets/providers.json')) as Map<String, dynamic>;
  final list = [for (final p in (j['providers'] as List)) Provider.fromJson(p as Map<String, dynamic>)];
  final cut = list.lastIndexWhere((p) => p.featured) + 1;
  list.insert(cut, Provider(id: 'custom', name: 'Custom server', wire: Wire.openai, base: '', featured: true, noKey: true));
  for (final o in Settings.i.ownProviders) {
    try {
      final p = Provider.fromJson(o);
      if (!list.any((x) => x.id == p.id)) list.add(p);
    } catch (_) {}
  }
  providers = list;
}

/// Adds (or replaces) a provider that is not in the built-in list.
Future<void> saveOwnProvider(Provider p) async {
  final at = providers.indexWhere((x) => x.id == p.id);
  at < 0 ? providers.add(p) : providers[at] = p;
  await Settings.i.setOwnProviders([for (final x in providers) if (x.own) x.toJson()]);
}

Future<void> removeOwnProvider(String id) async {
  providers.removeWhere((x) => x.own && x.id == id);
  await Settings.i.setOwnProviders([for (final x in providers) if (x.own) x.toJson()]);
}

Provider providerById(String id) => providers.firstWhere((p) => p.id == id, orElse: () => providers.first);

class AiError implements Exception {
  AiError(this.message, {this.verify});
  final String message;

  /// Google's "Verify your account" page, when Google wants the account checked in a browser first.
  final String? verify;
  @override
  String toString() => message;
}

/// The account in use reached its limit (the next one may still answer).
class LimitError extends AiError {
  LimitError(super.message, {this.restSeconds = 1800});
  final int restSeconds;
}

/// Whether a refusal means "this account has no more to give for now", and for how long.
int? usedUp(int status, String body, [Map<String, String> headers = const {}]) {
  final words = RegExp(r'quota|exhaust|insufficient|usage.?limit|limit reached|rate.?limit|too many requests|credit|billing|out of (tokens|messages)', caseSensitive: false);
  if (!(status == 429 || status == 402 || (const {400, 403, 503}.contains(status) && words.hasMatch(body)))) return null;
  final after = int.tryParse(headers['retry-after'] ?? '') ?? int.tryParse(RegExp(r'"retryDelay":\s*"(\d+)').firstMatch(body)?.group(1) ?? '');
  return (after ?? 1800).clamp(60, 86400);
}

/// The step a reply shows when AFH moved to another account (or, for free models, another model) by itself.
ToolStep movedStep(Provider p, String label, {String? from, bool gone = false}) => ToolStep(
  tool: 'account',
  label: gone ? t('{} is not available right now. Now using {}.', from ?? p.name, label) : t('{} reached its limit. Now using {}.', from ?? p.name, label),
  state: 'done',
);

/// One piece of a streamed reply.
class Delta {
  const Delta({this.text = '', this.reasoning = '', this.step});
  final String text;
  final String reasoning;
  final ToolStep? step; // a tool started or finished
}

/// Address and headers for one request; signed-in providers refresh their token first.
Future<(String, Map<String, String>)> _prepare(Provider p, {bool force = false}) async {
  if (p.signedIn) return signedRequest(p, force: force);
  if (p.loginOnly) throw AiError(t('Sign in to {} first: You → Models.', p.name));
  final auth = Settings.i.auth[p.id];
  final ends = (auth?['expires'] as num?) ?? 0;
  if (auth != null && keyLogins.containsKey(auth['type']) && ends > 0 && ends < DateTime.now().millisecondsSinceEpoch / 1000) {
    throw AiError(t('Your {} sign-in expired. Sign in again in You → Models.', keyLogins[auth['type']]));
  }
  final key = Settings.i.keys[p.id] ?? '';
  final h = <String, String>{'content-type': 'application/json', ...p.headers};
  switch (p.wire) {
    case Wire.anthropic:
      h.addAll({'x-api-key': key, 'anthropic-version': '2023-06-01'});
    case Wire.gemini:
      h['x-goog-api-key'] = key;
    case Wire.openai || Wire.responses || Wire.antigravity || Wire.chatgptWeb || Wire.geminiWeb || Wire.museWeb:
      if (key.isNotEmpty) h[p.authHeader] = '${p.authPrefix}$key';
      if (p.id == 'openrouter') h['HTTP-Referer'] = 'https://agentflowharness.com';
  }
  return (p.baseUrl(), h);
}

/// A provider's models, and what its list said about each: {name, variants (the effort levels to offer),
/// ids (Antigravity: the efforts that are part of the id Google knows)}.
class Listed {
  Listed(this.ids, [this.about = const {}]);
  final List<String> ids;
  final Map<String, dynamic> about;
}

/// Fetches the models this key or sign-in can use, with their names and effort levels where the list has them.
Future<Listed> listModels(Provider p) async {
  if (p.wire == Wire.chatgptWeb) return chatgptWebModels(p);
  if (p.wire == Wire.geminiWeb) return geminiWebModels(p);
  if (p.wire == Wire.museWeb) return museWebModels(p);
  if (p.wire == Wire.antigravity) return _antigravityModels(p);
  final about = <String, dynamic>{};
  return Listed(await fetchModels(p, about: about), about);
}

const _agEfforts = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max']; // weakest first
final _agEffortId = RegExp(r'^(.+)-(none|minimal|low|medium|high|xhigh|max)$');
final _agEffortName = RegExp(r'\s*\((none|minimal|low|medium|high|x-?high|extra[ -]high|max|maximum)\)\s*$', caseSensitive: false);

/// Google lists some models once per effort (gemini-4-hydrogen-low / -high): shown as one model whose
/// effort levels are those endings, the way the desktop does (afh/engine/providers/antigravity.py).
Future<Listed> _antigravityModels(Provider p) async {
  Future<http.Response> ask(bool force) async {
    final (base, headers) = await _prepare(p, force: force);
    final project = '${Settings.i.auth[p.id]?['project'] ?? ''}';
    return http
        .post(Uri.parse('$base/v1internal:fetchAvailableModels'), headers: headers, body: jsonEncode(project.isEmpty ? {} : {'project': project}))
        .timeout(const Duration(seconds: 30));
  }

  http.Response res;
  try {
    res = await ask(false);
    if (res.statusCode == 401) res = await ask(true);
  } on AiError {
    rethrow;
  } on TimeoutException {
    throw AiError(t('The provider didn\'t answer in time.'));
  } catch (_) {
    throw AiError(t('Couldn\'t reach {}. Check your connection.', p.name));
  }
  if (res.statusCode != 200 && antigravitySuspended(res.body)) {
    await blockSignIn(p, res.body);
    throw AiError(t(antigravityBlocked));
  }
  if (res.statusCode != 200) throw httpFail(res.statusCode, res.body);
  final data = jsonDecode(utf8.decode(res.bodyBytes)) as Map<String, dynamic>;
  final visible = <String>{
    for (final s in (data['agentModelSorts'] as List? ?? const []))
      for (final g in ((s as Map)['groups'] as List? ?? const []))
        for (final i in ((g as Map)['modelIds'] as List? ?? const [])) '$i',
    for (final ids in ((data['tieredModelIds'] as Map?) ?? const {}).values)
      for (final i in (ids as List? ?? const [])) '$i',
  };
  final ids = <String>[];
  final about = <String, dynamic>{};
  final groups = <String, Map<String, String>>{}; // the id without its effort → effort → the name Google shows
  for (final e in ((data['models'] as Map?) ?? const {}).entries) {
    final mid = '${e.key}';
    final m = e.value;
    if (m is! Map || m['disabled'] == true) continue;
    if (!const ['gemini-', 'claude-', 'gpt-oss-'].any(mid.startsWith) || const ['image', 'imagen', '-disabled', '-tiered', 'chat_', 'tab_'].any(mid.contains)) continue;
    if (visible.isNotEmpty && !visible.contains(mid)) continue;
    final name = '${m['displayName'] ?? ''}'.trim();
    // the older Claude ids end in "-thinking" and take a thinking budget; the newer ones are listed per effort
    final budgeted = mid.toLowerCase().contains('claude') && mid.contains('thinking');
    final match = budgeted ? null : _agEffortId.firstMatch(mid);
    if (match != null) {
      (groups[match[1]!] ??= {})[match[2]!] = name;
    } else {
      ids.add(mid);
      about[mid] = {'name': name.isEmpty ? prettyModel(mid) : name, 'variants': budgeted ? ['low', 'high', 'max'] : <String>[]};
    }
  }
  groups.forEach((base, members) {
    final efforts = [for (final e in _agEfforts) if (members.containsKey(e)) e];
    final name = (members[members.containsKey('high') ? 'high' : efforts.last] ?? '').replaceFirst(_agEffortName, '');
    ids.add(base);
    about[base] = {'name': name.isEmpty ? prettyModel(base) : name, 'variants': efforts.length > 1 ? efforts : <String>[], 'ids': efforts};
  });
  if (ids.isEmpty) throw AiError(t('Google listed no models for this account.'));
  return Listed(ids, about);
}

const _planErrors = {
  'subscription_sharing_usage_limit_exceeded':
      'Your ChatGPT plan\'s usage for apps is used up for now (or the limit you set for AFH). See chatgpt.com/settings/usage; it comes back when the plan\'s window resets.',
  'subscription_sharing_usage_unavailable': 'ChatGPT can\'t share the plan\'s usage this moment. Try again shortly.',
  'subscription_sharing_user_unavailable': 'ChatGPT can\'t share the plan\'s usage this moment. Try again shortly.',
  'subscription_sharing_user_not_eligible':
      'This ChatGPT account can\'t share its plan with apps (Go, Plus, Pro or Business needed, and a Business admin must allow it).',
  'subscription_sharing_invalid_user': 'Your ChatGPT plan sign-in ended. Sign in again in You → Models.',
};

/// Google's "Verify your account to continue" (403 VALIDATION_REQUIRED, from Antigravity): the link to the check
/// in the browser, or null. Only Google's own sign-in and help pages count.
String? verifyLink(String body) {
  final m = RegExp(r'"validation_url"\s*:\s*"(https://(?:accounts|support|myaccount)\.google\.com/[^"]+)"').firstMatch(body);
  return m?.group(1)?.replaceAll(r'&', '&').replaceAll(r'=', '=');
}

/// An HTTP refusal as an AiError, with the "Verify your account" link when Google asks for that.
AiError httpFail(int status, String body) {
  final v = verifyLink(body);
  if (v != null) {
    return AiError(t('Google wants you to verify this account before it continues. Tap Verify your account, finish the check with the same Google account, then try again.'), verify: v);
  }
  return AiError(_errorText(status, body));
}

String _errorText(int status, String body) {
  for (final e in _planErrors.entries) {
    if (body.contains(e.key)) return t(e.value);
  }
  try {
    final j = jsonDecode(body);
    final e = j is List ? j.first['error'] : (j['error'] ?? (j['response'] is Map ? j['response']['error'] : null));
    final m = e is Map ? (e['message'] ?? e['type']) : (e ?? j['message'] ?? j['detail']);
    if (m != null && '$m'.trim().isNotEmpty) return '$m';
  } catch (_) {}
  return switch (status) {
    401 || 403 => t('The provider refused the key. Check it under You → Models.'),
    404 => t('That model isn\'t available with this key.'),
    429 => t('Rate limited or out of credit. Try again in a moment.'),
    _ => t('The provider answered {}.', status),
  };
}

/// Fetches the models this key or sign-in can use.
Future<List<String>> fetchModels(Provider p, {Map<String, dynamic>? about}) async {
  var (base, headers) = await _prepare(p);
  if (base.isEmpty) throw AiError(t('Enter the server address first.'));
  if (p.missingParams) throw AiError(t('Fill in every field above first.'));
  final Uri url = switch (p.wire) {
    Wire.gemini => Uri.parse('$base/models?pageSize=200'),
    Wire.anthropic => Uri.parse('$base/models?limit=100'),
    _ when p.login == 'chatgpt' => Uri.parse('$base/models?client_version=99.0.0'),
    _ => Uri.parse('$base/models'),
  };
  http.Response res;
  try {
    res = await http.get(url, headers: {...headers, 'accept': 'application/json'}).timeout(const Duration(seconds: 20));
    if ((res.statusCode == 401 && p.signedIn) || await noteGrokVersion(p, res.statusCode, res.body)) {
      (base, headers) = await _prepare(p, force: res.statusCode == 401);
      res = await http.get(url, headers: {...headers, 'accept': 'application/json'}).timeout(const Duration(seconds: 20));
    }
  } on AiError {
    rethrow;
  } on TimeoutException {
    throw AiError(t('The provider didn\'t answer in time.'));
  } catch (_) {
    throw AiError(t('Couldn\'t reach {}. Check your connection.', p.name));
  }
  // no model list at this address (coding plans, some gateways): the key worked, use the built-in list
  if ((res.statusCode == 404 || res.statusCode == 405 || p.noFetch) && res.statusCode != 401 && res.statusCode != 403 && p.fallback.isNotEmpty) {
    return p.fallback;
  }
  if (res.statusCode != 200) throw httpFail(res.statusCode, res.body);
  final j = jsonDecode(utf8.decode(res.bodyBytes));
  List<String> ids;
  if (p.wire == Wire.gemini) {
    ids = [
      for (final m in (j['models'] as List? ?? []))
        if ((m['supportedGenerationMethods'] as List? ?? []).contains('generateContent')) (m['name'] as String).replaceFirst('models/', ''),
    ];
    ids.removeWhere((id) => RegExp(r'embedding|aqa|imagen|tts|image-generation|learnlm').hasMatch(id));
  } else if (p.login == 'chatgpt-plan') {
    // the models this plan may use: the ones OpenAI marks to be listed, in its order
    final items = j is Map ? (j['data'] ?? j['models']) as List? ?? const [] : const [];
    ids = [
      for (final m in items)
        if (m is Map && (m['slug'] ?? m['id']) != null && (m['visibility'] == null || m['visibility'] == 'list')) '${m['slug'] ?? m['id']}',
    ];
    if (ids.isEmpty) throw AiError(t('OpenAI listed no models for this ChatGPT plan.'));
    return ids;
  } else if (p.login == 'chatgpt') {
    ids = [
      for (final m in (j['models'] as List? ?? []))
        if (m is Map && m['slug'] != null && m['visibility'] != 'hide' && m['supported_in_api'] != false) m['slug'] as String,
    ];
    if (ids.isEmpty) throw AiError(t('ChatGPT listed no models for this plan.'));
    return ids; // already in ChatGPT's own order
  } else {
    var items = j is List ? j : (j['data'] as List? ?? []);
    if (p.keyless) {
      // no key: only the models the gateway marks free (a list without that mark: both prices zero), its router first
      bool zero(Object? v) => double.tryParse('$v') == 0;
      bool isFree(Object? m) =>
          m is Map && (m.containsKey('isFree') ? m['isFree'] == true : (m['pricing'] is Map && zero(m['pricing']['prompt']) && zero(m['pricing']['completion'])));
      items = [for (final m in items) if (isFree(m) && m['autoRouting'] != null) m, for (final m in items) if (isFree(m) && m['autoRouting'] == null) m];
    }
    ids = [];
    for (final m in items) {
      if (m is String) {
        ids.add(m);
        continue;
      }
      if (m is! Map || m['id'] == null) continue;
      final caps = m['capabilities'];
      if (caps is Map) {
        // GitHub Copilot: only the chat models this account may pick
        if ((caps['type'] ?? 'chat') != 'chat' || m['model_picker_enabled'] == false || (m['policy'] is Map && m['policy']['state'] == 'disabled')) continue;
      }
      ids.add(m['id'] as String);
      if (p.free && about != null) {
        // the gateway's own list says each model's name and whether it takes an effort level: nothing to guess
        final takes = m['supported_parameters'];
        about[m['id'] as String] = {
          'name': '${m['name'] ?? ''}'.trim(),
          'variants': takes is List && takes.contains('reasoning_effort') ? ['low', 'medium', 'high'] : <String>[],
        };
      }
    }
    if (p.id == 'openai') {
      ids.removeWhere(
        (id) =>
            !RegExp(r'^(gpt|o\d|chatgpt)').hasMatch(id) ||
            RegExp(r'audio|realtime|tts|transcribe|image|search|instruct|embedding|moderation|codex').hasMatch(id) ||
            RegExp(r'-\d{4}-\d{2}-\d{2}$').hasMatch(id),
      );
    }
    ids.removeWhere((id) => RegExp(r'embed|whisper|tts|moderation|guard|dall-e|rerank').hasMatch(id));
    ids = ids.toSet().toList();
  }
  if (ids.isEmpty && p.fallback.isNotEmpty) return p.fallback;
  if (p.id != 'openrouter' && !p.free && p.login != 'copilot' && p.wire != Wire.anthropic) ids.sort((a, b) => b.compareTo(a));
  return ids;
}

/// A reply being streamed. Call [cancel] to stop it.
///
/// With tools on, it loops: the model answers or asks for tools, the phone runs them (each shows as a
/// ToolStep) and sends the results back, until the model answers in plain text.
class Run {
  Run(this.provider, this.model, this.history, {this.system = '', this.env, this.effort});
  final String? effort; // low | medium | high | max, null: the model's default
  final Provider provider;
  final String model;
  final List<Msg> history; // already ends with the user's message
  final String system;
  final ToolEnv? env; // null: no tools
  final _client = http.Client();
  bool _cancelled = false;
  bool get cancelled => _cancelled;
  static const _maxRounds = 12;

  void cancel() {
    _cancelled = true;
    _client.close();
  }

  List<Tool> _tools = const [];
  late String? _effort = effort;
  final List<Map<String, dynamic>> _items = []; // the conversation in this wire's own shape
  bool _rechecked = false; // Antigravity: Google was asked once more which project holds the account's quota
  bool get _claude => provider.wire == Wire.antigravity && model.toLowerCase().contains('claude');

  String get _system => [system.trim(), if (env != null) toolContext()].where((s) => s.isNotEmpty).join('\n\n');

  // ---- the conversation ----

  Future<void> _build(List<Msg> msgs) async {
    // photos: only the last few go along, base64 is heavy
    final withImages = <Msg>{};
    var budget = 4;
    for (final m in msgs.reversed) {
      if (m.files.any((f) => f.isImage || f.isPdf) && budget > 0) {
        withImages.add(m);
        budget -= m.files.length;
      }
    }
    if (provider.wire == Wire.openai && _system.isNotEmpty) _items.add({'role': 'system', 'content': _system});
    for (final m in msgs) {
      final all = withImages.contains(m) ? await _media(m) : const <(String, String, String)>[];
      final imgs = [for (final (mime, b64, _) in all) if (mime.startsWith('image/')) (mime, b64)];
      final pdfs = [for (final (mime, b64, label) in all) if (mime == 'application/pdf') (b64, label)];
      var text = m.text.isEmpty && all.isNotEmpty ? (imgs.isNotEmpty ? 'What do you see?' : 'Read this file.') : m.text;
      for (final f in m.files.where((f) => f.text != null)) {
        text = '$text\n\n<file name="${f.label}">\n${f.text}\n</file>';
      }
      switch (provider.wire) {
        case Wire.openai:
          _items.add({
            'role': m.role,
            'content': imgs.isEmpty && pdfs.isEmpty
                ? text
                : [
                    {'type': 'text', 'text': text},
                    for (final (mime, b64) in imgs)
                      {
                        'type': 'image_url',
                        'image_url': {'url': 'data:$mime;base64,$b64'},
                      },
                    for (final (b64, label) in pdfs)
                      {
                        'type': 'file',
                        'file': {'filename': label, 'file_data': 'data:application/pdf;base64,$b64'},
                      },
                  ],
          });
        case Wire.responses:
          _items.add(
            m.role == 'user'
                ? {
                    'role': 'user',
                    'content': [
                      {'type': 'input_text', 'text': text},
                      for (final (mime, b64) in imgs) {'type': 'input_image', 'image_url': 'data:$mime;base64,$b64'},
                      for (final (b64, label) in pdfs) {'type': 'input_file', 'filename': label, 'file_data': 'data:application/pdf;base64,$b64'},
                    ],
                  }
                : {
                    'type': 'message',
                    'role': 'assistant',
                    'content': [
                      {'type': 'output_text', 'text': text},
                    ],
                  },
          );
        case Wire.anthropic:
          _items.add({
            'role': m.role,
            'content': [
              for (final (mime, b64) in imgs)
                {
                  'type': 'image',
                  'source': {'type': 'base64', 'media_type': mime, 'data': b64},
                },
              for (final (b64, _) in pdfs)
                {
                  'type': 'document',
                  'source': {'type': 'base64', 'media_type': 'application/pdf', 'data': b64},
                },
              {'type': 'text', 'text': text},
            ],
          });
        case Wire.chatgptWeb || Wire.geminiWeb || Wire.museWeb: // its own request and stream: chatgpt_web.dart, gemini_web.dart
          break;
        case Wire.gemini || Wire.antigravity:
          _items.add({
            'role': m.role == 'assistant' ? 'model' : 'user',
            'parts': [
              for (final (mime, b64) in imgs)
                {
                  'inline_data': {'mime_type': mime, 'data': b64},
                },
              for (final (b64, _) in pdfs)
                {
                  'inline_data': {'mime_type': 'application/pdf', 'data': b64},
                },
              {'text': text},
            ],
          });
      }
    }
  }

  Future<List<(String, String, String)>> _media(Msg m) async {
    final out = <(String, String, String)>[];
    for (final f in m.files.where((f) => f.isImage || f.isPdf)) {
      try {
        out.add((f.mime, base64Encode(await f.file.readAsBytes()), f.label));
      } catch (_) {}
    }
    return out;
  }

  List<dynamic> _toolSpecs() => switch (provider.wire) {
    Wire.openai => [
      for (final t in _tools)
        {
          'type': 'function',
          'function': {'name': t.name, 'description': t.description, 'parameters': t.schema},
        },
    ],
    Wire.responses => [
      for (final t in _tools) {'type': 'function', 'name': t.name, 'description': t.description, 'parameters': t.schema, 'strict': false},
    ],
    Wire.anthropic => [
      for (final t in _tools) {'name': t.name, 'description': t.description, 'input_schema': t.schema},
    ],
    Wire.gemini || Wire.antigravity => [
      {
        'functionDeclarations': [
          for (final t in _tools)
            {
              'name': t.name,
              'description': t.description,
              // Claude behind Antigravity wants a schema on every tool, even one that takes nothing
              if (t.properties.isNotEmpty || _claude) 'parameters': t.properties.isEmpty ? {'type': 'object', 'properties': <String, dynamic>{}} : t.schema,
            },
        ],
      },
    ],
    Wire.chatgptWeb || Wire.geminiWeb || Wire.museWeb => const [],
  };

  http.Request _request(String base, Map<String, String> headers, int round) {
    final tools = _tools.isEmpty ? null : _toolSpecs();
    final http.Request req;
    switch (provider.wire) {
      case Wire.openai:
        req = http.Request('POST', Uri.parse('$base/chat/completions'))..body = jsonEncode({'model': _model, 'stream': true, 'messages': _items, 'tools': ?tools, if (_effort != null) 'reasoning_effort': _effort});
      case Wire.responses:
        req = http.Request('POST', Uri.parse('$base/responses'))
          ..body = jsonEncode({
            'model': model,
            'instructions': _system.isNotEmpty ? _system : 'You are a helpful assistant.',
            'input': _items,
            'tools': ?tools,
            'stream': true,
            'store': false,
            if (_effort != null) 'reasoning': {'effort': _effort, 'summary': 'auto'},
          });
      case Wire.anthropic:
        req = http.Request('POST', Uri.parse('$base/messages'))
          ..body = jsonEncode({
            'model': model,
            'stream': true,
            'max_tokens': _effort == null ? 8192 : 32000,
            if (_effort != null) 'thinking': {'type': 'adaptive'},
            if (_effort != null) 'output_config': {'effort': _effort},
            if (_system.isNotEmpty) 'system': _system,
            'messages': _items,
            'tools': ?tools,
          });
      case Wire.gemini:
        req = http.Request('POST', Uri.parse('$base/models/$model:streamGenerateContent?alt=sse'))
          ..body = jsonEncode({
            if (_system.isNotEmpty)
              'systemInstruction': {
                'parts': [
                  {'text': _system},
                ],
              },
            'contents': _items,
            'tools': ?tools,
            if (_effort != null)
              'generationConfig': {
                'thinkingConfig': {'thinkingLevel': _effort == 'max' ? 'high' : _effort, 'includeThoughts': true},
              },
          });
      case Wire.antigravity:
        final about = Settings.i.info[provider.id]?[model];
        final ids = about is Map ? List<String>.from(about['ids'] as List? ?? const []) : const <String>[];
        // a model Google lists once per effort: the effort is the end of the id it knows
        final sent = ids.isEmpty ? model : '$model-${ids.contains(_effort) ? _effort : (ids.contains('high') ? 'high' : ids.last)}';
        final gen = <String, dynamic>{};
        if (_claude) {
          if (model.toLowerCase().contains('thinking')) {
            final budget = const {'low': 1024, 'medium': 4096, 'high': 8192, 'xhigh': 16384, 'max': 24576}[_effort ?? 'high'] ?? 8192;
            gen['thinkingConfig'] = {'include_thoughts': true, 'thinking_budget': budget};
            gen['maxOutputTokens'] = budget + 8192;
          }
        } else if (ids.isNotEmpty) {
          gen['thinkingConfig'] = {'includeThoughts': true};
        } else if (_effort != null) {
          gen['thinkingConfig'] = {'thinkingLevel': _effort == 'max' ? 'high' : _effort, 'includeThoughts': true};
        }
        req = http.Request('POST', Uri.parse('$base/v1internal:streamGenerateContent?alt=sse'))
          ..body = jsonEncode({
            'project': '${Settings.i.auth[provider.id]?['project'] ?? ''}',
            'model': sent,
            'request': {
              if (_system.isNotEmpty)
                'systemInstruction': {
                  'parts': [
                    {'text': _system},
                  ],
                },
              'contents': _items,
              'tools': ?tools,
              if (tools != null && _claude)
                'toolConfig': {
                  'functionCallingConfig': {'mode': 'VALIDATED'},
                },
              if (gen.isNotEmpty) 'generationConfig': gen,
            },
            'requestType': 'agent',
            'userAgent': 'antigravity',
            'requestId': 'agent-${uuid4()}',
          });
      case Wire.chatgptWeb || Wire.geminiWeb || Wire.museWeb:
        throw StateError('the web chats have their own request');
    }
    req.headers.addAll(headers);
    req.headers['accept'] = 'text/event-stream';
    // Copilot: only the user's own turn counts as a premium request
    if (provider.login == 'copilot') req.headers['x-initiator'] = round == 0 ? 'user' : 'agent';
    return req;
  }

  // ---- the loop ----

  Stream<Delta> start() async* {
    final p = provider;
    final msgs = history.where((m) => (m.text.trim().isNotEmpty || m.files.isNotEmpty) && m.error == null).toList();
    if (p.wire == Wire.chatgptWeb || p.wire == Wire.geminiWeb || p.wire == Wire.museWeb) {
      // the chat on chatgpt.com (or gemini.google.com) has no function calling: it answers in words (no phone tools on this lane)
      try {
        for (var moves = 0; ; moves++) {
          var wrote = false;
          try {
            final reply = switch (p.wire) {
              Wire.geminiWeb => geminiWebReply,
              Wire.museWeb => museWebReply,
              _ => chatgptWebReply,
            };
            await for (final d in reply(p, model, effort, system, msgs, _client, () => _cancelled)) {
              wrote = true;
              yield d;
            }
            break;
          } on LimitError catch (e) {
            // this account is used up: the next one answers the same message
            final next = wrote || moves > 8 ? null : await Settings.i.switchAccount(p.id, restSeconds: e.restSeconds);
            if (next == null) rethrow;
            yield Delta(step: movedStep(p, next));
          }
        }
      } catch (e) {
        if (_cancelled) return;
        if (e is AiError) rethrow;
        throw AiError(t('The connection to {} dropped.', p.name));
      } finally {
        _client.close();
      }
      return;
    }
    _tools = env != null && Settings.i.tools ? phoneTools() : const [];
    await _build(msgs);
    var wroteText = false;
    try {
      for (var round = 0; round < _maxRounds; round++) {
        final res = await _send(round);
        if (res == null) return; // cancelled
        if (_moved != null) {
          yield Delta(step: movedStep(p, _moved!, from: _movedFrom, gone: _movedGone));
          _moved = _movedFrom = null;
          _movedGone = false;
        }
        final turn = _Turn();
        var gap = wroteText; // a new round's text starts a new paragraph
        await for (final line in res.stream.transform(utf8.decoder).transform(const LineSplitter())) {
          if (!line.startsWith('data:')) continue;
          final data = line.substring(5).trim();
          if (data.isEmpty || data == '[DONE]') continue;
          Map<String, dynamic> j;
          try {
            j = jsonDecode(data) as Map<String, dynamic>;
          } catch (_) {
            continue;
          }
          final d = _parse(j, turn);
          if (d == null) continue;
          if (d.text.isNotEmpty) {
            turn.text.write(d.text);
            if (gap) {
              gap = false;
              yield const Delta(text: '\n\n');
            }
            wroteText = true;
          }
          yield d;
        }
        if (turn.calls.isEmpty || _cancelled) return;
        // run the tools the model asked for, then hand it the results
        final results = <String>[];
        for (final c in turn.calls) {
          final tool = _tools.where((t) => t.name == c.name).firstOrNull;
          Map<String, dynamic> args;
          try {
            args = c.args ?? (c.raw.trim().isEmpty ? <String, dynamic>{} : Map<String, dynamic>.from(jsonDecode(c.raw) as Map));
          } catch (_) {
            args = {};
          }
          final step = ToolStep(tool: c.name, label: tool?.label(args) ?? c.name);
          yield Delta(step: step);
          String out;
          try {
            if (tool == null) throw ToolError('There is no tool called ${c.name}.');
            out = await tool.run(args, env!);
            step.state = 'done';
            step.detail = _summary(out);
            step.output = out.length > 4000 ? out.substring(0, 4000) : out;
          } catch (e) {
            final why = e is ToolError ? e.message : (e is AiError ? e.message : (e is ApiError ? e.message : 'Something went wrong: $e'));
            out = 'Error: $why';
            step.state = 'error';
            step.detail = why;
          }
          if (_cancelled) return;
          yield Delta(step: step);
          c.args = args;
          results.add(out);
        }
        _append(turn, results);
      }
      yield const Delta(text: '\n\n_(Stopped after many tool steps.)_');
    } catch (e) {
      if (_cancelled) return;
      if (e is AiError) rethrow;
      throw AiError(t('The connection to {} dropped.', p.name));
    } finally {
      _client.close();
    }
  }

  static String _summary(String out) {
    final first = out.trim().split('\n').firstWhere((l) => l.trim().isNotEmpty, orElse: () => '');
    return first.length > 90 ? '${first.substring(0, 88)}…' : first;
  }

  /// Sends one round; on a 401 from a signed-in provider refreshes once, and drops the tools when
  /// the model turns out not to support them.
  String? _moved; // the account (or free model) AFH just moved to, until the reply has said so
  String? _movedFrom; // the free model it moved from
  bool _movedGone = false; // … because the gateway no longer has it, not because of a limit

  // Free models with no key: a model that reached its limit rests, and another free model of the same
  // gateway answers instead. The user's choice is not changed: it is back when its limit lifts.
  static final Map<String, DateTime> _resting = {}; // 'provider/model' → until
  static final Set<String> _gone = {}; // of those, the ones the gateway no longer has
  late String _model = model; // where requests go: [model], or the free model standing in for it
  bool _rests(String id) => _resting['${provider.id}/$id']?.isAfter(DateTime.now()) ?? false;

  bool _handOver() {
    for (final id in Settings.i.models[provider.id] ?? const <String>[]) {
      if (id == _model || _rests(id) || !Settings.i.modelOn(provider.id, id)) continue;
      _movedFrom = modelLabel(provider.id, _model);
      _movedGone = _gone.contains('${provider.id}/$_model');
      _moved = modelLabel(provider.id, id);
      _model = id;
      if (_effort != null && !effortsFor(provider, id).contains(_effort)) _effort = null;
      return true;
    }
    return false;
  }

  Future<http.StreamedResponse?> _send(int round) async {
    final p = provider;
    var refresh = false;
    var moves = 0;
    if (p.keyless && _rests(_model)) _handOver();
    for (var attempt = 0; attempt < 5; attempt++) {
      final String base;
      final Map<String, String> headers;
      try {
        (base, headers) = await _prepare(p, force: refresh);
        refresh = false;
      } on AiError {
        rethrow;
      } catch (_) {
        throw AiError(t('Couldn\'t reach {}. Check your connection.', p.name));
      }
      if (base.isEmpty) throw AiError(t('Set up {} first: You → Models.', p.name));
      final http.StreamedResponse res;
      try {
        res = await _client.send(_request(base, headers, round)).timeout(const Duration(seconds: 90));
      } catch (e) {
        if (_cancelled) return null;
        throw AiError(e is TimeoutException ? t('{} didn\'t answer in time.', p.name) : t('Couldn\'t reach {}. Check your connection.', p.name));
      }
      if (res.statusCode == 200) return res;
      final body = await res.stream.bytesToString();
      if (res.statusCode == 401 && p.signedIn && attempt == 0) {
        refresh = true; // a revoked token: refresh once
        continue;
      }
      if (await noteGrokVersion(p, res.statusCode, body)) continue; // Grok wants a newer client version: now it has it
      if (p.wire == Wire.antigravity && antigravitySuspended(body)) {
        await blockSignIn(p, body); // Google turned the account off: nothing more goes to it (a second strike can be permanent)
        throw AiError(t(antigravityBlocked));
      }
      if (res.statusCode == 404 && p.wire == Wire.antigravity) {
        if (!_rechecked && await recheckAntigravityProject(p)) {
          _rechecked = true; // Google moved the account's quota to another project: try there once
          continue;
        }
        throw AiError(t('Google says this account can\'t use {}. Pick another model.', modelLabel(p.id, model)));
      }
      if (_effort != null && const {400, 404, 422}.contains(res.statusCode) && RegExp(r'effort|thinking|reasoning', caseSensitive: false).hasMatch(body)) {
        _effort = null; // this model has no effort setting: use its default
        continue;
      }
      if (_tools.isNotEmpty && round == 0 && const {400, 404, 422}.contains(res.statusCode) && RegExp(r'tool|function', caseSensitive: false).hasMatch(body)) {
        _tools = const []; // this model can't use tools: answer without them
        continue;
      }
      if (p.keyless && moves < 12) {
        // a free model at its limit, or gone from the gateway for now: it rests and the next free one answers
        final gone = const {404, 502, 503}.contains(res.statusCode) || body.contains('paid_model_auth_required') || body.contains('PAID_MODEL_AUTH_REQUIRED');
        final limit = usedUp(res.statusCode, body, res.headers);
        final wait = limit ?? (gone ? 3600 : null);
        if (wait != null) {
          limit == null ? _gone.add('${p.id}/$_model') : _gone.remove('${p.id}/$_model');
          _resting['${p.id}/$_model'] = DateTime.now().add(Duration(seconds: wait.clamp(60, 21600)));
          if (_handOver()) {
            moves++;
            attempt--;
            continue;
          }
        }
      }
      final rest = usedUp(res.statusCode, body, res.headers);
      if (rest != null && moves < 8) {
        // this account is used up: it rests, and the next one sends the same request
        final next = await Settings.i.switchAccount(p.id, restSeconds: rest);
        if (next != null) {
          moves++;
          _moved = next;
          attempt--;
          continue;
        }
      }
      throw httpFail(res.statusCode, body);
    }
    throw AiError(t('{} kept refusing the request.', p.name));
  }

  /// Adds the model's turn (its text and tool calls) and the tool results to the conversation.
  void _append(_Turn t, List<String> results) {
    final text = t.text.toString();
    switch (provider.wire) {
      case Wire.openai:
        _items.add({
          'role': 'assistant',
          'content': text.isEmpty ? null : text,
          'tool_calls': [
            for (final c in t.calls)
              {
                'id': c.id,
                'type': 'function',
                'function': {'name': c.name, 'arguments': jsonEncode(c.args)},
              },
          ],
        });
        for (final (i, c) in t.calls.indexed) {
          _items.add({'role': 'tool', 'tool_call_id': c.id, 'content': results[i]});
        }
      case Wire.responses:
        if (text.isNotEmpty) {
          _items.add({
            'type': 'message',
            'role': 'assistant',
            'content': [
              {'type': 'output_text', 'text': text},
            ],
          });
        }
        for (final (i, c) in t.calls.indexed) {
          _items.add({'type': 'function_call', 'call_id': c.id, 'name': c.name, 'arguments': jsonEncode(c.args)});
          _items.add({'type': 'function_call_output', 'call_id': c.id, 'output': results[i]});
        }
      case Wire.anthropic:
        _items.add({
          'role': 'assistant',
          'content': [
            if (text.isNotEmpty) {'type': 'text', 'text': text},
            for (final c in t.calls) {'type': 'tool_use', 'id': c.id, 'name': c.name, 'input': c.args},
          ],
        });
        _items.add({
          'role': 'user',
          'content': [
            for (final (i, c) in t.calls.indexed) {'type': 'tool_result', 'tool_use_id': c.id, 'content': results[i]},
          ],
        });
      case Wire.chatgptWeb || Wire.geminiWeb || Wire.museWeb:
        break;
      case Wire.gemini || Wire.antigravity:
        // the model's parts go back as they came: Gemini checks their thought signatures
        _items.add({
          'role': 'model',
          'parts': [
            if (text.isNotEmpty) {'text': text},
            ...t.rawParts,
          ],
        });
        _items.add({
          'role': 'user',
          'parts': [
            for (final (i, c) in t.calls.indexed)
              {
                'functionResponse': {
                  'name': c.name,
                  if (!c.id.startsWith('call_')) 'id': c.id,
                  'response': {'result': results[i]},
                },
              },
          ],
        });
    }
  }

  // ---- reading the stream ----

  Delta? _parse(Map<String, dynamic> j, _Turn turn) {
    switch (provider.wire) {
      case Wire.openai:
        if (j['error'] != null) throw AiError('${j['error'] is Map ? (j['error'] as Map)['message'] : j['error']}');
        final choices = j['choices'] as List?;
        if (choices == null || choices.isEmpty) return null;
        final d = (choices.first as Map)['delta'] as Map? ?? {};
        for (final (n, tc) in ((d['tool_calls'] as List?) ?? const []).indexed) {
          final i = (tc['index'] as num?)?.toInt() ?? n;
          final c = turn.byIndex.putIfAbsent(i, () {
            final c = _Call('call_$i', '');
            turn.calls.add(c);
            return c;
          });
          if (tc['id'] is String && (tc['id'] as String).isNotEmpty) c.id = tc['id'] as String;
          final f = tc['function'] as Map? ?? {};
          if (f['name'] is String) c.name += f['name'] as String;
          if (f['arguments'] is String) c.raw += f['arguments'] as String;
          if (f['arguments'] is Map) c.args = Map<String, dynamic>.from(f['arguments'] as Map);
        }
        final text = d['content'] as String? ?? '';
        final reasoning = (d['reasoning_content'] ?? d['reasoning']) as String? ?? '';
        if (text.isEmpty && reasoning.isEmpty) return null;
        return Delta(text: text, reasoning: reasoning);
      case Wire.responses:
        switch (j['type']) {
          case 'response.output_text.delta':
            return Delta(text: j['delta'] as String? ?? '');
          case 'response.reasoning_summary_text.delta' || 'response.reasoning_text.delta':
            return Delta(reasoning: j['delta'] as String? ?? '');
          case 'response.reasoning_summary_part.added':
            return turn.summaryParts++ > 0 ? const Delta(reasoning: '\n\n') : null;
          case 'response.output_item.added':
            final item = j['item'] as Map? ?? {};
            if (item['type'] == 'function_call') {
              final c = _Call('${item['call_id'] ?? item['id']}', '${item['name'] ?? ''}')..raw = item['arguments'] as String? ?? '';
              turn.calls.add(c);
              turn.byItem['${item['id']}'] = c;
            }
            return null;
          case 'response.function_call_arguments.delta':
            turn.byItem['${j['item_id']}']?.raw += j['delta'] as String? ?? '';
            return null;
          case 'response.output_item.done':
            final item = j['item'] as Map? ?? {};
            final c = turn.byItem['${item['id']}'];
            if (c != null && item['arguments'] is String) c.raw = item['arguments'] as String;
            return null;
          case 'response.failed':
            final e = (j['response'] as Map?)?['error'];
            throw AiError('${e is Map ? e['message'] : e ?? t('The provider reported an error.')}');
          case 'error':
            throw AiError('${j['message'] ?? (j['error'] is Map ? j['error']['message'] : null) ?? t('The provider reported an error.')}');
          default:
            return null;
        }
      case Wire.anthropic:
        switch (j['type']) {
          case 'content_block_start':
            final b = j['content_block'] as Map? ?? {};
            if (b['type'] == 'tool_use') {
              final c = _Call('${b['id']}', '${b['name']}');
              turn.calls.add(c);
              turn.byIndex[(j['index'] as num).toInt()] = c;
            }
            return null;
          case 'content_block_delta':
            final d = j['delta'] as Map;
            if (d['type'] == 'text_delta') return Delta(text: d['text'] as String? ?? '');
            if (d['type'] == 'thinking_delta') return Delta(reasoning: d['thinking'] as String? ?? '');
            if (d['type'] == 'input_json_delta') turn.byIndex[(j['index'] as num).toInt()]?.raw += d['partial_json'] as String? ?? '';
            return null;
          case 'error':
            throw AiError('${(j['error'] as Map?)?['message'] ?? t('The provider reported an error.')}');
          default:
            return null;
        }
      case Wire.chatgptWeb || Wire.geminiWeb || Wire.museWeb:
        return null;
      case Wire.gemini || Wire.antigravity:
        if (j['response'] is Map) j = Map<String, dynamic>.from(j['response'] as Map); // Antigravity wraps each chunk
        if (j['error'] != null) throw AiError('${j['error'] is Map ? ((j['error'] as Map)['message'] ?? j['error']) : j['error']}');
        final cands = j['candidates'] as List?;
        if (cands == null || cands.isEmpty) return null;
        final parts = ((cands.first as Map)['content'] as Map?)?['parts'] as List? ?? [];
        var text = '', reasoning = '';
        for (final part in parts) {
          final pt = Map<String, dynamic>.from(part as Map);
          if (pt['functionCall'] is Map) {
            final f = Map<String, dynamic>.from(pt['functionCall'] as Map);
            if (provider.wire == Wire.antigravity && f['id'] == null) {
              f['id'] = 'tool_${uuid4()}'; // Claude behind Antigravity wants an id on both halves of a call
              pt['functionCall'] = f;
            }
            turn.calls.add(_Call('${f['id'] ?? 'call_${turn.calls.length}'}', '${f['name']}')..args = Map<String, dynamic>.from(f['args'] as Map? ?? {}));
            turn.rawParts.add(pt);
            continue;
          }
          final t = pt['text'] as String? ?? '';
          if (pt['thought'] == true) {
            reasoning += t;
          } else {
            text += t;
          }
        }
        if (text.isEmpty && reasoning.isEmpty) return null;
        return Delta(text: text, reasoning: reasoning);
    }
  }
}

/// What the model said in one round, and the tools it asked for.
class _Turn {
  final text = StringBuffer();
  final calls = <_Call>[];
  final byIndex = <int, _Call>{};
  final byItem = <String, _Call>{};
  final rawParts = <Map<String, dynamic>>[];
  int summaryParts = 0;
}

class _Call {
  _Call(this.id, this.name);
  String id;
  String name;
  String raw = ''; // arguments as they stream in
  Map<String, dynamic>? args;
}

/// A short title from the first message, so the list reads well without an extra request.
String titleFrom(String text) {
  var t = text.trim().replaceAll(RegExp(r'\s+'), ' ');
  t = t.replaceAll(RegExp(r'^(hey|hi|hello|please|can you|could you)[,!\s]+', caseSensitive: false), '');
  if (t.isEmpty) return 'New chat';
  t = t[0].toUpperCase() + t.substring(1);
  return t.length > 48 ? '${t.substring(0, 46).trimRight()}…' : t;
}

/// The effort levels this model takes; empty when it has none (or we can't tell).
List<String> effortsFor(Provider p, String model) {
  final about = Settings.i.info[p.id]?[model];
  final listed = about is Map ? List<String>.from(about['variants'] as List? ?? const []) : const <String>[];
  if (listed.isNotEmpty || p.wire == Wire.antigravity || p.wire == Wire.chatgptWeb || p.wire == Wire.geminiWeb || p.wire == Wire.museWeb) return listed;
  final m = model.toLowerCase();
  if (RegExp(r'claude.*(opus|sonnet|fable|haiku-[5-9])').hasMatch(m) && RegExp(r'(4-[5-9]|-5|-6)').hasMatch(m)) return const ['low', 'medium', 'high', 'max'];
  if (RegExp(r'gemini-(3|4)').hasMatch(m)) return const ['low', 'high'];
  if (RegExp(r'(^|/)(gpt-[5-9]|o[1-9])').hasMatch(m) || p.login == 'chatgpt' || p.login == 'chatgpt-plan') return const ['low', 'medium', 'high'];
  if (RegExp(r'grok-[4-9]|gpt-oss|deepseek-(r|v[4-9])|qwen-?[4-9]|kimi-k[3-9]|glm-[5-9]').hasMatch(m)) return const ['low', 'medium', 'high'];
  return const [];
}

/// The name to show for a model: the one its provider's list gave, else one made from the id.
String modelLabel(String providerId, String model) {
  final about = Settings.i.info[providerId]?[model];
  final name = about is Map ? '${about['name'] ?? ''}'.trim() : '';
  return name.isNotEmpty ? name : prettyModel(model);
}

/// "claude-opus-5-5" → "Claude Opus 5.5", "openai/gpt-6-mini" → "GPT 6 mini".
String prettyModel(String id) {
  var s = id.split('/').last.replaceAll(RegExp(r'[:@].*$'), '').replaceAll(RegExp(r'-(\d{8}|latest|preview.*)$'), '');
  s = s.replaceAllMapped(RegExp(r'(?<=[a-zA-Z]|^)-?(\d+)-(\d{1,2})(?=$|-)'), (m) => ' ${m[1]}.${m[2]}');
  s = s.replaceAll(RegExp(r'[-_]+'), ' ').trim();
  const caps = {'gpt': 'GPT', 'glm': 'GLM', 'ai': 'AI', 'oss': 'OSS', 'vl': 'VL', 'r1': 'R1'};
  return s.split(' ').where((w) => w.isNotEmpty).map((w) => caps[w.toLowerCase()] ?? (RegExp(r'^[a-z]').hasMatch(w) ? w[0].toUpperCase() + w.substring(1) : w)).join(' ');
}
