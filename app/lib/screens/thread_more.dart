// Two pages of a thread the Windows app has: what the model is told before your first word, and what it
// has in front of it right now (the context), which you can trim.
import 'package:flutter/material.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../ui/zero.dart';
import 'steps.dart' show asList0;

/// Everything the model is told for this thread, in the order it gets it.
class PromptPage extends StatefulWidget {
  const PromptPage(this.s, {super.key});
  final ThreadStore s;
  @override
  State<PromptPage> createState() => _PromptPageState();
}

class _PromptPageState extends State<PromptPage> {
  J? _h;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final got = asMap(await widget.s.pc.get('/api/sessions/${widget.s.sid}/harness'));
      if (mounted) setState(() => (_h = got, _error = null));
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final h = _h;
    Widget sec(String title, String text, String empty) => SliverToBoxAdapter(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 12),
        child: _Open(
          title,
          sub: text.trim().isEmpty ? empty : t('{} characters', count(text.length)),
          text: text.trim().isEmpty ? null : text,
        ),
      ),
    );
    final model = asMap(h?['model']);
    return AppPage(
      title: t('What the model is told'),
      sub: widget.s.title,
      onRefresh: _load,
      slivers: [
        if (h == null)
          SliverToBoxAdapter(child: _error != null ? Empty(LucideIcons.cloudOff, t('Couldn\'t open it'), _error!, action: t('Try again'), onTap: _load) : const Loading())
        else ...[
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 14),
              child: Text(
                t('In this order: the mode\'s own prompt, the goal and the project\'s memory, the AGENTS.md files, how you like to work, skills, connected servers, then the date and the computer.'),
                style: T.small.copyWith(color: p.text2),
              ),
            ),
          ),
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 12),
              child: Group(
                children: [
                  Tile(t('Agent'), icon: LucideIcons.bot, value: '${h['agent'] ?? ''}'),
                  Tile(t('Model'), icon: LucideIcons.cpu, value: model.isEmpty ? t('The default') : widget.s.hub.modelName(model)),
                  Tile(t('Tools it can use'), icon: LucideIcons.wrench, value: '${asList0(h['tools']).length}', sub: asList0(h['tools']).join(', '), subMax: 6),
                ],
              ),
            ),
          ),
          sec(t('The prompt, exactly as sent'), '${h['systemPrompt'] ?? ''}', t('Empty')),
          sec(t('How you like to work'), '${h['personalization'] ?? ''}', t('Nothing set')),
          sec(t('Your AGENTS.md'), '${h['globalInstructions'] ?? ''}', t('Empty')),
          sec(t('The project\'s AGENTS.md'), '${h['projectInstructions'] ?? ''}', t('This project has none')),
          sec(t('The project\'s memory'), '${h['memory'] ?? ''}', t('Nothing remembered yet')),
          for (final m in asList(h['systemMessages'])) sec(asList0(m['sources']).isEmpty ? t('Added instructions') : asList0(m['sources']).join(', '), '${m['text'] ?? ''}', t('Empty')),
          if (asList(h['permissions']).isNotEmpty)
            sec(t('This thread\'s rules'), [for (final r in asList(h['permissions'])) '${'${r['effect']}'.padRight(5)}  ${r['action']}  ${r['resource']}'].join('\n'), t('Empty')),
        ],
      ],
    );
  }
}

/// A named block of text that opens in place.
class _Open extends StatefulWidget {
  const _Open(this.title, {this.sub, this.text});
  final String title;
  final String? sub, text;
  @override
  State<_Open> createState() => _OpenState();
}

class _OpenState extends State<_Open> {
  bool _open = false;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final text = widget.text;
    return Panel(
      r: 20,
      pad: const EdgeInsets.fromLTRB(14, 12, 12, 12),
      onTap: text == null ? null : () => setState(() => _open = !_open),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(widget.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text)),
                    if (widget.sub != null) Text(widget.sub!, style: T.small.copyWith(color: p.text3)),
                  ],
                ),
              ),
              if (text != null) ...[
                Ic(LucideIcons.copy, size: 32, icon_: 15, color: p.text3, tip: t('Copy'), onTap: () => copyText(context, text)),
                AnimatedRotation(turns: _open ? .5 : 0, duration: med, child: Icon(LucideIcons.chevronDown, size: 16, color: p.text3)),
              ],
            ],
          ),
          Fold(
            open: _open && text != null,
            child: _open && text != null
                ? Padding(
                    padding: const EdgeInsets.only(top: 10),
                    child: SelectableText(
                      text.length > 20000 ? '${text.substring(0, 20000)}\n…' : text,
                      textDirection: isRtl(text) ? TextDirection.rtl : TextDirection.ltr,
                      textAlign: TextAlign.start,
                      style: T.code.copyWith(color: p.text2, fontSize: 12, height: 1.55),
                    ),
                  )
                : const SizedBox(width: double.infinity),
          ),
        ],
      ),
    );
  }
}

/// What the model has in front of it, message by message, from the latest summary on. A message can be reworded
/// or taken out; saving rewrites the thread's history (the files on disk are not touched).
class ContextPage extends StatefulWidget {
  const ContextPage(this.s, {super.key});
  final ThreadStore s;
  @override
  State<ContextPage> createState() => _ContextPageState();
}

class _ContextPageState extends State<ContextPage> {
  List<J>? _before; // summed up by the compaction at the top: saved back as they are
  List<J> _work = [];
  final _gone = <int>{};
  final _changed = <int>{};
  String? _error;
  bool _saving = false;
  int _from = 0; // the newest page first; "Show earlier" adds above

  static const _page = 40;
  ThreadStore get s => widget.s;
  bool get _dirty => _gone.isNotEmpty || _changed.isNotEmpty;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final all = asList(await s.pc.get('/api/sessions/${s.sid}/context'));
      var start = 0;
      for (var i = all.length - 1; i >= 0; i--) {
        if (all[i]['type'] == 'compaction') {
          start = i;
          break;
        }
      }
      if (!mounted) return;
      setState(() {
        _before = all.sublist(0, start);
        _work = all.sublist(start);
        _gone.clear();
        _changed.clear();
        _from = _work.length > _page ? _work.length - _page : 0;
        _error = null;
      });
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  int _size(J m) => '${m['text'] ?? ''}'.length + '${m['content'] ?? ''}'.length;

  Future<void> _edit(int i, {int? part}) async {
    final m = _work[i];
    final now = part == null ? '${m['text'] ?? ''}' : '${asList(m['content'])[part]['text'] ?? ''}';
    final got = await askText(context, t('Reword it'), value: now, lines: 8, action: t('Keep'));
    if (got == null || got == now) return;
    setState(() {
      if (part == null) {
        m['text'] = got;
      } else {
        asList(m['content'])[part]['text'] = got;
      }
      _changed.add(i);
    });
  }

  Future<void> _save() async {
    final kept = [for (final (i, m) in _work.indexed) if (!_gone.contains(i)) m];
    if (![...?_before, ...kept].any((m) => m['type'] == 'user')) {
      toast(context, t('Keep at least one of your messages'), bad: true);
      return;
    }
    if (!await confirm(context, t('Rewrite this thread\'s history?'), t('The model sees the changed version from your next message on. This can\'t be undone. Your files are not touched.'), t('Save'))) return;
    setState(() => _saving = true);
    try {
      await s.pc.put('/api/sessions/${s.sid}/messages', {'messages': [...?_before, ...kept], 'directory': s.dir});
      await s.load();
      if (mounted) {
        toast(context, t('Context updated'));
        Navigator.pop(context);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _saving = false);
        toast(context, '$e', bad: true);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final live = [for (final (i, m) in _work.indexed) if (!_gone.contains(i)) m];
    final rough = live.fold<int>(0, (n, m) => n + _size(m)) ~/ 4;
    return AppPage(
      title: t('Context'),
      sub: s.title,
      onRefresh: _dirty ? null : _load,
      bottom: 110,
      footer: !_dirty
          ? null
          : Padding(
              padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 12 + MediaQuery.paddingOf(context).bottom),
              child: Row(
                children: [
                  Expanded(child: Btn(t('Undo changes'), kind: Kind.soft, onTap: _saving ? null : _load)),
                  const SizedBox(width: 10),
                  Expanded(child: Btn(t('Save'), busy: _saving, onTap: _saving ? null : _save)),
                ],
              ),
            ),
      slivers: [
        if (_before == null)
          SliverToBoxAdapter(child: _error != null ? Empty(LucideIcons.cloudOff, t('Couldn\'t open it'), _error!, action: t('Try again'), onTap: _load) : const Loading())
        else ...[
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(t('What the model sees, in order. Reword a message or take it out, then save.'), style: T.small.copyWith(color: p.text2)),
                  const SizedBox(height: 6),
                  Text(
                    '${t('{} of {} messages', live.length, _work.length)} · ${t('about {} tokens', count(rough))}',
                    style: T.label.copyWith(color: p.text),
                  ),
                  if (_before!.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Note(
                        _before!.length == 1
                            ? t('1 earlier message is summed up by the summary at the top. It stays in the thread for you to read; the model reads the summary instead.')
                            : t('{} earlier messages are summed up by the summary at the top. They stay in the thread for you to read; the model reads the summary instead.', _before!.length),
                        icon: LucideIcons.archive,
                      ),
                    ),
                ],
              ),
            ),
          ),
          if (_from > 0)
            SliverToBoxAdapter(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 10),
                child: Btn(t('Show {} earlier', _from < _page ? _from : _page), kind: Kind.soft, small: true, icon: LucideIcons.arrowUp, onTap: () => setState(() => _from = _from > _page ? _from - _page : 0)),
              ),
            ),
          SliverList.builder(
            itemCount: _work.length - _from,
            itemBuilder: (c, k) => Padding(padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 10), child: _block(c, _from + k)),
          ),
        ],
      ],
    );
  }

  Widget _block(BuildContext context, int i) {
    final p = context.p;
    final m = _work[i];
    final gone = _gone.contains(i);
    final type = '${m['type']}';
    final (icon, name) = switch (type) {
      'user' => (LucideIcons.user, t('You')),
      'assistant' => (LucideIcons.sparkles, t('The model')),
      'compaction' => (LucideIcons.archive, t('Summary')),
      'shell' => (LucideIcons.terminal, t('You ran')),
      'synthetic' => (LucideIcons.info, t('Added by AFH')),
      'system' => (LucideIcons.info, t('Note from AFH')),
      'skill' => (LucideIcons.bookOpen, t('Skill')),
      'idle' => (LucideIcons.square, t('Run ended')),
      _ => (LucideIcons.circle, type),
    };
    Widget words(String text, {VoidCallback? onTap, bool dim = false, bool code = false}) => Press(
      onTap: gone ? null : onTap,
      scale: .99,
      child: Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Text(
          text.trim().isEmpty ? '—' : text.trim(),
          maxLines: 6,
          overflow: TextOverflow.ellipsis,
          textDirection: code || !isRtl(text) ? TextDirection.ltr : TextDirection.rtl,
          textAlign: code ? (Directionality.of(context) == TextDirection.rtl ? TextAlign.right : TextAlign.left) : TextAlign.start,
          style: (code ? T.code.copyWith(fontSize: 12) : T.sub).copyWith(color: dim ? p.text3 : p.text),
        ),
      ),
    );
    final parts = asList(m['content']);
    return AnimatedOpacity(
      opacity: gone ? .4 : 1,
      duration: med,
      child: Panel(
        r: 20,
        pad: const EdgeInsets.fromLTRB(14, 8, 8, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Icon(icon, size: 14, color: p.text3),
                const SizedBox(width: 7),
                Expanded(
                  child: Text(
                    [name, if (type == 'assistant') widget.s.hub.modelName(m['model']), '~${count(_size(m) ~/ 4)}', if (_changed.contains(i)) t('changed')].join(' · '),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: T.tiny.copyWith(color: p.text3),
                  ),
                ),
                Ic(
                  gone ? LucideIcons.undo2 : LucideIcons.trash2,
                  size: 32,
                  icon_: 15,
                  color: gone ? p.text2 : p.text3,
                  tip: gone ? t('Put it back') : t('Take it out'),
                  onTap: () => setState(() => gone ? _gone.remove(i) : _gone.add(i)),
                ),
              ],
            ),
            if (type == 'assistant')
              for (final (k, x) in parts.indexed)
                if (x['type'] == 'text')
                  words('${x['text'] ?? ''}', onTap: () => _edit(i, part: k))
                else if (x['type'] == 'reasoning')
                  words('${x['text'] ?? ''}', onTap: () => _edit(i, part: k), dim: true)
                else if (x['type'] == 'tool')
                  words('${x['name']} · ${asMap(x['state'])['status'] ?? ''}  ${_brief(asMap(x['state'])['input'])}', dim: true, code: true)
                else
                  const SizedBox()
            else if (const {'user', 'system', 'synthetic', 'compaction', 'skill'}.contains(type))
              words('${m['text'] ?? ''}', onTap: () => _edit(i), dim: type != 'user' && type != 'compaction')
            else if (type == 'shell')
              words('${m['command'] ?? m['text'] ?? ''}', dim: true, code: true),
          ],
        ),
      ),
    );
  }

  String _brief(Object? input) {
    final text = input is Map ? input.values.whereType<String>().firstOrNull ?? '' : '${input ?? ''}';
    final line = text.split('\n').first;
    return line.length > 80 ? '${line.substring(0, 80)}…' : line;
  }
}
