// A provider share code, the same one the desktop makes and reads (afh/engine/share.py):
//
//   AFH-PROVIDER-1:<base64url(zlib(json))>              a plain code
//   AFH-PROVIDER-1L:<base64url(salt|nonce|tag|data)>   locked with a password
//
// scrypt turns the password into two keys, HMAC-SHA256 in counter mode encrypts and a separate
// HMAC-SHA256 over the salt, nonce and ciphertext proves the password and that nothing was changed.
// No Flutter in this file: its test runs on any computer.
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';

import 'crypt.dart';

const shareFormat = 'afh-provider';
const shareVersion = 1;
const _plain = 'AFH-PROVIDER-1:';
const _locked = 'AFH-PROVIDER-1L:';
const _maxCode = 4000000;
final _ident = RegExp(r'^[a-z0-9][a-z0-9_-]{0,63}$');

class ShareError implements Exception {
  ShareError(this.message);
  final String message;
  @override
  String toString() => message;
}

/// The code is locked and no password (or the wrong one) was given.
class NeedsPassword extends ShareError {
  NeedsPassword(super.message, {this.wrong = false});
  final bool wrong;
}

String _b64(List<int> raw) => base64Url.encode(raw).replaceAll('=', '');

Uint8List _unb64(String text) {
  text = text.replaceAll('=', '');
  return base64Url.decode(text + '=' * ((4 - text.length % 4) % 4));
}

(List<int>, List<int>) _keys(String password, List<int> salt) {
  final k = scrypt(utf8.encode(password), salt);
  return (k.sublist(0, 32), k.sublist(32));
}

Uint8List _crypt(List<int> data, List<int> key, List<int> nonce) {
  final mac = Hmac(sha256, key);
  final out = Uint8List(data.length);
  for (var at = 0, counter = 0; at < data.length; counter++) {
    final n = ByteData(8)..setUint64(0, counter);
    final block = mac.convert([...nonce, ...n.buffer.asUint8List()]).bytes;
    for (var i = 0; i < block.length && at < data.length; i++, at++) {
      out[at] = data[at] ^ block[i];
    }
  }
  return out;
}

bool _same(List<int> a, List<int> b) {
  if (a.length != b.length) return false;
  var diff = 0;
  for (var i = 0; i < a.length; i++) {
    diff |= a[i] ^ b[i];
  }
  return diff == 0;
}

/// The bundle as a code; with a [password] it is locked.
String encodeShare(Map<String, dynamic> data, {String password = ''}) {
  final raw = ZLibCodec(level: 9).encode(utf8.encode(jsonEncode(data)));
  if (password.isEmpty) return _plain + _b64(raw);
  final r = Random.secure();
  final salt = List.generate(16, (_) => r.nextInt(256)), nonce = List.generate(16, (_) => r.nextInt(256));
  final (enc, mac) = _keys(password, salt);
  final body = _crypt(raw, enc, nonce);
  final tag = Hmac(sha256, mac).convert([...salt, ...nonce, ...body]).bytes;
  return _locked + _b64([...salt, ...nonce, ...tag, ...body]);
}

/// The code inside pasted text, longest first: a chat app may break a long code over lines and put
/// words around it; zlib's checksum (or the password check) tells which length is the code.
List<String> _candidates(String text) {
  if (text.length > _maxCode) throw ShareError('That share code is too long');
  final lines = const LineSplitter().convert(text);
  for (var n = 0; n < lines.length; n++) {
    final line = lines[n].trim().startsWith('AFH-PROVIDER') ? lines[n].replaceAll(' ', '') : lines[n];
    final m = RegExp(r'AFH-PROVIDER-1L?:[A-Za-z0-9_\-=]*').firstMatch(line);
    if (m == null) continue;
    final pieces = [m[0]!];
    for (final more in lines.skip(n + 1)) {
      final s = more.trim();
      if (s.isEmpty || !RegExp(r'^[A-Za-z0-9_\-=]+$').hasMatch(s)) break;
      pieces.add(s);
    }
    return [for (var k = pieces.length; k > 0; k--) pieces.take(k).join()];
  }
  throw ShareError('That isn\'t an AFH provider share code. It starts with AFH-PROVIDER-1.');
}

bool looksLikeShare(String text) => RegExp(r'AFH-PROVIDER-1L?:').hasMatch(text);
bool shareIsLocked(String text) => text.contains(_locked);

Map<String, dynamic> _decodeOne(String text, String password) {
  final locked = text.startsWith(_locked);
  Uint8List raw;
  try {
    raw = _unb64(text.substring((locked ? _locked : _plain).length));
  } catch (_) {
    throw ShareError('The share code is incomplete. Copy all of it and try again.');
  }
  if (locked) {
    if (password.isEmpty) throw NeedsPassword('This share code is locked with a password');
    if (raw.length < 64) throw ShareError('The share code is incomplete. Copy all of it and try again.');
    final salt = raw.sublist(0, 16), nonce = raw.sublist(16, 32), tag = raw.sublist(32, 64), body = raw.sublist(64);
    final (enc, mac) = _keys(password, salt);
    if (!_same(tag, Hmac(sha256, mac).convert([...salt, ...nonce, ...body]).bytes)) {
      throw NeedsPassword('Wrong password, or the code was changed', wrong: true);
    }
    raw = _crypt(body, enc, nonce);
  }
  final Object? data;
  try {
    data = jsonDecode(utf8.decode(zlib.decode(raw)));
  } catch (_) {
    throw ShareError('The share code is incomplete. Copy all of it and try again.');
  }
  if (data is! Map<String, dynamic> || data['format'] != shareFormat || data['provider'] is! Map) throw ShareError('That isn\'t an AFH provider share code');
  if (((data['version'] as num?) ?? 0) > shareVersion) throw ShareError('This share code comes from a newer AFH. Update the app to apply it.');
  final p = data['provider'] as Map;
  if (!_ident.hasMatch('${p['id'] ?? ''}')) throw ShareError('The shared provider has no usable id');
  final base = '${p['base_url'] ?? ''}';
  if (base.isNotEmpty && !base.startsWith('http://') && !base.startsWith('https://')) throw ShareError('The shared provider\'s address isn\'t a web address');
  return data;
}

/// The bundle inside a code. [ShareError] when it is not one, [NeedsPassword] when it is locked.
Map<String, dynamic> decodeShare(String code, {String password = ''}) {
  ShareError? first;
  for (final text in _candidates(code)) {
    try {
      return _decodeOne(text, password);
    } on NeedsPassword catch (e) {
      if (password.isEmpty) rethrow;
      first ??= e;
    } on ShareError catch (e) {
      if (first is! NeedsPassword) first ??= e;
    }
  }
  throw first ?? ShareError('That isn\'t an AFH provider share code');
}
