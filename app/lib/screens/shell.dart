// The frame. AFH is laid out by device: this phone, then each of your computers, each a place of its own. The mark
// floats at the top and says how everything stands; one box at the bottom asks the place you are in; under it, the
// places and Rafiq's door. Everything else is in the library, one key away.
import 'dart:async';
import 'dart:math' as math;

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

/// The phone's own place among the devices.
const phonePlace = 'phone';

class Shell extends StatefulWidget {
  const Shell({super.key, this.at});

  /// The place to open on (a computer's id, or the phone). By default, where you were last.
  final String? at;
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  late String _at = widget.at ?? (Settings.i.str('place').isEmpty ? phonePlace : Settings.i.str('place'));
  final _scrolls = <String, ScrollController>{};
  final _built = <String>{};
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
    for (final c in _scrolls.values) {
      c.dispose();
    }
    super.dispose();
  }

  ScrollController _scroll(String id) => _scrolls.putIfAbsent(id, ScrollController.new);

  void _pick(String id) {
    if (id == _at) {
      final c = _scroll(id);
      if (c.hasClients) c.animateTo(0, duration: slow, curve: Curves.easeOutQuint);
      return;
    }
    Tap.tick();
    Snd.tap();
    Settings.i.put('place', id, quiet: true);
    setState(() => _at = id);
  }

  Future<void> _add() async {
    try {
      final got = await addSheet(context);
      if (got.isNotEmpty && mounted) await compose(context, files: got, hub: Hubs.i.of(_at));
    } catch (_) {
      if (mounted) toast(context, t('Couldn\'t open that. Check the app\'s permissions.'), bad: true);
    }
  }

  @override
  Widget build(BuildContext context) => ShellFrame(at: _at, built: _built, scroll: _scroll, onPick: _pick, onAdd: _add, onTalk: _talk);
}

/// What the frame looks like, with nothing wired to it: the place you are in, under the keys that float.
class ShellFrame extends StatelessWidget {
  const ShellFrame({super.key, required this.at, required this.onPick, this.built, this.scroll, this.onAdd, this.onTalk});
  final String at;
  final ValueChanged<String> onPick;

  /// The places already opened, kept alive behind the one in front.
  final Set<String>? built;
  final ScrollController Function(String id)? scroll;
  final VoidCallback? onAdd, onTalk;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Hubs.i, Account.i, Runs.i]),
    builder: (context, _) {
      final p = context.p;
      final mq = MediaQuery.paddingOf(context);
      final computers = Account.i.computers;
      // a device that left the account takes its place with it
      final at = this.at == phonePlace || computers.any((c) => c.id == this.at) ? this.at : phonePlace;
      final built = (this.built?..add(at)) ?? {at};
      final here = computers.where((c) => c.id == at).firstOrNull;
      final top = mq.top + 104, bottom = 168 + mq.bottom;
      final asks = Hubs.i.asks;
      return PopScope(
        canPop: isIOS,
        onPopInvokedWithResult: (did, _) {
          if (did) return;
          at == phonePlace ? Native.background() : onPick(phonePlace);
        },
        child: Scaffold(
          backgroundColor: p.bg,
          body: Stack(
            children: [
              if (built.contains(phonePlace)) Positioned.fill(child: _Tab(on: at == phonePlace, child: PhonePlace(controller: scroll?.call(phonePlace), top: top, bottom: bottom))),
              for (final c in computers)
                if (built.contains(c.id))
                  Positioned.fill(
                    key: ValueKey(c.id),
                    child: _Tab(on: at == c.id, child: DevicePlace(c, controller: scroll?.call(c.id), top: top, bottom: bottom, onGone: () => onPick(phonePlace))),
                  ),
              TopFade(height: mq.top + 108),
              BottomFade(height: 200 + mq.bottom),
              // the top: the library, the mark, search
              PositionedDirectional(
                top: mq.top + 6,
                start: 14,
                end: 14,
                child: SizedBox(
                  height: 92,
                  child: Stack(
                    alignment: Alignment.topCenter,
                    children: [
                      PositionedDirectional(start: 0, top: 8, child: RoundKey(LucideIcons.menu, tip: t('Library'), onTap: () => openLibrary(context, onPlace: onPick))),
                      Heart(working: Hubs.i.busy || Runs.i.live.isNotEmpty, waiting: asks.length, onTap: () => openNow(context)),
                      PositionedDirectional(end: 0, top: 8, child: RoundKey(LucideIcons.search, tip: t('Search'), onTap: () => go(context, const SearchScreen()))),
                    ],
                  ),
                ),
              ),
              // the bottom: one box to ask with, then the places and Rafiq's door
              Positioned(
                left: 14,
                right: 14,
                bottom: 10 + mq.bottom,
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    AskBox(
                      hint: here == null ? t('Ask anything') : t('What should {} do?', here.name),
                      onTap: () => compose(context, hub: Hubs.i.of(at), where: here == null ? 0 : 1),
                      onAdd: onAdd,
                      onTalk: onTalk,
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        Expanded(
                          child: PlacesPill(
                            at: at,
                            onPick: onPick,
                            onAdd: () => go(context, Account.i.signedIn ? const AccountScreen() : const SignInScreen()),
                          ),
                        ),
                        const SizedBox(width: 10),
                        const RafiqDoor(),
                      ],
                    ),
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

/// A place that stays alive; the one on top fades in and settles.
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
        duration: on ? const Duration(milliseconds: 260) : const Duration(milliseconds: 90),
        curve: Curves.easeOut,
        child: AnimatedScale(
          scale: on ? 1 : .985,
          duration: slow,
          curve: Curves.easeOutQuint,
          child: TickerMode(enabled: on, child: child),
        ),
      ),
    ),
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

/// Your devices in one pill: the one you are in opens up and says its name; the others stay as their icon, with the
/// mark over one that is working and a dot on one that waits for you.
class PlacesPill extends StatelessWidget {
  const PlacesPill({super.key, required this.at, required this.onPick, this.onAdd});
  final String at;
  final ValueChanged<String> onPick;
  final VoidCallback? onAdd;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Hubs.i, Account.i, Rafiq.i]),
    builder: (context, _) {
      final p = context.p;
      final asks = Hubs.i.asks;
      Widget place(String id, IconData icon, String name, {bool live = true, bool working = false, int waits = 0, bool named = false}) {
        final on = id == at;
        return Press(
          onTap: () => onPick(id),
          label: name,
          scale: .92,
          dim: false,
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 380),
            curve: Curves.easeOutQuint,
            height: 48,
            padding: EdgeInsets.symmetric(horizontal: on ? 15 : 13),
            decoration: BoxDecoration(color: on ? p.soft : p.soft.withValues(alpha: 0), borderRadius: BorderRadius.circular(24)),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Stack(
                  clipBehavior: Clip.none,
                  children: [
                    Opacity(opacity: live ? 1 : .42, child: Icon(icon, size: 21, color: on ? p.text : p.text2)),
                    if (waits > 0)
                      PositionedDirectional(top: -5, end: -7, child: Count(waits, ring: p.dark ? const Color(0xFF222220) : Colors.white))
                    else if (working)
                      const PositionedDirectional(top: -6, end: -9, child: Busy(size: 7)),
                  ],
                ),
                AnimatedSize(
                  duration: const Duration(milliseconds: 380),
                  curve: Curves.easeOutQuint,
                  alignment: AlignmentDirectional.centerStart,
                  child: on || named
                      ? Padding(
                          padding: const EdgeInsetsDirectional.only(start: 9),
                          child: ConstrainedBox(
                            constraints: const BoxConstraints(maxWidth: 130),
                            child: Text(
                              name,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              textScaler: TextScaler.noScaling,
                              style: T.label.copyWith(fontSize: 14, fontWeight: on ? FontWeight.w600 : FontWeight.w500, color: on ? p.text : p.text2),
                            ),
                          ),
                        )
                      : const SizedBox(height: 20),
                ),
              ],
            ),
          ),
        );
      }

      final label = T.label.copyWith(fontSize: 14, fontWeight: FontWeight.w600);
      double wide(String s) {
        final tp = TextPainter(text: TextSpan(text: s, style: label), textDirection: Directionality.of(context), maxLines: 1)..layout();
        final w = tp.width;
        tp.dispose();
        return math.min(w, 130.0) + 9;
      }

      final computers = Account.i.computers;
      final names = [t('This phone'), for (final c in computers) c.name];
      return Glassy(
        r: 30,
        child: SizedBox(
          height: 60,
          child: LayoutBuilder(
            builder: (context, box) {
              // Room for every name: then each device says its own (two laptops look the same without it).
              final all = computers.isNotEmpty && names.fold<double>(12 + 44, (w, n) => w + 51 + wide(n)) <= box.maxWidth;
              final places = [
                place(phonePlace, LucideIcons.smartphone, names[0], working: Runs.i.live.isNotEmpty, named: all),
                for (final c in computers)
                  () {
                    final h = Hubs.i.of(c.id);
                    final live = c.online && h != null && h.state != 'offline';
                    return place(
                      c.id,
                      Rafiq.i.host?.id == c.id ? LucideIcons.server : LucideIcons.laptop,
                      c.name,
                      live: live,
                      working: live && h.sessions.any((s) => s['running'] == true && s['parentID'] == null),
                      waits: asks.where((a) => a.hub.computer.id == c.id).length,
                      named: all,
                    );
                  }(),
                Press(
                  onTap: onAdd,
                  label: t('Add a device'),
                  scale: .9,
                  child: computers.isEmpty
                      // nothing but the phone yet: the key says what it is for
                      ? Container(
                          height: 48,
                          padding: const EdgeInsets.symmetric(horizontal: 14),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(LucideIcons.plus, size: 18, color: p.text2),
                              const SizedBox(width: 7),
                              Text(t('Add a device'), maxLines: 1, textScaler: TextScaler.noScaling, style: label.copyWith(fontWeight: FontWeight.w500, color: p.text2)),
                            ],
                          ),
                        )
                      : SizedBox(width: 44, height: 48, child: Icon(LucideIcons.plus, size: 19, color: p.text3)),
                ),
              ];
              // The devices share the whole width; with more of them than fit, the row scrolls and its far end fades.
              return ShaderMask(
                blendMode: BlendMode.dstIn,
                shaderCallback: (r) => LinearGradient(
                  begin: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                  end: AlignmentDirectional.centerEnd.resolve(Directionality.of(context)),
                  colors: const [Colors.white, Colors.white, Colors.transparent],
                  stops: [0, (r.width - 16) / r.width, 1],
                ).createShader(r),
                child: SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.all(6),
                  child: ConstrainedBox(
                    constraints: BoxConstraints(minWidth: math.max(0, box.maxWidth - 12)),
                    child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: places),
                  ),
                ),
              );
            },
          ),
        ),
      );
    },
  );
}

/// Rafiq's door: his face beside the places, alive. It opens his place over everything.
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

/// The library: everything that isn't a place. It slides in from the side over the page.
Future<void> openLibrary(BuildContext context, {ValueChanged<String>? onPlace}) {
  Tap.light();
  Snd.open();
  return showGeneralDialog<void>(
    context: context,
    barrierDismissible: true,
    barrierLabel: t('Library'),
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
              const SizedBox(height: 16),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 6),
                child: Btn(
                  t('New'),
                  icon: LucideIcons.plus,
                  onTap: () {
                    Navigator.pop(context);
                    if (from.mounted) compose(from);
                  },
                ),
              ),
              const SizedBox(height: 14),
              row(LucideIcons.search, t('Search'), () => to(const SearchScreen())),
              row(LucideIcons.layers, t('All work'), () => to(const AllWorkScreen())),
              row(LucideIcons.archive, t('Archive'), () => to(const ArchiveScreen())),
              Padding(padding: const EdgeInsets.fromLTRB(8, 10, 8, 10), child: Container(height: 1, color: p.line)),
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
