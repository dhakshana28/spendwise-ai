import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:provider/provider.dart';

import '../../core/content/financial_glossary.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../l10n/app_strings.dart';
import '../../providers/app_providers.dart';
import '../assistant/assistant_screen.dart';

String _safeLang(BuildContext context) {
  try {
    return context.select<ExperienceController, String>((e) => e.languageCode);
  } catch (_) {
    return 'en';
  }
}

/// Expandable bilingual educational card placed BEFORE calculations so beginners understand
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
    final lang = _safeLang(context);
    final term = FinancialGlossary.byKey(termKey, langCode: lang);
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
            '${AppStrings.t(lang, 'understandPrefix')} ${term.title}',
            style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
          ),
          subtitle: Text(
            subtitleOverride ?? term.simpleLabel,
            style: TextStyle(fontSize: 12, color: scheme.onSurfaceVariant),
          ),
          children: [
            row(AppStrings.t(lang, 'eduMeaning'), term.whatItMeans),
            row(AppStrings.t(lang, 'eduHow'), term.howItWorks),
            row(AppStrings.t(lang, 'eduExample'), term.example),
            row(AppStrings.t(lang, 'eduBenefits'), term.benefits),
            row(AppStrings.t(lang, 'eduRisks'), term.risks),
            row(AppStrings.t(lang, 'eduWho'), term.whenUseful),
            if (term.source != null)
              Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  '${AppStrings.t(lang, 'eduSource')}: ${term.source}',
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

Widget _legendDot(Color color, String label) => Row(
  mainAxisSize: MainAxisSize.min,
  children: [
    Container(
      width: 9,
      height: 9,
      decoration: BoxDecoration(color: color, shape: BoxShape.circle),
    ),
    const SizedBox(width: 4),
    Flexible(
      child: Text(
        label,
        style: TextStyle(
          fontSize: 11,
          color: color,
          fontWeight: FontWeight.w700,
        ),
      ),
    ),
  ],
);

Widget _miniKv(String label, String value, {Color? valueColor}) => Padding(
  padding: const EdgeInsets.symmetric(vertical: 2),
  child: Row(
    children: [
      Expanded(
        child: Text(
          label,
          style: const TextStyle(fontSize: 11.5, color: AppColors.mutedLight),
        ),
      ),
      Text(
        value,
        style: TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w700,
          color: valueColor,
        ),
      ),
    ],
  ),
);

/// Interactive loan balance reduction chart, yearly/monthly schedule, bilingual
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
    final lang = _safeLang(context);
    final isTa = lang == 'ta';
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

    final Map<int, List<Map<String, dynamic>>> byYear = {};
    for (final row in schedule) {
      final m = ((row['month'] as num?) ?? 1).toInt();
      final yr = ((m - 1) ~/ 12) + 1;
      byYear.putIfAbsent(yr, () => []).add(row);
    }

    final narrative = isTa
        ? '${_fmtDate(start)} முதல் ${AppFormatters.inr(principal, decimals: false)} கடன் வாங்குகிறீர்கள். '
              'மாத EMI ${AppFormatters.inr(emi, decimals: false)} என $actualMonths மாதங்களில் சுமார் '
              '${_fmtDate(end)} அன்று முடியும். மொத்த வட்டி ${AppFormatters.inr(totalInt, decimals: false)} '
              '(மொத்த திருப்பிச் செலுத்தல் ${AppFormatters.inr(totalRepay, decimals: false)}).'
        : 'You are borrowing ${AppFormatters.inr(principal, decimals: false)} starting ${_fmtDate(start)}. '
              'Your monthly loan payment (EMI) is ${AppFormatters.inr(emi, decimals: false)} for $actualMonths month(s), '
              'completing around ${_fmtDate(end)}. Over this period, you may pay '
              '${AppFormatters.inr(totalInt, decimals: false)} in interest on top of the principal '
              '(${AppFormatters.inr(totalRepay, decimals: false)} total repayment).';

    final aiPrompt =
        'Explain my verified loan plan simply (${isTa ? 'reply in Tamil' : 'reply in simple English'}): '
        'Borrowed ${AppFormatters.inr(principal, decimals: false)} '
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
                Text(
                  AppStrings.t(lang, 'whatLoanMeans'),
                  style: const TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 14,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  narrative,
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
                        '${AppStrings.t(lang, 'lblStart')}: ${_fmtDate(start)}',
                        style: const TextStyle(fontSize: 11.5),
                      ),
                    ),
                    Chip(
                      avatar: const Icon(Icons.flag_rounded, size: 16),
                      label: Text(
                        '${AppStrings.t(lang, 'lblEnds')}: ${_fmtDate(end)}',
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
                  label: Text(AppStrings.t(lang, 'explainWithAi')),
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
        if (principal > 0 || totalInt > 0) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    isTa
                        ? 'அசல் vs வட்டி பகிர்வு'
                        : 'Principal vs Interest Breakdown',
                    style: const TextStyle(
                      fontWeight: FontWeight.w800,
                      fontSize: 13.5,
                    ),
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      SizedBox(
                        width: 118,
                        height: 118,
                        child: PieChart(
                          PieChartData(
                            centerSpaceRadius: 30,
                            sectionsSpace: 2,
                            sections: [
                              PieChartSectionData(
                                value: principal.toDouble().clamp(
                                  0.01,
                                  double.infinity,
                                ),
                                color: AppColors.primary,
                                radius: 24,
                                title: '',
                              ),
                              if (totalInt > 0)
                                PieChartSectionData(
                                  value: totalInt.toDouble(),
                                  color: AppColors.expense,
                                  radius: 24,
                                  title: '',
                                ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            _legendDot(
                              AppColors.primary,
                              '${isTa ? "அசல்" : "Principal"}: ${AppFormatters.compactInr(principal)}',
                            ),
                            const SizedBox(height: 6),
                            _legendDot(
                              AppColors.expense,
                              '${isTa ? "மொத்த வட்டி" : "Interest"}: ${AppFormatters.compactInr(totalInt)}',
                            ),
                            const SizedBox(height: 6),
                            Text(
                              totalRepay > 0
                                  ? '${((totalInt / totalRepay) * 100).toStringAsFixed(1)}% ${isTa ? "வட்டிப் பகுதி" : "goes to interest"}'
                                  : '',
                              style: const TextStyle(
                                fontSize: 11.5,
                                color: AppColors.mutedLight,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ],
        if (spots.length >= 2) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    AppStrings.t(lang, 'chartLoanBalance'),
                    style: const TextStyle(
                      fontWeight: FontWeight.w800,
                      fontSize: 13.5,
                    ),
                  ),
                  const SizedBox(height: 12),
                  SizedBox(
                    height: 170,
                    child: LineChart(
                      LineChartData(
                        lineTouchData: LineTouchData(
                          touchTooltipData: LineTouchTooltipData(
                            getTooltipItems: (items) => items
                                .map(
                                  (s) => LineTooltipItem(
                                    'M${s.x.round()}: ${AppFormatters.compactInr(s.y)}',
                                    const TextStyle(
                                      color: Colors.white,
                                      fontSize: 11,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                )
                                .toList(),
                          ),
                        ),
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
          Text(
            AppStrings.t(lang, 'timelineYearWiseLoan'),
            style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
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
                  '${isTa ? "ஆண்டு" : "Year"} $yr • ${AppStrings.t(lang, 'lblDebtBal')} ${AppFormatters.compactInr(yEnd)}',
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
                          '${isTa ? "மாதம்" : "Month"} ${r['month']} • EMI ${AppFormatters.inr(r['emi_paid'] as num?, decimals: false)}',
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

/// Interactive growth chart, start/maturity or horizon dates, bilingual narrative,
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
    final lang = _safeLang(context);
    final isTa = lang == 'ta';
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
      final last = Map<String, dynamic>.from(list.last as Map);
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
        ? '${AppStrings.t(lang, 'timelineMaturity')}: ${_fmtDate(end)}'
        : '${AppStrings.t(lang, 'timelineHorizon')}: ${_fmtDate(end)} (${AppStrings.t(lang, 'noFixedMaturity')})';

    final narrative = mode == 'swp'
        ? (isTa
              ? '${AppFormatters.inr(contrib, decimals: false)} தொகையில் தொடங்கி $yrs ஆண்டுகளில் மீதமுள்ள இருப்பு சுமார் ${AppFormatters.inr(finalVal, decimals: false)}. கவனம்: SWP எடுப்புகளில் உங்கள் அசல் பணமும் குறையக்கூடும்.'
              : 'Starting from ${AppFormatters.inr(contrib, decimals: false)} over $yrs years, remaining balance is estimated at ${AppFormatters.inr(finalVal, decimals: false)}. Remember: SWP withdrawals can include your original investment principal, not only profits.')
        : (isTa
              ? '$yrs ஆண்டுகளில் மொத்த பங்களிப்பு ${AppFormatters.inr(contrib, decimals: false)}. ${ratePct.toStringAsFixed(1)}% மதிப்பீட்டின்படி இறுதி மதிப்பு சுமார் ${AppFormatters.inr(finalVal, decimals: false)} (கூடுதல் ஆதாயம் ${AppFormatters.inr(gains, decimals: false)}). உண்மையான முடிவுகள் சந்தை, வரி மற்றும் கட்டணங்களைப் பொறுத்தது.'
              : 'Over $yrs year(s), your total contribution is estimated at ${AppFormatters.inr(contrib, decimals: false)}. Based on your selected ${ratePct.toStringAsFixed(1)}% assumption, your investment could be worth approximately ${AppFormatters.inr(finalVal, decimals: false)} (${AppFormatters.inr(contrib, decimals: false)} contribution + ${AppFormatters.inr(gains, decimals: false)} estimated gain/interest). Actual results depend on performance, taxes, charges and consistency.');

    final aiPrompt =
        'Explain this verified ${mode.toUpperCase()} calculation (${isTa ? 'reply in Tamil' : 'reply in simple English'}): '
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
                Text(
                  AppStrings.t(lang, 'whatResultMeans'),
                  style: const TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 14,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  narrative,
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
                        '${AppStrings.t(lang, 'lblStart')}: ${_fmtDate(start)}',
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
                  label: Text(AppStrings.t(lang, 'explainWithAi')),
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
                  Text(
                    AppStrings.t(lang, 'chartContribVsValue'),
                    style: const TextStyle(
                      fontWeight: FontWeight.w800,
                      fontSize: 13.5,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Wrap(
                    spacing: 12,
                    runSpacing: 4,
                    children: [
                      _legendDot(
                        AppColors.primary,
                        AppStrings.t(lang, 'chartLegendProjected'),
                      ),
                      _legendDot(
                        AppColors.info,
                        AppStrings.t(lang, 'chartLegendContrib'),
                      ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  SizedBox(
                    height: 175,
                    child: LineChart(
                      LineChartData(
                        lineTouchData: LineTouchData(
                          touchTooltipData: LineTouchTooltipData(
                            getTooltipItems: (items) => items
                                .map(
                                  (s) => LineTooltipItem(
                                    'Y${s.x.round()}: ${AppFormatters.compactInr(s.y)}',
                                    const TextStyle(
                                      color: Colors.white,
                                      fontSize: 11,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                )
                                .toList(),
                          ),
                        ),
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
          Text(
            AppStrings.t(lang, 'timelineYearWiseInv'),
            style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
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
                  '${isTa ? "ஆண்டு" : "Year"} $yr • ${AppFormatters.inr(val, decimals: false)}',
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 12.5,
                  ),
                ),
                subtitle: Text(
                  '${AppStrings.t(lang, 'lblContributions')}: ${AppFormatters.compactInr(inv)} | Est. Gain: ${AppFormatters.compactInr(gain)}',
                  style: const TextStyle(fontSize: 11.5),
                ),
              ),
            );
          }),
        ],
        if (yearlyRows.isEmpty && monthlyByYear.isNotEmpty) ...[
          const SizedBox(height: 12),
          Text(
            AppStrings.t(lang, 'timelineYearWiseInvExpand'),
            style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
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
                  '${isTa ? "ஆண்டு" : "Year"} $yr • ${AppFormatters.inr(endVal, decimals: false)}',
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
                      ? '${AppStrings.t(lang, 'lblWithdrawals')}: ${AppFormatters.compactInr(r['actual_withdrawal'] as num?)} | Return: ${AppFormatters.compactInr(r['return_earned'] as num?)}'
                      : (mode == 'stp'
                            ? 'Source: ${AppFormatters.compactInr(r['source_balance'] as num?)} | Dest: ${AppFormatters.compactInr(r['destination_balance'] as num?)}'
                            : '${AppStrings.t(lang, 'lblContributions')}: ${AppFormatters.compactInr(r['total_deposited'] as num?)}');
                  return ListTile(
                    dense: true,
                    title: Text(
                      '${isTa ? "மாதம்" : "Month"} ${r['month']}',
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

/// Year-wise combined loan + investment timeline for Smart Purchase & Wealth Planner.
/// Strictly renders exact backend `yearly_summary` values — zero client-side fabrication.
class CombinedStrategyTimelineSection extends StatefulWidget {
  const CombinedStrategyTimelineSection({super.key, required this.strategy});

  final Map<String, dynamic> strategy;

  @override
  State<CombinedStrategyTimelineSection> createState() =>
      _CombinedStrategyTimelineSectionState();
}

class _CombinedStrategyTimelineSectionState
    extends State<CombinedStrategyTimelineSection> {
  int _selectedIdx = 0;

  @override
  Widget build(BuildContext context) {
    final rawList = widget.strategy['yearly_summary'];
    if (rawList is! List || rawList.isEmpty) return const SizedBox.shrink();

    final lang = _safeLang(context);
    final isTa = lang == 'ta';
    final rows = rawList
        .map((e) => Map<String, dynamic>.from(e as Map))
        .toList();
    final safeIdx = _selectedIdx.clamp(0, rows.length - 1);
    final activeRow = rows[safeIdx];

    final nwSpots = <FlSpot>[];
    final invSpots = <FlSpot>[];
    final debtSpots = <FlSpot>[];
    for (final r in rows) {
      final y = ((r['year'] as num?) ?? 1).toDouble();
      nwSpots.add(FlSpot(y, ((r['net_worth'] as num?) ?? 0).toDouble()));
      invSpots.add(FlSpot(y, ((r['investments'] as num?) ?? 0).toDouble()));
      debtSpots.add(FlSpot(y, ((r['debt_remaining'] as num?) ?? 0).toDouble()));
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 14),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  AppStrings.t(lang, 'chartCombinedStrategy'),
                  style: const TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 13.5,
                  ),
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 10,
                  runSpacing: 4,
                  children: [
                    _legendDot(
                      AppColors.primary,
                      AppStrings.t(lang, 'chartLegendNetWorth'),
                    ),
                    _legendDot(
                      AppColors.info,
                      AppStrings.t(lang, 'chartLegendInvestments'),
                    ),
                    _legendDot(
                      AppColors.expense,
                      AppStrings.t(lang, 'chartLegendDebt'),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                SizedBox(
                  height: 185,
                  child: LineChart(
                    LineChartData(
                      lineTouchData: LineTouchData(
                        touchTooltipData: LineTouchTooltipData(
                          getTooltipItems: (items) => items
                              .map(
                                (s) => LineTooltipItem(
                                  'Y${s.x.round()}: ${AppFormatters.compactInr(s.y)}',
                                  const TextStyle(
                                    color: Colors.white,
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              )
                              .toList(),
                        ),
                      ),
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
                            reservedSize: 52,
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
                          spots: nwSpots,
                          isCurved: true,
                          color: AppColors.primary,
                          barWidth: 2.6,
                          dotData: const FlDotData(show: false),
                        ),
                        LineChartBarData(
                          spots: invSpots,
                          isCurved: true,
                          color: AppColors.info,
                          barWidth: 2.1,
                          dotData: const FlDotData(show: false),
                        ),
                        LineChartBarData(
                          spots: debtSpots,
                          isCurved: true,
                          color: AppColors.expense,
                          barWidth: 2.1,
                          dotData: const FlDotData(show: false),
                        ),
                      ],
                    ),
                  ),
                ),
                if (rows.length > 1) ...[
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Text(
                        '${isTa ? "ஆண்டு தேர்வு" : "Inspect Year"}: ${activeRow['year']}',
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      Expanded(
                        child: Slider(
                          value: safeIdx.toDouble(),
                          min: 0,
                          max: (rows.length - 1).toDouble(),
                          divisions: rows.length - 1,
                          onChanged: (v) =>
                              setState(() => _selectedIdx = v.round()),
                        ),
                      ),
                    ],
                  ),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: AppColors.primary.withValues(alpha: 0.08),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Column(
                      children: [
                        _miniKv(
                          AppStrings.t(lang, 'lblDebtBal'),
                          AppFormatters.inr(
                            activeRow['debt_remaining'] as num?,
                            decimals: false,
                          ),
                          valueColor: AppColors.expense,
                        ),
                        _miniKv(
                          AppStrings.t(lang, 'lblInvestments'),
                          AppFormatters.inr(
                            activeRow['investments'] as num?,
                            decimals: false,
                          ),
                          valueColor: AppColors.info,
                        ),
                        if (activeRow['cumulative_contributions'] != null)
                          _miniKv(
                            AppStrings.t(lang, 'lblContributions'),
                            AppFormatters.inr(
                              activeRow['cumulative_contributions'] as num?,
                              decimals: false,
                            ),
                          ),
                        if (activeRow['cumulative_withdrawals'] != null)
                          _miniKv(
                            AppStrings.t(lang, 'lblWithdrawals'),
                            AppFormatters.inr(
                              activeRow['cumulative_withdrawals'] as num?,
                              decimals: false,
                            ),
                          ),
                        if (activeRow['cumulative_borrowing_cost'] != null)
                          _miniKv(
                            AppStrings.t(lang, 'lblBorrowingCost'),
                            AppFormatters.inr(
                              activeRow['cumulative_borrowing_cost'] as num?,
                              decimals: false,
                            ),
                            valueColor: AppColors.warning,
                          ),
                        _miniKv(
                          AppStrings.t(lang, 'lblLiquidCash'),
                          AppFormatters.inr(
                            activeRow['liquid_balance'] as num?,
                            decimals: false,
                          ),
                        ),
                        _miniKv(
                          AppStrings.t(lang, 'lblNetWorth'),
                          AppFormatters.inr(
                            activeRow['net_worth'] as num?,
                            decimals: false,
                          ),
                          valueColor: AppColors.primary,
                        ),
                      ],
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 10),
        Text(
          AppStrings.t(lang, 'timelineYearWiseStrategy'),
          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
        ),
        const SizedBox(height: 6),
        ...rows.map((r) {
          final yr = r['year'];
          final debt = r['debt_remaining'] as num?;
          final inv = r['investments'] as num?;
          final contrib = r['cumulative_contributions'] as num?;
          final wd = r['cumulative_withdrawals'] as num?;
          final cost = r['cumulative_borrowing_cost'] as num?;
          final liq = r['liquid_balance'] as num?;
          final nw = r['net_worth'] as num?;
          return Card(
            margin: const EdgeInsets.only(bottom: 6),
            child: ExpansionTile(
              tilePadding: const EdgeInsets.symmetric(horizontal: 14),
              childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 12),
              title: Text(
                '${isTa ? "ஆண்டு" : "Year"} $yr • ${AppStrings.t(lang, 'lblNetWorth')} ${AppFormatters.compactInr(nw)}',
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  fontSize: 12.5,
                ),
              ),
              subtitle: Text(
                '${AppStrings.t(lang, 'lblDebtBal')}: ${AppFormatters.compactInr(debt)} | ${AppStrings.t(lang, 'lblInvestments')}: ${AppFormatters.compactInr(inv)}',
                style: const TextStyle(fontSize: 11.2),
              ),
              children: [
                _miniKv(
                  AppStrings.t(lang, 'lblDebtBal'),
                  AppFormatters.inr(debt, decimals: false),
                  valueColor: AppColors.expense,
                ),
                _miniKv(
                  AppStrings.t(lang, 'lblInvestments'),
                  AppFormatters.inr(inv, decimals: false),
                  valueColor: AppColors.info,
                ),
                if (contrib != null)
                  _miniKv(
                    AppStrings.t(lang, 'lblContributions'),
                    AppFormatters.inr(contrib, decimals: false),
                  ),
                if (wd != null)
                  _miniKv(
                    AppStrings.t(lang, 'lblWithdrawals'),
                    AppFormatters.inr(wd, decimals: false),
                  ),
                if (cost != null)
                  _miniKv(
                    AppStrings.t(lang, 'lblBorrowingCost'),
                    AppFormatters.inr(cost, decimals: false),
                    valueColor: AppColors.warning,
                  ),
                _miniKv(
                  AppStrings.t(lang, 'lblLiquidCash'),
                  AppFormatters.inr(liq, decimals: false),
                ),
                _miniKv(
                  AppStrings.t(lang, 'lblNetWorth'),
                  AppFormatters.inr(nw, decimals: false),
                  valueColor: AppColors.primary,
                ),
              ],
            ),
          );
        }),
      ],
    );
  }
}

/// Interactive year-wise timeline & "Explain with AI" handoff for Retirement and Child Future planners.
/// Strictly plots backend `yearly_timeline` values with zero client-side fabrication.
class GoalTimelineSection extends StatelessWidget {
  const GoalTimelineSection({
    super.key,
    required this.kind,
    required this.result,
  });

  /// Either `'retirement'` or `'child'`.
  final String kind;
  final Map<String, dynamic> result;

  @override
  Widget build(BuildContext context) {
    final raw = result['yearly_timeline'];
    if (raw is! List || raw.isEmpty) return const SizedBox.shrink();
    final lang = _safeLang(context);
    final isTa = lang == 'ta';
    final isRet = kind == 'retirement';
    final rows = raw.map((e) => Map<String, dynamic>.from(e as Map)).toList();

    final primarySpots = <FlSpot>[];
    final secondarySpots = <FlSpot>[];
    for (final r in rows) {
      final x =
          ((isRet ? r['age'] : r['child_age']) as num? ??
                  r['year'] as num? ??
                  1)
              .toDouble();
      final y1 =
          ((isRet ? r['ending_balance'] : r['projected_value']) as num? ?? 0)
              .toDouble();
      final y2 =
          ((isRet ? r['total_contributions'] : r['inflated_goal_cost'])
                      as num? ??
                  0)
              .toDouble();
      primarySpots.add(FlSpot(x, y1));
      secondarySpots.add(FlSpot(x, y2));
    }

    final aiPrompt = isRet
        ? 'Explain my verified retirement plan (${isTa ? 'reply in Tamil' : 'reply in simple English'}): '
              'Age ${result['current_age']} to ${result['retirement_age']} (plan till age ${result['life_expectancy']}). '
              'Monthly expense at retirement: ${AppFormatters.inr(result['monthly_expense_at_retirement'] as num?, decimals: false)}. '
              'Required corpus: ${AppFormatters.inr(result['required_retirement_corpus'] as num?, decimals: false)}. '
              'Required monthly investment: ${AppFormatters.inr(result['required_monthly_investment'] as num?, decimals: false)}. '
              'Adverse depletion age (-2% return): ${result['adverse_depletion_age_minus_2pct'] ?? 'lasts full plan'}.'
        : 'Explain my verified child future goal (${isTa ? 'reply in Tamil' : 'reply in simple English'}): '
              '${result['years_remaining']} years remaining. '
              'Inflation-adjusted cost: ${AppFormatters.inr(result['inflation_adjusted_cost'] as num?, decimals: false)}. '
              'Required monthly investment: ${AppFormatters.inr(result['required_monthly_investment'] as num?, decimals: false)}. '
              'What risks and eligible options should I compare?';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SizedBox(height: 10),
        OutlinedButton.icon(
          style: OutlinedButton.styleFrom(minimumSize: const Size(160, 40)),
          icon: const Icon(Icons.auto_awesome_rounded, size: 17),
          label: Text(AppStrings.t(lang, 'explainWithAi')),
          onPressed: () => Navigator.push(
            context,
            MaterialPageRoute(
              builder: (_) => AiAssistantScreen(initialPrompt: aiPrompt),
            ),
          ),
        ),
        const SizedBox(height: 10),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  AppStrings.t(lang, 'chartContribVsValue'),
                  style: const TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 13.5,
                  ),
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 12,
                  runSpacing: 4,
                  children: [
                    _legendDot(
                      AppColors.primary,
                      AppStrings.t(lang, 'chartLegendProjected'),
                    ),
                    _legendDot(
                      isRet ? AppColors.info : AppColors.warning,
                      AppStrings.t(
                        lang,
                        isRet ? 'chartLegendContrib' : 'chartLegendGoalCost',
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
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
                            reservedSize: 52,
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
                              '${v.round()}',
                              style: const TextStyle(fontSize: 9.5),
                            ),
                          ),
                        ),
                      ),
                      lineBarsData: [
                        LineChartBarData(
                          spots: primarySpots,
                          isCurved: true,
                          color: AppColors.primary,
                          barWidth: 2.5,
                          dotData: const FlDotData(show: false),
                        ),
                        LineChartBarData(
                          spots: secondarySpots,
                          isCurved: true,
                          color: isRet ? AppColors.info : AppColors.warning,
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
        const SizedBox(height: 8),
        Text(
          AppStrings.t(lang, 'timelineYearWiseInv'),
          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13),
        ),
        const SizedBox(height: 6),
        ...rows
            .where((r) {
              if (!isRet || rows.length <= 16) return true;
              final yr = ((r['year'] as num?) ?? 1).toInt();
              return yr == 1 || yr % 5 == 0 || yr == rows.length;
            })
            .map((r) {
              if (isRet) {
                final phase = r['phase'] == 'retirement'
                    ? (isTa ? 'ஓய்வூதியம்' : 'Retirement')
                    : (isTa ? 'சேமிப்பு' : 'Saving');
                return Card(
                  margin: const EdgeInsets.only(bottom: 5),
                  child: ListTile(
                    dense: true,
                    title: Text(
                      '${isTa ? "வயது" : "Age"} ${r['age']} ($phase) • ${AppFormatters.compactInr(r['ending_balance'] as num?)}',
                      style: const TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: 12,
                      ),
                    ),
                    subtitle: Text(
                      r['phase'] == 'retirement'
                          ? '${AppStrings.t(lang, 'lblWithdrawals')}: ${AppFormatters.compactInr(r['annual_withdrawal'] as num?)} / yr'
                          : '${AppStrings.t(lang, 'lblContributions')}: ${AppFormatters.compactInr(r['total_contributions'] as num?)}',
                      style: const TextStyle(fontSize: 11),
                    ),
                  ),
                );
              }
              return Card(
                margin: const EdgeInsets.only(bottom: 5),
                child: ListTile(
                  dense: true,
                  title: Text(
                    '${isTa ? "ஆண்டு" : "Year"} ${r['year']} (${isTa ? "வயது" : "Age"} ${r['child_age']}) • ${AppFormatters.compactInr(r['projected_value'] as num?)}',
                    style: const TextStyle(
                      fontWeight: FontWeight.w700,
                      fontSize: 12,
                    ),
                  ),
                  subtitle: Text(
                    '${AppStrings.t(lang, 'lblContributions')}: ${AppFormatters.compactInr(r['total_contributions'] as num?)} | ${AppStrings.t(lang, 'chartLegendGoalCost')}: ${AppFormatters.compactInr(r['inflated_goal_cost'] as num?)}',
                    style: const TextStyle(fontSize: 11),
                  ),
                ),
              );
            }),
      ],
    );
  }
}
