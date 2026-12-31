// A thread on a computer: the conversation, the work behind it, and what it changed.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:share_plus/share_plus.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/native.dart';
import '../core/relay.dart';
import '../core/store.dart';
import '../ui/badge.dart';
import '../ui/box.dart';
import '../ui/convo.dart';
import '../ui/diff.dart';
import '../ui/zero.dart';
import '../ui/media.dart';
import '../ui/next.dart';
import 'asks.dart';
import 'chat.dart' show ConvoBar;
import 'files.dart';
import 'pick.dart';
import 'rafiq.dart';
import 'scene.dart';
import 'steps.dart';
import 'thread_more.dart';
import 'turn.dart';
import 'vault_sheet.dart';
import 'work.dart';

/// The name a piece of work has on home, whatever shape it is in there (an approval, running work, ended work).
String spotOf(Hub h, String sid) => '${h.computer.id}/$sid';

/// Where a thread's own title starts on its page: the words of the row it opened from travel to here.
Offset threadTitleTo(BuildContext c) => Offset(Directionality.of(c) == TextDirection.rtl ? MediaQuery.sizeOf(c).width - 22 : 22, MediaQuery.paddingOf(c).top + 70);

/// Opens a thread out of its own row (the first of [spots] on screen, else whatever was pressed), and it is put
/// back there when it closes.
void openThread(BuildContext context, Hub h, String sid, {List<String>? spots, String? title, Offset Function(Rect row, bool rtl)? titleAt}) {
  // the agent's own conversation is Rafiq's screen, not a thread
  if (h.rafiqs(sid)) {
    openRafiq(context);
    return;
  }
  Tap.light();
  Snd.open();
  openFromRow(context, ThreadScreen(h, sid), spots: spots ?? [spotOf(h, sid)], title: title, titleAt: titleAt, titleTo: threadTitleTo);
}

Att2 toAtt2(Att a) => Att2(a.label, a.mime, () => a.file.readAsBytes(), local: a.name);

/// Continue session `sid` on another computer of the account: its files, chat and context go there (engine/move.py).
/// `to` given (bring it back), straight there; else pick one of the online ones. The name of where it went, or null.
Future<String?> moveSession(BuildContext context, Hub h, String sid, {String? to, String? toName}) async {
  var id = to, name = toName;
  if (id == null) {
    try {
      await Account.i.refresh();
    } catch (_) {}
    final rows = [for (final c in Account.i.computers) if (c.online && c.id != h.computer.id) c];
    if (!context.mounted) return null;
    if (rows.isEmpty) {
      toast(context, t('No other computer of yours is online. Open AFH there, signed in to the same account.'), bad: true);
      return null;
    }
    await actions(context, title: t('Continue on…'), [
      for (final c in rows) Act(c.name, LucideIcons.monitor, () {
        id = c.id;
        name = c.name;
      }),
    ]);
    if (id == null) return null;
  }
  if (!context.mounted) return null;
  toast(context, t('Moving to {}: its files, chat and context…', name ?? ''));
  try {
    final got = asMap(await h.pc.call('POST', '/api/sessions/$sid/move', body: {'to': id}, timeout: const Duration(minutes: 10)));
    if (context.mounted) toast(context, t('It continues on {}, in {}', '${got['name'] ?? name}', '${got['folder'] ?? ''}'));
    return '${got['name'] ?? name ?? ''}';
  } catch (e) {
    if (context.mounted) toast(context, '$e', bad: true);
    return null;
  }
}

class ThreadScreen extends StatefulWidget {
  const ThreadScreen(this.hub, this.sid, {super.key, this.page = 0});
  final Hub hub;
  final String sid;
  final int page;
  @override
  State<ThreadScreen> createState() => _ThreadScreenState();
}

class _ThreadScreenState extends State<ThreadScreen> {
  Hub get h => widget.hub;
  late final ThreadStore s = h.thread(widget.sid);
  final _scroll = ScrollController();
  final _text = TextEditingController();
  List<J>? _commands;
  String? _prev;

  String get _key => '${h.computer.id}/${widget.sid}';

  @override
  void initState() {
    super.initState();
    _prev = Notify.openThread;
    Notify.openThread = _key;
    s.addListener(_redraw);
    h.addListener(_redraw);
    s.load();
    Settings.i.put('seen.${widget.sid}', '${DateTime.now().millisecondsSinceEpoch}', quiet: true);
    if (widget.page > 0) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _go(widget.page) : null);
  }

  void _redraw() => mounted ? setState(() {}) : null;

  @override
  void dispose() {
    Notify.openThread = _prev;
    final sid = widget.sid;
    Future(() => Settings.i.put('seen.$sid', '${DateTime.now().millisecondsSinceEpoch}'));
    s.removeListener(_redraw);
    h.removeListener(_redraw);
    _scroll.dispose();
    _text.dispose();
    super.dispose();
  }

  Future<void> _try(Future<void> Function() f, [String? done]) async {
    try {
      await f();
      if (done != null && mounted) toast(context, done);
    } catch (e) {
      if (mounted) toast(context, '$e', bad: true);
    }
  }

  // ---- sending ----

  /// The vault, from the message box: the secret picked there is written into the message by name.
  Future<void> _vault() async {
    final ref = await openVault(context, h, sid: s.sid);
    if (ref != null && mounted) writeVaultRef(_text, ref);
  }

  Future<bool> _send(String text, List<Att> files) async {
    try {
      if (text.startsWith('!') && text.length > 1 && files.isEmpty) {
        await h.pc.post('/api/sessions/${s.sid}/shell', {'command': text.substring(1).trim()});
        await s.load();
        return true;
      }
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) _scroll.animateTo(0, duration: slow, curve: Curves.easeOutQuint);
      });
      await s.send(text, files: [for (final f in files) toAtt2(f)]);
      unawaited(Notify.allowed());
      return true;
    } catch (e) {
      if (mounted) toast(context, '$e', bad: true);
      return false;
    }
  }

  Future<List<Hint>> _suggest(String sign, String word) async {
    final w = word.toLowerCase();
    if (sign == '/') {
      _commands ??= await h.pc.get('/api/commands?directory=${Uri.encodeQueryComponent(s.dir)}').then((v) => asList(v), onError: (_) => <J>[]);
      return [
        for (final c in _commands!)
          if ('${c['name']}'.toLowerCase().startsWith(w)) Hint('/${c['name']}', '/${c['name']}', sub: '${c['description'] ?? ''}'),
      ].take(12).toList();
    }
    try {
      final got = asMap(await h.pc.get('/api/files/search?directory=${Uri.encodeQueryComponent(s.dir)}&q=${Uri.encodeQueryComponent(word)}&limit=20'));
      return [
        for (final f in (got['files'] as List? ?? const [])) Hint('@$f', baseName('$f'), sub: '$f', icon: fileIcon('$f')),
      ];
    } catch (_) {
      return const [];
    }
  }

  // ---- what you can do with it ----

  Future<void> _rename() async {
    final n = await askText(context, t('Rename'), value: s.title);
    if (n != null && n.isNotEmpty) await _try(() => h.change(s.sid, {'title': n}));
    s.session['title'] = n?.isNotEmpty == true ? n : s.session['title'];
    _redraw();
  }

  Future<void> _model() async {
    final m = asMap(s.session['model']);
    final got = await pickModel(context, hubModels(h), current: '${m['providerID']}/${m['id']}', effort: m['variant'] as String?);
    if (got == null) return;
    setState(() => s.session['model'] = got.ref);
    await _try(() => h.change(s.sid, {'model': got.ref}));
  }

  Future<void> _mode() async {
    final got = await pickMode(context, modeOf(s.session));
    if (got == null) return;
    final meta = asMap(s.session['metadata']);
    setState(() => s.session['metadata'] = {...meta, 'afh': {...asMap(meta['afh']), 'mode': got}});
    await _try(() => h.change(s.sid, {'mode': got}));
  }

  Future<void> _agent() async {
    final got = await pickAgent(context, h, s.session['agent'] as String?);
    if (got == null) return;
    setState(() => s.session['agent'] = got);
    await _try(() => h.change(s.sid, {'agent': got}));
  }

  Future<void> _fork([String? before]) => _try(() async {
    final n = asMap(await h.pc.post('/api/sessions/${s.sid}/fork', {'before': ?before}));
    await h.load();
    if (mounted) unawaited(Navigator.of(context).pushReplacement(MaterialPageRoute(builder: (_) => ThreadScreen(h, '${n['id']}'))));
  });

  /// Going back from one of your messages: the chat, the files changed since, or both. It is kept at once, and
  /// the message you undid goes back into the box, ready to edit and send again.
  Future<void> _rewind(TMsg m, {bool files = true, bool chat = true}) => _try(() async {
    if (s.running) {
      await h.stop(s.sid);
      await Future<void>.delayed(const Duration(milliseconds: 700));
    }
    final staged = asMap(await h.pc.post('/api/sessions/${s.sid}/revert', {'messageId': m.id, 'files': files, 'messages': chat}));
    if (!chat && ((staged['files'] as List?)?.length ?? 0) == 0) {
      // nothing was changed on disk after that message: there is nothing to put back
      try {
        await h.pc.post('/api/sessions/${s.sid}/revert/clear');
      } catch (_) {}
      if (mounted) toast(context, t('No file was changed after that message'));
      return;
    }
    await h.pc.post('/api/sessions/${s.sid}/revert/commit');
    await s.load();
    if (!mounted) return;
    if (chat && '${m.d['text'] ?? ''}'.isNotEmpty && asMap(m.d['command']).isEmpty) setState(() => _text.text = '${m.d['text']}');
    toast(context, chat && files ? t('Rewound the chat and the files') : (chat ? t('Rewound the chat') : t('Put the files back')));
  });

  List<Act> _rewinds(TMsg m) => [
    Act(t('Rewind chat and files'), LucideIcons.undo2, () => _rewind(m), sub: t('Back to just before this message')),
    Act(t('Rewind the chat only'), LucideIcons.messageSquareOff, () => _rewind(m, files: false), sub: t('Your files stay as they are')),
    Act(t('Undo file changes only'), LucideIcons.fileX, () => _rewind(m, chat: false), sub: t('The chat stays as it is')),
  ];

  /// The rewind key under one of your messages.
  Future<void> _rewindMenu(TMsg m) => actions(context, title: t('Rewind or undo from here'), _rewinds(m));

  /// A new thread with everything up to the end of this reply.
  Future<void> _forkAfter(List<TMsg> turn) {
    final at = s.msgs.indexOf(turn.last);
    final next = at < 0 ? null : s.msgs.skip(at + 1).where((m) => m.type == 'user').firstOrNull;
    return _fork(next?.id);
  }

  /// The run failed or stalled: tell it to pick up where it left off.
  Future<void> _retry() => _send('Continue — the previous attempt failed. Pick up where you left off.', []);

  Future<void> _menuMine(TMsg m) => actions(context, [
    Act(t('Copy'), LucideIcons.copy, () => copyText(context, '${m.d['text'] ?? ''}')),
    Act(t('Select text'), LucideIcons.textSelect, () => selectSheet(context, '${m.d['text'] ?? ''}')),
    Act(t('Fork from here'), LucideIcons.gitBranch, () => _fork(m.id), sub: t('A new thread with everything before this message')),
    null,
    ..._rewinds(m),
  ]);

  Future<void> _goal() async {
    final text = await askText(context, t('Goal for this thread'), value: '${s.goal?['text'] ?? ''}', lines: 3, hint: t('It keeps working until this is done.'), action: t('Start'));
    if (text == null || text.isEmpty) return;
    await _try(() async {
      s.goal = asMap(await h.pc.put('/api/sessions/${s.sid}/goal', {'text': text, 'autopilot': true, 'start': true}));
    }, t('It is working toward the goal'));
  }

  Future<void> _move({String? to, String? name}) async {
    if (await moveSession(context, h, s.sid, to: to, toName: name) != null) await s.load();
  }

  Future<void> _menu() => actions(context, title: s.title, [
    Act(t('Plan and progress'), LucideIcons.listChecks, () => _go(1), sub: s.todos.isEmpty ? null : t('{} of {} done', s.todos.where((x) => x['status'] == 'completed').length, s.todos.length)),
    Act(t('Changes'), LucideIcons.fileDiff, () => _go(2), sub: (s.diff?.length ?? 0) == 0 ? null : t('{} files changed', s.diff!.length)),
    Act(t('Context'), LucideIcons.layers, () => go(context, ContextPage(s)), sub: t('What the model sees now. Reword or remove messages')),
    Act(t('What the model is told'), LucideIcons.scrollText, () => go(context, PromptPage(s)), sub: t('The prompt, your rules and the project\'s memory')),
    null,
    Act(t('Rename'), LucideIcons.pencil, _rename),
    Act(t('Model'), LucideIcons.cpu, _model, sub: h.modelName(s.session['model'])),
    Act(t('What it may do'), LucideIcons.shield, _mode, sub: t(modeOf_(modeOf(s.session)).$2)),
    Act(t('Agent'), LucideIcons.bot, _agent, sub: s.session['agent'] == null ? null : '${s.session['agent']}'.replaceFirstMapped(RegExp('^.'), (m) => m[0]!.toUpperCase())),
    Act(t('Set a goal'), LucideIcons.target, _goal),
    Act(t('Files in the project'), LucideIcons.folderOpen, () => go(context, FilesScreen(h, s.dir))),
    null,
    Act(t('Fork'), LucideIcons.gitBranch, () => _fork()),
    Act(t('Continue on…'), LucideIcons.send, _move, sub: t('Its files, chat and context go to another of your computers')),
    Act(t('Share the conversation'), LucideIcons.share2, () => SharePlus.instance.share(ShareParams(text: transcript(s), subject: s.title))),
    Act(t('Compact the context'), LucideIcons.foldVertical, () => _try(() => h.pc.post('/api/sessions/${s.sid}/compact'), t('Compacted')), sub: t('Sums up the older part so there is room again')),
    Act(t('Archive'), LucideIcons.archive, () => _try(() async {
      await h.change(s.sid, {'archived': true});
      if (mounted) Navigator.pop(context);
    })),
    Act(t('Delete'), LucideIcons.trash2, () async {
      if (!await confirm(context, t('Delete this thread?'), t('It is removed from {} for good. The files it changed stay as they are.', h.computer.name), t('Delete'), danger: true)) return;
      await _try(() async {
        await h.remove(s.sid);
        if (mounted) Navigator.pop(context);
      });
    }, danger: true),
  ]);

  // ---- drawing ----

  /// The messages, a reply's many steps gathered under what was asked.
  List<(TMsg?, List<TMsg>)> _items() {
    final out = <(TMsg?, List<TMsg>)>[];
    for (final m in s.msgs) {
      if (m.type == 'assistant') {
        if (out.isEmpty || out.last.$1 != null) out.add((null, []));
        out.last.$2.add(m);
      } else if (m.type != 'system') {
        out.add((m, const []));
      }
    }
    return out;
  }

  /// Where it runs and how the line to it is, under the name.
  (Color, String) _status(Pal p) => switch (h.state) {
    'offline' => (p.text3, t('{} is offline', h.computer.name)),
    'reconnecting' || 'connecting' => (p.warn, t('Connecting to {}', h.computer.name)),
    _ => (s.running ? p.accent : p.good, '${h.computer.name} · ${baseName(s.dir)}'),
  };

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final mq = MediaQuery.paddingOf(context);
    final kb = MediaQuery.viewInsetsOf(context).bottom;
    final items = _items();
    final asks = s.asks.toList();
    final m = asMap(s.session['model']);
    final mode = modeOf_(modeOf(s.session));
    final limit = (s.usage?['contextLimit'] as num?)?.toDouble() ?? 0;
    final used = (s.usage?['lastInput'] as num?)?.toDouble() ?? 0;
    return Scaffold(
      backgroundColor: p.bg,
      body: Column(
        children: [
          Expanded(
            child: Stack(
              children: [
                !s.loaded && s.msgs.isEmpty
                    ? (s.error != null
                          ? Center(child: Empty(LucideIcons.cloudOff, t('Couldn\'t open it'), s.error!, action: t('Try again'), onTap: s.load))
                          : const Center(child: Loading()))
                    : ConvoScroll(
                        controller: _scroll,
                        top: mq.top + 150,
                        bottom: 14,
                        count: items.length + s.sending.length,
                        live: s.running,
                        empty: Empty(LucideIcons.messageSquare, t('Nothing here yet'), t('Say what you want done in {}.', baseName(s.dir))),
                        builder: (i) {
                          if (i >= items.length) {
                            final (text, files) = s.sending[i - items.length];
                            return Mine(text, shots: [for (final f in files) Shot.local(Att(name: f.local ?? '', label: f.name, mime: f.mime))], waiting: true, note: files.isEmpty ? t('Sending…') : t('Sending {} files…', files.length));
                          }
                          final (mine, turn) = items[i];
                          if (mine == null) {
                            // what it answers (your message, or a note that set it going): the log counts its minutes from there
                            final asked = i > 0 ? items[i - 1].$1 : null;
                            return Turn(
                              s,
                              turn,
                              key: ValueKey(turn.first.id),
                              last: i == items.length - 1,
                              since: (asMap(asked?.d['time'])['created'] as num?)?.toInt(),
                              onFork: () => _forkAfter(turn),
                              onChanges: () => _go(2),
                              onRetry: _retry,
                              onModel: _model,
                            );
                          }
                          return ListenableBuilder(
                            listenable: mine,
                            builder: (c, _) => OtherMsg(s, mine, onLong: () => _menuMine(mine), onRewind: mine.type == 'user' && mine.d['waiting'] != true ? () => _rewindMenu(mine) : null, onContinue: _retry),
                          );
                        },
                        tail: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                              // a question or a permission waits in the conversation, where the step it is about is
                              if (asks.isNotEmpty)
                                Padding(
                                  padding: const EdgeInsets.fromLTRB(gutter, 10, gutter, 0),
                                  child: Rise(0, dy: 22, child: AskCard(asks.first, key: ValueKey(asks.first.id))),
                                ),
                            if (s.running && (items.isEmpty || items.last.$1 != null))
                              Padding(
                                padding: const EdgeInsets.fromLTRB(gutter, 12, gutter, 0),
                                child: QuietLine(t('Starting'), live: true),
                              ),
                            if (asMap(asMap(asMap(s.session['metadata'])['afh'])['movedTo']) case final moved when moved.isNotEmpty)
                              Padding(
                                padding: const EdgeInsets.fromLTRB(gutter, 14, gutter, 0),
                                child: Note(
                                  t('It continues on {}: its files, chat and context went there.', '${moved['name']}'),
                                  icon: LucideIcons.send,
                                  color: p.accent,
                                  action: t('Bring it here'),
                                  onTap: () => _move(to: '${moved['computer']}', name: '${moved['name']}'),
                                ),
                              ),
                            if (s.compacting case final c?)
                              Padding(
                                padding: const EdgeInsets.fromLTRB(gutter, 12, gutter, 0),
                                child: QuietLine(
                                  ((c['total'] as num?) ?? 0) > 1 ? t('Summing up earlier messages… {} of {}', c['done'] ?? 0, c['total']) : t('Summing up earlier messages…'),
                                  live: true,
                                ),
                              ),
                            if (s.runError != null && !s.running)
                              Padding(
                                padding: const EdgeInsets.fromLTRB(gutter, 14, gutter, 0),
                                child: ErrorCard(s.runError!, model: h.modelName(s.session['model']), onRetry: _retry, onModel: _model),
                              ),
                          ],
                        ),
                      ),
                // the top of the scene: back, Rafiq, more. Under them the thread's own name, big while you are at
                // its end and small once you scroll back through it. Pull it down to put the thread back in its row.
                Positioned(
                  left: 0,
                  right: 0,
                  top: 0,
                  child: PullTop(
                    child: TopGround(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          SceneTop(onMore: _menu, working: s.running && asks.isEmpty && h.state == 'live'),
                          _Head(
                            title: s.title,
                            where: _status(p).$2,
                            sign: s.running && h.state == 'live' ? const Busy(size: 8) : Dot(_status(p).$1, size: 6),
                            scroll: _scroll,
                            onTap: _menu,
                          ),
                          const SizedBox(height: 8),
                        ],
                      ),
                    ),
                  ),
                ),
                const EdgeBack(),
                PositionedDirectional(end: gutter, bottom: 10, child: ToEnd(_scroll, live: s.running)),
              ],
            ),
          ),
          Padding(
            padding: EdgeInsets.fromLTRB(12, 0, 12, kb > 0 ? 8 : 10 + mq.bottom),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                // scrolled up to read something earlier: a strip still says what it is doing now
                if (s.running)
                  ListenableBuilder(
                    listenable: _scroll,
                    builder: (c, _) {
                      final away = _scroll.hasClients && _scroll.offset > 320;
                      return Fold(
                        open: away,
                        child: !away
                            ? const SizedBox(width: double.infinity)
                            : Padding(
                                padding: const EdgeInsets.only(bottom: 8),
                                child: _Now(s, waits: asks.isNotEmpty, onTap: () => _scroll.animateTo(0, duration: slow, curve: Curves.easeOutQuint)),
                              ),
                      );
                    },
                  ),
                Composer(
                  controller: _text,
                  hint: s.paused ? t('Paused · add a note, then Resume') : s.running ? t('Add a note while it works') : t('Carry on with this work…'),
                  draft: s.sid,
                  running: s.running,
                  onStop: () => _try(() => h.stop(s.sid)),
                  onSend: _send,
                  canSend: h.state != 'offline',
                  suggest: _suggest,
                  chips: [
                    CChip(t(mode.$2), icon: mode.$1, onTap: _mode, on: const {'full', 'bypass'}.contains(modeOf(s.session))),
                    CChip(t('Vault'), icon: LucideIcons.lock, onTap: _vault),
                    CChip(
                      '${h.modelName(m)}${m['variant'] == null || m['variant'] == 'default' ? '' : ' · ${effortName('${m['variant']}')}'}',
                      lead: Logo('${m['providerID'] ?? ''}', name: h.providerNames['${m['providerID']}'] ?? '', model: '${m['id'] ?? ''}', size: 15, family: true),
                      onTap: _model,
                    ),
                    if (limit > 0 && used > 0) CChip('${(used / limit * 100).round()}%', lead: Ring(used / limit, size: 14, stroke: 2.2, color: used / limit > .8 ? p.warn : p.text2), onTap: () => _go(1)),
                    if (s.running) CChip(t(s.paused ? 'Resume' : 'Pause'), icon: s.paused ? LucideIcons.play : LucideIcons.pause, on: s.paused, onTap: () => _try(() => h.pause(s.sid, !s.paused))),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// The plan and the changes: pages of their own over the conversation.
  void _go(int i) {
    if (i == 0) return;
    go(
      context,
      _Sub(
        s,
        title: i == 1 ? t('Plan and progress') : t('Changes'),
        builder: (top) => i == 1 ? WorkPage(s, top: top, onGoal: _goal) : ChangesPage(s, top: top),
      ),
    );
  }
}

/// A thread's name under the top keys. At the end of the conversation (where you arrive) it is big, with where it
/// runs under it; scroll back through the conversation and it steps down to one small line, out of the way.
class _Head extends StatelessWidget {
  const _Head({required this.title, required this.where, required this.sign, required this.scroll, this.onTap});
  final String title, where;
  final Widget sign;
  final ScrollController scroll;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final route = RowRoute.of(context);
    return ListenableBuilder(
      listenable: Listenable.merge([scroll, ?route?.animation]),
      builder: (context, _) {
        final away = scroll.hasClients && scroll.offset > 60;
        // while the row's own words are still travelling here, they are the title
        final flying = route != null && route.title != null && route.animation != null && route.animation!.status != AnimationStatus.completed;
        return Press(
          onTap: onTap,
          scale: .99,
          dim: false,
          label: title,
          child: Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(22, 6, 22, 0),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Opacity(
                  opacity: flying ? 0 : 1,
                  child: AnimatedDefaultTextStyle(
                    duration: calmOf(context) ? Duration.zero : const Duration(milliseconds: 320),
                    curve: ease,
                    style: (away ? N.title : N.big).copyWith(color: p.text),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    child: Text(title, textDirection: isRtl(title) ? TextDirection.rtl : TextDirection.ltr),
                  ),
                ),
                AnimatedSize(
                  duration: calmOf(context) ? Duration.zero : const Duration(milliseconds: 320),
                  curve: ease,
                  alignment: AlignmentDirectional.topStart,
                  child: away
                      ? const SizedBox(width: double.infinity)
                      : Padding(
                          padding: const EdgeInsets.only(top: 2),
                          child: Row(
                            children: [
                              sign,
                              const SizedBox(width: 7),
                              Flexible(child: Tag(where)),
                            ],
                          ),
                        ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

/// A thin strip over the box while it works: what it is doing right now and for how long, wherever you have
/// scrolled to. A tap goes to the end of the conversation.
class _Now extends StatelessWidget {
  const _Now(this.s, {required this.waits, required this.onTap});
  final ThreadStore s;
  final bool waits;
  final VoidCallback onTap;

  /// What it is doing, from the newest thing in the reply being written.
  String _doing() {
    if (waits) return t('Waiting for you');
    if (s.paused) return t('Paused');
    final m = s.msgs.lastOrNull;
    if (m == null || m.type != 'assistant') return t('Starting');
    for (final x in m.parts.reversed) {
      if (x['type'] == 'tool' && stepRunning(x)) {
        final i = describeStep(x, root: s.dir);
        return '${i.now} ${i.target.split('\n').first}'.trim();
      }
      if (x['type'] == 'reasoning' && x['live'] == true) return t('Thinking');
      if (x['type'] == 'text' && x['live'] == true) return t('Writing the answer');
      break;
    }
    return t('Working');
  }

  // the reply being written says what it is doing: the strip follows it
  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: s.msgs.lastOrNull ?? s, builder: (c, _) => _strip(c));

  Widget _strip(BuildContext context) {
    final p = context.p;
    final doing = _doing();
    return Press(
      onTap: onTap,
      scale: .985,
      child: Container(
        height: 38,
        padding: const EdgeInsetsDirectional.fromSTEB(14, 0, 14, 0),
        decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(19)),
        child: Row(
          children: [
            waits ? Icon(LucideIcons.hand, size: 14, color: p.warn) : (s.paused ? Icon(LucideIcons.pause, size: 14, color: p.text2) : const Busy(size: 9)),
            const SizedBox(width: 10),
            Expanded(
              child: Swap(
                align: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                child: waits || s.paused
                    ? Text(doing, key: ValueKey(doing), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text, fontWeight: FontWeight.w600))
                    : Shine(doing, key: ValueKey(doing), style: T.small.copyWith(color: p.text, fontWeight: FontWeight.w600)),
              ),
            ),
            const SizedBox(width: 10),
            if (s.startedAt != null) LiveClock(s.startedAt!.millisecondsSinceEpoch, style: T.code.copyWith(color: p.text3, fontSize: 12)),
          ],
        ),
      ),
    );
  }
}

/// The plan or the changes of a thread, on a page of their own.
class _Sub extends StatelessWidget {
  const _Sub(this.s, {required this.title, required this.builder});
  final ThreadStore s;
  final String title;
  final Widget Function(double top) builder;
  @override
  Widget build(BuildContext context) {
    final top = MediaQuery.paddingOf(context).top + 74;
    return Scaffold(
      backgroundColor: context.p.bg,
      body: Stack(
        children: [
          ListenableBuilder(listenable: s, builder: (_, _) => builder(top)),
          Positioned(left: 0, right: 0, top: 0, child: ConvoBar(title: title, sub: s.title)),
        ],
      ),
    );
  }
}

/// What changed in this thread.
class ChangesPage extends StatelessWidget {
  const ChangesPage(this.s, {super.key, required this.top});
  final ThreadStore s;
  final double top;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final d = s.diff;
    final add = (d ?? []).fold<int>(0, (n, x) => n + ((x['additions'] as num?)?.toInt() ?? 0));
    final del = (d ?? []).fold<int>(0, (n, x) => n + ((x['deletions'] as num?)?.toInt() ?? 0));
    return RefreshIndicator(
      onRefresh: s.load,
      color: p.accent,
      backgroundColor: p.raised,
      edgeOffset: top,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
        padding: EdgeInsets.fromLTRB(gutter, top, gutter, 30),
        children: [
          if (d == null)
            const Loading()
          else if (d.isEmpty)
            Empty(LucideIcons.fileDiff, t('No changes'), t('Files this thread edits show up here, line by line.'))
          else ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 4, 4, 14),
              child: Row(
                children: [
                  Text(d.length == 1 ? t('1 file changed') : t('{} files changed', d.length), style: T.label.copyWith(color: p.text2)),
                  const Spacer(),
                  Plus(add, del),
                ],
              ),
            ),
            for (final (i, f) in d.indexed)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Rise(
                  i,
                  child: DiffFile(f, key: ValueKey(f['file']), root: s.dir, open: d.length == 1, onOpen: () => go(context, FileScreen(s.hub, '${f['file']}', root: s.dir))),
                ),
              ),
          ],
        ],
      ),
    );
  }
}

String transcript(ThreadStore s) {
  final out = StringBuffer('# ${s.title}\n');
  for (final m in s.msgs) {
    if (m.type == 'user') out.write('\n## You\n\n${m.d['text']}\n');
    if (m.type == 'assistant') {
      final text = [for (final x in m.parts) if (x['type'] == 'text') '${x['text']}'.trim()].where((x) => x.isNotEmpty).join('\n\n');
      if (text.isNotEmpty) out.write('\n## ${s.hub.modelName(m.d['model'])}\n\n$text\n');
    }
  }
  return out.toString();
}
