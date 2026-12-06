// Rafiq's browser, live: watch it work with its pointer on screen, or take the wheel and drive it yourself.
import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../ui/composer.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';
import '../ui/rafiq_face.dart';
import 'rafiq.dart';

String _site(String url) {
  final u = Uri.tryParse(url);
  if (u == null || u.host.isEmpty) return url;
  return u.host.replaceFirst(RegExp(r'^www\.'), '');
}

/// The page in the stage: the live picture, what it is doing there, and the way in to driving it.
class RafiqBrowserPage extends StatefulWidget {
  const RafiqBrowserPage({super.key, required this.accent});
  final Color accent;
  @override
  State<RafiqBrowserPage> createState() => _RafiqBrowserPageState();
}

class _RafiqBrowserPageState extends State<RafiqBrowserPage> {
  DeviceLink? _link;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    final pc = Rafiq.i.pc;
    if (pc != null && Rafiq.i.online) {
      _link = DeviceLink(pc)
        ..addListener(_changed)
        ..start();
    }
  }

  @override
  void dispose() {
    _link?.removeListener(_changed);
    _link?.dispose();
    super.dispose();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  Future<void> _drive() async {
    final l = _link;
    if (l == null || _busy) return;
    setState(() => _busy = true);
    Tap.mid();
    try {
      if (!l.control) await l.take();
      if (!mounted) return;
      await Navigator.of(context, rootNavigator: true).push(MaterialPageRoute<void>(builder: (_) => RafiqDeviceScreen(l, accent: widget.accent), fullscreenDialog: true));
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final l = _link;
    final a = widget.accent;
    if (l == null) {
      return Center(child: Empty(LucideIcons.moon, t('{} is asleep', r.name), t('Its browser comes back when its computer does.')));
    }
    final shown = l.open && l.frame.value != null;
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 8, gutter, 24 + MediaQuery.paddingOf(context).bottom),
      children: [
        Rise(
          0,
          child: Container(
            decoration: BoxDecoration(
              color: p.surface,
              borderRadius: BorderRadius.circular(22),
              border: Border.all(color: l.control ? a : p.line, width: l.control ? 1.6 : 1),
              boxShadow: [BoxShadow(color: a.withValues(alpha: shown ? .18 : .06), blurRadius: 30, offset: const Offset(0, 10))],
            ),
            clipBehavior: Clip.antiAlias,
            child: Column(
              children: [
                // the top of its window
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
                  child: Row(
                    children: [
                      for (final c in const [Color(0xFFFF5F57), Color(0xFFFEBC2E), Color(0xFF28C840)]) Padding(padding: const EdgeInsetsDirectional.only(end: 6), child: Dot(c.withValues(alpha: shown ? 1 : .35), size: 9)),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Container(
                          height: 28,
                          padding: const EdgeInsets.symmetric(horizontal: 10),
                          decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(14)),
                          child: Row(
                            children: [
                              Icon(l.url.startsWith('https') ? LucideIcons.lock : LucideIcons.globe, size: 12, color: p.text3),
                              const SizedBox(width: 6),
                              Expanded(
                                child: Text(
                                  l.open ? (l.url.isEmpty ? t('New tab') : _site(l.url)) : t('Closed'),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  textDirection: TextDirection.ltr,
                                  style: T.tiny.copyWith(color: p.text2, fontWeight: FontWeight.w400),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      _LivePill(on: l.live && l.open, accent: a, driving: l.control),
                    ],
                  ),
                ),
                AspectRatio(
                  aspectRatio: l.width / l.height,
                  child: shown
                      ? Press(
                          onTap: _drive,
                          scale: .995,
                          dim: false,
                          child: DeviceView(l, accent: a),
                        )
                      : _Closed(accent: a, error: l.error, live: l.live, onOpen: _drive, busy: _busy),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 10),
        // what it is doing there, in a few words
        SizedBox(
          height: 22,
          child: Swap(
            child: Text(
              l.control
                  ? t('You are driving. {} waits.', r.name)
                  : l.working
                  ? (l.what.isEmpty ? t('{} is working in it', r.name) : l.what)
                  : l.open
                  ? t('{} is not using it right now', r.name)
                  : '',
              key: ValueKey('${l.control}${l.working}${l.what}${l.open}'),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              textAlign: TextAlign.center,
              style: T.small.copyWith(color: l.control ? a : p.text2),
            ),
          ),
        ),
        const SizedBox(height: 12),
        Rise(
          1,
          child: Row(
            children: [
              Expanded(
                child: _Big(
                  icon: LucideIcons.hand,
                  label: l.control ? t('Keep driving') : t('Take control'),
                  color: a,
                  busy: _busy,
                  onTap: _drive,
                ),
              ),
              if (l.control) ...[
                const SizedBox(width: 10),
                Expanded(
                  child: Btn(
                    t('Hand back'),
                    icon: LucideIcons.cornerDownLeft,
                    kind: Kind.soft,
                    onTap: () => l.release().catchError((e) => mounted ? toast(this.context, '$e', bad: true) : null),
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: 14),
        Rise(
          2,
          child: Text(
            t('This is the browser on {}, the one {} works in. Take control to sign in somewhere for it, fix a page, or show it what you mean. It waits while you drive and carries on when you hand back.', r.host?.name ?? '', r.name),
            textAlign: TextAlign.center,
            style: T.small.copyWith(color: p.text3),
          ),
        ),
      ],
    );
  }
}

class _Big extends StatelessWidget {
  const _Big({required this.icon, required this.label, required this.color, required this.onTap, this.busy = false});
  final IconData icon;
  final String label;
  final Color color;
  final VoidCallback onTap;
  final bool busy;
  @override
  Widget build(BuildContext context) {
    final on = onRafiq(color);
    return Press(
      onTap: busy ? null : onTap,
      child: Container(
        height: 52,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: color,
          borderRadius: BorderRadius.circular(18),
          boxShadow: [BoxShadow(color: color.withValues(alpha: .4), blurRadius: 20, offset: const Offset(0, 6))],
        ),
        child: busy
            ? SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: on))
            : Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(icon, size: 18, color: on),
                  const SizedBox(width: 8),
                  Text(label, style: T.btn.copyWith(color: on)),
                ],
              ),
      ),
    );
  }
}

class _LivePill extends StatelessWidget {
  const _LivePill({required this.on, required this.accent, required this.driving});
  final bool on, driving;
  final Color accent;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final c = driving ? accent : (on ? const Color(0xFFFF4D4D) : p.text3);
    return AnimatedContainer(
      duration: med,
      height: 22,
      padding: const EdgeInsets.symmetric(horizontal: 8),
      decoration: BoxDecoration(color: c.withValues(alpha: .14), borderRadius: BorderRadius.circular(11)),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Dot(c, size: 6),
          const SizedBox(width: 5),
          Text(driving ? t('YOU') : (on ? t('LIVE') : t('OFF')), style: T.tiny.copyWith(color: c, fontSize: 10, fontWeight: FontWeight.w700, letterSpacing: .6)),
        ],
      ),
    );
  }
}

class _Closed extends StatelessWidget {
  const _Closed({required this.accent, required this.error, required this.live, required this.onOpen, required this.busy});
  final Color accent;
  final String? error;
  final bool live, busy;
  final VoidCallback onOpen;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    return ColoredBox(
      color: p.dark ? const Color(0xFF08090B) : const Color(0xFFEDEEF0),
      child: Center(
        child: !live && error == null
            ? const Pulse(size: 22)
            : Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    RafiqFace(r.look, size: 58, state: error != null ? 'asleep' : 'awake', floor: false),
                    const SizedBox(height: 8),
                    Text(
                      error ?? t('Its browser is closed'),
                      textAlign: TextAlign.center,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: T.small.copyWith(color: error != null ? p.bad : p.text2),
                    ),
                    if (error == null) ...[
                      const SizedBox(height: 4),
                      Text(t('It opens when {} needs it, or when you take control.', r.name), textAlign: TextAlign.center, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                    ],
                  ],
                ),
              ),
      ),
    );
  }
}

/// The picture of its browser with its pointer on top. Fills the box it is given (the box has the page's shape).
class DeviceView extends StatelessWidget {
  const DeviceView(this.link, {super.key, required this.accent, this.pointer = true});
  final DeviceLink link;
  final Color accent;
  final bool pointer;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final k = box.maxWidth / link.width;
      return Stack(
        fit: StackFit.expand,
        clipBehavior: Clip.hardEdge,
        children: [
          ValueListenableBuilder(
            valueListenable: link.frame,
            builder: (_, bytes, _) => bytes == null ? const ColoredBox(color: Colors.black) : Image.memory(bytes, gaplessPlayback: true, fit: BoxFit.fill, filterQuality: FilterQuality.medium),
          ),
          if (pointer && !link.control)
            ValueListenableBuilder(
              valueListenable: link.point,
              builder: (_, pt, _) => pt == null ? const SizedBox.shrink() : _Pointer(pt, k: k, accent: accent),
            ),
        ],
      );
    },
  );
}

/// Its pointer: glides to where it acts, and rings when it clicks.
class _Pointer extends StatefulWidget {
  const _Pointer(this.pt, {required this.k, required this.accent});
  final DevicePoint pt;
  final double k;
  final Color accent;
  @override
  State<_Pointer> createState() => _PointerState();
}

class _PointerState extends State<_Pointer> with SingleTickerProviderStateMixin {
  late final _ring = AnimationController(vsync: this, duration: const Duration(milliseconds: 620));
  Timer? _later;

  @override
  void initState() {
    super.initState();
    _act();
  }

  @override
  void didUpdateWidget(_Pointer old) {
    super.didUpdateWidget(old);
    if (old.pt.seq != widget.pt.seq) _act();
  }

  void _act() {
    _later?.cancel();
    final kind = widget.pt.kind;
    if (kind.contains('click') || kind == 'press' || kind == 'tap' || kind == 'drag') {
      _later = Timer(const Duration(milliseconds: 210), () {
        if (mounted) _ring.forward(from: 0);
      });
    }
  }

  @override
  void dispose() {
    _later?.cancel();
    _ring.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final x = widget.pt.x * widget.k, y = widget.pt.y * widget.k;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        AnimatedPositioned(
          duration: const Duration(milliseconds: 200),
          curve: Curves.easeOutCubic,
          left: x - 22,
          top: y - 22,
          width: 44,
          height: 44,
          child: IgnorePointer(
            child: AnimatedBuilder(
              animation: _ring,
              builder: (_, _) => CustomPaint(painter: _RingPainter(_ring.value, widget.accent)),
            ),
          ),
        ),
        AnimatedPositioned(
          duration: const Duration(milliseconds: 200),
          curve: Curves.easeOutCubic,
          left: x - 1.5,
          top: y - 1.5,
          width: 22,
          height: 26,
          child: IgnorePointer(child: CustomPaint(painter: _ArrowPainter(widget.accent))),
        ),
      ],
    );
  }
}

class _RingPainter extends CustomPainter {
  _RingPainter(this.t, this.color);
  final double t;
  final Color color;
  @override
  void paint(Canvas canvas, Size s) {
    if (t <= 0 || t >= 1) return;
    final c = s.center(Offset.zero);
    canvas.drawCircle(c, 5 + 16 * Curves.easeOut.transform(t), Paint()..color = color.withValues(alpha: (1 - t) * .35));
    canvas.drawCircle(
      c,
      5 + 16 * Curves.easeOut.transform(t),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..color = color.withValues(alpha: 1 - t),
    );
  }

  @override
  bool shouldRepaint(_RingPainter o) => o.t != t;
}

class _ArrowPainter extends CustomPainter {
  _ArrowPainter(this.color);
  final Color color;
  @override
  void paint(Canvas canvas, Size s) {
    final k = s.width / 22;
    final arrow = Path()
      ..moveTo(1.5 * k, 1.5 * k)
      ..lineTo(1.5 * k, 19 * k)
      ..lineTo(6.2 * k, 14.6 * k)
      ..lineTo(9.6 * k, 22.2 * k)
      ..lineTo(13 * k, 20.7 * k)
      ..lineTo(9.7 * k, 13.3 * k)
      ..lineTo(15.8 * k, 13.3 * k)
      ..close();
    canvas.drawPath(arrow.shift(const Offset(0, 1.5)), Paint()..color = Colors.black.withValues(alpha: .35)..maskFilter = const MaskFilter.blur(BlurStyle.normal, 2.5));
    canvas.drawPath(arrow, Paint()..color = color);
    canvas.drawPath(
      arrow,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.5 * k
        ..strokeJoin = StrokeJoin.round
        ..color = Colors.white,
    );
  }

  @override
  bool shouldRepaint(_ArrowPainter o) => o.color != color;
}

// ---- driving it ----

/// Full screen, hands on: taps click, drags scroll (or drag, with the hand switched on), two fingers zoom,
/// and the keyboard types into the page.
class RafiqDeviceScreen extends StatefulWidget {
  const RafiqDeviceScreen(this.link, {super.key, required this.accent, this.done});
  final DeviceLink link;
  final Color accent;

  /// A sign-in in its browser: the main button says this and closes the screen with true (the wheel stays the user's
  /// until the login is read).
  final String? done;
  @override
  State<RafiqDeviceScreen> createState() => _RafiqDeviceScreenState();
}

class _RafiqDeviceScreenState extends State<RafiqDeviceScreen> {
  DeviceLink get l => widget.link;
  double _zoom = 1, _zoom0 = 1;
  Offset _shift = Offset.zero, _focal0 = Offset.zero, _shift0 = Offset.zero;
  Size _box = Size.zero;
  bool _dragMode = false, _keys = false, _wide = false, _dragging = false, _two = false, _moved = false;
  Offset _last = Offset.zero, _down = Offset.zero;
  DateTime _tapAt = DateTime.fromMillisecondsSinceEpoch(0);
  Offset _tapPos = Offset.zero;
  Timer? _hold;
  final _typed = TextEditingController();
  final _typeFocus = FocusNode();
  final _address = TextEditingController();
  String _was = '';
  Offset? _touch;

  @override
  void initState() {
    super.initState();
    l.addListener(_changed);
    _typed.addListener(_type);
  }

  @override
  void dispose() {
    l.removeListener(_changed);
    _hold?.cancel();
    _typed.dispose();
    _typeFocus.dispose();
    _address.dispose();
    SystemChrome.setPreferredOrientations(const []);
    super.dispose();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  /// The size of the picture inside the box (the page's shape, as large as fits).
  Size get _fit {
    final ratio = l.width / l.height;
    return _box.width / _box.height > ratio ? Size(_box.height * ratio, _box.height) : Size(_box.width, _box.width / ratio);
  }

  Offset get _origin => Offset((_box.width - _fit.width) / 2, _wide ? (_box.height - _fit.height) / 2 : 0);

  /// A point on the phone → the same point on its page.
  Offset _page(Offset local) {
    final v = (local - _origin - _shift) / _zoom;
    final k = l.width / _fit.width;
    return Offset((v.dx * k).clamp(0, l.width - 1), (v.dy * k).clamp(0, l.height - 1));
  }

  void _clamp() {
    final w = _fit.width * _zoom, h = _fit.height * _zoom;
    _shift = Offset(_shift.dx.clamp(math.min(0, _fit.width - w), 0), _shift.dy.clamp(math.min(0, _fit.height - h), 0));
  }

  J _at(Offset local) {
    final pt = _page(local);
    return {'x': pt.dx.round(), 'y': pt.dy.round(), 'mods': 0};
  }

  void _click(Offset local, {int btn = 0}) {
    final now = DateTime.now();
    final twice = btn == 0 && now.difference(_tapAt).inMilliseconds < 380 && (local - _tapPos).distance < 24;
    _tapAt = now;
    _tapPos = local;
    final at = _at(local);
    l.input({'k': 'm', ...at, 'b': 0});
    l.input({'k': 'd', ...at, 'btn': btn, 'n': twice ? 2 : 1, 'b': btn == 2 ? 2 : 1});
    l.input({'k': 'u', ...at, 'btn': btn, 'n': twice ? 2 : 1, 'b': 0});
    btn == 2 ? Tap.mid() : Tap.tick();
    setState(() => _touch = local);
    Timer(const Duration(milliseconds: 420), () {
      if (mounted && _touch == local) setState(() => _touch = null);
    });
  }

  void _start(ScaleStartDetails d) {
    _two = d.pointerCount > 1;
    _moved = false;
    _focal0 = d.localFocalPoint;
    _shift0 = _shift;
    _zoom0 = _zoom;
    _last = d.localFocalPoint;
    _down = d.localFocalPoint;
    _hold?.cancel();
    if (!_two) {
      // a finger that rests where it landed is a right click
      _hold = Timer(const Duration(milliseconds: 520), () {
        if (!_moved && !_two && mounted) {
          _moved = true;
          _click(_down, btn: 2);
        }
      });
    }
  }

  void _update(ScaleUpdateDetails d) {
    if (d.pointerCount > 1) {
      _two = true;
      _hold?.cancel();
      if (_dragging) _endDrag(d.localFocalPoint);
      setState(() {
        _zoom = (_zoom0 * d.scale).clamp(1.0, 5.0);
        // what was under the fingers stays under them
        final before = (_focal0 - _origin - _shift0) / _zoom0;
        _shift = d.localFocalPoint - _origin - before * _zoom;
        _clamp();
      });
      return;
    }
    if (_two) return; // one finger left on the glass after a pinch: nothing
    final delta = d.localFocalPoint - _last;
    if (!_moved && (d.localFocalPoint - _down).distance < 9) return;
    if (!_moved) {
      _moved = true;
      _hold?.cancel();
      if (_dragMode) {
        _dragging = true;
        final at = _at(_down);
        l.input({'k': 'm', ...at, 'b': 0});
        l.input({'k': 'd', ...at, 'btn': 0, 'n': 1, 'b': 1});
      }
    }
    _last = d.localFocalPoint;
    if (_dragMode) {
      l.input({'k': 'm', ..._at(d.localFocalPoint), 'b': 1});
    } else if (_zoom > 1.02 && _edge(delta)) {
      setState(() {
        _shift += delta;
        _clamp();
      });
    } else {
      final k = l.width / _fit.width / _zoom;
      l.input({'k': 'w', ..._at(_down), 'dx': (-delta.dx * k).round(), 'dy': (-delta.dy * k).round()});
    }
  }

  /// Zoomed in: a drag first moves the picture; at its edge the page itself scrolls.
  bool _edge(Offset delta) {
    final w = _fit.width * _zoom, h = _fit.height * _zoom;
    final minX = math.min(0.0, _fit.width - w), minY = math.min(0.0, _fit.height - h);
    final canX = (delta.dx > 0 && _shift.dx < 0) || (delta.dx < 0 && _shift.dx > minX);
    final canY = (delta.dy > 0 && _shift.dy < 0) || (delta.dy < 0 && _shift.dy > minY);
    return delta.dx.abs() > delta.dy.abs() ? canX : canY;
  }

  void _endDrag(Offset local) {
    _dragging = false;
    l.input({'k': 'u', ..._at(local), 'btn': 0, 'n': 1, 'b': 0});
  }

  void _end(ScaleEndDetails d) {
    _hold?.cancel();
    if (_dragging) _endDrag(_last);
    if (!_two && !_moved) _click(_down);
    _two = false;
  }

  // ---- the keyboard: what is typed in the small box goes to the page, letter by letter ----
  void _type() {
    final now = _typed.text;
    if (now == _was) return;
    var same = 0;
    while (same < now.length && same < _was.length && now.codeUnitAt(same) == _was.codeUnitAt(same)) {
      same++;
    }
    for (var i = _was.runes.length - _was.substring(0, same).runes.length; i > 0; i--) {
      _key('Backspace', 8);
    }
    final added = now.substring(same);
    if (added.isNotEmpty) l.input({'k': 't', 'text': added});
    _was = now;
  }

  void _key(String key, int vk) {
    l.input({'k': 'kd', 'key': key, 'code': key, 'vk': vk, 'mods': 0});
    l.input({'k': 'ku', 'key': key, 'code': key, 'vk': vk, 'mods': 0});
  }

  void _enter() {
    _key('Enter', 13);
    _was = '';
    _typed.clear();
  }

  void _toggleKeys() {
    setState(() => _keys = !_keys);
    if (_keys) {
      _was = '';
      _typed.clear();
      WidgetsBinding.instance.addPostFrameCallback((_) => _typeFocus.requestFocus());
    } else {
      _typeFocus.unfocus();
    }
  }

  Future<void> _nav(String go) async {
    Tap.tick();
    try {
      await l.nav(go);
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  Future<void> _goTo() async {
    _address.text = l.url;
    _address.selection = TextSelection(baseOffset: 0, extentOffset: _address.text.length);
    final to = await askText(context, t('Go to'), value: l.url, hint: 'example.com', action: t('Go'));
    if (to != null && to.trim().isNotEmpty) await _nav(to.trim());
  }

  /// Show it once (showme.py): start recording, or stop and teach it the task.
  Future<void> _record() async {
    Tap.mid();
    if (l.rec == null) {
      try {
        await l.record();
        if (mounted) toast(context, t('Recording. Do the task once, the way you want {} to do it.', Rafiq.i.name));
      } catch (e) {
        if (mounted) toast(context, '$e', bad: true);
      }
      return;
    }
    final out = await sheet<J>(context, (c) => _TeachSheet(steps: (l.rec?['steps'] as num?)?.toInt() ?? 0, accent: widget.accent), title: t('Teach {} this task', Rafiq.i.name));
    if (out == null) return;
    try {
      final got = await l.finishRecording(save: out['save'] == true, name: '${out['name'] ?? ''}', every: '${out['every'] ?? ''}', time: '${out['time'] ?? '09:00'}', weekday: (out['weekday'] as int?) ?? 0);
      if (mounted && got['saved'] == true) toast(context, t('{} learned it.', Rafiq.i.name));
    } catch (e) {
      if (mounted) toast(context, '$e', bad: true);
    }
  }

  Future<void> _handBack() async {
    Tap.mid();
    try {
      await l.release();
    } catch (_) {}
    if (mounted) Navigator.of(context).pop();
  }

  void _turn() {
    _wide = !_wide;
    SystemChrome.setPreferredOrientations(_wide ? const [DeviceOrientation.landscapeLeft, DeviceOrientation.landscapeRight] : const [DeviceOrientation.portraitUp]);
    setState(() {
      _zoom = 1;
      _shift = Offset.zero;
    });
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.accent;
    final r = Rafiq.i;
    const white = Colors.white;
    final kb = MediaQuery.viewInsetsOf(context).bottom;
    final bar = Row(
      children: [
        Ic(LucideIcons.x, color: white, fill: Colors.white12, tip: t('Close'), onTap: () => Navigator.of(context).pop()),
        const SizedBox(width: 6),
        Ic(LucideIcons.arrowLeft, color: white, size: 36, icon_: 18, tip: t('Back'), onTap: () => _nav('back')),
        Ic(LucideIcons.arrowRight, color: white, size: 36, icon_: 18, tip: t('Forward'), onTap: () => _nav('forward')),
        Ic(LucideIcons.rotateCw, color: white, size: 36, icon_: 17, tip: t('Reload'), onTap: () => _nav('reload')),
        const SizedBox(width: 4),
        Expanded(
          child: Press(
            onTap: _goTo,
            child: Container(
              height: 36,
              padding: const EdgeInsets.symmetric(horizontal: 12),
              decoration: BoxDecoration(color: Colors.white12, borderRadius: BorderRadius.circular(18)),
              child: Row(
                children: [
                  Icon(l.url.startsWith('https') ? LucideIcons.lock : LucideIcons.globe, size: 13, color: Colors.white60),
                  const SizedBox(width: 7),
                  Expanded(
                    child: Text(l.url.isEmpty ? t('Go to') : _site(l.url), maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, style: T.small.copyWith(color: white)),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
    final tools = Row(
      children: [
        _Tool(LucideIcons.keyboard, t('Keys'), on: _keys, accent: a, onTap: _toggleKeys),
        const SizedBox(width: 8),
        _Tool(LucideIcons.pointer, t('Drag'), on: _dragMode, accent: a, onTap: () => setState(() => _dragMode = !_dragMode)),
        const SizedBox(width: 8),
        _Tool(LucideIcons.rotateCwSquare, t('Turn'), on: false, accent: a, onTap: _turn),
        if (widget.done == null) ...[const SizedBox(width: 8), _Tool(LucideIcons.circleDot, l.rec == null ? t('Show {} once', r.name) : t('Stop recording'), on: l.rec != null, accent: const Color(0xFFEF4444), onTap: _record)],
        const SizedBox(width: 10),
        Expanded(
          child: Press(
            onTap: widget.done == null ? _handBack : () => Navigator.of(context).pop(true),
            child: Container(
              height: 46,
              alignment: Alignment.center,
              decoration: BoxDecoration(color: a, borderRadius: BorderRadius.circular(23)),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  if (widget.done == null) RafiqFace(r.look, size: 26, alive: false, floor: false) else Icon(LucideIcons.check, size: 19, color: onRafiq(a)),
                  const SizedBox(width: 7),
                  Flexible(
                    child: Text(widget.done ?? t('Hand back to {}', r.name), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.btn.copyWith(color: onRafiq(a), fontSize: 14.5)),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.light,
      child: Scaffold(
        backgroundColor: const Color(0xFF050607),
        resizeToAvoidBottomInset: true,
        body: SafeArea(
          child: Column(
            children: [
              if (!_wide) Padding(padding: const EdgeInsets.fromLTRB(10, 6, 10, 8), child: bar),
              Expanded(
                child: LayoutBuilder(
                  builder: (context, box) {
                    _box = box.biggest;
                    final fit = _fit, origin = _origin;
                    return GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onScaleStart: l.control ? _start : null,
                      onScaleUpdate: l.control ? _update : null,
                      onScaleEnd: l.control ? _end : null,
                      child: ClipRect(
                        child: Stack(
                          children: [
                            Positioned(
                              left: origin.dx + _shift.dx,
                              top: origin.dy + _shift.dy,
                              width: fit.width * _zoom,
                              height: fit.height * _zoom,
                              child: DecoratedBox(
                                position: DecorationPosition.foreground,
                                decoration: BoxDecoration(border: Border.all(color: l.control ? a.withValues(alpha: .9) : Colors.white12, width: 1.2)),
                                child: DeviceView(l, accent: a),
                              ),
                            ),
                            if (_touch != null)
                              Positioned(
                                left: _touch!.dx - 18,
                                top: _touch!.dy - 18,
                                child: IgnorePointer(child: _TouchRing(color: a, key: ValueKey(_touch))),
                              ),
                            if (!l.control)
                              Positioned.fill(
                                child: ColoredBox(
                                  color: Colors.black54,
                                  child: Center(
                                    child: Column(
                                      mainAxisSize: MainAxisSize.min,
                                      children: [
                                        Text(l.away ? t('{} has the wheel again', r.name) : t('You are watching'), style: T.h2.copyWith(color: white)),
                                        const SizedBox(height: 12),
                                        SizedBox(width: 200, child: Btn(t('Take control'), icon: LucideIcons.hand, onTap: () => l.take().catchError((e) => mounted ? toast(this.context, '$e', bad: true) : null))),
                                      ],
                                    ),
                                  ),
                                ),
                              ),
                            if (!_wide && l.control && _zoom < 1.02 && kb == 0 && box.maxHeight - fit.height > 150)
                              Positioned(
                                left: 18,
                                right: 18,
                                top: fit.height + 22,
                                child: IgnorePointer(
                                  child: Wrap(
                                    alignment: WrapAlignment.center,
                                    spacing: 8,
                                    runSpacing: 8,
                                    children: [
                                      for (final (icon, words) in [
                                        (LucideIcons.pointer, t('Tap to click')),
                                        (LucideIcons.timer, t('Hold for right click')),
                                        (LucideIcons.moveVertical, t('Drag to scroll')),
                                        (LucideIcons.zoomIn, t('Pinch to zoom')),
                                      ])
                                        Container(
                                          padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 7),
                                          decoration: BoxDecoration(color: Colors.white.withValues(alpha: .06), borderRadius: BorderRadius.circular(14)),
                                          child: Row(
                                            mainAxisSize: MainAxisSize.min,
                                            children: [
                                              Icon(icon, size: 13, color: a),
                                              const SizedBox(width: 6),
                                              Text(words, style: T.tiny.copyWith(color: Colors.white70, fontSize: 12)),
                                            ],
                                          ),
                                        ),
                                    ],
                                  ),
                                ),
                              ),
                            if (l.check != null || l.rec != null)
                              Positioned(
                                top: 10,
                                left: 12,
                                right: 12,
                                child: IgnorePointer(
                                  child: Center(
                                    child: Container(
                                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                                      decoration: BoxDecoration(color: l.check != null ? const Color(0xFFF59E0B) : const Color(0xFFEF4444), borderRadius: BorderRadius.circular(12)),
                                      child: Text(
                                        l.check != null
                                            ? t('{} on {}: take control and pass it yourself. {} carries on by itself.', '${l.check!['kind']}', '${l.check!['site']}', r.name)
                                            : t('Recording · {} steps. Sign in before you start: what you type is written down.', '${l.rec!['steps'] ?? 0}'),
                                        textAlign: TextAlign.center,
                                        style: T.small.copyWith(color: l.check != null ? const Color(0xFF1F1300) : Colors.white, fontWeight: FontWeight.w600),
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            if (_wide)
                              PositionedDirectional(
                                top: 8,
                                start: 8,
                                child: Ic(LucideIcons.rotateCwSquare, color: white, fill: Colors.black54, tip: t('Turn'), onTap: _turn),
                              ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
              ),
              if (_keys)
                Padding(
                  padding: const EdgeInsets.fromLTRB(10, 8, 10, 0),
                  child: Row(
                    children: [
                      Expanded(
                        child: Container(
                          height: 42,
                          padding: const EdgeInsets.symmetric(horizontal: 14),
                          decoration: BoxDecoration(color: Colors.white12, borderRadius: BorderRadius.circular(21), border: Border.all(color: a.withValues(alpha: .7))),
                          alignment: Alignment.center,
                          child: TextField(
                            controller: _typed,
                            focusNode: _typeFocus,
                            autocorrect: false,
                            enableSuggestions: false,
                            keyboardAppearance: Brightness.dark,
                            textInputAction: TextInputAction.send,
                            onSubmitted: (_) {
                              _enter();
                              _typeFocus.requestFocus();
                            },
                            style: T.sub.copyWith(color: white),
                            cursorColor: a,
                            decoration: InputDecoration(isCollapsed: true, border: InputBorder.none, hintText: t('Type into the page…'), hintStyle: T.sub.copyWith(color: Colors.white38)),
                          ),
                        ),
                      ),
                      const SizedBox(width: 6),
                      Ic(LucideIcons.delete, color: white, fill: Colors.white12, tip: 'Backspace', onTap: () => _key('Backspace', 8)),
                      const SizedBox(width: 6),
                      Ic(LucideIcons.cornerDownLeft, color: white, fill: Colors.white12, tip: 'Enter', onTap: _enter),
                    ],
                  ),
                ),
              if (!_wide || kb > 0) Padding(padding: EdgeInsets.fromLTRB(10, 10, 10, kb > 0 ? 8 : 10), child: tools),
            ],
          ),
        ),
      ),
    );
  }
}

class _Tool extends StatelessWidget {
  const _Tool(this.icon, this.tip, {required this.on, required this.accent, required this.onTap});
  final IconData icon;
  final String tip;
  final bool on;
  final Color accent;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) => Press(
    onTap: onTap,
    label: tip,
    scale: .9,
    child: AnimatedContainer(
      duration: quick,
      width: 46,
      height: 46,
      decoration: BoxDecoration(color: on ? accent.withValues(alpha: .25) : Colors.white12, shape: BoxShape.circle, border: Border.all(color: on ? accent : Colors.transparent, width: 1.4)),
      child: Icon(icon, size: 19, color: on ? accent : Colors.white),
    ),
  );
}

class _TouchRing extends StatefulWidget {
  const _TouchRing({super.key, required this.color});
  final Color color;
  @override
  State<_TouchRing> createState() => _TouchRingState();
}

class _TouchRingState extends State<_TouchRing> with SingleTickerProviderStateMixin {
  late final _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 400))..forward();
  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => SizedBox(
    width: 36,
    height: 36,
    child: AnimatedBuilder(
      animation: _c,
      builder: (_, _) => CustomPaint(painter: _RingPainter(_c.value.clamp(.01, .99), widget.color)),
    ),
  );
}

/// Stop recording: name the task and say if it comes back. Pops {save, name, every, time, weekday}.
class _TeachSheet extends StatefulWidget {
  const _TeachSheet({required this.steps, required this.accent});
  final int steps;
  final Color accent;
  @override
  State<_TeachSheet> createState() => _TeachSheetState();
}

class _TeachSheetState extends State<_TeachSheet> {
  final _name = TextEditingController();
  static const _every = ['', 'daily', 'weekdays', 'weekly', 'hourly'];
  int _at = 0, _day = 0;
  TimeOfDay _time = const TimeOfDay(hour: 9, minute: 0);

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  String get _hhmm => '${_time.hour.toString().padLeft(2, '0')}:${_time.minute.toString().padLeft(2, '0')}';

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final timed = _at >= 1 && _at <= 3;
    const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
    return Padding(
      padding: const EdgeInsets.fromLTRB(18, 4, 18, 18),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(t('{} steps recorded. {} gets them in your chat and remembers how to do it.', '${widget.steps}', Rafiq.i.name), style: T.sub.copyWith(color: p.text2)),
          const SizedBox(height: 14),
          Field(_name, hint: t('What is this task called?'), auto: true),
          const SizedBox(height: 14),
          Text(t('It comes back'), style: T.small.copyWith(color: p.text2)),
          const SizedBox(height: 6),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final (i, label) in [t('Only when I ask'), t('Every day'), t('Every weekday'), t('Every week'), t('Every hour')].indexed)
                CChip(label, on: _at == i, onTap: () => setState(() => _at = i)),
            ],
          ),
          if (_at == 3) ...[
            const SizedBox(height: 10),
            Wrap(spacing: 6, runSpacing: 6, children: [for (final (i, d) in days.indexed) CChip(t(d), on: _day == i, onTap: () => setState(() => _day = i))]),
          ],
          if (timed) ...[
            const SizedBox(height: 10),
            Btn(t('At {}', _hhmm), icon: LucideIcons.clock, kind: Kind.soft, onTap: () async {
              final got = await showTimePicker(context: context, initialTime: _time);
              if (got != null) setState(() => _time = got);
            }),
          ],
          const SizedBox(height: 16),
          Row(
            children: [
              Expanded(child: Btn(t('Discard'), kind: Kind.ghost, onTap: () => Navigator.of(context).pop(<String, dynamic>{'save': false}))),
              const SizedBox(width: 10),
              Expanded(
                child: Btn(t('Save'), icon: LucideIcons.check, onTap: () {
                  if (_name.text.trim().isEmpty) {
                    toast(context, t('Give the task a name'), bad: true);
                    return;
                  }
                  Navigator.of(context).pop(<String, dynamic>{'save': true, 'name': _name.text.trim(), 'every': _every[_at], 'time': _hhmm, 'weekday': _day});
                }),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
