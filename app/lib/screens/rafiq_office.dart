// Rafiq's chat, design A "The Office": he works like a person you employ. When he hands work to an AFH session he
// says one line and goes out to do it: a strip under his face says where he went and for how long, the chat marks
// when he left and when he came back, and his report carries the session itself, to open it or carry it on at your
// other computer. Every piece moves in: the strip drops down with a light running along it, the marks draw their
// lines out from the middle, the card rises with its buttons one after the other, and a move fills its button.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_animate/flutter_animate.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/duo.dart';
import '../ui/motion.dart';
import '../ui/usage.dart';
import 'rafiq.dart';
import 'thread.dart';

/// The colour of "out at work".
const officeAmber = Color(0xFFF4A23B);

/// Where the session of a job is, to open it: his own machine, or one of your computers on the account. A computer
/// he reaches down its line from his server is not on the phone: null.
Hub? jobHub(J j) => switch ('${j['via']}') {
  'self' => rafiqHub(),
  'line' => null,
  _ => Hubs.i.of('${j['computer']}'),
};

String jobWhere(J j) => '${j['via']}' == 'self' ? (Rafiq.i.host?.name ?? t('its server')) : '${j['name'] ?? ''}';

// ---- every day at the office: his door plate and his desk ----

/// What he is doing, on a small plate under his name: green at his desk, his colour while he types or works,
/// amber while he is out on a session, grey asleep. A change slides the old words up and out and the plate's light
/// blinks once (nothing moves while nothing changes).
class StatusPlate extends StatelessWidget {
  const StatusPlate({super.key, required this.state, required this.status, required this.accent, this.out = false});
  final String state, status;
  final Color accent;
  final bool out;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final (Color ink, IconData icon) = out
        ? (p.dark ? officeAmber : const Color(0xFFB4650F), LucideIcons.briefcase)
        : switch (state) {
            'working' => (accent, LucideIcons.penLine),
            'waiting' => (p.dark ? officeAmber : const Color(0xFFB4650F), LucideIcons.hand),
            'asleep' || 'lost' => (p.text3, LucideIcons.moon),
            _ => (const Color(0xFF3FCF8E), LucideIcons.coffee),
          };
    final key = '$out$state$status';
    return AnimatedContainer(
      duration: med,
      curve: Curves.easeOutCubic,
      height: 22,
      padding: const EdgeInsetsDirectional.fromSTEB(7, 0, 9, 0),
      decoration: BoxDecoration(color: ink.withValues(alpha: p.dark ? .14 : .12), borderRadius: BorderRadius.circular(11)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 12, color: ink)
              .animate(key: ValueKey('i$key'))
              .scale(begin: const Offset(.3, .3), duration: 420.ms, curve: Curves.elasticOut)
              .then()
              .shimmer(duration: 700.ms, color: Colors.white),
          const SizedBox(width: 5),
          Flexible(
            child: ClipRect(
              child: AnimatedSwitcher(
                duration: const Duration(milliseconds: 280),
                switchInCurve: Curves.easeOutCubic,
                switchOutCurve: Curves.easeInCubic,
                layoutBuilder: (cur, prev) => Stack(alignment: AlignmentDirectional.centerStart, children: [...prev, ?cur]),
                transitionBuilder: (child, a) {
                  final coming = child.key == ValueKey(key);
                  return FadeTransition(
                    opacity: a,
                    child: SlideTransition(position: Tween(begin: Offset(0, coming ? .8 : -.8), end: Offset.zero).animate(a), child: child),
                  );
                },
                child: Text(status, key: ValueKey(key), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: ink, fontSize: 12, fontWeight: FontWeight.w600)),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// His desk, always in view under the bar: where his desk is, which of your computers he can see from it, and what is
/// on it now. Three small tiles that come in one after the other; a light blinks when what it shows changes.
class OfficeBoard extends StatelessWidget {
  const OfficeBoard({super.key, required this.accent, this.bare = false});
  final Color accent;

  /// Inside a sheet, which has its own margins.
  final bool bare;

  @override
  Widget build(BuildContext context) {
    final r = Rafiq.i;
    final p = context.p;
    final green = const Color(0xFF3FCF8E);
    final amber = p.dark ? officeAmber : const Color(0xFFB4650F);
    final here = r.host;
    final others = [for (final c in Account.i.computers) if (c.id != here?.id) c];
    final seen = [for (final c in others) if (c.online) c];
    final out = r.outJobs;
    final tiles = <Widget>[
      _Tile(
        icon: here == null ? LucideIcons.serverOff : LucideIcons.server,
        label: t('His desk'),
        value: here?.name ?? t('Nowhere yet'),
        light: r.online ? green : p.text3,
        onTap: null,
      ),
      _Tile(
        icon: LucideIcons.monitor,
        label: t('He sees'),
        value: others.isEmpty
            ? (Account.i.signedIn ? t('No other computer') : t('Sign in to AFH'))
            : seen.isEmpty
            ? t('{} asleep', '${others.length}')
            : seen.length == 1
            ? seen.first.name
            : t('{} computers', '${seen.length}'),
        light: seen.isNotEmpty ? green : p.text3,
        onTap: others.isEmpty ? null : () => _seeing(context, others),
      ),
      _Tile(
        icon: out.isEmpty ? LucideIcons.coffee : LucideIcons.briefcase,
        label: t('On his desk'),
        value: out.isEmpty ? t('Nothing, free') : '${out.last['title'] ?? t('A session')}',
        light: out.isEmpty ? green : amber,
        onTap: out.isEmpty
            ? null
            : () {
                final h = jobHub(out.last);
                if (h == null) return toast(context, t('Open it from that computer'));
                openThread(context, h, '${out.last['id']}');
              },
      ),
    ];
    return Padding(
      padding: bare ? EdgeInsets.zero : const EdgeInsets.fromLTRB(14, 2, 14, 8),
      child: Row(
        children: [
          for (final (i, w) in tiles.indexed) ...[
            if (i > 0) const SizedBox(width: 8),
            Expanded(
              child: calmOf(context)
                  ? w
                  : w.animate().fadeIn(delay: (80 * i).ms, duration: 320.ms).slideY(begin: .35, end: 0, delay: (80 * i).ms, duration: 420.ms, curve: Curves.easeOutBack),
            ),
          ],
        ],
      ),
    );
  }

  void _seeing(BuildContext context, List<Computer> cs) {
    Tap.light();
    sheet<void>(
      context,
      title: t('What {} sees', Rafiq.i.name),
      (context) {
        final p = context.p;
        return Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (final (i, c) in cs.indexed)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Icon(LucideIcons.monitor, size: 18, color: p.text2),
                    const SizedBox(width: 10),
                    Expanded(child: Text(c.name, style: T.body.copyWith(color: p.text))),
                    Dot(c.online ? const Color(0xFF3FCF8E) : p.text3, size: 8),
                    const SizedBox(width: 6),
                    Text(c.online ? t('Online') : t('Asleep'), style: T.small.copyWith(color: p.text2)),
                  ],
                ),
              ).animate().fadeIn(delay: (60 * i).ms).slideX(begin: .08, end: 0),
            const SizedBox(height: 6),
            Text(t('He can send work to these and move sessions between them.'), style: T.small.copyWith(color: p.text3)),
          ],
        );
      },
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile({required this.icon, required this.label, required this.value, required this.light, this.onTap});
  final IconData icon;
  final String label, value;
  final Color light;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      scale: .96,
      child: Container(
        height: 82,
        padding: const EdgeInsets.fromLTRB(13, 11, 13, 10),
        decoration: GlassBox(p, r: 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // its sign: comes in once when what it shows changes
            Icon(icon, size: 18, color: light)
                .animate(key: ValueKey('$value$light'))
                .scale(begin: const Offset(1.5, 1.5), end: const Offset(1, 1), duration: 520.ms, curve: Curves.easeOutBack)
                .fadeIn(duration: 200.ms),
            const Spacer(),
            Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text2, fontSize: 11.5, height: 1.2)),
            const SizedBox(height: 1),
            AnimatedSwitcher(
              duration: const Duration(milliseconds: 300),
              layoutBuilder: (now, old) => Stack(alignment: AlignmentDirectional.centerStart, children: [...old, ?now]),
              transitionBuilder: (child, a) => FadeTransition(
                opacity: a,
                child: SlideTransition(position: Tween(begin: const Offset(0, .5), end: Offset.zero).animate(a), child: child),
              ),
              child: Text(value, key: ValueKey(value), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600, fontSize: 14.5, height: 1.25)),
            ),
          ],
        ),
      ),
    );
  }
}

// ---- what is left on his plans: the sign-ins on the machine he lives on, his own model's first ----

class RafiqUsage extends StatefulWidget {
  const RafiqUsage({super.key, this.mine = false});

  /// Only the sign-in his own model runs on (the model page); else every sign-in there that tells its limits.
  final bool mine;
  @override
  State<RafiqUsage> createState() => _RafiqUsageState();
}

class _RafiqUsageState extends State<RafiqUsage> {
  bool _busy = false;
  String _error = '';

  @override
  void initState() {
    super.initState();
    _load(false);
  }

  Future<void> _load(bool force) async {
    if (_busy || Rafiq.i.pc == null) return;
    setState(() => _busy = true);
    try {
      await Rafiq.i.usage(force: force);
      _error = '';
    } catch (e) {
      // an AFH there from before 1.66 has no such page
      _error = e is ApiError && e.status == 404 ? t('{} is on an older AFH there. Update it to see this.', Rafiq.i.name) : (e is ApiError ? e.message : '$e');
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final accent = rafiqAccent(r.look);
    var rows = asList(r.usageNow['usage']);
    if (widget.mine) rows = [for (final x in rows) if (x['current'] == true) x];
    if (widget.mine && rows.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Duo('gauge', size: 19, color: p.text2),
            const SizedBox(width: 8),
            Expanded(child: Text(t('Plan usage'), style: T.label.copyWith(color: p.text2, fontWeight: FontWeight.w600))),
            Press(
              onTap: () => _load(true),
              scale: .86,
              label: t('Read again'),
              child: SizedBox(
                width: 34,
                height: 34,
                child: Center(child: _busy ? const Pulse(size: 13) : Icon(LucideIcons.refreshCw, size: 15, color: p.text3)),
              ),
            ),
          ],
        ),
        const SizedBox(height: 4),
        if (rows.isEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 4, bottom: 6),
            child: Text(
              _error.isNotEmpty
                  ? _error
                  : _busy
                  ? t('Reading the plans…')
                  : t('No plan here tells its limits yet. Sign in to ChatGPT (the plan or the chat) and it shows here.'),
              style: T.small.copyWith(color: _error.isNotEmpty ? p.bad : p.text3),
            ),
          )
        else
          for (final (i, x) in rows.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: calmOf(context)
                  ? UsageCard(x, tag: x['current'] == true ? t('{} is on it', r.name) : '', tint: x['current'] == true ? accent : null)
                  : UsageCard(x, tag: x['current'] == true ? t('{} is on it', r.name) : '', tint: x['current'] == true ? accent : null)
                        .animate()
                        .fadeIn(delay: (70 * i).ms, duration: 280.ms)
                        .slideY(begin: .12, end: 0, delay: (70 * i).ms, duration: 420.ms, curve: Curves.easeOutCubic),
            ),
      ],
    );
  }
}
