import 'dart:async';
import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../core/validators/validators.dart';
import '../../l10n/app_strings.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';
import '../../shared/widgets/slider_number_field.dart';
import '../analytics/analytics_screens.dart';
import '../intelligent/intelligent_screens.dart';
import 'financial_education_widgets.dart';
import 'financial_glossary_screen.dart';
import 'integrated_tools_sheets.dart';
import 'smart_purchase_planner_screen.dart';

class PlannerHubScreen extends StatelessWidget {
  const PlannerHubScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final exp = context.watch<ExperienceController>();
    final lang = exp.languageCode;
    final isAdv = exp.isAdvancedMode;
    final muted = Theme.of(context).colorScheme.onSurfaceVariant;

    Widget tile(
      IconData icon,
      String title,
      String sub,
      Color color,
      Widget screen,
    ) {
      return Card(
        margin: const EdgeInsets.only(bottom: 10),
        child: ListTile(
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 16,
            vertical: 8,
          ),
          leading: Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: color.withValues(alpha: 0.14),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Icon(icon, color: color),
          ),
          title: Text(
            title,
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
          subtitle: Text(sub, style: TextStyle(fontSize: 12.5, color: muted)),
          trailing: const Icon(Icons.chevron_right_rounded),
          onTap: () => Navigator.push(
            context,
            MaterialPageRoute(builder: (_) => screen),
          ),
        ),
      );
    }

    return Scaffold(
      appBar: AppBar(title: Text(AppStrings.t(lang, 'plannerTitle'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // Beginner vs Advanced Experience Switcher
          SizedBox(
            width: double.infinity,
            child: SegmentedButton<bool>(
              segments: [
                ButtonSegment(
                  value: false,
                  icon: const Icon(Icons.emoji_objects_outlined, size: 17),
                  label: Text(AppStrings.t(lang, 'beginnerMode')),
                ),
                ButtonSegment(
                  value: true,
                  icon: const Icon(Icons.tune_rounded, size: 17),
                  label: Text(AppStrings.t(lang, 'advancedMode')),
                ),
              ],
              selected: {isAdv},
              onSelectionChanged: (s) => exp.setAdvancedMode(s.first),
            ),
          ),
          const SizedBox(height: 6),
          Text(
            isAdv
                ? 'Showing full loan structures, tax rules, APR, break-even return & custom priority weights.'
                : 'Simple, guided language with helpful examples. Switch to Advanced Mode anytime without losing inputs.',
            style: TextStyle(fontSize: 12, color: muted),
          ),
          const SizedBox(height: 14),

          const SectionHeader(title: 'What would you like to do?'),
          const SizedBox(height: 6),
          Card(
            margin: const EdgeInsets.only(bottom: 10),
            color: AppColors.primary,
            child: InkWell(
              borderRadius: BorderRadius.circular(16),
              onTap: () => Navigator.push(
                context,
                MaterialPageRoute(
                  builder: (_) => const SmartPurchasePlannerScreen(),
                ),
              ),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Row(
                  children: [
                    Container(
                      padding: const EdgeInsets.all(11),
                      decoration: BoxDecoration(
                        color: Colors.white.withValues(alpha: 0.16),
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: const Icon(
                        Icons.auto_awesome_motion_rounded,
                        color: Colors.white,
                        size: 26,
                      ),
                    ),
                    const SizedBox(width: 14),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            AppStrings.t(lang, 'planPurchase'),
                            style: const TextStyle(
                              color: Colors.white,
                              fontWeight: FontWeight.w800,
                              fontSize: 15.5,
                            ),
                          ),
                          const SizedBox(height: 3),
                          Text(
                            isAdv
                                ? '7-step Smart Purchase & Wealth Planner comparing Strategies A–L, 11 loan types, tax rules, break-even & Pareto frontier.'
                                : 'Smart Purchase & Wealth Planner — simple step-by-step guide to compare paying cash, taking a loan, or saving more.',
                            style: TextStyle(
                              color: Colors.white.withValues(alpha: 0.88),
                              fontSize: 12.5,
                              height: 1.3,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const Icon(
                      Icons.chevron_right_rounded,
                      color: Colors.white,
                    ),
                  ],
                ),
              ),
            ),
          ),
          tile(
            Icons.calculate_rounded,
            AppStrings.t(lang, 'checkAffordability'),
            isAdv
                ? 'EMI, amortisation schedule, prepayment savings & affordability analysis'
                : 'See safe monthly loan payment (EMI) ranges using your income and expenses',
            AppColors.info,
            const LoanPlannerScreen(),
          ),
          tile(
            Icons.trending_up_rounded,
            AppStrings.t(lang, 'growSavings'),
            isAdv
                ? 'FD, RD, SIP, Step-up SIP, STP, SWP, Lump Sum, FD Ladder, Bond & Govt schemes'
                : 'Compare safe bank deposits (FD/RD) and regular investments (SIP/Step-up)',
            AppColors.accent,
            const InvestmentCalculatorsScreen(initialMode: 'sip'),
          ),
          tile(
            Icons.payments_outlined,
            AppStrings.t(lang, 'regIncomeGoalTitle'),
            AppStrings.t(lang, 'regIncomeGoalSub'),
            AppColors.primaryLight,
            const InvestmentCalculatorsScreen(initialMode: 'swp'),
          ),
          tile(
            Icons.savings_outlined,
            AppStrings.t(lang, 'reduceLoan'),
            'See how paying a little extra early lowers total interest and repayment period',
            AppColors.primaryLight,
            const LoanPlannerScreen(),
          ),
          tile(
            Icons.elderly_rounded,
            AppStrings.t(lang, 'retGoalTitle'),
            AppStrings.t(lang, 'retGoalSub'),
            AppColors.primary,
            const GoalsScreen(initialTool: 'retirement'),
          ),
          tile(
            Icons.child_care_rounded,
            AppStrings.t(lang, 'childGoalTitle'),
            AppStrings.t(lang, 'childGoalSub'),
            AppColors.info,
            const GoalsScreen(initialTool: 'child'),
          ),
          tile(
            Icons.flag_rounded,
            AppStrings.t(lang, 'planGoal'),
            'Set a target amount and date to find out how much to save each month',
            AppColors.income,
            const GoalsScreen(),
          ),
          tile(
            Icons.account_balance_wallet_outlined,
            AppStrings.t(lang, 'manageMonthlySpendGoal'),
            AppStrings.t(lang, 'manageMonthlySpendSub'),
            AppColors.primary,
            const BudgetPlannerScreen(),
          ),
          tile(
            Icons.shield_outlined,
            AppStrings.t(lang, 'safeToSpendGoal'),
            AppStrings.t(lang, 'safeToSpendGoalSub'),
            AppColors.accent,
            const SafeToSpendScreen(),
          ),
          tile(
            Icons.pie_chart_outline_rounded,
            AppStrings.t(lang, 'understandRiskGoal'),
            AppStrings.t(lang, 'understandRiskSub'),
            AppColors.warning,
            const PortfolioRiskScreen(),
          ),
          const SizedBox(height: 6),
          const SectionHeader(title: 'Safety, Health & Learning'),
          const SizedBox(height: 6),
          tile(
            Icons.calendar_month_rounded,
            'Predictive Financial Calendar',
            'Track upcoming salary, EMIs, recurring bills, FD maturities & shortfall dates',
            AppColors.info,
            const FinancialCalendarScreen(),
          ),
          tile(
            Icons.favorite_outline_rounded,
            AppStrings.t(lang, 'understandHealth'),
            'Simple 0–100 financial health check with clear ways to improve',
            AppColors.primaryLight,
            const FinancialHealthScreen(),
          ),
          tile(
            Icons.health_and_safety_outlined,
            AppStrings.t(lang, 'prepareEmergencies'),
            'Plan protected safety money for unexpected bills or job breaks',
            AppColors.income,
            const GoalsScreen(),
          ),
          tile(
            Icons.thunderstorm_outlined,
            isAdv
                ? 'Financial Stress Testing'
                : 'Check what happens during tough times',
            'Simulate salary cuts, job loss, medical bills, rate hikes & market drops',
            AppColors.warning,
            const StressTestingScreen(),
          ),
          tile(
            Icons.auto_graph_rounded,
            AppStrings.t(lang, 'predictExpenses'),
            isAdv
                ? 'Chronological Moving Average, Ridge Linear & Random Forest forecasts'
                : 'Estimate upcoming monthly spending from your past records',
            AppColors.info,
            const ExpenseForecastScreen(),
          ),
          tile(
            Icons.tune_rounded,
            isAdv
                ? 'Quick Strategy Optimiser (A–F)'
                : 'Quickly compare loan vs saving plans',
            'Fast comparison of higher down payment, FD, SIP, SWP & loan prepayment',
            AppColors.accent,
            const OptimisationScreen(),
          ),
          tile(
            Icons.menu_book_outlined,
            AppStrings.t(lang, 'learnConcepts'),
            'Offline glossary explaining EMI, FD, RD, SIP, SWP, APR, taxes & risk in plain English',
            AppColors.primary,
            const FinancialGlossaryScreen(),
          ),
        ],
      ),
    );
  }
}

class LoanPlannerScreen extends StatefulWidget {
  const LoanPlannerScreen({super.key});

  @override
  State<LoanPlannerScreen> createState() => _LoanPlannerScreenState();
}

class _LoanPlannerScreenState extends State<LoanPlannerScreen> {
  final _formKey = GlobalKey<FormState>();
  final _costCtrl = TextEditingController(text: '1000000');
  final _dpCtrl = TextEditingController(text: '200000');
  final _rateCtrl = TextEditingController(text: '9.2');
  final _tenureCtrl = TextEditingController(text: '60');
  final _prepayCtrl = TextEditingController(text: '0');
  Map<String, dynamic>? _loanRes;
  Map<String, dynamic>? _affRes;
  bool _busy = false;
  String? _error;
  Timer? _debounce;
  int _reqSeq = 0;

  @override
  void dispose() {
    _debounce?.cancel();
    _costCtrl.dispose();
    _dpCtrl.dispose();
    _rateCtrl.dispose();
    _tenureCtrl.dispose();
    _prepayCtrl.dispose();
    super.dispose();
  }

  void _scheduleCalc() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 450), () {
      if (mounted) _calculate(isAuto: true);
    });
  }

  Future<void> _calculate({bool isAuto = false}) async {
    final cost = AppValidators.parseFiniteAmount(_costCtrl.text);
    final dp = AppValidators.parseFiniteAmount(_dpCtrl.text) ?? 0;
    final rate = AppValidators.parseFiniteAmount(_rateCtrl.text);
    final tenure = int.tryParse(_tenureCtrl.text.trim());
    if (cost == null ||
        cost <= 0 ||
        dp < 0 ||
        dp > cost ||
        rate == null ||
        rate < 0 ||
        rate > 40 ||
        tenure == null ||
        tenure < 1 ||
        tenure > 360) {
      if (!isAuto) {
        setState(
          () => _error =
              'Check your values: down payment must be ≤ purchase cost, rate 0–40%, and tenure 1–360 months.',
        );
      }
      return;
    }
    final seq = ++_reqSeq;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final api = context.read<AuthController>().api;
      final res =
          await api.post(
                '/loans/calculate',
                data: {
                  'purchase_amount': cost,
                  'down_payment': dp,
                  'annual_interest_rate': rate,
                  'tenure_months': tenure,
                  'monthly_prepayment':
                      AppValidators.parseFiniteAmount(_prepayCtrl.text) ?? 0,
                },
              )
              as Map<String, dynamic>;
      final aff =
          await api.post(
                '/loans/affordability',
                data: {
                  'proposed_emi': res['monthly_emi'],
                  'proposed_principal': res['loan_principal'],
                  'down_payment': res['down_payment'],
                },
              )
              as Map<String, dynamic>;
      if (mounted && seq == _reqSeq) {
        setState(() {
          _loanRes = res;
          _affRes = aff;
        });
      }
    } catch (e) {
      if (mounted && seq == _reqSeq) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted && seq == _reqSeq) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final sched = List<Map<String, dynamic>>.from(
      ((_loanRes?['schedule'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    return Scaffold(
      appBar: AppBar(title: const Text('Smart Loan Planner')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const ProductExplainerCard(
            termKey: 'emi',
            subtitleOverride:
                'Understand principal, interest, down payment, tenure & prepayment first',
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(140, 40),
                ),
                onPressed: () => showFlatVsReducingSheet(context),
                icon: const Icon(Icons.compare_arrows_rounded, size: 18),
                label: const Text('Flat vs Reducing'),
              ),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(140, 40),
                ),
                onPressed: () => showCreditCardPayoffSheet(context),
                icon: const Icon(Icons.credit_card_outlined, size: 18),
                label: const Text('Credit Card Payoff'),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Form(
            key: _formKey,
            child: Column(
              children: [
                SliderNumberField(
                  label: 'What is the total purchase cost?',
                  controller: _costCtrl,
                  min: 50000,
                  max: 10000000,
                  step: 25000,
                  prefixText: '₹ ',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleCalc();
                  },
                ),
                SliderNumberField(
                  label: 'How much can you pay upfront (down payment)?',
                  controller: _dpCtrl,
                  min: 0,
                  max: math.max(
                    100000,
                    AppValidators.parseFiniteAmount(_costCtrl.text) ?? 1000000,
                  ),
                  step: 10000,
                  prefixText: '₹ ',
                  infoTermKey: 'down_payment',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleCalc();
                  },
                ),
                SliderNumberField(
                  label: 'Expected yearly interest rate (%)',
                  controller: _rateCtrl,
                  min: 0,
                  max: 24,
                  step: 0.1,
                  decimals: 1,
                  suffixText: '%',
                  infoTermKey: 'apr',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleCalc();
                  },
                ),
                SliderNumberField(
                  label: 'How many months do you want to repay?',
                  controller: _tenureCtrl,
                  min: 6,
                  max: 360,
                  step: 6,
                  suffixText: ' mo',
                  helperText:
                      '≈ ${(((int.tryParse(_tenureCtrl.text.trim()) ?? 60) / 12.0)).toStringAsFixed(1)} years',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleCalc();
                  },
                ),
                SliderNumberField(
                  label: 'Extra monthly prepayment (optional)',
                  controller: _prepayCtrl,
                  min: 0,
                  max: 100000,
                  step: 1000,
                  prefixText: '₹ ',
                  infoTermKey: 'loan_prepayment',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleCalc();
                  },
                ),
                const SizedBox(height: 6),
                FilledButton(
                  onPressed: _busy ? null : _calculate,
                  child: Text(
                    _busy
                        ? 'Updating simulation...'
                        : 'Calculate EMI & Affordability',
                  ),
                ),
                if (_busy && _loanRes != null) ...[
                  const SizedBox(height: 8),
                  const LinearProgressIndicator(minHeight: 3),
                ],
              ],
            ),
          ),
          if (_error != null) ...[
            const SizedBox(height: 10),
            Text(_error!, style: const TextStyle(color: AppColors.expense)),
          ],
          if (_loanRes != null) ...[
            const SizedBox(height: 16),
            MetricGrid(
              children: [
                MetricCard(
                  title: 'Monthly EMI',
                  value: AppFormatters.inr(
                    _loanRes!['monthly_emi'] as num?,
                    decimals: false,
                  ),
                  color: AppColors.primary,
                ),
                MetricCard(
                  title: 'Total Interest',
                  value: AppFormatters.compactInr(
                    _loanRes!['total_interest'] as num?,
                  ),
                  color: AppColors.expense,
                ),
                MetricCard(
                  title: 'Total Repayment',
                  value: AppFormatters.compactInr(
                    _loanRes!['total_repayment'] as num?,
                  ),
                  color: AppColors.secondary,
                ),
                MetricCard(
                  title: 'Actual Tenure',
                  value: '${_loanRes!['actual_tenure_months']} mo',
                  color: AppColors.info,
                ),
              ],
            ),
            if ((_loanRes!['prepayment_benefits']?['applied'] == true)) ...[
              const SizedBox(height: 10),
              Card(
                child: ListTile(
                  leading: const Icon(
                    Icons.savings_outlined,
                    color: AppColors.income,
                  ),
                  title: Text(
                    'Prepayment saves ${AppFormatters.inr(_loanRes!['prepayment_benefits']['interest_saved'] as num?, decimals: false)}',
                  ),
                  subtitle: Text(
                    'Loan finishes ${_loanRes!['prepayment_benefits']['months_saved']} month(s) earlier',
                  ),
                ),
              ),
            ],
            if (_affRes != null) ...[
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Affordability: ${_affRes!['label']}',
                        style: const TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 15,
                        ),
                      ),
                      const SizedBox(height: 6),
                      ...(_affRes!['reasons'] as List? ?? []).map(
                        (r) => Text(
                          '• $r',
                          style: const TextStyle(fontSize: 12.5),
                        ),
                      ),
                      const SizedBox(height: 6),
                      const Text(
                        'Note: Planning indicator only — not guaranteed loan approval.',
                        style: TextStyle(
                          fontSize: 11,
                          color: AppColors.mutedLight,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            LoanTimelineSection(loanRes: _loanRes!, schedule: sched),
          ],
        ],
      ),
    );
  }
}

class InvestmentCalculatorsScreen extends StatefulWidget {
  const InvestmentCalculatorsScreen({super.key, this.initialMode = 'sip'});

  final String initialMode;

  @override
  State<InvestmentCalculatorsScreen> createState() =>
      _InvestmentCalculatorsScreenState();
}

class _InvestmentCalculatorsScreenState
    extends State<InvestmentCalculatorsScreen> {
  late String _mode;
  String _govtScheme = 'ppf';
  final _amtCtrl = TextEditingController(text: '10000');
  final _wdCtrl = TextEditingController(text: '15000');
  final _rateCtrl = TextEditingController(text: '11');
  final _dstRateCtrl = TextEditingController(text: '11');
  final _stepCtrl = TextEditingController(text: '10');
  final _tenureCtrl = TextEditingController(text: '60');
  Map<String, dynamic>? _result;
  bool _busy = false;
  String? _error;
  Timer? _debounce;
  int _reqSeq = 0;

  @override
  void initState() {
    super.initState();
    _mode = widget.initialMode;
    if (_mode == 'govt') {
      _rateCtrl.clear();
    } else if (_mode == 'fd' || _mode == 'rd' || _mode == 'ladder') {
      _rateCtrl.text = '7.0';
    } else if (_mode == 'bond') {
      _rateCtrl.text = '8.0';
    }
    if (_mode == 'swp' || _mode == 'stp' || _mode == 'ladder') {
      _amtCtrl.text = '500000';
    }
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _amtCtrl.dispose();
    _wdCtrl.dispose();
    _rateCtrl.dispose();
    _dstRateCtrl.dispose();
    _stepCtrl.dispose();
    _tenureCtrl.dispose();
    super.dispose();
  }

  void _scheduleCalc() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 450), () {
      if (mounted) _calc(isAuto: true);
    });
  }

  Future<void> _calc({bool isAuto = false}) async {
    final amt = AppValidators.parseFiniteAmount(_amtCtrl.text);
    final rate = AppValidators.parseFiniteAmount(_rateCtrl.text) ?? 0;
    final tenure = int.tryParse(_tenureCtrl.text.trim());
    if (amt == null || amt <= 0 || tenure == null || tenure <= 0) {
      if (!isAuto) {
        setState(
          () => _error =
              'Enter a valid amount greater than ₹0 and tenure in months.',
        );
      }
      return;
    }
    final seq = ++_reqSeq;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final api = context.read<AuthController>().api;
      dynamic res;
      switch (_mode) {
        case 'fd':
          res = await api.post(
            '/investments/fd',
            data: {
              'principal': amt,
              'annual_interest_rate': rate,
              'tenure_months': tenure,
            },
          );
        case 'rd':
          res = await api.post(
            '/investments/rd',
            data: {
              'monthly_deposit': amt,
              'annual_interest_rate': rate,
              'tenure_months': tenure,
            },
          );
        case 'sip':
          res = await api.post(
            '/investments/sip',
            data: {
              'monthly_investment': amt,
              'expected_annual_return': rate,
              'tenure_months': tenure,
            },
          );
        case 'step_up':
          res = await api.post(
            '/investments/step-up-sip',
            data: {
              'monthly_investment': amt,
              'expected_annual_return': rate,
              'tenure_months': tenure,
              'annual_step_up_percent':
                  AppValidators.parseFiniteAmount(_stepCtrl.text) ?? 10,
            },
          );
        case 'stp':
          res = await api.post(
            '/investments/stp',
            data: {
              'source_initial_corpus': amt,
              'transfer_amount':
                  AppValidators.parseFiniteAmount(_wdCtrl.text) ?? 10000,
              'source_annual_return': rate,
              'destination_annual_return':
                  AppValidators.parseFiniteAmount(_dstRateCtrl.text) ?? 11,
              'tenure_months': tenure,
            },
          );
        case 'swp':
          res = await api.post(
            '/investments/swp',
            data: {
              'initial_corpus': amt,
              'monthly_withdrawal':
                  AppValidators.parseFiniteAmount(_wdCtrl.text) ?? 15000,
              'expected_annual_return': rate,
              'tenure_months': tenure,
            },
          );
        case 'lumpsum':
          res = await api.post(
            '/investments/lumpsum',
            data: {'principal': amt, 'tenure_years': tenure / 12.0},
          );
        case 'ladder':
          final part = amt / 3.0;
          res = await api.post(
            '/investments/fd-ladder',
            data: {
              'total_amount': amt,
              'rungs': [
                {
                  'amount': part,
                  'annual_interest_rate': rate,
                  'tenure_months': 12,
                },
                {
                  'amount': part,
                  'annual_interest_rate': rate + 0.3,
                  'tenure_months': 24,
                },
                {
                  'amount': amt - part * 2,
                  'annual_interest_rate': rate + 0.5,
                  'tenure_months': 36,
                },
              ],
              'reinvest_rate_pct': rate,
              'horizon_months': 36,
            },
          );
        case 'bond':
          res = await api.post(
            '/investments/bond',
            data: {
              'face_value': amt,
              'purchase_price':
                  AppValidators.parseFiniteAmount(_wdCtrl.text) ?? amt,
              'coupon_rate_pct': rate,
              'years_to_maturity': (tenure / 12.0).clamp(0.5, 50.0),
            },
          );
        case 'govt':
          res = await api.post(
            '/investments/govt-scheme',
            data: {
              'scheme_code': _govtScheme,
              'amount': amt,
              'tenure_months': tenure,
              if (_rateCtrl.text.trim().isNotEmpty)
                'annual_interest_rate_override': rate,
            },
          );
      }
      if (mounted && seq == _reqSeq) {
        setState(() {
          _result = Map<String, dynamic>.from(res as Map);
        });
      }
    } catch (e) {
      if (mounted && seq == _reqSeq) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted && seq == _reqSeq) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final lang = context.select<ExperienceController, String>(
      (e) => e.languageCode,
    );
    final labels = {
      'fd': 'Amount to deposit in FD',
      'rd': 'Monthly deposit amount',
      'sip': 'Regular monthly investment (SIP)',
      'step_up': 'Starting monthly SIP',
      'stp': 'Source fund amount to transfer from',
      'swp': 'How much to invest & withdraw monthly from',
      'lumpsum': 'One-time investment amount',
      'ladder': 'Total amount to split across 1/2/3-yr FDs',
      'bond': 'Bond face value',
      'govt': 'Deposit / annual contribution amount',
    };
    return Scaffold(
      appBar: AppBar(title: Text(AppStrings.t(lang, 'calcTitle'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: 'fd', label: Text('FD')),
                ButtonSegment(value: 'rd', label: Text('RD')),
                ButtonSegment(value: 'sip', label: Text('SIP')),
                ButtonSegment(value: 'step_up', label: Text('Step-up')),
                ButtonSegment(value: 'stp', label: Text('STP')),
                ButtonSegment(value: 'swp', label: Text('SWP')),
                ButtonSegment(value: 'lumpsum', label: Text('Lump')),
                ButtonSegment(value: 'ladder', label: Text('Ladder')),
                ButtonSegment(value: 'bond', label: Text('Bond')),
                ButtonSegment(value: 'govt', label: Text('Govt')),
              ],
              selected: {_mode},
              onSelectionChanged: (s) => setState(() {
                _mode = s.first;
                _result = null;
                _error = null;
                if (_mode == 'govt') {
                  _rateCtrl.clear();
                } else if (_rateCtrl.text.trim().isEmpty) {
                  _rateCtrl.text =
                      _mode == 'fd' || _mode == 'rd' || _mode == 'ladder'
                      ? '7.0'
                      : (_mode == 'bond' ? '8.0' : '11.0');
                }
              }),
            ),
          ),
          const SizedBox(height: 12),
          ProductExplainerCard(
            termKey: switch (_mode) {
              'fd' => 'fd',
              'rd' => 'rd',
              'sip' => 'sip',
              'step_up' => 'step_up_sip',
              'stp' => 'stp',
              'swp' => 'swp',
              'lumpsum' => 'mutual_funds',
              'ladder' => 'fd',
              'bond' => 'bonds',
              'govt' => 'taxation',
              _ => 'sip',
            },
            subtitleOverride: switch (_mode) {
              'fd' =>
                'One-time bank deposit earning agreed interest for a fixed period.',
              'rd' => 'Save a fixed amount monthly at agreed bank interest.',
              'sip' =>
                'Regular monthly mutual fund investment (market-linked, not guaranteed).',
              'step_up' =>
                'Increase your monthly SIP every year as your income grows.',
              'stp' =>
                'Move money gradually between funds — transfers are NOT fresh income.',
              'swp' =>
                'Withdraw regularly from an invested corpus (may consume principal).',
              'lumpsum' =>
                'One-time investment comparing conservative, moderate & optimistic scenarios.',
              'ladder' =>
                'Split savings across 1, 2 & 3-year FDs so funds mature regularly.',
              'bond' =>
                'Lend money for scheduled coupon interest & maturity repayment.',
              _ =>
                'Uses versioned official rules & verified small-savings rates.',
            },
          ),
          if (_mode == 'govt') ...[
            DropdownButtonFormField<String>(
              isExpanded: true,
              initialValue: _govtScheme,
              decoration: const InputDecoration(
                labelText: 'Government Small Savings Scheme',
              ),
              items: const [
                DropdownMenuItem(
                  value: 'ppf',
                  child: Text('PPF (Public Provident Fund)'),
                ),
                DropdownMenuItem(
                  value: 'po_rd',
                  child: Text('Post Office 5-Year RD'),
                ),
                DropdownMenuItem(
                  value: 'po_td_1y',
                  child: Text('Post Office 1-Year Time Deposit'),
                ),
                DropdownMenuItem(
                  value: 'po_td_5y',
                  child: Text('Post Office 5-Year Time Deposit'),
                ),
                DropdownMenuItem(
                  value: 'kvp',
                  child: Text('Kisan Vikas Patra (KVP)'),
                ),
                DropdownMenuItem(
                  value: 'nsc',
                  child: Text('National Savings Certificate (NSC)'),
                ),
                DropdownMenuItem(
                  value: 'ssy',
                  child: Text('Sukanya Samriddhi Yojana (SSY)'),
                ),
                DropdownMenuItem(
                  value: 'scss',
                  child: Text('Senior Citizens Savings (SCSS)'),
                ),
                DropdownMenuItem(
                  value: 'pomis',
                  child: Text('Post Office Monthly Income (POMIS)'),
                ),
              ],
              onChanged: (v) => setState(() => _govtScheme = v!),
            ),
            const SizedBox(height: 10),
          ],
          SliderNumberField(
            label: '${labels[_mode]}?',
            controller: _amtCtrl,
            min: (_mode == 'sip' || _mode == 'step_up' || _mode == 'rd')
                ? 500
                : 10000,
            max: (_mode == 'sip' || _mode == 'step_up' || _mode == 'rd')
                ? 100000
                : 5000000,
            step: (_mode == 'sip' || _mode == 'step_up' || _mode == 'rd')
                ? 500
                : 10000,
            prefixText: '₹ ',
            onChanged: (_) {
              setState(() {});
              _scheduleCalc();
            },
          ),
          if (_mode == 'swp' || _mode == 'stp' || _mode == 'bond')
            SliderNumberField(
              label: _mode == 'bond'
                  ? 'Purchase price per bond'
                  : (_mode == 'stp'
                        ? 'Monthly transfer amount'
                        : 'Monthly withdrawal amount'),
              controller: _wdCtrl,
              min: _mode == 'bond' ? 1000 : 1000,
              max: _mode == 'bond' ? 1000000 : 100000,
              step: 500,
              prefixText: '₹ ',
              onChanged: (_) {
                setState(() {});
                _scheduleCalc();
              },
            ),
          if (_mode == 'step_up')
            SliderNumberField(
              label: 'Yearly SIP increase (%)',
              controller: _stepCtrl,
              min: 0,
              max: 30,
              step: 1,
              decimals: 0,
              suffixText: '%',
              onChanged: (_) {
                setState(() {});
                _scheduleCalc();
              },
            ),
          if (_mode == 'stp')
            SliderNumberField(
              label: 'Destination fund assumed return (%)',
              controller: _dstRateCtrl,
              min: -10,
              max: 24,
              step: 0.5,
              decimals: 1,
              signed: true,
              suffixText: '%',
              onChanged: (_) {
                setState(() {});
                _scheduleCalc();
              },
            ),
          if (_mode != 'lumpsum')
            SliderNumberField(
              label: _mode == 'govt'
                  ? 'Optional rate override (% — blank uses official rate)'
                  : (_mode == 'bond'
                        ? 'Annual coupon rate (%)'
                        : (_mode == 'stp'
                              ? 'Source fund assumed return (%)'
                              : 'Expected yearly rate / return (%)')),
              controller: _rateCtrl,
              min:
                  (_mode == 'fd' ||
                      _mode == 'rd' ||
                      _mode == 'ladder' ||
                      _mode == 'govt')
                  ? 0
                  : -10,
              max: 24,
              step: 0.5,
              decimals: 1,
              signed:
                  _mode == 'sip' ||
                  _mode == 'step_up' ||
                  _mode == 'stp' ||
                  _mode == 'swp',
              suffixText: '%',
              onChanged: (_) {
                setState(() {});
                _scheduleCalc();
              },
            ),
          SliderNumberField(
            label: 'How many months do you want to continue?',
            controller: _tenureCtrl,
            min: 6,
            max: 360,
            step: 6,
            suffixText: ' mo',
            helperText:
                '≈ ${(((int.tryParse(_tenureCtrl.text.trim()) ?? 60) / 12.0)).toStringAsFixed(1)} years',
            onChanged: (_) {
              setState(() {});
              _scheduleCalc();
            },
          ),
          const SizedBox(height: 6),
          FilledButton(
            onPressed: _busy ? null : _calc,
            child: Text(
              _busy ? 'Updating projection...' : 'Calculate Projection',
            ),
          ),
          if (_busy && _result != null) ...[
            const SizedBox(height: 8),
            const LinearProgressIndicator(minHeight: 3),
          ],
          if (_error != null) ...[
            const SizedBox(height: 10),
            Text(_error!, style: const TextStyle(color: AppColors.expense)),
          ],
          if (_result != null) ...[
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: _result!.entries
                      .where(
                        (e) =>
                            e.value is num ||
                            e.value is String ||
                            e.value is bool,
                      )
                      .map(
                        (e) => Padding(
                          padding: const EdgeInsets.symmetric(vertical: 4),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Expanded(
                                child: Text(
                                  e.key.replaceAll('_', ' '),
                                  style: const TextStyle(
                                    color: AppColors.mutedLight,
                                    fontSize: 13,
                                  ),
                                ),
                              ),
                              Expanded(
                                child: Text(
                                  e.value is num &&
                                          !e.key.contains('pct') &&
                                          !e.key.contains('month') &&
                                          !e.key.contains('rate')
                                      ? AppFormatters.inr(e.value as num)
                                      : e.value.toString(),
                                  textAlign: TextAlign.end,
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      )
                      .toList(),
                ),
              ),
            ),
            if (_result!['scenarios'] is Map) ...[
              const SizedBox(height: 10),
              ...(_result!['scenarios'] as Map).entries.map((entry) {
                final sc = Map<String, dynamic>.from(entry.value as Map);
                return Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: ListTile(
                    title: Text(
                      '${entry.key.toString().toUpperCase()} (${sc['annual_return_pct']}%)',
                    ),
                    subtitle: Text(
                      'Real value (inflation-adjusted): ${AppFormatters.inr(sc['inflation_adjusted_value'] as num?, decimals: false)}',
                    ),
                    trailing: Text(
                      AppFormatters.compactInr(sc['projected_value'] as num?),
                      style: const TextStyle(
                        fontWeight: FontWeight.w800,
                        color: AppColors.primary,
                      ),
                    ),
                  ),
                );
              }),
            ],
            InvestmentTimelineSection(
              mode: _mode,
              result: _result!,
              tenureMonths: int.tryParse(_tenureCtrl.text.trim()) ?? 60,
              ratePct: AppValidators.parseFiniteAmount(_rateCtrl.text) ?? 0,
            ),
            const SizedBox(height: 10),
            const DisclaimerChip(
              text:
                  'Investment returns are projections based on user inputs — not guaranteed outcomes.',
            ),
          ],
        ],
      ),
    );
  }
}

class GoalsScreen extends StatefulWidget {
  const GoalsScreen({super.key, this.initialTool});

  final String? initialTool;

  @override
  State<GoalsScreen> createState() => _GoalsScreenState();
}

class _GoalsScreenState extends State<GoalsScreen> {
  List<Map<String, dynamic>> _goals = [];
  Map<String, dynamic>? _ef;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
    final tool = widget.initialTool;
    if (tool == 'retirement' || tool == 'child') {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        if (tool == 'retirement') {
          showRetirementPlannerSheet(context);
        } else {
          showChildGoalSheet(context);
        }
      });
    }
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final api = context.read<AuthController>().api;
      final res = await Future.wait([
        api.get('/goals'),
        api.get('/goals/emergency-fund'),
      ]);
      if (mounted) {
        setState(() {
          _goals = List<Map<String, dynamic>>.from(
            (res[0] as List).map((e) => Map<String, dynamic>.from(e as Map)),
          );
          _ef = Map<String, dynamic>.from(res[1] as Map);
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _addGoal() async {
    final nameCtrl = TextEditingController();
    final targetCtrl = TextEditingController();
    final savedCtrl = TextEditingController(text: '0');
    final dateCtrl = TextEditingController(
      text: '${DateTime.now().year + 3}-01-01',
    );
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Add Financial Goal'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: nameCtrl,
                decoration: const InputDecoration(labelText: 'Goal Name'),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: targetCtrl,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                  labelText: 'Target Amount (INR)',
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: savedCtrl,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(
                  labelText: 'Existing Savings (INR)',
                ),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: dateCtrl,
                decoration: const InputDecoration(
                  labelText: 'Target Date (YYYY-MM-DD)',
                ),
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
    );
    if (ok == true && mounted) {
      await context.read<AuthController>().api.post(
        '/goals',
        data: {
          'name': nameCtrl.text.trim(),
          'target_amount': double.tryParse(targetCtrl.text.trim()) ?? 100000,
          'existing_savings': double.tryParse(savedCtrl.text.trim()) ?? 0,
          'target_date': dateCtrl.text.trim(),
        },
      );
      _load();
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Goals & Emergency Fund')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _addGoal,
        icon: const Icon(Icons.add),
        label: const Text('Add Goal'),
      ),
      body: _loading
          ? const LoadingSkeletonList()
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                if (_ef != null)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Row(
                            children: [
                              Icon(
                                Icons.shield_rounded,
                                color: AppColors.primary,
                              ),
                              SizedBox(width: 8),
                              Text(
                                'Emergency Fund Target',
                                style: TextStyle(
                                  fontWeight: FontWeight.w800,
                                  fontSize: 15,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          Text(
                            'Target (${_ef!['selected_coverage_months']} mo): ${AppFormatters.inr(_ef!['emergency_fund_target'] as num?, decimals: false)}',
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                          Text(
                            'Current liquid savings: ${AppFormatters.inr(_ef!['current_liquid_savings'] as num?, decimals: false)} (${_ef!['months_covered'] ?? '—'} mo covered)',
                          ),
                          if (((_ef!['shortfall'] as num?) ?? 0) > 0)
                            Text(
                              'Shortfall: ${AppFormatters.inr(_ef!['shortfall'] as num?, decimals: false)}',
                              style: const TextStyle(
                                color: AppColors.warning,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    OutlinedButton.icon(
                      style: OutlinedButton.styleFrom(
                        minimumSize: const Size(140, 42),
                      ),
                      onPressed: () => showRetirementPlannerSheet(context),
                      icon: const Icon(Icons.elderly_rounded, size: 18),
                      label: const Text('Retirement Planner'),
                    ),
                    OutlinedButton.icon(
                      style: OutlinedButton.styleFrom(
                        minimumSize: const Size(140, 42),
                      ),
                      onPressed: () => showChildGoalSheet(context),
                      icon: const Icon(Icons.child_care_rounded, size: 18),
                      label: const Text('Child Future Plan'),
                    ),
                  ],
                ),
                const SizedBox(height: 16),
                SectionHeader(title: 'Financial Goals'),
                if (_goals.isEmpty)
                  const EmptyStateView(
                    icon: Icons.flag_outlined,
                    title: 'No Goals Yet',
                    message:
                        'Create savings goals for car, home, education, travel, or retirement.',
                  )
                else
                  ..._goals.map((g) {
                    final pct =
                        (((g['completion_percentage'] as num?) ?? 0) / 100.0)
                            .clamp(0.0, 1.0);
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
                                Expanded(
                                  child: Text(
                                    g['name'].toString(),
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w700,
                                      fontSize: 15,
                                    ),
                                  ),
                                ),
                                Text(
                                  '${g['completion_percentage']}%',
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.primary,
                                  ),
                                ),
                                IconButton(
                                  visualDensity: VisualDensity.compact,
                                  tooltip: 'Delete goal',
                                  icon: const Icon(
                                    Icons.delete_outline,
                                    size: 19,
                                    color: AppColors.expense,
                                  ),
                                  onPressed: () async {
                                    final auth = context.read<AuthController>();
                                    final ok = await confirmDestructiveAction(
                                      context,
                                      title: 'Delete Goal',
                                      message: 'Remove "${g['name']}"?',
                                    );
                                    if (ok && mounted) {
                                      await auth.api.delete(
                                        '/goals/${g['id']}',
                                      );
                                      _load();
                                    }
                                  },
                                ),
                              ],
                            ),
                            const SizedBox(height: 6),
                            LinearProgressIndicator(
                              value: pct,
                              minHeight: 7,
                              borderRadius: BorderRadius.circular(8),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              'Inflation-adj target: ${AppFormatters.compactInr(g['inflation_adjusted_target'] as num?)} • Save ${AppFormatters.compactInr(g['required_monthly_savings'] as num?)}/mo',
                              style: const TextStyle(fontSize: 12.5),
                            ),
                          ],
                        ),
                      ),
                    );
                  }),
              ],
            ),
    );
  }
}

class OptimisationScreen extends StatefulWidget {
  const OptimisationScreen({super.key});

  @override
  State<OptimisationScreen> createState() => _OptimisationScreenState();
}

class _OptimisationScreenState extends State<OptimisationScreen> {
  final _nameCtrl = TextEditingController(text: 'Planned Purchase');
  final _costCtrl = TextEditingController(text: '1000000');
  final _rateCtrl = TextEditingController(text: '9.2');
  final _tenureCtrl = TextEditingController(text: '60');
  final _fdCtrl = TextEditingController(text: '7.0');
  final _sipCtrl = TextEditingController(text: '11.0');
  String _pref = 'balanced';
  Map<String, dynamic>? _res;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _nameCtrl.dispose();
    _costCtrl.dispose();
    _rateCtrl.dispose();
    _tenureCtrl.dispose();
    _fdCtrl.dispose();
    _sipCtrl.dispose();
    super.dispose();
  }

  Future<void> _run() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/optimisation',
        data: {
          'purchase_name': _nameCtrl.text.trim(),
          'purchase_cost': double.parse(_costCtrl.text.trim()),
          'loan_annual_interest_rate': double.parse(_rateCtrl.text.trim()),
          'loan_tenure_months': int.parse(_tenureCtrl.text.trim()),
          'fd_annual_rate': double.parse(_fdCtrl.text.trim()),
          'sip_expected_return': double.parse(_sipCtrl.text.trim()),
          'preference': _pref,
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
    final strats = List<Map<String, dynamic>>.from(
      ((_res?['strategies'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    return Scaffold(
      appBar: AppBar(title: const Text('Strategy Optimiser (A–F)')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const DisclaimerChip(
            text:
                'Evaluates Strategies A–F against your actual liquid funds, income, expenses, and emergency reserve using identical capital and horizon.',
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _nameCtrl,
            decoration: const InputDecoration(labelText: 'Purchase Goal'),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: _costCtrl,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Purchase Cost (INR)',
              prefixText: '₹ ',
            ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _rateCtrl,
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                  ),
                  decoration: const InputDecoration(labelText: 'Loan Rate (%)'),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: TextField(
                  controller: _tenureCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'Tenure (mo)'),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _fdCtrl,
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                  ),
                  decoration: const InputDecoration(labelText: 'FD Rate (%)'),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: TextField(
                  controller: _sipCtrl,
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                  ),
                  decoration: const InputDecoration(
                    labelText: 'SIP Return (%)',
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          DropdownButtonFormField<String>(
            initialValue: _pref,
            decoration: const InputDecoration(
              labelText: 'Optimisation Priority',
            ),
            items: const [
              DropdownMenuItem(
                value: 'balanced',
                child: Text('Balanced Outcome'),
              ),
              DropdownMenuItem(
                value: 'lowest_borrowing_cost',
                child: Text('Lowest Borrowing Cost'),
              ),
              DropdownMenuItem(
                value: 'lowest_monthly_emi',
                child: Text('Lowest Monthly EMI'),
              ),
              DropdownMenuItem(
                value: 'maximum_liquidity',
                child: Text('Maximum Liquidity'),
              ),
              DropdownMenuItem(
                value: 'highest_net_worth',
                child: Text('Higher Projected Net Worth'),
              ),
              DropdownMenuItem(
                value: 'lower_risk',
                child: Text('Lower Financial Risk'),
              ),
            ],
            onChanged: (v) => setState(() => _pref = v!),
          ),
          const SizedBox(height: 14),
          FilledButton(
            onPressed: _busy ? null : _run,
            child: Text(
              _busy ? 'Optimising...' : 'Compare Financial Strategies',
            ),
          ),
          if (_error != null) ...[
            const SizedBox(height: 10),
            Text(_error!, style: const TextStyle(color: AppColors.expense)),
          ],
          if (_res != null) ...[
            const SizedBox(height: 16),
            Text(
              '${_res!['feasible_strategy_count']} / ${_res!['total_strategies_evaluated']} strategies satisfy all constraints',
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 10),
            if (strats.isNotEmpty) ...[
              Card(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(12, 16, 16, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Projected Net Worth Comparison',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 13.5,
                        ),
                      ),
                      const SizedBox(height: 12),
                      SizedBox(
                        height: 190,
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
                                    if (i < 0 || i >= strats.length) {
                                      return const SizedBox.shrink();
                                    }
                                    final key =
                                        strats[i]['strategy_key']?.toString() ??
                                        '';
                                    final lbl =
                                        key.startsWith('strategy_') &&
                                            key.length > 9
                                        ? key[9].toUpperCase()
                                        : '${i + 1}';
                                    return Padding(
                                      padding: const EdgeInsets.only(top: 6),
                                      child: Text(
                                        lbl,
                                        style: const TextStyle(
                                          fontSize: 11,
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                    );
                                  },
                                ),
                              ),
                            ),
                            barGroups: List.generate(strats.length, (i) {
                              final nw =
                                  ((strats[i]['outcome_at_horizon']?['projected_net_worth']
                                              as num?) ??
                                          0)
                                      .toDouble();
                              final feasible = strats[i]['feasible'] == true;
                              return BarChartGroupData(
                                x: i,
                                barRods: [
                                  BarChartRodData(
                                    toY: nw,
                                    width: 16,
                                    color: feasible
                                        ? AppColors.primary
                                        : AppColors.warning,
                                    borderRadius: BorderRadius.circular(5),
                                  ),
                                ],
                              );
                            }),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
            ],
            ...strats.map((s) {
              final feasible = s['feasible'] == true;
              final loan = Map<String, dynamic>.from(s['loan'] as Map);
              final alloc = Map<String, dynamic>.from(s['allocation'] as Map);
              final out = Map<String, dynamic>.from(
                s['outcome_at_horizon'] as Map,
              );
              return Card(
                margin: const EdgeInsets.only(bottom: 12),
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              s['strategy_name'].toString(),
                              style: const TextStyle(
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                          ),
                          StatusPill(
                            label: feasible ? 'Feasible' : 'Flagged',
                            color: feasible
                                ? AppColors.income
                                : AppColors.expense,
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        s['description'].toString(),
                        style: const TextStyle(
                          fontSize: 12.5,
                          color: AppColors.mutedLight,
                        ),
                      ),
                      const Divider(height: 18),
                      Text(
                        'Down Payment: ${AppFormatters.compactInr(alloc['down_payment'] as num?)} | Emergency: ${AppFormatters.compactInr(alloc['emergency_reserve'] as num?)} | FD: ${AppFormatters.compactInr(alloc['fd_allocation'] as num?)}',
                        style: const TextStyle(fontSize: 12),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'EMI: ${AppFormatters.inr(loan['monthly_emi'] as num?, decimals: false)}/mo | Total Interest: ${AppFormatters.compactInr(loan['total_interest_full_tenure'] as num?)}',
                        style: const TextStyle(
                          fontSize: 12.5,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      Text(
                        'Projected Net Worth @ horizon: ${AppFormatters.compactInr(out['projected_net_worth'] as num?)}',
                        style: const TextStyle(
                          fontSize: 12.5,
                          color: AppColors.primary,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      if (!feasible) ...[
                        const SizedBox(height: 6),
                        Text(
                          s['explanation'].toString(),
                          style: const TextStyle(
                            fontSize: 11.5,
                            color: AppColors.expense,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              );
            }),
          ],
        ],
      ),
    );
  }
}

class StressTestingScreen extends StatefulWidget {
  const StressTestingScreen({super.key});

  @override
  State<StressTestingScreen> createState() => _StressTestingScreenState();
}

class _StressTestingScreenState extends State<StressTestingScreen> {
  final _salCutCtrl = TextEditingController(text: '20');
  final _jobLossCtrl = TextEditingController(text: '0');
  final _expJumpCtrl = TextEditingController(text: '15');
  final _medCtrl = TextEditingController(text: '50000');
  final _rateHikeCtrl = TextEditingController(text: '1.5');
  final _mktLossCtrl = TextEditingController(text: '20');
  Map<String, dynamic>? _res;
  bool _busy = false;
  String? _error;
  Timer? _debounce;
  int _reqSeq = 0;

  @override
  void dispose() {
    _debounce?.cancel();
    _salCutCtrl.dispose();
    _jobLossCtrl.dispose();
    _expJumpCtrl.dispose();
    _medCtrl.dispose();
    _rateHikeCtrl.dispose();
    _mktLossCtrl.dispose();
    super.dispose();
  }

  void _scheduleRun() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 500), () {
      if (mounted) _run();
    });
  }

  Future<void> _run() async {
    final sal = (AppValidators.parseFiniteAmount(_salCutCtrl.text) ?? 0).clamp(
      0.0,
      100.0,
    );
    final jl = (AppValidators.parseFiniteAmount(_jobLossCtrl.text) ?? 0).clamp(
      0.0,
      12.0,
    );
    final ej = (AppValidators.parseFiniteAmount(_expJumpCtrl.text) ?? 0).clamp(
      0.0,
      200.0,
    );
    final med = (AppValidators.parseFiniteAmount(_medCtrl.text) ?? 0).clamp(
      0.0,
      10000000.0,
    );
    final rh = (AppValidators.parseFiniteAmount(_rateHikeCtrl.text) ?? 0).clamp(
      0.0,
      15.0,
    );
    final ml = (AppValidators.parseFiniteAmount(_mktLossCtrl.text) ?? 0).clamp(
      0.0,
      90.0,
    );
    final seq = ++_reqSeq;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/stress-test',
        data: {
          'name': 'Custom Stress Test',
          'duration_months': 12,
          'salary_reduction_percent': sal,
          'job_loss_months': jl.round(),
          'expense_increase_percent': ej,
          'medical_emergency_amount': med,
          'floating_rate_increase_pct': rh,
          'market_loss_percent': ml,
        },
      );
      if (mounted && seq == _reqSeq) {
        setState(() {
          _res = Map<String, dynamic>.from(res as Map);
        });
      }
    } catch (e) {
      if (mounted && seq == _reqSeq) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted && seq == _reqSeq) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Financial Stress Testing')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          SliderNumberField(
            label: 'Salary Reduction (%)',
            controller: _salCutCtrl,
            min: 0,
            max: 100,
            step: 5,
            suffixText: '%',
            onChanged: (_) {
              setState(() {});
              _scheduleRun();
            },
          ),
          SliderNumberField(
            label: 'Job Loss Duration (months)',
            controller: _jobLossCtrl,
            min: 0,
            max: 12,
            step: 1,
            suffixText: ' mo',
            onChanged: (_) {
              setState(() {});
              _scheduleRun();
            },
          ),
          SliderNumberField(
            label: 'Expense Increase (%)',
            controller: _expJumpCtrl,
            min: 0,
            max: 100,
            step: 5,
            suffixText: '%',
            onChanged: (_) {
              setState(() {});
              _scheduleRun();
            },
          ),
          SliderNumberField(
            label: 'Medical Emergency (INR)',
            controller: _medCtrl,
            min: 0,
            max: 500000,
            step: 10000,
            prefixText: '₹ ',
            onChanged: (_) {
              setState(() {});
              _scheduleRun();
            },
          ),
          SliderNumberField(
            label: 'Market Loss (%)',
            controller: _mktLossCtrl,
            min: 0,
            max: 60,
            step: 5,
            suffixText: '%',
            onChanged: (_) {
              setState(() {});
              _scheduleRun();
            },
          ),
          SliderNumberField(
            label: 'Floating Loan Rate Hike (%)',
            controller: _rateHikeCtrl,
            min: 0,
            max: 6,
            step: 0.25,
            decimals: 2,
            suffixText: '%',
            onChanged: (_) {
              setState(() {});
              _scheduleRun();
            },
          ),
          const SizedBox(height: 6),
          FilledButton(
            onPressed: _busy ? null : _run,
            child: Text(
              _busy ? 'Simulating...' : 'Run 12-Month Stress Simulation',
            ),
          ),
          if (_busy && _res != null) ...[
            const SizedBox(height: 8),
            const LinearProgressIndicator(minHeight: 3),
          ],
          if (_error != null) ...[
            const SizedBox(height: 10),
            Text(_error!, style: const TextStyle(color: AppColors.expense)),
          ],
          if (_res != null) ...[
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          _res!['risk_status'].toString(),
                          style: const TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        StatusPill(
                          label: _res!['sustainable'] == true
                              ? 'Survived'
                              : 'Depleted',
                          color: _res!['sustainable'] == true
                              ? AppColors.income
                              : AppColors.expense,
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Text(
                      'Financial Survival Duration: ${_res!['financial_survival_months']} / ${_res!['duration_months']} months',
                    ),
                    Text(
                      'Worst Monthly Surplus: ${AppFormatters.inr(_res!['worst_stressed_monthly_surplus'] as num?, decimals: false)}',
                    ),
                    Text(
                      'Total Cash-Flow Shortage: ${AppFormatters.inr(_res!['total_cash_flow_shortage'] as num?, decimals: false)}',
                    ),
                    Text(
                      'Ending Emergency Fund (Baseline): ${AppFormatters.compactInr(_res!['ending_emergency_fund_baseline'] as num?)}',
                    ),
                    Text(
                      'Ending Emergency Fund (Stressed): ${AppFormatters.compactInr(_res!['ending_emergency_fund_stressed'] as num?)}',
                    ),
                    Text(
                      'Revised Investment Corpus: ${AppFormatters.compactInr(_res!['revised_investment_corpus'] as num?)}',
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 10),
            if ((_res!['baseline_series'] as List?)?.isNotEmpty == true &&
                (_res!['stressed_series'] as List?)?.isNotEmpty == true) ...[
              Card(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(12, 16, 16, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Baseline vs Stressed Emergency Fund',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 13.5,
                        ),
                      ),
                      const SizedBox(height: 12),
                      SizedBox(
                        height: 190,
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
                                  getTitlesWidget: (v, _) => Text(
                                    'M${v.toInt()}',
                                    style: const TextStyle(fontSize: 9.5),
                                  ),
                                ),
                              ),
                            ),
                            lineBarsData: [
                              LineChartBarData(
                                color: AppColors.income,
                                barWidth: 2.5,
                                dotData: const FlDotData(show: false),
                                spots: [
                                  for (final p
                                      in (_res!['baseline_series'] as List))
                                    FlSpot(
                                      ((p['month'] as num?) ?? 0).toDouble(),
                                      ((p['emergency_fund'] as num?) ?? 0)
                                          .toDouble(),
                                    ),
                                ],
                              ),
                              LineChartBarData(
                                color: AppColors.expense,
                                barWidth: 2.5,
                                dotData: const FlDotData(show: false),
                                spots: [
                                  for (final p
                                      in (_res!['stressed_series'] as List))
                                    FlSpot(
                                      ((p['month'] as num?) ?? 0).toDouble(),
                                      ((p['emergency_fund'] as num?) ?? 0)
                                          .toDouble(),
                                    ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 10),
            ],
            DisclaimerChip(text: _res!['disclaimer'].toString()),
          ],
        ],
      ),
    );
  }
}
