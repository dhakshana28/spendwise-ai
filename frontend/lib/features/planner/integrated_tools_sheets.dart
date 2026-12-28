import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/content/financial_glossary.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../core/validators/validators.dart';
import '../../l10n/app_strings.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';
import 'financial_education_widgets.dart';

/// Integrated bottom sheets invoked from existing Accounts, Loan Planner, and Goals screens.
/// Keeps the 5-tab app structure clean without adding standalone modules or extra routes.

void showDicgcExposureSheet(BuildContext context) {
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => const _DicgcSheet(),
  );
}

void showAutoSweepSheet(
  BuildContext context, {
  required List<Map<String, dynamic>> bankAccounts,
}) {
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => _AutoSweepSheet(bankAccounts: bankAccounts),
  );
}

void showFlatVsReducingSheet(BuildContext context) {
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => const _FlatVsReducingSheet(),
  );
}

void showCreditCardPayoffSheet(BuildContext context) {
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => const _CreditCardSheet(),
  );
}

void showRetirementPlannerSheet(BuildContext context) {
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => const _RetirementSheet(),
  );
}

void showChildGoalSheet(BuildContext context) {
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    builder: (_) => const _ChildGoalSheet(),
  );
}

Widget _sheetFrame(
  BuildContext context, {
  required String title,
  String? termKey,
  required List<Widget> children,
}) {
  return SafeArea(
    child: Padding(
      padding: EdgeInsets.only(
        bottom: MediaQuery.of(context).viewInsets.bottom,
      ),
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.of(context).size.height * 0.86,
        ),
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.all(18),
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    title,
                    style: const TextStyle(
                      fontSize: 16.5,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
                if (termKey != null) FinancialInfoButton(termKey: termKey),
                IconButton(
                  tooltip: 'Close',
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () => Navigator.pop(context),
                ),
              ],
            ),
            const Divider(height: 16),
            ...children,
          ],
        ),
      ),
    ),
  );
}

Widget _kvRow(
  BuildContext context,
  String label,
  String value, {
  Color? color,
}) {
  return Padding(
    padding: const EdgeInsets.symmetric(vertical: 3),
    child: Row(
      children: [
        Expanded(
          child: Text(
            label,
            style: TextStyle(
              fontSize: 12.5,
              color: Theme.of(context).colorScheme.onSurfaceVariant,
            ),
          ),
        ),
        const SizedBox(width: 8),
        Flexible(
          child: Text(
            value,
            textAlign: TextAlign.end,
            style: TextStyle(
              fontSize: 12.5,
              fontWeight: FontWeight.w700,
              color: color,
            ),
          ),
        ),
      ],
    ),
  );
}

class _DicgcSheet extends StatefulWidget {
  const _DicgcSheet();

  @override
  State<_DicgcSheet> createState() => _DicgcSheetState();
}

class _DicgcSheetState extends State<_DicgcSheet> {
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
      final res = await context.read<AuthController>().api.post(
        '/accounts/dicgc-exposure',
        data: {},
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
    final banks = List<Map<String, dynamic>>.from(
      ((_data?['banks'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    return _sheetFrame(
      context,
      title: 'Deposit Insurance (DICGC)',
      termKey: 'deposit_insurance',
      children: _loading
          ? const [
              Padding(
                padding: EdgeInsets.all(24),
                child: Center(child: CircularProgressIndicator()),
              ),
            ]
          : _error != null
          ? [ErrorBannerView(message: _error!, onRetry: _load)]
          : [
              _kvRow(
                context,
                'Cover limit per bank',
                AppFormatters.inr(
                  _data!['insurance_limit_per_bank'] as num?,
                  decimals: false,
                ),
              ),
              _kvRow(
                context,
                'Total eligible deposits',
                AppFormatters.inr(
                  _data!['total_eligible_deposits'] as num?,
                  decimals: false,
                ),
              ),
              _kvRow(
                context,
                'Within insurance limit',
                AppFormatters.inr(
                  _data!['total_insured_amount'] as num?,
                  decimals: false,
                ),
                color: AppColors.income,
              ),
              _kvRow(
                context,
                'Above insurance limit',
                AppFormatters.inr(
                  _data!['total_uninsured_excess'] as num?,
                  decimals: false,
                ),
                color: (((_data!['total_uninsured_excess'] as num?) ?? 0) > 0)
                    ? AppColors.warning
                    : AppColors.income,
              ),
              _kvRow(
                context,
                'Excluded (Cash, MF, stocks, bonds)',
                AppFormatters.inr(
                  _data!['excluded_non_deposit_assets_and_cash'] as num?,
                  decimals: false,
                ),
              ),
              const SizedBox(height: 10),
              if (banks.isEmpty)
                const Text(
                  'No eligible bank accounts recorded yet.',
                  style: TextStyle(fontSize: 13),
                )
              else
                ...banks.map(
                  (b) => Card(
                    margin: const EdgeInsets.only(bottom: 8),
                    child: ListTile(
                      dense: true,
                      title: Text(
                        '${b['bank_name']} (${b['ownership_capacity'] ?? 'individual'} • ${b['account_count']} acct)',
                        style: const TextStyle(fontWeight: FontWeight.w700),
                      ),
                      subtitle: Text(
                        'Eligible: ${AppFormatters.compactInr(b['eligible_deposit_amount'] as num?)} • Accrued: ${AppFormatters.compactInr(b['accrued_interest'] as num?)} • Covered: ${AppFormatters.compactInr(b['insured_amount'] as num?)}',
                      ),
                      trailing: StatusPill(
                        label: b['status'] == 'above_limit'
                            ? 'Above ₹5L'
                            : 'Within',
                        color: b['status'] == 'above_limit'
                            ? AppColors.warning
                            : AppColors.income,
                      ),
                    ),
                  ),
                ),
              const SizedBox(height: 8),
              DisclaimerChip(
                text:
                    'Effective ${_data!['effective_date']} • ${_data!['official_source']} • Verified ${_data!['last_verified_date']}.',
              ),
            ],
    );
  }
}

class _AutoSweepSheet extends StatefulWidget {
  const _AutoSweepSheet({required this.bankAccounts});
  final List<Map<String, dynamic>> bankAccounts;

  @override
  State<_AutoSweepSheet> createState() => _AutoSweepSheetState();
}

class _AutoSweepSheetState extends State<_AutoSweepSheet> {
  String? _selectedAccountId;
  late final _balCtrl = TextEditingController(
    text: widget.bankAccounts.isNotEmpty
        ? (((widget.bankAccounts.first['current_balance'] as num?) ?? 0))
              .toStringAsFixed(0)
        : '0',
  );
  final _threshCtrl = TextEditingController(text: '50000');
  final _savRateCtrl = TextEditingController(text: '3.0');
  final _fdRateCtrl = TextEditingController(text: '7.0');
  final _revCtrl = TextEditingController(text: '0');
  Map<String, dynamic>? _res;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    if (widget.bankAccounts.isNotEmpty) {
      _selectedAccountId = widget.bankAccounts.first['id']?.toString();
    }
  }

  @override
  void dispose() {
    _balCtrl.dispose();
    _threshCtrl.dispose();
    _savRateCtrl.dispose();
    _fdRateCtrl.dispose();
    _revCtrl.dispose();
    super.dispose();
  }

  Future<void> _run() async {
    final bal = AppValidators.parseFiniteAmount(_balCtrl.text);
    final th = AppValidators.parseFiniteAmount(_threshCtrl.text);
    final sr = AppValidators.parseFiniteAmount(_savRateCtrl.text);
    final fr = AppValidators.parseFiniteAmount(_fdRateCtrl.text);
    final rev = AppValidators.parseFiniteAmount(_revCtrl.text) ?? 0;
    if (bal == null ||
        th == null ||
        sr == null ||
        fr == null ||
        bal < 0 ||
        th < 0) {
      setState(
        () => _error = 'Enter valid non-negative numbers for all fields.',
      );
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/accounts/auto-sweep',
        data: {
          'savings_balance': bal,
          'threshold_amount': th,
          'savings_rate_pct': sr,
          'fd_rate_pct': fr,
          'tenure_months': 12,
          'reverse_sweep_amount': rev,
        },
      );
      if (mounted) {
        setState(() {
          _res = Map<String, dynamic>.from(res as Map);
          _busy = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _busy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return _sheetFrame(
      context,
      title: 'Idle Money & Auto-Sweep FD',
      termKey: 'fd',
      children: [
        const Text(
          'Select ONE individual bank account to see how much extra interest idle cash above your threshold could earn. Auto-sweep applies per bank account, never across combined balances.',
          style: TextStyle(fontSize: 12.5),
        ),
        const SizedBox(height: 10),
        if (widget.bankAccounts.isNotEmpty) ...[
          DropdownButtonFormField<String>(
            isExpanded: true,
            initialValue: _selectedAccountId,
            decoration: const InputDecoration(labelText: 'Select Bank Account'),
            items: widget.bankAccounts
                .map(
                  (a) => DropdownMenuItem<String>(
                    value: a['id']?.toString(),
                    child: Text(
                      '${a['nickname']} (${a['bank_name']}) — ${AppFormatters.compactInr(a['current_balance'] as num?)}',
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                )
                .toList(),
            onChanged: (id) {
              final chosen = widget.bankAccounts.firstWhere(
                (a) => a['id']?.toString() == id,
                orElse: () => widget.bankAccounts.first,
              );
              setState(() {
                _selectedAccountId = id;
                _balCtrl.text = (((chosen['current_balance'] as num?) ?? 0))
                    .toStringAsFixed(0);
                _res = null;
              });
            },
          ),
          const SizedBox(height: 8),
        ],
        TextField(
          controller: _balCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Selected Account Balance (INR)',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _threshCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Keep Ready in Savings (Threshold)',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _savRateCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Savings Rate (%)',
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _fdRateCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'FD Rate (%)'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _revCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Possible Early Withdrawal (Optional)',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 12),
        FilledButton(
          onPressed: _busy ? null : _run,
          child: Text(_busy ? 'Simulating...' : 'Simulate Auto-Sweep (1 Year)'),
        ),
        if (_error != null) ...[
          const SizedBox(height: 8),
          Text(
            _error!,
            style: const TextStyle(color: AppColors.expense, fontSize: 12.5),
          ),
        ],
        if (_res != null) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                children: [
                  _kvRow(
                    context,
                    'Retained ready cash',
                    AppFormatters.inr(
                      _res!['immediate_savings_retained'] as num?,
                      decimals: false,
                    ),
                  ),
                  _kvRow(
                    context,
                    'Potential sweep to FD',
                    AppFormatters.inr(
                      _res!['potential_sweep_amount'] as num?,
                      decimals: false,
                    ),
                  ),
                  _kvRow(
                    context,
                    'Estimated penalty cost',
                    AppFormatters.inr(
                      _res!['estimated_reverse_sweep_penalty'] as num?,
                      decimals: false,
                    ),
                  ),
                  _kvRow(
                    context,
                    'Extra interest (after penalty)',
                    AppFormatters.inr(
                      _res!['estimated_additional_gross_interest'] as num?,
                      decimals: false,
                    ),
                    color: AppColors.income,
                  ),
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }
}

class _FlatVsReducingSheet extends StatefulWidget {
  const _FlatVsReducingSheet();

  @override
  State<_FlatVsReducingSheet> createState() => _FlatVsReducingSheetState();
}

class _FlatVsReducingSheetState extends State<_FlatVsReducingSheet> {
  final _pCtrl = TextEditingController(text: '500000');
  final _rCtrl = TextEditingController(text: '10.0');
  final _tCtrl = TextEditingController(text: '36');
  final _fCtrl = TextEditingController(text: '1.0');
  Map<String, dynamic>? _res;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _pCtrl.dispose();
    _rCtrl.dispose();
    _tCtrl.dispose();
    _fCtrl.dispose();
    super.dispose();
  }

  Future<void> _compare() async {
    final p = AppValidators.parseFiniteAmount(_pCtrl.text);
    final r = AppValidators.parseFiniteAmount(_rCtrl.text);
    final t = int.tryParse(_tCtrl.text.trim());
    final f = AppValidators.parseFiniteAmount(_fCtrl.text) ?? 0;
    if (p == null || p <= 0 || r == null || r < 0 || t == null || t <= 0) {
      setState(() => _error = 'Enter valid loan amount, rate, and tenure.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/loans/compare-flat-reducing',
        data: {
          'principal': p,
          'annual_rate_pct': r,
          'tenure_months': t,
          'processing_fee_percent': f,
        },
      );
      if (mounted) {
        setState(() {
          _res = Map<String, dynamic>.from(res as Map);
          _busy = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _busy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final red = _res?['reducing_balance'] as Map? ?? {};
    final flat = _res?['flat_rate'] as Map? ?? {};
    return _sheetFrame(
      context,
      title: 'Flat vs Reducing Rate (True APR)',
      termKey: 'apr',
      children: [
        TextField(
          controller: _pCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'How much money will you borrow?',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _rCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'Stated Rate (%)'),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _tCtrl,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Months'),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _fCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'Fee (%)'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        FilledButton(
          onPressed: _busy ? null : _compare,
          child: Text(_busy ? 'Comparing...' : 'Compare True Borrowing Cost'),
        ),
        if (_error != null) ...[
          const SizedBox(height: 8),
          Text(_error!, style: const TextStyle(color: AppColors.expense)),
        ],
        if (_res != null) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Reducing-Balance Loan',
                    style: TextStyle(fontWeight: FontWeight.w800),
                  ),
                  _kvRow(
                    context,
                    'Monthly EMI',
                    AppFormatters.inr(
                      red['monthly_emi'] as num?,
                      decimals: false,
                    ),
                  ),
                  _kvRow(
                    context,
                    'Total interest',
                    AppFormatters.inr(
                      red['total_interest'] as num?,
                      decimals: false,
                    ),
                  ),
                  _kvRow(
                    context,
                    'Actual yearly cost (APR)',
                    '${red['effective_apr_pct']}%',
                    color: AppColors.income,
                  ),
                  const Divider(height: 16),
                  const Text(
                    'Flat-Rate Loan',
                    style: TextStyle(fontWeight: FontWeight.w800),
                  ),
                  _kvRow(
                    context,
                    'Monthly EMI',
                    AppFormatters.inr(
                      flat['monthly_emi'] as num?,
                      decimals: false,
                    ),
                  ),
                  _kvRow(
                    context,
                    'Total interest',
                    AppFormatters.inr(
                      flat['total_interest'] as num?,
                      decimals: false,
                    ),
                  ),
                  _kvRow(
                    context,
                    'Actual yearly cost (APR)',
                    '${flat['effective_apr_pct']}%',
                    color: AppColors.expense,
                  ),
                  const Divider(height: 16),
                  _kvRow(
                    context,
                    'Extra interest paid on flat rate',
                    AppFormatters.inr(
                      _res!['extra_cost_of_flat_rate'] as num?,
                      decimals: false,
                    ),
                    color: AppColors.expense,
                  ),
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }
}

class _CreditCardSheet extends StatefulWidget {
  const _CreditCardSheet();

  @override
  State<_CreditCardSheet> createState() => _CreditCardSheetState();
}

class _CreditCardSheetState extends State<_CreditCardSheet> {
  final _balCtrl = TextEditingController(text: '50000');
  final _rateCtrl = TextEditingController(text: '3.5');
  final _fixCtrl = TextEditingController(text: '5000');
  final _extraCtrl = TextEditingController(text: '2000');
  Map<String, dynamic>? _res;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _balCtrl.dispose();
    _rateCtrl.dispose();
    _fixCtrl.dispose();
    _extraCtrl.dispose();
    super.dispose();
  }

  Future<void> _run() async {
    final bal = AppValidators.parseFiniteAmount(_balCtrl.text);
    final rate = AppValidators.parseFiniteAmount(_rateCtrl.text);
    final fix = AppValidators.parseFiniteAmount(_fixCtrl.text) ?? 0;
    final extra = AppValidators.parseFiniteAmount(_extraCtrl.text) ?? 0;
    if (bal == null || bal <= 0 || rate == null || rate < 0) {
      setState(
        () =>
            _error = 'Enter a valid balance greater than ₹0 and monthly rate.',
      );
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/liabilities/credit-card-payoff',
        data: {
          'outstanding_balance': bal,
          'monthly_interest_rate_pct': rate,
          'fixed_monthly_payment': fix,
          'extra_monthly_payment': extra,
        },
      );
      if (mounted) {
        setState(() {
          _res = Map<String, dynamic>.from(res as Map);
          _busy = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _busy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final minPlan = _res?['minimum_due_plan'] as Map? ?? {};
    final fixPlan = _res?['fixed_payment_plan'] as Map?;
    return _sheetFrame(
      context,
      title: 'Credit Card Debt Payoff',
      termKey: 'credit_card_debt',
      children: [
        TextField(
          controller: _balCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Unpaid Card Balance (INR)',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _rateCtrl,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(
            labelText: 'Monthly Card Interest Rate (%)',
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _fixCtrl,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                  labelText: 'Fixed Monthly Pay',
                  prefixText: '₹ ',
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _extraCtrl,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                  labelText: 'Extra Monthly Pay',
                  prefixText: '₹ ',
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        FilledButton(
          onPressed: _busy ? null : _run,
          child: Text(_busy ? 'Analysing...' : 'Analyse Debt Payoff'),
        ),
        if (_error != null) ...[
          const SizedBox(height: 8),
          Text(_error!, style: const TextStyle(color: AppColors.expense)),
        ],
        if (_res != null) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _kvRow(
                    context,
                    'Effective yearly interest',
                    '${_res!['annualized_interest_pct']}%',
                    color: AppColors.expense,
                  ),
                  const Divider(height: 14),
                  const Text(
                    'Paying Only Minimum Due',
                    style: TextStyle(fontWeight: FontWeight.w800),
                  ),
                  _kvRow(
                    context,
                    'Months to clear',
                    minPlan['months']?.toString() ?? 'Over 240 mo',
                  ),
                  _kvRow(
                    context,
                    'Estimated interest',
                    minPlan['total_interest'] != null
                        ? AppFormatters.inr(
                            minPlan['total_interest'] as num?,
                            decimals: false,
                          )
                        : 'Keeps growing',
                    color: AppColors.expense,
                  ),
                  if (fixPlan != null) ...[
                    const Divider(height: 14),
                    const Text(
                      'With Fixed + Extra Payment',
                      style: TextStyle(fontWeight: FontWeight.w800),
                    ),
                    _kvRow(
                      context,
                      'Months to clear',
                      fixPlan['months']?.toString() ?? 'Not cleared',
                    ),
                    _kvRow(
                      context,
                      'Estimated interest',
                      fixPlan['total_interest'] != null
                          ? AppFormatters.inr(
                              fixPlan['total_interest'] as num?,
                              decimals: false,
                            )
                          : '—',
                      color: AppColors.income,
                    ),
                    if (_res!['estimated_interest_saved'] != null)
                      _kvRow(
                        context,
                        'Interest saved',
                        AppFormatters.inr(
                          _res!['estimated_interest_saved'] as num?,
                          decimals: false,
                        ),
                        color: AppColors.income,
                      ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }
}

class _RetirementSheet extends StatefulWidget {
  const _RetirementSheet();

  @override
  State<_RetirementSheet> createState() => _RetirementSheetState();
}

class _RetirementSheetState extends State<_RetirementSheet> {
  final _ageCtrl = TextEditingController(text: '28');
  final _retCtrl = TextEditingController(text: '60');
  final _lifeCtrl = TextEditingController(text: '85');
  final _expCtrl = TextEditingController(text: '40000');
  final _savCtrl = TextEditingController(text: '200000');
  final _infCtrl = TextEditingController(text: '6.0');
  final _preCtrl = TextEditingController(text: '10.0');
  final _postCtrl = TextEditingController(text: '7.0');
  final _pensionCtrl = TextEditingController(text: '0');
  final _salGrowthCtrl = TextEditingController(text: '6.0');
  String _empType = 'salaried';
  Map<String, dynamic>? _res;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _prefillFromProfile();
  }

  Future<void> _prefillFromProfile() async {
    try {
      final res = await context.read<AuthController>().api.get('/profile');
      if (res is Map && mounted) {
        setState(() {
          if (res['age'] != null) _ageCtrl.text = res['age'].toString();
          final exp = (res['monthly_living_expenses_estimate'] as num?) ?? 0;
          if (exp > 0) _expCtrl.text = exp.toStringAsFixed(0);
          final emp = res['employment_type']?.toString();
          if (emp == 'salaried' || emp == 'self_employed') _empType = emp!;
        });
      }
    } catch (_) {}
  }

  @override
  void dispose() {
    for (final c in [
      _ageCtrl,
      _retCtrl,
      _lifeCtrl,
      _expCtrl,
      _savCtrl,
      _infCtrl,
      _preCtrl,
      _postCtrl,
      _pensionCtrl,
      _salGrowthCtrl,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _calc() async {
    final age = int.tryParse(_ageCtrl.text.trim());
    final ret = int.tryParse(_retCtrl.text.trim());
    final life = int.tryParse(_lifeCtrl.text.trim());
    final exp = AppValidators.parseFiniteAmount(_expCtrl.text);
    final sav = AppValidators.parseFiniteAmount(_savCtrl.text) ?? 0;
    if (age == null ||
        ret == null ||
        life == null ||
        exp == null ||
        ret <= age ||
        life <= ret ||
        exp <= 0) {
      setState(
        () => _error =
            'Ensure Current Age < Retirement Age < Life Expectancy and expenses > ₹0.',
      );
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/goals/retirement',
        data: {
          'current_age': age,
          'retirement_age': ret,
          'life_expectancy': life,
          'current_monthly_expenses': exp,
          'existing_savings': sav,
          'expected_inflation_pct':
              AppValidators.parseFiniteAmount(_infCtrl.text) ?? 6.0,
          'pre_retirement_return_pct':
              AppValidators.parseFiniteAmount(_preCtrl.text) ?? 10.0,
          'post_retirement_return_pct':
              AppValidators.parseFiniteAmount(_postCtrl.text) ?? 7.0,
          'monthly_pension_today':
              AppValidators.parseFiniteAmount(_pensionCtrl.text) ?? 0.0,
          'employment_type': _empType,
          'expected_salary_growth_pct':
              AppValidators.parseFiniteAmount(_salGrowthCtrl.text) ?? 0.0,
        },
      );
      if (mounted) {
        setState(() {
          _res = Map<String, dynamic>.from(res as Map);
          _busy = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _busy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final lang = _safeSheetLang(context);
    return _sheetFrame(
      context,
      title: AppStrings.t(lang, 'retirementBtn'),
      termKey: 'retirement_corpus',
      children: [
        const ProductExplainerCard(termKey: 'retirement_corpus'),
        SegmentedButton<String>(
          segments: [
            ButtonSegment(
              value: 'salaried',
              label: Text(AppStrings.t(lang, 'retSalaried')),
            ),
            ButtonSegment(
              value: 'self_employed',
              label: Text(AppStrings.t(lang, 'retSelfEmployed')),
            ),
          ],
          selected: {_empType},
          onSelectionChanged: (s) => setState(() => _empType = s.first),
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _ageCtrl,
                keyboardType: TextInputType.number,
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'retAge'),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _retCtrl,
                keyboardType: TextInputType.number,
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'retRetireAge'),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _lifeCtrl,
                keyboardType: TextInputType.number,
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'retLifeExp'),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _expCtrl,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: AppStrings.t(lang, 'retExpToday'),
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _savCtrl,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: AppStrings.t(lang, 'retExistingSav'),
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _infCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'retInflation'),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _preCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'retPreRet'),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _postCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'retPostRet'),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _pensionCtrl,
                keyboardType: TextInputType.number,
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'retPension'),
                  prefixText: '₹ ',
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _salGrowthCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'retIncomeGrowth'),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        FilledButton(
          onPressed: _busy ? null : _calc,
          child: Text(_busy ? '...' : AppStrings.t(lang, 'retCalcBtn')),
        ),
        if (_error != null) ...[
          const SizedBox(height: 8),
          Text(
            _error!,
            style: const TextStyle(color: AppColors.expense, fontSize: 12.5),
          ),
        ],
        if (_res != null) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                children: [
                  if (_res!['plain_explanation'] != null)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: Text(
                        _res!['plain_explanation'].toString(),
                        style: const TextStyle(fontSize: 12.5, height: 1.35),
                      ),
                    ),
                  _kvRow(
                    context,
                    AppStrings.t(lang, 'retMonthExpAtRet'),
                    AppFormatters.inr(
                      _res!['monthly_expense_at_retirement'] as num?,
                      decimals: false,
                    ),
                  ),
                  _kvRow(
                    context,
                    AppStrings.t(lang, 'retCorpusNeeded'),
                    AppFormatters.compactInr(
                      _res!['required_retirement_corpus'] as num?,
                    ),
                    color: AppColors.primary,
                  ),
                  _kvRow(
                    context,
                    AppStrings.t(lang, 'retReqMonthly'),
                    AppFormatters.inr(
                      _res!['required_monthly_investment'] as num?,
                      decimals: false,
                    ),
                    color: AppColors.income,
                  ),
                  _kvRow(
                    context,
                    AppStrings.t(lang, 'retDepletionStress'),
                    _res!['adverse_depletion_age_minus_2pct'] != null
                        ? '${lang == 'ta' ? "வயது" : "Age"} ${_res!['adverse_depletion_age_minus_2pct']}'
                        : AppStrings.t(lang, 'retLastsFull'),
                    color: _res!['adverse_depletion_age_minus_2pct'] != null
                        ? AppColors.warning
                        : AppColors.income,
                  ),
                ],
              ),
            ),
          ),
          GoalTimelineSection(kind: 'retirement', result: _res!),
        ],
      ],
    );
  }
}

String _safeSheetLang(BuildContext context) {
  try {
    return context.select<ExperienceController, String>((e) => e.languageCode);
  } catch (_) {
    return 'en';
  }
}

class _ChildGoalSheet extends StatefulWidget {
  const _ChildGoalSheet();

  @override
  State<_ChildGoalSheet> createState() => _ChildGoalSheetState();
}

class _ChildGoalSheetState extends State<_ChildGoalSheet> {
  final _ageCtrl = TextEditingController(text: '5');
  final _targetAgeCtrl = TextEditingController(text: '18');
  final _costCtrl = TextEditingController(text: '1500000');
  final _savCtrl = TextEditingController(text: '100000');
  final _infCtrl = TextEditingController(text: '8.0');
  final _retCtrl = TextEditingController(text: '10.0');
  final _capCtrl = TextEditingController(text: '');
  String _goalCategory = 'college_education';
  String _riskPref = 'moderate';
  Map<String, dynamic>? _res;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    for (final c in [
      _ageCtrl,
      _targetAgeCtrl,
      _costCtrl,
      _savCtrl,
      _infCtrl,
      _retCtrl,
      _capCtrl,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _calc() async {
    final a = int.tryParse(_ageCtrl.text.trim());
    final ta = int.tryParse(_targetAgeCtrl.text.trim());
    final cost = AppValidators.parseFiniteAmount(_costCtrl.text);
    if (a == null || ta == null || cost == null || ta <= a || cost <= 0) {
      setState(() => _error = 'Ensure target age > child age and cost > ₹0.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/goals/child-plan',
        data: {
          'child_current_age': a,
          'goal_target_age': ta,
          'current_estimated_cost': cost,
          'existing_savings':
              AppValidators.parseFiniteAmount(_savCtrl.text) ?? 0,
          'expected_inflation_pct':
              AppValidators.parseFiniteAmount(_infCtrl.text) ?? 8.0,
          'expected_return_pct':
              AppValidators.parseFiniteAmount(_retCtrl.text) ?? 10.0,
          if (AppValidators.parseFiniteAmount(_capCtrl.text) != null)
            'monthly_capacity': AppValidators.parseFiniteAmount(_capCtrl.text),
          'goal_category': _goalCategory,
          'risk_preference': _riskPref,
        },
      );
      if (mounted) {
        setState(() {
          _res = Map<String, dynamic>.from(res as Map);
          _busy = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _busy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final lang = _safeSheetLang(context);
    return _sheetFrame(
      context,
      title: AppStrings.t(lang, 'childGoalBtn'),
      termKey: 'inflation',
      children: [
        const ProductExplainerCard(termKey: 'inflation'),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _goalCategory,
          decoration: InputDecoration(
            labelText: AppStrings.t(lang, 'childGoalType'),
          ),
          items: const [
            DropdownMenuItem(
              value: 'school_education',
              child: Text('School Education'),
            ),
            DropdownMenuItem(
              value: 'college_education',
              child: Text('College Education'),
            ),
            DropdownMenuItem(
              value: 'higher_studies',
              child: Text('Higher Studies'),
            ),
            DropdownMenuItem(
              value: 'marriage',
              child: Text('Marriage Planning'),
            ),
            DropdownMenuItem(value: 'custom', child: Text('Other Future Goal')),
          ],
          onChanged: (v) => setState(() => _goalCategory = v!),
        ),
        const SizedBox(height: 8),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _riskPref,
          decoration: InputDecoration(
            labelText: AppStrings.t(lang, 'childRiskComfort'),
          ),
          items: const [
            DropdownMenuItem(
              value: 'conservative',
              child: Text('Conservative (Safety first)'),
            ),
            DropdownMenuItem(
              value: 'moderate',
              child: Text('Moderate (Balanced)'),
            ),
            DropdownMenuItem(
              value: 'aggressive',
              child: Text('Aggressive (Long-term growth)'),
            ),
          ],
          onChanged: (v) => setState(() => _riskPref = v!),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _ageCtrl,
                keyboardType: TextInputType.number,
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'childAge'),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _targetAgeCtrl,
                keyboardType: TextInputType.number,
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'childTargetAge'),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _costCtrl,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: AppStrings.t(lang, 'childCostToday'),
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _savCtrl,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: AppStrings.t(lang, 'childSavedSoFar'),
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _infCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'childInfl'),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: _retCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: InputDecoration(
                  labelText: AppStrings.t(lang, 'childReturn'),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _capCtrl,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: AppStrings.t(lang, 'childMonthlySpare'),
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 12),
        FilledButton(
          onPressed: _busy ? null : _calc,
          child: Text(_busy ? '...' : AppStrings.t(lang, 'childCalcBtn')),
        ),
        if (_error != null) ...[
          const SizedBox(height: 8),
          Text(
            _error!,
            style: const TextStyle(color: AppColors.expense, fontSize: 12.5),
          ),
        ],
        if (_res != null) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                children: [
                  _kvRow(
                    context,
                    AppStrings.t(lang, 'childYearsLeft'),
                    '${_res!['years_remaining']} yrs',
                  ),
                  _kvRow(
                    context,
                    AppStrings.t(lang, 'childFutureCost'),
                    AppFormatters.compactInr(
                      _res!['inflation_adjusted_cost'] as num?,
                    ),
                    color: AppColors.primary,
                  ),
                  _kvRow(
                    context,
                    AppStrings.t(lang, 'childReqMonthly'),
                    AppFormatters.inr(
                      _res!['required_monthly_investment'] as num?,
                      decimals: false,
                    ),
                    color: AppColors.income,
                  ),
                  if (((_res!['monthly_capacity_shortfall'] as num?) ?? 0) > 0)
                    _kvRow(
                      context,
                      AppStrings.t(lang, 'childShortfall'),
                      AppFormatters.inr(
                        _res!['monthly_capacity_shortfall'] as num?,
                        decimals: false,
                      ),
                      color: AppColors.warning,
                    ),
                  if (_res!['eligible_options'] is List) ...[
                    const Divider(height: 16),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: Text(
                        AppStrings.t(lang, 'childOptionsHeading'),
                        style: const TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 13,
                        ),
                      ),
                    ),
                    const SizedBox(height: 6),
                    ...(_res!['eligible_options'] as List).map((raw) {
                      final opt = Map<String, dynamic>.from(raw as Map);
                      final ok = opt['eligible'] == true;
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Icon(
                              ok
                                  ? Icons.check_circle_outline
                                  : Icons.block_rounded,
                              size: 16,
                              color: ok ? AppColors.income : AppColors.warning,
                            ),
                            const SizedBox(width: 6),
                            Expanded(
                              child: Text(
                                '${opt['option']}: ${opt['reason']}',
                                style: const TextStyle(
                                  fontSize: 12,
                                  height: 1.3,
                                ),
                              ),
                            ),
                          ],
                        ),
                      );
                    }),
                  ],
                ],
              ),
            ),
          ),
          GoalTimelineSection(kind: 'child', result: _res!),
        ],
      ],
    );
  }
}
