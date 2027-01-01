// Pictures of the real screens with demo data, in Arabic, dark and light: what AFH One looks like on the phone.
// They always lay out without an error; AFH_SHOTS=<folder> also saves each as a PNG to compare with the design.
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:lucide_icons_flutter/lucide_icons.dart';
import 'package:afh_app/core/ai.dart';
import 'package:afh_app/core/hub.dart';
import 'package:afh_app/core/l10n.dart';
import 'package:afh_app/core/rafiq.dart';
import 'package:afh_app/core/relay.dart';
import 'package:afh_app/core/store.dart';
import 'package:afh_app/core/sync.dart';
import 'package:afh_app/core/vault_kinds.dart';
import 'package:afh_app/screens/account.dart';
import 'package:afh_app/screens/asks.dart' show DesignView;
import 'package:afh_app/screens/assistants.dart';
import 'package:afh_app/screens/chat.dart';
import 'package:afh_app/screens/claude_setup.dart';
import 'package:afh_app/screens/welcome.dart';
import 'package:afh_app/screens/talk.dart';
import 'package:afh_app/screens/search.dart';
import 'package:afh_app/screens/rafiq_call.dart';
import 'package:afh_app/screens/providers.dart';
import 'package:afh_app/screens/lists.dart';
import 'package:afh_app/screens/new_work.dart';
import 'package:afh_app/screens/files.dart';
import 'package:afh_app/screens/computer.dart';
import 'package:afh_app/screens/compose.dart';
import 'package:afh_app/screens/home.dart';
import 'package:afh_app/screens/pick.dart';
import 'package:afh_app/screens/rafiq.dart';
import 'package:afh_app/screens/rafiq_pages.dart' show AppAddressSheet;
import 'package:afh_app/screens/rafiq_vault.dart';
import 'package:afh_app/screens/shell.dart';
import 'package:afh_app/screens/steps.dart';
import 'package:afh_app/screens/thread.dart';
import 'package:afh_app/screens/thread_more.dart';
import 'package:afh_app/screens/vault_sheet.dart';
import 'package:afh_app/ui/badge.dart' show loadLogos;
import 'package:afh_app/ui/convo.dart';
import 'package:afh_app/screens/you.dart';
import 'package:afh_app/ui/kit.dart' show LucideIcons, sheet;
import 'package:afh_app/ui/look.dart';
import 'package:afh_app/ui/next.dart' show sceneDepth;
import 'package:afh_app/ui/rafiq_face.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'shots_en.dart';

Future<void> _font(String family, List<String> files) async {
  final l = FontLoader(family);
  for (final f in files) {
    l.addFont(Future.value(ByteData.sublistView(File(f).readAsBytesSync())));
  }
  await l.load();
}

final _out = Platform.environment['AFH_SHOTS'] ?? '';

/// AFH_SHOT_LANG=en takes the same pictures in English, for the website: the app's own words in English,
/// the page set from the left, and the demo words through [shotsEn].
final _en = Platform.environment['AFH_SHOT_LANG'] == 'en';
String x(String s) => _en ? (shotsEn[s] ?? s) : s;

/// One screen on a phone-sized canvas, saved as `name-mode.png`.
/// A computer that answers the thread's two extra pages from here.
class _MorePc extends Pc {
  _MorePc(super.computer);
  @override
  Future<dynamic> call(String method, String path, {Object? body, Duration timeout = const Duration(seconds: 40)}) async {
    if (path.endsWith('/harness')) {
      return {
        'agent': 'build',
        'model': {'id': 'gpt-5.6-sol', 'providerID': 'chatgpt'},
        'systemPrompt': 'You are AFH, a coding agent working in the user\'s project.\n\n<work>\nRead before you edit. Run the tests after a change.\n</work>',
        'globalInstructions': 'Keep commits small.',
        'projectInstructions': '# Shop\nTests: npm test',
        'memory': '- The coupon code lives in src/cart/coupon.ts',
        'personalization': '',
        'systemMessages': [],
        'permissions': [],
        'tools': ['read', 'edit', 'write', 'shell', 'grep', 'glob', 'websearch', 'todo', 'subagent'],
      };
    }
    if (path.endsWith('/context')) {
      final now = DateTime.now().millisecondsSinceEpoch;
      return [
        {'id': 'u0', 'type': 'user', 'text': x('اعمل صفحة السلة.'), 'time': {'created': now - 900000}},
        {'id': 'c1', 'type': 'compaction', 'text': x('اتبنت صفحة السلة وحساب الإجمالي. فاضل الخصم.'), 'metadata': {'compacted': 1}},
        {'id': 'u1', 'type': 'user', 'text': x('السلة بتحسب الخصم مرتين لما أضيف كوبون. صلّحها وشغّل الاختبارات.')},
        {
          'id': 'a1',
          'type': 'assistant',
          'model': {'id': 'gpt-5.6-sol', 'providerID': 'chatgpt'},
          'content': [
            {'type': 'text', 'text': x('هقرا كود السلة الأول وأشوف الخصم بيتحسب فين.')},
            {'type': 'tool', 'name': 'read', 'state': {'status': 'completed', 'input': {'path': 'src/cart/total.ts'}}},
            {'type': 'tool', 'name': 'shell', 'state': {'status': 'completed', 'input': {'command': 'npm test -- cart'}}},
            {'type': 'text', 'text': x('صلّحتها: الكوبون كان بيتطبق في مكانين.')},
          ],
        },
        {'id': 'u2', 'type': 'user', 'text': x('تمام، اعمل كوميت.')},
      ];
    }
    return <String, dynamic>{};
  }
}

/// A computer that has one thread the real engine made.
class _RealPc extends Pc {
  _RealPc(super.computer, this.session, this.messages);
  final J session;
  final List<J> messages;
  @override
  Future<dynamic> call(String method, String path, {Object? body, Duration timeout = const Duration(seconds: 40)}) async =>
      path.endsWith('/messages') ? messages : (path.endsWith('/${session['id']}') ? session : (path.contains('/api/sessions') && !path.contains(session['id'] as String) ? [session] : <String, dynamic>{}));
}

Hub _moreHub() {
  final pc = Computer('pc1', x('لابتوب الشغل'), true, DateTime.now(), '1.82.1');
  final h = Hub(pc, pc: _MorePc(pc))
    ..state = 'live'
    ..loaded = true
    ..sessions = [
      {'id': 's2', 'model': {'id': 'gpt-5.6-sol', 'providerID': 'chatgpt'}, 'title': x('إصلاح سلة المشتريات'), 'location': {'directory': 'C:/projects/shop'}},
    ];
  h.thread('s2').loaded = true;
  return h;
}

/// The thread's reply, finished: the last edit landed, the tests pass, the answer is written.
void _finish(Hub h) {
  final now = DateTime.now().millisecondsSinceEpoch;
  final s = h.thread('s2')..running = false;
  final m = s.msgs.last..live = false;
  m.d['time'] = {...asMap(m.d['time']), 'completed': now - 4000};
  final last = m.parts.last;
  last['time'] = {'created': now - 176000};
  last['state'] = {'status': 'completed', 'input': {'path': 'src/cart/checkout.ts'}, 'metadata': {'path': 'src/cart/checkout.ts', 'diff': '@@ -20,4 +20,3 @@\n const items = cart.items;\n-const due = applyCoupon(total(items, code), code);\n+const due = total(items, code);\n'}};
  m.parts.addAll([
    {'type': 'tool', 'id': 't7', 'name': 'shell', 'time': {'created': now - 150000}, 'state': {'status': 'completed', 'input': {'command': 'npm test -- cart'}, 'metadata': {'exit_code': 0, 'duration_ms': 3100}, 'content': [{'type': 'text', 'text': 'PASS test/cart.test.ts\nTests: 12 passed'}]}},
    {'type': 'text', 'ordinal': 2, 'text': x('صلّحتها: الكوبون كان بيتطبق في مكانين. دلوقتي بيتطبق مرة واحدة، والاختبارات كلها نجحت.')},
  ]);
}

Future<void> shot(WidgetTester tester, String name, Widget Function() screen, {double height = 844, bool pushed = false, bool ltr = false, Future<void> Function()? then}) async {
  debugDisableShadows = false;
  for (final mode in ['dark', 'light']) {
    Settings.i.put('look.mode', mode, quiet: true);
    final p = Pal.pick();
    final key = GlobalKey();
    tester.view.physicalSize = Size(390 * 2, height * 2);
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        key: ValueKey('$name-$mode'),
        debugShowCheckedModeBanner: false,
        theme: themeData(p),
        // what the app puts over every page (its colours, its direction) also covers the sheets opened from one
        builder: (context, child) => Look(
          pal: p,
          child: Directionality(
            textDirection: ltr || _en ? TextDirection.ltr : TextDirection.rtl,
            child: MediaQuery(
              data: const MediaQueryData(size: Size(390, 844), padding: EdgeInsets.only(top: 54, bottom: 20), devicePixelRatio: 2),
              child: RepaintBoundary(key: key, child: child!),
            ),
          ),
        ),
        home: pushed ? _Opener((c) => Navigator.of(c).push(MaterialPageRoute<void>(builder: (_) => screen()))) : Builder(builder: (_) => screen()),
      ),
    );
    for (var i = 0; i < 14; i++) {
      await tester.pump(const Duration(milliseconds: 150)); // let what rises in settle
      if (i == 3) Rafiq.i.still(); // nothing to reach in a test: its error line goes
    }
    if (then != null) {
      await then(); // a touch on the page before its picture
      for (var i = 0; i < 8; i++) {
        await tester.pump(const Duration(milliseconds: 150));
      }
    }
    final wrong = tester.takeException();
    expect(wrong, isNull, reason: '$name in $mode: ${'$wrong'.split('\n').take(6).join(' / ')}');
    if (_out.isNotEmpty) {
      await tester.runAsync(() async {
        final image = await (key.currentContext!.findRenderObject()! as RenderRepaintBoundary).toImage(pixelRatio: 2);
        final png = await image.toByteData(format: ui.ImageByteFormat.png);
        File('$_out/$name-$mode.png').writeAsBytesSync(png!.buffer.asUint8List());
        final small = await (await (key.currentContext!.findRenderObject()! as RenderRepaintBoundary).toImage()).toByteData(format: ui.ImageByteFormat.png);
        Directory('$_out/s').createSync();
        File('$_out/s/$name-$mode.png').writeAsBytesSync(small!.buffer.asUint8List());
      });
    }
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
    Rafiq.i.still();
    await tester.pump(const Duration(seconds: 30)); // one-shot timers a page left behind
    Rafiq.i.still();
  }
  debugDisableShadows = true;
}

/// A computer with a thread that is working and one that waits for an answer, and Rafiq on a server.
void seed() {
  final now = DateTime.now().millisecondsSinceEpoch;
  final pc = Computer('pc1', x('لابتوب الشغل'), true, DateTime.now(), '1.65.0');
  final srv = Computer('srv', x('سيرفر البيت'), true, DateTime.now(), '1.65.0');
  final old = Computer('pc2', x('كمبيوتر المكتب'), false, DateTime.now().subtract(const Duration(hours: 3)), '1.64.0');
  Settings.i.relayToken = 'demo';
  Account.i.computers = [pc, srv, old];
  final h = Hub(pc)
    ..settings = {'projects': ['C:/projects/shop', 'C:/projects/restaurant', 'C:/projects/afh-site', 'C:/projects/notes-app']}
    ..state = 'live'
    ..loaded = true
    ..sessions = [
      {'id': 's1', 'model': {'id': 'gpt-5.6-sol', 'providerID': 'chatgpt'}, 'title': x('لاندنج بيدج المطعم'), 'location': {'directory': 'C:/projects/restaurant'}, 'running': true, 'waiting': true, 'time': {'updated': now, 'created': now - 760000}},
      {'id': 's2', 'model': {'id': 'gpt-5.6-sol', 'providerID': 'chatgpt'}, 'title': x('إصلاح سلة المشتريات'), 'location': {'directory': 'C:/projects/shop'}, 'running': true, 'time': {'updated': now - 4000, 'created': now - 300000}},
      {'id': 's3', 'model': {'id': 'gpt-5.6-sol', 'providerID': 'chatgpt'}, 'title': x('صفحة الأسعار'), 'location': {'directory': 'C:/projects/shop'}, 'time': {'updated': now - 3600000, 'created': now - 7200000}},
    ];
  h.now['s2'] = x('بيعدّل ٣ ملفات');
  h.since['s2'] = now - 96000; // running for a minute and a half: its row shows the clock
  h.asks['a1'] = Ask(h, {'id': 'a1', 'sessionID': 's1', 'action': 'shell', 'title': 'Run the build', 'metadata': {'command': 'npm run build'}, 'resources': ['npm run build']});
  Hubs.i.all
    ..clear()
    ..['pc1'] = h
    ..['srv'] = (Hub(srv)..state = 'live'..loaded = true);
  final at = DateTime.now();
  Chats.i.all
    ..clear()
    ..addAll([
      Chat(id: 'c1', title: x('خطة رحلة إسكندرية'), provider: 'chatgpt', model: 'gpt-5.6-sol', updated: at.subtract(const Duration(minutes: 1)), messages: [
        Msg(role: 'user', text: x('عايز خطة يومين في إسكندرية لأسرة من أربعة.'), at: at.subtract(const Duration(minutes: 6))),
        Msg(role: 'assistant', model: 'gpt-5.6-sol', at: at.subtract(const Duration(minutes: 5)), tookMs: 4200, text: x('تمام، دي خطة خفيفة ومناسبة للأطفال:\n\n**اليوم الأول**\n- الصبح: قلعة قايتباي والمشي على الكورنيش.\n- الغدا: سمك في بحري.\n- العصر: مكتبة الإسكندرية والقبة السماوية.\n\n**اليوم التاني**\n- الصبح: حدائق المنتزه.\n- بعد الضهر: ستانلي والقهوة على البحر.')),
        Msg(role: 'user', text: x('والميزانية تقريباً؟'), at: at.subtract(const Duration(minutes: 2))),
        Msg(role: 'assistant', model: 'gpt-5.6-sol', at: at.subtract(const Duration(minutes: 1)), tookMs: 2100, text: x('حوالي **٤٥٠٠ جنيه** شاملة الأكل والتذاكر والمواصلات جوه البلد، من غير الفندق.')),
      ]),
      Chat(id: 'c2', title: x('إيميل اعتذار للعميل'), provider: 'chatgpt', model: 'gpt-5.6-sol', pinned: true, updated: at.subtract(const Duration(hours: 3)), messages: [Msg(role: 'user', text: x('اكتبلي إيميل اعتذار مهذب عن التأخير.')), Msg(role: 'assistant', text: x('أكيد، اتفضل صيغة قصيرة ومحترمة.'))]),
      Chat(id: 'c3', title: x('شرح الفايدة المركبة'), provider: 'google', model: 'gemini-4-flash', updated: at.subtract(const Duration(days: 1)), messages: [Msg(role: 'user', text: x('اشرحلي الفايدة المركبة ببساطة.')), Msg(role: 'assistant', text: x('تخيل إن فلوسك بتجيب فلوس.'))]),
      Chat(id: 'c4', title: x('أسماء لمحل قهوة'), provider: 'chatgpt', model: 'gpt-5.6-instant', updated: at.subtract(const Duration(days: 4)), messages: [Msg(role: 'user', text: x('اقترح ١٠ أسماء.')), Msg(role: 'assistant', text: x('بُن وبَس، فنجان…'))]),
    ]);
  h.thread('s2')
    ..loaded = true
    ..running = true
    ..startedAt = DateTime.now().subtract(const Duration(minutes: 4, seconds: 12))
    ..todos = [
      {'content': x('اقرا كود السلة'), 'status': 'completed'},
      {'content': x('صلّح حساب الخصم'), 'status': 'in_progress'},
      {'content': x('شغّل الاختبارات'), 'status': 'pending'},
    ]
    ..diff = [
      {'file': 'src/cart/checkout.ts', 'additions': 4, 'deletions': 9, 'status': 'modified'},
      {'file': 'src/cart/total.ts', 'additions': 12, 'deletions': 3, 'status': 'modified'},
      {'file': 'test/cart.test.ts', 'additions': 31, 'deletions': 0, 'status': 'added'},
    ]
    ..msgs = [
      TMsg({'id': 'u1', 'type': 'user', 'text': x('السلة بتحسب الخصم مرتين لما أضيف كوبون. صلّحها وشغّل الاختبارات.'), 'time': {'created': now - 260000}}),
      TMsg({
        'id': 'a1',
        'type': 'assistant',
        'model': {'id': 'gpt-5.6-sol', 'providerID': 'chatgpt'},
        'time': {'created': now - 250000},
        'tokens': {'input': 48200, 'output': 3100, 'cache': {'read': 121000}},
        'content': <J>[
          {'type': 'reasoning', 'id': 'r1', 'took': 4200, 'time': {'created': now - 252000}, 'text': x('الخصم بيتطبق مرتين، يبقى غالباً فيه مكانين بينادوا نفس الدالة.')},
          {'type': 'text', 'ordinal': 0, 'text': x('هقرا كود السلة الأول وأشوف الخصم بيتحسب فين.')},
          {'type': 'tool', 'id': 't1', 'name': 'read', 'time': {'created': now - 246000}, 'state': {'status': 'completed', 'input': {'path': 'src/cart/total.ts'}, 'title': 'src/cart/total.ts', 'metadata': {'duration_ms': 140, 'total_lines': 48}, 'content': [{'type': 'text', 'text': 'import { applyCoupon } from "./coupon";\n\nexport function total(items: Item[], code?: string) {\n  const sub = sum(items);\n  const once = applyCoupon(sub, code);\n  return applyCoupon(once, code);\n}'}]}},
          {'type': 'tool', 'id': 't2', 'name': 'grep', 'time': {'created': now - 241000}, 'state': {'status': 'completed', 'input': {'pattern': 'applyCoupon'}, 'title': 'applyCoupon', 'metadata': {'duration_ms': 310}, 'content': [{'type': 'text', 'text': 'src/cart/total.ts:5:  const once = applyCoupon(sub, code);\nsrc/cart/total.ts:6:  return applyCoupon(once, code);\nsrc/cart/checkout.ts:22:  const due = applyCoupon(total(items, code), code);'}]}},
          {'type': 'tool', 'id': 't6', 'name': 'websearch', 'time': {'created': now - 236000}, 'state': {'status': 'completed', 'input': {'query': 'stacking discount codes rounding'}, 'metadata': {'duration_ms': 1900}}},
          {'type': 'text', 'ordinal': 1, 'text': x('لقيتها: `applyCoupon` بتتنادى في `total.ts` وكمان في `checkout.ts`. هشيل النداء التاني.')},
          {'type': 'tool', 'id': 't4', 'name': 'shell', 'time': {'created': now - 221000}, 'state': {'status': 'error', 'input': {'command': 'npm test -- cart'}, 'error': 'exit 1', 'metadata': {'exit_code': 1, 'duration_ms': 3400}, 'content': [{'type': 'text', 'text': 'FAIL test/cart.test.ts\n  coupon is applied once\n  Expected: 90  Received: 81\nTests: 1 failed, 11 passed'}]}},
          {'type': 'tool', 'id': 't5', 'name': 'edit', 'time': {'created': now - 198000}, 'state': {'status': 'completed', 'input': {'path': 'src/cart/total.ts'}, 'metadata': {'path': 'src/cart/total.ts', 'diff': '@@ -10,4 +10,3 @@\n const sub = sum(items);\n-const once = applyCoupon(sub, code);\n-return applyCoupon(once, code);\n+return applyCoupon(sub, code);\n'}}},
          {'type': 'tool', 'id': 't3', 'name': 'edit', 'time': {'created': now - 12000}, 'state': {'status': 'running', 'input': {'path': 'src/cart/checkout.ts'}, 'title': 'src/cart/checkout.ts'}},
        ],
      })..live = true,
    ];
  Rafiq.i
    ..host = srv
    ..loaded = true
    ..said = x('خلّصت تقرير المبيعات، تحب أبعته؟')
    ..view = {
      'profile': {'name': x('رفيق')},
      'state': 'idle',
      'messages': [
        {'id': 'm1', 'role': 'user', 'text': x('ابعتلي تقرير مبيعات الأسبوع وقارنه باللي قبله.'), 'at': now - 420000, 'seen': now - 418000},
        {'id': 'm2', 'role': 'agent', 'text': x('خلّصت ✅ المبيعات **زادت ١٢٪** عن الأسبوع اللي فات. أكتر حاجة اتباعت: المشويات. تحب أبعته على الإيميل؟'), 'at': now - 60000, 'steps': [x('فتح الشيت'), x('قرا مبيعات الأسبوع'), x('قارن بالأسبوع اللي فات')], 'chips': [x('ابعته'), x('ورّيني الأول'), x('لأ')], if (!_en) 'felt': '👍'},
      ],
      'routines': [
        {'id': 'r1', 'title': x('ملخص الإيميل'), 'prompt': x('كل يوم ٨ الصبح قولّي أهم الإيميلات'), 'when': 'daily 08:00', 'enabled': true, 'next': now + 3600000},
        {'id': 'r2', 'title': x('تقرير المبيعات'), 'prompt': x('كل أحد ابعتلي تقرير الأسبوع'), 'when': 'weekly sun 10:00', 'enabled': true, 'next': now + 86400000},
      ],
      'memory': [
        x('About: مبرمج بالليل وعنده محل قهوة اسمه زيتون في المعادي'),
        x('Preference: بيحب الرد قصير ومباشر'),
        x('Person: كريم شريكه في المحل وماسك الحسابات'),
        x('Project: Zeitoun: صفحة واحدة بالعربي للمحل، من غير دفع أونلاين'),
        x('Decision (2026-12-07): الطلبات على واتساب بس عشان المحل صغير'),
        x('Routine: التقرير الأسبوعي يوم الأحد'),
      ],
      'memoryMax': 200,
      'projects': [
        {'name': 'Zeitoun', 'computer': x('الكمبيوتر'), 'here': false, 'where': 'C:/projects/Zeitoun', 'sessions': 2, 'id': 's1', 'title': x('صفحة المنيو'), 'state': 'done', 'at': now - 3600000},
      ],
      'desk': {'computers': [{'id': 'pc1', 'name': x('لابتوب الشغل'), 'online': true}, {'id': 'srv', 'name': x('سيرفر البيت'), 'online': true}], 'tasks': []},
      'abilities': {'model': {'name': 'GPT-5.6 Sol', 'provider': 'chatgpt', 'id': 'gpt-5.6-sol', 'variant': 'high', 'variants': ['low', 'medium', 'high', 'xhigh']}},
    };
}

/// A busy day on Rafiq's board: three things wait for you, he is on one and a session on another, two routines come
/// next, two things were finished and three were made.
void seedDay() {
  final now = DateTime.now().millisecondsSinceEpoch;
  final r = Rafiq.i;
  r.view['jobs'] = [
    {'id': 'j1', 'title': x('صفحة المنيو الجديدة'), 'task': x('ابنِ صفحة المنيو بالعربي، بصور الأطباق وأسعارها، وجرّبها على الموبايل.'), 'state': 'working', 'via': 'pc', 'name': x('لابتوب الشغل'), 'sent': now - 540000, 'doing': 'edit', 'steps': 14},
    {'id': 'j2', 'title': x('مقارنة أسعار الموردين'), 'task': x('قارن أسعار تلات موردين للبن واكتب جدول.'), 'state': 'done', 'via': 'self', 'sent': now - 5400000, 'ended': now - 3600000, 'answer': x('خلصت المقارنة.\n\n- **المورد الأول** أرخص بـ ٨٪ لكن التوصيل أسبوعي.\n- **المورد التاني** أغلى وبيوصّل كل يوم.\n\nأنصح بالأول للبن والتاني للحليب.')},
  ];
  r.view['board'] = {
    'queue': [
      {'id': 'ask:q1', 'kind': 'question', 'rid': 'q1', 'title': x('أبعت التقرير لمين؟'), 'questions': [
        {'question': x('أبعت التقرير لمين؟'), 'options': [
          {'label': x('كريم بس'), 'description': x('شريكك، ماسك الحسابات')},
          {'label': x('كريم والمحاسب'), 'description': x('نسخة لكل واحد')},
          {'label': x('ما تبعتش، ورّيني الأول')},
        ]},
      ]},
      {'id': 'ask:q2', 'kind': 'step', 'rid': 'q2', 'title': 'Allow this step?', 'action': 'bash', 'detail': 'python send_report.py --to partner'},
      {'id': 'fact:f1', 'kind': 'fact', 'title': 'Did he get this right?', 'text': x('Preference: التقارير تتبعت يوم الأحد الصبح')},
    ],
    'working': [
      {'id': 'self', 'kind': 'self', 'title': x('جهّز عرض أسعار للعميل الجديد'), 'doing': 'websearch', 'steps': 6, 'since': now - 252000, 'where': ''},
      {'id': 'job:j1', 'kind': 'job', 'job': 'j1', 'title': x('صفحة المنيو الجديدة'), 'where': x('لابتوب الشغل'), 'doing': 'edit', 'steps': 14, 'since': now - 540000},
    ],
    'next': [
      {'id': 'routine:r1', 'kind': 'routine', 'routine': 'r1', 'title': x('ملخص الإيميل'), 'when': 'daily 08:00', 'at': now + 3600000},
      {'id': 'routine:r2', 'kind': 'routine', 'routine': 'r2', 'title': x('تقرير المبيعات'), 'when': 'weekly sun 10:00', 'at': now + 86400000},
    ],
    'watching': [],
    'done': [
      {'id': 'job:j2', 'kind': 'job', 'job': 'j2', 'title': x('مقارنة أسعار الموردين'), 'where': x('جهازه'), 'state': 'done', 'at': now - 3600000, 'text': x('المورد الأول أرخص بـ ٨٪ لكن التوصيل أسبوعي.')},
      {'id': 'note:n1', 'kind': 'routine', 'title': x('ملخص الإيميل'), 'where': '', 'state': 'done', 'at': now - 1800000, 'text': x('٣ إيميلات مهمة: فاتورة، عرض سعر، وموعد.')},
    ],
    'made': [
      {'id': 'file:a', 'kind': 'file', 'name': x('خطة-الافتتاح.md'), 'path': x('/home/rafiq/work/خطة-الافتتاح.md'), 'size': 4812, 'at': now - 1200000, 'ext': 'md'},
      {'id': 'report:j2', 'kind': 'report', 'name': x('مقارنة أسعار الموردين'), 'job': 'j2', 'at': now - 3600000, 'where': x('جهازه')},
      {'id': 'file:b', 'kind': 'file', 'name': 'suppliers.csv', 'path': '/home/rafiq/work/suppliers.csv', 'size': 26400, 'at': now - 3700000, 'ext': 'csv'},
    ],
  };
}

/// Opens something over an empty page once it is on screen (a sheet, a picker).
/// A computer whose vault answers from here, for the picture of the vault sheet.
class _VaultPc extends Pc {
  _VaultPc(super.computer);
  @override
  Future<dynamic> call(String method, String path, {Object? body, Duration timeout = const Duration(seconds: 40)}) async {
    if (path != '/api/vault') return <String, dynamic>{};
    final now = DateTime.now().millisecondsSinceEpoch;
    return {
      'items': [
        {'name': 'shop-account', 'label': x('حساب المتجر'), 'kind': 'login', 'site': 'shop.example.test', 'has': ['user', 'value', 'otp'], 'hasUser': true, 'hasValue': true, 'hasOtp': true, 'ask': false, 'by': 'you', 'project': 'shop', 'uses': 4, 'used': now - 3600000},
        {'name': 'shop-card', 'label': x('بطاقة المشتريات'), 'kind': 'card', 'site': '', 'has': ['value', 'holder', 'exp', 'cvv', 'type'], 'hasUser': false, 'hasValue': true, 'hasOtp': false, 'brand': 'Visa', 'last4': '4242', 'type': 'Debit', 'ask': true, 'by': 'you', 'project': 'shop', 'uses': 0},
        {'name': 'shop-stripe', 'label': x('مفتاح الدفع التجريبي'), 'kind': 'key', 'site': 'payments.example.test', 'has': ['value', 'id'], 'hasUser': false, 'hasValue': true, 'hasOtp': false, 'ask': false, 'by': 'afh', 'project': 'shop', 'uses': 0},
        {'name': 'box', 'label': x('سيرفر المتجر'), 'kind': 'server', 'site': '203.0.113.7', 'has': ['user', 'port', 'value'], 'hasUser': true, 'hasValue': true, 'hasOtp': false, 'ask': false, 'uses': 1, 'used': now - 3 * 86400000},
      ],
      'here': ['shop-account', 'shop-card', 'shop-stripe'],
      'saved': '',
      'types': _vaultTypes(),
    };
  }
}

/// The kinds the engine keeps, as it sends them (written from engine/vault.py TYPES into test/vault_types.json).
List<Map<String, dynamic>> _vaultTypes() => [for (final x in jsonDecode(File('test/vault_types.json').readAsStringSync()) as List) asMap(x)];

class _Opener extends StatefulWidget {
  const _Opener(this.open);
  final void Function(BuildContext context) open;
  @override
  State<_Opener> createState() => _OpenerState();
}

class _OpenerState extends State<_Opener> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => widget.open(context));
  }

  @override
  Widget build(BuildContext context) => Scaffold(backgroundColor: context.p.bg);
}

void main() {
  setUpAll(() async {
    SharedPreferences.setMockInitialValues({'installed': true, 'language': _en ? 'en' : 'ar', 'look.mode': 'dark'});
    try {
      await Settings.i.load();
    } catch (_) {}
    pickLanguage();
    await loadProviders();
    await loadLogos();
    for (final name in ['flutter_tts', 'plugin.csdcorp.com/speech_to_text', 'com.llfbandit.record/messages']) {
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(MethodChannel(name), (call) async => null);
    }
    await _font('Geist', [for (final w in [400, 500, 600, 700]) 'assets/fonts/Geist-$w.ttf']);
    await _font('PlexArabic', [for (final w in [400, 500, 600, 700]) 'assets/fonts/IBMPlexSansArabic-$w.ttf']);
    await _font('GeistMono', ['assets/fonts/GeistMono-400.ttf', 'assets/fonts/GeistMono-500.ttf']);
    final lucide = Platform.environment['AFH_LUCIDE'] ?? '';
    if (lucide.isNotEmpty) await _font('packages/lucide_icons_flutter/Lucide', [lucide]);
  });

  // The keyboard opens and stays open: nothing around his box may build it anew when the keyboard takes its room
  // (3.3.0 shipped with the box losing its focus, and the keyboard closing, the moment it opened).
  testWidgets('rafiq-keyboard-stays', (tester) async {
    seed();
    tester.view.physicalSize = const Size(390 * 2, 844 * 2);
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    final p = Pal.pick();
    await tester.pumpWidget(MaterialApp(theme: themeData(p), builder: (c, child) => Look(pal: p, child: child!), home: const RafiqScreen(page: 0)));
    for (var i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 150));
      if (i == 3) Rafiq.i.still();
    }
    FocusNode node() => tester.widget<EditableText>(find.byType(EditableText).last).focusNode;
    await tester.tap(find.byType(EditableText).last);
    await tester.pump();
    expect(node().hasFocus, isTrue, reason: 'a tap on the box gives it the focus');
    expect(tester.testTextInput.isVisible, isTrue, reason: 'a tap on the box asks for the keyboard');
    final first = node();
    tester.view.viewInsets = const FakeViewPadding(bottom: 336 * 2);
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    // what the phone sees: a box thrown away closes its link to the keyboard, and the keyboard goes down
    expect(tester.testTextInput.isVisible, isTrue, reason: 'the keyboard closed by itself as it opened');
    expect(node().hasFocus, isTrue);
    expect(identical(node(), first), isTrue);
    tester.view.resetViewInsets();
    await tester.pump(const Duration(milliseconds: 300));
    expect(tester.takeException(), isNull);
  });

  testWidgets('rafiq', (tester) async {
    seed();
    await shot(tester, 'rafiq', () => const RafiqScreen(page: 0));
  });

  testWidgets('rafiq-rewind', (tester) async {
    seed();
    Rafiq.i.view['rewinds'] = true;
    await shot(tester, 'rafiq-rewind', () => const RafiqScreen(page: 0), then: () async {
      await tester.tap(find.byTooltip(t('Rewind from here')).evaluate().isEmpty ? find.byIcon(LucideIcons.undo2).last : find.byTooltip(t('Rewind from here'))); // the key under your newest message
      for (var i = 0; i < 5; i++) {
        await tester.pump(const Duration(milliseconds: 150));
      }
      expect(find.text(t('Rewind the chat only')), findsOneWidget);
      expect(find.text(t('Rewind chat and files')), findsOneWidget);
    });
  });

  testWidgets('rafiq-files', (tester) async {
    seed();
    final at = DateTime.now().millisecondsSinceEpoch;
    Rafiq.i.view['messages'] = <dynamic>[
      {'id': 'f1', 'role': 'user', 'text': 'ابعتلي الأغنية والتقرير', 'at': at - 9000},
      {'id': 'f2', 'role': 'agent', 'text': 'اتفضل، الاتنين هنا.', 'at': at - 8000, 'steps': ['send_file'], 'files': [
        {'name': 'قصة الراوي.mp3', 'path': '/x/a.mp3', 'mime': 'audio/mpeg', 'size': 8808038, 'caption': 'الأغنية كاملة، 5:52'},
        {'name': 'report.pdf', 'path': '/x/b.pdf', 'mime': 'application/pdf', 'size': 240000},
        {'name': 'clip.mp4', 'path': '/x/c.mp4', 'mime': 'video/mp4', 'size': 14808038},
      ]},
    ];
    await shot(tester, 'rafiq-files', () => const RafiqScreen(page: 0), then: () async => expect(find.text('قصة الراوي.mp3'), findsOneWidget));
  });

  testWidgets('rafiq-address', (tester) async {
    seed();
    await shot(tester, 'rafiq-address', () => const Scaffold(body: Align(alignment: Alignment.bottomCenter, child: AppAddressSheet(address: 'https://acemusic.ai/mcp', accent: Color(0xFF3FCF8E), have: [
      {'id': 'acemusic', 'name': 'Account 1', 'url': 'https://acemusic.ai/mcp', 'custom': true, 'state': 'on'},
    ]))));
    expect(tester.takeException(), isNull);
  });

  testWidgets('rafiq-mem', (tester) async {
    seed();
    await shot(tester, 'rafiq-mem', () => const RafiqScreen(page: 4));
  });

  // back to the original, one part at a time: while he is someone else his settings page says what is not as he came,
  // and the sheet has a tick for each of those parts and for each line he kept about it
  testWidgets('rafiq-original', (tester) async {
    seed();
    void echo() => Rafiq.i.view = {
      ...Rafiq.i.view,
      'profile': {
        'name': x('إيكو'),
        'personality': 'pro',
        'look': {'kind': 'robot', 'body': '#c8794a', 'body2': '#7a4324', 'accent': '#e08a4f', 'mine': '#3a2a20', 'extra': 'none', 'wear': 'headphones', 'preset': '', 'character': x('روبوت نحاسي هادي')},
      },
      'original': {
        'changed': ['face', 'colours', 'name', 'voice', 'memory'],
        'lines': [x('Preference: عايزني أبقى اسمي إيكو وأتكلم رسمي'), x('Decision (2026-12-20): شكلي روبوت نحاسي هادي')],
        'name': 'Rafiq',
        'voice': 'funny',
      },
    };
    echo();
    await shot(tester, 'rafiq-original-page', () => const RafiqScreen(page: 5), then: () async {
      expect(find.text(t('Not as he came')), findsOneWidget);
    });
    echo();
    await shot(tester, 'rafiq-original', () => const RafiqScreen(page: 5), then: () async {
      await tester.tap(find.text(t('Put back')));
      for (var i = 0; i < 8; i++) {
        await tester.pump(const Duration(milliseconds: 150));
      }
      expect(find.text(t('Put back these {} parts', 4)), findsOneWidget); // every part that changed but the way he talks
      expect(find.text(t('As he came')), findsOneWidget); // his chat page was never touched
      await tester.tap(find.text(t('The way he talks')).last);
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.text(t('Put back these {} parts', 5)), findsOneWidget);
      await tester.tap(find.text(t('The way he talks')).last); // and back, so the picture is the sheet as it opens
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.text(t('Put back these {} parts', 4)), findsOneWidget);
    });
    // as he came: the card is gone and the row under Start over says so
    void asHeCame(List<String> changed) => Rafiq.i.view = {
      ...Rafiq.i.view,
      'profile': {'name': x('رفيق'), if (changed.isNotEmpty) 'personality': 'pro'},
      'companion': <String, dynamic>{},
      'original': {'changed': changed, 'lines': <String>[], 'name': 'Rafiq', 'voice': 'funny'},
    };
    for (final (name, changed) in [('rafiq-original-over', ['voice']), ('rafiq-original-none', <String>[])]) {
      asHeCame(changed);
      await shot(tester, name, () => const RafiqScreen(page: 5), then: () async {
        expect(find.text(t('Not as he came')), changed.isEmpty ? findsNothing : findsOneWidget);
        await tester.scrollUntilVisible(find.text(t('Reset its browser')), 300, scrollable: find.byType(Scrollable).first);
        expect(find.text(t('Back to the original')), findsOneWidget);
      });
    }
  });

  // his places: Tasks (what waits for you with its answers, what he is on, what is planned, what is done), Made, a
  // task opened, and the drawer with every page of his
  testWidgets('rafiq-tasks', (tester) async {
    seed();
    seedDay();
    await shot(tester, 'rafiq-tasks', () => const RafiqScreen(page: 11), height: 1500);
  });

  testWidgets('rafiq-tasks-all', (tester) async {
    seed();
    seedDay();
    await shot(tester, 'rafiq-tasks-all', () => const RafiqScreen(page: 11), height: 1500, then: () => tester.tap(find.text(t('All'))));
  });

  testWidgets('rafiq-tasks-quiet', (tester) async {
    seed();
    Rafiq.i.view['board'] = {'queue': [], 'working': [], 'next': [], 'done': [], 'made': []};
    await shot(tester, 'rafiq-tasks-quiet', () => const RafiqScreen(page: 11));
  });

  testWidgets('rafiq-tasks-old', (tester) async {
    seed();
    await shot(tester, 'rafiq-tasks-old', () => const RafiqScreen(page: 11));
  });

  testWidgets('rafiq-made', (tester) async {
    seed();
    seedDay();
    await shot(tester, 'rafiq-made', () => const RafiqScreen(page: 12));
  });

  testWidgets('rafiq-task', (tester) async {
    seed();
    seedDay();
    await shot(tester, 'rafiq-task', () => const RafiqScreen(page: 12), then: () => tester.tap(find.text(x('مقارنة أسعار الموردين'))));
  });

  testWidgets('rafiq-drawer', (tester) async {
    seed();
    seedDay();
    await shot(tester, 'rafiq-drawer', () => const RafiqScreen(), then: () => tester.tap(find.byIcon(LucideIcons.ellipsis)));
  });

  // he went out to a session and came back: its name hangs on a thread in the chat
  testWidgets('rafiq-thread', (tester) async {
    seed();
    seedDay();
    await shot(tester, 'rafiq-thread', () => const RafiqScreen());
  });

  // the small rows between the messages (a task that waits, what you answered, a lesson, a note), a message with a
  // long path inside an Arabic sentence, and the messages in colours given by their code
  for (final own in [false, true]) {
    testWidgets('rafiq-notes${own ? '-own' : ''}', (tester) async {
      seed();
      final now = DateTime.now().millisecondsSinceEpoch;
      if (own) Rafiq.i.view['profile'] = {...asMap(Rafiq.i.view['profile']), 'look': {...asMap(asMap(Rafiq.i.view['profile'])['look']), 'mine': '#d97757', 'reply': '#1f2a44'}};
      Rafiq.i.view['messages'] = [
        {'id': 'u1', 'role': 'user', 'text': 'اعملي صفحة دخول متحركة', 'at': now - 600000, 'seen': now - 590000, 'react': '👍'},
        {'id': 'n1', 'role': 'note', 'kind': 'task', 'text': 'x', 'at': now - 500000, 'task': {'id': 't1', 'title': 'Design Login Mockups', 'state': 'waiting', 'wants': 'design'}},
        {'id': 'n2', 'role': 'note', 'kind': 'task', 'text': 'x', 'at': now - 400000, 'task': {'id': 't1', 'title': 'Design Login Mockups', 'state': 'answered', 'said': {'kind': 'design', 'letter': 'B', 'name': 'Northern Night', 'notes': 'الزراير أكبر'}}},
        {'id': 'n3', 'role': 'note', 'kind': 'task', 'text': 'x', 'at': now - 300000, 'task': {'id': 't1', 'title': 'Design Login Mockups', 'state': 'done'}},
        {'id': 'n4', 'role': 'note', 'kind': 'lesson', 'text': 'Lesson · تحقق من كل معيار تسليم صراحةً مع دليل تشغيل أو معاينة فعلية قبل الإبلاغ عن الاكتمال.', 'at': now - 200000},
        {'id': 'n5', 'role': 'note', 'kind': 'memory', 'text': 'Noted · Preference: يفضّل أن تكون فقاعات رسائله باللون #D97757.', 'at': now - 150000},
        {'id': 'a1', 'role': 'agent', 'text': 'الصفحة جاهزة ومبنية على التصميم B اللي اخترته.\n\nتقدر تفتحها من `C:\\Projects\\Animated Login Page\\index.html` على الكمبيوتر، ولونها الأساسي `#D97757`.', 'at': now - 100000},
      ];
      await shot(tester, 'rafiq-notes${own ? '-own' : ''}', () => const RafiqScreen(page: 0));
    });
  }

  // a task he sent stopped to ask: its designs (or its questions) are chosen in his chat, not in that session
  for (final what in ['design', 'wide', 'questions']) {
    testWidgets('rafiq-pick-$what', (tester) async {
      seed();
      seedDay();
      final now = DateTime.now().millisecondsSinceEpoch;
      Rafiq.i.view['jobs'] = [];
      J screen(String name, int tone) => {'name': name, 'path': '/tmp/$name.html', 'device': what == 'wide' ? 'desktop' : 'phone', 'width': what == 'wide' ? 1280 : 390, 'tone': tone};
      final ask = what == 'questions'
          ? {'id': 'r9', 'action': 'question', 'questions': [
              {'question': x('الصفحة تتفتح على إيه؟'), 'options': [
                {'label': x('رقم الموبايل'), 'description': x('كود بيوصل في رسالة')},
                {'label': x('الإيميل وكلمة السر')},
                {'label': x('الاتنين')},
              ]},
            ]}
          : {'id': 'r9', 'action': 'design', 'design': {'title': 'Login page', 'platform': what == 'wide' ? 'web' : 'mobile', 'options': [
              {'letter': 'A', 'name': 'Warm Paper', 'summary': x('ورق دافي وخط سيريف، هادي وواضح.'), 'screens': [screen('a1', 0), screen('a2', 0)]},
              {'letter': 'B', 'name': 'Northern Night', 'summary': x('ليل أزرق غامق مع حركة شفق خفيفة ورا الفورم.'), 'screens': [screen('b1', 1)]},
              {'letter': 'C', 'name': 'Candy Pop', 'summary': x('ألوان فاقعة وزراير كبيرة مدورة.'), 'screens': [screen('c1', 2), screen('c2', 2), screen('c3', 2)]},
            ]}};
      Rafiq.i.view['board'] = {...asMap(Rafiq.i.view['board']), 'queue': [
        {'id': 'job:j7', 'kind': 'session', 'job': 'j7', 'title': 'Design Login Mockups', 'where': 'My PC', 'since': now - 240000, 'asks': [ask]},
      ]};
      Rafiq.i.view['messages'] = [
        {'id': 'u1', 'role': 'user', 'text': x('اعملي صفحة دخول متحركة'), 'at': now - 600000, 'seen': now - 590000},
        {'id': 'a1', 'role': 'agent', 'text': x('بعتّها لجلسة على الكمبيوتر، ورجعتلك بتلات اتجاهات. اختار اللي يعجبك من هنا.'), 'at': now - 250000},
      ];
      const tones = [(Color(0xFFF3EBDD), Color(0xFF8A5A2B)), (Color(0xFF0E1B33), Color(0xFF63E6C8)), (Color(0xFFFFE4F1), Color(0xFFFF4D8D))];
      DesignView.stub = (s) {
        final (bg, ink) = tones[(s['tone'] as int) % 3];
        return Container(
          color: bg,
          padding: const EdgeInsets.all(10),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Container(width: 26, height: 26, decoration: BoxDecoration(color: ink, shape: BoxShape.circle)),
              const SizedBox(height: 10),
              for (final w in [.8, .8]) Container(margin: const EdgeInsets.only(bottom: 6), height: 12, width: 200 * w, decoration: BoxDecoration(color: ink.withValues(alpha: .18), borderRadius: BorderRadius.circular(6))),
              Container(height: 14, width: 160, decoration: BoxDecoration(color: ink, borderRadius: BorderRadius.circular(7))),
            ],
          ),
        );
      };
      addTearDown(() => DesignView.stub = null);
      await shot(tester, 'rafiq-pick-$what', () => const RafiqScreen(page: 0), then: what == 'questions' ? null : () => tester.tap(find.text('Northern Night')));
    });
  }

  testWidgets('rafiq-officepage', (tester) async {
    seed();
    await shot(tester, 'rafiq-officepage', () => const RafiqScreen(page: 8));
  });

  testWidgets('rafiq-steps', (tester) async {
    seed();
    final now = DateTime.now().millisecondsSinceEpoch;
    (Rafiq.i.view['messages'] as List).insert(0, {'id': 'm0', 'role': 'agent', 'text': 'لقيت 3 فواتير مستحقة الأسبوع ده.', 'at': now - 900000,
      'steps': ['websearch', 'browser', 'browser', 'read', 'memory', 'agent'],
      'did': ['فواتير الكهربا', 'https://my.te.eg/bills', 'type', 'bills.pdf', 'About: pays bills on the 5th', 'send'],
      // a step in his own words, then the ones AFH words for him (1.81)
      'lines': [
        {'why': 'بدوّر على مواعيد فواتير الكهربا'},
        {'text': 'Opened {}', 'arg': 'my.te.eg/bills'},
        {'text': 'Typed into “{}”', 'arg': 'Account number'},
        {'text': 'Read {}', 'arg': 'bills.pdf'},
        {'text': 'Remembered: {}', 'arg': 'About: pays bills on the 5th'},
        {'why': 'ببعت للابتوب الشغل يجهّز جدول الدفع'},
      ]});
    await shot(tester, 'rafiq-steps', () => const RafiqScreen(page: 0), then: () => tester.tap(find.text(t('{} steps', 6))));
  });

  // a real picture as its face (AFH_FACE = a file holding one the engine made), on the chat and on its cards
  testWidgets('rafiq-face', (tester) async {
    final face = Platform.environment['AFH_FACE'] ?? '';
    if (face.isEmpty) return;
    seed();
    Rafiq.i.view['profile'] = {'name': 'رفيق', 'look': {'avatar': File(face).readAsStringSync().trim(), 'body': '#2e92a7', 'body2': '#166271'}};
    // a picture is read off the test's clock: have it ready before the page is drawn
    await tester.pumpWidget(const SizedBox());
    await tester.runAsync(() => precacheImage(MemoryImage(facePicture(Rafiq.i.look.avatar)!), tester.element(find.byType(SizedBox))));
    await shot(tester, 'rafiq-face', () => const RafiqScreen(page: 0));
  });

  testWidgets('rafiq-typing', (tester) async {
    seed();
    Rafiq.i.view['state'] = 'working';
    Rafiq.i.view['typing'] = true;
    Rafiq.i.view['doing'] = 'websearch';
    await shot(tester, 'rafiq-typing', () => const RafiqScreen(page: 0));
  });

  // he says what he is doing on the plate that hangs from his round, and his face plays it
  testWidgets('rafiq-search', (tester) async {
    seed();
    Rafiq.i.view['state'] = 'working';
    Rafiq.i.view['typing'] = false;
    Rafiq.i.view['doing'] = 'websearch';
    await shot(tester, 'rafiq-search', () => const RafiqScreen(page: 0));
  });

  // a step that wants a yes and a question of his, as his own cards in the chat
  testWidgets('rafiq-ask', (tester) async {
    seed();
    seedDay();
    Rafiq.i.view['jobs'] = [];
    Rafiq.i.view['state'] = 'waiting';
    Rafiq.i.view['waiting'] = [
      {'id': 'q2'},
      {'id': 'q1'},
    ];
    await shot(tester, 'rafiq-ask', () => const RafiqScreen(page: 0));
  });

  // his places: the bar goes between the chat, Tasks and Made; in Tasks a yes can be taken back for a few seconds;
  // the drawer opens his pages, and back from one returns to the place it was opened from
  testWidgets('rafiq-places-flow', (tester) async {
    seed();
    seedDay();
    final sem = tester.ensureSemantics();
    Settings.i.put('look.mode', 'dark', quiet: true);
    final p = Pal.pick();
    tester.view.physicalSize = const Size(780, 2600);
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: themeData(p),
        builder: (context, child) => Look(pal: p, child: Directionality(textDirection: TextDirection.rtl, child: child!)),
        home: const RafiqScreen(),
      ),
    );
    Future<void> settle() async {
      for (var i = 0; i < 10; i++) {
        await tester.pump(const Duration(milliseconds: 120));
      }
    }

    await settle();
    Rafiq.i.still();
    expect(find.text(x('ابعته')), findsOneWidget); // the chat comes first, with its quick replies
    // his tasks are one of the rows behind "more"
    await tester.tap(find.byIcon(LucideIcons.ellipsis));
    await settle();
    await tester.tap(find.text(t('Tasks')).first);
    await settle();
    expect(find.text(x('أبعت التقرير لمين؟')), findsOneWidget); // what waits for you is on top of his list
    expect(find.text(x('ابعته')), findsNothing);
    // a yes can be taken back for a few seconds
    await tester.tap(find.text(t('Allow')));
    await settle();
    expect(find.text(t('Allowed once')), findsOneWidget);
    expect(find.text(t('Allow')), findsNothing);
    await tester.tap(find.text(t('Undo')));
    await settle();
    expect(find.text(t('Allowed once')), findsNothing);
    expect(find.text(t('Allow')), findsOneWidget);
    // All shows what is planned and what is done as well
    expect(find.text(t('Scheduled')), findsNothing);
    await tester.tap(find.text(t('All')));
    await settle();
    expect(find.text(t('Scheduled')), findsOneWidget);
    // back to the conversation, then a page of his from "more"
    await tester.tap(find.bySemanticsLabel(t('Back')).first);
    await settle();
    expect(find.text(x('ابعته')), findsOneWidget);
    await tester.tap(find.byIcon(LucideIcons.ellipsis));
    await settle();
    await tester.tap(find.text(t('Memory')).first);
    await settle();
    expect(find.textContaining(x('Preference: بيحب الرد قصير ومباشر').split(': ').last), findsOneWidget); // his memory page
    await tester.tap(find.bySemanticsLabel(t('Back')).first);
    await settle();
    expect(find.text(x('ابعته')), findsOneWidget); // back in the conversation, where it was opened from
    await tester.tap(find.byIcon(LucideIcons.ellipsis));
    await settle();
    await tester.tap(find.text(t('Made')).first);
    await settle();
    expect(find.text(x('خطة-الافتتاح.md')), findsOneWidget);
    // a kind of thing to make puts its words in the chat's box
    await tester.tap(find.text(t('Report')).first);
    await settle();
    expect(find.text(t('Write me a report on ')), findsOneWidget);
    sem.dispose();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 30));
    Rafiq.i.still();
  });

  testWidgets('rafiq-new', (tester) async {
    seed();
    Rafiq.i.view['messages'] = [];
    await shot(tester, 'rafiq-new', () => const RafiqScreen(page: 0));
  });

  testWidgets('rafiq-vault', (tester) async {
    seed();
    final now = DateTime.now().millisecondsSinceEpoch;
    Rafiq.i.vaultNow = [
      {'name': 'chatgpt-work', 'label': 'ChatGPT work account', 'kind': 'login', 'site': 'chatgpt.com', 'hasUser': true, 'hasValue': true, 'hasOtp': true, 'ask': false, 'by': 'rafiq', 'uses': 3, 'used': now - 7200000},
      {'name': 'openrouter', 'label': 'OpenRouter', 'kind': 'key', 'site': 'openrouter.ai', 'hasUser': false, 'hasValue': true, 'hasOtp': false, 'ask': false, 'uses': 0},
      {'name': 'travel-card', 'label': 'Travel card', 'kind': 'card', 'site': '', 'has': ['value', 'holder', 'exp', 'cvv'], 'hasUser': false, 'hasValue': true, 'hasOtp': false, 'brand': 'Mastercard', 'last4': '4444', 'type': 'Credit', 'ask': true, 'uses': 1, 'used': now - 3 * 86400000},
    ];
    Rafiq.i.vaultKindsNow = _vaultTypes();
    await shot(tester, 'rafiq-vault', () => const RafiqScreen(page: 6));
  });

  testWidgets('rafiq-people', (tester) async {
    seed();
    final now = DateTime.now().millisecondsSinceEpoch;
    Rafiq.i.peopleNow = {
      'owner': 'عمر',
      'contacts': [
        {'id': 'pl_1', 'owner': 'سارة', 'agent': 'Nova', 'mode': 'ask', 'note': 'الأوقات اللي أنا فاضي فيها وبس', 'since': now - 86400000, 'count': 4, 'last': {'text': 'الخميس الساعة 6 مناسب؟', 'at': now - 1500000, 'dir': 'in'}},
        {'id': 'pl_2', 'owner': 'كريم', 'agent': 'Atlas', 'mode': 'free', 'note': '', 'since': now - 3 * 86400000, 'count': 2, 'last': {'text': 'بعتلك كشف الحساب بتاع الشهر.', 'at': now - 7200000, 'dir': 'out'}},
      ],
    };
    await shot(tester, 'rafiq-people', () => const RafiqScreen(page: 7));
  });

  testWidgets('rafiq-office', (tester) async {
    seed();
    final now = DateTime.now().millisecondsSinceEpoch;
    Rafiq.i.usageNow = {
      'usage': [
        {'providerID': 'openai', 'name': 'ChatGPT', 'kind': 'ChatGPT plan (Codex)', 'plan': 'plus', 'account': 'you@example.com', 'current': true,
          'windows': [{'id': '5h', 'label': '5-hour limit', 'usedPercent': 38, 'resetsAt': now + 8640000}, {'id': 'week', 'label': 'Weekly limit', 'usedPercent': 74, 'resetsAt': now + 4 * 86400000}],
          'local': {'5h': {'steps': 12, 'tokens': 412000}, 'week': {'steps': 90, 'tokens': 5200000}}},
        {'providerID': 'chatgpt-web', 'name': 'ChatGPT (chat)', 'kind': 'ChatGPT (chat)', 'plan': 'go', 'account': 'you@example.com', 'current': false, 'limited': true,
          'windows': [{'id': 'm', 'label': 'GPT-6', 'usedPercent': 100, 'resetsAt': now + 3000000}]},
      ],
    };
    await shot(tester, 'rafiq-office', () => _Opener((c) => rafiqOffice(c, const Color(0xFF3FCF8E))));
  });

  testWidgets('modes', (tester) async {
    seed();
    await shot(tester, 'modes', () => _Opener((c) => pickMode(c, 'bypass')));
  });

  testWidgets('vault-sheet', (tester) async {
    seed();
    final pc = Computer('pc1', 'لابتوب الشغل', true, DateTime.now(), '1.71.2');
    final h = Hub(pc, pc: _VaultPc(pc))
      ..state = 'live'
      ..loaded = true;
    await shot(tester, 'vault-sheet', () => _Opener((c) => openVault(c, h, sid: 's2')));
  });

  testWidgets('vault-kinds', (tester) async {
    seed();
    await shot(tester, 'vault-kinds', () => _Opener((c) => sheet<void>(c, (ctx) => VaultForm(kinds: vaultKinds(_vaultTypes()), who: 'المساعد', send: (b) async => const []), title: t('Add to the vault'))), height: 900);
  });

  testWidgets('vault-card', (tester) async {
    seed();
    await shot(
      tester,
      'vault-card',
      () => _Opener((c) => sheet<void>(c, (ctx) => VaultForm(kinds: vaultKinds(_vaultTypes()), who: 'المساعد', send: (b) async => const []), title: t('Add to the vault'))),
      height: 900,
      then: () async {
        await tester.tap(find.text(t('Card')));
        for (var i = 0; i < 6; i++) {
          await tester.pump(const Duration(milliseconds: 150));
        }
        final fields = find.byType(TextField);
        await tester.enterText(fields.at(0), 'بطاقة المشتريات');
        await tester.enterText(fields.at(1), '4242424242424242');
        await tester.enterText(fields.at(2), 'A Test Name');
        await tester.enterText(fields.at(3), '0827');
        await tester.enterText(fields.at(4), '123');
        FocusManager.instance.primaryFocus?.unfocus();
      },
    );
  });

  testWidgets('vault-account', (tester) async {
    seed();
    await shot(
      tester,
      'vault-account',
      () => _Opener((c) => sheet<void>(c, (ctx) => VaultForm(kinds: vaultKinds(_vaultTypes()), who: 'المساعد', send: (b) async => const []), title: t('Add to the vault'))),
      height: 900,
      then: () async {
        await tester.tap(find.text(t('Account')));
        for (var i = 0; i < 6; i++) {
          await tester.pump(const Duration(milliseconds: 150));
        }
        final fields = find.byType(TextField);
        await tester.enterText(fields.at(0), 'حساب المتجر');
        await tester.enterText(fields.at(1), 'shop.example.test');
        await tester.enterText(fields.at(2), 'buyer@example.test');
        await tester.enterText(fields.at(3), 'Made-Up-Pass-91');
        FocusManager.instance.primaryFocus?.unfocus();
      },
    );
  });

  testWidgets('vault-bubble', (tester) async {
    seed();
    await shot(
      tester,
      'vault-bubble',
      () => Builder(
        builder: (c) => Scaffold(
          backgroundColor: c.p.bg,
          body: Center(
            child: Mine('سجّل دخول في الموقع بالحساب buyer@example.test والباسورد {{vault:shop-account}}', note: t('Kept in your vault. The model never reads it.')),
          ),
        ),
      ),
      height: 260,
    );
  });

  testWidgets('chat', (tester) async {
    seed();
    await shot(tester, 'chat', () => ChatScreen(Chats.i.all.first), pushed: true);
  });

  testWidgets('thread', (tester) async {
    seed();
    await shot(tester, 'thread', () => ThreadScreen(Hubs.i.all['pc1']!, 's2'), pushed: true);
  });

  // the reply ended: its work folds under "Worked for", the answer and the files it changed stay out
  testWidgets('thread-done', (tester) async {
    seed();
    final h = Hubs.i.all['pc1']!;
    _finish(h);
    await shot(tester, 'thread-done', () => ThreadScreen(h, 's2'), pushed: true);
  });

  // a tap on the bar brings the log back; a tap on a line opens what that step did
  testWidgets('thread-open', (tester) async {
    seed();
    final h = Hubs.i.all['pc1']!;
    _finish(h);
    await shot(tester, 'thread-open', () => ThreadScreen(h, 's2'), pushed: true, height: 1500, then: () async {
      await tester.tap(find.byWidgetPredicate((w) => '${w.runtimeType}' == '_WorkBar'));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 150));
      }
      await tester.tap(find.textContaining('npm test').first);
      await tester.tap(find.text('applyCoupon').first);
    });
  });

  // the rewind key under your message: the chat, the files, or both
  testWidgets('thread-rewind', (tester) async {
    seed();
    final h = Hubs.i.all['pc1']!;
    _finish(h);
    await shot(tester, 'thread-rewind', () => ThreadScreen(h, 's2'), pushed: true, then: () async {
      await tester.tap(find.byIcon(LucideIcons.undo2).first);
    });
  });

  // the two pages the Windows app has: what the model is told, and what it has in front of it
  testWidgets('thread-prompt', (tester) async {
    seed();
    final h = _moreHub();
    await shot(tester, 'thread-prompt', () => PromptPage(h.thread('s2')), pushed: true, then: () async {
      await tester.tap(find.text(t('The prompt, exactly as sent')));
    });
  });

  testWidgets('thread-context', (tester) async {
    seed();
    final h = _moreHub();
    await shot(tester, 'thread-context', () => ContextPage(h.thread('s2')), pushed: true, then: () async {
      await tester.tap(find.byIcon(LucideIcons.trash2).at(1));
    });
  });

  // A thread the real engine made (AFH_REAL points at its saved JSON), shown as loaded from history and as it
  // arrives live, event by event: both must give the same steps.
  testWidgets('thread-real', skip: Platform.environment['AFH_REAL'] == null, (tester) async {
    seed();
    final real = asMap(jsonDecode(File(Platform.environment['AFH_REAL']!).readAsStringSync()));
    final session = asMap(real['session']);
    final sid = '${session['id']}';
    final pc = Computer('pc1', x('لابتوب الشغل'), true, DateTime.now(), '1.82.1');
    Hub hub() => Hub(pc, pc: _RealPc(pc, session, asList(real['messages'])))
      ..state = 'live'
      ..loaded = true
      ..sessions = [session];
    // from history
    final a = hub();
    a.thread(sid)
      ..loaded = true
      ..msgs = [for (final m in asList(real['messages'])) TMsg(m)];
    // live: every event the engine published, in order
    final b = hub();
    final live = b.thread(sid)..loaded = true;
    for (final ev in asList(real['events'])) {
      if ('${ev['type']}' == 'session.usage.updated' || '${ev['type']}' == 'session.inbox.delivered') continue; // these only fetch
      live.on('${ev['type']}', asMap(ev['data']));
    }
    List<String> steps(ThreadStore s) => [
      for (final m in s.msgs)
        if (m.type == 'assistant')
          for (final x in m.parts)
            if (x['type'] == 'tool') '${x['name']}:${asMap(x['state'])['status']}:${describeStep(x, root: s.dir).target}',
    ];
    expect(steps(live), steps(a.thread(sid)));
    expect(steps(live), hasLength(11));
    expect(live.running, isFalse);
    for (final (name, h) in [('thread-real', a), ('thread-real-live', b)]) {
      await shot(tester, name, () => ThreadScreen(h, sid), pushed: true, ltr: true, height: 3600, then: () async {
        await tester.tap(find.byWidgetPredicate((w) => '${w.runtimeType}' == '_WorkBar'));
        for (var i = 0; i < 6; i++) {
          await tester.pump(const Duration(milliseconds: 150));
        }
        final rows = find.byWidgetPredicate((w) => '${w.runtimeType}' == '_LogRow');
        for (var i = 0; i < rows.evaluate().length; i++) {
          await tester.tap(find.descendant(of: rows.at(i), matching: find.byType(StepIcon)), warnIfMissed: false);
          await tester.pump(const Duration(milliseconds: 400));
        }
      });
    }
  });

  // the run failed: what happened in plain words, and the two ways on
  testWidgets('thread-error', (tester) async {
    seed();
    final h = Hubs.i.all['pc1']!;
    final s = h.thread('s2')..running = false;
    s.msgs.last.live = false;
    s.runError = '429 Too Many Requests: rate limit reached for gpt-5.6-sol';
    await shot(tester, 'thread-error', () => ThreadScreen(h, 's2'), pushed: true);
  });

  // a permission waits in the conversation, under the step it is about
  testWidgets('thread-ask', (tester) async {
    seed();
    final h = Hubs.i.all['pc1']!;
    h.asks['a2'] = Ask(h, {'id': 'a2', 'sessionID': 's2', 'action': 'shell', 'title': 'Run the tests', 'metadata': {'command': 'npm test'}, 'resources': ['npm test']});
    await shot(tester, 'thread-ask', () => ThreadScreen(h, 's2'), pushed: true);
  });

  testWidgets('pick', (tester) async {
    seed();
    final rows = [
      MRow(pid: 'chatgpt', pname: 'ChatGPT', id: 'gpt-5.6-sol', name: 'GPT-5.6 Sol', sub: '400k context · thinks', efforts: ['low', 'medium', 'high']),
      MRow(pid: 'chatgpt', pname: 'ChatGPT', id: 'gpt-5.6-instant', name: 'GPT-5.6 Instant', sub: '128k context'),
      MRow(pid: 'google', pname: 'Gemini', id: 'gemini-4-hydrogen', name: 'Gemini 4 Hydrogen', sub: '1M context · thinks', efforts: ['low', 'high']),
      MRow(pid: 'google', pname: 'Gemini', id: 'gemini-4-flash', name: 'Gemini 4 Flash', sub: '1M context'),
      MRow(pid: 'anthropic', pname: 'Claude', id: 'claude-opus-5-5', name: 'Claude Opus 5.5', sub: '500k context · thinks', efforts: ['low', 'medium', 'high']),
      MRow(pid: 'anthropic', pname: 'Claude', id: 'claude-sonnet-5-5', name: 'Claude Sonnet 5.5', sub: '500k context · thinks', efforts: ['low', 'medium', 'high']),
    ];
    await shot(tester, 'pick', () => _Opener((c) => pickModel(c, rows, current: 'chatgpt/gpt-5.6-sol', effort: 'high')));
  });

  testWidgets('you', (tester) async {
    seed();
    await shot(tester, 'you', () => const SettingsScreen(), pushed: true);
  });

  /// The device with that id, as the account has it.
  Computer pc(String id) => Account.i.computers.firstWhere((c) => c.id == id);
  final more = <String, Widget Function()>{
    'chats': () => const PhoneScreen(),
    'threads': () => const AllWorkScreen(),
    'device-off': () => ComputerScreen(pc('pc2')),
    'device-quiet': () => ComputerScreen(pc('srv')),
    'archive': () => const ArchiveScreen(),
    'search': () => const SearchScreen(),
    'compose': () => const ComposeScreen(),
    'talk': () => TalkScreen(Chats.i.all.first),
    'assistants': () => const AssistantsScreen(),
    'assistant': () => const AssistantScreen(),
    'computer': () => ComputerScreen(Account.i.computers.first),
    'project': () => ProjectScreen(Hubs.i.all['pc1']!, 'C:/projects/shop'),
    'automations': () => AutomationsScreen(Hubs.i.all['pc1']!),
    'usage': () => UsageScreen(Hubs.i.all['pc1']!),
    'files': () => FilesScreen(Hubs.i.all['pc1']!, 'C:/projects/shop'),
    'work': () => ThreadScreen(Hubs.i.all['pc1']!, 's2', page: 1),
    'changes': () => ThreadScreen(Hubs.i.all['pc1']!, 's2', page: 2),
    'providers': () => const ProvidersScreen(),
    'provider': () => ProviderScreen(providers.first),
    'rbrowser': () => const RafiqScreen(page: 1),
    'rapps': () => const RafiqScreen(page: 2),
    'rroutines': () => const RafiqScreen(page: 3),
    'rmemory': () => const RafiqScreen(page: 4),
    'rsettings': () => const RafiqScreen(page: 5),
    'rvault': () => const RafiqScreen(page: 6),
    'rpeople': () => const RafiqScreen(page: 7),
    'call': () => const RafiqCallScreen(),
    'account': () => const AccountScreen(),
    'signin': () => const SignInScreen(),
    'addpc': () => const AddComputer(),
    'ylook': () => const LookScreen(),
    'ynotify': () => const NotifyScreen(),
    'yvoice': () => const VoiceScreen(),
    'yprivacy': () => const PrivacyScreen(),
    'ymemory': () => const MemoryScreen(),
    'ytools': () => const ToolsScreen(),
    'welcome': () => const Welcome(),
  };
  testWidgets('oneset', (tester) async {
    seed();
    OneSet.i
      ..status = 'synced'
      ..devices = [
        {'name': 'Phone', 'kind': 'phone', 'me': true, 'ready': true},
        {'name': 'Studio PC', 'kind': 'computer', 'me': false, 'ready': true},
        {'name': 'Rafiq server', 'kind': 'computer', 'me': false, 'ready': true},
        {'name': 'Laptop', 'kind': 'computer', 'me': false, 'ready': false},
      ];
    await shot(tester, 'oneset', () => const ProvidersScreen(), pushed: true);
    OneSet.i
      ..status = 'waiting'
      ..devices = [
        {'name': 'Phone', 'kind': 'phone', 'me': true, 'ready': false},
        {'name': 'Studio PC', 'kind': 'computer', 'me': false, 'ready': true},
      ];
    await shot(tester, 'oneset-waiting', () => const ProvidersScreen(), pushed: true);
    OneSet.i
      ..status = 'signedOut'
      ..devices = [];
  });

  for (final e in more.entries) {
    testWidgets(e.key, (tester) async {
      seed();
      await shot(tester, e.key, e.value, pushed: !const {'welcome'}.contains(e.key));
    });
  }

  testWidgets('home', (tester) async {
    seed();
    await shot(tester, 'home', () => const ShellFrame());
  });

  // scrolled: Rafiq has risen into his ring between the two keys, and the plate has gone
  testWidgets('home-scrolled', (tester) async {
    seed();
    await shot(tester, 'home-scrolled', () => const ShellFrame(), then: () async {
      await tester.drag(find.text(t('Waiting on you')), const Offset(0, -320), warnIfMissed: false);
    });
  });

  // The scene (AFH Next), by hand: an approval answered in place turns into running work, a row opens its thread
  // out of itself and the thread is pulled back down into it, "new" asks where and which project by their names.
  testWidgets('next-flow', (tester) async {
    seed();
    final old = Hubs.i.all['pc1']!;
    final h = Hub(old.computer, pc: _MorePc(old.computer))
      ..settings = old.settings
      ..state = 'live'
      ..loaded = true
      ..sessions = old.sessions;
    h.now.addAll(old.now);
    h.asks['a1'] = Ask(h, {'id': 'a1', 'sessionID': 's1', 'action': 'shell', 'title': 'Run the build', 'metadata': {'command': 'npm run build'}, 'resources': ['npm run build']});
    h.thread('s2').loaded = true;
    // as the app wires every computer: what changes on one is heard by the list of them all
    // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
    h.addListener(Hubs.i.notifyListeners);
    Hubs.i.all['pc1'] = h;
    Settings.i.put('look.mode', 'light', quiet: true);
    final p = Pal.pick();
    tester.view.physicalSize = const Size(780, 1688);
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: themeData(p),
        builder: (context, child) => Look(pal: p, child: Directionality(textDirection: TextDirection.rtl, child: child!)),
        home: const ShellFrame(),
      ),
    );
    Future<void> settle([int n = 12]) async {
      for (var i = 0; i < n; i++) {
        await tester.pump(const Duration(milliseconds: 120));
      }
    }

    await settle();
    Rafiq.i.still();
    expect(find.text(t('Waiting on you')), findsOneWidget);
    expect(find.text(t('Running now')), findsOneWidget);
    expect(find.text('npm run build'), findsOneWidget);

    // yes, in place: the card goes, and the same work is now a row that runs
    await tester.tap(find.text(t('Allow')));
    await settle();
    expect(find.text(t('Allow')), findsNothing);
    expect(find.text(t('Waiting on you')), findsNothing);
    expect(find.text(x('لاندنج بيدج المطعم')), findsOneWidget);
    expect(tester.takeException(), isNull);

    // a row opens its thread out of itself; home steps back behind it
    await tester.tap(find.text(x('إصلاح سلة المشتريات')).first);
    await settle();
    expect(find.byType(ThreadScreen), findsOneWidget);
    expect(sceneDepth.value, greaterThan(.95));
    // pulled down by its top, it goes back into its row
    await tester.drag(find.bySemanticsLabel(t('Back')).first, const Offset(0, 260), warnIfMissed: false);
    await settle();
    expect(find.byType(ThreadScreen), findsNothing);
    expect(sceneDepth.value, lessThan(.01));
    expect(tester.takeException(), isNull);

    // "new" asks where, then which project, by their names
    await tester.tap(find.text(t('New')).first);
    await settle();
    expect(find.text(t('New work')), findsOneWidget);
    await tester.tap(find.text(x('لابتوب الشغل')).last);
    await settle(6);
    expect(find.widgetWithText(Opt, 'shop'), findsOneWidget);
    expect(find.widgetWithText(Opt, 'restaurant'), findsOneWidget);
    await tester.tapAt(const Offset(195, 60)); // outside the sheet: it closes
    await settle();
    expect(find.text(t('New work')), findsNothing);

    // a touch on the ink key says what it wants: a hold
    await tester.tap(find.bySemanticsLabel(t('Hold and talk')).first);
    await settle(4);
    expect(find.text(t('Hold and talk')), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 30));
    Rafiq.i.still();
  });

  testWidgets('new-work', (tester) async {
    seed();
    await shot(tester, 'new-work', () => _Opener((c) => openNew(c)));
  });

  // A new thread: the device by its name, the project by its name (or a new one by a name alone), then the message.
  testWidgets('compose-pc', (tester) async {
    seed();
    await shot(tester, 'compose-pc', () => ComposeScreen(hub: Hubs.i.all['pc1'], where: 1), pushed: true);
  });

  testWidgets('project-pick', (tester) async {
    seed();
    await shot(tester, 'project-pick', () => _Opener((c) => pickProject(c, Hubs.i.all['pc1']!, 'C:/projects/shop')));
  });

  // Claude on a server, from the phone: the link to its sign-in page, and the box for the code it shows.
  testWidgets('claude-setup', (tester) async {
    seed();
    await shot(
      tester,
      'claude-setup',
      () => Scaffold(
        body: Builder(
          builder: (c) => ListView(
            padding: const EdgeInsets.fromLTRB(18, 60, 18, 20),
            children: [
              ClaudeSetup(
                Hubs.i.all['pc1']!.pc,
                name: 'Home server',
                first: const {
                  'installed': true,
                  'version': '2.1.346',
                  'signedIn': false,
                  'headless': true,
                  'connected': false,
                  'login': {'state': 'checking', 'url': 'https://claude.ai/oauth/authorize?code=true', 'error': ''},
                },
              ),
            ],
          ),
        ),
      ),
      ltr: true,
    );
  });

  // Home is whole whatever the number of devices: none, one, two.
  for (final n in [0, 1, 2]) {
    testWidgets('devices-$n', (tester) async {
      seed();
      Account.i.computers = [
        if (n > 0) Computer('a', 'Studio PC', true, DateTime.now(), '1.75.0'),
        if (n > 1) Computer('b', 'Mac mini', true, DateTime.now(), '1.75.0'),
      ];
      await shot(tester, 'devices-$n', () => const ShellFrame(), ltr: true);
    });
  }

  // Arabic with English words inside, written in an app that runs left to right: it still starts from the right.
  testWidgets('box-mixed', (tester) async {
    seed();
    await shot(tester, 'box-mixed', () => const ComposeScreen(), pushed: true, ltr: true, then: () => tester.enterText(find.byType(TextField).first, 'عايز أعمل build جديد للـ app وأجربه'));
    await shot(tester, 'box-mixed-rafiq', () => const RafiqScreen(page: 0), ltr: true, then: () => tester.enterText(find.byType(TextField).first, 'عايز أعمل build جديد للـ app وأجربه'));
  });

  test('a sentence with Arabic in it starts from the right', () {
    expect(isRtl('عايز أعمل build جديد'), true);
    expect(isRtl('build جديد لو سمحت'), true); // opens with a foreign word, still an Arabic sentence
    expect(isRtl('Fix the login page'), false);
    expect(isRtl('Please translate the word كتاب into English and explain its root'), false);
    expect(writeDir(''), null);
    expect(writeDir('123 '), null);
    expect(writeDir('مرحبا'), TextDirection.rtl);
    expect(writeDir('hello'), TextDirection.ltr);
  });

  testWidgets('library', (tester) async {
    seed();
    await shot(tester, 'library', () => _Opener((c) => openYou(c)));
  });
}
