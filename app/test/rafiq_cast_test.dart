// Every character Rafiq can be picked as draws, in every feeling, without an error. Set RAFIQ_SHEET to a .png path to
// also get them all on one sheet to look at.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:afh_app/core/rafiq.dart';
import 'package:afh_app/core/store.dart';
import 'package:afh_app/ui/rafiq_cast.dart';
import 'package:afh_app/ui/rafiq_face.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  setUpAll(() async {
    SharedPreferences.setMockInitialValues({'installed': true});
    try {
      await Settings.i.load();
    } catch (_) {} // the keychain is not there in a test; the settings themselves are
  });

  test('every emoji it reacts with has a feeling, the way each personality says it', () {
    for (final c in characters) {
      final l = RafiqLook(c.asLook);
      for (final e in ['😂', '❤️', '😮', '😢', '😉', '🔥', '👍', '🙏', '🤔']) {
        expect(moodOf(styled(l, e)), isNotEmpty, reason: '${c.id} $e');
      }
    }
    expect(styled(RafiqLook(characters[1].asLook), '😂'), '😹');
    expect(guessFeel('ههههه'), '😂');
    expect(guessFeel('خلصت المشروع'), '🔥');
    expect(guessFeel('ok'), '');
  });

  testWidgets('all characters draw, in every feeling', (tester) async {
    final key = GlobalKey();
    const moods = ['', 'laugh', 'love', 'surprise', 'sad', 'wink', 'think'];
    tester.view.physicalSize = Size(120.0 * moods.length, 120.0 * characters.length);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: ThemeData(brightness: Brightness.dark),
        home: RepaintBoundary(
          key: key,
          child: ColoredBox(
            color: const Color(0xFF14181C),
            child: Column(
              children: [
                for (final c in characters)
                  Row(
                    children: [
                      for (final (i, m) in moods.indexed)
                        RafiqFace(RafiqLook(c.asLook), size: 120, alive: false, floor: true, feel: m.isEmpty ? null : (m, 1, i), state: m.isEmpty && c.id == 'zizo' ? 'working' : 'awake'),
                    ],
                  ),
              ],
            ),
          ),
        ),
      ),
    );
    // each feeling, near its middle, where it shows most
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(tester.takeException(), isNull);
    final out = Platform.environment['RAFIQ_SHEET'] ?? '';
    if (out.isNotEmpty) {
      await tester.runAsync(() async {
        final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
        final image = await boundary.toImage();
        final png = await image.toByteData(format: ui.ImageByteFormat.png);
        File(out).writeAsBytesSync(png!.buffer.asUint8List());
      });
    }
  });
}
