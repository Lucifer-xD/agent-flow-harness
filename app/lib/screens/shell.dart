// The frame. One home for everything: what needs you, what is working, your devices by name, and the latest from all of
// them (home.dart). Three keys at the top (the menu, the mark, search), and at the bottom one box that starts anything
// new, beside Rafiq's door. A device is a page you go into; what you set up once is in the menu.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:quick_actions/quick_actions.dart';

import '../core/ai.dart';
import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/native.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/runs.dart';
import '../core/store.dart';
import '../ui/media.dart';
import '../ui/rafiq_face.dart';
import '../ui/zero.dart';
import 'account.dart';
import 'assistants.dart';
import 'chat.dart';
import 'compose.dart';
import 'computer.dart';
import 'home.dart';
import 'lists.dart';
import 'pick.dart';
import 'providers.dart';
import 'rafiq.dart';
import 'search.dart';
import 'talk.dart';
import 'thread.dart';
import 'you.dart';

class Shell extends StatefulWidget {
  const Shell({super.key});
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  final _scroll = ScrollController();
  Timer? _poll;
  int _asks = 0;
  Set<String> _running = {};

  @override
  void initState() {
    super.initState();
    Runs.i.confirm = (title, text, action) async => mounted && await confirm(context, title, text, action);
    Notify.onOpen = (cid, sid) => _thread(cid, sid);
    Notify.onOpenChat = (id) {
      final c = Chats.i.byId(id);
      if (c != null) _open(ChatScreen(c));
    };
    Notify.onOpenRafiq = () {
      if (mounted && !Notify.rafiqOpen) openRafiq(context);
    };
    Native.onShared = (s) {
      if (mounted) compose(context, text: s.text.isEmpty ? null : s.text, files: s.files);
    };
    Native.listen();
    _asks = Hubs.i.asks.length;
    _running = _runningNow();
    Hubs.i.addListener(_hear);
    unawaited(Notify.init());
    unawaited(Account.i.refresh());
    _poll = Timer.periodic(const Duration(seconds: 45), (_) {
      if (Notify.inFront && Account.i.signedIn) Account.i.refresh();
    });
    const QuickActions().initialize((id) {
      if (!mounted) return;
      switch (id) {
        case 'chat':
          _open(ChatScreen(newChat(), focus: true));
        case 'work':
          compose(context, where: 1);
        case 'talk':
          _talk();
      }
    });
    const QuickActions().setShortcutItems([
      ShortcutItem(type: 'chat', localizedTitle: t('New chat'), icon: 'ic_s_chat'),
      ShortcutItem(type: 'work', localizedTitle: t('New thread'), icon: 'ic_s_work'),
      ShortcutItem(type: 'talk', localizedTitle: t('Talk'), icon: 'ic_s_talk'),
    ]);
  }

  void _open(Widget w) {
    if (mounted) go(context, w);
  }

  Set<String> _runningNow() => {
    for (final (h, s) in Hubs.i.threads(running: true))
      if (s['parentID'] == null) '${h.computer.id}/${s['id']}',
  };

  /// One sound when something new needs you, another when work you could see running is done.
  void _hear() {
    final asks = Hubs.i.asks.length, running = _runningNow();
    if (Notify.inFront) {
      if (asks > _asks) {
        Snd.need();
      } else if (_running.difference(running).isNotEmpty && asks <= _asks) {
        Snd.done();
      }
    }
    _asks = asks;
    _running = running;
  }

  void _talk() => firstModel() == null ? _open(const ProvidersScreen()) : go(context, TalkScreen(newChat()), over: true);

  Future<void> _thread(String cid, String sid) async {
    for (var i = 0; i < 20 && Hubs.i.of(cid) == null; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 300));
    }
    final h = Hubs.i.of(cid);
    if (h == null || !mounted || Notify.openThread == '$cid/$sid') return;
    openThread(context, h, sid);
  }

  @override
  void dispose() {
    _poll?.cancel();
    Hubs.i.removeListener(_hear);
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _add() async {
    try {
      final got = await addSheet(context);
      if (got.isNotEmpty && mounted) await compose(context, files: got);
    } catch (_) {
      if (mounted) toast(context, t('Couldn\'t open that. Check the app\'s permissions.'), bad: true);
    }
  }

  @override
  Widget build(BuildContext context) => ShellFrame(scroll: _scroll, onAdd: _add, onTalk: _talk);
}

/// What the frame looks like, with nothing wired to it: home, under the three keys at the top and over the one box
/// (and Rafiq's door) at the bottom.
class ShellFrame extends StatelessWidget {
  const ShellFrame({super.key, this.scroll, this.onAdd, this.onTalk});
  final ScrollController? scroll;
  final VoidCallback? onAdd, onTalk;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Hubs.i, Runs.i]),
    builder: (context, _) {
      final p = context.p;
      final mq = MediaQuery.paddingOf(context);
      return PopScope(
        canPop: isIOS,
        onPopInvokedWithResult: (did, _) {
          if (!did) Native.background();
        },
        child: Scaffold(
          backgroundColor: p.bg,
          body: Stack(
            children: [
              Positioned.fill(child: HomeList(controller: scroll, top: mq.top + 78, bottom: 96 + mq.bottom)),
              TopFade(height: mq.top + 84),
              BottomFade(height: 128 + mq.bottom),
              // the top: the menu, the mark (alive while anything works), search
              PositionedDirectional(
                top: mq.top + 6,
                start: 14,
                end: 14,
                child: SizedBox(
                  height: 56,
                  child: Row(
                    children: [
                      RoundKey(LucideIcons.menu, tip: t('Menu'), onTap: () => openLibrary(context)),
                      Expanded(
                        child: Center(
                          child: Press(
                            onTap: () {
                              final c = scroll;
                              if (c != null && c.hasClients) c.animateTo(0, duration: slow, curve: Curves.easeOutQuint);
                            },
                            label: 'AFH',
                            child: AfhLogo(width: 46, intro: false, working: (Hubs.i.busy || Runs.i.live.isNotEmpty) && !calmOf(context)),
                          ),
                        ),
                      ),
                      RoundKey(LucideIcons.search, tip: t('Search'), onTap: () => go(context, const SearchScreen())),
                    ],
                  ),
                ),
              ),
              // the bottom: one box that starts anything new, and Rafiq's door
              Positioned(
                left: 14,
                right: 14,
                bottom: 10 + mq.bottom,
                child: Row(
                  children: [
                    Expanded(child: AskBox(hint: t('New chat or thread'), onTap: () => compose(context), onAdd: onAdd, onTalk: onTalk)),
                    const SizedBox(width: 10),
                    const RafiqDoor(),
                  ],
                ),
              ),
            ],
          ),
        ),
      );
    },
  );
}

/// The box that isn't a box yet: press it to write to the place you are in, or go straight to a file or to talking.
class AskBox extends StatelessWidget {
  const AskBox({super.key, required this.hint, this.onTap, this.onAdd, this.onTalk});
  final String hint;
  final VoidCallback? onTap, onAdd, onTalk;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Glassy(
      r: 28,
      child: SizedBox(
        height: 56,
        child: Row(
          children: [
            const SizedBox(width: 6),
            Ic(LucideIcons.plus, size: 44, icon_: 21, color: p.text2, tip: t('Add photos and files'), onTap: onAdd),
            Expanded(
              child: Press(
                onTap: onTap,
                label: hint,
                scale: .99,
                child: Container(
                  height: 56,
                  color: Colors.transparent,
                  alignment: AlignmentDirectional.centerStart,
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  child: Swap(
                    align: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                    child: Text(hint, key: ValueKey(hint), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.body.copyWith(fontSize: 16, color: p.text3)),
                  ),
                ),
              ),
            ),
            Ic(LucideIcons.audioLines, size: 44, icon_: 20, color: p.onInv, fill: p.inv, tip: t('Talk'), onTap: onTalk),
            const SizedBox(width: 6),
          ],
        ),
      ),
    );
  }
}

class RafiqDoor extends StatelessWidget {
  const RafiqDoor({super.key});
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Rafiq.i,
    builder: (context, _) {
      final r = Rafiq.i;
      return Press(
        onTap: () {
          final box = context.findRenderObject() as RenderBox?;
          openRafiq(context, from: box?.localToGlobal(box.size.center(Offset.zero)));
        },
        label: r.name,
        scale: .88,
        dim: false,
        child: Glassy(
          r: 30,
          child: SizedBox(
            width: 60,
            height: 60,
            child: Center(
              child: ValueListenableBuilder<int>(
                valueListenable: r.joy,
                builder: (_, joy, _) => RafiqFace(r.look, size: 38, state: r.state == 'lost' ? 'awake' : r.state, joy: joy, floor: false),
              ),
            ),
          ),
        ),
      );
    },
  );
}

/// The menu: your account, and everything you set up once (models, assistants, automations, devices, settings). It
/// slides in from the side over the page.
Future<void> openLibrary(BuildContext context) {
  Tap.light();
  Snd.open();
  return showGeneralDialog<void>(
    context: context,
    barrierDismissible: true,
    barrierLabel: t('Menu'),
    barrierColor: const Color(0x73000000),
    transitionDuration: const Duration(milliseconds: 480),
    pageBuilder: (c, _, _) => _Library(from: context),
    transitionBuilder: (c, a, _, child) {
      final rtl = Directionality.of(c) == TextDirection.rtl;
      final v = CurvedAnimation(parent: a, curve: const Spring(.86, 8.5), reverseCurve: Curves.easeInCubic);
      return SlideTransition(
        position: Tween(begin: Offset(rtl ? 1 : -1, 0), end: Offset.zero).animate(v),
        child: Align(alignment: AlignmentDirectional.centerStart, child: child),
      );
    },
  );
}

class _Library extends StatelessWidget {
  const _Library({required this.from});

  /// The page under the library: what it opens is pushed from there, once the library has gone.
  final BuildContext from;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Account.i, Hubs.i, Settings.i]),
    builder: (context, _) {
      final p = context.p;
      final a = Account.i;
      final mq = MediaQuery.paddingOf(context);
      final on = a.computers.where((c) => c.online).length;
      final ready = [for (final x in providers) if (x.ready) x].length;
      void to(Widget page) {
        Navigator.pop(context);
        if (from.mounted) go(from, page);
      }

      Widget row(IconData icon, String label, VoidCallback onTap, {String? value}) => Press(
        onTap: onTap,
        scale: .98,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 7),
          child: Row(
            children: [
              Square(icon, ink: true),
              const SizedBox(width: 14),
              Expanded(child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: Z.name.copyWith(color: p.text))),
              if (value != null) Text(value, style: T.small.copyWith(color: p.text3)),
            ],
          ),
        ),
      );
      return Material(
        color: Colors.transparent,
        child: Container(
          width: (MediaQuery.sizeOf(context).width * .84).clamp(0, 380),
          height: double.infinity,
          decoration: BoxDecoration(
            color: p.dark ? Color.lerp(p.bg, p.raised, .5) : p.bg,
            borderRadius: const BorderRadiusDirectional.horizontal(end: Radius.circular(34)),
            boxShadow: const [BoxShadow(color: Color(0x66000000), blurRadius: 60, offset: Offset(20, 0))],
          ),
          clipBehavior: Clip.antiAlias,
          child: ListView(
            padding: EdgeInsets.fromLTRB(12, mq.top + 14, 12, 16 + mq.bottom),
            children: [
              // who you are here
              Press(
                onTap: () => to(a.signedIn ? const AccountScreen() : const SignInScreen()),
                scale: .98,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(8, 4, 8, 4),
                  child: Row(
                    children: [
                      Container(
                        width: 48,
                        height: 48,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(color: p.soft, shape: BoxShape.circle),
                        child: a.signedIn ? Text(a.email.isEmpty ? '·' : a.email[0].toUpperCase(), style: T.h1.copyWith(color: p.text)) : Icon(LucideIcons.userRound, size: 21, color: p.text),
                      ),
                      const SizedBox(width: 13),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(a.signedIn ? a.email : t('Sign in to AFH'), maxLines: 1, overflow: TextOverflow.ellipsis, style: Z.name.copyWith(color: p.text)),
                            const SizedBox(height: 1),
                            Text(
                              a.signedIn ? (a.computers.isEmpty ? t('No computers yet') : t('{} of {} computers online', on, a.computers.length)) : t('Reach AFH on your computers'),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: T.small.copyWith(color: p.text3),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 14),
              row(LucideIcons.sparkles, t('Models and accounts'), () => to(const ProvidersScreen()), value: ready > 0 ? '$ready' : null),
              row(LucideIcons.bot, t('Assistants'), () => to(const AssistantsScreen()), value: Settings.i.assistants.isEmpty ? null : '${Settings.i.assistants.length}'),
              row(LucideIcons.calendarClock, t('Automations'), () async {
                // they run on a computer: the one online, or the one you choose
                final h = Hubs.i.online.length == 1 ? Hubs.i.online.first : await pickComputer(context);
                if (!context.mounted) return;
                if (h != null) return to(AutomationsScreen(h));
                if (Hubs.i.online.isEmpty) toast(context, t('No computer is online'), bad: true);
              }),
              row(LucideIcons.monitorSmartphone, t('Add a device'), () => to(a.signedIn ? const AccountScreen() : const SignInScreen())),
              row(LucideIcons.layers, t('All threads'), () => to(const AllWorkScreen())),
              row(LucideIcons.archive, t('Archive'), () => to(const ArchiveScreen())),
              Padding(padding: const EdgeInsets.fromLTRB(8, 10, 8, 10), child: Container(height: 1, color: p.line)),
              row(LucideIcons.settings2, t('Settings'), () => to(const SettingsScreen())),
              const SizedBox(height: 22),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 10),
                child: Row(
                  children: [
                    const AfhLogo(width: 30, intro: false),
                    const SizedBox(width: 10),
                    Text('AFH $appVersion', style: T.small.copyWith(color: p.text3)),
                  ],
                ),
              ),
            ],
          ),
        ),
      );
    },
  );
}
