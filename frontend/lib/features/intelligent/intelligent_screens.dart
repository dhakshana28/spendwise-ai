import 'dart:async';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:provider/provider.dart';

import '../../core/services/notification_service.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../core/validators/validators.dart';
import '../../l10n/app_strings.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';
import '../../shared/widgets/slider_number_field.dart';
import '../assistant/assistant_screen.dart';

Widget _aiHandoffButton(BuildContext context, String lang, String prompt) =>
    OutlinedButton.icon(
      style: OutlinedButton.styleFrom(minimumSize: const Size(160, 42)),
      icon: const Icon(Icons.auto_awesome_rounded, size: 17),
      label: Text(AppStrings.t(lang, 'explainWithAi')),
      onPressed: () => Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => AiAssistantScreen(initialPrompt: prompt),
        ),
      ),
    );

// ==============================================================================
// MODULE 12: AI SAFE-TO-SPEND ENGINE
// ==============================================================================
class SafeToSpendScreen extends StatefulWidget {
  const SafeToSpendScreen({super.key});

  @override
  State<SafeToSpendScreen> createState() => _SafeToSpendScreenState();
}

class _SafeToSpendScreenState extends State<SafeToSpendScreen> {
  final _salDayCtrl = TextEditingController(text: '1');
  final _unexpCtrl = TextEditingController(text: '0');
  final _newBuyCtrl = TextEditingController(text: '0');
  final _addEmiCtrl = TextEditingController(text: '0');
  final _incCutCtrl = TextEditingController(text: '0');
  final _extraInvCtrl = TextEditingController(text: '0');
  final _delayCtrl = TextEditingController(text: '0');
  Map<String, dynamic>? _data;
  bool _loading = true;
  bool _busy = false;
  String? _error;
  Timer? _debounce;
  int _reqSeq = 0;

  @override
  void initState() {
    super.initState();
    _recalc();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    for (final c in [
      _salDayCtrl,
      _unexpCtrl,
      _newBuyCtrl,
      _addEmiCtrl,
      _incCutCtrl,
      _extraInvCtrl,
      _delayCtrl,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  void _scheduleRecalc() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 450), () {
      if (mounted) _recalc();
    });
  }

  Future<void> _recalc() async {
    final seq = ++_reqSeq;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/safe-to-spend/calculate',
        data: {
          'salary_day_of_month': (int.tryParse(_salDayCtrl.text.trim()) ?? 1)
              .clamp(1, 31),
          'unexpected_expense':
              (AppValidators.parseFiniteAmount(_unexpCtrl.text) ?? 0).clamp(
                0.0,
                50000000.0,
              ),
          'new_purchase':
              (AppValidators.parseFiniteAmount(_newBuyCtrl.text) ?? 0).clamp(
                0.0,
                100000000.0,
              ),
          'additional_emi':
              (AppValidators.parseFiniteAmount(_addEmiCtrl.text) ?? 0).clamp(
                0.0,
                5000000.0,
              ),
          'income_reduction_pct':
              (AppValidators.parseFiniteAmount(_incCutCtrl.text) ?? 0).clamp(
                0.0,
                100.0,
              ),
          'extra_investment_monthly':
              (AppValidators.parseFiniteAmount(_extraInvCtrl.text) ?? 0).clamp(
                0.0,
                5000000.0,
              ),
          'delayed_salary_days': (int.tryParse(_delayCtrl.text.trim()) ?? 0)
              .clamp(0, 60),
        },
      );
      if (mounted && seq == _reqSeq) {
        setState(() {
          _data = Map<String, dynamic>.from(res as Map);
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted && seq == _reqSeq) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    } finally {
      if (mounted && seq == _reqSeq) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final lang = context.watch<ExperienceController>().languageCode;
    final d = _data;
    final breakdown = List<Map<String, dynamic>>.from(
      ((d?['reserved_breakdown'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final shortfall = ((d?['projected_shortfall'] as num?) ?? 0).toDouble();
    final aiPrompt = d == null
        ? 'How much can I spend today?'
        : 'Explain my Safe-to-Spend estimate: Available liquid cash '
              '${AppFormatters.inr(d['available_liquid_cash'] as num?, decimals: false)}, '
              'safe to spend today ${AppFormatters.inr(d['safe_to_spend_today'] as num?, decimals: false)}, '
              'monthly capacity ${AppFormatters.inr(d['remaining_monthly_capacity'] as num?, decimals: false)}, '
              'shortfall ${AppFormatters.inr(shortfall, decimals: false)}. '
              'What should I prioritise?';

    return Scaffold(
      appBar: AppBar(title: Text(AppStrings.t(lang, 'stsTitle'))),
      body: _loading
          ? const LoadingSkeletonList()
          : _error != null && d == null
          ? ErrorBannerView(message: _error!, onRetry: _recalc)
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Card(
                  color: shortfall > 0 ? AppColors.expense : AppColors.primary,
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          shortfall > 0
                              ? AppStrings.t(lang, 'stsShortfallHeading')
                              : AppStrings.t(lang, 'stsSafeToday'),
                          style: TextStyle(
                            color: Colors.white.withValues(alpha: 0.88),
                            fontSize: 12.5,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          AppFormatters.inr(
                            d!['safe_to_spend_today'] as num?,
                            decimals: false,
                          ),
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 34,
                            fontWeight: FontWeight.w900,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          d['summary_message']?.toString() ?? '',
                          style: TextStyle(
                            color: Colors.white.withValues(alpha: 0.92),
                            fontSize: 12.5,
                            height: 1.35,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
                if (_busy) ...[
                  const SizedBox(height: 6),
                  const LinearProgressIndicator(minHeight: 3),
                ],
                const SizedBox(height: 12),
                MetricGrid(
                  children: [
                    MetricCard(
                      title: AppStrings.t(lang, 'stsWeeklyCap'),
                      value: AppFormatters.compactInr(
                        d['remaining_weekly_capacity'] as num?,
                      ),
                      icon: Icons.calendar_view_week_rounded,
                    ),
                    MetricCard(
                      title: AppStrings.t(lang, 'stsMonthlyCap'),
                      value: AppFormatters.compactInr(
                        d['remaining_monthly_capacity'] as num?,
                      ),
                      icon: Icons.calendar_month_rounded,
                    ),
                    MetricCard(
                      title: AppStrings.t(lang, 'stsUntilPayday'),
                      value: AppFormatters.compactInr(
                        d['until_next_payday_capacity'] as num?,
                      ),
                      subtitle:
                          '${d['days_to_payday']} ${AppStrings.t(lang, 'stsDaysSuffix')}',
                      icon: Icons.payments_outlined,
                    ),
                    MetricCard(
                      title: AppStrings.t(lang, 'stsLiquidPool'),
                      value: AppFormatters.compactInr(
                        d['available_liquid_cash'] as num?,
                      ),
                      icon: Icons.account_balance_wallet_outlined,
                    ),
                  ],
                ),
                const SizedBox(height: 14),
                SectionHeader(title: AppStrings.t(lang, 'stsWhyReserved')),
                const SizedBox(height: 6),
                Card(
                  child: Column(
                    children: breakdown
                        .map(
                          (b) => ListTile(
                            dense: true,
                            title: Text(
                              b['label'].toString(),
                              style: const TextStyle(
                                fontWeight: FontWeight.w600,
                                fontSize: 13,
                              ),
                            ),
                            subtitle: Text(
                              '${AppStrings.t(lang, 'stsBasisLabel')}: ${b['basis'].toString().replaceAll('_', ' ')}',
                              style: const TextStyle(fontSize: 11),
                            ),
                            trailing: Text(
                              AppFormatters.inr(
                                b['amount'] as num?,
                                decimals: false,
                              ),
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                        )
                        .toList(),
                  ),
                ),
                const SizedBox(height: 14),
                SectionHeader(title: AppStrings.t(lang, 'stsWhatIfTitle')),
                const SizedBox(height: 6),
                SliderNumberField(
                  label: AppStrings.t(lang, 'stsUnexpectedExp'),
                  controller: _unexpCtrl,
                  min: 0,
                  max: 200000,
                  step: 2500,
                  prefixText: '₹ ',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleRecalc();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'stsNewPurchase'),
                  controller: _newBuyCtrl,
                  min: 0,
                  max: 500000,
                  step: 5000,
                  prefixText: '₹ ',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleRecalc();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'stsAdditionalEmi'),
                  controller: _addEmiCtrl,
                  min: 0,
                  max: 100000,
                  step: 1000,
                  prefixText: '₹ ',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleRecalc();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'stsIncomeCut'),
                  controller: _incCutCtrl,
                  min: 0,
                  max: 100,
                  step: 5,
                  suffixText: '%',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleRecalc();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'stsExtraInv'),
                  controller: _extraInvCtrl,
                  min: 0,
                  max: 100000,
                  step: 1000,
                  prefixText: '₹ ',
                  onChanged: (_) {
                    setState(() {});
                    _scheduleRecalc();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'stsDelayedSalary'),
                  controller: _delayCtrl,
                  min: 0,
                  max: 30,
                  step: 1,
                  onChanged: (_) {
                    setState(() {});
                    _scheduleRecalc();
                  },
                ),
                const SizedBox(height: 8),
                _aiHandoffButton(context, lang, aiPrompt),
                const SizedBox(height: 10),
                DisclaimerChip(text: d['disclaimer']?.toString() ?? ''),
              ],
            ),
    );
  }
}

// ==============================================================================
// MODULE 13: INTELLIGENT BUDGET PLANNER
// ==============================================================================
class BudgetPlannerScreen extends StatefulWidget {
  const BudgetPlannerScreen({super.key});

  @override
  State<BudgetPlannerScreen> createState() => _BudgetPlannerScreenState();
}

class _BudgetPlannerScreenState extends State<BudgetPlannerScreen> {
  Map<String, dynamic>? _data;
  final Map<String, TextEditingController> _editCtrls = {};
  bool _editing = false;
  bool _loading = true;
  bool _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    for (final c in _editCtrls.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.get(
        '/budgets/current',
      );
      if (mounted) {
        setState(() {
          _data = Map<String, dynamic>.from(res as Map);
          _seedControllers();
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

  void _seedControllers({List<dynamic>? proposalCats}) {
    for (final c in _editCtrls.values) {
      c.dispose();
    }
    _editCtrls.clear();
    final src =
        proposalCats ??
        (_data?['has_saved_budget'] == true
            ? (_data?['categories'] as List? ?? [])
            : (_data?['proposal']?['categories'] as List? ?? []));
    for (final raw in src) {
      final m = Map<String, dynamic>.from(raw as Map);
      final name = m['category'].toString();
      final val = ((m['limit'] ?? m['proposed_limit']) as num?) ?? 0;
      _editCtrls[name] = TextEditingController(text: val.toStringAsFixed(0));
    }
  }

  Future<void> _propose() async {
    final lang = context.read<ExperienceController>().languageCode;
    setState(() => _saving = true);
    try {
      final res = await context.read<AuthController>().api.post(
        '/budgets/propose',
      );
      if (mounted) {
        final prop = Map<String, dynamic>.from(res as Map);
        setState(() {
          _seedControllers(proposalCats: prop['categories'] as List? ?? []);
          _editing = true;
          _saving = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              prop['note']?.toString() ??
                  AppStrings.t(lang, 'bdgProposalReady'),
            ),
          ),
        );
      }
    } catch (e) {
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  Future<void> _saveBudget() async {
    final lang = context.read<ExperienceController>().languageCode;
    final cats = _editCtrls.entries
        .map(
          (e) => {
            'category': e.key,
            'limit': (AppValidators.parseFiniteAmount(e.value.text) ?? 0).clamp(
              0.0,
              50000000.0,
            ),
          },
        )
        .toList();
    setState(() => _saving = true);
    try {
      final res = await context.read<AuthController>().api.put(
        '/budgets/current',
        data: {'categories': cats},
      );
      if (mounted) {
        setState(() {
          _data = Map<String, dynamic>.from(res as Map);
          _editing = false;
          _seedControllers();
          _saving = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(AppStrings.t(lang, 'bdgSavedMsg'))),
        );
      }
    } catch (e) {
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  Future<void> _addCustomCategory() async {
    final lang = context.read<ExperienceController>().languageCode;
    final nameCtrl = TextEditingController();
    final limCtrl = TextEditingController(text: '3000');
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(AppStrings.t(lang, 'bdgAddCustomTitle')),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: nameCtrl,
              decoration: InputDecoration(
                labelText: AppStrings.t(lang, 'bdgCategoryName'),
              ),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: limCtrl,
              keyboardType: TextInputType.number,
              decoration: InputDecoration(
                labelText: AppStrings.t(lang, 'bdgMonthlyLimit'),
                prefixText: '₹ ',
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(AppStrings.t(lang, 'bdgCancel')),
          ),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(80, 40)),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(AppStrings.t(lang, 'bdgAdd')),
          ),
        ],
      ),
    );
    if (ok == true && nameCtrl.text.trim().isNotEmpty && mounted) {
      setState(() {
        _editCtrls[nameCtrl.text.trim()] = TextEditingController(
          text: limCtrl.text.trim(),
        );
        _editing = true;
      });
    }
    nameCtrl.dispose();
    limCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final lang = context.watch<ExperienceController>().languageCode;
    final d = _data;
    final hasSaved = d?['has_saved_budget'] == true;
    final cats = List<Map<String, dynamic>>.from(
      ((d?['categories'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final alerts = List<Map<String, dynamic>>.from(
      ((d?['alerts'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );

    return Scaffold(
      appBar: AppBar(
        title: Text(AppStrings.t(lang, 'bdgTitle')),
        actions: [
          IconButton(
            tooltip: AppStrings.t(lang, 'bdgAddCustomTooltip'),
            icon: const Icon(Icons.add_rounded),
            onPressed: _addCustomCategory,
          ),
        ],
      ),
      body: _loading
          ? const LoadingSkeletonList()
          : _error != null
          ? ErrorBannerView(message: _error!, onRetry: _load)
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    FilledButton.icon(
                      style: FilledButton.styleFrom(
                        minimumSize: const Size(150, 42),
                      ),
                      onPressed: _saving ? null : _propose,
                      icon: const Icon(Icons.auto_awesome_rounded, size: 17),
                      label: Text(AppStrings.t(lang, 'bdgGenerateProposal')),
                    ),
                    if (hasSaved && !_editing)
                      OutlinedButton.icon(
                        style: OutlinedButton.styleFrom(
                          minimumSize: const Size(120, 42),
                        ),
                        onPressed: () => setState(() => _editing = true),
                        icon: const Icon(Icons.edit_outlined, size: 17),
                        label: Text(AppStrings.t(lang, 'bdgEditLimits')),
                      ),
                  ],
                ),
                const SizedBox(height: 12),
                if (hasSaved && !_editing) ...[
                  MetricGrid(
                    children: [
                      MetricCard(
                        title: AppStrings.t(lang, 'bdgMonthlyBudget'),
                        value: AppFormatters.compactInr(
                          d!['total_budget'] as num?,
                        ),
                      ),
                      MetricCard(
                        title: AppStrings.t(lang, 'bdgSpentSoFar'),
                        value: AppFormatters.compactInr(
                          d['total_spent'] as num?,
                        ),
                        color: AppColors.expense,
                      ),
                      MetricCard(
                        title: AppStrings.t(lang, 'bdgRemaining'),
                        value: AppFormatters.compactInr(
                          d['remaining_budget'] as num?,
                        ),
                        color: ((d['remaining_budget'] as num?) ?? 0) >= 0
                            ? AppColors.income
                            : AppColors.expense,
                      ),
                      MetricCard(
                        title: AppStrings.t(lang, 'bdgEstMonthEnd'),
                        value: AppFormatters.compactInr(
                          d['estimated_month_end_spend'] as num?,
                        ),
                        color: AppColors.warning,
                      ),
                    ],
                  ),
                  if (alerts.isNotEmpty) ...[
                    const SizedBox(height: 12),
                    ...alerts.map(
                      (a) => Card(
                        color:
                            (a['severity'] == 'critical'
                                    ? AppColors.expense
                                    : AppColors.warning)
                                .withValues(alpha: 0.12),
                        margin: const EdgeInsets.only(bottom: 6),
                        child: ListTile(
                          dense: true,
                          leading: Icon(
                            Icons.warning_amber_rounded,
                            color: a['severity'] == 'critical'
                                ? AppColors.expense
                                : AppColors.warning,
                          ),
                          title: Text(
                            a['message'].toString(),
                            style: const TextStyle(fontSize: 12.5),
                          ),
                        ),
                      ),
                    ),
                  ],
                  const SizedBox(height: 12),
                  ...cats.map((c) {
                    final lim = ((c['limit'] as num?) ?? 0).toDouble();
                    final sp = ((c['spent'] as num?) ?? 0).toDouble();
                    final pct = lim > 0 ? (sp / lim).clamp(0.0, 1.0) : 0.0;
                    final st = c['status']?.toString() ?? 'on_track';
                    final color = st == 'exceeded'
                        ? AppColors.expense
                        : (st == 'approaching'
                              ? AppColors.warning
                              : AppColors.income);
                    final label = st == 'exceeded'
                        ? AppStrings.t(lang, 'bdgExceeded')
                        : (st == 'approaching'
                              ? AppStrings.t(lang, 'bdgApproaching')
                              : AppStrings.t(lang, 'bdgOnTrack'));
                    return Card(
                      margin: const EdgeInsets.only(bottom: 8),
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
                                    c['category'].toString(),
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ),
                                StatusPill(label: label, color: color),
                              ],
                            ),
                            const SizedBox(height: 6),
                            LinearProgressIndicator(
                              value: pct,
                              color: color,
                              minHeight: 7,
                              borderRadius: BorderRadius.circular(8),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              '${AppFormatters.inr(sp, decimals: false)} ${AppStrings.t(lang, 'bdgSpentOf')} ${AppFormatters.inr(lim, decimals: false)} (${c['utilization_pct']}%) • ${AppStrings.t(lang, 'bdgEstEndShort')}: ${AppFormatters.compactInr(c['estimated_month_end_spend'] as num?)}',
                              style: const TextStyle(fontSize: 12),
                            ),
                          ],
                        ),
                      ),
                    );
                  }),
                  const SizedBox(height: 8),
                  _aiHandoffButton(
                    context,
                    lang,
                    'Why are any of my budgets exceeded or approaching limits? Total budget '
                    '${AppFormatters.inr(d['total_budget'] as num?, decimals: false)}, spent '
                    '${AppFormatters.inr(d['total_spent'] as num?, decimals: false)}, est. month-end '
                    '${AppFormatters.inr(d['estimated_month_end_spend'] as num?, decimals: false)}.',
                  ),
                ] else ...[
                  if (!hasSaved)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: DisclaimerChip(
                        text: AppStrings.t(lang, 'bdgNoSavedBanner'),
                      ),
                    ),
                  ..._editCtrls.entries.map(
                    (e) => SliderNumberField(
                      label: e.key,
                      controller: e.value,
                      min: 0,
                      max: 100000,
                      step: 500,
                      prefixText: '₹ ',
                      onChanged: (_) => setState(() {}),
                    ),
                  ),
                  const SizedBox(height: 10),
                  FilledButton(
                    onPressed: _saving ? null : _saveBudget,
                    child: Text(
                      _saving
                          ? AppStrings.t(lang, 'bdgSaving')
                          : AppStrings.t(lang, 'bdgSaveBudget'),
                    ),
                  ),
                ],
              ],
            ),
    );
  }
}

// ==============================================================================
// MODULE 14: PREDICTIVE FINANCIAL CALENDAR
// ==============================================================================
class FinancialCalendarScreen extends StatefulWidget {
  const FinancialCalendarScreen({super.key});

  @override
  State<FinancialCalendarScreen> createState() =>
      _FinancialCalendarScreenState();
}

class _FinancialCalendarScreenState extends State<FinancialCalendarScreen> {
  DateTime _month = DateTime(DateTime.now().year, DateTime.now().month, 1);
  Map<String, dynamic>? _data;
  bool _loading = true;
  String? _error;
  int _syncedReminders = 0;

  String get _monthStr => DateFormat('yyyy-MM').format(_month);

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
      final auth = context.read<AuthController>();
      final res = await auth.api.get('/calendar', query: {'month': _monthStr});
      final map = Map<String, dynamic>.from(res as Map);
      final events = List<Map<String, dynamic>>.from(
        ((map['events'] as List?) ?? []).map(
          (e) => Map<String, dynamic>.from(e as Map),
        ),
      );
      // Sync local Android reminders for confirmed custom events (never duplicates EMIs/goals).
      Map<String, dynamic>? prefs;
      try {
        final sRes = await auth.api.get('/settings');
        if (sRes is Map) prefs = Map<String, dynamic>.from(sRes);
      } catch (_) {}
      final synced = await NotificationService.instance.syncCalendarReminders(
        uid: auth.userId,
        calendarEvents: events,
        prefs: prefs,
      );
      if (mounted) {
        setState(() {
          _data = map;
          _syncedReminders = synced;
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

  Future<void> _showEventDialog({Map<String, dynamic>? existing}) async {
    final lang = context.read<ExperienceController>().languageCode;
    final isEdit = existing != null;
    final initDate = existing?['event_date']?.toString() ?? '';
    final initDay = initDate.contains('-')
        ? (int.tryParse(initDate.split('-').last) ?? 5).toString()
        : '5';
    final titleCtrl = TextEditingController(
      text: existing?['title']?.toString() ?? '',
    );
    final amtCtrl = TextEditingController(
      text: existing != null
          ? ((existing['amount'] as num?) ?? 0).toStringAsFixed(0)
          : '',
    );
    final dayCtrl = TextEditingController(text: initDay);
    String dir = existing?['direction']?.toString() ?? 'outflow';
    if (!{'inflow', 'outflow', 'milestone'}.contains(dir)) dir = 'outflow';

    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (c, setSt) => AlertDialog(
          title: Text(
            AppStrings.t(
              lang,
              isEdit ? 'calEditEventTitle' : 'calAddEventTitle',
            ),
          ),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: titleCtrl,
                  decoration: InputDecoration(
                    labelText: AppStrings.t(lang, 'calEventTitleLabel'),
                  ),
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  initialValue: dir,
                  decoration: InputDecoration(
                    labelText: AppStrings.t(lang, 'calTypeLabel'),
                  ),
                  items: [
                    DropdownMenuItem(
                      value: 'inflow',
                      child: Text(AppStrings.t(lang, 'calInflow')),
                    ),
                    DropdownMenuItem(
                      value: 'outflow',
                      child: Text(AppStrings.t(lang, 'calOutflow')),
                    ),
                    DropdownMenuItem(
                      value: 'milestone',
                      child: Text(AppStrings.t(lang, 'calMilestone')),
                    ),
                  ],
                  onChanged: (v) => setSt(() => dir = v!),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: amtCtrl,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                    labelText: AppStrings.t(lang, 'calAmountLabel'),
                    prefixText: '₹ ',
                  ),
                ),
                const SizedBox(height: 8),
                TextField(
                  controller: dayCtrl,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(
                    labelText: AppStrings.t(lang, 'calDayLabel'),
                  ),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: Text(AppStrings.t(lang, 'bdgCancel')),
            ),
            FilledButton(
              style: FilledButton.styleFrom(minimumSize: const Size(80, 40)),
              onPressed: () => Navigator.pop(ctx, true),
              child: Text(AppStrings.t(lang, 'calSave')),
            ),
          ],
        ),
      ),
    );
    if (ok == true && titleCtrl.text.trim().isNotEmpty && mounted) {
      final payload = {
        'title': titleCtrl.text.trim(),
        'direction': dir,
        'amount': AppValidators.parseFiniteAmount(amtCtrl.text) ?? 0,
        'day_of_month': (int.tryParse(dayCtrl.text.trim()) ?? 1).clamp(1, 31),
        'is_recurring': true,
        'category': existing?['category']?.toString() ?? 'Other',
      };
      final api = context.read<AuthController>().api;
      if (isEdit) {
        await api.put('/calendar/events/${existing['id']}', data: payload);
      } else {
        await api.post('/calendar/events', data: payload);
      }
      _load();
    }
    titleCtrl.dispose();
    amtCtrl.dispose();
    dayCtrl.dispose();
  }

  Future<void> _deleteEvent(String eventId) async {
    final lang = context.read<ExperienceController>().languageCode;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(AppStrings.t(lang, 'calDeleteTitle')),
        content: Text(AppStrings.t(lang, 'calDeleteMsg')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(AppStrings.t(lang, 'bdgCancel')),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: AppColors.expense,
              minimumSize: const Size(80, 40),
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(AppStrings.t(lang, 'calDelete')),
          ),
        ],
      ),
    );
    if (ok == true && mounted) {
      await context.read<AuthController>().api.delete(
        '/calendar/events/$eventId',
      );
      _load();
    }
  }

  Future<void> _rescheduleAndConfirm(Map<String, dynamic> event) async {
    final lang = context.read<ExperienceController>().languageCode;
    final initDate = event['event_date']?.toString() ?? '';
    final initDay = initDate.contains('-')
        ? (int.tryParse(initDate.split('-').last) ?? 5).toString()
        : '5';
    final dayCtrl = TextEditingController(text: initDay);
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(AppStrings.t(lang, 'calRescheduleTitle')),
        content: TextField(
          controller: dayCtrl,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: AppStrings.t(lang, 'calDayLabel'),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(AppStrings.t(lang, 'bdgCancel')),
          ),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(90, 40)),
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(AppStrings.t(lang, 'calConfirm')),
          ),
        ],
      ),
    );
    if (ok == true && mounted) {
      final day = (int.tryParse(dayCtrl.text.trim()) ?? 1).clamp(1, 31);
      await _review(
        event['event_key'].toString(),
        'confirmed',
        overrideDay: day,
      );
    }
    dayCtrl.dispose();
  }

  Future<void> _review(
    String eventKey,
    String status, {
    int? overrideDay,
  }) async {
    await context.read<AuthController>().api.post(
      '/calendar/events/review',
      data: {
        'event_key': eventKey,
        'status': status,
        'override_day': ?overrideDay,
      },
    );
    _load();
  }

  @override
  Widget build(BuildContext context) {
    final lang = context.watch<ExperienceController>().languageCode;
    final d = _data;
    final events = List<Map<String, dynamic>>.from(
      ((d?['events'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final daily = List<Map<String, dynamic>>.from(
      ((d?['daily_projection'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final shortfalls = List<String>.from(
      ((d?['shortfall_dates'] as List?) ?? []).map((e) => e.toString()),
    );

    return Scaffold(
      appBar: AppBar(title: Text(AppStrings.t(lang, 'calTitle'))),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _showEventDialog(),
        icon: const Icon(Icons.add_rounded),
        label: Text(AppStrings.t(lang, 'calAddEvent')),
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                IconButton(
                  onPressed: () {
                    setState(
                      () => _month = DateTime(_month.year, _month.month - 1, 1),
                    );
                    _load();
                  },
                  icon: const Icon(Icons.chevron_left_rounded),
                ),
                Text(
                  DateFormat('MMMM yyyy').format(_month),
                  style: const TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 16,
                  ),
                ),
                IconButton(
                  onPressed: () {
                    setState(
                      () => _month = DateTime(_month.year, _month.month + 1, 1),
                    );
                    _load();
                  },
                  icon: const Icon(Icons.chevron_right_rounded),
                ),
              ],
            ),
          ),
          Expanded(
            child: _loading
                ? const LoadingSkeletonList()
                : _error != null
                ? ErrorBannerView(message: _error!, onRetry: _load)
                : ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      MetricGrid(
                        children: [
                          MetricCard(
                            title: AppStrings.t(lang, 'calPlannedInflows'),
                            value: AppFormatters.compactInr(
                              d!['total_inflows'] as num?,
                            ),
                            color: AppColors.income,
                          ),
                          MetricCard(
                            title: AppStrings.t(lang, 'calPlannedOutflows'),
                            value: AppFormatters.compactInr(
                              d['total_outflows'] as num?,
                            ),
                            color: AppColors.expense,
                          ),
                        ],
                      ),
                      if (_syncedReminders > 0) ...[
                        const SizedBox(height: 8),
                        StatusPill(
                          label:
                              '$_syncedReminders ${AppStrings.t(lang, 'calRemindersSynced')}',
                          color: AppColors.primary,
                        ),
                      ],
                      if (shortfalls.isNotEmpty) ...[
                        const SizedBox(height: 10),
                        Card(
                          color: AppColors.expense.withValues(alpha: 0.12),
                          child: ListTile(
                            leading: const Icon(
                              Icons.warning_rounded,
                              color: AppColors.expense,
                            ),
                            title: Text(
                              '${AppStrings.t(lang, 'calShortfallTitle')}: ${shortfalls.length}',
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 13,
                              ),
                            ),
                            subtitle: Text(
                              '${AppStrings.t(lang, 'calFirstShortfall')}: ${shortfalls.first}',
                              style: const TextStyle(fontSize: 12),
                            ),
                          ),
                        ),
                      ],
                      if (daily.length >= 2) ...[
                        const SizedBox(height: 12),
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  AppStrings.t(lang, 'calDailyChart'),
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w800,
                                    fontSize: 13.5,
                                  ),
                                ),
                                const SizedBox(height: 10),
                                SizedBox(
                                  height: 160,
                                  child: LineChart(
                                    LineChartData(
                                      lineTouchData: LineTouchData(
                                        touchTooltipData: LineTouchTooltipData(
                                          getTooltipItems: (items) => items
                                              .map(
                                                (s) => LineTooltipItem(
                                                  'Day ${s.x.round()}: ${AppFormatters.compactInr(s.y)}',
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
                                          sideTitles: SideTitles(
                                            showTitles: false,
                                          ),
                                        ),
                                        rightTitles: const AxisTitles(
                                          sideTitles: SideTitles(
                                            showTitles: false,
                                          ),
                                        ),
                                        leftTitles: AxisTitles(
                                          sideTitles: SideTitles(
                                            showTitles: true,
                                            reservedSize: 50,
                                            getTitlesWidget: (v, _) => Text(
                                              AppFormatters.compactInr(v),
                                              style: const TextStyle(
                                                fontSize: 9.5,
                                              ),
                                            ),
                                          ),
                                        ),
                                        bottomTitles: AxisTitles(
                                          sideTitles: SideTitles(
                                            showTitles: true,
                                            getTitlesWidget: (v, _) => Text(
                                              '${v.round()}',
                                              style: const TextStyle(
                                                fontSize: 9.5,
                                              ),
                                            ),
                                          ),
                                        ),
                                      ),
                                      lineBarsData: [
                                        LineChartBarData(
                                          spots: [
                                            for (final p in daily)
                                              FlSpot(
                                                ((p['day'] as num?) ?? 1)
                                                    .toDouble(),
                                                ((p['projected_balance']
                                                            as num?) ??
                                                        0)
                                                    .toDouble(),
                                              ),
                                          ],
                                          isCurved: true,
                                          color: AppColors.primary,
                                          barWidth: 2.5,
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
                      const SizedBox(height: 12),
                      SectionHeader(
                        title: AppStrings.t(lang, 'calUpcomingTitle'),
                      ),
                      if (events.isEmpty)
                        EmptyStateView(
                          icon: Icons.event_note_outlined,
                          title: AppStrings.t(lang, 'calEmptyTitle'),
                          message: AppStrings.t(lang, 'calEmptyMsg'),
                        )
                      else
                        ...events.map((e) {
                          final inferred =
                              e['event_type'] == 'inferred_recurring';
                          final isCustom =
                              e['source'] == 'user_confirmed' &&
                              e['id'] != null;
                          final isIn = e['direction'] == 'inflow';
                          final color = isIn
                              ? AppColors.income
                              : (e['direction'] == 'milestone'
                                    ? AppColors.info
                                    : AppColors.expense);
                          return Card(
                            margin: const EdgeInsets.only(bottom: 8),
                            child: Padding(
                              padding: const EdgeInsets.all(10),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  ListTile(
                                    dense: true,
                                    contentPadding: EdgeInsets.zero,
                                    leading: Icon(
                                      isIn
                                          ? Icons.arrow_downward_rounded
                                          : Icons.event_outlined,
                                      color: color,
                                    ),
                                    title: Text(
                                      e['title'].toString(),
                                      style: const TextStyle(
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                    subtitle: Text(
                                      '${e['event_date']} • ${inferred ? "${AppStrings.t(lang, 'calInferred')} (${((e['confidence'] as num? ?? 0) * 100).round()}%)" : AppStrings.t(lang, 'calConfirmed')}',
                                      style: const TextStyle(fontSize: 11.5),
                                    ),
                                    trailing: Text(
                                      AppFormatters.inr(
                                        e['amount'] as num?,
                                        decimals: false,
                                      ),
                                      style: TextStyle(
                                        fontWeight: FontWeight.w800,
                                        color: color,
                                      ),
                                    ),
                                  ),
                                  if (inferred)
                                    Wrap(
                                      spacing: 4,
                                      runSpacing: 4,
                                      children: [
                                        TextButton.icon(
                                          onPressed: () => _review(
                                            e['event_key'].toString(),
                                            'confirmed',
                                          ),
                                          icon: const Icon(
                                            Icons.check_rounded,
                                            size: 16,
                                          ),
                                          label: Text(
                                            AppStrings.t(lang, 'calConfirm'),
                                          ),
                                        ),
                                        TextButton.icon(
                                          onPressed: () =>
                                              _rescheduleAndConfirm(e),
                                          icon: const Icon(
                                            Icons.edit_calendar_rounded,
                                            size: 16,
                                          ),
                                          label: Text(
                                            AppStrings.t(lang, 'calReschedule'),
                                          ),
                                        ),
                                        TextButton.icon(
                                          onPressed: () => _review(
                                            e['event_key'].toString(),
                                            'dismissed',
                                          ),
                                          icon: const Icon(
                                            Icons.close_rounded,
                                            size: 16,
                                          ),
                                          label: Text(
                                            AppStrings.t(lang, 'calDismiss'),
                                          ),
                                        ),
                                      ],
                                    )
                                  else if (isCustom)
                                    Wrap(
                                      spacing: 4,
                                      children: [
                                        TextButton.icon(
                                          onPressed: () =>
                                              _showEventDialog(existing: e),
                                          icon: const Icon(
                                            Icons.edit_outlined,
                                            size: 16,
                                          ),
                                          label: Text(
                                            AppStrings.t(lang, 'calEdit'),
                                          ),
                                        ),
                                        TextButton.icon(
                                          onPressed: () =>
                                              _deleteEvent(e['id'].toString()),
                                          icon: const Icon(
                                            Icons.delete_outline_rounded,
                                            size: 16,
                                            color: AppColors.expense,
                                          ),
                                          label: Text(
                                            AppStrings.t(lang, 'calDelete'),
                                            style: const TextStyle(
                                              color: AppColors.expense,
                                            ),
                                          ),
                                        ),
                                      ],
                                    ),
                                ],
                              ),
                            ),
                          );
                        }),
                      const SizedBox(height: 8),
                      _aiHandoffButton(
                        context,
                        lang,
                        'What payments are coming up in $_monthStr and will I have any shortfall? '
                        'Planned inflows ${AppFormatters.inr(d['total_inflows'] as num?, decimals: false)}, '
                        'outflows ${AppFormatters.inr(d['total_outflows'] as num?, decimals: false)}.',
                      ),
                      const SizedBox(height: 8),
                      DisclaimerChip(text: d['disclaimer']?.toString() ?? ''),
                    ],
                  ),
          ),
        ],
      ),
    );
  }
}

// ==============================================================================
// MODULE 15: PORTFOLIO RISK ANALYSIS
// ==============================================================================
class PortfolioRiskScreen extends StatefulWidget {
  const PortfolioRiskScreen({super.key});

  @override
  State<PortfolioRiskScreen> createState() => _PortfolioRiskScreenState();
}

class _PortfolioRiskScreenState extends State<PortfolioRiskScreen> {
  final _eqCtrl = TextEditingController(text: '0');
  final _bondCtrl = TextEditingController(text: '0');
  final _rateCtrl = TextEditingController(text: '0');
  final _infCtrl = TextEditingController(text: '6');
  final _wdCtrl = TextEditingController(text: '0');
  Map<String, dynamic>? _data;
  bool _loading = true;
  bool _busy = false;
  String? _error;
  Timer? _debounce;
  int _reqSeq = 0;

  static const _palette = [
    Color(0xFF065F46),
    Color(0xFF10B981),
    Color(0xFF2563EB),
    Color(0xFFD97706),
    Color(0xFFDC2626),
    Color(0xFF7C3AED),
  ];

  @override
  void initState() {
    super.initState();
    _simulate();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    for (final c in [_eqCtrl, _bondCtrl, _rateCtrl, _infCtrl, _wdCtrl]) {
      c.dispose();
    }
    super.dispose();
  }

  void _schedule() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 450), () {
      if (mounted) _simulate();
    });
  }

  Future<void> _simulate() async {
    final seq = ++_reqSeq;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthController>().api.post(
        '/portfolio/risk/simulate',
        data: {
          'equity_shock_pct':
              (AppValidators.parseFiniteAmount(_eqCtrl.text) ?? 0).clamp(
                -90.0,
                100.0,
              ),
          'bond_shock_pct':
              (AppValidators.parseFiniteAmount(_bondCtrl.text) ?? 0).clamp(
                -50.0,
                50.0,
              ),
          'rate_hike_pct':
              (AppValidators.parseFiniteAmount(_rateCtrl.text) ?? 0).clamp(
                -5.0,
                10.0,
              ),
          'inflation_pct': (AppValidators.parseFiniteAmount(_infCtrl.text) ?? 6)
              .clamp(0.0, 25.0),
          'unexpected_withdrawal':
              (AppValidators.parseFiniteAmount(_wdCtrl.text) ?? 0).clamp(
                0.0,
                100000000.0,
              ),
        },
      );
      if (mounted && seq == _reqSeq) {
        setState(() {
          _data = Map<String, dynamic>.from(res as Map);
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted && seq == _reqSeq) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    } finally {
      if (mounted && seq == _reqSeq) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final lang = context.watch<ExperienceController>().languageCode;
    final d = _data;
    final alloc = List<Map<String, dynamic>>.from(
      ((d?['allocation'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final flags = List<Map<String, dynamic>>.from(
      ((d?['risk_flags'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final stress = d?['stress_simulation'] as Map? ?? {};

    return Scaffold(
      appBar: AppBar(title: Text(AppStrings.t(lang, 'prTitle'))),
      body: _loading
          ? const LoadingSkeletonList()
          : _error != null && d == null
          ? ErrorBannerView(message: _error!, onRetry: _simulate)
          : d?['has_portfolio'] != true
          ? EmptyStateView(
              icon: Icons.pie_chart_outline_rounded,
              title: AppStrings.t(lang, 'prEmptyTitle'),
              message: AppStrings.t(lang, 'prEmptyMsg'),
            )
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                MetricGrid(
                  children: [
                    MetricCard(
                      title: AppStrings.t(lang, 'prPortfolioValue'),
                      value: AppFormatters.compactInr(
                        d!['total_portfolio_value'] as num?,
                      ),
                    ),
                    MetricCard(
                      title: AppStrings.t(lang, 'prRiskLabel'),
                      value: d['overall_risk_label'].toString(),
                      color: AppColors.warning,
                    ),
                    MetricCard(
                      title: AppStrings.t(lang, 'prLiquidityRatio'),
                      value: '${d['liquidity_ratio_pct']}%',
                      color: AppColors.info,
                    ),
                    MetricCard(
                      title: AppStrings.t(lang, 'prHhiIndex'),
                      value: '${d['hhi_concentration_index']}',
                    ),
                  ],
                ),
                if (_busy) ...[
                  const SizedBox(height: 6),
                  const LinearProgressIndicator(minHeight: 3),
                ],
                if (alloc.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(14),
                      child: Column(
                        children: [
                          SizedBox(
                            height: 170,
                            child: PieChart(
                              PieChartData(
                                centerSpaceRadius: 38,
                                sectionsSpace: 2,
                                sections: List.generate(alloc.length, (i) {
                                  final a = alloc[i];
                                  return PieChartSectionData(
                                    value: ((a['value'] as num?) ?? 0)
                                        .toDouble(),
                                    color: _palette[i % _palette.length],
                                    radius: 44,
                                    title:
                                        '${((a['percentage'] as num?) ?? 0).round()}%',
                                    titleStyle: const TextStyle(
                                      color: Colors.white,
                                      fontSize: 11,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  );
                                }),
                              ),
                            ),
                          ),
                          const SizedBox(height: 10),
                          ...alloc.asMap().entries.map(
                            (e) => Padding(
                              padding: const EdgeInsets.symmetric(vertical: 2),
                              child: Row(
                                children: [
                                  Container(
                                    width: 10,
                                    height: 10,
                                    decoration: BoxDecoration(
                                      color: _palette[e.key % _palette.length],
                                      shape: BoxShape.circle,
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                  Expanded(
                                    child: Text(e.value['category'].toString()),
                                  ),
                                  Flexible(
                                    child: Text(
                                      '${e.value['percentage']}% • ${AppFormatters.compactInr(e.value['value'] as num?)}',
                                      overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(
                                        fontWeight: FontWeight.w600,
                                      ),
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
                if (flags.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  SectionHeader(title: AppStrings.t(lang, 'prFlagsTitle')),
                  ...flags.map(
                    (f) => Card(
                      color: AppColors.warning.withValues(alpha: 0.12),
                      margin: const EdgeInsets.only(bottom: 6),
                      child: ListTile(
                        dense: true,
                        leading: const Icon(
                          Icons.warning_amber_rounded,
                          color: AppColors.warning,
                        ),
                        title: Text(
                          f['title'].toString(),
                          style: const TextStyle(fontWeight: FontWeight.w700),
                        ),
                        subtitle: Text(
                          f['detail'].toString(),
                          style: const TextStyle(fontSize: 12),
                        ),
                      ),
                    ),
                  ),
                ],
                const SizedBox(height: 14),
                SectionHeader(title: AppStrings.t(lang, 'prStressTitle')),
                SliderNumberField(
                  label: AppStrings.t(lang, 'prEquityShock'),
                  controller: _eqCtrl,
                  min: -60,
                  max: 40,
                  step: 5,
                  signed: true,
                  suffixText: '%',
                  onChanged: (_) {
                    setState(() {});
                    _schedule();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'prBondShock'),
                  controller: _bondCtrl,
                  min: -30,
                  max: 20,
                  step: 2,
                  signed: true,
                  suffixText: '%',
                  onChanged: (_) {
                    setState(() {});
                    _schedule();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'prRateHike'),
                  controller: _rateCtrl,
                  min: 0,
                  max: 6,
                  step: 0.25,
                  decimals: 2,
                  suffixText: '%',
                  onChanged: (_) {
                    setState(() {});
                    _schedule();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'prInflation'),
                  controller: _infCtrl,
                  min: 0,
                  max: 15,
                  step: 0.5,
                  decimals: 1,
                  suffixText: '%',
                  onChanged: (_) {
                    setState(() {});
                    _schedule();
                  },
                ),
                SliderNumberField(
                  label: AppStrings.t(lang, 'prWithdrawal'),
                  controller: _wdCtrl,
                  min: 0,
                  max: 1000000,
                  step: 10000,
                  prefixText: '₹ ',
                  onChanged: (_) {
                    setState(() {});
                    _schedule();
                  },
                ),
                Card(
                  child: ListTile(
                    title: Text(
                      AppStrings.t(lang, 'prStressedValue'),
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    subtitle: Text(
                      '${AppStrings.t(lang, 'prImpactLabel')}: ${AppFormatters.inr(stress['estimated_impact'] as num?, decimals: false)} • ${AppStrings.t(lang, 'prReal1y')}: ${AppFormatters.compactInr(stress['inflation_adjusted_1y_value'] as num?)}',
                    ),
                    trailing: Text(
                      AppFormatters.compactInr(
                        stress['stressed_portfolio_value'] as num?,
                      ),
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w900,
                        color: AppColors.primary,
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                _aiHandoffButton(
                  context,
                  lang,
                  'Is my portfolio concentrated in one investment type and what happens if the market falls 20%? '
                  'Total value ${AppFormatters.inr(d['total_portfolio_value'] as num?, decimals: false)}, '
                  'risk label ${d['overall_risk_label']}, HHI ${d['hhi_concentration_index']}, '
                  'liquidity ${d['liquidity_ratio_pct']}%.',
                ),
                const SizedBox(height: 8),
                DisclaimerChip(text: d['methodology_note']?.toString() ?? ''),
              ],
            ),
    );
  }
}
