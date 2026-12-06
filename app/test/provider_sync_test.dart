// One set of providers for the phone and Rafiq's machine: what the user removed on the phone goes from there
// too (not the ChatGPT plan, that machine's own sign-in), and the free models (no key) are on in both or in neither.
import 'package:afh_app/core/ai.dart';
import 'package:afh_app/core/provshare.dart';
import 'package:afh_app/core/relay.dart';
import 'package:afh_app/core/store.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _FakePc extends Pc {
  _FakePc(this.there) : super(Computer('line:test', 'Rafiq', true, null, '1.63.0'));
  final List<Map<String, dynamic>> there;
  final calls = <String>[];

  @override
  Future<dynamic> call(String method, String path, {Object? body, Duration timeout = const Duration(seconds: 40)}) async {
    calls.add('$method $path${body is Map && body.isNotEmpty ? ' $body' : ''}');
    if (method == 'GET' && path == '/api/providers') return {'configured': there};
    if (method == 'DELETE') {
      there.removeWhere((x) => '/api/providers/${x['id']}' == path);
      return {'ok': true};
    }
    if (method == 'POST' && path == '/api/providers') {
      there.add({'id': (body as Map)['catalog'], 'enabled': true});
      return {'ok': true};
    }
    throw StateError('unexpected $method $path');
  }
}

void main() {
  setUpAll(() async {
    SharedPreferences.setMockInitialValues({'installed': true});
    try {
      await Settings.i.load();
    } catch (_) {} // the keychain is not there in a test; the settings themselves are
    providers = [
      Provider(id: 'kilo', name: 'Kilo Gateway', wire: Wire.openai, base: 'https://example.invalid', free: true, noKey: true),
      Provider(id: 'gemini-chat', name: 'Gemini (web)', wire: Wire.geminiWeb, base: 'https://example.invalid', login: 'gemini-web', loginOnly: true),
    ];
  });

  test('removed on the phone: removed from Rafiq too; its free models come here', () async {
    final s = Settings.i;
    s.put('free.on', <String>[], quiet: true);
    s.put('sync.gone', ['gemini-chat', 'chatgpt-plan'], quiet: true);
    final pc = _FakePc([
      {'id': 'gemini-chat', 'signedIn': true, 'accounts': []},
      {'id': 'chatgpt-plan', 'signedIn': true, 'accounts': []},
      {'id': 'kilo', 'enabled': true},
    ]);
    final out = await syncProviders(pc);
    expect(pc.calls, contains('DELETE /api/providers/gemini-chat'));
    expect(pc.calls.where((c) => c.contains('chatgpt-plan')), isEmpty);
    expect(pc.there.map((x) => x['id']), ['chatgpt-plan', 'kilo']);
    expect(s.strings('free.on'), ['kilo']);
    expect(out.removed, 1);
  });

  test('free models on here go there; removed here, they go from there', () async {
    final s = Settings.i;
    s.put('free.on', ['kilo'], quiet: true);
    s.put('sync.gone', <String>[], quiet: true);
    final pc = _FakePc([]);
    await syncProviders(pc);
    expect(pc.calls, contains('POST /api/providers {catalog: kilo}'));

    s.put('free.on', <String>[], quiet: true);
    s.put('sync.gone', ['kilo'], quiet: true);
    await syncProviders(pc);
    expect(pc.there, isEmpty);
    expect(s.strings('free.on'), isEmpty);
  });
}
