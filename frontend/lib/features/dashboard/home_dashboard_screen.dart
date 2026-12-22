import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../core/utils/user_data_cache.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';
import '../analytics/analytics_screens.dart';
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
    final (email, pendingSync, syncErr) = context.select<AuthController, (String?, bool, String?)>(
      (a) => (a.email, a.pendingProfileSync, a.profileSyncError),
    );
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('SpendWise AI'),
            Text(
              email ?? 'Personal Finance Overview',
              style: Theme.of(context).textTheme.bodySmall?.copyWith(color: AppColors.mutedLight),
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
                leading: const Icon(Icons.cloud_sync_outlined, color: AppColors.warning, size: 20),
                title: const Text('Profile sync pending (cloud server was unavailable).', style: TextStyle(fontSize: 12.5)),
                trailing: TextButton(
                  onPressed: () => context.read<AuthController>().retryProfileSync(),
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
    if (_error != null) return ErrorBannerView(message: _error!, onRetry: () => _load());
    final data = _data;
    if (data == null) return const EmptyStateView(icon: Icons.dashboard_outlined, title: 'No data yet', message: 'Pull down to refresh.');

    final snap = Map<String, dynamic>.from(data['snapshot'] as Map? ?? {});
    final health = Map<String, dynamic>.from(data['financial_health'] as Map? ?? {});
    final spending = Map<String, dynamic>.from(data['spending_summary'] as Map? ?? {});
    final recent = List<Map<String, dynamic>>.from(
      (data['recent_transactions'] as List? ?? []).map((e) => Map<String, dynamic>.from(e as Map)),
    );
    final insights = List<String>.from((data['insights'] as List? ?? []).map((e) => e.toString()));
    final trends = List<Map<String, dynamic>>.from(
      (spending['monthly_trends'] as List? ?? []).map((e) => Map<String, dynamic>.from(e as Map)),
    );
    final hasAnyAccounts = snap['has_accounts'] == true;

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
                Text(
                  'NET WORTH',
                  style: TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 1.1,
                    color: Colors.white.withValues(alpha: 0.78),
                  ),
                ),
                const SizedBox(height: 6),
                FittedBox(
                  fit: BoxFit.scaleDown,
                  alignment: Alignment.centerLeft,
                  child: Text(
                    AppFormatters.inr(snap['net_worth'] as num?),
                    style: const TextStyle(fontSize: 32, fontWeight: FontWeight.w800, color: Colors.white, letterSpacing: -0.6),
                  ),
                ),
                const SizedBox(height: 16),
                Row(
                  children: [
                    _heroStat('Liquid Funds', AppFormatters.compactInr(snap['liquid_funds'] as num?)),
                    _heroStat('Investments', AppFormatters.compactInr(snap['total_investments'] as num?)),
                    _heroStat('Liabilities', AppFormatters.compactInr(snap['total_liabilities'] as num?)),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),

          if (!hasAnyAccounts) ...[
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Row(
                      children: [
                        Icon(Icons.rocket_launch_outlined, color: AppColors.primary),
                        SizedBox(width: 8),
                        Text('Get Started with Real Data', style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
                      ],
                    ),
                    const SizedBox(height: 6),
                    const Text(
                      'No accounts or transactions are recorded yet. SpendWise AI never shows fabricated balances. Add your bank accounts and cash wallet to unlock analytics, forecasts, and optimisation.',
                      style: TextStyle(fontSize: 13, color: AppColors.mutedLight, height: 1.4),
                    ),
                    const SizedBox(height: 12),
                    FilledButton(
                      onPressed: () => widget.onNavigateTab(1),
                      child: const Text('Add Bank Account or Cash Wallet'),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
          ],

          // Cashflow Grid
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 10,
            crossAxisSpacing: 10,
            childAspectRatio: 1.45,
            children: [
              MetricCard(
                title: 'Bank Balance',
                value: AppFormatters.compactInr(snap['consolidated_bank_balance'] as num?),
                subtitle: '${snap['account_count'] ?? 0} active account(s)',
                icon: Icons.account_balance_outlined,
                onTap: () => widget.onNavigateTab(1),
              ),
              MetricCard(
                title: 'Cash in Hand',
                value: AppFormatters.compactInr(snap['cash_in_hand'] as num?),
                subtitle: '${snap['wallet_count'] ?? 0} cash wallet(s)',
                icon: Icons.wallet_outlined,
                color: AppColors.accent,
                onTap: () => widget.onNavigateTab(1),
              ),
              MetricCard(
                title: 'Monthly Income',
                value: AppFormatters.compactInr(snap['monthly_income'] as num?),
                subtitle: 'Month: ${snap['month'] ?? ''}',
                icon: Icons.trending_up_rounded,
                color: AppColors.income,
              ),
              MetricCard(
                title: 'Monthly Expenses',
                value: AppFormatters.compactInr(snap['monthly_expenses'] as num?),
                subtitle: 'Surplus: ${AppFormatters.compactInr(snap['monthly_surplus'] as num?)}',
                icon: Icons.trending_down_rounded,
                color: AppColors.expense,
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
                _actionChip(context, Icons.add_circle_outline, 'Add Transaction', () {
                  Navigator.push(context, MaterialPageRoute(builder: (_) => const TransactionsScreen()));
                }),
                _actionChip(context, Icons.upload_file_outlined, 'Import Statement', () {
                  Navigator.push(context, MaterialPageRoute(builder: (_) => const StatementUploadScreen()));
                }),
                _actionChip(context, Icons.pie_chart_outline, 'Analytics', () {
                  Navigator.push(context, MaterialPageRoute(builder: (_) => const SpendingAnalyticsScreen()));
                }),
                _actionChip(context, Icons.auto_graph_rounded, 'Forecast', () {
                  Navigator.push(context, MaterialPageRoute(builder: (_) => const ExpenseForecastScreen()));
                }),
                _actionChip(context, Icons.favorite_outline, 'Health Score', () {
                  Navigator.push(context, MaterialPageRoute(builder: (_) => const FinancialHealthScreen()));
                }),
              ],
            ),
          ),
          const SizedBox(height: 16),

          // Financial Health Card
          Card(
            child: ListTile(
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const FinancialHealthScreen())),
              leading: CircleAvatar(
                backgroundColor: AppColors.primary.withValues(alpha: 0.12),
                child: Text(
                  health['score']?.toString() ?? '—',
                  style: const TextStyle(fontWeight: FontWeight.w800, color: AppColors.primary),
                ),
              ),
              title: Text(
                'Financial Health: ${health['rating'] ?? 'Insufficient data'}',
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: const Text(
                'Personal planning indicator (not an official credit score). Tap for breakdown.',
                style: TextStyle(fontSize: 12),
              ),
              trailing: const Icon(Icons.chevron_right_rounded),
            ),
          ),
          const SizedBox(height: 16),

          // Income vs Expense Bar Chart (only when real trend data exists)
          if (trends.isNotEmpty) ...[
            SectionHeader(
              title: 'Income vs Expenses',
              actionLabel: 'See all',
              onAction: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const SpendingAnalyticsScreen())),
            ),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: SizedBox(
                  height: 200,
                  child: BarChart(
                    BarChartData(
                      gridData: const FlGridData(show: true, drawVerticalLine: false),
                      borderData: FlBorderData(show: false),
                      titlesData: FlTitlesData(
                        rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
                        topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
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
                              if (i < 0 || i >= trends.length) return const SizedBox.shrink();
                              return Padding(
                                padding: const EdgeInsets.only(top: 6),
                                child: Text(
                                  AppFormatters.monthLabel(trends[i]['month'].toString()),
                                  style: const TextStyle(fontSize: 10),
                                ),
                              );
                            },
                          ),
                        ),
                      ),
                      barGroups: List.generate(trends.length, (i) {
                        final inc = ((trends[i]['income'] as num?) ?? 0).toDouble();
                        final exp = ((trends[i]['expenses'] as num?) ?? 0).toDouble();
                        return BarChartGroupData(
                          x: i,
                          barRods: [
                            BarChartRodData(toY: inc, color: AppColors.income, width: 8, borderRadius: BorderRadius.circular(4)),
                            BarChartRodData(toY: exp, color: AppColors.expense, width: 8, borderRadius: BorderRadius.circular(4)),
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
                  leading: const Icon(Icons.lightbulb_outline_rounded, color: AppColors.warning),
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
            onAction: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const TransactionsScreen())),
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
            text: 'Manually entered and imported balances are not live bank-verified balances. Projections are educational estimates.',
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
          Text(label, style: TextStyle(fontSize: 11, color: Colors.white.withValues(alpha: 0.72))),
          const SizedBox(height: 2),
          Text(value, style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700, color: Colors.white)),
        ],
      ),
    );
  }

  Widget _actionChip(BuildContext context, IconData icon, String label, VoidCallback onTap) {
    return Padding(
      padding: const EdgeInsets.only(right: 8),
      child: ActionChip(
        avatar: Icon(icon, size: 17, color: AppColors.primary),
        label: Text(label, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 12.5)),
        onPressed: onTap,
      ),
    );
  }
}
