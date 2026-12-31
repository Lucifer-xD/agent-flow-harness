// Rafiq's place on the phone (AFH 1.72): the floating bar between his three places (Chat, Tasks, Made), the drawer
// with every page of his, and the Tasks and Made pages themselves.
// Whatever waits for you is one list, whoever asked: a question of his, a step he wants a yes for, a session that
// stopped to ask, a robot check, a fact he is not sure of. All of it is read from his board (peers.board), which the
// AFH he lives on builds; an older AFH there has none, and Tasks says so.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../ui/duo.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/md.dart';
import '../ui/motion.dart';
import '../ui/rafiq_face.dart';
import '../ui/rafiq_mark.dart';
import '../ui/sent.dart';
import 'asks.dart' show DesignPick;
import 'pick.dart' show effortName;
import 'rafiq.dart' show stepWords, rafiqStatus, rafiqInk, rafiqAccent, onRafiq, ownName;
import 'rafiq_office.dart' show jobHub;
import 'thread.dart' show openThread, moveSession;

/// His colour where it is drawn as a line or a mark on this page.
Color hisInk(Pal p) => rafiqInk(rafiqAccent(Rafiq.i.look), p);

/// What you answered goes a few seconds later, so a slip of the finger can be taken back. One of these lives as long
/// as his screen is open.
class Pile extends ChangeNotifier {
  final gone = <String>{};
  final picked = <String, List<List<String>>>{};
  String undoId = '', undoLabel = '';
  Future<void> Function()? _go;
  Timer? _timer;
  static const wait = Duration(seconds: 4);

  List<J> queue(Rafiq r) => [
    for (final x in asList(r.board['queue']))
      if (!gone.contains('${x['id']}')) x,
  ];

  /// A choice was touched on a row: draw it again.
  void touched() => notifyListeners();

  void settle(String id, String label, Future<void> Function() go) {
    flush();
    gone.add(id);
    undoId = id;
    undoLabel = label;
    _go = go;
    _timer = Timer(wait, flush);
    notifyListeners();
  }

  /// An answer that goes at once (in the chat): its card leaves, and comes back only if it did not go.
  void send(String id, Future<void> Function() go) {
    gone.add(id);
    notifyListeners();
    go().catchError((_) {}).whenComplete(() {
      gone.remove(id);
      if (!_closed) notifyListeners();
    });
  }

  void takeBack() {
    _timer?.cancel();
    gone.remove(undoId);
    undoId = '';
    _go = null;
    notifyListeners();
  }

  /// The answer that is waiting goes now.
  void flush() {
    _timer?.cancel();
    final go = _go, id = undoId;
    _go = null;
    undoId = '';
    if (go == null) return;
    go().catchError((_) {}).whenComplete(() {
      gone.remove(id);
      if (!_closed) notifyListeners();
    });
    if (!_closed) notifyListeners();
  }

  bool _closed = false;
  @override
  void dispose() {
    _closed = true;
    flush();
    super.dispose();
  }
}

/// Where a piece of work stands, as a small ring: turning while he works on it, amber while it waits for you, filled
/// once it is done.
class StateRing extends StatefulWidget {
  const StateRing(this.kind, {super.key, this.size = 20, this.stroke});

  /// working | waiting | done | failed | next
  final String kind;
  final double size;

  /// How thick its line is; by its size when not given.
  final double? stroke;
  @override
  State<StateRing> createState() => _RingState();
}

class _RingState extends State<StateRing> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400));

  // it turns only while he works (and never when motion is switched off)
  void _sync() {
    final turn = widget.kind == 'working' && !calmOf(context);
    if (turn && !_c.isAnimating) _c.repeat();
    if (!turn && _c.isAnimating) _c.stop();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _sync();
  }

  @override
  void didUpdateWidget(StateRing old) {
    super.didUpdateWidget(old);
    _sync();
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final c = switch (widget.kind) {
      'working' => hisInk(p),
      'waiting' => p.warn,
      'done' => p.good,
      'failed' => p.bad,
      _ => p.text3,
    };
    return SizedBox(
      width: widget.size,
      height: widget.size,
      child: AnimatedBuilder(
        animation: _c,
        builder: (_, _) => CustomPaint(painter: _RingPaint(widget.kind, c, p.bg, _c.value, widget.stroke)),
      ),
    );
  }
}

class _RingPaint extends CustomPainter {
  _RingPaint(this.kind, this.c, this.on, this.turn, this.stroke);
  final String kind;
  final Color c, on;
  final double turn;
  final double? stroke;

  @override
  void paint(Canvas canvas, Size size) {
    final o = size.center(Offset.zero), u = size.width / 20, r = size.width / 2 - (stroke ?? 2.2 * u) / 2 - .4;
    final line = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke ?? 2.2 * u
      ..strokeCap = StrokeCap.round;
    if (kind == 'working') {
      canvas.drawCircle(o, r, line..color = c.withValues(alpha: .24));
      canvas.drawArc(Rect.fromCircle(center: o, radius: r), turn * 2 * math.pi - math.pi / 2, math.pi * .7, false, line..color = c);
    } else if (kind == 'waiting') {
      canvas.drawCircle(o, r, line..color = c);
      canvas.drawCircle(o, r * .36, Paint()..color = c);
    } else if (kind == 'done' || kind == 'failed') {
      canvas.drawCircle(o, r + 1.6, Paint()..color = c);
      final mark = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2 * u
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round
        ..color = on;
      if (kind == 'done') {
        canvas.drawPath(
          Path()
            ..moveTo(5.9 * u, 10.4 * u)
            ..lineTo(8.8 * u, 13.2 * u)
            ..lineTo(14.2 * u, 7.4 * u),
          mark,
        );
      } else {
        canvas.drawLine(Offset(10 * u, 5.6 * u), Offset(10 * u, 10.6 * u), mark);
        canvas.drawCircle(Offset(10 * u, 14.1 * u), 1.15 * u, Paint()..color = on);
      }
    } else {
      canvas.drawCircle(
        o,
        r,
        line
          ..color = c.withValues(alpha: .75)
          ..strokeWidth = 1.7 * u,
      );
    }
  }

  @override
  bool shouldRepaint(_RingPaint old) => old.kind != kind || old.c != c || old.on != on || old.turn != turn || old.stroke != stroke;
}

/// Along the bottom, floating: his three places in one pill (the open one says its name), and beside it a round key
/// to his screen.
class RafiqDock extends StatelessWidget {
  const RafiqDock({super.key, required this.at, required this.onGo, required this.onScreen, required this.waiting, required this.working, this.live = false});

  /// 0 Chat · 1 Tasks · 2 Made.
  final int at;
  final ValueChanged<int> onGo;
  final VoidCallback onScreen;
  final int waiting, working;

  /// His browser is open now.
  final bool live;

  @override
  Widget build(BuildContext context) {
    final p = context.p, his = hisInk(p);
    final items = <(IconData, String)>[(LucideIcons.messageCircle, t('Chat')), (LucideIcons.listChecks, t('Tasks')), (LucideIcons.fileText, t('Made'))];
    Widget tab(int i) {
      final on = at == i;
      return Press(
        onTap: () => onGo(i),
        scale: .93,
        dim: false,
        label: items[i].$2,
        child: AnimatedContainer(
          duration: med,
          curve: Curves.easeOutCubic,
          height: 44,
          padding: EdgeInsets.symmetric(horizontal: on ? 16 : 15),
          decoration: BoxDecoration(color: on ? p.fill2 : p.fill2.withValues(alpha: 0), borderRadius: BorderRadius.circular(22)),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(items[i].$1, size: 20, color: on ? p.text : p.text2),
              if (on) ...[const SizedBox(width: 8), Text(items[i].$2, style: T.label.copyWith(color: p.text, fontSize: 14, fontWeight: FontWeight.w600))],
              if (i == 1 && waiting > 0) ...[const SizedBox(width: 7), Count(waiting, color: p.warn)] else if (i == 1 && working > 0) ...[const SizedBox(width: 7), Dot(his, size: 7)],
            ],
          ),
        ),
      );
    }

    return Padding(
      padding: EdgeInsets.fromLTRB(14, 6, 14, 8 + MediaQuery.paddingOf(context).bottom),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Container(
            padding: const EdgeInsets.all(5),
            decoration: GlassBox(p, r: 27, lift: true),
            child: AnimatedSize(
              duration: med,
              curve: Curves.easeOutCubic,
              child: Row(mainAxisSize: MainAxisSize.min, children: [for (var i = 0; i < items.length; i++) tab(i)]),
            ),
          ),
          const SizedBox(width: 10),
          Press(
            onTap: onScreen,
            scale: .9,
            label: t('Browser'),
            child: Stack(
              clipBehavior: Clip.none,
              children: [
                Container(
                  width: 54,
                  height: 54,
                  decoration: GlassBox(p, r: 27, lift: true),
                  child: Icon(LucideIcons.monitor, size: 20, color: p.text),
                ),
                if (live) PositionedDirectional(top: 5, end: 5, child: Dot(his, size: 9)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Everything else of Rafiq's, in one sheet over his conversation: ring him, what waits and what he made, his
/// pages, his brain and where he lives. Each row by its name.
Future<void> rafiqMore(BuildContext from, {required ValueChanged<int> onOpen, required VoidCallback onModel, VoidCallback? onCall, int waiting = 0}) => sheet<void>(
  from,
  title: Rafiq.i.name,
  (context) => ListenableBuilder(
    listenable: Rafiq.i,
    builder: (context, _) {
      final p = context.p, r = Rafiq.i, m = r.model;
      final model = '${m['name'] ?? m['id'] ?? ''}';
      final efforts = [for (final v in (m['variants'] as List? ?? const [])) '$v'];
      final effort = '${m['variant'] ?? ''}';
      final on = r.routines.where((x) => x['enabled'] == true).length;
      void to(VoidCallback then) {
        Navigator.pop(context);
        then();
      }

      Widget row(String label, VoidCallback? onTap, {String? value, Widget? lead, int count = 0, bool last = false}) => Press(
        onTap: onTap,
        scale: .985,
        label: label,
        child: Container(
          constraints: const BoxConstraints(minHeight: 56),
          padding: const EdgeInsets.symmetric(horizontal: 6),
          decoration: BoxDecoration(border: last ? null : Border(bottom: BorderSide(color: p.line))),
          child: Row(
            children: [
              if (lead != null) ...[SizedBox(width: 24, child: Center(child: lead)), const SizedBox(width: 12)],
              Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(fontSize: 15, fontWeight: FontWeight.w500, color: onTap == null ? p.text3 : p.text)),
              const SizedBox(width: 12),
              Expanded(
                child: Text(value ?? '', maxLines: 1, overflow: TextOverflow.ellipsis, textAlign: TextAlign.end, style: T.small.copyWith(color: p.text3)),
              ),
              if (count > 0) ...[const SizedBox(width: 8), Count(count)],
            ],
          ),
        ),
      );
      Widget label(String s) => Padding(
        padding: const EdgeInsetsDirectional.fromSTEB(6, 18, 6, 4),
        child: Text(s, style: T.label.copyWith(fontSize: 12.5, fontWeight: FontWeight.w600, color: p.text3)),
      );
      Icon ic(IconData i) => Icon(i, size: 19, color: p.text2);
      return ListView(
        shrinkWrap: true,
        padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 20 + MediaQuery.paddingOf(context).bottom),
        children: [
          row(t('Call {}', r.name), onCall == null ? null : () => to(onCall), lead: Duo('call', size: 20, color: onCall == null ? p.text3 : null)),
          row(t('Tasks'), () => to(() => onOpen(11)), lead: Duo('cards', size: 20), count: waiting, value: waiting > 0 ? t('Waiting for you') : null),
          row(t('Made'), () => to(() => onOpen(12)), lead: ic(LucideIcons.folderOpen), value: t('What it made for you'), last: true),
          label(t('Its pages')),
          row(t("{}'s office", r.name), () => to(() => onOpen(8)), lead: ic(LucideIcons.monitor)),
          row(t('Browser'), () => to(() => onOpen(1)), lead: ic(LucideIcons.globe), value: r.browser ? t('Open now: watch it live') : null),
          row(t('Apps'), () => to(() => onOpen(2)), lead: ic(LucideIcons.plug), value: r.apps.isEmpty ? null : r.apps.take(3).map((a) => '${a['name']}').join(', ')),
          row(t('Routines'), () => to(() => onOpen(3)), lead: ic(LucideIcons.clock3), value: on > 0 ? t('{} switched on', on) : null),
          row(t('Memory'), () => to(() => onOpen(4)), lead: ic(LucideIcons.pin)),
          row(t('People'), () => to(() => onOpen(7)), lead: ic(LucideIcons.users)),
          row(t('Vault'), () => to(() => onOpen(6)), lead: ic(LucideIcons.lock), last: true),
          label(t('Its brain')),
          row(t('Brain'), () => to(onModel), lead: ic(LucideIcons.brain), value: model.isEmpty ? t('It needs a model to think') : model, last: efforts.isEmpty),
          if (efforts.isNotEmpty)
            row(t('How hard it thinks'), () => rafiqEffort(context, efforts, effort), lead: ic(LucideIcons.gauge), value: effort.isEmpty ? t('Default') : effortName(effort), last: true),
          label(t('Where it lives')),
          row(
            r.host?.name ?? t('Nowhere yet'),
            () => to(() => onOpen(5)),
            lead: Duo('server', size: 20, color: p.text2),
            value: r.online ? t('Online') : t('Offline'),
          ),
          row(t('Settings'), () => to(() => onOpen(5)), lead: ic(LucideIcons.settings), value: t('Its name, how it talks and where it lives'), last: true),
          if (ownName(r.name)) Padding(padding: const EdgeInsets.only(top: 16), child: Center(child: RafiqSign(height: 20, color: p.text2))),
        ],
      );
    },
  ),
);

/// How hard he thinks, for the model he has.
Future<void> rafiqEffort(BuildContext context, List<String> efforts, String now) async {
  final r = Rafiq.i, m = r.model;
  String? picked;
  await actions(context, title: t('How hard {} thinks', r.name), [
    for (final e in efforts) Act(effortName(e), LucideIcons.brain, () => picked = e, on: e == now),
  ]);
  if (picked == null || picked == now) return;
  try {
    await r.setModel({'providerID': m['provider'], 'id': m['id'], 'variant': picked});
    r.joy.value++;
    Tap.mid();
  } catch (e) {
    if (context.mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
  }
}

/// The drawer: who he is and where he lives, then every page of his as a plain line, and the way back to AFH.
class RafiqDrawer extends StatelessWidget {
  const RafiqDrawer({super.key, required this.status, required this.state, required this.onOpen, required this.onModel, required this.onLeave});
  final String status, state;

  /// 1 browser · 2 apps · 3 routines · 4 memory · 5 settings · 6 vault · 7 people · 8 his office.
  final ValueChanged<int> onOpen;
  final VoidCallback onModel, onLeave;

  @override
  Widget build(BuildContext context) {
    final p = context.p, r = Rafiq.i, m = r.model, mq = MediaQuery.paddingOf(context);
    final model = '${m['name'] ?? m['id'] ?? ''}';
    final on = r.routines.where((x) => x['enabled'] == true).length;
    Widget line(IconData icon, String title, String sub, VoidCallback go) => Press(
      onTap: go,
      scale: .985,
      label: title,
      child: Padding(
        padding: const EdgeInsetsDirectional.fromSTEB(24, 10, 18, 10),
        child: Row(
          children: [
            Icon(icon, size: 20, color: p.text2),
            const SizedBox(width: 16),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text)),
                  if (sub.isNotEmpty) Text(sub, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
    return Container(
      decoration: BoxDecoration(
        color: p.dark ? p.surface : p.bg,
        borderRadius: const BorderRadiusDirectional.horizontal(end: Radius.circular(30)),
        boxShadow: const [BoxShadow(color: Color(0x40000000), blurRadius: 40)],
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(height: mq.top + 20),
          Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(22, 0, 18, 0),
            child: Row(
              children: [
                RafiqFace(r.look, size: 58, state: state, floor: false),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(r.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.title.copyWith(color: p.text)),
                      Text(status, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3)),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 18),
          // where he lives: a touch opens his settings, where he can be moved
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 18),
            child: Press(
              onTap: () => onOpen(5),
              scale: .98,
              child: Container(
                padding: const EdgeInsetsDirectional.fromSTEB(14, 11, 12, 11),
                decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(18)),
                child: Row(
                  children: [
                    Duo('server', size: 20, color: p.text2),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(t('Where it lives'), style: T.tiny.copyWith(color: p.text3)),
                          Text(r.host?.name ?? t('Nowhere yet'), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                        ],
                      ),
                    ),
                    Dot(r.online ? p.good : p.text3, size: 8),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 10),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.symmetric(vertical: 4),
              children: [
                line(LucideIcons.brain, t('Brain'), model.isEmpty ? t('It needs a model to think') : model, onModel),
                line(LucideIcons.monitor, t("{}'s office", r.name), t('Where it sits, and what it sees'), () => onOpen(8)),
                line(LucideIcons.globe, t('Browser'), r.browser ? t('Open now: watch it live') : t('Its own browser, live'), () => onOpen(1)),
                line(LucideIcons.plug, t('Apps'), r.apps.isEmpty ? t('Gmail, Drive, GitHub and more') : r.apps.take(4).map((a) => '${a['name']}').join(', '), () => onOpen(2)),
                line(LucideIcons.clock3, t('Routines'), on > 0 ? t('{} switched on', on) : t('What it does on its own, on time'), () => onOpen(3)),
                line(LucideIcons.pin, t('Memory'), t('What it remembers'), () => onOpen(4)),
                line(LucideIcons.users, t('People'), t('People, and their agents'), () => onOpen(7)),
                line(LucideIcons.lock, t('Vault'), t('Accounts it uses without seeing them'), () => onOpen(6)),
                line(LucideIcons.settings, t('Settings'), t('Its name, how it talks and where it lives'), () => onOpen(5)),
              ],
            ),
          ),
          Container(height: 1, margin: const EdgeInsets.symmetric(horizontal: 22), color: p.line),
          Row(
            children: [
              Expanded(child: line(LucideIcons.logOut, t('Back to AFH'), '', onLeave)),
              // his name as it is signed: Rafiq, from AFH
              if (ownName(r.name)) Padding(padding: const EdgeInsetsDirectional.only(end: 22), child: RafiqSign(height: 20, color: p.text2)),
            ],
          ),
          SizedBox(height: mq.bottom + 8),
        ],
      ),
    );
  }
}

/// The time a piece of work has been going, counted every second.
class _Since extends StatefulWidget {
  const _Since(this.from);
  final int from;
  @override
  State<_Since> createState() => _SinceState();
}

class _SinceState extends State<_Since> {
  Timer? _t;
  @override
  void initState() {
    super.initState();
    _t = Timer.periodic(const Duration(seconds: 1), (_) => mounted ? setState(() {}) : null);
  }

  @override
  void dispose() {
    _t?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ((DateTime.now().millisecondsSinceEpoch - widget.from) / 1000).floor().clamp(0, 1 << 30);
    String two(int n) => n.toString().padLeft(2, '0');
    final text = s >= 3600 ? '${s ~/ 3600}:${two(s % 3600 ~/ 60)}:${two(s % 60)}' : '${two(s ~/ 60)}:${two(s % 60)}';
    return Text(text, style: T.tiny.copyWith(fontFamily: mono, color: context.p.text3));
  }
}

int _ms(Object? v) => v is num ? v.toInt() : 0;
String _agoMs(Object? v) => _ms(v) > 0 ? ago(DateTime.fromMillisecondsSinceEpoch(_ms(v))) : '';
bool _sameDay(int at, DateTime day) {
  final d = DateTime.fromMillisecondsSinceEpoch(at);
  return d.year == day.year && d.month == day.month && d.day == day.day;
}

/// A key as wide as its words: the one that says yes is ink on paper, the others are soft.
Widget _key(BuildContext context, String text, VoidCallback? go, {bool main = false, bool on = false}) {
  final p = context.p;
  return Opacity(
    opacity: go == null ? .4 : 1,
    child: Press(
      onTap: go,
      scale: .95,
      label: text,
      child: Container(
        height: 36,
        padding: const EdgeInsets.symmetric(horizontal: 15),
        decoration: BoxDecoration(
          color: main ? p.inv : (on ? p.fill2 : p.fill),
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: on ? p.text : p.text.withValues(alpha: 0)),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Flexible(
              child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: main ? p.onInv : p.text, fontWeight: FontWeight.w600)),
            ),
          ],
        ),
      ),
    ),
  );
}

/// What a step he wants a yes for is, in plain words.
String _stepTitle(String tool) => switch (tool.toLowerCase()) {
  'bash' || 'shell' => t('Run a command'),
  'write' => t('Write a file'),
  'edit' => t('Edit a file'),
  'browser' => t('Use its browser'),
  'websearch' || 'web_search' => t('Search the web'),
  'webfetch' || 'web_fetch' => t('Open a page'),
  'computer' => t('Use the screen'),
  'agent' => t('Hand off a task'),
  _ => t('Take a step'),
};

/// The row that says the last answer can still be taken back.
class _Undo extends StatelessWidget {
  const _Undo(this.pile);
  final Pile pile;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    if (pile.undoId.isEmpty) return const SizedBox(width: double.infinity);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8, top: 4),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(22),
        child: Container(
          height: 44,
          color: p.inv,
          child: Stack(
            children: [
              Padding(
                padding: const EdgeInsetsDirectional.fromSTEB(14, 0, 6, 0),
                child: Row(
                  children: [
                    Icon(LucideIcons.check, size: 16, color: p.onInv),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(pile.undoLabel, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.onInv, fontWeight: FontWeight.w600)),
                    ),
                    Press(
                      onTap: pile.takeBack,
                      label: t('Undo'),
                      child: Container(
                        height: 32,
                        padding: const EdgeInsets.symmetric(horizontal: 14),
                        alignment: Alignment.center,
                        decoration: BoxDecoration(color: p.onInv.withValues(alpha: .16), borderRadius: BorderRadius.circular(16)),
                        child: Text(t('Undo'), style: T.label.copyWith(color: p.onInv, fontWeight: FontWeight.w700)),
                      ),
                    ),
                  ],
                ),
              ),
              // the time left to take it back runs out along the bottom, in his colour
              PositionedDirectional(
                start: 0,
                end: 0,
                bottom: 0,
                child: TweenAnimationBuilder<double>(
                  key: ValueKey(pile.undoId),
                  tween: Tween(begin: 1, end: 0),
                  duration: Pile.wait,
                  builder: (context, v, _) => FractionallySizedBox(
                    alignment: AlignmentDirectional.centerStart,
                    widthFactor: v,
                    child: Container(height: 2.5, color: rafiqAccent(Rafiq.i.look)),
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

/// One row of his list: a ring for where it stands, what it is, a quiet line under it, and what goes at its end.
/// [under] is what answers it (the keys of something that waits for you).
Widget _taskRow(BuildContext context, {required String ring, required String title, String sub = '', Color? subColor, Widget? end, List<Widget> under = const [], VoidCallback? onTap}) {
  final p = context.p;
  return Press(
    onTap: onTap,
    scale: .99,
    dim: false,
    child: Padding(
      padding: const EdgeInsets.symmetric(vertical: 11),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(padding: const EdgeInsets.only(top: 1), child: StateRing(ring)),
          const SizedBox(width: 13),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                if (sub.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 1),
                    child: Text(sub, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: subColor ?? p.text3)),
                  ),
                ...under,
              ],
            ),
          ),
          if (end != null) Padding(padding: const EdgeInsetsDirectional.only(start: 8, top: 2), child: end),
        ],
      ),
    ),
  );
}

/// Something that waits for you, as one soft card: his face and what he needs up top, the thing itself in plain
/// words, then the way to answer it. A yes or a no is two keys side by side, as wide as the card; a choice is its
/// answers one under the other, each a whole row.
class RafiqAsk extends StatelessWidget {
  const RafiqAsk(this.x, {super.key, required this.pile, required this.onChat, required this.onTask, required this.onScreen, this.now = false});
  final J x;
  final Pile pile;
  final VoidCallback onChat, onScreen;
  final ValueChanged<String> onTask;

  /// In the chat an answer goes at once; in Tasks it can be taken back for a moment.
  final bool now;

  @override
  Widget build(BuildContext context) {
    final p = context.p, r = Rafiq.i, ink = hisInk(p);
    final kind = '${x['kind']}', id = '${x['id']}', rid = '${x['rid'] ?? ''}';
    void say(String said, Future<void> Function() go) => now ? pile.send(id, go) : pile.settle(id, said, go);
    // a task he sent that stopped to ask: a choice between designs first, else its questions. Both are answered here,
    // in his chat; a step's yes is not his to pass along
    final asks = kind == 'session' ? asList(x['asks']) : const <J>[];
    final J? sessionAsk = asks.where((w) => asList(asMap(w['design'])['options']).isNotEmpty).firstOrNull ?? asks.where((w) => asList(w['questions']).isNotEmpty).firstOrNull;
    final sessionDesign = sessionAsk == null ? const <String, dynamic>{} : asMap(sessionAsk['design']);
    final head = switch (kind) {
      'question' => t('{} asks you', r.name),
      'step' => t('{} needs your yes', r.name),
      'session' => sessionAsk != null ? '${x['title'] ?? ''} · ${t('on {}', '${x['where'] ?? ''}')}' : '${t('A session stopped to ask')} · ${t('on {}', '${x['where'] ?? ''}')}',
      'check' => t('A robot check'),
      _ => t('Not sure it should keep this'),
    };
    final qs = kind == 'question'
        ? asList(x['questions'])
        : sessionAsk != null && sessionDesign.isEmpty
        ? asList(sessionAsk['questions'])
        : const <J>[];
    final title = sessionDesign.isNotEmpty
        ? t('Choose a design')
        : sessionAsk != null
        ? (qs.length == 1 && '${qs[0]['question'] ?? ''}'.isNotEmpty ? '${qs[0]['question']}' : t('It has questions for you'))
        : kind == 'step'
        ? (x['vault'] == true ? t('Use an account from the vault') : _stepTitle('${x['action'] ?? ''}'))
        : kind == 'fact'
        ? t('Something it noted about you')
        : kind == 'question' && qs.length == 1 && '${qs[0]['question'] ?? ''}'.isNotEmpty
        ? '${qs[0]['question']}'
        : '${x['title'] ?? ''}';

    // what it is about, set off by a thin line of his colour
    Widget quote(String text, {bool code = false}) {
      final line = Container(
        width: double.infinity,
        margin: const EdgeInsets.only(top: 10),
        padding: const EdgeInsetsDirectional.only(start: 12, top: 1, bottom: 1),
        decoration: BoxDecoration(
          border: BorderDirectional(start: BorderSide(color: ink.withValues(alpha: .75), width: 2.5)),
        ),
        child: Text(text, maxLines: 5, overflow: TextOverflow.ellipsis, style: code ? T.code.copyWith(color: p.text2, fontSize: 12.5, height: 1.5) : T.sub.copyWith(color: p.text2)),
      );
      // a command reads from the left, its line beside where it starts
      return code ? Directionality(textDirection: TextDirection.ltr, child: line) : line;
    }
    // a key as wide as its half of the card: ink on paper says yes, the soft one says no
    Widget big(String text, VoidCallback? go, {bool main = false}) => Opacity(
      opacity: go == null ? .4 : 1,
      child: Press(
        onTap: go,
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
    Widget pair(Widget no, Widget yes) => Padding(
      padding: const EdgeInsets.only(top: 14),
      child: Row(children: [Expanded(child: no), const SizedBox(width: 8), Expanded(child: yes)]),
    );
    // one answer of a choice: a whole row, with a ring that fills when it is picked
    Widget choice(String label, {String sub = '', bool on = false, IconData? icon, required VoidCallback go}) => Press(
      onTap: go,
      scale: .985,
      dim: false,
      label: label,
      child: Container(
        constraints: const BoxConstraints(minHeight: 48),
        padding: const EdgeInsets.symmetric(vertical: 9),
        decoration: BoxDecoration(border: Border(top: BorderSide(color: p.line))),
        child: Row(
          children: [
            if (icon != null)
              SizedBox(width: 20, child: Icon(icon, size: 17, color: p.text3))
            else
              AnimatedContainer(
                duration: med,
                width: 20,
                height: 20,
                decoration: BoxDecoration(shape: BoxShape.circle, color: on ? ink : ink.withValues(alpha: 0), border: Border.all(color: on ? ink : p.text3.withValues(alpha: .7), width: 1.6)),
                child: on ? Icon(LucideIcons.check, size: 13, color: onRafiq(ink)) : null,
              ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(label, style: T.row.copyWith(color: icon != null ? p.text2 : p.text, fontSize: 15)),
                  if (sub.isNotEmpty) Text(sub, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3)),
                ],
              ),
            ),
          ],
        ),
      ),
    );

    final body = <Widget>[];
    if (sessionDesign.isNotEmpty) {
      final job = '${x['job']}', aid = '${sessionAsk!['id']}';
      body.add(
        Padding(
          padding: const EdgeInsets.only(top: 12),
          child: DesignPick(
            sessionDesign,
            key: ValueKey('pick-$aid'),
            ink: ink,
            load: (path) => r.taskFile(job, path),
            onChoose: (letter, notes) => say(
              letter.isEmpty ? t('New options asked') : t('Design {} chosen', letter),
              () => r.taskAnswer(
                job,
                aid,
                answers: [
                  {'choice': letter, 'notes': notes},
                ],
              ),
            ),
            onSkip: () => say(t('Left to the session'), () => r.taskAnswer(job, aid, decision: 'dismiss')),
            skipLabel: t('Let it choose for me'),
          ),
        ),
      );
    } else if (kind == 'question' || sessionAsk != null) {
      final key = sessionAsk != null ? '${sessionAsk['id']}' : rid;
      final mine = pile.picked.putIfAbsent(key, () => [for (final _ in qs) <String>[]]);
      final simple = qs.length == 1 && qs[0]['multiple'] != true;
      final answers = [
        for (var i = 0; i < qs.length && i < mine.length; i++) {'selected': mine[i]},
      ];
      void send() => say(t('Answered'), () => sessionAsk != null ? r.taskAnswer('${x['job']}', key, decision: 'once', answers: answers) : r.answer(rid, 'once', answers: answers));
      body.add(const SizedBox(height: 10));
      for (var i = 0; i < qs.length && i < mine.length; i++) {
        if (qs.length > 1) {
          body.add(
            Padding(
              padding: EdgeInsets.only(top: i == 0 ? 0 : 12, bottom: 8),
              child: Text('${qs[i]['question'] ?? ''}', style: T.sub.copyWith(color: p.text, fontWeight: FontWeight.w600)),
            ),
          );
        }
        for (final o in asList(qs[i]['options'])) {
          final l = '${o['label'] ?? ''}', on = mine[i].contains(l);
          body.add(
            choice(l, sub: '${o['description'] ?? ''}', on: on, go: () {
              if (qs[i]['multiple'] == true) {
                on ? mine[i].remove(l) : mine[i].add(l);
                pile.touched();
              } else {
                mine[i]
                  ..clear()
                  ..add(l);
                simple ? send() : pile.touched();
              }
            }),
          );
        }
      }
      body.add(choice(t('Answer in my own words'), icon: LucideIcons.pencilLine, go: onChat));
      if (!simple) body.add(Padding(padding: const EdgeInsets.only(top: 6), child: big(t('Send answers'), mine.any((m) => m.isEmpty) ? null : send, main: true)));
    } else if (kind == 'step') {
      body.add(quote(['${x['action'] ?? ''}', '${x['detail'] ?? ''}'].where((s) => s.isNotEmpty).join(': '), code: true));
      body.add(
        pair(
          big(t("Don't allow"), () => say(t('Refused'), () => r.answer(rid, 'reject', message: 'The user said no.'))),
          big(t('Allow'), () => say(t('Allowed once'), () => r.answer(rid, 'once')), main: true),
        ),
      );
      body.add(
        Center(
          child: Press(
            onTap: () => say(t('Always allowed'), () => r.answer(rid, 'always')),
            label: t('Always allow this'),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 12, 12, 2),
              child: Text(t('Always allow this'), style: T.small.copyWith(color: p.text3, fontWeight: FontWeight.w500)),
            ),
          ),
        ),
      );
    } else if (kind == 'session') {
      if ('${x['detail'] ?? ''}'.isNotEmpty) body.add(quote('${x['detail']}', code: true));
      body.add(Padding(padding: const EdgeInsets.only(top: 14), child: big(t('See the task'), () => onTask('${x['job']}'), main: true)));
    } else if (kind == 'check') {
      body.add(Padding(padding: const EdgeInsets.only(top: 6), child: Text(t('Tap it on its screen and it carries on by itself.'), style: T.sub.copyWith(color: p.text2))));
      body.add(Padding(padding: const EdgeInsets.only(top: 14), child: big(t('Open its screen'), onScreen, main: true)));
    } else {
      final fact = '${x['text'] ?? ''}';
      body.add(quote(fact));
      body.add(
        pair(
          big(t('Forget it'), () => say(t('Forgotten'), () => r.setMemory({'action': 'remove', 'old': fact}))),
          big(t('Yes, keep it'), () => say(t('Kept'), () => r.setMemory({'action': 'confirm', 'old': fact})), main: true),
        ),
      );
    }
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.fromLTRB(16, 13, 16, 14),
      decoration: BoxDecoration(color: p.dark ? p.raised : p.fill, borderRadius: BorderRadius.circular(26)),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              RafiqFace(r.look, size: 22, alive: false, floor: false),
              const SizedBox(width: 8),
              Expanded(
                child: Text(head, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text2, fontWeight: FontWeight.w600)),
              ),
              if (_ms(x['at']) > 0) Text(_agoMs(x['at']), style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
            ],
          ),
          const SizedBox(height: 10),
          Text(title, maxLines: 3, overflow: TextOverflow.ellipsis, style: T.h2.copyWith(color: p.text, fontWeight: FontWeight.w700)),
          ...body,
        ],
      ),
    );
  }
}

/// What he works on now.
class _WorkRow extends StatelessWidget {
  const _WorkRow(this.w, {required this.onOpen});
  final J w;
  final VoidCallback onOpen;
  @override
  Widget build(BuildContext context) {
    final p = context.p, r = Rafiq.i, self = '${w['kind']}' == 'self';
    final held = self && (r.paused || w['waiting'] == true);
    final doing = '${w['doing'] ?? ''}';
    final sub = self
        ? (r.paused
              ? t('Paused')
              : w['waiting'] == true
              ? t('Waiting for your answer')
              : doing.isNotEmpty
              ? stepWords(doing)
              : rafiqStatus(r))
        : '${doing.isNotEmpty ? stepWords(doing) : t('Working')} · ${t('on {}', '${w['where'] ?? ''}')}';
    final steps = _ms(w['steps']);
    return _taskRow(
      context,
      ring: held ? 'waiting' : 'working',
      title: '${w['title'] ?? ''}',
      sub: [sub, if (steps > 0) t('step {}', steps)].join(' · '),
      onTap: onOpen,
      end: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (_ms(w['since']) > 0) _Since(_ms(w['since'])),
          if (self) ...[
            const SizedBox(width: 4),
            Ic(
              r.paused ? LucideIcons.play : LucideIcons.pause,
              size: 32,
              icon_: 15,
              color: p.text3,
              tip: r.paused ? t('Let it go on') : t('Pause after this step'),
              onTap: () => r.pause(!r.paused).catchError((_) {}),
            ),
            Ic(LucideIcons.square, size: 32, icon_: 14, color: p.text3, tip: t('Stop'), onTap: () => r.stop().catchError((_) {})),
          ],
        ],
      ),
    );
  }
}

String _when(int at) {
  final d = DateTime.fromMillisecondsSinceEpoch(at), now = DateTime.now();
  final day = _sameDay(at, now) ? t('Today') : (_sameDay(at, now.add(const Duration(days: 1))) ? t('Tomorrow') : '${d.day}/${d.month}');
  return '$day ${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
}

Widget _lineLabel(BuildContext context, String text) => Padding(
  padding: const EdgeInsets.only(top: 18, bottom: 2),
  child: Text(text, style: T.label.copyWith(color: context.p.text3)),
);

/// One session he handed off: where it stands, his report, the brief.
void rafiqTask(BuildContext context, String id) {
  final r = Rafiq.i;
  final j = r.jobs.firstWhere((x) => '${x['id']}' == id, orElse: () => <String, dynamic>{});
  if (j.isEmpty) {
    toast(context, t('This task is no longer in its list.'));
    return;
  }
  final lost = (j['lost'] as num? ?? 0) > 0 && j['ended'] == null; // its computer went quiet: it waits for it (AFH 1.82.1)
  final state = lost ? 'waiting' : '${j['state'] ?? 'working'}';
  final word = lost
      ? t('Waiting for {}', '${j['name'] ?? t('its computer')}')
      : switch (state) {
          'done' => t('Done'),
          'failed' => t('Failed'),
          'stopped' => t('Stopped'),
          'waiting' => t('Waiting for you'),
          _ => t('Working'),
        };
  final ring = switch (state) {
    'done' => 'done',
    'failed' => 'failed',
    'stopped' => 'next',
    'waiting' => 'waiting',
    _ => 'working',
  };
  final where = '${j['via']}' == 'self' ? t('its own computer') : '${j['name'] ?? t('a computer')}';
  final outer = context;
  sheet<void>(context, full: true, (context) {
    final p = context.p;
    Widget label(String text) => Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Text(text, style: T.label.copyWith(color: p.text3)),
    );
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 6, gutter, 24 + MediaQuery.paddingOf(context).bottom),
      children: [
        Row(
          children: [
            StateRing(ring, size: 18),
            const SizedBox(width: 9),
            Expanded(
              child: Text(
                '$word · ${t('AFH session on {}', where)}${_ms(j['sent']) > 0 ? ' · ${_agoMs(j['sent'])}' : ''}',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: T.small.copyWith(color: p.text3),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        Text('${j['title'] ?? t('A session')}', style: T.title.copyWith(color: p.text)),
        const SizedBox(height: 14),
        _TaskKeys(j, outer: outer),
        const SizedBox(height: 22),
        if ('${j['error'] ?? ''}'.isNotEmpty) ...[Text('${j['error']}', style: T.sub.copyWith(color: p.bad)), const SizedBox(height: 16)],
        if ('${j['answer'] ?? ''}'.isNotEmpty) ...[
          label(t('Its report')),
          Container(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
            decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(22)),
            child: Md('${j['answer']}'),
          ),
          const SizedBox(height: 20),
        ],
        if ('${j['task'] ?? ''}'.isNotEmpty) ...[
          label(t('The brief')),
          Text('${j['task']}', style: T.sub.copyWith(color: p.text2)),
        ],
      ],
    );
  });
}

/// What can be done with a task's session: open it, or carry it on at another of your computers with its files and
/// its chat (Continue on…).
class _TaskKeys extends StatefulWidget {
  const _TaskKeys(this.job, {required this.outer});
  final J job;

  /// The page under the sheet: the session opens over it once the sheet has closed.
  final BuildContext outer;
  @override
  State<_TaskKeys> createState() => _TaskKeysState();
}

class _TaskKeysState extends State<_TaskKeys> {
  String? _movedTo;
  bool _moving = false;

  Future<void> _move() async {
    final h = jobHub(widget.job);
    if (h == null) return toast(context, t('Open it from that computer'));
    if (_moving) return;
    setState(() => _moving = true);
    final got = await moveSession(context, h, '${widget.job['id']}');
    if (!mounted) return;
    if (got != null) Tap.mid();
    setState(() {
      _moving = false;
      _movedTo = got ?? _movedTo;
    });
  }

  @override
  Widget build(BuildContext context) {
    final j = widget.job;
    return Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        _key(context, t('Open the session'), () {
          final h = _movedTo != null ? null : jobHub(j);
          if (h == null) return toast(context, _movedTo != null ? t('It continues on {}', _movedTo!) : t('Open it from that computer'));
          Navigator.of(context).pop();
          openThread(widget.outer, h, '${j['id']}');
        }, main: true),
        _key(context, _moving ? t('Moving…') : _movedTo != null ? t('On {} now', _movedTo!) : t('Continue on…'), _moving || _movedTo != null ? null : _move),
      ],
    );
  }
}

/// Tasks: one list, whatever the work is. Today is what is in hand now; All is everything, with what is planned and
/// what is done.
class RafiqTasksPage extends StatefulWidget {
  const RafiqTasksPage({super.key, required this.pile, required this.onChat, required this.onSay, required this.onScreen, required this.onRoutines});
  final Pile pile;
  final VoidCallback onChat, onScreen, onRoutines;

  /// Puts words in the chat's box, for you to finish.
  final ValueChanged<String> onSay;
  @override
  State<RafiqTasksPage> createState() => _RafiqTasksPageState();
}

class _RafiqTasksPageState extends State<RafiqTasksPage> {
  int _seg = 0;
  bool _find = false;
  String _q = '';

  static const _ideas = [
    ('A brief every morning', 'At 9: what is on today, the mail that matters and the weather', 'Every morning at 9, send me a short brief: what is on today, the mail that matters and the weather.'),
    ('Watch a page for me', 'A price, a result, a date: it tells you the moment it changes', 'Watch this page and tell me when it changes: '),
    ('Tidy a folder', 'Sorts it by kind and says what it moved', 'Tidy my Downloads folder: sort it by kind and tell me what you moved.'),
    ('Look something up properly', 'Reads several sources and comes back with one answer', 'Look this up properly and come back with one clear answer: '),
  ];

  @override
  Widget build(BuildContext context) {
    final p = context.p, r = Rafiq.i, b = r.board, pile = widget.pile, his = hisInk(p);
    final now = DateTime.now(), today = _seg == 0;
    bool has(Object? title) => _q.isEmpty || '$title'.toLowerCase().contains(_q.toLowerCase());
    final q = [
      for (final x in pile.queue(r))
        if (has(x['title'])) x,
    ];
    final working = [
      for (final w in asList(b['working']))
        if (has(w['title'])) w,
    ];
    final next = [
      for (final n in asList(b['next']))
        if (has(n['title']) && (!today || _sameDay(_ms(n['at']), now))) n,
    ];
    final done = [
      for (final d in asList(b['done']))
        if (has(d['title']) && (!today || _sameDay(_ms(d['at']), now))) d,
    ];
    void task(String id) => rafiqTask(context, id);
    Widget seg(int i, String text) {
      final on = _seg == i;
      return Press(
        onTap: () => setState(() => _seg = i),
        scale: .96,
        dim: false,
        label: text,
        child: Padding(
          padding: const EdgeInsetsDirectional.only(end: 20),
          child: IntrinsicWidth(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              children: [
                AnimatedDefaultTextStyle(
                  duration: med,
                  style: T.display.copyWith(fontSize: 30, color: on ? p.text : p.text3.withValues(alpha: .7)),
                  child: Text(text),
                ),
                const SizedBox(height: 2),
                // the mark under the open one is drawn in his colour
                AnimatedContainer(
                  duration: med,
                  curve: Curves.easeOutCubic,
                  height: 4,
                  decoration: BoxDecoration(color: on ? his : his.withValues(alpha: 0), borderRadius: BorderRadius.circular(2)),
                ),
              ],
            ),
          ),
        ),
      );
    }

    final rows = <Widget>[
      for (final x in q) RafiqAsk(x, key: ValueKey('${x['id']}'), pile: pile, onChat: widget.onChat, onTask: task, onScreen: widget.onScreen),
      if (q.isNotEmpty && working.isNotEmpty) const SizedBox(height: 6),
      for (final w in working) _WorkRow(w, onOpen: () => '${w['kind']}' == 'self' ? widget.onChat() : task('${w['job']}')),
      if (!today && next.isNotEmpty) _lineLabel(context, t('Scheduled')),
      for (final n in next) _taskRow(context, ring: 'next', title: '${n['title'] ?? ''}', sub: '${n['when'] ?? ''}', end: Text(_when(_ms(n['at'])), style: T.tiny.copyWith(color: p.text3)), onTap: widget.onRoutines),
      if (!today && done.isNotEmpty) _lineLabel(context, t('Done')),
      for (final d in done)
        _taskRow(
          context,
          ring: '${d['state']}' == 'done' ? 'done' : 'failed',
          title: '${d['title'] ?? ''}',
          sub: '${d['text'] ?? ''}',
          end: Text(_agoMs(d['at']), style: T.tiny.copyWith(color: p.text3)),
          onTap: () => '${d['kind']}' == 'job' ? task('${d['job']}') : widget.onChat(),
        ),
    ];
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 6, gutter, 24 + MediaQuery.paddingOf(context).bottom),
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            seg(0, t('Today')),
            seg(1, t('All')),
            const Spacer(),
            Ic(
              _find ? LucideIcons.x : LucideIcons.search,
              size: 40,
              icon_: 19,
              color: p.text2,
              tip: t('Search its tasks'),
              onTap: () => setState(() {
                _find = !_find;
                _q = '';
              }),
            ),
          ],
        ),
        if (_find)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Container(
              height: 44,
              padding: const EdgeInsets.symmetric(horizontal: 14),
              decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(22)),
              alignment: AlignmentDirectional.centerStart,
              child: TextField(
                autofocus: true,
                onChanged: (v) => setState(() => _q = v.trim()),
                style: T.sub.copyWith(color: p.text),
                cursorColor: p.text,
                decoration: InputDecoration(isCollapsed: true, border: InputBorder.none, hintText: t('Search its tasks'), hintStyle: T.sub.copyWith(color: p.text3)),
              ),
            ),
          ),
        const SizedBox(height: 10),
        _Undo(pile),
        if (!r.hasBoard)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Note(t("{} lives on an older AFH, so its tasks can't be read from here yet. Update AFH there; the chat works as always.", r.name)),
          )
        else if (rows.isEmpty && pile.undoId.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 18),
            child: Text(
              _q.isNotEmpty ? t('Nothing by that name.') : (today ? t('Nothing in hand today. {} is free.', r.name) : t('Nothing yet. Whatever you hand {} is listed here.', r.name)),
              style: T.sub.copyWith(color: p.text3),
            ),
          )
        else
          ...rows,
        if (today && _q.isEmpty) ...[
          const SizedBox(height: 22),
          Text(t('Things to hand {}', r.name), style: T.h2.copyWith(color: p.text)),
          const SizedBox(height: 6),
          for (final (title, sub, say) in _ideas)
            Press(
              onTap: () => widget.onSay(t(say)),
              scale: .985,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 10),
                child: Row(
                  children: [
                    Container(
                      width: 38,
                      height: 38,
                      decoration: BoxDecoration(color: p.dark ? p.raised : p.fill, shape: BoxShape.circle),
                      child: Icon(LucideIcons.lightbulb, size: 17, color: p.text2),
                    ),
                    const SizedBox(width: 13),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(t(title), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text)),
                          Text(t(sub), maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3)),
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    Icon(LucideIcons.plus, size: 18, color: p.text3),
                  ],
                ),
              ),
            ),
        ],
      ],
    );
  }
}

/// Made: ask him for something new on top, then what he wrote and the reports that came back.
class RafiqMadePage extends StatefulWidget {
  const RafiqMadePage({super.key, required this.onAsk});

  /// Puts words in the chat's box, for you to finish.
  final ValueChanged<String> onAsk;
  @override
  State<RafiqMadePage> createState() => _RafiqMadePageState();
}

class _RafiqMadePageState extends State<RafiqMadePage> {
  /// 0 everything · 1 files · 2 reports.
  int _kind = 0;
  bool _byName = false;

  static const _makes = [
    (LucideIcons.globe, 'Web page', 'Make me a web page: '),
    (LucideIcons.bookOpen, 'Report', 'Write me a report on '),
    (LucideIcons.sheet, 'Sheet', 'Make me a sheet of '),
    (LucideIcons.listChecks, 'Plan', 'Write me a plan for '),
    (LucideIcons.squareTerminal, 'Script', 'Write me a script that '),
  ];
  static const _starters = [
    ('A page for my business', 'One page with what you do, your hours and how to reach you', 'Make me a one-page site for my business. Ask me what it does, then build it.'),
    ('This week, in one report', 'What got done on this computer, by project', 'Write me a report of what was done on this computer this week, by project.'),
    ('A trip, planned', 'Days, places, prices and what to book first', 'Plan me a trip. Ask me where and when, then write the plan as a file.'),
    ('Compare before I buy', 'A sheet of the options, side by side, with a pick', 'Compare these for me in a sheet, side by side, and say which you would pick: '),
  ];

  static IconData _icon(String ext) => switch (ext.toLowerCase()) {
    'html' || 'htm' => LucideIcons.globe,
    'csv' || 'xlsx' || 'xls' || 'tsv' => LucideIcons.sheet,
    'png' || 'jpg' || 'jpeg' || 'gif' || 'webp' || 'svg' => LucideIcons.image,
    'py' || 'js' || 'ts' || 'sh' || 'ps1' || 'json' || 'dart' => LucideIcons.fileCode,
    _ => LucideIcons.fileText,
  };

  @override
  Widget build(BuildContext context) {
    final p = context.p, r = Rafiq.i, accent = rafiqAccent(r.look);
    String size(int n) => n < 1024 ? '$n B' : (n < 1048576 ? '${(n / 1024).toStringAsFixed(n < 10240 ? 1 : 0)} KB' : '${(n / 1048576).toStringAsFixed(1)} MB');
    final rows = [
      for (final m in asList(r.board['made']))
        if (_kind == 0 || (_kind == 2) == ('${m['kind']}' == 'report')) m,
    ];
    if (_byName) rows.sort((a, b) => '${a['name']}'.toLowerCase().compareTo('${b['name']}'.toLowerCase()));
    final kinds = [t('All types'), t('Files'), t('Reports')];
    void open(J m) {
      if ('${m['kind']}' == 'report') return rafiqTask(context, '${m['job']}');
      final sent = m['sent'] == true ? SentFile(m) : null; // he sent it to you: it plays, opens and saves from here too
      actions(context, [
        if (sent != null) Act(sent.sound || sent.video ? t('Play') : t('Open'), sent.sound || sent.video ? LucideIcons.play : LucideIcons.eye, () => sent.sound ? SoundBox.i.toggle(sent).catchError((_) {}) : openSent(context, sent)),
        if (sent != null) Act(t('Save to this phone'), LucideIcons.download, () => saveSent(context, sent)),
        if (sent != null) Act(t('Share'), LucideIcons.share2, () => shareSent(context, sent)),
        Act(t('Ask {} about it', r.name), LucideIcons.messageCircle, () => widget.onAsk(t('About the file {}: ', '${m['name']}'))),
        Act(t('Copy its path'), LucideIcons.copy, () => copyText(context, '${m['path']}')),
      ], title: '${m['name']}');
    }

    Widget g(Widget child) => Padding(padding: const EdgeInsets.symmetric(horizontal: gutter), child: child);
    final hero = Color.alphaBlend(accent.withValues(alpha: p.dark ? .2 : .24), p.dark ? p.raised : p.surface);
    return ListView(
      padding: EdgeInsets.only(top: 8, bottom: 24 + MediaQuery.paddingOf(context).bottom),
      children: [
        // ask him for something new: his face, and the kinds of thing he makes
        g(
          Container(
            padding: const EdgeInsetsDirectional.fromSTEB(18, 16, 14, 16),
            decoration: BoxDecoration(color: hero, borderRadius: BorderRadius.circular(28)),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(t('What should I make?'), style: T.title.copyWith(color: p.text)),
                          const SizedBox(height: 4),
                          Text(
                            t('A page, a report, a sheet, a plan. I write it on {} and it lands here.', r.host?.name ?? t('my computer')),
                            style: T.small.copyWith(color: p.text2),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    RafiqFace(r.look, size: 64, state: 'awake', floor: false),
                  ],
                ),
                const SizedBox(height: 14),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final (icon, name, say) in _makes)
                      Press(
                        onTap: () => widget.onAsk(t(say)),
                        scale: .95,
                        label: t(name),
                        child: Container(
                          height: 34,
                          padding: const EdgeInsets.symmetric(horizontal: 12),
                          decoration: BoxDecoration(color: p.bg.withValues(alpha: p.dark ? .5 : .62), borderRadius: BorderRadius.circular(17)),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(icon, size: 15, color: p.text),
                              const SizedBox(width: 7),
                              Text(t(name), style: T.label.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                            ],
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 22),
        g(Text(t('Good places to start'), style: T.h2.copyWith(color: p.text))),
        const SizedBox(height: 10),
        SizedBox(
          height: 128,
          child: ListView.separated(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: gutter),
            itemCount: _starters.length,
            separatorBuilder: (_, _) => const SizedBox(width: 10),
            itemBuilder: (context, i) {
              final (title, sub, say) = _starters[i];
              return Press(
                onTap: () => widget.onAsk(t(say)),
                scale: .97,
                child: Container(
                  width: 172,
                  padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
                  decoration: BoxDecoration(color: p.dark ? p.raised : p.fill, borderRadius: BorderRadius.circular(22)),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(LucideIcons.lightbulb, size: 17, color: p.text2),
                          const Spacer(),
                          Icon(LucideIcons.plus, size: 17, color: p.text3),
                        ],
                      ),
                      const Spacer(),
                      Text(t(title), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text, fontSize: 14, fontWeight: FontWeight.w600)),
                      const SizedBox(height: 2),
                      Text(t(sub), maxLines: 2, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                    ],
                  ),
                ),
              );
            },
          ),
        ),
        const SizedBox(height: 20),
        g(
          Row(
            children: [
              Pill(
                kinds[_kind],
                caret: true,
                onTap: () => actions(context, [
                  for (var i = 0; i < kinds.length; i++) Act(kinds[i], const [LucideIcons.layers, LucideIcons.fileText, LucideIcons.bookOpen][i], () => setState(() => _kind = i), on: _kind == i),
                ]),
              ),
              const SizedBox(width: 8),
              Pill(_byName ? t('By name') : t('Recent'), caret: true, onTap: () => setState(() => _byName = !_byName)),
            ],
          ),
        ),
        const SizedBox(height: 6),
        if (rows.isEmpty)
          g(
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 18),
              child: Text(
                _kind == 0 ? t('Nothing yet. Ask {} to write something and it lands here.', r.name) : t('Nothing of that kind yet.'),
                style: T.sub.copyWith(color: p.text3),
              ),
            ),
          )
        else
          for (final m in rows)
            g(
              Press(
                onTap: () => open(m),
                scale: .985,
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 9),
                  child: Row(
                    children: [
                      Container(
                        width: 44,
                        height: 44,
                        decoration: BoxDecoration(
                          color: '${m['kind']}' == 'report' ? Color.alphaBlend(accent.withValues(alpha: p.dark ? .22 : .24), p.dark ? p.raised : p.surface) : (p.dark ? p.raised : p.fill),
                          borderRadius: BorderRadius.circular(14),
                        ),
                        child: Icon('${m['kind']}' == 'report' ? LucideIcons.bookOpen : _icon('${m['ext'] ?? ''}'), size: 19, color: p.text2),
                      ),
                      const SizedBox(width: 13),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('${m['name'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text)),
                            Text(
                              [
                                '${m['kind']}' == 'report' ? '${t('Report')} · ${m['where'] ?? ''}' : '${'${m['ext'] ?? 'file'}'.toUpperCase()} · ${size(_ms(m['size']))}',
                                _agoMs(m['at']),
                              ].where((s) => s.isNotEmpty).join(' · '),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: T.small.copyWith(color: p.text3),
                            ),
                          ],
                        ),
                      ),
                      Icon(LucideIcons.ellipsis, size: 18, color: p.text3),
                    ],
                  ),
                ),
              ),
            ),
      ],
    );
  }
}
