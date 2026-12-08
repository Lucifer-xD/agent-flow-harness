// Checks the phone's locks of the account's one set against the computer's own (afh/engine/sync.py):
//
//   dart run tool/sync_check.dart make                 a key, a locked set and a device's public key, as the phone makes them
//   dart run tool/sync_check.dart open <file.json>     opens what a computer made: {key, blob} and {priv, from, box}
//   dart run tool/sync_check.dart wrap <file.json>     locks {key} for a computer's {pub} with {priv}
//
// scripts/check-sync-locks.py runs the three against the computer's side.
import 'dart:convert';
import 'dart:io';

import 'package:afh_app/core/crypt.dart';
import 'package:afh_app/core/setcrypt.dart';

void main(List<String> args) {
  if (args[0] == 'make') {
    final key = setRandom(32);
    final (private, public) = x25519Pair();
    stdout.write(jsonEncode({
      'key': setB64(key),
      'keyId': setKeyId(key),
      'blob': sealSet((key, jsonEncode({'v': 1, 'providers': {'openai': {'rev': 7, 'by': 'هاتف', 'entry': {'id': 'openai', 'name': 'OpenAI ✓'}}}, 'choices': {}}))),
      'priv': setB64(private),
      'pub': setB64(public),
    }));
    return;
  }
  final j = jsonDecode(File(args[1]).readAsStringSync()) as Map<String, dynamic>;
  if (args[0] == 'open') {
    final key = setUnb64(j['key'] as String);
    stdout.write(jsonEncode({
      'keyId': setKeyId(key),
      'doc': jsonDecode(openSet((key, j['blob'] as String))),
      'unwrapped': setB64(unwrapSetKey(setUnb64(j['priv'] as String), j['from'] as String, j['box'] as String)),
    }));
    return;
  }
  stdout.write(jsonEncode({'box': wrapSetKey(setUnb64(j['priv'] as String), j['pub'] as String, setUnb64(j['key'] as String))}));
}
