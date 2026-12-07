// Pictures of the real screens with demo data, in Arabic, dark and light: what AFH One looks like on the phone.
// They always lay out without an error; AFH_SHOTS=<folder> also saves each as a PNG to compare with the design.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:afh_app/core/ai.dart';
import 'package:afh_app/core/hub.dart';
import 'package:afh_app/core/l10n.dart';
import 'package:afh_app/core/rafiq.dart';
import 'package:afh_app/core/relay.dart';
import 'package:afh_app/core/store.dart';
import 'package:afh_app/screens/chat.dart';
import 'package:afh_app/screens/home.dart';
import 'package:afh_app/screens/pick.dart';
import 'package:afh_app/screens/rafiq.dart';
import 'package:afh_app/screens/shell.dart';
import 'package:afh_app/screens/thread.dart';
import 'package:afh_app/screens/you.dart';
import 'package:afh_app/ui/look.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

Future<void> _font(String family, List<String> files) async {
  final l = FontLoader(family);
  for (final f in files) {
    l.addFont(Future.value(ByteData.sublistView(File(f).readAsBytesSync())));
  }
  await l.load();
}

final _out = Platform.environment['AFH_SHOTS'] ?? '';

/// One screen on a phone-sized canvas, saved as `name-mode.png`.
Future<void> shot(WidgetTester tester, String name, Widget Function() screen, {double height = 844}) async {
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
            textDirection: TextDirection.rtl,
            child: MediaQuery(
              data: const MediaQueryData(size: Size(390, 844), padding: EdgeInsets.only(top: 54, bottom: 20), devicePixelRatio: 2),
              child: RepaintBoundary(key: key, child: child!),
            ),
          ),
        ),
        home: Builder(builder: (_) => screen()),
      ),
    );
    for (var i = 0; i < 14; i++) {
      await tester.pump(const Duration(milliseconds: 150)); // let what rises in settle
      if (i == 3) Rafiq.i.still(); // nothing to reach in a test: its error line goes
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
  }
  debugDisableShadows = true;
}

/// A computer with a thread that is working and one that waits for an answer, and Rafiq on a server.
void seed() {
  final now = DateTime.now().millisecondsSinceEpoch;
  final pc = Computer('pc1', 'لابتوب الشغل', true, DateTime.now(), '1.65.0');
  final srv = Computer('srv', 'سيرفر البيت', true, DateTime.now(), '1.65.0');
  final old = Computer('pc2', 'كمبيوتر المكتب', false, DateTime.now().subtract(const Duration(hours: 3)), '1.64.0');
  Account.i.computers = [pc, srv, old];
  final h = Hub(pc)
    ..state = 'live'
    ..loaded = true
    ..sessions = [
      {'id': 's1', 'title': 'لاندنج بيدج المطعم', 'location': {'directory': 'C:/projects/restaurant'}, 'running': true, 'waiting': true, 'time': {'updated': now, 'created': now - 760000}},
      {'id': 's2', 'title': 'إصلاح سلة المشتريات', 'location': {'directory': 'C:/projects/shop'}, 'running': true, 'time': {'updated': now - 4000, 'created': now - 300000}},
      {'id': 's3', 'title': 'صفحة الأسعار', 'location': {'directory': 'C:/projects/shop'}, 'time': {'updated': now - 3600000, 'created': now - 7200000}},
    ];
  h.now['s2'] = 'بيعدّل ٣ ملفات';
  h.asks['a1'] = Ask(h, {'id': 'a1', 'sessionID': 's1', 'action': 'shell', 'title': 'Run the build', 'metadata': {'command': 'npm run build'}, 'resources': ['npm run build']});
  Hubs.i.all
    ..clear()
    ..['pc1'] = h
    ..['srv'] = (Hub(srv)..state = 'live'..loaded = true);
  Rafiq.i
    ..host = srv
    ..loaded = true
    ..said = 'خلّصت تقرير المبيعات، تحب أبعته؟'
    ..view = {
      'profile': {'name': 'رفيق'},
      'state': 'idle',
      'messages': [
        {'id': 'm1', 'role': 'user', 'text': 'ابعتلي تقرير مبيعات الأسبوع وقارنه باللي قبله.', 'at': now - 420000, 'seen': now - 418000},
        {'id': 'm2', 'role': 'agent', 'text': 'خلّصت ✅ المبيعات **زادت ١٢٪** عن الأسبوع اللي فات. أكتر حاجة اتباعت: المشويات. تحب أبعته على الإيميل؟', 'at': now - 60000, 'steps': ['فتح الشيت', 'قرا مبيعات الأسبوع', 'قارن بالأسبوع اللي فات'], 'chips': ['ابعته', 'ورّيني الأول', 'لأ'], 'felt': '👍'},
      ],
      'desk': {'computers': [{'id': 'pc1', 'name': 'لابتوب الشغل', 'online': true}, {'id': 'srv', 'name': 'سيرفر البيت', 'online': true}], 'tasks': []},
      'abilities': {'model': {'name': 'GPT-5.6 Sol', 'provider': 'chatgpt'}},
    };
}

/// Opens something over an empty page once it is on screen (a sheet, a picker).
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
    SharedPreferences.setMockInitialValues({'installed': true, 'language': 'ar', 'look.mode': 'dark'});
    try {
      await Settings.i.load();
    } catch (_) {}
    pickLanguage();
    await loadProviders();
    await _font('Geist', [for (final w in [400, 500, 600, 700]) 'assets/fonts/Geist-$w.ttf']);
    await _font('PlexArabic', [for (final w in [400, 500, 600, 700]) 'assets/fonts/IBMPlexSansArabic-$w.ttf']);
    await _font('GeistMono', ['assets/fonts/GeistMono-400.ttf', 'assets/fonts/GeistMono-500.ttf']);
    final lucide = Platform.environment['AFH_LUCIDE'] ?? '';
    if (lucide.isNotEmpty) await _font('packages/lucide_icons_flutter/Lucide', [lucide]);
  });

  testWidgets('rafiq', (tester) async {
    seed();
    await shot(tester, 'rafiq', () => const RafiqScreen());
  });

  testWidgets('chat', (tester) async {
    seed();
    final now = DateTime.now();
    final c = Chat(id: 'c1', title: 'خطة رحلة إسكندرية', provider: 'chatgpt', model: 'gpt-5.6-sol', messages: [
      Msg(role: 'user', text: 'عايز خطة يومين في إسكندرية لأسرة من أربعة.', at: now.subtract(const Duration(minutes: 6))),
      Msg(role: 'assistant', model: 'gpt-5.6-sol', at: now.subtract(const Duration(minutes: 5)), tookMs: 4200, text: 'تمام، دي خطة خفيفة ومناسبة للأطفال:\n\n**اليوم الأول**\n- الصبح: قلعة قايتباي والمشي على الكورنيش.\n- الغدا: سمك في بحري.\n- العصر: مكتبة الإسكندرية والقبة السماوية.\n\n**اليوم التاني**\n- الصبح: حدائق المنتزه.\n- بعد الضهر: ستانلي والقهوة على البحر.'),
      Msg(role: 'user', text: 'والميزانية تقريباً؟', at: now.subtract(const Duration(minutes: 2))),
      Msg(role: 'assistant', model: 'gpt-5.6-sol', at: now.subtract(const Duration(minutes: 1)), tookMs: 2100, text: 'حوالي **٤٥٠٠ جنيه** شاملة الأكل والتذاكر والمواصلات جوه البلد، من غير الفندق.'),
    ]);
    await shot(tester, 'chat', () => ChatScreen(c));
  });

  testWidgets('thread', (tester) async {
    seed();
    final h = Hubs.i.all['pc1']!;
    final now = DateTime.now().millisecondsSinceEpoch;
    h.thread('s2')
      ..loaded = true
      ..running = true
      ..startedAt = DateTime.now().subtract(const Duration(minutes: 4, seconds: 12))
      ..todos = [
        {'content': 'اقرا كود السلة', 'status': 'completed'},
        {'content': 'صلّح حساب الخصم', 'status': 'in_progress'},
        {'content': 'شغّل الاختبارات', 'status': 'pending'},
      ]
      ..msgs = [
        TMsg({'id': 'u1', 'type': 'user', 'text': 'السلة بتحسب الخصم مرتين لما أضيف كوبون. صلّحها وشغّل الاختبارات.', 'time': {'created': now - 260000}}),
        TMsg({
          'id': 'a1',
          'type': 'assistant',
          'model': {'id': 'gpt-5.6-sol', 'providerID': 'chatgpt'},
          'time': {'created': now - 250000},
          'content': <J>[
            {'type': 'text', 'ordinal': 0, 'text': 'هقرا كود السلة الأول وأشوف الخصم بيتحسب فين.'},
            {'type': 'tool', 'id': 't1', 'name': 'read', 'state': {'status': 'completed', 'input': {'path': 'src/cart/total.ts'}, 'title': 'src/cart/total.ts'}},
            {'type': 'tool', 'id': 't2', 'name': 'grep', 'state': {'status': 'completed', 'input': {'pattern': 'applyCoupon'}, 'title': 'applyCoupon'}},
            {'type': 'text', 'ordinal': 1, 'text': 'لقيتها: `applyCoupon` بتتنادى في `total.ts` وكمان في `checkout.ts`. هشيل النداء التاني.'},
            {'type': 'tool', 'id': 't3', 'name': 'edit', 'state': {'status': 'running', 'input': {'path': 'src/cart/checkout.ts'}, 'title': 'src/cart/checkout.ts'}},
          ],
        })..live = true,
      ];
    await shot(tester, 'thread', () => ThreadScreen(h, 's2'));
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
    await shot(tester, 'you', () => Builder(builder: (context) {
      return Scaffold(
        backgroundColor: context.p.bg,
        body: Stack(children: [
          YouTab(controller: ScrollController()),
          Positioned(left: 0, right: 0, bottom: 32, child: Center(child: DockBar(at: 3, onPick: (_) {}))),
        ]),
      );
    }));
  });

  testWidgets('home', (tester) async {
    seed();
    await shot(tester, 'home', () => Builder(builder: (context) {
      final p = context.p;
      return Scaffold(
        backgroundColor: p.bg,
        body: Stack(children: [
          HomeTab(controller: ScrollController()),
          Positioned(left: 0, right: 0, bottom: 32, child: Center(child: DockBar(at: 0, onPick: (_) {}))),
        ]),
      );
    }));
  });
}
