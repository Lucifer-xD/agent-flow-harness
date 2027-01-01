// Back to the original, one part at a time. The user made Rafiq someone else (a name, a face, colours, a way of talking)
// and wants a part of that undone without starting him over. His AFH says which parts are not as he came and which lines
// of his memory speak of who he is now (peers.original_state); each is a tick here, and nothing leaves unseen.
import 'package:flutter/material.dart';

import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';
import '../ui/rafiq_cast.dart';
import '../ui/rafiq_face.dart';
import 'rafiq.dart' show onRafiq;

/// The parts of him that go back on their own, in the order they are shown, with their names.
const originalParts = [
  ('face', 'Face and body'),
  ('colours', 'Colours'),
  ('name', 'Name'),
  ('page', 'His chat page'),
  ('voice', 'The way he talks'),
  ('memory', 'What he kept about it'),
];
const _moods = {'funny': 'Funny', 'warm': 'Warm', 'calm': 'Calm', 'pro': 'Pro'};
// a line of his memory opens with its area and sometimes a date ("Decision (2026-12-20): …"): what it says is what is shown
final _area = RegExp(r'^(About|Preference|Person|Project|Decision|Goal|Routine|Lesson)s?\s*(?:\(([^)]{1,24})\))?\s*:\s*', caseSensitive: false);

/// The line his chat shows after it: "Back to the original · name, face and body", in the phone's language.
String originalNote(J m) {
  final parts = {for (final x in (m['parts'] as List? ?? const [])) '$x'};
  final names = [for (final (k, label) in originalParts) if (parts.contains(k)) t(label)];
  return names.isEmpty ? t('Back to the original') : '${t('Back to the original')} · ${names.join(t(', '))}';
}

Future<void> openRafiqOriginal(BuildContext context, Color accent) {
  if (Rafiq.i.notOriginal.isEmpty) {
    toast(context, t('He is as he came. Nothing to put back.'));
    return Future.value();
  }
  return sheet(context, (_) => _OriginalSheet(accent: accent), title: t('Back to the original'));
}

/// On his settings page, while something about him is not as he came: what, and the way back.
class RafiqNotOriginal extends StatelessWidget {
  const RafiqNotOriginal({super.key, required this.accent});
  final Color accent;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final changed = Rafiq.i.notOriginal;
    if (changed.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: 14),
      child: Press(
        onTap: () => openRafiqOriginal(context, accent),
        scale: .98,
        child: Container(
          padding: const EdgeInsets.fromLTRB(16, 14, 12, 14),
          decoration: softBox(p, r: 22),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(t('Not as he came'), style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: [
                        for (final (k, label) in originalParts)
                          if (changed.contains(k))
                            Container(
                              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                              decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(11)),
                              child: Text(t(label), style: T.tiny.copyWith(color: p.text2)),
                            ),
                      ],
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Container(
                height: 38,
                padding: const EdgeInsets.symmetric(horizontal: 14),
                alignment: Alignment.center,
                decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(19)),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(LucideIcons.undo2, size: 16, color: p.text),
                    const SizedBox(width: 7),
                    Text(t('Put back'), style: T.label.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _OriginalSheet extends StatefulWidget {
  const _OriginalSheet({required this.accent});
  final Color accent;
  @override
  State<_OriginalSheet> createState() => _OriginalSheetState();
}

class _OriginalSheetState extends State<_OriginalSheet> {
  // read once: the sheet stays as it opened while he changes under it
  late final J _o = Rafiq.i.original ?? const {};
  late final RafiqLook _look = Rafiq.i.look;
  late final String _name = Rafiq.i.name, _mood = '${Rafiq.i.profile['personality'] ?? 'funny'}';
  late final Set<String> _changed = {for (final x in (_o['changed'] as List? ?? const [])) '$x'};
  late final Set<String> _on = {..._changed}..remove('voice'); // the way he talks is not his look: theirs to tick
  late final Map<String, bool> _lines = {for (final x in (_o['lines'] as List? ?? const [])) '$x': true};
  bool _busy = false;

  Future<void> _go() async {
    if (_busy || _on.isEmpty) return;
    setState(() => _busy = true);
    try {
      await Rafiq.i.backToOriginal(
        [for (final (k, _) in originalParts) if (_on.contains(k)) k],
        forget: _on.contains('memory') ? [for (final e in _lines.entries) if (e.value) e.key] : const [],
      );
      if (!mounted) return;
      toast(context, t('He is back as he came'), icon: LucideIcons.check);
      Navigator.of(context).pop();
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _tick(bool on, {double size = 24}) {
    final p = context.p;
    return AnimatedContainer(
      duration: quick,
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: on ? widget.accent : Colors.transparent,
        borderRadius: BorderRadius.circular(size / 3),
        border: on ? null : Border.all(color: p.text3, width: 1.6),
      ),
      child: on ? Icon(LucideIcons.check, size: size * .66, color: onRafiq(widget.accent)) : null,
    );
  }

  Widget _dots(List<int?> colours) {
    final p = context.p;
    final seen = <int>{};
    final list = [for (final c in colours) if (c != null && seen.add(c)) c];
    return SizedBox(
      width: 20.0 + (list.length - 1) * 13,
      height: 20,
      child: Stack(
        children: [
          for (final (i, c) in list.indexed)
            PositionedDirectional(
              start: i * 13.0,
              child: Container(
                width: 20,
                height: 20,
                decoration: BoxDecoration(color: Color(c), shape: BoxShape.circle, border: Border.all(color: p.soft, width: 2)),
              ),
            ),
        ],
      ),
    );
  }

  Widget _arrow() => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 6),
    child: Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 15, color: context.p.text3),
  );

  Widget _to(String word) => Row(mainAxisSize: MainAxisSize.min, children: [_arrow(), Text(word, style: T.label.copyWith(color: context.p.text, fontWeight: FontWeight.w600))]);

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final first = RafiqLook(const {});
    final who = _look.avatar.isNotEmpty
        ? t(_look.avatar.startsWith('data:image/') ? 'His own picture' : 'A face he drew')
        : characters.where((c) => c.id == _look.preset).map((c) => t(c.name)).firstOrNull ?? t('A body you shaped');
    final kept = [
      if (_look.character.isNotEmpty) t('“{}” under his name', _look.character),
      if (_lines.length == 1) t('One line of his memory') else if (_lines.length > 1) t('{} lines of his memory', _lines.length),
    ];
    final now = {
      'face': _look.character.isEmpty ? who : '$who · ${_look.character}',
      'colours': t('His body, the page and the messages'),
      'name': _name,
      'page': t('How his chat reads'),
      'voice': t(_moods[_mood] ?? 'Funny'),
      'memory': kept.join(' · '),
    };
    final side = <String, Widget>{
      'face': Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          RafiqFace(_look, size: 40, alive: false, floor: false),
          _arrow(),
          RafiqFace(first, size: 40, alive: false, floor: false),
        ],
      ),
      'colours': Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _dots([_look.body, _look.accent, _look.mine, _look.reply]),
          _arrow(),
          _dots([first.body, first.accent]),
        ],
      ),
      'name': _to(t('${_o['name'] ?? 'Rafiq'}')),
      'voice': _to(t(_moods['${_o['voice'] ?? 'funny'}'] ?? 'Funny')),
    };
    final lost = _on.contains('face') && _look.avatar.isNotEmpty;
    final n = _on.length;
    return Padding(
      padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 16 + MediaQuery.paddingOf(context).bottom),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              t('Tick what goes back to how he came. The rest of him stays: your conversation, what he knows about you, his routines, his apps and his model.'),
              style: T.small.copyWith(color: p.text2),
            ),
            const SizedBox(height: 14),
            for (final (k, label) in originalParts)
              if (!_changed.contains(k))
                Padding(
                  padding: const EdgeInsets.fromLTRB(14, 7, 14, 7),
                  child: Row(
                    children: [
                      SizedBox(width: 24, child: Center(child: Icon(LucideIcons.check, size: 15, color: p.text3))),
                      const SizedBox(width: 12),
                      Expanded(child: Text(t(label), style: T.sub.copyWith(color: p.text3))),
                      Text(t('As he came'), style: T.tiny.copyWith(color: p.text3)),
                    ],
                  ),
                )
              else ...[
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Press(
                    onTap: () {
                      Tap.tick();
                      setState(() => _on.contains(k) ? _on.remove(k) : _on.add(k));
                    },
                    scale: .98,
                    child: Container(
                      constraints: const BoxConstraints(minHeight: 62),
                      padding: const EdgeInsets.fromLTRB(14, 10, 12, 10),
                      decoration: BoxDecoration(color: p.soft, borderRadius: BorderRadius.circular(18)),
                      child: Row(
                        children: [
                          _tick(_on.contains(k)),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(t(label), style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                                if ((now[k] ?? '').isNotEmpty) ...[
                                  const SizedBox(height: 2),
                                  Text(now[k]!, maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text2)),
                                ],
                              ],
                            ),
                          ),
                          if (side[k] != null) ...[const SizedBox(width: 8), side[k]!],
                        ],
                      ),
                    ),
                  ),
                ),
                if (k == 'memory' && _lines.isNotEmpty && _on.contains('memory'))
                  Container(
                    margin: const EdgeInsetsDirectional.only(start: 20, bottom: 6),
                    padding: const EdgeInsets.fromLTRB(14, 11, 14, 5),
                    decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(18)),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text(t('He forgets the ticked lines. Untick one to keep it.'), style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                        const SizedBox(height: 8),
                        for (final line in _lines.keys)
                          Press(
                            onTap: () {
                              Tap.tick();
                              setState(() => _lines[line] = !_lines[line]!);
                            },
                            scale: .99,
                            child: Padding(
                              padding: const EdgeInsets.only(bottom: 8),
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Padding(padding: const EdgeInsets.only(top: 1), child: _tick(_lines[line]!, size: 20)),
                                  const SizedBox(width: 10),
                                  Expanded(child: Builder(builder: (_) {
                                    final said = line.replaceFirst(_area, '');
                                    return Text(said, textDirection: isRtl(said) ? TextDirection.rtl : TextDirection.ltr, style: T.small.copyWith(color: p.text));
                                  })),
                                ],
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
              ],
            if (lost) ...[
              const SizedBox(height: 4),
              Text(t('His own picture is not kept anywhere else: once it goes, it can\'t be brought back.'), style: T.small.copyWith(color: p.bad)),
            ],
            const SizedBox(height: 12),
            Opacity(
              opacity: n == 0 ? .4 : 1,
              child: Btn(n > 1 ? t('Put back these {} parts', n) : n == 1 ? t('Put back this part') : t('Put back'), busy: _busy, onTap: n == 0 ? null : _go),
            ),
          ],
        ),
      ),
    );
  }
}
