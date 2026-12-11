// Talking: it listens, thinks, answers out loud, and listens again.
import 'package:flutter/material.dart';

import '../core/ai.dart';
import '../core/l10n.dart';
import '../core/runs.dart';
import '../core/store.dart';
import '../core/voice.dart';
import '../ui/zero.dart';
import 'chat.dart';

class TalkScreen extends StatefulWidget {
  const TalkScreen(this.chat, {super.key});
  final Chat chat;
  @override
  State<TalkScreen> createState() => _TalkScreenState();
}

enum _S { idle, listening, thinking, speaking }

class _TalkScreenState extends State<TalkScreen> {
  _S _s = _S.idle;
  String _said = '', _answer = '';
  String? _error;
  bool _over = false;
  int _silent = 0; // times in a row nothing was heard
  Chat get c => widget.chat;

  @override
  void initState() {
    super.initState();
    Voice.i.addListener(_redraw);
    _listen();
  }

  void _redraw() => mounted ? setState(() {}) : null;

  @override
  void dispose() {
    _over = true;
    Voice.i.removeListener(_redraw);
    Voice.i.stopListening(cancel: true);
    Voice.i.hush();
    super.dispose();
  }

  void _set(_S s) {
    if (!mounted) return;
    setState(() => _s = s);
  }

  Future<void> _listen() async {
    if (firstModel() == null) return setState(() => _error = t('Add a model first: You → Models.'));
    if (c.provider.isEmpty) {
      final m = firstModel()!;
      c.provider = m.$1;
      c.model = m.$2;
    }
    _error = null;
    _said = '';
    _set(_S.listening);
    final ok = await Voice.i.listen(onText: (s) => _said = s, onDone: _heard, pause: const Duration(seconds: 2));
    if (!ok && mounted) {
      _error = Voice.i.error;
      _set(_S.idle);
    }
  }

  Future<void> _heard(String text) async {
    if (_over || !mounted) return;
    if (text.trim().isEmpty) {
      if (Voice.i.error == null && ++_silent < 3) {
        // the phone gives up early on silence: keep listening a little longer
        await Future<void>.delayed(const Duration(milliseconds: 750));
        if (!_over && mounted && _s == _S.listening) return _listen();
        return;
      }
      _silent = 0;
      _error = Voice.i.error == null ? t('Nothing heard.') : (Voice.ears != null ? Voice.i.error : t('The microphone stopped. Try again.'));
      return _set(_S.idle);
    }
    _silent = 0;
    _said = text.trim();
    _answer = '';
    _set(_S.thinking);
    sendTo(c, _said, []);
    final run = Runs.i.of(c.id);
    if (run == null) return;
    void on() {
      if (!mounted) return;
      setState(() => _answer = run.msg.text);
    }

    run.addListener(on);
    while (!run.done && !_over) {
      await Future<void>.delayed(const Duration(milliseconds: 120));
    }
    run.removeListener(on);
    if (_over || !mounted) return;
    if (run.msg.error != null || run.msg.text.isEmpty) {
      _error = run.msg.error;
      return _set(_S.idle);
    }
    _answer = run.msg.text;
    _set(_S.speaking);
    await Voice.i.speak('talk', _answer);
    if (_over || !mounted || _s != _S.speaking) return;
    _listen();
  }

  Future<void> _tap() async {
    switch (_s) {
      case _S.idle:
        await _listen();
      case _S.listening:
        _silent = 9;
        await Voice.i.stopListening();
      case _S.thinking:
        Runs.i.of(c.id)?.stop();
        _set(_S.idle);
      case _S.speaking:
        _s = _S.idle;
        await Voice.i.hush();
        await _listen();
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final label = switch (_s) {
      _S.idle => t('Tap to talk'),
      _S.listening => Voice.i.writing ? t('Writing it down…') : t('Listening'),
      _S.thinking => t('Thinking'),
      _S.speaking => t('Tap to interrupt'),
    };
    final words = _s == _S.listening ? _said : (_answer.isEmpty ? _said : Voice.plain(_answer));
    // the mark is the whole screen: still while it waits, moving while it listens, thinks and speaks, and it swells
    // with your voice. There is no other sign.
    final level = _s == _S.listening ? Voice.i.level.clamp(0.0, 1.0) : 0.0;
    return Scaffold(
      backgroundColor: p.bg,
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 6, 14, 0),
              child: TopKeys(title: c.model.isEmpty ? t('Talk') : modelLabel(c.provider, c.model), lead: const BackBtn(icon: LucideIcons.x)),
            ),
            Expanded(
              child: Center(
                child: GestureDetector(
                  onTap: () {
                    Tap.mid();
                    _tap();
                  },
                  behavior: HitTestBehavior.opaque,
                  child: SizedBox(
                    width: 300,
                    height: 240,
                    child: Center(
                      child: AnimatedScale(
                        scale: 1 + level * .16,
                        duration: const Duration(milliseconds: 140),
                        curve: Curves.easeOut,
                        child: AnimatedOpacity(
                          opacity: _s == _S.idle ? .82 : 1,
                          duration: med,
                          child: AfhLogo(width: 210, intro: false, working: _s != _S.idle, fast: _s == _S.listening || _s == _S.speaking),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
            SizedBox(
              height: 190,
              child: SingleChildScrollView(
                reverse: true,
                padding: const EdgeInsets.symmetric(horizontal: 30),
                child: Text(
                  _error ?? words,
                  textAlign: TextAlign.center,
                  textDirection: isRtl(words) ? TextDirection.rtl : TextDirection.ltr,
                  style: T.h2.copyWith(color: _error != null ? p.bad : (_s == _S.listening ? p.text : p.text2), fontWeight: FontWeight.w500, height: 1.45),
                ),
              ),
            ),
            const SizedBox(height: 20),
            Swap(
              child: Text(label, key: ValueKey(label), style: T.label.copyWith(color: p.text3)),
            ),
            const SizedBox(height: 18),
            Press(
              onTap: _tap,
              label: label,
              scale: .9,
              child: AnimatedContainer(
                duration: med,
                width: 72,
                height: 72,
                decoration: BoxDecoration(color: _s == _S.listening ? p.accent : p.inv, shape: BoxShape.circle, boxShadow: p.lift),
                child: Swap(
                  child: Icon(
                    switch (_s) {
                      _S.idle => LucideIcons.mic,
                      _S.listening => LucideIcons.arrowUp,
                      _ => LucideIcons.square,
                    },
                    key: ValueKey(_s),
                    color: _s == _S.listening ? p.onAccent : p.onInv,
                    size: _s == _S.idle || _s == _S.listening ? 27 : 20,
                  ),
                ),
              ),
            ),
            const SizedBox(height: 26),
          ],
        ),
      ),
    );
  }
}
