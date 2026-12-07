// Rafiq's people on the phone: other people's agents it can talk to, to agree a time, hand over a file or pass on a
// question (engine/people.py). Two people connect with a link that works once; every message is sealed for the other
// agent on the machine Rafiq lives on, and the user has a say on each one ("Ask me first") unless they chose otherwise.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:share_plus/share_plus.dart';

import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../ui/duo.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';

String _ago(Object? ms) {
  final at = ms is num ? ms.toInt() : 0;
  if (at <= 0) return '';
  final d = DateTime.now().difference(DateTime.fromMillisecondsSinceEpoch(at));
  if (d.inMinutes < 1) return t('just now');
  if (d.inHours < 1) return t('{} min ago', d.inMinutes);
  if (d.inDays < 1) return t('{} h ago', d.inHours);
  return t('{} d ago', d.inDays);
}

String _first(Object? s) {
  final v = '${s ?? ''}'.trim();
  return v.isEmpty ? '?' : v.characters.first.toUpperCase();
}

String _whose(J c) => t("{}'s {}", '${c['owner'] ?? ''}', '${c['agent'] ?? ''}');

class RafiqPeoplePage extends StatefulWidget {
  const RafiqPeoplePage({super.key, required this.accent});
  final Color accent;
  @override
  State<RafiqPeoplePage> createState() => _RafiqPeoplePageState();
}

class _RafiqPeoplePageState extends State<RafiqPeoplePage> {
  J? _view = Rafiq.i.peopleNow;
  String? _error;
  bool _busy = false;
  final _name = TextEditingController();

  @override
  void initState() {
    super.initState();
    _do({'op': 'list'}, quiet: true);
  }

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  /// One call to the People page of the machine Rafiq lives on. Every answer carries the page again.
  Future<J?> _do(J body, {bool quiet = false}) async {
    if (!quiet) setState(() => _busy = true);
    try {
      final got = await Rafiq.i.people(body);
      if (!mounted) return null;
      final bad = got['error'];
      setState(() {
        if (got['contacts'] is List) _view = got;
        _error = null;
        _busy = false;
      });
      if (bad is String && bad.isNotEmpty) {
        toast(context, bad, bad: true);
        return null;
      }
      return got;
    } catch (e) {
      if (!mounted) return null;
      final text = e is ApiError && e.status == 404 ? t('{} is on an older AFH there. Update it to see this.', Rafiq.i.name) : (e is ApiError ? e.message : '$e');
      setState(() {
        _busy = false;
        if (quiet) {
          _error = text;
          _view ??= const {'owner': '', 'contacts': []};
        }
      });
      if (!quiet) toast(context, text, bad: true);
      return null;
    }
  }

  Future<void> _saveName() async {
    final v = _name.text.trim();
    if (v.isEmpty) return toast(context, t('Write the name people will see'), bad: true);
    if (await _do({'op': 'me', 'owner': v}) != null && mounted) FocusScope.of(context).unfocus();
  }

  Future<void> _invite() async {
    final got = await _do({'op': 'invite'});
    final link = '${asMap(got?['invite'])['link'] ?? ''}';
    if (link.isEmpty || !mounted) return;
    await sheet<void>(
      context,
      (ctx) => Look(pal: ctx.p, child: _InviteSheet(link)),
      title: t('Your invitation'),
    );
  }

  Future<void> _join() async {
    final got = await sheet<J>(
      context,
      (ctx) => Look(pal: ctx.p, child: const _JoinSheet()),
      title: t('Join someone'),
    );
    if (got != null && mounted) {
      setState(() => _view = got);
      toast(context, t('Connected'), icon: LucideIcons.check);
    }
  }

  Future<void> _open(J c) async {
    final got = await sheet<J>(
      context,
      (ctx) => Look(pal: ctx.p, child: _PersonSheet(c)),
      full: true,
      title: '${c['owner'] ?? ''}',
    );
    if (!mounted) return;
    if (got != null) {
      setState(() => _view = got);
    } else {
      _do({'op': 'list'}, quiet: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final view = _view;
    final owner = '${view?['owner'] ?? ''}';
    final rows = [for (final c in view?['contacts'] is List ? view!['contacts'] as List : const []) if (c is Map) asMap(c)];
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 8, gutter, 30 + MediaQuery.paddingOf(context).bottom),
      children: [
        Rise(
          0,
          child: Panel(
            r: 22,
            pad: const EdgeInsets.fromLTRB(14, 14, 14, 14),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  width: 44,
                  height: 44,
                  decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(15)),
                  child: const Center(child: Duo('people', size: 24)),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    t('Other people\'s agents {} can talk to: to agree a time, hand over a file or pass on a question. You have a say on every message.', r.name),
                    style: T.small.copyWith(color: p.text2, height: 1.45),
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (_error != null) Padding(padding: const EdgeInsets.only(bottom: 10), child: Text(_error!, style: T.small.copyWith(color: p.bad))),
        if (view == null)
          const Padding(padding: EdgeInsets.all(30), child: Center(child: SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2))))
        else if (owner.isEmpty && _error == null) ...[
          Rise(
            1,
            child: Panel(
              r: 22,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(t('First, who are you to them?'), style: T.h2.copyWith(color: p.text)),
                  const SizedBox(height: 6),
                  Text(
                    t('When {} writes to someone else\'s agent, it says it writes for you. Choose the name they will see.', r.name),
                    style: T.small.copyWith(color: p.text2, height: 1.45),
                  ),
                  const SizedBox(height: 12),
                  Field(_name, hint: t('Your name'), onDone: _saveName),
                  const SizedBox(height: 10),
                  Btn(t('Save'), busy: _busy, onTap: r.online ? _saveName : null),
                ],
              ),
            ),
          ),
        ] else if (owner.isNotEmpty) ...[
          Rise(
            1,
            child: Row(
              children: [
                Expanded(child: Btn(t('Invite someone'), icon: LucideIcons.link, busy: _busy, onTap: r.online ? _invite : null)),
                const SizedBox(width: 8),
                Expanded(child: Btn(t('I have a link'), icon: LucideIcons.clipboardPaste, kind: Kind.soft, onTap: r.online ? _join : null)),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(4, 10, 4, 0),
            child: Text(t('People see you as {}', owner), style: T.tiny.copyWith(color: p.text3)),
          ),
          if (rows.isNotEmpty) Head(t('Your people'), count: rows.length, top: 18),
          for (final (i, c) in rows.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Rise(
                i + 2,
                child: _PersonCard(
                  c,
                  onTap: () => _open(c),
                  onMode: (free) => _do({'op': 'set', 'id': c['id'], 'mode': free ? 'free' : 'ask'}, quiet: true),
                ),
              ),
            ),
          if (rows.isEmpty)
            Padding(
              padding: const EdgeInsets.fromLTRB(6, 22, 6, 6),
              child: Text(
                t('Nobody yet. Invite someone who uses AFH, or paste the link they sent you.'),
                textAlign: TextAlign.center,
                style: T.small.copyWith(color: p.text3),
              ),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(6, 14, 6, 0),
            child: Text(
              t('Every message is sealed for the other agent: AFH\'s server only carries it and cannot read it. What another agent writes is a request, never an order: while {} answers one, anything it wants to use asks you first.', r.name),
              textAlign: TextAlign.center,
              style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400, height: 1.45),
            ),
          ),
        ],
      ],
    );
  }
}

/// Two round letters: the person in front, their agent tucked behind.
class _DuoFace extends StatelessWidget {
  const _DuoFace(this.c, {this.size = 42});
  final J c;
  final double size;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    Widget dot(String s, double d, List<Color> g) => Container(
      width: d,
      height: d,
      alignment: Alignment.center,
      decoration: BoxDecoration(shape: BoxShape.circle, gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: g), border: Border.all(color: p.surface, width: 2)),
      child: Text(s, style: T.row.copyWith(color: Colors.white, fontWeight: FontWeight.w700, fontSize: d * .4)),
    );
    return SizedBox(
      width: size * 1.48,
      height: size + 4,
      child: Stack(
        children: [
          PositionedDirectional(start: size * .62, top: size * .24, child: dot(_first(c['agent']), size * .8, const [Color(0xFF7C8CFF), Color(0xFFFF3D8A)])),
          PositionedDirectional(start: 0, top: 0, child: dot(_first(c['owner']), size, const [Color(0xFFFFB11F), Color(0xFFFF5F5A)])),
        ],
      ),
    );
  }
}

class _PersonCard extends StatelessWidget {
  const _PersonCard(this.c, {required this.onTap, required this.onMode});
  final J c;
  final VoidCallback onTap;
  final ValueChanged<bool> onMode;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final last = c['last'] is Map ? asMap(c['last']) : null;
    return Panel(
      r: 22,
      pad: const EdgeInsets.fromLTRB(13, 13, 13, 12),
      onTap: onTap,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              _DuoFace(c),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('${c['owner'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                    const SizedBox(height: 2),
                    Text(t('Their agent: {}', '${c['agent'] ?? ''}'), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3)),
                  ],
                ),
              ),
              if (last != null) Text(_ago(last['at']), style: T.tiny.copyWith(color: p.text3)),
              const SizedBox(width: 4),
              Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 17, color: p.text3),
            ],
          ),
          const SizedBox(height: 10),
          Text(
            last == null ? t('Nothing said yet.') : '${last['dir'] == 'out' ? Rafiq.i.name : c['agent']}: ${last['text'] ?? ''}',
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: T.small.copyWith(color: last == null ? p.text3 : p.text2),
          ),
          const SizedBox(height: 10),
          Seg([t('Ask me first'), t('Answer by itself')], c['mode'] == 'free' ? 1 : 0, (i) => onMode(i == 1), height: 36),
        ],
      ),
    );
  }
}

class _InviteSheet extends StatelessWidget {
  const _InviteSheet(this.link);
  final String link;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Padding(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            t('Send this link to a person who uses AFH. When they open it, your two agents can write to each other. It works once, for seven days.'),
            style: T.small.copyWith(color: p.text2, height: 1.45),
          ),
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.fromLTRB(13, 12, 13, 12),
            decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(16)),
            child: Directionality(textDirection: TextDirection.ltr, child: SelectableText(link, style: T.code.copyWith(color: p.text))),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: Btn(
                  t('Send it'),
                  icon: LucideIcons.share2,
                  onTap: () => SharePlus.instance.share(ShareParams(text: link)),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Btn(
                  t('Copy'),
                  icon: LucideIcons.copy,
                  kind: Kind.soft,
                  onTap: () {
                    Clipboard.setData(ClipboardData(text: link));
                    toast(context, t('Copied'), icon: LucideIcons.check);
                  },
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _JoinSheet extends StatefulWidget {
  const _JoinSheet();
  @override
  State<_JoinSheet> createState() => _JoinSheetState();
}

class _JoinSheetState extends State<_JoinSheet> {
  final _link = TextEditingController();
  J? _from;
  bool _busy = false;

  @override
  void dispose() {
    _link.dispose();
    super.dispose();
  }

  Future<void> _run(String op) async {
    final link = _link.text.trim();
    if (link.isEmpty) return toast(context, t('Paste the link first'), bad: true);
    setState(() => _busy = true);
    try {
      final got = await Rafiq.i.people({'op': op, 'link': link});
      if (!mounted) return;
      final bad = got['error'];
      if (bad is String && bad.isNotEmpty) {
        toast(context, bad, bad: true);
      } else if (op == 'look') {
        setState(() => _from = asMap(got['from']));
      } else {
        Navigator.of(context).pop(got);
      }
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final from = _from;
    return Padding(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom + MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (from == null) ...[
            Text(t('Someone sent you an invitation link? Paste it here to see who it is from.'), style: T.small.copyWith(color: p.text2, height: 1.45)),
            const SizedBox(height: 12),
            Field(
              _link,
              hint: 'https://…/relay/p/…',
              type: TextInputType.url,
              code: true,
              onDone: () => _run('look'),
              trail: Press(
                label: t('Paste'),
                onTap: () async {
                  final d = await Clipboard.getData(Clipboard.kTextPlain);
                  if (d?.text != null) _link.text = d!.text!.trim();
                },
                child: Padding(padding: const EdgeInsets.all(10), child: Icon(LucideIcons.clipboardPaste, size: 18, color: p.text3)),
              ),
            ),
            const SizedBox(height: 12),
            Btn(t('Open'), busy: _busy, onTap: () => _run('look')),
          ] else ...[
            Row(
              children: [
                _DuoFace(from, size: 50),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('${from['owner'] ?? ''}', style: T.h2.copyWith(color: p.text)),
                      Text(t('Their agent: {}', '${from['agent'] ?? ''}'), style: T.small.copyWith(color: p.text3)),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Text(
              t('Connect {} with {}? Nothing is shared by connecting: every message still asks you first.', Rafiq.i.name, _whose(from)),
              style: T.small.copyWith(color: p.text2, height: 1.45),
            ),
            const SizedBox(height: 12),
            Btn(t('Connect'), icon: LucideIcons.check, busy: _busy, onTap: from['mine'] == true ? null : () => _run('join')),
          ],
        ],
      ),
    );
  }
}

/// One person: what they may know, how much of a say the user wants, and everything the two agents said.
class _PersonSheet extends StatefulWidget {
  const _PersonSheet(this.c);
  final J c;
  @override
  State<_PersonSheet> createState() => _PersonSheetState();
}

class _PersonSheetState extends State<_PersonSheet> {
  late final J c = widget.c;
  late final _note = TextEditingController(text: '${c['note'] ?? ''}');
  late bool _free = c['mode'] == 'free';
  List<J>? _said;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final got = await Rafiq.i.people({'op': 'history', 'id': c['id']});
      if (!mounted) return;
      setState(() => _said = [for (final h in got['history'] is List ? got['history'] as List : const []) if (h is Map) asMap(h)]);
    } catch (_) {
      if (mounted) setState(() => _said = const []);
    }
  }

  Future<void> _set(J body) async {
    try {
      final got = await Rafiq.i.people({'op': 'set', 'id': c['id'], ...body});
      final bad = got['error'];
      if (mounted && bad is String && bad.isNotEmpty) toast(context, bad, bad: true);
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  Future<void> _remove() async {
    final ok = await confirm(
      context,
      t('Remove {}?', '${c['owner'] ?? ''}'),
      t('{} and {} stop writing to each other, on both sides. What was said is deleted here.', Rafiq.i.name, _whose(c)),
      t('Remove'),
      danger: true,
    );
    if (!ok || !mounted) return;
    try {
      final got = await Rafiq.i.people({'op': 'remove', 'id': c['id']});
      if (mounted) Navigator.of(context).pop(got);
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final said = _said;
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 20 + MediaQuery.paddingOf(context).bottom + MediaQuery.viewInsetsOf(context).bottom),
      children: [
        Row(
          children: [
            _DuoFace(c, size: 46),
            const SizedBox(width: 12),
            Expanded(child: Text(t('Their agent: {}', '${c['agent'] ?? ''}'), style: T.small.copyWith(color: p.text3))),
          ],
        ),
        const SizedBox(height: 14),
        Seg([t('Ask me first'), t('Answer by itself')], _free ? 1 : 0, (i) {
          setState(() => _free = i == 1);
          _set({'mode': _free ? 'free' : 'ask'});
        }),
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 7, 4, 0),
          child: Text(
            _free
                ? t('{} may answer plain text on its own. A file, or anything it wants to use, still asks you.', Rafiq.i.name)
                : t('You approve every message before {} sends it.', Rafiq.i.name),
            style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400, height: 1.4),
          ),
        ),
        const SizedBox(height: 14),
        Field(
          _note,
          label: t('What may they know?'),
          hint: t('My free times on weekdays, nothing else'),
          lines: 1,
          maxLines: 3,
          onDone: () {
            _set({'note': _note.text.trim()});
            FocusScope.of(context).unfocus();
            toast(context, t('Saved'), icon: LucideIcons.check);
          },
        ),
        Head(t('What they said'), count: said?.length),
        if (said == null)
          const Padding(padding: EdgeInsets.all(24), child: Center(child: SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))))
        else if (said.isEmpty)
          Padding(padding: const EdgeInsets.all(14), child: Text(t('Nothing said yet.'), textAlign: TextAlign.center, style: T.small.copyWith(color: p.text3)))
        else
          for (final h in said) _Said(h, c),
        const SizedBox(height: 18),
        Btn(t('Remove this person'), icon: LucideIcons.trash2, kind: Kind.danger, onTap: _remove),
      ],
    );
  }
}

class _Said extends StatelessWidget {
  const _Said(this.h, this.c);
  final J h, c;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final out = h['dir'] == 'out';
    final files = [for (final f in h['files'] is List ? h['files'] as List : const []) f is Map ? '${f['name'] ?? ''}' : '$f'];
    return Align(
      alignment: out ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
      child: Container(
        margin: const EdgeInsets.only(bottom: 8),
        constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * .8),
        padding: const EdgeInsets.fromLTRB(13, 9, 13, 10),
        decoration: BoxDecoration(color: out ? p.fill2 : p.fill, borderRadius: BorderRadius.circular(18)),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${out ? Rafiq.i.name : _whose(c)} · ${_ago(h['at'])}', style: T.tiny.copyWith(color: p.text3, fontSize: 10.5)),
            const SizedBox(height: 3),
            Text('${h['text'] ?? ''}', style: T.small.copyWith(color: p.text, fontSize: 14, height: 1.45)),
            if (files.isNotEmpty) ...[
              const SizedBox(height: 6),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(LucideIcons.paperclip, size: 12, color: p.text3),
                  const SizedBox(width: 5),
                  Flexible(child: Text(files.join(', '), style: T.tiny.copyWith(color: p.text3))),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}
