// A picture or video a tool makes (Higgsfield through Claude Code, or any server shaped like it): one card with
// the prompt, the model and the size, "Generating" while it waits, and the picture or video once it is ready.
// The same reading as the Windows app (web/js/chat.js: mediaJobs, genCard).
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/relay.dart' show J, asMap;
import '../core/l10n.dart';
import 'kit.dart';
import 'look.dart';
import 'mark.dart';
import 'media.dart';

final _gen = RegExp(r'(?:^|_)generate_(image|video|audio)s?(?:_batch)?$', caseSensitive: false);
final _poll = RegExp(r'(?:^|_)(?:jobs_wait|wait_for_jobs?|job_status|jobs_status)$', caseSensitive: false);
final _bad = RegExp(r'fail|error|cancel|nsfw|reject', caseSensitive: false);
final _videoUrl = RegExp(r'\.(mp4|m4v|webm|mov)(\?|#|$)', caseSensitive: false);

String? genKind(J p) => _gen.firstMatch('${p['name'] ?? ''}')?.group(1)?.toLowerCase();
bool _isPoll(J p) => _poll.hasMatch('${p['name'] ?? ''}');

Map<String, dynamic>? _json(J p) {
  final st = asMap(p['state']);
  final content = st['content'];
  String raw = '';
  if (content is List) {
    for (final c in content) {
      if (c is Map && c['type'] == 'text') {
        raw = '${c['text'] ?? ''}';
        break;
      }
    }
  }
  if (raw.isEmpty && st['output'] is String) raw = st['output'] as String;
  if (!raw.trimLeft().startsWith('{')) return null;
  try {
    final j = jsonDecode(raw);
    return j is Map<String, dynamic> ? j : null;
  } catch (_) {
    return null;
  }
}

// read again on every draw: a step's output grows in place while it runs, and these are a few hundred bytes
Map<String, dynamic>? _out(J p) => _json(p);

/// Every job the steps started or asked about: id -> {type, status, url, model, params, gen}.
Map<String, J> genJobs(List<J> tools) {
  final jobs = <String, J>{};
  for (final p in tools) {
    if (genKind(p) != null) {
      final j = _out(p);
      final list = j?['results'] is List ? j!['results'] as List : (j?['jobs'] is List ? j!['jobs'] as List : const []);
      for (final r in list) {
        if (r is! Map) continue;
        final id = '${r['id'] ?? r['job_id'] ?? ''}';
        if (id.isEmpty) continue;
        final was = jobs[id] ?? <String, dynamic>{};
        jobs[id] = {...was, 'id': id, 'gen': p['id'], 'type': r['type'] ?? genKind(p), 'status': r['status'] ?? 'pending', 'model': r['model'],
          'params': asMap(r['params']), 'url': r['result_url'] ?? r['url'] ?? was['url'] ?? ''};
      }
    } else if (_isPoll(p)) {
      final j = _out(p);
      for (final r in (j?['jobs'] is List ? j!['jobs'] as List : const [])) {
        if (r is! Map) continue;
        final id = '${r['job_id'] ?? r['id'] ?? ''}';
        if (id.isEmpty) continue;
        final was = jobs[id] ?? <String, dynamic>{'id': id, 'params': <String, dynamic>{}};
        jobs[id] = {...was, 'type': r['type'] ?? was['type'], 'status': r['status'] ?? was['status'], 'model': r['model'] ?? was['model'],
          'url': r['result_url'] ?? r['url'] ?? was['url'] ?? '', 'error': r['error'] ?? r['message'] ?? was['error']};
      }
    }
  }
  return jobs;
}

/// A step drawn as (or folded into) a media card instead of a line of its own.
bool genStep(J p, Map<String, J> jobs) {
  if (genKind(p) != null) return true;
  if (!_isPoll(p)) return false;
  final j = _out(p);
  final asked = asMap(asMap(p['state'])['input'])['jobs'];
  final list = j?['jobs'] is List ? j!['jobs'] as List : (asked is List ? asked : const []);
  final ids = [for (final r in list) if (r is Map) '${r['job_id'] ?? r['id'] ?? ''}'].where((x) => x.isNotEmpty).toList();
  return ids.isNotEmpty ? ids.every((id) => jobs[id]?['gen'] != null) : jobs.values.any((x) => x['gen'] != null);
}

bool genDone(J x) => '${x['url'] ?? ''}'.isNotEmpty && !_bad.hasMatch('${x['status'] ?? ''}');

/// The reply's words without a bare link to a picture the card above already shows.
String withoutLinks(String text, Set<String> shown) {
  if (shown.isEmpty) return text;
  return text.split('\n').where((l) => !shown.contains(l.trim().replaceAll(RegExp(r'^<|>$'), ''))).join('\n');
}

class GenCard extends StatelessWidget {
  const GenCard(this.p, this.jobs, {super.key, required this.live});
  final J p;
  final Map<String, J> jobs;
  final bool live;

  @override
  Widget build(BuildContext context) {
    final c = context.p;
    final kind = genKind(p) ?? 'image';
    final input = asMap(asMap(p['state'])['input']);
    final params = input['params'] is Map ? asMap(input['params']) : input;
    final mine = [for (final x in jobs.values) if (x['gen'] == p['id']) x];
    final first = mine.isEmpty ? <String, dynamic>{} : mine.first;
    final fp = asMap(first['params']);
    final prompt = '${fp['prompt'] ?? params['prompt'] ?? ''}'.trim();
    final name = '${p['name'] ?? ''}';
    final server = (name.startsWith('mcp__') ? name.substring(5).split('__').first : name.replaceAll(RegExp(r'_?generate_.*$', caseSensitive: false), ''))
        .replaceFirst(RegExp(r'^claude_ai_', caseSensitive: false), '').replaceAll('_', ' ');
    final model = '${first['model'] ?? ''}'.isNotEmpty ? '${first['model']}' : ('${params['model'] ?? ''}' == 'auto' ? '' : '${params['model'] ?? ''}');
    final ar = '${fp['aspect_ratio'] ?? params['aspect_ratio'] ?? ''}';
    final bits = [server, model, if (ar != 'auto') ar, '${params['resolution'] ?? ''}', if (params['duration'] != null) '${params['duration']} s']
        .where((x) => x.isNotEmpty).join(' · ');
    final failed = '${asMap(p['state'])['status']}' == 'error';
    final m = RegExp(r'^(\d+(?:\.\d+)?)\s*[:x/]\s*(\d+(?:\.\d+)?)$').firstMatch(ar);
    final ratio = m != null ? double.parse(m.group(1)!) / double.parse(m.group(2)!) : (kind == 'video' ? 16 / 9 : 1.0);

    Widget slot(J x) {
      final url = '${x['url'] ?? ''}';
      if (genDone(x)) {
        final video = '${x['type'] ?? kind}' == 'video' || _videoUrl.hasMatch(url);
        if (video) {
          return AspectRatio(
            aspectRatio: ratio,
            child: Material(
              color: Colors.black,
              child: InkWell(
                onTap: () => launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication),
                child: Center(child: Icon(LucideIcons.circlePlay, size: 54, color: Colors.white.withValues(alpha: .92))),
              ),
            ),
          );
        }
        final img = NetworkImage(url);
        return GestureDetector(
          onTap: () => viewImages(context, [img], 0),
          child: Image(image: img, fit: BoxFit.contain, width: double.infinity,
              loadingBuilder: (_, child, prog) => prog == null ? child : AspectRatio(aspectRatio: ratio, child: const SizedBox()),
              errorBuilder: (_, _, _) => AspectRatio(aspectRatio: ratio, child: Center(child: Icon(LucideIcons.imageOff, color: c.text3)))),
        );
      }
      final bad = failed || _bad.hasMatch('${x['status'] ?? ''}');
      final waiting = RegExp(r'wait|queue', caseSensitive: false).hasMatch('${x['status'] ?? ''}');
      final label = bad ? t("It didn't make it") : !live ? t('Still being made') : waiting ? t('Waiting in line') : t('Generating');
      return AspectRatio(
        aspectRatio: ratio,
        child: Container(
          decoration: BoxDecoration(
            gradient: RadialGradient(center: const Alignment(0, -1.2), radius: 1.1, colors: [c.accent.withValues(alpha: live && !bad ? .16 : .06), Colors.transparent]),
          ),
          child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
            if (bad) Icon(LucideIcons.circleAlert, color: c.bad, size: 26) else AfhLogo(width: 34, intro: false, working: live),
            const SizedBox(height: 10),
            Text(label, style: T.sub.copyWith(color: bad ? c.bad : c.text, fontWeight: FontWeight.w600)),
            if (!live && !bad) Padding(padding: const EdgeInsets.only(top: 4), child: Text(t('Ask to check on it and it shows here'), style: T.small.copyWith(color: c.text3))),
          ]),
        ),
      );
    }

    final single = mine.length == 1 && genDone(first) ? '${first['url']}' : '';
    return Container(
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(color: c.card, borderRadius: BorderRadius.circular(18), border: Border.all(color: c.line)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (mine.isEmpty) slot({'status': failed ? 'failed' : 'starting'}) else for (final x in mine) slot(x),
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 10, 6, 10),
          child: Row(children: [
            Container(
              width: 34, height: 34,
              decoration: BoxDecoration(color: c.soft, borderRadius: BorderRadius.circular(10)),
              child: Icon(kind == 'video' ? LucideIcons.video : LucideIcons.image, size: 17, color: c.text2),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(prompt.isEmpty ? t(kind == 'video' ? 'Video' : 'Picture') : prompt, maxLines: 2, overflow: TextOverflow.ellipsis,
                    style: T.sub.copyWith(color: c.text, fontWeight: FontWeight.w600)),
                if (bits.isNotEmpty) Text(bits, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: c.text3)),
              ]),
            ),
            if (single.isNotEmpty)
              IconButton(
                icon: Icon(LucideIcons.externalLink, size: 18, color: c.text2),
                onPressed: () => launchUrl(Uri.parse(single), mode: LaunchMode.externalApplication),
              ),
          ]),
        ),
      ]),
    );
  }
}
