// The few primitives the app needs that package:crypto doesn't have, in plain Dart (no Flutter here,
// so the tests run on any computer):
//
//   scrypt     the password of a locked share code (the desktop uses hashlib.scrypt, afh/engine/share.py)
//   x25519     a key agreed with one of the user's computers, so a provider travels through the AFH
//              server sealed: the server passes it on and can't read it
//   sha3-512   the proof-of-work ChatGPT's web backend asks for (afh/engine/providers/pow.py)
import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';

// ---- scrypt (RFC 7914) ----

Uint8List _pbkdf2(List<int> pass, List<int> salt, int length) {
  // one round is all scrypt uses
  final mac = Hmac(sha256, pass);
  final out = BytesBuilder(copy: false);
  for (var i = 1; out.length < length; i++) {
    out.add(mac.convert([...salt, (i >> 24) & 255, (i >> 16) & 255, (i >> 8) & 255, i & 255]).bytes);
  }
  return Uint8List.sublistView(out.toBytes(), 0, length);
}

int _rotl32(int x, int n) => ((x << n) | (x >> (32 - n))) & 0xffffffff;

void _salsa8(Uint32List b, int at, Uint32List x) {
  for (var i = 0; i < 16; i++) {
    x[i] = b[at + i];
  }
  for (var i = 0; i < 4; i++) {
    x[4] ^= _rotl32((x[0] + x[12]) & 0xffffffff, 7);
    x[8] ^= _rotl32((x[4] + x[0]) & 0xffffffff, 9);
    x[12] ^= _rotl32((x[8] + x[4]) & 0xffffffff, 13);
    x[0] ^= _rotl32((x[12] + x[8]) & 0xffffffff, 18);
    x[9] ^= _rotl32((x[5] + x[1]) & 0xffffffff, 7);
    x[13] ^= _rotl32((x[9] + x[5]) & 0xffffffff, 9);
    x[1] ^= _rotl32((x[13] + x[9]) & 0xffffffff, 13);
    x[5] ^= _rotl32((x[1] + x[13]) & 0xffffffff, 18);
    x[14] ^= _rotl32((x[10] + x[6]) & 0xffffffff, 7);
    x[2] ^= _rotl32((x[14] + x[10]) & 0xffffffff, 9);
    x[6] ^= _rotl32((x[2] + x[14]) & 0xffffffff, 13);
    x[10] ^= _rotl32((x[6] + x[2]) & 0xffffffff, 18);
    x[3] ^= _rotl32((x[15] + x[11]) & 0xffffffff, 7);
    x[7] ^= _rotl32((x[3] + x[15]) & 0xffffffff, 9);
    x[11] ^= _rotl32((x[7] + x[3]) & 0xffffffff, 13);
    x[15] ^= _rotl32((x[11] + x[7]) & 0xffffffff, 18);
    x[1] ^= _rotl32((x[0] + x[3]) & 0xffffffff, 7);
    x[2] ^= _rotl32((x[1] + x[0]) & 0xffffffff, 9);
    x[3] ^= _rotl32((x[2] + x[1]) & 0xffffffff, 13);
    x[0] ^= _rotl32((x[3] + x[2]) & 0xffffffff, 18);
    x[6] ^= _rotl32((x[5] + x[4]) & 0xffffffff, 7);
    x[7] ^= _rotl32((x[6] + x[5]) & 0xffffffff, 9);
    x[4] ^= _rotl32((x[7] + x[6]) & 0xffffffff, 13);
    x[5] ^= _rotl32((x[4] + x[7]) & 0xffffffff, 18);
    x[11] ^= _rotl32((x[10] + x[9]) & 0xffffffff, 7);
    x[8] ^= _rotl32((x[11] + x[10]) & 0xffffffff, 9);
    x[9] ^= _rotl32((x[8] + x[11]) & 0xffffffff, 13);
    x[10] ^= _rotl32((x[9] + x[8]) & 0xffffffff, 18);
    x[12] ^= _rotl32((x[15] + x[14]) & 0xffffffff, 7);
    x[13] ^= _rotl32((x[12] + x[15]) & 0xffffffff, 9);
    x[14] ^= _rotl32((x[13] + x[12]) & 0xffffffff, 13);
    x[15] ^= _rotl32((x[14] + x[13]) & 0xffffffff, 18);
  }
  for (var i = 0; i < 16; i++) {
    b[at + i] = (b[at + i] + x[i]) & 0xffffffff;
  }
}

/// BlockMix over 2r blocks of 16 words: [b] in, [y] out (the even blocks first, then the odd ones).
void _blockMix(Uint32List b, Uint32List y, int r, Uint32List t, Uint32List x) {
  final words = 32 * r;
  for (var i = 0; i < 16; i++) {
    t[i] = b[words - 16 + i];
  }
  for (var i = 0; i < 2 * r; i++) {
    for (var j = 0; j < 16; j++) {
      t[j] ^= b[i * 16 + j];
    }
    _salsa8(t, 0, x);
    final to = (i.isEven ? i ~/ 2 : r + i ~/ 2) * 16;
    for (var j = 0; j < 16; j++) {
      y[to + j] = t[j];
    }
  }
}

/// scrypt(password, salt, N, r, p) → [length] bytes. N = 2^14, r = 8 takes 16 MB and about a second on a phone.
Uint8List scrypt(List<int> password, List<int> salt, {int n = 16384, int r = 8, int p = 1, int length = 64}) {
  final words = 32 * r;
  final b = _pbkdf2(password, salt, p * 128 * r);
  final data = ByteData.sublistView(b);
  final x = Uint32List(words), y = Uint32List(words), v = Uint32List(words * n), t = Uint32List(16), s = Uint32List(16);
  for (var block = 0; block < p; block++) {
    final at = block * 128 * r;
    for (var i = 0; i < words; i++) {
      x[i] = data.getUint32(at + i * 4, Endian.little);
    }
    for (var i = 0; i < n; i++) {
      v.setRange(i * words, (i + 1) * words, x);
      _blockMix(x, y, r, t, s);
      x.setAll(0, y);
    }
    for (var i = 0; i < n; i++) {
      final j = (x[words - 16] & (n - 1)) * words;
      for (var k = 0; k < words; k++) {
        x[k] ^= v[j + k];
      }
      _blockMix(x, y, r, t, s);
      x.setAll(0, y);
    }
    for (var i = 0; i < words; i++) {
      data.setUint32(at + i * 4, x[i], Endian.little);
    }
  }
  return _pbkdf2(password, b, length);
}

// ---- X25519 (RFC 7748) ----

final BigInt _p25519 = (BigInt.one << 255) - BigInt.from(19);
final BigInt _a24 = BigInt.from(121665);

BigInt _fromLe(List<int> b) {
  var v = BigInt.zero;
  for (var i = b.length - 1; i >= 0; i--) {
    v = (v << 8) | BigInt.from(b[i]);
  }
  return v;
}

Uint8List _toLe32(BigInt v) {
  final out = Uint8List(32);
  final mask = BigInt.from(255);
  for (var i = 0; i < 32; i++) {
    out[i] = ((v >> (8 * i)) & mask).toInt();
  }
  return out;
}

/// The X25519 function: a private key (32 bytes) and a point (32 bytes) → the shared 32 bytes.
Uint8List x25519(List<int> key, List<int> point) {
  final k = Uint8List.fromList(key);
  k[0] &= 248;
  k[31] &= 127;
  k[31] |= 64;
  final scalar = _fromLe(k);
  final u = Uint8List.fromList(point);
  u[31] &= 127;
  final x1 = _fromLe(u) % _p25519;
  var x2 = BigInt.one, z2 = BigInt.zero, x3 = x1, z3 = BigInt.one;
  var swap = 0;
  for (var t = 254; t >= 0; t--) {
    final bit = ((scalar >> t) & BigInt.one).toInt();
    if (swap != bit) {
      (x2, x3) = (x3, x2);
      (z2, z3) = (z3, z2);
    }
    swap = bit;
    final a = (x2 + z2) % _p25519, aa = a * a % _p25519;
    final b = (x2 - z2) % _p25519, bb = b * b % _p25519;
    final e = (aa - bb) % _p25519;
    final c = (x3 + z3) % _p25519, d = (x3 - z3) % _p25519;
    final da = d * a % _p25519, cb = c * b % _p25519;
    final sum = (da + cb) % _p25519, diff = (da - cb) % _p25519;
    x3 = sum * sum % _p25519;
    z3 = x1 * (diff * diff % _p25519) % _p25519;
    x2 = aa * bb % _p25519;
    z2 = e * ((aa + _a24 * e) % _p25519) % _p25519;
  }
  if (swap == 1) {
    (x2, x3) = (x3, x2);
    (z2, z3) = (z3, z2);
  }
  return _toLe32(x2 * z2.modPow(_p25519 - BigInt.two, _p25519) % _p25519);
}

/// A fresh key pair: (private, public).
(Uint8List, Uint8List) x25519Pair() {
  final r = Random.secure();
  final key = Uint8List.fromList(List.generate(32, (_) => r.nextInt(256)));
  final base = Uint8List(32)..[0] = 9;
  return (key, x25519(key, base));
}

/// The password both ends make from the key they agreed on (see afh/engine/share.py `sealed_password`).
String sealedPassword(List<int> shared) => base64Url.encode(sha256.convert([...shared, ...utf8.encode('afh-provider-share-1')]).bytes).replaceAll('=', '');

// ---- SHA3-512 ----

const _rc = <int>[
  0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000, 0x000000000000808B, 0x0000000080000001, //
  0x8000000080008081, 0x8000000000008009, 0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A, //
  0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003, 0x8000000000008002, 0x8000000000000080, //
  0x000000000000800A, 0x800000008000000A, 0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
];
const _rot = <int>[1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 2, 14, 27, 41, 56, 8, 25, 43, 62, 18, 39, 61, 20, 44];
const _lane = <int>[10, 7, 11, 17, 18, 3, 5, 16, 8, 21, 24, 4, 15, 23, 19, 13, 12, 2, 20, 14, 22, 9, 6, 1];

void _keccak(List<int> a, List<int> c) {
  for (var round = 0; round < 24; round++) {
    for (var i = 0; i < 5; i++) {
      c[i] = a[i] ^ a[i + 5] ^ a[i + 10] ^ a[i + 15] ^ a[i + 20];
    }
    for (var i = 0; i < 5; i++) {
      final n = c[(i + 1) % 5];
      final t = c[(i + 4) % 5] ^ ((n << 1) | (n >>> 63));
      for (var j = 0; j < 25; j += 5) {
        a[j + i] ^= t;
      }
    }
    var t = a[1];
    for (var i = 0; i < 24; i++) {
      final j = _lane[i];
      final keep = a[j];
      a[j] = (t << _rot[i]) | (t >>> (64 - _rot[i]));
      t = keep;
    }
    for (var j = 0; j < 25; j += 5) {
      for (var i = 0; i < 5; i++) {
        c[i] = a[j + i];
      }
      for (var i = 0; i < 5; i++) {
        a[j + i] ^= ~c[(i + 1) % 5] & c[(i + 2) % 5];
      }
    }
    a[0] ^= _rc[round];
  }
}

Uint8List sha3_512(List<int> data) {
  const rate = 72;
  final padded = Uint8List((data.length ~/ rate + 1) * rate)..setAll(0, data);
  padded[data.length] ^= 0x06;
  padded[padded.length - 1] ^= 0x80;
  final words = ByteData.sublistView(padded);
  final a = List<int>.filled(25, 0), c = List<int>.filled(5, 0);
  for (var at = 0; at < padded.length; at += rate) {
    for (var i = 0; i < 9; i++) {
      a[i] ^= words.getUint64(at + i * 8, Endian.little);
    }
    _keccak(a, c);
  }
  final out = ByteData(64);
  for (var i = 0; i < 8; i++) {
    out.setUint64(i * 8, a[i], Endian.little);
  }
  return out.buffer.asUint8List();
}

String hex(List<int> bytes) => [for (final b in bytes) b.toRadixString(16).padLeft(2, '0')].join();

/// A random UUID (version 4), as request ids and device ids are written.
String uuid4() {
  final r = Random.secure();
  final b = List<int>.generate(16, (_) => r.nextInt(256));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  final h = hex(b);
  return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-${h.substring(16, 20)}-${h.substring(20)}';
}
