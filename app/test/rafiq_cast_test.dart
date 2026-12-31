// Every character Rafiq can be picked as draws, in every feeling, without an error. Set RAFIQ_SHEET to a .png path to
// also get them all on one sheet to look at, and RAFIQ_STATES for what his crest says in each state.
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

  test('his page takes the colour of his crest only over a body with no colour of its own', () {
    final own = RafiqLook(const {});
    expect(own.wearsCrest, isTrue);
    expect(own.darkBody, isTrue);
    expect(own.accent, RafiqLook.crest); // the look he comes with: an ink stone, so his crest colours the page
    expect(RafiqLook(const {'body': '#5b8cff', 'body2': '#2f55d4'}).accent, 0xFF5B8CFF); // a coloured body keeps its own
    expect(RafiqLook(const {'extra': 'halo'}).accent, 0xFF34312F); // no crest: his body's colour
    expect(RafiqLook(const {'accent': '#12ab34'}).accent, 0xFF12AB34); // a colour he was given wins
    expect(RafiqLook(const {'extra': 'tuft'}).wearsCrest, isTrue); // an AFH before 1.86: the crest stands where the tuft did
    expect(RafiqLook(const {'extra': 'none'}).wearsCrest, isFalse);
    final cast = {for (final c in characters) c.id: RafiqLook(c.asLook)};
    expect(cast['rafiq']!.accent, RafiqLook.crest);
    expect(cast['classic']!.accent, 0xFF3FCF8E);
    expect(cast.values.where((l) => l.extra == 'strands').length, 14);
  });

  testWidgets('his crest says what he is doing, and a visor thinks in the mark', (tester) async {
    final key = GlobalKey();
    final own = RafiqLook(const {}), classic = RafiqLook(characters.firstWhere((c) => c.id == 'classic').asLook);
    final blue = RafiqLook(const {'body': '#5b8cff', 'body2': '#2f55d4'}), zizo = RafiqLook(characters.firstWhere((c) => c.id == 'zizo').asLook);
    final cells = <(RafiqLook, String, String)>[
      (own, 'awake', ''),
      (own, 'working', 'think'),
      (own, 'working', 'run'),
      (own, 'waiting', 'wait'),
      (own, 'asleep', ''),
      (classic, 'awake', ''),
      (classic, 'working', 'think'),
      (classic, 'working', 'write'),
      (zizo, 'working', 'think'),
      (blue, 'awake', ''),
    ];
    tester.view.physicalSize = const Size(200.0 * 5, 200.0 * 2);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: ThemeData(brightness: Brightness.dark),
        home: RepaintBoundary(
          key: key,
          child: ColoredBox(
            color: const Color(0xFF14181C),
            child: Wrap(children: [for (final (l, s, a) in cells) RafiqFace(l, size: 200, floor: true, state: s, act: a)]),
          ),
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1400)); // well into the beat: a point is swollen, the light is on its way
    expect(tester.takeException(), isNull);
    final out = Platform.environment['RAFIQ_STATES'] ?? '';
    if (out.isNotEmpty) {
      await tester.runAsync(() async {
        final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
        final image = await boundary.toImage();
        final png = await image.toByteData(format: ui.ImageByteFormat.png);
        File(out).writeAsBytesSync(png!.buffer.asUint8List());
      });
    }
    // an awake one draws nothing while nothing happens: only the working ones keep a clock running
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 12));
  });
}
