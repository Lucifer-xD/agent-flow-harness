// Sharing a provider: with its key or sign-in, its models and their effort levels, as one code. The
// code is the desktop's (afh/engine/share.py), so it goes phone → computer, computer → phone and
// phone → phone alike.
//
// Between this phone and one of the user's own computers no code is shown at all: the two agree on a
// key (X25519) and the provider travels locked with it, so the AFH server in between only passes it on.
import 'dart:convert';
import 'dart:isolate';

import 'ai.dart';
import 'crypt.dart';
import 'l10n.dart';
import 'relay.dart';
import 'sharecode.dart';
import 'sharemap.dart';
import 'signin.dart';
import 'store.dart';
import 'sync.dart';

export 'sharecode.dart' show ShareError, NeedsPassword, looksLikeShare, shareIsLocked;

/// A code that was read: what it holds, before anything is added.
class Shared {
  Shared(this.bundle) : taken = takeEntry(bundle['provider'] as Map);
  final Map<String, dynamic> bundle;
  final Taken taken;

  Wire? get wire => wireOf(taken.kind);
  Provider? get existing => providers.where((p) => p.id == taken.id).firstOrNull;
  bool get replaces => existing?.ready ?? false;
  bool get signIn => signedTypes.contains(taken.auth?['type']);
  bool get hasSecrets => taken.key.isNotEmpty || taken.auth != null;

  /// The address is on the computer it came from: the phone can't reach it as it is.
  bool get local => RegExp(r'//(localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)([:/]|$)').hasMatch(taken.base);
}

Map<String, dynamic> _decode((String, String) job) => decodeShare(job.$1, password: job.$2);
String _encode((Map<String, dynamic>, String) job) => encodeShare(job.$1, password: job.$2);

/// Reads a share code (off the main isolate: a locked one takes a second of work).
Future<Shared> readShare(String code, {String password = ''}) async {
  final job = (code, password);
  return Shared(await Isolate.run(() => _decode(job)));
}

/// The provider as a share bundle, the way the desktop writes one.
Map<String, dynamic> shareBundle(Provider p, {bool secrets = true}) {
  final s = Settings.i;
  final kept = s.shared[p.id];
  final entry = entryOf(
    id: p.id,
    name: '${kept?['name'] ?? p.name}',
    kind: wireName(p.wire),
    base: s.baseUrl(p.id) ?? p.base,
    catalog: p.own ? (kept?['catalog'] as String?) : (p.custom ? null : p.id),
    headers: p.headers,
    params: {for (final x in p.params) if ((s.param(p.id, x.name) ?? '').isNotEmpty) x.name: s.param(p.id, x.name)!},
    models: s.models[p.id] ?? const [],
    about: s.info[p.id] ?? const {},
    key: s.keys[p.id] ?? '',
    auth: s.auth[p.id],
    kept: kept,
    secrets: secrets,
    own: s.accounts[p.id],
    active: s.activeAccount(p.id)?['id'] as String?,
  );
  if (p.authHeader != 'authorization' || p.authPrefix != 'Bearer ') {
    entry['extra'] = {...(entry['extra'] as Map), 'auth_header': p.authHeader, 'auth_prefix': p.authPrefix};
  }
  final last = s.lastModel ?? '';
  return {
    'format': shareFormat,
    'version': shareVersion,
    'app': 'phone',
    'made': DateTime.now().millisecondsSinceEpoch ~/ 1000,
    'secrets': secrets,
    'provider': entry,
    if (last.startsWith('${p.id}/')) 'defaultModel': {'id': last.substring(p.id.length + 1)},
  };
}

/// A share code for the provider; with a [password] only someone who knows it can open the code.
Future<String> makeShare(Provider p, {String password = '', bool secrets = true}) {
  final job = (shareBundle(p, secrets: secrets), password);
  return Isolate.run(() => _encode(job));
}

String _bare(String url) => url.replaceAll(RegExp(r'/+$'), '');

/// Adds what a code holds to this phone: the provider (made here when it is not a built-in one), its
/// key or sign-in, its address and its models. Returns the provider.
Future<Provider> applyShared(Shared sh) async {
  final k = sh.taken;
  final wire = sh.wire;
  if (wire == null) throw ShareError(t('{} can\'t run on the phone yet.', k.name));
  final s = Settings.i;
  var p = sh.existing;
  if (p == null || p.own) {
    final like = providers.where((x) => !x.own && x.id == k.catalog).firstOrNull;
    p = Provider(
      id: k.id,
      name: k.name,
      wire: wire,
      base: k.base,
      docs: like?.docs ?? '',
      fallback: k.models,
      login: like?.login,
      loginOnly: like?.loginOnly ?? false,
      noKey: !sh.hasSecrets,
      headers: k.headers,
      authHeader: (k.authHeader ?? like?.authHeader ?? 'authorization').toLowerCase(),
      authPrefix: k.authPrefix ?? like?.authPrefix ?? 'Bearer ',
      own: true,
    );
    await saveOwnProvider(p);
    s.setBaseUrl(p.id, k.base);
  } else if (p.needsAddress) {
    if (k.base.isNotEmpty) s.setBaseUrl(p.id, k.base);
  } else {
    s.setBaseUrl(p.id, k.base.isEmpty || _bare(k.base) == _bare(p.base) ? null : k.base);
  }
  for (final x in k.params.entries) {
    s.setParam(p.id, x.key, x.value);
  }
  // every key and sign-in it holds is added to this phone's accounts for it; what is here stays
  if (k.all.isNotEmpty) await s.addAccounts(p.id, k.all, use: k.use);
  await s.setShared(p.id, sh.bundle['secrets'] == true ? Map<String, dynamic>.from(sh.bundle['provider'] as Map) : null);
  if (k.models.isNotEmpty) await s.setModels(p.id, k.models, about: k.about);
  s.put('sync.gone', [for (final x in s.strings('sync.gone')) if (x != p.id) x], quiet: true); // it is wanted here again
  final first = (sh.bundle['defaultModel'] as Map?)?['id'] ?? k.models.firstOrNull;
  if (first != null) s.lastModel ??= '${p.id}/$first';
  return p;
}

// ---- with the user's own computers ----------------------------------------------------------

String _b64(List<int> raw) => base64Url.encode(raw).replaceAll('=', '');
List<int> _unb64(String text) => base64Url.decode(base64Url.normalize(text.replaceAll('=', '')));

void _needs150(Pc pc) {
  if (!pc.computer.atLeast(1, 50)) throw ShareError(t('Update AFH on {} to 1.50 to share providers with this phone.', pc.computer.name));
}

/// The providers set up on a computer (their names and models; never a key).
Future<List<Map<String, dynamic>>> computerProviders(Pc pc) async {
  final got = await pc.get('/api/providers');
  return [
    for (final x in ((got as Map?)?['configured'] as List? ?? const []))
      // the Claude subscription and the Antigravity app are programs signed in on that computer: they work there (and from here on its threads), never move
      if (x is Map && x['enabled'] != false && !const {'claude-code', 'antigravity-app'}.contains(x['kind']) && !const {'claude-code', 'antigravity-app'}.contains(x['id'])) Map<String, dynamic>.from(x),
  ];
}

/// Brings a provider from a computer, with its keys and sign-ins.
Future<Shared> bringFrom(Pc pc, String providerId) async {
  _needs150(pc);
  final (private, public) = x25519Pair();
  final got = await pc.post('/api/providers/${Uri.encodeComponent(providerId)}/share', {'to': _b64(public), 'secrets': true});
  final theirs = got is Map ? got['key'] : null;
  if (theirs is! String || got['code'] is! String) throw ShareError(t('Update AFH on {} to 1.50 to share providers with this phone.', pc.computer.name));
  return readShare(got['code'] as String, password: sealedPassword(x25519(private, _unb64(theirs))));
}

/// Sends a provider to a computer. One that is already set up there gets this phone's key or sign-in
/// added to its accounts; nothing of its own is replaced.
Future<void> sendTo(Pc pc, Provider p, {List<Map<String, dynamic>>? known}) async {
  _needs150(pc);
  final there = known ?? await computerProviders(pc);
  final offer = await pc.post('/api/provider-share/offer');
  final theirs = offer is Map ? offer['key'] : null;
  if (theirs is! String) throw ShareError(t('Update AFH on {} to 1.50 to share providers with this phone.', pc.computer.name));
  final (private, public) = x25519Pair();
  final code = await makeShare(p, password: sealedPassword(x25519(private, _unb64(theirs))));
  await pc.post('/api/provider-share/apply', {'code': code, 'key': theirs, 'from': _b64(public), 'mode': there.any((x) => x['id'] == p.id) ? 'accounts' : 'replace'});
}

// ---- one set of providers for the phone and a computer ---------------------------------------

/// What a sync did.
class Synced {
  int sent = 0, brought = 0, removed = 0;
}

/// Makes the providers of this phone and of a computer one set. What the phone has goes there (its
/// accounts are added to a provider that is already there, nothing of the computer's is replaced), and
/// what the computer has comes here, with every account. Keys and sign-ins travel sealed. A provider the
/// user removed from this phone is not brought back by itself, and it is removed there too.
Future<Synced> syncProviders(Pc pc) async {
  final out = Synced();
  if (!pc.computer.atLeast(1, 50)) return out;
  if (await OneSet.i.keeps(pc)) return out; // one set with the account: that computer has everything by itself
  final s = Settings.i;
  final slot = 'sync.${pc.computer.id}';
  Map<String, dynamic> state;
  try {
    state = Map<String, dynamic>.from(jsonDecode(s.str(slot, '{}')) as Map);
  } catch (_) {
    state = {};
  }
  final sent = Map<String, dynamic>.from(state['sent'] as Map? ?? const {});
  final got = Map<String, dynamic>.from(state['got'] as Map? ?? const {});
  final gone = s.strings('sync.gone').toSet();
  final there = await computerProviders(pc);
  // one set: what the user removed on this phone goes from there too (the ChatGPT plan stays, it is that machine's own sign-in)
  final freeOn = s.strings('free.on').toSet();
  bool here(String id) => (s.accounts[id] ?? const []).isNotEmpty || freeOn.contains(id);
  for (final x in [...there]) {
    final id = '${x['id']}';
    if (!gone.contains(id) || id == 'chatgpt-plan' || here(id)) continue;
    try {
      await pc.delete('/api/providers/${Uri.encodeComponent(id)}');
      there.remove(x);
      sent.remove(id);
      got.remove(id);
      out.removed++;
    } catch (_) {}
  }
  // the free ones (no key, no account) are one set too
  for (final p in providers) {
    if (!p.free || (s.accounts[p.id] ?? const []).isNotEmpty) continue; // with a key it travels like any other
    final onThere = there.any((x) => x['id'] == p.id);
    if (freeOn.contains(p.id) && !onThere) {
      try {
        await pc.post('/api/providers', {'catalog': p.id});
        out.sent++;
      } catch (_) {}
    } else if (onThere && !freeOn.contains(p.id) && !gone.contains(p.id)) {
      s.put('free.on', {...s.strings('free.on'), p.id}.toList(), quiet: true);
      out.brought++;
    }
  }
  final ids = {for (final x in there) '${x['id']}'};
  for (final p in [...providers]) {
    if ((s.accounts[p.id] ?? const []).isEmpty || p.login == 'chatgpt-plan') continue; // one sign-in per device (see HostPlanSignIn)
    final mark = s.accountMarks(p.id);
    if (sent[p.id] == mark && ids.contains(p.id)) continue;
    try {
      await sendTo(pc, p, known: there);
      sent[p.id] = mark;
      out.sent++;
    } catch (_) {}
  }
  for (final x in there) {
    final id = '${x['id']}';
    if (x['hasKey'] != true && x['signedIn'] != true) continue;
    if (id == 'chatgpt-plan') continue; // one sign-in per device: that machine's tokens stay there
    final mark = ([for (final a in (x['accounts'] as List? ?? const [])) if (a is Map && a['enabled'] != false) '${a['id']}']..sort()).join(',');
    if (gone.contains(id) || got[id] == mark) continue;
    try {
      final sh = await bringFrom(pc, id);
      if (sh.wire != null && !sh.local && sh.hasSecrets) {
        await applyShared(sh);
        out.brought++;
      }
      got[id] = mark;
    } catch (_) {}
  }
  s.put(slot, jsonEncode({'sent': sent, 'got': got}), quiet: true);
  return out;
}
