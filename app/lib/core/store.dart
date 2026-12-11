// What the app keeps on the phone: provider keys (in the system keychain / keystore), settings, and
// the chats themselves (one JSON file per chat, plus their photos and files, in the app's own folder).
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'crypt.dart' show uuid4;

const _secure = FlutterSecureStorage();

String newId() {
  final r = Random.secure();
  return DateTime.now().millisecondsSinceEpoch.toRadixString(36) + List.generate(6, (_) => r.nextInt(36).toRadixString(36)).join();
}

/// Settings and secrets.
class Settings extends ChangeNotifier {
  Settings._();
  static final Settings i = Settings._();

  late SharedPreferences _p;
  final Map<String, String> keys = {}; // provider id → API key
  final Map<String, List<String>> models = {}; // provider id → models fetched with the key
  final Map<String, Map<String, dynamic>> auth = {}; // provider id → sign-in tokens (ChatGPT, Copilot, Google…)
  final Map<String, Map<String, dynamic>> info = {}; // provider id → model → {name, variants, ids}: what its list said
  final Map<String, Map<String, dynamic>> shared = {}; // provider id → the provider as a computer shared it
  final Map<String, List<Map<String, dynamic>>> accounts = {}; // provider id → its keys and sign-ins; keys/auth hold the one in use
  final Map<String, Set<String>> modelsOff = {}; // provider id → the models the user switched off: they stay out of the picker
  String? relayToken;
  String? relayEmail;

  Future<void> load() async {
    _p = await SharedPreferences.getInstance();
    if (!_p.containsKey('installed')) {
      // iOS keeps the keychain after the app is deleted, so a reinstall would open still signed in. Nothing
      // saved at all means a new install: it starts from zero. An update keeps its settings and only gets the mark.
      if (_p.getKeys().isEmpty) {
        try {
          await _secure.deleteAll();
        } catch (_) {}
      }
      await _p.setBool('installed', true);
    }
    try {
      final all = await _secure.readAll();
      for (final e in all.entries) {
        if (e.key.startsWith('key.')) keys[e.key.substring(4)] = e.value;
        if (e.key.startsWith('auth.')) auth[e.key.substring(5)] = jsonDecode(e.value) as Map<String, dynamic>;
        if (e.key.startsWith('share.')) shared[e.key.substring(6)] = jsonDecode(e.value) as Map<String, dynamic>;
        if (e.key.startsWith('accts.')) {
          accounts[e.key.substring(6)] = [for (final a in jsonDecode(e.value) as List) Map<String, dynamic>.from(a as Map)];
        }
      }
      // a key or sign-in saved before 2.3 is the provider's first account
      for (final id in {...keys.keys, ...auth.keys}) {
        if ((accounts[id] ?? const []).isEmpty) {
          accounts[id] = [
            {'id': newId(), if (keys[id] != null) 'api_key': keys[id], if (auth[id] != null) 'auth': auth[id]},
          ];
        }
      }
      relayToken = all['relay.token'];
    } catch (_) {
      // a keystore that can't be read (restored backup on a new phone): start over
      await _secure.deleteAll();
    }
    relayEmail = _p.getString('relay.email');
    final m = _p.getString('models');
    if (m != null) {
      (jsonDecode(m) as Map<String, dynamic>).forEach((k, v) => models[k] = List<String>.from(v as List));
    }
    try {
      (jsonDecode(_p.getString('models.info') ?? '{}') as Map<String, dynamic>).forEach((k, v) => info[k] = Map<String, dynamic>.from(v as Map));
    } catch (_) {}
    try {
      (jsonDecode(_p.getString('models.off') ?? '{}') as Map<String, dynamic>).forEach((k, v) => modelsOff[k] = {for (final x in v as List) '$x'});
    } catch (_) {}
  }

  bool get onboarded => _p.getBool('onboarded') ?? false;
  set onboarded(bool v) {
    _p.setBool('onboarded', v);
    notifyListeners();
  }

  /// "provider/model" picked last, used for new chats.
  String? get lastModel => _p.getString('lastModel');
  set lastModel(String? v) {
    if (v == lastModel) return;
    v == null ? _p.remove('lastModel') : _p.setString('lastModel', v);
    onModelPicked?.call(); // the account's other devices follow (sync.dart)
  }

  /// Called when the model for new chats changes.
  void Function()? onModelPicked;

  String get system => _p.getString('system') ?? '';
  set system(String v) {
    _p.setString('system', v);
    notifyListeners();
  }

  // ---- appearance ----
  String get themeMode => _p.getString('look.mode') ?? _p.getString('theme.mode') ?? 'system'; // system | dark | light
  String get accent => _p.getString('look.accent') ?? 'ember';
  bool get black => _p.getBool('look.black') ?? false; // pure black on OLED
  double get textScale => _p.getDouble('look.text') ?? 1;
  bool get haptics => _p.getBool('look.haptics') ?? true;
  bool get calm => _p.getBool('look.calm') ?? false; // fewer animations
  String get language => _p.getString('language') ?? 'system'; // system | en | ar

  // ---- plain preferences ----
  bool flag(String key, [bool fallback = false]) => _p.getBool(key) ?? fallback;
  String str(String key, [String fallback = '']) => _p.getString(key) ?? fallback;
  double dbl(String key, double fallback) => _p.getDouble(key) ?? fallback;
  List<String> strings(String key) => _p.getStringList(key) ?? const [];

  /// Saves a preference (bool, String, double or a list of strings; null removes it) and redraws.
  void put(String key, Object? v, {bool quiet = false}) {
    switch (v) {
      case null:
        _p.remove(key);
      case bool b:
        _p.setBool(key, b);
      case String s:
        _p.setString(key, s);
      case double d:
        _p.setDouble(key, d);
      case List<String> l:
        _p.setStringList(key, l);
    }
    if (!quiet) notifyListeners();
  }

  List<Assistant> get assistants {
    final raw = _p.getString('assistants');
    if (raw == null) return const [];
    try {
      return [for (final a in jsonDecode(raw) as List) Assistant.fromJson(Map<String, dynamic>.from(a as Map))];
    } catch (_) {
      return const [];
    }
  }

  set assistants(List<Assistant> v) {
    _p.setString('assistants', jsonEncode([for (final a in v) a.toJson()]));
    notifyListeners();
  }

  Assistant? assistant(String? id) => id == null ? null : assistants.where((a) => a.id == id).firstOrNull;

  // ---- providers ----
  String? baseUrl(String provider) => _p.getString('base.$provider');
  void setBaseUrl(String provider, String? url) {
    url == null || url.isEmpty ? _p.remove('base.$provider') : _p.setString('base.$provider', url);
    notifyListeners();
  }

  Future<void> setKey(String provider, String? key) async {
    await _cred(provider, key: key ?? '', setsKey: true);
    if ((accounts[provider] ?? const []).isEmpty) {
      models.remove(provider);
      info.remove(provider);
    }
    await _saveModels();
    notifyListeners();
  }

  // ---- several accounts per provider ----

  String? _anotherFor;

  /// The next key or sign-in saved for [provider] becomes one more account instead of replacing the one
  /// in use. Null takes that back.
  void addAnother(String? provider) => _anotherFor = provider;

  /// Who a sign-in belongs to, when it says so (an e-mail or an account id): the same one again is updated.
  static String? _who(Object? auth) {
    if (auth is! Map) return null;
    for (final k in const ['email', 'account']) {
      final v = auth[k];
      if (v is String && v.contains('@')) return v.toLowerCase();
    }
    final id = auth['account_id'] ?? auth['user_id'];
    return id is String && id.isNotEmpty ? id : null;
  }

  Map<String, dynamic>? activeAccount(String provider) {
    final list = accounts[provider] ?? const <Map<String, dynamic>>[];
    final id = _p.getString('acct.$provider');
    return list.where((a) => a['id'] == id).firstOrNull ?? list.where(accountOn).firstOrNull ?? list.firstOrNull;
  }

  /// An account the user switched off stays saved but is never used or moved to.
  bool accountOn(Map account) => account['enabled'] != false;

  /// Switches an account on or off. The one in use hands over to the next one that is on; the last one that
  /// is on can't be switched off (false).
  Future<bool> setAccountOn(String provider, String id, bool on) async {
    final list = accounts[provider] ?? const <Map<String, dynamic>>[];
    final a = list.where((x) => x['id'] == id).firstOrNull;
    if (a == null) return false;
    if (on) {
      a.remove('enabled');
    } else {
      final at = list.indexOf(a);
      final next = [...list.skip(at + 1), ...list.take(at)].where(accountOn).firstOrNull;
      if (next == null) return false;
      a['enabled'] = false;
      if (activeAccount(provider) == a) await _p.setString('acct.$provider', '${next['id']}');
    }
    await _saveAccounts(provider);
    notifyListeners();
    return true;
  }

  // ---- models switched off ----

  bool modelOn(String provider, String model) => !(modelsOff[provider]?.contains(model) ?? false);

  /// Switches models on or off for the picker. The last one that is on stays on (false).
  Future<bool> setModelsOn(String provider, Iterable<String> which, bool on) async {
    final off = modelsOff.putIfAbsent(provider, () => {});
    if (on) {
      off.removeAll(which);
    } else {
      final left = (models[provider] ?? const <String>[]).where((m) => !off.contains(m) && !which.contains(m));
      if (left.isEmpty) return false;
      off.addAll(which);
    }
    if (off.isEmpty) modelsOff.remove(provider);
    await _p.setString('models.off', jsonEncode({for (final e in modelsOff.entries) e.key: e.value.toList()}));
    notifyListeners();
    return true;
  }

  /// What to call an account: its own label, who signed in, or the end of its key.
  String accountLabel(String provider, Map account) {
    if (account['label'] is String && (account['label'] as String).isNotEmpty) return account['label'] as String;
    final auth = account['auth'];
    if (auth is Map) {
      for (final k in const ['email', 'account']) {
        if (auth[k] is String && (auth[k] as String).trim().isNotEmpty) return auth[k] as String;
      }
    }
    final key = '${account['api_key'] ?? ''}';
    if (key.length > 8) return '••••${key.substring(key.length - 4)}';
    final n = (accounts[provider] ?? const []).indexOf(account as Map<String, dynamic>);
    return 'Account ${n + 1}';
  }

  /// Which accounts a provider has, as one short text with no secret in it: it changes when one is added or removed.
  String accountMarks(String provider) {
    final marks = [
      for (final a in accounts[provider] ?? const <Map<String, dynamic>>[]) _who(a['auth']) ?? 'k${'${a['api_key'] ?? ''}'.hashCode}:${(a['auth'] as Map?)?['type'] ?? ''}',
    ]..sort();
    return marks.join('|');
  }

  /// Seconds until a resting account (one that hit its limit) is tried again; 0 when it is not resting.
  int resting(Map account) {
    final left = ((account['rest'] as num?) ?? 0).toInt() - DateTime.now().millisecondsSinceEpoch ~/ 1000;
    return left > 0 ? left : 0;
  }

  Future<void> _saveAccounts(String provider) async {
    final list = accounts[provider] ?? const [];
    if (list.isEmpty) {
      accounts.remove(provider);
      await _secure.delete(key: 'accts.$provider');
      await _p.remove('acct.$provider');
    } else {
      await _secure.write(key: 'accts.$provider', value: jsonEncode(list));
    }
    // the account in use, where every request reads it
    final a = activeAccount(provider);
    final key = a?['api_key'];
    final au = a?['auth'];
    if (key is String && key.isNotEmpty) {
      keys[provider] = key;
      await _secure.write(key: 'key.$provider', value: key);
    } else {
      keys.remove(provider);
      await _secure.delete(key: 'key.$provider');
    }
    if (au is Map) {
      auth[provider] = Map<String, dynamic>.from(au);
      await _secure.write(key: 'auth.$provider', value: jsonEncode(au));
    } else {
      auth.remove(provider);
      await _secure.delete(key: 'auth.$provider');
    }
  }

  /// Saves a key or a sign-in into the account in use, or into a new one after [addAnother]. [quiet] is a
  /// token refresh: it never changes which account is in use.
  Future<void> _cred(String provider, {String key = '', bool setsKey = false, Map<String, dynamic>? auth, bool setsAuth = false, bool quiet = false}) async {
    final list = accounts.putIfAbsent(provider, () => []);
    var a = activeAccount(provider);
    final adds = (setsKey && key.isNotEmpty) || (setsAuth && auth != null);
    if (adds) {
      final fresh = _anotherFor == provider;
      if (fresh) _anotherFor = null;
      Map<String, dynamic>? same;
      if (setsKey) {
        same = list.where((x) => x['api_key'] == key).firstOrNull;
      } else if (_who(auth) != null) {
        same = list.where((x) => _who(x['auth']) == _who(auth)).firstOrNull;
      }
      if (same != null) {
        a = same;
      } else if (fresh || a == null) {
        a = {'id': newId()};
        list.add(a);
      }
      if (!quiet) {
        await _p.setString('acct.$provider', '${a['id']}');
        a.remove('rest');
      }
    }
    if (a != null) {
      if (setsKey) key.isEmpty ? a.remove('api_key') : a['api_key'] = key;
      if (setsAuth) auth == null ? a.remove('auth') : a['auth'] = auth;
      if (a['api_key'] == null && a['auth'] == null) {
        list.remove(a);
        await _p.remove('acct.$provider');
      }
    }
    await _saveAccounts(provider);
  }

  /// One set (sync.dart): a provider's accounts become exactly [list], as the account's other devices have
  /// them. An account that stays keeps what is this phone's own (its rest after a limit), and the one in use
  /// stays in use when it is still there and on.
  Future<void> setAccounts(String provider, List<Map<String, dynamic>> list) async {
    final had = {for (final a in accounts[provider] ?? const <Map<String, dynamic>>[]) '${a['id']}': a};
    accounts[provider] = [
      for (final a in list)
        {
          ...a,
          if (had['${a['id']}']?['rest'] != null) 'rest': had['${a['id']}']!['rest'],
        },
    ];
    final inUse = _p.getString('acct.$provider');
    final now = accounts[provider]!;
    if (!now.any((a) => a['id'] == inUse && accountOn(a))) {
      final next = now.where(accountOn).firstOrNull ?? now.firstOrNull;
      next == null ? await _p.remove('acct.$provider') : await _p.setString('acct.$provider', '${next['id']}');
    }
    await _saveAccounts(provider);
    notifyListeners();
  }

  /// One set: the models switched off for a provider become exactly [off].
  Future<void> setModelsOff(String provider, Set<String> off) async {
    off.isEmpty ? modelsOff.remove(provider) : modelsOff[provider] = {...off};
    await _p.setString('models.off', jsonEncode({for (final e in modelsOff.entries) e.key: e.value.toList()}));
    notifyListeners();
  }

  /// A secret of the app's own (the key of the account's set), kept where the keys are kept; null forgets it.
  Future<String?> secret(String name) async {
    try {
      return await _secure.read(key: 'own.$name');
    } catch (_) {
      return null;
    }
  }

  Future<void> setSecret(String name, String? value) => value == null ? _secure.delete(key: 'own.$name') : _secure.write(key: 'own.$name', value: value);

  /// Adds accounts that came with a shared provider (the same key or sign-in again is updated). [use] is the
  /// id of the one its owner had in use: it becomes the one in use here when this phone had none.
  Future<void> addAccounts(String provider, List<Map> incoming, {String? use}) async {
    final list = accounts.putIfAbsent(provider, () => []);
    final had = list.isNotEmpty;
    String? first;
    for (final x in incoming) {
      final key = x['api_key'];
      final au = x['auth'];
      if ((key is! String || key.isEmpty) && au is! Map) continue;
      var a = list.where((m) => (key is String && key.isNotEmpty && m['api_key'] == key) || (_who(au) != null && _who(m['auth']) == _who(au))).firstOrNull;
      if (a == null) {
        a = {'id': x['id'] is String && !list.any((m) => m['id'] == x['id']) ? x['id'] : newId()};
        list.add(a);
      }
      if (key is String && key.isNotEmpty) a['api_key'] = key;
      if (au is Map) a['auth'] = Map<String, dynamic>.from(au);
      if (x['label'] is String && (x['label'] as String).isNotEmpty) a['label'] = x['label'];
      if (x['id'] == use && use != null) {
        first = '${a['id']}';
        use = null; // found: later ones don't take its place
      } else {
        first ??= '${a['id']}';
      }
    }
    if (!had && first != null) await _p.setString('acct.$provider', first);
    await _saveAccounts(provider);
    notifyListeners();
  }

  Future<void> useAccount(String provider, String id) async {
    final a = (accounts[provider] ?? const []).where((x) => x['id'] == id).firstOrNull;
    if (a == null) return;
    a.remove('rest');
    a.remove('enabled');
    await _p.setString('acct.$provider', id);
    await _saveAccounts(provider);
    notifyListeners();
  }

  Future<void> removeAccount(String provider, String id) async {
    final list = accounts[provider];
    if (list == null) return;
    list.removeWhere((x) => x['id'] == id);
    if (_p.getString('acct.$provider') == id) await _p.remove('acct.$provider');
    await _saveAccounts(provider);
    if (list.isEmpty) {
      models.remove(provider);
      info.remove(provider);
      await _saveModels();
    }
    notifyListeners();
  }

  /// Forgets a provider's every key and sign-in.
  Future<void> removeAccounts(String provider) async {
    accounts[provider]?.clear();
    await _saveAccounts(provider);
    models.remove(provider);
    info.remove(provider);
    await _saveModels();
    notifyListeners();
  }

  /// The account in use hit its limit: it rests, and the next one that is not resting takes over.
  /// Returns that account's label, or null when there is no other account to use.
  Future<String?> switchAccount(String provider, {int restSeconds = 1800}) async {
    final list = accounts[provider] ?? const <Map<String, dynamic>>[];
    final cur = activeAccount(provider);
    if (cur == null || list.length < 2) return null;
    final now = DateTime.now().millisecondsSinceEpoch ~/ 1000;
    cur['rest'] = now + restSeconds;
    final at = list.indexOf(cur);
    for (var n = 1; n < list.length; n++) {
      final a = list[(at + n) % list.length];
      if (((a['rest'] as num?) ?? 0) > now || !accountOn(a)) continue;
      await _p.setString('acct.$provider', '${a['id']}');
      await _saveAccounts(provider);
      notifyListeners();
      return accountLabel(provider, a);
    }
    await _saveAccounts(provider);
    return null;
  }

  /// Sign-in tokens; null signs out (and forgets the models it could use).
  Future<void> setAuth(String provider, Map<String, dynamic>? value, {bool quiet = false}) async {
    await _cred(provider, auth: value, setsAuth: true, quiet: quiet);
    if (value == null && (accounts[provider] ?? const []).isEmpty) {
      models.remove(provider);
      info.remove(provider);
      await _saveModels();
    }
    if (!quiet) notifyListeners(); // a token refresh mid-reply needn't rebuild the screen
  }

  /// Whether the model may use tools (web search, location, reminders…).
  bool get tools => _p.getBool('tools') ?? true;
  set tools(bool v) => put('tools', v);

  /// What the user wrote about themselves in AFH on a computer (About you, custom instructions): it comes with the
  /// account's set, and the chats on this phone know it too.
  Map<String, dynamic> get about {
    try {
      final v = jsonDecode(_p.getString('set.about') ?? '{}');
      return v is Map ? Map<String, dynamic>.from(v) : {};
    } catch (_) {
      return {};
    }
  }

  /// Things the user asked the assistant to remember, added to every chat.
  List<String> get memory => _p.getStringList('memory') ?? const [];
  set memory(List<String> v) => put('memory', v);

  /// Fields a provider's address is built from (Azure resource name, Cloudflare account id…).
  String? param(String provider, String name) => _p.getString('param.$provider.$name');
  void setParam(String provider, String name, String? value) {
    value == null || value.isEmpty ? _p.remove('param.$provider.$name') : _p.setString('param.$provider.$name', value);
  }

  /// The models a provider can use; [about] is what its list said of each (its name, its effort levels).
  Future<void> setModels(String provider, List<String> list, {Map<String, dynamic>? about}) async {
    models[provider] = list;
    about == null || about.isEmpty ? info.remove(provider) : info[provider] = about;
    await _saveModels();
    notifyListeners();
  }

  Future<void> _saveModels() async {
    await _p.setString('models', jsonEncode(models));
    await _p.setString('models.info', jsonEncode(info));
  }

  /// Providers that are not in the built-in list: shared from a computer or another phone.
  List<Map<String, dynamic>> get ownProviders {
    try {
      return [for (final x in jsonDecode(_p.getString('providers.own') ?? '[]') as List) Map<String, dynamic>.from(x as Map)];
    } catch (_) {
      return [];
    }
  }

  Future<void> setOwnProviders(List<Map<String, dynamic>> v) => _p.setString('providers.own', jsonEncode(v));

  /// This phone's host id for OpenAI's plan sharing (signin.dart, chatgpt-plan): made once, kept, opaque.
  Future<String> openaiHost() async {
    var h = _p.getString('openai.host') ?? '';
    if (!h.startsWith('urn:uuid:')) {
      h = 'urn:uuid:${uuid4()}';
      await _p.setString('openai.host', h);
    }
    return h;
  }

  /// The provider as a computer shared it, kept whole so that sharing it on loses nothing; null forgets it.
  Future<void> setShared(String provider, Map<String, dynamic>? entry) async {
    if (entry == null) {
      shared.remove(provider);
      await _secure.delete(key: 'share.$provider');
    } else {
      shared[provider] = entry;
      await _secure.write(key: 'share.$provider', value: jsonEncode(entry));
    }
  }

  Future<void> setRelay(String? token, String? email) async {
    relayToken = token;
    relayEmail = email;
    if (token == null) {
      await _secure.delete(key: 'relay.token');
      await _p.remove('relay.email');
    } else {
      await _secure.write(key: 'relay.token', value: token);
      await _p.setString('relay.email', email ?? '');
    }
    notifyListeners();
  }
}

/// A persona for chats: its own instructions, and optionally its own model.
class Assistant {
  Assistant({required this.id, this.name = '', this.system = '', this.model, this.icon = 'sparkles'});
  final String id;
  String name, system, icon;
  String? model; // "provider/model"
  Map<String, dynamic> toJson() => {'id': id, 'name': name, 'system': system, 'icon': icon, 'model': ?model};
  factory Assistant.fromJson(Map<String, dynamic> j) => Assistant(
    id: j['id'] as String,
    name: j['name'] as String? ?? '',
    system: j['system'] as String? ?? '',
    icon: j['icon'] as String? ?? 'sparkles',
    model: j['model'] as String?,
  );
}

/// A photo or file that goes with a message. [name] is the file's name inside the app's own media folder
/// (a name, not a path: iOS moves the folder when the app updates).
class Att {
  Att({required this.name, required this.label, this.mime = 'application/octet-stream', this.size = 0, this.text});
  final String name, label, mime;
  final int size;
  final String? text; // a text file's contents, sent as text
  bool get isImage => mime.startsWith('image/');
  bool get isPdf => mime == 'application/pdf';
  File get file => Media.file(name);
  Map<String, dynamic> toJson() => {'name': name, 'label': label, 'mime': mime, 'size': size, 'text': ?text};
  factory Att.fromJson(Map<String, dynamic> j) => Att(
    name: j['name'] as String? ?? '',
    label: j['label'] as String? ?? '',
    mime: j['mime'] as String? ?? 'application/octet-stream',
    size: (j['size'] as num?)?.toInt() ?? 0,
    text: j['text'] as String?,
  );
}

const _mimes = {
  'jpg': 'image/jpeg',
  'jpeg': 'image/jpeg',
  'png': 'image/png',
  'webp': 'image/webp',
  'gif': 'image/gif',
  'heic': 'image/heic',
  'heif': 'image/heic',
  'pdf': 'application/pdf',
  'zip': 'application/zip',
  'mp4': 'video/mp4',
  'mp3': 'audio/mpeg',
  'm4a': 'audio/mp4',
};
final _textTypes =
    'txt md csv tsv json yaml yml xml html css js ts tsx jsx py dart java kt swift c h cpp cs go rs rb php sh ps1 sql toml ini log gradle vue svelte srt lua r'
        .split(' ')
        .toSet();

/// Photos and files kept with chats, in one folder of the app.
class Media {
  static late Directory dir;
  static Future<void> load() async {
    dir = Directory('${(await getApplicationSupportDirectory()).path}/chats/images');
    await dir.create(recursive: true);
  }

  static File file(String name) => File(name.contains('/') ? name : '${dir.path}/$name');
  static String ext(String name) => name.contains('.') ? name.split('.').last.toLowerCase() : '';
  static String mimeOf(String name) => _mimes[ext(name)] ?? (_textTypes.contains(ext(name)) ? 'text/plain' : 'application/octet-stream');

  /// Copies a picked file into the app.
  static Future<Att> keep(String path, {String? label}) async {
    final from = File(path);
    final shown = label ?? path.split(RegExp(r'[\\/]')).last;
    final pic = await _picture(from, shown);
    if (pic != null) return pic;
    final e = ext(shown).isEmpty ? ext(path) : ext(shown);
    final name = '${newId()}.${e.isEmpty || e.length > 5 ? 'bin' : e}';
    await from.copy('${dir.path}/$name');
    final size = await from.length();
    String? text;
    if (_textTypes.contains(e) && size < 400000) {
      try {
        text = await from.readAsString();
      } catch (_) {}
    }
    return Att(name: name, label: shown, mime: mimeOf(ext(shown).isEmpty ? path : shown), size: size, text: text);
  }

  /// A photo as every model reads it: what the bytes are decides its type (not its name), and HEIC or a very
  /// large picture is made into a smaller PNG. Null: not a photo, or one this phone can't read.
  static Future<Att?> _picture(File from, String shown) async {
    final f = await from.open();
    final Uint8List h;
    try {
      h = await f.read(12);
    } finally {
      await f.close();
    }
    final type = kindOf(h);
    if (type == null) return null;
    final base = shown.contains('.') ? shown.substring(0, shown.lastIndexOf('.')) : shown;
    final size = await from.length();
    if (type != 'heic' && (size < 4500000 || type == 'gif')) {
      final name = '${newId()}.$type';
      await from.copy('${dir.path}/$name');
      return Att(name: name, label: '$base.$type', mime: _mimes[type]!, size: size);
    }
    try {
      final buf = await ui.ImmutableBuffer.fromUint8List(await from.readAsBytes());
      final codec = await ui.instantiateImageCodecWithSize(
        buf,
        getTargetSize: (w, h) {
          final k = min(1.0, 1600 / max(w, h));
          return ui.TargetImageSize(width: (w * k).round(), height: (h * k).round());
        },
      );
      final frame = await codec.getNextFrame();
      final png = await frame.image.toByteData(format: ui.ImageByteFormat.png);
      frame.image.dispose();
      codec.dispose();
      return await keepBytes(png!.buffer.asUint8List(), '$base.png');
    } catch (_) {
      return null;
    }
  }

  /// What a picture is, from its first bytes.
  static String? kindOf(List<int> h) {
    bool at(int i, String s) => h.length >= i + s.length && String.fromCharCodes(h.sublist(i, i + s.length)) == s;
    if (h.length > 2 && h[0] == 0xFF && h[1] == 0xD8 && h[2] == 0xFF) return 'jpg';
    if (h.isNotEmpty && h[0] == 0x89 && at(1, 'PNG')) return 'png';
    if (at(0, 'GIF8')) return 'gif';
    if (at(0, 'RIFF') && at(8, 'WEBP')) return 'webp';
    if (at(4, 'ftyp') && const ['heic', 'heix', 'hevc', 'heif', 'mif1', 'msf1', 'avif'].any((x) => at(8, x))) return 'heic';
    return null;
  }

  static Future<Att> keepBytes(List<int> bytes, String label) async {
    final name = '${newId()}.${ext(label).isEmpty ? 'bin' : ext(label)}';
    await File('${dir.path}/$name').writeAsBytes(bytes);
    return Att(name: name, label: label, mime: mimeOf(label), size: bytes.length);
  }

  static void drop(Att a) {
    try {
      a.file.deleteSync();
    } catch (_) {}
  }
}

class Msg {
  Msg({required this.role, this.text = '', this.reasoning = '', this.model, DateTime? at, this.error, List<Att>? files, List<ToolStep>? steps, this.thoughtMs, this.tookMs})
    : at = at ?? DateTime.now(),
      files = files ?? [],
      steps = steps ?? [];
  final String role; // user | assistant
  String text;
  String reasoning;
  String? model;
  DateTime at;
  String? error;
  String? verify; // Google's "Verify your account" page for this error
  int? thoughtMs, tookMs;
  bool live = false; // being written right now (not saved)
  final List<Att> files;
  final List<ToolStep> steps; // what the assistant did on the way to its answer (searched the web…)

  Map<String, dynamic> toJson() => {
    'role': role,
    'text': text,
    if (reasoning.isNotEmpty) 'reasoning': reasoning,
    'model': ?model,
    'at': at.millisecondsSinceEpoch,
    'error': ?error,
    'verify': ?verify,
    'thoughtMs': ?thoughtMs,
    'tookMs': ?tookMs,
    if (files.isNotEmpty) 'files': files.map((f) => f.toJson()).toList(),
    if (steps.isNotEmpty) 'steps': steps.map((s) => s.toJson()).toList(),
  };
  factory Msg.fromJson(Map<String, dynamic> j) => Msg(
    role: j['role'] as String,
    text: j['text'] as String? ?? '',
    reasoning: j['reasoning'] as String? ?? '',
    model: j['model'] as String?,
    at: DateTime.fromMillisecondsSinceEpoch(j['at'] as int? ?? 0),
    error: j['error'] as String?,
    thoughtMs: j['thoughtMs'] as int?,
    tookMs: j['tookMs'] as int?,
    files: [
      for (final f in (j['files'] as List? ?? const [])) Att.fromJson(Map<String, dynamic>.from(f as Map)),
      // 1.x kept full paths; only the name still means anything after an update
      for (final p in (j['images'] as List? ?? const [])) Att(name: '$p'.split('/').last, label: 'Photo', mime: Media.mimeOf('$p')),
    ],
    steps: [for (final s in (j['steps'] as List? ?? const [])) ToolStep.fromJson(Map<String, dynamic>.from(s as Map))],
  )..verify = j['verify'] as String?;
}

/// One tool the model used while answering.
class ToolStep {
  ToolStep({required this.tool, required this.label, this.detail = '', this.state = 'running', this.output = ''});
  final String tool;
  String label; // "Searched the web for …"
  String detail; // a short summary of what came back
  String output; // more of what came back, for the step's own sheet
  String state; // running | done | error

  Map<String, dynamic> toJson() => {
    'tool': tool,
    'label': label,
    if (detail.isNotEmpty) 'detail': detail,
    if (output.isNotEmpty) 'output': output,
    'state': state == 'running' ? 'error' : state,
  };
  factory ToolStep.fromJson(Map<String, dynamic> j) => ToolStep(
    tool: j['tool'] as String? ?? '',
    label: j['label'] as String? ?? '',
    detail: j['detail'] as String? ?? '',
    output: j['output'] as String? ?? '',
    state: j['state'] as String? ?? 'done',
  );
}

class Chat {
  Chat({
    required this.id,
    this.title = '',
    required this.provider,
    required this.model,
    List<Msg>? messages,
    DateTime? updated,
    this.pinned = false,
    this.archived = false,
    this.effort,
    this.assistant,
    this.temporary = false,
  }) : messages = messages ?? [],
       updated = updated ?? DateTime.now();
  final String id;
  String title;
  String provider;
  String model;
  String? effort; // null: the model's own default
  String? assistant;
  final List<Msg> messages;
  DateTime updated;
  bool pinned, archived;
  bool temporary; // never written to the phone, gone when you leave it

  String get preview {
    for (final m in messages.reversed) {
      if (m.text.trim().isNotEmpty) return m.text.trim().replaceAll(RegExp(r'^\s*(?:[-+]|\|?[-:| ]+\|)\s+', multiLine: true), '').replaceAll(RegExp(r'[#*`>|]+|\b_|_\b'), '').replaceAll(RegExp(r'\s+'), ' ').trim();
    }
    return '';
  }

  /// The first place the words appear, for search.
  String? find(String q) {
    for (final m in messages) {
      final at = m.text.toLowerCase().indexOf(q);
      if (at >= 0) {
        final from = (at - 24).clamp(0, m.text.length);
        return '${from > 0 ? '…' : ''}${m.text.substring(from, (at + 90).clamp(0, m.text.length)).replaceAll(RegExp(r'\s+'), ' ')}';
      }
    }
    return null;
  }

  String export() {
    final out = StringBuffer('# ${title.isEmpty ? 'Chat' : title}\n');
    for (final m in messages) {
      out.write('\n## ${m.role == 'user' ? 'You' : (m.model ?? 'Assistant')}\n\n${m.text.trim()}\n');
    }
    return out.toString();
  }

  Map<String, dynamic> toJson() => {
    'id': id,
    'title': title,
    'provider': provider,
    'model': model,
    'updated': updated.millisecondsSinceEpoch,
    'pinned': pinned,
    if (archived) 'archived': true,
    'effort': ?effort,
    'assistant': ?assistant,
    'messages': messages.map((m) => m.toJson()).toList(),
  };
  factory Chat.fromJson(Map<String, dynamic> j) => Chat(
    id: j['id'] as String,
    title: j['title'] as String? ?? '',
    provider: j['provider'] as String? ?? 'openai',
    model: j['model'] as String? ?? '',
    updated: DateTime.fromMillisecondsSinceEpoch(j['updated'] as int? ?? 0),
    pinned: j['pinned'] as bool? ?? false,
    archived: j['archived'] as bool? ?? false,
    effort: j['effort'] as String?,
    assistant: j['assistant'] as String?,
    messages: ((j['messages'] as List?) ?? []).map((m) => Msg.fromJson(Map<String, dynamic>.from(m as Map))).toList(),
  );
}

/// Every chat, newest first. Saving is debounced while a reply streams in.
class Chats extends ChangeNotifier {
  Chats._();
  static final Chats i = Chats._();

  final List<Chat> all = [];
  late Directory _dir;
  final Map<String, Timer> _pending = {};

  Iterable<Chat> get shown => all.where((c) => !c.archived);
  Chat? byId(String id) => all.where((c) => c.id == id).firstOrNull;

  Future<void> load() async {
    _dir = Directory('${(await getApplicationSupportDirectory()).path}/chats');
    await _dir.create(recursive: true);
    await Media.load();
    for (final f in _dir.listSync().whereType<File>().where((f) => f.path.endsWith('.json'))) {
      try {
        all.add(Chat.fromJson(jsonDecode(await f.readAsString()) as Map<String, dynamic>));
      } catch (_) {
        /* a half-written file: skip it */
      }
    }
    _sort();
  }

  void _sort() => all.sort((a, b) => a.pinned != b.pinned ? (a.pinned ? -1 : 1) : b.updated.compareTo(a.updated));

  /// Stores the chat (adding it to the list the first time) and tells the list to redraw.
  void save(Chat c, {bool now = false}) {
    if (c.temporary) return;
    if (!all.contains(c)) all.add(c);
    _sort();
    notifyListeners();
    _pending[c.id]?.cancel();
    void write() {
      _pending.remove(c.id);
      final f = File('${_dir.path}/${c.id}.json');
      final tmp = File('${f.path}.tmp');
      tmp.writeAsStringSync(jsonEncode(c.toJson()));
      tmp.renameSync(f.path);
    }

    if (now) {
      write();
    } else {
      _pending[c.id] = Timer(const Duration(milliseconds: 600), write);
    }
  }

  void delete(Chat c, {bool keepMedia = false}) {
    all.remove(c);
    _pending.remove(c.id)?.cancel();
    final f = File('${_dir.path}/${c.id}.json');
    if (f.existsSync()) f.deleteSync();
    if (!keepMedia) {
      for (final m in c.messages) {
        m.files.forEach(Media.drop);
      }
    }
    notifyListeners();
  }

  void deleteAll() {
    for (final c in [...all]) {
      delete(c);
    }
  }

  void flush() {
    for (final id in [..._pending.keys]) {
      _pending[id]?.cancel();
      final c = byId(id);
      if (c != null) save(c, now: true);
    }
  }
}

void debugLog(Object o) {
  if (kDebugMode) debugPrint('$o');
}
