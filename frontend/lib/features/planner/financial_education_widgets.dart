import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../core/content/financial_glossary.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../assistant/assistant_screen.dart';

/// Expandable educational card placed BEFORE calculations so beginners understand
/// the product, contribution rules, withdrawals, benefits, risks & taxes first.
class ProductExplainerCard extends StatelessWidget {
  const ProductExplainerCard({
    super.key,
    required this.termKey,
    this.subtitleOverride,
  });

  final String termKey;
  final String? subtitleOverride;

  @override
  Widget build(BuildContext context) {
    final term = FinancialGlossary.byKey(termKey);
    if (term == null) return const SizedBox.shrink();
    final scheme = Theme.of(context).colorScheme;

    Widget row(String label, String body) => Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label,
            style: TextStyle(
              fontSize: 11.5,
              fontWeight: FontWeight.w800,
              color: scheme.primary,
            ),
          ),
          const SizedBox(height: 2),
          Text(body, style: const TextStyle(fontSize: 12.5, height: 1.35)),
        ],
      ),
    );

    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          tilePadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 2),
          childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
          leading: Icon(Icons.school_outlined, color: scheme.primary, size: 22),
          title: Text(
            'Understand ${term.title}',
            style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
          ),
          subtitle: Text(
            subtitleOverride ?? term.simpleLabel,
            style: TextStyle(fontSize: 12, color: scheme.onSurfaceVariant),
          ),
          children: [
            row('What is it & meaning', term.whatItMeans),
            row('How it works', term.howItWorks),
            row('Illustrative example', term.example),
            row('Benefits', term.benefits),
            row('Risks & liquidity limits', term.risks),
            row('Who should consider it', term.whenUseful),
            if (term.source != null)
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  'Source: ${term.source}',
                  style: TextStyle(
                    fontSize: 11,
                    color: scheme.onSurfaceVariant,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

String _fmtDate(DateTime d) => DateFormat('dd MMM yyyy').format(d);

DateTime _addMonths(DateTime start, int months) {
  final total = (start.year * 12 + start.month - 1) + months;
  final y = total ~/ 12;
  final m = (total % 12) + 1;
  final lastDay = DateTime(y, m + 1, 0).day;
  return DateTime(y, m, math.min(start.day, lastDay));
}

/// Interactive loan balance reduction chart, yearly/monthly schedule, plain-English
/// narrative, and one-tap "Explain with AI" handoff using ONLY verified backend results.
class LoanTimelineSection extends StatelessWidget {
  const LoanTimelineSection({
    super.key,
    required this.loanRes,
    this.schedule = const [],
  });

  final Map<String, dynamic> loanRes;
  final List<Map<String, dynamic>> schedule;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final start = DateTime.now();
    final actualMonths =
        ((loanRes['actual_tenure_months'] as num?) ??
                (loanRes['tenure_months'] as num?) ??
                0)
            .toInt();
    final end = _addMonths(start, actualMonths);
    final emi = (loanRes['monthly_emi'] as num?) ?? 0;
    final totalInt = (loanRes['total_interest'] as num?) ?? 0;
    final totalRepay = (loanRes['total_repayment'] as num?) ?? 0;
    final principal = (loanRes['loan_principal'] as num?) ?? 0;
    final rate = loanRes['annual_interest_rate'] ?? 0;

    final spots = <FlSpot>[];
    if (schedule.isNotEmpty) {
      spots.add(FlSpot(0, principal.toDouble()));
      final step = math.max(1, (schedule.length / 36).ceil());
      for (var i = 0; i < schedule.length; i += step) {
        final row = schedule[i];
        spots.add(
          FlSpot(
            ((row['month'] as num?) ?? (i + 1)).toDouble(),
            ((row['closing_balance'] as num?) ?? 0).toDouble(),
          ),
        );
      }
      final last = schedule.last;
      if (spots.last.x != ((last['month'] as num?) ?? 0).toDouble()) {
        spots.add(
          FlSpot(
            ((last['month'] as num?) ?? schedule.length).toDouble(),
            ((last['closing_balance'] as num?) ?? 0).toDouble(),
          ),
        );
      }
    }

    // Group monthly schedule into yearly buckets for expandable view
    final Map<int, List<Map<String, dynamic>>> byYear = {};
    for (final row in schedule) {
      final m = ((row['month'] as num?) ?? 1).toInt();
      final yr = ((m - 1) ~/ 12) + 1;
      byYear.putIfAbsent(yr, () => []).add(row);
    }

    final aiPrompt =
        'Explain my verified loan plan simply: Borrowed ${AppFormatters.inr(principal, decimals: false)} '
        'at $rate% for $actualMonths months. Monthly EMI is ${AppFormatters.inr(emi, decimals: false)}, '
        'total interest is ${AppFormatters.inr(totalInt, decimals: false)}, and total repayment is '
        '${AppFormatters.inr(totalRepay, decimals: false)}. Expected completion: ${_fmtDate(end)}. '
        'Why am I paying this much interest and how can I reduce it?';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'What This Loan Means For You',
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14),
                ),
                const SizedBox(height: 6),
                Text(
                  'You are borrowing ${AppFormatters.inr(principal, decimals: false)} starting ${_fmtDate(start)}. '
                  'Your monthly loan payment (EMI) is ${AppFormatters.inr(emi, decimals: false)} for $actualMonths month(s), '
                  'completing around ${_fmtDate(end)}. Over this period, you may pay '
                  '${AppFormatters.inr(totalInt, decimals: false)} in interest on top of the principal '
                  '(${AppFormatters.inr(totalRepay, decimals: false)} total repayment).',
                  style: const TextStyle(fontSize: 12.8, height: 1.4),
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    Chip(
                      avatar: const Icon(Icons.play_arrow_rounded, size: 16),
                      label: Text(
                        'Start: ${_fmtDate(start)}',
                        style: const TextStyle(fontSize: 11.5),
                      ),
                    ),
                    Chip(
                      avatar: const Icon(Icons.flag_rounded, size: 16),
                      label: Text(
                        'Ends: ${_fmtDate(end)}',
                        style: const TextStyle(fontSize: 11.5),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(160, 40),
                  ),
                  icon: const Icon(Icons.auto_awesome_rounded, size: 17),
                  label: const Text('Explain with AI'),
                  onPressed: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) =>
                          AiAssistantScreen(initialPrompt: aiPrompt),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
        if (spots.length >= 2) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Remaining Loan Balance Over Time',
                    style: TextStyle(
                      fontWeight: FontWeight.w800,
                      fontSize: 13.5,
                    ),
                  ),
                  const SizedBox(height: 12),
                  SizedBox(
                    height: 170,
                    child: LineChart(
                      LineChartData(
                        gridData: const FlGridData(
                          show: true,
                          drawVerticalLine: false,
                        ),
                        borderData: FlBorderData(show: false),
                        titlesData: FlTitlesData(
                          topTitles: const AxisTitles(
                            sideTitles: SideTitles(showTitles: false),
                          ),
                          rightTitles: const AxisTitles(
                            sideTitles: SideTitles(showTitles: false),
                          ),
                          leftTitles: AxisTitles(
                            sideTitles: SideTitles(
                              showTitles: true,
                              reservedSize: 50,
                              getTitlesWidget: (v, _) => Text(
                                AppFormatters.compactInr(v),
                                style: const TextStyle(fontSize: 9.5),
                              ),
                            ),
                          ),
                          bottomTitles: AxisTitles(
                            sideTitles: SideTitles(
                              showTitles: true,
                              getTitlesWidget: (v, _) => Text(
                                '${v.round()}m',
                                style: const TextStyle(fontSize: 9.5),
                              ),
                            ),
                          ),
                        ),
                        lineBarsData: [
                          LineChartBarData(
                            spots: spots,
                            isCurved: true,
                            color: AppColors.expense,
                            barWidth: 2.5,
                            dotData: const FlDotData(show: false),
                            belowBarData: BarAreaData(
                              show: true,
                              color: AppColors.expense.withValues(alpha: 0.12),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
        if (byYear.isNotEmpty) ...[
          const SizedBox(height: 12),
          const Text(
            'Year-Wise Repayment Schedule (Tap year for months)',
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
          ),
          const SizedBox(height: 6),
          ...byYear.entries.map((entry) {
            final yr = entry.key;
            final rows = entry.value;
            final yPrin = rows.fold<double>(
              0,
              (s, r) =>
                  s + ((r['principal_component'] as num?) ?? 0).toDouble(),
            );
            final yInt = rows.fold<double>(
              0,
              (s, r) => s + ((r['interest_component'] as num?) ?? 0).toDouble(),
            );
            final yEnd = ((rows.last['closing_balance'] as num?) ?? 0)
                .toDouble();
            return Card(
              margin: const EdgeInsets.only(bottom: 6),
              child: ExpansionTile(
                tilePadding: const EdgeInsets.symmetric(horizontal: 14),
                title: Text(
                  'Year $yr • Ending Balance ${AppFormatters.compactInr(yEnd)}',
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 13,
                  ),
                ),
                subtitle: Text(
                  'Principal: ${AppFormatters.compactInr(yPrin)} | Interest: ${AppFormatters.compactInr(yInt)}',
                  style: TextStyle(
                    fontSize: 11.5,
                    color: scheme.onSurfaceVariant,
                  ),
                ),
                children: rows
                    .map(
                      (r) => ListTile(
                        dense: true,
                        title: Text(
                          'Month ${r['month']} • EMI ${AppFormatters.inr(r['emi_paid'] as num?, decimals: false)}',
                          style: const TextStyle(fontSize: 12),
                        ),
                        subtitle: Text(
                          'Principal ${AppFormatters.compactInr(r['principal_component'] as num?)} | Interest ${AppFormatters.compactInr(r['interest_component'] as num?)}',
                          style: const TextStyle(fontSize: 11),
                        ),
                        trailing: Text(
                          AppFormatters.compactInr(
                            r['closing_balance'] as num?,
                          ),
                          style: const TextStyle(
                            fontSize: 11.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    )
                    .toList(),
              ),
            );
          }),
        ],
      ],
    );
  }
}

/// Interactive growth chart, start/maturity or horizon dates, plain-language narrative,
/// expandable yearly timeline, and "Explain with AI" handoff using ONLY backend results.
class InvestmentTimelineSection extends StatelessWidget {
  const InvestmentTimelineSection({
    super.key,
    required this.mode,
    required this.result,
    required this.tenureMonths,
    required this.ratePct,
  });

  final String mode;
  final Map<String, dynamic> result;
  final int tenureMonths;
  final double ratePct;

  bool get _hasFixedMaturity =>
      const {'fd', 'rd', 'ladder', 'bond', 'govt'}.contains(mode);

  @override
  Widget build(BuildContext context) {
    final start = DateTime.now();
    final end = _addMonths(start, tenureMonths);
    final yrs = (tenureMonths / 12.0).toStringAsFixed(1);

    final contrib =
        ((result['total_invested'] as num?) ??
                (result['total_deposits'] as num?) ??
                (result['step_up_total_invested'] as num?) ??
                (result['total_contributions'] as num?) ??
                (result['principal'] as num?) ??
                (result['source_initial_corpus'] as num?) ??
                (result['allocated_amount'] as num?) ??
                0)
            .toDouble();
    final finalVal =
        ((result['projected_value'] as num?) ??
                (result['gross_maturity_amount'] as num?) ??
                (result['step_up_projected_value'] as num?) ??
                (result['combined_ending_value'] as num?) ??
                (result['remaining_corpus'] as num?) ??
                (result['total_ending_post_tax_value'] as num?) ??
                0)
            .toDouble();
    final gains =
        ((result['estimated_returns'] as num?) ??
                (result['gross_interest'] as num?) ??
                (result['step_up_estimated_gains'] as num?) ??
                (result['net_investment_gain'] as num?) ??
                (finalVal - contrib))
            .toDouble();

    final contribSpots = <FlSpot>[];
    final valSpots = <FlSpot>[];
    final yearlyRows = <Map<String, dynamic>>[];

    final yg = result['yearly_growth'] ?? result['yearly_comparison'];
    if (yg is List && yg.isNotEmpty) {
      for (final raw in yg) {
        final r = Map<String, dynamic>.from(raw as Map);
        final y = ((r['year'] as num?) ?? 1).toDouble();
        final ti = ((r['total_invested'] as num?) ?? 0).toDouble();
        final pv = ((r['projected_value'] as num?) ?? 0).toDouble();
        contribSpots.add(FlSpot(y, ti));
        valSpots.add(FlSpot(y, pv));
        yearlyRows.add(r);
      }
    } else if (result['payout_schedule'] is List &&
        (result['payout_schedule'] as List).isNotEmpty) {
      for (final raw in result['payout_schedule'] as List) {
        final r = Map<String, dynamic>.from(raw as Map);
        final m = ((r['month'] as num?) ?? 1).toDouble();
        final b = ((r['balance'] as num?) ?? 0).toDouble();
        final acc = ((r['interest_accrued'] as num?) ?? 0).toDouble();
        contribSpots.add(FlSpot(m / 12.0, contrib));
        valSpots.add(FlSpot(m / 12.0, b + acc));
      }
    } else if (result['schedule'] is List &&
        (result['schedule'] as List).isNotEmpty) {
      final list = result['schedule'] as List;
      final step = math.max(1, (list.length / 24).ceil());
      for (var i = 0; i < list.length; i += step) {
        final r = Map<String, dynamic>.from(list[i] as Map);
        final m = ((r['month'] as num?) ?? (i + 1)).toDouble();
        final bal =
            ((r['closing_balance'] as num?) ??
                    (r['combined_value'] as num?) ??
                    (r['projected_value'] as num?) ??
                    0)
                .toDouble();
        final inv = ((r['total_deposited'] as num?) ?? contrib).toDouble();
        contribSpots.add(FlSpot(m / 12.0, inv));
        valSpots.add(FlSpot(m / 12.0, bal));
      }
      final lastRaw = list.last;
      final last = Map<String, dynamic>.from(lastRaw as Map);
      final lm = ((last['month'] as num?) ?? list.length).toDouble();
      if (valSpots.isNotEmpty && valSpots.last.x != lm / 12.0) {
        final bal =
            ((last['closing_balance'] as num?) ??
                    (last['combined_value'] as num?) ??
                    (last['projected_value'] as num?) ??
                    0)
                .toDouble();
        final inv = ((last['total_deposited'] as num?) ?? contrib).toDouble();
        contribSpots.add(FlSpot(lm / 12.0, inv));
        valSpots.add(FlSpot(lm / 12.0, bal));
      }
    }

    // Build expandable yearly-to-monthly rows from schedule when yearly_growth is absent
    final Map<int, List<Map<String, dynamic>>> monthlyByYear = {};
    if (yearlyRows.isEmpty && result['schedule'] is List) {
      for (final raw in result['schedule'] as List) {
        final r = Map<String, dynamic>.from(raw as Map);
        final m = ((r['month'] as num?) ?? 1).toInt();
        final yr = ((m - 1) ~/ 12) + 1;
        monthlyByYear.putIfAbsent(yr, () => []).add(r);
      }
    }

    final horizonLabel = _hasFixedMaturity
        ? 'Maturity: ${_fmtDate(end)}'
        : 'Projection Horizon: ${_fmtDate(end)} (no fixed maturity)';

    final aiPrompt =
        'Explain this verified ${mode.toUpperCase()} calculation in simple language: '
        'Total contribution ${AppFormatters.inr(contrib, decimals: false)} over $yrs years '
        'at $ratePct% assumed annual rate/return. Projected value is '
        '${AppFormatters.inr(finalVal, decimals: false)} including '
        '${AppFormatters.inr(gains, decimals: false)} estimated gain/interest. '
        'Explain what risks, taxes, and next steps I should consider.';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'What This Result Means',
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14),
                ),
                const SizedBox(height: 6),
                Text(
                  mode == 'swp'
                      ? 'Starting from ${AppFormatters.inr(contrib, decimals: false)} over $yrs years, '
                            'remaining balance is estimated at ${AppFormatters.inr(finalVal, decimals: false)}. '
                            'Remember: SWP withdrawals can include your original investment principal, not only profits.'
                      : 'Over $yrs year(s), your total contribution is estimated at '
                            '${AppFormatters.inr(contrib, decimals: false)}. Based on your selected '
                            '${ratePct.toStringAsFixed(1)}% assumption, your investment could be worth '
                            'approximately ${AppFormatters.inr(finalVal, decimals: false)} '
                            '(${AppFormatters.inr(contrib, decimals: false)} contribution + '
                            '${AppFormatters.inr(gains, decimals: false)} estimated gain/interest). '
                            'Actual results depend on performance, taxes, charges and consistency.',
                  style: const TextStyle(fontSize: 12.8, height: 1.4),
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    Chip(
                      avatar: const Icon(Icons.play_arrow_rounded, size: 16),
                      label: Text(
                        'Start: ${_fmtDate(start)}',
                        style: const TextStyle(fontSize: 11.5),
                      ),
                    ),
                    Chip(
                      avatar: const Icon(
                        Icons.event_available_rounded,
                        size: 16,
                      ),
                      label: Text(
                        horizonLabel,
                        style: const TextStyle(fontSize: 11.5),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(160, 40),
                  ),
                  icon: const Icon(Icons.auto_awesome_rounded, size: 17),
                  label: const Text('Explain with AI'),
                  onPressed: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) =>
                          AiAssistantScreen(initialPrompt: aiPrompt),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
        if (valSpots.length >= 2) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Contributions vs Projected Value',
                    style: TextStyle(
                      fontWeight: FontWeight.w800,
                      fontSize: 13.5,
                    ),
                  ),
                  const SizedBox(height: 4),
                  const Wrap(
                    spacing: 12,
                    children: [
                      Text(
                        '● Green: Projected Value',
                        style: TextStyle(
                          fontSize: 11,
                          color: AppColors.primary,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      Text(
                        '● Blue: Contributions / Principal',
                        style: TextStyle(
                          fontSize: 11,
                          color: AppColors.info,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  SizedBox(
                    height: 175,
                    child: LineChart(
                      LineChartData(
                        gridData: const FlGridData(
                          show: true,
                          drawVerticalLine: false,
                        ),
                        borderData: FlBorderData(show: false),
                        titlesData: FlTitlesData(
                          topTitles: const AxisTitles(
                            sideTitles: SideTitles(showTitles: false),
                          ),
                          rightTitles: const AxisTitles(
                            sideTitles: SideTitles(showTitles: false),
                          ),
                          leftTitles: AxisTitles(
                            sideTitles: SideTitles(
                              showTitles: true,
                              reservedSize: 50,
                              getTitlesWidget: (v, _) => Text(
                                AppFormatters.compactInr(v),
                                style: const TextStyle(fontSize: 9.5),
                              ),
                            ),
                          ),
                          bottomTitles: AxisTitles(
                            sideTitles: SideTitles(
                              showTitles: true,
                              getTitlesWidget: (v, _) => Text(
                                'Y${v.round()}',
                                style: const TextStyle(fontSize: 9.5),
                              ),
                            ),
                          ),
                        ),
                        lineBarsData: [
                          LineChartBarData(
                            spots: valSpots,
                            isCurved: true,
                            color: AppColors.primary,
                            barWidth: 2.6,
                            dotData: const FlDotData(show: false),
                          ),
                          if (contribSpots.length >= 2)
                            LineChartBarData(
                              spots: contribSpots,
                              isCurved: true,
                              color: AppColors.info,
                              barWidth: 2.0,
                              dotData: const FlDotData(show: false),
                            ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
        if (yearlyRows.isNotEmpty) ...[
          const SizedBox(height: 12),
          const Text(
            'Year-Wise Timeline',
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
          ),
          const SizedBox(height: 6),
          ...yearlyRows.map((r) {
            final yr = r['year'];
            final inv = ((r['total_invested'] as num?) ?? 0).toDouble();
            final val = ((r['projected_value'] as num?) ?? 0).toDouble();
            final gain =
                ((r['estimated_gain'] as num?) ??
                        (r['estimated_returns'] as num?) ??
                        (val - inv))
                    .toDouble();
            return Card(
              margin: const EdgeInsets.only(bottom: 6),
              child: ListTile(
                dense: true,
                title: Text(
                  'Year $yr • Value ${AppFormatters.inr(val, decimals: false)}',
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 12.5,
                  ),
                ),
                subtitle: Text(
                  'Invested: ${AppFormatters.compactInr(inv)} | Est. Gain: ${AppFormatters.compactInr(gain)}',
                  style: const TextStyle(fontSize: 11.5),
                ),
              ),
            );
          }),
        ],
        if (yearlyRows.isEmpty && monthlyByYear.isNotEmpty) ...[
          const SizedBox(height: 12),
          const Text(
            'Year-Wise Timeline (Tap year for monthly details)',
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
          ),
          const SizedBox(height: 6),
          ...monthlyByYear.entries.map((entry) {
            final yr = entry.key;
            final rows = entry.value;
            final last = rows.last;
            final endVal =
                ((last['closing_balance'] as num?) ??
                        (last['combined_value'] as num?) ??
                        (last['projected_value'] as num?) ??
                        0)
                    .toDouble();
            return Card(
              margin: const EdgeInsets.only(bottom: 6),
              child: ExpansionTile(
                tilePadding: const EdgeInsets.symmetric(horizontal: 14),
                title: Text(
                  'Year $yr • Balance ${AppFormatters.inr(endVal, decimals: false)}',
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 12.5,
                  ),
                ),
                children: rows.map((r) {
                  final val =
                      ((r['closing_balance'] as num?) ??
                              (r['combined_value'] as num?) ??
                              (r['projected_value'] as num?) ??
                              0)
                          .toDouble();
                  final sub = mode == 'swp'
                      ? 'Withdrawn: ${AppFormatters.compactInr(r['actual_withdrawal'] as num?)} | Return: ${AppFormatters.compactInr(r['return_earned'] as num?)}'
                      : (mode == 'stp'
                            ? 'Source: ${AppFormatters.compactInr(r['source_balance'] as num?)} | Dest: ${AppFormatters.compactInr(r['destination_balance'] as num?)}'
                            : 'Deposited: ${AppFormatters.compactInr(r['total_deposited'] as num?)}');
                  return ListTile(
                    dense: true,
                    title: Text(
                      'Month ${r['month']}',
                      style: const TextStyle(fontSize: 12),
                    ),
                    subtitle: Text(sub, style: const TextStyle(fontSize: 11)),
                    trailing: Text(
                      AppFormatters.compactInr(val),
                      style: const TextStyle(
                        fontSize: 11.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  );
                }).toList(),
              ),
            );
          }),
        ],
      ],
    );
  }
}
