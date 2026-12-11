// The vault, from the message box of a thread on a computer. Everything about the user's secrets is one tap from
// where they write: hand the thread one by name, add an account, change one, remove one, and decide whether a
// password they type is kept out of the model's sight. A value goes to the computer and is never shown again
// (engine/vault.py); what comes back into the message is the name, {{vault:name}}.
import 'package:flutter/material.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../core/vault_kinds.dart';
import '../ui/kit.dart';
import '../ui/look.dart';
import '../ui/motion.dart';
import 'rafiq_vault.dart';

/// Opens the vault of the computer a thread runs on. Gives back the reference to write into the message.
Future<String?> openVault(BuildContext context, Hub h, {String? sid, String? dir}) =>
    sheet<String>(context, (ctx) => _VaultSheet(h, sid: sid, dir: dir), title: t('Vault'));

/// Writes a vault reference into a message box, where the caret is.
void writeVaultRef(TextEditingController c, String ref) {
  final text = c.text;
  final sel = c.selection;
  final at = sel.isValid ? sel.start : text.length;
  final end = sel.isValid ? sel.end : text.length;
  final before = text.substring(0, at), after = text.substring(end);
  final lead = before.isNotEmpty && !RegExp(r'\s$').hasMatch(before) ? ' ' : '';
  final put = '$before$lead$ref ';
  c.value = TextEditingValue(text: '$put${after.trimLeft()}', selection: TextSelection.collapsed(offset: put.length));
}

class _VaultSheet extends StatefulWidget {
  const _VaultSheet(this.h, {this.sid, this.dir});
  final Hub h;
  final String? sid, dir;
  @override
  State<_VaultSheet> createState() => _VaultSheetState();
}

class _VaultSheetState extends State<_VaultSheet> {
  List<J>? _items;
  Set<String> _here = const {};
  String? _error;
  String _saved = '';
  Object? _kinds; // the kinds this computer's vault keeps, as it sent them

  Hub get h => widget.h;
  J get _where => {if (widget.sid != null) 'sessionID': widget.sid else if (widget.dir != null) 'directory': widget.dir};
  bool get _catch => asMap(h.settings['agent'])['vaultCatch'] != false;

  @override
  void initState() {
    super.initState();
    _call({'action': 'list'});
  }

  /// One call to the computer's vault; the answer is the list again, with this project's own names.
  Future<List<J>> _call(J body) async {
    try {
      final got = asMap(await h.pc.post('/api/vault', {..._where, ...body}));
      final items = asList(got['items']);
      _saved = '${got['saved'] ?? ''}';
      if (got['types'] is List) _kinds = got['types'];
      if (mounted) {
        setState(() {
          _items = items;
          _here = {for (final n in (got['here'] is List ? got['here'] as List : const [])) '$n'};
          _error = null;
        });
      }
      return items;
    } catch (e) {
      if (mounted && body['action'] == 'list') {
        setState(() {
          _items ??= const [];
          _error = e is ApiError && (e.status == 404 || e.status == 405) ? t('This computer is on an older AFH. Update it to use the vault from here.') : (e is ApiError ? e.message : '$e');
        });
      }
      rethrow;
    }
  }

  void _use(J it) => Navigator.of(context).pop('{{vault:${it['name']}}}');

  Future<void> _form([J? item]) async {
    final done = await sheet<List<J>>(
      context,
      (ctx) => VaultForm(item: item, send: _call, who: t('the agent'), kinds: vaultKinds(_kinds)),
      title: item == null ? t('Add to the vault') : '${item['label'] ?? ''}',
    );
    if (done == null || !mounted) return;
    if (item == null && _saved.isNotEmpty) Navigator.of(context).pop('{{vault:$_saved}}'); // new: straight into the message
  }

  Future<void> _remove(J item) async {
    if (!await confirm(context, t('Delete “{}”?', '${item['label']}'), t('The agent can\'t use it any more. This can\'t be undone.'), t('Delete'), danger: true)) return;
    try {
      await _call({'action': 'remove', 'name': item['name']});
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  Future<void> _setCatch(bool v) async {
    final agent = {...asMap(h.settings['agent']), 'vaultCatch': v};
    setState(() => h.settings = {...h.settings, 'agent': agent});
    try {
      await h.pc.put('/api/settings', {'agent': agent});
    } catch (e) {
      if (mounted) toast(context, e is ApiError ? e.message : '$e', bad: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final items = _items;
    final mine = [for (final i in items ?? const <J>[]) if (_here.contains('${i['name']}')) i];
    final others = [for (final i in items ?? const <J>[]) if (!_here.contains('${i['name']}')) i];
    Widget cap(String s) => Padding(
      padding: const EdgeInsets.fromLTRB(4, 12, 4, 8),
      child: Text(s, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w600)),
    );
    List<Widget> cards(List<J> list) => [
      for (final (i, it) in list.indexed)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Rise(i, child: VaultCard(it, kinds: vaultKinds(_kinds), onTap: () => _use(it), onEdit: () => _form(it), onRemove: () => _remove(it))),
        ),
    ];
    return ConstrainedBox(
      constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * .78),
      child: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(gutter, 0, gutter, 16 + MediaQuery.paddingOf(context).bottom),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              t('Accounts, keys, cards and anything else private. Encrypted on your computer; the model works with them by name and never reads one.'),
              style: T.sub.copyWith(color: p.text2, height: 1.4),
            ),
            if (_error != null) Padding(padding: const EdgeInsets.only(top: 12), child: Note(_error!, icon: LucideIcons.circleAlert, color: p.warn)),
            if (items == null)
              const Padding(padding: EdgeInsets.symmetric(vertical: 28), child: Center(child: Pulse(size: 16)))
            else ...[
              if (mine.isNotEmpty) ...[cap(t('This project\'s · tap to use')), ...cards(mine)],
              if (others.isNotEmpty) ...[cap(t('Your other secrets · you are asked once in this thread')), ...cards(others)],
              if (items.isEmpty && _error == null)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 18),
                  child: Text(t('Nothing here yet. Add an account, a key or a card, or just write one in your message.'), textAlign: TextAlign.center, style: T.sub.copyWith(color: p.text3)),
                ),
            ],
            const SizedBox(height: 4),
            if (_error == null)
              ToggleTile(
                t('Keep what I type out of the model\'s sight'),
                _catch,
                _setCatch,
                icon: LucideIcons.eyeOff,
                sub: t('A password, a key or a card number you write in a message goes in here first, and the message keeps only its name.'),
              ),
            const SizedBox(height: 12),
            if (_error == null) Btn(t('Add to the vault'), icon: LucideIcons.plus, onTap: () => _form()),
          ],
        ),
      ),
    );
  }
}
