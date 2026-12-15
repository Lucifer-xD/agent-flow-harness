// One reply of a thread, as a log: a bar that says how long it worked and what that added up to, every step a
// line under it with the minute it happened, and the answer outside, where it is read. Once the reply is done its
// work folds under the bar, the way the Windows app folds it under "Worked for".
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:share_plus/share_plus.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../core/voice.dart';
import '../ui/badge.dart';
import '../ui/convo.dart';
import '../ui/diff.dart';
import '../ui/fileicons.dart';
import '../ui/gen.dart';
import '../ui/media.dart';
import '../ui/zero.dart';
import 'pick.dart' show effortName;
import 'steps.dart';

final _stop = RegExp('interrupt|abort|cancel', caseSensitive: false);

/// A run you stopped is not an error.
bool isStopError(Object? e) => e != null && _stop.hasMatch(e is Map ? '${e['type'] ?? ''} ${e['message'] ?? ''}' : '$e');

/// One thing a reply holds, in the order it happened.
class _E {
  _E(this.kind, this.m, {this.x, this.text = ''});
  final String kind; // text, step, media, error, stopped, retry
  final TMsg m;
  final J? x;
  final String text;
  bool get tool => kind == 'step' && x!['type'] == 'tool';
}

class Turn extends StatefulWidget {
  const Turn(this.s, this.msgs, {super.key, required this.last, required this.onFork, required this.onChanges, this.since, this.onRetry, this.onModel});
  final ThreadStore s;
  final List<TMsg> msgs;
  final bool last;
  final int? since; // when what it answers was asked
  final VoidCallback onFork, onChanges;
  final VoidCallback? onRetry, onModel;
  @override
  State<Turn> createState() => _TurnState();
}

class _TurnState extends State<Turn> {
  bool? _shut; // your own choice for the fold; until there is one, a finished reply with three steps or more is folded
  final _open = <String, bool>{}; // steps you opened or closed yourself

  ThreadStore get s => widget.s;
  List<TMsg> get msgs => widget.msgs;
  bool get live => widget.last && s.running;

  String get _text => [
    for (final m in msgs)
      for (final x in m.parts)
        if (x['type'] == 'text') '${x['text']}'.trim(),
  ].where((x) => x.isNotEmpty).join('\n\n');

  int? get _t0 => widget.since ?? (asMap(msgs.first.d['time'])['created'] as num?)?.toInt();

  /// How long the whole reply took, once it is done.
  int get _ms {
    final t0 = _t0;
    if (t0 == null || live) return 0;
    var end = 0;
    for (final m in msgs) {
      final tm = asMap(m.d['time']);
      final e = ((tm['completed'] ?? tm['created']) as num?)?.toInt() ?? 0;
      if (e > end) end = e;
    }
    return end > t0 ? end - t0 : 0;
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: Listenable.merge(msgs), builder: (c, _) => _body(c));

  Widget _body(BuildContext context) {
    final p = context.p;
    // pictures and videos a tool makes: one card each, the asking-again steps only move it along
    final jobs = genJobs([for (final m in msgs) for (final x in m.parts) if (x['type'] == 'tool') x]);
    final shown = {for (final j in jobs.values) if (genDone(j)) '${j['url']}'};
    final all = <_E>[];
    for (final m in msgs) {
      if (asList(m.d['retries']).isNotEmpty) all.add(_E('retry', m));
      for (final x in m.parts) {
        if (x['type'] == 'text') {
          final text = withoutLinks('${x['text']}', shown).trim();
          if (text.isNotEmpty) all.add(_E('text', m, x: x, text: text));
        } else if (x['type'] == 'tool' && genStep(x, jobs)) {
          if (genKind(x) != null) all.add(_E('media', m, x: x));
        } else if (x['type'] == 'reasoning') {
          if ('${x['text']}'.trim().isNotEmpty || (live && x['live'] == true)) all.add(_E('step', m, x: x));
        } else if (x['type'] == 'tool') {
          all.add(_E('step', m, x: x));
        }
      }
      final e = m.d['error'];
      if (m.d['stopped'] == true || isStopError(e)) {
        all.add(_E('stopped', m));
      } else if (e != null && '$e'.isNotEmpty && !(widget.last && s.runError != null)) {
        all.add(_E('error', m, text: e is Map ? '${e['message'] ?? e}' : '$e'));
      }
    }
    final tools = [for (final e in all) if (e.tool) e.x!];
    // The answer is the model's words after its last real step (updating the plan or the goal is not work).
    var from = all.length;
    if (!live && tools.isNotEmpty) {
      from = 0;
      for (final (i, e) in all.indexed) {
        if (e.tool && !RegExp(r'^(todo|todowrite|todoread|goal)$').hasMatch(stepName(e.x!))) from = i + 1;
      }
    }
    bool answers(int i) => tools.isEmpty || (!live && (all[i].kind == 'media' || (i >= from && all[i].kind != 'step')));
    final work = [for (final (i, e) in all.indexed) if (!answers(i)) e];
    final answer = [for (final (i, e) in all.indexed) if (answers(i)) e];
    final shut = tools.isNotEmpty && (_shut ?? (!live && tools.length >= 3));
    final t0 = _t0;
    final busy = live ? tools.reversed.where(stepRunning).firstOrNull : null;
    final now = busy == null ? null : describeStep(busy, root: s.dir);
    final doing = now == null ? '' : '${now.now} ${now.target.split('\n').first}'.trim();

    Widget entry(_E e, {bool inWork = false}) => switch (e.kind) {
      'text' => Padding(
        padding: EdgeInsetsDirectional.only(start: inWork ? 40 : 0, top: 6, bottom: 6),
        child: FlowText(e.text, live: live && e.m.live && e.x!['live'] != false && identical(e.m, msgs.last), style: inWork ? T.sub.copyWith(color: p.text, height: 1.5) : null),
      ),
      'media' => Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: GenCard(e.x!, jobs, live: live)),
      'step' => _row(e.x!, t0),
      'stopped' => Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Row(
          children: [
            Icon(LucideIcons.square, size: 13, color: p.text3),
            const SizedBox(width: 8),
            Text(t('Stopped'), style: T.small.copyWith(color: p.text3)),
          ],
        ),
      ),
      'retry' => _RetryNote(e.m),
      _ => Padding(
        padding: const EdgeInsets.only(top: 8),
        child: ErrorCard(e.text, model: s.hub.modelName(e.m.d['model']), onRetry: widget.last ? widget.onRetry : null, onModel: widget.last ? widget.onModel : null),
      ),
    };

    final files = live ? const <J>[] : _files(tools);
    final model = asMap(msgs.last.d['model']);
    return Padding(
      padding: const EdgeInsets.fromLTRB(gutter, 14, gutter, 6),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // who answers, and when
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(
              children: [
                Logo('${model['providerID'] ?? ''}', name: s.hub.providerNames['${model['providerID']}'] ?? '', model: '${model['id'] ?? ''}', size: 15, family: true),
                const SizedBox(width: 7),
                Flexible(
                  child: Text(
                    [s.hub.modelName({...model, 'variant': null}), if (model['variant'] != null && model['variant'] != 'default') effortName('${model['variant']}')].join(' · '),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: T.tiny.copyWith(color: p.text2, fontWeight: FontWeight.w600),
                  ),
                ),
              ],
            ),
          ),
          if (tools.isNotEmpty)
            _WorkBar(
              live: live,
              shut: shut,
              ms: _ms,
              since: t0,
              doing: doing,
              tools: tools,
              paused: s.paused,
              onTap: () {
                ConvoScroll.anchor();
                setState(() => _shut = !shut);
              },
            ),
          if (tools.isNotEmpty)
            _WorkFold(
              open: !shut,
              builder: () => Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [for (final e in work) entry(e, inWork: true)]),
              ),
            )
          else
            for (final e in work) entry(e),
          if (live && all.isEmpty) QuietLine(t('Thinking'), live: true),
          // with the work open, a line says where the steps end and the answer begins
          if (tools.isNotEmpty && !shut && answer.any((e) => e.kind == 'text'))
            Padding(
              padding: const EdgeInsets.only(top: 10, bottom: 2),
              child: Row(
                children: [
                  Text(t('The answer'), style: T.tiny.copyWith(color: p.text3, letterSpacing: .2)),
                  const SizedBox(width: 10),
                  Expanded(child: Container(height: 1, color: p.line)),
                ],
              ),
            ),
          if (tools.isNotEmpty && shut && answer.isNotEmpty) const SizedBox(height: 6),
          for (final e in answer) entry(e),
          if (files.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 10, bottom: 4),
              child: _FilesCard(files, root: s.dir, onTap: widget.onChanges),
            ),
          if (!live && (_text.isNotEmpty || tools.isNotEmpty)) _foot(context, tools),
        ],
      ),
    );
  }

  Widget _row(J x, int? t0) {
    final tool = x['type'] == 'tool';
    final on = live && (tool ? stepRunning(x) : x['live'] == true);
    final key = '${x['id'] ?? '${x['type']}:${x['ordinal']}'}';
    final bad = tool && stepFailed(x);
    final at = (asMap(x['time'])['created'] as num?)?.toInt();
    // the step being done right now is open, unless it is an edit that has nothing to show yet
    final auto = on && !(tool && kindOf(stepName(x)) == 'edit' && toolPatches(x).isEmpty);
    return _LogRow(
      s,
      x,
      key: ValueKey(key),
      live: on,
      open: _open[key] ?? auto,
      bad: bad,
      clock: t0 != null && at != null && at >= t0 ? stepClock(at - t0) : '',
      onTap: () {
        ConvoScroll.anchor();
        setState(() => _open[key] = !(_open[key] ?? auto));
      },
    );
  }

  /// Under a finished reply: what you can do with it on one side, what it took on the other.
  Widget _foot(BuildContext context, List<J> tools) {
    final p = context.p;
    final done = msgs.last;
    final text = _text;
    final ms = _ms;
    return Transform.translate(
      offset: Offset(Directionality.of(context) == TextDirection.rtl ? 9 : -9, 0),
      child: Row(
        children: [
          if (text.isNotEmpty) ReplyBtn(LucideIcons.copy, () => copyText(context, text), tip: t('Copy')),
          if (text.isNotEmpty)
            ListenableBuilder(
              listenable: Voice.i,
              builder: (c, _) {
                final on = Voice.i.speaking == done.id;
                return ReplyBtn(on ? LucideIcons.square : LucideIcons.volume2, () => on ? Voice.i.hush() : Voice.i.speak(done.id, text), tip: t('Read aloud'), on: on);
              },
            ),
          ReplyBtn(LucideIcons.gitBranch, widget.onFork, tip: t('Fork from here')),
          if (text.isNotEmpty)
            ReplyBtn(
              LucideIcons.ellipsis,
              () => actions(context, [
                Act(t('Select text'), LucideIcons.textSelect, () => selectSheet(context, text)),
                Act(t('Share'), LucideIcons.share2, () => SharePlus.instance.share(ShareParams(text: text))),
                Act(t('What this reply took'), LucideIcons.gauge, () => _took(context, tools)),
              ]),
              tip: t('More'),
            ),
          const SizedBox(width: 8),
          Expanded(
            child: Press(
              onTap: () => _took(context, tools),
              scale: .98,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  [if (ms > 0) took(ms), if (tools.isNotEmpty) tools.length == 1 ? t('1 step') : t('{} steps', tools.length)].join(Directionality.of(context) == TextDirection.rtl ? ' \u200F·\u200F ' : ' · '),
                  textAlign: TextAlign.end,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: T.tiny.copyWith(color: p.text3, fontFeatures: const [FontFeature.tabularFigures()]),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// The numbers of a reply: how long, how many steps, how many tokens, what it cost.
  Future<void> _took(BuildContext context, List<J> tools) {
    num sum(num? Function(J) f) => msgs.fold<num>(0, (n, m) => n + (f(asMap(m.d['tokens'])) ?? 0));
    final input = sum((k) => k['input'] as num?), output = sum((k) => k['output'] as num?);
    final read = sum((k) => asMap(k['cache'])['read'] as num?), write = sum((k) => asMap(k['cache'])['write'] as num?);
    final cost = msgs.fold<num>(0, (n, m) => n + ((m.d['cost'] as num?) ?? 0));
    final tm = asMap(msgs.last.d['time']);
    final end = ((tm['completed'] ?? tm['created']) as num?)?.toInt();
    final ms = _ms;
    final sm = sumSteps(tools);
    return sheet(
      context,
      title: t('What this reply took'),
      (c) => SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 24 + MediaQuery.paddingOf(c).bottom),
        child: Group(
          children: [
            Tile(t('Model'), icon: LucideIcons.cpu, value: s.hub.modelName(msgs.last.d['model'])),
            if (ms > 0) Tile(t('Time'), icon: LucideIcons.timer, value: took(ms)),
            if (tools.isNotEmpty) Tile(t('Steps'), icon: LucideIcons.listOrdered, value: '${tools.length}', sub: sm.stats.isEmpty ? null : sm.stats.map((x) => x.$2).join(' · '), subMax: 3),
            if (sm.failed > 0) Tile(t('Failed steps'), icon: LucideIcons.circleAlert, value: '${sm.failed}'),
            if (input + output + read + write > 0)
              Tile(
                t('Tokens'),
                icon: LucideIcons.hash,
                value: count(input + output + read + write),
                sub: [t('{} in', count(input)), t('{} out', count(output)), if (read > 0) t('{} from cache', count(read))].join(' · '),
              ),
            if (cost > 0) Tile(t('Cost'), icon: LucideIcons.coins, value: money(cost)),
            if (end != null) Tile(t('Finished at'), icon: LucideIcons.clock, value: TimeOfDay.fromDateTime(DateTime.fromMillisecondsSinceEpoch(end)).format(c)),
          ],
        ),
      ),
    );
  }

  /// The files this reply changed, with how much.
  List<J> _files(List<J> tools) {
    final out = <String, J>{};
    for (final x in tools) {
      for (final f in toolPatches(x)) {
        final path = '${f['file']}';
        if (path.isEmpty || path == 'patch') continue;
        final row = out.putIfAbsent(path, () => {'file': path, 'additions': 0, 'deletions': 0});
        final (a, d) = countPatch('${f['patch']}');
        row['additions'] = (row['additions'] as int) + a;
        row['deletions'] = (row['deletions'] as int) + d;
      }
    }
    return out.values.toList();
  }
}

/// "Worked for 1m 12s · 7 steps" over what that added up to, and one thin mark per step. A tap folds the work
/// under it or brings it back; while the reply runs it says what it is doing right now.
class _WorkBar extends StatelessWidget {
  const _WorkBar({required this.live, required this.shut, required this.ms, required this.since, required this.doing, required this.tools, required this.paused, required this.onTap});
  final bool live, shut, paused;
  final int ms;
  final int? since; // when the reply began: its clock counts from there while it runs
  final String doing;
  final List<J> tools;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final sm = sumSteps(tools);
    final rich = tools.length >= 3;
    final title = T.sub.copyWith(color: p.text, fontWeight: FontWeight.w600);
    return Press(
      onTap: onTap,
      scale: .985,
      label: shut ? t('Show the work') : t('Fold the work'),
      child: AnimatedContainer(
        duration: med,
        padding: const EdgeInsetsDirectional.fromSTEB(10, 9, 12, 10),
        decoration: BoxDecoration(
          color: p.card,
          borderRadius: BorderRadius.circular(20),
          border: Border.all(color: p.text.withValues(alpha: live ? .55 : 0), width: 1.2),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Container(
                  width: 26,
                  height: 26,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(color: live ? p.soft : p.addFill, shape: BoxShape.circle),
                  child: live ? (paused ? Icon(LucideIcons.pause, size: 13, color: p.text2) : const Busy(size: 10)) : Icon(LucideIcons.check, size: 14, color: p.good),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Row(
                    children: [
                      Flexible(
                        child: Text(
                          live ? (paused ? t('Paused') : t('Working')) : (ms > 0 ? t('Worked for {}', took(ms)) : t('Worked')),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: title,
                        ),
                      ),
                      if (live && since != null) ...[
                        const SizedBox(width: 9),
                        LiveClock(since!, style: T.code.copyWith(color: p.text2, fontSize: 12.5, fontWeight: FontWeight.w500)),
                      ],
                    ],
                  ),
                ),
                Text(tools.length == 1 ? t('1 step') : t('{} steps', tools.length), style: T.tiny.copyWith(color: p.text3)),
                const SizedBox(width: 6),
                AnimatedRotation(turns: shut ? 0 : .5, duration: med, curve: Curves.easeOutQuint, child: Icon(LucideIcons.chevronDown, size: 16, color: p.text3)),
              ],
            ),
            if (live && doing.isNotEmpty)
              Padding(
                padding: const EdgeInsetsDirectional.only(start: 36, top: 1),
                child: Swap(
                  align: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                  child: Shine(doing, key: ValueKey(doing), style: T.small.copyWith(color: p.text2)),
                ),
              ),
            if (rich && (sm.stats.isNotEmpty || sm.failed > 0))
              Padding(
                padding: const EdgeInsetsDirectional.only(start: 36, top: 6),
                child: Wrap(
                  spacing: 12,
                  runSpacing: 4,
                  children: [
                    if (sm.failed > 0) _Stat(LucideIcons.circleAlert, t('{} failed', sm.failed), color: p.bad),
                    for (final (icon, text) in sm.stats.take(sm.failed > 0 ? 3 : 4)) _Stat(icon, text),
                  ],
                ),
              ),
            if (rich) Padding(padding: const EdgeInsetsDirectional.only(start: 36, top: 9), child: _Track(tools, live: live)),
          ],
        ),
      ),
    );
  }
}

/// A clock that counts up on its own, so nothing around it is drawn again every second.
class LiveClock extends StatefulWidget {
  const LiveClock(this.since, {super.key, required this.style});
  final int since;
  final TextStyle style;
  @override
  State<LiveClock> createState() => _LiveClockState();
}

class _LiveClockState extends State<LiveClock> {
  late final Timer _t;

  @override
  void initState() {
    super.initState();
    _t = Timer.periodic(const Duration(seconds: 1), (_) => mounted ? setState(() {}) : null);
  }

  @override
  void dispose() {
    _t.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Text(stepClock(DateTime.now().millisecondsSinceEpoch - widget.since), textDirection: TextDirection.ltr, style: widget.style);
}

class _Stat extends StatelessWidget {
  const _Stat(this.icon, this.text, {this.color});
  final IconData icon;
  final String text;
  final Color? color;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 12.5, color: color ?? p.text3),
        const SizedBox(width: 5),
        Flexible(child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: color ?? p.text2))),
      ],
    );
  }
}

/// One thin segment per step, coloured by what the step was: a folded reply's work at a glance.
class _Track extends StatelessWidget {
  const _Track(this.tools, {required this.live});
  final List<J> tools;
  final bool live;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    const max = 48;
    final every = tools.length <= max ? 1.0 : tools.length / max;
    final shown = [for (var k = 0.0; k.floor() < tools.length; k += every) tools[k.floor()]];
    Color of(J x) {
      final name = stepName(x);
      if (stepFailed(x)) return p.bad;
      if (live && stepRunning(x)) return p.text;
      if (planStep(name)) return p.warn.withValues(alpha: .8);
      return switch (kindOf(name)) {
        'edit' => p.good,
        'run' => p.text.withValues(alpha: .62),
        'web' => p.accent,
        'read' => p.text.withValues(alpha: .26),
        _ => p.text.withValues(alpha: .4),
      };
    }

    return Row(
      children: [
        for (final (i, x) in shown.indexed)
          Expanded(
            child: Container(
              height: 3,
              margin: EdgeInsetsDirectional.only(end: i == shown.length - 1 ? 0 : (shown.length > 30 ? 1 : 2)),
              decoration: BoxDecoration(color: of(x), borderRadius: BorderRadius.circular(2)),
            ),
          ),
      ],
    );
  }
}

/// The work of a reply, folding away under its bar: it lifts and fades while the room it took closes, and is
/// not built at all once shut.
class _WorkFold extends StatefulWidget {
  const _WorkFold({required this.open, required this.builder});
  final bool open;
  final Widget Function() builder;
  @override
  State<_WorkFold> createState() => _WorkFoldState();
}

class _WorkFoldState extends State<_WorkFold> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 520), value: widget.open ? 1 : 0);
  late final Animation<double> _a = CurvedAnimation(parent: _c, curve: Curves.easeOutQuint, reverseCurve: Curves.easeInQuint);

  @override
  void didUpdateWidget(_WorkFold old) {
    super.didUpdateWidget(old);
    if (old.open != widget.open) widget.open ? _c.forward() : _c.reverse();
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: _c,
    builder: (_, _) {
      if (_c.value == 0) return const SizedBox(width: double.infinity);
      final child = widget.builder();
      if (_c.value == 1) return child;
      return ClipRect(
        child: Align(
          alignment: Alignment.topCenter,
          heightFactor: _a.value.clamp(0, 1),
          child: Opacity(
            opacity: _a.value.clamp(0, 1),
            child: Transform.translate(offset: Offset(0, -14 * (1 - _a.value)), child: child),
          ),
        ),
      );
    },
  );
}

/// One step, one line: the minute it happened, its icon, the word for it, what it was on, and how it went.
/// A tap opens what it did under it.
class _LogRow extends StatelessWidget {
  const _LogRow(this.s, this.x, {super.key, required this.live, required this.open, required this.bad, required this.clock, required this.onTap});
  final ThreadStore s;
  final J x;
  final bool live, open, bad;
  final String clock;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final tool = x['type'] == 'tool';
    final info = describeStep(x, root: s.dir);
    final md = tool ? stepMeta(x) : const <String, dynamic>{};
    final ms = (md['duration_ms'] as num?)?.toInt() ?? (x['took'] as num?)?.toInt();
    final patches = tool ? toolPatches(x) : const <J>[];
    var add = 0, del = 0;
    for (final f in patches) {
      final (a, d) = countPatch('${f['patch']}');
      add += a;
      del += d;
    }
    final exit = md['exit_code'];
    final target = info.target.split('\n').first;
    final code = info.mono || info.file != null;
    final row = Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(0, 0, 10, 0),
      child: SizedBox(
        height: 36,
        child: Row(
          children: [
            SizedBox(
              width: 40,
              child: Align(
                alignment: AlignmentDirectional.centerStart,
                child: Padding(
                  padding: const EdgeInsetsDirectional.only(start: 8),
                  child: live
                      ? const Busy(size: 9)
                      : Text(clock, maxLines: 1, textDirection: TextDirection.ltr, style: T.code.copyWith(color: p.text3, fontSize: 10.5, height: 1, letterSpacing: -.3)),
                ),
              ),
            ),
            SizedBox(width: 20, child: Center(child: StepIcon(x, info, bad: bad))),
            const SizedBox(width: 9),
            if (target.isEmpty)
              Expanded(child: _verb(p, info))
            else ...[
              ConstrainedBox(constraints: const BoxConstraints(maxWidth: 150), child: _verb(p, info)),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  target,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  textDirection: code ? TextDirection.ltr : null,
                  textAlign: code ? (Directionality.of(context) == TextDirection.rtl ? TextAlign.right : TextAlign.left) : null,
                  style: info.mono ? T.code.copyWith(color: p.text, fontSize: 12.5, fontWeight: FontWeight.w500) : T.sub.copyWith(color: p.text, fontWeight: FontWeight.w600),
                ),
              ),
            ],
            const SizedBox(width: 8),
            if (add + del > 0)
              Plus(add, del, size: 11.5)
            else if (bad && exit is num)
              Text(t('exit {}', exit), style: T.tiny.copyWith(color: p.bad, fontWeight: FontWeight.w600))
            else if (bad)
              Text(t('Failed'), style: T.tiny.copyWith(color: p.bad, fontWeight: FontWeight.w600))
            else if (tool && !live && ms != null && ms >= 100)
              Text(took(ms), style: T.tiny.copyWith(color: p.text3, fontFeatures: const [FontFeature.tabularFigures()])),
          ],
        ),
      ),
    );
    final diff = tool && patches.isNotEmpty;
    return AnimatedContainer(
      duration: med,
      curve: Curves.easeOutQuint,
      margin: EdgeInsets.symmetric(vertical: open ? 3 : 0),
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        color: open ? (tool && kindOf(stepName(x)) == 'run' ? p.code : p.card) : p.card.withValues(alpha: 0),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Press(onTap: onTap, scale: .985, child: row),
          Fold(
            open: open,
            child: open
                ? Padding(
                    padding: EdgeInsets.fromLTRB(diff ? 6 : 14, 2, diff ? 6 : 12, diff ? 6 : 12),
                    child: StepBody(s, x, live: live),
                  )
                : const SizedBox(width: double.infinity),
          ),
        ],
      ),
    );
  }

  Widget _verb(Pal p, StepInfo info) {
    final style = T.sub.copyWith(color: bad ? p.bad : p.text2);
    final text = info.verb(live);
    return live ? Shine(text, style: style) : Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: style);
  }
}

/// "The provider had a problem, trying again": it stays in the reply it happened in.
class _RetryNote extends StatelessWidget {
  const _RetryNote(this.m);
  final TMsg m;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final list = asList(m.d['retries']);
    final last = list.last;
    final why = '${asMap(last['error'])['message'] ?? ''}'.split('\n').first;
    final on = m.d['retrying'] == true;
    final attempt = ((last['attempt'] as num?)?.toInt() ?? list.length) + 1;
    final text = on
        ? t('The provider had a problem. Trying again (attempt {})', attempt)
        : (list.length == 1 ? t('The provider had a problem. It went on after 1 retry') : t('The provider had a problem. It went on after {} retries', list.length));
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(padding: const EdgeInsets.only(top: 2), child: on ? const Busy(size: 9) : Icon(LucideIcons.refreshCw, size: 13, color: p.warn)),
          const SizedBox(width: 9),
          Expanded(
            child: Text(why.isEmpty ? text : '$text\n$why', maxLines: 3, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text2)),
          ),
        ],
      ),
    );
  }
}

/// A run that failed, in plain words: what happened, what usually fixes it, and the two ways on.
class ErrorCard extends StatelessWidget {
  const ErrorCard(this.message, {super.key, this.model, this.onRetry, this.onModel});
  final String message;
  final String? model;
  final VoidCallback? onRetry, onModel;

  /// The title and the hint for an error, from what it says.
  static (String, String) read(String text) {
    bool has(String re) => RegExp(re, caseSensitive: false).hasMatch(text);
    if (has(r'ConnectionRefused|ECONNREFUSED|ENOTFOUND|fetch failed|unable to connect|network')) {
      return ('Couldn\'t reach the provider', 'The model\'s address didn\'t answer. If it runs on your own computer, make sure it is running; otherwise check the provider under Models.');
    }
    if (has(r'\b401\b|unauthori[sz]ed|invalid api key|authentication')) return ('The provider rejected the sign-in', 'The key or sign-in for this provider isn\'t accepted. Connect it again under Models.');
    if (has(r'\b429\b|rate ?limit|too many requests')) return ('Too many requests', 'The provider is slowing requests down. Wait a moment and try again, or switch to another model.');
    if (has(r'\b402\b|quota|billing|insufficient|credit|subscription plan')) return ('Plan or credit limit', 'Your plan doesn\'t allow this model or has run out. Pick another model or top up with the provider.');
    if (has(r'timeout|timed out|\b504\b')) return ('The provider took too long', 'The model took too long to answer. Try again, or use a faster model for this step.');
    if (has(r'context|too long|maximum.*tokens|\b413\b')) return ('The conversation is too long for this model', 'Open Context to remove messages, compact the context, or pick a model with more room.');
    if (has(r'\b400\b|invalid.argument|bad request')) return ('The provider refused the request', 'Something in what was sent is not accepted by this model. It is not about your account: try again, and if it happens again switch models.');
    if (has(r'\b5\d\d\b|internal server|overloaded|unavailable')) return ('The provider had a problem', 'That is on their side. Try again in a bit or switch models.');
    return ('The run failed', '');
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final (title, hint) = read(message);
    return Container(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
      decoration: BoxDecoration(color: p.delFill, borderRadius: BorderRadius.circular(20)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(LucideIcons.circleAlert, size: 16, color: p.bad),
              const SizedBox(width: 9),
              Expanded(child: Text(t(title), style: T.sub.copyWith(color: p.text, fontWeight: FontWeight.w600))),
              if (model != null && model!.isNotEmpty) Text(model!, style: T.tiny.copyWith(color: p.text3)),
            ],
          ),
          const SizedBox(height: 6),
          SelectableText(
            message.length > 600 ? '${message.substring(0, 600)}…' : message,
            textDirection: isRtl(message) ? TextDirection.rtl : TextDirection.ltr,
            textAlign: TextAlign.start,
            style: T.small.copyWith(color: p.text2),
          ),
          if (hint.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(t(hint), style: T.small.copyWith(color: p.text))),
          if (onRetry != null || onModel != null)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Row(
                children: [
                  if (onRetry != null) Btn(t('Try again'), small: true, wide: false, icon: LucideIcons.refreshCw, onTap: onRetry),
                  if (onRetry != null && onModel != null) const SizedBox(width: 8),
                  if (onModel != null) Btn(t('Change model'), small: true, wide: false, kind: Kind.soft, icon: LucideIcons.cpu, onTap: onModel),
                ],
              ),
            ),
        ],
      ),
    );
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
    final add = files.fold<int>(0, (n, f) => n + (f['additions'] as int)), del = files.fold<int>(0, (n, f) => n + (f['deletions'] as int));
    return Panel(
      onTap: onTap,
      r: 20,
      pad: const EdgeInsets.fromLTRB(14, 10, 14, 6),
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Row(
              children: [
                Text(files.length == 1 ? t('1 file changed') : t('{} files changed', files.length), style: T.tiny.copyWith(color: p.text3)),
                const Spacer(),
                Plus(add, del, size: 11.5),
                const SizedBox(width: 6),
                Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 14, color: p.text3),
              ],
            ),
          ),
          for (final f in files.take(4))
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(
                children: [
                  FileIc('${f['file']}', size: 16),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(shortPath('${f['file']}', root), maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, style: T.sub.copyWith(color: p.text, fontWeight: FontWeight.w500)),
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

/// Messages that aren't a reply: yours, a command you ran, a summary, a note from AFH.
class OtherMsg extends StatelessWidget {
  const OtherMsg(this.s, this.m, {super.key, required this.onLong, this.onRewind, this.onContinue});
  final ThreadStore s;
  final TMsg m;
  final VoidCallback onLong;
  final VoidCallback? onRewind, onContinue;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    switch (m.type) {
      case 'user':
        final waiting = (m.d['waiting'] == true || m.d['pending'] == true) && s.running;
        final steer = m.d['steer'] == true || m.d['waiting'] == true;
        final cmd = asMap(m.d['command']);
        final raw = '${m.d['text'] ?? ''}';
        // a command you ran reads as the command, not as the long prompt behind it
        final text = cmd.isEmpty ? raw : (cmd['name'] == 'goal' ? '${cmd['args'] ?? raw}' : '/${cmd['name']}${'${cmd['args'] ?? ''}'.isEmpty ? '' : ' ${cmd['args']}'}');
        final at = (asMap(m.d['time'])['created'] as num?)?.toInt();
        final read = m.d['read'] != null && m.d['read'] != false;
        final note = keptInVault(m.d)
            ? t('Kept in your vault. The model never reads it.')
            : (!steer ? null : (read ? t('Note read. It carried on with it.') : (waiting ? t('It reads this at its next step') : null)));
        return Mine(
          text,
          shots: [for (final f in asList(m.d['files'])) Shot.remote(f, s.pc)],
          onLong: onLong,
          note: note,
          foot: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (cmd['name'] == 'goal') ...[Icon(LucideIcons.target, size: 13, color: p.text3), const SizedBox(width: 5), Text(t('Goal'), style: T.tiny.copyWith(color: p.text3)), const SizedBox(width: 8)],
              if (at != null) Text(TimeOfDay.fromDateTime(DateTime.fromMillisecondsSinceEpoch(at)).format(context), textDirection: TextDirection.ltr, style: T.tiny.copyWith(color: p.text3)),
              const SizedBox(width: 4),
              if (onRewind != null) Ic(LucideIcons.undo2, size: 30, icon_: 14.5, color: p.text3, tip: t('Rewind or undo from here'), onTap: onRewind),
              if (raw.isNotEmpty) Ic(LucideIcons.copy, size: 30, icon_: 14, color: p.text3, tip: t('Copy'), onTap: () => copyText(context, raw)),
            ],
          ),
        );
      case 'shell':
        final code = m.d['exitCode'];
        final cmd = '${m.d['command'] ?? m.d['text'] ?? ''}';
        return Padding(
          padding: const EdgeInsets.fromLTRB(gutter, 14, gutter, 4),
          child: Container(
            padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
            decoration: BoxDecoration(color: p.code, borderRadius: BorderRadius.circular(18)),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    CmdIc(cmd, size: 15),
                    const SizedBox(width: 8),
                    Expanded(child: Text(t('You ran'), style: T.tiny.copyWith(color: p.text3))),
                    if (code is num && code != 0) Text(t('exit {}', code), style: T.tiny.copyWith(color: p.bad, fontWeight: FontWeight.w600)),
                  ],
                ),
                const SizedBox(height: 4),
                SelectableText(cmd, textDirection: TextDirection.ltr, style: T.code.copyWith(color: p.text, fontSize: 12.5)),
                if ('${m.d['output'] ?? ''}'.trim().isNotEmpty)
                  ConstrainedBox(
                    constraints: const BoxConstraints(maxHeight: 260),
                    child: SingleChildScrollView(
                      child: SizedBox(
                        width: double.infinity,
                        child: SelectableText(tidyOutput('${m.d['output']}'.trimRight()), textDirection: TextDirection.ltr, style: T.code.copyWith(color: p.text2, fontSize: 12, height: 1.6)),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        );
      case 'compaction':
        final n = (asMap(m.d['metadata'])['compacted'] as num?)?.toInt() ?? 0;
        return Padding(
          padding: const EdgeInsets.fromLTRB(gutter, 16, gutter, 6),
          child: QuietLine(
            n > 0 ? (n == 1 ? t('1 earlier message was summed up') : t('{} earlier messages were summed up', n)) : t('Earlier messages were summed up'),
            icon: LucideIcons.archive,
            onTap: () => thoughtSheet(context, '${m.d['text'] ?? ''}'.trim().isEmpty ? t('No summary was kept.') : '${m.d['text']}', title: t('Summary')),
          ),
        );
      case 'model-switched':
        return _line(p, LucideIcons.cpu, t('Switched model to {}', s.hub.modelName(m.d['model'])));
      case 'agent-switched':
        return _line(p, LucideIcons.bot, t('Switched agent to {}', '${m.d['agent'] ?? ''}'));
      case 'idle':
        // history: a run that failed. The live card already shows it when it is the last thing in the thread.
        final e = m.d['error'];
        if (m.d['outcome'] != 'failed' || e == null || isStopError(e) || (identical(s.msgs.lastOrNull, m) && s.runError != null)) return const SizedBox();
        return Padding(
          padding: const EdgeInsets.fromLTRB(gutter, 10, gutter, 4),
          child: ErrorCard(e is Map ? '${e['message'] ?? e}' : '$e'),
        );
    }
    final text = '${m.d['text'] ?? ''}'.trim();
    final meta = asMap(m.d['metadata']);
    final kind = '${meta['notice'] ?? (text.startsWith('[Goal autopilot') ? 'goal' : '')}';
    final label = '${meta['label'] ?? ''}'.trim();
    final icon = switch (kind) {
      'goal' => LucideIcons.target,
      'todo' => LucideIcons.listChecks,
      'hook' => LucideIcons.webhook,
      'limit' || 'loop' || 'stalled' => LucideIcons.triangleAlert,
      'resume' => LucideIcons.refreshCw,
      'chrome' || 'chrome-setup' => LucideIcons.globe,
      'account' => LucideIcons.user,
      'model' => LucideIcons.sparkles,
      'skill' => LucideIcons.bookOpen,
      'plugin' => LucideIcons.plug,
      _ => LucideIcons.info,
    };
    final head = label.isNotEmpty
        ? label
        : switch (kind) {
            'goal' => t('Kept going toward the goal'),
            'todo' => t('Checked what is left on its list'),
            'hook' => t('A check failed, so it went on'),
            _ => text.split('\n').first,
          };
    if (head.isEmpty) return const SizedBox();
    final long = text.isNotEmpty && text != head;
    return Padding(
      padding: const EdgeInsets.fromLTRB(gutter, 10, gutter, 2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          QuietLine(head, icon: icon, onTap: long ? () => thoughtSheet(context, text, title: t('What it was told')) : null),
          if (kind == 'stalled' && text.isEmpty && onContinue != null && identical(s.msgs.lastOrNull, m) && !s.running)
            Padding(
              padding: const EdgeInsetsDirectional.only(start: 28, top: 2, bottom: 4),
              child: Btn(t('Continue'), small: true, wide: false, kind: Kind.soft, icon: LucideIcons.play, onTap: onContinue),
            ),
        ],
      ),
    );
  }

  Widget _line(Pal p, IconData icon, String text) => Padding(
    padding: const EdgeInsets.fromLTRB(gutter, 12, gutter, 2),
    child: Row(
      children: [
        Icon(icon, size: 14, color: p.text3),
        const SizedBox(width: 8),
        Expanded(child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3))),
      ],
    ),
  );
}

/// Kept so a list can show a thread's question without importing the whole screen.
Widget modelLogo(Hub h, J s, {double size = 16}) {
  final m = asMap(s['model']);
  return Logo('${m['providerID'] ?? ''}', name: h.providerNames['${m['providerID']}'] ?? '', model: '${m['id'] ?? ''}', size: size, family: true);
}
