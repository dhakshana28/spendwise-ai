import 'dart:io';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';
import 'package:provider/provider.dart';
import 'package:share_plus/share_plus.dart';

import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';

/// 7-step Smart Purchase & Wealth Planner (Core MCA Research Module).
/// Compares Strategies A–L using real Firestore balances, universal loan products,
/// post-tax investment projections, break-even return, Pareto frontier & stress tests.
class SmartPurchasePlannerScreen extends StatefulWidget {
  const SmartPurchasePlannerScreen({super.key});

  @override
  State<SmartPurchasePlannerScreen> createState() =>
      _SmartPurchasePlannerScreenState();
}

class _SmartPurchasePlannerScreenState
    extends State<SmartPurchasePlannerScreen> {
  int _step = 0;
  bool _running = false;
  bool _explaining = false;
  bool _exportingPdf = false;
  bool _useActualData = true;
  bool _loadingResources = false;
  bool _resourcesLoaded = false;
  List<Map<String, dynamic>> _userAccounts = [];
  List<Map<String, dynamic>> _userAssets = [];
  Set<String> _selectedAccountIds = {};
  Set<String> _selectedAssetIds = {};
  Map<String, dynamic>? _userSnapshot;
  String? _error;

  // Step 1: Purpose
  String _purpose = 'car';
  static const _purposes = [
    ('car', 'Car', Icons.directions_car_rounded, 'car_loan', -10.0, 60),
    (
      'two_wheeler',
      'Two-Wheeler',
      Icons.two_wheeler_rounded,
      'two_wheeler_loan',
      -12.0,
      36,
    ),
    ('house', 'House / Flat', Icons.home_rounded, 'home_loan', 5.0, 240),
    ('land', 'Land / Plot', Icons.landscape_rounded, 'home_loan', 6.0, 120),
    (
      'education',
      'Education',
      Icons.school_rounded,
      'education_loan',
      0.0,
      120,
    ),
    (
      'business',
      'Business',
      Icons.business_center_rounded,
      'business_loan',
      -5.0,
      60,
    ),
    (
      'personal',
      'Personal',
      Icons.person_outline_rounded,
      'personal_loan',
      0.0,
      36,
    ),
    (
      'consumer',
      'Electronics',
      Icons.devices_rounded,
      'consumer_durable',
      -20.0,
      12,
    ),
    ('custom', 'Custom', Icons.tune_rounded, 'custom', 0.0, 60),
  ];

  // Step 2: Purchase details
  final _priceCtrl = TextEditingController(text: '1000000');
  final _extraCostCtrl = TextEditingController(text: '0');
  final _maintCtrl = TextEditingController(text: '0');
  final _rentSavedCtrl = TextEditingController(text: '0');
  final _assetChangeCtrl = TextEditingController(text: '-10');
  double _horizonYears = 5;

  // Step 3: Financial resources (optional manual overrides)
  final _availCapCtrl = TextEditingController(text: '1000000');
  final _incomeCtrl = TextEditingController(text: '100000');
  final _essExpCtrl = TextEditingController(text: '35000');
  final _discExpCtrl = TextEditingController(text: '10000');
  final _existingEmiCtrl = TextEditingController(text: '0');
  final _emReqCtrl = TextEditingController(text: '200000');

  // Step 4: Loan configuration
  String _loanType = 'car_loan';
  String _repaymentStruct = 'reducing_monthly';
  String _rateType = 'floating';
  final _loanRateCtrl = TextEditingController(text: '9.2');
  double _loanTenureMonths = 60;
  final _procFeeCtrl = TextEditingController(text: '0.5');
  final _moratoriumCtrl = TextEditingController(text: '0');

  // Step 5: Investments & Tax
  final _fdRateCtrl = TextEditingController(text: '7.0');
  final _rdRateCtrl = TextEditingController(text: '6.8');
  final _eqReturnCtrl = TextEditingController(text: '11.0');
  final _swpReturnCtrl = TextEditingController(text: '8.0');
  String _mfClass = 'equity';
  String _surplusPolicy = 'cash';
  double _taxSlab = 20;
  String _taxRegime = 'new';
  bool _enableLoanTaxDed = false;

  // Step 6: Priority weights
  double _wNetWorth = 0.30;
  double _wBorrowCost = 0.18;
  double _wAfford = 0.16;
  double _wEmergency = 0.16;
  double _wLiquidity = 0.12;
  double _wStress = 0.08;

  // Results
  Map<String, dynamic>? _result;
  Map<String, dynamic>? _explanation;
  int _selectedStratIdx = 0;

  @override
  void dispose() {
    for (final c in [
      _priceCtrl,
      _extraCostCtrl,
      _maintCtrl,
      _rentSavedCtrl,
      _assetChangeCtrl,
      _availCapCtrl,
      _incomeCtrl,
      _essExpCtrl,
      _discExpCtrl,
      _existingEmiCtrl,
      _emReqCtrl,
      _loanRateCtrl,
      _procFeeCtrl,
      _moratoriumCtrl,
      _fdRateCtrl,
      _rdRateCtrl,
      _eqReturnCtrl,
      _swpReturnCtrl,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  Map<String, dynamic> _buildPayload({bool saveSimulation = false}) {
    double numOr(TextEditingController c, double fb) =>
        double.tryParse(c.text.trim().replaceAll(',', '')) ?? fb;
    int intOr(TextEditingController c, int fb) =>
        int.tryParse(c.text.trim()) ?? fb;

    final map = <String, dynamic>{
      'purchase_purpose': _purpose,
      'purchase_price': numOr(_priceCtrl, 1000000),
      'additional_purchase_costs': numOr(_extraCostCtrl, 0),
      'monthly_maintenance_cost': numOr(_maintCtrl, 0),
      'monthly_rent_saved': numOr(_rentSavedCtrl, 0),
      'asset_annual_change_pct': numOr(_assetChangeCtrl, 0),
      'horizon_months': (_horizonYears * 12).round().clamp(1, 360),
      'use_actual_user_data': _useActualData,
      'loan_type': _loanType,
      'repayment_structure': _repaymentStruct,
      'rate_type': _rateType,
      'loan_annual_rate_pct': numOr(_loanRateCtrl, 9.0),
      'loan_tenure_months': _loanTenureMonths.round().clamp(1, 360),
      'processing_fee_percent': numOr(_procFeeCtrl, 0.5),
      'moratorium_months': intOr(_moratoriumCtrl, 0),
      'fd_annual_rate_pct': numOr(_fdRateCtrl, 7.0),
      'rd_annual_rate_pct': numOr(_rdRateCtrl, 6.8),
      'equity_annual_return_pct': numOr(_eqReturnCtrl, 11.0),
      'swp_annual_return_pct': numOr(_swpReturnCtrl, 8.0),
      'mf_asset_class': _mfClass,
      'surplus_policy': _surplusPolicy,
      'tax': {
        'tax_slab_percent': _taxSlab,
        'tax_regime': _taxRegime,
        'enable_loan_tax_deductions': _enableLoanTaxDed,
      },
      'priority_weights': {
        'net_worth': _wNetWorth,
        'borrowing_cost': _wBorrowCost,
        'affordability': _wAfford,
        'emergency_protection': _wEmergency,
        'liquidity': _wLiquidity,
        'stress_resilience': _wStress,
      },
      'include_stress': true,
      'save_simulation': saveSimulation,
    };

    if (!_useActualData) {
      map['available_capital'] = numOr(_availCapCtrl, 0);
      map['monthly_income'] = numOr(_incomeCtrl, 0);
      map['essential_expenses'] = numOr(_essExpCtrl, 0);
      map['discretionary_expenses'] = numOr(_discExpCtrl, 0);
      map['existing_emi'] = numOr(_existingEmiCtrl, 0);
      map['emergency_reserve_required'] = numOr(_emReqCtrl, 0);
    } else if (_resourcesLoaded) {
      map['selected_account_ids'] = _selectedAccountIds.toList();
      map['selected_asset_ids'] = _selectedAssetIds.toList();
    }
    return map;
  }

  Future<void> _loadUserResources() async {
    if (_loadingResources) return;
    setState(() => _loadingResources = true);
    try {
      final api = context.read<AuthController>().api;
      final results = await Future.wait([
        api.get('/accounts/overview'),
        api.get('/dashboard'),
      ]);
      final ov = Map<String, dynamic>.from(results[0] as Map);
      final dash = Map<String, dynamic>.from(results[1] as Map);
      final accs = List<Map<String, dynamic>>.from(
        (ov['accounts'] as List? ?? []).map(
          (e) => Map<String, dynamic>.from(e as Map),
        ),
      ).where((a) => a['status'] == null || a['status'] == 'active').toList();
      final assets =
          List<Map<String, dynamic>>.from(
                (ov['assets'] as List? ?? []).map(
                  (e) => Map<String, dynamic>.from(e as Map),
                ),
              )
              .where((a) => a['is_liquid'] != false && a['has_lock_in'] != true)
              .toList();
      final snap = Map<String, dynamic>.from(dash['snapshot'] as Map? ?? {});
      if (mounted) {
        setState(() {
          _userAccounts = accs;
          _userAssets = assets;
          _selectedAccountIds = accs.map((a) => a['id'].toString()).toSet();
          _selectedAssetIds = assets.map((a) => a['id'].toString()).toSet();
          _userSnapshot = snap;
          _resourcesLoaded = true;
          _loadingResources = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loadingResources = false);
    }
  }

  void _prefillOverridesFromActual() {
    final snap = _userSnapshot ?? {};
    final selCap = _selectedLiquidTotal();
    setState(() {
      _availCapCtrl.text = selCap.toStringAsFixed(0);
      _incomeCtrl.text = ((snap['monthly_income'] as num?) ?? 0)
          .toStringAsFixed(0);
      final ess =
          ((snap['essential_expenses'] as num?) ??
                  (snap['monthly_expenses'] as num?) ??
                  0)
              .toDouble();
      final tot = ((snap['monthly_expenses'] as num?) ?? ess).toDouble();
      _essExpCtrl.text = ess.toStringAsFixed(0);
      _discExpCtrl.text = (tot - ess)
          .clamp(0, double.infinity)
          .toStringAsFixed(0);
      _existingEmiCtrl.text = ((snap['upcoming_emi_total'] as num?) ?? 0)
          .toStringAsFixed(0);
      _emReqCtrl.text =
          ((ess + ((snap['upcoming_emi_total'] as num?) ?? 0)) * 6)
              .toStringAsFixed(0);
      _useActualData = false;
    });
  }

  double _selectedLiquidTotal() {
    var total = 0.0;
    for (final a in _userAccounts) {
      if (_selectedAccountIds.contains(a['id'].toString())) {
        total += ((a['current_balance'] as num?) ?? 0).toDouble();
      }
    }
    for (final ast in _userAssets) {
      if (_selectedAssetIds.contains(ast['id'].toString())) {
        total += ((ast['current_value'] as num?) ?? 0).toDouble();
      }
    }
    return total;
  }

  void _applySavedInputs(Map<String, dynamic> inputs) {
    setState(() {
      _purpose = inputs['purchase_purpose']?.toString() ?? _purpose;
      _priceCtrl.text = (inputs['purchase_price'] ?? 1000000).toString();
      _extraCostCtrl.text = (inputs['additional_purchase_costs'] ?? 0)
          .toString();
      _maintCtrl.text = (inputs['monthly_maintenance_cost'] ?? 0).toString();
      _rentSavedCtrl.text = (inputs['monthly_rent_saved'] ?? 0).toString();
      _assetChangeCtrl.text = (inputs['asset_annual_change_pct'] ?? 0)
          .toString();
      _horizonYears = (((inputs['horizon_months'] as num?) ?? 60) / 12.0).clamp(
        1.0,
        30.0,
      );
      _useActualData = inputs['use_actual_user_data'] != false;
      if (inputs['available_capital'] != null) {
        _availCapCtrl.text = inputs['available_capital'].toString();
      }
      if (inputs['monthly_income'] != null) {
        _incomeCtrl.text = inputs['monthly_income'].toString();
      }
      if (inputs['essential_expenses'] != null) {
        _essExpCtrl.text = inputs['essential_expenses'].toString();
      }
      if (inputs['discretionary_expenses'] != null) {
        _discExpCtrl.text = inputs['discretionary_expenses'].toString();
      }
      if (inputs['existing_emi'] != null) {
        _existingEmiCtrl.text = inputs['existing_emi'].toString();
      }
      if (inputs['emergency_reserve_required'] != null) {
        _emReqCtrl.text = inputs['emergency_reserve_required'].toString();
      }
      _loanType = inputs['loan_type']?.toString() ?? _loanType;
      _repaymentStruct =
          inputs['repayment_structure']?.toString() ?? _repaymentStruct;
      _rateType = inputs['rate_type']?.toString() ?? _rateType;
      _loanRateCtrl.text = (inputs['loan_annual_rate_pct'] ?? 9.2).toString();
      _loanTenureMonths = ((inputs['loan_tenure_months'] as num?) ?? 60)
          .toDouble()
          .clamp(6.0, 360.0);
      _procFeeCtrl.text = (inputs['processing_fee_percent'] ?? 0.5).toString();
      _moratoriumCtrl.text = (inputs['moratorium_months'] ?? 0).toString();
      _fdRateCtrl.text = (inputs['fd_annual_rate_pct'] ?? 7.0).toString();
      _rdRateCtrl.text = (inputs['rd_annual_rate_pct'] ?? 6.8).toString();
      _eqReturnCtrl.text = (inputs['equity_annual_return_pct'] ?? 11.0)
          .toString();
      _swpReturnCtrl.text = (inputs['swp_annual_return_pct'] ?? 8.0).toString();
      _mfClass = inputs['mf_asset_class']?.toString() ?? _mfClass;
      _surplusPolicy = inputs['surplus_policy']?.toString() ?? _surplusPolicy;
      _step = 1;
    });
  }

  Future<void> _openSavedHistory() async {
    final api = context.read<AuthController>().api;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => _SavedSimulationsSheet(
        api: api,
        onLoad: (inputs) {
          Navigator.pop(ctx);
          _applySavedInputs(inputs);
        },
      ),
    );
  }

  Future<void> _runOptimise({bool save = false}) async {
    setState(() {
      _running = true;
      _error = null;
      _explanation = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/planner/purchase/optimise',
        data: _buildPayload(saveSimulation: save),
      );
      if (mounted) {
        setState(() {
          _result = Map<String, dynamic>.from(res as Map);
          _selectedStratIdx = 0;
          _step = 6;
          _running = false;
        });
        if (save) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Simulation saved to your history.')),
          );
        }
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _running = false;
        });
      }
    }
  }

  Future<void> _explainPlan() async {
    final res = _result;
    if (res == null || _explaining) return;
    setState(() => _explaining = true);
    try {
      final ex = await context.read<AuthController>().api.post(
        '/planner/purchase/explain',
        data: {'optimisation_result': res},
      );
      if (mounted) {
        setState(() {
          _explanation = Map<String, dynamic>.from(ex as Map);
          _explaining = false;
        });
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('$e')));
        setState(() => _explaining = false);
      }
    }
  }

  Future<void> _exportPdf() async {
    setState(() => _exportingPdf = true);
    try {
      final bytes = await context.read<AuthController>().api.postBytes(
        '/planner/purchase/report/pdf',
        data: _buildPayload(),
      );
      final dir = await getTemporaryDirectory();
      final f = File('${dir.path}/SpendWise_Purchase_Plan.pdf');
      await f.writeAsBytes(bytes, flush: true);
      await SharePlus.instance.share(
        ShareParams(
          files: [XFile(f.path)],
          text: 'SpendWise AI Purchase Optimisation Report',
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('PDF report unavailable: $e')));
      }
    } finally {
      if (mounted) setState(() => _exportingPdf = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    const titles = [
      'Purpose',
      'Details',
      'Funds',
      'Loan',
      'Invest',
      'Priority',
      'Results',
    ];
    return Scaffold(
      appBar: AppBar(
        title: const Text('Smart Purchase & Wealth Planner'),
        actions: [
          IconButton(
            tooltip: 'Saved Simulations',
            icon: const Icon(Icons.history_rounded),
            onPressed: _openSavedHistory,
          ),
          if (_result != null)
            IconButton(
              tooltip: 'Save Simulation',
              icon: const Icon(Icons.bookmark_add_outlined),
              onPressed: _running ? null : () => _runOptimise(save: true),
            ),
        ],
      ),
      body: Column(
        children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            child: Row(
              children: List.generate(titles.length, (i) {
                final active = i == _step;
                return Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: ChoiceChip(
                    label: Text('${i + 1}. ${titles[i]}'),
                    selected: active,
                    onSelected: (i == 6 && _result == null)
                        ? null
                        : (_) => setState(() => _step = i),
                  ),
                );
              }),
            ),
          ),
          const Divider(height: 1),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                if (_error != null) ...[
                  ErrorBannerView(
                    message: _error!,
                    onRetry: () => _runOptimise(),
                  ),
                  const SizedBox(height: 12),
                ],
                _buildStepContent(),
                const SizedBox(height: 20),
                if (_step < 6)
                  Row(
                    children: [
                      if (_step > 0) ...[
                        Expanded(
                          child: OutlinedButton(
                            onPressed: () => setState(() => _step--),
                            child: const Text('Back'),
                          ),
                        ),
                        const SizedBox(width: 10),
                      ],
                      Expanded(
                        flex: 2,
                        child: FilledButton(
                          onPressed: _running
                              ? null
                              : () {
                                  if (_step < 5) {
                                    setState(() => _step++);
                                  } else {
                                    _runOptimise();
                                  }
                                },
                          child: _running
                              ? const SizedBox(
                                  width: 20,
                                  height: 20,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                    color: Colors.white,
                                  ),
                                )
                              : Text(
                                  _step < 5
                                      ? 'Continue'
                                      : 'Optimise Strategies (A–L)',
                                ),
                        ),
                      ),
                    ],
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildStepContent() {
    return switch (_step) {
      0 => _stepPurpose(),
      1 => _stepDetails(),
      2 => _stepResources(),
      3 => _stepLoan(),
      4 => _stepInvestments(),
      5 => _stepPriorities(),
      _ => _stepResults(),
    };
  }

  Widget _stepPurpose() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionHeader(
          title: 'What are you planning to purchase or fund?',
        ),
        const SizedBox(height: 10),
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: _purposes.map((p) {
            final (key, label, icon, defLoan, defDep, defTenure) = p;
            final sel = _purpose == key;
            return SizedBox(
              width: 106,
              child: Card(
                color: sel ? AppColors.primary : null,
                child: InkWell(
                  borderRadius: BorderRadius.circular(16),
                  onTap: () {
                    setState(() {
                      _purpose = key;
                      _loanType = defLoan;
                      _assetChangeCtrl.text = defDep.toStringAsFixed(0);
                      _loanTenureMonths = defTenure.toDouble();
                      _horizonYears = (defTenure / 12).clamp(1, 30);
                    });
                  },
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      vertical: 14,
                      horizontal: 8,
                    ),
                    child: Column(
                      children: [
                        Icon(
                          icon,
                          color: sel
                              ? Colors.white
                              : Theme.of(context).colorScheme.primary,
                        ),
                        const SizedBox(height: 6),
                        Text(
                          label,
                          textAlign: TextAlign.center,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: sel ? Colors.white : null,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            );
          }).toList(),
        ),
        const SizedBox(height: 14),
        const DisclaimerChip(
          text:
              'All simulations are non-destructive planning models — they never change your real bank balances or execute transactions.',
        ),
      ],
    );
  }

  Widget _stepDetails() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionHeader(title: 'Purchase Costs & Planning Horizon'),
        const SizedBox(height: 10),
        TextField(
          controller: _priceCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Base / Purchase Price (INR)',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 10),
        TextField(
          controller: _extraCostCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Registration, Stamp Duty, Insurance & Taxes',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 10),
        TextField(
          controller: _maintCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Monthly Maintenance / Operating Cost',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 10),
        TextField(
          controller: _rentSavedCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Monthly Rent Saved (e.g. Home Purchase)',
            prefixText: '₹ ',
          ),
        ),
        const SizedBox(height: 10),
        TextField(
          controller: _assetChangeCtrl,
          keyboardType: const TextInputType.numberWithOptions(
            signed: true,
            decimal: true,
          ),
          decoration: const InputDecoration(
            labelText: 'Annual Asset Value Change (% ; -10 car, +5 home)',
          ),
        ),
        const SizedBox(height: 14),
        Text(
          'Planning Horizon: ${_horizonYears.round()} year(s)',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        Slider(
          value: _horizonYears,
          min: 1,
          max: 30,
          divisions: 29,
          label: '${_horizonYears.round()} yrs',
          onChanged: (v) => setState(() => _horizonYears = v),
        ),
      ],
    );
  }

  Widget _stepResources() {
    if (_useActualData && !_resourcesLoaded && !_loadingResources) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && _useActualData && !_resourcesLoaded) {
          _loadUserResources();
        }
      });
    }
    final selTotal = _selectedLiquidTotal();
    final snap = _userSnapshot;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionHeader(title: 'Available Financial Resources'),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('Use my actual Firestore accounts & profile'),
          subtitle: const Text(
            'Select which accounts/wallets to include, or switch off for manual overrides without modifying real records.',
          ),
          value: _useActualData,
          onChanged: (v) {
            setState(() => _useActualData = v);
            if (v && !_resourcesLoaded) _loadUserResources();
          },
        ),
        if (_useActualData) ...[
          if (_loadingResources)
            const Padding(
              padding: EdgeInsets.all(16),
              child: Center(child: CircularProgressIndicator()),
            )
          else ...[
            if (snap != null)
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(
                    'Selected Eligible Capital: ${AppFormatters.inr(selTotal, decimals: false)}\n'
                    'Income: ${AppFormatters.compactInr(snap['monthly_income'] as num?)}/mo • '
                    'Expenses: ${AppFormatters.compactInr(snap['monthly_expenses'] as num?)}/mo • '
                    'Existing EMIs: ${AppFormatters.compactInr(snap['upcoming_emi_total'] as num?)}/mo',
                    style: const TextStyle(fontSize: 12.5, height: 1.4),
                  ),
                ),
              ),
            const SizedBox(height: 8),
            if (_userAccounts.isNotEmpty) ...[
              const Text(
                'Select Accounts & Cash Wallets:',
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
              ),
              ..._userAccounts.map((acc) {
                final id = acc['id'].toString();
                return CheckboxListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  value: _selectedAccountIds.contains(id),
                  onChanged: (v) => setState(() {
                    if (v == true) {
                      _selectedAccountIds.add(id);
                    } else {
                      _selectedAccountIds.remove(id);
                    }
                  }),
                  title: Text(
                    acc['nickname'].toString(),
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  subtitle: Text(
                    '${acc['bank_name']} • ${acc['account_type']}',
                  ),
                  secondary: Text(
                    AppFormatters.compactInr(acc['current_balance'] as num?),
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                );
              }),
            ],
            if (_userAssets.isNotEmpty) ...[
              const SizedBox(height: 6),
              const Text(
                'Eligible Liquid Investments (locked-in excluded):',
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
              ),
              ..._userAssets.map((ast) {
                final id = ast['id'].toString();
                return CheckboxListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  value: _selectedAssetIds.contains(id),
                  onChanged: (v) => setState(() {
                    if (v == true) {
                      _selectedAssetIds.add(id);
                    } else {
                      _selectedAssetIds.remove(id);
                    }
                  }),
                  title: Text(
                    ast['name'].toString(),
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  subtitle: Text(ast['category'].toString()),
                  secondary: Text(
                    AppFormatters.compactInr(ast['current_value'] as num?),
                    style: const TextStyle(fontWeight: FontWeight.w700),
                  ),
                );
              }),
            ],
            if (_userAccounts.isEmpty && _userAssets.isEmpty)
              const DisclaimerChip(
                text:
                    'No saved bank accounts found yet. Add accounts on the Accounts tab or copy to manual overrides below to simulate.',
              ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: _prefillOverridesFromActual,
              icon: const Icon(Icons.edit_note_rounded, size: 18),
              label: const Text('Copy to Manual Overrides (What-If Mode)'),
            ),
          ],
        ] else ...[
          const SizedBox(height: 8),
          TextField(
            controller: _availCapCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Eligible Available Capital (INR)',
              prefixText: '₹ ',
            ),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _incomeCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Monthly Income (INR)',
              prefixText: '₹ ',
            ),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _essExpCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Essential Monthly Expenses',
              prefixText: '₹ ',
            ),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _discExpCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Discretionary Monthly Expenses',
              prefixText: '₹ ',
            ),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _existingEmiCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Existing EMIs',
              prefixText: '₹ ',
            ),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _emReqCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Protected Emergency Reserve',
              prefixText: '₹ ',
            ),
          ),
        ],
      ],
    );
  }

  Widget _stepLoan() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionHeader(title: 'Loan Structure & Terms'),
        const SizedBox(height: 10),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _loanType,
          decoration: const InputDecoration(labelText: 'Loan Type'),
          items: const [
            DropdownMenuItem(value: 'home_loan', child: Text('Home Loan')),
            DropdownMenuItem(value: 'car_loan', child: Text('Car Loan')),
            DropdownMenuItem(
              value: 'two_wheeler_loan',
              child: Text('Two-Wheeler Loan'),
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
              value: 'business_loan',
              child: Text('Business Term Loan'),
            ),
            DropdownMenuItem(value: 'gold_loan', child: Text('Gold Loan')),
            DropdownMenuItem(
              value: 'lap',
              child: Text('Loan Against Property'),
            ),
            DropdownMenuItem(
              value: 'loan_against_fd',
              child: Text('Loan Against FD'),
            ),
            DropdownMenuItem(
              value: 'consumer_durable',
              child: Text('Consumer Durable Loan'),
            ),
            DropdownMenuItem(value: 'custom', child: Text('Custom Loan')),
          ],
          onChanged: (v) => setState(() => _loanType = v!),
        ),
        const SizedBox(height: 10),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _repaymentStruct,
          decoration: const InputDecoration(labelText: 'Repayment Structure'),
          items: const [
            DropdownMenuItem(
              value: 'reducing_monthly',
              child: Text('Monthly Reducing-Balance EMI'),
            ),
            DropdownMenuItem(
              value: 'reducing_daily',
              child: Text('Daily Reducing-Balance (Actual/365)'),
            ),
            DropdownMenuItem(
              value: 'flat_rate',
              child: Text('Flat Rate (shows true APR)'),
            ),
            DropdownMenuItem(
              value: 'interest_only',
              child: Text('Interest-Only + Principal at End'),
            ),
            DropdownMenuItem(value: 'bullet', child: Text('Bullet Repayment')),
            DropdownMenuItem(
              value: 'balloon',
              child: Text('Balloon Repayment'),
            ),
            DropdownMenuItem(
              value: 'moratorium_capitalized',
              child: Text('Moratorium (Interest Capitalised)'),
            ),
            DropdownMenuItem(
              value: 'moratorium_interest_only',
              child: Text('Moratorium (Pre-EMI Interest)'),
            ),
          ],
          onChanged: (v) => setState(() => _repaymentStruct = v!),
        ),
        const SizedBox(height: 10),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _rateType,
          decoration: const InputDecoration(labelText: 'Interest Rate Type'),
          items: const [
            DropdownMenuItem(
              value: 'floating',
              child: Text('Floating (0% retail individual prepay penalty)'),
            ),
            DropdownMenuItem(value: 'fixed', child: Text('Fixed Rate')),
          ],
          onChanged: (v) => setState(() => _rateType = v!),
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _loanRateCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'Annual Rate (%)'),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: TextField(
                controller: _procFeeCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Processing Fee (%)',
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        TextField(
          controller: _moratoriumCtrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Moratorium Months (Education/Home)',
          ),
        ),
        const SizedBox(height: 12),
        Text(
          'Loan Tenure: ${_loanTenureMonths.round()} months',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        Slider(
          value: _loanTenureMonths,
          min: 6,
          max: 360,
          divisions: 59,
          label: '${_loanTenureMonths.round()} mo',
          onChanged: (v) => setState(() => _loanTenureMonths = v),
        ),
      ],
    );
  }

  Widget _stepInvestments() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionHeader(
          title: 'Investment Return & Indian Tax Assumptions',
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _fdRateCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'FD Rate (%)'),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: TextField(
                controller: _rdRateCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'RD Rate (%)'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _eqReturnCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Equity MF Return (%)',
                ),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: TextField(
                controller: _swpReturnCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(labelText: 'SWP Return (%)'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _mfClass,
          decoration: const InputDecoration(labelText: 'Mutual Fund Tax Class'),
          items: const [
            DropdownMenuItem(
              value: 'equity',
              child: Text('Equity (LTCG 12.5% > ₹1.25L/yr, STCG 20%)'),
            ),
            DropdownMenuItem(
              value: 'debt',
              child: Text('Debt / Non-Equity (Taxed at slab)'),
            ),
          ],
          onChanged: (v) => setState(() => _mfClass = v!),
        ),
        const SizedBox(height: 10),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _surplusPolicy,
          decoration: const InputDecoration(
            labelText: 'Monthly Surplus Policy (Equal Across Strategies)',
          ),
          items: const [
            DropdownMenuItem(
              value: 'cash',
              child: Text('Retain as Liquid Cash'),
            ),
            DropdownMenuItem(value: 'fd', child: Text('Reinvest in FD')),
            DropdownMenuItem(
              value: 'sip',
              child: Text('Reinvest in Equity SIP'),
            ),
          ],
          onChanged: (v) => setState(() => _surplusPolicy = v!),
        ),
        const SizedBox(height: 12),
        Text(
          'Income Tax Slab: ${_taxSlab.round()}%',
          style: const TextStyle(fontWeight: FontWeight.w700),
        ),
        Slider(
          value: _taxSlab,
          min: 0,
          max: 30,
          divisions: 6,
          label: '${_taxSlab.round()}%',
          onChanged: (v) => setState(() => _taxSlab = v),
        ),
        DropdownButtonFormField<String>(
          isExpanded: true,
          initialValue: _taxRegime,
          decoration: const InputDecoration(labelText: 'Tax Regime'),
          items: const [
            DropdownMenuItem(value: 'new', child: Text('New Tax Regime')),
            DropdownMenuItem(
              value: 'old',
              child: Text('Old Tax Regime (eligible for 24b/80E)'),
            ),
          ],
          onChanged: (v) => setState(() => _taxRegime = v!),
        ),
        if (_taxRegime == 'old')
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('Apply eligible Sec 24(b) / 80E deductions'),
            value: _enableLoanTaxDed,
            onChanged: (v) => setState(() => _enableLoanTaxDed = v),
          ),
      ],
    );
  }

  Widget _stepPriorities() {
    Widget slider(String label, double val, ValueChanged<double> onChanged) =>
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '$label (${(val * 100).round()}%)',
              style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13),
            ),
            Slider(value: val, min: 0, max: 1, onChanged: onChanged),
          ],
        );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const SectionHeader(title: 'Multi-Objective Priority Weights'),
        const SizedBox(height: 8),
        slider(
          'Projected Post-Tax Net Worth',
          _wNetWorth,
          (v) => setState(() => _wNetWorth = v),
        ),
        slider(
          'Lowest Total Borrowing Cost',
          _wBorrowCost,
          (v) => setState(() => _wBorrowCost = v),
        ),
        slider(
          'Monthly EMI Affordability',
          _wAfford,
          (v) => setState(() => _wAfford = v),
        ),
        slider(
          'Emergency Fund Protection',
          _wEmergency,
          (v) => setState(() => _wEmergency = v),
        ),
        slider(
          'Immediate Liquidity',
          _wLiquidity,
          (v) => setState(() => _wLiquidity = v),
        ),
        slider(
          'Stress-Test Resilience',
          _wStress,
          (v) => setState(() => _wStress = v),
        ),
      ],
    );
  }

  Widget _stepResults() {
    final res = _result;
    if (res == null) {
      return const EmptyStateView(
        icon: Icons.tune_rounded,
        title: 'No Simulation Yet',
        message: 'Complete steps 1–6 and tap Optimise Strategies.',
      );
    }
    final strategies = List<Map<String, dynamic>>.from(
      (res['strategies'] as List? ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final selected = strategies.isNotEmpty
        ? strategies[_selectedStratIdx.clamp(0, strategies.length - 1)]
        : null;
    final suggestions = List<String>.from(
      (res['suggestions_if_infeasible'] as List? ?? []).map(
        (e) => e.toString(),
      ),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        MetricGrid(
          children: [
            MetricCard(
              title: 'Feasible Plans',
              value: '${res['feasible_count']} / ${res['total_strategies']}',
              subtitle:
                  'Searched ${(res['search_stats'] as Map?)?['combinations_evaluated'] ?? 0} combos in ${res['computation_ms']} ms',
              icon: Icons.check_circle_outline,
            ),
            MetricCard(
              title: 'Total Cost',
              value: AppFormatters.compactInr(
                res['total_purchase_cost'] as num?,
              ),
              subtitle:
                  'Capital: ${AppFormatters.compactInr(res['available_capital'] as num?)}',
              icon: Icons.shopping_bag_outlined,
              color: AppColors.accent,
            ),
          ],
        ),
        const SizedBox(height: 12),
        if (suggestions.isNotEmpty) ...[
          Card(
            color: AppColors.warning.withValues(alpha: 0.12),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: suggestions
                    .map(
                      (s) => Padding(
                        padding: const EdgeInsets.only(bottom: 4),
                        child: Text(
                          '• $s',
                          style: const TextStyle(fontSize: 12.5),
                        ),
                      ),
                    )
                    .toList(),
              ),
            ),
          ),
          const SizedBox(height: 12),
        ],
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            FilledButton.icon(
              style: FilledButton.styleFrom(minimumSize: const Size(150, 42)),
              onPressed: _explaining ? null : _explainPlan,
              icon: const Icon(Icons.auto_awesome_rounded, size: 17),
              label: Text(_explaining ? 'Explaining...' : 'Explain with AI'),
            ),
            OutlinedButton.icon(
              style: OutlinedButton.styleFrom(minimumSize: const Size(130, 42)),
              onPressed: _exportingPdf ? null : _exportPdf,
              icon: const Icon(Icons.picture_as_pdf_outlined, size: 17),
              label: const Text('PDF Report'),
            ),
          ],
        ),
        if (_explanation != null) ...[
          const SizedBox(height: 12),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  StatusPill(
                    label: _explanation!['mode'] == 'gemini'
                        ? 'Gemini AI Explanation'
                        : 'Verified Calculation Mode',
                    color: _explanation!['mode'] == 'gemini'
                        ? AppColors.accent
                        : AppColors.info,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    _explanation!['explanation'].toString(),
                    style: const TextStyle(fontSize: 13, height: 1.4),
                  ),
                ],
              ),
            ),
          ),
        ],
        const SizedBox(height: 16),
        const SectionHeader(title: 'Post-Tax Net Worth Comparison'),
        const SizedBox(height: 8),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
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
                        getTitlesWidget: (v, _) => Text(
                          AppFormatters.compactInr(v),
                          style: const TextStyle(fontSize: 9.5),
                        ),
                      ),
                    ),
                    bottomTitles: AxisTitles(
                      sideTitles: SideTitles(
                        showTitles: true,
                        getTitlesWidget: (idx, _) {
                          final i = idx.toInt();
                          if (i < 0 || i >= strategies.length || i >= 8) {
                            return const SizedBox.shrink();
                          }
                          final k = strategies[i]['strategy_key']
                              .toString()
                              .split('_')
                              .first;
                          return Padding(
                            padding: const EdgeInsets.only(top: 4),
                            child: Text(
                              k,
                              style: const TextStyle(
                                fontSize: 10,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          );
                        },
                      ),
                    ),
                  ),
                  barGroups: List.generate(strategies.length.clamp(0, 8), (i) {
                    final s = strategies[i];
                    final nw =
                        ((s['outcomes']?['final_post_tax_net_worth'] as num?) ??
                                0)
                            .toDouble();
                    final feas = s['feasible'] == true;
                    return BarChartGroupData(
                      x: i,
                      barRods: [
                        BarChartRodData(
                          toY: nw > 0 ? nw : 0,
                          width: 14,
                          color: feas ? AppColors.primary : AppColors.expense,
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
        if (selected != null) ...[
          const SizedBox(height: 16),
          SectionHeader(title: 'Capital Split: ${selected['strategy_label']}'),
          const SizedBox(height: 8),
          _allocationDonut(selected),
        ],
        const SizedBox(height: 16),
        const SectionHeader(
          title: 'All Strategies (Tap to Inspect Allocation)',
        ),
        const SizedBox(height: 6),
        ...strategies.asMap().entries.map((entry) {
          final i = entry.key;
          final s = entry.value;
          final feas = s['feasible'] == true;
          final loan = s['loan_summary'] as Map? ?? {};
          final inv = s['investment_summary'] as Map? ?? {};
          final out = s['outcomes'] as Map? ?? {};
          final be = s['break_even'] as Map?;
          final viol = List<String>.from(
            (s['violations'] as List? ?? []).map((e) => e.toString()),
          );
          return Card(
            margin: const EdgeInsets.only(bottom: 10),
            child: InkWell(
              borderRadius: BorderRadius.circular(16),
              onTap: () => setState(() => _selectedStratIdx = i),
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            s['strategy_label'].toString(),
                            style: const TextStyle(
                              fontWeight: FontWeight.w700,
                              fontSize: 14,
                            ),
                          ),
                        ),
                        StatusPill(
                          label: feas
                              ? (s['is_pareto_efficient'] == true
                                    ? 'Pareto'
                                    : 'Feasible')
                              : 'Blocked',
                          color: feas ? AppColors.income : AppColors.expense,
                        ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'EMI: ${AppFormatters.inr(loan['monthly_emi'] as num?, decimals: false)} • APR: ${loan['effective_apr_pct']}% • Cost: ${AppFormatters.compactInr(loan['total_borrowing_cost'] as num?)}',
                      style: const TextStyle(fontSize: 12),
                    ),
                    Text(
                      'Post-Tax NW: ${AppFormatters.compactInr(out['final_post_tax_net_worth'] as num?)} • Real NW: ${AppFormatters.compactInr(out['inflation_adjusted_net_worth'] as num?)} • Score: ${s['weighted_score']}',
                      style: const TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    if (be != null &&
                        be['break_even_annual_return_pct'] != null)
                      Text(
                        'Break-even gross return: ${be['break_even_annual_return_pct']}% p.a.',
                        style: const TextStyle(
                          fontSize: 11.5,
                          color: AppColors.info,
                        ),
                      ),
                    if (inv['swp_depletion_month'] != null)
                      Text(
                        'SWP depletes in month ${inv['swp_depletion_month']} (shortfall: ${AppFormatters.compactInr(inv['swp_shortfall'] as num?)})',
                        style: const TextStyle(
                          fontSize: 11.5,
                          color: AppColors.expense,
                        ),
                      ),
                    if (viol.isNotEmpty) ...[
                      const SizedBox(height: 4),
                      ...viol.map(
                        (v) => Text(
                          '⚠ $v',
                          style: const TextStyle(
                            fontSize: 11.5,
                            color: AppColors.expense,
                          ),
                        ),
                      ),
                    ],
                    ExpansionTile(
                      tilePadding: EdgeInsets.zero,
                      childrenPadding: const EdgeInsets.only(bottom: 4),
                      title: const Text(
                        'Detailed Breakdown (Interest, Gains, Principal, Tax)',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      children: [
                        _kv(
                          'Loan Interest Paid',
                          AppFormatters.inr(
                            loan['total_interest'] as num?,
                            decimals: false,
                          ),
                        ),
                        _kv(
                          'Upfront Fees',
                          AppFormatters.inr(
                            loan['upfront_fees'] as num?,
                            decimals: false,
                          ),
                        ),
                        _kv(
                          'Investment Contributions',
                          AppFormatters.inr(
                            inv['total_contributions'] as num?,
                            decimals: false,
                          ),
                        ),
                        _kv(
                          'Gross Investment Gains',
                          AppFormatters.inr(
                            inv['gross_investment_gains'] as num?,
                            decimals: false,
                          ),
                        ),
                        if (((inv['total_swp_withdrawn'] as num?) ?? 0) >
                            0) ...[
                          _kv(
                            'SWP Return Component',
                            AppFormatters.inr(
                              inv['swp_gain_component'] as num?,
                              decimals: false,
                            ),
                          ),
                          _kv(
                            'SWP Principal Consumed',
                            AppFormatters.inr(
                              inv['swp_principal_consumed'] as num?,
                              decimals: false,
                            ),
                          ),
                        ],
                        _kv(
                          'Estimated Taxes',
                          AppFormatters.inr(
                            inv['total_taxes_estimated'] as num?,
                            decimals: false,
                          ),
                        ),
                        if (((inv['total_fd_tds_194a'] as num?) ?? 0) > 0)
                          _kv(
                            'FD TDS (Sec 194A, separate)',
                            AppFormatters.inr(
                              inv['total_fd_tds_194a'] as num?,
                              decimals: false,
                            ),
                          ),
                        if (((inv['loan_tax_savings_old_regime'] as num?) ??
                                0) >
                            0)
                          _kv(
                            'Old-Regime 24(b)/80E Saved',
                            AppFormatters.inr(
                              inv['loan_tax_savings_old_regime'] as num?,
                              decimals: false,
                            ),
                          ),
                        if (be != null &&
                            be['incremental_wealth_benefit'] != null)
                          _kv(
                            'Incremental Benefit vs Cash',
                            AppFormatters.inr(
                              be['incremental_wealth_benefit'] as num?,
                              decimals: false,
                            ),
                          ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          );
        }),
        const SizedBox(height: 8),
        DisclaimerChip(
          text:
              res['disclaimer']?.toString() ??
              'Simulations are educational estimates, not guaranteed outcomes.',
        ),
      ],
    );
  }

  Widget _allocationDonut(Map<String, dynamic> strat) {
    final alloc = strat['allocation'] as Map? ?? {};
    final items = [
      (
        'Down Payment',
        ((alloc['down_payment'] as num?) ?? 0).toDouble(),
        AppColors.primary,
      ),
      (
        'Emergency',
        ((alloc['emergency_reserve'] as num?) ?? 0).toDouble(),
        AppColors.income,
      ),
      ('FD', ((alloc['fd_initial'] as num?) ?? 0).toDouble(), AppColors.info),
      (
        'Mutual Fund',
        ((alloc['lump_sum_initial'] as num?) ?? 0).toDouble(),
        AppColors.accent,
      ),
      (
        'SWP Corpus',
        ((alloc['swp_initial'] as num?) ?? 0).toDouble(),
        AppColors.warning,
      ),
      (
        'Liquid Cash',
        ((alloc['residual_cash'] as num?) ?? 0).toDouble(),
        AppColors.mutedLight,
      ),
    ].where((e) => e.$2 > 0).toList();
    if (items.isEmpty) {
      return const Card(
        child: Padding(
          padding: EdgeInsets.all(14),
          child: Text('No initial capital allocated.'),
        ),
      );
    }
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          children: [
            SizedBox(
              height: 150,
              child: PieChart(
                PieChartData(
                  centerSpaceRadius: 34,
                  sectionsSpace: 2,
                  sections: items
                      .map(
                        (e) => PieChartSectionData(
                          value: e.$2,
                          color: e.$3,
                          radius: 32,
                          title: '',
                        ),
                      )
                      .toList(),
                ),
              ),
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 10,
              runSpacing: 6,
              children: items
                  .map(
                    (e) => Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Container(
                          width: 9,
                          height: 9,
                          decoration: BoxDecoration(
                            color: e.$3,
                            shape: BoxShape.circle,
                          ),
                        ),
                        const SizedBox(width: 4),
                        Text(
                          '${e.$1}: ${AppFormatters.compactInr(e.$2)}',
                          style: const TextStyle(
                            fontSize: 11.5,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ],
                    ),
                  )
                  .toList(),
            ),
          ],
        ),
      ),
    );
  }

  Widget _kv(String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Flexible(
            child: Text(
              label,
              style: TextStyle(
                fontSize: 11.5,
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
            ),
          ),
          Text(
            value,
            style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700),
          ),
        ],
      ),
    );
  }
}

class _SavedSimulationsSheet extends StatefulWidget {
  const _SavedSimulationsSheet({required this.api, required this.onLoad});

  final dynamic api;
  final ValueChanged<Map<String, dynamic>> onLoad;

  @override
  State<_SavedSimulationsSheet> createState() => _SavedSimulationsSheetState();
}

class _SavedSimulationsSheetState extends State<_SavedSimulationsSheet> {
  List<Map<String, dynamic>> _items = [];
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
      final res =
          await widget.api.get('/planner/simulations') as Map<String, dynamic>;
      final list = List<Map<String, dynamic>>.from(
        (res['items'] as List? ?? []).map(
          (e) => Map<String, dynamic>.from(e as Map),
        ),
      );
      if (mounted) {
        setState(() {
          _items = list;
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

  Future<void> _delete(String id) async {
    final ok = await confirmDestructiveAction(
      context,
      title: 'Delete Saved Simulation',
      message:
          'Remove this simulation from your history? Your real accounts are unaffected.',
    );
    if (!ok || !mounted) return;
    await widget.api.delete('/planner/simulations/$id');
    _load();
  }

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: SizedBox(
        height: MediaQuery.of(context).size.height * 0.65,
        child: Column(
          children: [
            const Padding(
              padding: EdgeInsets.fromLTRB(16, 16, 16, 8),
              child: SectionHeader(title: 'Saved Simulations'),
            ),
            const Divider(height: 1),
            Expanded(
              child: _loading
                  ? const LoadingSkeletonList(count: 3)
                  : _error != null
                  ? ErrorBannerView(message: _error!, onRetry: _load)
                  : _items.isEmpty
                  ? const EmptyStateView(
                      icon: Icons.history_rounded,
                      title: 'No Saved Simulations',
                      message:
                          'Run an optimisation and tap the bookmark icon to save it here.',
                    )
                  : ListView.separated(
                      padding: const EdgeInsets.all(16),
                      itemCount: _items.length,
                      separatorBuilder: (_, _) => const SizedBox(height: 8),
                      itemBuilder: (_, i) {
                        final s = _items[i];
                        final inputs = Map<String, dynamic>.from(
                          s['inputs'] as Map? ?? {},
                        );
                        return Card(
                          child: ListTile(
                            title: Text(
                              s['title']?.toString() ?? 'Simulation',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            subtitle: Text(
                              'Feasible: ${s['feasible_count'] ?? 0} • Horizon: ${s['horizon_months'] ?? 0}m',
                              style: const TextStyle(fontSize: 12),
                            ),
                            trailing: IconButton(
                              icon: const Icon(
                                Icons.delete_outline_rounded,
                                color: AppColors.expense,
                              ),
                              onPressed: () => _delete(s['id'].toString()),
                            ),
                            onTap: inputs.isNotEmpty
                                ? () => widget.onLoad(inputs)
                                : null,
                          ),
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
