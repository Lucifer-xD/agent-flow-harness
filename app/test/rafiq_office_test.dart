// Design A ("The Office"): the strip while he is out at work, the marks in the chat and the card under his report
// draw without a layout error, and the strip goes away when the work ends.
import 'package:afh_app/core/rafiq.dart';
import 'package:afh_app/core/store.dart';
import 'package:afh_app/screens/rafiq_office.dart';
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

  Widget host(Widget child) => MaterialApp(
    home: Look(pal: Pal.pick(), child: Directionality(textDirection: TextDirection.rtl, child: Scaffold(body: Column(children: [child])))),
  );

  testWidgets('out at work: strip, marks and the session card', (tester) async {
    final now = DateTime.now().millisecondsSinceEpoch;
    final job = {'id': 'ses_1', 'title': 'لاندنج بيدج المطعم', 'via': 'self', 'computer': 'self', 'name': 'here', 'sent': now - 95000, 'state': 'working'};
    Rafiq.i.view = {'jobs': [job]};
    expect(Rafiq.i.outJobs, hasLength(1));
    await tester.pumpWidget(host(const WorkStrip()));
    await tester.pump(const Duration(milliseconds: 600));
    expect(find.textContaining('لاندنج'), findsOneWidget);
    expect(find.textContaining('01:3'), findsOneWidget); // a minute and a half out

    await tester.pumpWidget(host(Column(children: [
      const GapLine('خرج يشتغل · ١٠:٤٣', color: officeAmber),
      JobCard({...job, 'state': 'done', 'ended': now}, accent: const Color(0xFF3FCF8E)),
    ])));
    await tester.pump(const Duration(seconds: 1));
    expect(tester.takeException(), isNull);

    Rafiq.i.view = {'jobs': [{...job, 'state': 'done', 'ended': now}]};
    expect(Rafiq.i.outJobs, isEmpty);
    await tester.pumpWidget(host(const WorkStrip()));
    await tester.pump(const Duration(seconds: 1));
    expect(find.textContaining('لاندنج'), findsNothing);
  });
}
