// The locks of the account's one set (core/sync.dart), apart from the app so they are checked against the
// computer's own (afh/engine/sync.py) with `dart run tool/sync_check.dart`.
//
// The set is JSON, deflated, then AES-256-GCM under the set's key: base64url(nonce 12 + ciphertext + tag).
// The key travels to a new device locked the same way under sha256(X25519(mine, theirs) + "afh-sync-wrap-1").
import 'dart:convert';
import 'dart:io' show zlib;
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';

import 'aesgcm.dart';
import 'crypt.dart';

String setB64(List<int> raw) => base64Url.encode(raw).replaceAll('=', '');
Uint8List setUnb64(String text) => base64Url.decode(base64Url.normalize(text.replaceAll('=', '')));
List<int> setRandom(int n) {
  final r = Random.secure();
  return List<int>.generate(n, (_) => r.nextInt(256));
}

/// The id of a key: what the server may know of it.
String setKeyId(List<int> key) => hex(sha256.convert([...utf8.encode('afh-sync-key-1'), ...key]).bytes).substring(0, 32);

/// The document, locked (as afh/engine/sync.py `seal`).
String sealSet((List<int>, String) job) {
  final nonce = setRandom(12);
  return setB64([...nonce, ...AesGcm(job.$1).encrypt(nonce, zlib.encode(utf8.encode(job.$2)))]);
}

String openSet((List<int>, String) job) {
  final raw = setUnb64(job.$2);
  return utf8.decode(zlib.decode(AesGcm(job.$1).decrypt(raw.sublist(0, 12), raw.sublist(12))));
}

List<int> _wrapKey(List<int> private, String theirs) => sha256.convert([...x25519(private, setUnb64(theirs)), ...utf8.encode('afh-sync-wrap-1')]).bytes;

/// The set's key, locked so that only the holder of [theirs]' private half opens it.
String wrapSetKey(List<int> private, String theirs, List<int> key) {
  final nonce = setRandom(12);
  return setB64([...nonce, ...AesGcm(_wrapKey(private, theirs)).encrypt(nonce, key)]);
}

List<int> unwrapSetKey(List<int> private, String sender, String box) {
  final raw = setUnb64(box);
  return AesGcm(_wrapKey(private, sender)).decrypt(raw.sublist(0, 12), raw.sublist(12));
}
