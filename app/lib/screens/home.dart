// Home: what needs you, what's running, where you were.
import 'package:flutter/material.dart';

import '../core/ai.dart';
import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/runs.dart';
import '../core/store.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/mark.dart';
import '../ui/media.dart';
import '../ui/motion.dart';
import '../ui/rafiq_face.dart';
import 'account.dart';
import 'asks.dart';
import 'compose.dart';
import 'computer.dart';
import 'providers.dart';
import 'rafiq.dart';
import 'rows.dart';
import 'search.dart';
import 'talk.dart';
import 'chat.dart';
import 'thread.dart';

class HomeTab extends StatelessWidget {
  const HomeTab({super.key, required this.controller});
  final ScrollController controller;

  String _hello() {
    final h = DateTime.now().hour;
    return h < 5
        ? t('Up late?')
        : h < 12
        ? t('Good morning')
        : h < 18
        ? t('Good afternoon')
        : t('Good evening');
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Hubs.i, Account.i, Chats.i, Runs.i, Settings.i, Rafiq.i]),
    builder: (context, _) {
      final p = context.p;
      final mq = MediaQuery.paddingOf(context);
      final asks = Hubs.i.asks;
      final running = [for (final (h, s) in Hubs.i.threads(running: true)) if (s['parentID'] == null && !asks.any((a) => a.sid == '${s['id']}') && !Rafiq.i.isIts(h.computer.id, '${s['id']}')) (h, s)];
      final writing = Runs.i.live.values.toList();
      final models = providers.any((x) => x.offers);
      final recent = _recent();
      // one line: what needs you, then what is working
      String bare(String x) => x.replaceAll(RegExp(r'[.۔]+$'), '');
      final status = asks.isEmpty && running.isEmpty
          ? t('All quiet.')
          : [
              if (asks.isNotEmpty) bare(asks.length == 1 ? t('One thing needs you.') : t('{} things need you.', asks.length)),
              if (running.isNotEmpty) bare(running.length == 1 ? t('One thread is working.') : t('{} threads are working.', running.length)),
            ].join(' · ');
      var n = 0;
      return Stack(
        children: [
          RefreshIndicator(
        color: p.accent,
        backgroundColor: p.raised,
        edgeOffset: mq.top + 40,
        onRefresh: () async {
          await Account.i.refresh();
          await Future.wait([for (final h in Hubs.i.all.values) h.load()]);
        },
        child: ListView(
          controller: controller,
          physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
          padding: EdgeInsets.fromLTRB(gutter, mq.top + 12, gutter, 120 + mq.bottom),
          children: [
            Row(
              children: [
                AfhLogo(width: 42, working: running.isNotEmpty || writing.isNotEmpty),
                const Spacer(),
                Ic(LucideIcons.search, size: 42, icon_: 19, glass: true, tip: t('Search'), onTap: () => go(context, const SearchScreen())),
              ],
            ),
            const SizedBox(height: 16),
            Rise(
              n++,
              child: Text(_hello(), style: T.display.copyWith(color: p.text, fontSize: 32, height: 1.2)),
            ),
            const SizedBox(height: 2),
            Rise(
              n++,
              child: Swap(
                align: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                child: Text(status, key: ValueKey(status), style: T.sub.copyWith(fontSize: 15, color: asks.isNotEmpty ? p.accent : p.text2)),
              ),
            ),
            const SizedBox(height: 18),
            Rise(n++, child: _Ask()),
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
              Head(t('Working now'), top: asks.isNotEmpty ? 12 : 22),
              for (final (h, s) in running) Rise(n++, key: ValueKey('w${s['id']}'), child: WorkingCard(h, s)),
              if (writing.isNotEmpty) ChatGroup([for (final r in writing) if (!r.chat.temporary) r.chat]),
            ],
            if (Rafiq.i.host != null) ...[const SizedBox(height: 16), Rise(n++, child: const RafiqCard())],
            if (Account.i.computers.isNotEmpty) ...[
              Head(t('Computers'), top: 22),
              Rise(n++, child: Group(children: [for (final c in Account.i.computers) ComputerRow(c)])),
            ],
            if (recent.isNotEmpty) ...[
              Head(t('Recent'), top: 22),
              Rise(n++, child: Group(children: recent)),
            ],
            if (!models || !Account.i.signedIn) ...[
              Head(t('Finish setting up'), top: 22),
              Rise(n++, child: _Setup(models: models)),
            ],
          ],
        ),
          ),
          // what scrolls goes out of sight under the clock
          Positioned(
            top: 0,
            left: 0,
            right: 0,
            height: mq.top + 10,
            child: IgnorePointer(
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [p.bg, p.bg.withValues(alpha: .9), p.bg.withValues(alpha: 0)], stops: const [0, .7, 1]),
                ),
              ),
            ),
          ),
        ],
      );
    },
  );

  List<Widget> _recent() {
    final all = <(DateTime, Widget)>[
      for (final c in Chats.i.shown.take(6)) if (Runs.i.of(c.id) == null) (c.updated, ChatTile(c)),
      for (final (h, s) in Hubs.i.threads().where((x) => x.$2['running'] != true && x.$2['parentID'] == null && !Rafiq.i.isIts(x.$1.computer.id, '${x.$2['id']}')).take(6)) (updatedOf(s), ThreadTile(h, s, icon: true)),
    ]..sort((a, b) => b.$1.compareTo(a.$1));
    return [for (final x in all.take(6)) x.$2];
  }
}

/// The box that isn't a box yet: tap it to write, or go straight to a photo or to talking.
class _Ask extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    Future<void> photo(bool camera) async {
      try {
        final got = await pickPhotos(camera: camera);
        if (got.isNotEmpty && context.mounted) await compose(context, files: got);
      } catch (_) {
        if (context.mounted) toast(context, t('Couldn\'t open that. Check the app\'s permissions.'), bad: true);
      }
    }

    return Press(
      onTap: () => compose(context),
      scale: .985,
      child: Container(
        padding: const EdgeInsetsDirectional.fromSTEB(22, 17, 14, 12),
        decoration: GlassBox(p, r: 26),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(t('Ask, or start some work'), style: T.body.copyWith(color: p.text3, fontSize: 16.5)),
            const SizedBox(height: 14),
            Row(
              children: [
                Transform.translate(
                  offset: Offset(Directionality.of(context) == TextDirection.rtl ? 9 : -9, 0),
                  child: Row(
                    children: [
                      Ic(LucideIcons.image, size: 38, icon_: 19, color: p.text2, tip: t('Photos'), onTap: () => photo(false)),
                      Ic(LucideIcons.camera, size: 38, icon_: 19, color: p.text2, tip: t('Camera'), onTap: () => photo(true)),
                    ],
                  ),
                ),
                const Spacer(),
                Ic(
                  LucideIcons.mic,
                  size: 48,
                  icon_: 20,
                  color: p.onInv,
                  fill: p.inv,
                  tip: t('Talk'),
                  onTap: () => firstModel() == null ? go(context, const ProvidersScreen()) : go(context, TalkScreen(newChat()), over: true),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _Setup extends StatelessWidget {
  const _Setup({required this.models});
  final bool models;
  @override
  Widget build(BuildContext context) {
    return Group(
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
}

/// One of your devices in Home's list: what it is, how it is doing, a dot that says the same.
class ComputerRow extends StatelessWidget {
  const ComputerRow(this.c, {super.key});
  final Computer c;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final h = Hubs.i.of(c.id);
    final live = c.online && h != null && h.state != 'offline';
    final n = h?.sessions.where((s) => s['running'] == true).length ?? 0;
    final rafiq = Rafiq.i.host?.id == c.id;
    final sub = !live
        ? (c.lastSeen == null ? t('Offline') : t('Last online {}', ago(c.lastSeen!)))
        : h.state == 'live'
        ? (n > 0 ? (n == 1 ? t('1 thread working') : t('{} threads working', n)) : (rafiq ? t('{} lives here', Rafiq.i.name) : t('Ready')))
        : t('Connecting');
    final dot = !live ? p.fill2 : (n > 0 ? strand2 : (h.state == 'live' ? p.good : p.warn));
    return Tile(
      c.name,
      sub: sub,
      subMax: 1,
      lead: Square(rafiq ? LucideIcons.server : LucideIcons.laptop, ink: live),
      trail: Container(
        width: 8,
        height: 8,
        decoration: BoxDecoration(color: dot, shape: BoxShape.circle, boxShadow: live ? [BoxShadow(color: dot.withValues(alpha: .6), blurRadius: 10)] : null),
      ),
      arrow: true,
      onTap: () => go(context, ComputerScreen(c)),
    );
  }
}

class ComputerCard extends StatelessWidget {
  const ComputerCard(this.c, {super.key, required this.width});
  final Computer c;
  final double width;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final h = Hubs.i.of(c.id);
    final live = c.online && h != null && h.state != 'offline';
    final n = h?.sessions.where((s) => s['running'] == true).length ?? 0;
    final sub = !live
        ? (c.lastSeen == null ? t('Offline') : t('Last online {}', ago(c.lastSeen!)))
        : h.state == 'live'
        ? (n > 0 ? (n == 1 ? t('1 thread working') : t('{} threads working', n)) : t('Ready'))
        : t('Connecting');
    return SizedBox(
      width: width,
      child: Panel(
        onTap: () => go(context, ComputerScreen(c)),
        pad: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(LucideIcons.monitor, size: 20, color: live ? p.text : p.text3),
                const Spacer(),
                n > 0 && live ? const Pulse(size: 14) : Dot(live ? (h.state == 'live' ? p.good : p.warn) : p.fill2),
              ],
            ),
            const Spacer(),
            Text(c.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: live ? p.text : p.text2)),
            const SizedBox(height: 1),
            Text(sub, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3)),
          ],
        ),
      ),
    );
  }
}

/// Rafiq on Home: how he is, and the last thing he said. Opens his place.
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
          borderRadius: BorderRadius.circular(22),
          gradient: LinearGradient(
            begin: AlignmentDirectional.centerStart,
            end: AlignmentDirectional.centerEnd,
            colors: [a.withValues(alpha: 0), a.withValues(alpha: 0), a.withValues(alpha: p.dark ? .13 : .1)],
            stops: const [0, .3, 1],
          ),
        ),
        child: Container(
        padding: const EdgeInsetsDirectional.fromSTEB(12, 12, 14, 12),
        foregroundDecoration: r.state == 'waiting' ? BoxDecoration(borderRadius: BorderRadius.circular(22), border: Border.all(color: p.accent.withValues(alpha: .46))) : null,
        decoration: GlassBox(p, r: 22),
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
