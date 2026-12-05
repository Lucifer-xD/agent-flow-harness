// The normal ChatGPT chat (chatgpt.com) on the phone, with the user's own session: session → access
// token (signin.dart) → the sentinel's requirements and proof of work → POST /backend-api/conversation,
// read as a stream. The same lane as the desktop's "ChatGPT (chat)" provider, in a temporary chat.
//
// This backend has no function calling, so the phone's tools are not offered here, and it is sent
// words only (no pictures yet).
import 'dart:async';
import 'dart:convert';
import 'dart:isolate';

import 'package:http/http.dart' as http;

import 'ai.dart';
import 'chatgpt_web_core.dart';
import 'crypt.dart' show uuid4;
import 'l10n.dart';
import 'signin.dart';
import 'store.dart';

const _roomChars = 170000; // one request holds about 190k characters; the oldest turns are left out past this
final _pows = <String, Pow>{};

Pow _pow(Provider p) => _pows[p.id] ??= Pow('${Settings.i.auth[p.id]?['ua'] ?? ''}');

/// A refusal as an error; a limit is one the next account may not have reached.
AiError _refused(int status, String body) => status == 429 ? LimitError(_webError(status, body)) : AiError(_webError(status, body));

String _webError(int status, String body) {
  try {
    final j = jsonDecode(body);
    final d = j is Map ? (j['detail'] ?? j['error'] ?? j['message']) : null;
    final m = d is Map ? (d['message'] ?? d['code'] ?? d['type']) : d;
    if (m != null && '$m'.trim().isNotEmpty) return '$m';
  } catch (_) {}
  return switch (status) {
    401 => t('ChatGPT session expired. Sign in to ChatGPT again in You → Models.'),
    403 => t('ChatGPT turned this request away. Try again in a minute.'),
    413 => t('This chat is too long for ChatGPT. Start a new chat.'),
    429 => t('ChatGPT says you\'ve reached this plan\'s limit for now. Try again later, or pick another model.'),
    _ => t('ChatGPT answered {}.', status),
  };
}

/// The models this account's ChatGPT offers, each with the name ChatGPT shows and its effort levels.
Future<Listed> chatgptWebModels(Provider p) async {
  var (base, h) = await signedRequest(p);
  Future<http.Response> get(String path, [Map<String, String> more = const {}]) =>
      http.get(Uri.parse('$base$path'), headers: {...h, 'accept': 'application/json', ...more}).timeout(const Duration(seconds: 30));
  final http.Response res;
  Map work = const {};
  try {
    var first = await get('/backend-api/models?history_and_training_disabled=false');
    if (first.statusCode == 401) {
      (base, h) = await signedRequest(p, force: true);
      first = await get('/backend-api/models?history_and_training_disabled=false');
    }
    res = first;
    if (res.statusCode < 300) {
      try {
        // the work picker's own catalog: each work-mode model with its real effort levels
        final r = await get('/backend-api/tpp/models/?supports_model_picker_upgrade_presets=true', {'accept': '*/*', 'referer': '$base/work'});
        if (r.statusCode < 300 && jsonDecode(utf8.decode(r.bodyBytes)) is Map) work = jsonDecode(utf8.decode(r.bodyBytes)) as Map;
      } catch (_) {}
    }
  } on AiError {
    rethrow;
  } on TimeoutException {
    throw AiError(t('The provider didn\'t answer in time.'));
  } catch (_) {
    throw AiError(t('Couldn\'t reach {}. Check your connection.', p.name));
  }
  if (res.statusCode >= 300) throw AiError(_webError(res.statusCode, res.body));
  final Object? data;
  try {
    data = jsonDecode(utf8.decode(res.bodyBytes));
  } catch (_) {
    throw AiError(_webError(403, ''));
  }
  final out = chatgptChatModels(data is Map ? data : const {}, work, prettyModel);
  if (out.isEmpty) throw AiError(t('ChatGPT listed no models for this account.'));
  return Listed([for (final m in out) m.id], {for (final m in out) m.id: {'name': m.name, 'variants': m.variants}});
}

class _Expired implements Exception {}

Future<({String token, bool pow, String seed, String difficulty})> _requirements(http.Client c, String base, Map<String, String> h, Pow pow) async {
  pow.requirements ??= 'gAAAAAC${solvePow((pow.config(), '${pow.start.microsecondsSinceEpoch / 1e6}', '0'))}';
  final res = await c
      .post(Uri.parse('$base/backend-api/sentinel/chat-requirements'), headers: {...h, 'accept': '*/*'}, body: jsonEncode({'p': pow.requirements}))
      .timeout(const Duration(seconds: 60));
  if (res.statusCode == 401) throw _Expired();
  if (res.statusCode >= 300) throw _refused(res.statusCode, res.body);
  Map data = const {};
  try {
    if (res.bodyBytes.isNotEmpty) data = jsonDecode(utf8.decode(res.bodyBytes)) as Map;
  } catch (_) {}
  if (data['force_login'] == true) throw _Expired();
  final po = data['proofofwork'] as Map? ?? const {};
  return (token: '${data['token'] ?? ''}', pow: po['required'] == true, seed: '${po['seed'] ?? ''}', difficulty: '${po['difficulty'] ?? ''}');
}

/// What goes out: the instructions (ChatGPT keeps that slot whole), then the conversation in words.
List<(String, String)> _turns(String system, List<Msg> msgs) {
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
  return [if (system.trim().isNotEmpty) ('critic', system.trim()), ...turns];
}

/// One reply from the ChatGPT web chat, as it is written.
Stream<Delta> chatgptWebReply(Provider p, String model, String? effort, String system, List<Msg> msgs, http.Client client, bool Function() cancelled) async* {
  if (msgs.isNotEmpty && msgs.last.files.any((f) => f.isImage || f.isPdf)) {
    throw AiError(t('ChatGPT (chat) on the phone reads words only for now. Pick another model to send a picture.'));
  }
  final (slug, thinking) = resolve(model, effort);
  final turns = _turns(system, msgs);
  if (turns.every((x) => x.$1 == 'critic')) throw AiError(t('There is nothing to send yet.'));
  final pow = _pow(p);
  var refreshed = false;
  var (base, h) = await signedRequest(p);
  while (true) {
    final ({String token, bool pow, String seed, String difficulty}) need;
    try {
      need = await _requirements(client, base, h, pow);
    } on _Expired {
      if (refreshed) throw AiError(t('ChatGPT session expired. Sign in to ChatGPT again in You → Models.'));
      refreshed = true;
      (base, h) = await signedRequest(p, force: true);
      continue;
    } on AiError {
      rethrow;
    } catch (e) {
      if (cancelled()) return;
      throw AiError(e is TimeoutException ? t('{} didn\'t answer in time.', p.name) : t('Couldn\'t reach {}. Check your connection.', p.name));
    }
    final job = (pow.config(), need.seed, need.difficulty);
    final proof = need.pow ? 'gAAAAAB${await _solveOff(job)}' : '';
    if (cancelled()) return;
    final messages = [
      for (final (role, text) in turns)
        {
          'id': uuid4(),
          'author': {'role': role},
          'content': {
            'content_type': 'text',
            'parts': [text],
          },
        },
    ];
    final req = http.Request('POST', Uri.parse('$base/backend-api/conversation'))
      ..headers.addAll({...h, 'accept': 'text/event-stream', 'openai-sentinel-chat-requirements-token': need.token, if (proof.isNotEmpty) 'openai-sentinel-proof-token': proof})
      ..body = jsonEncode({
        'action': 'next',
        'conversation_mode': {'kind': 'primary_assistant'},
        'messages': messages,
        'parent_message_id': uuid4(),
        'model': slug,
        'history_and_training_disabled': true,
        'websocket_request_id': uuid4(),
        'force_use_sse': true,
        'thinking_effort': ?thinking,
        if (slug.endsWith('-wm')) 'conversation_origin': 'tpp', // a work-mode slug falls back to a chat model without this
      });
    final http.StreamedResponse res;
    try {
      res = await client.send(req).timeout(const Duration(seconds: 180));
    } catch (e) {
      if (cancelled()) return;
      throw AiError(e is TimeoutException ? t('{} didn\'t answer in time.', p.name) : t('Couldn\'t reach {}. Check your connection.', p.name));
    }
    if (res.statusCode == 401 && !refreshed) {
      await res.stream.drain<void>();
      refreshed = true;
      (base, h) = await signedRequest(p, force: true);
      continue;
    }
    if (res.statusCode >= 300) throw _refused(res.statusCode, await res.stream.bytesToString());
    final reader = WebReader({for (final m in messages) m['id'] as String});
    await for (final line in res.stream.transform(utf8.decoder).transform(const LineSplitter())) {
      if (!line.startsWith('data:')) continue;
      final data = line.substring(5).trim();
      if (data.isEmpty || data == '[DONE]') continue;
      final Object? frame;
      try {
        frame = jsonDecode(data);
      } catch (_) {
        continue;
      }
      if (frame is! Map<String, dynamic>) continue;
      for (final piece in reader.feed(frame)) {
        yield Delta(text: piece.text, reasoning: piece.reasoning);
      }
      if (reader.error != null) break;
    }
    final note = reader.lastNote;
    if (note != null && reader.error == null) yield Delta(text: note);
    if (reader.error != null && !reader.wrote) {
      final e = reader.error;
      final said = e is Map ? '${e['message'] ?? e['code'] ?? ''}' : '$e';
      throw AiError(said.trim().isNotEmpty ? said : t('The provider reported an error.'));
    }
    return;
  }
}

/// One plain message into a SAVED ChatGPT chat (a new one when [chat] is null), read to its end. A live voice call
/// lives in such a chat: this is how it is told who to be before it starts, and how a result reaches it while it runs.
/// Gives back the chat, the reply's id (what the next message hangs under) and the reply's words.
Future<({String chat, String last, String text})> webSay(Provider p, String text, {String? chat, String? parent}) async {
  final client = http.Client();
  final pow = _pow(p);
  var refreshed = false;
  try {
    var (base, h) = await signedRequest(p);
    while (true) {
      final ({String token, bool pow, String seed, String difficulty}) need;
      try {
        need = await _requirements(client, base, h, pow);
      } on _Expired {
        if (refreshed) throw AiError(t('ChatGPT session expired. Sign in to ChatGPT again in You → Models.'));
        refreshed = true;
        (base, h) = await signedRequest(p, force: true);
        continue;
      }
      final proof = need.pow ? 'gAAAAAB${await _solveOff((pow.config(), need.seed, need.difficulty))}' : '';
      final id = uuid4();
      final req = http.Request('POST', Uri.parse('$base/backend-api/conversation'))
        ..headers.addAll({...h, 'accept': 'text/event-stream', 'openai-sentinel-chat-requirements-token': need.token, if (proof.isNotEmpty) 'openai-sentinel-proof-token': proof})
        ..body = jsonEncode({
          'action': 'next',
          'conversation_mode': {'kind': 'primary_assistant'},
          'messages': [
            {
              'id': id,
              'author': {'role': 'user'},
              'content': {
                'content_type': 'text',
                'parts': [text],
              },
            },
          ],
          'conversation_id': ?chat,
          'parent_message_id': parent ?? uuid4(),
          'model': 'auto',
          'history_and_training_disabled': false,
          'websocket_request_id': uuid4(),
          'force_use_sse': true,
        });
      final res = await client.send(req).timeout(const Duration(seconds: 90));
      if (res.statusCode == 401 && !refreshed) {
        await res.stream.drain<void>();
        refreshed = true;
        (base, h) = await signedRequest(p, force: true);
        continue;
      }
      if (res.statusCode >= 300) throw _refused(res.statusCode, await res.stream.bytesToString());
      final reader = WebReader({id});
      final said = StringBuffer();
      var cid = chat ?? '', last = '';
      final inChat = RegExp(r'"conversation_id":\s*"([0-9a-f-]{36})"');
      final reply = RegExp(r'"message":\s*\{"id":\s*"([0-9a-f-]{36})",\s*"author":\s*\{"role":\s*"assistant"');
      await for (final line in res.stream.transform(utf8.decoder).transform(const LineSplitter())) {
        if (!line.startsWith('data:')) continue;
        final data = line.substring(5).trim();
        if (data.isEmpty || data == '[DONE]') continue;
        cid = inChat.firstMatch(data)?.group(1) ?? cid;
        for (final m in reply.allMatches(data)) {
          last = m.group(1)!;
        }
        try {
          final frame = jsonDecode(data);
          if (frame is Map<String, dynamic>) {
            for (final piece in reader.feed(frame)) {
              said.write(piece.text);
            }
          }
        } catch (_) {}
      }
      if (cid.isEmpty || last.isEmpty) throw AiError(t('ChatGPT didn\'t answer. Try again.'));
      return (chat: cid, last: last, text: said.toString());
    }
  } on AiError {
    rethrow;
  } on TimeoutException {
    throw AiError(t('{} didn\'t answer in time.', p.name));
  } catch (_) {
    throw AiError(t('Couldn\'t reach {}. Check your connection.', p.name));
  } finally {
    client.close();
  }
}

/// A chat this app opened for a call leaves the user's ChatGPT history (it is hidden there, not erased here).
Future<void> webHide(Provider p, String chat) async {
  final (base, h) = await signedRequest(p);
  await http.patch(Uri.parse('$base/backend-api/conversation/$chat'), headers: {...h, 'accept': '*/*'}, body: jsonEncode({'is_visible': false})).timeout(const Duration(seconds: 30));
}

/// A hard challenge is solved off the main isolate; a function of its own, so only the job goes along.
Future<String> _solveOff((List<Object?>, String, String) job) => Isolate.run(() => solvePow(job));
