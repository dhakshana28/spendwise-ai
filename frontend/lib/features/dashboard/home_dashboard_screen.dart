import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../core/utils/user_data_cache.dart';
import '../../l10n/app_strings.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';
import '../analytics/analytics_screens.dart';
import '../intelligent/intelligent_screens.dart';
import '../planner/smart_purchase_planner_screen.dart';
import '../profile/profile_screens.dart';
import '../transactions/transactions_screen.dart';

class HomeDashboardScreen extends StatefulWidget {
  const HomeDashboardScreen({super.key, required this.onNavigateTab});

  final ValueChanged<int> onNavigateTab;

  @override
  State<HomeDashboardScreen> createState() => _HomeDashboardScreenState();
}

class _HomeDashboardScreenState extends State<HomeDashboardScreen> {
  AuthController? _auth;
  Map<String, dynamic>? _data;
  bool _loading = true;
  bool _refreshing = false;
  String? _error;
  String? _lastUid;
  int _lastTick = -1;
  bool _hideBalances = false;

  static const String _hideBalKey = 'sw_hide_balances';

  @override
  void initState() {
    super.initState();
    _loadPrivacyPref();
  }

  Future<void> _loadPrivacyPref() async {
    final sp = await SharedPreferences.getInstance();
    if (mounted) {
      setState(() => _hideBalances = sp.getBool(_hideBalKey) ?? false);
    }
  }

  Future<void> _toggleBalanceVisibility() async {
    final next = !_hideBalances;
    setState(() => _hideBalances = next);
    final sp = await SharedPreferences.getInstance();
    await sp.setBool(_hideBalKey, next);
  }

  String _mask(String formatted) => _hideBalances ? '••••••' : formatted;

  String _greeting() {
    final h = DateTime.now().hour;
    if (h < 12) return 'Good morning';
    if (h < 17) return 'Good afternoon';
    return 'Good evening';
  }

  String _firstName(String? displayName, String? email) {
    final clean = (displayName ?? '').trim();
    if (clean.isNotEmpty) return clean.split(RegExp(r'\s+')).first;
    final e = (email ?? '').trim();
    if (e.contains('@')) return e.split('@').first;
    return 'there';
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final nextAuth = context.read<AuthController>();
    if (!identical(_auth, nextAuth)) {
      _auth?.removeListener(_onAuthChanged);
      _auth = nextAuth;
      _auth!.addListener(_onAuthChanged);
      _syncFromAuth(fromInit: true);
    }
  }

  @override
  void dispose() {
    _auth?.removeListener(_onAuthChanged);
    super.dispose();
  }

  void _onAuthChanged() {
    if (!mounted) return;
    _syncFromAuth(fromInit: false);
  }

  void _syncFromAuth({required bool fromInit}) {
    final auth = _auth;
    if (auth == null) return;
    final uid = auth.userId;
    final tick = auth.refreshTick;
    if (uid != _lastUid) {
      _lastUid = uid;
      _lastTick = tick;
      final mem = UserDataCache.getMemory(uid, 'dashboard');
      if (fromInit) {
        _data = mem;
        _loading = mem == null;
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted && _lastUid == uid) _hydrateAndRefresh(uid);
        });
      } else {
        setState(() {
          _data = mem;
          _loading = mem == null;
          _error = null;
        });
        _hydrateAndRefresh(uid);
      }
    } else if (tick != _lastTick) {
      _lastTick = tick;
      _load(uid);
    }
  }

  Future<void> _hydrateAndRefresh(String? uid) async {
    if (_data == null && uid != null) {
      final cached = await UserDataCache.get(uid, 'dashboard');
      if (cached != null && mounted && _lastUid == uid) {
        setState(() {
          _data = cached;
          _loading = false;
        });
      }
    }
    await _load(uid);
  }

  Future<void> _load([String? targetUid]) async {
    if (!mounted) return;
    final auth = _auth ?? context.read<AuthController>();
    final uid = targetUid ?? auth.userId;
    if (uid == null || uid.isEmpty) return;
    setState(() {
      _loading = _data == null;
      _refreshing = _data != null;
      _error = null;
    });
    try {
      final res = await auth.api.get('/dashboard');
      final fresh = Map<String, dynamic>.from(res as Map);
      await UserDataCache.put(uid, 'dashboard', fresh);
      if (mounted && _lastUid == uid) {
        setState(() {
          _data = fresh;
          _loading = false;
          _refreshing = false;
        });
      }
    } catch (e) {
      if (mounted && _lastUid == uid) {
        setState(() {
          // Keep cached data visible if background refresh fails temporarily.
          _error = _data == null ? e.toString() : null;
          _loading = false;
          _refreshing = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final (
      displayName,
      email,
      pendingSync,
      syncErr,
    ) = context.select<AuthController, (String?, String?, bool, String?)>(
      (a) => (a.displayName, a.email, a.pendingProfileSync, a.profileSyncError),
    );
    final firstName = _firstName(displayName, email);
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${_greeting()}, $firstName', overflow: TextOverflow.ellipsis),
            Text(
              'SpendWise AI Overview',
              style: Theme.of(
                context,
              ).textTheme.bodySmall?.copyWith(color: muted),
            ),
          ],
        ),
        bottom: _refreshing
            ? const PreferredSize(
                preferredSize: Size.fromHeight(2),
                child: LinearProgressIndicator(minHeight: 2),
              )
            : null,
        actions: [
          IconButton(
            tooltip: _hideBalances ? 'Show balances' : 'Hide balances',
            icon: Icon(
              _hideBalances
                  ? Icons.visibility_off_outlined
                  : Icons.visibility_outlined,
            ),
            onPressed: _toggleBalanceVisibility,
          ),
          IconButton(
            tooltip: 'Notifications',
            icon: const Icon(Icons.notifications_outlined),
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => const NotificationsScreen()),
            ),
          ),
          IconButton(
            tooltip: 'Refresh',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: () => _load(),
          ),
        ],
      ),
      body: Column(
        children: [
          if (pendingSync && syncErr != null)
            Material(
              color: AppColors.warning.withValues(alpha: 0.12),
              child: ListTile(
                dense: true,
                leading: const Icon(
                  Icons.cloud_sync_outlined,
                  color: AppColors.warning,
                  size: 20,
                ),
                title: const Text(
                  'Profile sync pending (cloud server was unavailable).',
                  style: TextStyle(fontSize: 12.5),
                ),
                trailing: TextButton(
                  onPressed: () =>
                      context.read<AuthController>().retryProfileSync(),
                  child: const Text('Retry'),
                ),
              ),
            ),
          Expanded(child: _buildBody()),
        ],
      ),
    );
  }

  Widget _buildBody() {
    if (_loading) return const LoadingSkeletonList(count: 5);
    if (_error != null) {
      return ErrorBannerView(message: _error!, onRetry: () => _load());
    }
    final data = _data;
    if (data == null) {
      return const EmptyStateView(
        icon: Icons.dashboard_outlined,
        title: 'No data yet',
        message: 'Pull down to refresh.',
      );
    }

    final snap = Map<String, dynamic>.from(data['snapshot'] as Map? ?? {});
    final health = Map<String, dynamic>.from(
      data['financial_health'] as Map? ?? {},
    );
    final spending = Map<String, dynamic>.from(
      data['spending_summary'] as Map? ?? {},
    );
    final recent = List<Map<String, dynamic>>.from(
      (data['recent_transactions'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final insights = List<String>.from(
      (data['insights'] as List? ?? []).map((e) => e.toString()),
    );
    final trends = List<Map<String, dynamic>>.from(
      (spending['monthly_trends'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final categories = List<Map<String, dynamic>>.from(
      (spending['category_breakdown'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final expGrowth = (spending['expense_growth_pct'] as num?)?.toDouble();
    final hasAnyAccounts = snap['has_accounts'] == true;
    final monthlyIncome = ((snap['monthly_income'] as num?) ?? 0).toDouble();
    final monthlyExpenses = ((snap['monthly_expenses'] as num?) ?? 0)
        .toDouble();
    final showChecklist =
        !hasAnyAccounts || monthlyIncome <= 0 || monthlyExpenses <= 0;
    final lang = context.select<ExperienceController, String>(
      (e) => e.languageCode,
    );
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;
    final scoreNum = (health['score'] as num?)?.toDouble();
    final scoreColor = scoreNum == null
        ? muted
        : (scoreNum >= 75
              ? AppColors.income
              : (scoreNum >= 50 ? AppColors.warning : AppColors.expense));

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // Hero Net Worth Card
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              gradient: const LinearGradient(
                colors: [AppColors.primary, AppColors.secondary],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              borderRadius: BorderRadius.circular(20),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'TOTAL NET WORTH',
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                          letterSpacing: 1.1,
                          color: Colors.white.withValues(alpha: 0.78),
                        ),
                      ),
                    ),
                    InkWell(
                      onTap: _toggleBalanceVisibility,
                      borderRadius: BorderRadius.circular(16),
                      child: Padding(
                        padding: const EdgeInsets.all(4),
                        child: Icon(
                          _hideBalances
                              ? Icons.visibility_off_outlined
                              : Icons.visibility_outlined,
                          size: 18,
                          color: Colors.white.withValues(alpha: 0.85),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                FittedBox(
                  fit: BoxFit.scaleDown,
                  alignment: Alignment.centerLeft,
                  child: Text(
                    _mask(AppFormatters.inr(snap['net_worth'] as num?)),
                    style: const TextStyle(
                      fontSize: 32,
                      fontWeight: FontWeight.w800,
                      color: Colors.white,
                      letterSpacing: -0.6,
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                Row(
                  children: [
                    _heroStat(
                      'Liquid Funds',
                      _mask(
                        AppFormatters.compactInr(snap['liquid_funds'] as num?),
                      ),
                    ),
                    _heroStat(
                      'Investments',
                      _mask(
                        AppFormatters.compactInr(
                          snap['total_investments'] as num?,
                        ),
                      ),
                    ),
                    _heroStat(
                      'Liabilities',
                      _mask(
                        AppFormatters.compactInr(
                          snap['total_liabilities'] as num?,
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),

          if (showChecklist) ...[
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(
                          Icons.checklist_rounded,
                          color: Theme.of(context).colorScheme.primary,
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            AppStrings.t(lang, 'setupChecklist'),
                            style: const TextStyle(
                              fontWeight: FontWeight.w700,
                              fontSize: 15,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      'SpendWise AI never shows fake balances. Complete these steps with your real details to unlock personalised insights:',
                      style: TextStyle(
                        fontSize: 12.5,
                        color: muted,
                        height: 1.35,
                      ),
                    ),
                    const SizedBox(height: 8),
                    _checkStep(
                      done: hasAnyAccounts,
                      title: 'Add a bank account or cash wallet',
                      onTap: () => widget.onNavigateTab(1),
                    ),
                    _checkStep(
                      done: monthlyIncome > 0,
                      title: 'Add your monthly income or financial profile',
                      onTap: () => Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => const FinancialProfileScreen(),
                        ),
                      ),
                    ),
                    _checkStep(
                      done: monthlyExpenses > 0,
                      title: 'Record your first expense',
                      onTap: () => Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => const TransactionsScreen(),
                        ),
                      ),
                    ),
                    _checkStep(
                      done: false,
                      title: 'Try the Smart Purchase & Wealth Planner',
                      isOptional: true,
                      onTap: () => Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => const SmartPurchasePlannerScreen(),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
          ],

          // Responsive Self-Sizing Cashflow Grid (NEVER bottom-overflows on any screen or font scale)
          MetricGrid(
            children: [
              MetricCard(
                title: AppStrings.t(lang, 'bankBalance'),
                value: _mask(
                  AppFormatters.compactInr(
                    snap['consolidated_bank_balance'] as num?,
                  ),
                ),
                subtitle: '${snap['account_count'] ?? 0} active account(s)',
                icon: Icons.account_balance_outlined,
                onTap: () => widget.onNavigateTab(1),
              ),
              MetricCard(
                title: AppStrings.t(lang, 'cashInHand'),
                value: _mask(
                  AppFormatters.compactInr(snap['cash_in_hand'] as num?),
                ),
                subtitle: '${snap['wallet_count'] ?? 0} cash wallet(s)',
                icon: Icons.wallet_outlined,
                color: AppColors.accent,
                onTap: () => widget.onNavigateTab(1),
              ),
              MetricCard(
                title: AppStrings.t(lang, 'monthlyIncome'),
                value: _mask(
                  AppFormatters.compactInr(snap['monthly_income'] as num?),
                ),
                subtitle: 'Month: ${snap['month'] ?? ''}',
                icon: Icons.trending_up_rounded,
                color: AppColors.income,
              ),
              MetricCard(
                title: AppStrings.t(lang, 'monthlyExpenses'),
                value: _mask(
                  AppFormatters.compactInr(snap['monthly_expenses'] as num?),
                ),
                subtitle:
                    '${AppStrings.t(lang, 'remainingIncome')}: ${_mask(AppFormatters.compactInr(snap['monthly_surplus'] as num?))}',
                icon: Icons.trending_down_rounded,
                color: AppColors.expense,
                trendLabel: expGrowth != null
                    ? '${expGrowth >= 0 ? '+' : ''}${expGrowth.toStringAsFixed(0)}%'
                    : null,
                trendColor: expGrowth != null
                    ? (expGrowth > 0 ? AppColors.expense : AppColors.income)
                    : null,
              ),
            ],
          ),
          const SizedBox(height: 16),

          // Quick Actions
          SectionHeader(title: 'Quick Actions'),
          const SizedBox(height: 8),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                _actionChip(
                  context,
                  Icons.add_circle_outline,
                  'Add Transaction',
                  () {
                    Navigator.push(
                      context,
                      MaterialPageRoute(
                        builder: (_) => const TransactionsScreen(),
                      ),
                    );
                  },
                ),
                _actionChip(
                  context,
                  Icons.swap_horiz_rounded,
                  'Accounts & Transfer',
                  () => widget.onNavigateTab(1),
                ),
                _actionChip(
                  context,
                  Icons.account_balance_wallet_outlined,
                  'Safe-to-Spend',
                  () {
                    Navigator.push(
                      context,
                      MaterialPageRoute(
                        builder: (_) => const SafeToSpendScreen(),
                      ),
                    );
                  },
                ),
                _actionChip(
                  context,
                  Icons.donut_small_outlined,
                  'Budget Plan',
                  () {
                    Navigator.push(
                      context,
                      MaterialPageRoute(
                        builder: (_) => const BudgetPlannerScreen(),
                      ),
                    );
                  },
                ),
                _actionChip(
                  context,
                  Icons.upload_file_outlined,
                  'Import Statement',
                  () {
                    Navigator.push(
                      context,
                      MaterialPageRoute(
                        builder: (_) => const StatementUploadScreen(),
                      ),
                    );
                  },
                ),
                _actionChip(context, Icons.pie_chart_outline, 'Analytics', () {
                  Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const SpendingAnalyticsScreen(),
                    ),
                  );
                }),
                _actionChip(context, Icons.auto_graph_rounded, 'Forecast', () {
                  Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const ExpenseForecastScreen(),
                    ),
                  );
                }),
                _actionChip(
                  context,
                  Icons.favorite_outline,
                  'Health Score',
                  () {
                    Navigator.push(
                      context,
                      MaterialPageRoute(
                        builder: (_) => const FinancialHealthScreen(),
                      ),
                    );
                  },
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),

          // Financial Health Score with Visual Progress Indicator
          Card(
            child: InkWell(
              borderRadius: BorderRadius.circular(16),
              onTap: () => Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => const FinancialHealthScreen(),
                ),
              ),
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        SizedBox(
                          width: 48,
                          height: 48,
                          child: Stack(
                            fit: StackFit.expand,
                            children: [
                              CircularProgressIndicator(
                                value: scoreNum != null
                                    ? (scoreNum / 100.0).clamp(0.0, 1.0)
                                    : 0.0,
                                strokeWidth: 5,
                                backgroundColor: scoreColor.withValues(
                                  alpha: 0.14,
                                ),
                                valueColor: AlwaysStoppedAnimation<Color>(
                                  scoreColor,
                                ),
                              ),
                              Center(
                                child: Text(
                                  scoreNum?.round().toString() ?? '—',
                                  style: TextStyle(
                                    fontWeight: FontWeight.w800,
                                    fontSize: 13.5,
                                    color: scoreColor,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 14),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                'Financial Health: ${health['rating'] ?? 'Insufficient data'}',
                                style: const TextStyle(
                                  fontWeight: FontWeight.w700,
                                  fontSize: 14.5,
                                ),
                              ),
                              const SizedBox(height: 3),
                              Text(
                                'Personal planning indicator (not an official credit score). Tap for breakdown.',
                                style: TextStyle(fontSize: 12, color: muted),
                              ),
                            ],
                          ),
                        ),
                        const Icon(Icons.chevron_right_rounded),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 16),

          // Interactive Spending Breakdown Donut Chart (when real category spending exists)
          if (categories.isNotEmpty) ...[
            SectionHeader(
              title: 'Spending Breakdown',
              actionLabel: 'Details',
              onAction: () => Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => const SpendingAnalyticsScreen(),
                ),
              ),
            ),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  children: [
                    SizedBox(
                      height: 160,
                      child: PieChart(
                        PieChartData(
                          sectionsSpace: 2,
                          centerSpaceRadius: 36,
                          sections: List.generate(
                            categories.length.clamp(0, 6),
                            (i) {
                              const palette = [
                                AppColors.primary,
                                AppColors.accent,
                                AppColors.info,
                                AppColors.warning,
                                AppColors.expense,
                                AppColors.mutedLight,
                              ];
                              final amt =
                                  ((categories[i]['amount'] as num?) ?? 0)
                                      .toDouble();
                              return PieChartSectionData(
                                value: amt > 0 ? amt : 0.01,
                                color: palette[i % palette.length],
                                radius: 34,
                                title: '',
                              );
                            },
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Wrap(
                      spacing: 12,
                      runSpacing: 6,
                      children: List.generate(categories.length.clamp(0, 6), (
                        i,
                      ) {
                        const palette = [
                          AppColors.primary,
                          AppColors.accent,
                          AppColors.info,
                          AppColors.warning,
                          AppColors.expense,
                          AppColors.mutedLight,
                        ];
                        final name =
                            categories[i]['category']?.toString() ?? 'Other';
                        final amt = _mask(
                          AppFormatters.compactInr(
                            categories[i]['amount'] as num?,
                          ),
                        );
                        return Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Container(
                              width: 9,
                              height: 9,
                              decoration: BoxDecoration(
                                color: palette[i % palette.length],
                                shape: BoxShape.circle,
                              ),
                            ),
                            const SizedBox(width: 5),
                            Text(
                              '$name: $amt',
                              style: const TextStyle(
                                fontSize: 11.5,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                        );
                      }),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 16),
          ],

          // Income vs Expense Bar Chart (only when real trend data exists)
          if (trends.isNotEmpty) ...[
            SectionHeader(
              title: 'Income vs Expenses',
              actionLabel: 'See all',
              onAction: () => Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => const SpendingAnalyticsScreen(),
                ),
              ),
            ),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: SizedBox(
                  height: 200,
                  child: BarChart(
                    BarChartData(
                      gridData: const FlGridData(
                        show: true,
                        drawVerticalLine: false,
                      ),
                      borderData: FlBorderData(show: false),
                      titlesData: FlTitlesData(
                        rightTitles: const AxisTitles(
                          sideTitles: SideTitles(showTitles: false),
                        ),
                        topTitles: const AxisTitles(
                          sideTitles: SideTitles(showTitles: false),
                        ),
                        leftTitles: AxisTitles(
                          sideTitles: SideTitles(
                            showTitles: true,
                            reservedSize: 48,
                            getTitlesWidget: (val, _) => Text(
                              AppFormatters.compactInr(val),
                              style: const TextStyle(fontSize: 10),
                            ),
                          ),
                        ),
                        bottomTitles: AxisTitles(
                          sideTitles: SideTitles(
                            showTitles: true,
                            getTitlesWidget: (idx, _) {
                              final i = idx.toInt();
                              if (i < 0 || i >= trends.length) {
                                return const SizedBox.shrink();
                              }
                              return Padding(
                                padding: const EdgeInsets.only(top: 6),
                                child: Text(
                                  AppFormatters.monthLabel(
                                    trends[i]['month'].toString(),
                                  ),
                                  style: const TextStyle(fontSize: 10),
                                ),
                              );
                            },
                          ),
                        ),
                      ),
                      barGroups: List.generate(trends.length, (i) {
                        final inc = ((trends[i]['income'] as num?) ?? 0)
                            .toDouble();
                        final exp = ((trends[i]['expenses'] as num?) ?? 0)
                            .toDouble();
                        return BarChartGroupData(
                          x: i,
                          barRods: [
                            BarChartRodData(
                              toY: inc,
                              color: AppColors.income,
                              width: 8,
                              borderRadius: BorderRadius.circular(4),
                            ),
                            BarChartRodData(
                              toY: exp,
                              color: AppColors.expense,
                              width: 8,
                              borderRadius: BorderRadius.circular(4),
                            ),
                          ],
                        );
                      }),
                    ),
                  ),
                ),
              ),
            ),
            const SizedBox(height: 16),
          ],

          // Insights
          if (insights.isNotEmpty) ...[
            SectionHeader(title: 'Personalised Insights'),
            const SizedBox(height: 6),
            ...insights.map(
              (msg) => Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: ListTile(
                  leading: const Icon(
                    Icons.lightbulb_outline_rounded,
                    color: AppColors.warning,
                  ),
                  title: Text(msg, style: const TextStyle(fontSize: 13.5)),
                ),
              ),
            ),
            const SizedBox(height: 12),
          ],

          // Recent Transactions
          SectionHeader(
            title: 'Recent Transactions',
            actionLabel: 'View all',
            onAction: () => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => const TransactionsScreen()),
            ),
          ),
          if (recent.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(20),
                child: Text(
                  'No transactions recorded yet. Add income, expenses, or import a bank statement.',
                  style: TextStyle(color: AppColors.mutedLight),
                ),
              ),
            )
          else
            ...recent.map((t) => TransactionTile(txn: t)),
          const SizedBox(height: 12),
          const DisclaimerChip(
            text:
                'Manually entered and imported balances are not live bank-verified balances. Projections are educational estimates.',
          ),
        ],
      ),
    );
  }

  Widget _heroStat(String label, String value) {
    return Expanded(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: 11,
              color: Colors.white.withValues(alpha: 0.72),
            ),
          ),
          const SizedBox(height: 2),
          FittedBox(
            fit: BoxFit.scaleDown,
            alignment: Alignment.centerLeft,
            child: Text(
              value,
              style: const TextStyle(
                fontSize: 14.5,
                fontWeight: FontWeight.w700,
                color: Colors.white,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _checkStep({
    required bool done,
    required String title,
    required VoidCallback onTap,
    bool isOptional = false,
  }) {
    final scheme = Theme.of(context).colorScheme;
    return InkWell(
      borderRadius: BorderRadius.circular(10),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 2),
        child: Row(
          children: [
            Icon(
              done
                  ? Icons.check_circle_rounded
                  : Icons.radio_button_unchecked_rounded,
              size: 20,
              color: done ? AppColors.income : scheme.primary,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Text(
                isOptional ? '$title (Optional)' : title,
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                  decoration: done ? TextDecoration.lineThrough : null,
                  color: done ? scheme.onSurfaceVariant : scheme.onSurface,
                ),
              ),
            ),
            Icon(
              Icons.chevron_right_rounded,
              size: 18,
              color: scheme.onSurfaceVariant,
            ),
          ],
        ),
      ),
    );
  }

  Widget _actionChip(
    BuildContext context,
    IconData icon,
    String label,
    VoidCallback onTap,
  ) {
    return Padding(
      padding: const EdgeInsets.only(right: 8),
      child: ActionChip(
        avatar: Icon(
          icon,
          size: 17,
          color: Theme.of(context).colorScheme.primary,
        ),
        label: Text(
          label,
          style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 12.5),
        ),
        onPressed: onTap,
      ),
    );
  }
}
