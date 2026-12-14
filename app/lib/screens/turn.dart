// One reply of a thread: words as words, and the steps between them as one quiet line each.
import 'package:flutter/material.dart';
import 'package:share_plus/share_plus.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../core/voice.dart';
import '../ui/badge.dart';
import '../ui/convo.dart';
import '../ui/diff.dart';
import '../ui/zero.dart';
import '../ui/md.dart';
import '../ui/media.dart';
import '../ui/gen.dart';
import 'thread.dart' show openThread;

bool _running(J part) => const {'pending', 'running'}.contains('${asMap(part['state'])['status']}');
bool _failed(J part) => '${asMap(part['state'])['status']}' == 'error';

IconData stepIcon(String tool) => switch (tool) {
  'shell' || 'bash' => LucideIcons.terminal,
  'read' => LucideIcons.fileText,
  'write' => LucideIcons.filePlus,
  'edit' || 'multiedit' || 'patch' => LucideIcons.filePen,
  'glob' || 'grep' => LucideIcons.search,
  'list' || 'ls' => LucideIcons.folder,
  'todo' || 'todowrite' => LucideIcons.listTodo,
  'websearch' || 'web_search' || 'webfetch' || 'web_fetch' || 'fetch' => LucideIcons.globe,
  'subagent' || 'delegate' || 'task' => LucideIcons.users,
  'question' => LucideIcons.messageCircleQuestionMark,
  'design' => LucideIcons.palette,
  'browser' || 'chrome' => LucideIcons.globe,
  'computer' => LucideIcons.mouse,
  'threads' => LucideIcons.messagesSquare,
  'skill' => LucideIcons.sparkles,
  'memory' || 'remember' => LucideIcons.brain,
  'goal' => LucideIcons.target,
  _ => LucideIcons.wrench,
};

class Turn extends StatelessWidget {
  const Turn(this.s, this.msgs, {super.key, required this.last, required this.onFork, required this.onChanges});
  final ThreadStore s;
  final List<TMsg> msgs;
  final bool last;
  final VoidCallback onFork, onChanges;

  String get _text => [
    for (final m in msgs)
      for (final x in m.parts)
        if (x['type'] == 'text') '${x['text']}'.trim(),
  ].where((x) => x.isNotEmpty).join('\n\n');

  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: Listenable.merge(msgs), builder: (c, _) => _body(c));

  Widget _body(BuildContext context) {
    final p = context.p;
    final live = last && s.running;
    final out = <Widget>[];
    // every step on a card of its own, in the order it happened; new ones rise in while it works
    void step(J x) {
      final on = live && (x['type'] == 'tool' ? _running(x) : x['live'] == true);
      final card = _StepCard(s, x, key: ValueKey('${x['id'] ?? x.hashCode}'), live: on);
      out.add(Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: live ? Rise(0, dy: 22, child: card) : card));
    }

    // pictures and videos a tool makes: one card each, the asking-again steps only move it along
    final jobs = genJobs([for (final m in msgs) for (final x in m.parts) if (x['type'] == 'tool') x]);
    final shown = {for (final j in jobs.values) if (genDone(j)) '${j['url']}'};
    for (final m in msgs) {
      for (final x in m.parts) {
        if (x['type'] == 'text') {
          final text = withoutLinks('${x['text']}', shown).trim();
          if (text.isEmpty) continue;
          out.add(
            Padding(
              padding: EdgeInsets.only(top: out.isEmpty ? 2 : 8, bottom: 6),
              child: FlowText(text, live: live && m.live && x['live'] != false && identical(m, msgs.last)),
            ),
          );
        } else if (x['type'] == 'tool' && genStep(x, jobs)) {
          if (genKind(x) == null) continue;
          out.add(Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: GenCard(x, jobs, live: live)));
        } else if (x['type'] == 'reasoning') {
          if ('${x['text']}'.trim().isNotEmpty || (live && x['live'] == true)) step(x);
        } else if (x['type'] == 'tool') {
          step(x);
        }
      }
      if (m.d['error'] != null && '${m.d['error']}'.isNotEmpty) {
        final e = m.d['error'];
        out.add(
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Note(e is Map ? '${e['message'] ?? e}' : '$e', icon: LucideIcons.circleAlert, color: p.bad),
          ),
        );
      }
    }
    if (live && out.isEmpty) out.add(QuietLine(t('Thinking'), live: true));
    final done = msgs.last;
    final time = asMap(done.d['time']);
    final first = (asMap(msgs.first.d['time'])['created'] as num?)?.toInt(), end = ((time['completed'] ?? time['created']) as num?)?.toInt();
    final files = live ? const <J>[] : _files();
    return Padding(
      padding: const EdgeInsets.fromLTRB(gutter, 10, gutter, 6),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ...out,
          if (files.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 10, bottom: 4),
              child: _FilesCard(files, root: s.dir, onTap: onChanges),
            ),
          if (!live && _text.isNotEmpty)
            Transform.translate(
              offset: Offset(Directionality.of(context) == TextDirection.rtl ? 9 : -9, 0),
              child: Row(
                children: [
                  ReplyBtn(LucideIcons.copy, () => copyText(context, _text), tip: t('Copy')),
                  ListenableBuilder(
                    listenable: Voice.i,
                    builder: (c, _) {
                      final on = Voice.i.speaking == done.id;
                      return ReplyBtn(on ? LucideIcons.square : LucideIcons.volume2, () => on ? Voice.i.hush() : Voice.i.speak(done.id, _text), tip: t('Read aloud'), on: on);
                    },
                  ),
                  ReplyBtn(
                    LucideIcons.ellipsis,
                    () => actions(context, [
                      Act(t('Select text'), LucideIcons.textSelect, () => selectSheet(context, _text)),
                      Act(t('Share'), LucideIcons.share2, () => SharePlus.instance.share(ShareParams(text: _text))),
                      Act(t('Fork the thread'), LucideIcons.gitBranch, onFork),
                    ]),
                    tip: t('More'),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Text(
                      textAlign: TextAlign.end,
                      [s.hub.modelName(done.d['model']), if (first != null && end != null && end > first) took(end - first)].join(' · '),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: T.tiny.copyWith(color: p.text3),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  /// The files this reply changed, with how much.
  List<J> _files() {
    final out = <String, J>{};
    for (final m in msgs) {
      for (final x in m.parts) {
        if (x['type'] != 'tool' || _failed(x)) continue;
        final md = asMap(asMap(x['state'])['metadata']);
        final patch = '${md['diff'] ?? ''}';
        if (patch.isEmpty) continue;
        final path = '${md['path'] ?? md['file']}';
        final f = out.putIfAbsent(path, () => {'file': path, 'additions': 0, 'deletions': 0});
        for (final l in parsePatch(patch)) {
          if (l.kind == '+') f['additions'] = (f['additions'] as int) + 1;
          if (l.kind == '-') f['deletions'] = (f['deletions'] as int) + 1;
        }
      }
    }
    return out.values.toList();
  }
}

class _FilesCard extends StatelessWidget {
  const _FilesCard(this.files, {required this.root, required this.onTap});
  final List<J> files;
  final String root;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Panel(
      onTap: onTap,
      pad: const EdgeInsets.fromLTRB(14, 6, 14, 6),
      child: Column(
        children: [
          for (final f in files.take(4))
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 7),
              child: Row(
                children: [
                  Icon(fileIcon('${f['file']}'), size: 16, color: fileColor('${f['file']}', p) ?? p.text3),
                  const SizedBox(width: 11),
                  Expanded(
                    child: Text(shortPath('${f['file']}', root), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.sub.copyWith(color: p.text, fontWeight: FontWeight.w500)),
                  ),
                  const SizedBox(width: 10),
                  Plus(f['additions'] as int, f['deletions'] as int),
                ],
              ),
            ),
          if (files.length > 4)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(children: [Text(t('and {} more', files.length - 4), style: T.small.copyWith(color: p.text3))]),
            ),
        ],
      ),
    );
  }
}

String _output(J part) {
  final st = asMap(part['state']);
  final text = [for (final c in asList(st['content'])) if (c['type'] == 'text') '${c['text']}'].join('\n').trim();
  final err = asMap(st['error'])['message'] ?? (st['error'] is String ? st['error'] : null);
  return [if (err != null) '$err', if (text.isNotEmpty) text].join('\n');
}

/// One step of a reply on a card of its own, the way the Windows app lists them: what kind of step it is, what it
/// worked on, and, opened, what it did (the command with its output, the lines an edit changed, the thought).
/// Open while it runs, one line once it is done; a tap opens or closes it.
class _StepCard extends StatefulWidget {
  const _StepCard(this.s, this.x, {super.key, required this.live});
  final ThreadStore s;
  final J x;
  final bool live;
  @override
  State<_StepCard> createState() => _StepCardState();
}

class _StepCardState extends State<_StepCard> {
  bool? _open; // the user's own choice; until there is one, open while it runs
  J get x => widget.x;

  /// The kind of step, what it was on, and whether that is code (a command, a pattern).
  (String, String, bool) _names(String name, J input) {
    String s(String k) => '${input[k] ?? ''}'.trim();
    if (x['type'] != 'tool') {
      final ms = (x['took'] as num?)?.toInt() ?? 0;
      return (t('Thinking'), widget.live ? t('Working it out') : (ms > 900 ? t('Thought for {}', took(ms)) : t('Thoughts')), false);
    }
    final path = [s('path'), s('file'), s('filePath')].firstWhere((v) => v.isNotEmpty, orElse: () => '');
    final where = path.isEmpty ? '' : shortPath(path, widget.s.dir);
    final label = stepLabel(name, input, live: widget.live, root: widget.s.dir);
    switch (name) {
      case 'shell' || 'bash':
        final cmd = s('command').split('\n').first;
        return (s('description').isNotEmpty ? s('description') : t('Command'), cmd.isEmpty ? label : cmd, cmd.isNotEmpty);
      case 'read':
        return (t('Read a file'), where.isEmpty ? label : where, false);
      case 'write':
        return (t('New file'), where.isEmpty ? label : where, false);
      case 'edit' || 'multiedit' || 'patch':
        return (t('Edit'), where.isEmpty ? label : where, false);
      case 'glob' || 'grep':
        return (t('Search'), s('pattern').isEmpty ? label : s('pattern'), s('pattern').isNotEmpty);
      case 'list' || 'ls':
        return (t('Folder'), where.isEmpty ? t('the project') : where, false);
      case 'websearch' || 'web_search':
        return (t('Web search'), s('query').isEmpty ? label : s('query'), false);
      case 'webfetch' || 'web_fetch' || 'fetch':
        return (t('Web page'), Uri.tryParse(s('url'))?.host ?? s('url'), false);
      case 'todo' || 'todowrite':
        final todos = asList(input['todos']);
        final done = todos.where((d) => d['status'] == 'completed').length;
        return (t('Plan'), todos.isEmpty ? label : t('{} of {} done', done, todos.length), false);
    }
    final kind = switch (name) {
      'browser' || 'chrome' => t('Browser'),
      'computer' => t('Computer'),
      'subagent' || 'delegate' || 'task' => t('Subagent'),
      'memory' || 'remember' => t('Memory'),
      'skill' => t('Skill'),
      'threads' => t('Threads'),
      'question' => t('Question'),
      'design' => t('Design'),
      'goal' => t('Goal'),
      _ => t('Tool'),
    };
    return (kind, label, false);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final live = widget.live;
    final tool = x['type'] == 'tool';
    final name = tool ? '${x['name']}' : '';
    final st = asMap(x['state']);
    final input = asMap(st['input']);
    final md = asMap(st['metadata']);
    final bad = tool && _failed(x);
    final shell = name == 'shell' || name == 'bash';
    final ms = (md['duration_ms'] as num?)?.toInt() ?? (x['took'] as num?)?.toInt();
    final patch = tool && !bad ? '${md['diff'] ?? ''}' : '';
    var add = 0, del = 0;
    for (final l in patch.isEmpty ? const <DiffLine>[] : parsePatch(patch)) {
      if (l.kind == '+') add++;
      if (l.kind == '-') del++;
    }
    final open = _open ?? live;
    final (kind, what, mono) = _names(name, input);
    return AnimatedContainer(
      duration: med,
      curve: Curves.easeOutQuint,
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        color: shell ? p.code : p.card,
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: p.text.withValues(alpha: live ? .8 : 0), width: 1.5),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Press(
            onTap: () => setState(() => _open = !open),
            scale: .985,
            child: Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(10, 9, 14, 9),
              child: Row(
                children: [
                  AnimatedContainer(
                    duration: med,
                    width: 32,
                    height: 32,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(color: bad ? p.delFill : p.soft, borderRadius: BorderRadius.circular(11)),
                    child: live
                        ? const Busy(size: 10)
                        : Icon(tool ? stepIcon(name) : LucideIcons.lightbulb, size: 16, color: bad ? p.bad : p.text2),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(kind, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: bad ? p.bad : p.text3)),
                        const SizedBox(height: 1),
                        Text(
                          what,
                          maxLines: open ? 3 : 1,
                          overflow: TextOverflow.ellipsis,
                          textDirection: mono ? TextDirection.ltr : null,
                          style: mono ? T.code.copyWith(color: p.text, fontSize: 12.5, fontWeight: FontWeight.w500) : T.row.copyWith(color: p.text, fontSize: 14.5, fontWeight: FontWeight.w600),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 10),
                  if (patch.isNotEmpty)
                    Plus(add, del)
                  else if (!live && ms != null && ms > 0)
                    Text(took(ms), style: T.tiny.copyWith(color: p.text3, fontFeatures: const [FontFeature.tabularFigures()])),
                ],
              ),
            ),
          ),
          Fold(open: open, child: open ? _body(p, tool, name, st, input, md, patch, bad) : const SizedBox(width: double.infinity)),
        ],
      ),
    );
  }

  Widget _body(Pal p, bool tool, String name, J st, J input, J md, String patch, bool bad) {
    const pad = EdgeInsets.fromLTRB(14, 0, 14, 14);
    if (!tool) return Padding(padding: pad, child: Md('${x['text']}', style: T.sub.copyWith(color: p.text2, height: 1.55)));
    final running = widget.live;
    final out = _output(x);
    final images = [for (final c in asList(st['content'])) if (c['type'] == 'image' && '${c['data'] ?? c['uri'] ?? ''}'.isNotEmpty) c];
    final child = asList(widget.s.children).where((c) => '${c['id']}' == '${md['sessionID'] ?? md['child'] ?? md['sessionId']}').firstOrNull;
    final code = T.code.copyWith(color: p.text2, fontSize: 12, height: 1.6);
    Widget output(double max) => ConstrainedBox(
      constraints: BoxConstraints(maxHeight: max),
      child: SingleChildScrollView(
        reverse: running,
        child: SizedBox(
          width: double.infinity,
          child: SelectableText(out.length > 12000 ? '…${out.substring(out.length - 12000)}' : out, textDirection: TextDirection.ltr, style: code),
        ),
      ),
    );
    if (name == 'shell' || name == 'bash') {
      final exit = md['exit_code'];
      return Padding(
        padding: pad,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              width: double.infinity,
              child: SelectableText.rich(
                TextSpan(children: [
                  TextSpan(text: '${baseName(widget.s.dir)} › ', style: code.copyWith(color: p.text3)),
                  TextSpan(text: '${input['command'] ?? ''}', style: code.copyWith(color: p.text)),
                ]),
                textDirection: TextDirection.ltr,
              ),
            ),
            if (out.isNotEmpty) ...[const SizedBox(height: 4), output(260)],
            if (!running) ...[
              const SizedBox(height: 8),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 2),
                decoration: BoxDecoration(color: bad ? p.delFill : p.addFill, borderRadius: BorderRadius.circular(99)),
                child: Text(bad ? (exit is num ? '${t('Failed')} · ${t('exit {}', exit)}' : t('Failed')) : t('Done'), style: T.tiny.copyWith(color: bad ? p.bad : p.good, fontWeight: FontWeight.w600)),
              ),
            ],
          ],
        ),
      );
    }
    if (patch.isNotEmpty) {
      return Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: DiffView(patch, lang: langOf('${md['file'] ?? md['path'] ?? ''}')),
      );
    }
    if (name == 'todo' || name == 'todowrite') {
      final todos = asList(input['todos']);
      if (todos.isNotEmpty) {
        return Padding(
          padding: pad,
          child: Column(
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
                          switch ('${d['status']}') { 'completed' => LucideIcons.circleCheck, 'in_progress' => LucideIcons.circleDot, _ => LucideIcons.circle },
                          size: 16,
                          color: d['status'] == 'completed' ? p.good : (d['status'] == 'in_progress' ? p.text : p.text3),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          '${d['content'] ?? d['text'] ?? ''}',
                          style: T.sub.copyWith(color: d['status'] == 'completed' ? p.text3 : p.text, decoration: d['status'] == 'completed' ? TextDecoration.lineThrough : null),
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        );
      }
    }
    return Padding(
      padding: pad,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final img in images) ...[_img(img), const SizedBox(height: 8)],
          if (out.isNotEmpty) output(220),
          if (out.isEmpty && images.isEmpty) Text(running ? t('Still running…') : t('Nothing came back.'), style: T.small.copyWith(color: p.text3)),
          if (child != null) ...[
            const SizedBox(height: 10),
            Btn(
              t('Open its thread'),
              small: true,
              kind: Kind.soft,
              icon: LucideIcons.arrowUpRight,
              onTap: () => openThread(context, widget.s.hub, '${child['id']}'),
            ),
          ],
        ],
      ),
    );
  }

  Widget _img(J c) {
    final uri = '${c['uri'] ?? c['data']}';
    final shot = Shot.remote({'uri': uri.startsWith('data:') || uri.startsWith('file:') ? uri : 'data:${c['mime'] ?? 'image/png'};base64,$uri', 'name': 'picture.png'}, widget.s.pc);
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

/// Messages that aren't a reply: yours, a command you ran, a summary.
class OtherMsg extends StatelessWidget {
  const OtherMsg(this.s, this.m, {super.key, required this.onLong});
  final ThreadStore s;
  final TMsg m;
  final VoidCallback onLong;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    switch (m.type) {
      case 'user':
        final waiting = m.d['waiting'] == true && s.running;
        return Mine(
          '${m.d['text'] ?? ''}',
          shots: [for (final f in asList(m.d['files'])) Shot.remote(f, s.pc)],
          onLong: onLong,
          note: waiting ? t('It reads this at its next step') : (keptInVault(m.d) ? t('Kept in your vault. The model never reads it.') : null),
        );
      case 'shell':
        final code = m.d['exitCode'];
        return Padding(
          padding: const EdgeInsets.fromLTRB(gutter, 16, gutter, 4),
          child: CodeBox('\$ ${m.d['command']}\n${'${m.d['output'] ?? ''}'.trimRight()}${code == 0 || code == null ? '' : '\n[exit $code]'}', max: 320, lang: 'output'),
        );
      case 'compaction':
        return Padding(
          padding: const EdgeInsets.fromLTRB(gutter, 18, gutter, 6),
          child: QuietLine(t('Earlier messages were summed up'), icon: LucideIcons.foldVertical, onTap: () => thoughtSheet(context, '${m.d['text']}', title: t('Summary'))),
        );
    }
    final text = '${m.d['text'] ?? ''}'.trim();
    final meta = asMap(m.d['metadata']);
    final (icon, head) = switch ('${meta['notice'] ?? (text.startsWith('[Goal autopilot') ? 'goal' : '')}') {
      'goal' => (LucideIcons.target, t('Kept going toward the goal')),
      'todo' => (LucideIcons.listChecks, t('Checked what is left on its list')),
      'hook' => (LucideIcons.webhook, t('A check failed, so it went on')),
      _ => (LucideIcons.info, '${meta['label'] ?? text.split('\n').first}'),
    };
    final label = '${meta['label'] ?? ''}'.trim();
    return text.isEmpty
        ? (label.isEmpty
              ? const SizedBox()
              : Padding(
                  padding: const EdgeInsets.fromLTRB(gutter, 12, gutter, 4),
                  child: Text(label, style: T.small.copyWith(color: p.text3)),
                ))
        : Padding(
            padding: const EdgeInsets.fromLTRB(gutter, 12, gutter, 4),
            child: text.length < 140 && !text.contains('\n')
                ? Text(text, style: T.small.copyWith(color: p.text3))
                : QuietLine(
                    head,
                    icon: icon,
                    onTap: () => thoughtSheet(context, text, title: t('Note')),
                  ),
          );
  }
}

/// Kept so a list can show a thread's question without importing the whole screen.
Widget modelLogo(Hub h, J s, {double size = 16}) {
  final m = asMap(s['model']);
  return Logo('${m['providerID'] ?? ''}', name: h.providerNames['${m['providerID']}'] ?? '', model: '${m['id'] ?? ''}', size: size, family: true);
}
