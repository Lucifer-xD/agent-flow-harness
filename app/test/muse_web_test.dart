// The Muse (web) lane: AES-GCM against vectors made with Python's cryptography package, the cookie paste, and (only
// when MUSE_JAR names a cookie-jar JSON file, [[name, value, domain], …]) one real reply from the account's Muse,
// in a side chat of its own.
import 'dart:convert';
import 'dart:io';

import 'package:afh_app/core/ai.dart';
import 'package:afh_app/core/aesgcm.dart';
import 'package:afh_app/core/muse_web.dart';
import 'package:afh_app/core/store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

List<int> _hex(String s) => [for (var i = 0; i < s.length; i += 2) int.parse(s.substring(i, i + 2), radix: 16)];
String _str(List<int> b) => [for (final x in b) x.toRadixString(16).padLeft(2, '0')].join();

void main() {
  // key length, plain length, sealed (ciphertext + tag); key = 00 01 02 …, nonce = 64 … 6f, plain[i] = 7i, ad = 'ad'
  // when the length is odd
  const vectors = [
    (16, 0, '6582ac05e04711a826bdfe2e144440ab'),
    (16, 5, '1a6540b0c74751d68441c262aa1b10bf5d1b27aadc'),
    (16, 16, '1a6540b0c72192cba301115dd291498544a42e5be8c044c8e59064c24fe9d8ea'),
    (16, 37, '1a6540b0c72192cba301115dd291498540ff067a1e3a47fb5cc0072a7839252a5a1bbcd1776d3166fa8e1fe53956c3e0b84cf171b7'),
    (32, 0, '609bd50f6ad76df665f048ba8c5fd706'),
    (32, 5, '481cd073651f55827c373a2623603797cbc158fbf8'),
    (32, 16, '481cd07365ca7caf065d19a58e3e08948e4d096fc62c691843edea91b302a207'),
    (32, 37, '481cd07365ca7caf065d19a58e3e089432b5788f07ff69d30f7e1af53f687791740eae35b0cd3376d2d6ec427d514aa1836e131a96'),
  ];

  test('AES-GCM matches the reference and refuses a changed message', () {
    final nonce = [for (var i = 100; i < 112; i++) i];
    for (final (kl, n, sealed) in vectors) {
      final gcm = AesGcm([for (var i = 0; i < kl; i++) i]);
      final plain = [for (var i = 0; i < n; i++) (i * 7) % 256];
      final ad = n.isOdd ? utf8.encode('ad') : const <int>[];
      expect(_str(gcm.encrypt(nonce, plain, ad)), sealed, reason: 'key $kl, $n bytes');
      expect(gcm.decrypt(nonce, _hex(sealed), ad), plain);
      final bad = _hex(sealed)..[0] ^= 1;
      expect(() => gcm.decrypt(nonce, bad, ad), throwsStateError);
    }
  });

  test('muse.ai cookies from every paste shape', () {
    const sess = 'abcdefghijklmnopqrstuvwxyz0123';
    expect(museCookies('Cookie: hatch_sess=$sess; theme=dark').map((c) => c[0]), ['hatch_sess', 'theme']);
    expect(museCookies('hatch_sess\t$sess\t.muse.ai\t/\t2027').single, ['hatch_sess', sess, '.muse.ai']);
    expect(museCookies('[{"name":"hatch_sess","value":"$sess","domain":".muse.ai"},{"name":"x","value":"1","domain":".other.com"}]').single[0], 'hatch_sess');
    expect(museCookies(sess).single, ['hatch_sess', sess, '.muse.ai']);
    expect(museWebAuth('theme=dark'), throwsA(isA<AiError>()));
  });

  final jarPath = Platform.environment['MUSE_JAR'] ?? '';
  test('a real reply from Muse, in a side chat', () async {
    final jar = jsonDecode(File(jarPath).readAsStringSync()) as List;
    final p = Provider(id: 'muse-chat', name: 'Muse (web)', wire: Wire.museWeb, base: museSite, login: 'muse-web', loginOnly: true);
    Settings.i.auth[p.id] = {'type': 'muse-web', 'cookies': jar, 'account': 'test'};
    final client = http.Client();
    Future<String> say(List<Msg> msgs) async {
      final out = StringBuffer();
      await for (final d in museWebReply(p, 'muse-spark', null, 'Answer briefly.', msgs, client, () => false)) {
        out.write(d.text);
      }
      return '$out';
    }

    final msgs = [Msg(role: 'user', text: 'Reply with exactly the word PONG7 and nothing else.')];
    final one = await say(msgs);
    expect(one, contains('PONG7'));
    // the next turn goes on in the same side chat: Muse remembers the first one
    msgs.addAll([Msg(role: 'assistant', text: one), Msg(role: 'user', text: 'What word did you just reply with? Add the digit 8 to its end and reply with only that.')]);
    expect(await say(msgs), contains('PONG78'));
    client.close();
  }, skip: jarPath.isEmpty ? 'set MUSE_JAR to try the real Muse' : false, timeout: const Timeout(Duration(minutes: 3)));
}
