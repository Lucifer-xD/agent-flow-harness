// The steps of a reply, read the way the Windows app reads them: what kind of step it is, the words for it,
// the file or program it is about, what a run of them added up to, and what one shows when it is opened.
import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../ui/diff.dart';
import '../ui/fileicons.dart';
import '../ui/md.dart';
import '../ui/media.dart';
import '../ui/zero.dart';
import 'thread.dart' show openThread;

String stepName(J p) => '${p['name'] ?? ''}'.toLowerCase();
J stepState(J p) => asMap(p['state']);
J stepInput(J p) => asMap(stepState(p)['input']);
J stepMeta(J p) => asMap(stepState(p)['metadata']);

bool stepRunning(J p) => const {'pending', 'running', 'streaming'}.contains('${stepState(p)['status']}');

/// A step that did not work: the tool failed, or the command it ran ended with an error or timed out.
/// A step you said no to is not a failure.
bool stepFailed(J p) {
  final md = stepMeta(p);
  if (md['rejected'] == true) return false;
  final exit = md['exit_code'];
  return '${stepState(p)['status']}' == 'error' || (exit is num && exit != 0) || md['timed_out'] == true;
}

/// edit, run, read, web or other.
String kindOf(String name) => RegExp(r'^(write|edit|multiedit|patch|apply_patch)$').hasMatch(name)
    ? 'edit'
    : RegExp(r'^(shell|bash|execute|exec|command)$').hasMatch(name)
    ? 'run'
    : RegExp(r'^(read|glob|grep|list|ls|search|find)$').hasMatch(name)
    ? 'read'
    : RegExp(r'web|fetch').hasMatch(name)
    ? 'web'
    : 'other';

bool planStep(String name) => RegExp(r'^(todo|todowrite|todoread|goal|question)$').hasMatch(name);

String? _pick(J o, List<String> keys) {
  for (final k in keys) {
    final v = o[k];
    if (v != null && '$v'.isNotEmpty) return '$v';
  }
  return null;
}

String stepPath(J p) => _pick(stepInput(p), const ['path', 'filePath', 'file_path', 'file']) ?? '${stepMeta(p)['path'] ?? stepMeta(p)['file'] ?? ''}';

String stepText(J p) {
  final st = stepState(p);
  return [for (final c in asList(st['content'])) if (c['type'] == 'text') '${c['text']}'].join('\n').trim();
}

String stepError(J p) {
  final e = stepState(p)['error'];
  return e is Map ? '${e['message'] ?? ''}' : (e is String ? e : '');
}

/// A patch for text that was replaced: the lines both share at the two ends stay as context.
String patchFromStrings(String a, String b) {
  final x = a.isEmpty ? <String>[] : a.split('\n'), y = b.isEmpty ? <String>[] : b.split('\n');
  var head = 0;
  while (head < x.length && head < y.length && x[head] == y[head]) {
    head++;
  }
  var tail = 0;
  while (tail < x.length - head && tail < y.length - head && x[x.length - 1 - tail] == y[y.length - 1 - tail]) {
    tail++;
  }
  final from = head > 3 ? head - 3 : 0, keep = tail > 3 ? 3 : tail;
  final out = <String>['@@ -${from + 1},${x.length - from - (tail - keep)} +${from + 1},${y.length - from - (tail - keep)} @@'];
  for (var i = from; i < head; i++) {
    out.add(' ${x[i]}');
  }
  for (var i = head; i < x.length - tail; i++) {
    out.add('-${x[i]}');
  }
  for (var i = head; i < y.length - tail; i++) {
    out.add('+${y[i]}');
  }
  for (var i = x.length - tail; i < x.length - tail + keep; i++) {
    out.add(' ${x[i]}');
  }
  return out.join('\n');
}

/// The file patches a step made: what the computer reported, else rebuilt from what the step was given.
List<J> toolPatches(J p) {
  final input = stepInput(p), md = stepMeta(p);
  if (stepFailed(p)) return const [];
  final files = asList(md['files']);
  if (files.isNotEmpty) return [for (final f in files) if ('${f['patch'] ?? ''}'.isNotEmpty) {'file': '${f['file']}', 'patch': '${f['patch']}'}];
  final file = stepPath(p);
  if ('${md['diff'] ?? ''}'.isNotEmpty) return [{'file': file, 'patch': '${md['diff']}'}];
  final patch = _pick(input, const ['patch', 'patchText', 'diff']);
  if (patch != null) return [{'file': file.isEmpty ? 'patch' : file, 'patch': patch}];
  final name = stepName(p);
  if (kindOf(name) != 'edit') return const [];
  if (name == 'write' && input['content'] is String) return [{'file': file, 'patch': patchFromStrings('', '${input['content']}')}];
  final b = _pick(input, const ['newString', 'new_string', 'new']);
  if (b != null) return [{'file': file, 'patch': patchFromStrings(_pick(input, const ['oldString', 'old_string', 'old']) ?? '', b)}];
  final edits = asList(input['edits']);
  return [
    for (final e in edits)
      {'file': file, 'patch': patchFromStrings(_pick(e, const ['oldString', 'old_string']) ?? '', _pick(e, const ['newString', 'new_string']) ?? '')},
  ];
}

(int, int) countPatch(String patch) {
  var a = 0, d = 0;
  for (final l in patch.split('\n')) {
    if (l.startsWith('+') && !l.startsWith('+++')) a++;
    if (l.startsWith('-') && !l.startsWith('---')) d++;
  }
  return (a, d);
}

/// What a step is, for one line: the words for it (done and while it runs), what it is on, and its icon.
class StepInfo {
  const StepInfo(this.past, this.now, this.target, {this.icon = LucideIcons.zap, this.mono = false, this.file, this.command});
  final String past, now, target;
  final IconData icon;
  final bool mono; // the target is code: a command, a pattern
  final String? file; // the file whose kind is the icon
  final String? command; // the command whose program is the icon
  String verb(bool live) => live ? now : past;
}

const _memoryVerbs = {'add': ('Remembered', 'Remembering'), 'remove': ('Forgot', 'Forgetting'), 'replace': ('Corrected memory', 'Correcting memory'), 'list': ('Checked memory', 'Checking memory')};
const _threadsVerbs = {
  'list': ('Looked through your threads', 'Looking through your threads'),
  'read': ('Read the thread', 'Reading the thread'),
  'outline': ('Listed the thread\'s messages', 'Listing the thread\'s messages'),
  'search': ('Searched the thread', 'Searching the thread'),
};

StepInfo describeStep(J p, {String? root}) {
  if (p['type'] == 'reasoning') {
    final ms = (p['took'] as num?)?.toInt() ?? _span(p);
    return StepInfo(ms > 900 ? t('Thought for {}', took(ms)) : t('Thoughts'), t('Thinking'), '', icon: LucideIcons.sparkles);
  }
  final name = stepName(p), input = stepInput(p), md = stepMeta(p);
  final path = stepPath(p);
  final where = path.isEmpty ? '' : shortPath(path, root);
  String s(String k) => '${input[k] ?? ''}'.trim();
  switch (name) {
    case 'write':
      return StepInfo(t('Wrote'), t('Writing'), where, icon: LucideIcons.filePlus, file: path);
    case 'edit' || 'multiedit':
      return StepInfo(t('Edited'), t('Editing'), where, icon: LucideIcons.filePen, file: path);
    case 'patch' || 'apply_patch':
      final files = asList(md['files']);
      final one = files.length == 1 ? '${files.first['file']}' : path;
      return StepInfo(t('Patched'), t('Patching'), files.length > 1 ? t('{} files', files.length) : shortPath(one, root), icon: LucideIcons.filePen, file: one.isEmpty ? null : one);
    case 'read':
      return StepInfo(t('Read'), t('Reading'), where, icon: LucideIcons.fileText, file: path);
    case 'shell' || 'bash' || 'exec' || 'command' || 'execute':
      final cmd = _pick(input, const ['command', 'cmd', 'code']) ?? '';
      final short = shortCommand(cmd).$1;
      return StepInfo(t('Ran'), t('Running'), short.isEmpty ? s('description') : short, icon: LucideIcons.terminal, mono: short.isNotEmpty, command: cmd);
    case 'grep' || 'search' || 'find':
      return StepInfo(t('Searched'), t('Searching'), _pick(input, const ['pattern', 'query']) ?? where, icon: LucideIcons.search, mono: true);
    case 'glob':
      return StepInfo(t('Found files'), t('Finding files'), s('pattern'), icon: LucideIcons.search, mono: true);
    case 'list' || 'ls':
      return StepInfo(t('Listed'), t('Listing'), where.isEmpty ? t('the project') : where, icon: LucideIcons.folder, file: null);
    case 'websearch' || 'web_search':
      return StepInfo(t('Searched the web'), t('Searching the web'), s('query'), icon: LucideIcons.globe);
    case 'webfetch' || 'web_fetch' || 'fetch':
      return StepInfo(t('Fetched'), t('Fetching'), Uri.tryParse(s('url'))?.host ?? s('url'), icon: LucideIcons.globe);
    case 'todo' || 'todowrite' || 'todoread':
      final todos = stepTodos(p);
      final done = todos.where((d) => d['status'] == 'completed').length, of = todos.where((d) => d['status'] != 'cancelled').length;
      final now = todos.where((d) => d['status'] == 'in_progress').firstOrNull;
      return StepInfo(
        md['read'] == true ? t('Checked the plan') : t('Updated the plan'),
        t('Planning'),
        todos.isEmpty ? '' : (of > 0 && done == of ? t('All {} done', of) : (now != null ? '${now['activeForm'] ?? now['content'] ?? ''}' : t('{} of {} done', done, of))),
        icon: LucideIcons.listChecks,
      );
    case 'question':
      return StepInfo(t('Asked'), t('Asking'), '${asMap(asList(md['questions'] ?? input['questions']).firstOrNull)['question'] ?? ''}', icon: LucideIcons.messageCircleQuestionMark);
    case 'goal':
      return StepInfo(
        switch (s('status')) { 'achieved' => t('Goal achieved'), 'blocked' => t('Goal blocked'), 'set' => t('Goal set'), 'progress' => t('Milestone'), _ => t('Goal') },
        t('Checking the goal'),
        _pick(input, const ['summary', 'text']) ?? '',
        icon: LucideIcons.target,
      );
    case 'subagent' || 'delegate' || 'task' || 'agent':
      final id = '${md['agent'] ?? _pick(input, const ['role', 'agent']) ?? ''}';
      final who = '${md['name'] ?? (id == 'general' ? 'Coder' : (id.isEmpty ? t('Subagent') : id[0].toUpperCase() + id.substring(1)))}';
      return StepInfo(who, who, _pick(input, const ['description', 'prompt']) ?? '', icon: LucideIcons.bot);
    case 'browser':
      return StepInfo(t('Browser'), t('Browser'), _host(_pick(input, const ['url', 'target', 'key', 'script', 'direction']) ?? ''), icon: LucideIcons.eye);
    case 'chrome':
      return StepInfo(t('Your browser'), t('Your browser'), _host(_pick(input, const ['url', 'tab', 'target', 'key', 'script', 'direction']) ?? ''), icon: LucideIcons.globe);
    case 'computer':
      final acts = asList(input['actions']);
      return StepInfo(
        t('Computer'),
        t('Computer'),
        _pick(input, const ['intent', 'title', 'app', 'key', 'text', 'direction']) ?? (acts.isNotEmpty ? t('{} steps', acts.length) : ''),
        icon: s('action') == 'teach' ? LucideIcons.bookOpen : LucideIcons.mousePointer2,
      );
    case 'design':
      return StepInfo(t('Showed designs'), t('Showing designs'), s('title'), icon: LucideIcons.palette);
    case 'memory' || 'remember':
      final v = _memoryVerbs[s('action')] ?? ('Updated the memory', 'Updating the memory');
      return StepInfo(t(v.$1), t(v.$2), _pick(input, const ['text', 'old']) ?? '', icon: LucideIcons.brain);
    case 'threads':
      final v = _threadsVerbs[s('action')] ?? ('Read your threads', 'Reading your threads');
      final title = '${asMap(md['thread'])['title'] ?? ''}';
      return StepInfo(t(v.$1), t(v.$2), title.isNotEmpty ? title : (_pick(input, const ['thread', 'query']) ?? '').replaceFirst(RegExp(r'^ses_\w+$'), ''), icon: LucideIcons.messagesSquare);
    case 'skill':
      return StepInfo(t('Loaded skill'), t('Loading skill'), _pick(input, const ['name', 'id']) ?? '', icon: LucideIcons.bookOpen);
    case 'harness':
      return StepInfo(t('AFH'), t('AFH'), _pick(input, const ['source', 'name', 'id', 'url']) ?? s('action'), icon: LucideIcons.plug);
  }
  if (name.startsWith('mcp__')) {
    // a connector's tool: "Higgsfield · Estimate image cost", not its raw name
    final bits = '${p['name']}'.substring(5).split('__');
    final srv = bits.first.replaceFirst(RegExp(r'^claude_ai_', caseSensitive: false), '').replaceAll('_', ' ');
    final words = bits.skip(1).join(' ').replaceAll('_', ' ').trim();
    final inner = input['params'] is Map ? asMap(input['params']) : input;
    final label = '$srv · ${words.isEmpty ? 'tool' : words[0].toUpperCase() + words.substring(1)}';
    return StepInfo(label, label, _pick(inner, const ['prompt', 'query', 'url', 'name', 'title', 'text']) ?? inner.values.whereType<String>().firstOrNull ?? '', icon: LucideIcons.plug);
  }
  final nice = name.replaceAll(RegExp(r'[_\-.]+'), ' ').trim();
  final label = nice.isEmpty ? t('Step') : nice[0].toUpperCase() + nice.substring(1);
  return StepInfo(label, label, input.values.whereType<String>().firstOrNull ?? '', icon: name.contains('_') || name.contains('.') ? LucideIcons.plug : LucideIcons.zap);
}

String _host(String v) => v.startsWith('http') ? (Uri.tryParse(v)?.host ?? v) : v;

int _span(J p) {
  final tm = asMap(p['time']);
  final a = (tm['created'] as num?)?.toInt(), b = (tm['completed'] as num?)?.toInt();
  return a != null && b != null && b > a ? b - a : 0;
}

List<J> stepTodos(J p) {
  final md = asList(stepMeta(p)['todos']);
  // an update that only names ids and statuses has nothing to read
  return [for (final x in md.isNotEmpty ? md : asList(stepInput(p)['todos'])) if ('${x['content'] ?? ''}'.trim().isNotEmpty) x];
}

/// The icon of a step: the file's own kind, the program a command runs, else the icon of what it does.
class StepIcon extends StatelessWidget {
  const StepIcon(this.p, this.info, {super.key, this.size = 16, this.bad = false});
  final J p;
  final StepInfo info;
  final double size;
  final bool bad;
  @override
  Widget build(BuildContext context) {
    final c = context.p;
    if (bad) return Icon(LucideIcons.circleAlert, size: size, color: c.bad);
    if (info.file != null && info.file!.isNotEmpty && fileKind(info.file!) != 'file') return FileIc(info.file!, size: size);
    if (info.command != null && commandKind(info.command!) != null) return CmdIc(info.command!, size: size);
    return Icon(info.icon, size: size, color: c.text3);
  }
}

/// What a run of steps added up to: "Edited 3 files", "Ran 2 commands"…, with an icon each.
class StepSum {
  final stats = <(IconData, String)>[];
  int failed = 0, steps = 0;
}

StepSum sumSteps(List<J> tools) {
  final edits = <String>{}, reads = <String>{};
  var runs = 0, searches = 0, web = 0, other = 0;
  final team = <String>[];
  final out = StepSum()..steps = tools.length;
  for (final p in tools) {
    final name = stepName(p);
    if (stepFailed(p)) out.failed++;
    if (planStep(name) || stepMeta(p)['rejected'] == true) continue; // planning and asking, or something you said no to: not work
    if (name == 'subagent' || name == 'delegate') {
      if (stepInput(p)['sessionID'] == null) team.add(describeStep(p).past);
      continue;
    }
    switch (kindOf(name)) {
      case 'edit':
        if (stepFailed(p)) continue; // an edit that failed changed nothing
        final ps = toolPatches(p);
        for (final x in ps) {
          if ('${x['file']}'.isNotEmpty && x['file'] != 'patch') edits.add('${x['file']}');
        }
        if (ps.isEmpty && stepPath(p).isNotEmpty) edits.add(stepPath(p));
      case 'read':
        if (name == 'read') {
          reads.add(stepPath(p));
        } else {
          searches++;
        }
      case 'run':
        runs++;
      case 'web':
        web++;
      default:
        other++;
    }
  }
  String n(int k, String one, String many) => k == 1 ? t(one) : t(many, k);
  if (team.isNotEmpty) out.stats.add((LucideIcons.bot, '${n(team.length, '1 subagent', '{} subagents')}: ${team.toSet().join(', ')}'));
  if (edits.isNotEmpty) out.stats.add((LucideIcons.filePen, n(edits.length, 'Edited 1 file', 'Edited {} files')));
  if (runs > 0) out.stats.add((LucideIcons.terminal, n(runs, 'Ran 1 command', 'Ran {} commands')));
  if (reads.isNotEmpty) out.stats.add((LucideIcons.fileText, n(reads.length, 'Read 1 file', 'Read {} files')));
  if (searches > 0) out.stats.add((LucideIcons.search, n(searches, 'Searched once', 'Searched {} times')));
  if (web > 0) out.stats.add((LucideIcons.globe, n(web, 'Browsed 1 page', 'Browsed {} pages')));
  if (other > 0) out.stats.add((LucideIcons.zap, n(other, '1 other step', '{} other steps')));
  return out;
}

/// m:ss since the reply began, for the margin of the log.
String stepClock(int ms) {
  if (ms < 0) return '';
  final s = (ms / 1000).round();
  String two(int v) => '$v'.padLeft(2, '0');
  return s >= 3600 ? '${s ~/ 3600}:${two((s % 3600) ~/ 60)}:${two(s % 60)}' : '${s ~/ 60}:${two(s % 60)}';
}

// ---- what a step shows when it is opened ------------------------------------------------------------

class StepBody extends StatelessWidget {
  const StepBody(this.s, this.x, {super.key, required this.live});
  final ThreadStore s;
  final J x;
  final bool live;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    if (x['type'] == 'reasoning') return Md('${x['text']}', style: T.sub.copyWith(color: p.text2, height: 1.55));
    final name = stepName(x), st = stepState(x), input = stepInput(x), md = stepMeta(x);
    final err = stepError(x);
    final said = stepText(x);
    final out = said.trim() == err.trim() ? '' : said; // a failed step often says its error twice
    final failed = stepFailed(x);
    final code = T.code.copyWith(color: p.text2, fontSize: 12, height: 1.6);
    Widget scroll(String text, {double max = 240, TextStyle? style}) => ConstrainedBox(
      constraints: BoxConstraints(maxHeight: max),
      child: SingleChildScrollView(
        reverse: live,
        child: SizedBox(
          width: double.infinity,
          child: SelectableText(text.length > 12000 ? '…${text.substring(text.length - 12000)}' : text, textDirection: TextDirection.ltr, style: style ?? code),
        ),
      ),
    );
    Widget errorLine() => Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: SelectableText(err, style: code.copyWith(color: p.bad)),
    );

    if (kindOf(name) == 'run') {
      final cmd = '${input['command'] ?? input['cmd'] ?? input['code'] ?? ''}';
      final exit = md['exit_code'];
      final text = tidyOutput([if (err.isNotEmpty) err, if (out.isNotEmpty) out].join('\n'));
      final folder = baseName(s.dir);
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: double.infinity,
            child: SelectableText.rich(
              TextSpan(children: [
                if (folder.isNotEmpty) TextSpan(text: '$folder › ', style: code.copyWith(color: p.text3)),
                TextSpan(text: cmd, style: code.copyWith(color: p.text)),
              ]),
              textDirection: TextDirection.ltr,
            ),
          ),
          if (text.isNotEmpty) ...[const SizedBox(height: 4), scroll(text, max: 260)],
          const SizedBox(height: 8),
          Row(
            children: [
              if (!live)
                _Chip(
                  failed ? (md['timed_out'] == true ? t('Timed out') : (exit is num ? '${t('Failed')} · ${t('exit {}', exit)}' : t('Failed'))) : t('Done'),
                  failed ? p.bad : p.good,
                  failed ? p.delFill : p.addFill,
                )
              else
                _Chip(t('Running'), p.text2, p.soft),
              const Spacer(),
              _Copy([cmd, if (text.isNotEmpty) text].join('\n')),
            ],
          ),
        ],
      );
    }

    final patches = toolPatches(x);
    if (patches.isNotEmpty) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final f in patches) ...[
            if (patches.length > 1)
              Padding(
                padding: const EdgeInsets.only(top: 4, bottom: 4),
                child: Row(
                  children: [
                    FileIc('${f['file']}', size: 14),
                    const SizedBox(width: 7),
                    Expanded(child: Text(shortPath('${f['file']}', s.dir), maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, textAlign: Directionality.of(context) == TextDirection.rtl ? TextAlign.right : TextAlign.left, style: T.tiny.copyWith(color: p.text2))),
                    Plus(countPatch('${f['patch']}').$1, countPatch('${f['patch']}').$2, size: 11.5),
                  ],
                ),
              ),
            ClipRRect(borderRadius: BorderRadius.circular(12), child: DiffView('${f['patch']}', lang: langOf('${f['file']}'), max: 320)),
          ],
        ],
      );
    }

    if (failed && err.isNotEmpty && out.isEmpty) return errorLine();

    if (name == 'read' && md['directory'] != true && out.isNotEmpty) {
      final nums = <String>[], lines = <String>[];
      for (final row in out.split('\n').take(600)) {
        final m = RegExp(r'^(\d+): ?(.*)$').firstMatch(row);
        if (m != null) {
          nums.add(m[1]!);
          lines.add(m[2]!);
        }
      }
      if (nums.isNotEmpty) {
        final file = '${md['path'] ?? input['path'] ?? ''}';
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _Sub(
              md['total_lines'] != null ? t('lines {} to {} of {}', nums.first, nums.last, md['total_lines']) : t('{} lines', nums.length),
              copy: lines.join('\n'),
            ),
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 280),
              child: SingleChildScrollView(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(nums.join('\n'), textAlign: TextAlign.end, textDirection: TextDirection.ltr, style: code.copyWith(color: p.text3)),
                    const SizedBox(width: 10),
                    Expanded(
                      child: SingleChildScrollView(
                        scrollDirection: Axis.horizontal,
                        child: Text.rich(TextSpan(children: paint(lines.join('\n'), langOf(file), p)), textDirection: TextDirection.ltr, softWrap: false, style: code.copyWith(color: p.text)),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        );
      }
    }

    if (name == 'grep' && out.isNotEmpty) {
      final files = <String, List<(String, String)>>{};
      for (final row in out.split('\n')) {
        final m = RegExp(r'^(.*?):(\d+): ?(.*)$').firstMatch(row);
        if (m != null) (files[m[1]!] ??= []).add((m[2]!, m[3]!.trimLeft()));
      }
      if (files.isNotEmpty) {
        final total = files.values.fold<int>(0, (n, v) => n + v.length);
        var shown = 0;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _Sub('${total == 1 ? t('1 match') : t('{} matches', total)} · ${files.length == 1 ? t('in 1 file') : t('in {} files', files.length)}', copy: out),
            for (final e in files.entries)
              if (shown < 40) ...[
                Padding(
                  padding: const EdgeInsets.only(top: 6, bottom: 2),
                  child: Row(
                    children: [
                      FileIc(e.key, size: 14),
                      const SizedBox(width: 7),
                      Expanded(child: Text(shortPath(e.key, s.dir), maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, textAlign: Directionality.of(context) == TextDirection.rtl ? TextAlign.right : TextAlign.left, style: T.tiny.copyWith(color: p.text, fontWeight: FontWeight.w600))),
                      Text('${e.value.length}', style: T.tiny.copyWith(color: p.text3)),
                    ],
                  ),
                ),
                for (final (no, text) in e.value)
                  if (shown++ < 40)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 1),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        textDirection: TextDirection.ltr,
                        children: [
                          SizedBox(width: 34, child: Text(no, textAlign: TextAlign.end, style: code.copyWith(color: p.text3, fontSize: 11.5))),
                          const SizedBox(width: 9),
                          Expanded(child: Text.rich(TextSpan(children: _marked(text, '${input['pattern'] ?? ''}', p)), maxLines: 2, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, style: code.copyWith(fontSize: 11.5))),
                        ],
                      ),
                    ),
              ],
            if (total > 40) _Sub(t('and {} more', total - 40)),
          ],
        );
      }
    }

    if ((name == 'glob' || name == 'list' || name == 'ls') && out.isNotEmpty) {
      final rows = [for (final r in out.split('\n')) if (r.trim().isNotEmpty && !r.startsWith('(more')) r.trim()];
      if (rows.isNotEmpty && !rows.first.startsWith('No files match')) {
        final n = (md['count'] as num?)?.toInt() ?? rows.length;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _Sub(n == 1 ? t('1 file') : t('{} files', n), copy: out),
            for (final f in rows.take(30))
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 3),
                child: Row(
                  children: [
                    f.endsWith('/') || f.endsWith('\\') ? const FileIc('', kind: 'folder', size: 14) : FileIc(f, size: 14),
                    const SizedBox(width: 8),
                    Expanded(child: Text(shortPath(f, s.dir), maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, textAlign: Directionality.of(context) == TextDirection.rtl ? TextAlign.right : TextAlign.left, style: code.copyWith(color: p.text))),
                  ],
                ),
              ),
            if (rows.length > 30) _Sub(t('and {} more', rows.length - 30)),
          ],
        );
      }
    }

    final results = asList(md['results']);
    if (results.isNotEmpty && RegExp('web.?search').hasMatch(name)) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _Sub(t('{} results', results.length)),
          for (final r in results.take(8))
            Press(
              onTap: '${r['url'] ?? ''}'.startsWith('http') ? () => launchUrl(Uri.parse('${r['url']}'), mode: LaunchMode.externalApplication) : null,
              scale: .99,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('${r['title'] ?? Uri.tryParse('${r['url']}')?.host ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis, style: T.sub.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                    Text(Uri.tryParse('${r['url']}')?.host ?? '${r['url'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.accent)),
                    if ('${r['snippet'] ?? ''}'.isNotEmpty) Text('${r['snippet']}', maxLines: 3, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text2)),
                  ],
                ),
              ),
            ),
        ],
      );
    }

    if (RegExp('fetch').hasMatch(name) && '${md['url'] ?? ''}'.isNotEmpty && out.isNotEmpty) {
      final host = Uri.tryParse('${md['url']}')?.host ?? '${md['url']}';
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _Sub([if ('${md['title'] ?? ''}'.isNotEmpty) '${md['title']}', host, if (md['status'] != null) 'HTTP ${md['status']}'].join(' · '), copy: out),
          scroll(out.length > 6000 ? '${out.substring(0, 6000)}\n…' : out, style: T.small.copyWith(color: p.text2, height: 1.5)),
        ],
      );
    }

    if (name == 'todo' || name == 'todowrite' || name == 'todoread') {
      final todos = stepTodos(x);
      if (todos.isNotEmpty) {
        return Column(
          children: [
            for (final d in todos)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(top: 2),
                      child: Icon(
                        switch ('${d['status']}') { 'completed' => LucideIcons.circleCheck, 'in_progress' => LucideIcons.circleDot, 'cancelled' => LucideIcons.circleX, _ => LucideIcons.circle },
                        size: 16,
                        color: d['status'] == 'completed' ? p.good : (d['status'] == 'in_progress' ? p.text : p.text3),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        '${d['status'] == 'in_progress' && d['activeForm'] != null ? d['activeForm'] : (d['content'] ?? d['text'] ?? '')}',
                        style: T.sub.copyWith(color: d['status'] == 'completed' || d['status'] == 'cancelled' ? p.text3 : p.text, decoration: d['status'] == 'completed' ? TextDecoration.lineThrough : null),
                      ),
                    ),
                  ],
                ),
              ),
          ],
        );
      }
    }

    if (name == 'question') {
      final qs = asList(md['questions'] ?? input['questions']);
      final raw = md['answers'];
      if (qs.isNotEmpty) {
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (final (i, q) in qs.indexed)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('${q['question'] ?? ''}', style: T.sub.copyWith(color: p.text2)),
                    Text(_answer(raw, i, '${q['question']}') ?? (md['dismissed'] == true ? t('Skipped') : '—'), style: T.sub.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                  ],
                ),
              ),
          ],
        );
      }
    }

    if (name == 'goal') {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if ('${input['summary'] ?? input['text'] ?? ''}'.isNotEmpty) Text('${input['summary'] ?? input['text']}', style: T.sub.copyWith(color: p.text)),
          if ('${input['criteria'] ?? ''}'.isNotEmpty) Text(t('Done when {}', '${input['criteria']}'), style: T.small.copyWith(color: p.text2)),
          if ('${input['evidence'] ?? ''}'.isNotEmpty) ...[const SizedBox(height: 6), scroll('${input['evidence']}', max: 160)],
        ],
      );
    }

    // anything else: what it was given, and what came back
    final images = [for (final c in asList(st['content'])) if (c['type'] == 'image' && '${c['data'] ?? c['uri'] ?? ''}'.isNotEmpty) c];
    final child = asList(s.children).where((c) => '${c['id']}' == '${md['sessionID'] ?? md['child'] ?? md['sessionId']}').firstOrNull;
    final args = [for (final e in input.entries) if (e.value != null && '${e.value}'.isNotEmpty) e];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final e in args.take(8))
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 2),
            child: Text.rich(
              TextSpan(children: [
                TextSpan(text: '${e.key}  ', style: code.copyWith(color: p.text3)),
                TextSpan(text: _short(e.value), style: code.copyWith(color: p.text)),
              ]),
              maxLines: 6,
              overflow: TextOverflow.ellipsis,
            ),
          ),
        if (args.isNotEmpty && (out.isNotEmpty || images.isNotEmpty || err.isNotEmpty)) const SizedBox(height: 8),
        if (err.isNotEmpty) errorLine(),
        for (final img in images) ...[_StepImage(s, img), const SizedBox(height: 8)],
        if (out.isNotEmpty) scroll(out, max: 220),
        if (out.isEmpty && images.isEmpty && err.isEmpty && args.isEmpty) Text(live ? t('Still running…') : t('Nothing came back.'), style: T.small.copyWith(color: p.text3)),
        if (out.isNotEmpty) Align(alignment: AlignmentDirectional.centerEnd, child: _Copy(out)),
        if (child != null) ...[
          const SizedBox(height: 8),
          Btn(t('Open its thread'), small: true, kind: Kind.soft, icon: LucideIcons.arrowUpRight, onTap: () => openThread(context, s.hub, '${child['id']}')),
        ],
      ],
    );
  }
}

String _short(Object? v) {
  final text = v is String ? v : '$v';
  return text.length > 400 ? '${text.substring(0, 400)}…' : text;
}

/// The answer you gave to question `i`: the newer list of {selected, other}, or the older {question: answer}.
String? _answer(Object? raw, int i, String question) {
  if (raw is List && i < raw.length) {
    final a = asMap(raw[i]);
    final said = [...asList0(a['selected']), if ('${a['other'] ?? ''}'.isNotEmpty) '"${a['other']}"'].join(', ');
    return said.isEmpty ? null : said;
  }
  if (raw is Map && raw[question] != null) return '${raw[question]}';
  return null;
}

List<String> asList0(Object? v) => v is List ? [for (final x in v) '$x'] : const [];

/// A found line with what was searched for marked in it (when the pattern is plain text).
List<TextSpan> _marked(String text, String pattern, Pal p) {
  final plain = pattern.isNotEmpty && !RegExp(r'[\\^$.|?*+()\[\]{}]').hasMatch(pattern);
  final at = plain ? text.toLowerCase().indexOf(pattern.toLowerCase()) : -1;
  if (at < 0) return [TextSpan(text: text, style: TextStyle(color: p.text2))];
  return [
    TextSpan(text: text.substring(0, at), style: TextStyle(color: p.text2)),
    TextSpan(text: text.substring(at, at + pattern.length), style: TextStyle(color: p.text, fontWeight: FontWeight.w700, backgroundColor: p.warn.withValues(alpha: .22))),
    TextSpan(text: text.substring(at + pattern.length), style: TextStyle(color: p.text2)),
  ];
}

class _Chip extends StatelessWidget {
  const _Chip(this.text, this.color, this.fill);
  final String text;
  final Color color, fill;
  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 2),
    decoration: BoxDecoration(color: fill, borderRadius: BorderRadius.circular(99)),
    child: Text(text, style: T.tiny.copyWith(color: color, fontWeight: FontWeight.w600)),
  );
}

/// A quiet line over what a step found: how much of it there is, and a copy of it.
class _Sub extends StatelessWidget {
  const _Sub(this.text, {this.copy});
  final String text;
  final String? copy;
  @override
  Widget build(BuildContext context) => Row(
    children: [
      Expanded(child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: context.p.text3))),
      if (copy != null) _Copy(copy!),
    ],
  );
}

class _Copy extends StatelessWidget {
  const _Copy(this.text);
  final String text;
  @override
  Widget build(BuildContext context) => Ic(LucideIcons.copy, size: 30, icon_: 14, color: context.p.text3, tip: t('Copy'), onTap: () => copyText(context, text));
}

class _StepImage extends StatelessWidget {
  const _StepImage(this.s, this.c);
  final ThreadStore s;
  final J c;
  @override
  Widget build(BuildContext context) {
    final uri = '${c['uri'] ?? c['data']}';
    final shot = Shot.remote({'uri': uri.startsWith('data:') || uri.startsWith('file:') ? uri : 'data:${c['mime'] ?? 'image/png'};base64,$uri', 'name': 'picture.png'}, s.pc);
    if (shot.image == null) return const SizedBox();
    return Press(
      onTap: () => viewImages(context, [shot.image!], 0),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(15),
        child: Image(image: shot.image!, errorBuilder: (_, _, _) => const SizedBox()),
      ),
    );
  }
}
