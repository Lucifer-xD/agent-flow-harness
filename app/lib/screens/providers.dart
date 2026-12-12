// Model providers for chats on the phone: sign in, paste a key, or bring a provider that is already
// set up (from one of your computers in one tap, or from a share code). The models it can use are
// fetched at once. Keys stay in the phone's secure storage and chats go straight to the provider.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/ai.dart';
import '../core/l10n.dart';
import '../core/muse_web.dart' show museWebAuth;
import '../core/provshare.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/signin.dart';
import '../core/store.dart';
import '../core/sync.dart';
import '../ui/badge.dart';
import '../ui/zero.dart';
import 'account.dart';
import 'antigravity_app.dart';
import 'chatgpt_signin.dart';
import 'claude_code.dart';
import 'rafiq.dart' show rafiqAccent;
import 'rafiq_device.dart' show RafiqDeviceScreen;

class ProvidersScreen extends StatefulWidget {
  const ProvidersScreen({super.key});
  @override
  State<ProvidersScreen> createState() => _ProvidersScreenState();
}

/// The two ChatGPT sign-ins are told apart by what they are for.
String providerTitle(Provider p) => p.id == 'chatgpt' ? 'ChatGPT (Codex)' : p.name;

class _ProvidersScreenState extends State<ProvidersScreen> {
  final _q = TextEditingController();
  bool _all = false;

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Widget _tile(Provider p) => Tile(
    providerTitle(p),
    sub: p.ready ? connectedText(p) : (p.free ? t('Free models, one tap') : p.blurb),
    subMax: 2,
    titleMax: 2,
    lead: LogoBox(p.id, name: p.name),
    trail: p.ready ? (p.on ? Dot(context.p.good) : Pill(t('Off'), dense: true)) : (p.free ? Pill(t('Free'), dense: true) : (p.login != null ? Pill(t('Sign in'), dense: true) : null)),
    arrow: true,
    onTap: () => go(context, ProviderScreen(p)),
  );

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Settings.i,
    builder: (context, _) {
      final q = _q.text.trim().toLowerCase();
      final found = [for (final p in providers) if ('${p.name} ${p.id}'.toLowerCase().contains(q)) p];
      final ready = [for (final p in providers) if (p.ready) p];
      int rank(Provider p) => switch (p.id) {
        'chatgpt-plan' => 7,
        'chatgpt-chat' => 6,
        'chatgpt' => 5,
        'antigravity' => 4,
        'openrouter' => 3,
        _ => p.loginOnly ? 2 : (p.login != null ? 1 : 0),
      };
      final free = [for (final p in providers) if (p.free && !p.ready) p];
      final popular = [for (final p in providers) if (p.featured && !p.ready && !p.free) p]..sort((a, b) => rank(b) - rank(a));
      final more = [for (final p in providers) if (!p.featured && !p.ready && !p.own) p];
      return AppPage(
        title: t('Models'),
        sub: t('Sign in or paste a key. Keys stay on your devices and chats go straight to the provider.'),
        slivers: [
          pad([
            const OneSetCard(),
            const SizedBox(height: 14),
            Field(_q, hint: t('Search providers'), icon: LucideIcons.search, onChanged: (_) => setState(() {})),
            if (q.isNotEmpty) ...[
              if (found.isEmpty)
                Empty(LucideIcons.searchX, t('Nothing found'), t('Any server that speaks the OpenAI API works as a Custom server.'))
              else ...[
                const SizedBox(height: 16),
                Group(children: [for (final p in found.take(40)) _tile(p)]),
              ],
            ] else ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: Btn(t('From my computer'), icon: LucideIcons.monitorDown, kind: Kind.soft, small: true, onTap: () => bringProviders(context)),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Btn(t('Paste a code'), icon: LucideIcons.clipboardPaste, kind: Kind.soft, small: true, onTap: () => addFromCode(context)),
                  ),
                ],
              ),
              if (ready.isNotEmpty) Group(title: t('Connected'), children: [for (final p in ready) _tile(p)]),
              Group(
                title: t('On your computer'),
                children: [
                  Tile(
                    t('Claude subscription'),
                    sub: t('Your Pro or Max plan through Claude Code, on one of your computers or servers'),
                    subMax: 2,
                    lead: const LogoBox('anthropic', name: 'Claude'),
                    arrow: true,
                    onTap: () => go(context, const ClaudeCodeScreen()),
                  ),
                  Tile(
                    t('Antigravity app'),
                    sub: t('Your Google AI plan through Antigravity, on one of your computers'),
                    subMax: 2,
                    lead: const LogoBox('antigravity', name: 'Antigravity'),
                    arrow: true,
                    onTap: () => go(context, const AntigravityAppScreen()),
                  ),
                ],
              ),
              if (free.isNotEmpty) Group(title: t('Free, no account and no key'), children: [for (final p in free) _tile(p)]),
              Group(title: t('Popular'), children: [for (final p in popular) _tile(p)]),
              if (_all)
                Group(title: t('More'), children: [for (final p in more) _tile(p)])
              else ...[
                const SizedBox(height: 16),
                Btn(t('Show every provider'), kind: Kind.soft, onTap: () => setState(() => _all = true)),
              ],
            ],
          ]),
        ],
      );
    },
  );
}

String connectedText(Provider p) {
  final account = '${Settings.i.auth[p.id]?['account'] ?? ''}';
  final n = (Settings.i.models[p.id] ?? const []).length;
  final parts = [if (account.isNotEmpty) account, if (!p.offers) t('Dictation only') else if (n > 0) n == 1 ? t('1 model') : t('{} models', n)];
  return parts.isEmpty ? t('Connected') : parts.join(' · ');
}

/// Fetches the provider's models and keeps them, with their names and effort levels.
Future<void> refreshModels(Provider p) async {
  final got = await listModels(p);
  await Settings.i.setModels(p.id, got.ids, about: got.about);
  Settings.i.lastModel ??= got.ids.isEmpty ? null : '${p.id}/${got.ids.first}';
}

// ---- bringing a provider in -----------------------------------------------------------------

/// Reads a share code (the one on the clipboard, else one the user pastes) and offers to add it.
Future<void> addFromCode(BuildContext context) async {
  var code = (await Clipboard.getData(Clipboard.kTextPlain))?.text ?? '';
  if (!context.mounted) return;
  if (!looksLikeShare(code)) {
    code = await askText(context, t('Paste a share code'), hint: 'AFH-PROVIDER-1:…', action: t('Continue'), lines: 4) ?? '';
    if (code.trim().isEmpty || !context.mounted) return;
  }
  var password = '';
  while (true) {
    try {
      final shared = await readShare(code, password: password);
      if (!context.mounted) return;
      await sheet<void>(context, (c) => _SharedSheet(shared), title: t('Add this provider?'));
      return;
    } on NeedsPassword catch (e) {
      if (!context.mounted) return;
      final got = await askText(context, e.wrong ? t('Wrong password. Try again') : t('This code is locked with a password'), hint: t('Password'), action: t('Open'));
      if (got == null || got.isEmpty || !context.mounted) return;
      password = got;
    } on ShareError catch (e) {
      if (context.mounted) toast(context, t(e.message), bad: true);
      return;
    }
  }
}

/// Adds what a code holds, then makes sure its models are known.
Future<Provider> _take(Shared shared) async {
  final p = await applyShared(shared);
  if ((Settings.i.models[p.id] ?? const []).isEmpty && p.ready) {
    try {
      await refreshModels(p);
    } catch (_) {} // it is added; the list can be fetched from its page
  }
  return p;
}

const _signInNote = 'Sign-ins are shared as they are. Some services end the older copy when the other one renews its sign-in, so one of you may have to sign in again.';

class _SharedSheet extends StatefulWidget {
  const _SharedSheet(this.shared);
  final Shared shared;
  @override
  State<_SharedSheet> createState() => _SharedSheetState();
}

class _SharedSheetState extends State<_SharedSheet> {
  bool _busy = false;
  String? _error;

  Future<void> _add() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final p = await _take(widget.shared);
      Tap.mid();
      if (!mounted) return;
      Navigator.pop(context);
      toast(context, t('{} is connected', p.name));
    } catch (e) {
      Tap.heavy();
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e is ShareError ? t(e.message) : (e is AiError ? e.message : '$e');
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final pal = context.p;
    final sh = widget.shared;
    final k = sh.taken;
    final n = k.models.length;
    final what = [
      if (n > 0) n == 1 ? t('1 model') : t('{} models', n),
      if (sh.signIn) t('Sign-in') else if (k.key.isNotEmpty) t('API key'),
      if ('${k.auth?['account'] ?? ''}'.isNotEmpty) '${k.auth!['account']}',
    ].join(' · ');
    return Padding(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Group(
            children: [Tile(k.name, sub: what.isEmpty ? k.base : what, subMax: 2, titleMax: 2, lead: LogoBox(k.catalog ?? k.id, name: k.name))],
          ),
          if (sh.wire == null) ...[
            const SizedBox(height: 12),
            Note(t('{} can\'t run on the phone yet.', k.name), icon: LucideIcons.circleAlert, color: pal.bad),
          ],
          if (sh.replaces) ...[
            const SizedBox(height: 12),
            Note(t('{} is already set up on this phone. Adding this adds its keys and sign-ins to yours.', k.name), icon: LucideIcons.plus, color: pal.text2),
          ],
          if (sh.signIn) ...[const SizedBox(height: 12), Note(t(_signInNote))],
          if (sh.local) ...[
            const SizedBox(height: 12),
            Note(t('Its address is on the computer it came from. After adding, change it to that computer\'s address on your network.'), color: pal.warn),
          ],
          if (!sh.hasSecrets) ...[const SizedBox(height: 12), Note(t('This code has no key or sign-in in it. You add your own after.'))],
          Fold(
            open: _error != null,
            child: Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Note(_error ?? '', icon: LucideIcons.circleAlert, color: pal.bad),
            ),
          ),
          const SizedBox(height: 16),
          if (sh.wire != null) Btn(t('Add to this phone'), icon: LucideIcons.plus, busy: _busy, onTap: _add),
        ],
      ),
    );
  }
}

/// Providers from the user's own computers: one tap brings one over, with its key or sign-in.
Future<void> bringProviders(BuildContext context) => sheet<void>(context, (c) => const _BringSheet(), full: true, title: t('From my computer'));

class _BringSheet extends StatefulWidget {
  const _BringSheet();
  @override
  State<_BringSheet> createState() => _BringSheetState();
}

class _BringSheetState extends State<_BringSheet> {
  Computer? _pc;
  List<Map<String, dynamic>>? _list;
  String? _error, _busy;
  final _done = <String>{};

  @override
  void initState() {
    super.initState();
    _start();
  }

  Future<void> _start() async {
    if (!Account.i.signedIn) return;
    if (!Account.i.loaded) await Account.i.refresh();
    final on = [for (final c in Account.i.computers) if (c.online) c];
    if (on.length == 1 && mounted) _open(on.first);
    if (mounted) setState(() {});
  }

  Future<void> _open(Computer c) async {
    setState(() {
      _pc = c;
      _list = null;
      _error = null;
    });
    try {
      final got = await computerProviders(Pc(c));
      if (mounted && _pc == c) setState(() => _list = got);
    } on ApiError catch (e) {
      if (mounted && _pc == c) setState(() => _error = e.message);
    }
  }

  Future<void> _bring(Map<String, dynamic> x) async {
    final id = '${x['id']}';
    if (_busy != null) return;
    setState(() {
      _busy = id;
      _error = null;
    });
    try {
      final p = await _take(await bringFrom(Pc(_pc!), id));
      Tap.mid();
      if (mounted) {
        setState(() => _done.add(id));
        toast(context, t('{} is connected', p.name));
      }
    } catch (e) {
      Tap.heavy();
      if (mounted) setState(() => _error = e is ShareError ? t(e.message) : (e is ApiError ? e.message : (e is AiError ? e.message : '$e')));
    }
    if (mounted) setState(() => _busy = null);
  }

  @override
  Widget build(BuildContext context) {
    final pal = context.p;
    final on = [for (final c in Account.i.computers) if (c.online) c];
    final Widget body;
    if (!Account.i.signedIn) {
      body = Empty(
        LucideIcons.monitor,
        t('Sign in to AFH first'),
        t('Sign in with the AFH account you use on your computers. Then every provider on them comes here in one tap.'),
        action: t('Sign in'),
        onTap: () {
          Navigator.pop(context);
          go(context, const SignInScreen());
        },
      );
    } else if (on.isEmpty) {
      body = Empty(LucideIcons.monitorOff, t('No computer is online'), t('Open AFH on a computer that is signed in to your account, then try again.'), action: t('Try again'), onTap: () async {
        await Account.i.refresh();
        _start();
      });
    } else if (_pc == null) {
      body = Group(
        title: t('Which computer?'),
        children: [for (final c in on) Tile(c.name, icon: LucideIcons.monitor, arrow: true, onTap: () => _open(c))],
      );
    } else if (_list == null && _error == null) {
      body = const Padding(padding: EdgeInsets.all(40), child: Center(child: Pulse(size: 22)));
    } else {
      final list = _list ?? const <Map<String, dynamic>>[];
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Fold(
            open: _error != null,
            child: Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Note(_error ?? '', icon: LucideIcons.circleAlert, color: pal.bad),
            ),
          ),
          if (list.isEmpty && _error == null)
            Empty(LucideIcons.box, t('Nothing set up there yet'), t('Add a provider in AFH on {} first.', _pc!.name))
          else if (list.isNotEmpty)
            Group(
              title: t('On {}', _pc!.name),
              trailing: on.length > 1
                  ? Press(
                      onTap: () => setState(() => _pc = null),
                      child: Text(t('Change'), style: T.label.copyWith(color: pal.accent)),
                    )
                  : null,
              children: [
                for (final x in list)
                  () {
                    final id = '${x['id']}';
                    final n = [for (final m in (x['models'] as List? ?? const [])) if (m is Map && m['hidden'] != true) m].length;
                    final here = providers.any((p) => p.id == id && p.ready);
                    final account = '${x['account'] ?? ''}';
                    return Tile(
                      '${x['name'] ?? id}',
                      sub: [if (account.isNotEmpty) account, n == 1 ? t('1 model') : t('{} models', n), if (here && !_done.contains(id)) t('already on this phone')].join(' · '),
                      subMax: 2,
                      lead: LogoBox('${x['catalog'] ?? id}', name: '${x['name'] ?? id}'),
                      trail: _busy == id
                          ? const Pulse()
                          : Icon(_done.contains(id) ? LucideIcons.circleCheck : LucideIcons.download, size: 19, color: _done.contains(id) ? pal.good : pal.accent),
                      onTap: () => _bring(x),
                    );
                  }(),
              ],
            ),
          const SizedBox(height: 14),
          Note(t('Keys and sign-ins travel locked between that computer and this phone. The AFH server in between can\'t open them.'), icon: LucideIcons.lock),
        ],
      );
    }
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom),
      child: body,
    );
  }
}

// ---- sending a provider out -----------------------------------------------------------------

class _ShareSheet extends StatefulWidget {
  const _ShareSheet(this.p);
  final Provider p;
  @override
  State<_ShareSheet> createState() => _ShareSheetState();
}

class _ShareSheetState extends State<_ShareSheet> {
  Provider get p => widget.p;
  final _pw = TextEditingController();
  bool _lock = false, _busy = false;
  String? _sending, _error;
  final _sent = <String>{};

  @override
  void initState() {
    super.initState();
    if (Account.i.signedIn && !Account.i.loaded) Account.i.refresh().then((_) => mounted ? setState(() {}) : null);
  }

  @override
  void dispose() {
    _pw.dispose();
    super.dispose();
  }

  Future<String?> _code() async {
    final pw = _lock ? _pw.text : '';
    if (_lock && pw.isEmpty) {
      setState(() => _error = t('Type the password to lock the code with.'));
      return null;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      return await makeShare(p, password: pw);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _copy() async {
    final code = await _code();
    if (code != null && mounted) copyText(context, code, t('Code copied'));
  }

  Future<void> _send() async {
    final code = await _code();
    if (code != null) await SharePlus.instance.share(ShareParams(text: code, subject: t('{} for AFH', p.name)));
  }

  Future<void> _to(Computer c) async {
    if (_sending != null) return;
    setState(() {
      _sending = c.id;
      _error = null;
    });
    try {
      await sendTo(Pc(c), p);
      Tap.mid();
      if (mounted) {
        setState(() => _sent.add(c.id));
        toast(context, t('{} is on {} now', p.name, c.name));
      }
    } catch (e) {
      Tap.heavy();
      if (mounted) setState(() => _error = e is ShareError ? t(e.message) : (e is ApiError ? e.message : '$e'));
    }
    if (mounted) setState(() => _sending = null);
  }

  @override
  Widget build(BuildContext context) {
    final pal = context.p;
    final on = [for (final c in Account.i.computers) if (c.online) c];
    return SingleChildScrollView(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (on.isNotEmpty)
            Group(
              title: t('Send to a computer'),
              children: [
                for (final c in on)
                  Tile(
                    c.name,
                    sub: _sent.contains(c.id) ? t('Sent') : t('One tap. Its key or sign-in goes locked.'),
                    icon: LucideIcons.monitor,
                    trail: _sending == c.id
                        ? const Pulse()
                        : Icon(_sent.contains(c.id) ? LucideIcons.circleCheck : LucideIcons.send, size: 18, color: _sent.contains(c.id) ? pal.good : pal.accent),
                    onTap: () => _to(c),
                  ),
              ],
            ),
          Head(t('Or as a code'), top: on.isEmpty ? 6 : 26),
          Text(
            t('One code holds this provider with its key or sign-in, its models and their effort levels. It opens in AFH on Windows, Mac and other phones.'),
            style: T.sub.copyWith(color: pal.text2),
          ),
          const SizedBox(height: 12),
          Group(
            children: [ToggleTile(t('Lock with a password'), _lock, (v) => setState(() => _lock = v), sub: t('Only someone who knows it can open the code'), icon: LucideIcons.lock)],
          ),
          Fold(
            open: _lock,
            child: Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Field(_pw, hint: t('Password'), secret: true, code: true),
            ),
          ),
          Fold(
            open: _error != null,
            child: Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Note(_error ?? '', icon: LucideIcons.circleAlert, color: pal.bad),
            ),
          ),
          const SizedBox(height: 14),
          Row(
            children: [
              Expanded(child: Btn(t('Copy the code'), icon: LucideIcons.copy, busy: _busy, onTap: _copy)),
              const SizedBox(width: 10),
              Expanded(child: Btn(t('Send…'), icon: LucideIcons.share2, kind: Kind.soft, onTap: _busy ? null : _send)),
            ],
          ),
          const SizedBox(height: 14),
          Note(
            p.signedIn
                ? '${t('Whoever has the code can use your account. Send it only to people you trust.')} ${t(_signInNote)}'
                : t('Whoever has the code can use your account. Send it only to people you trust.'),
            icon: LucideIcons.shieldAlert,
            color: pal.warn,
          ),
        ],
      ),
    );
  }
}

// ---- one provider ---------------------------------------------------------------------------

class ProviderScreen extends StatefulWidget {
  const ProviderScreen(this.p, {super.key});
  final Provider p;
  @override
  State<ProviderScreen> createState() => _ProviderScreenState();
}

/// Sign-ins where the service shows a code to type on its own page.
const _codeSites = {'copilot': 'GitHub', 'xai': 'xAI', 'minimax': 'MiniMax', 'minimax-cn': 'MiniMax'};

class _ProviderScreenState extends State<ProviderScreen> {
  Provider get p => widget.p;
  late final _key = TextEditingController(text: Settings.i.keys[p.id] ?? '');
  late final _base = TextEditingController(text: Settings.i.baseUrl(p.id) ?? '');
  final _find = TextEditingController();
  late final _params = {for (final x in p.params) x.name: TextEditingController(text: Settings.i.param(p.id, x.name) ?? x.fallback)};
  bool _hide = true, _busy = false, _every = false, _adding = false;
  String? _error;
  SignIn? _signin;

  @override
  void dispose() {
    _signin?.cancel();
    _key.dispose();
    _base.dispose();
    _find.dispose();
    for (final c in _params.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _check() async {
    await refreshModels(p);
    Tap.mid();
    if (mounted) toast(context, t('{} is connected', p.name));
  }

  Future<void> _save({bool force = false}) async {
    FocusScope.of(context).unfocus();
    final key = _key.text.trim();
    final oldBase = Settings.i.baseUrl(p.id), old = Settings.i.keys[p.id];
    if (p.needsAddress) {
      final url = _base.text.trim();
      if (!RegExp(r'^https?://').hasMatch(url)) return setState(() => _error = t('Enter the server address, starting with http:// or https://'));
      Settings.i.setBaseUrl(p.id, url);
    } else if (key.isEmpty && !p.free) {
      return setState(() => _error = t('Paste your API key first.'));
    }
    final wasFree = Settings.i.strings('free.on').contains(p.id);
    if (p.free) Settings.i.put('free.on', {...Settings.i.strings('free.on'), p.id}.toList(), quiet: true);
    for (final e in _params.entries) {
      Settings.i.setParam(p.id, e.key, e.value.text.trim());
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    final adding = _adding && key != old;
    if (adding) Settings.i.addAnother(p.id);
    await Settings.i.setKey(p.id, key);
    Settings.i.addAnother(null);
    try {
      await _check();
      if (mounted) setState(() => _adding = false);
    } on AiError catch (e) {
      if (!force) {
        if (adding) {
          // the new key did not work: it goes, and the account that was in use is in use again
          final bad = (Settings.i.accounts[p.id] ?? const []).where((a) => a['api_key'] == key).firstOrNull;
          if (bad != null) await Settings.i.removeAccount(p.id, '${bad['id']}');
          final was = (Settings.i.accounts[p.id] ?? const []).where((a) => a['api_key'] == old).firstOrNull;
          if (was != null) await Settings.i.useAccount(p.id, '${was['id']}');
        } else {
          await Settings.i.setKey(p.id, old);
        }
        if (p.free && !wasFree) Settings.i.put('free.on', Settings.i.strings('free.on').where((x) => x != p.id).toList());
        if (p.needsAddress) Settings.i.setBaseUrl(p.id, oldBase);
      } else if (mounted) {
        setState(() => _adding = false);
      }
      Tap.heavy();
      if (mounted) setState(() => _error = e.message);
    }
    if (mounted) setState(() => _busy = false);
  }

  /// One more key or sign-in for this provider: AFH moves to it by itself when the one in use hits its limit.
  Future<void> _another() async {
    Tap.light();
    if (p.signedIn || (Settings.i.auth[p.id] != null && p.login != null)) {
      Settings.i.addAnother(p.id);
      try {
        if (p.login == 'chatgpt-web') await ChatgptSignInScreen.forget(); // the site would open on the account that is already here
        await _signIn();
      } finally {
        Settings.i.addAnother(null);
      }
      return;
    }
    setState(() {
      _adding = true;
      _error = null;
      _key.clear();
    });
  }

  String _left(int seconds) => seconds >= 3600 ? t('{} h', (seconds / 3600).ceil()) : t('{} min', (seconds / 60).ceil());

  Widget _accounts() {
    final pal = context.p;
    final s = Settings.i;
    final list = s.accounts[p.id] ?? const <Map<String, dynamic>>[];
    final inUse = s.activeAccount(p.id)?['id'];
    String state(Map<String, dynamic> a) {
      if (!s.accountOn(a)) return t('Switched off');
      if (a['id'] == inUse) return t('In use');
      return s.resting(a) > 0 ? t('Resting, back in {}', _left(s.resting(a))) : t('Ready');
    }

    return Group(
      title: t('Accounts'),
      note: t('When the account in use reaches its limit, AFH moves to the next one by itself and carries on. Tap one to use it now, switch one off to keep it out, or remove it.'),
      children: [
        for (final a in list)
          Tile(
            s.accountLabel(p.id, a),
            sub: state(a),
            icon: !s.accountOn(a) ? LucideIcons.circleOff : (a['id'] == inUse ? LucideIcons.circleCheck : (s.resting(a) > 0 ? LucideIcons.moon : LucideIcons.circle)),
            color: a['id'] == inUse && s.accountOn(a) ? pal.good : pal.text3,
            onTap: a['id'] == inUse
                ? null
                : () async {
                    Tap.light();
                    await s.useAccount(p.id, '${a['id']}');
                    if (mounted) _key.text = s.keys[p.id] ?? '';
                  },
            trail: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (list.length > 1)
                  Toggle(
                    s.accountOn(a),
                    onChanged: (on) async {
                      if (!await s.setAccountOn(p.id, '${a['id']}', on)) {
                        if (mounted) toast(context, t('Keep at least one account switched on.'), bad: true);
                        return;
                      }
                      if (mounted) _key.text = s.keys[p.id] ?? '';
                    },
                  ),
                Ic(
                  LucideIcons.trash2,
                  icon_: 17,
                  color: pal.bad,
                  tip: t('Remove'),
                  onTap: () async {
                    if (list.length < 2) return _remove(); // the only one: the same as signing out
                    if (!await confirm(context, t('Remove this account?'), t('{} is removed from this phone.', s.accountLabel(p.id, a)), t('Remove'), danger: true)) return;
                    await s.removeAccount(p.id, '${a['id']}');
                    if (mounted) _key.text = s.keys[p.id] ?? '';
                  },
                ),
              ],
            ),
          ),
        Tile(t('Add another account'), icon: LucideIcons.plus, color: pal.accent, onTap: _busy ? null : _another),
      ],
    );
  }

  /// The provider's models, each with a switch: the ones switched off stay out of the model picker.
  Widget _models(List<String> models) {
    final pal = context.p;
    final s = Settings.i;
    final q = _find.text.trim().toLowerCase();
    final found = q.isEmpty ? models : [for (final m in models) if (m.toLowerCase().contains(q) || modelLabel(p.id, m).toLowerCase().contains(q)) m];
    final shown = _every || q.isNotEmpty ? found : found.take(6).toList();
    final on = models.where((m) => s.modelOn(p.id, m)).length;
    return Group(
      title: t('Models'),
      note: t('{} of {} are on. Switch off the ones you don\'t want in the model picker.', on, models.length),
      trailing: models.length > 6 && q.isEmpty
          ? Press(
              onTap: () => setState(() => _every = !_every),
              child: Text(_every ? t('Less') : t('All {}', models.length), style: T.label.copyWith(color: pal.accent)),
            )
          : null,
      children: [
        if (models.length > 6)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
            child: Field(_find, hint: t('Find a model'), icon: LucideIcons.search, onChanged: (_) => setState(() {})),
          ),
        if (models.length > 1)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 2),
            child: Row(
              children: [
                Btn(t('All on'), small: true, wide: false, kind: Kind.soft, onTap: on == models.length ? null : () => s.setModelsOn(p.id, found, true)),
                const SizedBox(width: 8),
                Btn(
                  t('All off but one'),
                  small: true,
                  wide: false,
                  kind: Kind.soft,
                  onTap: found.length < 2 && q.isEmpty
                      ? null
                      : () async {
                          // what is listed goes off; when that is every model, the first one stays
                          final rest = q.isEmpty ? found.skip(1).toList() : found;
                          if (!await s.setModelsOn(p.id, rest, false) && mounted) toast(context, t('Keep at least one model switched on.'), bad: true);
                        },
                ),
              ],
            ),
          ),
        for (final m in shown)
          Tile(
            modelLabel(p.id, m),
            sub: m,
            subMax: 1,
            lead: Opacity(opacity: s.modelOn(p.id, m) ? 1 : .45, child: LogoBox(p.id, name: p.name, model: m, size: 32)),
            trail: Toggle(
              s.modelOn(p.id, m),
              onChanged: (v) async {
                if (!await s.setModelsOn(p.id, [m], v) && mounted) toast(context, t('Keep at least one model switched on.'), bad: true);
              },
            ),
          ),
        if (shown.isEmpty) Padding(padding: const EdgeInsets.all(16), child: Text(t('No model matches.'), style: T.sub.copyWith(color: pal.text3))),
      ],
    );
  }

  Future<void> _refresh() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await _check();
    } on AiError catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _signIn() async {
    FocusScope.of(context).unfocus();
    if ((p.login == 'chatgpt-web' || p.login == 'gemini-web' || p.login == 'muse-web') && Rafiq.i.pc != null && Rafiq.i.online) {
      final r = Rafiq.i;
      return actions(context, title: t('Sign in to {}', p.name), [
        Act(t("In {}'s browser", r.name), LucideIcons.globe, _signInAtRafiq, sub: t('Sign in on the website yourself, with any account (Google too). No computer needed.')),
        p.login == 'chatgpt-web'
            ? Act(t('On this phone'), LucideIcons.smartphone, _signInOnSite, sub: t("chatgpt.com inside the app: e-mail, Apple or Microsoft. Google doesn't work here."))
            : Act(t('Paste the cookies'), LucideIcons.clipboardPaste, p.login == 'muse-web' ? _pasteMuse : _pasteGemini, sub: t("From a computer's browser.")),
      ]);
    }
    if (p.login == 'chatgpt-web') return _signInOnSite();
    if (p.login == 'gemini-web') return _pasteGemini();
    if (p.login == 'muse-web') return _pasteMuse();
    if (p.login == 'antigravity' &&
        !await confirm(
          context,
          t('Sign in to Google Antigravity?'),
          t(
            'Google\'s terms allow Antigravity only inside Antigravity itself, and Google turns Antigravity off for accounts that use it from other apps (AFH too), sometimes after a few messages; a second time can be permanent. Rafiq can use it too if you choose it for Rafiq, and an agent that works all day makes this likelier. AFH stops at once if Google turns the account off. Use an account you can afford to lose Antigravity on, or the ChatGPT plan (official) instead.',
          ),
          t('I understand, sign in'),
          danger: true,
        )) {
      return;
    }
    if (!mounted) return;
    final s = SignIn(p)..onCode = () => mounted ? setState(() {}) : null;
    setState(() {
      _signin = s;
      _error = null;
    });
    try {
      final account = await s.run();
      if (account == null || !mounted) return;
      _key.text = Settings.i.keys[p.id] ?? '';
      setState(() => _busy = true);
      await _check();
    } on AiError catch (e) {
      Tap.heavy();
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) {
        setState(() {
          _signin = null;
          _busy = false;
        });
      }
    }
  }

  /// ChatGPT (chat) / Gemini (web) signed in on the website itself, inside Rafiq's own browser: the user drives it from
  /// here (Google sign-in too, which a phone's web view can't do), Rafiq's computer reads the login its browser then
  /// holds, and the provider comes to this phone sealed, the way provider sharing brings one.
  Future<void> _signInAtRafiq() async {
    final r = Rafiq.i, pc = r.pc;
    if (pc == null) return;
    final id = switch (p.login) {
      'gemini-web' => 'gemini-chat',
      'muse-web' => 'muse-chat',
      _ => 'chatgpt-chat',
    };
    if (p.login == 'gemini-web' &&
        !await confirm(context, t('Connect Gemini (web)?'), t('This uses your Google login from a browser the way the Gemini website does, which Google\'s terms don\'t allow for other apps. Google could stop it working, or limit or ban the Google account, without warning. AFH keeps it to temporary chats and turns Gemini\'s own sandbox off. Use an account you can afford to lose.'), t('I understand, connect'), danger: true)) {
      return;
    }
    if (p.login == 'muse-web' && !await _museWarned()) return;
    if (!mounted) return;
    final link = DeviceLink(pc)..start();
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await link.signIn(id);
      if (!mounted) return;
      setState(() => _busy = false);
      final ok = await Navigator.of(context, rootNavigator: true).push<bool>(
        MaterialPageRoute(builder: (_) => RafiqDeviceScreen(link, accent: rafiqAccent(r.look), done: t("I'm signed in")), fullscreenDialog: true),
      );
      if (ok != true || !mounted) {
        unawaited(link.release().catchError((Object _) {}));
        return;
      }
      setState(() => _busy = true);
      final got = await link.signedIn(id);
      if (got['ok'] != true) throw AiError('${got['error'] ?? t("The sign-in didn't work. Try again.")}');
      await applyShared(await bringFrom(pc, id));
      Settings.i.put('sync.gone', Settings.i.strings('sync.gone').where((x) => x != p.id).toList(), quiet: true);
      if (!mounted) return;
      _key.text = Settings.i.keys[p.id] ?? '';
      await _check();
    } on AiError catch (e) {
      Tap.heavy();
      if (mounted) setState(() => _error = e.message);
    } catch (e) {
      Tap.heavy();
      if (mounted) setState(() => _error = e is ApiError ? e.message : '$e');
    } finally {
      link.dispose();
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Gemini (web): Google refuses its sign-in page inside an app's web view, so the Google cookies come from a
  /// browser (pasted here), or the whole provider comes from a computer with a share code.
  Future<void> _pasteGemini() async {
    if (!await confirm(context, t('Connect Gemini (web)?'), t('This uses your Google login from a browser the way the Gemini website does, which Google\'s terms don\'t allow for other apps. Google could stop it working, or limit or ban the Google account, without warning. AFH keeps it to temporary chats and turns Gemini\'s own sandbox off. Use an account you can afford to lose.'), t('I understand, connect'), danger: true)) return;
    if (!mounted) return;
    final text = await askText(
      context,
      t('Paste the gemini.google.com cookies'),
      hint: t('__Secure-1PSID=…; __Secure-1PSIDTS=… (from DevTools → Application → Cookies on a computer, or share Gemini (web) from AFH on your computer)'),
      action: t('Connect'),
      lines: 4,
    );
    if (text == null || text.trim().isEmpty || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      // the browser can be signed in to several Google accounts (/u/0 … /u/7): each becomes its own account here,
      // and the phone moves to the next one when one runs out. Sign in all of them, or only the ones ticked.
      final found = await geminiWebAccounts(text);
      if (!mounted) return;
      final chosen = found.length > 1 ? await _chooseGoogle(found) : found;
      if (chosen == null || chosen.isEmpty) {
        if (mounted) setState(() => _busy = false);
        return;
      }
      await saveGeminiWebAccounts(p, chosen);
      await _check();
    } on AiError catch (e) {
      Tap.heavy();
      if (mounted) setState(() => _error = e.message);
    }
    if (mounted) setState(() => _busy = false);
  }

  /// Muse (web): muse.ai's own sign-in, used the way its website uses it, which Meta's terms may not allow.
  Future<bool> _museWarned() => confirm(
    context,
    t('Connect Muse (web)?'),
    t("This uses your muse.ai login the way the muse.ai website does, which Meta's terms may not allow for other apps. Meta could stop it working or limit the account without warning. AFH always talks to Muse in a side chat of its own (never your main chat) and keeps Muse's own browser and tools off, so the work happens through AFH."),
    t('I understand, connect'),
    danger: true,
  );

  /// Muse (web): the muse.ai cookies pasted from a computer's browser (or the provider shared from AFH there).
  Future<void> _pasteMuse() async {
    if (!await _museWarned() || !mounted) return;
    final text = await askText(
      context,
      t('Paste the muse.ai cookies'),
      hint: t('hatch_sess=… (from DevTools → Application → Cookies on muse.ai on a computer, or share Muse (web) from AFH on your computer)'),
      action: t('Connect'),
      lines: 4,
    );
    if (text == null || text.trim().isEmpty || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final auth = await museWebAuth(text);
      await Settings.i.addAccounts(p.id, [
        {'auth': auth, 'label': '${auth['account']}'},
      ]);
      await _check();
    } on AiError catch (e) {
      Tap.heavy();
      if (mounted) setState(() => _error = e.message);
    }
    if (mounted) setState(() => _busy = false);
  }

  /// Which of the browser's Google accounts to sign in: all of them, or the ones ticked.
  Future<List<Map<String, dynamic>>?> _chooseGoogle(List<Map<String, dynamic>> found) {
    final on = {for (final a in found) '${a['authuser']}'};
    return sheet<List<Map<String, dynamic>>>(
      context,
      title: t('Which Google accounts?'),
      (c) => StatefulBuilder(
        builder: (c, set) => ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(gutter, 0, gutter, 24),
          children: [
            Text(t('This browser is signed in to {} Google accounts that open Gemini.', found.length), style: T.sub.copyWith(color: c.p.text2)),
            const SizedBox(height: 12),
            for (final a in found)
              Tile(
                '${a['account'] ?? ''}'.isEmpty ? t('Account {}', (a['authuser'] as num) + 1) : '${a['account']}',
                sub: '/u/${a['authuser']}',
                inset: 0,
                onTap: () => set(() => on.contains('${a['authuser']}') ? on.remove('${a['authuser']}') : on.add('${a['authuser']}')),
                trail: Toggle(on.contains('${a['authuser']}'), onChanged: (v) => set(() => v ? on.add('${a['authuser']}') : on.remove('${a['authuser']}'))),
              ),
            const SizedBox(height: 16),
            Btn(t('Sign in all {}', found.length), icon: LucideIcons.check, onTap: () => Navigator.pop(c, found)),
            const SizedBox(height: 8),
            Btn(
              t('Sign in the ticked ones'),
              kind: Kind.soft,
              onTap: on.isEmpty ? null : () => Navigator.pop(c, [for (final a in found) if (on.contains('${a['authuser']}')) a]),
            ),
          ],
        ),
      ),
    );
  }

  /// The normal ChatGPT chat: the user signs in on chatgpt.com, inside the app.
  Future<void> _signInOnSite() async {
    setState(() => _error = null);
    final account = await go<String>(context, ChatgptSignInScreen(p));
    if (account == null || !mounted) return;
    setState(() => _busy = true);
    try {
      await _check();
    } on AiError catch (e) {
      Tap.heavy();
      if (mounted) setState(() => _error = e.message);
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _remove() async {
    final gone = p.own ? t('It is removed from this phone. Your chats stay.') : t('Its key is removed from this phone. Your chats stay.');
    if (!await confirm(context, t('Disconnect {}?', p.name), gone, p.own ? t('Remove') : t('Disconnect'), danger: true)) return;
    await Settings.i.removeAccounts(p.id);
    if (p.free) Settings.i.put('free.on', Settings.i.strings('free.on').where((x) => x != p.id).toList(), quiet: true);
    Settings.i.put('sync.gone', {...Settings.i.strings('sync.gone'), p.id}.toList(), quiet: true); // not brought back from a computer by itself
    Settings.i.put('set.gone', {...Settings.i.strings('set.gone'), p.id}.toList(), quiet: true); // and it goes from every device of the account
    Settings.i.put('prov.off', Settings.i.strings('prov.off').where((x) => x != p.id).toList(), quiet: true);
    unawaited(Rafiq.i.shareProviders(force: true)); // and it goes from Rafiq's machine too: one set
    await Settings.i.setShared(p.id, null);
    if (p.needsAddress) Settings.i.setBaseUrl(p.id, null);
    if (p.login == 'chatgpt-web') await ChatgptSignInScreen.forget();
    _key.clear();
    _base.clear();
    if (p.own) {
      await removeOwnProvider(p.id);
      if (mounted) Navigator.of(context).maybePop();
      return;
    }
    if (mounted) setState(() => _error = null);
  }

  Widget _signing() {
    final s = _signin!;
    final pal = context.p;
    final site = s.code != null ? s.codeSite : (_codeSites[p.login] ?? '');
    return Panel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (s.code != null) ...[
            Text(t('Enter this code on {}', site), style: T.sub.copyWith(color: pal.text2)),
            const SizedBox(height: 10),
            Press(
              onTap: () => copyText(context, s.code!, t('Code copied')),
              child: Text(
                s.code!,
                textAlign: TextAlign.center,
                style: T.display.copyWith(fontFamily: mono, color: pal.text, letterSpacing: 3),
              ),
            ),
            const SizedBox(height: 16),
            Btn(
              t('Copy code and open {}', site),
              icon: LucideIcons.externalLink,
              onTap: () {
                Clipboard.setData(ClipboardData(text: s.code!));
                launchUrl(Uri.parse(s.codeUrl!), mode: LaunchMode.externalApplication);
              },
            ),
            const SizedBox(height: 14),
          ],
          Row(
            children: [
              const Pulse(),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  s.code != null
                      ? t('Waiting for you to approve AFH on {}…', site)
                      : (site.isNotEmpty ? t('Asking {} for a code…', site) : t('Finish signing in in the browser, then come back here.')),
                  style: T.sub.copyWith(color: pal.text2),
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Btn(
            t('Cancel'),
            kind: Kind.soft,
            onTap: () {
              s.cancel();
              setState(() => _signin = null);
            },
          ),
        ],
      ),
    );
  }

  String get _signInText => switch (p.login) {
    'chatgpt-plan' => t(
      'OpenAI\'s own sign-in for apps like AFH: approve AFH on OpenAI\'s page and your Go, Plus, Pro or Business plan pays. You can cap what AFH uses in ChatGPT\'s settings. The safe choice for Rafiq.',
    ),
    'chatgpt' => t('Chat on your ChatGPT plan. No API key and no extra cost.'),
    'chatgpt-web' => t('The normal ChatGPT chat with your own account, the one on chatgpt.com. Not Codex.'),
    'gemini-web' => t('The Gemini chat with your own Google account, the one on gemini.google.com. Paste its cookies, or share it from AFH on your computer.'),
    'muse-web' => t('Muse Spark on your own muse.ai account, with its free limits. AFH always uses a side chat, never your main Muse chat.'),
    'copilot' => t('Sign in with the GitHub account that has Copilot, and chat on that plan.'),
    'antigravity' => t('Sign in with Google and use Gemini and Claude on your Antigravity plan. No API key.'),
    'xai' => t('Sign in with your SuperGrok or X Premium+ plan, or paste an API key below.'),
    'minimax' || 'minimax-cn' => t('Sign in with your MiniMax Token Plan, or paste an API key below.'),
    _ => t('Sign in and {} makes a key for AFH by itself.', p.name),
  };

  String get _signInLabel => switch (p.login) {
    'chatgpt-plan' => t('Continue with ChatGPT'),
    'chatgpt' => t('Sign in with ChatGPT'),
    'chatgpt-web' => t('Sign in to ChatGPT'),
    'gemini-web' => t('Paste the Gemini login'),
    'muse-web' => t('Sign in to Muse'),
    'copilot' => t('Sign in with GitHub'),
    'antigravity' => t('Sign in with Google'),
    'xai' => t('Sign in with xAI'),
    'minimax' || 'minimax-cn' => t('Sign in with MiniMax'),
    _ => t('Sign in with {}', p.name),
  };

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Settings.i,
    builder: (context, _) {
      final pal = context.p;
      final account = Settings.i.auth[p.id];
      final models = Settings.i.models[p.id] ?? const <String>[];
      // signed in with tokens: the key fields have nothing to add
      final signed = p.signedIn;
      final keyed = account != null && keyLogins.containsKey(account['type']) && (Settings.i.keys[p.id] ?? '').isNotEmpty;
      final keyFields = !p.loginOnly && !signed && _signin == null && (!keyed || _adding);
      return AppPage(
        title: providerTitle(p),
        // a provider you sign in to says what the sign-in gives you just below: the short line would say it twice
        sub: p.ready ? connectedText(p) : (p.login != null ? null : p.blurb),
        actions: [Logo(p.id, name: p.name, size: 22), const SizedBox(width: 10)],
        slivers: [
          pad([
            if (p.login != null && _signin != null)
              _signing()
            else if (signed || keyed)
              Group(
                children: [
                  Tile(
                    t('Signed in'),
                    sub: [if ('${account?['account'] ?? ''}'.isNotEmpty) '${account!['account']}', if ('${account?['plan'] ?? ''}'.isNotEmpty) '${account!['plan']}'].join(' · '),
                    icon: LucideIcons.circleCheck,
                    color: pal.good,
                  ),
                ],
              )
            else if (p.login != null) ...[
              Text(_signInText, style: T.sub.copyWith(color: pal.text2)),
              const SizedBox(height: 14),
              Btn(_signInLabel, icon: LucideIcons.logIn, busy: _busy, onTap: _signIn),
              if (p.loginOnly) ...[
                const SizedBox(height: 12),
                Press(
                  onTap: () => bringProviders(context),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 4),
                    child: Row(
                      children: [
                        Icon(LucideIcons.monitorDown, size: 15, color: pal.accent),
                        const SizedBox(width: 7),
                        Flexible(child: Text(t('Already signed in on your computer? Bring it from there'), style: T.label.copyWith(color: pal.accent))),
                      ],
                    ),
                  ),
                ),
              ],
            ],
            if (p.free && keyFields && !p.ready) ...[
              Note(t(p.notice), icon: LucideIcons.gift, color: pal.good),
              const SizedBox(height: 14),
              Btn(
                t('Connect, no key'),
                icon: LucideIcons.plug,
                busy: _busy,
                onTap: () {
                  _key.clear();
                  _save();
                },
              ),
              Head(t('Or use your own key')),
            ],
            if (p.free && p.keyless && p.ready) ...[
              Note(t(p.notice), icon: LucideIcons.gift, color: pal.good),
              const SizedBox(height: 14),
            ],
            if (keyFields) ...[
              if (p.login != null) Head(t('Or paste an API key')),
              if (p.needsAddress) ...[
                Field(
                  _base,
                  label: t('Server address'),
                  code: true,
                  type: TextInputType.url,
                  hint: p.custom || p.base.isEmpty ? 'http://192.168.1.20:11434/v1' : p.base.replaceFirst(RegExp(r'localhost|127\.0\.0\.1'), '192.168.1.20'),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 8, 4, 16),
                  child: Text(
                    p.custom
                        ? t('Any server that speaks the OpenAI chat API: Ollama, LM Studio, vLLM, LiteLLM…')
                        : (p.own ? t('The address this provider answers at.') : t('Use the address of the computer running it on your network, not localhost.')),
                    style: T.small.copyWith(color: pal.text3),
                  ),
                ),
              ],
              for (final x in p.params) ...[Field(_params[x.name]!, label: x.label, code: true), const SizedBox(height: 14)],
              if (p.hint.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 0, 4, 14),
                  child: Text(p.hint, style: T.small.copyWith(color: pal.text3)),
                ),
              Field(
                _key,
                label: p.noKey ? t('API key (optional)') : t('API key'),
                hint: p.keyHint,
                secret: _hide,
                code: true,
                trail: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Ic(
                      LucideIcons.clipboardPaste,
                      icon_: 17,
                      color: pal.text2,
                      tip: t('Paste'),
                      onTap: () async {
                        final d = await Clipboard.getData(Clipboard.kTextPlain);
                        if (d?.text != null) setState(() => _key.text = d!.text!.trim());
                      },
                    ),
                    Ic(_hide ? LucideIcons.eye : LucideIcons.eyeOff, icon_: 17, color: pal.text2, tip: t('Show'), onTap: () => setState(() => _hide = !_hide)),
                  ],
                ),
              ),
              if (p.keysUrl.isNotEmpty && !p.local)
                Press(
                  onTap: () => launchUrl(Uri.parse(p.keysUrl), mode: LaunchMode.externalApplication),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(4, 12, 4, 4),
                    child: Row(
                      children: [
                        Icon(LucideIcons.externalLink, size: 15, color: pal.text2),
                        const SizedBox(width: 7),
                        Flexible(
                          child: Text(
                            p.keysUrl == p.docs ? t('{} docs', p.name) : t('Get a key from {}', p.name),
                            style: T.label.copyWith(color: pal.text2),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
            ],
            Fold(
              open: _error != null,
              child: Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Note(
                  _error ?? '',
                  icon: LucideIcons.circleAlert,
                  color: pal.bad,
                  action: keyFields && (_key.text.trim().isNotEmpty || p.needsAddress) ? t('Save anyway') : null,
                  onTap: () => _save(force: true),
                ),
              ),
            ),
            if (keyFields) ...[
              const SizedBox(height: 18),
              Btn(_adding ? t('Add account') : (p.ready ? t('Save and check again') : (p.free ? t('Connect with this key') : t('Connect'))),
                  kind: (p.login != null || p.free) && !_adding ? Kind.soft : Kind.main, busy: _busy, onTap: _save),
              if (_adding) ...[
                const SizedBox(height: 10),
                Btn(
                  t('Cancel'),
                  kind: Kind.soft,
                  onTap: () => setState(() {
                    _adding = false;
                    _error = null;
                    _key.text = Settings.i.keys[p.id] ?? '';
                  }),
                ),
              ],
            ] else if (p.ready && _signin == null) ...[
              const SizedBox(height: 14),
              Btn(t('Check the models again'), kind: Kind.soft, busy: _busy, onTap: _refresh),
            ],
            if (p.ready && _signin == null) ...[
              const SizedBox(height: 16),
              Group(
                children: [
                  ToggleTile(
                    t('Use {}', p.name),
                    p.on,
                    (v) {
                      Tap.mid();
                      final off = Settings.i.strings('prov.off').toSet();
                      v ? off.remove(p.id) : off.add(p.id);
                      Settings.i.put('prov.off', off.toList());
                    },
                    sub: p.on ? null : t('Off: its models are out of every list, on all your devices. The sign-in stays.'),
                    icon: LucideIcons.power,
                  ),
                ],
              ),
            ],
            if (p.ready && _signin == null && (Settings.i.accounts[p.id] ?? const []).isNotEmpty) _accounts(),
            if (p.ready && models.isNotEmpty) _models(models),
            if (p.ready && _signin == null) ...[
              const SizedBox(height: 22),
              Btn(t('Share'), icon: LucideIcons.share2, kind: Kind.soft, onTap: () => sheet<void>(context, (c) => _ShareSheet(p), title: t('Share {}', p.name))),
              const SizedBox(height: 10),
              Btn(signed || keyed || p.loginOnly ? t('Sign out') : (p.own ? t('Remove') : t('Disconnect')), kind: Kind.danger, onTap: _remove),
            ],
          ]),
        ],
      );
    },
  );
}

// ---- one set on every device ------------------------------------------------------------------

/// What the phone says about the account's one set of providers and models: the devices it is on, and that
/// nothing has to be shared by hand. A tap looks now.
class OneSetCard extends StatelessWidget {
  const OneSetCard({super.key});

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([OneSet.i, Account.i]),
    builder: (context, _) {
      final p = context.p;
      final o = OneSet.i;
      final st = !Account.i.signedIn ? 'signedOut' : (o.status == 'signedOut' ? 'starting' : o.status);
      final others = o.others;
      final (IconData icon, Color color, String title, String text) = switch (st) {
        'synced' when others.isEmpty => (
          LucideIcons.circleCheck,
          p.good,
          t('Ready for your other devices'),
          t('Sign in to the same AFH account on a computer or another phone: these providers and models are there by themselves.'),
        ),
        'synced' => (
          LucideIcons.circleCheck,
          p.good,
          t('The same on {} of your devices', o.same),
          t('Add, remove, switch off or sign in anywhere: every device follows in seconds. Keys travel locked; the AFH server never sees them.'),
        ),
        'waiting' => (
          LucideIcons.clock,
          p.warn,
          t('Waiting for one of your devices'),
          t('Your set is locked with a key only your devices hold. Open AFH once on a device that already has it, and everything arrives here.'),
        ),
        'off' => (LucideIcons.cloudOff, p.text2, t('Sync is off for your account'), t('Each device keeps its own providers. Turn Sync on in your AFH account to make them one set.')),
        'error' => (LucideIcons.circleAlert, p.bad, t("Couldn't sync just now"), o.error.isEmpty ? t('AFH tries again by itself in a moment.') : o.error),
        'starting' => (LucideIcons.refreshCw, p.accent, t('One set on all your devices'), t('Looking for your other devices…')),
        _ => (
          LucideIcons.refreshCw,
          p.accent,
          t('One set on all your devices'),
          t('Sign in to your AFH account, and the providers, models and model choices you set here are on your computers by themselves. No codes.'),
        ),
      };
      return Panel(
        pad: const EdgeInsets.fromLTRB(14, 14, 14, 14),
        onTap: st == 'signedOut'
            ? () => go(context, const SignInScreen())
            : st == 'off'
            ? () => go(context, const AccountScreen())
            : () => go(context, const AccountScreen()), // the one place that says what is in sync
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                AnimatedSwitcher(
                  duration: med,
                  child: Square(icon, key: ValueKey(st), color: color, size: 36),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(title, style: T.label.copyWith(color: p.text)),
                      const SizedBox(height: 3),
                      Text(text, style: T.small.copyWith(color: p.text2)),
                    ],
                  ),
                ),
                if (st == 'signedOut') ...[
                  const SizedBox(width: 10),
                  Pill(t('Sign in'), dense: true, on: true),
                ],
              ],
            ),
            if (o.devices.length > 1 && st != 'signedOut') ...[
              const SizedBox(height: 12),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final d in o.devices.take(8))
                    Pill(
                      d['me'] == true ? t('This phone') : '${d['name']}',
                      icon: d['kind'] == 'phone' ? LucideIcons.smartphone : LucideIcons.monitor,
                      dense: true,
                      color: d['me'] == true || d['ready'] == true ? null : p.warn,
                      max: 150,
                    ),
                ],
              ),
            ],
          ],
        ),
      );
    },
  );
}
