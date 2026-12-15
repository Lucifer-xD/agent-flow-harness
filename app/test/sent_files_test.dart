// A file Rafiq sent comes to the phone whole, in pieces, once, and the wait for it ends.
import 'dart:io';

import 'package:afh_app/core/relay.dart';
import 'package:afh_app/ui/sent.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

class _Pc extends Pc {
  _Pc(this.song) : super(Computer('pc', 'Home', true, null, '1.85.0'));
  final Uint8List song;
  final asked = <int>[];
  int stopAt = 1 << 30;

  @override
  Future<Uint8List> bytes(String path, {Duration timeout = const Duration(seconds: 40)}) async {
    final at = int.parse(Uri.parse('http://x$path').queryParameters['at']!);
    asked.add(at);
    if (at >= stopAt) throw ApiError('The line dropped', 0);
    return song.sublist(at, (at + 4000).clamp(0, song.length));
  }
}

void main() {
  final bind = TestWidgetsFlutterBinding.ensureInitialized();
  final tmp = Directory.systemTemp.createTempSync('afh-sent');
  bind.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'), (_) async => tmp.path);
  tearDownAll(() => tmp.deleteSync(recursive: true));
  final song = Uint8List.fromList([for (var i = 0; i < 10000; i++) i % 251]);
  SentFile file(String path) => SentFile({'path': path, 'name': 'أغنية: 1.mp3', 'mime': 'audio/mpeg', 'size': song.length});

  test('it comes whole, in pieces, and once', () async {
    final pc = SentStore.from = _Pc(song);
    final two = await Future.wait([SentStore.get(file('/a')), SentStore.get(file('/a'))]).timeout(const Duration(seconds: 5));
    expect(await two.first.readAsBytes(), song);
    expect(two.first.path, endsWith('.mp3'));
    expect((await SentStore.get(file('/a')).timeout(const Duration(seconds: 5))).path, two.first.path);
    expect(pc.asked, [0, 4000, 8000]);
  });

  test('a dropped line is told, and the next try brings it', () async {
    final pc = SentStore.from = _Pc(song)..stopAt = 4000;
    await expectLater(SentStore.get(file('/b')), throwsA(isA<ApiError>()));
    pc.stopAt = 1 << 30;
    expect(await (await SentStore.get(file('/b'))).length(), song.length);
  });
}
