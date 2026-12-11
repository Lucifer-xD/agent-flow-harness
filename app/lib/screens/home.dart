// The phone's own place (its chats), what the mark opens (everything waiting and working, on every device), and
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

/// This phone as a place: the chats that live on it.
class PhonePlace extends StatelessWidget {
  const PhonePlace({super.key, this.controller, required this.top, required this.bottom});
  final ScrollController? controller;
  final double top, bottom;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Hubs.i, Account.i, Chats.i, Runs.i, Settings.i]),
    builder: (context, _) {
      final p = context.p;
      final asks = Hubs.i.asks.length, running = workingNow().length;
      final models = providers.any((x) => x.offers);
      final list = Chats.i.shown.toList();
      final pinned = [for (final c in list) if (c.pinned) c];
      final groups = <String, List<Chat>>{};
      for (final c in list) {
        if (!c.pinned) (groups[dayGroup(c.updated)] ??= []).add(c);
      }
      final old = Chats.i.all.where((c) => c.archived).length;
      // one line: what needs you, then what is working
      String bare(String x) => x.replaceAll(RegExp(r'[.۔]+$'), '');
      final status = asks == 0 && running == 0
          ? t('All quiet.')
          : [
              if (asks > 0) bare(asks == 1 ? t('One thing needs you.') : t('{} things need you.', asks)),
              if (running > 0) bare(running == 1 ? t('One thread is working.') : t('{} threads are working.', running)),
            ].join(' · ');
      var n = 0;
      return ListView(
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
              child: Text(status, key: ValueKey(status), style: T.sub.copyWith(fontSize: 15, color: asks > 0 ? p.accent : p.text2)),
            ),
          ),
          if (!models || !Account.i.signedIn) ...[const SizedBox(height: 18), Rise(n++, child: _Setup(models: models))],
          if (pinned.isNotEmpty) ...[
            const SizedBox(height: 20),
            Rise(
              n++,
              child: SizedBox(
                height: 128,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  clipBehavior: Clip.none,
                  itemCount: pinned.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 10),
                  itemBuilder: (_, i) => PinCard(pinned[i]),
                ),
              ),
            ),
          ],
          const SizedBox(height: 18),
          // someone to talk to: your assistants, or a chat that leaves nothing behind
          Rise(
            n++,
            child: SizedBox(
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
          ),
          if (list.isEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Empty(LucideIcons.messageCircle, t('No chats yet'), t('Ask anything. Send a photo, a file or your voice.'), action: t('New chat'), onTap: () => go(context, ChatScreen(newChat(), focus: true))),
            ),
          for (final e in groups.entries) ...[Head(e.key, top: 22), Rise(n++, child: ChatGroup(e.value))],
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

/// What the mark opens: everything that waits for you and everything that is working, on every device at once.
Future<void> openNow(BuildContext context) => sheet<void>(
  context,
  title: t('Right now'),
  (c) => ListenableBuilder(
    listenable: Listenable.merge([Hubs.i, Runs.i, Chats.i]),
    builder: (c, _) {
      final p = c.p;
      final asks = Hubs.i.asks;
      final running = workingNow();
      final writing = [for (final r in Runs.i.live.values) if (!r.chat.temporary) r.chat];
      final quiet = asks.isEmpty && running.isEmpty && writing.isEmpty;
      return ListView(
        shrinkWrap: true,
        padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 18 + MediaQuery.paddingOf(c).bottom),
        children: [
          if (quiet)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 34),
              child: Column(
                children: [
                  const AfhLogo(width: 84, intro: false),
                  const SizedBox(height: 18),
                  Text(t('All quiet.'), style: T.h2.copyWith(color: p.text)),
                  const SizedBox(height: 4),
                  Text(t('Nothing waits for you, and nothing is working.'), textAlign: TextAlign.center, style: T.sub.copyWith(color: p.text3)),
                ],
              ),
            ),
          if (asks.isNotEmpty) ...[
            Head(t('Needs you'), count: asks.length > 1 ? asks.length : null, top: 6),
            for (final a in asks)
              Padding(
                key: ValueKey(a.id),
                padding: const EdgeInsets.only(bottom: 12),
                child: AskCard(
                  a,
                  key: ValueKey(a.id),
                  showThread: true,
                  onOpen: () {
                    Navigator.pop(c);
                    openThread(context, a.hub, a.sid);
                  },
                ),
              ),
          ],
          if (running.isNotEmpty || writing.isNotEmpty) ...[
            Head(t('Working now'), top: asks.isEmpty ? 6 : 14),
            for (final (h, s) in running) WorkingCard(h, s, key: ValueKey('w${s['id']}')),
            if (writing.isNotEmpty) ChatGroup(writing),
          ],
        ],
      );
    },
  ),
);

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
