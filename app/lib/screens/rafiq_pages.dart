// Rafiq's other pages: the apps it can use, its routines, what it remembers, and who it is.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/l10n.dart';
import '../core/line.dart';
import '../core/signin.dart' show HostPlanSignIn, closeSignInPage, openSignInPage;
import '../core/native.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/store.dart';
import '../ui/composer.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';
import '../ui/rafiq_cast.dart';
import '../ui/rafiq_face.dart';
import '../ui/rafiq_moves.dart';
import 'rafiq.dart';
import 'pick.dart';
import 'rafiq_more.dart';
import 'rafiq_office.dart';
import 'rafiq_original.dart';

void _oops(BuildContext context, Object e) {
  if (context.mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
}

// ---- apps ------------------------------------------------------------------------------------

Map<String, String>? _marks;
Future<void> _loadMarks() async {
  if (_marks != null) return;
  try {
    _marks = Map<String, String>.from(jsonDecode(await rootBundle.loadString('assets/apps.json')) as Map);
  } catch (_) {
    _marks = {};
  }
}

Color _appColour(J c) {
  final s = '${c['color'] ?? ''}';
  final n = s.length == 7 && s.startsWith('#') ? int.tryParse(s.substring(1), radix: 16) : null;
  if (n != null) return Color(0xFF000000 | n);
  final h = ('${c['name'] ?? c['id']}'.codeUnits.fold<int>(7, (a, b) => (a * 31 + b) & 0xFFFF)) % 360;
  return HSLColor.fromAHSL(1, h.toDouble(), .55, .48).toColor();
}

/// An app's mark: its logo on its own colour, or its initials.
class AppMark extends StatelessWidget {
  const AppMark(this.c, {super.key, this.size = 46});
  final J c;
  final double size;
  @override
  Widget build(BuildContext context) {
    final colour = _appColour(c);
    final ink = colour.computeLuminance() > .6 ? const Color(0xFF111316) : Colors.white;
    final logo = '${c['logo'] ?? ''}';
    final svg = _marks?[logo];
    final name = '${c['name'] ?? '?'}'.replaceAll(RegExp(r'[^\p{L}\p{N} ]', unicode: true), ' ').trim();
    final letters = name.split(RegExp(r'\s+')).where((w) => w.isNotEmpty).take(2).map((w) => w.characters.first).join().toUpperCase();
    return Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color.lerp(colour, Colors.white, .16)!, colour, Color.lerp(colour, Colors.black, .18)!]),
        borderRadius: BorderRadius.circular(size * .3),
        boxShadow: [BoxShadow(color: colour.withValues(alpha: .35), blurRadius: size * .3, offset: Offset(0, size * .1))],
      ),
      child: svg != null
          ? SvgPicture.string(svg, width: size * .52, height: size * .52, colorFilter: ColorFilter.mode(ink, BlendMode.srcIn))
          : Text(letters.isEmpty ? '?' : letters, style: TextStyle(fontFamily: 'Geist', fontSize: size * (letters.length > 1 ? .34 : .44), height: 1, fontWeight: FontWeight.w700, color: ink)),
    );
  }
}

const _catShort = {
  'google': 'Google',
  'hubs': 'Hubs',
  'talk': 'Mail and chat',
  'work': 'Work',
  'business': 'Business',
  'money': 'Money',
  'design': 'Design',
  'life': 'Everyday',
  'knowledge': 'Web and data',
  'dev': 'Code',
};

String _catName(J c) => t(_catShort['${c['id']}'] ?? '${c['name']}');

class RafiqAppsPage extends StatefulWidget {
  const RafiqAppsPage({super.key, required this.accent});
  final Color accent;
  @override
  State<RafiqAppsPage> createState() => _RafiqAppsPageState();
}

class _RafiqAppsPageState extends State<RafiqAppsPage> with WidgetsBindingObserver {
  J? _data;
  String? _error;
  String _cat = 'all', _q = '';
  final _search = TextEditingController();
  Timer? _poll;
  String? _waitingFor;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _loadMarks().then((_) => mounted ? setState(() {}) : null);
    _load();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _poll?.cancel();
    _search.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _load(); // back from the app's sign-in page
  }

  Future<void> _load() async {
    try {
      final got = await Rafiq.i.appsDo({'op': 'list'});
      if (!mounted) return;
      _take(got);
    } catch (e) {
      if (mounted) setState(() => _error = e is ApiError ? e.message : '$e');
    }
  }

  void _take(J got) {
    final apps = asMap(got['apps']);
    if (apps.isEmpty) return;
    setState(() {
      _data = apps;
      _error = null;
    });
    // someone is at an app's sign-in page: look again shortly, and say so when it lands
    final w = _waitingFor;
    if (w != null) {
      final c = _all.where((c) => c['id'] == w).firstOrNull;
      final st = '${c?['state']}';
      if (st == 'connected' || st == 'connecting') {
        _waitingFor = null;
        unawaited(closeSignInPage());
        Tap.heavy();
        Rafiq.i.joy.value++;
        toast(context, t('{} is connected.', '${c?['name']}'), icon: LucideIcons.check);
        unawaited(Rafiq.i.refresh());
      } else if (st != 'signing-in') {
        _waitingFor = null;
        final why = '${c?['error'] ?? ''}';
        if (why.isNotEmpty && why != 'Cancelled') toast(context, why, bad: true);
      }
    }
    _poll?.cancel();
    if (_all.any((c) => c['state'] == 'signing-in' || c['state'] == 'connecting')) _poll = Timer(const Duration(milliseconds: 1800), _load);
  }

  List<J> get _all => asList(_data?['connectors']);

  Future<void> _connect(J c, {String token = ''}) async {
    Tap.mid();
    try {
      final got = await Rafiq.i.appsDo({'op': 'connect', 'id': c['id'], if (token.isNotEmpty) 'token': token});
      if (!mounted) return;
      final url = '${got['url'] ?? ''}';
      if (url.isNotEmpty) {
        _waitingFor = '${c['id']}';
        final u = Uri.parse(url);
        await openSignInPage(u);
      } else if (got['connected'] == true) {
        Tap.heavy();
        Rafiq.i.joy.value++;
        if (mounted) toast(context, t('{} is connected.', '${c['name']}'), icon: LucideIcons.check);
        unawaited(Rafiq.i.refresh());
      }
      if (mounted) _take(got);
    } catch (e) {
      if (mounted) _oops(context, e);
      unawaited(_load());
    }
  }

  Future<void> _do(J body) async {
    try {
      final got = await Rafiq.i.appsDo(body);
      if (mounted) _take(got);
      unawaited(Rafiq.i.refresh());
    } catch (e) {
      if (mounted) _oops(context, e);
    }
  }

  /// An app that is not in the list: its address is enough. AFH finds out how it signs in. The same address can be
  /// added once for each account, each with a name of its own.
  Future<void> _byAddress([String? typed]) async {
    final got = await sheet<(String, String)>(
      context,
      title: t('Add an app by its address'),
      (ctx) => Look(
        pal: ctx.p.withAccent(rafiqInk(widget.accent, ctx.p)),
        child: AppAddressSheet(address: typed ?? '', accent: widget.accent, have: [for (final c in _all) if (c['custom'] == true && c['state'] != 'off') c]),
      ),
    );
    if (got == null || !mounted) return;
    final (url, name) = got;
    FocusManager.instance.primaryFocus?.unfocus();
    if (typed != null) {
      _search.clear();
      setState(() => _q = '');
    }
    Tap.mid();
    try {
      var got = await Rafiq.i.appsDo({'op': 'custom', 'url': url, 'name': name});
      if (!mounted) return;
      if (got['needs'] == 'token') {
        final token = (await askText(context, t('This app wants an access token'), hint: t('Paste the token from the app'), action: t('Connect')))?.trim() ?? '';
        if (token.isEmpty || !mounted) return;
        got = await Rafiq.i.appsDo({'op': 'custom', 'url': url, 'name': name, 'token': token});
        if (!mounted) return;
      }
      final link = '${got['url'] ?? ''}';
      if (link.isNotEmpty) {
        _waitingFor = '${got['id'] ?? ''}';
        final u = Uri.parse(link);
        await openSignInPage(u);
      } else if (got['connected'] == true) {
        Tap.heavy();
        Rafiq.i.joy.value++;
        if (mounted) toast(context, t('Connected.'), icon: LucideIcons.check);
        unawaited(Rafiq.i.refresh());
      }
      if (mounted) _take(got);
    } catch (e) {
      if (mounted) _oops(context, e);
      unawaited(_load());
    }
  }

  void _open(J c) {
    sheet<void>(
      context,
      (ctx) => Look(
        pal: ctx.p.withAccent(rafiqInk(widget.accent, ctx.p)),
        child: _AppSheet(c, accent: widget.accent, google: asMap(_data?['google']), onConnect: (token) => _connect(c, token: token), onDo: _do),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final a = widget.accent;
    final r = Rafiq.i;
    if (_data == null) {
      return _error != null ? Center(child: Empty(LucideIcons.cloudOff, t('Couldn\'t open it'), _error!, action: t('Try again'), onTap: _load)) : const Center(child: Pulse(size: 22));
    }
    final all = _all;
    final mine = [for (final c in all) if (c['state'] != 'off') c];
    final cats = [for (final c in asList(_data!['categories'])) if (all.any((x) => x['category'] == c['id'])) c];
    final q = _q.trim().toLowerCase();
    final address = q.startsWith('http://') || q.startsWith('https://'); // an address, not a name: it is connected as typed
    final shown = [
      for (final c in all)
        if (c['state'] == 'off' || q.isNotEmpty)
          if (q.isEmpty ? (_cat == 'all' || c['category'] == _cat) : ('${c['name']}'.toLowerCase().contains(q) || '${c['description'] ?? ''}'.toLowerCase().contains(q))) c,
    ];
    final more = q.isEmpty ? const <J>[] : [for (final m in asList(_data!['more'])) if ('${m['name']}'.toLowerCase().contains(q)) m];
    return CustomScrollView(
      physics: const BouncingScrollPhysics(parent: AlwaysScrollableScrollPhysics()),
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      slivers: [
        if (mine.isNotEmpty)
          SliverToBoxAdapter(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(gutter + 4, 6, gutter, 10),
                  child: Text(t('{} can use', r.name), style: T.label.copyWith(color: p.text2)),
                ),
                SizedBox(
                  height: 96,
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: gutter),
                    itemCount: mine.length,
                    separatorBuilder: (_, _) => const SizedBox(width: 10),
                    itemBuilder: (_, i) => _Plugged(mine[i], accent: a, onTap: () => _open(mine[i])),
                  ),
                ),
              ],
            ),
          ),
        SliverToBoxAdapter(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(gutter, 12, gutter, 10),
            child: Field(_search, hint: t('Search {} apps…', all.length + asList(_data!['more']).length), icon: LucideIcons.search, onChanged: (v) => setState(() => _q = v)),
          ),
        ),
        if (q.isEmpty)
          SliverToBoxAdapter(
            child: SizedBox(
              height: 40,
              child: ListView(
                scrollDirection: Axis.horizontal,
                padding: const EdgeInsets.symmetric(horizontal: gutter),
                children: [
                  Pill(t('All'), on: _cat == 'all', onTap: () => setState(() => _cat = 'all')),
                  for (final c in cats) Padding(padding: const EdgeInsetsDirectional.only(start: 8), child: Pill(_catName(c), on: _cat == c['id'], max: 260, onTap: () => setState(() => _cat = '${c['id']}'))),
                ],
              ),
            ),
          ),
        SliverPadding(
          padding: const EdgeInsets.fromLTRB(gutter, 14, gutter, 10),
          sliver: SliverGrid.builder(
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(crossAxisCount: 2, mainAxisSpacing: 10, crossAxisSpacing: 10, mainAxisExtent: 148),
            itemCount: shown.length,
            itemBuilder: (_, i) => _AppCard(shown[i], accent: a, onTap: () => _open(shown[i]), key: ValueKey(shown[i]['id'])),
          ),
        ),
        if (shown.isEmpty && more.isEmpty)
          SliverToBoxAdapter(
            child: address
                ? Empty(LucideIcons.link, t('An app at this address'), t('{} connects to it and finds out how it signs in.', r.name))
                : Empty(LucideIcons.search, t('Nothing by that name'), t('{} can still reach it through its browser, or through a hub like Zapier.', r.name)),
          ),
        if (more.isEmpty)
          SliverToBoxAdapter(
            child: Padding(
              padding: EdgeInsets.fromLTRB(gutter, 4, gutter, 30 + MediaQuery.paddingOf(context).bottom),
              child: address
                  ? Btn(t('Connect'), icon: LucideIcons.link, accent: true, onTap: () => _byAddress(_q.trim()))
                  : Btn(t('Add an app by its address'), icon: LucideIcons.link, kind: Kind.soft, onTap: _byAddress),
            ),
          ),
        if (more.isNotEmpty)
          SliverToBoxAdapter(
            child: Padding(
              padding: EdgeInsets.fromLTRB(gutter, 4, gutter, 30 + MediaQuery.paddingOf(context).bottom),
              child: Group(
                title: t('Through a hub'),
                note: t('These come with Zapier, Make, Pipedream or IFTTT: connect one of them and {} reaches these too.', r.name),
                children: [
                  for (final m in more.take(12))
                    Tile(
                      '${m['name']}',
                      lead: AppMark(m, size: 34),
                      onTap: () => setState(() {
                        _search.clear();
                        _q = '';
                        _cat = 'hubs';
                      }),
                      arrow: true,
                    ),
                ],
              ),
            ),
          ),
      ],
    );
  }
}

String _stateWords(String s) => switch (s) {
  'connected' => t('Connected'),
  'paused' => t('Switched off'),
  'signing-in' => t('Waiting for your sign-in'),
  'connecting' => t('Connecting…'),
  'signin' => t('Sign in again'),
  'error' => t('Something is wrong'),
  _ => '',
};

class _Plugged extends StatelessWidget {
  const _Plugged(this.c, {required this.accent, required this.onTap});
  final J c;
  final Color accent;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final st = '${c['state']}';
    final ok = st == 'connected';
    final bad = st == 'error' || st == 'signin';
    return Press(
      onTap: onTap,
      child: SizedBox(
        width: 78,
        child: Column(
          children: [
            Stack(
              clipBehavior: Clip.none,
              children: [
                Opacity(opacity: st == 'paused' ? .45 : 1, child: AppMark(c, size: 56)),
                PositionedDirectional(
                  end: -3,
                  bottom: -3,
                  child: Container(
                    width: 18,
                    height: 18,
                    decoration: BoxDecoration(color: ok ? accent : (bad ? p.bad : p.fill2), shape: BoxShape.circle, border: Border.all(color: p.bg, width: 2.5)),
                    child: ok
                        ? Icon(LucideIcons.check, size: 10, color: onRafiq(accent))
                        : bad
                        ? const Icon(LucideIcons.x, size: 10, color: Colors.white)
                        : null,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text('${c['name']}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text)),
            if (!ok) Text(_stateWords(st), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: bad ? p.bad : p.text3, fontSize: 10, fontWeight: FontWeight.w400)),
          ],
        ),
      ),
    );
  }
}

class _AppCard extends StatelessWidget {
  const _AppCard(this.c, {super.key, required this.accent, required this.onTap});
  final J c;
  final Color accent;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final colour = _appColour(c);
    final st = '${c['state']}';
    return Press(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.all(13),
        decoration: BoxDecoration(
          color: p.surface,
          borderRadius: BorderRadius.circular(22),
          border: Border.all(color: p.line),
          gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color.alphaBlend(colour.withValues(alpha: p.dark ? .16 : .1), p.surface), p.surface], stops: const [0, .7]),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                AppMark(c, size: 40),
                const Spacer(),
                if (st == 'off')
                  Container(
                    width: 28,
                    height: 28,
                    decoration: BoxDecoration(color: p.fill, shape: BoxShape.circle),
                    child: Icon(LucideIcons.plus, size: 15, color: p.text2),
                  )
                else
                  Dot(st == 'connected' ? accent : (st == 'error' || st == 'signin' ? p.bad : p.warn), size: 9),
              ],
            ),
            const SizedBox(height: 11),
            Text('${c['name']}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.h3.copyWith(color: p.text)),
            const SizedBox(height: 3),
            Expanded(
              child: Text('${c['description'] ?? ''}', maxLines: 3, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text2, fontWeight: FontWeight.w400, height: 1.35)),
            ),
          ],
        ),
      ),
    );
  }
}

/// One app, opened: what it gives Rafiq, and the one button that plugs it in.
/// An app by its address: the address, and the name it goes by. Gives back both, or nothing when it is closed.
class AppAddressSheet extends StatefulWidget {
  const AppAddressSheet({super.key, required this.address, required this.accent, required this.have});
  final String address;
  final Color accent;

  /// The apps added by their address that are already connected.
  final List<J> have;
  @override
  State<AppAddressSheet> createState() => _AppAddressSheetState();
}

class _AppAddressSheetState extends State<AppAddressSheet> {
  late final _url = TextEditingController(text: widget.address);
  final _name = TextEditingController();
  final _nameAt = FocusNode();

  @override
  void dispose() {
    _url.dispose();
    _name.dispose();
    _nameAt.dispose();
    super.dispose();
  }

  List<String> get _twins => [for (final c in widget.have) if ('${c['url']}' == _url.text.trim()) '${c['name']}'];

  void _go() {
    final url = _url.text.trim(), name = _name.text.trim();
    if (url.isEmpty) return;
    if (name.isEmpty && _twins.isNotEmpty) {
      // with no name of its own it would take the first one's place
      Tap.mid();
      _nameAt.requestFocus();
      return;
    }
    Navigator.pop(context, (url, name));
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final twins = _twins;
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Field(_url, label: t('Address'), hint: 'https://mcp.example.com/mcp', type: TextInputType.url, auto: widget.address.isEmpty, onChanged: (_) => setState(() {}), onDone: _nameAt.requestFocus),
          const SizedBox(height: 14),
          Field(_name, label: t('Its name'), hint: t('Like Our wiki, or Account 1'), focus: _nameAt, auto: widget.address.isNotEmpty, onDone: _go),
          Padding(
            padding: const EdgeInsets.fromLTRB(6, 9, 6, 16),
            child: Text(
              twins.isEmpty
                  ? t('Two accounts on the same app? Add it once for each, with a name of its own.')
                  : t('Already connected here: {}. Give this one its own name to add another account, and sign in with that account on its page.', twins.join(', ')),
              style: T.tiny.copyWith(color: twins.isEmpty ? p.text3 : p.text, fontWeight: FontWeight.w400),
            ),
          ),
          _ConnectBtn(label: t('Connect'), accent: widget.accent, onTap: _go),
        ],
      ),
    );
  }
}

class _AppSheet extends StatefulWidget {
  const _AppSheet(this.c, {required this.accent, required this.google, required this.onConnect, required this.onDo});
  final J c, google;
  final Color accent;
  final Future<void> Function(String token) onConnect;
  final Future<void> Function(J body) onDo;
  @override
  State<_AppSheet> createState() => _AppSheetState();
}

class _AppSheetState extends State<_AppSheet> {
  final _token = TextEditingController();
  bool _busy = false;

  @override
  void dispose() {
    _token.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() f, {bool close = true}) async {
    setState(() => _busy = true);
    await f();
    if (!mounted) return;
    setState(() => _busy = false);
    if (close) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final c = widget.c;
    final r = Rafiq.i;
    final st = '${c['state']}';
    final auth = '${c['auth']}';
    final a = widget.accent;
    final tools = (c['tools'] as num?)?.toInt() ?? 0;
    // AFH's own Google client signs in from anywhere; a client the user made themself only at the computer
    final signsIn = auth == 'oauth' || (auth == 'google' && widget.google['house'] == true && widget.google['own'] != true);
    final needsGoogle = auth == 'google' && !signsIn;
    final tokenInfo = asMap(c['token']);
    return Padding(
      padding: EdgeInsets.fromLTRB(gutter, 6, gutter, 18 + MediaQuery.viewInsetsOf(context).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          AppMark(c, size: 72),
          const SizedBox(height: 14),
          Text('${c['name']}', style: T.title.copyWith(color: p.text)),
          const SizedBox(height: 6),
          Text('${c['description'] ?? ''}', textAlign: TextAlign.center, style: T.sub.copyWith(color: p.text2)),
          const SizedBox(height: 18),
          if (st == 'off' || st == 'signin' || st == 'error') ...[
            if (st != 'off' && '${c['error'] ?? ''}'.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 12), child: Note('${c['error']}', icon: LucideIcons.circleAlert, color: p.bad)),
            if (needsGoogle)
              Note(t('Google apps are connected on the computer for now: open AFH on {} → {} → Apps.', r.host?.name ?? '', r.name), icon: LucideIcons.monitor)
            else ...[
              if (auth == 'token') ...[
                Field(_token, hint: '${tokenInfo['label'] ?? t('Access token')}', icon: LucideIcons.keyRound, secret: true),
                if ('${tokenInfo['help'] ?? ''}'.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text('${tokenInfo['help']}', style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400))),
                const SizedBox(height: 12),
              ],
              if (auth == 'google' && signsIn) ...[
                Note(
                  t('Google shows a warning first: it has not reviewed AFH yet. On its page choose Advanced, then "Go to AFH", and approve what you want to share. You can take it back any time in your Google account.'),
                  icon: LucideIcons.triangleAlert,
                  color: p.warn,
                ),
                const SizedBox(height: 12),
              ],
              _ConnectBtn(
                label: signsIn || auth == 'token' ? t('Connect') : t('Add to {}', r.name),
                accent: a,
                busy: _busy,
                onTap: () => _run(() => widget.onConnect(_token.text.trim())),
              ),
              const SizedBox(height: 10),
              Text(
                signsIn
                    ? t('{} opens its sign-in page here. Approve it and you are done: the sign-in is kept on {}, where {} lives.', '${c['name']}', r.host?.name ?? '', r.name)
                    : auth == 'token'
                    ? t('The token is kept on {}, where {} lives.', r.host?.name ?? '', r.name)
                    : t('No sign-in needed.'),
                textAlign: TextAlign.center,
                style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400),
              ),
            ],
          ] else if (st == 'signing-in') ...[
            const Pulse(size: 22),
            const SizedBox(height: 12),
            Text(t('Waiting for you to approve on {}\'s page…', '${c['name']}'), textAlign: TextAlign.center, style: T.sub.copyWith(color: p.text)),
            if (auth == 'google' && signsIn) ...[
              const SizedBox(height: 10),
              Text(t('If Google says it hasn\'t verified this app: Advanced, then "Go to AFH".'), textAlign: TextAlign.center, style: T.small.copyWith(color: p.text2)),
            ],
            const SizedBox(height: 14),
            Btn(t('Cancel'), kind: Kind.soft, busy: _busy, onTap: () => _run(() => widget.onDo({'op': 'cancel', 'id': c['id']}))),
          ] else ...[
            Group(
              children: [
                Tile(
                  _stateWords(st),
                  sub: st == 'connected' ? (tools > 0 ? t('{} new tools for {}', tools, r.name) : t('Its tools show up as soon as it lists them')) : null,
                  lead: Dot(st == 'connected' ? a : p.warn, size: 10),
                ),
                ToggleTile(
                  t('{} may use it', r.name),
                  st != 'paused',
                  (v) => _run(() => widget.onDo({'op': 'enabled', 'id': c['id'], 'enabled': v})),
                ),
              ],
            ),
            const SizedBox(height: 12),
            if (c['custom'] == true) ...[
              Btn(
                t('Rename'),
                kind: Kind.soft,
                icon: LucideIcons.pencil,
                onTap: () async {
                  final to = (await askText(context, t('Its name'), value: '${c['name']}', hint: t('Like Our wiki, or Account 1')))?.trim() ?? '';
                  if (to.isEmpty || to == '${c['name']}' || !mounted) return;
                  await _run(() => widget.onDo({'op': 'rename', 'id': c['id'], 'name': to}));
                },
              ),
              const SizedBox(height: 10),
            ],
            Btn(
              t('Disconnect'),
              kind: Kind.danger,
              icon: LucideIcons.unplug,
              busy: _busy,
              onTap: () async {
                if (!await confirm(context, t('Disconnect {}?', '${c['name']}'), t('{} forgets its sign-in. You can connect it again any time.', r.name), t('Disconnect'), danger: true)) return;
                await _run(() => widget.onDo({'op': 'disconnect', 'id': c['id']}));
              },
            ),
          ],
        ],
      ),
    );
  }
}

class _ConnectBtn extends StatelessWidget {
  const _ConnectBtn({required this.label, required this.accent, required this.onTap, this.busy = false});
  final String label;
  final Color accent;
  final VoidCallback onTap;
  final bool busy;
  @override
  Widget build(BuildContext context) {
    final on = onRafiq(accent);
    return Press(
      onTap: busy ? null : onTap,
      child: Container(
        height: 54,
        alignment: Alignment.center,
        decoration: BoxDecoration(color: accent, borderRadius: BorderRadius.circular(19), boxShadow: [BoxShadow(color: accent.withValues(alpha: .42), blurRadius: 22, offset: const Offset(0, 7))]),
        child: busy
            ? SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: on))
            : Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(LucideIcons.plug, size: 18, color: on),
                  const SizedBox(width: 8),
                  Text(label, style: T.btn.copyWith(color: on)),
                ],
              ),
      ),
    );
  }
}

// ---- on its own: routines (on time) and triggers (when something happens) -------------------

class RafiqRoutinesPage extends StatefulWidget {
  const RafiqRoutinesPage({super.key, required this.accent, required this.onAsk});
  final Color accent;
  final ValueChanged<String> onAsk;
  @override
  State<RafiqRoutinesPage> createState() => _RafiqRoutinesPageState();
}

class _RafiqRoutinesPageState extends State<RafiqRoutinesPage> {
  static int _at = 0; // stays on the side that was open

  @override
  Widget build(BuildContext context) {
    final r = Rafiq.i;
    return Column(
      children: [
        Padding(
          padding: EdgeInsets.fromLTRB(gutter, 4, gutter, 4),
          child: Seg(
            [t('On time'), t('When it happens'), t('Your computers')],
            _at,
            (i) => setState(() => _at = i),
            icons: const [LucideIcons.clock, LucideIcons.radar, LucideIcons.monitor],
            badges: [
              r.routines.where((j) => j['enabled'] != false).length,
              (r.triggers ?? const []).where((j) => j['enabled'] != false).length,
              r.deskTasks.where((j) => !const ['done', 'failed', 'stopped'].contains(j['state'])).length,
            ],
          ),
        ),
        Expanded(
          child: AnimatedSwitcher(
            duration: const Duration(milliseconds: 280),
            switchInCurve: Curves.easeOutCubic,
            child: KeyedSubtree(
              key: ValueKey(_at),
              child: switch (_at) {
                0 => _RoutinesList(accent: widget.accent, onAsk: widget.onAsk),
                1 => _TriggersList(accent: widget.accent, onAsk: widget.onAsk),
                _ => _DeskList(accent: widget.accent, onAsk: widget.onAsk),
              },
            ),
          ),
        ),
      ],
    );
  }
}

// what a trigger waits on: its icon, name, colour and an example
const _trigKinds = <String, (IconData, String, Color, String)>{
  'app': (LucideIcons.layoutGrid, 'Mail and apps', Color(0xFF7C8CFF), 'a mail from Sara, a new event'),
  'page': (LucideIcons.globe, 'A web page', Color(0xFF2FC39A), 'a price drops, a word appears'),
  'folder': (LucideIcons.folder, 'A folder', Color(0xFFF0A23B), 'a file lands in Downloads'),
  'hook': (LucideIcons.link, 'A link', Color(0xFFEF6FB1), 'a shop, a script or a Shortcut calls it'),
};

int _ms(Object? v) => v is num ? v.toInt() : int.tryParse('$v') ?? 0;

/// What a trigger waits for, in the phone's own language (its computer says it in English).
String _trigWhat(J j) {
  final says = '${j['contains'] ?? ''}';
  final host = '${j['url'] ?? ''}'.replaceFirst(RegExp(r'^https?://(www\.)?', caseSensitive: false), '').split('/').first;
  final folder = '${j['path'] ?? ''}'.split(RegExp(r'[\\/]')).where((x) => x.isNotEmpty).lastOrNull ?? '';
  return switch ('${j['kind']}') {
    'app' when '${j['app'] ?? ''}'.isNotEmpty => t('something new shows up in {}', '${j['app']}'),
    'page' when host.isNotEmpty => says.isEmpty ? t('{} changes', host) : t('“{}” shows up on {}', says, host),
    'folder' when folder.isNotEmpty => t('a file lands in {}', folder),
    'hook' => t('its link is opened'),
    _ => '${j['what'] ?? ''}',
  };
}

/// The lookout's radar: a ring per distance, a beam that goes round while something is on watch, a dot per trigger.
class _Radar extends StatefulWidget {
  const _Radar({required this.triggers, required this.accent});
  final List<J> triggers;
  final Color accent;
  double get size => 118;
  @override
  State<_Radar> createState() => _RadarState();
}

class _RadarState extends State<_Radar> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: const Duration(milliseconds: 4800));

  bool get _live => widget.triggers.any((j) => j['enabled'] != false);

  void _sync() {
    final still = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    if (_live && !still) {
      if (!_c.isAnimating) _c.repeat();
    } else {
      _c.stop();
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _sync();
  }

  @override
  void didUpdateWidget(covariant _Radar old) {
    super.didUpdateWidget(old);
    _sync();
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final on = widget.triggers.where((j) => j['enabled'] != false).length;
    return SizedBox(
      width: widget.size,
      height: widget.size,
      child: Stack(
        alignment: Alignment.center,
        children: [
          Positioned.fill(
            child: RepaintBoundary(
              child: AnimatedBuilder(
                animation: _c,
                builder: (_, _) => CustomPaint(painter: _RadarPaint(widget.triggers, widget.accent, p.line, p.text3, _live ? _c.value : -1)),
              ),
            ),
          ),
          Container(
            width: widget.size * .34,
            height: widget.size * .34,
            alignment: Alignment.center,
            decoration: BoxDecoration(color: p.surface, shape: BoxShape.circle, border: Border.all(color: p.line)),
            child: Text('$on', style: T.h2.copyWith(color: p.text, height: 1)),
          ),
        ],
      ),
    );
  }
}

class _RadarPaint extends CustomPainter {
  _RadarPaint(this.triggers, this.accent, this.line, this.off, this.turn);
  final List<J> triggers;
  final Color accent, line, off;
  final double turn; // 0..1 round the dial, -1 when nothing is on watch

  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero), r = size.width / 2;
    canvas.drawCircle(c, r, Paint()..shader = RadialGradient(colors: [accent.withValues(alpha: .2), accent.withValues(alpha: 0)]).createShader(Rect.fromCircle(center: c, radius: r)));
    final ring = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1
      ..color = line;
    for (final f in [1.0, .68, .36]) {
      canvas.drawCircle(c, r * f - .5, ring);
    }
    canvas.drawLine(Offset(c.dx, 0), Offset(c.dx, size.height), ring);
    canvas.drawLine(Offset(0, c.dy), Offset(size.width, c.dy), ring);
    if (turn >= 0) {
      final a = turn * 2 * math.pi;
      canvas.save();
      canvas.translate(c.dx, c.dy);
      canvas.rotate(a);
      canvas.drawCircle(
        Offset.zero,
        r,
        Paint()..shader = SweepGradient(colors: [accent.withValues(alpha: 0), accent.withValues(alpha: 0), accent.withValues(alpha: .5)], stops: const [0, .78, 1]).createShader(Rect.fromCircle(center: Offset.zero, radius: r)),
      );
      canvas.restore();
    }
    final now = DateTime.now().millisecondsSinceEpoch;
    for (final (i, j) in triggers.take(14).indexed) {
      final a = (i * 137.5) * math.pi / 180, d = r * (.46 + (i % 3) * .17);
      final at = c + Offset(math.cos(a), math.sin(a)) * d;
      final live = j['enabled'] != false;
      final colour = live ? (_trigKinds['${j['kind']}'] ?? _trigKinds['hook']!).$3 : off;
      if (live) canvas.drawCircle(at, 7, Paint()..color = colour.withValues(alpha: .28));
      canvas.drawCircle(at, 3.6, Paint()..color = colour);
      final fired = _ms(j['lastFired']);
      if (live && fired > 0 && now - fired < 3600000 && turn >= 0) {
        final t = (turn * 3) % 1; // a ring that widens, for one that woke it within the hour
        canvas.drawCircle(
          at,
          4 + 9 * t,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 1.4
            ..color = colour.withValues(alpha: 1 - t),
        );
      }
    }
  }

  @override
  bool shouldRepaint(covariant _RadarPaint old) => old.turn != turn || old.triggers != triggers || old.accent != accent;
}

class _TriggersList extends StatelessWidget {
  const _TriggersList({required this.accent, required this.onAsk});
  final Color accent;
  final ValueChanged<String> onAsk;

  Future<bool> _change(BuildContext context, J body) async {
    try {
      await Rafiq.i.setTrigger(body);
      return true;
    } catch (e) {
      if (context.mounted) _oops(context, e);
      return false;
    }
  }

  Future<void> _new(BuildContext context, String kind) async {
    final r = Rafiq.i;
    if (kind == 'app') {
      final text = await askText(context, t('When…'), hint: t('When a mail from Sara arrives, tell me what she wants'), action: t('Ask {}', r.name), lines: 3);
      if (text != null && text.trim().isNotEmpty) onAsk(t('Set up a trigger: {}', text.trim()));
      return;
    }
    final (_, title, colour, _) = _trigKinds[kind]!;
    final body = await sheet<J>(context, (x) => _TrigForm(kind: kind, colour: colour), title: t(title));
    if (body == null || !context.mounted) return;
    if (await _change(context, body) && context.mounted) toast(context, kind == 'hook' ? t('The link is ready: tap the card to copy it') : t('{} is watching', r.name), icon: LucideIcons.radar);
  }

  String _status(J j) {
    final st = '${j['lastStatus'] ?? ''}';
    if (st.startsWith('failed')) return t('Can\'t look: {}', st.substring(st.indexOf(':') + 1).trim());
    final fired = _ms(j['lastFired']);
    if (fired > 0) {
      final last = '${j['last'] ?? ''}';
      return t('Woke it {}', ago(DateTime.fromMillisecondsSinceEpoch(fired))) + (last.isEmpty ? '' : ' · $last');
    }
    return j['kind'] == 'hook' ? t('Nobody opened it yet') : t('Nothing new yet');
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final list = r.triggers;
    final pad = EdgeInsets.fromLTRB(gutter, 8, gutter, 30 + MediaQuery.paddingOf(context).bottom);
    if (list == null) {
      return ListView(
        padding: pad,
        children: [
          Panel(
            r: 22,
            pad: const EdgeInsets.fromLTRB(18, 22, 18, 22),
            child: Column(
              children: [
                Icon(LucideIcons.radar, size: 30, color: p.text3),
                const SizedBox(height: 10),
                Text(t('Update AFH on {}\'s computer', r.name), style: T.h3.copyWith(color: p.text)),
                const SizedBox(height: 4),
                Text(t('Then it can watch things for you and wake up when they happen.'), textAlign: TextAlign.center, style: T.small.copyWith(color: p.text2)),
              ],
            ),
          ),
        ],
      );
    }
    final on = list.where((j) => j['enabled'] != false).length;
    final woke = list.fold<int>(0, (n, j) => n + _ms(j['fired']));
    final tg = r.telegram;
    final paired = tg['paired'] == true;
    return ListView(
      padding: pad,
      children: [
        Rise(
          0,
          child: Panel(
            r: 26,
            pad: const EdgeInsets.fromLTRB(16, 16, 16, 16),
            child: Row(
              children: [
                _Radar(triggers: list, accent: accent),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        on == 0 ? t('Nothing on watch yet') : on == 1 ? t('{} is watching one thing', r.name) : t('{} is watching {} things', r.name, on),
                        style: T.h2.copyWith(color: p.text),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        woke > 0 ? t('Woken {} times so far.', woke) : t('It looks on its own and wakes up only when something happens.'),
                        style: T.small.copyWith(color: p.text2),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 10),
        Rise(
          1,
          child: Panel(
            r: 20,
            pad: const EdgeInsetsDirectional.fromSTEB(14, 12, 12, 12),
            onTap: r.hasChannels ? () => openRafiqTelegram(context, accent) : null,
            color: paired ? p.good.withValues(alpha: .1) : null,
            child: Row(
              children: [
                Icon(LucideIcons.send, size: 18, color: paired ? p.good : const Color(0xFF29A9EB)),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    paired ? t('Reaches you on Telegram') + ('${tg['bot'] ?? ''}'.isEmpty ? '' : ' · @${tg['bot']}') : t('Hear it with AFH closed: connect Telegram'),
                    style: T.label.copyWith(color: paired ? p.good : p.text),
                  ),
                ),
                Icon(LucideIcons.chevronRight, size: 17, color: p.text3),
              ],
            ),
          ),
        ),
        Head(t('Wake me when')),
        Rise(
          2,
          child: GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            padding: EdgeInsets.zero,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 10,
            crossAxisSpacing: 10,
            childAspectRatio: 1.5,
            children: [
              for (final e in _trigKinds.entries)
                Panel(
                  r: 22,
                  pad: const EdgeInsets.all(14),
                  onTap: r.online ? () => _new(context, e.key) : null,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Container(
                        width: 36,
                        height: 36,
                        decoration: BoxDecoration(color: e.value.$3.withValues(alpha: .17), borderRadius: BorderRadius.circular(12)),
                        child: Icon(e.value.$1, size: 18, color: e.value.$3),
                      ),
                      const Spacer(),
                      Text(t(e.value.$2), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text)),
                      const SizedBox(height: 1),
                      Text(t(e.value.$4), maxLines: 2, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                    ],
                  ),
                ),
            ],
          ),
        ),
        if (list.isNotEmpty) Head(t('On watch'), count: list.length),
        for (final (i, j) in list.indexed)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Rise(
              i + 3,
              child: Builder(
                builder: (context) {
                  final (icon, _, colour, _) = _trigKinds['${j['kind']}'] ?? _trigKinds['hook']!;
                  final live = j['enabled'] != false;
                  final bad = '${j['lastStatus'] ?? ''}'.startsWith('failed');
                  final link = '${j['link'] ?? ''}';
                  return Opacity(
                    opacity: live ? 1 : .55,
                    child: Panel(
                      r: 22,
                      pad: const EdgeInsetsDirectional.fromSTEB(14, 13, 12, 13),
                      onTap: () => actions(context, title: '${j['name'] ?? ''}', [
                        if (j['kind'] != 'hook') Act(t('Look now'), LucideIcons.radar, () => _change(context, {'action': 'check', 'id': j['id']})),
                        if (link.isNotEmpty)
                          Act(t('Copy its link'), LucideIcons.copy, () async {
                            await Clipboard.setData(ClipboardData(text: link));
                            if (context.mounted) toast(context, t('Copied'), icon: LucideIcons.check);
                          }),
                        Act(t('Remove'), LucideIcons.trash2, () => _change(context, {'action': 'remove', 'id': j['id']}), danger: true),
                      ]),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Container(
                                width: 38,
                                height: 38,
                                decoration: BoxDecoration(color: colour.withValues(alpha: .17), borderRadius: BorderRadius.circular(13)),
                                child: Icon(icon, size: 18, color: colour),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text('${j['name'] ?? t('Trigger')}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text)),
                                    const SizedBox(height: 1),
                                    Text(t('When {}', _trigWhat(j)), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text2)),
                                  ],
                                ),
                              ),
                              const SizedBox(width: 8),
                              Toggle(live, onChanged: (v) => _change(context, {'action': 'toggle', 'id': j['id'], 'enabled': v})),
                            ],
                          ),
                          if ('${j['prompt'] ?? ''}'.isNotEmpty) ...[
                            const SizedBox(height: 10),
                            Text('${j['prompt']}', maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text)),
                          ],
                          if (j['kind'] == 'hook' && link.isEmpty) ...[
                            const SizedBox(height: 8),
                            Text(t('No link yet: its computer is not signed in to an AFH account'), style: T.tiny.copyWith(color: p.bad)),
                          ],
                          const SizedBox(height: 9),
                          Row(
                            children: [
                              Container(width: 6, height: 6, decoration: BoxDecoration(color: bad ? p.bad : _ms(j['lastFired']) > 0 ? colour : p.text3, shape: BoxShape.circle)),
                              const SizedBox(width: 7),
                              Expanded(child: Text(_status(j), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: bad ? p.bad : p.text3))),
                            ],
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ),
          ),
        const SizedBox(height: 4),
        Text(t('Or just say it in the chat: "when a mail from Sara arrives, tell me".'), textAlign: TextAlign.center, style: T.small.copyWith(color: p.text3)),
      ],
    );
  }
}

/// A new trigger of one kind: a page, a folder or a link. Pops with what to send, or nothing.
class _TrigForm extends StatefulWidget {
  const _TrigForm({required this.kind, required this.colour});
  final String kind;
  final Color colour;
  @override
  State<_TrigForm> createState() => _TrigFormState();
}

class _TrigFormState extends State<_TrigForm> {
  final _name = TextEditingController(), _url = TextEditingController(), _says = TextEditingController(), _path = TextEditingController(), _then = TextEditingController();
  int _minutes = 5;

  @override
  void dispose() {
    for (final c in [_name, _url, _says, _path, _then]) {
      c.dispose();
    }
    super.dispose();
  }

  void _go() {
    final kind = widget.kind;
    final then = _then.text.trim();
    var url = _url.text.trim();
    if (then.isEmpty || (kind == 'page' && url.isEmpty) || (kind == 'folder' && _path.text.trim().isEmpty)) {
      toast(context, kind == 'page' && url.isEmpty ? t('Give the page\'s address') : kind == 'folder' && _path.text.trim().isEmpty ? t('Give the folder') : t('Say what to do when it happens'), bad: true);
      return;
    }
    if (url.isNotEmpty && !url.startsWith(RegExp(r'https?://', caseSensitive: false))) url = 'https://$url';
    final host = url.replaceFirst(RegExp(r'^https?://(www\.)?', caseSensitive: false), '').split('/').first;
    final folder = _path.text.trim().split(RegExp(r'[\\/]')).where((x) => x.isNotEmpty).lastOrNull ?? '';
    final name = _name.text.trim().isNotEmpty ? _name.text.trim() : switch (kind) { 'page' => host, 'folder' => folder, _ => t('Link') };
    Navigator.pop<J>(context, {
      'action': 'add',
      'kind': kind,
      'name': name,
      'prompt': then,
      if (kind == 'page') ...{'url': url, 'contains': _says.text.trim(), 'minutes': _minutes},
      if (kind == 'folder') ...{'path': _path.text.trim(), 'minutes': 2},
    });
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final kind = widget.kind;
    return Padding(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (kind == 'page') ...[
              Field(_url, label: t('The page'), hint: 'https://shop.example/blue-chair', type: TextInputType.url, auto: true, code: true),
              const SizedBox(height: 12),
              Field(_says, label: t('Only when it says (optional)'), hint: t('In stock')),
              const SizedBox(height: 12),
            ],
            if (kind == 'folder') ...[
              Field(_path, label: t('A folder on {}\'s computer', r.name), hint: r'C:\Users\me\Downloads', auto: true, code: true),
              const SizedBox(height: 12),
            ],
            if (kind == 'hook') ...[
              Field(_name, label: t('A name for it'), hint: t('Shop orders'), auto: true),
              const SizedBox(height: 12),
            ],
            Field(
              _then,
              label: t('Then {} should…', r.name),
              hint: switch (kind) { 'page' => t('Tell me the price and whether it is worth it'), 'folder' => t('Tell me what it is'), _ => t('Add the order to my sheet and tell me the total') },
              lines: 2,
              maxLines: 6,
            ),
            const SizedBox(height: 12),
            if (kind == 'page') ...[
              Seg([t('5 min'), t('15 min'), t('Hourly')], _minutes == 5 ? 0 : _minutes == 15 ? 1 : 2, (i) => setState(() => _minutes = const [5, 15, 60][i])),
              const SizedBox(height: 6),
              Text(t('How often it looks'), textAlign: TextAlign.center, style: T.tiny.copyWith(color: p.text3)),
            ],
            if (kind == 'hook')
              Text(t('You get a private link. Whatever opens it (a shop\'s webhook, a script, an iPhone Shortcut) wakes it at once with what was sent.'), style: T.small.copyWith(color: p.text2)),
            const SizedBox(height: 14),
            Btn(kind == 'hook' ? t('Make the link') : t('Start watching'), icon: LucideIcons.radar, onTap: _go),
          ],
        ),
      ),
    );
  }
}

// ---- Telegram: where it reaches you with AFH closed -----------------------------------------

Future<void> openRafiqTelegram(BuildContext context, Color accent) =>
    sheet<void>(context, (ctx) => Look(pal: ctx.p.withAccent(rafiqInk(accent, ctx.p)), child: const _TelegramSheet()), title: t('{} on Telegram', Rafiq.i.name));

class _TelegramSheet extends StatefulWidget {
  const _TelegramSheet();
  @override
  State<_TelegramSheet> createState() => _TelegramSheetState();
}

class _TelegramSheetState extends State<_TelegramSheet> {
  final _token = TextEditingController();
  bool _busy = false;
  Timer? _wait;

  @override
  void initState() {
    super.initState();
    // after the bot is opened in Telegram, the page here learns it on its own
    _wait = Timer.periodic(const Duration(seconds: 4), (_) {
      final tg = Rafiq.i.telegram;
      if (mounted && tg['on'] == true && tg['paired'] != true) unawaited(Rafiq.i.refresh());
    });
  }

  @override
  void dispose() {
    _wait?.cancel();
    _token.dispose();
    super.dispose();
  }

  Future<void> _do(J body, {String? done}) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await Rafiq.i.setChannel(body);
      if (mounted && done != null) toast(context, done, icon: LucideIcons.send);
    } catch (e) {
      if (mounted) _oops(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _open(String link) async {
    final u = Uri.tryParse(link);
    if (u != null) await launchUrl(u, mode: LaunchMode.externalApplication);
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Rafiq.i,
      builder: (context, _) {
        final p = context.p;
        final r = Rafiq.i;
        final tg = r.telegram;
        final on = tg['on'] == true, paired = tg['paired'] == true;
        final bot = '${tg['bot'] ?? ''}';
        const blue = Color(0xFF29A9EB);
        Widget step(int n, String text) => Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 22,
                height: 22,
                alignment: Alignment.center,
                decoration: BoxDecoration(color: blue.withValues(alpha: .16), shape: BoxShape.circle),
                child: Text('$n', style: T.tiny.copyWith(color: blue)),
              ),
              const SizedBox(width: 10),
              Expanded(child: Text(text, style: T.small.copyWith(color: p.text2))),
            ],
          ),
        );
        return Padding(
          padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Container(
                      width: 48,
                      height: 48,
                      decoration: BoxDecoration(color: (paired ? p.good : blue).withValues(alpha: .16), borderRadius: BorderRadius.circular(16)),
                      child: Icon(paired ? LucideIcons.check : LucideIcons.send, size: 22, color: paired ? p.good : blue),
                    ),
                    const SizedBox(width: 13),
                    Expanded(
                      child: Text(
                        paired
                            ? t('Connected. What {} says on its own reaches you on @{}, and you can write to it there.', r.name, bot)
                            : on
                            ? t('One tap left: open @{} in Telegram and press Start, so it knows it is you.', bot)
                            : t('Write to {} from Telegram, and hear from it there when a routine or a trigger has something for you, with AFH closed.', r.name),
                        style: T.small.copyWith(color: p.text2),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 16),
                if ('${tg['error'] ?? ''}'.isNotEmpty) ...[Text('${tg['error']}', style: T.small.copyWith(color: p.bad)), const SizedBox(height: 12)],
                if (!on) ...[
                  step(1, t('In Telegram, open @BotFather and send /newbot.')),
                  step(2, t('Give the bot a name (it signs as “{} · AFH”), then copy the token it gives you.', Rafiq.i.name)),
                  step(3, t('Paste it here.')),
                  const SizedBox(height: 4),
                  Btn(t('Open @BotFather'), icon: LucideIcons.externalLink, kind: Kind.soft, onTap: () => _open('https://t.me/BotFather')),
                  const SizedBox(height: 12),
                  Field(_token, hint: '123456789:AAH…', secret: true, code: true, onDone: () => _do({'action': 'telegram', 'token': _token.text.trim()})),
                  const SizedBox(height: 12),
                  Btn(t('Connect'), busy: _busy, onTap: () => _token.text.trim().isEmpty ? toast(context, t('Paste the bot\'s token'), bad: true) : _do({'action': 'telegram', 'token': _token.text.trim()})),
                  const SizedBox(height: 10),
                  Text(t('The bot is yours alone. Its token stays on the computer {} lives on.', r.name), textAlign: TextAlign.center, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                ] else ...[
                  if (!paired) Btn(t('Open @{}', bot), icon: LucideIcons.send, onTap: () => _open('${tg['link'] ?? 'https://t.me/$bot'}')) else Btn(t('Send a test'), icon: LucideIcons.send, kind: Kind.soft, busy: _busy, onTap: () => _do({'action': 'telegram-test'}, done: t('Sent: look at Telegram'))),
                  const SizedBox(height: 10),
                  Btn(t('Disconnect'), kind: Kind.ghost, onTap: () => _do({'action': 'telegram-off'})),
                ],
              ],
            ),
          ),
        );
      },
    );
  }
}

// ---- routines --------------------------------------------------------------------------------

class _RoutinesList extends StatelessWidget {
  const _RoutinesList({required this.accent, required this.onAsk});
  final Color accent;
  final ValueChanged<String> onAsk;

  Future<void> _change(BuildContext context, J body) async {
    try {
      await Rafiq.i.setRoutine(body);
    } catch (e) {
      if (context.mounted) _oops(context, e);
    }
  }

  Future<void> _pickTime(BuildContext context) async {
    final r = Rafiq.i;
    final now = r.checkin.contains(':') ? r.checkin.split(':') : ['9', '00'];
    final got = await showTimePicker(context: context, initialTime: TimeOfDay(hour: int.tryParse(now[0]) ?? 9, minute: int.tryParse(now[1]) ?? 0));
    if (got == null || !context.mounted) return;
    await _change(context, {'action': 'checkin', 'time': '${got.hour.toString().padLeft(2, '0')}:${got.minute.toString().padLeft(2, '0')}'});
  }

  Future<void> _new(BuildContext context) async {
    final r = Rafiq.i;
    final text = await askText(context, t('A new routine'), hint: t('Every weekday at 8, check my inbox and tell me what matters'), action: t('Ask {}', r.name), lines: 3);
    if (text != null && text.trim().isNotEmpty) onAsk(t('Set up a routine: {}', text.trim()));
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final list = r.routines;
    final on = r.checkin.isNotEmpty;
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 8, gutter, 30 + MediaQuery.paddingOf(context).bottom),
      children: [
        Rise(
          0,
          child: Panel(
            r: 22,
            child: Row(
              children: [
                Container(
                  width: 44,
                  height: 44,
                  decoration: BoxDecoration(color: accent.withValues(alpha: .16), borderRadius: BorderRadius.circular(15)),
                  child: Icon(LucideIcons.sunrise, size: 21, color: accent),
                ),
                const SizedBox(width: 13),
                Expanded(
                  child: Press(
                    onTap: on ? () => _pickTime(context) : null,
                    scale: .98,
                    dim: false,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(t('Daily check-in'), style: T.row.copyWith(color: p.text)),
                        const SizedBox(height: 2),
                        Text(
                          on ? t('Every day at {}. Tap to change.', r.checkin) : t('Once a day it looks at what it knows and tells you if something is worth your time.'),
                          style: T.small.copyWith(color: p.text2),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Toggle(on, onChanged: (v) => v ? _pickTime(context) : _change(context, {'action': 'checkin', 'time': ''})),
              ],
            ),
          ),
        ),
        Head(t('Routines'), count: list.isEmpty ? null : list.length),
        if (list.isEmpty)
          Rise(
            1,
            child: Panel(
              r: 22,
              pad: const EdgeInsets.fromLTRB(18, 22, 18, 22),
              child: Column(
                children: [
                  Icon(LucideIcons.calendarClock, size: 30, color: p.text3),
                  const SizedBox(height: 10),
                  Text(t('Nothing on a schedule yet'), style: T.h3.copyWith(color: p.text)),
                  const SizedBox(height: 4),
                  Text(t('Tell {} what to do and when, in plain words. It runs even when your phone is off.', r.name), textAlign: TextAlign.center, style: T.small.copyWith(color: p.text2)),
                ],
              ),
            ),
          )
        else
          for (final (i, j) in list.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Rise(
                i + 1,
                child: Panel(
                  r: 20,
                  pad: const EdgeInsetsDirectional.fromSTEB(16, 13, 12, 13),
                  onTap: () => actions(context, title: '${j['name'] ?? ''}', [
                    Act(t('Run it now'), LucideIcons.play, () => _change(context, {'action': 'run', 'id': j['id']})),
                    Act(t('Remove'), LucideIcons.trash2, () => _change(context, {'action': 'remove', 'id': j['id']}), danger: true),
                  ]),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('${j['name'] ?? t('Routine')}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text)),
                            const SizedBox(height: 2),
                            Row(
                              children: [
                                Icon(LucideIcons.clock, size: 12, color: accent),
                                const SizedBox(width: 5),
                                Flexible(child: Text('${j['when'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text2))),
                              ],
                            ),
                            if ('${j['prompt'] ?? ''}'.isNotEmpty) ...[
                              const SizedBox(height: 5),
                              Text('${j['prompt']}', maxLines: 2, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text3)),
                            ],
                          ],
                        ),
                      ),
                      const SizedBox(width: 10),
                      Toggle(j['enabled'] != false, onChanged: (v) => _change(context, {'action': 'toggle', 'id': j['id'], 'enabled': v})),
                    ],
                  ),
                ),
              ),
            ),
        const SizedBox(height: 8),
        Btn(t('New routine'), icon: LucideIcons.plus, kind: Kind.soft, onTap: r.online ? () => _new(context) : null),
      ],
    );
  }
}

// ---- memory ----------------------------------------------------------------------------------

/// The areas of its memory, in the order they are read (memory.LABELS on the computer).
const _areas = <(String, String)>[
  ('About', 'About you'),
  ('Preference', 'How you like things'),
  ('Person', 'People'),
  ('Project', 'Projects'),
  ('Decision', 'Decisions'),
  ('Goal', 'Goals'),
  ('Routine', 'Routines'),
  ('Lesson', 'Lessons'),
  ('', 'Other'),
];
final _areaRe = RegExp(r'^(About|Preference|Person|Project|Decision|Goal|Routine|Lesson)s?\s*(?:\(([^)]{1,24})\))?\s*:\s*', caseSensitive: false);

/// A line of its memory as (area, what it says, its date when it has one).
(String, String, String) _areaOf(String f) {
  final m = _areaRe.firstMatch(f);
  if (m == null) return ('', f, '');
  final k = m.group(1)!;
  return (k[0].toUpperCase() + k.substring(1).toLowerCase(), f.substring(m.end), m.group(2) ?? '');
}

class RafiqMemoryPage extends StatelessWidget {
  const RafiqMemoryPage({super.key, required this.accent});
  final Color accent;

  Future<void> _change(BuildContext context, J body) async {
    try {
      await Rafiq.i.setMemory(body);
    } catch (e) {
      if (context.mounted) _oops(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final facts = r.memory;
    final groups = <String, List<String>>{};
    for (final f in facts) {
      groups.putIfAbsent(_areaOf(f).$1, () => []).add(f);
    }
    final runs = r.projects;
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 8, gutter, 30 + MediaQuery.paddingOf(context).bottom),
      children: [
        Rise(
          0,
          child: Text(
            facts.isEmpty ? t('{} remembers what matters as you talk: who you are, what you like, what it learned. Nothing yet.', r.name) : t('What {} keeps in mind about you. Tap one to fix it or make it forget.', r.name),
            style: T.sub.copyWith(color: p.text2),
          ),
        ),
        const SizedBox(height: 14),
        if (facts.isEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Rise(
              1,
              child: Panel(
                r: 24,
                pad: const EdgeInsets.fromLTRB(16, 18, 16, 16),
                child: Column(
                  children: [
                    RafiqFace(r.look, size: 76, state: r.online ? 'awake' : 'asleep', floor: false),
                    const SizedBox(height: 10),
                    Text(t('Try telling it'), style: T.label.copyWith(color: p.text3)),
                    const SizedBox(height: 10),
                    Wrap(
                      alignment: WrapAlignment.center,
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final idea in [t('Call me …'), t('I live in …'), t('Keep your answers short'), t('I work as …')])
                          Pill(
                            idea,
                            onTap: !r.online
                                ? null
                                : () async {
                                    final text = await askText(context, t('Remember this'), value: idea.replaceAll('…', '').trimRight(), action: t('Remember'), lines: 3);
                                    if (text != null && text.trim().isNotEmpty && context.mounted) await _change(context, {'action': 'add', 'text': text.trim()});
                                  },
                          ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ),
        if (runs.isNotEmpty) ...[
          Head(t('Projects it runs through AFH'), top: 8, count: runs.length),
          Group(
            note: t('Kept by AFH itself, always current: where each one lives and how its last session ended.'),
            children: [
              for (final pr in runs)
                Tile(
                  '${pr['name'] ?? ''}',
                  icon: LucideIcons.folder,
                  sub: [
                    pr['here'] == true ? t("{}'s own machine", r.name) : '${pr['computer'] ?? ''}',
                    t(pr['sessions'] == 1 ? '{} session' : '{} sessions', '${pr['sessions'] ?? 1}'),
                  ].where((x) => x.isNotEmpty).join(' · '),
                  value: switch ('${pr['state']}') {
                    'done' => t('Finished'),
                    'failed' => t('Failed'),
                    'stopped' => t('Stopped'),
                    'waiting' => t('Waiting for you'),
                    _ => t('Working'),
                  },
                ),
            ],
          ),
        ],
        for (final (key, title) in _areas)
          if (groups[key] != null) ...[
            Head(t(title), top: 18, count: groups[key]!.length),
            for (final f in groups[key]!) _fact(context, f),
          ],
        if (facts.length > 12)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(t('{} of {} lines', '${facts.length}', '${r.memoryMax}'), textAlign: TextAlign.center, style: T.tiny.copyWith(color: p.text3)),
          ),
        const SizedBox(height: 8),
        Btn(
          t('Tell it something to remember'),
          icon: LucideIcons.plus,
          kind: Kind.soft,
          onTap: r.online
              ? () async {
                  final text = await askText(context, t('Remember this'), hint: t('I take my coffee without sugar'), action: t('Remember'), lines: 3);
                  if (text != null && text.trim().isNotEmpty && context.mounted) await _change(context, {'action': 'add', 'text': text.trim()});
                }
              : null,
        ),
      ],
    );
  }

  Widget _fact(BuildContext context, String f) {
    final p = context.p;
    final r = Rafiq.i;
    final (_, body, date) = _areaOf(f);
    return Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Rise(
              1,
              child: Panel(
                r: 18,
                pad: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                onTap: () => actions(context, [
                  Act(t('Fix it'), LucideIcons.pencil, () async {
                    final text = await askText(context, t('Fix it'), value: f, action: t('Save'), lines: 3);
                    if (text != null && text.trim().isNotEmpty && context.mounted) await _change(context, {'action': 'replace', 'old': f, 'text': text.trim()});
                  }),
                  Act(t('Forget this'), LucideIcons.trash2, () => _change(context, {'action': 'remove', 'old': f}), danger: true),
                ]),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(top: 3),
                      child: Icon(r.unsure.contains(f) ? LucideIcons.circleHelp : LucideIcons.pin, size: 14, color: r.unsure.contains(f) ? p.text3 : accent),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(body, textDirection: isRtl(body) ? TextDirection.rtl : TextDirection.ltr, style: T.sub.copyWith(color: p.text)),
                          if (date.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4), child: Text(date, style: T.tiny.copyWith(color: p.text3))),
                          // it learned this by itself: kept loosely until the user says it is right (or a month passes)
                          if (r.unsure.contains(f))
                            Padding(
                              padding: const EdgeInsets.only(top: 6),
                              child: Row(
                                children: [
                                  Text(t('Not sure yet'), style: T.tiny.copyWith(color: p.text3)),
                                  const Spacer(),
                                  Press(
                                    onTap: () => _change(context, {'action': 'confirm', 'old': f}),
                                    child: Container(
                                      padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 5),
                                      decoration: BoxDecoration(color: accent.withValues(alpha: .16), borderRadius: BorderRadius.circular(12)),
                                      child: Row(
                                        mainAxisSize: MainAxisSize.min,
                                        children: [
                                          Icon(LucideIcons.check, size: 13, color: accent),
                                          const SizedBox(width: 5),
                                          Text(t('Right'), style: T.tiny.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                                        ],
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
              ),
            ),
          );
  }
}

// ---- who it is -------------------------------------------------------------------------------

/// The colours of what it wears.
const _wearColours = ['#ff4d5e', '#ffd60a', '#ff4fa3', '#1d4ed8', '#2ec4b6', '#f2c14e', '#ffffff', '#23262b'];

const _bodies = <(String, String)>[
  ('#34312f', '#161514'),
  ('#3fcf8e', '#1f9d6b'),
  ('#5b8cff', '#2f55d4'),
  ('#b28cff', '#7a4fe0'),
  ('#ff6fae', '#d93a7c'),
  ('#ff7a59', '#d9482b'),
  ('#ffc24b', '#e08a12'),
  ('#2dd4d4', '#0e8f96'),
  ('#e8eaed', '#aab1ba'),
];

class RafiqSettingsPage extends StatelessWidget {
  const RafiqSettingsPage({super.key, required this.accent});
  final Color accent;

  Future<void> _set(BuildContext context, J fields) async {
    Tap.tick();
    try {
      await Rafiq.i.setProfile(fields);
    } catch (e) {
      if (context.mounted) _oops(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Settings.i, Rafiq.i, Lines.i, Account.i]),
    builder: (context, _) {
      final p = context.p;
      final r = Rafiq.i;
      final look = r.look;
      final mood = '${r.profile['personality'] ?? 'funny'}';
      final instructions = '${r.profile['instructions'] ?? ''}';
      final m = r.model;
      Widget chips(String title, String key, List<(String, String)> options) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Row(
          children: [
            Padding(
              padding: const EdgeInsetsDirectional.only(start: 16),
              child: SizedBox(width: 52, child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3))),
            ),
            Expanded(
              child: SizedBox(
                height: 36,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsetsDirectional.only(end: 16),
                  itemCount: options.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 7),
                  itemBuilder: (_, i) {
                    final (value, label) = options[i];
                    final on = '${look.raw[key] ?? (key == 'kind' ? 'box' : key == 'wear' ? 'none' : key == 'persona' ? 'cheerful' : '')}' == value;
                    return Press(
                      onTap: () => _set(context, {'look': {key: value, 'preset': ''}}),
                      scale: .95,
                      child: AnimatedContainer(
                        duration: med,
                        padding: const EdgeInsets.symmetric(horizontal: 13),
                        alignment: Alignment.center,
                        decoration: BoxDecoration(color: on ? accent : p.fill, borderRadius: BorderRadius.circular(12)),
                        child: Text(label, maxLines: 1, style: T.tiny.copyWith(color: on ? onRafiq(accent) : p.text2, fontWeight: FontWeight.w600)),
                      ),
                    );
                  },
                ),
              ),
            ),
          ],
        ),
      );
      // one colour by its code: its swatch, its name, and the code (or "Auto" while it follows his colour). A touch asks for the code
      Widget colourRow(String title, String key, int? value, {bool auto = false}) => Press(
        onTap: () async {
          final typed = await askText(context, title, value: value == null ? '' : hex(value).toUpperCase(), hint: auto ? t('A colour code like #D97757, or nothing for automatic') : t('A colour code like #D97757'));
          if (typed == null || !context.mounted) return;
          if (typed.trim().isEmpty) {
            if (auto) _set(context, {'look': {key: ''}});
            return;
          }
          final code = RafiqLook.code(typed);
          if (code == null) return toast(context, t('That is not a colour code. Write six digits like #D97757.'), bad: true);
          final c = Color(RafiqLook({'body': code}).body);
          // his own colour brings its shade with it; the messages' colours stand alone
          _set(context, {'look': key == 'body' ? {'body': code, 'body2': hex(HSLColor.fromColor(c).withLightness((HSLColor.fromColor(c).lightness - .14).clamp(.08, 1)).toColor().toARGB32()), 'preset': ''} : {key: code}});
        },
        scale: .985,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 7, 16, 7),
          child: Row(
            children: [
              Container(
                width: 26,
                height: 26,
                decoration: BoxDecoration(color: value == null ? Colors.transparent : Color(value), shape: BoxShape.circle, border: Border.all(color: value == null ? p.line2 : p.line, width: value == null ? 1.4 : 1)),
              ),
              const SizedBox(width: 12),
              Expanded(child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text))),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(12)),
                child: Text(value == null ? t('Auto') : hex(value).toUpperCase(), textDirection: TextDirection.ltr, style: T.code.copyWith(color: value == null ? p.text3 : p.text, fontSize: 12.5)),
              ),
            ],
          ),
        ),
      );
      Widget choice(String title, String key, List<(String, String)> options) => Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
        child: Row(
          children: [
            SizedBox(width: 52, child: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3))),
            for (final (i, (value, label)) in options.indexed) ...[
              if (i > 0) const SizedBox(width: 7),
              Expanded(
                child: Press(
                  onTap: () => _set(context, {'look': {key: value, 'preset': ''}}),
                  scale: .95,
                  child: AnimatedContainer(
                    duration: med,
                    height: 36,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: '${look.raw[key] ?? ''}' == value ? accent : p.fill,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Text(label, maxLines: 1, style: T.tiny.copyWith(color: '${look.raw[key] ?? ''}' == value ? onRafiq(accent) : p.text2, fontWeight: FontWeight.w600)),
                  ),
                ),
              ),
            ],
          ],
        ),
      );
      return ListView(
        padding: EdgeInsets.fromLTRB(gutter, 8, gutter, 30 + MediaQuery.paddingOf(context).bottom),
        children: [
          RafiqNotOriginal(accent: accent),
          Group(
            children: [
              Tile(
                t('Name'),
                value: r.name,
                icon: LucideIcons.userRound,
                arrow: true,
                onTap: () async {
                  final v = await askText(context, t('Its name'), value: r.name, action: t('Save'));
                  if (v != null && v.trim().isNotEmpty && context.mounted) await _set(context, {'name': v.trim()});
                },
              ),
              Tile(
                t('Thinks with'),
                value: '${m['name'] ?? ''}',
                icon: LucideIcons.sparkles,
                arrow: true,
                onTap: () => pickRafiqModel(context, accent),
              ),
              Tile(
                t('Instructions'),
                sub: instructions.isEmpty ? t('How you want it to work for you, always') : instructions,
                subMax: 2,
                icon: LucideIcons.scrollText,
                arrow: true,
                onTap: () async {
                  final v = await askText(context, t('Instructions'), value: instructions, hint: t('Always answer me in Egyptian Arabic. Keep it short.'), action: t('Save'), lines: 6);
                  if (v != null && context.mounted) await _set(context, {'instructions': v.trim()});
                },
              ),
            ],
          ),
          Head(t('Personality')),
          Row(
            children: [
              for (final (i, (id, label, icon)) in [('funny', t('Funny'), LucideIcons.laugh), ('warm', t('Warm'), LucideIcons.heart), ('calm', t('Calm'), LucideIcons.leaf), ('pro', t('Pro'), LucideIcons.briefcase)].indexed) ...[
                if (i > 0) const SizedBox(width: 8),
                Expanded(
                  child: Press(
                    onTap: () => _set(context, {'personality': id}),
                    scale: .94,
                    child: AnimatedContainer(
                      duration: med,
                      padding: const EdgeInsets.symmetric(vertical: 13),
                      decoration: BoxDecoration(
                        color: mood == id ? accent.withValues(alpha: .16) : p.surface,
                        borderRadius: BorderRadius.circular(18),
                        border: Border.all(color: mood == id ? accent : p.line, width: mood == id ? 1.5 : 1),
                      ),
                      child: Column(
                        children: [
                          Icon(icon, size: 21, color: mood == id ? accent : p.text2),
                          const SizedBox(height: 6),
                          Text(label, style: T.tiny.copyWith(color: mood == id ? p.text : p.text2)),
                        ],
                      ),
                    ),
                  ),
                ),
              ],
            ],
          ),
          Head(t('Characters')),
          SizedBox(
            height: 128,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              clipBehavior: Clip.none,
              itemCount: characters.length,
              separatorBuilder: (_, _) => const SizedBox(width: 9),
              itemBuilder: (_, i) {
                final c = characters[i];
                final on = look.preset == c.id && look.avatar.isEmpty;
                return Press(
                  label: c.name,
                  onTap: () async {
                    final sent = _set(context, {'look': c.asLook});
                    Rafiq.i.joy.value++;
                    toast(context, c.hi);
                    await sent;
                  },
                  scale: .93,
                  child: AnimatedContainer(
                    duration: med,
                    width: 92,
                    padding: const EdgeInsets.fromLTRB(6, 10, 6, 8),
                    decoration: BoxDecoration(
                      color: on ? accent.withValues(alpha: .14) : p.surface,
                      borderRadius: BorderRadius.circular(20),
                      border: Border.all(color: on ? accent : p.line, width: on ? 1.6 : 1),
                    ),
                    child: Column(
                      children: [
                        RafiqFace(RafiqLook(c.asLook), size: 62, alive: false, floor: false),
                        const SizedBox(height: 6),
                        Text(c.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text, fontWeight: FontWeight.w700)),
                        Text(t(c.sub), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3, fontSize: 10)),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
          Head(t('Look')),
          Panel(
            r: 22,
            pad: EdgeInsets.zero,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (look.avatar.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 14, 16, 4),
                    child: Row(
                      children: [
                        Expanded(child: Text(look.character.isEmpty ? t('It drew this face itself.') : look.character, style: T.sub.copyWith(color: p.text2))),
                        const SizedBox(width: 10),
                        Btn(t('Its first body'), small: true, wide: false, kind: Kind.soft, onTap: () => _set(context, {'look': {'avatar': '', 'character': ''}})),
                      ],
                    ),
                  ),
                // a face of its own, alive: how its character moves in every moment. It picked these itself; any can be changed
                if (look.avatar.isNotEmpty) ...[
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 10, 16, 2),
                    child: Text(t('How it moves, moment by moment. It chose these when it became this character; tap one to change it.'), style: T.small.copyWith(color: p.text3)),
                  ),
                  for (final (k, label) in const [
                    ('idle', 'Idle'),
                    ('listen', 'Listening'),
                    ('think', 'Thinking'),
                    ('work', 'Working'),
                    ('talk', 'Talking'),
                    ('wait', 'Waiting'),
                    ('sleep', 'Asleep'),
                    ('joy', 'Happy'),
                    ('oops', 'Oops'),
                    ('hello', 'Hello'),
                    ('trail', 'Trail'),
                  ])
                    Tile(
                      t(label),
                      value: look.moves[k] == null ? t('Not set') : t(_moveName(look.moves[k]!)),
                      arrow: true,
                      onTap: () => actions(context, title: t(label), [
                        for (final m in k == 'trail' ? moveTrails : (k == 'joy' || k == 'oops' || k == 'hello') ? moveOnce.keys : moveLoops.keys)
                          Act(t(_moveName(m)), LucideIcons.sparkles, () => _set(context, {'look': {'moves': {...look.moves, k: m}}}), on: look.moves[k] == m),
                      ]),
                    ),
                ],
                Padding(
                  padding: const EdgeInsets.fromLTRB(14, 16, 14, 14),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      for (final (b1, b2) in _bodies)
                        Press(
                          onTap: () => _set(context, {'look': {'body': b1, 'body2': b2}}),
                          scale: .86,
                          child: AnimatedContainer(
                            duration: med,
                            width: 28, // nine of them in the row since ink joined: still inside a narrow phone
                            height: 28,
                            decoration: BoxDecoration(
                              gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color(RafiqLook({'body': b1}).body), Color(RafiqLook({'body': b2}).body)]),
                              shape: BoxShape.circle,
                              border: Border.all(color: hex(look.body) == b1 ? p.text : Colors.transparent, width: 2.2),
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
                colourRow(t('Its colour'), 'body', look.body),
                colourRow(t('Your messages'), 'mine', look.mine, auto: true),
                colourRow(t('Its messages'), 'reply', look.reply, auto: true),
                const SizedBox(height: 8),
                if (look.avatar.isEmpty) ...[
                  chips(t('Body'), 'kind', [
                    ('box', t('Box')),
                    ('ball', t('Ball')),
                    ('egg', t('Egg')),
                    ('pear', t('Pear')),
                    ('ghost', t('Ghost')),
                    ('cloud', t('Cloud')),
                    ('robot', t('Robot')),
                    ('mushroom', t('Mushroom')),
                  ]),
                  chips(t('Shape'), 'shape', [('stone', t('Stone')), ('pebble', t('Pebble')), ('round', t('Round')), ('square', t('Square')), ('tall', t('Tall')), ('wide', t('Wide'))]),
                  choice(t('Eyes'), 'eyes', [('pill', t('Tall')), ('round', t('Round')), ('dot', t('Dots')), ('happy', t('Happy'))]),
                  chips(t('On top'), 'extra', [
                    ('strands', t('Crest')),
                    ('halo', t('Halo')),
                    ('cat', t('Cat ears')),
                    ('bunny', t('Bunny ears')),
                    ('bear', t('Bear ears')),
                    ('horns', t('Horns')),
                    ('none', t('None')),
                  ]),
                  chips(t('Wears'), 'wear', [
                    ('none', t('Nothing')),
                    ('glasses', t('Glasses')),
                    ('shades', t('Shades')),
                    ('cap', t('Cap')),
                    ('headphones', t('Headphones')),
                    ('bowtie', t('Bow tie')),
                    ('crown', t('Crown')),
                    ('partyhat', t('Party hat')),
                    ('flower', t('Flower')),
                  ]),
                  if (look.wear != 'none' || look.kind == 'mushroom')
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
                      child: Row(
                        children: [
                          SizedBox(width: 52, child: Text(t('Its colour'), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3))),
                          for (final c in _wearColours)
                            Expanded(
                              child: Center(
                                child: Press(
                                  onTap: () => _set(context, {'look': {'wear2': c, 'preset': ''}}),
                                  scale: .86,
                                  child: AnimatedContainer(
                                    duration: med,
                                    width: 26,
                                    height: 26,
                                    decoration: BoxDecoration(
                                      color: Color(RafiqLook({'body': c}).body),
                                      shape: BoxShape.circle,
                                      border: Border.all(color: hex(look.wear2) == c ? p.text : p.line, width: hex(look.wear2) == c ? 2.2 : 1),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  choice(t('Face'), 'face', [('plate', t('Visor')), ('bare', t('Bare'))]),
                  chips(t('Moves'), 'persona', [
                    ('cheerful', t('Cheerful')),
                    ('lazy', t('Lazy')),
                    ('shy', t('Shy')),
                    ('calm', t('Calm')),
                    ('mischief', t('Mischief')),
                    ('kind', t('Kind')),
                    ('robot', t('Robot')),
                    ('jelly', t('Jelly')),
                    ('floaty', t('Floaty')),
                    ('dreamy', t('Dreamy')),
                    ('curious', t('Curious')),
                    ('wise', t('Wise')),
                    ('groove', t('Groove')),
                    ('proud', t('Proud')),
                    ('hype', t('Hype')),
                    ('sweet', t('Sweet')),
                    ('sporty', t('Sporty')),
                  ]),
                ],
              ],
            ),
          ),
          ...rafiqHomeSections(context, accent),
          ...rafiqCompanionSections(context, accent),
          if (r.hasChannels) ...[
            Head(t('Reach you anywhere')),
            Group(
              note: t('What {} says on its own (a routine, a trigger, a check-in) also reaches you there, with AFH closed. You can write to it from there too.', r.name),
              children: [
                Tile(
                  t('Telegram'),
                  sub: r.telegram['paired'] == true
                      ? t('Connected · @{}', '${r.telegram['bot'] ?? ''}')
                      : r.telegram['on'] == true
                      ? t('One tap left: open the bot and press Start')
                      : t('Not connected'),
                  icon: LucideIcons.send,
                  onTap: () => openRafiqTelegram(context, accent),
                ),
              ],
            ),
          ],
          Head(t('On this phone')),
          Group(
            note: Platform.isAndroid
                ? (Push.on && Account.i.signedIn
                      ? t('{} reaches this phone with AFH closed too: what it says while you are away comes as a notification. You can switch that off, or hide the words, in its settings on the computer it lives on.', r.name)
                      : t('With "Stay in touch", Android keeps a small notification so {} can reach you while AFH is in the background. If you close AFH completely, messages wait until you open it.', r.name))
                : t('The iPhone lets AFH listen for a short while after you leave it. After that, messages wait until you open it: connect {}\'s Telegram bot (Triggers) to hear from it with AFH closed.', r.name),
            children: [
              ToggleTile(t('Tell me when it answers'), Settings.i.flag('rafiq.notify', true), (v) => Settings.i.put('rafiq.notify', v), icon: LucideIcons.bellRing, sub: t('And when it needs you')),
              ToggleTile(
                t('Calls go on outside the app'),
                Settings.i.flag('rafiq.island', true),
                (v) => Settings.i.put('rafiq.island', v),
                icon: LucideIcons.phoneCall,
                sub: Platform.isIOS ? t('A call stays on when you leave the app: in the Dynamic Island and on the lock screen') : t('A call stays on when you leave the app, with a notification to go back to it'),
              ),
              if (Platform.isAndroid)
                ToggleTile(
                  t('Stay in touch'),
                  Settings.i.flag('rafiq.touch'),
                  (v) async {
                    if (v && !await Notify.allowed()) return;
                    Settings.i.put('rafiq.touch', v);
                    Notify.working();
                  },
                  icon: LucideIcons.cable,
                  sub: t('Routines and check-ins reach you while AFH is in the background'),
                ),
            ],
          ),
        ],
      );
    },
  );
}

// ---- the model it thinks with ---------------------------------------------------------------

/// Rafiq's model: the same page as every other model choice in the app (screens/pick.dart), with the same
/// providers (the phone's, which Rafiq's machine shares), and its own choice, apart from the phone's chats.
/// The model page, opened on Rafiq's choice; the same page as AFH's, with a switch between the two. Picking on
/// AFH's side here sets the model new chats in AFH start with.
Future<void> pickRafiqModel(BuildContext context, Color accent) async {
  final got = await pickModel(context, phoneModels(), current: Settings.i.lastModel, phone: true, rafiqFirst: true);
  if (got == null) return;
  Settings.i.lastModel = got.row.key;
  Tap.mid();
}

/// Rafiq's side of the model page: its machine's models (the phone's providers, one set) and its own choice.
PickSide? rafiqSide() {
  final r = Rafiq.i;
  if (r.pc == null) return null;
  final now = r.model;
  var shared = false;
  return PickSide(
    label: t('{} model', r.name),
    current: now['providerID'] == null ? null : '${now['providerID']}/${now['id']}',
    effort: '${now['variant'] ?? ''}'.isEmpty ? null : '${now['variant']}',
    accent: (p) => rafiqInk(rafiqAccent(r.look), p),
    load: () async {
      // the phone's providers first, so Rafiq's list has every one of them (and again after they were changed)
      await r.shareProviders(force: shared);
      shared = true;
      return rafiqRows(await r.models());
    },
    top: (c, reload) => [const Padding(padding: EdgeInsets.only(bottom: 4), child: RafiqUsage(mine: true)), _RafiqExtras(reload: reload)],
    onPick: (context, got) async {
      // Rafiq works all day: on Google Antigravity that makes Google turning the account off likelier. Asked once.
      if (got.row.pid == 'antigravity' && !Settings.i.flag('rafiq.antigravityOk')) {
        final ok = await confirm(
          context,
          t('Use Google Antigravity for {}?', r.name),
          t("Google's terms allow Antigravity only inside Antigravity itself, and Google turns accounts off for it, sometimes after a few messages; a second time can be permanent. {} works all day (check-ins, routines, triggers), which makes it likelier. AFH stops at once if Google turns the account off.", r.name),
          t('I understand, use it'),
          danger: true,
        );
        if (!ok) return false;
        Settings.i.put('rafiq.antigravityOk', true, quiet: true);
      }
      try {
        await r.setModel(got.ref);
        r.joy.value++;
        Tap.mid();
        return true;
      } catch (e) {
        if (context.mounted) _oops(context, e);
        return false;
      }
    },
  );
}

/// The models on Rafiq's machine, as rows of the model page.
List<MRow> rafiqRows(J d) => [
  for (final m in asList(d['models']))
    MRow(
      pid: '${m['providerID']}',
      pname: '${m['provider'] ?? m['providerID']}',
      id: '${m['id']}',
      name: '${m['name'] ?? m['id']}',
      efforts: [
        for (final v in (m['variants'] as List? ?? const []))
          if ('$v' != 'default') '$v',
      ],
      raw: m,
    ),
];

/// Above Rafiq's list: its own ChatGPT plan sign-in and the free models, while it has neither.
class _RafiqExtras extends StatefulWidget {
  const _RafiqExtras({required this.reload});
  final VoidCallback reload;
  @override
  State<_RafiqExtras> createState() => _RafiqExtrasState();
}

class _RafiqExtrasState extends State<_RafiqExtras> {
  J? _data;
  HostPlanSignIn? _plan; // signing Rafiq's own machine in to the ChatGPT plan, in this phone's browser
  bool _freeBusy = false;

  @override
  void initState() {
    super.initState();
    Rafiq.i.models().then((d) => mounted ? setState(() => _data = d) : null).catchError((Object _) => null);
  }

  Future<void> _usePlan() async {
    final pc = Rafiq.i.pc;
    if (pc == null) return;
    final s = HostPlanSignIn();
    setState(() => _plan = s);
    try {
      final who = await s.run(pc);
      if (who == null || !mounted) return;
      Tap.mid();
      final d = await Rafiq.i.models();
      if (mounted) setState(() => _data = d);
      widget.reload();
      if (mounted) toast(context, t('{} can use your ChatGPT plan now', Rafiq.i.name));
    } catch (e) {
      if (mounted) _oops(context, e);
    } finally {
      if (mounted) setState(() => _plan = null);
    }
  }

  /// Kilo's free models on Rafiq's own machine: no account and no key. Its first free model becomes Rafiq's when it has none.
  Future<void> _useFree() async {
    final pc = Rafiq.i.pc;
    if (pc == null || _freeBusy) return;
    setState(() => _freeBusy = true);
    try {
      await pc.post('/api/providers', {'catalog': 'kilo'});
      // one set of providers: they are on in AFH on this phone too, and no longer taken as removed here
      final s = Settings.i;
      s.put('free.on', {...s.strings('free.on'), 'kilo'}.toList(), quiet: true);
      s.put('sync.gone', [for (final x in s.strings('sync.gone')) if (x != 'kilo') x], quiet: true);
      try {
        await pc.post('/api/providers/kilo/refresh');
      } catch (_) {} // the list it ships with is enough to start
      final d = await Rafiq.i.models();
      if (!mounted) return;
      setState(() => _data = d);
      final free = [
        for (final m in asList(d['models']))
          if (m['providerID'] == 'kilo') m,
      ];
      if (Rafiq.i.model['ready'] != true && free.isNotEmpty) {
        await Rafiq.i.setModel({'providerID': 'kilo', 'id': free.first['id']});
        Rafiq.i.joy.value++;
        if (mounted) Navigator.of(context).pop();
        return;
      }
      widget.reload();
      Tap.mid();
    } catch (e) {
      if (mounted) _oops(context, e);
    } finally {
      if (mounted) setState(() => _freeBusy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final d = _data;
    if (d == null) return const SizedBox();
    final models = asList(d['models']);
    final plan = !models.any((m) => m['providerID'] == 'chatgpt-plan');
    final free = !models.any((m) => m['providerID'] == 'kilo');
    if (!plan && !free) return const SizedBox();
    return Padding(
      padding: const EdgeInsets.fromLTRB(gutter, 6, gutter, 0),
      child: Group(
        children: [
          if (plan)
            Tile(
              _plan != null ? t('Waiting for OpenAI\'s page…') : t('Use my ChatGPT plan'),
              sub: t('OpenAI\'s own sign-in for apps, made for {}\'s machine itself. Go, Plus, Pro or Business.', Rafiq.i.name),
              icon: LucideIcons.sparkles,
              trail: _plan != null ? const Pulse(size: 16) : Icon(LucideIcons.chevronRight, size: 16, color: p.text3),
              onTap: _plan != null ? () => _plan?.cancel() : _usePlan,
            ),
          if (free)
            Tile(
              _freeBusy ? t('Adding free models…') : t('Use a free model'),
              sub: t('Free models, no account and no key. The companies that run them may log what you send and train on it, so keep private things out.'),
              icon: LucideIcons.gift,
              trail: _freeBusy ? const Pulse(size: 16) : Icon(LucideIcons.chevronRight, size: 16, color: p.text3),
              onTap: _freeBusy ? null : _useFree,
            ),
        ],
      ),
    );
  }
}

/// Its work on the user's computers (desk.py): each one that reaches it down its line, and the tasks it gave them.
class _DeskList extends StatelessWidget {
  const _DeskList({required this.accent, required this.onAsk});
  final Color accent;
  final ValueChanged<String> onAsk;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final pcs = r.deskComputers, work = r.deskTasks.reversed.toList();
    Future<void> op(String what, String id) async {
      try {
        await r.deskOp(what, id);
      } catch (e) {
        if (context.mounted) toast(context, '$e', bad: true);
      }
    }

    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 8, gutter, 24),
      children: [
        Text(
          pcs.isEmpty
              ? t('No computer of yours takes work from {} yet. On your PC: AFH → the account button → turn on “Take tasks from my other computers”, and “…and work in my projects” for coding work.', r.name)
              : t('Each task is a thread on that computer: open it there, or from this app.'),
          style: T.small.copyWith(color: p.text2),
        ),
        for (final c in pcs) ...[
          const SizedBox(height: 10),
          Row(
            children: [
              Icon(LucideIcons.monitor, size: 17, color: c['online'] == true ? accent : p.text3),
              const SizedBox(width: 8),
              Expanded(child: Text('${c['name'] ?? ''}', style: T.body.copyWith(color: p.text, fontWeight: FontWeight.w600))),
              Text(
                c['online'] != true ? t('Not in touch') : c['projectsOn'] == true ? t('{} projects', '${c['projects'] ?? 0}') : t('Task folder only'),
                style: T.small.copyWith(color: p.text2),
              ),
            ],
          ),
        ],
        if (pcs.isNotEmpty && work.isEmpty) ...[
          const SizedBox(height: 16),
          Btn(t('Ask it to work on my PC'), icon: LucideIcons.sparkles, kind: Kind.soft, onTap: () => onAsk(t('On my PC, run the tests in my project and fix what fails.'))),
        ],
        for (final j in work) ...[
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(color: p.surface, borderRadius: BorderRadius.circular(14), border: Border.all(color: p.line)),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${j['title'] ?? t('Task')}', style: T.body.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                const SizedBox(height: 3),
                Text(
                  '${j['paused'] == true ? t('Paused') : switch ('${j['state']}') { 'done' => t('Done'), 'failed' => t('Failed'), 'stopped' => t('Stopped'), 'sent' => t('Waiting to start'), 'waiting' => t('Waiting for a yes'), _ => t('Working') }} · ${j['computerName'] ?? ''}',
                  style: T.small.copyWith(color: p.text2),
                ),
                if (!const ['done', 'failed', 'stopped', 'sent'].contains(j['state'])) ...[
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      CChip(j['paused'] == true ? t('Resume') : t('Pause'), icon: j['paused'] == true ? LucideIcons.play : LucideIcons.pause, on: j['paused'] == true, onTap: () => op(j['paused'] == true ? 'resume' : 'pause', '${j['id']}')),
                      const SizedBox(width: 6),
                      CChip(t('Stop'), icon: LucideIcons.square, onTap: () => op('stop', '${j['id']}')),
                    ],
                  ),
                ],
              ],
            ),
          ),
        ],
      ],
    );
  }
}

/// A move's name as the page writes it.
String _moveName(String m) => m.isEmpty ? m : m[0].toUpperCase() + m.substring(1);
