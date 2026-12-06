// AES-GCM in plain Dart (no Flutter, so the tests run on any computer), for the Muse lane (muse_web.dart): Muse's
// channel is Noise_XX_25519_AESGCM_SHA256, and package:crypto has no AES. Small messages only (chat text and
// events), so a byte-wise AES and a bit-wise GHASH are fast enough.
import 'dart:typed_data';

final Uint8List _sbox = _makeSbox();

Uint8List _makeSbox() {
  final s = Uint8List(256);
  int rotl(int x, int n) => ((x << n) | (x >> (8 - n))) & 0xff;
  var p = 1, q = 1;
  do {
    p = (p ^ (p << 1) ^ ((p & 0x80) != 0 ? 0x1b : 0)) & 0xff; // p × 3
    q ^= q << 1; // q ÷ 3
    q ^= q << 2;
    q ^= q << 4;
    q &= 0xff;
    if ((q & 0x80) != 0) q ^= 0x09;
    s[p] = q ^ rotl(q, 1) ^ rotl(q, 2) ^ rotl(q, 3) ^ rotl(q, 4) ^ 0x63;
  } while (p != 1);
  s[0] = 0x63;
  return s;
}

int _xtime(int x) => ((x << 1) ^ ((x & 0x80) != 0 ? 0x1b : 0)) & 0xff;

/// AES with a 128, 192 or 256-bit key, encryption only (all GCM needs).
class Aes {
  Aes(List<int> key) : _rounds = key.length ~/ 4 + 6, _w = _expand(key);
  final int _rounds;
  final Uint8List _w;

  static Uint8List _expand(List<int> key) {
    final nk = key.length ~/ 4, nr = nk + 6;
    final w = Uint8List(16 * (nr + 1))..setRange(0, key.length, key);
    var rcon = 1;
    for (var i = nk; i < 4 * (nr + 1); i++) {
      var t = [w[4 * i - 4], w[4 * i - 3], w[4 * i - 2], w[4 * i - 1]];
      if (i % nk == 0) {
        t = [_sbox[t[1]] ^ rcon, _sbox[t[2]], _sbox[t[3]], _sbox[t[0]]];
        rcon = _xtime(rcon);
      } else if (nk > 6 && i % nk == 4) {
        t = [_sbox[t[0]], _sbox[t[1]], _sbox[t[2]], _sbox[t[3]]];
      }
      for (var j = 0; j < 4; j++) {
        w[4 * i + j] = w[4 * (i - nk) + j] ^ t[j];
      }
    }
    return w;
  }

  Uint8List block(List<int> input) {
    final s = Uint8List.fromList(input);
    void addKey(int round) {
      for (var i = 0; i < 16; i++) {
        s[i] ^= _w[16 * round + i];
      }
    }

    addKey(0);
    final t = Uint8List(16);
    for (var round = 1; round <= _rounds; round++) {
      for (var i = 0; i < 16; i++) {
        s[i] = _sbox[s[i]];
      }
      for (var c = 0; c < 4; c++) {
        for (var r = 0; r < 4; r++) {
          t[4 * c + r] = s[4 * ((c + r) % 4) + r]; // shift rows (column-major state)
        }
      }
      if (round != _rounds) {
        for (var c = 0; c < 4; c++) {
          final a0 = t[4 * c], a1 = t[4 * c + 1], a2 = t[4 * c + 2], a3 = t[4 * c + 3];
          final all = a0 ^ a1 ^ a2 ^ a3;
          s[4 * c] = a0 ^ all ^ _xtime(a0 ^ a1);
          s[4 * c + 1] = a1 ^ all ^ _xtime(a1 ^ a2);
          s[4 * c + 2] = a2 ^ all ^ _xtime(a2 ^ a3);
          s[4 * c + 3] = a3 ^ all ^ _xtime(a3 ^ a0);
        }
      } else {
        s.setAll(0, t);
      }
      addKey(round);
    }
    return s;
  }
}

/// AES-GCM with a 96-bit nonce and a 128-bit tag, as Noise uses it.
class AesGcm {
  AesGcm(List<int> key) : _aes = Aes(key) {
    _h = _aes.block(Uint8List(16));
  }
  final Aes _aes;
  late final Uint8List _h;

  static Uint8List _mul(Uint8List x, Uint8List y) {
    final z = Uint8List(16), v = Uint8List.fromList(y);
    for (var i = 0; i < 128; i++) {
      if ((x[i >> 3] >> (7 - (i & 7))) & 1 == 1) {
        for (var j = 0; j < 16; j++) {
          z[j] ^= v[j];
        }
      }
      final lsb = v[15] & 1;
      for (var j = 15; j > 0; j--) {
        v[j] = (v[j] >> 1) | ((v[j - 1] & 1) << 7);
      }
      v[0] >>= 1;
      if (lsb == 1) v[0] ^= 0xe1;
    }
    return z;
  }

  Uint8List _ghash(List<int> ad, List<int> data) {
    var y = Uint8List(16);
    void absorb(List<int> bytes) {
      for (var at = 0; at < bytes.length; at += 16) {
        final end = at + 16 < bytes.length ? at + 16 : bytes.length;
        for (var j = 0; j < end - at; j++) {
          y[j] ^= bytes[at + j];
        }
        y = _mul(y, _h);
      }
    }

    absorb(ad);
    absorb(data);
    final lens = ByteData(16)
      ..setUint32(0, (ad.length * 8) >> 32)
      ..setUint32(4, (ad.length * 8) & 0xffffffff)
      ..setUint32(8, (data.length * 8) >> 32)
      ..setUint32(12, (data.length * 8) & 0xffffffff);
    for (var j = 0; j < 16; j++) {
      y[j] ^= lens.getUint8(j);
    }
    return _mul(y, _h);
  }

  Uint8List _ctr(List<int> nonce, List<int> input) {
    final out = Uint8List(input.length);
    final counter = Uint8List(16)..setRange(0, 12, nonce);
    var n = 2; // 1 is the tag's block
    for (var at = 0; at < input.length; at += 16, n++) {
      counter.buffer.asByteData().setUint32(12, n);
      final ks = _aes.block(counter);
      final end = at + 16 < input.length ? at + 16 : input.length;
      for (var j = at; j < end; j++) {
        out[j] = input[j] ^ ks[j - at];
      }
    }
    return out;
  }

  Uint8List _tag(List<int> nonce, List<int> ad, List<int> cipher) {
    final j0 = Uint8List(16)
      ..setRange(0, 12, nonce)
      ..[15] = 1;
    final s = _ghash(ad, cipher), e = _aes.block(j0);
    return Uint8List.fromList([for (var i = 0; i < 16; i++) s[i] ^ e[i]]);
  }

  /// The ciphertext with its 16-byte tag at the end.
  Uint8List encrypt(List<int> nonce, List<int> plain, [List<int> ad = const []]) {
    final c = _ctr(nonce, plain);
    return Uint8List.fromList([...c, ..._tag(nonce, ad, c)]);
  }

  /// The plaintext; throws [StateError] when the tag doesn't match (tampered, or the wrong key).
  Uint8List decrypt(List<int> nonce, List<int> sealed, [List<int> ad = const []]) {
    if (sealed.length < 16) throw StateError('too short');
    final c = sealed.sublist(0, sealed.length - 16), tag = sealed.sublist(sealed.length - 16);
    final want = _tag(nonce, ad, c);
    var diff = 0;
    for (var i = 0; i < 16; i++) {
      diff |= want[i] ^ tag[i];
    }
    if (diff != 0) throw StateError('bad tag');
    return _ctr(nonce, c);
  }
}
