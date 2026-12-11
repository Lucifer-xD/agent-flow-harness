// The box you write in, in AFH: one piece of glass holding everything (add, the words, dictate, send), with what
// the message goes with as small chips over it. "/" commands and "@" files where they mean something.
import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';

import '../core/l10n.dart';
import '../core/store.dart';
import '../core/voice.dart';
import 'composer.dart' show Hint;
import 'media.dart';
import 'zero.dart';

export 'composer.dart' show Hint;

class Composer extends StatefulWidget {
  const Composer({
    super.key,
    required this.onSend,
    this.hint = '',
    this.draft,
    this.running = false,
    this.onStop,
    this.chips = const [],
    this.suggest,
    this.focus,
    this.auto = false,
    this.controller,
    this.files,
    this.above,
    this.extra = const [],
    this.busy = false,
    this.canSend = true,
    this.onVoice,
  });

  /// True: sent, so the box stays empty.
  final FutureOr<bool> Function(String text, List<Att> files) onSend;
  final String hint;
  final String? draft; // where an unfinished message is kept
  final bool running, auto, busy, canSend;
  final VoidCallback? onStop, onVoice;
  final List<Widget> chips, extra;
  final Future<List<Hint>> Function(String sign, String word)? suggest;
  final FocusNode? focus;
  final TextEditingController? controller;
  final List<Att>? files;
  final Widget? above;

  @override
  State<Composer> createState() => _ComposerState();
}

class _ComposerState extends State<Composer> {
  late final TextEditingController _c = widget.controller ?? TextEditingController();
  late final FocusNode _f = widget.focus ?? FocusNode();
  late final List<Att> _files = widget.files ?? [];
  List<Hint> _hints = const [];
  String _sign = '';
  int _ask = 0;
  Timer? _save;
  bool _dictating = false;
  String _before = '';

  @override
  void initState() {
    super.initState();
    if (widget.draft != null && _c.text.isEmpty) _c.text = Settings.i.str('draft.${widget.draft}');
    _c.addListener(_typed);
    _f.addListener(_redraw);
    Voice.i.addListener(_voice);
  }

  void _redraw() => mounted ? setState(() {}) : null;
  void _keep() => Settings.i.put('draft.${widget.draft}', _c.text.isEmpty ? null : _c.text, quiet: true);

  @override
  void dispose() {
    _save?.cancel();
    if (widget.draft != null) _keep();
    if (_dictating) Voice.i.stopListening(cancel: true);
    Voice.i.removeListener(_voice);
    _c.removeListener(_typed);
    _f.removeListener(_redraw);
    if (widget.controller == null) _c.dispose();
    if (widget.focus == null) _f.dispose();
    super.dispose();
  }

  void _voice() {
    if (!mounted) return;
    if (_dictating && !Voice.i.busy) {
      _dictating = false;
      if (Voice.i.error != null) toast(context, Voice.i.error!, bad: true);
    }
    setState(() {});
  }

  void _typed() {
    setState(() {});
    if (widget.draft != null) {
      _save?.cancel();
      _save = Timer(const Duration(milliseconds: 700), _keep);
    }
    if (widget.suggest == null) return;
    final at = _c.selection.baseOffset;
    final text = at >= 0 && at <= _c.text.length ? _c.text.substring(0, at) : _c.text;
    final m = RegExp(r'(?:^|\s)([@/])([^\s]*)$').firstMatch(text);
    if (m == null || (m[1] == '/' && m.start != 0)) {
      if (_hints.isNotEmpty) setState(() => _hints = const []);
      _ask++;
      return;
    }
    final n = ++_ask;
    _sign = m[1]!;
    Future.delayed(Duration(milliseconds: _sign == '@' ? 160 : 0), () async {
      if (n != _ask) return;
      final got = await widget.suggest!(m[1]!, m[2]!);
      if (n == _ask && mounted) setState(() => _hints = got);
    });
  }

  void _take(Hint h) {
    final at = _c.selection.baseOffset < 0 ? _c.text.length : _c.selection.baseOffset;
    final from = _c.text.substring(0, at).lastIndexOf(_sign);
    final text = '${_c.text.substring(0, from)}${h.insert} ${_c.text.substring(at)}';
    _c.value = TextEditingValue(text: text, selection: TextSelection.collapsed(offset: from + h.insert.length + 1));
    setState(() => _hints = const []);
  }

  Future<void> _add() async {
    // iPhone: a keyboard that rises while Apple's picker is still closing is measured too small and covers the box,
    // so it goes down first and comes back once the picker is gone
    final typing = _f.hasFocus;
    if (Platform.isIOS) _f.unfocus();
    final got = await addSheet(context, extra: widget.extra);
    if (got.isEmpty || !mounted) return;
    setState(() => _files.addAll(got));
    if (!typing) return; // it wasn't up before, so it doesn't come up now
    if (Platform.isIOS) await Future<void>.delayed(const Duration(milliseconds: 900));
    if (mounted) _f.requestFocus();
  }

  Future<void> _mic() async {
    if (_dictating) {
      await Voice.i.stopListening();
      return;
    }
    _before = _c.text.trim();
    _dictating = true;
    Tap.mid();
    final ok = await Voice.i.listen(
      onText: (s) {
        if (!_dictating || !mounted) return;
        final text = [_before, s].where((x) => x.isNotEmpty).join(' ');
        _c.value = TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length));
      },
    );
    if (!ok) {
      _dictating = false;
      if (mounted && Voice.i.error != null) toast(context, Voice.i.error!, bad: true);
    }
    if (mounted) setState(() {});
  }

  Future<void> _send() async {
    final text = _c.text.trim();
    if (text.isEmpty && _files.isEmpty) return;
    if (_dictating) await Voice.i.stopListening();
    Tap.mid();
    Snd.send();
    _f.unfocus(); // sent: make room for the answer
    final files = [..._files];
    final had = _c.text;
    setState(() {
      _c.clear();
      _files.clear();
      _hints = const [];
    });
    final ok = await widget.onSend(text, files);
    if (!ok && mounted) {
      setState(() {
        if (_c.text.isEmpty) _c.text = had;
        _files.insertAll(0, files);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final has = _c.text.trim().isNotEmpty || _files.isNotEmpty;
    final voiceMode = !has && !widget.running && widget.onVoice != null && !_dictating;
    final stop = !has && widget.running;
    final icon = voiceMode ? LucideIcons.audioLines : (stop ? LucideIcons.square : LucideIcons.arrowUp);
    final act = voiceMode ? widget.onVoice : (stop ? widget.onStop : (has && widget.canSend && !widget.busy ? _send : null));
    return TextFieldTapRegion(
      // its keys belong to the box: pressing them doesn't put the keyboard away
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          AnimatedSize(
            duration: med,
            curve: Curves.easeOutQuint,
            alignment: Alignment.bottomCenter,
            child: _hints.isEmpty
                ? const SizedBox(width: double.infinity)
                : Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Glassy(
                      r: 24,
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxHeight: 250),
                        child: ListView(
                          shrinkWrap: true,
                          padding: const EdgeInsets.symmetric(vertical: 5),
                          children: [for (final h in _hints) Tile(h.title, sub: h.sub, subMax: 1, icon: h.icon, onTap: () => _take(h))],
                        ),
                      ),
                    ),
                  ),
          ),
          ?widget.above,
          // what this message goes with (the model, how it asks, a pause): small chips over the box
          if (widget.chips.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: SizedBox(
                height: 34,
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  padding: EdgeInsets.zero,
                  clipBehavior: Clip.none,
                  children: [
                    for (final c in widget.chips) Padding(padding: const EdgeInsetsDirectional.only(end: 6), child: Center(child: c)),
                  ],
                ),
              ),
            ),
          // the box: one piece of glass. Add on one side, dictate and send on the other, the words between
          Glassy(
            r: 28,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                AttStrip(_files, onRemove: (a) => setState(() => _files.remove(a))),
                Padding(
                  padding: const EdgeInsets.all(6),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Ic(LucideIcons.plus, onTap: _add, size: 44, icon_: 21, color: p.text2, tip: t('Add photos and files')),
                      Expanded(
                        child: ConstrainedBox(
                          constraints: const BoxConstraints(minHeight: 44),
                          child: Center(
                            child: TextField(
                              controller: _c,
                              focusNode: _f,
                              autofocus: widget.auto,
                              minLines: 1,
                              maxLines: 7,
                              textCapitalization: TextCapitalization.sentences,
                              keyboardType: TextInputType.multiline,
                              textDirection: _c.text.isEmpty ? null : (isRtl(_c.text) ? TextDirection.rtl : TextDirection.ltr),
                              cursorColor: p.accent,
                              style: T.body.copyWith(color: p.text, fontSize: 16, height: 1.4),
                              contentInsertionConfiguration: ContentInsertionConfiguration(
                                allowedMimeTypes: const ['image/png', 'image/jpeg', 'image/gif', 'image/webp'],
                                onContentInserted: (c) async {
                                  if (!c.hasData) return;
                                  final a = await Media.keepBytes(c.data!, 'pasted.${c.mimeType.split('/').last}');
                                  if (mounted) setState(() => _files.add(a));
                                },
                              ),
                              decoration: InputDecoration(
                                isDense: true,
                                border: InputBorder.none,
                                contentPadding: const EdgeInsets.symmetric(vertical: 11, horizontal: 4),
                                hintText: _dictating ? (Voice.i.writing ? t('Writing it down…') : t('Listening…')) : widget.hint,
                                hintMaxLines: 1,
                                hintStyle: T.body.copyWith(color: p.text3, fontSize: 16, height: 1.4),
                              ),
                            ),
                          ),
                        ),
                      ),
                      MicBtn(on: _dictating, onTap: _mic, size: 44),
                      const SizedBox(width: 4),
                      Press(
                        onTap: act,
                        scale: .86,
                        label: voiceMode ? t('Talk') : (stop ? t('Stop') : t('Send')),
                        child: AnimatedContainer(
                          duration: med,
                          curve: Curves.easeOutCubic,
                          width: 44,
                          height: 44,
                          alignment: Alignment.center,
                          decoration: BoxDecoration(color: act == null ? p.fill : p.inv, shape: BoxShape.circle),
                          child: Swap(
                            child: widget.busy
                                ? const Busy(key: ValueKey('busy'), size: 16)
                                : Icon(icon, key: ValueKey(icon.codePoint), size: stop ? 14 : 20, color: act == null ? p.text3 : p.onInv),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Dictation: a microphone, an accent stop key while it listens (with the voice's loudness as a soft ring), and the
/// mark while the words are being written down.
class MicBtn extends StatelessWidget {
  const MicBtn({super.key, required this.on, required this.onTap, this.size = 44});
  final bool on;
  final VoidCallback onTap;
  final double size;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    if (on && Voice.i.writing) return SizedBox(width: size, height: size, child: const Center(child: Busy(size: 16)));
    return Stack(
      alignment: Alignment.center,
      clipBehavior: Clip.none,
      children: [
        if (on)
          AnimatedContainer(
            duration: const Duration(milliseconds: 120),
            width: size - 6,
            height: size - 6,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              boxShadow: [BoxShadow(color: p.accent.withValues(alpha: .28), spreadRadius: 9 * Voice.i.level)],
            ),
          ),
        Ic(
          on ? LucideIcons.square : LucideIcons.mic,
          onTap: onTap,
          size: size,
          icon_: on ? 14 : 20,
          color: on ? p.onAccent : p.text2,
          fill: on ? p.accent : null,
          tip: on ? t('Stop dictating') : t('Dictate'),
        ),
      ],
    );
  }
}

/// A chip over the box: what the message goes with.
class CChip extends StatelessWidget {
  const CChip(this.label, {super.key, this.icon, this.lead, this.onTap, this.on = false, this.max = 130});
  final String label;
  final IconData? icon;
  final Widget? lead;
  final VoidCallback? onTap;
  final bool on;
  final double max;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final ink = on ? p.accent : p.text2;
    return Press(
      onTap: onTap,
      scale: .93,
      child: Container(
        height: 34,
        padding: const EdgeInsets.symmetric(horizontal: 12),
        decoration: BoxDecoration(color: on ? p.tint(p.accent) : p.card, borderRadius: BorderRadius.circular(17)),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (lead != null) ...[lead!, if (label.isNotEmpty) const SizedBox(width: 6)],
            if (icon != null) ...[Icon(icon, size: 14, color: ink), if (label.isNotEmpty) const SizedBox(width: 6)],
            if (label.isNotEmpty)
              ConstrainedBox(
                constraints: BoxConstraints(maxWidth: max),
                child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: ink, fontWeight: FontWeight.w600)),
              ),
          ],
        ),
      ),
    );
  }
}
