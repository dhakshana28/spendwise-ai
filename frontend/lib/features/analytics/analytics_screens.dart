import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';

class SpendingAnalyticsScreen extends StatefulWidget {
  const SpendingAnalyticsScreen({super.key});

  @override
  State<SpendingAnalyticsScreen> createState() =>
      _SpendingAnalyticsScreenState();
}

class _SpendingAnalyticsScreenState extends State<SpendingAnalyticsScreen> {
  Map<String, dynamic>? _data;
  bool _loading = true;
  String? _error;

  static const _palette = [
    Color(0xFF065F46),
    Color(0xFF10B981),
    Color(0xFF2563EB),
    Color(0xFFD97706),
    Color(0xFFDC2626),
    Color(0xFF7C3AED),
    Color(0xFF0D9488),
  ];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.get('/analytics');
      if (mounted) {
        setState(() {
          _data = Map<String, dynamic>.from(res as Map);
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  Future<void> _reviewAnomaly(String txnId, String status) async {
    try {
      await context.read<AuthController>().api.post(
        '/analytics/anomalies/review',
        data: {'transaction_id': txnId, 'status': status},
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              status == 'dismissed'
                  ? 'Spending alert dismissed.'
                  : 'Spending alert marked as reviewed.',
            ),
          ),
        );
        _load();
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Spending Analytics')),
      body: _loading
          ? const LoadingSkeletonList()
          : _error != null
          ? ErrorBannerView(message: _error!, onRetry: _load)
          : _data?['has_data'] != true
          ? EmptyStateView(
              icon: Icons.pie_chart_outline_rounded,
              title: 'No Spending Data Yet',
              message:
                  _data?['message']?.toString() ??
                  'Record transactions to analyse category trends and recurring bills.',
            )
          : _buildContent(),
    );
  }

  Widget _buildContent() {
    final d = _data!;
    final breakdown = List<Map<String, dynamic>>.from(
      (d['category_breakdown'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final anomalies = Map<String, dynamic>.from(d['anomalies'] as Map? ?? {});
    final anomItems = List<Map<String, dynamic>>.from(
      (anomalies['items'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final recurring = List<Map<String, dynamic>>.from(
      (d['recurring_payments'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Row(
            children: [
              Expanded(
                child: MetricCard(
                  title: 'Essential',
                  value: AppFormatters.compactInr(d['essential_total'] as num?),
                  icon: Icons.shield_outlined,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: MetricCard(
                  title: 'Discretionary',
                  value: AppFormatters.compactInr(
                    d['discretionary_total'] as num?,
                  ),
                  icon: Icons.shopping_bag_outlined,
                  color: AppColors.warning,
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          if (breakdown.isNotEmpty) ...[
            SectionHeader(title: 'Category Breakdown'),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  children: [
                    SizedBox(
                      height: 190,
                      child: PieChart(
                        PieChartData(
                          sectionsSpace: 2,
                          centerSpaceRadius: 42,
                          sections: List.generate(breakdown.take(7).length, (
                            i,
                          ) {
                            final item = breakdown[i];
                            return PieChartSectionData(
                              value: ((item['amount'] as num?) ?? 0).toDouble(),
                              color: _palette[i % _palette.length],
                              title:
                                  '${((item['percentage'] as num?) ?? 0).round()}%',
                              titleStyle: const TextStyle(
                                fontSize: 11,
                                fontWeight: FontWeight.w700,
                                color: Colors.white,
                              ),
                              radius: 50,
                            );
                          }),
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    ...breakdown.asMap().entries.map((entry) {
                      final i = entry.key;
                      final item = entry.value;
                      return Padding(
                        padding: const EdgeInsets.symmetric(vertical: 4),
                        child: Row(
                          children: [
                            Container(
                              width: 10,
                              height: 10,
                              decoration: BoxDecoration(
                                color: _palette[i % _palette.length],
                                shape: BoxShape.circle,
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(child: Text(item['category'].toString())),
                            Text(
                              '${item['percentage']}%  •  ${AppFormatters.inr(item['amount'] as num?, decimals: false)}',
                              style: const TextStyle(
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                        ),
                      );
                    }),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 16),
          ],
          SectionHeader(
            title: 'Unusual Spending Review (${anomalies['method'] ?? 'none'})',
          ),
          if (anomalies['note'] != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: DisclaimerChip(text: anomalies['note'].toString()),
            ),
          if (anomItems.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(14),
                child: Text(
                  'No unusual spending outliers flagged.',
                  style: TextStyle(color: AppColors.mutedLight),
                ),
              ),
            )
          else
            ...anomItems.map(
              (a) => Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        leading: const Icon(
                          Icons.warning_amber_rounded,
                          color: AppColors.warning,
                        ),
                        title: Text(
                          '${a['description']} (${AppFormatters.inr(a['amount'] as num?, decimals: false)})',
                        ),
                        subtitle: Text(
                          '${a['reason']}\nScore: ${a['anomaly_score']} • Status: ${a['review_status'] ?? 'pending'}',
                          style: const TextStyle(fontSize: 12),
                        ),
                      ),
                      Wrap(
                        spacing: 8,
                        children: [
                          TextButton.icon(
                            onPressed: () => _reviewAnomaly(
                              a['transaction_id'].toString(),
                              'confirmed',
                            ),
                            icon: const Icon(
                              Icons.check_circle_outline,
                              size: 17,
                            ),
                            label: const Text('Confirm Legit'),
                          ),
                          TextButton.icon(
                            onPressed: () => _reviewAnomaly(
                              a['transaction_id'].toString(),
                              'dismissed',
                            ),
                            icon: const Icon(Icons.close_rounded, size: 17),
                            label: const Text('Dismiss'),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
            ),
          if (recurring.isNotEmpty) ...[
            const SizedBox(height: 16),
            SectionHeader(title: 'Recurring Payments & Subscriptions'),
            ...recurring.map(
              (r) => Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: ListTile(
                  title: Text(r['description'].toString()),
                  subtitle: Text(
                    '${r['category']} • ${r['occurrences']} occurrence(s)',
                  ),
                  trailing: Text(
                    AppFormatters.inr(
                      r['average_amount'] as num?,
                      decimals: false,
                    ),
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class ExpenseForecastScreen extends StatefulWidget {
  const ExpenseForecastScreen({super.key});

  @override
  State<ExpenseForecastScreen> createState() => _ExpenseForecastScreenState();
}

class _ExpenseForecastScreenState extends State<ExpenseForecastScreen> {
  int _horizon = 3;
  Map<String, dynamic>? _data;
  Map<String, dynamic>? _modelInfo;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final api = context.read<AuthController>().api;
      final res = await api.get(
        '/predictions',
        query: {'horizon_months': _horizon},
      );
      Map<String, dynamic>? info;
      try {
        final rawInfo = await api.get('/ml/model-info');
        if (rawInfo is Map) info = Map<String, dynamic>.from(rawInfo);
      } catch (_) {}
      if (mounted) {
        setState(() {
          _data = Map<String, dynamic>.from(res as Map);
          _modelInfo = info;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final forecasts = List<Map<String, dynamic>>.from(
      ((_data?['forecasts'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final models = List<Map<String, dynamic>>.from(
      ((_data?['model_comparison'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final limitations = List<String>.from(
      ((_data?['limitations'] as List?) ?? []).map((e) => e.toString()),
    );

    return Scaffold(
      appBar: AppBar(title: const Text('Future Expense Prediction')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: SegmentedButton<int>(
              segments: const [
                ButtonSegment(value: 1, label: Text('1 Month')),
                ButtonSegment(value: 3, label: Text('3 Months')),
                ButtonSegment(value: 6, label: Text('6 Months')),
              ],
              selected: {_horizon},
              onSelectionChanged: (sel) {
                setState(() => _horizon = sel.first);
                _load();
              },
            ),
          ),
          Expanded(
            child: _loading
                ? const LoadingSkeletonList()
                : _error != null
                ? ErrorBannerView(message: _error!, onRetry: _load)
                : _data?['status'] != 'ok'
                ? EmptyStateView(
                    icon: Icons.auto_graph_rounded,
                    title: 'Insufficient Historical Data',
                    message: limitations.isNotEmpty
                        ? limitations.first
                        : 'Add monthly transactions to enable chronological expense forecasting.',
                  )
                : ListView(
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    children: [
                      Card(
                        child: ListTile(
                          leading: const Icon(
                            Icons.model_training_rounded,
                            color: AppColors.primary,
                          ),
                          title: Text(
                            'Selected Model: ${_data!['selected_model']}',
                          ),
                          subtitle: Text(
                            'Based on ${_data!['months_of_history']} month(s) of recorded history'
                            '${_data!['last_recorded_month'] != null ? " • Latest: ${_data!['last_recorded_month']}" : ""}',
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      if (((_data?['historical'] as List?) ?? []).isNotEmpty)
                        _buildForecastChart(
                          List<Map<String, dynamic>>.from(
                            (_data!['historical'] as List).map(
                              (e) => Map<String, dynamic>.from(e as Map),
                            ),
                          ),
                          forecasts,
                        ),
                      const SizedBox(height: 12),
                      SectionHeader(title: 'Projected Monthly Expenses'),
                      ...forecasts.map(
                        (f) => Card(
                          margin: const EdgeInsets.only(bottom: 8),
                          child: ListTile(
                            title: Text(
                              AppFormatters.monthLabel(f['month'].toString()),
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            subtitle: Text(
                              'Range: ${AppFormatters.compactInr(f['lower_bound'] as num?)} – ${AppFormatters.compactInr(f['upper_bound'] as num?)}\nExpected surplus: ${AppFormatters.compactInr(f['expected_monthly_surplus'] as num?)}',
                            ),
                            isThreeLine: true,
                            trailing: Text(
                              AppFormatters.inr(
                                f['predicted_expenses'] as num?,
                                decimals: false,
                              ),
                              style: const TextStyle(
                                fontWeight: FontWeight.w800,
                                color: AppColors.expense,
                              ),
                            ),
                          ),
                        ),
                      ),
                      if (models.isNotEmpty) ...[
                        const SizedBox(height: 12),
                        SectionHeader(title: 'Chronological Model Evaluation'),
                        ...models.map(
                          (m) => Card(
                            margin: const EdgeInsets.only(bottom: 8),
                            child: ListTile(
                              title: Text(
                                m['model'].toString(),
                                style: const TextStyle(
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              subtitle: Text(
                                m['mae'] != null
                                    ? 'MAE: ₹${m['mae']} • RMSE: ₹${m['rmse']}'
                                    : (m['note']?.toString() ?? 'Baseline'),
                              ),
                            ),
                          ),
                        ),
                      ],
                      const SizedBox(height: 10),
                      if (_modelInfo != null) _buildModelInfoCard(_modelInfo!),
                      ...limitations.map(
                        (l) => Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: DisclaimerChip(text: l),
                        ),
                      ),
                    ],
                  ),
          ),
        ],
      ),
    );
  }

  Widget _buildForecastChart(
    List<Map<String, dynamic>> historical,
    List<Map<String, dynamic>> forecasts,
  ) {
    final histSpots = <FlSpot>[];
    for (var i = 0; i < historical.length; i++) {
      histSpots.add(
        FlSpot(
          i.toDouble(),
          ((historical[i]['expenses'] as num?) ?? 0).toDouble(),
        ),
      );
    }
    final fcSpots = <FlSpot>[];
    if (histSpots.isNotEmpty) fcSpots.add(histSpots.last);
    for (var j = 0; j < forecasts.length; j++) {
      fcSpots.add(
        FlSpot(
          (historical.length + j).toDouble(),
          ((forecasts[j]['predicted_expenses'] as num?) ?? 0).toDouble(),
        ),
      );
    }
    if (histSpots.length + fcSpots.length < 2) return const SizedBox.shrink();
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Historical vs Forecasted Monthly Expenses',
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5),
            ),
            const SizedBox(height: 4),
            const Wrap(
              spacing: 12,
              children: [
                Text(
                  '● Blue: Historical',
                  style: TextStyle(
                    fontSize: 11,
                    color: AppColors.info,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                Text(
                  '● Amber: ML Forecast',
                  style: TextStyle(
                    fontSize: 11,
                    color: AppColors.warning,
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
                          'M${v.round() + 1}',
                          style: const TextStyle(fontSize: 9.5),
                        ),
                      ),
                    ),
                  ),
                  lineBarsData: [
                    if (histSpots.length >= 2)
                      LineChartBarData(
                        spots: histSpots,
                        isCurved: true,
                        color: AppColors.info,
                        barWidth: 2.4,
                        dotData: const FlDotData(show: false),
                      ),
                    if (fcSpots.length >= 2)
                      LineChartBarData(
                        spots: fcSpots,
                        isCurved: true,
                        color: AppColors.warning,
                        barWidth: 2.4,
                        dashArray: const [6, 4],
                        dotData: const FlDotData(show: true),
                      ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildModelInfoCard(Map<String, dynamic> info) {
    final cat = info['categorizer'] as Map? ?? {};
    final fc = info['forecasting'] as Map? ?? {};
    final anom = info['anomaly_detection'] as Map? ?? {};
    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      child: ExpansionTile(
        leading: const Icon(
          Icons.info_outline_rounded,
          color: AppColors.primary,
        ),
        title: const Text(
          'Model Information (Actual ML Metadata)',
          style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
        ),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Forecasting: ${(fc['algorithms'] as List? ?? []).join(', ')} • ${fc['evaluation_method'] ?? ''}',
            style: const TextStyle(fontSize: 12, height: 1.35),
          ),
          const SizedBox(height: 4),
          Text(
            'Anomaly Detection: ${anom['algorithm'] ?? ''} (min ${anom['min_expenses_for_if'] ?? 15} expenses)',
            style: const TextStyle(fontSize: 12, height: 1.35),
          ),
          const SizedBox(height: 4),
          Text(
            'Categoriser: ${cat['model_type'] ?? 'Unavailable'} • Corpus: ${cat['training_corpus_size'] ?? '—'} unique narrations • 5-Fold CV F1: ${cat['cv_5fold_mean_f1'] ?? '—'} • Holdout Acc: ${cat['holdout_accuracy'] ?? '—'}',
            style: const TextStyle(fontSize: 12, height: 1.35),
          ),
          if (cat['corpus_note'] != null) ...[
            const SizedBox(height: 4),
            Text(
              cat['corpus_note'].toString(),
              style: const TextStyle(fontSize: 11, color: AppColors.mutedLight),
            ),
          ],
        ],
      ),
    );
  }
}

class FinancialHealthScreen extends StatefulWidget {
  const FinancialHealthScreen({super.key});

  @override
  State<FinancialHealthScreen> createState() => _FinancialHealthScreenState();
}

class _FinancialHealthScreenState extends State<FinancialHealthScreen> {
  Map<String, dynamic>? _data;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.get(
        '/financial-health',
      );
      if (mounted) {
        setState(() {
          _data = Map<String, dynamic>.from(res as Map);
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _data;
    final factors = List<Map<String, dynamic>>.from(
      ((d?['factors'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    return Scaffold(
      appBar: AppBar(title: const Text('Financial Health')),
      body: _loading
          ? const LoadingSkeletonList()
          : _error != null
          ? ErrorBannerView(message: _error!, onRetry: _load)
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      children: [
                        Text(
                          d?['score'] != null ? '${d!['score']}/100' : '—',
                          style: const TextStyle(
                            fontSize: 44,
                            fontWeight: FontWeight.w900,
                            color: AppColors.primary,
                          ),
                        ),
                        Text(
                          d?['rating']?.toString() ?? 'Insufficient data',
                          style: Theme.of(context).textTheme.titleMedium
                              ?.copyWith(fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(height: 12),
                        Wrap(
                          spacing: 12,
                          runSpacing: 8,
                          alignment: WrapAlignment.center,
                          children: [
                            StatusPill(
                              label:
                                  'Savings: ${d?['savings_ratio_pct'] ?? '—'}%',
                              color: AppColors.income,
                            ),
                            StatusPill(
                              label: 'DTI: ${d?['debt_to_income_pct'] ?? '—'}%',
                              color: AppColors.warning,
                            ),
                            StatusPill(
                              label:
                                  'Runway: ${d?['emergency_fund_months'] ?? '—'} mo',
                              color: AppColors.info,
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                if (factors.isNotEmpty) ...[
                  SectionHeader(title: 'Factor Breakdown'),
                  ...factors.map((f) {
                    final sc = ((f['score'] as num?) ?? 0).toDouble();
                    final mx = ((f['max_score'] as num?) ?? 1).toDouble();
                    return Card(
                      margin: const EdgeInsets.only(bottom: 10),
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                Text(
                                  f['name'].toString(),
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                Text(
                                  '$sc / $mx',
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.primary,
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 6),
                            LinearProgressIndicator(
                              value: (sc / mx).clamp(0, 1),
                              minHeight: 7,
                              borderRadius: BorderRadius.circular(8),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              f['explanation'].toString(),
                              style: const TextStyle(
                                fontSize: 12.5,
                                color: AppColors.mutedLight,
                              ),
                            ),
                          ],
                        ),
                      ),
                    );
                  }),
                ],
                if (d?['disclaimer'] != null)
                  DisclaimerChip(text: d!['disclaimer'].toString()),
              ],
            ),
    );
  }
}
