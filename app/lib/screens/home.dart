// Home (one list for everything on every device), the strip of devices, this phone's own page (its chats), and
// Rafiq's card.
import 'package:flutter/material.dart';

import '../core/ai.dart';
import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/runs.dart';
import '../core/store.dart';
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
      if (s['parentID'] == null && !asks.any((a) => a.sid == '${s['id']}') && !Rafiq.i.isIts(h.computer.id, '${s['id']}')) (h, s),
  ];
}

/// Home: one page for everything. What needs you, what is working, your devices by name, and the latest chats and
/// threads from all of them in one list.
class HomeList extends StatelessWidget {
  const HomeList({super.key, this.controller, required this.top, required this.bottom});
  final ScrollController? controller;
  final double top, bottom;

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
      // one line: what needs you, then what is working
      String bare(String x) => x.replaceAll(RegExp(r'[.۔]+$'), '');
      final busy = running.length + writing.length;
      final status = asks.isEmpty && busy == 0
          ? t('All quiet.')
          : [
              if (asks.isNotEmpty) bare(asks.length == 1 ? t('One thing needs you.') : t('{} things need you.', asks.length)),
              if (busy > 0) bare(busy == 1 ? t('One thread is working.') : t('{} threads are working.', busy)),
            ].join(' · ');
      // the latest from everywhere: this phone's chats and every computer's threads, newest first
      final recent = <(DateTime, Object)>[
        for (final c in Chats.i.shown)
          if (Runs.i.of(c.id) == null) (c.updated, c),
        for (final (h, s) in Hubs.i.threads())
          if (s['parentID'] == null && s['running'] != true && !Rafiq.i.isIts(h.computer.id, '${s['id']}')) (updatedOf(s), (h, s)),
      ]..sort((x, y) => y.$1.compareTo(x.$1));
      final groups = <String, List<Object>>{};
      for (final (at, x) in recent.take(_few)) {
        (groups[dayGroup(at)] ??= []).add(x);
      }
      final several = Account.i.computers.isNotEmpty;
      var n = 0;
      return RefreshIndicator(
        color: p.text,
        backgroundColor: p.raised,
        edgeOffset: top,
        onRefresh: () async {
          await Account.i.refresh();
          await Future.wait([for (final h in Hubs.i.all.values) h.load().catchError((_) {})]);
        },
        child: ListView(
          controller: controller,
          physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
          padding: EdgeInsets.fromLTRB(gutter, top, gutter, bottom),
          children: [
            Rise(n++, child: Text(hello(), style: Z.hello.copyWith(color: p.text))),
            const SizedBox(height: 3),
            Rise(
              n++,
              child: Swap(
                align: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                child: Text(status, key: ValueKey(status), style: T.sub.copyWith(fontSize: 15, color: asks.isNotEmpty ? p.accent : p.text2)),
              ),
            ),
            if (!models || !Account.i.signedIn) ...[const SizedBox(height: 18), Rise(n++, child: _Setup(models: models))],
            // every device by its name: press one to go inside it
            const SizedBox(height: 18),
            Rise(n++, child: const DeviceStrip()),
            if (asks.isNotEmpty) ...[
              Head(t('Needs you'), count: asks.length > 1 ? asks.length : null, top: 22),
              for (final a in asks)
                Padding(
                  key: ValueKey(a.id),
                  padding: const EdgeInsets.only(bottom: 12),
                  child: Rise(n++, child: AskCard(a, key: ValueKey(a.id), showThread: true, onOpen: () => openThread(context, a.hub, a.sid))),
                ),
            ],
            if (running.isNotEmpty || writing.isNotEmpty) ...[
              Head(t('Working now'), top: asks.isEmpty ? 22 : 10),
              for (final (h, s) in running) Rise(n++, key: ValueKey('w${s['id']}'), child: WorkingCard(h, s)),
              if (writing.isNotEmpty) ChatGroup(writing),
            ],
            if (recent.isEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 14),
                child: Empty(LucideIcons.messageCircle, t('Nothing here yet'), t('Start a chat on this phone, or a thread on one of your computers.'), action: t('New'), onTap: () => compose(context)),
              ),
            for (final e in groups.entries) ...[
              Head(e.key, top: 22),
              Rise(
                n++,
                child: Column(
                  children: [
                    for (final x in e.value)
                      if (x is Chat) ChatGroup([x]) else ThreadGroup([x as (Hub, J)], place: several),
                  ],
                ),
              ),
            ],
            if (recent.length > _few) ...[
              const SizedBox(height: 14),
              Rise(n++, child: Center(child: Pill(t('Everything'), icon: LucideIcons.layers, onTap: () => go(context, const AllWorkScreen())))),
            ],
          ],
        ),
      );
    },
  );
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
  Widget build(BuildContext context) => Group(
    children: [
      if (!models)
        Tile(
          t('Connect a model'),
          sub: t('ChatGPT, Gemini, Claude or any key, to chat on the phone'),
          lead: const Square(LucideIcons.sparkles, ink: true),
          arrow: true,
          onTap: () => go(context, const ProvidersScreen()),
        ),
      if (!Account.i.signedIn)
        Tile(
          t('Connect your computer'),
          sub: t('Start work there and follow it from here'),
          lead: const Square(LucideIcons.monitorSmartphone, ink: true),
          arrow: true,
          onTap: () => go(context, const SignInScreen()),
        ),
    ],
  );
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
