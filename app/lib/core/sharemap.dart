// A provider as the desktop keeps it (an entry of its providers.json, see afh/engine/config.py) and as
// the phone keeps it, turned into each other. A share code carries the desktop's shape, so a code made
// here opens on a computer and one made there opens here. No Flutter in this file: tool/share_check.dart
// runs it on any computer, against the desktop itself.
import 'dart:math';

/// What the phone takes from a shared provider.
class Taken {
  Taken({
    required this.id,
    required this.name,
    required this.kind,
    required this.base,
    this.catalog,
    this.headers = const {},
    this.params = const {},
    this.models = const [],
    this.about = const {},
    this.key = '',
    this.auth,
    this.accounts = 0,
    this.all = const [],
    this.use,
    this.authHeader,
    this.authPrefix,
  });
  final String id, name, kind, base;
  final String? catalog; // the built-in provider it was made from
  final Map<String, String> headers, params;
  final List<String> models; // the ones its owner shows, in their order
  final Map<String, dynamic> about; // model → {name, variants, ids}
  final String key;
  final Map<String, dynamic>? auth;
  final int accounts; // how many keys and sign-ins the code holds
  final List<Map<String, dynamic>> all; // each of them: {id, label, api_key, auth}
  final String? use; // the id of the one its owner has in use
  final String? authHeader, authPrefix;
}

/// Reads a desktop entry. The account in use is the one the phone uses.
Taken takeEntry(Map entry) {
  final accounts = [for (final a in (entry['accounts'] as List? ?? const [])) if (a is Map) a];
  final usable = [for (final a in accounts) if (a['enabled'] != false) a];
  final active = usable.where((a) => a['id'] == entry['active']).firstOrNull ?? usable.firstOrNull;
  final from = active ?? entry;
  final auth = from['auth'];
  final hidden = {for (final h in (entry['hidden'] as List? ?? const [])) '$h'};
  final over = entry['overrides'] as Map? ?? const {};
  final extra = entry['extra'] as Map? ?? const {};
  final effortIds = extra['effort_ids'] as Map? ?? const {};
  final models = <String>[];
  final about = <String, dynamic>{};
  for (final d in [...(entry['fetched'] as List? ?? const []), ...(entry['models'] as List? ?? const [])]) {
    final id = d is Map ? '${d['id'] ?? ''}' : '$d';
    if (id.isEmpty || hidden.contains(id) || models.contains(id)) continue;
    var name = d is Map ? '${d['name'] ?? ''}'.trim() : '';
    var variants = [for (final v in (d is Map ? d['variants'] as List? : null) ?? const []) '$v'];
    final ov = over[id];
    if (ov is Map) {
      if (ov['name'] is String && (ov['name'] as String).trim().isNotEmpty) name = (ov['name'] as String).trim();
      if (ov['variants'] is List) variants = [for (final v in ov['variants'] as List) if ('$v'.trim().isNotEmpty) '$v'];
    }
    final ids = effortIds[id];
    models.add(id);
    if ((name.isNotEmpty && name != id) || variants.isNotEmpty || ids is List) {
      about[id] = {if (name.isNotEmpty && name != id) 'name': name, 'variants': variants, if (ids is List) 'ids': [for (final e in ids) '$e']};
    }
  }
  return Taken(
    id: '${entry['id']}',
    name: '${entry['name'] ?? entry['id']}',
    kind: '${entry['kind'] ?? 'openai'}',
    base: '${entry['base_url'] ?? ''}',
    catalog: entry['catalog'] is String && (entry['catalog'] as String).isNotEmpty ? entry['catalog'] as String : null,
    headers: {for (final e in (entry['headers'] as Map? ?? const {}).entries) '${e.key}': '${e.value}'},
    params: {for (final e in (entry['params'] as Map? ?? const {}).entries) '${e.key}': '${e.value}'},
    models: models,
    about: about,
    key: '${from['api_key'] ?? ''}',
    auth: auth is Map && auth.isNotEmpty ? Map<String, dynamic>.from(auth) : null,
    accounts: accounts.length,
    all: [
      for (final a in usable.isNotEmpty ? usable : [entry])
        if ('${a['api_key'] ?? ''}'.isNotEmpty || (a['auth'] is Map && (a['auth'] as Map).isNotEmpty))
          {
            if (usable.isNotEmpty && a['id'] != null) 'id': '${a['id']}',
            if (a['label'] is String) 'label': a['label'],
            if ('${a['api_key'] ?? ''}'.isNotEmpty) 'api_key': '${a['api_key']}',
            if (a['auth'] is Map && (a['auth'] as Map).isNotEmpty) 'auth': Map<String, dynamic>.from(a['auth'] as Map),
          },
    ],
    use: active?['id'] == null ? null : '${active!['id']}',
    authHeader: extra['auth_header'] is String ? extra['auth_header'] as String : null,
    authPrefix: extra['auth_prefix'] is String ? extra['auth_prefix'] as String : null,
  );
}

String _id8() {
  final r = Random.secure();
  return [for (var i = 0; i < 8; i++) r.nextInt(16).toRadixString(16)].join();
}

final _secretHeader = RegExp(r'auth|key|token|secret|cookie|session|password', caseSensitive: false);

/// The desktop entry for a provider as the phone has it. [kept] is the entry it came from, when it was
/// shared to this phone: everything the phone does not use (its other accounts, model facts, settings)
/// goes on as it came, and the account in use carries the phone's current key or sign-in.
Map<String, dynamic> entryOf({
  required String id,
  required String name,
  required String kind,
  required String base,
  String? catalog,
  Map<String, String> headers = const {},
  Map<String, String> params = const {},
  List<String> models = const [],
  Map<String, dynamic> about = const {},
  String key = '',
  Map<String, dynamic>? auth,
  Map<String, dynamic>? kept,
  bool secrets = true,
  List<Map<String, dynamic>>? own, // the phone's accounts for it, all of them; [active] is the one in use
  String? active,
}) {
  final e = <String, dynamic>{...?kept};
  e
    ..remove('enabled')
    ..remove('api_key')
    ..remove('auth');
  e['id'] = id;
  e['name'] = name;
  e['kind'] = kind;
  e['base_url'] = base;
  if (catalog != null) e['catalog'] = catalog;
  final allHeaders = {...?(kept?['headers'] as Map?), ...headers};
  e['headers'] = secrets ? allHeaders : {for (final h in allHeaders.entries) if (!_secretHeader.hasMatch('${h.key}')) h.key: h.value};
  if (params.isNotEmpty) e['params'] = {...?(kept?['params'] as Map?), ...params};
  if ((kept?['fetched'] as List? ?? const []).isEmpty && (kept?['models'] as List? ?? const []).isEmpty && models.isNotEmpty) {
    final ids = <String, dynamic>{};
    e['fetched'] = [
      for (final m in models)
        () {
          final a = about[m] is Map ? about[m] as Map : const {};
          final variants = [for (final v in (a['variants'] as List? ?? const [])) '$v'];
          if (a['ids'] is List) ids[m] = a['ids'];
          return {'id': m, 'name': '${a['name'] ?? m}', if (variants.isNotEmpty) 'variants': variants, if (variants.isNotEmpty) 'reasoning': true};
        }(),
    ];
    if (ids.isNotEmpty) e['extra'] = {...?(kept?['extra'] as Map?), 'effort_ids': ids};
  }
  e.putIfAbsent('extra', () => <String, dynamic>{});
  if (!secrets) {
    e
      ..remove('accounts')
      ..remove('active');
    return e;
  }
  final creds = {if (key.isNotEmpty) 'api_key': key, 'auth': ?auth};
  if (own != null && own.isNotEmpty) {
    // the phone's own list is the whole truth: what came with a share was added to it
    e['accounts'] = [
      for (final a in own)
        {
          'id': '${a['id']}',
          'enabled': true,
          if (a['label'] is String) 'label': a['label'],
          if ('${a['api_key'] ?? ''}'.isNotEmpty) 'api_key': a['api_key'],
          if (a['auth'] is Map) 'auth': a['auth'],
        },
    ];
    e['active'] = active ?? '${own.first['id']}';
    e.addAll(creds);
    return e;
  }
  final accounts = [for (final a in (kept?['accounts'] as List? ?? const [])) if (a is Map) Map<String, dynamic>.from(a)];
  if (creds.isNotEmpty) {
    var inUse = accounts.where((a) => a['id'] == kept?['active']).firstOrNull;
    if (inUse == null) {
      inUse = {'id': _id8(), 'enabled': true};
      accounts.add(inUse);
    }
    inUse
      ..remove('api_key')
      ..remove('auth')
      ..addAll(creds);
    e['active'] = inUse['id'];
    e.addAll(creds); // the provider's own copy of the account in use
  }
  e['accounts'] = accounts;
  return e;
}
