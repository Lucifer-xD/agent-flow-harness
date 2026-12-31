// Home (the ground of the one scene: what waits for you, what is running, what ended), the strip of devices, this
// phone's own page (its chats), and Rafiq's card.
import 'package:flutter/material.dart';

import '../core/ai.dart';
import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/runs.dart';
import '../core/store.dart';
import '../ui/duo.dart';
import '../ui/next.dart';
import '../ui/rafiq_face.dart';
import '../ui/zero.dart';
import 'account.dart';
import 'asks.dart';
import 'assistants.dart';
import 'chat.dart';
import 'compose.dart';
import 'computer.dart';
import 'lists.dart';
import 'providers.dart';
import 'rafiq.dart';
import 'rows.dart';
import 'thread.dart';
import 'turn.dart' show LiveClock;

String hello() {
  final h = DateTime.now().hour;
  return h < 5
      ? t('Up late?')
      : h < 12
      ? t('Good morning')
      : h < 18
      ? t('Good afternoon')
      : t('Good evening');
}

/// Threads that are working anywhere and are yours to follow (not a subagent's, not Rafiq's own, not waiting on you).
List<(Hub, J)> workingNow() {
  final asks = Hubs.i.asks;
  return [
    for (final (h, s) in Hubs.i.threads(running: true))
      if (s['parentID'] == null && !asks.any((a) => a.sid == '${s['id']}')) (h, s),
  ];
}

/// Where a row's title starts, for the words to travel from when the row opens: past the round sign.
Offset rowTitleAt(Rect row, bool rtl) => Offset(rtl ? row.right - 60 : row.left + 60, row.top + 13);

/// Home, the ground of the one scene: what waits for you (answered in place), what is running now with its step
/// rolling by, what ended today, and the rest behind one door. Rows glide to their new place when something
/// starts, ends, or an approval turns into running work.
class HomeList extends StatelessWidget {
  const HomeList({super.key, this.controller, required this.top, required this.bottom, this.onNew});
  final ScrollController? controller;
  final double top, bottom;
  final VoidCallback? onNew;

  static const _few = 24;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Hubs.i, Account.i, Chats.i, Runs.i, Settings.i, Rafiq.i]),
    builder: (context, _) {
      final p = context.p;
      final asks = Hubs.i.asks;
      final running = workingNow();
      final writing = [for (final r in Runs.i.live.values) if (!r.chat.temporary) r.chat];
      final models = providers.any((x) => x.offers);
      // Rafiq's own: what he waits on you for, and what he is at himself (work he sent to a computer is that
      // computer's thread, with his dot on it)
      final hisWaits = rafiqWaits();
      final hisWork = rafiqWork();
      // the latest from everywhere: this phone's chats and every computer's threads, newest first
      final recent = <(DateTime, Object)>[
        for (final c in Chats.i.shown)
          if (Runs.i.of(c.id) == null) (c.updated, c),
        for (final (h, s) in Hubs.i.threads())
          if (s['parentID'] == null && s['running'] != true) (updatedOf(s), (h, s)),
      ]..sort((x, y) => y.$1.compareTo(x.$1));
      final now = DateTime.now();
      bool today(DateTime d) => d.year == now.year && d.month == now.month && d.day == now.day;
      final done = [for (final (at, x) in recent.take(_few)) if (today(at)) x];
      final earlier = [for (final (at, x) in recent.take(_few)) if (!today(at)) x];
      // the first approval of a thread is that thread, in another shape; a second one beside it is its own thing
      final seen = <String>{};
      Widget flat(Object x, bool last) => x is Chat ? ChatDone(x, last: last) : ThreadDone((x as (Hub, J)).$1, x.$2, last: last);
      String idOf(Object x) => x is Chat ? 'chat/${x.id}' : spotOf((x as (Hub, J)).$1, '${x.$2['id']}');
      final nothing = asks.isEmpty && hisWaits.isEmpty && running.isEmpty && writing.isEmpty && hisWork == null && recent.isEmpty;
      return RefreshIndicator(
        color: p.text,
        backgroundColor: p.raised,
        edgeOffset: top - 40,
        onRefresh: () async {
          await Account.i.refresh();
          await Future.wait([for (final h in Hubs.i.all.values) h.load().catchError((_) {})]);
        },
        child: SingleChildScrollView(
          controller: controller,
          physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
          padding: EdgeInsets.fromLTRB(14, top, 14, bottom),
          child: FlipScope(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (!models || !Account.i.signedIn) _Setup(models: models),
                if (asks.isNotEmpty || hisWaits.isNotEmpty) ...[
                  Flip('sec/need', key: const ValueKey('sec/need'), child: Sec(t('Waiting on you'), count: asks.length + hisWaits.length, first: true)),
                  if (hisWaits.isNotEmpty) Flip('rafiq/wait', key: const ValueKey('rafiq/wait'), child: _HisRow(waits: hisWaits)),
                  for (final a in asks)
                    Builder(
                      key: ValueKey('ask/${a.id}'),
                      builder: (context) {
                        final first = seen.add(spotOf(a.hub, a.sid));
                        return Flip(
                          first ? spotOf(a.hub, a.sid) : 'ask/${a.id}',
                          child: Padding(
                            padding: const EdgeInsets.only(bottom: 8),
                            child: AskCard(a, key: ValueKey(a.id), showThread: true, spot: 'ask/${a.id}'),
                          ),
                        );
                      },
                    ),
                ],
                if (running.isNotEmpty || writing.isNotEmpty || hisWork != null) ...[
                  Flip('sec/run', key: const ValueKey('sec/run'), child: Sec(t('Running now'), count: running.length + writing.length + (hisWork == null ? 0 : 1), first: asks.isEmpty && hisWaits.isEmpty)),
                  if (hisWork != null) Flip('rafiq/work', key: const ValueKey('rafiq/work'), child: _HisRow(work: hisWork)),
                  for (final (h, s) in running) Flip(spotOf(h, '${s['id']}'), key: ValueKey('run/${h.computer.id}/${s['id']}'), child: RunRow(h, s)),
                  for (final c in writing) Flip('chat/${c.id}', key: ValueKey('run/chat/${c.id}'), child: ChatRun(c)),
                ],
                if (done.isNotEmpty) ...[
                  Flip('sec/done', key: const ValueKey('sec/done'), child: Sec(t('Done today'), count: done.length, first: asks.isEmpty && hisWaits.isEmpty && running.isEmpty && writing.isEmpty && hisWork == null)),
                  for (final (i, x) in done.indexed) Flip(idOf(x), key: ValueKey('done/${idOf(x)}'), child: flat(x, i == done.length - 1)),
                ],
                if (earlier.isNotEmpty) ...[
                  Flip(
                    'sec/earlier',
                    key: const ValueKey('sec/earlier'),
                    child: Sec(t('Earlier'), first: asks.isEmpty && hisWaits.isEmpty && running.isEmpty && writing.isEmpty && hisWork == null && done.isEmpty),
                  ),
                  for (final (i, x) in earlier.indexed) Flip(idOf(x), key: ValueKey('done/${idOf(x)}'), child: flat(x, i == earlier.length - 1)),
                ],
                if (recent.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 14),
                    child: Center(child: Pill(t('Everything'), icon: LucideIcons.layers, onTap: () => go(context, const AllWorkScreen()))),
                  ),
                if (nothing && models && Account.i.signedIn)
                  Padding(
                    padding: const EdgeInsets.only(top: 6),
                    child: Empty(LucideIcons.messageCircle, t('Nothing here yet'), t('Start a chat on this phone, or a thread on one of your computers.'), action: t('New'), onTap: onNew ?? () => compose(context)),
                  ),
              ],
            ),
          ),
        ),
      );
    },
  );
}

/// When a piece of work ended, for its row: the hour on the clock when that was today, else how long ago.
String endedAt(DateTime d) {
  final now = DateTime.now();
  if (d.year != now.year || d.month != now.month || d.day != now.day) return ago(d);
  return '${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
}

/// What Rafiq himself waits on you for (a question, a step that wants a yes, a robot check), while he is reachable.
List<J> rafiqWaits() {
  final r = Rafiq.i;
  if (r.host == null || !r.online) return const [];
  return r.hasBoard ? asList(r.board['queue']) : r.waiting;
}

/// What Rafiq is at himself right now: its name, the step he is on, and since when. Null: he is not working.
({String title, String step, int? since})? rafiqWork() {
  final r = Rafiq.i;
  if (r.host == null || !r.online || r.state != 'working') return null;
  final own = asList(r.board['working']).where((x) => x['kind'] == 'self').firstOrNull;
  final doing = '${own?['doing'] ?? r.doing}';
  return (
    title: '${own?['title'] ?? ''}'.trim().isEmpty ? r.name : '${own!['title']}',
    step: r.doingLine.isNotEmpty ? r.doingLine : (doing.isEmpty ? rafiqStatus(r) : stepWords(doing)),
    since: (own?['since'] as num?)?.toInt(),
  );
}

/// Rafiq's own line on home: what he waits on you for, or what he is at. A touch opens it at his place.
class _HisRow extends StatelessWidget {
  const _HisRow({this.waits = const [], this.work});
  final List<J> waits;
  final ({String title, String step, int? since})? work;
  @override
  Widget build(BuildContext context) {
    final p = context.p, r = Rafiq.i;
    final first = waits.firstOrNull;
    final title = work?.title ?? ('${first?['title'] ?? ''}'.trim().isEmpty ? t('{} has a question for you', r.name) : t('${first!['title']}'));
    final line = work?.step ?? (waits.length > 1 ? t('And {} more', waits.length - 1) : t('Answer it at his place'));
    return _Raised(
      spot: work != null ? 'rafiq/work' : 'rafiq/wait',
      onTap: () => openRafiq(context, page: work == null && r.hasBoard ? 11 : 0),
      child: Row(
        children: [
          work != null ? const _Working() : SizedBox(width: 34, height: 34, child: Center(child: RafiqFace(r.look, size: 34, state: 'waiting', floor: false, alive: false))),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.baseline,
                  textBaseline: TextBaseline.alphabetic,
                  children: [
                    Flexible(child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: isRtl(title) ? TextDirection.rtl : TextDirection.ltr, style: N.title.copyWith(color: p.text))),
                    if (title != r.name) ...[const SizedBox(width: 8), Tag(r.name, own: true)],
                  ],
                ),
                Roll(line, style: N.step.copyWith(color: p.text2)),
              ],
            ),
          ),
          const SizedBox(width: 10),
          if (work?.since != null)
            LiveClock(work!.since!, style: N.time.copyWith(color: p.text3))
          else if (work == null)
            Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 16, color: p.text3),
        ],
      ),
    );
  }
}

/// The round sign a row starts with: AFH's own mark, working.
class _Working extends StatelessWidget {
  const _Working();
  @override
  Widget build(BuildContext context) => SizedBox(width: 34, height: 34, child: Center(child: AfhLogo(width: 32, intro: false, working: !calmOf(context), inStep: true)));
}

/// The white row that work lives in while it runs.
class _Raised extends StatelessWidget {
  const _Raised({required this.spot, required this.child, this.onTap, this.onLong, this.progress});
  final String spot;
  final Widget child;
  final VoidCallback? onTap, onLong;

  /// How far its plan is (0..1): a thin line of the mark's colours along the bottom. Null: no plan, no line.
  final double? progress;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Press(
        onTap: onTap,
        onLong: onLong,
        scale: .98,
        dim: false,
        child: Container(
          key: rowSpot(spot),
          clipBehavior: Clip.antiAlias,
          decoration: BoxDecoration(color: p.raised, borderRadius: BorderRadius.circular(22), boxShadow: p.edge),
          child: Stack(
            children: [
              Padding(padding: const EdgeInsetsDirectional.fromSTEB(14, 14, 16, 14), child: child),
              if (progress != null)
                Positioned(
                  left: 18,
                  right: 18,
                  bottom: 0,
                  height: 2,
                  child: Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: AnimatedFractionallySizedBox(
                      duration: const Duration(milliseconds: 900),
                      curve: Curves.easeOut,
                      widthFactor: progress!.clamp(0.02, 1.0),
                      child: const DecoratedBox(
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.all(Radius.circular(2)),
                          gradient: LinearGradient(colors: [Color(0xFFE0169A), Color(0xFFFF4A68), Color(0xFFFFB11F)], stops: [0, .4, 1]),
                        ),
                        child: SizedBox(height: 2, width: double.infinity),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A thread at work on one of your computers: the mark moving, its name and where it is (or Rafiq's dot when the
/// work is his), the step it is on rolling by, and how long it has been at it.
class RunRow extends StatelessWidget {
  const RunRow(this.h, this.s, {super.key, this.place = true});
  final Hub h;
  final J s;
  final bool place;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final sid = '${s['id']}';
    final todos = todosOf(s);
    final own = Rafiq.i.jobs.any((j) => '${j['id']}' == sid);
    final paused = s['paused'] == true;
    final step = paused ? t('Paused') : t(h.now[sid] ?? 'Working');
    final since = h.since[sid];
    final spot = spotOf(h, sid);
    return _Raised(
      spot: spot,
      progress: todos.isEmpty ? null : todos.where((x) => x['status'] == 'completed').length / todos.length,
      onTap: () => openThread(context, h, sid, spots: [spot], title: titleOf(s), titleAt: rowTitleAt),
      onLong: () => threadActions(context, h, s),
      child: Row(
        children: [
          const _Working(),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.baseline,
                  textBaseline: TextBaseline.alphabetic,
                  children: [
                    Flexible(child: Text(titleOf(s), maxLines: 1, overflow: TextOverflow.ellipsis, style: N.title.copyWith(color: p.text))),
                    if (own || place) ...[const SizedBox(width: 8), Tag(own ? Rafiq.i.name : h.computer.name, own: own)],
                  ],
                ),
                Roll(step, style: N.step.copyWith(color: p.text2)),
              ],
            ),
          ),
          if (since != null) ...[const SizedBox(width: 10), LiveClock(since, style: N.time.copyWith(color: p.text3))],
        ],
      ),
    );
  }
}

/// A chat on this phone while its answer is being written.
class ChatRun extends StatelessWidget {
  const ChatRun(this.c, {super.key});
  final Chat c;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final title = c.title.isEmpty ? t('New chat') : c.title;
    return _Raised(
      spot: 'chat/${c.id}',
      onTap: () => openFromRow(context, ChatScreen(c), spot: 'chat/${c.id}'),
      onLong: () => chatActions(context, c),
      child: Row(
        children: [
          const _Working(),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.baseline,
                  textBaseline: TextBaseline.alphabetic,
                  children: [
                    Flexible(child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: isRtl(title) ? TextDirection.rtl : TextDirection.ltr, style: N.title.copyWith(color: p.text))),
                    const SizedBox(width: 8),
                    Tag(t('This phone')),
                  ],
                ),
                Roll(t('Writing'), style: N.step.copyWith(color: p.text2)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Work that has ended lies flat on the ground, a hairline between one and the next: a round sign, its name and
/// where it was, one line about it, and when.
class _Flat extends StatelessWidget {
  const _Flat({required this.spot, required this.sign, required this.title, required this.tag, required this.line, required this.when, this.last = false, this.fresh = false, this.onTap, this.onLong});
  final String spot, title, tag, line, when;
  final Widget sign;
  final bool last, fresh;
  final VoidCallback? onTap, onLong;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      onLong: onLong,
      scale: .985,
      child: Container(
        key: rowSpot(spot),
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 13),
        decoration: BoxDecoration(border: last ? null : Border(bottom: BorderSide(color: p.line))),
        child: Row(
          children: [
            Container(width: 34, height: 34, alignment: Alignment.center, decoration: BoxDecoration(color: p.fill, shape: BoxShape.circle), child: sign),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.baseline,
                    textBaseline: TextBaseline.alphabetic,
                    children: [
                      Flexible(child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: isRtl(title) ? TextDirection.rtl : TextDirection.ltr, style: N.title.copyWith(color: p.text))),
                      const SizedBox(width: 8),
                      Tag(tag),
                    ],
                  ),
                  if (line.isNotEmpty) Text(line, maxLines: 1, overflow: TextOverflow.ellipsis, style: N.step.copyWith(color: p.text2)),
                ],
              ),
            ),
            const SizedBox(width: 10),
            if (fresh) ...[Container(width: 7, height: 7, decoration: BoxDecoration(color: p.ember, shape: BoxShape.circle)), const SizedBox(width: 7)],
            Text(when, style: N.time.copyWith(color: p.text3)),
          ],
        ),
      ),
    );
  }
}

/// A thread that is not running: how it ended, on which computer, in which project.
class ThreadDone extends StatelessWidget {
  const ThreadDone(this.h, this.s, {super.key, this.last = false});
  final Hub h;
  final J s;
  final bool last;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final sid = '${s['id']}', spot = spotOf(h, sid);
    final failed = s['failed'] == true;
    final todos = todosOf(s);
    final did = todos.where((x) => x['status'] == 'completed').length;
    final line = [
      baseName(dirOf(s)),
      if (failed) t('Stopped on an error') else if (todos.isNotEmpty) t('{} of {} done', did, todos.length),
    ].where((x) => x.isNotEmpty).join(' · ');
    return SwipeRow(
      id: 't$sid',
      endLabel: t('Archive'),
      onEnd: () async {
        try {
          await h.change(sid, {'archived': true});
          if (context.mounted) {
            toast(context, t('Archived'), icon: LucideIcons.archive, action: t('Undo'), onTap: () => h.change(sid, {'archived': false}).then((_) => h.load()).catchError((_) {}));
          }
          return true;
        } catch (e) {
          if (context.mounted) toast(context, '$e', bad: true);
          return false;
        }
      },
      child: _Flat(
        spot: spot,
        sign: failed ? Icon(LucideIcons.x, size: 16, color: p.text3) : Duo('check', size: 18, color: p.text2),
        title: titleOf(s),
        tag: h.computer.name,
        line: line,
        when: endedAt(updatedOf(s)),
        last: last,
        fresh: unseen(s),
        onTap: () => openThread(context, h, sid, spots: [spot], title: titleOf(s), titleAt: rowTitleAt),
        onLong: () => threadActions(context, h, s),
      ),
    );
  }
}

/// A chat on this phone, at rest.
class ChatDone extends StatelessWidget {
  const ChatDone(this.c, {super.key, this.last = false});
  final Chat c;
  final bool last;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return SwipeRow(
      id: 'c${c.id}',
      startLabel: c.pinned ? t('Unpin') : t('Pin'),
      startIcon: c.pinned ? LucideIcons.pinOff : LucideIcons.pin,
      onStart: () {
        c.pinned = !c.pinned;
        Chats.i.save(c);
        return false;
      },
      endLabel: t('Delete'),
      endIcon: LucideIcons.trash2,
      endBad: true,
      onEnd: () {
        Runs.i.of(c.id)?.stop();
        Chats.i.delete(c, keepMedia: true);
        toast(context, t('Chat deleted'), icon: LucideIcons.trash2, action: t('Undo'), onTap: () => Chats.i.save(c, now: true));
        return true;
      },
      child: _Flat(
        spot: 'chat/${c.id}',
        sign: Duo('chat', size: 18, color: p.text2),
        title: c.title.isEmpty ? t('New chat') : c.title,
        tag: t('This phone'),
        line: c.preview,
        when: endedAt(c.updated),
        last: last,
        onTap: () => openFromRow(context, ChatScreen(c), spot: 'chat/${c.id}'),
        onLong: () => chatActions(context, c),
      ),
    );
  }
}

/// Your devices side by side, each with its name and how it stands. One press goes inside.
class DeviceStrip extends StatelessWidget {
  const DeviceStrip({super.key});

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    Widget card(IconData icon, String name, String sub, {Color? tone, bool working = false, int waits = 0, bool dim = false, VoidCallback? onTap}) => SizedBox(
      width: 158,
      child: Panel(
        onTap: onTap,
        r: 24,
        pad: const EdgeInsetsDirectional.fromSTEB(14, 13, 12, 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Opacity(opacity: dim ? .45 : 1, child: Icon(icon, size: 21, color: p.text)),
                const Spacer(),
                if (waits > 0) Count(waits) else if (working) const Busy(size: 9),
              ],
            ),
            const SizedBox(height: 12),
            Text(name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: dim ? p.text2 : p.text, fontWeight: FontWeight.w600)),
            const SizedBox(height: 2),
            Row(
              children: [
                if (tone != null) ...[Dot(tone, size: 7), const SizedBox(width: 6)],
                Flexible(child: Text(sub, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(fontSize: 12.5, color: p.text3))),
              ],
            ),
          ],
        ),
      ),
    );

    final chats = Chats.i.shown.length;
    final asks = Hubs.i.asks;
    return SizedBox(
      height: 104,
      child: ListView(
        scrollDirection: Axis.horizontal,
        clipBehavior: Clip.none,
        children: [
          card(
            LucideIcons.smartphone,
            t('This phone'),
            chats == 0 ? t('No chats yet') : (chats == 1 ? t('1 chat') : t('{} chats', chats)),
            working: Runs.i.live.isNotEmpty,
            onTap: () => go(context, const PhoneScreen()),
          ),
          for (final c in Account.i.computers) ...[
            const SizedBox(width: 10),
            Builder(
              builder: (context) {
                final (state, tone) = deviceState(context, c);
                final h = Hubs.i.of(c.id);
                final live = c.online && h != null && h.state != 'offline';
                return card(
                  deviceIcon(c),
                  c.name,
                  state,
                  tone: tone,
                  dim: !live,
                  working: live && h.sessions.any((s) => s['running'] == true),
                  waits: asks.where((a) => a.hub.computer.id == c.id).length,
                  onTap: () => go(context, ComputerScreen(c)),
                );
              },
            ),
          ],
          const SizedBox(width: 10),
          card(LucideIcons.plus, t('Add a device'), t('A computer or a server'), onTap: () => go(context, Account.i.signedIn ? const AccountScreen() : const SignInScreen())),
        ],
      ),
    );
  }
}

/// This phone as a device: the chats that live on it.
class PhoneScreen extends StatelessWidget {
  const PhoneScreen({super.key});

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Chats.i, Runs.i, Settings.i]),
    builder: (context, _) {
      final list = Chats.i.shown.toList();
      final pinned = [for (final c in list) if (c.pinned) c];
      final groups = <String, List<Chat>>{};
      for (final c in list) {
        if (!c.pinned) (groups[dayGroup(c.updated)] ??= []).add(c);
      }
      final old = Chats.i.all.where((c) => c.archived).length;
      return AppPage(
        title: t('This phone'),
        sub: list.isEmpty ? t('No chats yet') : (list.length == 1 ? t('1 chat') : t('{} chats', list.length)),
        slivers: [
          pad([
            Btn(t('New chat'), icon: LucideIcons.plus, onTap: () => compose(context, where: 0)),
            const SizedBox(height: 16),
            if (pinned.isNotEmpty) ...[
              SizedBox(
                height: 128,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  clipBehavior: Clip.none,
                  itemCount: pinned.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 10),
                  itemBuilder: (_, i) => PinCard(pinned[i]),
                ),
              ),
              const SizedBox(height: 18),
            ],
            // someone to talk to: your assistants, or a chat that leaves nothing behind
            SizedBox(
              height: 38,
              child: ListView(
                scrollDirection: Axis.horizontal,
                clipBehavior: Clip.none,
                children: [
                  for (final a in Settings.i.assistants) ...[
                    Pill(a.name, icon: assistantIcon(a.icon), onTap: () => go(context, ChatScreen(newChat(assistant: a), focus: true))),
                    const SizedBox(width: 8),
                  ],
                  Pill(Settings.i.assistants.isEmpty ? t('Make an assistant') : t('Assistants'), icon: LucideIcons.sparkles, onTap: () => go(context, const AssistantsScreen())),
                  const SizedBox(width: 8),
                  Pill(t('Temporary chat'), icon: LucideIcons.ghost, onTap: () => go(context, ChatScreen(newChat(temporary: true), focus: true))),
                  if (old > 0) ...[const SizedBox(width: 8), Pill(t('Archive'), icon: LucideIcons.archive, onTap: () => go(context, const ArchiveScreen()))],
                ],
              ),
            ),
            if (list.isEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Empty(LucideIcons.messageCircle, t('No chats yet'), t('Ask anything. Send a photo, a file or your voice.'), action: t('New chat'), onTap: () => compose(context, where: 0)),
              ),
            for (final e in groups.entries) ...[Head(e.key, top: 22), ChatGroup(e.value)],
          ], rise: false),
        ],
      );
    },
  );
}

class _Setup extends StatelessWidget {
  const _Setup({required this.models});
  final bool models;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    Widget row(String title, String sub, IconData icon, Widget page) => Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Press(
        onTap: () => go(context, page),
        scale: .98,
        dim: false,
        child: Container(
          padding: const EdgeInsetsDirectional.fromSTEB(14, 14, 16, 14),
          decoration: BoxDecoration(color: p.raised, borderRadius: BorderRadius.circular(22), boxShadow: p.edge),
          child: Row(
            children: [
              Container(width: 34, height: 34, alignment: Alignment.center, decoration: BoxDecoration(color: p.fill, shape: BoxShape.circle), child: Icon(icon, size: 17, color: p.text)),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: N.title.copyWith(color: p.text)),
                    Text(sub, maxLines: 2, overflow: TextOverflow.ellipsis, style: N.step.copyWith(color: p.text2)),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 16, color: p.text3),
            ],
          ),
        ),
      ),
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (!models) row(t('Connect a model'), t('ChatGPT, Gemini, Claude or any key, to chat on the phone'), LucideIcons.sparkles, const ProvidersScreen()),
        if (!Account.i.signedIn) row(t('Connect your computer'), t('Start work there and follow it from here'), LucideIcons.monitorSmartphone, const SignInScreen()),
      ],
    );
  }
}

/// Rafiq where he lives: how he is, and the last thing he said. Opens his place.
class RafiqCard extends StatelessWidget {
  const RafiqCard({super.key});
  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: Rafiq.i, builder: (context, _) => _card(context));

  Widget _card(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final a = rafiqAccent(r.look);
    final said = r.said.replaceAll(RegExp(r'[#*`>\n]+'), ' ').trim();
    final line = r.state == 'working' || r.state == 'waiting' || r.state == 'asleep' || said.isEmpty ? (r.state == 'awake' ? t('At his desk. Say anything.') : rafiqStatus(r)) : said;
    return Press(
      onTap: () {
        final box = context.findRenderObject() as RenderBox?;
        openRafiq(context, from: box?.localToGlobal(Offset(44, box.size.height / 2)));
      },
      scale: .985,
      child: DecoratedBox(
        position: DecorationPosition.foreground,
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(26),
          gradient: LinearGradient(
            begin: AlignmentDirectional.centerStart,
            end: AlignmentDirectional.centerEnd,
            colors: [a.withValues(alpha: 0), a.withValues(alpha: 0), a.withValues(alpha: p.dark ? .13 : .1)],
            stops: const [0, .3, 1],
          ),
        ),
        child: Container(
          padding: const EdgeInsetsDirectional.fromSTEB(12, 12, 14, 12),
          decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(26)),
          child: Row(
            children: [
              ValueListenableBuilder<int>(
                valueListenable: r.joy,
                builder: (_, joy, _) => RafiqFace(r.look, size: 54, state: r.state, joy: joy, floor: false),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${r.name} · ${rafiqStatus(r)}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: T.small.copyWith(color: r.state == 'asleep' ? p.text3 : Color.lerp(a, p.text, .3)),
                    ),
                    const SizedBox(height: 2),
                    r.state == 'working'
                        ? Shine(line, style: T.h3.copyWith(color: p.text))
                        : Text(
                            line,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            textDirection: isRtl(line) ? TextDirection.rtl : TextDirection.ltr,
                            style: T.h3.copyWith(color: r.state == 'waiting' ? p.accent : p.text),
                          ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 18, color: p.text3),
            ],
          ),
        ),
      ),
    );
  }
}
