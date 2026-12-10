// Rafiq's vault on the phone: the accounts, passwords and keys the user keeps for it. What is typed here goes
// straight to the machine Rafiq lives on and is kept encrypted there; no model sees a value (engine/vault.py).
// An account holds an e-mail, a password and, when the site has two-step sign-in, the 2FA secret key: Rafiq then
// types the six-digit code itself.
import 'package:flutter/material.dart';

import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../ui/duo.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';

const _kinds = ['login', 'key', 'note'];

String _ago(Object? ms) {
  final at = ms is num ? ms.toInt() : 0;
  if (at <= 0) return '';
  final d = DateTime.now().difference(DateTime.fromMillisecondsSinceEpoch(at));
  if (d.inMinutes < 1) return t('just now');
  if (d.inHours < 1) return t('{} min ago', d.inMinutes);
  if (d.inDays < 1) return t('{} h ago', d.inHours);
  return t('{} d ago', d.inDays);
}

class RafiqVaultPage extends StatefulWidget {
  const RafiqVaultPage({super.key, required this.accent});
  final Color accent;
  @override
  State<RafiqVaultPage> createState() => _RafiqVaultPageState();
}

class _RafiqVaultPageState extends State<RafiqVaultPage> {
  List<J>? _items = Rafiq.i.vaultNow;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final got = await Rafiq.i.vault({'action': 'list'});
      if (!mounted) return;
      setState(() {
        _items = got;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _items ??= const [];
        _error = e is ApiError && e.status == 404 ? t('{} is on an older AFH there. Update it to see this.', Rafiq.i.name) : (e is ApiError ? e.message : '$e');
      });
    }
  }

  Future<void> _edit([J? item]) async {
    final done = await sheet<List<J>>(
      context,
      (ctx) => Look(pal: ctx.p, child: VaultForm(item: item)),
      title: item == null ? t('Keep something for {}', Rafiq.i.name) : '${item['label'] ?? ''}',
    );
    if (done != null && mounted) setState(() => _items = done);
  }

  Future<void> _remove(J item) async {
    if (!await confirm(context, t('Delete “{}”?', '${item['label']}'), t('{} can\'t use it any more. This can\'t be undone.', Rafiq.i.name), t('Delete'), danger: true)) return;
    try {
      final got = await Rafiq.i.vault({'action': 'remove', 'name': item['name']});
      if (mounted) setState(() => _items = got);
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final r = Rafiq.i;
    final items = _items;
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
                  child: const Center(child: Duo('vault', size: 24)),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    t('Accounts, passwords and keys you keep for {}. They are locked on its machine: it uses them where you asked, and no model ever sees them.', r.name),
                    style: T.small.copyWith(color: p.text2, height: 1.45),
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        if (_error != null) Padding(padding: const EdgeInsets.only(bottom: 10), child: Text(_error!, style: T.small.copyWith(color: p.bad))),
        if (items == null)
          const Padding(padding: EdgeInsets.all(30), child: Center(child: SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2))))
        else ...[
          for (final (i, it) in items.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Rise(i + 1, child: VaultCard(it, onTap: () => _edit(it), onRemove: () => _remove(it))),
            ),
          if (items.isEmpty && _error == null)
            Padding(
              padding: const EdgeInsets.fromLTRB(6, 6, 6, 14),
              child: Text(
                t('Nothing yet. Add an account here, or just give it to {} in the chat: it puts it in the vault and takes it out of the conversation.', r.name),
                textAlign: TextAlign.center,
                style: T.small.copyWith(color: p.text3),
              ),
            ),
          const SizedBox(height: 6),
          Btn(t('Add an account or a key'), icon: LucideIcons.plus, kind: Kind.soft, onTap: r.online ? () => _edit() : null),
        ],
      ],
    );
  }
}

class VaultCard extends StatelessWidget {
  const VaultCard(this.it, {super.key, required this.onTap, required this.onRemove, this.onEdit});
  final J it;
  final VoidCallback onTap, onRemove;
  final VoidCallback? onEdit; // a pencil beside the bin, where a tap means "use it" and not "open it"
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final kind = '${it['kind'] ?? 'password'}';
    final holds = [
      if (it['hasUser'] == true) t('E-mail'),
      if (it['hasValue'] != false) kind == 'key' ? t('Key') : (kind == 'note' || kind == 'card' ? t('Secret') : t('Password')),
      if (it['hasOtp'] == true) t('2FA code'),
    ];
    final uses = it['uses'] is num ? (it['uses'] as num).toInt() : 0;
    final site = '${it['site'] ?? ''}';
    return Panel(
      r: 20,
      pad: const EdgeInsets.fromLTRB(13, 12, 8, 12),
      onTap: onTap,
      child: Row(
        children: [
          Container(
            width: 42,
            height: 42,
            decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(14)),
            child: Center(child: Duo(kind == 'key' ? 'key' : (kind == 'login' ? 'person' : 'vault'), size: 22)),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${it['label'] ?? it['name']}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                const SizedBox(height: 2),
                Text(
                  [if (site.isNotEmpty) site, uses > 0 ? t('used {}', _ago(it['used'])) : t('not used yet'), if (it['by'] == 'rafiq') t('saved from the chat'), if (it['by'] == 'afh') t('saved by a thread in {}', '${it['project'] ?? ''}')].join(' · '),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w500),
                ),
                const SizedBox(height: 7),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final h in holds)
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                        decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(9)),
                        child: Text(h, style: T.tiny.copyWith(color: p.text2, fontSize: 10.5)),
                      ),
                    if (it['ask'] == true)
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                        decoration: BoxDecoration(borderRadius: BorderRadius.circular(9), border: Border.all(color: p.line)),
                        child: Text(t('Asks you first'), style: T.tiny.copyWith(color: p.text3, fontSize: 10.5)),
                      ),
                  ],
                ),
              ],
            ),
          ),
          if (onEdit != null)
            Press(
              onTap: onEdit,
              label: t('Change'),
              child: Padding(padding: const EdgeInsets.fromLTRB(10, 10, 4, 10), child: Icon(LucideIcons.pencil, size: 17, color: p.text3)),
            ),
          Press(
            onTap: onRemove,
            label: t('Delete'),
            child: Padding(padding: const EdgeInsets.all(10), child: Icon(LucideIcons.trash2, size: 17, color: p.text3)),
          ),
        ],
      ),
    );
  }
}

class VaultForm extends StatefulWidget {
  const VaultForm({super.key, this.item, this.send, this.who});
  final J? item;

  /// Where it is saved and whose it is: Rafiq's own vault unless a thread's sheet passes its computer's.
  final Future<List<J>> Function(J body)? send;
  final String? who;
  @override
  State<VaultForm> createState() => _VaultFormState();
}

class _VaultFormState extends State<VaultForm> {
  late final J? _was = widget.item;
  late int _kind = (() {
    final at = _kinds.indexOf('${_was?['kind'] ?? 'login'}');
    return at < 0 ? 2 : at;
  })();
  late final _label = TextEditingController(text: '${_was?['label'] ?? ''}');
  late final _site = TextEditingController(text: '${_was?['site'] ?? ''}');
  final _user = TextEditingController(), _value = TextEditingController(), _otp = TextEditingController();
  late bool _ask = _was?['ask'] == true;
  bool _busy = false;

  @override
  void dispose() {
    for (final c in [_label, _site, _user, _value, _otp]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _save() async {
    if (_busy) return;
    final label = _label.text.trim();
    if (label.isEmpty) return toast(context, t('Give it a name'), bad: true);
    final login = _kind == 0;
    if (_was == null && _value.text.isEmpty && !(login && _otp.text.trim().isNotEmpty)) {
      return toast(context, login ? t('Write the password') : t('The secret itself is empty'), bad: true);
    }
    setState(() => _busy = true);
    try {
      final got = await (widget.send ?? Rafiq.i.vault)({
        'action': 'save',
        if (_was != null) 'was': _was['name'],
        'name': _was?['name'] ?? label,
        'label': label,
        'kind': _was != null && _kind == 2 && !_kinds.contains('${_was['kind']}') ? _was['kind'] : _kinds[_kind],
        'site': _site.text.trim(),
        if (login && _user.text.trim().isNotEmpty) 'user': _user.text.trim(),
        if (_value.text.isNotEmpty) 'value': _value.text,
        if (login && _otp.text.trim().isNotEmpty) 'otp': _otp.text.trim(),
        'ask': _ask,
      });
      if (!mounted) return;
      toast(context, t('Locked in the vault'), icon: LucideIcons.lock);
      Navigator.of(context).pop(got);
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final login = _kind == 0;
    final was = _was;
    String keep(String key, String hint) => was != null && was[key] == true ? t('Leave empty to keep the one saved') : hint;
    return Padding(
      padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom + MediaQuery.viewInsetsOf(context).bottom),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Seg([t('Account'), t('API key'), t('Secret')], _kind, (i) => setState(() => _kind = i)),
            const SizedBox(height: 12),
            Field(_label, label: t('Name'), hint: login ? t('ChatGPT work account') : (_kind == 1 ? 'OpenRouter' : t('Wi-Fi at the office'))),
            const SizedBox(height: 10),
            Field(_site, label: t('Where it is used'), hint: login ? 'chatgpt.com' : 'openrouter.ai', type: TextInputType.url, code: true),
            if (login) ...[
              const SizedBox(height: 10),
              Field(_user, label: t('E-mail or user name'), hint: keep('hasUser', 'you@example.com'), type: TextInputType.emailAddress, code: true),
            ],
            const SizedBox(height: 10),
            Field(_value, label: login ? t('Password') : (_kind == 1 ? t('The key') : t('The secret')), hint: keep('hasValue', ''), secret: true, code: true, lines: 1),
            if (login) ...[
              const SizedBox(height: 10),
              Field(_otp, label: t('2FA secret key (optional)'), hint: keep('hasOtp', 'JBSW Y3DP EHPK 3PXP'), secret: true, code: true),
              Padding(
                padding: const EdgeInsets.fromLTRB(4, 6, 4, 0),
                child: Text(
                  t('The key the site shows when you add an authenticator app. With it, {} types the six-digit code itself.', widget.who ?? Rafiq.i.name),
                  style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400, height: 1.4),
                ),
              ),
            ],
            const SizedBox(height: 8),
            ToggleTile(
              t('Ask me every time'),
              _ask,
              (v) => setState(() => _ask = v),
              sub: t('Off: {} uses it on its own site without asking. It always asks before typing it into another site.', widget.who ?? Rafiq.i.name),
            ),
            const SizedBox(height: 12),
            Btn(was == null ? t('Lock it away') : t('Save'), icon: LucideIcons.lock, busy: _busy, onTap: _save),
          ],
        ),
      ),
    );
  }
}
