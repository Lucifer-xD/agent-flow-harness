// Checks the app's own primitives and share codes against known answers and against the desktop:
//
//   dart run tool/crypt_check.dart                      the published test vectors
//   dart run tool/crypt_check.dart read <file> [pw]     reads a share code the desktop made, prints the bundle
//   dart run tool/crypt_check.dart make <file> [pw]     makes a share code from a bundle (JSON), for the desktop to read
//   dart run tool/crypt_check.dart agree <key> <point>  X25519 of two hex strings
import 'dart:convert';
import 'dart:io';

import 'package:afh_app/core/crypt.dart';
import 'package:afh_app/core/sharecode.dart';

List<int> unhex(String s) => [for (var i = 0; i < s.length; i += 2) int.parse(s.substring(i, i + 2), radix: 16)];

void expect(String what, String got, String want) {
  if (got != want) {
    stderr.writeln('FAIL $what\n  got  $got\n  want $want');
    exitCode = 1;
  } else {
    stdout.writeln('ok   $what');
  }
}

void main(List<String> args) {
  if (args.isNotEmpty && args[0] == 'read') {
    stdout.write(jsonEncode(decodeShare(File(args[1]).readAsStringSync(), password: args.length > 2 ? args[2] : '')));
    return;
  }
  if (args.isNotEmpty && args[0] == 'make') {
    stdout.write(encodeShare(jsonDecode(File(args[1]).readAsStringSync()) as Map<String, dynamic>, password: args.length > 2 ? args[2] : ''));
    return;
  }
  if (args.isNotEmpty && args[0] == 'agree') {
    stdout.write(hex(x25519(unhex(args[1]), unhex(args[2]))));
    return;
  }
  // RFC 7914, section 12
  expect(
    'scrypt N=16 r=1 p=1',
    hex(scrypt(const [], const [], n: 16, r: 1, p: 1)),
    '77d6576238657b203b19ca42c18a0497f16b4844e3074ae8dfdffa3fede21442fcd0069ded0948f8326a753a0fc81f17e8d3e0fb2e0d3628cf35e20c38d18906',
  );
  expect(
    'scrypt N=1024 r=8 p=16',
    hex(scrypt(utf8.encode('password'), utf8.encode('NaCl'), n: 1024, r: 8, p: 16)),
    'fdbabe1c9d3472007856e7190d01e9fe7c6ad7cbc8237830e77376634b3731622eaf30d92e22a3886ff109279d9830dac727afb94a83ee6d8360cbdfa2cc0640',
  );
  final sw = Stopwatch()..start();
  expect(
    'scrypt N=16384 r=8 p=1',
    hex(scrypt(utf8.encode('pleaseletmein'), utf8.encode('SodiumChloride'))),
    '7023bdcb3afd7348461c06cd81fd38ebfda8fbba904f8e3ea9b543f6545da1f2d5432955613f0fcf62d49705242a9af9e61e85dc0d651e40dfcf017b45575887',
  );
  stdout.writeln('     (${sw.elapsedMilliseconds} ms)');
  // RFC 7748, section 5.2 and 6.1
  expect(
    'x25519 vector',
    hex(x25519(unhex('a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4'), unhex('e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c'))),
    'c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552',
  );
  final a = unhex('77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a'), b = unhex('5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb');
  final base = List<int>.filled(32, 0)..[0] = 9;
  expect('x25519 public', hex(x25519(a, base)), '8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a');
  expect('x25519 shared', hex(x25519(a, x25519(b, base))), '4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742');
  // FIPS 202
  expect(
    'sha3-512 empty',
    hex(sha3_512(const [])),
    'a69f73cca23a9ac5c8b567dc185a756e97c982164fe25859e0d1dcc1475c80a615b2123af1f5f94c11e3e9402c3ac558f500199d95b6d3e301758586281dcd26',
  );
  expect(
    'sha3-512 abc',
    hex(sha3_512(utf8.encode('abc'))),
    'b751850b1a57168a5693cd924b6b096e08f621827444f70d884f5d0240d2712e10e116e9192af3c91a7ec57647e3934057340b4cf408d5a56592f8274eec53f0',
  );
  expect('sha3-512 long', hex(sha3_512(List<int>.filled(200, 0xa3))).substring(0, 32), 'e76dfad22084a8b1467fcf2ffa58361b');
  // a code made here opens here, plain and locked; a wrong password is told apart from a broken code
  final bundle = {
    'format': 'afh-provider',
    'version': 1,
    'provider': {'id': 'demo', 'name': 'Demo — تجربة', 'kind': 'openai', 'base_url': 'https://example.com/v1', 'api_key': 'test-key'},
  };
  expect('plain round trip', jsonEncode(decodeShare('Here it is:\n${encodeShare(bundle)}\nthanks')), jsonEncode(bundle));
  final locked = encodeShare(bundle, password: 'p@ss');
  expect('locked round trip', jsonEncode(decodeShare(locked, password: 'p@ss')), jsonEncode(bundle));
  String kind(String code, String pw) {
    try {
      decodeShare(code, password: pw);
      return 'opened';
    } on NeedsPassword catch (e) {
      return e.wrong ? 'wrong password' : 'needs password';
    } on ShareError {
      return 'not a code';
    }
  }

  expect('locked, no password', kind(locked, ''), 'needs password');
  expect('locked, wrong password', kind(locked, 'nope'), 'wrong password');
  expect('cut short', kind(encodeShare(bundle).substring(0, 40), ''), 'not a code');
  expect('other text', kind('hello', ''), 'not a code');
}
