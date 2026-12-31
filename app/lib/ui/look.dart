// The look: AFH One, the one language of the phone app, the Windows app and the website.
// 1. Glass cards: a fill, a hairline, a line of light on the top edge (GlassBox).
// 2. The key: the main action is an ink/white pill, never the accent.
// 3. The accent (the user's own) only says "this needs you" or "this is selected".
// 4. The strand: the logo's three colours, only where something is alive.
// 5. One face: IBM Plex Sans Arabic + Geist, Geist Mono for code and clocks.
import 'dart:ui';

import 'package:flutter/cupertino.dart' show CupertinoPageTransitionsBuilder;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../core/l10n.dart';
import '../core/store.dart';

const strand1 = Color(0xFFFFB11F), strand2 = Color(0xFFFF5F5A), strand3 = Color(0xFFFF3D8A); // amber, coral, pink: the logo's order
const strands = [strand1, strand2, strand3];

const accents = <String, (String, Color, Color)>{
  // id: (name, on dark, on light)
  'ember': ('Ember', Color(0xFFFF6A45), Color(0xFFE8482A)),
  'blue': ('Blue', Color(0xFF6C9BFF), Color(0xFF2F6BEA)),
  'violet': ('Violet', Color(0xFFA78BFA), Color(0xFF7047EB)),
  'mint': ('Mint', Color(0xFF3ED3A0), Color(0xFF0B8F66)),
  'rose': ('Rose', Color(0xFFFF6FA0), Color(0xFFD92F6A)),
  'amber': ('Amber', Color(0xFFF5B642), Color(0xFFB97800)),
  'mono': ('Mono', Color(0xFFEDEDF0), Color(0xFF1A1A1D)),
};

@immutable
class Pal {
  const Pal({
    required this.dark,
    required this.bg,
    required this.surface,
    required this.raised,
    required this.fill,
    required this.fill2,
    required this.line,
    required this.text,
    required this.text2,
    required this.text3,
    required this.accent,
    required this.good,
    required this.warn,
    required this.bad,
  });
  final bool dark;
  final Color bg, surface, raised, fill, fill2, line, text, text2, text3, accent, good, warn, bad;
  Color get inv => text;

  /// A stronger hairline, and the line of light on a card's top edge.
  Color get line2 => dark ? const Color(0x24FFFFFF) : const Color(0x290A0A0C);
  Color get hi => dark ? const Color(0x1FFFFFFF) : const Color(0xFFFFFFFF);

  /// A soft card: one step off whatever it lies on (the page, a sheet, another card), so it needs no outline.
  Color get card => dark ? const Color(0x12FFFFFF) : const Color(0x0D0A0A0C);

  /// Softer than a key and a step off a card: a quiet button, the track of a switch, the square behind an icon.
  Color get soft => dark ? const Color(0x1FFFFFFF) : const Color(0x170A0A0C);

  /// The same palette around another accent (a place with a colour of its own, like the agent's).
  Pal withAccent(Color a) =>
      Pal(dark: dark, bg: bg, surface: surface, raised: raised, fill: fill, fill2: fill2, line: line, text: text, text2: text2, text3: text3, accent: a, good: good, warn: warn, bad: bad);

  /// The same palette for words that sit on a colour of their own (a message bubble in a colour the user gave).
  Pal on(Color c) {
    final ink = c.computeLuminance() > .42 ? const Color(0xFF14130F) : const Color(0xFFFFFFFF);
    return Pal(dark: dark, bg: bg, surface: surface, raised: raised, fill: ink.withValues(alpha: .12), fill2: ink.withValues(alpha: .18), line: ink.withValues(alpha: .16),
        text: ink, text2: ink.withValues(alpha: .78), text3: ink.withValues(alpha: .6), accent: ink, good: good, warn: warn, bad: bad);
  }

  Color get onInv => dark ? const Color(0xFF141416) : const Color(0xFFF7F5F0);
  Color get onAccent => accent.computeLuminance() > .45 ? const Color(0xFF141416) : const Color(0xFFFFFFFF);
  Color get code => dark ? Color.lerp(bg, surface, .75)! : const Color(0xFFFAFAF8);
  Color tint(Color c) => c.withValues(alpha: dark ? .14 : .1);

  static Pal of(BuildContext c) => c.dependOnInheritedWidgetOfExactType<_Look>()!.pal;

  static Pal pick() {
    final s = Settings.i;
    final dark = switch (s.themeMode) {
      'dark' => true,
      'light' => false,
      _ => PlatformDispatcher.instance.platformBrightness == Brightness.dark,
    };
    final a = accents[s.accent] ?? accents['ember']!;
    if (!dark) {
      return Pal(
        dark: false,
        // AFH Next: a warm paper ground, white for what is raised off it, ink for what you press
        bg: const Color(0xFFF4F2ED),
        surface: const Color(0xFFFFFFFF),
        raised: const Color(0xFFFFFFFF),
        fill: const Color(0xFFECE9E2),
        fill2: const Color(0xFFDAD6CC),
        line: const Color(0x1618140C),
        text: const Color(0xFF19181B),
        text2: const Color(0xFF5E5B56),
        text3: const Color(0xFF9A968F),
        accent: a.$3,
        good: const Color(0xFF15875A),
        warn: const Color(0xFFB26A00),
        bad: const Color(0xFFD13438),
      );
    }
    final black = s.black;
    return Pal(
      dark: true,
      bg: black ? const Color(0xFF000000) : const Color(0xFF0D0D0F),
      surface: black ? const Color(0xFF0E0E10) : const Color(0xFF151517),
      raised: black ? const Color(0xFF131316) : const Color(0xFF19191C),
      fill: black ? const Color(0xFF18181B) : const Color(0xFF232327),
      fill2: black ? const Color(0xFF2C2C33) : const Color(0xFF36363C),
      line: const Color(0x16FFFFFF),
      text: const Color(0xFFF2F0EC),
      text2: const Color(0xFFAAA7A1),
      text3: const Color(0xFF72706B),
      accent: a.$2,
      good: const Color(0xFF45C98A),
      warn: const Color(0xFFF0B24A),
      bad: const Color(0xFFFF6B6B),
    );
  }

  static Pal lerp(Pal a, Pal b, double t) {
    Color c(Color x, Color y) => Color.lerp(x, y, t)!;
    return Pal(
      dark: t < .5 ? a.dark : b.dark,
      bg: c(a.bg, b.bg),
      surface: c(a.surface, b.surface),
      raised: c(a.raised, b.raised),
      fill: c(a.fill, b.fill),
      fill2: c(a.fill2, b.fill2),
      line: c(a.line, b.line),
      text: c(a.text, b.text),
      text2: c(a.text2, b.text2),
      text3: c(a.text3, b.text3),
      accent: c(a.accent, b.accent),
      good: c(a.good, b.good),
      warn: c(a.warn, b.warn),
      bad: c(a.bad, b.bad),
    );
  }

  @override
  bool operator ==(Object other) =>
      other is Pal && other.dark == dark && other.bg == bg && other.surface == surface && other.accent == accent && other.text == text && other.fill == fill && other.raised == raised;
  @override
  int get hashCode => Object.hash(dark, bg, surface, accent, text);
}

/// AFH One's card since phone 2.26: a soft fill with a wide radius and no outline, in the spirit of Rafiq's chat.
BoxDecoration softBox(Pal p, {double r = 24, Color? color}) => BoxDecoration(color: color ?? p.card, borderRadius: BorderRadius.circular(r));

/// What floats over a page (Rafiq's round keys, his box, the bars): a fill, a hairline, and a line of light along the
/// top edge (a soft shadow instead, in light).
class GlassBox extends Decoration {
  const GlassBox(this.pal, {this.r = 22, this.color, this.edge, this.lift = false});
  final Pal pal;
  final double r;
  final Color? color, edge;

  /// Floats over the page (a dock, a sheet's card): a deeper shadow under it.
  final bool lift;

  @override
  Path getClipPath(Rect rect, TextDirection textDirection) => Path()..addRRect(RRect.fromRectAndRadius(rect, Radius.circular(r)));
  @override
  bool hitTest(Size size, Offset position, {TextDirection? textDirection}) => RRect.fromRectAndRadius(Offset.zero & size, Radius.circular(r)).contains(position);
  @override
  BoxPainter createBoxPainter([VoidCallback? onChanged]) => _GlassPainter(this);
  @override
  bool operator ==(Object other) => other is GlassBox && other.pal == pal && other.r == r && other.color == color && other.edge == edge && other.lift == lift;
  @override
  int get hashCode => Object.hash(pal, r, color, edge, lift);
}

class _GlassPainter extends BoxPainter {
  _GlassPainter(this.d);
  final GlassBox d;
  @override
  void paint(Canvas canvas, Offset offset, ImageConfiguration configuration) {
    final p = d.pal;
    final rect = offset & (configuration.size ?? Size.zero);
    final rr = RRect.fromRectAndRadius(rect, Radius.circular(d.r));
    if (d.lift || !p.dark) {
      final s = d.lift ? (p.dark ? const Color(0x73000000) : const Color(0x2B0A0A0C)) : const Color(0x0F0A0A0C);
      canvas.drawRRect(rr.shift(Offset(0, d.lift ? 12 : 4)), Paint()..color = s..maskFilter = MaskFilter.blur(BlurStyle.normal, d.lift ? 18 : 9));
    }
    canvas.drawRRect(rr, Paint()..color = d.color ?? p.surface);
    final line = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1;
    final inner = rr.deflate(.5);
    canvas.drawRRect(inner, line..color = d.edge ?? p.line);
    if (p.dark && d.edge == null) {
      // the light: only along the top edge, fading out down the corners
      final h = d.r.clamp(6.0, rect.height / 2);
      canvas.save();
      canvas.clipRect(Rect.fromLTWH(rect.left, rect.top, rect.width, h));
      canvas.drawRRect(inner, line..shader = LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter, colors: [p.hi, p.hi.withValues(alpha: 0)]).createShader(Rect.fromLTWH(rect.left, rect.top, rect.width, h)));
      canvas.restore();
    }
  }
}

extension Ctx on BuildContext {
  Pal get p => Pal.of(this);
}

class _Look extends InheritedWidget {
  const _Look({required this.pal, required super.child});
  final Pal pal;
  @override
  bool updateShouldNotify(_Look old) => old.pal != pal;
}

/// Gives every screen the palette, and fades from one to the next when it changes.
class Look extends ImplicitlyAnimatedWidget {
  const Look({super.key, required this.pal, required this.child}) : super(duration: const Duration(milliseconds: 320), curve: Curves.easeOutCubic);
  final Pal pal;
  final Widget child;
  @override
  AnimatedWidgetBaseState<Look> createState() => _LookState();
}

class _PalTween extends Tween<Pal> {
  _PalTween({super.begin});
  @override
  Pal lerp(double t) => Pal.lerp(begin!, end!, t);
}

class _LookState extends AnimatedWidgetBaseState<Look> {
  _PalTween? _t;
  @override
  void forEachTween(TweenVisitor<dynamic> visitor) => _t = visitor(_t, widget.pal, (v) => _PalTween(begin: v as Pal)) as _PalTween?;
  @override
  Widget build(BuildContext context) {
    final pal = _t!.evaluate(animation);
    return _Look(
      pal: pal,
      child: AnnotatedRegion<SystemUiOverlayStyle>(
        value: overlay(pal),
        // the caret and the selection follow the colour of the place they are in
        child: TextSelectionTheme(
          data: TextSelectionThemeData(cursorColor: pal.accent, selectionColor: pal.accent.withValues(alpha: .28), selectionHandleColor: pal.accent),
          child: widget.child,
        ),
      ),
    );
  }
}

SystemUiOverlayStyle overlay(Pal p) => SystemUiOverlayStyle(
  statusBarColor: Colors.transparent,
  systemNavigationBarColor: Colors.transparent,
  systemNavigationBarContrastEnforced: false,
  statusBarIconBrightness: p.dark ? Brightness.light : Brightness.dark,
  statusBarBrightness: p.dark ? Brightness.dark : Brightness.light,
  systemNavigationBarIconBrightness: p.dark ? Brightness.light : Brightness.dark,
);

// ---- type ----

const mono = 'GeistMono';
const _fallback = ['PlexArabic'];

TextStyle _s(double size, FontWeight w, {double h = 1.3, double ls = 0}) =>
    TextStyle(fontFamily: arabic ? 'PlexArabic' : 'Geist', fontFamilyFallback: arabic ? const ['Geist'] : _fallback, fontSize: size, fontWeight: w, height: h, letterSpacing: arabic ? 0 : ls);

class T {
  static TextStyle get display => _s(32, FontWeight.w600, h: 1.12, ls: -1.1);
  static TextStyle get title => _s(24, FontWeight.w600, h: 1.2, ls: -.6);
  static TextStyle get h1 => _s(20, FontWeight.w600, h: 1.25, ls: -.4);
  static TextStyle get h2 => _s(17, FontWeight.w600, h: 1.3, ls: -.25);
  static TextStyle get h3 => _s(15.5, FontWeight.w600, h: 1.3, ls: -.15);
  static TextStyle get body => _s(16, FontWeight.w400, h: 1.55, ls: -.1);
  static TextStyle get row => _s(15.5, FontWeight.w500, h: 1.3, ls: -.12);
  static TextStyle get sub => _s(14, FontWeight.w400, h: 1.45, ls: -.05);
  static TextStyle get small => _s(13, FontWeight.w400, h: 1.4);
  static TextStyle get label => _s(13, FontWeight.w500, h: 1.3);
  static TextStyle get tiny => _s(11.5, FontWeight.w500, h: 1.3);
  static TextStyle get btn => _s(15.5, FontWeight.w600, h: 1.2, ls: -.1);
  static TextStyle get code => const TextStyle(fontFamily: mono, fontFamilyFallback: _fallback, fontSize: 13, height: 1.55, letterSpacing: -.2);
}

ThemeData themeData(Pal p) {
  final base = ThemeData(
    useMaterial3: true,
    brightness: p.dark ? Brightness.dark : Brightness.light,
    colorScheme: ColorScheme.fromSeed(
      seedColor: p.accent,
      brightness: p.dark ? Brightness.dark : Brightness.light,
    ).copyWith(primary: p.accent, surface: p.bg, onSurface: p.text, error: p.bad),
    scaffoldBackgroundColor: p.bg,
    canvasColor: p.bg,
    splashFactory: NoSplash.splashFactory,
    highlightColor: Colors.transparent,
    splashColor: Colors.transparent,
    focusColor: Colors.transparent,
    hoverColor: Colors.transparent,
    fontFamily: arabic ? 'PlexArabic' : 'Geist',
    fontFamilyFallback: arabic ? const ['Geist'] : _fallback,
    pageTransitionsTheme: const PageTransitionsTheme(
      builders: {TargetPlatform.android: _SharedAxis(), TargetPlatform.iOS: CupertinoPageTransitionsBuilder()},
    ),
    textSelectionTheme: TextSelectionThemeData(cursorColor: p.accent, selectionColor: p.accent.withValues(alpha: .28), selectionHandleColor: p.accent),
  );
  return base.copyWith(
    textTheme: base.textTheme.apply(bodyColor: p.text, displayColor: p.text),
    sliderTheme: SliderThemeData(trackHeight: 4, tickMarkShape: SliderTickMarkShape.noTickMark, thumbColor: Colors.white, overlayColor: p.accent.withValues(alpha: .12), thumbShape: const RoundSliderThumbShape(enabledThumbRadius: 10, elevation: 3)),
    scrollbarTheme: ScrollbarThemeData(thumbColor: WidgetStatePropertyAll(p.text3.withValues(alpha: .4)), thickness: const WidgetStatePropertyAll(3), radius: const Radius.circular(3)),
  );
}

/// Screens slide in along x while the one behind steps back and dims (Android; iPhone keeps its own).
class _SharedAxis extends PageTransitionsBuilder {
  const _SharedAxis();
  @override
  Duration get transitionDuration => const Duration(milliseconds: 380);
  @override
  Duration get reverseTransitionDuration => const Duration(milliseconds: 280);
  @override
  Widget buildTransitions<R>(PageRoute<R> route, BuildContext context, Animation<double> a, Animation<double> b, Widget child) {
    if (route.fullscreenDialog) {
      final c = CurvedAnimation(parent: a, curve: Curves.easeOutQuint, reverseCurve: Curves.easeInCubic);
      return SlideTransition(
        position: Tween(begin: const Offset(0, .12), end: Offset.zero).animate(c),
        child: FadeTransition(opacity: CurvedAnimation(parent: a, curve: const Interval(0, .5, curve: Curves.easeOut)), child: child),
      );
    }
    final back = Directionality.of(context) == TextDirection.rtl ? -1.0 : 1.0;
    final inn = CurvedAnimation(parent: a, curve: Curves.easeOutQuint, reverseCurve: Curves.easeInCubic);
    final out = CurvedAnimation(parent: b, curve: Curves.easeOutQuint, reverseCurve: Curves.easeInCubic);
    return SlideTransition(
      position: Tween(begin: Offset.zero, end: Offset(-.1 * back, 0)).animate(out),
      child: FadeTransition(
        opacity: Tween(begin: 1.0, end: .35).animate(out),
        child: SlideTransition(
          position: Tween(begin: Offset(.16 * back, 0), end: Offset.zero).animate(inn),
          child: FadeTransition(opacity: CurvedAnimation(parent: a, curve: const Interval(0, .45, curve: Curves.easeOut)), child: child),
        ),
      ),
    );
  }
}

Future<R?> go<R>(BuildContext context, Widget page, {bool over = false}) =>
    Navigator.of(context).push<R>(MaterialPageRoute(builder: (_) => page, fullscreenDialog: over));
