// Choosing things: a model (the phone's or a computer's), its effort, a project, how much an agent may do.
import 'package:flutter/material.dart';

import '../core/ai.dart';
import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../core/store.dart';
import '../ui/badge.dart';
import '../ui/zero.dart';
import 'providers.dart';
import 'rafiq_pages.dart' show rafiqSide;

/// A model that can be picked, wherever it runs.
class MRow {
  MRow({required this.pid, required this.pname, required this.id, required this.name, this.sub = '', this.efforts = const [], this.images = true, this.raw});
  final String pid, pname, id, name, sub;
  final List<String> efforts;
  final bool images;
  final J? raw;
  String get key => '$pid/$id';
}

List<MRow> phoneModels() => [
  for (final p in providers.where((p) => p.offers))
    for (final m in p.models) MRow(pid: p.id, pname: p.name, id: m, name: modelLabel(p.id, m), sub: m, efforts: effortsFor(p, m), images: p.wire != Wire.chatgptWeb && p.wire != Wire.geminiWeb && p.wire != Wire.museWeb),
];

List<MRow> hubModels(Hub h) => [
  for (final m in h.usable)
    MRow(
      pid: '${m['providerID']}',
      pname: h.providerNames['${m['providerID']}'] ?? '${m['providerID']}',
      id: '${m['id']}',
      name: '${m['name'] ?? m['id']}',
      sub: [if (m['context'] is num) t('{} context', count(m['context'] as num)), if (m['reasoning'] == true) t('thinks')].join(' · '),
      efforts: [for (final v in (m['variants'] as List? ?? const [])) if ('$v' != 'default') '$v'],
      images: (m['input'] as List?)?.contains('image') ?? true,
      raw: m,
    ),
];

String effortName(String? e) => switch (e) {
  null || '' || 'default' => t('Default'),
  'xhigh' => t('Extra high'),
  'min' => t('Lightest'), // ChatGPT's own name for its lightest thinking
  _ => t(e[0].toUpperCase() + e.substring(1)),
};

class Picked {
  Picked(this.row, this.effort);
  final MRow row;
  final String? effort;
  J get ref => {'providerID': row.pid, 'id': row.id, 'variant': ?effort};
}

/// The other choice on the same model page: Rafiq's own model, on its machine. The providers are one set; only
/// the choice is apart. [onPick] sets it and says whether it was taken (the page then closes).
class PickSide {
  PickSide({required this.label, required this.load, required this.onPick, this.current, this.effort, this.top, this.accent});
  final String label;
  final String? current, effort;
  final Future<List<MRow>> Function() load;
  final Future<bool> Function(BuildContext context, Picked got) onPick;
  final List<Widget> Function(BuildContext context, VoidCallback reload)? top;
  final Color Function(Pal p)? accent;
}

/// The one model page of the app: the phone's chats, a computer's threads and Rafiq all pick here, each keeping
/// its own choice. [load]: the rows come from somewhere slow (Rafiq's machine) and are asked again after the
/// providers were changed; with it the page also manages the providers, like the phone's own. [top]: extra rows
/// above the list (Rafiq's "Use my ChatGPT plan"), given a way to load the list again.
Future<Picked?> pickModel(
  BuildContext context,
  List<MRow> rows, {
  String? current,
  String? effort,
  bool phone = false,
  String? title,
  Future<List<MRow>> Function()? load,
  List<Widget> Function(BuildContext context, VoidCallback reload)? top,
  Color? accent,
  bool rafiqFirst = false,
}) {
  // the phone's own page also holds Rafiq's choice: one page, two choices (AFH's and Rafiq's)
  final other = phone && load == null ? rafiqSide() : null;
  return sheet<Picked>(context, full: true, title: title ?? (other != null ? t('Models') : t('Model')), (c) {
    final page = _Models(rows, current, effort, phone, load: load, top: top);
    final mine = accent == null ? page : Look(pal: c.p.withAccent(accent), child: page);
    return other == null ? mine : _Both(mine, other, rafiqFirst);
  });
}

/// AFH's model and Rafiq's on one page, a switch between them.
class _Both extends StatefulWidget {
  const _Both(this.mine, this.other, this.first);
  final Widget mine;
  final PickSide other;
  final bool first;
  @override
  State<_Both> createState() => _BothState();
}

class _BothState extends State<_Both> {
  late int _at = widget.first ? 1 : 0;
  late bool _seen = widget.first; // Rafiq's list is asked for only once it is opened

  @override
  Widget build(BuildContext context) {
    final o = widget.other;
    final theirs = _Models(
      const [],
      o.current,
      o.effort,
      true,
      load: o.load,
      top: o.top,
      onPick: (got) async {
        if (await o.onPick(context, got) && context.mounted) Navigator.pop(context);
      },
    );
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 12),
          child: Seg([t('AFH model'), o.label], _at, (i) => setState(() {
            _at = i;
            _seen |= i == 1;
          })),
        ),
        Expanded(
          child: IndexedStack(
            index: _at,
            children: [
              widget.mine,
              if (_seen) o.accent == null ? theirs : Look(pal: context.p.withAccent(o.accent!(context.p)), child: theirs) else const SizedBox(),
            ],
          ),
        ),
      ],
    );
  }
}

class _Models extends StatefulWidget {
  const _Models(this.rows, this.current, this.effort, this.phone, {this.load, this.top, this.onPick});
  final List<MRow> rows;
  final String? current, effort;
  final bool phone;
  final Future<List<MRow>> Function()? load;
  final List<Widget> Function(BuildContext context, VoidCallback reload)? top;
  final Future<void> Function(Picked got)? onPick; // instead of closing the page with it
  @override
  State<_Models> createState() => _ModelsState();
}

class _ModelsState extends State<_Models> {
  final _q = TextEditingController();
  late List<MRow> _rows = widget.rows;
  late bool _loading = widget.load != null;
  String? _loadError;
  MRow? get _on => _rows.where((r) => r.key == widget.current).firstOrNull;
  late String? _effort = widget.effort;
  String? _only; // one provider's models

  bool get _manages => widget.phone || widget.load != null;

  @override
  void initState() {
    super.initState();
    if (widget.load != null) _reload();
  }

  Future<void> _reload() async {
    final load = widget.load;
    if (load == null) return;
    setState(() {
      _loading = true;
      _loadError = null;
    });
    try {
      final got = await load();
      if (mounted) setState(() => _rows = got);
    } catch (e) {
      if (mounted) setState(() => _loadError = e is ApiError ? e.message : '$e');
    }
    if (mounted) setState(() => _loading = false);
  }

  /// The providers page, the same one as You → Models; what changed there is in the list on the way back.
  Future<void> _providers() async {
    await go(context, const ProvidersScreen());
    if (!mounted) return;
    if (widget.load != null) return _reload();
    setState(() => _rows = phoneModels());
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  List<String> get _favs => Settings.i.strings('favs');

  void _star(MRow r) {
    final f = [..._favs];
    f.contains(r.key) ? f.remove(r.key) : f.add(r.key);
    Settings.i.put('favs', f);
    Tap.light();
    setState(() {});
  }

  void _pick(MRow r) {
    final recent = [r.key, ...Settings.i.strings('recents').where((k) => k != r.key)].take(5).toList();
    Settings.i.put('recents', recent, quiet: true);
    final fits = r.efforts.contains(_effort) ? _effort : null;
    _done(Picked(r, fits));
  }

  void _done(Picked got) {
    final on = widget.onPick;
    on == null ? Navigator.pop(context, got) : on(got);
  }

  Widget _row(MRow r, {bool showProvider = false}) {
    final p = context.p;
    final on = r.key == widget.current;
    return Press(
      onTap: () => _pick(r),
      onLong: () => _star(r),
      scale: .985,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
        child: Row(
          children: [
            LogoBox(r.pid, name: r.pname, model: r.id, size: 38),
            const SizedBox(width: 13),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    r.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600),
                  ),
                  if (showProvider || r.sub.isNotEmpty)
                    Text(
                      showProvider ? r.pname : r.sub,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: T.small.copyWith(color: p.text2),
                    ),
                ],
              ),
            ),
            if (on && r.efforts.isNotEmpty)
              Padding(padding: const EdgeInsetsDirectional.only(start: 8), child: Text(effortName(_effort), style: T.small.copyWith(color: p.text2)))
            else if (r.efforts.isNotEmpty)
              Padding(padding: const EdgeInsetsDirectional.only(start: 8), child: Icon(LucideIcons.gauge, size: 15, color: p.text3)),
            Ic(_favs.contains(r.key) ? LucideIcons.bookmarkCheck : LucideIcons.bookmark, size: 36, icon_: 16, color: _favs.contains(r.key) ? p.accent : p.text3, onTap: () => _star(r), tip: t('Favorite')),
            SizedBox(width: 18, child: on ? Icon(LucideIcons.check, size: 18, color: p.text) : null),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final q = _q.text.trim().toLowerCase();
    var rows = _rows;
    if (q.isNotEmpty) rows = [for (final r in rows) if (q.split(' ').every((w) => '${r.name} ${r.id} ${r.pname}'.toLowerCase().contains(w))) r];
    if (_only != null) rows = [for (final r in rows) if (r.pid == _only) r];
    final pids = <String, String>{for (final r in _rows) r.pid: r.pname};
    final favs = [for (final k in _favs) ..._rows.where((r) => r.key == k)];
    final recents = [for (final k in Settings.i.strings('recents')) ..._rows.where((r) => r.key == k && !_favs.contains(k))].take(3).toList();
    final plain = q.isEmpty && _only == null;
    final on = _on;
    final items = <Widget>[
      ...?widget.top?.call(context, _reload),
      if (plain && favs.isNotEmpty) ...[_h(t('Favorites')), _card([for (final r in favs) _row(r, showProvider: true)])],
      if (plain && recents.isNotEmpty) ...[_h(t('Recent')), _card([for (final r in recents) _row(r, showProvider: true)])],
    ];
    for (final e in pids.entries) {
      final mine = [for (final r in rows) if (r.pid == e.key) r];
      if (mine.isEmpty) continue;
      items.add(_h(e.value, logo: e.key));
      items.add(_card([for (final r in mine) _row(r)]));
    }
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 10),
          child: Field(_q, hint: t('Search models'), icon: LucideIcons.search, onChanged: (_) => setState(() {})),
        ),
        if (pids.length > 1)
          SizedBox(
            height: 36,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: gutter),
              children: [
                Pill(t('All'), on: _only == null, onTap: () => setState(() => _only = null)),
                for (final e in pids.entries) ...[
                  const SizedBox(width: 7),
                  Pill(
                    e.value,
                    lead: Logo(e.key, name: e.value, size: 15, color: _only == e.key ? p.onInv : null),
                    on: _only == e.key,
                    onTap: () => setState(() => _only = _only == e.key ? null : e.key),
                  ),
                ],
              ],
            ),
          ),
        Fold(
          open: on != null && on.efforts.isNotEmpty && q.isEmpty,
          child: on == null || on.efforts.isEmpty
              ? const SizedBox()
              : Padding(
                  padding: const EdgeInsets.fromLTRB(gutter, 12, gutter, 2),
                  child: Panel(
                    color: p.fill,
                    border: Colors.transparent,
                    pad: const EdgeInsets.fromLTRB(14, 11, 14, 13),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(t('Effort for {}', on.name), style: T.label.copyWith(color: p.text2)),
                        const SizedBox(height: 9),
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: [
                            for (final e in [null, ...on.efforts])
                              Pill(
                                effortName(e),
                                on: _effort == e,
                                dense: false,
                                onTap: () {
                                  setState(() => _effort = e);
                                  _done(Picked(on, e));
                                },
                              ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
        ),
        Expanded(
          child: _loading && _rows.isEmpty
              ? const Center(child: Pulse(size: 22))
              : _loadError != null && _rows.isEmpty
              ? SingleChildScrollView(child: Empty(LucideIcons.cloudOff, t('Couldn\'t open it'), _loadError!, action: t('Try again'), onTap: _reload))
              : ListView.builder(
                  padding: EdgeInsets.only(top: 4, bottom: 20 + MediaQuery.paddingOf(context).bottom),
                  itemCount: items.length + 1,
                  itemBuilder: (c, i) => i < items.length
                      ? items[i]
                      : Padding(
                          padding: const EdgeInsets.fromLTRB(gutter, 16, gutter, 0),
                          child: _rows.isEmpty
                              ? Empty(
                                  LucideIcons.keyRound,
                                  t('No models yet'),
                                  _manages ? t('Sign in to a provider or paste its key, and its models show up here.') : t('Add a provider in AFH on that computer.'),
                                  action: _manages ? t('Add a provider') : null,
                                  onTap: _providers,
                                )
                              : rows.isEmpty && !plain
                              ? Empty(LucideIcons.searchX, t('Nothing found'), t('No model matches "{}".', _q.text.trim()))
                              : (_manages ? Btn(t('Providers and models'), icon: LucideIcons.slidersHorizontal, kind: Kind.soft, onTap: _providers) : const SizedBox()),
                        ),
                ),
        ),
      ],
    );
  }

  Widget _h(String s, {String? logo}) => Padding(
    padding: const EdgeInsets.fromLTRB(gutter + 4, 18, gutter + 4, 8),
    child: Text(s, style: T.label.copyWith(color: context.p.text2, fontSize: 13.5)),
  );

  Widget _card(List<Widget> rows) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: gutter),
    child: Group(children: rows),
  );
}

// ---- how much the agent may do ----

const modes = <String, (IconData, String, String)>{
  'ask': (LucideIcons.shield, 'Ask first', 'You approve file edits and commands'),
  'full': (LucideIcons.zap, 'Full access', 'Edits files and runs commands freely'),
  'bypass': (LucideIcons.shieldOff, 'Bypass permissions', 'Never asks you about anything'),
  'readonly': (LucideIcons.eye, 'Read only', 'Reads and searches, never edits or runs'),
};

(IconData, String, String) modeOf_(String m) => modes[m] ?? modes['ask']!;

Future<String?> pickMode(BuildContext context, String current) async {
  String? got;
  await actions(context, title: t('What it may do'), [
    for (final e in modes.entries) Act(t(e.value.$2), e.value.$1, () => got = e.key, sub: t(e.value.$3), on: e.key == current),
  ]);
  // the first time the mode that never asks is picked, it says once what Full access still asked about
  if (got == 'bypass' && current != 'bypass' && !Settings.i.flag('seen.bypass') && context.mounted) {
    final ok = await confirm(
      context,
      t('Never be asked?'),
      t('Full access still stops for three things: a command that names an address only a web page gave, reading a secrets file (.env), and a vault item of another project. Bypass permissions stops for none of them. A vault item you marked “ask me first” still asks.'),
      t('Bypass permissions'),
      danger: true,
    );
    if (!ok) return null;
    Settings.i.put('seen.bypass', true, quiet: true);
  }
  return got;
}

Future<String?> pickAgent(BuildContext context, Hub h, String? current) async {
  String? got;
  await actions(context, title: t('Agent'), [
    for (final a in h.agents)
      if (a['hidden'] != true && a['mode'] != 'subagent')
        Act(
          '${a['name'] ?? a['id']}'.replaceFirstMapped(RegExp('^.'), (m) => m[0]!.toUpperCase()),
          switch ('${a['id']}') { 'plan' => LucideIcons.map, 'delegate' => LucideIcons.network, 'redteam' => LucideIcons.shieldAlert, 'ask' => LucideIcons.messageCircleQuestionMark, _ => LucideIcons.hammer },
          () => got = '${a['id']}',
          sub: '${a['description'] ?? ''}',
          on: a['id'] == current,
        ),
  ]);
  return got;
}

/// A project on a computer. Null: nothing picked.
/// Ask for a name, and that is the whole of making a project: the computer makes its folder. Null when given up.
Future<String?> newProject(BuildContext context, Hub h) async {
  final name = await askText(context, t('New project on {}', h.computer.name), hint: t('Its name, like: shop'), action: t('Create'));
  if (name == null || name.trim().isEmpty) return null;
  try {
    return await h.newProject(name);
  } on ApiError catch (e) {
    if (context.mounted) toast(context, e.message, bad: true);
  } catch (e) {
    if (context.mounted) toast(context, '$e', bad: true);
  }
  return null;
}

Future<String?> pickProject(BuildContext context, Hub h, String? current) => sheet<String>(
  context,
  title: t('Project on {}', h.computer.name),
  (c) => ListenableBuilder(
    listenable: h,
    builder: (c, _) => ListView(
      shrinkWrap: true,
      padding: EdgeInsets.only(bottom: 14 + MediaQuery.paddingOf(c).bottom),
      children: [
        Tile(
          t('New project'),
          sub: t('Just give it a name'),
          lead: const Square(LucideIcons.folderPlus, ink: true),
          onTap: () async {
            final d = await newProject(c, h);
            if (d != null && c.mounted) Navigator.pop(c, d);
          },
        ),
        for (final d in h.projects)
          Tile(
            baseName(d),
            sub: parentOf(d),
            subMax: 1,
            lead: Square(LucideIcons.folder, color: d == current ? c.p.accent : null),
            trail: d == current ? Icon(LucideIcons.check, size: 18, color: c.p.accent) : null,
            onTap: () => Navigator.pop(c, d),
          ),
        Tile(
          t('A folder already on {}', h.computer.name),
          sub: t('By its path'),
          lead: const Square(LucideIcons.folderSearch),
          onTap: () async {
            final path = await askText(c, t('Folder on {}', h.computer.name), hint: r'C:\Projects\shop', action: t('Add'));
            if (path == null || path.isEmpty) return;
            try {
              await h.pc.post('/api/projects', {'path': path});
              await h.reloadSettings();
              if (c.mounted && h.projects.isNotEmpty) Navigator.pop(c, h.projects.first);
            } catch (e) {
              if (c.mounted) toast(c, '$e', bad: true);
            }
          },
        ),
      ],
    ),
  ),
);

/// The folder a project is in, without giving the whole path away.
String parentOf(String d) {
  final parts = d.split(RegExp(r'[\\/]')).where((s) => s.isNotEmpty).toList();
  if (parts.length < 2) return d;
  final up = parts.sublist(0, parts.length - 1);
  return up.length > 2 ? '…/${up.sublist(up.length - 2).join('/')}' : up.join('/');
}

/// A computer that's online. Skips the question when there's only one.
Future<Hub?> pickComputer(BuildContext context, {String? current}) async {
  final list = Hubs.i.online.toList();
  if (list.length == 1) return list.first;
  Hub? got;
  await actions(context, title: t('Computer'), [
    for (final h in list) Act(h.computer.name, LucideIcons.monitor, () => got = h, sub: t('{} projects', h.projects.length), on: h.computer.id == current),
  ]);
  return got;
}
