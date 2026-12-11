// What is left on a plan: one card per sign-in, as its computer reports it (engine/usage.py). A ChatGPT plan shows
// its 5-hour and weekly windows, ChatGPT (chat) its message caps, a key its balance or rate limits.
import 'package:flutter/material.dart';

import '../core/l10n.dart';
import '../core/relay.dart';
import 'badge.dart';
import 'look.dart';

String usageUntil(int ms) {
  final s = ((ms - DateTime.now().millisecondsSinceEpoch) / 1000).round();
  if (s <= 0) return t('resets now');
  if (s < 3600) return t('resets in {} min', '${(s / 60).round().clamp(1, 59)}');
  if (s < 48 * 3600) return t('resets in {} h {} min', '${s ~/ 3600}', '${(s % 3600) ~/ 60}');
  return t('resets in {} days', '${(s / 86400).round()}');
}

Color usageColor(Pal p, num pct) => pct >= 90 ? p.bad : (pct >= 70 ? p.warn : p.good);

/// The windows of a report that carry a number.
List<J> usageWindows(J r) => [for (final w in asList(r['windows'])) if (w['usedPercent'] is num) w];

class UsageBar extends StatelessWidget {
  const UsageBar(this.pct, {super.key, this.h = 7});
  final num pct;
  final double h;
  @override
  Widget build(BuildContext context) {
    final p = context.p;
    return ClipRRect(
      borderRadius: BorderRadius.circular(h / 2),
      child: Container(
        height: h,
        color: p.fill2,
        alignment: AlignmentDirectional.centerStart,
        child: TweenAnimationBuilder<double>(
          tween: Tween(begin: 0, end: (pct / 100).clamp(0, 1).toDouble()),
          duration: const Duration(milliseconds: 700),
          curve: Curves.easeOutQuint,
          builder: (_, v, _) => FractionallySizedBox(
            widthFactor: v,
            child: Container(decoration: BoxDecoration(color: usageColor(p, pct), borderRadius: BorderRadius.circular(h / 2))),
          ),
        ),
      ),
    );
  }
}

class UsageCard extends StatelessWidget {
  const UsageCard(this.r, {super.key, this.tag = '', this.tint});
  final J r;

  /// A word in its corner ("Rafiq is on it"), and the colour that goes with it.
  final String tag;
  final Color? tint;

  @override
  Widget build(BuildContext context) {
    final p = context.p;
    final ws = usageWindows(r);
    final rates = ws.isEmpty ? [for (final x in asList(r['rates'])) if (x['usedPercent'] is num) x] : const <J>[];
    final bal = asMap(r['balance']);
    final local = asMap(r['local']);
    final h5 = asMap(local['5h']), wk = asMap(local['week']);
    final limited = r['limited'] == true;
    final kind = '${r['kind'] ?? ''}', plan = '${r['plan'] ?? ''}', account = '${r['account'] ?? ''}';
    final name = '${r['name'] ?? r['providerID'] ?? ''}';
    final sub = [if (plan.isNotEmpty) '${plan[0].toUpperCase()}${plan.substring(1)}', if (account.isNotEmpty) account].join(' · ');
    final err = '${r['error'] ?? ''}';
    Widget win(String label, num pct, int? resets) => Padding(
      padding: const EdgeInsets.only(top: 13),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(t(label), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.small.copyWith(color: p.text, fontWeight: FontWeight.w600)),
              ),
              Text(t('{}% used', '${pct.round()}'), style: T.label.copyWith(color: p.text2)),
            ],
          ),
          const SizedBox(height: 7),
          UsageBar(pct),
          const SizedBox(height: 5),
          Text(
            [t('{}% left', '${(100 - pct.round()).clamp(0, 100)}'), if (resets != null && resets > 0) usageUntil(resets)].join(' · '),
            style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400),
          ),
        ],
      ),
    );
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: tint == null ? p.card : tint!.withValues(alpha: p.dark ? .13 : .1),
        borderRadius: BorderRadius.circular(22),
        border: limited ? Border.all(color: p.bad.withValues(alpha: .55), width: 1.2) : null,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              LogoBox('${r['providerID'] ?? ''}', name: name, size: 36),
              const SizedBox(width: 11),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(kind.isEmpty ? name : t(kind), maxLines: 1, overflow: TextOverflow.ellipsis, style: T.row.copyWith(color: p.text, fontWeight: FontWeight.w600, fontSize: 15)),
                    if (sub.isNotEmpty || kind.isEmpty)
                      Text(sub.isEmpty ? t('A key') : sub, maxLines: 1, overflow: TextOverflow.ellipsis, textDirection: TextDirection.ltr, style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400)),
                  ],
                ),
              ),
              if (limited || tag.isNotEmpty) ...[
                const SizedBox(width: 8),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
                  decoration: BoxDecoration(color: (limited ? p.bad : (tint ?? p.text)).withValues(alpha: .16), borderRadius: BorderRadius.circular(10)),
                  child: Text(limited ? t('Limit reached') : tag, style: T.tiny.copyWith(color: limited ? p.bad : p.text, fontSize: 11, fontWeight: FontWeight.w600)),
                ),
              ],
            ],
          ),
          for (final w in ws) win('${w['label'] ?? ''}', w['usedPercent'] as num, (w['resetsAt'] as num?)?.toInt()),
          for (final x in rates) win('${x['label'] ?? ''}', x['usedPercent'] as num, (x['resetsAt'] as num?)?.toInt()),
          if (bal['amount'] is num)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Row(
                children: [
                  Expanded(child: Text(t('Balance'), style: T.small.copyWith(color: p.text, fontWeight: FontWeight.w600))),
                  Text('${bal['currency']}' == 'USD' ? money(bal['amount'] as num) : '${(bal['amount'] as num).round()} ${bal['currency']}', style: T.label.copyWith(color: p.text2)),
                ],
              ),
            ),
          if (ws.isEmpty && rates.isEmpty && bal['amount'] is! num)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Text(
                err.isEmpty ? t("This sign-in doesn't tell its limits.") : t("Couldn't read this plan: {}", err),
                style: T.tiny.copyWith(color: err.isEmpty ? p.text3 : p.bad, fontWeight: FontWeight.w400),
              ),
            ),
          if (((h5['steps'] as num?) ?? 0) > 0 || ((wk['steps'] as num?) ?? 0) > 0) ...[
            const SizedBox(height: 11),
            Container(height: 1, color: p.line),
            const SizedBox(height: 9),
            Text(
              t('Sent by AFH: {} tokens in 5 hours · {} this week', count((h5['tokens'] as num?) ?? 0), count((wk['tokens'] as num?) ?? 0)),
              style: T.tiny.copyWith(color: p.text3, fontWeight: FontWeight.w400),
            ),
          ],
        ],
      ),
    );
  }
}
