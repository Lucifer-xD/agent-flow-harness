// The frame: four places in a floating dock with Rafiq's door in the middle, and one button for something new.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:quick_actions/quick_actions.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/native.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/runs.dart';
import '../core/store.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';
import '../ui/rafiq_face.dart';
import 'chat.dart';
import 'compose.dart';
import 'home.dart';
import 'lists.dart';
import 'providers.dart';
import 'rafiq.dart';
import 'talk.dart';
import 'thread.dart';
import 'you.dart';

class Shell extends StatefulWidget {
  const Shell({super.key});
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  int _at = 0;
  final _scrolls = [for (var i = 0; i < 4; i++) ScrollController()];
  final _built = {0};
  Timer? _poll;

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
          firstModel() == null ? _open(const ProvidersScreen()) : go(context, TalkScreen(newChat()), over: true);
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
    for (final c in _scrolls) {
      c.dispose();
    }
    super.dispose();
  }

  void _pick(int i) {
    if (i == _at) {
      if (_scrolls[i].hasClients) _scrolls[i].animateTo(0, duration: slow, curve: Curves.easeOutQuint);
      return;
    }
    Tap.tick();
    setState(() {
      _at = i;
      _built.add(i);
    });
  }

  Widget _tab(int i) => switch (i) {
    0 => HomeTab(controller: _scrolls[0]),
    1 => ChatsTab(controller: _scrolls[1]),
    2 => ThreadsTab(controller: _scrolls[2]),
    _ => YouTab(controller: _scrolls[3]),
  };

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return PopScope(
      canPop: isIOS,
      onPopInvokedWithResult: (did, _) {
        if (did) return;
        _at == 0 ? Native.background() : _pick(0);
      },
      child: Scaffold(
        backgroundColor: p.bg,
        body: Stack(
          children: [
            for (var i = 0; i < 4; i++)
              if (_built.contains(i)) Positioned.fill(child: _Tab(on: i == _at, child: _tab(i))),
            // the content fades out under the dock
            Positioned(
              left: 0,
              right: 0,
              bottom: 0,
              height: 96 + MediaQuery.paddingOf(context).bottom,
              child: IgnorePointer(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [p.bg.withValues(alpha: 0), p.bg.withValues(alpha: .92)], stops: const [0, .8]),
                  ),
                ),
              ),
            ),
            Positioned(
              left: 0,
              right: 0,
              bottom: 12 + MediaQuery.paddingOf(context).bottom,
              child: Center(
                child: DockBar(at: _at, onPick: _pick, onNew: () => compose(context, where: _at == 1 ? 0 : (_at == 2 ? 1 : null))),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A tab that stays alive; the one on top fades in and settles.
class _Tab extends StatelessWidget {
  const _Tab({required this.on, required this.child});
  final bool on;
  final Widget child;
  @override
  Widget build(BuildContext context) => IgnorePointer(
    ignoring: !on,
    child: ExcludeSemantics(
      excluding: !on,
      child: AnimatedOpacity(
        opacity: on ? 1 : 0,
        duration: on ? const Duration(milliseconds: 240) : const Duration(milliseconds: 90),
        curve: Curves.easeOut,
        child: AnimatedSlide(
          offset: on ? Offset.zero : const Offset(0, .012),
          duration: slow,
          curve: Curves.easeOutQuint,
          child: TickerMode(enabled: on, child: child),
        ),
      ),
    ),
  );
}

/// The dock with the round key beside it: four places, Rafiq's door between them, and one button for something new.
class DockBar extends StatelessWidget {
  const DockBar({super.key, required this.at, required this.onPick, this.onNew});
  final int at;
  final ValueChanged<int> onPick;
  final VoidCallback? onNew;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return ListenableBuilder(
      listenable: Hubs.i,
      builder: (context, _) => Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Dock(
            at: at,
            onPick: onPick,
            items: [
              (LucideIcons.house, t('Home'), Hubs.i.asks.length, false),
              (LucideIcons.messageCircle, t('Chats'), 0, false),
              (LucideIcons.layers, t('Threads'), 0, Hubs.i.busy),
              (LucideIcons.userRound, t('You'), 0, false),
            ],
          ),
          const SizedBox(width: 12),
          Press(
            onTap: onNew,
            scale: .9,
            label: t('New'),
            child: Container(
              width: 62,
              height: 62,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: p.inv,
                shape: BoxShape.circle,
                boxShadow: [
                  BoxShadow(color: Color(p.dark ? 0x99000000 : 0x330A0A0C), blurRadius: 30, spreadRadius: -8, offset: const Offset(0, 16)),
                  BoxShadow(color: Color(p.dark ? 0x52000000 : 0x120A0A0C), blurRadius: 8, spreadRadius: -2, offset: const Offset(0, 3)),
                ],
              ),
              child: Icon(LucideIcons.plus, size: 24, color: p.onInv),
            ),
          ),
        ],
      ),
    );
  }
}

class Dock extends StatelessWidget {
  const Dock({super.key, required this.at, required this.onPick, required this.items});
  final int at;
  final ValueChanged<int> onPick;

  /// icon, name, how many things wait there, whether something there is working
  final List<(IconData, String, int, bool)> items;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    // five doors and the round button beside them must fit a narrow phone
    final w = ((MediaQuery.sizeOf(context).width - 28 - 12 - 62 - 12) / 5).clamp(46.0, 60.0);
    final slot = at < 2 ? at : at + 1; // the middle one is Rafiq's, not a tab
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(32),
        boxShadow: [
          BoxShadow(color: Color(p.dark ? 0x99000000 : 0x330A0A0C), blurRadius: 34, spreadRadius: -10, offset: const Offset(0, 18)),
          BoxShadow(color: Color(p.dark ? 0x52000000 : 0x120A0A0C), blurRadius: 8, spreadRadius: -2, offset: const Offset(0, 3)),
        ],
      ),
      child: Glass(
        r: BorderRadius.circular(32),
        child: SizedBox(
          height: 64,
          width: w * 5 + 12,
          child: Padding(
            padding: const EdgeInsets.all(6),
            child: Stack(
              children: [
                AnimatedPositionedDirectional(
                  duration: const Duration(milliseconds: 480),
                  curve: spring,
                  start: slot * w,
                  top: 0,
                  bottom: 0,
                  width: w - 2,
                  // the place you are in: a lit key in dark, a soft fill in light
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      color: p.dark ? p.fill2 : p.fill,
                      borderRadius: BorderRadius.circular(26),
                      boxShadow: p.dark ? const [BoxShadow(color: Color(0x4D000000), blurRadius: 2, offset: Offset(0, 1))] : null,
                      border: p.dark ? Border(top: BorderSide(color: p.hi)) : null,
                    ),
                  ),
                ),
                Row(
                  children: [
                    for (final (i, (icon, label, n, alive)) in items.indexed) ...[
                      if (i == 2) _RafiqDoor(width: w),
                      Press(
                        onTap: () => onPick(i),
                        label: label,
                        scale: .9,
                        child: SizedBox(
                          width: i == items.length - 1 ? w - 2 : w,
                          height: 52,
                          child: Stack(
                            alignment: Alignment.center,
                            children: [
                              Column(
                                mainAxisAlignment: MainAxisAlignment.center,
                                children: [
                                  Icon(icon, size: 21, color: i == at ? p.text : p.text3),
                                  const SizedBox(height: 4),
                                  FittedBox(
                                    fit: BoxFit.scaleDown,
                                    child: Text(
                                      label,
                                      maxLines: 1,
                                      textScaler: TextScaler.noScaling,
                                      style: T.tiny.copyWith(fontSize: 10.5, height: 1, color: i == at ? p.text : p.text3),
                                    ),
                                  ),
                                ],
                              ),
                              if (n > 0) PositionedDirectional(top: 2, end: w / 2 - 21, child: Count(n, ring: p.raised)),
                              // something there is working: the strand, as a short line under the name
                              if (alive)
                                Positioned(
                                  bottom: 1,
                                  child: Container(
                                    width: 14,
                                    height: 2.5,
                                    decoration: BoxDecoration(borderRadius: BorderRadius.circular(2), gradient: const LinearGradient(colors: strands)),
                                  ),
                                ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Rafiq's door: his face in the middle of the dock, alive. It opens his place over everything.
class _RafiqDoor extends StatelessWidget {
  const _RafiqDoor({required this.width});
  final double width;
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
        scale: .86,
        dim: false,
        child: SizedBox(
          width: width,
          height: 52,
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              ValueListenableBuilder<int>(
                valueListenable: r.joy,
                builder: (_, joy, _) => RafiqFace(r.look, size: 27, state: r.state == 'lost' ? 'awake' : r.state, joy: joy, floor: false),
              ),
              const SizedBox(height: 2),
              FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(r.name, maxLines: 1, textScaler: TextScaler.noScaling, style: T.tiny.copyWith(fontSize: 10.5, height: 1, color: context.p.text3)),
              ),
            ],
          ),
        ),
      );
    },
  );
}
