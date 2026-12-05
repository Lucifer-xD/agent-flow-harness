// The Gemini chat (gemini.google.com) on the phone, with the user's own Google login: the page's request token
// (signin.dart) → POST StreamGenerate, Google's length-prefixed stream. The same lane as the desktop's
// "Gemini (web)" provider (afh/engine/providers/gemini_web.py): every request is a TEMPORARY chat that carries
// the whole conversation, so nothing lands in the user's Gemini history.
//
// Like ChatGPT (chat), this backend has no function calling, so the phone's tools are not offered here, and
// it is sent words only. Gemini's own tools (its code sandbox, image making) are refused in the instructions:
// what they make stays on Google's side.
import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'ai.dart';
import 'crypt.dart' show uuid4;
import 'l10n.dart';
import 'signin.dart';
import 'store.dart';

const _generate = '/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate';
const _batch = '/_/BardChatUi/data/batchexecute';
const _modelHeader = 'x-goog-ext-525001261-jspb';
const _form = 'application/x-www-form-urlencoded;charset=utf-8';
const _roomChars = 400000;
const _rules =
    'You are answering through the Gemini web app inside AFH. Gemini\'s own tools are off here: do not run code, make images, video or music, or use canvas or extensions. Answer in words.';
final _session = uuid4().toUpperCase();
var _reqid = DateTime.now().millisecondsSinceEpoch % 10000 * 100 + 10000;
final _models = <String, List<Map<String, dynamic>>>{}; // per provider and Google account: each account has its own ids

/// The real name of every model id seen ("4 Neon"), from any account.
final _names = <String, String>{};

String _cacheKey(Provider p) => '${p.id}#${(Settings.i.auth[p.id] ?? const {})['account'] ?? ''}';

const _errors = {
  1037: 'Gemini\'s usage limit for this model is reached on this account. Pick another Gemini model, or wait until it resets.',
  1050: 'Gemini says the model doesn\'t match this conversation. Try again.',
  1052: 'Gemini refused the model choice. Pick another Gemini model, or update AFH.',
  1060: 'Google blocked requests from this network for now. Wait a while, or try another network.',
  1013: 'Gemini had a temporary error. Try again.',
};

dynamic _at(dynamic data, List<int> path) {
  var cur = data;
  for (final k in path) {
    if (cur is List && k >= 0 && k < cur.length) {
      cur = cur[k];
    } else {
      return null;
    }
  }
  return cur;
}

/// Complete frames of Google's `rt=c` stream (`<length>\n<json>`, lengths in UTF-16 units) and what is left.
(List<dynamic>, String) geminiFrames(String text) {
  final out = <dynamic>[];
  var buf = text.startsWith(")]}'") ? text.substring(4) : text;
  while (true) {
    final s = buf.trimLeft();
    final m = RegExp(r'^(\d+)\n').firstMatch(s);
    if (m == null) return (out, buf);
    final want = int.parse(m.group(1)!);
    final from = m.end - 1; // the length counts the newline after the number
    if (s.length - from < want) return (out, buf); // Dart strings are UTF-16 already
    final chunk = s.substring(from, from + want);
    buf = s.substring(from + want);
    try {
      final parsed = jsonDecode(chunk);
      if (parsed is List) {
        out.addAll(parsed);
      } else {
        out.add(parsed);
      }
    } catch (_) {}
  }
}

(int, int) _capacity(List tier, List caps) {
  if (tier.contains(21)) return (1, 13);
  if (tier.contains(22)) return (2, 13);
  if (caps.contains(115)) return (4, 12);
  if (tier.contains(16) || caps.contains(106)) return (3, 12);
  return tier.contains(8) || caps.contains(19) ? (2, 12) : (1, 12);
}

Future<List<Map<String, dynamic>>> _accountModels(Provider p, String base, Map<String, String> h) async {
  final auth = Settings.i.auth[p.id] ?? const {};
  _reqid += 100000;
  final q = {
    'rpcids': 'otAQ7b',
    'hl': '${auth['lang'] ?? 'en'}',
    '_reqid': '$_reqid',
    'rt': 'c',
    'source-path': '${geminiPath(auth['authuser'])}/app',
    if ('${auth['bl'] ?? ''}'.isNotEmpty) 'bl': '${auth['bl']}',
    if ('${auth['fsid'] ?? ''}'.isNotEmpty) 'f.sid': '${auth['fsid']}',
  };
  final head = jsonEncode([1, null, null, null, null, null, null, null, [4, 5, 6, 8], null, null, null, null, null, null, null, _session]);
  final res = await http
      .post(
        Uri.parse('$base$_batch').replace(queryParameters: q),
        headers: {...h, 'content-type': _form, _modelHeader: head, 'x-goog-ext-73010989-jspb': '[0]'},
        body: {
          'at': '${auth['access'] ?? ''}',
          'f.req': jsonEncode([
            [
              ['otAQ7b', '[]', null, 'generic'],
            ],
          ]),
        },
      )
      .timeout(const Duration(seconds: 30));
  if (res.statusCode != 200) throw AiError(t('Gemini didn\'t list its models ({}).', res.statusCode));
  for (final part in geminiFrames(utf8.decode(res.bodyBytes)).$1) {
    if (part is! List || _at(part, [1]) != 'otAQ7b') continue;
    final raw = _at(part, [2]);
    final data = raw is String ? jsonDecode(raw) : raw;
    if (data is! List) continue;
    if (_at(data, [14]) == 1016) throw AiError(t('Gemini says this Google account is signed out. Connect Gemini (web) again.'));
    final listed = _at(data, [15]);
    if (listed is! List) continue;
    final tier = _at(data, [16]);
    final caps = _at(data, [17]);
    final (cap, field) = _capacity(tier is List ? tier : const [], caps is List ? caps : const []);
    final out = <Map<String, dynamic>>[];
    for (final m in listed) {
      final id = _at(m, [0]);
      if (id is! String || id.isEmpty) continue;
      final number = _at(m, [17]) is int ? _at(m, [17]) as int : (_at(m, [9]) is int ? _at(m, [9]) as int : 1);
      // [19] (also [12]) is the model's real name ("4 Neon", "Auto"); [11] is what Gemini's menu says it is for
      // ("Deeper analysis"): shown beside it, "Gemini 4 Neon (Deeper analysis)"
      final real = '${_at(m, [19]) ?? _at(m, [12]) ?? _at(m, [1]) ?? id}';
      final label = '${_at(m, [11]) ?? ''}';
      final name = real.toLowerCase().startsWith('gemini') ? real : 'Gemini $real';
      _names[id] = real;
      out.add({
        'id': id,
        'real': real,
        'name': label.isEmpty || label.toLowerCase() == real.toLowerCase() ? name : '$name ($label)',
        'number': number,
        'cap': cap,
        'field': field,
      });
    }
    _models[_cacheKey(p)] = out;
    return out;
  }
  return const [];
}

/// The models this Google account's Gemini offers.
Future<Listed> geminiWebModels(Provider p) async {
  var (base, h) = await signedRequest(p);
  final List<Map<String, dynamic>> found;
  try {
    found = await _accountModels(p, base, h);
  } on AiError {
    rethrow;
  } on TimeoutException {
    throw AiError(t('The provider didn\'t answer in time.'));
  } catch (_) {
    throw AiError(t('Couldn\'t reach {}. Check your connection.', p.name));
  }
  if (found.isEmpty) throw AiError(t('Gemini listed no models for this account.'));
  return Listed([for (final m in found) m['id'] as String], {
    for (final m in found)
      m['id'] as String: {
        'name': m['name'],
        'variants': ['standard', 'extended'],
      },
  });
}

String _prompt(String system, List<Msg> msgs) {
  final turns = <(String, String)>[];
  for (final m in msgs) {
    var text = m.text;
    for (final f in m.files.where((f) => f.text != null)) {
      text = '$text\n\n<file name="${f.label}">\n${f.text}\n</file>';
    }
    if (text.trim().isNotEmpty) turns.add((m.role == 'assistant' ? 'assistant' : 'user', text));
  }
  var size = system.length + turns.fold(0, (n, x) => n + x.$2.length);
  while (turns.length > 1 && size > _roomChars) {
    size -= turns.removeAt(0).$2.length;
  }
  final parts = <String>[if (system.trim().isNotEmpty) '# Instructions\n\n${system.trim()}', _rules];
  final last = turns.isNotEmpty && turns.last.$1 == 'user' ? turns.removeLast() : null;
  if (turns.isNotEmpty) {
    parts.add('# Conversation so far (oldest first, word for word)\n\n${turns.map((x) => '[${x.$1}]\n${x.$2}').join('\n\n')}');
  }
  if (last != null) parts.add('# The newest message (reply to it now, as the assistant)\n\n${last.$2}');
  return parts.join('\n\n---\n\n');
}

String _clean(String s) => s.replaceAll(RegExp(r'https?://googleusercontent\.com/(?:\w+/)+\d+\n*'), '');

/// One reply from the Gemini web chat, as it is written.
Stream<Delta> geminiWebReply(Provider p, String model, String? effort, String system, List<Msg> msgs, http.Client client, bool Function() cancelled) async* {
  if (msgs.isNotEmpty && msgs.last.files.any((f) => f.isImage || f.isPdf)) {
    throw AiError(t('Gemini (web) on the phone reads words only for now. Pick another model to send a picture.'));
  }
  final prompt = _prompt(system, msgs);
  if (!msgs.any((m) => m.text.trim().isNotEmpty)) throw AiError(t('There is nothing to send yet.'));
  final extended = const {'extended', 'high', 'xhigh', 'max'}.contains((effort ?? '').toLowerCase());
  var refreshed = false;
  var (base, h) = await signedRequest(p);
  List<Map<String, dynamic>> models = _models[_cacheKey(p)] ?? const [];
  if (models.isEmpty) {
    try {
      models = await _accountModels(p, base, h);
    } catch (_) {}
  }
  // every Google account gives the same model its own id: after a move to another account, find it by its real name
  final m = models.where((x) => x['id'] == model).firstOrNull ??
      models.where((x) => _names[model] != null && '${x['real']}'.toLowerCase() == _names[model]!.toLowerCase()).firstOrNull ??
      {'id': model, 'number': 1, 'cap': 1, 'field': 12};
  while (true) {
    final auth = Settings.i.auth[p.id] ?? const {};
    final turn = uuid4().toUpperCase();
    _reqid += 100000;
    final tail = m['field'] == 13 ? 'null,${m['cap']}' : '${m['cap']}';
    final head = jsonDecode('[1,null,null,null,"${m['id']}",null,null,0,[4,5,6,8],null,null,$tail,null,null,${m['number']}]') as List;
    final inner = List<dynamic>.filled(81, null);
    inner[0] = [prompt, 0, null, null, null, null, 0];
    inner[1] = ['${auth['lang'] ?? 'en'}'];
    inner[2] = ['', '', '', null, null, null, null, null, null, ''];
    inner[6] = [1];
    inner[7] = 1;
    inner[10] = 1;
    inner[11] = 0;
    inner[17] = [
      [0],
    ];
    inner[18] = 0;
    inner[27] = 1;
    inner[30] = [4];
    inner[41] = [1];
    inner[45] = 1; // temporary chat
    inner[53] = 0;
    inner[59] = turn;
    inner[61] = [];
    inner[68] = 1;
    inner[79] = m['number'];
    inner[80] = extended ? 2 : 1;
    final q = {
      'hl': '${auth['lang'] ?? 'en'}',
      '_reqid': '$_reqid',
      'rt': 'c',
      if ('${auth['bl'] ?? ''}'.isNotEmpty) 'bl': '${auth['bl']}',
      if ('${auth['fsid'] ?? ''}'.isNotEmpty) 'f.sid': '${auth['fsid']}',
    };
    final req = http.Request('POST', Uri.parse('$base$_generate').replace(queryParameters: q))
      ..headers.addAll({
        ...h,
        'content-type': _form,
        _modelHeader: jsonEncode([...head, extended ? 2 : 1, _session]),
        'x-goog-ext-73010989-jspb': '[0]',
        'x-goog-ext-73010990-jspb': '[0,0,0]',
        'x-goog-ext-525005358-jspb': '["$turn",1]',
      })
      ..bodyFields = {
        'at': '${auth['access'] ?? ''}',
        'f.req': jsonEncode([null, jsonEncode(inner)]),
      };
    req.headers['content-type'] = _form;
    final http.StreamedResponse res;
    try {
      res = await client.send(req).timeout(const Duration(seconds: 180));
    } catch (e) {
      if (cancelled()) return;
      throw AiError(e is TimeoutException ? t('{} didn\'t answer in time.', p.name) : t('Couldn\'t reach {}. Check your connection.', p.name));
    }
    if ((res.statusCode == 400 || res.statusCode == 401) && !refreshed) {
      await res.stream.drain<void>();
      refreshed = true;
      (base, h) = await signedRequest(p, force: true);
      continue;
    }
    if (res.statusCode >= 300) throw AiError(t('Gemini answered {}.', res.statusCode));
    var buf = '', shown = '', thought = '';
    // a silent stream used to leave the chat on "Thinking" forever
    final idle = res.stream.timeout(const Duration(seconds: 75), onTimeout: (sink) {
      sink.addError(AiError(t('{} stopped answering. Try again.', p.name)));
      sink.close();
    });
    await for (final piece in idle.transform(utf8.decoder)) {
      buf += piece;
      final (parts, rest) = geminiFrames(buf);
      buf = rest;
      for (final part in parts) {
        if (part is! List) continue;
        final code = _at(part, [5, 2, 0, 1, 0]);
        if (code is int) {
          final said = t(_errors[code] ?? 'Gemini answered with error {}. Try again in a moment.', code);
          throw code == 1037 ? LimitError(said) : AiError(said);
        }
        final raw = _at(part, [2]);
        if (raw is! String || raw.isEmpty) continue;
        final dynamic body;
        try {
          body = jsonDecode(raw);
        } catch (_) {
          continue;
        }
        final cands = _at(body, [4]);
        if (cands is! List) continue;
        for (final c in cands) {
          if (_at(c, [0]) == null) continue;
          final th = _at(c, [37, 0, 0]);
          if (th is String && th.length > thought.length && th.startsWith(thought)) {
            yield Delta(reasoning: th.substring(thought.length));
            thought = th;
          }
          final text = _clean('${_at(c, [1, 0]) ?? ''}');
          if (text.length > shown.length && text.startsWith(shown)) {
            yield Delta(text: text.substring(shown.length));
            shown = text;
          }
          break;
        }
      }
      if (cancelled()) return;
    }
    if (shown.isEmpty && !cancelled()) throw AiError(t('{} sent back nothing. Try again, or sign in to it again.', p.name));
    return;
  }
}
