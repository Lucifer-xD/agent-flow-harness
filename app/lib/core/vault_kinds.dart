// What the vault can keep. A kind is a list of named parts, and the computer sends the list with the items
// (engine/vault.py TYPES), so the phone draws its forms from that and a new kind needs no new app.
// A computer on an older AFH sends none: then it is the short list it always understood.
import 'relay.dart';

const List<J> _old = [
  {
    'k': 'login',
    'label': 'Account',
    'icon': 'user',
    'site': 'Site or app',
    'about': 'An e-mail, user name or ID with its password',
    'fields': [
      {'k': 'user', 'label': 'E-mail, user name or ID', 'type': 'text', 'hint': 'you@example.com'},
      {'k': 'value', 'label': 'Password', 'type': 'secret', 'secret': true},
      {'k': 'otp', 'label': 'Two-step key', 'type': 'otp', 'secret': true, 'opt': true, 'hint': 'Only if the account has one'},
    ],
  },
  {
    'k': 'key',
    'label': 'API key or token',
    'icon': 'key',
    'site': 'Service',
    'about': 'An API key, an access token, a client secret',
    'fields': [
      {'k': 'value', 'label': 'Key or token', 'type': 'secret', 'secret': true},
    ],
  },
  {
    'k': 'password',
    'label': 'Password or PIN',
    'icon': 'lock',
    'site': 'Where it is used',
    'about': 'One secret on its own: a Wi-Fi password, a door code',
    'fields': [
      {'k': 'value', 'label': 'Password or PIN', 'type': 'secret', 'secret': true},
    ],
  },
  {
    'k': 'note',
    'label': 'Secure note',
    'icon': 'note',
    'site': '',
    'about': 'Recovery codes, a private text',
    'fields': [
      {'k': 'value', 'label': 'The text', 'type': 'area', 'secret': true},
    ],
  },
];

/// The kinds a computer sent, or the ones every AFH knows.
List<J> vaultKinds(Object? sent) {
  final got = [
    for (final x in sent is List ? sent : const [])
      if (x is Map && x['k'] is String && x['fields'] is List) asMap(x),
  ];
  return got.isEmpty ? _old : got;
}

J kindOf(List<J> kinds, Object? k) =>
    kinds.firstWhere((x) => x['k'] == k, orElse: () => kinds.firstWhere((x) => x['k'] == 'password', orElse: () => kinds.first));

List<J> partsOf(J kind) => [for (final f in kind['fields'] is List ? kind['fields'] as List : const []) if (f is Map) asMap(f)];

// who issued a card, from its first digits (the same list the engine keeps)
final _brands = <(String, RegExp)>[
  ('Meeza', RegExp(r'^(?:507803|507808|507809|507810)')),
  ('American Express', RegExp(r'^3[47]')),
  ('Diners Club', RegExp(r'^3(?:0[0-5]|[689])')),
  ('JCB', RegExp(r'^35(?:2[89]|[3-8])')),
  ('Mir', RegExp(r'^220[0-4]')),
  ('Mastercard', RegExp(r'^(?:5[1-5]|2(?:2[2-9][1-9]|2[3-9]|[3-6]|7[01]|720))')),
  ('Discover', RegExp(r'^(?:6011|65|64[4-9])')),
  ('UnionPay', RegExp(r'^62')),
  ('RuPay', RegExp(r'^(?:60|6521|6522|81|82|508)')),
  ('Verve', RegExp(r'^(?:5060|5061|5078|5079|6500)')),
  ('Maestro', RegExp(r'^(?:5018|5020|5038|5893|6304|6759|676[1-3])')),
  ('Visa', RegExp(r'^4')),
];

String digitsOf(String s) => s.replaceAll(RegExp(r'\D'), '');

String cardBrand(String number) {
  final d = digitsOf(number);
  if (d.isEmpty) return '';
  for (final (name, rx) in _brands) {
    if (rx.hasMatch(d)) return name;
  }
  return '';
}

/// A card number in the groups it is printed in: fours, or 4-6-5 on an American Express.
String cardGroups(String number) {
  var d = digitsOf(number);
  if (d.length > 19) d = d.substring(0, 19);
  final cuts = RegExp(r'^3[47]').hasMatch(d) ? const [4, 6, 5] : const [4, 4, 4, 4, 3];
  final out = <String>[];
  var at = 0;
  for (final n in cuts) {
    if (at >= d.length) break;
    out.add(d.substring(at, at + n > d.length ? d.length : at + n));
    at += n;
  }
  if (at < d.length) out.add(d.substring(at));
  return out.join(' ');
}

/// An expiry as it is typed: the slash comes by itself after the month.
String expText(String raw) {
  var d = digitsOf(raw);
  if (d.length > 4) d = d.substring(0, 4);
  if (d.length > 2) return '${d.substring(0, 2)}/${d.substring(2)}';
  return d.length == 2 && raw.endsWith('/') ? '$d/' : d;
}

/// Whether an item holds a part. An older computer says it in three flags.
bool holdsPart(J? item, String k) {
  if (item == null) return false;
  final has = item['has'];
  if (has is List) return has.contains(k);
  return switch (k) { 'user' => item['hasUser'] == true, 'value' => item['hasValue'] != false, 'otp' => item['hasOtp'] == true, _ => false };
}

/// What an item holds, piece by piece (labels in English: the caller translates each).
List<String> holdsOf(J item, List<J> kinds) {
  if (item['kind'] == 'card' && '${item['last4'] ?? ''}'.isNotEmpty) return ['card:${item['brand'] ?? ''}:${item['last4']}', if ('${item['type'] ?? ''}'.isNotEmpty) '${item['type']}'];
  final parts = partsOf(kindOf(kinds, item['kind']));
  final has = item['has'] is List ? [for (final k in item['has'] as List) '$k'] : [for (final k in const ['user', 'value', 'otp']) if (holdsPart(item, k)) k];
  return [
    for (final k in has)
      '${parts.firstWhere((f) => f['k'] == k, orElse: () => {'label': k.replaceAll('_', ' ')})['label']}',
  ];
}
