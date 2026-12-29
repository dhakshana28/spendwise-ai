import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../core/utils/user_data_cache.dart';
import '../../core/validators/validators.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';
import '../planner/integrated_tools_sheets.dart';
import '../intelligent/intelligent_screens.dart';
import '../transactions/transactions_screen.dart';

class AccountsHubScreen extends StatefulWidget {
  const AccountsHubScreen({super.key});

  @override
  State<AccountsHubScreen> createState() => _AccountsHubScreenState();
}

class _AccountsHubScreenState extends State<AccountsHubScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabs = TabController(length: 3, vsync: this);
  AuthController? _auth;
  List<Map<String, dynamic>> _accounts = [];
  List<Map<String, dynamic>> _assets = [];
  List<Map<String, dynamic>> _liabilities = [];
  bool _loading = true;
  bool _refreshing = false;
  bool _hasCache = false;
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
      final mem = UserDataCache.getMemory(uid, 'accounts_overview');
      void applyState() {
        if (mem != null) {
          _applyOverview(mem);
          _hasCache = true;
          _loading = false;
        } else {
          _accounts = [];
          _assets = [];
          _liabilities = [];
          _hasCache = false;
          _loading = true;
        }
        _error = null;
      }

      if (fromInit) {
        applyState();
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted && _lastUid == uid) _hydrateAndRefresh(uid);
        });
      } else {
        setState(applyState);
        _hydrateAndRefresh(uid);
      }
    } else if (tick != _lastTick) {
      _lastTick = tick;
      _load(uid);
    }
  }

  void _applyOverview(Map<String, dynamic> overview) {
    _accounts = List<Map<String, dynamic>>.from(
      (overview['accounts'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    _assets = List<Map<String, dynamic>>.from(
      (overview['assets'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    _liabilities = List<Map<String, dynamic>>.from(
      (overview['liabilities'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
  }

  Future<void> _hydrateAndRefresh(String? uid) async {
    if (!_hasCache && uid != null) {
      final cached = await UserDataCache.get(uid, 'accounts_overview');
      if (cached != null && mounted && _lastUid == uid) {
        setState(() {
          _applyOverview(cached);
          _hasCache = true;
          _loading = false;
        });
      }
    }
    await _load(uid);
  }

  @override
  void dispose() {
    _auth?.removeListener(_onAuthChanged);
    _tabs.dispose();
    super.dispose();
  }

  Future<void> _load([String? targetUid]) async {
    if (!mounted) return;
    final auth = _auth ?? context.read<AuthController>();
    final uid = targetUid ?? auth.userId;
    if (uid == null || uid.isEmpty) return;
    setState(() {
      _loading = !_hasCache;
      _refreshing = _hasCache;
      _error = null;
    });
    try {
      // Single consolidated round trip instead of 3 separate HTTP calls.
      final res = await auth.api.get('/accounts/overview');
      final fresh = Map<String, dynamic>.from(res as Map);
      await UserDataCache.put(uid, 'accounts_overview', fresh);
      if (mounted && _lastUid == uid) {
        setState(() {
          _applyOverview(fresh);
          _hasCache = true;
          _loading = false;
          _refreshing = false;
        });
      }
    } catch (e) {
      if (mounted && _lastUid == uid) {
        setState(() {
          _error = _hasCache ? null : e.toString();
          _loading = false;
          _refreshing = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Accounts & Net Worth'),
        actions: [
          IconButton(
            tooltip: 'Internal Transfer',
            icon: const Icon(Icons.swap_horiz_rounded),
            onPressed: _accounts.length < 2
                ? null
                : () async {
                    final ok = await Navigator.push<bool>(
                      context,
                      MaterialPageRoute(
                        builder: (_) => TransferScreen(accounts: _accounts),
                      ),
                    );
                    if (ok == true) _load();
                  },
          ),
          IconButton(
            tooltip: 'Transactions',
            icon: const Icon(Icons.receipt_long_outlined),
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => const TransactionsScreen()),
            ),
          ),
        ],
        bottom: PreferredSize(
          preferredSize: Size.fromHeight(_refreshing ? 50 : 48),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (_refreshing) const LinearProgressIndicator(minHeight: 2),
              TabBar(
                controller: _tabs,
                tabs: const [
                  Tab(text: 'Accounts & Cash'),
                  Tab(text: 'Assets'),
                  Tab(text: 'Liabilities'),
                ],
              ),
            ],
          ),
        ),
      ),
      body: _loading
          ? const LoadingSkeletonList()
          : _error != null
          ? ErrorBannerView(message: _error!, onRetry: () => _load())
          : TabBarView(
              controller: _tabs,
              children: [
                _buildAccountsTab(),
                _buildAssetsTab(),
                _buildLiabilitiesTab(),
              ],
            ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _onFabPressed(),
        icon: const Icon(Icons.add),
        label: const Text('Add'),
      ),
    );
  }

  Future<void> _onFabPressed() async {
    final idx = _tabs.index;
    bool? changed;
    if (idx == 0) {
      changed = await showModalBottomSheet<bool>(
        context: context,
        isScrollControlled: true,
        builder: (_) => const _AddAccountSheet(),
      );
    } else if (idx == 1) {
      changed = await showModalBottomSheet<bool>(
        context: context,
        isScrollControlled: true,
        builder: (_) => const _AddAssetSheet(),
      );
    } else {
      changed = await showModalBottomSheet<bool>(
        context: context,
        isScrollControlled: true,
        builder: (_) => const _AddLiabilitySheet(),
      );
    }
    if (changed == true && mounted) {
      context.read<AuthController>().triggerRefresh();
      _load();
    }
  }

  Widget _buildAccountsTab() {
    if (_accounts.isEmpty) {
      return EmptyStateView(
        icon: Icons.account_balance_outlined,
        title: 'No Accounts or Cash Wallets',
        message:
            'Add your savings accounts, salary accounts, or physical cash wallets to track consolidated balances accurately.',
        actionLabel: 'Add First Account',
        onAction: _onFabPressed,
      );
    }
    final banks = _accounts.where((a) => a['is_wallet'] != true).toList();
    final wallets = _accounts.where((a) => a['is_wallet'] == true).toList();
    final totalBank = banks.fold<double>(
      0,
      (s, a) => s + ((a['current_balance'] as num?) ?? 0).toDouble(),
    );
    final totalCash = wallets.fold<double>(
      0,
      (s, a) => s + ((a['current_balance'] as num?) ?? 0).toDouble(),
    );
    final totalAvailable = totalBank + totalCash;
    final totalAssetsOnly = _assets.fold<double>(
      0,
      (s, a) => s + ((a['current_value'] as num?) ?? 0).toDouble(),
    );
    final totalLiabilities = _liabilities.fold<double>(
      0,
      (s, l) => s + ((l['outstanding_balance'] as num?) ?? 0).toDouble(),
    );
    final netWorth = totalAvailable + totalAssetsOnly - totalLiabilities;

    Widget accountCard(Map<String, dynamic> acc) {
      final isWallet = acc['is_wallet'] == true;
      final accent = isWallet ? AppColors.accent : AppColors.primary;
      return Card(
        margin: const EdgeInsets.only(bottom: 10),
        child: ListTile(
          onTap: () async {
            final changed = await Navigator.push<bool>(
              context,
              MaterialPageRoute(
                builder: (_) => AccountDetailsScreen(account: acc),
              ),
            );
            if (changed == true) _load();
          },
          leading: CircleAvatar(
            backgroundColor: accent.withValues(alpha: 0.14),
            child: Icon(
              isWallet ? Icons.wallet_rounded : Icons.account_balance_rounded,
              color: accent,
            ),
          ),
          title: Row(
            children: [
              Expanded(
                child: Text(
                  acc['nickname'].toString(),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
              ),
              if (acc['is_primary'] == true) ...[
                const SizedBox(width: 6),
                const StatusPill(label: 'Primary', color: AppColors.primary),
              ],
            ],
          ),
          subtitle: Text(
            '${acc['bank_name']} • ${acc['account_type']}${acc['masked_account_number'] != null ? ' • ${acc['masked_account_number']}' : ''}',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 12),
          ),
          trailing: FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              AppFormatters.inr(
                acc['current_balance'] as num?,
                decimals: false,
              ),
              style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15),
            ),
          ),
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Container(
            padding: const EdgeInsets.all(18),
            decoration: BoxDecoration(
              gradient: const LinearGradient(
                colors: [AppColors.primary, AppColors.secondary],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              borderRadius: BorderRadius.circular(18),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'CONSOLIDATED AVAILABLE BALANCE',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 1.0,
                    color: Colors.white.withValues(alpha: 0.78),
                  ),
                ),
                const SizedBox(height: 6),
                FittedBox(
                  fit: BoxFit.scaleDown,
                  alignment: Alignment.centerLeft,
                  child: Text(
                    AppFormatters.inr(totalAvailable),
                    style: const TextStyle(
                      fontSize: 28,
                      fontWeight: FontWeight.w800,
                      color: Colors.white,
                    ),
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  'Net Worth (incl. assets & liabilities): ${AppFormatters.compactInr(netWorth)}',
                  style: TextStyle(
                    fontSize: 12.5,
                    color: Colors.white.withValues(alpha: 0.85),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          MetricGrid(
            children: [
              MetricCard(
                title: 'Consolidated Bank',
                value: AppFormatters.compactInr(totalBank),
                subtitle: '${banks.length} bank account(s)',
                icon: Icons.account_balance_outlined,
              ),
              MetricCard(
                title: 'Cash Wallets',
                value: AppFormatters.compactInr(totalCash),
                subtitle: '${wallets.length} cash wallet(s)',
                icon: Icons.payments_outlined,
                color: AppColors.accent,
              ),
            ],
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 10,
            runSpacing: 8,
            children: [
              FilledButton.icon(
                style: FilledButton.styleFrom(minimumSize: const Size(140, 44)),
                onPressed: _onFabPressed,
                icon: const Icon(Icons.add_rounded, size: 18),
                label: const Text('Add Account'),
              ),
              if (_accounts.length >= 2)
                OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(140, 44),
                  ),
                  onPressed: () async {
                    final ok = await Navigator.push<bool>(
                      context,
                      MaterialPageRoute(
                        builder: (_) => TransferScreen(accounts: _accounts),
                      ),
                    );
                    if (ok == true) _load();
                  },
                  icon: const Icon(Icons.swap_horiz_rounded, size: 18),
                  label: const Text('Transfer'),
                ),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(140, 44),
                ),
                onPressed: () =>
                    showAutoSweepSheet(context, bankAccounts: banks),
                icon: const Icon(Icons.savings_outlined, size: 18),
                label: const Text('Auto-Sweep'),
              ),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(140, 44),
                ),
                onPressed: () => showDicgcExposureSheet(context),
                icon: const Icon(Icons.verified_user_outlined, size: 18),
                label: const Text('DICGC Cover'),
              ),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(140, 44),
                ),
                onPressed: () => Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (_) => const PortfolioRiskScreen(),
                  ),
                ),
                icon: const Icon(Icons.pie_chart_outline_rounded, size: 18),
                label: const Text('Portfolio Risk'),
              ),
            ],
          ),
          const SizedBox(height: 16),
          if (banks.isNotEmpty) ...[
            const SectionHeader(title: 'Bank Accounts'),
            const SizedBox(height: 6),
            ...banks.map(accountCard),
          ],
          if (wallets.isNotEmpty) ...[
            const SizedBox(height: 6),
            const SectionHeader(title: 'Cash-in-Hand Wallets'),
            const SizedBox(height: 6),
            ...wallets.map(accountCard),
          ],
          const SizedBox(height: 8),
          const DisclaimerChip(
            text:
                'Balances are manually recorded / imported ledger totals — never labelled as live bank-verified balances.',
          ),
        ],
      ),
    );
  }

  Widget _buildAssetsTab() {
    if (_assets.isEmpty) {
      return EmptyStateView(
        icon: Icons.savings_outlined,
        title: 'No Investments or Assets',
        message:
            'Record FDs, RDs, mutual funds, stocks, gold, PPF, or property separately from bank balances.',
        actionLabel: 'Add Asset',
        onAction: _onFabPressed,
      );
    }
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.builder(
        padding: const EdgeInsets.all(16),
        itemCount: _assets.length,
        itemBuilder: (_, i) {
          final a = _assets[i];
          final gain = ((a['gain_loss'] as num?) ?? 0).toDouble();
          return Card(
            margin: const EdgeInsets.only(bottom: 10),
            child: ListTile(
              title: Text(
                a['name'].toString(),
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: Text(
                '${a['category']} • ${a['is_liquid'] == true && a['has_lock_in'] != true ? 'Liquid' : 'Restricted'}',
                style: const TextStyle(fontSize: 12),
              ),
              trailing: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(
                    AppFormatters.inr(
                      a['current_value'] as num?,
                      decimals: false,
                    ),
                    style: const TextStyle(fontWeight: FontWeight.w800),
                  ),
                  Text(
                    '${gain >= 0 ? '+' : ''}${AppFormatters.compactInr(gain)}',
                    style: TextStyle(
                      fontSize: 11.5,
                      color: gain >= 0 ? AppColors.income : AppColors.expense,
                    ),
                  ),
                ],
              ),
              onTap: () async {
                final changed = await showModalBottomSheet<bool>(
                  context: context,
                  isScrollControlled: true,
                  builder: (_) => _AddAssetSheet(existing: a),
                );
                if (changed == true && mounted) {
                  context.read<AuthController>().triggerRefresh();
                  _load();
                }
              },
              onLongPress: () async {
                final ok = await confirmDestructiveAction(
                  context,
                  title: 'Delete Asset',
                  message: 'Remove "${a['name']}" from your portfolio?',
                );
                if (ok && mounted) {
                  await context.read<AuthController>().api.delete(
                    '/assets/${a['id']}',
                  );
                  if (mounted) {
                    context.read<AuthController>().triggerRefresh();
                    _load();
                  }
                }
              },
            ),
          );
        },
      ),
    );
  }

  Widget _buildLiabilitiesTab() {
    if (_liabilities.isEmpty) {
      return EmptyStateView(
        icon: Icons.credit_score_outlined,
        title: 'No Liabilities Recorded',
        message:
            'Track home loans, car loans, personal loans, education loans, and credit card balances.',
        actionLabel: 'Add Liability',
        onAction: _onFabPressed,
      );
    }
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView.builder(
        padding: const EdgeInsets.all(16),
        itemCount: _liabilities.length,
        itemBuilder: (_, i) {
          final l = _liabilities[i];
          return Card(
            margin: const EdgeInsets.only(bottom: 10),
            child: ListTile(
              leading: CircleAvatar(
                backgroundColor: AppColors.expense.withValues(alpha: 0.12),
                child: const Icon(
                  Icons.money_off_rounded,
                  color: AppColors.expense,
                ),
              ),
              title: Text(
                l['name'].toString(),
                style: const TextStyle(fontWeight: FontWeight.w700),
              ),
              subtitle: Text(
                '${l['category']} • ${l['annual_interest_rate']}% • EMI ${AppFormatters.compactInr(l['monthly_emi'] as num?)}/mo',
                style: const TextStyle(fontSize: 12),
              ),
              trailing: Text(
                AppFormatters.inr(
                  l['outstanding_balance'] as num?,
                  decimals: false,
                ),
                style: const TextStyle(
                  fontWeight: FontWeight.w800,
                  color: AppColors.expense,
                ),
              ),
              onTap: () async {
                final changed = await showModalBottomSheet<bool>(
                  context: context,
                  isScrollControlled: true,
                  builder: (_) => _AddLiabilitySheet(existing: l),
                );
                if (changed == true && mounted) {
                  context.read<AuthController>().triggerRefresh();
                  _load();
                }
              },
              onLongPress: () async {
                final ok = await confirmDestructiveAction(
                  context,
                  title: 'Delete Liability',
                  message: 'Remove "${l['name']}" from your liabilities?',
                );
                if (ok && mounted) {
                  await context.read<AuthController>().api.delete(
                    '/liabilities/${l['id']}',
                  );
                  if (mounted) {
                    context.read<AuthController>().triggerRefresh();
                    _load();
                  }
                }
              },
            ),
          );
        },
      ),
    );
  }
}

class AccountDetailsScreen extends StatefulWidget {
  const AccountDetailsScreen({super.key, required this.account});

  final Map<String, dynamic> account;

  @override
  State<AccountDetailsScreen> createState() => _AccountDetailsScreenState();
}

class _AccountDetailsScreenState extends State<AccountDetailsScreen> {
  late Map<String, dynamic> _acc = Map<String, dynamic>.from(widget.account);
  List<Map<String, dynamic>> _txns = [];
  Map<String, dynamic>? _ledgerCheck;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final api = context.read<AuthController>().api;
      final res = await Future.wait([
        api.get('/accounts/${_acc['id']}'),
        api.get(
          '/transactions',
          query: {'account_id': _acc['id'], 'page_size': 30},
        ),
        api.get('/accounts/${_acc['id']}/ledger-check'),
      ]);
      if (mounted) {
        setState(() {
          _acc = Map<String, dynamic>.from(res[0] as Map);
          _txns = List<Map<String, dynamic>>.from(
            ((res[1] as Map)['items'] as List).map(
              (e) => Map<String, dynamic>.from(e as Map),
            ),
          );
          _ledgerCheck = Map<String, dynamic>.from(res[2] as Map);
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _reconcileDialog() async {
    final ctrl = TextEditingController(
      text: _acc['current_balance'].toString(),
    );
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Reconcile Balance'),
        content: TextField(
          controller: ctrl,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(
            labelText: 'Actual Statement Balance (INR)',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(96, 40)),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Reconcile'),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted) {
      final val = double.tryParse(ctrl.text.trim());
      if (val != null) {
        await context.read<AuthController>().api.post(
          '/accounts/${_acc['id']}/reconcile',
          data: {'actual_balance': val},
        );
        if (mounted) {
          context.read<AuthController>().triggerRefresh();
          _load();
        }
      }
    }
  }

  Future<void> _editAccountDialog() async {
    final bankCtrl = TextEditingController(text: _acc['bank_name'].toString());
    final nickCtrl = TextEditingController(text: _acc['nickname'].toString());
    var includeInPlan = _acc['include_in_planning'] != false;
    var isPrimary = _acc['is_primary'] == true;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDlgState) => AlertDialog(
          title: const Text('Edit Account'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: bankCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Bank / Wallet Name',
                  ),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: nickCtrl,
                  decoration: const InputDecoration(labelText: 'Nickname'),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Include in planning'),
                  value: includeInPlan,
                  onChanged: (v) => setDlgState(() => includeInPlan = v),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Primary account'),
                  value: isPrimary,
                  onChanged: (v) => setDlgState(() => isPrimary = v),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              style: FilledButton.styleFrom(minimumSize: const Size(84, 40)),
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );
    if (ok == true && mounted) {
      await context.read<AuthController>().api.patch(
        '/accounts/${_acc['id']}',
        data: {
          'bank_name': bankCtrl.text.trim(),
          'nickname': nickCtrl.text.trim(),
          'include_in_planning': includeInPlan,
          'is_primary': isPrimary,
        },
      );
      if (mounted) {
        context.read<AuthController>().triggerRefresh();
        _load();
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final balanced = _ledgerCheck?['is_balanced'] == true;
    return Scaffold(
      appBar: AppBar(
        title: Text(_acc['nickname'].toString()),
        actions: [
          IconButton(
            tooltip: 'Edit Account',
            icon: const Icon(Icons.edit_outlined),
            onPressed: _editAccountDialog,
          ),
          IconButton(
            tooltip: 'Archive Account',
            icon: const Icon(Icons.archive_outlined),
            onPressed: () async {
              final auth = context.read<AuthController>();
              final nav = Navigator.of(context);
              final ok = await confirmDestructiveAction(
                context,
                title: 'Archive Account',
                message:
                    'Archive "${_acc['nickname']}"? It will be hidden from active totals.',
                confirmLabel: 'Archive',
              );
              if (ok && mounted) {
                await auth.api.delete('/accounts/${_acc['id']}');
                if (mounted) {
                  auth.triggerRefresh();
                  nav.pop(true);
                }
              }
            },
          ),
        ],
      ),
      body: _loading
          ? const LoadingSkeletonList()
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                MetricCard(
                  title: '${_acc['bank_name']} (${_acc['account_type']})',
                  value: AppFormatters.inr(_acc['current_balance'] as num?),
                  subtitle:
                      'Opening: ${AppFormatters.inr(_acc['opening_balance'] as num?)} • Manually recorded',
                  icon: Icons.account_balance_wallet_outlined,
                ),
                const SizedBox(height: 10),
                if (_ledgerCheck != null)
                  Card(
                    child: ListTile(
                      leading: Icon(
                        balanced
                            ? Icons.check_circle_outline
                            : Icons.warning_amber_rounded,
                        color: balanced ? AppColors.income : AppColors.warning,
                      ),
                      title: Text(
                        balanced ? 'Ledger Reconciled' : 'Discrepancy Detected',
                      ),
                      subtitle: Text(
                        'Computed: ${AppFormatters.inr(_ledgerCheck!['reconciled_ledger_balance'] as num?)}',
                      ),
                      trailing: TextButton(
                        onPressed: _reconcileDialog,
                        child: const Text('Reconcile'),
                      ),
                    ),
                  ),
                const SizedBox(height: 14),
                SectionHeader(title: 'Account Transactions'),
                if (_txns.isEmpty)
                  const Text(
                    'No transactions in this account yet.',
                    style: TextStyle(color: AppColors.mutedLight),
                  )
                else
                  ..._txns.map((t) => TransactionTile(txn: t)),
              ],
            ),
    );
  }
}

class TransferScreen extends StatefulWidget {
  const TransferScreen({super.key, required this.accounts});

  final List<Map<String, dynamic>> accounts;

  @override
  State<TransferScreen> createState() => _TransferScreenState();
}

class _TransferScreenState extends State<TransferScreen> {
  final _formKey = GlobalKey<FormState>();
  String? _fromId;
  String? _toId;
  final _amountCtrl = TextEditingController();
  final _descCtrl = TextEditingController(text: 'Internal transfer');
  final _refCtrl = TextEditingController();
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    if (widget.accounts.isNotEmpty) {
      _fromId = widget.accounts.first['id'].toString();
    }
    if (widget.accounts.length > 1) _toId = widget.accounts[1]['id'].toString();
  }

  @override
  void dispose() {
    _amountCtrl.dispose();
    _descCtrl.dispose();
    _refCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    if (_fromId == _toId) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Source and destination accounts must differ.'),
        ),
      );
      return;
    }
    setState(() => _saving = true);
    try {
      final api = context.read<AuthController>().api;
      await api.post(
        '/transfers',
        data: {
          'from_account_id': _fromId,
          'to_account_id': _toId,
          'amount': double.parse(_amountCtrl.text.trim().replaceAll(',', '')),
          'transfer_date': AppFormatters.todayIso(),
          'description': _descCtrl.text.trim(),
          'reference': _refCtrl.text.trim().isEmpty
              ? null
              : _refCtrl.text.trim(),
          'idempotency_key': DateTime.now().microsecondsSinceEpoch.toString(),
        },
      );
      if (mounted) {
        context.read<AuthController>().triggerRefresh();
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Transfer recorded atomically. Total net worth unchanged.',
            ),
          ),
        );
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Internal Fund Transfer')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Form(
          key: _formKey,
          child: Column(
            children: [
              const DisclaimerChip(
                text:
                    'Internal transfers (including ATM cash withdrawals) move balances without recording income or expense.',
              ),
              const SizedBox(height: 16),
              DropdownButtonFormField<String>(
                initialValue: _fromId,
                decoration: const InputDecoration(
                  labelText: 'From Account / Wallet',
                ),
                items: widget.accounts
                    .map(
                      (a) => DropdownMenuItem(
                        value: a['id'].toString(),
                        child: Text(
                          '${a['nickname']} (${AppFormatters.compactInr(a['current_balance'] as num?)})',
                        ),
                      ),
                    )
                    .toList(),
                onChanged: (v) => setState(() => _fromId = v),
              ),
              const SizedBox(height: 14),
              DropdownButtonFormField<String>(
                initialValue: _toId,
                decoration: const InputDecoration(
                  labelText: 'To Account / Wallet',
                ),
                items: widget.accounts
                    .map(
                      (a) => DropdownMenuItem(
                        value: a['id'].toString(),
                        child: Text(
                          '${a['nickname']} (${AppFormatters.compactInr(a['current_balance'] as num?)})',
                        ),
                      ),
                    )
                    .toList(),
                onChanged: (v) => setState(() => _toId = v),
              ),
              const SizedBox(height: 14),
              TextFormField(
                controller: _amountCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Amount (INR)',
                  prefixText: '₹ ',
                ),
                validator: AppValidators.positiveAmount,
              ),
              const SizedBox(height: 14),
              TextFormField(
                controller: _descCtrl,
                decoration: const InputDecoration(
                  labelText: 'Description',
                  hintText: 'e.g., ATM withdrawal',
                ),
                validator: (v) =>
                    AppValidators.requiredField(v, label: 'Description'),
              ),
              const SizedBox(height: 14),
              TextFormField(
                controller: _refCtrl,
                decoration: const InputDecoration(
                  labelText: 'Reference / UTR (optional)',
                ),
              ),
              const SizedBox(height: 22),
              FilledButton(
                onPressed: _saving ? null : _submit,
                child: _saving
                    ? const CircularProgressIndicator(color: Colors.white)
                    : const Text('Record Internal Transfer'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _AddAccountSheet extends StatefulWidget {
  const _AddAccountSheet();

  @override
  State<_AddAccountSheet> createState() => _AddAccountSheetState();
}

class _AddAccountSheetState extends State<_AddAccountSheet> {
  final _formKey = GlobalKey<FormState>();
  final _bankCtrl = TextEditingController();
  final _nickCtrl = TextEditingController();
  final _numCtrl = TextEditingController();
  final _balCtrl = TextEditingController(text: '0');
  String _type = 'savings';
  bool _primary = false;
  bool _saving = false;

  @override
  void dispose() {
    _bankCtrl.dispose();
    _nickCtrl.dispose();
    _numCtrl.dispose();
    _balCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _saving = true);
    try {
      await context.read<AuthController>().api.post(
        '/accounts',
        data: {
          'bank_name': _bankCtrl.text.trim(),
          'nickname': _nickCtrl.text.trim(),
          'account_type': _type,
          'account_number': _numCtrl.text.trim().isEmpty
              ? null
              : _numCtrl.text.trim(),
          'opening_balance': double.parse(
            _balCtrl.text.trim().replaceAll(',', ''),
          ),
          'is_primary': _primary,
        },
      );
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(
        20,
        20,
        20,
        MediaQuery.of(context).viewInsets.bottom + 20,
      ),
      child: SingleChildScrollView(
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Add Bank Account / Cash Wallet',
                style: Theme.of(
                  context,
                ).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 14),
              DropdownButtonFormField<String>(
                initialValue: _type,
                decoration: const InputDecoration(labelText: 'Account Type'),
                items: const [
                  DropdownMenuItem(
                    value: 'savings',
                    child: Text('Savings Account'),
                  ),
                  DropdownMenuItem(
                    value: 'salary',
                    child: Text('Salary Account'),
                  ),
                  DropdownMenuItem(
                    value: 'current',
                    child: Text('Current Account'),
                  ),
                  DropdownMenuItem(
                    value: 'cash_wallet',
                    child: Text('Cash Wallet (Cash in Hand)'),
                  ),
                  DropdownMenuItem(
                    value: 'overdraft',
                    child: Text('Overdraft Account'),
                  ),
                ],
                onChanged: (v) {
                  setState(() {
                    _type = v!;
                    if (_type == 'cash_wallet' && _bankCtrl.text.isEmpty) {
                      _bankCtrl.text = 'Physical Cash';
                    }
                  });
                },
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _bankCtrl,
                decoration: const InputDecoration(
                  labelText: 'Bank / Wallet Provider',
                  hintText: 'SBI, HDFC, Cash',
                ),
                validator: (v) =>
                    AppValidators.requiredField(v, label: 'Bank name'),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _nickCtrl,
                decoration: const InputDecoration(
                  labelText: 'Nickname',
                  hintText: 'e.g., SBI Salary',
                ),
                validator: (v) =>
                    AppValidators.requiredField(v, label: 'Nickname'),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _balCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Opening Balance (INR)',
                  prefixText: '₹ ',
                ),
                validator: (v) => AppValidators.nonNegativeAmount(
                  v,
                  label: 'Opening balance',
                ),
              ),
              const SizedBox(height: 12),
              if (_type != 'cash_wallet')
                TextFormField(
                  controller: _numCtrl,
                  decoration: const InputDecoration(
                    labelText:
                        'Account Number (optional, masked automatically)',
                  ),
                ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Set as Primary Account'),
                value: _primary,
                onChanged: (v) => setState(() => _primary = v),
              ),
              const SizedBox(height: 10),
              FilledButton(
                onPressed: _saving ? null : _save,
                child: _saving
                    ? const CircularProgressIndicator(color: Colors.white)
                    : const Text('Save Account'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _AddAssetSheet extends StatefulWidget {
  const _AddAssetSheet({this.existing});

  final Map<String, dynamic>? existing;

  @override
  State<_AddAssetSheet> createState() => _AddAssetSheetState();
}

class _AddAssetSheetState extends State<_AddAssetSheet> {
  final _formKey = GlobalKey<FormState>();
  final _nameCtrl = TextEditingController();
  final _purchaseCtrl = TextEditingController();
  final _currentCtrl = TextEditingController();
  String _cat = 'fixed_deposit';
  bool _liquid = true;
  bool _lockIn = false;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    if (e != null) {
      _nameCtrl.text = e['name'].toString();
      _purchaseCtrl.text = (e['purchase_value'] ?? 0).toString();
      _currentCtrl.text = (e['current_value'] ?? 0).toString();
      _cat = e['category']?.toString() ?? 'fixed_deposit';
      _liquid = e['is_liquid'] == true;
      _lockIn = e['has_lock_in'] == true;
    }
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _purchaseCtrl.dispose();
    _currentCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _saving = true);
    try {
      final api = context.read<AuthController>().api;
      final payload = {
        'name': _nameCtrl.text.trim(),
        'category': _cat,
        'purchase_value': double.parse(_purchaseCtrl.text.trim()),
        'current_value': double.parse(_currentCtrl.text.trim()),
        'is_liquid': _liquid,
        'has_lock_in': _lockIn,
      };
      if (widget.existing != null) {
        await api.patch('/assets/${widget.existing!['id']}', data: payload);
      } else {
        await api.post('/assets', data: payload);
      }
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(
        20,
        20,
        20,
        MediaQuery.of(context).viewInsets.bottom + 20,
      ),
      child: SingleChildScrollView(
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                'Add Asset / Investment',
                style: Theme.of(
                  context,
                ).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _nameCtrl,
                decoration: const InputDecoration(
                  labelText: 'Asset Name',
                  hintText: 'e.g., SBI 1-Yr FD',
                ),
                validator: (v) => AppValidators.requiredField(v, label: 'Name'),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _cat,
                decoration: const InputDecoration(labelText: 'Category'),
                items: const [
                  DropdownMenuItem(
                    value: 'fixed_deposit',
                    child: Text('Fixed Deposit'),
                  ),
                  DropdownMenuItem(
                    value: 'recurring_deposit',
                    child: Text('Recurring Deposit'),
                  ),
                  DropdownMenuItem(
                    value: 'mutual_fund',
                    child: Text('Mutual Fund'),
                  ),
                  DropdownMenuItem(value: 'stocks', child: Text('Stocks')),
                  DropdownMenuItem(value: 'gold', child: Text('Gold')),
                  DropdownMenuItem(value: 'ppf', child: Text('PPF')),
                  DropdownMenuItem(
                    value: 'other_asset',
                    child: Text('Other Asset'),
                  ),
                ],
                onChanged: (v) => setState(() => _cat = v!),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _purchaseCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Purchase Value (INR)',
                  prefixText: '₹ ',
                ),
                validator: (v) =>
                    AppValidators.nonNegativeAmount(v, label: 'Purchase value'),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _currentCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Current Value (INR)',
                  prefixText: '₹ ',
                ),
                validator: (v) =>
                    AppValidators.nonNegativeAmount(v, label: 'Current value'),
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Liquid / Redeemable'),
                value: _liquid,
                onChanged: (v) => setState(() => _liquid = v),
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Has Lock-In Period'),
                value: _lockIn,
                onChanged: (v) => setState(() => _lockIn = v),
              ),
              FilledButton(
                onPressed: _saving ? null : _save,
                child: const Text('Save Asset'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _AddLiabilitySheet extends StatefulWidget {
  const _AddLiabilitySheet({this.existing});

  final Map<String, dynamic>? existing;

  @override
  State<_AddLiabilitySheet> createState() => _AddLiabilitySheetState();
}

class _AddLiabilitySheetState extends State<_AddLiabilitySheet> {
  final _formKey = GlobalKey<FormState>();
  final _nameCtrl = TextEditingController();
  final _balCtrl = TextEditingController();
  final _rateCtrl = TextEditingController(text: '9.0');
  final _emiCtrl = TextEditingController(text: '0');
  String _cat = 'personal_loan';
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    if (e != null) {
      _nameCtrl.text = e['name'].toString();
      _balCtrl.text = (e['outstanding_balance'] ?? 0).toString();
      _rateCtrl.text = (e['annual_interest_rate'] ?? 9.0).toString();
      _emiCtrl.text = (e['monthly_emi'] ?? 0).toString();
      _cat = e['category']?.toString() ?? 'personal_loan';
    }
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _balCtrl.dispose();
    _rateCtrl.dispose();
    _emiCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _saving = true);
    try {
      final api = context.read<AuthController>().api;
      final bal = double.parse(_balCtrl.text.trim());
      if (widget.existing != null) {
        await api.patch(
          '/liabilities/${widget.existing!['id']}',
          data: {
            'name': _nameCtrl.text.trim(),
            'category': _cat,
            'outstanding_balance': bal,
            'annual_interest_rate': double.parse(_rateCtrl.text.trim()),
            'monthly_emi': double.parse(_emiCtrl.text.trim()),
          },
        );
      } else {
        await api.post(
          '/liabilities',
          data: {
            'name': _nameCtrl.text.trim(),
            'category': _cat,
            'original_principal': bal,
            'outstanding_balance': bal,
            'annual_interest_rate': double.parse(_rateCtrl.text.trim()),
            'monthly_emi': double.parse(_emiCtrl.text.trim()),
          },
        );
      }
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(
        20,
        20,
        20,
        MediaQuery.of(context).viewInsets.bottom + 20,
      ),
      child: SingleChildScrollView(
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                'Add Liability / Loan',
                style: Theme.of(
                  context,
                ).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _nameCtrl,
                decoration: const InputDecoration(labelText: 'Liability Name'),
                validator: (v) => AppValidators.requiredField(v, label: 'Name'),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _cat,
                decoration: const InputDecoration(labelText: 'Category'),
                items: const [
                  DropdownMenuItem(
                    value: 'home_loan',
                    child: Text('Home Loan'),
                  ),
                  DropdownMenuItem(
                    value: 'vehicle_loan',
                    child: Text('Vehicle Loan'),
                  ),
                  DropdownMenuItem(
                    value: 'personal_loan',
                    child: Text('Personal Loan'),
                  ),
                  DropdownMenuItem(
                    value: 'education_loan',
                    child: Text('Education Loan'),
                  ),
                  DropdownMenuItem(
                    value: 'credit_card',
                    child: Text('Credit Card'),
                  ),
                  DropdownMenuItem(
                    value: 'other_debt',
                    child: Text('Other Debt'),
                  ),
                ],
                onChanged: (v) => setState(() => _cat = v!),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _balCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Outstanding Balance (INR)',
                  prefixText: '₹ ',
                ),
                validator: (v) =>
                    AppValidators.nonNegativeAmount(v, label: 'Balance'),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _rateCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Annual Interest Rate (%)',
                ),
                validator: AppValidators.interestRate,
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _emiCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Monthly EMI (INR)',
                  prefixText: '₹ ',
                ),
                validator: (v) =>
                    AppValidators.nonNegativeAmount(v, label: 'EMI'),
              ),
              const SizedBox(height: 14),
              FilledButton(
                onPressed: _saving ? null : _save,
                child: const Text('Save Liability'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
