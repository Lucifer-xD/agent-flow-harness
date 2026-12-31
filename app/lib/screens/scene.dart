// The top that every page of the scene shares: a round key at each end, and Rafiq between them, small, in a ring
// of glass. He is the same Rafiq as on home: he travels there and back when a page opens and closes.
import 'package:flutter/material.dart';

import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../ui/duo.dart';
import '../ui/next.dart';
import '../ui/rafiq_face.dart';
import '../ui/zero.dart';
import 'rafiq.dart';

/// The name Rafiq flies under from one page to the next.
const rafiqHero = 'rafiq-in-the-scene';

/// How he is drawn while he flies: whatever size the page gives him.
Widget rafiqFlight(BuildContext flight, Animation<double> a, HeroFlightDirection d, BuildContext from, BuildContext to) =>
    FittedBox(fit: BoxFit.contain, child: RafiqFace(Rafiq.i.look, size: 170, state: Rafiq.i.state == 'lost' ? 'awake' : Rafiq.i.state, floor: false, alive: false));

/// Rafiq up top on a page that is not his: small, in a ring. A touch opens his conversation.
class RafiqHead extends StatelessWidget {
  const RafiqHead({super.key, this.working});

  /// The page he sits over is at work: he works with it. Null: his own state.
  final bool? working;
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Rafiq.i,
    builder: (context, _) {
      final r = Rafiq.i;
      final state = working == true ? 'working' : (r.state == 'lost' ? 'awake' : r.state);
      return Press(
        onTap: () => openRafiq(context),
        scale: .9,
        dim: false,
        label: r.name,
        child: SizedBox(
          width: 54,
          height: 54,
          child: Stack(
            alignment: Alignment.center,
            children: [
              const Glassy(r: 27, shadow: false, child: SizedBox(width: 54, height: 54)),
              Hero(
                tag: rafiqHero,
                flightShuttleBuilder: rafiqFlight,
                child: ValueListenableBuilder<int>(valueListenable: r.joy, builder: (_, joy, _) => RafiqFace(r.look, size: 42, state: state, joy: joy, floor: false)),
              ),
            ],
          ),
        ),
      );
    },
  );
}

/// A round glass key of the scene, with one of AFH's own two-tone icons.
class SceneKey extends StatelessWidget {
  const SceneKey(this.icon, {super.key, required this.tip, this.onTap, this.lucide, this.badge = 0});
  final String icon;
  final IconData? lucide;
  final String tip;
  final VoidCallback? onTap;
  final int badge;
  @override
  Widget build(BuildContext context) => RoundKey(
    null,
    size: 44,
    tip: tip,
    onTap: onTap,
    badge: badge,
    child: KeySwap(child: lucide != null ? Icon(lucide, key: ValueKey(lucide), size: 20, color: context.p.text) : Duo(icon, key: ValueKey(icon), size: 22)),
  );
}

/// The top of a page that opened over home: back, Rafiq, and one key for everything else the page can do.
/// Pulling it down puts the page back where it came from.
class SceneTop extends StatelessWidget {
  const SceneTop({super.key, this.onMore, this.working, this.end, this.moreTip});
  final VoidCallback? onMore;
  final bool? working;
  final Widget? end;
  final String? moreTip;
  @override
  Widget build(BuildContext context) {
    final top = MediaQuery.paddingOf(context).top;
    return SizedBox(
      height: top + 64,
      child: Stack(
        children: [
          PositionedDirectional(start: 14, top: top + 10, child: SceneKey('back', tip: t('Back'), onTap: () => Navigator.of(context).maybePop())),
          Positioned(top: top + 5, left: 0, right: 0, child: Center(child: RafiqHead(working: working))),
          if (end != null || onMore != null)
            PositionedDirectional(end: 14, top: top + 10, child: end ?? SceneKey('', lucide: LucideIcons.ellipsis, tip: moreTip ?? t('More'), onTap: onMore)),
        ],
      ),
    );
  }
}

/// The ground behind a page's top: whole behind the keys and the title, and under them a short fade that lets the
/// page through.
class TopGround extends StatelessWidget {
  const TopGround({super.key, required this.child, this.fade = 26});
  final Widget child;
  final double fade;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ColoredBox(color: p.bg, child: child),
        IgnorePointer(
          child: Container(
            height: fade,
            // a hair over the ground above, so no line shows between the two
            transform: Matrix4.translationValues(0, -1, 0),
            decoration: BoxDecoration(gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [p.bg, p.bg.withValues(alpha: 0)])),
          ),
        ),
      ],
    );
  }
}
