// "New work", one sheet over home: where it runs (your devices by their names, this phone, or leave it to Rafiq),
// which project there (by its name), and what you want. Everything rarer waits behind "More options".
import 'dart:async';

import 'package:flutter/material.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/native.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/runs.dart';
import '../core/store.dart';
import '../ui/media.dart';
import '../ui/next.dart';
import '../ui/zero.dart';
import 'chat.dart';
import 'compose.dart';
import 'computer.dart' show rememberPlace, deviceIcon;
import 'pick.dart';
import 'providers.dart';
import 'rafiq.dart';
import 'talk.dart';
import 'thread.dart';

/// Opens the sheet. [text] is what was already written in the box. With [hub] (and [dir]) the place is chosen.
Future<void> openNew(BuildContext context, {String? text, Hub? hub, String? dir}) =>
    sheet<void>(context, title: t('New work'), (_) => _NewWork(from: context, text: text, hub: hub, dir: dir));

class _NewWork extends StatefulWidget {
  const _NewWork({required this.from, this.text, this.hub, this.dir});

  /// The page under the sheet: what is started opens over it once the sheet is gone.
  final BuildContext from;
  final String? text, dir;
  final Hub? hub;
  @override
  State<_NewWork> createState() => _NewWorkState();
}

class _NewWorkState extends State<_NewWork> {
  late final _text = TextEditingController(text: widget.text ?? '');

  /// 'rafiq', 'phone', or a computer's id.
  late String _where;
  String? _dir;
  bool _busy = false;

  bool get _rafiq => Rafiq.i.host != null && Rafiq.i.online;
  Hub? get _hub => Hubs.i.online.where((h) => h.computer.id == _where).firstOrNull;

  @override
  void initState() {
    super.initState();
    final last = Settings.i.str('last.where');
    final lastPc = Hubs.i.online.where((h) => h.computer.id == Settings.i.str('last.computer')).firstOrNull ?? Hubs.i.online.firstOrNull;
    _where = widget.hub != null
        ? widget.hub!.computer.id
        : last == 'rafiq' && _rafiq
        ? 'rafiq'
        : last == 'computer' && lastPc != null
        ? lastPc.computer.id
        : last == 'phone'
        ? 'phone'
        : (_rafiq ? 'rafiq' : (lastPc?.computer.id ?? 'phone'));
    _dir = widget.dir;
    _place();
    _text.addListener(_redraw);
    Hubs.i.addListener(_redraw);
  }

  /// The project it starts on: the one you used last on that computer.
  void _place() {
    final h = _hub;
    if (h == null) return;
    if (_dir != null && h.projects.contains(_dir)) return;
    final last = Settings.i.str('last.dir.${h.computer.id}');
    _dir = h.projects.contains(last) ? last : (h.sessions.map(dirOf).where(h.projects.contains).firstOrNull ?? h.projects.firstOrNull);
  }

  void _redraw() => mounted ? setState(() {}) : null;

  @override
  void dispose() {
    Hubs.i.removeListener(_redraw);
    _text.dispose();
    super.dispose();
  }

  void _pick(String where) {
    Tap.tick();
    setState(() {
      _where = where;
      _dir = null;
      _place();
    });
    Settings.i.put('last.where', where == 'rafiq' || where == 'phone' ? where : 'computer', quiet: true);
    if (where != 'rafiq' && where != 'phone') Settings.i.put('last.computer', where, quiet: true);
  }

  /// Leaves the sheet and opens [page] over what was under it.
  void _leave(void Function(BuildContext from) then) {
    final from = widget.from;
    Navigator.of(context).pop();
    if (from.mounted) then(from);
  }

  Future<void> _start() async {
    final text = _text.text.trim();
    if (text.isEmpty || _busy) return;
    Tap.mid();
    Snd.send();
    if (_where == 'rafiq') {
      _leave((from) => unawaited(openRafiq(from)));
      unawaited(Rafiq.i.send(text).catchError((Object _) {}));
      return;
    }
    if (_where == 'phone') {
      if (firstModel() == null) return _leave((from) => go(from, const ProvidersScreen()));
      final c = newChat();
      sendTo(c, text, const []);
      if (!Settings.i.flag('asked.notify')) {
        Settings.i.put('asked.notify', true, quiet: true);
        Runs.i.of(c.id)?.whenDone(Notify.allowed);
      }
      return _leave((from) => go(from, ChatScreen(c)));
    }
    final h = _hub;
    if (h == null) return toast(context, t('That computer is not online'), bad: true);
    if (_dir == null) {
      final d = h.projects.isEmpty ? await newProject(context, h) : await pickProject(context, h, null);
      if (d == null || !mounted) return;
      _dir = d;
    }
    setState(() => _busy = true);
    try {
      final mode = Settings.i.str('last.mode');
      final s = await h.create(dir: _dir!, mode: mode.isEmpty ? null : mode);
      final sid = '${s['id']}';
      rememberPlace(h, _dir!);
      unawaited(Notify.allowed());
      final store = h.thread(sid);
      unawaited(store.send(text).catchError((Object e) => store.fail('$e', text)));
      if (!mounted) return;
      _leave((from) => openThread(from, h, sid));
    } catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final h = _hub;
    final text = _text.text.trim();
    Widget label(String s) => Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(4, 18, 4, 9),
      child: Text(s, style: T.label.copyWith(fontSize: 12.5, fontWeight: FontWeight.w600, color: p.text3)),
    );
    Widget quiet(String s, IconData icon, VoidCallback onTap) => Press(
      onTap: onTap,
      scale: .96,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 8),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 15, color: p.text3),
            const SizedBox(width: 6),
            Text(s, style: T.small.copyWith(fontSize: 12.5, fontWeight: FontWeight.w500, color: p.text2)),
          ],
        ),
      ),
    );
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 14 + MediaQuery.paddingOf(context).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsetsDirectional.fromSTEB(4, 2, 4, 9),
            child: Text(t('Where?'), style: T.label.copyWith(fontSize: 12.5, fontWeight: FontWeight.w600, color: p.text3)),
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final x in Hubs.i.online) Opt(x.computer.name, icon: deviceIcon(x.computer), on: _where == x.computer.id, onTap: () => _pick(x.computer.id)),
              Opt(t('This phone'), icon: LucideIcons.smartphone, on: _where == 'phone', onTap: () => _pick('phone')),
              if (_rafiq) Opt(t('Leave it to {}', Rafiq.i.name), on: _where == 'rafiq', dot: true, onTap: () => _pick('rafiq')),
            ],
          ),
          // which project, by its name: only where projects live
          AnimatedSize(
            duration: const Duration(milliseconds: 320),
            curve: ease,
            alignment: Alignment.topCenter,
            child: h == null
                ? const SizedBox(width: double.infinity)
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      label(t('Which project?')),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final d in h.projects.take(8)) Opt(baseName(d), on: _dir == d, onTap: () => setState(() => _dir = d)),
                          if (h.projects.length > 8)
                            Opt(
                              t('More…'),
                              onTap: () async {
                                final d = await pickProject(context, h, _dir);
                                if (d != null && mounted) setState(() => _dir = d);
                              },
                            ),
                          Opt(
                            t('New project'),
                            plus: true,
                            onTap: () async {
                              final d = await newProject(context, h);
                              if (d != null && mounted) setState(() => _dir = d);
                            },
                          ),
                        ],
                      ),
                    ],
                  ),
          ),
          label(t('What do you want?')),
          Container(
            constraints: const BoxConstraints(minHeight: 54),
            padding: const EdgeInsets.symmetric(horizontal: 16),
            decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(18)),
            alignment: AlignmentDirectional.centerStart,
            child: TextField(
              controller: _text,
              autofocus: widget.text == null,
              minLines: 1,
              maxLines: 5,
              textCapitalization: TextCapitalization.sentences,
              textDirection: writeDir(_text.text),
              cursorColor: p.text,
              style: T.body.copyWith(color: p.text, fontSize: 15, fontWeight: FontWeight.w500, height: 1.4),
              decoration: InputDecoration(
                isDense: true,
                border: InputBorder.none,
                contentPadding: const EdgeInsets.symmetric(vertical: 16),
                hintText: _where == 'rafiq' ? t('Say it, and {} picks the place', Rafiq.i.name) : (_where == 'phone' ? t('Ask anything…') : t('Fix the sign-up page on phones…')),
                hintStyle: T.body.copyWith(color: p.text3, fontSize: 15, fontWeight: FontWeight.w500, height: 1.4),
              ),
            ),
          ),
          const SizedBox(height: 18),
          Btn(t('Start'), busy: _busy, onTap: text.isEmpty ? null : _start),
          const SizedBox(height: 6),
          Center(
            child: Wrap(
              alignment: WrapAlignment.center,
              spacing: 4,
              children: [
                quiet(t('Photos and files'), LucideIcons.paperclip, () async {
                  final got = await addSheet(context);
                  if (got.isEmpty || !mounted) return;
                  _leave((from) => compose(from, hub: _hub, dir: _dir, text: text.isEmpty ? null : text, files: got, where: _hub != null ? 1 : 0));
                }),
                quiet(t('More options'), LucideIcons.slidersHorizontal, () => _leave((from) => compose(from, hub: _hub, dir: _dir, text: text.isEmpty ? null : text, where: _where == 'phone' ? 0 : (_hub != null ? 1 : null)))),
                quiet(t('Talk out loud'), LucideIcons.audioLines, () => _leave((from) => firstModel() == null ? go(from, const ProvidersScreen()) : go(from, TalkScreen(newChat()), over: true))),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// One choice among a few, by its name: a soft pill that turns to ink when it is the one.
class Opt extends StatelessWidget {
  const Opt(this.label, {super.key, this.on = false, this.dot = false, this.plus = false, this.icon, this.onTap});
  final String label;
  final IconData? icon;
  final bool on, dot, plus;
  final VoidCallback? onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: onTap,
      scale: .95,
      label: label,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 220),
        curve: ease,
        height: 42,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        decoration: BoxDecoration(color: on ? p.inv : p.fill, borderRadius: BorderRadius.circular(21)),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (dot) ...[Container(width: 8, height: 8, decoration: BoxDecoration(color: p.ember, shape: BoxShape.circle)), const SizedBox(width: 8)],
            if (icon != null) ...[Icon(icon, size: 17, color: on ? p.onInv : p.text2), const SizedBox(width: 8)],
            if (plus) ...[Icon(LucideIcons.plus, size: 15, color: on ? p.onInv : p.text2), const SizedBox(width: 5)],
            Flexible(
              child: Text(label, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(fontSize: 14, fontWeight: FontWeight.w500, color: on ? p.onInv : p.text)),
            ),
          ],
        ),
      ),
    );
  }
}
