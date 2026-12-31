// AFH One on the phone: the shared pieces (glass cards with clipped rows, the key, an ask, a toggle) lay out and paint
// in dark and in light, and the phone keeps the same strand colours and accent as the Windows app and the website.
// AFH_ONE_SHEET=<folder> also saves a picture of each theme.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:afh_app/core/store.dart';
import 'package:afh_app/ui/kit.dart';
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

void main() {
  setUpAll(() async {
    SharedPreferences.setMockInitialValues({'installed': true});
    try {
      await Settings.i.load();
    } catch (_) {}
    await _font('Geist', [for (final w in [400, 500, 600, 700]) 'assets/fonts/Geist-$w.ttf']);
    await _font('PlexArabic', [for (final w in [400, 500, 600, 700]) 'assets/fonts/IBMPlexSansArabic-$w.ttf']);
  });

  test('one company look: the logo\'s strand, the ember accent, the ink key', () {
    expect([strand1, strand2, strand3], const [Color(0xFFFFB11F), Color(0xFFFF5F5A), Color(0xFFFF3D8A)]);
    expect(accents['ember']!.$2, const Color(0xFFFF6A45));
    expect(accents['ember']!.$3, const Color(0xFFE8482A));
  });

  for (final mode in ['dark', 'light']) {
    testWidgets('the shared pieces paint in $mode', (tester) async {
      Settings.i.put('look.mode', mode, quiet: true);
      final p = Pal.pick();
      expect(p.dark, mode == 'dark');
      expect(p.inv, p.text); // the key is ink on light, white on dark: never the accent
      // the ground of the scene (4.0.0): warm paper in light, near black in dark
      expect(p.bg, mode == 'dark' ? const Color(0xFF0D0D0F) : const Color(0xFFF4F2ED));
      final key = GlobalKey();
      tester.view.physicalSize = const Size(390, 780);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          theme: themeData(p),
          home: Look(
            pal: p,
            child: RepaintBoundary(
              key: key,
              child: Builder(
                builder: (context) => Scaffold(
                  backgroundColor: p.bg,
                  body: ListView(
                    padding: const EdgeInsets.fromLTRB(16, 44, 16, 16),
                    children: [
                      Text('AFH One', style: T.display.copyWith(color: p.text)),
                      const SizedBox(height: 14),
                      Group(
                        title: 'Dictation',
                        note: 'ChatGPT writes down what you say, in any language.',
                        children: [
                          Tile('Written down by', icon: LucideIcons.mic, value: 'ChatGPT', trail: Dot(p.good)),
                          ToggleTile('ChatGPT only for dictation', true, (_) {}, icon: LucideIcons.ear, sub: 'Its models leave the model list.'),
                          const Tile('Language I speak', icon: LucideIcons.languages, arrow: true),
                        ],
                      ),
                      const SizedBox(height: 14),
                      Panel(
                        border: p.accent.withValues(alpha: .46),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('Wants to run a command', style: T.h3.copyWith(color: p.text)),
                            const SizedBox(height: 4),
                            Text('npm run build', style: T.code.copyWith(color: p.text2)),
                            const SizedBox(height: 12),
                            Row(
                              children: [
                                Expanded(child: Btn('Reject', kind: Kind.soft, onTap: () {}, small: true)),
                                const SizedBox(width: 8),
                                Expanded(child: Btn('Allow', icon: LucideIcons.check, onTap: () {}, small: true)),
                              ],
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 14),
                      Panel(child: Text('A glass card: a fill, a hairline, a line of light on its top edge.', style: T.sub.copyWith(color: p.text2))),
                      const SizedBox(height: 14),
                      Btn('New session', icon: LucideIcons.plus, onTap: () {}),
                      const SizedBox(height: 10),
                      Btn('Not now', kind: Kind.soft, onTap: () {}),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 700));
      expect(tester.takeException(), isNull);
      expect(find.text('Allow'), findsOneWidget);
      // the card's rows are clipped to its round corners: the decoration must give a clip path
      expect(GlassBox(p).getClipPath(const Rect.fromLTWH(0, 0, 100, 60), TextDirection.ltr).getBounds(), const Rect.fromLTWH(0, 0, 100, 60));
      final out = Platform.environment['AFH_ONE_SHEET'] ?? '';
      if (out.isNotEmpty) {
        await tester.runAsync(() async {
          final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
          final image = await boundary.toImage();
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          File('$out/afh-one-$mode.png').writeAsBytesSync(png!.buffer.asUint8List());
        });
      }
    });
  }
}
