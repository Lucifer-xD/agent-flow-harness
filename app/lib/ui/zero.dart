// AFH on the phone, built again from zero (3.0). Everything an AFH screen is made of lives here; Rafiq's place keeps
// its own blocks in kit.dart and is not touched by this file.
//   The ground is flat. What you act on floats over it as glass: round keys, the box you write in, the pill of
//   your devices. What you read lies on it as soft cards with no outline. The main key is ink. The accent only
//   says "this waits for you". The one sign of work is AFH's own mark, moving: there is no other spinner.
import 'dart:async';
import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:lucide_icons_flutter/lucide_icons.dart';

import '../core/l10n.dart';
import 'look.dart';
import 'mark.dart';
import 'motion.dart';
import 'sound.dart';

export 'package:lucide_icons_flutter/lucide_icons.dart' show LucideIcons;

export 'look.dart';
export 'mark.dart';
export 'motion.dart' hide Pulse, StrandLine, StrandEdge, LiveDot, Bone;
export 'sound.dart';

const gutter = 18.0;

/// The space a page leaves at the top for the keys that float there.
const topKeys = 58.0;

extension ZeroPal on Pal {
  /// What floats: a tinted glass with a faint rim and a deep, soft shadow.
  Color get glass => dark ? const Color(0xC2202024) : const Color(0xC2FFFFFF);
  Color get rim => dark ? const Color(0x16FFFFFF) : const Color(0x1618140C);
  List<BoxShadow> get lift => [
    BoxShadow(color: dark ? const Color(0x9E000000) : const Color(0x42281E0A), blurRadius: 38, spreadRadius: -12, offset: const Offset(0, 16)),
    BoxShadow(color: dark ? const Color(0x4D000000) : const Color(0x0F281E0A), blurRadius: 6, offset: const Offset(0, 2)),
  ];

  /// The user's own words: a warm peach with the ember accent (the look AFH comes with), else the accent washed
  /// into the ground.
  Color get mineFill => _ember ? (dark ? const Color(0xFF3A2018) : const Color(0xFFFFE4D6)) : Color.lerp(bg, accent, dark ? .17 : .12)!;
  Color get mineText => _ember ? (dark ? const Color(0xFFFFE2D5) : const Color(0xFF4D1B09)) : text;
  bool get _ember => accent == accents['ember']!.$2 || accent == accents['ember']!.$3;
  Color get addFill => good.withValues(alpha: dark ? .13 : .12);
  Color get delFill => bad.withValues(alpha: dark ? .13 : .1);
}

/// Type that only the new screens use, beside the shared scale in look.dart.
class Z {
  static TextStyle get hello => T.display.copyWith(fontSize: 32, fontWeight: FontWeight.w700, height: 1.2);
  static TextStyle get big => T.title.copyWith(fontSize: 27, fontWeight: FontWeight.w700, height: 1.2);
  static TextStyle get state => T.body.copyWith(fontSize: 16, height: 1.55);
  static TextStyle get ask => T.h1.copyWith(fontSize: 19, fontWeight: FontWeight.w700, height: 1.35);
  static TextStyle get name => T.row.copyWith(fontSize: 16, fontWeight: FontWeight.w600);
  static TextStyle get sec => T.label.copyWith(fontSize: 13, fontWeight: FontWeight.w600);
}

// ---- what floats ----

/// A piece of glass: blurred, tinted, a faint rim, a shadow under it.
class Glassy extends StatelessWidget {
  const Glassy({super.key, required this.child, this.r = 28, this.shadow = true, this.color});
  final Widget child;
  final double r;
  final bool shadow;
  final Color? color;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final br = BorderRadius.circular(r);
    return DecoratedBox(
      decoration: BoxDecoration(borderRadius: br, boxShadow: shadow ? p.lift : null),
      child: ClipRRect(
        borderRadius: br,
        child: BackdropFilter(
          filter: ImageFilter.blur(sigmaX: 18, sigmaY: 18),
          child: DecoratedBox(
            decoration: BoxDecoration(color: color ?? p.glass, borderRadius: br, border: Border.all(color: p.rim)),
            child: child,
          ),
        ),
      ),
    );
  }
}

/// A round key that floats over the page.
class RoundKey extends StatelessWidget {
  const RoundKey(this.icon, {super.key, this.onTap, this.size = 46, this.tip, this.badge = 0, this.child, this.color});
  final IconData? icon;
  final VoidCallback? onTap;
  final double size;
  final String? tip;
  final int badge;
  final Widget? child;
  final Color? color;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      scale: .88,
      label: tip,
      dim: false,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Glassy(
            r: size / 2,
            child: SizedBox(width: size, height: size, child: Center(child: child ?? Icon(icon, size: size * .43, color: color ?? p.text))),
          ),
          if (badge > 0) PositionedDirectional(top: -3, end: -3, child: Count(badge)),
        ],
      ),
    );
  }
}

/// AFH's mark, up top on every root page, alive. Under it hangs a plate that says how things stand.
class Heart extends StatelessWidget {
  const Heart({super.key, required this.working, required this.waiting, this.onTap});
  final bool working;
  final int waiting;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final said = waiting > 0 ? (waiting == 1 ? t('1 waits for you') : t('{} wait for you', waiting)) : (working ? t('Working') : '');
    return Press(
      onTap: onTap,
      scale: .9,
      dim: false,
      label: said.isEmpty ? 'AFH' : said,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Glassy(
            r: 31,
            child: SizedBox(width: 62, height: 62, child: Center(child: AfhLogo(width: 40, intro: false, working: working, knock: waiting))),
          ),
          Transform.translate(
            offset: const Offset(0, -7),
            child: AnimatedScale(
              scale: said.isEmpty ? .4 : 1,
              duration: const Duration(milliseconds: 450),
              curve: spring,
              alignment: Alignment.topCenter,
              child: AnimatedOpacity(
                opacity: said.isEmpty ? 0 : 1,
                duration: med,
                child: AnimatedContainer(
                  duration: med,
                  padding: const EdgeInsets.fromLTRB(11, 4, 11, 4.5),
                  decoration: BoxDecoration(color: waiting > 0 ? p.accent : p.inv, borderRadius: BorderRadius.circular(99), boxShadow: p.lift),
                  child: Text(said.isEmpty ? ' ' : said, maxLines: 1, textScaler: TextScaler.noScaling, style: T.tiny.copyWith(fontSize: 11.5, fontWeight: FontWeight.w600, height: 1.25, color: waiting > 0 ? p.onAccent : p.onInv)),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// The small moving mark beside a word: thinking, loading, running. AFH has no other sign for it.
class Busy extends StatelessWidget {
  const Busy({super.key, this.size = 14, this.on = true});
  final double size;
  final bool on;
  @override
  Widget build(BuildContext context) => AfhLogo(width: size * 1.72, intro: false, working: on && !calmOf(context));
}

/// The same thing under its old name, so every "busy" in the app is the mark.
class Pulse extends Busy {
  const Pulse({super.key, super.size});
}

/// A page, or a part of one, that is still loading.
class Loading extends StatelessWidget {
  const Loading({super.key, this.text, this.pad = 44});
  final String? text;
  final double pad;
  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.symmetric(vertical: pad),
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const AfhLogo(width: 62, intro: false, working: true),
        if (text != null) ...[const SizedBox(height: 14), Text(text!, textAlign: TextAlign.center, style: T.sub.copyWith(color: context.p.text3))],
      ],
    ),
  );
}

/// Where something will be once it loads: a quiet block, without a motion of its own.
class Bone extends StatelessWidget {
  const Bone({super.key, this.w, this.h = 14, this.r = 8});
  final double? w;
  final double h, r;
  @override
  Widget build(BuildContext context) => Container(width: w, height: h, decoration: BoxDecoration(color: context.p.card, borderRadius: BorderRadius.circular(r)));
}

/// How far some work has come: a ring that fills, the number inside it.
class LiveRing extends StatelessWidget {
  const LiveRing(this.value, {super.key, this.size = 42, this.done = false, this.waits = false, this.child});
  final double? value; // null: no way to know how far
  final double size;
  final bool done, waits;
  final Widget? child;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final c = done ? p.good : (waits ? p.accent : p.text);
    return SizedBox(
      width: size,
      height: size,
      child: Stack(
        alignment: Alignment.center,
        children: [
          Ring(done ? 1 : (value ?? 0), size: size, stroke: 3.2, color: c),
          child ??
              (done
                  ? Icon(LucideIcons.check, size: size * .42, color: p.good)
                  : waits
                  ? Icon(LucideIcons.hand, size: size * .4, color: p.accent)
                  : value == null
                  ? Icon(LucideIcons.ellipsis, size: size * .4, color: p.text2)
                  : Text('${(value! * 100).round()}', textScaler: TextScaler.noScaling, style: T.tiny.copyWith(fontSize: 11, fontWeight: FontWeight.w600, color: p.text, fontFamily: 'Geist'))),
        ],
      ),
    );
  }
}

// ---- keys ----

/// A round icon button. Plain by default; `glass` gives it a soft disc.
class Ic extends StatelessWidget {
  const Ic(this.icon, {super.key, this.onTap, this.size = 40, this.icon_ = 20, this.color, this.fill, this.tip, this.border = false, this.badge = 0, this.glass = false});
  final IconData icon;
  final VoidCallback? onTap;
  final double size, icon_;
  final Color? color, fill;
  final String? tip;
  final bool border, glass;
  final int badge;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      scale: .86,
      label: tip,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Container(
            width: size,
            height: size,
            alignment: Alignment.center,
            decoration: BoxDecoration(color: fill ?? (glass ? p.card : null), shape: BoxShape.circle),
            child: Icon(icon, size: icon_, color: onTap == null ? p.text3 : color ?? p.text),
          ),
          if (badge > 0) PositionedDirectional(top: 2, end: 0, child: Count(badge)),
        ],
      ),
    );
  }
}

class Count extends StatelessWidget {
  const Count(this.n, {super.key, this.color, this.ring});
  final int n;
  final Color? color, ring;
  @override
  Widget build(BuildContext context) => Container(
    constraints: const BoxConstraints(minWidth: 18),
    height: 18,
    padding: const EdgeInsets.symmetric(horizontal: 5),
    alignment: Alignment.center,
    decoration: BoxDecoration(color: color ?? context.p.accent, borderRadius: BorderRadius.circular(9), boxShadow: ring == null ? null : [BoxShadow(color: ring!, spreadRadius: 2)]),
    child: Text('$n', textScaler: TextScaler.noScaling, style: T.tiny.copyWith(fontSize: 11, height: 1, color: context.p.onAccent, fontWeight: FontWeight.w700, fontFamily: 'Geist')),
  );
}

enum Kind { main, soft, ghost, danger }

/// The key. Ink when it is the main thing to do, soft beside it, bare when it is only a way out.
class Btn extends StatelessWidget {
  const Btn(this.label, {super.key, this.onTap, this.icon, this.kind = Kind.main, this.wide = true, this.busy = false, this.small = false, this.accent = false});
  final String label;
  final VoidCallback? onTap;
  final IconData? icon;
  final Kind kind;
  final bool wide, busy, small, accent;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final (bg, fg) = switch (kind) {
      Kind.main => accent ? (p.accent, p.onAccent) : (p.inv, p.onInv),
      Kind.soft => (p.soft, p.text),
      Kind.ghost => (Colors.transparent, p.text2),
      Kind.danger => (p.tint(p.bad), p.bad),
    };
    final off = onTap == null || busy;
    final h = small ? 42.0 : 54.0;
    return Press(
      onTap: off ? null : onTap,
      scale: .96,
      child: AnimatedOpacity(
        opacity: onTap == null && !busy ? .4 : 1,
        duration: quick,
        child: AnimatedContainer(
          duration: med,
          height: h,
          width: wide ? double.infinity : null,
          padding: EdgeInsets.symmetric(horizontal: small ? 16 : 22),
          alignment: Alignment.center,
          decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(h / 2)),
          child: Swap(
            child: busy
                ? Busy(key: const ValueKey('b'), size: small ? 13 : 15)
                : Row(
                    key: const ValueKey('l'),
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (icon != null) ...[Icon(icon, size: small ? 16 : 18, color: fg), SizedBox(width: small ? 7 : 9)],
                      Flexible(
                        child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.btn.copyWith(color: fg, fontSize: small ? 14 : 16, fontWeight: FontWeight.w600)),
                      ),
                    ],
                  ),
          ),
        ),
      ),
    );
  }
}

/// A chip: a choice, a filter, or a fact. Ink when it is the one chosen.
class Pill extends StatelessWidget {
  const Pill(this.label, {super.key, this.icon, this.lead, this.on = false, this.onTap, this.onLong, this.color, this.caret = false, this.close, this.dense = false, this.max = 180});
  final String label;
  final IconData? icon;
  final Widget? lead;
  final bool on, caret, dense;
  final VoidCallback? onTap, onLong, close;
  final Color? color;
  final double max;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final fg = color ?? (on ? p.onInv : p.text);
    final h = dense ? 28.0 : 38.0;
    final body = AnimatedContainer(
      duration: med,
      curve: Curves.easeOutCubic,
      height: h,
      padding: EdgeInsets.symmetric(horizontal: dense ? 10 : 15),
      decoration: BoxDecoration(color: color != null ? p.tint(color!) : (on ? p.inv : p.card), borderRadius: BorderRadius.circular(h / 2)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (lead != null) ...[lead!, const SizedBox(width: 7)],
          if (icon != null) ...[Icon(icon, size: dense ? 13 : 16, color: color ?? (on ? p.onInv : p.text2)), const SizedBox(width: 7)],
          ConstrainedBox(
            constraints: BoxConstraints(maxWidth: max),
            child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: fg, fontSize: dense ? 12 : 13.5, fontWeight: FontWeight.w600)),
          ),
          if (caret) ...[const SizedBox(width: 4), Icon(LucideIcons.chevronDown, size: 13, color: on ? p.onInv : p.text3)],
          if (close != null)
            Press(
              onTap: close,
              child: Padding(
                padding: const EdgeInsetsDirectional.only(start: 6),
                child: Icon(LucideIcons.x, size: 14, color: fg),
              ),
            ),
        ],
      ),
    );
    return onTap == null && onLong == null ? body : Press(onTap: onTap, onLong: onLong, scale: .94, child: body);
  }
}

/// A soft card.
class Panel extends StatelessWidget {
  const Panel({super.key, required this.child, this.pad = const EdgeInsets.all(16), this.onTap, this.onLong, this.color, this.border, this.r = 26});
  final Widget child;
  final EdgeInsetsGeometry pad;
  final VoidCallback? onTap, onLong;
  final Color? color, border;
  final double r;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final c = Container(
      width: double.infinity,
      padding: pad,
      decoration: BoxDecoration(color: color ?? p.card, borderRadius: BorderRadius.circular(r), border: border == null ? null : Border.all(color: border!, width: 2)),
      child: child,
    );
    return onTap == null && onLong == null ? c : Press(onTap: onTap, onLong: onLong, scale: .975, dim: false, child: c);
  }
}

/// Rows in one card, a small heading over it and a note under it.
class Group extends StatelessWidget {
  const Group({super.key, required this.children, this.title, this.note, this.trailing});
  final List<Widget> children;
  final String? title, note;
  final Widget? trailing;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (title != null) Head(title!, trailing: trailing),
        Container(
          clipBehavior: Clip.antiAlias,
          padding: const EdgeInsets.symmetric(vertical: 4),
          decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(26)),
          child: Column(
            children: [
              for (final (i, c) in children.indexed) ...[
                if (i > 0) Container(height: 1, margin: const EdgeInsetsDirectional.only(start: 68, end: 16), color: p.line),
                c,
              ],
            ],
          ),
        ),
        if (note != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 9, 14, 0),
            child: Text(note!, style: T.small.copyWith(color: p.text3, height: 1.5)),
          ),
      ],
    );
  }
}

/// The small name over a part of a page.
class Head extends StatelessWidget {
  const Head(this.text, {super.key, this.trailing, this.top = 26, this.count});
  final String text;
  final Widget? trailing;
  final double top;
  final int? count;
  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsetsDirectional.fromSTEB(6, top, 6, 10),
    child: Row(
      children: [
        Flexible(child: Text(text, maxLines: 1, overflow: TextOverflow.ellipsis, style: Z.sec.copyWith(color: context.p.text3))),
        if (count != null) ...[const SizedBox(width: 7), Text('$count', style: Z.sec.copyWith(color: context.p.text3.withValues(alpha: .7), fontFamily: 'Geist'))],
        const Spacer(),
        ?trailing,
      ],
    ),
  );
}

/// One row: a soft square with an icon, words, something at the end.
class Tile extends StatelessWidget {
  const Tile(this.title, {super.key, this.sub, this.icon, this.lead, this.trail, this.onTap, this.onLong, this.value, this.arrow = false, this.danger = false, this.subMax = 2, this.color, this.titleMax = 1, this.inset = 14});
  final String title;
  final double inset;
  final String? sub, value;
  final IconData? icon;
  final Widget? lead, trail;
  final VoidCallback? onTap, onLong;
  final bool arrow, danger;
  final int subMax, titleMax;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final fg = danger ? p.bad : p.text;
    final row = Padding(
      padding: EdgeInsets.symmetric(horizontal: inset, vertical: 10),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 42),
        child: Row(
          children: [
            if (lead != null) ...[lead!, const SizedBox(width: 13)],
            if (icon != null) ...[Square(icon, color: danger ? p.bad : color), const SizedBox(width: 13)],
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title, maxLines: titleMax, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: fg, fontWeight: FontWeight.w600)),
                  if (sub != null && sub!.isNotEmpty) ...[
                    const SizedBox(height: 2),
                    Text(sub!, maxLines: subMax, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3, fontSize: 12.5)),
                  ],
                ],
              ),
            ),
            if (value != null) ...[
              const SizedBox(width: 12),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 150),
                child: Text(value!, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3)),
              ),
            ],
            if (trail != null) ...[const SizedBox(width: 10), trail!],
            if (arrow) ...[const SizedBox(width: 6), Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 17, color: p.text3.withValues(alpha: .7))],
          ],
        ),
      ),
    );
    if (onTap == null && onLong == null) return row;
    return Press(onTap: onTap, onLong: onLong, scale: .98, child: row);
  }
}

class Toggle extends StatelessWidget {
  const Toggle(this.value, {super.key, this.onChanged});
  final bool value;
  final ValueChanged<bool>? onChanged;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Semantics(
      toggled: value,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: onChanged == null
            ? null
            : () {
                Tap.light();
                Snd.tap();
                onChanged!(!value);
              },
        child: AnimatedContainer(
          duration: med,
          curve: Curves.easeOutCubic,
          width: 48,
          height: 28,
          padding: const EdgeInsets.all(3),
          decoration: BoxDecoration(color: value ? p.inv : p.soft, borderRadius: BorderRadius.circular(14)),
          child: AnimatedAlign(
            duration: const Duration(milliseconds: 450),
            curve: spring,
            alignment: value ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
            child: Container(
              width: 22,
              height: 22,
              decoration: BoxDecoration(color: value ? p.onInv : Colors.white, shape: BoxShape.circle, boxShadow: const [BoxShadow(color: Color(0x4D000000), blurRadius: 3, offset: Offset(0, 1))]),
            ),
          ),
        ),
      ),
    );
  }
}

/// A row that switches something on and off.
class ToggleTile extends StatelessWidget {
  const ToggleTile(this.title, this.value, this.onChanged, {super.key, this.sub, this.icon});
  final String title;
  final String? sub;
  final IconData? icon;
  final bool value;
  final ValueChanged<bool> onChanged;
  @override
  Widget build(BuildContext context) => Tile(title, sub: sub, subMax: 4, icon: icon, trail: Toggle(value, onChanged: onChanged), onTap: () => onChanged(!value));
}

/// Two to four choices side by side; an ink thumb slides to the chosen one.
class Seg extends StatelessWidget {
  const Seg(this.labels, this.at, this.onPick, {super.key, this.icons, this.height = 36, this.badges, this.glass = false});
  final List<String> labels;
  final int at;
  final ValueChanged<int> onPick;
  final List<IconData>? icons;
  final List<int>? badges;
  final double height;

  /// Floats over what scrolls under it.
  final bool glass;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final n = labels.length;
    final body = Padding(
      padding: const EdgeInsets.all(4),
      child: SizedBox(
        height: height,
        child: Stack(
          children: [
            AnimatedAlign(
              duration: const Duration(milliseconds: 460),
              curve: spring,
              alignment: AlignmentDirectional(n == 1 ? 0 : -1 + 2 * at / (n - 1), 0),
              child: FractionallySizedBox(
                widthFactor: 1 / n,
                heightFactor: 1,
                child: DecoratedBox(decoration: BoxDecoration(color: p.inv, borderRadius: BorderRadius.circular(height / 2))),
              ),
            ),
            Row(
              children: [
                for (var i = 0; i < n; i++)
                  Expanded(
                    child: GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onTap: () {
                        if (i != at) {
                          Tap.tick();
                          Snd.tap();
                        }
                        onPick(i);
                      },
                      child: Center(
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            if (icons != null) ...[Icon(icons![i], size: 15, color: i == at ? p.onInv : p.text2), const SizedBox(width: 6)],
                            Flexible(
                              child: AnimatedDefaultTextStyle(
                                duration: quick,
                                style: T.label.copyWith(color: i == at ? p.onInv : p.text2, fontSize: 13.5, fontWeight: FontWeight.w600),
                                child: Text(labels[i], maxLines: 1, overflow: TextOverflow.ellipsis),
                              ),
                            ),
                            if (badges != null && badges![i] > 0) ...[const SizedBox(width: 6), Text('${badges![i]}', style: T.tiny.copyWith(color: (i == at ? p.onInv : p.text2).withValues(alpha: .6), fontFamily: 'Geist'))],
                          ],
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
    return glass ? Glassy(r: height / 2 + 4, shadow: false, child: body) : DecoratedBox(decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(height / 2 + 4)), child: body);
  }
}

class Field extends StatelessWidget {
  const Field(this.c, {super.key, this.hint, this.label, this.icon, this.lines = 1, this.maxLines, this.type, this.secret = false, this.trail, this.onDone, this.onChanged, this.formats, this.focus, this.auto = false, this.code = false, this.hints});
  final TextEditingController c;
  final String? hint, label;
  final IconData? icon;
  final int lines;
  final int? maxLines;
  final TextInputType? type;
  final bool secret, auto, code;
  final Widget? trail;
  final VoidCallback? onDone;
  final ValueChanged<String>? onChanged;
  final List<TextInputFormatter>? formats;
  final FocusNode? focus;
  final Iterable<String>? hints;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final style = code ? T.code.copyWith(color: p.text, fontSize: 14) : T.body.copyWith(color: p.text, height: 1.4);
    final one = lines == 1 && (maxLines ?? 1) == 1;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (label != null)
          Padding(
            padding: const EdgeInsetsDirectional.only(start: 6, bottom: 8),
            child: Text(label!, style: Z.sec.copyWith(color: p.text3)),
          ),
        Container(
          constraints: const BoxConstraints(minHeight: 52),
          padding: const EdgeInsetsDirectional.only(start: 17, end: 6),
          decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(one ? 26 : 22)),
          child: Row(
            children: [
              if (icon != null) ...[Icon(icon, size: 18, color: p.text3), const SizedBox(width: 10)],
              Expanded(
                child: ListenableBuilder(
                  listenable: c,
                  builder: (context, _) => TextField(
                  controller: c,
                  focusNode: focus,
                  textDirection: secret || code || type != null ? null : writeDir(c.text),
                  autofocus: auto,
                  obscureText: secret,
                  minLines: lines,
                  maxLines: secret ? 1 : (maxLines ?? lines),
                  keyboardType: type,
                  autofillHints: hints,
                  autocorrect: !secret && !code && type == null,
                  enableSuggestions: !secret && !code,
                  inputFormatters: formats,
                  onChanged: onChanged,
                  onSubmitted: onDone == null ? null : (_) => onDone!(),
                  textInputAction: icon == LucideIcons.search ? TextInputAction.search : (onDone != null && lines == 1 ? TextInputAction.done : null),
                  style: style,
                  decoration: InputDecoration(isDense: true, border: InputBorder.none, contentPadding: const EdgeInsets.symmetric(vertical: 15), hintText: hint, hintStyle: style.copyWith(color: p.text3)),
                ),
                ),
              ),
              ?trail,
            ],
          ),
        ),
      ],
    );
  }
}

/// Nothing here yet: the mark at rest, a line, and one thing to do about it.
class Empty extends StatelessWidget {
  const Empty(this.icon, this.title, this.text, {super.key, this.action, this.onTap});
  final IconData icon;
  final String title, text;
  final String? action;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 40),
      child: Column(
        children: [
          Rise(
            0,
            child: Container(
              width: 64,
              height: 64,
              decoration: BoxDecoration(color: p.card, shape: BoxShape.circle),
              child: Icon(icon, size: 26, color: p.text2),
            ),
          ),
          const SizedBox(height: 18),
          Rise(1, child: Text(title, textAlign: TextAlign.center, style: T.h1.copyWith(color: p.text, fontWeight: FontWeight.w700))),
          if (text.isNotEmpty) ...[
            const SizedBox(height: 6),
            Rise(2, child: Text(text, textAlign: TextAlign.center, style: T.sub.copyWith(color: p.text2, height: 1.6))),
          ],
          if (action != null) ...[
            const SizedBox(height: 22),
            Rise(3, child: Btn(action!, onTap: onTap, wide: false)),
          ],
        ],
      ),
    );
  }
}

/// A note in the flow of a page: a line of colour beside the words, as a command is shown in a card that asks.
class Note extends StatelessWidget {
  const Note(this.text, {super.key, this.icon = LucideIcons.info, this.color, this.action, this.onTap});
  final String text;
  final IconData icon;
  final Color? color;
  final String? action;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final c = color ?? p.text3;
    return Container(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
      decoration: BoxDecoration(color: color == null ? p.card : p.tint(c), borderRadius: BorderRadius.circular(20)),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Icon(icon, size: 17, color: c),
          ),
          const SizedBox(width: 11),
          Expanded(child: Text(text, style: T.sub.copyWith(color: p.text, height: 1.55))),
          if (action != null)
            Press(
              onTap: onTap,
              child: Padding(
                padding: const EdgeInsetsDirectional.only(start: 12),
                child: Text(action!, style: T.label.copyWith(color: p.text, fontWeight: FontWeight.w700)),
              ),
            ),
        ],
      ),
    );
  }
}

// ---- pages ----

/// A page you went into. Nothing is a bar: a round key to go back and the page's keys float over the content, the
/// name sits between them, and what scrolls fades out under them.
class AppPage extends StatefulWidget {
  const AppPage({super.key, required this.title, required this.slivers, this.actions = const [], this.back = true, this.onRefresh, this.bottom = 40, this.sub, this.lead, this.footer, this.controller, this.under, this.underHeight = 0});
  final String title;
  final String? sub;
  final List<Widget> slivers, actions;
  final bool back;
  final Future<void> Function()? onRefresh;
  final double bottom;
  final Widget? lead, footer;
  final ScrollController? controller;

  /// Something that floats under the name and stays (a row of choices).
  final Widget? under;
  final double underHeight;

  @override
  State<AppPage> createState() => _PageState();
}

class _PageState extends State<AppPage> {
  late final ScrollController _c = widget.controller ?? ScrollController();

  @override
  void dispose() {
    if (widget.controller == null) _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final mq = MediaQuery.paddingOf(context);
    final sub = widget.sub;
    final line = sub != null && sub.length <= 34; // short: under the name; longer: a paragraph on the page
    final top = mq.top + topKeys + widget.underHeight;
    Widget list = CustomScrollView(
      controller: _c,
      physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      slivers: [
        SliverToBoxAdapter(child: SizedBox(height: top + 14)),
        if (sub != null && !line)
          SliverToBoxAdapter(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(gutter + 6, 0, gutter + 6, 14),
              child: Text(sub, style: T.sub.copyWith(color: p.text2, fontSize: 14.5, height: 1.6)),
            ),
          ),
        ...widget.slivers,
        SliverToBoxAdapter(child: SizedBox(height: widget.bottom + mq.bottom)),
      ],
    );
    if (widget.onRefresh != null) {
      list = RefreshIndicator(onRefresh: widget.onRefresh!, color: p.text, backgroundColor: p.raised, edgeOffset: top, child: list);
    }
    final canBack = widget.back && Navigator.of(context).canPop();
    return Scaffold(
      backgroundColor: p.bg,
      body: Stack(
        children: [
          list,
          TopFade(height: top + 12),
          PositionedDirectional(
            top: mq.top + 6,
            start: 14,
            end: 14,
            child: TopKeys(
              title: widget.title,
              sub: line ? sub : null,
              lead: widget.lead ?? (canBack ? const BackBtn() : null),
              actions: widget.actions,
            ),
          ),
          if (widget.under != null) PositionedDirectional(top: mq.top + topKeys + 2, start: gutter, end: gutter, child: widget.under!),
          if (widget.footer != null) Positioned(left: 0, right: 0, bottom: 0, child: widget.footer!),
        ],
      ),
    );
  }
}

/// What scrolls goes out of sight under the keys that float at the top.
class TopFade extends StatelessWidget {
  const TopFade({super.key, required this.height});
  final double height;
  @override
  Widget build(BuildContext context) {
    final bg = context.p.bg;
    return Positioned(
      top: 0,
      left: 0,
      right: 0,
      height: height,
      child: IgnorePointer(
        child: DecoratedBox(
          decoration: BoxDecoration(
            gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [bg, bg.withValues(alpha: .94), bg.withValues(alpha: 0)], stops: const [0, .72, 1]),
          ),
        ),
      ),
    );
  }
}

/// The same at the bottom, under the box and the pill.
class BottomFade extends StatelessWidget {
  const BottomFade({super.key, required this.height});
  final double height;
  @override
  Widget build(BuildContext context) {
    final bg = context.p.bg;
    return Positioned(
      left: 0,
      right: 0,
      bottom: 0,
      height: height,
      child: IgnorePointer(
        child: DecoratedBox(
          decoration: BoxDecoration(
            gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [bg.withValues(alpha: 0), bg.withValues(alpha: .96), bg], stops: const [0, .42, 1]),
          ),
        ),
      ),
    );
  }
}

/// The row that floats at the top of a page: a key, the name, the page's own keys.
class TopKeys extends StatelessWidget {
  const TopKeys({super.key, required this.title, this.sub, this.lead, this.actions = const [], this.subLead, this.onTitle});
  final String title;
  final String? sub;
  final Widget? lead, subLead;
  final List<Widget> actions;
  final VoidCallback? onTitle;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final keys = [for (final a in actions) glassAction(context, a)];
    // the name stays in the middle whatever stands on either side
    final side = math.max(lead == null ? 0.0 : 46.0, keys.length * 46.0 + math.max(0, keys.length - 1) * 8.0);
    final name = Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, textAlign: TextAlign.center, style: T.h2.copyWith(color: p.text, fontSize: 16.5, fontWeight: FontWeight.w700, height: 1.3)),
        if (sub != null && sub!.isNotEmpty)
          Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (subLead != null) ...[subLead!, const SizedBox(width: 6)],
              Flexible(child: Text(sub!, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3, fontSize: 12))),
            ],
          ),
      ],
    );
    return SizedBox(
      height: 46,
      child: Stack(
        alignment: Alignment.center,
        children: [
          Padding(
            padding: EdgeInsets.symmetric(horizontal: side + 10),
            child: onTitle == null ? name : Press(onTap: onTitle, child: name),
          ),
          if (lead != null) PositionedDirectional(start: 0, child: lead!),
          if (keys.isNotEmpty)
            PositionedDirectional(
              end: 0,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  for (final (i, k) in keys.indexed) ...[if (i > 0) const SizedBox(width: 8), k],
                ],
              ),
            ),
        ],
      ),
    );
  }
}

/// A page's action as the round key every page uses (a plain icon button becomes one; anything else passes).
Widget glassAction(BuildContext context, Widget a) {
  if (a is! Ic || a.fill != null) return a;
  return RoundKey(a.icon, onTap: a.onTap, tip: a.tip, badge: a.badge, color: a.color == context.p.text2 ? null : a.color);
}

class BackBtn extends StatelessWidget {
  const BackBtn({super.key, this.icon});
  final IconData? icon;
  @override
  Widget build(BuildContext context) => RoundKey(
    icon ?? (Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronRight : LucideIcons.chevronLeft),
    tip: t('Back'),
    onTap: () => Navigator.of(context).maybePop(),
  );
}

/// Padding for a page's content.
SliverPadding pad(List<Widget> children, {bool rise = true}) => SliverPadding(
  padding: const EdgeInsets.symmetric(horizontal: gutter),
  sliver: SliverList.list(children: [for (final (i, c) in children.indexed) rise ? Rise(i, child: c) : c]),
);

// ---- over the page ----

/// A sheet rises from the bottom on a spring, on the ground's own colour.
Future<R?> sheet<R>(BuildContext context, Widget Function(BuildContext) builder, {bool full = false, String? title, Widget? trail}) {
  Tap.light();
  Snd.open();
  return showModalBottomSheet<R>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: Colors.transparent,
    barrierColor: Theme.of(context).brightness == Brightness.dark ? const Color(0x8F000000) : const Color(0x5714100A),
    sheetAnimationStyle: const AnimationStyle(duration: Duration(milliseconds: 520), reverseDuration: Duration(milliseconds: 240), curve: Spring(.82, 9)),
    builder: (c) {
      final p = c.p;
      final kb = MediaQuery.viewInsetsOf(c).bottom;
      return Padding(
        padding: EdgeInsets.only(bottom: kb),
        child: Container(
          height: full ? MediaQuery.sizeOf(c).height * .93 - kb : null,
          constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(c).height * .93 - kb),
          decoration: BoxDecoration(
            color: p.raised,
            borderRadius: const BorderRadius.vertical(top: Radius.circular(32)),
            boxShadow: const [BoxShadow(color: Color(0x59000000), blurRadius: 60, offset: Offset(0, -20))],
          ),
          clipBehavior: Clip.antiAlias,
          child: Material(
            color: Colors.transparent,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Center(
                  child: Container(margin: const EdgeInsets.only(top: 12, bottom: 10), width: 38, height: 5, decoration: BoxDecoration(color: p.fill2, borderRadius: BorderRadius.circular(3))),
                ),
                if (title != null)
                  Padding(
                    padding: const EdgeInsetsDirectional.fromSTEB(gutter + 4, 4, 12, 12),
                    child: Row(
                      children: [
                        Expanded(child: Text(title, style: T.h1.copyWith(color: p.text, fontSize: 22, fontWeight: FontWeight.w700))),
                        ?trail,
                      ],
                    ),
                  ),
                full ? Expanded(child: builder(c)) : Flexible(child: builder(c)),
              ],
            ),
          ),
        ),
      );
    },
  );
}

class Act {
  const Act(this.label, this.icon, this.run, {this.danger = false, this.sub, this.on = false});
  final String label;
  final String? sub;
  final IconData icon;
  final FutureOr<void> Function() run;
  final bool danger, on;
}

/// A list of things to do with something.
Future<void> actions(BuildContext context, List<Act?> acts, {String? title}) async {
  final picked = await sheet<Act>(
    context,
    title: title,
    (c) => ListView(
      shrinkWrap: true,
      padding: EdgeInsets.fromLTRB(gutter - 8, 0, gutter - 8, 12 + MediaQuery.paddingOf(c).bottom),
      children: [
        for (final a in acts)
          if (a == null)
            const SizedBox(height: 10)
          else
            Tile(
              a.label,
              sub: a.sub,
              icon: a.icon,
              danger: a.danger,
              trail: a.on ? Container(width: 22, height: 22, decoration: BoxDecoration(color: c.p.inv, shape: BoxShape.circle), child: Icon(LucideIcons.check, size: 14, color: c.p.onInv)) : null,
              onTap: () => Navigator.pop(c, a),
            ),
      ],
    ),
  );
  await picked?.run();
}

Future<bool> confirm(BuildContext context, String title, String text, String action, {bool danger = false}) async =>
    await sheet<bool>(
      context,
      title: title,
      (c) => Padding(
        padding: EdgeInsets.fromLTRB(gutter + 4, 0, gutter + 4, 16 + MediaQuery.paddingOf(c).bottom),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Flexible(
              child: SingleChildScrollView(child: Text(text, style: T.body.copyWith(color: c.p.text2, fontSize: 15.5, height: 1.6))),
            ),
            const SizedBox(height: 22),
            Row(
              children: [
                Expanded(child: Btn(t('Cancel'), kind: Kind.soft, onTap: () => Navigator.pop(c, false))),
                const SizedBox(width: 8),
                Expanded(
                  child: Btn(action, kind: danger ? Kind.danger : Kind.main, onTap: () => Navigator.pop(c, true)),
                ),
              ],
            ),
          ],
        ),
      ),
    ) ==
    true;

Future<String?> askText(BuildContext context, String title, {String value = '', String hint = '', String? action, int lines = 1}) {
  final c = TextEditingController(text: value)..selection = TextSelection(baseOffset: 0, extentOffset: value.length);
  return sheet<String>(
    context,
    title: title,
    (x) => Padding(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(x).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Field(c, hint: hint, auto: true, lines: lines, maxLines: lines == 1 ? 1 : 8, onDone: lines == 1 ? () => Navigator.pop(x, c.text.trim()) : null),
          const SizedBox(height: 12),
          Btn(action ?? t('Save'), onTap: () => Navigator.pop(x, c.text.trim())),
        ],
      ),
    ),
  );
}

OverlayEntry? _toast;

/// A short word that drops in at the top: an ink pill.
void toast(BuildContext context, String text, {IconData? icon, bool bad = false, String? action, VoidCallback? onTap}) {
  _toast?.remove();
  final overlay = Overlay.of(context, rootOverlay: true);
  final pal = context.p;
  late final OverlayEntry e;
  e = OverlayEntry(
    builder: (c) => _Toast(
      pal: pal,
      text: text,
      icon: icon ?? (bad ? LucideIcons.circleAlert : LucideIcons.check),
      bad: bad,
      action: action,
      onTap: onTap,
      gone: () {
        if (_toast == e) _toast = null;
        if (e.mounted) e.remove();
      },
    ),
  );
  _toast = e;
  overlay.insert(e);
  if (bad) {
    Tap.mid();
    Snd.no();
  }
}

class _Toast extends StatefulWidget {
  const _Toast({required this.pal, required this.text, required this.icon, required this.bad, required this.gone, this.action, this.onTap});
  final Pal pal;
  final String text;
  final IconData icon;
  final bool bad;
  final String? action;
  final VoidCallback? onTap;
  final VoidCallback gone;
  @override
  State<_Toast> createState() => _ToastState();
}

class _ToastState extends State<_Toast> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 520), reverseDuration: const Duration(milliseconds: 200))..forward();
  Timer? _t;
  @override
  void initState() {
    super.initState();
    _t = Timer(Duration(milliseconds: widget.action != null ? 4600 : (widget.bad ? 4200 : 2300)), _out);
  }

  Future<void> _out() async {
    if (!mounted) return;
    await _c.reverse();
    widget.gone();
  }

  @override
  void dispose() {
    _t?.cancel();
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.pal;
    return Positioned(
      top: MediaQuery.paddingOf(context).top + 10,
      left: 16,
      right: 16,
      child: AnimatedBuilder(
        animation: _c,
        builder: (_, child) {
          final v = _c.status == AnimationStatus.reverse ? Curves.easeIn.transform(_c.value) : spring.transform(_c.value);
          return Opacity(
            opacity: _c.value.clamp(0, 1),
            child: Transform.translate(offset: Offset(0, -34 * (1 - v)), child: child),
          );
        },
        child: Center(
          child: GestureDetector(
            onVerticalDragEnd: (_) => _out(),
            onTap: _out,
            child: Material(
              color: Colors.transparent,
              child: Container(
                constraints: const BoxConstraints(maxWidth: 420),
                padding: const EdgeInsetsDirectional.fromSTEB(14, 10, 17, 10.5),
                decoration: BoxDecoration(color: p.inv, borderRadius: BorderRadius.circular(26), boxShadow: const [BoxShadow(color: Color(0x47000000), blurRadius: 26, offset: Offset(0, 10))]),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(widget.icon, size: 17, color: widget.bad ? p.bad : p.onInv),
                    const SizedBox(width: 9),
                    Flexible(
                      child: Text(widget.text, maxLines: 4, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.onInv, fontSize: 13.5, fontWeight: FontWeight.w600)),
                    ),
                    if (widget.action != null)
                      Press(
                        onTap: () {
                          widget.onTap?.call();
                          _out();
                        },
                        child: Container(
                          margin: const EdgeInsetsDirectional.only(start: 12),
                          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                          decoration: BoxDecoration(color: p.onInv.withValues(alpha: .12), borderRadius: BorderRadius.circular(12)),
                          child: Text(widget.action!, style: T.label.copyWith(color: p.onInv, fontSize: 13, fontWeight: FontWeight.w700)),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

void copyText(BuildContext context, String text, [String? said]) {
  Clipboard.setData(ClipboardData(text: text));
  toast(context, said ?? t('Copied'), icon: LucideIcons.copy);
}

/// Frosted glass with square-ish corners of its own (kept for the few places that pass a BorderRadius).
class Glass extends StatelessWidget {
  const Glass({super.key, required this.child, required this.r, this.alpha});
  final Widget child;
  final BorderRadius r;
  final double? alpha;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return ClipRRect(
      borderRadius: r,
      child: BackdropFilter(
        filter: ImageFilter.blur(sigmaX: 18, sigmaY: 18),
        child: DecoratedBox(
          decoration: BoxDecoration(color: alpha == null ? p.glass : p.glass.withValues(alpha: alpha), borderRadius: r, border: Border.all(color: p.rim)),
          child: child,
        ),
      ),
    );
  }
}

/// A dot that says how something is doing.
class Dot extends StatelessWidget {
  const Dot(this.color, {super.key, this.size = 7});
  final Color color;
  final double size;
  @override
  Widget build(BuildContext context) => AnimatedContainer(duration: med, width: size, height: size, decoration: BoxDecoration(color: color, shape: BoxShape.circle));
}

/// The soft square a row starts with.
class Square extends StatelessWidget {
  const Square(this.icon, {super.key, this.color, this.size = 40, this.child, this.ink = false});
  final IconData? icon;
  final Color? color;
  final bool ink;
  final double size;
  final Widget? child;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(color: color == null ? p.card : p.tint(color!), borderRadius: BorderRadius.circular(size * .35)),
      child: child ?? Icon(icon, size: size * .46, color: color ?? (ink ? p.text : p.text2)),
    );
  }
}

/// Swipe a row for its actions: start side keeps, end side removes.
class SwipeRow extends StatelessWidget {
  const SwipeRow({super.key, required this.id, required this.child, this.onStart, this.onEnd, this.startIcon = LucideIcons.pin, this.endIcon = LucideIcons.archive, this.startLabel = '', this.endLabel = '', this.endBad = false});
  final String id;
  final Widget child;
  final FutureOr<bool> Function()? onStart, onEnd; // true: the row leaves the list
  final IconData startIcon, endIcon;
  final String startLabel, endLabel;
  final bool endBad;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    Widget back(AlignmentDirectional a, IconData i, String l, Color c) => Container(
      alignment: a,
      padding: const EdgeInsets.symmetric(horizontal: 24),
      decoration: BoxDecoration(color: p.tint(c), borderRadius: BorderRadius.circular(20)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [Icon(i, size: 19, color: c), const SizedBox(width: 8), Text(l, style: T.label.copyWith(color: c, fontWeight: FontWeight.w600))],
      ),
    );
    return Dismissible(
      key: ValueKey(id),
      direction: onStart == null ? (onEnd == null ? DismissDirection.none : DismissDirection.endToStart) : (onEnd == null ? DismissDirection.startToEnd : DismissDirection.horizontal),
      background: back(AlignmentDirectional.centerStart, startIcon, startLabel, p.text),
      secondaryBackground: back(AlignmentDirectional.centerEnd, endIcon, endLabel, endBad ? p.bad : p.warn),
      dismissThresholds: const {DismissDirection.startToEnd: .28, DismissDirection.endToStart: .34},
      onUpdate: (d) {
        if (d.reached && !d.previousReached) Tap.mid();
      },
      confirmDismiss: (d) async => d == DismissDirection.startToEnd ? await onStart!() : await onEnd!(),
      child: child,
    );
  }
}

/// A row that stands on the page itself, not in a card: a soft square, two lines, a time.
class FreeRow extends StatelessWidget {
  const FreeRow(this.title, {super.key, this.sub, this.lead, this.icon, this.end, this.trail, this.onTap, this.onLong, this.subWidget});
  final String title;
  final String? sub, end;
  final Widget? lead, trail, subWidget;
  final IconData? icon;
  final VoidCallback? onTap, onLong;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      onLong: onLong,
      scale: .98,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 10),
        child: Row(
          children: [
            lead ?? Square(icon),
            const SizedBox(width: 13),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                  if (subWidget != null) ...[const SizedBox(height: 2), subWidget!] else if (sub != null && sub!.isNotEmpty) ...[
                    const SizedBox(height: 2),
                    Text(sub!, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3, fontSize: 12.5)),
                  ],
                ],
              ),
            ),
            if (end != null) ...[const SizedBox(width: 10), Text(end!, style: T.tiny.copyWith(color: p.text3, fontSize: 12))],
            if (trail != null) ...[const SizedBox(width: 8), trail!],
          ],
        ),
      ),
    );
  }
}

/// +84 −12, always left to right.
class PlusMinus extends StatelessWidget {
  const PlusMinus(this.add, this.del, {super.key, this.size = 12});
  final int add, del;
  final double size;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final s = T.code.copyWith(fontSize: size, height: 1.2, fontWeight: FontWeight.w500);
    return Directionality(
      textDirection: TextDirection.ltr,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text('+$add', style: s.copyWith(color: p.good)),
          const SizedBox(width: 6),
          Text('−$del', style: s.copyWith(color: p.bad)),
        ],
      ),
    );
  }
}
