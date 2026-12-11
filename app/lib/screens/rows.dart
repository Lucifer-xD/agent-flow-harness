// Rows and cards for chats and threads, wherever they're listed.
import 'package:flutter/material.dart';

import '../core/ai.dart';
import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../core/runs.dart';
import '../core/store.dart';
import '../ui/badge.dart';
import '../ui/zero.dart';
import 'assistants.dart';
import 'chat.dart';
import 'thread.dart';

/// A thread that's running: a ring that fills with its plan, its name, the mark moving beside what it is doing this
/// second, and a key to stop it.
class WorkingCard extends StatelessWidget {
  const WorkingCard(this.h, this.s, {super.key, this.place = true});
  final Hub h;
  final J s;

  /// Whether to say which device it runs on (not on that device's own page).
  final bool place;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final sid = '${s['id']}';
    final todos = todosOf(s);
    final done = todos.where((x) => x['status'] == 'completed').length;
    final waiting = s['waiting'] == true;
    final now = t(h.now[sid] ?? (waiting ? 'Waiting for you' : 'Working'));
    final sub = [if (place) h.computer.name, now].join(' · ');
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Press(
        onTap: () => openThread(context, h, sid),
        scale: .98,
        dim: false,
        child: Container(
          padding: const EdgeInsetsDirectional.fromSTEB(14, 14, 12, 14),
          decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(26)),
          child: Row(
            children: [
              if (todos.isEmpty && !waiting)
                Container(
                  width: 42,
                  height: 42,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(color: p.soft, borderRadius: BorderRadius.circular(15)),
                  child: Logo('${asMap(s['model'])['providerID'] ?? ''}', name: h.providerNames['${asMap(s['model'])['providerID']}'] ?? '', model: '${asMap(s['model'])['id'] ?? ''}', size: 19, family: true),
                )
              else
                LiveRing(
                  todos.isEmpty ? null : done / todos.length,
                  waits: waiting,
                  child: waiting ? null : Text('$done/${todos.length}', textDirection: TextDirection.ltr, textScaler: TextScaler.noScaling, style: T.tiny.copyWith(fontSize: 10.5, fontWeight: FontWeight.w600, color: p.text)),
                ),
              const SizedBox(width: 13),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(titleOf(s), maxLines: 1, overflow: TextOverflow.ellipsis, style: Z.name.copyWith(color: p.text)),
                    const SizedBox(height: 3),
                    Row(
                      children: [
                        if (!waiting) ...[const Busy(size: 11), const SizedBox(width: 7)],
                        Expanded(
                          child: Swap(
                            align: AlignmentDirectional.centerStart.resolve(Directionality.of(context)),
                            child: Text(sub, key: ValueKey(sub), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(fontSize: 13, color: waiting ? p.accent : p.text2)),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Ic(
                LucideIcons.square,
                size: 38,
                icon_: 13,
                color: p.text,
                fill: p.soft,
                tip: t('Stop'),
                onTap: () async {
                  try {
                    await h.stop(sid);
                  } catch (e) {
                    if (context.mounted) toast(context, '$e', bad: true);
                  }
                },
              ),
            ],
          ),
        ),
      ),
    );
  }
}

String titleOf(J s) => '${s['title'] ?? ''}'.trim().isEmpty ? t('New thread') : '${s['title']}';

bool unseen(J s) {
  final seen = int.tryParse(Settings.i.str('seen.${s['id']}'));
  return seen != null && s['running'] != true && updatedOf(s).millisecondsSinceEpoch > seen + 1500;
}

/// A thread in a list: its model in a soft square (the mark while it works), its name, where it is, when.
class ThreadTile extends StatelessWidget {
  const ThreadTile(this.h, this.s, {super.key, this.icon = false, this.place});
  final Hub h;
  final J s;
  final bool icon;

  /// Whether to name the device; by default only when there is more than one.
  final bool? place;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final running = s['running'] == true, waiting = s['waiting'] == true, failed = s['failed'] == true;
    final fresh = unseen(s);
    final where = [baseName(dirOf(s)), if (place ?? (Hubs.i.all.length > 1 || icon)) h.computer.name].join(' · ');
    final sub = waiting ? t('Waiting for you') : (running ? t(h.now['${s['id']}'] ?? 'Working') : where);
    return FreeRow(
      titleOf(s),
      onTap: () => openThread(context, h, '${s['id']}'),
      onLong: () => threadActions(context, h, s),
      lead: Square(
        null,
        child: running && !waiting
            ? const Busy(size: 12)
            : waiting
            ? Icon(LucideIcons.hand, size: 18, color: p.accent)
            : failed
            ? Icon(LucideIcons.circleAlert, size: 18, color: p.bad)
            : Logo('${asMap(s['model'])['providerID'] ?? ''}', name: h.providerNames['${asMap(s['model'])['providerID']}'] ?? '', model: '${asMap(s['model'])['id'] ?? ''}', size: 19, family: true),
      ),
      subWidget: Text(sub, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(fontSize: 12.5, color: waiting ? p.accent : p.text3)),
      end: ago(updatedOf(s)),
      trail: fresh ? Dot(p.accent, size: 8) : null,
    );
  }
}

Future<void> threadActions(BuildContext context, Hub h, J s) {
  final sid = '${s['id']}';
  Future<void> run(Future<void> Function() f) async {
    try {
      await f();
    } catch (e) {
      if (context.mounted) toast(context, '$e', bad: true);
    }
  }

  return actions(context, title: titleOf(s), [
    if (s['running'] == true) Act(t('Stop'), LucideIcons.square, () => run(() => h.stop(sid))),
    Act(t('Rename'), LucideIcons.pencil, () async {
      final n = await askText(context, t('Rename'), value: titleOf(s));
      if (n != null && n.isNotEmpty) await run(() => h.change(sid, {'title': n}));
    }),
    Act(t('Continue on…'), LucideIcons.send, () async {
      if (await moveSession(context, h, sid) != null) await h.load();
    }, sub: t('Its files, chat and context go to another of your computers')),
    Act(t('Archive'), LucideIcons.archive, () => run(() => h.change(sid, {'archived': true}))),
    Act(t('Delete'), LucideIcons.trash2, () async {
      if (!await confirm(context, t('Delete this thread?'), t('It is removed from {} for good. The files it changed stay as they are.', h.computer.name), t('Delete'), danger: true)) return;
      await run(() => h.remove(sid));
    }, danger: true),
  ]);
}

/// Threads one under the other, on the page itself. Swipe one away to archive it.
class ThreadGroup extends StatelessWidget {
  const ThreadGroup(this.items, {super.key, this.place});
  final List<(Hub, J)> items;
  final bool? place;
  @override
  Widget build(BuildContext context) => Column(
    children: [
      for (final (h, s) in items)
        SwipeRow(
          id: 't${s['id']}',
          endLabel: t('Archive'),
          onEnd: () async {
            try {
              await h.change('${s['id']}', {'archived': true});
              if (context.mounted) {
                toast(context, t('Archived'), icon: LucideIcons.archive, action: t('Undo'), onTap: () => h.change('${s['id']}', {'archived': false}).then((_) => h.load()).catchError((_) {}));
              }
              return true;
            } catch (e) {
              if (context.mounted) toast(context, '$e', bad: true);
              return false;
            }
          },
          child: ThreadTile(h, s, place: place),
        ),
    ],
  );
}

Widget _chatLead(Chat c, {double size = 40}) {
  final a = Settings.i.assistant(c.assistant);
  return Square(
    a == null ? null : assistantIcon(a.icon),
    size: size,
    child: Runs.i.of(c.id) != null
        ? Busy(size: size * .3)
        : (a == null ? Logo(c.provider, name: providers.where((x) => x.id == c.provider).firstOrNull?.name ?? '', model: c.model, size: size * .47, family: true) : null),
  );
}

/// A chat in a list.
class ChatTile extends StatelessWidget {
  const ChatTile(this.c, {super.key, this.found});
  final Chat c;
  final String? found;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final live = Runs.i.of(c.id) != null;
    final sub = found ?? (live ? t('Writing') : c.preview);
    return Press(
      onTap: () => go(context, ChatScreen(c)),
      onLong: () => chatActions(context, c),
      scale: .98,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 10),
        child: Row(
          children: [
            _chatLead(c),
            const SizedBox(width: 13),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Flexible(
                        child: Text(
                          c.title.isEmpty ? t('New chat') : c.title,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          textDirection: isRtl(c.title) ? TextDirection.rtl : TextDirection.ltr,
                          style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600),
                        ),
                      ),
                      if (c.pinned) ...[const SizedBox(width: 6), Icon(LucideIcons.pin, size: 12, color: p.text3)],
                    ],
                  ),
                  if (sub.isNotEmpty) ...[
                    const SizedBox(height: 2),
                    Text(sub, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(fontSize: 12.5, color: p.text3)),
                  ],
                ],
              ),
            ),
            const SizedBox(width: 10),
            Text(ago(c.updated), style: T.tiny.copyWith(fontSize: 12, color: p.text3)),
          ],
        ),
      ),
    );
  }
}

/// A chat you pinned, as a card to keep within reach: who answers, its name, its last line.
class PinCard extends StatelessWidget {
  const PinCard(this.c, {super.key, this.width = 168});
  final Chat c;
  final double width;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return Press(
      onTap: () => go(context, ChatScreen(c)),
      onLong: () => chatActions(context, c),
      scale: .96,
      dim: false,
      child: Container(
        width: width,
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(color: p.card, borderRadius: BorderRadius.circular(26)),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                _chatLead(c, size: 36),
                const Spacer(),
                Icon(LucideIcons.pin, size: 13, color: p.text3),
              ],
            ),
            const Spacer(),
            Text(
              c.title.isEmpty ? t('New chat') : c.title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              textDirection: isRtl(c.title) ? TextDirection.rtl : TextDirection.ltr,
              style: Z.name.copyWith(color: p.text, fontSize: 15),
            ),
            const SizedBox(height: 2),
            Text(Runs.i.of(c.id) != null ? t('Writing') : c.preview, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(fontSize: 12.5, color: p.text3)),
          ],
        ),
      ),
    );
  }
}

Future<void> chatActions(BuildContext context, Chat c) => actions(context, title: c.title, [
  Act(c.pinned ? t('Unpin') : t('Pin'), c.pinned ? LucideIcons.pinOff : LucideIcons.pin, () {
    c.pinned = !c.pinned;
    Chats.i.save(c);
  }),
  Act(t('Rename'), LucideIcons.pencil, () async {
    final n = await askText(context, t('Rename'), value: c.title);
    if (n == null || n.isEmpty) return;
    c.title = n;
    Chats.i.save(c);
  }),
  Act(t('Save as Markdown'), LucideIcons.fileDown, () => exportChat(c)),
  Act(c.archived ? t('Move out of the archive') : t('Archive'), LucideIcons.archive, () {
    c.archived = !c.archived;
    Chats.i.save(c, now: true);
  }),
  Act(t('Delete'), LucideIcons.trash2, () async {
    if (!await confirm(context, t('Delete this chat?'), t('It is removed from this phone for good.'), t('Delete'), danger: true)) return;
    Runs.i.of(c.id)?.stop();
    Chats.i.delete(c);
  }, danger: true),
]);

/// Chats one under the other, on the page itself: swipe to pin or delete.
class ChatGroup extends StatelessWidget {
  const ChatGroup(this.items, {super.key, this.found = const {}});
  final List<Chat> items;
  final Map<String, String> found;
  @override
  Widget build(BuildContext context) => Column(
    children: [
      for (final c in items)
        SwipeRow(
          id: 'c${c.id}',
          startLabel: c.pinned ? t('Unpin') : t('Pin'),
          startIcon: c.pinned ? LucideIcons.pinOff : LucideIcons.pin,
          onStart: () {
            c.pinned = !c.pinned;
            Chats.i.save(c);
            return false;
          },
          endLabel: t('Delete'),
          endIcon: LucideIcons.trash2,
          endBad: true,
          onEnd: () {
            Runs.i.of(c.id)?.stop();
            Chats.i.delete(c, keepMedia: true);
            toast(context, t('Chat deleted'), icon: LucideIcons.trash2, action: t('Undo'), onTap: () => Chats.i.save(c, now: true));
            return true;
          },
          child: ChatTile(c, found: found[c.id]),
        ),
    ],
  );
}
