// The thread as a log (3.6.0): what a reply's steps add up to, the icons, and the live events the phone now
// follows the way the Windows app does.
import 'package:afh_app/core/hub.dart';
import 'package:afh_app/core/relay.dart';
import 'package:afh_app/screens/steps.dart';
import 'package:afh_app/screens/turn.dart';
import 'package:afh_app/ui/fileicons.dart';
import 'package:afh_app/ui/convo.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

typedef J = Map<String, dynamic>;

J tool(String name, J input, {String status = 'completed', J? metadata, Object? error}) => {
  'type': 'tool',
  'id': '$name-${input.hashCode}',
  'name': name,
  'state': {'status': status, 'input': input, 'metadata': ?metadata, 'error': ?error},
};

void main() {
  test('a file and a command get the icon of what they are', () {
    expect(fileKind('src/cart/total.ts'), 'typescript');
    expect(fileKind('C:\\work\\app\\main.py'), 'python');
    expect(fileKind('Dockerfile'), 'docker');
    expect(fileKind('notes.unknownext'), isNot('typescript'));
    expect(commandKind('npm test -- cart'), 'npm');
    expect(commandKind('cd app && python -m pytest -q'), 'python');
    expect(commandKind('git status'), 'git');
  });

  test('an edit shows its patch even when the computer sent none', () {
    final p = tool('edit', {'path': 'a.txt', 'old_string': 'one\ntwo\nthree', 'new_string': 'one\n2\nthree'});
    final patches = toolPatches(p);
    expect(patches, hasLength(1));
    expect(patches.first['file'], 'a.txt');
    expect(countPatch('${patches.first['patch']}'), (1, 1));
    // a new file is all additions
    expect(countPatch('${toolPatches(tool('write', {'path': 'b.txt', 'content': 'x\ny'})).first['patch']}'), (2, 0));
    // a failed edit changed nothing
    expect(toolPatches(tool('edit', {'path': 'a.txt', 'old_string': 'a', 'new_string': 'b'}, status: 'error', error: 'no match')), isEmpty);
  });

  test('the bar sums a reply up the way the Windows app does', () {
    final sum = sumSteps([
      tool('read', {'path': 'a.ts'}),
      tool('read', {'path': 'a.ts'}), // the same file twice is one file
      tool('read', {'path': 'b.ts'}),
      tool('grep', {'pattern': 'x'}),
      tool('shell', {'command': 'npm test'}, status: 'error', error: 'exit 1', metadata: {'exit_code': 1}),
      tool('edit', {'path': 'a.ts', 'old_string': 'a', 'new_string': 'b'}),
      tool('todo', {'todos': []}), // planning is not work
    ]);
    expect(sum.steps, 7);
    expect(sum.failed, 1);
    final texts = sum.stats.map((x) => x.$2).toList();
    expect(texts, contains('Edited 1 file'));
    expect(texts, contains('Ran 1 command'));
    expect(texts, contains('Read 2 files'));
    expect(texts, contains('Searched once'));
    expect(texts.any((x) => x.contains('other')), isFalse);
  });

  test('the minute a step happened', () {
    expect(stepClock(0), '0:00');
    expect(stepClock(72400), '1:12');
    expect(stepClock(3725000), '1:02:05');
  });

  test('an error is told in plain words, and a stop is not an error', () {
    expect(ErrorCard.read('429 Too Many Requests').$1, 'Too many requests');
    expect(ErrorCard.read('HTTP 401 Unauthorized').$1, 'The provider rejected the sign-in');
    expect(ErrorCard.read('ECONNREFUSED 127.0.0.1:11434').$1, 'Couldn\'t reach the provider');
    expect(ErrorCard.read('something odd').$1, 'The run failed');
    expect(isStopError({'type': 'interrupted', 'message': ''}), isTrue);
    expect(isStopError('The run was aborted'), isTrue);
    expect(isStopError('429 Too Many Requests'), isFalse);
    expect(isStopError(null), isFalse);
  });

  group('live events', () {
    late ThreadStore s;
    setUp(() {
      final h = Hub(Computer('pc1', 'PC', true, DateTime.now(), '1.82.1'));
      s = h.thread('s1')
        ..loaded = true
        ..running = true
        ..msgs = [
          TMsg({'id': 'n1', 'type': 'user', 'text': 'use the other file', 'steer': true}),
        ];
    });

    test('a retry stays on the reply it happened in', () {
      s.on('session.retry.scheduled', {'sessionID': 's1', 'assistantMessageID': 'a1', 'attempt': 1, 'error': {'message': '529 overloaded'}});
      s.on('session.retry.scheduled', {'sessionID': 's1', 'assistantMessageID': 'a1', 'attempt': 1, 'error': {'message': '529 overloaded'}});
      final m = s.msgs.last;
      expect(m.type, 'assistant');
      expect(m.d['retries'], hasLength(1));
      expect(m.d['retrying'], isTrue);
      s.on('session.step.ended', {'sessionID': 's1', 'assistantMessageID': 'a1', 'tokens': {'input': 10, 'output': 4}, 'cost': 0.002});
      expect(m.d['retrying'], isFalse);
      expect((m.d['tokens'] as Map)['output'], 4);
      expect(m.d['cost'], 0.002);
      expect((m.d['time'] as Map)['completed'], isNotNull);
    });

    test('a stopped step is marked stopped, a failed one keeps its error', () {
      s.on('session.step.failed', {'sessionID': 's1', 'assistantMessageID': 'a1', 'error': {'type': 'interrupted', 'message': 'Interrupted'}});
      expect(s.msgs.last.d['stopped'], isTrue);
      expect(s.msgs.last.d['error'], isNull);
      s.on('session.step.failed', {'sessionID': 's1', 'assistantMessageID': 'a2', 'error': {'type': 'provider', 'message': '429 Too Many Requests'}});
      expect(s.msgs.last.d['error'], '429 Too Many Requests');
    });

    test('a note is marked read once the model has it', () {
      s.on('session.inbox.read', {'sessionID': 's1', 'inboxIDs': ['n1']});
      expect(s.msgs.first.d['read'], isTrue);
    });

    test('summing up older messages shows its progress', () {
      s.on('session.compaction.started', {'sessionID': 's1'});
      expect(s.compacting, isNotNull);
      s.on('session.compaction.progress', {'sessionID': 's1', 'done': 2, 'total': 5});
      expect(s.compacting!['done'], 2);
      expect(s.compacting!['total'], 5);
      s.on('session.execution.succeeded', {'sessionID': 's1'});
      expect(s.compacting, isNull);
    });

    test('a step keeps the moment it began', () {
      s.on('session.tool.input.started', {'sessionID': 's1', 'assistantMessageID': 'a1', 'id': 't1', 'name': 'shell'});
      final part = s.msgs.last.parts.last;
      expect(part['type'], 'tool');
      expect((part['time'] as Map)['created'], isA<int>());
    });
  });

  // The phone 3.6.0 bug: a tap that opened a reply's work sent the list to the first message of the thread.
  testWidgets('opening something keeps the place you were reading', (tester) async {
    final c = ScrollController();
    final tall = ValueNotifier(40.0);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ConvoScroll(
            controller: c,
            count: 30,
            builder: (i) => i == 25
                ? ValueListenableBuilder<double>(valueListenable: tall, builder: (_, h, _) => SizedBox(height: h, child: Text('card $i')))
                : SizedBox(height: 120, child: Text('message $i')),
          ),
        ),
      ),
    );
    c.jumpTo(300); // scrolled up a little, reading
    await tester.pump();
    final before = c.offset, top = c.position.maxScrollExtent;
    ConvoScroll.anchor();
    tall.value = 640; // the card opens: 600 more
    await tester.pump();
    expect(c.position.maxScrollExtent, closeTo(top + 600, 1));
    expect(c.offset, closeTo(before + 600, 1)); // what is above stays put, not the first message
    expect(c.offset, lessThan(c.position.maxScrollExtent - 100));
  });
}
