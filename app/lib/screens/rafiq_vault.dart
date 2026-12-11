// Rafiq's vault on the phone: the accounts, keys, cards and whatever else is private that the user keeps for it.
// What is typed here goes straight to the machine Rafiq lives on and is kept encrypted there; no model sees a
// value (engine/vault.py).
// A kind is a list of named parts, sent by that machine (core/vault_kinds.dart), so the form below is drawn from
// the list: an account has its user name, password and two-step key; a card its number, name, expiry and security
// code, with the card's own face filling in as you type; and any item can take parts the user names themselves.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/vault_kinds.dart';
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

IconData _kindIcon(Object? icon) => switch ('$icon') {
  'user' => LucideIcons.user,
  'key' => LucideIcons.keyRound,
  'card' => LucideIcons.creditCard,
  'server' => LucideIcons.server,
  'bank' => LucideIcons.landmark,
  'id' => LucideIcons.idCard,
  'note' => LucideIcons.fileText,
  'box' => LucideIcons.box,
  _ => LucideIcons.lock,
};

/// The square a kind's drawing sits in.
class _Tile extends StatelessWidget {
  const _Tile(this.icon, {this.size = 42});
  final Object? icon;
  final double size;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(color: p.fill, borderRadius: BorderRadius.circular(size * .33)),
      child: Icon(_kindIcon(icon), size: size * .48, color: p.text),
    );
  }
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
    final kinds = vaultKinds(r.vaultKindsNow);
    return ListView(
      padding: EdgeInsets.fromLTRB(gutter, 8, gutter, 30 + MediaQuery.paddingOf(context).bottom),
      children: [
        Rise(
          0,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(4, 0, 4, 4),
            child: Text(
              t('Accounts, keys, cards and anything else private you keep for {}. They are locked on its machine: it uses them where you asked, and no model ever sees them.', r.name),
              style: T.small.copyWith(color: p.text2, height: 1.45),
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
              child: Rise(i + 1, child: VaultCard(it, kinds: kinds, onTap: () => _edit(it), onRemove: () => _remove(it))),
            ),
          if (items.isEmpty && _error == null)
            Padding(
              padding: const EdgeInsets.fromLTRB(6, 6, 6, 14),
              child: Text(
                t('Nothing yet. Add one here, or just give it to {} in the chat: it puts it in the vault and takes it out of the conversation.', r.name),
                textAlign: TextAlign.center,
                style: T.small.copyWith(color: p.text3),
              ),
            ),
          const SizedBox(height: 6),
          Btn(t('Add to the vault'), icon: LucideIcons.plus, onTap: r.online ? () => _edit() : null),
        ],
      ],
    );
  }
}

/// One item: what it is, what it holds, where it is used. Never a value.
class VaultCard extends StatelessWidget {
  const VaultCard(this.it, {super.key, required this.onTap, required this.onRemove, this.onEdit, this.kinds});
  final J it;
  final VoidCallback onTap, onRemove;
  final VoidCallback? onEdit; // a pencil beside the bin, where a tap means "use it" and not "open it"
  final List<J>? kinds;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final all = kinds ?? vaultKinds(Rafiq.i.vaultKindsNow);
    final kind = kindOf(all, it['kind']);
    final holds = [
      for (final h in holdsOf(it, all))
        if (h.startsWith('card:')) t('{} ending {}', h.split(':')[1].isEmpty ? t('Card') : h.split(':')[1], h.split(':')[2]) else t(h),
    ];
    final uses = it['uses'] is num ? (it['uses'] as num).toInt() : 0;
    final site = '${it['site'] ?? ''}';
    final project = '${it['project'] ?? ''}';
    return Panel(
      r: 20,
      pad: const EdgeInsetsDirectional.fromSTEB(12, 12, 6, 12),
      onTap: onTap,
      child: Row(
        children: [
          _Tile(it['kind'] == 'card' ? 'card' : kind['icon']),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(
                      child: Text('${it['label'] ?? it['name']}', maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                    ),
                    if (it['ask'] == true) ...[
                      const SizedBox(width: 8),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                        decoration: BoxDecoration(borderRadius: BorderRadius.circular(8), border: Border.all(color: p.line2)),
                        child: Text(t('asks first'), style: T.tiny.copyWith(color: p.text3, fontSize: 10.5)),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 3),
                Text(holds.isEmpty ? t('${kind['label']}') : holds.join(' · '), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text2, fontSize: 12.5)),
                const SizedBox(height: 2),
                Text(
                  [
                    if (site.isNotEmpty) site,
                    uses > 0 ? t('used {}', _ago(it['used'])) : t('not used yet'),
                    if (it['by'] == 'rafiq') t('saved from the chat'),
                    if (it['by'] == 'afh' && project.isNotEmpty) t('saved by a thread in {}', project),
                  ].join(' · '),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w500),
                ),
              ],
            ),
          ),
          if (onEdit != null)
            Press(
              onTap: onEdit,
              label: t('Change'),
              child: Padding(padding: const EdgeInsetsDirectional.fromSTEB(10, 10, 4, 10), child: Icon(LucideIcons.pencil, size: 17, color: p.text3)),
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

/// The face of a card, filling in as its parts are typed. The same in both themes, as the plastic is.
class _CardFace extends StatelessWidget {
  const _CardFace({required this.number, required this.holder, required this.exp, required this.type, this.was});
  final String number, holder, exp, type;
  final J? was;
  @override
  Widget build(BuildContext context) {
    const ink = Color(0xFFF4F2ED);
    final dim = ink.withValues(alpha: .45);
    final digits = digitsOf(number);
    final last4 = '${was?['last4'] ?? ''}';
    final brand = digits.isNotEmpty ? cardBrand(digits) : '${was?['brand'] ?? ''}';
    final shown = digits.isNotEmpty ? cardGroups(digits) : (last4.isNotEmpty ? '•••• •••• •••• $last4' : '•••• •••• •••• ••••');
    final kind = type.isNotEmpty ? type : (digits.isEmpty ? '${was?['type'] ?? ''}' : '');
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 330),
        child: AspectRatio(
          aspectRatio: 1.586,
          child: Directionality(
            textDirection: TextDirection.ltr,
            child: Container(
              padding: const EdgeInsets.fromLTRB(20, 18, 20, 16),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(18),
                gradient: const LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color(0xFF2C2C2A), Color(0xFF171716), Color(0xFF0E0E0D)], stops: [0, .62, 1]),
                border: Border.all(color: const Color(0x12FFFFFF)),
                boxShadow: const [BoxShadow(color: Color(0x59000000), blurRadius: 26, offset: Offset(0, 12), spreadRadius: -12)],
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Row(
                    children: [
                      const Icon(LucideIcons.nfc, size: 24, color: Color(0xFFD9C58F)),
                      const SizedBox(width: 10),
                      Expanded(child: Text(t(kind).toUpperCase(), maxLines: 1, style: T.tiny.copyWith(color: ink.withValues(alpha: .6), letterSpacing: .6))),
                      Text(brand, style: T.row.copyWith(color: ink, fontWeight: FontWeight.w700, fontSize: 15)),
                    ],
                  ),
                  FittedBox(fit: BoxFit.scaleDown, alignment: Alignment.centerLeft, child: Text(shown, maxLines: 1, style: T.code.copyWith(color: ink, fontSize: 19, letterSpacing: 1.1, height: 1))),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Expanded(
                        child: Text(
                          holder.isNotEmpty ? holder.toUpperCase() : (holdsPart(was, 'holder') ? '••••• •••••' : t('NAME ON THE CARD')),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: T.tiny.copyWith(color: holder.isNotEmpty ? ink : dim, fontSize: 12.5, letterSpacing: .8),
                        ),
                      ),
                      const SizedBox(width: 12),
                      Text(exp.isNotEmpty ? exp : (holdsPart(was, 'exp') ? '••/••' : 'MM/YY'), style: T.tiny.copyWith(color: exp.isNotEmpty ? ink : dim, fontSize: 12.5, letterSpacing: .8)),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Extra {
  _Extra(String key, {this.was = false}) : k = TextEditingController(text: key.replaceAll('_', ' ')), name = key;
  final TextEditingController k;
  final TextEditingController v = TextEditingController();
  final String name;
  final bool was;
  bool gone = false;
}

class VaultForm extends StatefulWidget {
  const VaultForm({super.key, this.item, this.send, this.who, this.kinds});
  final J? item;

  /// Where it is saved and whose it is: Rafiq's own vault unless a thread's sheet passes its computer's.
  final Future<List<J>> Function(J body)? send;
  final String? who;

  /// The kinds that vault keeps. Rafiq's own machine's when not given.
  final List<J>? kinds;
  @override
  State<VaultForm> createState() => _VaultFormState();
}

class _VaultFormState extends State<VaultForm> {
  late final J? _was = widget.item;
  late final List<J> _kinds = widget.kinds ?? vaultKinds(Rafiq.i.vaultKindsNow);
  late final bool _named = _kinds.any((k) => k['k'] == 'other'); // a computer that keeps parts the user names
  late String? _kind = _was == null ? null : '${kindOf(_kinds, _was['kind'])['k']}';
  late final _label = TextEditingController(text: '${_was?['label'] ?? ''}');
  late final _site = TextEditingController(text: '${_was?['site'] ?? ''}');
  final Map<String, TextEditingController> _c = {};
  final Map<String, String> _pick = {};
  final Set<String> _shown = {};
  late final List<_Extra> _extras = [for (final k in _was?['extra'] is List ? _was!['extra'] as List : const []) _Extra('$k', was: true)];
  late bool? _ask = _was == null ? null : _was['ask'] == true;
  bool _more = false, _busy = false;

  String get _who => widget.who ?? Rafiq.i.name;
  TextEditingController _ctl(String k) => _c[k] ??= TextEditingController();

  @override
  void dispose() {
    for (final c in [_label, _site, ..._c.values, for (final x in _extras) ...[x.k, x.v]]) {
      c.dispose();
    }
    super.dispose();
  }

  // what is typed is put in shape as it goes: a card number in its groups, an expiry with its slash
  static TextInputFormatter _shape(String Function(String) f) => TextInputFormatter.withFunction((was, now) {
    final out = f(now.text);
    return out == now.text ? now : TextEditingValue(text: out, selection: TextSelection.collapsed(offset: out.length));
  });

  Future<void> _save() async {
    if (_busy) return;
    final label = _label.text.trim();
    if (label.isEmpty) return toast(context, t('Give it a name'), bad: true);
    final kind = kindOf(_kinds, _kind);
    final body = <String, dynamic>{
      'action': 'save',
      if (_was != null) 'was': _was['name'],
      'name': _was?['name'] ?? label,
      'label': label,
      'kind': _was?['kind'] ?? kind['k'],
      'site': '${kind['site'] ?? ''}'.isEmpty ? '' : _site.text.trim(),
      'ask': _ask ?? false,
    };
    final fields = <String, String>{};
    final clear = <String>[];
    for (final f in partsOf(kind)) {
      final k = '${f['k']}';
      if (f['type'] == 'pick') {
        final v = _pick[k];
        if (v == null) continue;
        if (v.isNotEmpty) {
          fields[k] = v;
        } else if (holdsPart(_was, k)) {
          clear.add(k);
        }
        continue;
      }
      final v = _c[k]?.text ?? '';
      if (v.trim().isEmpty) continue;
      if (k == 'value' || k == 'user' || k == 'otp') {
        body[k] = f['type'] == 'card' ? digitsOf(v) : (k == 'user' ? v.trim() : v);
      } else {
        fields[k] = v;
      }
    }
    for (final x in _extras) {
      if (x.gone) {
        if (x.was) clear.add(x.name);
      } else if (x.k.text.trim().isNotEmpty && x.v.text.isNotEmpty) {
        fields[x.was ? x.name : x.k.text.trim()] = x.v.text;
      }
    }
    if (fields.isNotEmpty) body['fields'] = fields;
    if (clear.isNotEmpty) body['clear'] = clear;
    if (_was == null && fields.isEmpty && !body.containsKey('value') && !body.containsKey('user') && !body.containsKey('otp')) {
      return toast(context, t('There is nothing in it yet'), bad: true);
    }
    setState(() => _busy = true);
    try {
      final got = await (widget.send ?? Rafiq.i.vault)(body);
      if (!mounted) return;
      toast(context, t('Locked in the vault'), icon: LucideIcons.lock);
      Navigator.of(context).pop(got);
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  // ---- the kinds to pick from ----
  Widget _picker(BuildContext context) {
    final p = context.p;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsetsDirectional.only(start: 4, bottom: 10),
          child: Text(t('What do you want to keep?'), style: T.sub.copyWith(color: p.text2)),
        ),
        for (final (i, k) in _kinds.indexed)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Rise(
              i,
              child: Panel(
                r: 18,
                pad: const EdgeInsetsDirectional.fromSTEB(12, 10, 12, 10),
                onTap: () => setState(() {
                  _kind = '${k['k']}';
                  _ask ??= k['ask'] == true;
                }),
                child: Row(
                  children: [
                    _Tile(k['icon'], size: 40),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(t('${k['label']}'), style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600)),
                          if ('${k['about'] ?? ''}'.isNotEmpty)
                            Padding(
                              padding: const EdgeInsets.only(top: 1),
                              child: Text(t('${k['about']}'), maxLines: 2, overflow: TextOverflow.ellipsis, style: T.tiny.copyWith(color: p.text3, fontSize: 12, fontWeight: FontWeight.w400)),
                            ),
                        ],
                      ),
                    ),
                    Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronLeft : LucideIcons.chevronRight, size: 17, color: p.text3),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }

  // ---- one part ----
  Widget _part(BuildContext context, J f) {
    final p = context.p;
    final k = '${f['k']}';
    final type = '${f['type'] ?? 'text'}';
    final held = holdsPart(_was, k);
    if (type == 'pick') {
      final now = _pick[k] ?? '${_was?[k] ?? ''}';
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsetsDirectional.only(start: 4, bottom: 8),
            child: Text(t('${f['label']}'), style: T.label.copyWith(color: p.text2)),
          ),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final o in f['options'] is List ? f['options'] as List : const [])
                Press(
                  onTap: () => setState(() => _pick[k] = now == '$o' ? '' : '$o'),
                  child: Container(
                    height: 38,
                    padding: const EdgeInsets.symmetric(horizontal: 15),
                    alignment: Alignment.center,
                    decoration: BoxDecoration(color: now == '$o' ? p.inv : p.fill, borderRadius: BorderRadius.circular(19)),
                    child: Text(t('$o'), style: T.label.copyWith(color: now == '$o' ? p.onInv : p.text, fontWeight: FontWeight.w600)),
                  ),
                ),
            ],
          ),
        ],
      );
    }
    final c = _ctl(k);
    final secret = type == 'secret' || type == 'otp';
    final digits = type == 'card' || type == 'exp' || f['digits'] == true;
    final hint = held ? t('Saved. Type to change it') : t('${f['hint'] ?? ''}');
    final brand = type == 'card' ? cardBrand(c.text) : '';
    final field = Field(
      c,
      label: t('${f['label']}'),
      hint: hint,
      secret: secret && !_shown.contains(k),
      code: secret || digits || type == 'area',
      type: digits ? TextInputType.number : (k == 'user' ? TextInputType.emailAddress : null),
      lines: type == 'area' ? 4 : 1,
      maxLines: type == 'area' ? 10 : null,
      formats: type == 'card' ? [_shape(cardGroups)] : (type == 'exp' ? [_shape(expText)] : (f['digits'] == true ? [FilteringTextInputFormatter.digitsOnly] : null)),
      onChanged: (v) => setState(() {}), // the card's face and the issuer's name follow what is typed
      trail: secret
          ? Press(
              onTap: () => setState(() => _shown.contains(k) ? _shown.remove(k) : _shown.add(k)),
              label: t('Show or hide'),
              child: Padding(padding: const EdgeInsets.all(10), child: Icon(_shown.contains(k) ? LucideIcons.eyeOff : LucideIcons.eye, size: 17, color: p.text3)),
            )
          : (brand.isNotEmpty
                ? Padding(
                    padding: const EdgeInsetsDirectional.only(end: 10),
                    child: Text(brand, style: T.tiny.copyWith(color: p.text2, fontWeight: FontWeight.w700, fontSize: 12)),
                  )
                : null),
    );
    if (type != 'otp') return field;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        field,
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 6, 4, 0),
          child: Text(
            t('The key the site shows when you add an authenticator app, or its otpauth:// link. With it, {} types the six-digit code itself.', _who),
            style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400, height: 1.4),
          ),
        ),
      ],
    );
  }

  // parts in rows: two that are marked "half" share one
  List<Widget> _rows(BuildContext context, List<J> parts) {
    final out = <Widget>[];
    for (var i = 0; i < parts.length; i++) {
      final a = parts[i];
      final b = i + 1 < parts.length ? parts[i + 1] : null;
      if (a['half'] == true && b != null && b['half'] == true && a['type'] != 'pick' && b['type'] != 'pick') {
        out.add(
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(child: _part(context, a)),
              const SizedBox(width: 10),
              Expanded(child: _part(context, b)),
            ],
          ),
        );
        i++;
      } else {
        out.add(_part(context, a));
      }
      out.add(const SizedBox(height: 12));
    }
    return out;
  }

  Widget _link(BuildContext context, String label, VoidCallback onTap) {
    final p = context.p;
    return Align(
      alignment: AlignmentDirectional.centerStart,
      child: Press(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 8),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(LucideIcons.plus, size: 16, color: p.text2),
              const SizedBox(width: 7),
              Text(label, style: T.label.copyWith(color: p.text2, fontWeight: FontWeight.w600)),
            ],
          ),
        ),
      ),
    );
  }

  // ---- the form of one kind ----
  Widget _form(BuildContext context) {
    final p = context.p;
    final kind = kindOf(_kinds, _kind);
    final k = '${kind['k']}';
    final parts = partsOf(kind);
    final main = [for (final f in parts) if (f['opt'] != true) f];
    final rest = [for (final f in parts) if (f['opt'] == true) f];
    final shown = [for (final x in _extras) if (!x.gone) x];
    final open = _more || shown.isNotEmpty || rest.any((f) => holdsPart(_was, '${f['k']}'));
    final site = '${kind['site'] ?? ''}';
    final strict = k == 'card' || k == 'bank' || k == 'identity';
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            if (_was == null)
              Press(
                onTap: () => setState(() => _kind = null),
                label: t('Pick another kind'),
                child: Padding(
                  padding: const EdgeInsetsDirectional.only(end: 10, top: 6, bottom: 6),
                  child: Icon(Directionality.of(context) == TextDirection.rtl ? LucideIcons.chevronRight : LucideIcons.chevronLeft, size: 20, color: p.text2),
                ),
              ),
            _Tile(kind['icon'], size: 32),
            const SizedBox(width: 10),
            Expanded(child: Text(t('${kind['label']}'), style: T.h3.copyWith(color: p.text))),
          ],
        ),
        const SizedBox(height: 14),
        if (k == 'card') ...[
          _CardFace(number: _c['value']?.text ?? '', holder: _c['holder']?.text ?? '', exp: _c['exp']?.text ?? '', type: _pick['type'] ?? '', was: _was),
          const SizedBox(height: 16),
        ],
        Field(_label, label: t('Name'), hint: t(k == 'card' ? 'My everyday card' : (k == 'key' ? 'OpenAI key' : (k == 'server' ? 'The shop\'s server' : 'My shop account')))),
        const SizedBox(height: 12),
        if (site.isNotEmpty) ...[
          Field(_site, label: t(site), hint: k == 'server' ? '203.0.113.7' : 'example.com', type: TextInputType.url, code: true),
          const SizedBox(height: 12),
        ],
        ..._rows(context, main),
        if (!open && (rest.isNotEmpty || _named))
          _link(context, t('More details'), () => setState(() => _more = true))
        else ...[
          ..._rows(context, rest),
          for (final x in shown)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Row(
                children: [
                  Expanded(flex: 4, child: IgnorePointer(ignoring: x.was, child: Opacity(opacity: x.was ? .7 : 1, child: Field(x.k, hint: t('What it is called'))))),
                  const SizedBox(width: 8),
                  Expanded(flex: 5, child: Field(x.v, hint: x.was ? t('Saved. Type to change it') : t('Its value'), secret: true, code: true)),
                  Press(
                    onTap: () => setState(() => x.gone = true),
                    label: t('Remove this part'),
                    child: Padding(padding: const EdgeInsetsDirectional.only(start: 8, top: 8, bottom: 8), child: Icon(LucideIcons.x, size: 17, color: p.text3)),
                  ),
                ],
              ),
            ),
          if (_named) _link(context, t('A part of your own'), () => setState(() => _extras.add(_Extra('')))),
        ],
        const SizedBox(height: 4),
        ToggleTile(
          t('Ask me before each use'),
          _ask ?? false,
          (v) => setState(() => _ask = v),
          sub: strict ? t('On: {} stops and asks you every time it is about to use this.', _who) : t('Off: {} uses it where it belongs without asking.', _who),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 8, 4, 12),
          child: Row(
            children: [
              Icon(LucideIcons.lock, size: 12, color: p.text3),
              const SizedBox(width: 6),
              Expanded(child: Text(t('Encrypted on that computer. No model ever reads it, and nothing shows it again.'), style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400))),
            ],
          ),
        ),
        Btn(_was == null ? t('Lock it away') : t('Save'), icon: LucideIcons.lock, busy: _busy, onTap: _save),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    return ConstrainedBox(
      constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * .86),
      child: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(gutter, 2, gutter, 16 + MediaQuery.paddingOf(context).bottom + MediaQuery.viewInsetsOf(context).bottom),
        child: _kind == null ? _picker(context) : _form(context),
      ),
    );
  }
}
