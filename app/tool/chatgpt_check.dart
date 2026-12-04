// Checks the ChatGPT web chat's own logic against the desktop's, on the same input:
//
//   dart run tool/chatgpt_check.dart models <data.json> <work.json>   the models to offer
//   dart run tool/chatgpt_check.dart read <cases.json>                what each stream shows
//   dart run tool/chatgpt_check.dart resolve <cases.json>             what a model + effort is sent as
//   dart run tool/chatgpt_check.dart pow <seed> <difficulty>          a proof-of-work answer
import 'dart:convert';
import 'dart:io';

import 'package:afh_app/core/chatgpt_web_core.dart';

void main(List<String> args) {
  dynamic file(String path) => jsonDecode(File(path).readAsStringSync());
  switch (args[0]) {
    case 'models':
      final out = chatgptChatModels(file(args[1]) as Map, file(args[2]) as Map, (s) => s);
      stdout.write(jsonEncode([for (final m in out) [m.id, m.name, m.variants]]));
    case 'read':
      final out = [];
      for (final frames in file(args[1]) as List) {
        final r = WebReader(const {});
        var text = '', thinking = '';
        for (final f in frames as List) {
          for (final piece in r.feed(Map<String, dynamic>.from(f as Map))) {
            text += piece.text;
            thinking += piece.reasoning;
          }
          if (r.error != null) break;
        }
        if (r.lastNote != null && r.error == null) text += r.lastNote!;
        out.add({'text': text, 'thinking': thinking, 'error': r.error != null});
      }
      stdout.write(jsonEncode(out));
    case 'resolve':
      stdout.write(jsonEncode([for (final c in file(args[1]) as List) [resolve('${c[0]}', c[1] as String?).$1, resolve('${c[0]}', c[1] as String?).$2]]));
    case 'pow':
      stdout.write(solvePow((Pow('UA/1').config(), args[1], args[2])));
  }
}
