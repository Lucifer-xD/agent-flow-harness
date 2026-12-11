// Out at work on a session: he counts as out while it runs and as back once it ends, and the task opens with its
// session (open it, or carry it on at another computer) without a layout error.
import 'package:afh_app/core/rafiq.dart';
import 'package:afh_app/core/store.dart';
import 'package:afh_app/screens/rafiq_day.dart';
import 'package:afh_app/ui/look.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  setUpAll(() async {
    SharedPreferences.setMockInitialValues({'installed': true});
    try {
      await Settings.i.load();
    } catch (_) {}
  });

  testWidgets('out at work, then the task with its session', (tester) async {
    final now = DateTime.now().millisecondsSinceEpoch;
    final job = {'id': 'ses_1', 'title': 'لاندنج بيدج المطعم', 'via': 'self', 'computer': 'self', 'name': 'here', 'sent': now - 95000, 'state': 'working'};
    Rafiq.i.view = {'jobs': [job]};
    expect(Rafiq.i.outJobs, hasLength(1));

    Rafiq.i.view = {'jobs': [{...job, 'state': 'done', 'ended': now, 'answer': 'خلصت الصفحة.', 'task': 'اعمل صفحة للمطعم.'}]};
    expect(Rafiq.i.outJobs, isEmpty);
    final p = Pal.pick();
    await tester.pumpWidget(MaterialApp(
      builder: (context, child) => Look(pal: p, child: Directionality(textDirection: TextDirection.rtl, child: child!)),
      home: Scaffold(body: Builder(builder: (context) => TextButton(onPressed: () => rafiqTask(context, 'ses_1'), child: const Text('open')))),
    ));
    await tester.tap(find.text('open'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    expect(tester.takeException(), isNull);
    expect(find.textContaining('لاندنج'), findsOneWidget);
    expect(find.textContaining('خلصت'), findsOneWidget);
    expect(find.byType(StateRing), findsWidgets);
  });
}
