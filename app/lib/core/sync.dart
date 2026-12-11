// One set: the providers, their models and the model picked are the same on every device of the AFH
// account, by themselves. Nothing is shared by hand.
//
// Every device keeps one document with the others (afh/engine/sync.py is the computer's side, relay/sync.py
// stores it). It is locked with a key only the user's devices hold (AES-256-GCM): the first device makes
// the key; a device that joins publishes a public key (X25519) and the next device that has the key leaves
// it for the newcomer, locked to that public key. The AFH server stores ciphertext and never the key.
//
// Each provider (and the model picked) carries the time it last changed. This phone remembers the time and
// the fingerprint it last saw of each: what changed here goes up, what changed there comes down, and when
// both changed the later one stays. A provider the user removes here goes from the other devices; one that
// is only missing here comes back from them.
//
// Kept to the device: the ChatGPT plan sign-in (its tokens are one per machine), providers at an address
// only one computer can reach, and which account is in use right now.
import 'dart:async';
import 'dart:convert';
import 'dart:isolate';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';

import 'ai.dart';
import 'crypt.dart';
import 'provshare.dart';
import 'relay.dart';
import 'setcrypt.dart';
import 'store.dart';

export 'setcrypt.dart';

Future<String> _open(List<int> key, String blob) {
  final job = (key, blob);
  return Isolate.run(() => openSet(job));
}

Future<String> _seal(List<int> key, String text) {
  final job = (key, text);
  return Isolate.run(() => sealSet(job));
}

Object? _canon(Object? v) => switch (v) {
  Map m => {for (final k in (m.keys.map((k) => '$k').toList()..sort())) k: _canon(m[k])},
  List l => [for (final x in l) _canon(x)],
  _ => v,
};

String _print(Object? v) => hex(sha256.convert(utf8.encode(jsonEncode(_canon(v)))).bytes).substring(0, 24);

final _localAddress = RegExp(r'//(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|[^/:]+\.(local|lan|home|internal|localhost))([:/]|$)');

/// Whether a provider is part of the set: set up here, and not one that belongs to a single device.
bool inSet(Provider p) {
  if (!p.ready || p.id == 'chatgpt-plan' || p.login == 'chatgpt-plan') return false;
  return !_localAddress.hasMatch(Settings.i.baseUrl(p.id) ?? p.base);
}

/// A provider as the set keeps it: the computer's shape, with everything the phone knows of it.
J entryFor(Provider p) {
  final s = Settings.i;
  final e = J.from(shareBundle(p)['provider'] as Map);
  e
    ..remove('active')
    ..remove('api_key')
    ..remove('auth');
  e['accounts'] = [
    for (final a in s.accounts[p.id] ?? const <J>[])
      {
        'id': '${a['id']}',
        'enabled': a['enabled'] != false,
        if (a['label'] is String && (a['label'] as String).isNotEmpty) 'label': a['label'],
        if ('${a['api_key'] ?? ''}'.isNotEmpty) 'api_key': a['api_key'],
        if (a['auth'] is Map) 'auth': a['auth'],
      },
  ];
  e['enabled'] = p.on;
  final all = p.allModels.toSet();
  final hidden = <String>{
    for (final h in (s.shared[p.id]?['hidden'] as List? ?? const [])) if (!all.contains('$h')) '$h', // ones this phone never lists
    ...?s.modelsOff[p.id],
  }.toList()..sort();
  e['hidden'] = hidden;
  return e;
}

String? _who(Object? auth) {
  if (auth is! Map) return null;
  for (final k in const ['email', 'account', 'account_id', 'user_id']) {
    final v = auth[k];
    if (v is String && v.isNotEmpty) return v.toLowerCase();
  }
  return null;
}

bool _sameAccount(Map a, Map b) {
  if (a['id'] != null && a['id'] == b['id']) return true;
  final k = '${a['api_key'] ?? ''}';
  if (k.isNotEmpty && k == '${b['api_key'] ?? ''}') return true;
  final x = _who(a['auth']), y = _who(b['auth']);
  return x != null && x == y && (a['auth'] as Map)['type'] == (b['auth'] as Map)['type'];
}

/// Puts a provider from the set on this phone, exactly as the set has it. False when the phone can't run it.
Future<bool> applyEntry(J entry) async {
  final s = Settings.i;
  final accounts = [for (final a in (entry['accounts'] as List? ?? const [])) if (a is Map) J.from(a)];
  final hidden = {for (final h in (entry['hidden'] as List? ?? const [])) '$h'};
  // every model comes, the hidden ones too (they are switched off here), and every account, the ones off too
  final full = J.from(entry)
    ..['hidden'] = const []
    ..['accounts'] = [for (final a in accounts) {...a, 'enabled': true}];
  final sh = Shared({'format': 'afh-provider', 'version': 1, 'secrets': true, 'provider': full});
  if (sh.wire == null || sh.local) return false;
  final Provider p;
  try {
    p = await applyShared(sh);
  } catch (_) {
    return false;
  }
  await s.setAccounts(p.id, [
    for (final a in accounts)
      if ('${a['api_key'] ?? ''}'.isNotEmpty || a['auth'] is Map)
        {
          'id': '${a['id'] ?? newId()}',
          if (a['enabled'] == false) 'enabled': false,
          if (a['label'] is String && (a['label'] as String).isNotEmpty) 'label': a['label'],
          if ('${a['api_key'] ?? ''}'.isNotEmpty) 'api_key': a['api_key'],
          if (a['auth'] is Map) 'auth': J.from(a['auth'] as Map),
        },
  ]);
  await s.setShared(p.id, J.from(entry));
  final all = p.allModels.toSet();
  await s.setModelsOff(p.id, {for (final h in hidden) if (all.contains(h)) h});
  final off = s.strings('prov.off').toSet();
  entry['enabled'] == false ? off.add(p.id) : off.remove(p.id);
  s.put('prov.off', off.toList(), quiet: true);
  if (p.free && accounts.isEmpty) s.put('free.on', {...s.strings('free.on'), p.id}.toList(), quiet: true);
  return true;
}

/// Takes a provider off this phone (it went from the set).
Future<void> removeHere(Provider p) async {
  final s = Settings.i;
  await s.removeAccounts(p.id);
  if (p.free) s.put('free.on', s.strings('free.on').where((x) => x != p.id).toList(), quiet: true);
  await s.setShared(p.id, null);
  await s.setModelsOff(p.id, {});
  s.put('prov.off', s.strings('prov.off').where((x) => x != p.id).toList(), quiet: true);
  if (p.needsAddress) s.setBaseUrl(p.id, null);
  if (p.own) await removeOwnProvider(p.id);
}

/// Brings this phone and the set to one state. True when the set changed (it goes up).
Future<bool> mergeSet(J doc, J seen, String name) async {
  final s = Settings.i;
  final theirs = doc['providers'] as J;
  final stamp = DateTime.now().millisecondsSinceEpoch;
  var changed = false;
  int rev(Object? d) => d is Map ? ((d['rev'] as num?) ?? 0).toInt() : 0;
  int up(String pid, J? e) {
    final r = max(stamp, rev(theirs[pid]) + 1);
    theirs[pid] = {'rev': r, 'by': name, if (e != null) 'entry': e else 'gone': true};
    changed = true;
    return r;
  }

  final gone = s.strings('set.gone').toSet(); // removed on this phone, by the user
  final local = {for (final p in [...providers]) if (inSet(p)) p.id: p};
  for (final p in local.values) {
    final pid = p.id;
    gone.remove(pid); // it is here (again)
    var mine = entryFor(p);
    var fp = _print(mine);
    final was = seen[pid] as Map?, d = theirs[pid] as Map?;
    if (was != null && was['here'] == true && was['fp'] == fp) {
      if (d != null && rev(d) > rev(was)) {
        if (d['gone'] == true) {
          await removeHere(p);
          seen[pid] = {'rev': rev(d), 'fp': '', 'here': false};
        } else {
          final ok = await applyEntry(J.from(d['entry'] as Map));
          seen[pid] = {'rev': rev(d), 'fp': ok && inSet(p) ? _print(entryFor(providerById(pid))) : '', 'here': ok && inSet(p)};
        }
      } else if (d == null) {
        seen[pid] = {'rev': up(pid, mine), 'fp': fp, 'here': true};
      }
      continue;
    }
    if (was == null && d != null && d['gone'] != true) {
      // both had it before they met: nothing of either is lost
      final joined = J.from(d['entry'] as Map);
      final list = [for (final a in (joined['accounts'] as List? ?? const [])) if (a is Map) J.from(a)];
      var more = false;
      for (final a in (mine['accounts'] as List)) {
        if (!list.any((b) => _sameAccount(a as Map, b))) {
          list.add(J.from(a as Map));
          more = true;
        }
      }
      joined['accounts'] = list;
      final r = more ? up(pid, joined) : rev(d);
      final ok = await applyEntry(joined);
      seen[pid] = {'rev': r, 'fp': ok ? _print(entryFor(providerById(pid))) : fp, 'here': true};
      continue;
    }
    seen[pid] = {'rev': up(pid, mine), 'fp': fp, 'here': true}; // it changed here, or is new here: the later one stays
  }
  for (final pid in theirs.keys.toList()) {
    if (local.containsKey(pid)) continue;
    final d = theirs[pid] as Map, was = seen[pid] as Map?;
    if (gone.contains(pid) && d['gone'] != true) {
      gone.remove(pid);
      seen[pid] = {'rev': up(pid, null), 'fp': '', 'here': false};
      continue;
    }
    gone.remove(pid);
    if (d['gone'] == true) {
      seen[pid] = {'rev': rev(d), 'fp': '', 'here': false};
    } else if (was == null || was['here'] == true || rev(d) > rev(was)) {
      // new to this phone, changed there, or lost here without the user removing it: it comes (back)
      final ok = await applyEntry(J.from(d['entry'] as Map));
      final p = providers.where((x) => x.id == pid).firstOrNull;
      final here = ok && p != null && inSet(p);
      seen[pid] = {'rev': rev(d), 'fp': here ? _print(entryFor(p)) : '', 'here': here};
    }
  }
  seen.removeWhere((k, _) => !k.startsWith('#') && !theirs.containsKey(k) && !local.containsKey(k));
  s.put('set.gone', [for (final g in gone) if (theirs.containsKey(g)) g], quiet: true);

  // the model picked for new chats: the same on every device
  final picks = doc['choices'] as J;
  final last = s.lastModel ?? '';
  final at = last.indexOf('/');
  final d = picks['defaultModel'] as Map?;
  final dv = d?['value'] as Map?;
  final mine = at > 0
      ? {'providerID': last.substring(0, at), 'id': last.substring(at + 1), if (dv != null && dv['providerID'] == last.substring(0, at) && dv['id'] == last.substring(at + 1) && dv['variant'] != null) 'variant': dv['variant']}
      : null;
  final fp = _print(mine == null ? null : {'providerID': mine['providerID'], 'id': mine['id']});
  final kept = seen['#model'] as Map?;
  void take() {
    final pid = '${dv?['providerID'] ?? ''}', id = '${dv?['id'] ?? ''}';
    final p = providers.where((x) => x.id == pid).firstOrNull;
    final here = p != null && p.offers && id.isNotEmpty;
    if (here) s.lastModel = '$pid/$id';
    seen['#model'] = {'rev': rev(d), 'fp': here ? _print({'providerID': pid, 'id': id}) : fp};
  }

  if (kept != null && kept['fp'] == fp) {
    if (d != null && rev(d) > rev(kept)) take();
  } else if (kept == null && d != null && dv != null) {
    take(); // first meeting: the set's choice stays
  } else if (mine != null) {
    final r = max(stamp, rev(d) + 1);
    picks['defaultModel'] = {'rev': r, 'by': name, 'value': mine};
    seen['#model'] = {'rev': r, 'fp': fp};
    changed = true;
  }

  // what the user set once and expects everywhere (1.74): the language, what they wrote about themselves on a
  // computer, what they asked AFH to remember. A value still as the app came says nothing until the user sets it.
  bool own(String k, Object? mine, void Function(Object? v) take, {bool blank = false}) {
    final d = picks[k] as Map?;
    final was = seen['#$k'] as Map?;
    if (was == null && blank) mine = null;
    final mark = _print(mine);
    if (was != null && was['fp'] == mark) {
      if (d != null && rev(d) > rev(was)) {
        take(d['value']);
        seen['#$k'] = {'rev': rev(d), 'fp': _print(d['value'])};
      }
      return false;
    }
    if (was == null && d != null && d['value'] != null) {
      take(d['value']); // first meeting: the set's stays
      seen['#$k'] = {'rev': rev(d), 'fp': _print(d['value'])};
      return false;
    }
    if (mine == null) return false;
    final r = max(stamp, rev(d) + 1);
    picks[k] = {'rev': r, 'by': name, 'value': mine};
    seen['#$k'] = {'rev': r, 'fp': mark};
    return true;
  }

  final lang = s.language;
  if (own('language', lang == 'en' || lang == 'ar' ? lang : null, (v) {
    if (v == 'en' || v == 'ar') s.put('language', v);
  })) {
    changed = true;
  }
  final about = s.about;
  if (own('personalization', about.isEmpty ? null : about, (v) {
    if (v is Map) s.put('set.about', jsonEncode(v));
  })) {
    changed = true;
  }
  final memory = s.memory;
  if (own('memory', memory, (v) {
    if (v is List) s.memory = [for (final m in v) '$m'];
  }, blank: memory.isEmpty)) {
    changed = true;
  }
  return changed;
}

/// One set, kept going: [OneSet.i.start] once, then it looks by itself (a change here, the app coming to the
/// front, and every twenty seconds while it is in front).
class OneSet extends ChangeNotifier {
  OneSet._();
  static final OneSet i = OneSet._();

  /// off (Sync is off for the account) | signedOut | waiting (for the key) | synced | error
  String status = 'signedOut';
  String error = '';
  List<Map<String, dynamic>> devices = [];
  DateTime? last;
  bool busy = false;

  Timer? _soon, _tick;
  bool _again = false, _applying = false, _front = true;
  DateTime _looked = DateTime.fromMillisecondsSinceEpoch(0);

  void start() {
    Settings.i.addListener(_changed);
    Settings.i.onModelPicked = _changed;
    Account.i.addListener(_account);
    _tick = Timer.periodic(const Duration(seconds: 4), (_) {
      if (_front && Account.i.signedIn) unawaited(_peek());
    });
    poke(const Duration(seconds: 2));
  }

  int _beat = 0;

  /// Every few seconds while the app is in front: one small question, "did the set change?". The whole look runs
  /// only when it did, when a device waits for the key, and twice a minute for the list of devices.
  Future<void> _peek() async {
    if (busy) return;
    _beat++;
    if (status == 'waiting' || _beat % 8 == 0) return poke(Duration.zero);
    if (status != 'synced') {
      if (_beat % 4 == 0) poke(Duration.zero);
      return;
    }
    try {
      final rev = int.tryParse(Settings.i.str('set.rev')) ?? 0;
      final got = asMap(await relayCall('GET', '/relay/api/sync?rev=$rev', timeout: const Duration(seconds: 6)));
      if (((got['rev'] as num?) ?? rev).toInt() != rev || got['blob'] != null) poke(Duration.zero);
    } catch (_) {} // no connection: the next beat asks again
  }

  bool _wasIn = false, _wasOn = true;
  void _account() {
    final signedIn = Account.i.signedIn;
    if (signedIn != _wasIn) {
      _wasIn = signedIn;
      if (!signedIn) {
        unawaited(_forget());
      } else {
        poke(const Duration(milliseconds: 300));
      }
    } else if (signedIn && Account.i.loaded && Account.i.sync != _wasOn) {
      _wasOn = Account.i.sync; // Sync switched on or off for the account
      poke(const Duration(milliseconds: 300));
    }
  }

  /// The other devices of the set, and how many of them (with this phone) are the same right now.
  List<Map<String, dynamic>> get others => [for (final d in devices) if (d['me'] != true) d];
  int get same => devices.where((d) => d['me'] == true || d['ready'] == true).length;

  final _sets = <String, (DateTime, bool)>{};

  /// Whether a computer keeps this same set by itself (AFH 1.70 and later, signed in to the account): the
  /// phone then has nothing to hand it one by one.
  Future<bool> keeps(Pc pc) async {
    final mine = Settings.i.str('set.keyId');
    if (!Account.i.signedIn || status != 'synced' || mine.isEmpty || !pc.computer.atLeast(1, 70)) return false;
    final was = _sets[pc.computer.id];
    if (was != null && DateTime.now().difference(was.$1) < const Duration(minutes: 3)) return was.$2;
    var yes = false;
    try {
      final v = asMap(await pc.get('/api/sync'));
      yes = v['keyId'] == mine && (v['status'] == 'synced' || v['status'] == 'error');
    } catch (_) {}
    _sets[pc.computer.id] = (DateTime.now(), yes);
    return yes;
  }

  void front(bool on) {
    _front = on;
    if (on) poke(Duration.zero);
  }

  String _mark = '';

  /// Everything of this phone that the set carries, as one short text: a look is only worth it when it changed.
  String _localMark() {
    final s = Settings.i;
    return _print([
      for (final p in providers) if (inSet(p)) _print(entryFor(p)),
      s.lastModel,
      s.strings('set.gone'),
      s.language,
      s.memory,
      s.str('set.about'),
    ]);
  }

  void _changed() {
    if (_applying || !Account.i.signedIn) return;
    _soon?.cancel();
    _soon = Timer(const Duration(milliseconds: 400), () {
      if (_localMark() != _mark) unawaited(now());
    });
  }

  /// Look soon. A change here goes up; anything new there comes down.
  void poke([Duration wait = const Duration(milliseconds: 400)]) {
    if (busy) {
      _again = true;
      return;
    }
    _soon?.cancel();
    _soon = Timer(wait, () => unawaited(now()));
  }

  Future<void> _forget() async {
    final s = Settings.i;
    await s.setSecret('set.key', null);
    s.put('set.keyId', null, quiet: true);
    s.put('set.seen', null, quiet: true);
    s.put('set.rev', null, quiet: true);
    status = 'signedOut';
    devices = [];
    notifyListeners();
  }

  /// Tells the server this phone leaves the account's set (called before signing out).
  Future<void> bye() async {
    try {
      await relayCall('POST', '/relay/api/sync/bye', body: {'device': await _device()}, timeout: const Duration(seconds: 8));
    } catch (_) {}
  }

  Future<String> _device() async {
    final s = Settings.i;
    var d = s.str('set.device');
    if (d.isEmpty) {
      d = 'ph_${uuid4().replaceAll('-', '')}';
      s.put('set.device', d, quiet: true);
    }
    return d;
  }

  Future<(Uint8List, String)> _pair() async {
    final s = Settings.i;
    final kept = await s.secret('set.priv');
    if (kept != null && kept.isNotEmpty) {
      final private = setUnb64(kept);
      return (private, setB64(x25519(private, Uint8List(32)..[0] = 9)));
    }
    final (private, public) = x25519Pair();
    await s.setSecret('set.priv', setB64(private));
    return (private, setB64(public));
  }

  void _set(String st, [String err = '']) {
    if (status == st && error == err) return;
    status = st;
    error = err;
    notifyListeners();
  }

  /// One look. Safe to call at any time; a second call while one runs waits for the next look.
  Future<void> now() async {
    if (busy) {
      _again = true;
      return;
    }
    if (!Account.i.signedIn) {
      _set('signedOut');
      return;
    }
    busy = true;
    _wasIn = true;
    try {
      await _look();
    } on ApiError catch (e) {
      if (e.status == 401) {
        _set('signedOut');
      } else if (e.status != 0 && e.status != 503) {
        _set('error', e.message);
      } // no connection: what it showed stays; the next look tries again
    } catch (e) {
      _set('error', '$e');
    } finally {
      busy = false;
      _looked = DateTime.now();
      if (_again) {
        _again = false;
        poke(const Duration(milliseconds: 500));
      }
    }
  }

  Future<void> _look() async {
    final s = Settings.i;
    final device = await _device();
    final (private, public) = await _pair();
    final name = s.str('device.name').isNotEmpty ? s.str('device.name') : (defaultTargetPlatform == TargetPlatform.iOS ? 'iPhone' : 'Android phone');
    for (var round = 0; round < 4; round++) {
      var keyId = s.str('set.keyId');
      final hello = J.from(await relayCall('POST', '/relay/api/sync/hello', body: {'device': device, 'pub': public, 'name': name, 'has': keyId}) as Map);
      devices = [for (final d in (hello['devices'] as List? ?? const [])) if (d is Map) J.from(d)];
      if (hello['sync'] == false) {
        _set('off');
        return;
      }
      final kept = await s.secret('set.key');
      List<int> key = kept == null || kept.isEmpty ? const [] : setUnb64(kept);
      final current = '${hello['keyId'] ?? ''}';
      final startingOver = s.str('set.reset').isNotEmpty;
      if (current.isNotEmpty && keyId != current && !startingOver) {
        // the account's key is not the one held here
        key = const [];
        final w = hello['wrap'];
        if (w is Map) {
          try {
            key = unwrapSetKey(private, '${w['from']}', '${w['box']}');
            if (setKeyId(key) != current) key = const [];
          } catch (_) {
            key = const [];
          }
        }
        if (key.isEmpty) {
          if (((hello['holders'] as num?) ?? 0) > 0) {
            _set('waiting');
            return;
          }
          key = setRandom(32); // no device is left that holds it: this one starts the set again
          s.put('set.reset', '${hello['rev'] ?? 0}', quiet: true);
        }
        await s.setSecret('set.key', setB64(key));
        s.put('set.keyId', setKeyId(key), quiet: true);
        s.put('set.seen', null, quiet: true);
        continue;
      }
      if (current.isEmpty && key.isEmpty) {
        key = setRandom(32);
        await s.setSecret('set.key', setB64(key));
        s.put('set.keyId', setKeyId(key), quiet: true);
        s.put('set.seen', null, quiet: true);
      }
      keyId = s.str('set.keyId');
      for (final w in (hello['waiting'] as List? ?? const [])) {
        // a device that joined: the key, locked for it alone
        try {
          await relayCall('POST', '/relay/api/sync/wrap', body: {'device': w['device'], 'keyId': keyId, 'from': public, 'box': wrapSetKey(private, '${w['pub']}', key)});
        } catch (_) {}
      }
      var rev = ((hello['rev'] as num?) ?? 0).toInt();
      J doc = {'v': 1, 'providers': <String, dynamic>{}, 'choices': <String, dynamic>{}};
      if (rev > 0 && current == keyId && !startingOver) {
        final got = J.from(await relayCall('GET', '/relay/api/sync') as Map);
        rev = ((got['rev'] as num?) ?? 0).toInt();
        if (got['blob'] is String) {
          try {
            doc = J.from(jsonDecode(await _open(key, got['blob'] as String)) as Map);
            doc['providers'] = J.from(doc['providers'] as Map? ?? const {});
            doc['choices'] = J.from(doc['choices'] as Map? ?? const {});
          } catch (_) {
            // not this key after all
            await s.setSecret('set.key', null);
            s.put('set.keyId', null, quiet: true);
            continue;
          }
        }
      }
      J seen;
      try {
        seen = J.from(jsonDecode(s.str('set.seen', '{}')) as Map);
      } catch (_) {
        seen = {};
      }
      final bool changed;
      _applying = true;
      try {
        changed = await mergeSet(doc, seen, name);
      } finally {
        _applying = false;
      }
      s.put('set.seen', jsonEncode(seen), quiet: true);
      if (changed || rev == 0 || startingOver) {
        try {
          final blob = await _seal(key, jsonEncode(doc));
          final put = J.from(await relayCall('PUT', '/relay/api/sync', body: {'device': device, 'base': rev, 'keyId': keyId, 'blob': blob, 'reset': startingOver}) as Map);
          rev = ((put['rev'] as num?) ?? rev + 1).toInt();
          s.put('set.reset', null, quiet: true);
        } on ApiError catch (e) {
          if (e.status != 409) rethrow;
          if (startingOver) {
            // another device started it again first: its key is the account's
            s.put('set.reset', null, quiet: true);
            await s.setSecret('set.key', null);
            s.put('set.keyId', null, quiet: true);
          }
          continue; // another device wrote first: look again, with what it wrote
        }
      }
      s.put('set.rev', '$rev', quiet: true);
      _mark = _localMark();
      last = DateTime.now();
      status = 'synced';
      error = '';
      notifyListeners();
      return;
    }
    _set('error', 'Your devices kept changing the same thing; trying again shortly.');
  }

  /// When it last looked (the page shows "just now").
  DateTime get looked => _looked;

  @override
  void dispose() {
    _soon?.cancel();
    _tick?.cancel();
    super.dispose();
  }
}
