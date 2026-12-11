// AFH's sounds: seven short figures of soft notes, made here in code (there is no sound file in the app) and
// played by the phone's own audio. Each one means one thing, and nothing plays while nothing happens.
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/services.dart';

import '../core/store.dart';

class Snd {
  static const _channel = MethodChannel('afh/sound');
  static const rate = 22050;

  // the notes of each figure: (pitch in Hz, how long before the next one starts, in seconds)
  static const figures = <String, List<(double, double)>>{
    'tap': [(620, .04)],
    'open': [(440, .05), (587, .07)],
    'send': [(523, .06), (784, .1)],
    'need': [(740, .09), (587, .16)],
    'yes': [(523, .07), (659, .07), (880, .14)],
    'no': [(330, .14)],
    'done': [(392, .09), (523, .09), (659, .09), (1047, .24)],
  };
  static final _made = <String, Uint8List>{};

  static bool get on => Settings.i.flag('look.sounds', true);

  static void tap() => _play('tap');
  static void open() => _play('open');
  static void send() => _play('send');
  static void need() => _play('need');
  static void yes() => _play('yes');
  static void no() => _play('no');
  static void done() => _play('done');

  /// Plays one by name, whatever the setting says (the button that lets the user hear them).
  static void hear(String name) => _play(name, force: true);

  static void _play(String name, {bool force = false}) {
    if (!force && !on) return;
    final notes = figures[name];
    if (notes == null) return;
    final wav = _made[name] ??= wave(notes, name == 'tap' ? .05 : .11);
    _channel.invokeMethod<void>('play', {'wav': wav}).catchError((_) {});
  }

  /// The figure as a small sound file: sine notes that come in fast and die away, one running into the next.
  static Uint8List wave(List<(double, double)> notes, double gain) {
    final total = notes.fold(0.0, (a, n) => a + n.$2) + .26;
    final n = (total * rate).round();
    final mix = Float64List(n);
    var at = .01;
    for (final (hz, len) in notes) {
      final from = (at * rate).round(), life = len + .22;
      for (var i = 0; from + i < n; i++) {
        final s = i / rate;
        if (s > life) break;
        // in over 15 ms, then away on a curve, as a struck note does
        final env = s < .015 ? s / .015 : math.exp(-(s - .015) / (life * .22));
        mix[from + i] += math.sin(2 * math.pi * hz * s) * env * gain * 4.2;
      }
      at += len;
    }
    final out = ByteData(44 + n * 2);
    void word(int o, String w) {
      for (var i = 0; i < 4; i++) {
        out.setUint8(o + i, w.codeUnitAt(i));
      }
    }

    word(0, 'RIFF');
    out.setUint32(4, 36 + n * 2, Endian.little);
    word(8, 'WAVE');
    word(12, 'fmt ');
    out.setUint32(16, 16, Endian.little);
    out.setUint16(20, 1, Endian.little); // plain samples
    out.setUint16(22, 1, Endian.little); // one channel
    out.setUint32(24, rate, Endian.little);
    out.setUint32(28, rate * 2, Endian.little);
    out.setUint16(32, 2, Endian.little);
    out.setUint16(34, 16, Endian.little);
    word(36, 'data');
    out.setUint32(40, n * 2, Endian.little);
    for (var i = 0; i < n; i++) {
      out.setInt16(44 + i * 2, (mix[i].clamp(-1.0, 1.0) * 32767).round(), Endian.little);
    }
    return out.buffer.asUint8List();
  }
}
