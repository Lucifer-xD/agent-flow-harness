// What a thread needs from you: permission for a step, an answer, or a choice between designs.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:webview_flutter_android/webview_flutter_android.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../ui/diff.dart';
import '../ui/next.dart';
import '../ui/zero.dart';
import 'thread.dart' show openThread, spotOf;

/// What it wants to do, in a few words, with an icon.
(IconData, String) askTitle(Ask a) {
  if (a.isQuestion) return (LucideIcons.messageCircleQuestionMark, t('A question for you'));
  if (a.isDesign) return (LucideIcons.palette, '${a.meta['title'] ?? t('Choose a design')}');
  final d = '${a.meta['description'] ?? a.meta['title'] ?? ''}'.trim();
  return switch (a.action) {
    'shell' => (LucideIcons.terminal, d.isEmpty ? t('Run a command') : d),
    'edit' || 'write' => (LucideIcons.filePen, asList(a.meta['files']).length > 1 ? t('Change {} files', asList(a.meta['files']).length) : t('Change {}', baseName(a.resources.firstOrNull ?? ''))),
    'read' => (LucideIcons.fileText, t('Read {}', baseName(a.resources.firstOrNull ?? ''))),
    'web' => (LucideIcons.globe, t('Open {}', Uri.tryParse(a.resources.firstOrNull ?? '')?.host ?? t('a page'))),
    'chrome' => (LucideIcons.globe, t('Use {} in Chrome', a.resources.firstOrNull ?? '')),
    'computer' => (LucideIcons.mouse, t('Use the computer')),
    'mcp' => (LucideIcons.plug, t('Use {}', a.resources.firstOrNull ?? '')),
    'skill' => (LucideIcons.sparkles, t('Use the skill {}', a.resources.firstOrNull ?? '')),
    'subagent' => (LucideIcons.users, d.isEmpty ? t('Start a subagent') : d),
    'threads' => (LucideIcons.messagesSquare, t('Read another thread')),
    _ => (LucideIcons.shield, d.isEmpty ? a.action : d),
  };
}

class AskCard extends StatefulWidget {
  const AskCard(this.ask, {super.key, this.showThread = false, this.onOpen, this.spot});
  final Ask ask;

  /// On home: the card names the thread it belongs to and opens it. Inside the thread it only says what is asked.
  final bool showThread;
  final VoidCallback? onOpen;

  /// Its place on home, for the thread to open out of the card and be put back into it.
  final String? spot;
  @override
  State<AskCard> createState() => _AskCardState();
}

class _AskCardState extends State<AskCard> with TickerProviderStateMixin {
  Ask get a => widget.ask;
  bool _busy = false;
  late final _qs = asList(a.meta['questions']);
  late final List<Set<String>> _sel = [for (final _ in _qs) <String>{}];
  late final List<TextEditingController> _other = [for (final _ in _qs) TextEditingController()];
  int _at = 0;

  /// Allowed: "No" folds away, the word lifts off the key and a tick draws itself. Denied: the card shakes its head.
  late final _went = AnimationController(vsync: this, duration: const Duration(milliseconds: 420));
  late final _shake = AnimationController(vsync: this, duration: const Duration(milliseconds: 340));

  @override
  void dispose() {
    _went.dispose();
    _shake.dispose();
    for (final c in _other) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _reply(String decision, {String? message, List<J>? answers}) async {
    if (_busy) return;
    setState(() => _busy = true);
    decision == 'reject' ? Tap.heavy() : Tap.mid();
    decision == 'reject' || decision == 'dismiss' ? Snd.no() : Snd.yes();
    // the answer shows on the card before the card goes (it leaves the moment the answer is sent)
    if (!calmOf(context) && !a.isQuestion && !a.isDesign) {
      if (decision == 'reject') {
        await _shake.forward(from: 0).orCancel.catchError((_) {});
      } else {
        unawaited(_went.forward().orCancel.catchError((_) {}));
        await Future<void>.delayed(const Duration(milliseconds: 300));
      }
    }
    try {
      await a.reply(decision, message: message, answers: answers);
    } catch (e) {
      if (mounted) {
        _went.value = 0;
        setState(() => _busy = false);
        toast(context, '$e', bad: true);
      }
    }
  }

  void _open() {
    if (widget.onOpen != null) return widget.onOpen!();
    openThread(context, a.hub, a.sid, spots: [?widget.spot, spotOf(a.hub, a.sid)], title: a.thread, titleAt: (row, rtl) => Offset(rtl ? row.right - 16 : row.left + 16, row.top + 38));
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final (_, what) = askTitle(a);
    final s = a.hub.session(a.sid);
    final where = [a.hub.computer.name, if (s != null) baseName(dirOf(s))].where((x) => x.isNotEmpty).join(' · ');
    final rtl = Directionality.of(context) == TextDirection.rtl;
    // waits for you: whose it is, what it wants, and the answer one press under it
    final card = Container(
      key: widget.spot == null ? null : rowSpot(widget.spot!),
      decoration: BoxDecoration(color: p.raised, borderRadius: BorderRadius.circular(26), boxShadow: p.edge),
      padding: const EdgeInsets.all(16),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Press(
            onTap: widget.showThread ? _open : null,
            scale: .985,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (widget.showThread) ...[
                  Row(
                    children: [
                      Expanded(child: Align(alignment: AlignmentDirectional.centerStart, child: Tag(where))),
                      Text(t('Open it'), style: T.small.copyWith(fontSize: 12, color: p.text3)),
                      Icon(rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 14, color: p.text3),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(a.thread, maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: isRtl(a.thread) ? TextDirection.rtl : TextDirection.ltr, style: N.title.copyWith(color: p.text)),
                  const SizedBox(height: 2),
                  Text(what, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.sub.copyWith(fontSize: 14, color: p.text2)),
                ] else
                  Text(what, maxLines: 3, overflow: TextOverflow.ellipsis, style: N.title.copyWith(color: p.text)),
              ],
            ),
          ),
          if (a.isQuestion) ..._question() else if (a.isDesign) ..._design() else ..._permission(),
        ],
      ),
    );
    return AnimatedBuilder(
      animation: _shake,
      child: card,
      builder: (context, child) {
        final v = _shake.value;
        // 7 one way, 6 back, 4 again, then still
        final x = v == 0 || v == 1 ? 0.0 : (v < .2 ? 7 * v / .2 : v < .45 ? 7 - 13 * (v - .2) / .25 : v < .7 ? -6 + 10 * (v - .45) / .25 : 4 - 4 * (v - .7) / .3);
        return Transform.translate(offset: Offset(x, 0), child: child);
      },
    );
  }

  // ---- permission ----

  List<Widget> _permission() {
    final p = context.p;
    final files = asList(a.meta['files']);
    final cmd = '${a.meta['command'] ?? a.meta['script'] ?? ''}'.trim();
    final url = a.action == 'web' ? '${a.meta['url'] ?? ''}' : '';
    Widget quiet(String label, VoidCallback onTap) => Press(
      onTap: _busy ? null : onTap,
      scale: .96,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        child: Text(label, style: T.small.copyWith(fontSize: 12.5, fontWeight: FontWeight.w500, color: p.text3)),
      ),
    );
    return [
      if (cmd.isNotEmpty) ...[const SizedBox(height: 12), CmdBlock(cmd, lines: widget.showThread ? 2 : 6)],
      if (url.isNotEmpty) ...[
        const SizedBox(height: 10),
        Text(
          url,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: T.code.copyWith(color: p.text2),
        ),
      ],
      if (files.isNotEmpty) ...[
        const SizedBox(height: 12),
        ConstrainedBox(
          constraints: const BoxConstraints(maxHeight: 280),
          child: SingleChildScrollView(
            child: Column(
              children: [
                for (final (i, f) in files.indexed)
                  Padding(
                    padding: EdgeInsets.only(top: i == 0 ? 0 : 8),
                    child: DiffFile(f, root: dirOf(a.hub.session(a.sid) ?? {}), open: files.length == 1),
                  ),
              ],
            ),
          ),
        ),
      ],
      const SizedBox(height: 14),
      AnimatedBuilder(
        animation: _went,
        builder: (context, _) {
          final v = ease.transform(_went.value);
          TextStyle word(Color c) => T.btn.copyWith(fontSize: 15, fontWeight: FontWeight.w600, color: c);
          return SizedBox(
            height: 50,
            child: Row(
              children: [
                if (v < 1)
                  Expanded(
                    flex: math.max(1, ((1 - v) * 1000).round()),
                    child: Opacity(
                      opacity: (1 - v * 1.6).clamp(0.0, 1.0),
                      child: Press(
                        onTap: _busy ? null : () => _reply('reject'),
                        onLong: _busy ? null : _denyWhy,
                        scale: .96,
                        label: t('No'),
                        child: Container(
                          height: 50,
                          alignment: Alignment.center,
                          clipBehavior: Clip.hardEdge,
                          decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(17)),
                          child: Text(t('No'), maxLines: 1, softWrap: false, overflow: TextOverflow.clip, style: word(p.text)),
                        ),
                      ),
                    ),
                  ),
                SizedBox(width: 10 * (1 - v)),
                Expanded(
                  flex: 1000,
                  child: Press(
                    onTap: _busy ? null : () => _reply('once'),
                    scale: .96,
                    label: t('Allow'),
                    child: Container(
                      height: 50,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(color: p.inv, borderRadius: BorderRadius.circular(17)),
                      child: Stack(
                        alignment: Alignment.center,
                        children: [
                          Opacity(
                            opacity: (1 - _went.value * 3).clamp(0.0, 1.0),
                            child: Transform.translate(offset: Offset(0, -10 * v), child: Text(t('Allow'), style: word(p.onInv))),
                          ),
                          if (_went.value > 0) CustomPaint(size: const Size(24, 24), painter: _Tick(((_went.value - .25) / .75).clamp(0.0, 1.0), p.onInv)),
                        ],
                      ),
                    ),
                  ),
                ),
              ],
            ),
          );
        },
      ),
      const SizedBox(height: 8),
      Center(
        child: Wrap(
          alignment: WrapAlignment.center,
          spacing: 6,
          children: [
            if (a.always == null)
              quiet(t('Allow for the rest of this thread'), () => _reply('always'))
            else if (a.always!.isNotEmpty)
              quiet(a.action == 'shell' ? t('Always allow this command') : t('Always allow this here'), () => _reply('always')),
            quiet(t('No, and say why'), _denyWhy),
          ],
        ),
      ),
    ];
  }

  Future<void> _denyWhy() async {
    final m = await askText(context, t('What should it do instead?'), lines: 3, action: t('Deny'));
    if (m != null) _reply('reject', message: m);
  }

  // ---- question ----

  bool _done(int i) => _sel[i].isNotEmpty || _other[i].text.trim().isNotEmpty;

  void _send() => _reply(
    'answer',
    answers: [
      for (var i = 0; i < _qs.length; i++) {'selected': _sel[i].toList(), 'other': _other[i].text.trim()},
    ],
  );

  List<Widget> _question() {
    final p = context.p;
    if (_qs.isEmpty) return const [];
    final q = _qs[_at];
    final multi = q['multiple'] == true;
    return [
      const SizedBox(height: 14),
      Swap(
        align: Alignment.topLeft,
        child: Column(
          key: ValueKey(_at),
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              '${q['question'] ?? ''}',
              textDirection: isRtl('${q['question'] ?? ''}') ? TextDirection.rtl : TextDirection.ltr,
              style: T.body.copyWith(color: p.text, fontWeight: FontWeight.w500, height: 1.4),
            ),
            const SizedBox(height: 11),
            ConstrainedBox(
              constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * .34),
              child: SingleChildScrollView(
                child: Column(
                  children: [
                    for (final o in asList(q['options']))
                      Padding(
                        padding: const EdgeInsets.only(bottom: 7),
                        child: Press(
                          scale: .98,
                          onTap: () => setState(() {
                            final l = '${o['label']}';
                            if (multi) {
                              _sel[_at].contains(l) ? _sel[_at].remove(l) : _sel[_at].add(l);
                            } else {
                              _sel[_at]
                                ..clear()
                                ..add(l);
                              _other[_at].clear();
                              if (_at < _qs.length - 1) {
                                Future.delayed(const Duration(milliseconds: 220), () => mounted ? setState(() => _at++) : null);
                              }
                            }
                          }),
                          child: AnimatedContainer(
                            duration: med,
                            width: double.infinity,
                            padding: const EdgeInsets.fromLTRB(14, 11, 12, 11),
                            decoration: BoxDecoration(
                              color: _sel[_at].contains('${o['label']}') ? p.tint(p.accent) : p.soft,
                              borderRadius: BorderRadius.circular(20),
                            ),
                            child: Row(
                              children: [
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text('${o['label']}', style: T.row.copyWith(color: p.text)),
                                      if ('${o['description'] ?? ''}'.isNotEmpty) Text('${o['description']}', style: T.small.copyWith(color: p.text2)),
                                    ],
                                  ),
                                ),
                                if (_sel[_at].contains('${o['label']}')) Icon(LucideIcons.check, size: 17, color: p.accent),
                              ],
                            ),
                          ),
                        ),
                      ),
                    Field(
                      _other[_at],
                      hint: t('Something else…'),
                      maxLines: 4,
                      onChanged: (s) => setState(() {
                        if (!multi && s.trim().isNotEmpty) _sel[_at].clear();
                      }),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
      const SizedBox(height: 14),
      Row(
        children: [
          if (_qs.length > 1) ...[
            for (var i = 0; i < _qs.length; i++)
              Press(
                onTap: () => setState(() => _at = i),
                child: Padding(
                  padding: const EdgeInsets.all(4),
                  child: AnimatedContainer(
                    duration: med,
                    width: i == _at ? 20 : 8,
                    height: 8,
                    decoration: BoxDecoration(color: i == _at ? p.text : (_done(i) ? p.accent : p.fill2), borderRadius: BorderRadius.circular(4)),
                  ),
                ),
              ),
            const SizedBox(width: 8),
          ],
          const Spacer(),
          Btn(t('Skip'), kind: Kind.ghost, small: true, wide: false, onTap: _busy ? null : () => _reply('dismiss')),
          const SizedBox(width: 6),
          if (_at < _qs.length - 1)
            Btn(t('Next'), small: true, wide: false, onTap: _done(_at) ? () => setState(() => _at++) : null)
          else
            Btn(t('Answer'), small: true, wide: false, busy: _busy, onTap: [for (var i = 0; i < _qs.length; i++) _done(i)].every((x) => x) ? _send : null),
        ],
      ),
    ];
  }

  // ---- designs ----

  List<Widget> _design() => [
    const SizedBox(height: 14),
    DesignPick(
      asMap(a.meta['design']),
      load: pcDesign(a.hub.pc),
      onChoose: (letter, notes) => _reply(
        'answer',
        answers: [
          {'choice': letter, 'notes': notes},
        ],
      ),
      onSkip: () => _reply('dismiss'),
      skipLabel: t('Let it choose for me'),
    ),
  ];
}

/// Reads one screen of a design as HTML, from wherever the thread that made it runs.
typedef DesignLoad = Future<String> Function(String path);

/// A thread on a computer of yours: its screens come from that computer.
DesignLoad pcDesign(Pc pc) =>
    (path) async => '${asMap(await pc.get('/api/design/file?path=${Uri.encodeQueryComponent(path)}'))['html'] ?? ''}';

/// The name an option goes by: its own, or its letter.
String designName(J o) => '${o['name'] ?? ''}'.trim().isEmpty ? t('Design {}', '${o['letter'] ?? ''}') : '${o['name']}';

/// Designs to choose between, on the card itself: every option is a live screen you can see at once, side by side.
/// A tap picks it, the corner key opens it full size to try, and a note can go with the choice ("A's colours with
/// B's layout"). The same card serves a thread and a task Rafiq sent, so a choice looks the same wherever it is asked.
class DesignPick extends StatefulWidget {
  const DesignPick(this.design, {super.key, required this.load, required this.onChoose, this.onSkip, this.skipLabel, this.ink});
  final J design;
  final DesignLoad load;

  /// The letter chosen (empty: none of them, make new options) and the note that goes with it.
  final void Function(String letter, String notes) onChoose;
  final VoidCallback? onSkip;
  final String? skipLabel;

  /// The colour a picked option is ringed with: the accent, or Rafiq's own in his chat.
  final Color? ink;
  @override
  State<DesignPick> createState() => _DesignPickState();
}

class _DesignPickState extends State<DesignPick> {
  String _pick = '';
  final _notes = TextEditingController();

  @override
  void dispose() {
    _notes.dispose();
    super.dispose();
  }

  void _open(int i) => go(
    context,
    DesignScreen(
      widget.design,
      i,
      load: widget.load,
      notes: _notes.text.trim(),
      onChoose: widget.onChoose,
    ),
    over: true,
  );

  @override
  Widget build(BuildContext context) {
    final p = context.p, ink = widget.ink ?? p.accent;
    final opts = asList(widget.design['options']);
    if (opts.isEmpty) return const SizedBox.shrink();
    final first = asList(opts.first['screens']).firstOrNull ?? const <String, dynamic>{};
    final wide = '${first['device']}' == 'desktop' || ((first['width'] as num?) ?? 390) > 700;

    Widget tile(int i) {
      final o = opts[i], l = '${o['letter'] ?? ''}', on = _pick == l;
      final s = asList(o['screens']).firstOrNull ?? const <String, dynamic>{};
      final more = asList(o['screens']).length - 1;
      return Press(
        onTap: () => setState(() => _pick = on ? '' : l),
        scale: .97,
        dim: false,
        label: designName(o),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            AspectRatio(
              aspectRatio: wide ? 16 / 10 : 9 / 16,
              child: Stack(
                fit: StackFit.expand,
                children: [
                  AnimatedContainer(
                    duration: med,
                    clipBehavior: Clip.antiAlias,
                    decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(18)),
                    foregroundDecoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(18),
                      border: Border.all(color: on ? ink : p.line, width: on ? 2.5 : 1),
                    ),
                    child: IgnorePointer(child: DesignView(widget.load, s)),
                  ),
                  // open it full size and try it
                  PositionedDirectional(
                    top: 6,
                    end: 6,
                    child: Press(
                      onTap: () => _open(i),
                      label: t('Open it full size'),
                      child: Container(
                        width: 30,
                        height: 30,
                        decoration: const BoxDecoration(color: Color(0x8C000000), shape: BoxShape.circle),
                        child: const Icon(LucideIcons.maximize2, size: 14, color: Colors.white),
                      ),
                    ),
                  ),
                  if (more > 0)
                    PositionedDirectional(
                      bottom: 7,
                      end: 7,
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                        decoration: BoxDecoration(color: const Color(0x8C000000), borderRadius: BorderRadius.circular(9)),
                        child: Text('+$more', textDirection: TextDirection.ltr, style: T.tiny.copyWith(color: Colors.white, fontWeight: FontWeight.w600)),
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: 8),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                AnimatedContainer(
                  duration: med,
                  width: 22,
                  height: 22,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(color: on ? ink : (p.dark ? p.fill2 : p.surface), shape: BoxShape.circle),
                  child: on
                      ? Icon(LucideIcons.check, size: 13, color: ink.computeLuminance() > .42 ? const Color(0xFF101010) : Colors.white)
                      : Text(l, style: T.tiny.copyWith(color: p.text, fontWeight: FontWeight.w700)),
                ),
                const SizedBox(width: 7),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text(designName(o), maxLines: wide ? 1 : 2, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text, fontWeight: FontWeight.w600, fontSize: wide ? null : 13, height: 1.25)),
                  ),
                ),
              ],
            ),
            if (wide && '${o['summary'] ?? ''}'.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 3),
                child: Text('${o['summary']}', maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3)),
              ),
          ],
        ),
      );
    }

    // phone screens stand side by side (up to three fit; more slide); wide ones go one under the other
    final Widget tiles = wide
        ? Column(
            children: [
              for (var i = 0; i < opts.length; i++) Padding(padding: EdgeInsets.only(top: i == 0 ? 0 : 14), child: tile(i)),
            ],
          )
        : opts.length <= 3
        ? Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (var i = 0; i < opts.length; i++) ...[if (i > 0) const SizedBox(width: 9), Expanded(child: tile(i))],
            ],
          )
        : SizedBox(
            height: 250,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              clipBehavior: Clip.none,
              itemCount: opts.length,
              separatorBuilder: (_, _) => const SizedBox(width: 9),
              itemBuilder: (c, i) => SizedBox(width: 116, child: tile(i)),
            ),
          );

    Widget key(String text, VoidCallback? onTap, {bool main = false}) => Opacity(
      opacity: onTap == null ? .4 : 1,
      child: Press(
        onTap: onTap,
        scale: .97,
        label: text,
        child: Container(
          height: 46,
          alignment: Alignment.center,
          padding: const EdgeInsets.symmetric(horizontal: 12),
          decoration: BoxDecoration(color: main ? p.inv : (p.dark ? p.fill2 : p.surface), borderRadius: BorderRadius.circular(23)),
          child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: main ? p.onInv : p.text, fontWeight: FontWeight.w600, fontSize: 15)),
        ),
      ),
    );
    final picked = opts.where((o) => '${o['letter']}' == _pick).firstOrNull;
    final sub = '${picked?['summary'] ?? ''}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        tiles,
        // what the picked one is, in its own words
        AnimatedSize(
          duration: med,
          curve: Curves.easeOutCubic,
          alignment: Alignment.topCenter,
          child: !wide && sub.isNotEmpty
              ? Padding(
                  padding: const EdgeInsets.only(top: 10),
                  child: Text(sub, maxLines: 3, overflow: TextOverflow.ellipsis, textDirection: isRtl(sub) ? TextDirection.rtl : TextDirection.ltr, style: T.small.copyWith(color: p.text2, height: 1.4)),
                )
              : const SizedBox(width: double.infinity),
        ),
        const SizedBox(height: 12),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 15),
          decoration: BoxDecoration(color: p.dark ? p.fill2 : p.surface, borderRadius: BorderRadius.circular(20)),
          child: TextField(
            controller: _notes,
            textDirection: writeDir(_notes.text),
            minLines: 1,
            maxLines: 4,
            onChanged: (_) => setState(() {}),
            textInputAction: TextInputAction.newline,
            cursorColor: ink,
            style: T.sub.copyWith(color: p.text),
            decoration: InputDecoration(
              isDense: true,
              border: InputBorder.none,
              contentPadding: const EdgeInsets.symmetric(vertical: 12),
              hintText: t("A note, or a mix: A's colours with B's layout"),
              hintStyle: T.sub.copyWith(color: p.text3),
            ),
          ),
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            Expanded(child: key(t('New options'), () => widget.onChoose('', _notes.text.trim()))),
            const SizedBox(width: 8),
            Expanded(
              child: key(
                _pick.isEmpty ? t('Choose one') : (_notes.text.trim().isEmpty ? t('Choose {}', _pick) : t('Choose {} with my note', _pick)),
                _pick.isEmpty ? null : () => widget.onChoose(_pick, _notes.text.trim()),
                main: true,
              ),
            ),
          ],
        ),
        if (widget.onSkip != null)
          Center(
            child: Press(
              onTap: widget.onSkip,
              label: widget.skipLabel ?? t('Skip'),
              child: Padding(
                padding: const EdgeInsets.fromLTRB(12, 12, 12, 2),
                child: Text(widget.skipLabel ?? t('Skip'), style: T.small.copyWith(color: p.text3, fontWeight: FontWeight.w500)),
              ),
            ),
          ),
      ],
    );
  }
}

/// One screen of a design, drawn at its own size and fitted to the space.
class DesignView extends StatefulWidget {
  const DesignView(this.load, this.screen, {super.key});
  final DesignLoad load;
  final J screen;

  /// Where there is no web view to draw with (a test), what stands in for a screen.
  static Widget Function(J screen)? stub;
  @override
  State<DesignView> createState() => _DesignViewState();
}

class _DesignViewState extends State<DesignView> {
  late final WebViewController _c = WebViewController()
    ..setJavaScriptMode(JavaScriptMode.unrestricted)
    ..setBackgroundColor(Colors.white);
  bool _ok = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    if (DesignView.stub == null) _load();
  }

  @override
  void didUpdateWidget(DesignView old) {
    super.didUpdateWidget(old);
    if (DesignView.stub == null && old.screen['path'] != widget.screen['path']) _load();
  }

  Future<void> _load() async {
    setState(() {
      _ok = false;
      _error = null;
    });
    try {
      var html = await widget.load('${widget.screen['path']}');
      final w = (widget.screen['width'] as num?)?.toInt() ?? 390;
      html = html.replaceAll(RegExp(r'<meta[^>]+viewport[^>]*>', caseSensitive: false), '');
      final meta = '<meta name="viewport" content="width=$w">';
      html = html.contains(RegExp('<head[^>]*>', caseSensitive: false)) ? html.replaceFirstMapped(RegExp('<head[^>]*>', caseSensitive: false), (m) => '${m[0]}$meta') : '$meta$html';
      // Android ignores the viewport's width unless told to (an iPhone fits it by itself)
      if (_c.platform case final AndroidWebViewController a) await a.setUseWideViewPort(true);
      await _c.loadHtmlString(html);
      if (mounted) setState(() => _ok = true);
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  @override
  Widget build(BuildContext context) => DesignView.stub != null
      ? DesignView.stub!(widget.screen)
      : _error != null
      ? Center(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Text(
              _error!,
              textAlign: TextAlign.center,
              style: T.small.copyWith(color: const Color(0xFF666666)),
            ),
          ),
        )
      : Stack(
          fit: StackFit.expand,
          children: [
            WebViewWidget(controller: _c),
            if (!_ok) const Center(child: Pulse(size: 22)),
          ],
        );
}

class DesignScreen extends StatefulWidget {
  const DesignScreen(this.design, this.at, {super.key, required this.load, required this.onChoose, this.notes = ''});
  final J design;
  final int at;
  final DesignLoad load;
  final void Function(String letter, String notes) onChoose;

  /// A note already written on the card: it comes along, to be finished here.
  final String notes;
  @override
  State<DesignScreen> createState() => _DesignScreenState();
}

class _DesignScreenState extends State<DesignScreen> {
  late int _at = widget.at;
  int _screen = 0;
  late final _page = PageController(initialPage: widget.at);

  @override
  void dispose() {
    _page.dispose();
    super.dispose();
  }

  Future<void> _answer(String choice) async {
    final notes = await askText(
      context,
      choice.isEmpty ? t('What should change?') : t('Anything to change in {}?', choice),
      value: widget.notes,
      lines: 3,
      hint: choice.isEmpty ? '' : t('Optional'),
      action: choice.isEmpty ? t('Make new options') : t('Use {}', choice),
    );
    if (notes == null || !mounted) return;
    Navigator.pop(context);
    widget.onChoose(choice, notes);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final opts = asList(widget.design['options']);
    final o = opts[_at];
    final screens = asList(o['screens']);
    final s = screens.isEmpty ? const <String, dynamic>{} : screens[_screen.clamp(0, screens.length - 1)];
    return Scaffold(
      backgroundColor: p.bg,
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
              child: Row(
                children: [
                  const BackBtn(icon: LucideIcons.x),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Seg(
                      [for (final x in opts) '${x['letter']}'],
                      _at,
                      (i) => setState(() {
                        _at = i;
                        _screen = 0;
                      }),
                    ),
                  ),
                  const SizedBox(width: 12),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(gutter, 8, gutter, 10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(designName(o), style: T.h1.copyWith(color: p.text)),
                  if ('${o['summary'] ?? ''}'.isNotEmpty)
                    Text(
                      '${o['summary']}',
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: T.sub.copyWith(color: p.text2),
                    ),
                ],
              ),
            ),
            if (screens.length > 1)
              SizedBox(
                height: 36,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.symmetric(horizontal: gutter),
                  itemCount: screens.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 7),
                  itemBuilder: (c, i) => Pill('${screens[i]['name'] ?? i + 1}', on: i == _screen, onTap: () => setState(() => _screen = i)),
                ),
              ),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(gutter, 12, gutter, 12),
                child: Container(
                  clipBehavior: Clip.antiAlias,
                  decoration: BoxDecoration(borderRadius: BorderRadius.circular(24)),
                  foregroundDecoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(24),
                    border: Border.all(color: p.line),
                  ),
                  child: DesignView(widget.load, s, key: ValueKey('${s['path']}')),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 12),
              child: Row(
                children: [
                  Expanded(
                    child: Btn(t('New options'), kind: Kind.soft, onTap: () => _answer('')),
                  ),
                  const SizedBox(width: 10),
                  Expanded(child: Btn(t('Use {}', '${o['letter']}'), accent: true, onTap: () => _answer('${o['letter']}'))),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A tick that draws itself, stroke by stroke.
class _Tick extends CustomPainter {
  _Tick(this.v, this.color);
  final double v;
  final Color color;
  @override
  void paint(Canvas canvas, Size size) {
    if (v <= 0) return;
    final k = size.width / 24;
    final path = Path()
      ..moveTo(5 * k, 12.5 * k)
      ..lineTo(9.5 * k, 17 * k)
      ..lineTo(19 * k, 7 * k);
    final m = path.computeMetrics().first;
    canvas.drawPath(
      m.extractPath(0, m.length * Curves.easeOut.transform(v)),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.4 * k
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round
        ..color = color,
    );
  }

  @override
  bool shouldRepaint(_Tick o) => o.v != v || o.color != color;
}
