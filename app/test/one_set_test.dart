// One set (core/sync.dart): the providers, their models and the model picked are the same on every device of
// the account. Here: what the phone does with the set's document (the locks are checked against the computer's
// own with tool/sync_check.dart).
import 'dart:convert';

import 'package:afh_app/core/ai.dart';
import 'package:afh_app/core/store.dart';
import 'package:afh_app/core/sync.dart';
import 'package:afh_app/core/tools.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

typedef J = Map<String, dynamic>;

J openai({int rev = 100, bool enabled = true, List<String> hidden = const ['gpt-b']}) => {
  'rev': rev,
  'by': 'PC',
  'entry': {
    'id': 'openai',
    'name': 'OpenAI',
    'kind': 'openai',
    'base_url': 'https://api.openai.com/v1',
    'catalog': 'openai',
    'enabled': enabled,
    'accounts': [
      {'id': 'a1', 'api_key': 'sk-one'},
      {'id': 'a2', 'api_key': 'sk-two', 'enabled': false, 'label': 'Work'},
    ],
    'fetched': [
      {'id': 'gpt-a', 'name': 'GPT A'},
      {'id': 'gpt-b', 'name': 'GPT B'},
    ],
    'hidden': hidden,
    'extra': {'from': 'the computer'},
  },
};

J set([J? providers, J? choices]) => {'v': 1, 'providers': providers ?? <String, dynamic>{}, 'choices': choices ?? <String, dynamic>{}};

void main() {
  final s = Settings.i;

  setUp(() async {
    SharedPreferences.setMockInitialValues({'installed': true});
    FlutterSecureStorage.setMockInitialValues({});
    await s.load();
    for (final id in ['openai', 'kilo', 'chatgpt-plan']) {
      await s.removeAccounts(id);
      await s.setShared(id, null);
      await s.setModelsOff(id, {});
    }
    providers = [
      Provider(id: 'openai', name: 'OpenAI', wire: Wire.openai, base: 'https://api.openai.com/v1'),
      Provider(id: 'kilo', name: 'Kilo Gateway', wire: Wire.openai, base: 'https://example.invalid', free: true, noKey: true),
      Provider(id: 'chatgpt-plan', name: 'ChatGPT plan', wire: Wire.openai, base: 'https://example.invalid', login: 'chatgpt-plan', loginOnly: true),
    ];
  });

  test('the locks open what they lock, and nothing else does', () {
    final key = setRandom(32), other = setRandom(32);
    final blob = sealSet((key, jsonEncode({'v': 1, 'name': 'مجموعة ✓'})));
    expect(jsonDecode(openSet((key, blob)))['name'], 'مجموعة ✓');
    expect(() => openSet((other, blob)), throwsA(anything));
    expect(blob.contains('مجموعة'), isFalse);
    expect(setKeyId(key).length, 32);
    expect(setKeyId(key) == setKeyId(other), isFalse);
  });

  test('what a computer has comes to the phone as it is: accounts, the ones off, hidden models, switched off', () async {
    final doc = set({'openai': openai()}, {
      'defaultModel': {
        'rev': 50,
        'by': 'PC',
        'value': {'providerID': 'openai', 'id': 'gpt-a'},
      },
    });
    final seen = <String, dynamic>{};
    expect(await mergeSet(doc, seen, 'Phone'), isFalse); // nothing of the phone's to say
    final p = providerById('openai');
    expect(p.ready && p.on, isTrue);
    expect([for (final a in s.accounts['openai']!) a['api_key']], ['sk-one', 'sk-two']);
    expect(s.accounts['openai']![1]['enabled'], false);
    expect(s.models['openai'], containsAll(['gpt-a', 'gpt-b']));
    expect(s.modelsOff['openai'], {'gpt-b'});
    expect(seen['openai']['here'], true);

    // a second look: nothing changed anywhere, nothing is sent
    expect(await mergeSet(doc, seen, 'Phone'), isFalse);
    expect(doc['providers']['openai']['rev'], 100);

    // what the computer knows and the phone has no use for is kept for it
    expect(entryFor(p)['extra']['from'], 'the computer');
    expect(entryFor(p).containsKey('api_key'), isFalse);
  });

  test('a change on the phone goes up; a later change there comes down', () async {
    final doc = set({'openai': openai()});
    final seen = <String, dynamic>{};
    await mergeSet(doc, seen, 'Phone');

    s.put('prov.off', ['openai']); // switched off here
    expect(await mergeSet(doc, seen, 'Phone'), isTrue);
    final up = doc['providers']['openai'] as Map;
    expect(up['entry']['enabled'], false);
    expect(up['rev'] > 100 && up['by'] == 'Phone', isTrue);
    expect([for (final a in up['entry']['accounts'] as List) a['api_key']], ['sk-one', 'sk-two']);

    // the computer switches it on again and hides the other model
    doc['providers']['openai'] = openai(rev: (up['rev'] as int) + 5, hidden: ['gpt-a']);
    expect(await mergeSet(doc, seen, 'Phone'), isFalse);
    expect(providerById('openai').on, isTrue);
    expect(s.modelsOff['openai'], {'gpt-a'});
  });

  test('removed by the user: it goes from the set. Only lost: it comes back', () async {
    final doc = set({'openai': openai()});
    final seen = <String, dynamic>{};
    await mergeSet(doc, seen, 'Phone');

    await s.removeAccounts('openai'); // lost (a restore, a wiped keychain): nobody removed it
    expect(providerById('openai').ready, isFalse);
    expect(await mergeSet(doc, seen, 'Phone'), isFalse);
    expect(providerById('openai').ready, isTrue);
    expect(doc['providers']['openai']['gone'], isNull);

    await s.removeAccounts('openai'); // the user disconnects it on this phone
    s.put('set.gone', ['openai'], quiet: true);
    expect(await mergeSet(doc, seen, 'Phone'), isTrue);
    expect(doc['providers']['openai']['gone'], true);
    expect(s.strings('set.gone'), isEmpty);
    expect(await mergeSet(doc, seen, 'Phone'), isFalse); // and it stays gone
    expect(providerById('openai').ready, isFalse);

    // removed on a computer: it goes from the phone
    final doc2 = set({'openai': openai()});
    final seen2 = <String, dynamic>{};
    await mergeSet(doc2, seen2, 'Phone');
    doc2['providers']['openai'] = {'rev': 999999999999999, 'by': 'PC', 'gone': true};
    await mergeSet(doc2, seen2, 'Phone');
    expect(providerById('openai').ready, isFalse);
  });

  test('both had it before they met: every account of both stays', () async {
    await s.addAccounts('openai', [
      {'api_key': 'sk-phone'},
    ]);
    final doc = set({'openai': openai()});
    final seen = <String, dynamic>{};
    expect(await mergeSet(doc, seen, 'Phone'), isTrue);
    final keys = [for (final a in s.accounts['openai']!) a['api_key']];
    expect(keys, containsAll(['sk-one', 'sk-two', 'sk-phone']));
    expect([for (final a in doc['providers']['openai']['entry']['accounts'] as List) a['api_key']], containsAll(['sk-one', 'sk-two', 'sk-phone']));
  });

  test('the free models are one set too, and the plan sign-in stays on its device', () async {
    s.put('free.on', ['kilo'], quiet: true);
    await s.addAccounts('chatgpt-plan', [
      {'auth': {'type': 'chatgpt-plan', 'refresh': 'r1', 'account': 'me'}},
    ]);
    final doc = set();
    final seen = <String, dynamic>{};
    expect(await mergeSet(doc, seen, 'Phone'), isTrue);
    expect((doc['providers'] as Map).keys, ['kilo']);
    expect(doc['providers']['kilo']['entry']['accounts'], isEmpty);
    expect(jsonEncode(doc).contains('r1'), isFalse);

    // on another phone of the account they switch on by themselves
    s.put('free.on', <String>[], quiet: true);
    final seen2 = <String, dynamic>{};
    await mergeSet(doc, seen2, 'Other phone');
    expect(s.strings('free.on'), ['kilo']);
  });

  test('the model picked is one: the set\'s comes here, a pick here goes up', () async {
    final doc = set({'openai': openai()}, {
      'defaultModel': {
        'rev': 50,
        'by': 'PC',
        'value': {'providerID': 'openai', 'id': 'gpt-a', 'variant': 'high'},
      },
    });
    final seen = <String, dynamic>{};
    await mergeSet(doc, seen, 'Phone');
    expect(s.lastModel, 'openai/gpt-a');
    expect(await mergeSet(doc, seen, 'Phone'), isFalse);
    expect(doc['choices']['defaultModel']['value']['variant'], 'high'); // the computer's effort is not lost

    s.lastModel = 'openai/gpt-b';
    expect(await mergeSet(doc, seen, 'Phone'), isTrue);
    expect(doc['choices']['defaultModel']['value'], {'providerID': 'openai', 'id': 'gpt-b'});
    expect(doc['choices']['defaultModel']['rev'] > 50, isTrue);

    // a model of a provider this phone does not have is not picked here
    doc['choices']['defaultModel'] = {
      'rev': (doc['choices']['defaultModel']['rev'] as int) + 9,
      'by': 'PC',
      'value': {'providerID': 'ollama', 'id': 'llama3'},
    };
    expect(await mergeSet(doc, seen, 'Phone'), isFalse);
    expect(s.lastModel, 'openai/gpt-b');
  });

  test('the language, About you and what was remembered are one too (1.74)', () async {
    // what a computer says comes here: the language, and what the user wrote about themselves there
    final doc = set(null, {
      'language': {'rev': 100, 'by': 'PC', 'value': 'ar'},
      'personalization': {
        'rev': 100,
        'by': 'PC',
        'value': {'enabled': true, 'name': 'Sam', 'about': 'I build boats', 'instructions': 'Short answers.'},
      },
    });
    final seen = <String, dynamic>{};
    expect(await mergeSet(doc, seen, 'Phone'), isFalse); // nothing of the phone's own to say yet
    expect(s.language, 'ar');
    expect(s.about['about'], 'I build boats');
    expect((doc['choices'] as Map).containsKey('memory'), isFalse); // an empty list says nothing
    // the chats on this phone know it
    expect(toolContext(), contains("The user's name is Sam"));
    expect(toolContext(), contains('Short answers.'));
    // a thing remembered here goes up, once
    s.memory = ['Likes tea'];
    expect(await mergeSet(doc, seen, 'Phone'), isTrue);
    expect(((doc['choices'] as Map)['memory'] as Map)['value'], ['Likes tea']);
    expect(await mergeSet(doc, seen, 'Phone'), isFalse);
    // a later change on another phone comes down; the language picked here goes up
    final mem = (doc['choices'] as Map)['memory'] as Map;
    (doc['choices'] as Map)['memory'] = {'rev': (mem['rev'] as int) + 5, 'by': 'Tablet', 'value': ['Likes tea', 'Allergic to nuts']};
    s.put('language', 'en');
    expect(await mergeSet(doc, seen, 'Phone'), isTrue);
    expect(s.memory, ['Likes tea', 'Allergic to nuts']);
    expect(((doc['choices'] as Map)['language'] as Map)['value'], 'en');
    // a phone that follows its system never tells the others which language to speak
    s.put('language', 'system');
    final before = jsonEncode((doc['choices'] as Map)['language']);
    await mergeSet(doc, seen, 'Phone');
    expect(jsonEncode((doc['choices'] as Map)['language']), before);
  });
}
