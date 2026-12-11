// Everything in one list: all the work on every device, and the chats put away.
import 'package:flutter/material.dart';

import '../core/hub.dart';
import '../core/l10n.dart';
import '../core/relay.dart';
import '../core/store.dart';
import '../ui/zero.dart';
import 'account.dart';
import 'compose.dart';
import 'rows.dart';
import 'search.dart';

class ArchiveScreen extends StatelessWidget {
  const ArchiveScreen({super.key});
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Chats.i,
    builder: (context, _) {
      final list = [for (final c in Chats.i.all) if (c.archived) c];
      return AppPage(
        title: t('Archive'),
        sub: t('Put away, still searchable.'),
        slivers: [
          pad([if (list.isEmpty) Empty(LucideIcons.archive, t('Nothing archived'), '') else ChatGroup(list)]),
        ],
      );
    },
  );
}

/// All the work, whichever device it is on: filter it by what is working or by project.
class AllWorkScreen extends StatefulWidget {
  const AllWorkScreen({super.key});
  @override
  State<AllWorkScreen> createState() => _AllWorkScreenState();
}

class _AllWorkScreenState extends State<AllWorkScreen> {
  String _dir = ''; // '' all, '!' running, else a project's name

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([Hubs.i, Account.i, Settings.i]),
    builder: (context, _) {
      final a = Account.i;
      final all = [for (final x in Hubs.i.threads()) if (x.$2['parentID'] == null) x];
      final dirs = <String>{for (final (_, s) in all) baseName(dirOf(s))}.take(8).toList();
      final running = all.where((x) => x.$2['running'] == true).length;
      final list = [
        for (final x in all)
          if (_dir.isEmpty || (_dir == '!' ? x.$2['running'] == true : baseName(dirOf(x.$2)) == _dir)) x,
      ];
      final groups = <String, List<(Hub, J)>>{};
      for (final x in [...list.where((x) => x.$2['running'] == true), ...list.where((x) => x.$2['running'] != true)]) {
        (groups[x.$2['running'] == true ? t('Working now') : dayGroup(updatedOf(x.$2))] ??= []).add(x);
      }
      final loading = Hubs.i.all.values.any((h) => !h.loaded && h.state == 'connecting');
      final filters = all.isNotEmpty;
      return AppPage(
        title: t('All work'),
        sub: a.computers.length > 1 ? t('On {} devices', a.computers.length) : null,
        onRefresh: () async {
          await a.refresh();
          await Future.wait([for (final h in Hubs.i.all.values) h.load()]);
        },
        actions: [Ic(LucideIcons.search, tip: t('Search'), onTap: () => go(context, const SearchScreen()))],
        underHeight: filters ? 46 : 0,
        under: !filters
            ? null
            : SizedBox(
                height: 38,
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  clipBehavior: Clip.none,
                  children: [
                    Pill(t('All'), on: _dir.isEmpty, onTap: () => setState(() => _dir = '')),
                    if (running > 0) ...[const SizedBox(width: 8), Pill(t('Working'), on: _dir == '!', onTap: () => setState(() => _dir = '!'))],
                    for (final d in dirs) ...[const SizedBox(width: 8), Pill(d, icon: LucideIcons.folder, on: _dir == d, onTap: () => setState(() => _dir = _dir == d ? '' : d))],
                  ],
                ),
              ),
        slivers: [
          if (!a.signedIn)
            pad([
              Empty(
                LucideIcons.monitorSmartphone,
                t('Your computer, in your pocket'),
                t('Follow every thread live, answer what it asks, see what it changed, and start new work. Sign in with your AFH account.'),
                action: t('Sign in'),
                onTap: () => go(context, const SignInScreen()),
              ),
            ])
          else if (a.computers.isEmpty && a.loaded)
            pad([const AddComputer()])
          else
            pad([
              if (a.error != null && a.computers.isEmpty) Empty(LucideIcons.cloudOff, t('Couldn\'t reach your account'), a.error!.message, action: t('Try again'), onTap: a.refresh),
              if (loading && all.isEmpty) const Loading(),
              if (!loading && all.isEmpty && Hubs.i.online.isNotEmpty)
                Empty(LucideIcons.gitCommitHorizontal, t('No threads yet'), t('Start some work on {}.', Hubs.i.online.first.computer.name), action: t('New thread'), onTap: () => compose(context, where: 1)),
              for (final (i, e) in groups.entries.indexed) ...[Head(e.key, top: i == 0 ? 4 : 22), ThreadGroup(e.value, place: a.computers.length > 1)],
            ]),
        ],
      );
    },
  );
}
