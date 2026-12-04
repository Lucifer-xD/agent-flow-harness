// The parts of the ChatGPT web chat that need no network: the sentinel's proof-of-work, which slug and
// thinking effort a model + effort pair is sent as, the model list, and reading the reply's stream.
// A port of the desktop's afh/engine/providers/chatgpt_web.py and pow.py. No Flutter in this file:
// tool/chatgpt_check.dart runs it on any computer, against the desktop's own answers.
import 'dart:convert';
import 'dart:math';

import 'crypt.dart';

// ---- proof of work --------------------------------------------------------------------------

const _webkit = 'webkitGetUserMedia−function webkitGetUserMedia() { [native code] }'; // U+2212, as the page has it
const _buildId = 'prod-a696433ddfe0489db6696cae8c5778c2128f26e8';
const defaultUa = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

/// The fingerprint one sign-in keeps for as long as the app runs, and the challenges solved with it.
/// The sentinel only checks that sha3-512(seed + answer) starts low enough, so the search always ends.
class Pow {
  Pow(String ua) : ua = ua.isEmpty ? defaultUa : ua;
  final String ua;
  static final _r = Random();
  final int core = const [8, 12, 16, 24][_r.nextInt(4)];
  final int screen = const [3000, 4000, 6000][_r.nextInt(3)];
  final String sid = uuid4();
  final DateTime start = DateTime.now();
  String? requirements; // the proof for /sentinel/chat-requirements, solved once

  String _time() {
    final now = DateTime.now().toUtc().add(const Duration(hours: 8));
    const wd = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const mo = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    String two(int n) => n.toString().padLeft(2, '0');
    return '${wd[now.weekday - 1]} ${mo[now.month - 1]} ${now.day} ${two(now.hour)}:${two(now.minute)}:${two(now.second)} GMT+0800 (中国标准时间)';
  }

  /// The browser-fingerprint array the answer is made from.
  List<Object?> config() {
    final ms = start.millisecondsSinceEpoch;
    return [
      screen, _time(), 4294705152, 0, ua, null, _buildId, 'en-US', 'en-US', 0, _webkit, 'location', 'ontransitionend', //
      DateTime.now().difference(start).inMicroseconds / 1000 + _r.nextDouble(), sid, '', core, ms + (ms % 997) / 1000,
    ];
  }
}

/// The base64 answer whose sha3-512(seed + answer) meets the difficulty. Heavy for a hard one: run it
/// off the main isolate (it takes only plain values so that it can be).
String solvePow((List<Object?>, String, String) job) {
  final (cfg, seed, difficulty) = job;
  final head = utf8.encode(seed);
  final t0 = DateTime.now();
  for (var i = 0; i < 500000; i++) {
    cfg[3] = i;
    cfg[9] = DateTime.now().difference(t0).inMilliseconds;
    final base = base64.encode(utf8.encode(jsonEncode(cfg)));
    if (hex(sha3_512([...head, ...ascii.encode(base)])).substring(0, difficulty.length).compareTo(difficulty) <= 0) return base;
  }
  return 'wQ8Lk5FbGpA2NcR9dShT6gYjU7VxZ4D${base64.encode(utf8.encode('"$seed"'))}';
}

// ---- what a model + effort is sent as -------------------------------------------------------

const instant = 'instant';
const _presetEfforts = {'medium': 'standard', 'high': 'extended'};

/// (slug, thinking_effort) to send for a model id and the effort level chosen in AFH.
(String, String?) resolve(String model, String? variant) {
  final v = (variant ?? '').trim().toLowerCase();
  if (v.isEmpty || v == 'default' || v == 'auto') return (model, null);
  if (v == instant) return (model.endsWith('-thinking') ? '${model.substring(0, model.length - '-thinking'.length)}-instant' : model, null);
  if (v == 'min' || v == 'standard' || v == 'extended') return (model, v); // the model's own levels
  if (_presetEfforts.containsKey(v)) return (model, _presetEfforts[v]);
  final thinks = model.endsWith('-wm') || model.contains('thinking') || model.contains('alpha');
  return (model, thinks ? (const {'high', 'xhigh', 'max'}.contains(v) ? 'extended' : 'standard') : null);
}

// ---- the model list -------------------------------------------------------------------------

/// A model to offer: its slug, the name ChatGPT shows, and its effort levels.
class WebModel {
  WebModel(this.id, this.name, this.variants);
  final String id;
  String name;
  final List<String> variants;
}

List<String> _efforts(Map item) => [
  for (final e in (item['thinking_efforts'] as List? ?? const []))
    if (e != null && e != false && e != '') '${e is Map ? (e['thinking_effort'] ?? e) : e}',
];

Set<String> _slugsOf(WebModel m) => {for (final v in m.variants) resolve(m.id, v).$1, m.id};

WebModel _plain(Map item, String name) => WebModel('${item['slug']}', name, [for (final e in _efforts(item)) if (e.isNotEmpty && e != 'None' && e != 'null') e]);

const _workEfforts = ['min', 'standard', 'extended']; // xhigh / max never answer in a temporary chat

List<WebModel> _workModels(Map data, Map work, String Function(String) pretty) {
  var rows = [for (final i in (work['models'] as List? ?? const [])) if (i is Map && '${i['slug'] ?? ''}'.endsWith('-wm')) i];
  if (rows.isEmpty) {
    rows = [
      for (final i in (data['models'] as List? ?? const []))
        if (i is Map && i['slug'] != null && '${i['slug']}'.isNotEmpty && (i['is_work_mode_model'] == true || '${i['slug']}'.endsWith('-wm'))) i,
    ];
  }
  final out = <WebModel>[];
  for (final item in rows) {
    final slug = '${item['slug']}';
    if ((item['tags'] as List? ?? const []).contains('hidden') || out.any((m) => m.id == slug)) continue;
    final listed = _efforts(item);
    final efforts = [for (final e in _workEfforts) if (listed.contains(e)) e];
    final title = '${item['title'] ?? ''}';
    out.add(WebModel(slug, title.isNotEmpty ? title : pretty(slug), efforts.length > 1 ? efforts : []));
  }
  const family = ['astra', 'sol', 'terra', 'luna'];
  (int, int) rank(WebModel m) {
    final ver = RegExp(r'^gpt-(\d+)(?:\.(\d+))?').firstMatch(m.id);
    final name = family.indexWhere((f) => m.id.contains(f));
    return (ver == null ? 0 : -(int.parse(ver[1]!) * 100 + int.parse(ver[2] ?? '0')), name < 0 ? family.length : name);
  }

  final order = [for (final (i, m) in out.indexed) (rank(m), i, m)];
  order.sort((a, b) => a.$1.$1 != b.$1.$1 ? a.$1.$1 - b.$1.$1 : (a.$1.$2 != b.$1.$2 ? a.$1.$2 - b.$1.$2 : a.$2 - b.$2));
  return [for (final x in order) x.$3];
}

/// One model per version of ChatGPT's picker, its presets (Instant / Medium / High) as the effort levels.
List<WebModel> _pickerModels(Map data, Map<String, Map> bySlug) {
  final out = <WebModel>[];
  for (final ver in (data['versions'] as List? ?? const [])) {
    if (ver is! Map || ver['enabled'] == false) continue;
    final presets = [
      for (final p in (ver['intelligence_presets'] as List? ?? const []))
        if (p is Map && (p['preset_type'] ?? 'available') == 'available' && bySlug.containsKey('${p['model_slug'] ?? ''}')) p,
    ];
    if (presets.isEmpty) continue;
    final name = '${ver['display_text_for_intelligence'] ?? ver['display_text'] ?? ''}'.trim();
    bool thinks(Map p) => p['thinking_effort'] != null && p['thinking_effort'] != '' && p['thinking_effort'] != false;
    final thinking = presets.where(thinks).map((p) => '${p['model_slug']}').firstOrNull ?? '';
    final base = thinking.isNotEmpty ? thinking : '${presets.first['model_slug']}';
    List<String>? variants = [];
    for (final p in presets) {
      var v = !thinks(p) ? instant : '${p['title'] ?? ''}'.trim().toLowerCase();
      if (v != instant && !_presetEfforts.containsKey(v)) v = '${p['thinking_effort']}'; // a level AFH has no name for
      final (slug, effort) = resolve(base, v);
      if (slug != '${p['model_slug']}' || effort != (thinks(p) ? '${p['thinking_effort']}' : null) || variants!.contains(v)) {
        variants = null; // this version doesn't follow the usual shape: one model per slug instead
        break;
      }
      variants.add(v);
    }
    if (variants == null) {
      for (final slug in {for (final p in presets) '${p['model_slug']}'}) {
        if (out.any((m) => m.id == slug)) continue;
        final item = bySlug[slug]!;
        final lane = slug.contains('thinking') || _efforts(item).isNotEmpty ? 'Thinking' : 'Instant';
        out.add(_plain(item, '${name.isNotEmpty ? name : (item['title'] ?? slug)} $lane'.trim()));
      }
      continue;
    }
    final title = '${bySlug[base]!['title'] ?? ''}';
    out.add(WebModel(base, name.isNotEmpty ? name : (title.isNotEmpty ? title : base), variants.length > 1 ? variants : []));
  }
  return out;
}

/// GET /backend-api/models (and the work picker's /backend-api/tpp/models) → the models to offer: the
/// work family (sent as their -wm slug in a temporary chat, which does not count toward the plan's
/// usage), ChatGPT's own picker, the picker's categories on plans without either, and the alpha gates.
List<WebModel> chatgptChatModels(Map data, Map work, String Function(String) pretty) {
  final out = _workModels(data, work, pretty);
  final workCount = out.length;
  final items = [for (final i in (data['models'] as List? ?? const [])) if (i is Map && i['slug'] != null && '${i['slug']}'.isNotEmpty) i];
  final bySlug = {for (final i in items) '${i['slug']}': i};
  final chat = _pickerModels(data, bySlug);
  if (out.isNotEmpty) {
    for (final m in chat) {
      m.name = '${m.name} (chat)'; // beside the work family, the chat lane is labelled as such
    }
  }
  out.addAll(chat);
  final seen = {for (final m in out) ..._slugsOf(m)};
  if (chat.isEmpty) {
    for (final cat in (data['categories'] as List? ?? const [])) {
      if (cat is! Map) continue;
      final slug = '${cat['default_model'] ?? ''}';
      final item = bySlug[slug];
      if (item == null || seen.contains(slug) || (item['tags'] as List? ?? const []).contains('hidden')) continue;
      seen.add(slug);
      final title = '${item['title'] ?? ''}'.isNotEmpty ? '${item['title']}' : pretty(slug);
      final lane = '${cat['human_category_name'] ?? ''}'.trim();
      out.add(_plain(item, lane.isEmpty || title.toLowerCase().contains(lane.toLowerCase()) ? title : '$title $lane'));
    }
  }
  final alpha = {
    for (final g in (data['internal_groups'] as List? ?? const []))
      if (g is Map)
        for (final s in (g['model_ids'] as List? ?? const [])) '$s',
  };
  final newest = [...items]..sort((a, b) => '${b['slug']}'.compareTo('${a['slug']}'));
  for (final item in newest) {
    final slug = '${item['slug']}';
    if (seen.contains(slug) || _efforts(item).isEmpty || !(alpha.contains(slug) || slug.contains('alpha'))) continue;
    seen.add(slug);
    final n = slug.split('_').last;
    out.add(_plain(item, RegExp(r'^\d+$').hasMatch(n) ? 'GPT-5.6 Sol (alpha $n)' : 'GPT-5.6 Sol (alpha)'));
  }
  final first = '${data['default_model_slug'] ?? ''}';
  final rest = out.sublist(workCount);
  return [...out.take(workCount), ...rest.where((m) => _slugsOf(m).contains(first)), ...rest.where((m) => !_slugsOf(m).contains(first))];
}

// ---- reading the reply ----------------------------------------------------------------------

final _pua = RegExp('[-]');
final _puaSpan = RegExp('[\\s\\S]*?');
final _writing = RegExp(r':::writing\{[^}\n]*\}\n?');
final _writingLine = RegExp(r'^:::[ \t]*$\n?', multiLine: true);
final _partial = RegExp(r'(?:^|\n)(:{1,3}(?:writing(?:\{[^}\n]*)?|w|wr|wri|writ|writi|writin)?)$');

/// ChatGPT's own markers (citations, the writing block's fence) are not part of what it said.
String cleanVisibleText(String s) => s.replaceAll(_puaSpan, '').replaceAll(_pua, '').replaceAll(_writing, '').replaceAll(_writingLine, '');

/// Drops an unterminated marker or writing fence from the end of streamed text.
String holdBackPartialMarkup(String s) {
  final o = s.lastIndexOf('');
  if (o != -1 && !s.contains('', o)) s = s.substring(0, o);
  final m = _partial.firstMatch(s);
  return m == null ? s : s.substring(0, s.length - m[1]!.length);
}

String _flat(String s) => s.split(RegExp(r'\s+')).where((w) => w.isNotEmpty).join(' ');

class _Tracked {
  _Tracked(this.aside);
  final bool aside; // a progress note between rounds of thinking, shown with the thinking
  List parts = const [];
  bool done = false, checked = false, hid = false;
  String emitted = '', full = '', noted = '';
}

/// One piece read from the stream.
typedef WebPiece = ({String text, String reasoning});

/// Turns ChatGPT's stream frames (full messages, wrapped ones and patches) into text and thinking.
class WebReader {
  WebReader(this.skip);
  final Set<String> skip; // the ids of the messages we sent
  final _tracked = <String, _Tracked>{};
  final _meta = <String, Map<String, dynamic>>{};
  final _thoughts = <String, String>{};
  final _errored = <String>{};
  String _lastId = '', _tail = '';
  bool _reasoned = false;
  bool wrote = false; // some of the answer was shown
  Object? error; // what ChatGPT reported instead of (or in the middle of) the answer
  final _out = <WebPiece>[];

  void _text(String s) {
    wrote = true;
    _out.add((text: s, reasoning: ''));
  }

  void _think(String s) => _out.add((text: '', reasoning: s));

  /// The pieces one frame adds.
  List<WebPiece> feed(Map<String, dynamic> v) {
    _out.clear();
    _data(v);
    return List.of(_out);
  }

  /// Only notes and no reply: the last note is what it had to say, so it is the answer.
  String? get lastNote {
    if (wrote) return null;
    final notes = [for (final t in _tracked.values) if (t.noted.trim().isNotEmpty) t.noted.trim()];
    return notes.isEmpty ? null : notes.last;
  }

  bool _visible(Map m) {
    if ((m['author'] as Map?)?['role'] != 'assistant') return false;
    final content = m['content'] as Map?;
    final ct = content?['content_type'];
    if ((ct != 'text' && ct != 'multimodal_text') || content?['parts'] is! List) return false;
    final to = m['recipient'];
    if (to != null && to != '' && to != 'all') return false;
    final md = m['metadata'] as Map? ?? const {};
    final mt = md['message_type'];
    if (mt != null && mt != '' && mt != 'next' && mt != 'continue') return false;
    return md['is_visually_hidden_from_conversation'] != true;
  }

  void _emit(_Tracked t) {
    var raw = holdBackPartialMarkup(t.parts.whereType<String>().join());
    if (!t.done) {
      final p = raw.indexOf('');
      if (p != -1) raw = raw.substring(0, p);
    }
    var full = cleanVisibleText(raw);
    if (t.aside) {
      final note = full;
      full = '';
      if (note.startsWith(t.noted) && note.length > t.noted.length) {
        var d = note.substring(t.noted.length);
        if (t.noted.isEmpty) {
          d = d.trimLeft();
          if (d.isNotEmpty && _reasoned) d = '\n\n$d';
        }
        if (d.isNotEmpty) {
          t.noted = note;
          // ChatGPT often sends the same note again inside its thoughts: show it once
          final flat = _flat(note);
          if (_thoughts.values.any((x) => _flat(x).contains(flat))) {
            t.hid = true;
          } else {
            if (t.hid) {
              t.hid = false; // began like the thoughts but says more: show all of it
              d = (_reasoned ? '\n\n' : '') + note.trimLeft();
            }
            _reasoned = true;
            _think(d);
          }
        }
      }
    }
    t.full = full;
    if (full.trim().isEmpty) return;
    if (!t.checked) {
      // a reply can hold several messages, and the next one often starts by repeating the last word for word
      final body = full.trimLeft();
      for (final x in _tracked.values) {
        if (identical(x, t) || x.full.isEmpty) continue;
        final prev = x.full.trim();
        if (prev.length < 40) continue;
        if (prev.startsWith(body)) return; // so far a copy of what is already there: wait
        if (body.startsWith(prev)) {
          t.emitted = full.substring(0, full.length - body.length + prev.length); // skip the copy, keep what it adds
          break;
        }
      }
      t.checked = true;
    }
    if (!full.startsWith(t.emitted)) return;
    var delta = full.substring(t.emitted.length);
    if (delta.isEmpty) return;
    if (t.emitted.isEmpty) {
      if (_tail.isEmpty) {
        delta = delta.trimLeft();
      } else if (_tail[_tail.length - 1].trim().isNotEmpty && delta[0].trim().isNotEmpty) {
        delta = '\n\n$delta';
      }
      if (delta.isEmpty) return;
    }
    t.emitted = full;
    _tail = delta.length > 2 ? delta.substring(delta.length - 2) : delta;
    _text(delta);
  }

  void _message(Map<String, dynamic> m) {
    final id = m['id'];
    if (id is! String || id.isEmpty || skip.contains(id)) return;
    _meta[id] = m;
    final md = m['metadata'] as Map? ?? const {};
    final em = md['error_metadata'];
    if (em is Map && ('${em['error_code'] ?? ''}'.isNotEmpty || '${em['error_message'] ?? ''}'.isNotEmpty) && _errored.add(id)) {
      error ??= {'code': em['error_code'] ?? 'upstream_error', 'message': em['error_message'] ?? ''};
    }
    final content = m['content'] as Map? ?? const {};
    final ct = content['content_type'] ?? '';
    final assistant = (m['author'] as Map?)?['role'] == 'assistant';
    if (assistant && ct == 'thoughts' && content['thoughts'] is List) {
      final noted = {for (final x in _tracked.values) if (x.aside && x.noted.isNotEmpty) _flat(x.noted)};
      final txt = [
        for (final th in content['thoughts'] as List)
          if (th is Map)
            [
              for (final x in [th['summary'], th['content']])
                if (x is String && x.isNotEmpty && !noted.contains(_flat(x))) x,
            ].join('\n'),
      ].join('\n').trim();
      final prev = _thoughts[id] ?? '';
      if (txt.startsWith(prev) && txt.length > prev.length) {
        final chunk = (prev.isEmpty && _reasoned ? '\n' : '') + txt.substring(prev.length);
        _thoughts[id] = txt;
        _reasoned = true;
        _think(chunk);
      }
      return;
    }
    if (assistant && ct == 'reasoning_recap' && content['content'] is String && !_reasoned) {
      final recap = content['content'] as String;
      if (RegExp(r'^\s*(?:worked|thought|reasoned)\s+for\b', caseSensitive: false).hasMatch(recap)) return;
      _thoughts[id] = recap;
      _reasoned = true;
      _think(recap);
      return;
    }
    if (!_visible(m)) return;
    final t = _tracked[id] ??= _Tracked(m['channel'] == 'commentary' || md['is_thinking_preamble_message'] == true);
    t.parts = content['parts'] as List;
    final status = m['status'];
    if ((status is String && status.isNotEmpty && status != 'in_progress') || m['end_turn'] == true) t.done = true;
    _lastId = id;
    _emit(t);
  }

  void _data(Map<String, dynamic> v) {
    if (v['error'] != null && v['error'] != false && v['error'] != '') {
      error ??= v['error'];
      return;
    }
    if (v['type'] == 'server_ste_metadata') return;
    if (v['message'] is Map) return _message(Map<String, dynamic>.from(v['message'] as Map));
    final vv = v['v'];
    if (vv is Map && vv['message'] is Map) return _message(Map<String, dynamic>.from(vv['message'] as Map));
    final ops = v['o'] == 'patch' && vv is List ? vv : (vv != null ? [v] : const []);
    for (final op in ops) {
      if (op is! Map) continue;
      final path = op['p'] is String ? op['p'] as String : '/message/content/parts/0';
      final base = _meta[_lastId];
      if (base == null) continue;
      final at = RegExp(r'^/message/content/parts/(\d+)$').firstMatch(path);
      if (at != null && op['v'] is String) {
        final idx = int.parse(at[1]!);
        final content = Map<String, dynamic>.from(base['content'] as Map? ?? const {});
        final parts = List.of(content['parts'] as List? ?? const []);
        while (parts.length <= idx) {
          parts.add('');
        }
        parts[idx] = op['o'] == 'replace' ? op['v'] : (parts[idx] is String ? parts[idx] as String : '') + (op['v'] as String);
        base['content'] = {...content, 'content_type': content['content_type'] ?? 'text', 'parts': parts};
        _message(base);
      } else if (path == '/message/status' && op['v'] is String) {
        base['status'] = op['v'];
      } else if (path == '/message/metadata' && op['v'] is Map) {
        base['metadata'] = {...(base['metadata'] as Map? ?? const {}), ...(op['v'] as Map)};
        _message(base);
      } else if (path == '/message/end_turn') {
        base['end_turn'] = op['v'];
      }
    }
  }
}
