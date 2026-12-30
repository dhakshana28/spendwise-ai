import 'dart:async';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';
import 'package:provider/provider.dart';
import 'package:share_plus/share_plus.dart';
import 'package:uuid/uuid.dart';
import '../../core/constants/app_constants.dart';
import '../../core/network/api_client.dart';
import '../../core/services/on_device_ocr_service.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/formatters.dart';
import '../../core/utils/user_data_cache.dart';
import '../../core/validators/validators.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';

class TransactionsScreen extends StatefulWidget {
  const TransactionsScreen({super.key});

  @override
  State<TransactionsScreen> createState() => _TransactionsScreenState();
}

class _TransactionsScreenState extends State<TransactionsScreen> {
  List<Map<String, dynamic>> _items = [];
  List<Map<String, dynamic>> _accounts = [];
  String _search = '';
  String? _typeFilter;
  int _page = 1;
  int _total = 0;
  int _reqSeq = 0;
  Timer? _searchDebounce;
  bool _loading = true;
  bool _refreshing = false;
  bool _loadingMore = false;
  bool _exportingPdf = false;
  String? _error;

  static const int _pageSize = 50;
  static const List<String> _ledgerCacheSlots = [
    'dashboard',
    'transactions_p1',
    'accounts_overview',
    'accounts_list',
    'analytics',
  ];

  bool get _isDefaultView => _search.trim().isEmpty && _typeFilter == null;

  @override
  void initState() {
    super.initState();
    _hydrateAndLoad();
  }

  @override
  void dispose() {
    _searchDebounce?.cancel();
    super.dispose();
  }

  Future<void> _hydrateAndLoad() async {
    final uid = context.read<AuthController>().userId;
    if (uid != null && uid.isNotEmpty) {
      final cachedTx = await UserDataCache.get(uid, 'transactions_p1');
      final cachedAcc = await UserDataCache.get(uid, 'accounts_list');
      if (mounted && cachedTx != null) {
        final pageItems = List<Map<String, dynamic>>.from(
          ((cachedTx['items'] as List?) ?? []).map(
            (e) => Map<String, dynamic>.from(e as Map),
          ),
        );
        final accList = cachedAcc != null
            ? List<Map<String, dynamic>>.from(
                ((cachedAcc['items'] as List?) ?? []).map(
                  (e) => Map<String, dynamic>.from(e as Map),
                ),
              )
            : <Map<String, dynamic>>[];
        setState(() {
          _items = pageItems;
          _total = (cachedTx['total'] as num?)?.toInt() ?? pageItems.length;
          if (accList.isNotEmpty) _accounts = accList;
          _loading = false;
          _refreshing = true;
        });
      }
    }
    await _load(reset: true, fetchAccounts: true);
  }

  void _onSearchChanged(String v) {
    _search = v;
    _searchDebounce?.cancel();
    _searchDebounce = Timer(const Duration(milliseconds: 350), () {
      if (mounted) _load(reset: true, fetchAccounts: _accounts.isEmpty);
    });
  }

  Future<void> _load({bool reset = true, bool fetchAccounts = false}) async {
    final targetPage = reset ? 1 : _page + 1;
    final seq = ++_reqSeq;
    final auth = context.read<AuthController>();
    final uid = auth.userId;
    final isDefault = _isDefaultView;

    setState(() {
      if (reset) {
        if (_items.isEmpty) {
          _loading = true;
        } else {
          _refreshing = true;
        }
        _error = null;
      } else {
        _loadingMore = true;
      }
    });
    try {
      final api = auth.api;
      final txFuture = api.get(
        '/transactions',
        query: {
          'search': _search.trim(),
          'transaction_type': _typeFilter,
          'page': targetPage,
          'page_size': _pageSize,
        },
      );
      final shouldFetchAcc = reset && (fetchAccounts || _accounts.isEmpty);
      final res = shouldFetchAcc
          ? await Future.wait([txFuture, api.get('/accounts')])
          : [await txFuture];
      if (!mounted || seq != _reqSeq) return;
      final txMap = res[0] as Map;
      final pageItems = List<Map<String, dynamic>>.from(
        ((txMap['items'] as List?) ?? []).map(
          (e) => Map<String, dynamic>.from(e as Map),
        ),
      );
      final total = (txMap['total'] as num?)?.toInt() ?? pageItems.length;
      List<Map<String, dynamic>>? fetchedAccounts;
      if (shouldFetchAcc) {
        fetchedAccounts = List<Map<String, dynamic>>.from(
          (res[1] as List).map((e) => Map<String, dynamic>.from(e as Map)),
        );
      }

      if (reset && isDefault && uid != null && uid.isNotEmpty) {
        await UserDataCache.put(uid, 'transactions_p1', {
          'items': pageItems,
          'total': total,
        });
        if (fetchedAccounts != null) {
          await UserDataCache.put(uid, 'accounts_list', {
            'items': fetchedAccounts,
          });
        }
      }
      if (mounted && seq == _reqSeq) {
        setState(() {
          _page = targetPage;
          _total = total;
          if (reset) {
            _items = pageItems;
            if (fetchedAccounts != null) _accounts = fetchedAccounts;
            _loading = false;
            _refreshing = false;
          } else {
            final seen = _items.map((e) => e['id']).toSet();
            for (final it in pageItems) {
              if (!seen.contains(it['id'])) _items.add(it);
            }
            _loadingMore = false;
          }
        });
      }
    } catch (e) {
      if (mounted && seq == _reqSeq) {
        setState(() {
          _error = e.toString();
          _loading = false;
          _refreshing = false;
          _loadingMore = false;
        });
      }
    }
  }

  Future<void> _exportStatementPdf() async {
    if (_exportingPdf) return;
    setState(() => _exportingPdf = true);
    try {
      final bytes = await context.read<AuthController>().api.getBytes(
        '/reports/statement-pdf',
      );
      final dir = await getTemporaryDirectory();
      final file = File('${dir.path}/SpendWise_Transaction_Statement.pdf');
      await file.writeAsBytes(bytes, flush: true);
      await SharePlus.instance.share(
        ShareParams(
          files: [XFile(file.path)],
          text: 'SpendWise AI Transaction Statement (Full Period)',
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Statement PDF export failed: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _exportingPdf = false);
    }
  }

  Future<void> _addEdit([Map<String, dynamic>? existing]) async {
    if (_accounts.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Add a bank account or cash wallet first.'),
        ),
      );
      return;
    }
    final changed = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (_) =>
          _AddEditTransactionSheet(accounts: _accounts, existing: existing),
    );
    if (changed == true && mounted) {
      final auth = context.read<AuthController>();
      await UserDataCache.invalidate(auth.userId, _ledgerCacheSlots);
      auth.triggerRefresh();
      _load(reset: true, fetchAccounts: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Transactions'),
        actions: [
          IconButton(
            tooltip: 'Export Statement PDF',
            icon: _exportingPdf
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.picture_as_pdf_outlined),
            onPressed: _exportingPdf ? null : _exportStatementPdf,
          ),
          IconButton(
            tooltip: 'Import Statement',
            icon: const Icon(Icons.upload_file_outlined),
            onPressed: () async {
              final auth = context.read<AuthController>();
              final changed = await Navigator.push<bool>(
                context,
                MaterialPageRoute(
                  builder: (_) => const StatementUploadScreen(),
                ),
              );
              if (changed == true && mounted) {
                await UserDataCache.invalidate(auth.userId, _ledgerCacheSlots);
                auth.triggerRefresh();
                _load(reset: true, fetchAccounts: true);
              }
            },
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 6),
            child: TextField(
              decoration: const InputDecoration(
                hintText: 'Search description, category or UTR...',
                prefixIcon: Icon(Icons.search),
              ),
              onChanged: _onSearchChanged,
            ),
          ),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
            child: Row(
              children: [
                for (final pair in const [
                  (null, 'All'),
                  ('income', 'Income'),
                  ('expense', 'Expenses'),
                  ('loan_principal', 'Loan Principal'),
                  ('investment_contribution', 'Investments'),
                  ('transfer_out', 'Transfers Out'),
                ])
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text(pair.$2),
                      selected: _typeFilter == pair.$1,
                      onSelected: (_) {
                        setState(() => _typeFilter = pair.$1);
                        _load();
                      },
                    ),
                  ),
              ],
            ),
          ),
          if (_refreshing) const LinearProgressIndicator(minHeight: 2),
          if (_error != null && _items.isNotEmpty)
            Material(
              color: AppColors.expense.withValues(alpha: 0.1),
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 6,
                ),
                child: Row(
                  children: [
                    const Icon(
                      Icons.wifi_off,
                      size: 16,
                      color: AppColors.expense,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        _error!,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12,
                          color: AppColors.expense,
                        ),
                      ),
                    ),
                    TextButton(
                      onPressed: () => _load(reset: true, fetchAccounts: true),
                      child: const Text('Retry'),
                    ),
                  ],
                ),
              ),
            ),
          Expanded(
            child: _loading
                ? const LoadingSkeletonList()
                : _error != null && _items.isEmpty
                ? ErrorBannerView(
                    message: _error!,
                    onRetry: () => _load(reset: true, fetchAccounts: true),
                  )
                : _items.isEmpty
                ? EmptyStateView(
                    icon: Icons.receipt_long_outlined,
                    title: 'No Transactions Found',
                    message:
                        'Record income, expenses, or upload a bank statement CSV/PDF.',
                    actionLabel: 'Add Transaction',
                    onAction: _addEdit,
                  )
                : RefreshIndicator(
                    onRefresh: () => _load(reset: true, fetchAccounts: true),
                    child: ListView.builder(
                      padding: const EdgeInsets.all(16),
                      itemCount: _items.length + 1,
                      itemBuilder: (_, i) {
                        if (i == _items.length) {
                          final hasMore = _items.length < _total;
                          return Padding(
                            padding: const EdgeInsets.symmetric(vertical: 12),
                            child: Column(
                              children: [
                                Text(
                                  'Showing ${_items.length} of $_total transaction(s)',
                                  style: Theme.of(context).textTheme.bodySmall,
                                ),
                                if (hasMore) ...[
                                  const SizedBox(height: 8),
                                  OutlinedButton(
                                    onPressed: _loadingMore
                                        ? null
                                        : () => _load(reset: false),
                                    child: Text(
                                      _loadingMore
                                          ? 'Loading...'
                                          : 'Load More Transactions',
                                    ),
                                  ),
                                ],
                              ],
                            ),
                          );
                        }
                        final t = _items[i];
                        return Dismissible(
                          key: ValueKey(t['id']),
                          direction: t['transfer_id'] != null
                              ? DismissDirection.none
                              : DismissDirection.endToStart,
                          background: Container(
                            alignment: Alignment.centerRight,
                            padding: const EdgeInsets.only(right: 20),
                            margin: const EdgeInsets.only(bottom: 8),
                            decoration: BoxDecoration(
                              color: AppColors.expense,
                              borderRadius: BorderRadius.circular(16),
                            ),
                            child: const Icon(
                              Icons.delete_outline,
                              color: Colors.white,
                            ),
                          ),
                          confirmDismiss: (_) => confirmDestructiveAction(
                            context,
                            title: 'Delete Transaction',
                            message:
                                'Deleting updates the account balance automatically.',
                          ),
                          onDismissed: (_) async {
                            final auth = context.read<AuthController>();
                            await auth.api.delete('/transactions/${t['id']}');
                            await UserDataCache.invalidate(
                              auth.userId,
                              _ledgerCacheSlots,
                            );
                            if (mounted) {
                              auth.triggerRefresh();
                              _load(reset: true, fetchAccounts: true);
                            }
                          },
                          child: TransactionTile(
                            txn: t,
                            onTap: t['transfer_id'] != null
                                ? null
                                : () => _addEdit(t),
                          ),
                        );
                      },
                    ),
                  ),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _addEdit,
        icon: const Icon(Icons.add),
        label: const Text('Add'),
      ),
    );
  }
}

class _AddEditTransactionSheet extends StatefulWidget {
  const _AddEditTransactionSheet({required this.accounts, this.existing});

  final List<Map<String, dynamic>> accounts;
  final Map<String, dynamic>? existing;

  @override
  State<_AddEditTransactionSheet> createState() =>
      _AddEditTransactionSheetState();
}

class _AddEditTransactionSheetState extends State<_AddEditTransactionSheet> {
  final _formKey = GlobalKey<FormState>();
  final _descCtrl = TextEditingController();
  final _amtCtrl = TextEditingController();
  final _dateCtrl = TextEditingController();
  String? _accountId;
  String _type = 'expense';
  String? _category;
  String? _aiHint;
  bool _recurring = false;
  bool _essential = true;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    if (e != null) {
      _descCtrl.text = e['description'].toString();
      _amtCtrl.text = e['amount'].toString();
      _dateCtrl.text = e['transaction_date'].toString();
      _accountId = e['account_id'].toString();
      _type = e['transaction_type'].toString();
      _category = e['category']?.toString();
      _recurring = e['is_recurring'] == true;
      _essential = e['is_essential'] != false;
    } else {
      _accountId = widget.accounts.first['id'].toString();
      _dateCtrl.text = AppFormatters.todayIso();
    }
  }

  @override
  void dispose() {
    _descCtrl.dispose();
    _amtCtrl.dispose();
    _dateCtrl.dispose();
    super.dispose();
  }

  Future<void> _predictCategory() async {
    if (_descCtrl.text.trim().length < 3) return;
    try {
      final res =
          await context.read<AuthController>().api.post(
                '/transactions/categorize',
                data: {
                  'description': _descCtrl.text.trim(),
                  'transaction_type': _type,
                },
              )
              as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _category = res['category']?.toString();
          _aiHint =
              'Suggested: ${res['category']} (${res['source']}, ${((res['confidence'] as num? ?? 0) * 100).round()}%)';
        });
      }
    } catch (_) {}
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _saving = true);
    try {
      final api = context.read<AuthController>().api;
      final payload = {
        'account_id': _accountId,
        'transaction_type': _type,
        'amount': double.parse(_amtCtrl.text.trim().replaceAll(',', '')),
        'category': _category,
        'description': _descCtrl.text.trim(),
        'transaction_date': _dateCtrl.text.trim(),
        'is_recurring': _recurring,
        'is_essential': _essential,
      };
      if (widget.existing != null) {
        await api.patch(
          '/transactions/${widget.existing!['id']}',
          data: payload,
        );
      } else {
        await api.post('/transactions', data: payload);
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
    final cats = _type == 'income' || _type == 'refund'
        ? AppConstants.incomeCategories
        : AppConstants.expenseCategories;
    final effectiveCat = (_category != null && cats.contains(_category))
        ? _category
        : null;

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
                widget.existing == null
                    ? 'Add Transaction'
                    : 'Edit Transaction',
                style: Theme.of(
                  context,
                ).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _accountId,
                decoration: const InputDecoration(
                  labelText: 'Account / Wallet',
                ),
                items: widget.accounts
                    .map(
                      (a) => DropdownMenuItem(
                        value: a['id'].toString(),
                        child: Text(a['nickname'].toString()),
                      ),
                    )
                    .toList(),
                onChanged: (v) => setState(() => _accountId = v),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _type,
                decoration: const InputDecoration(
                  labelText: 'Transaction Type',
                ),
                items: const [
                  DropdownMenuItem(
                    value: 'expense',
                    child: Text('Consumption Expense'),
                  ),
                  DropdownMenuItem(value: 'income', child: Text('Income')),
                  DropdownMenuItem(
                    value: 'loan_principal',
                    child: Text('Loan Principal Repayment'),
                  ),
                  DropdownMenuItem(
                    value: 'loan_interest',
                    child: Text('Loan Interest'),
                  ),
                  DropdownMenuItem(
                    value: 'investment_contribution',
                    child: Text('Investment Contribution'),
                  ),
                  DropdownMenuItem(
                    value: 'investment_withdrawal',
                    child: Text('Investment Withdrawal'),
                  ),
                  DropdownMenuItem(value: 'refund', child: Text('Refund')),
                ],
                onChanged: (v) => setState(() {
                  _type = v!;
                  _category = null;
                }),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _descCtrl,
                decoration: InputDecoration(
                  labelText: 'Description',
                  suffixIcon: IconButton(
                    tooltip: 'Auto-categorise using AI',
                    icon: const Icon(
                      Icons.auto_awesome_rounded,
                      color: AppColors.primary,
                    ),
                    onPressed: _predictCategory,
                  ),
                ),
                validator: (v) =>
                    AppValidators.requiredField(v, label: 'Description'),
              ),
              if (_aiHint != null) ...[
                const SizedBox(height: 6),
                Text(
                  _aiHint!,
                  style: const TextStyle(
                    fontSize: 11.5,
                    color: AppColors.primary,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
              const SizedBox(height: 12),
              TextFormField(
                controller: _amtCtrl,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                decoration: const InputDecoration(
                  labelText: 'Amount (INR)',
                  prefixText: '₹ ',
                ),
                validator: AppValidators.positiveAmount,
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: effectiveCat,
                decoration: const InputDecoration(
                  labelText: 'Category (leave blank for auto-ML)',
                ),
                items: cats
                    .map((c) => DropdownMenuItem(value: c, child: Text(c)))
                    .toList(),
                onChanged: (v) => setState(() => _category = v),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _dateCtrl,
                decoration: const InputDecoration(
                  labelText: 'Date (YYYY-MM-DD)',
                ),
                validator: (v) => AppValidators.requiredField(v, label: 'Date'),
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Essential expense'),
                value: _essential,
                onChanged: (v) => setState(() => _essential = v),
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Recurring transaction'),
                value: _recurring,
                onChanged: (v) => setState(() => _recurring = v),
              ),
              FilledButton(
                onPressed: _saving ? null : _save,
                child: _saving
                    ? const CircularProgressIndicator(color: Colors.white)
                    : const Text('Save Transaction'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class StatementUploadScreen extends StatefulWidget {
  const StatementUploadScreen({super.key});

  @override
  State<StatementUploadScreen> createState() => _StatementUploadScreenState();
}

class _StatementUploadScreenState extends State<StatementUploadScreen> {
  List<Map<String, dynamic>> _accounts = [];
  String? _accountId;
  String _bankFormat = 'generic';
  final _passCtrl = TextEditingController();
  Map<String, dynamic>? _parsed;
  Map<String, dynamic>? _modelInfo;
  String _progressStage = '';
  double? _progressValue;
  String _importIdempotencyKey = '';
  int _nextChunkIndex = 0;
  int _committedImported = 0;
  int _committedSkipped = 0;
  List<Map<String, dynamic>>? _pendingConfirmRows;
  bool _busy = false;
  String? _error;

  static const int _confirmChunkSize = 400;

  @override
  void initState() {
    super.initState();
    _loadAccounts();
  }

  @override
  void dispose() {
    _passCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadAccounts() async {
    try {
      final api = context.read<AuthController>().api;
      final list = await api.get('/accounts') as List;
      Map<String, dynamic>? info;
      try {
        final rawInfo = await api.get('/ml/model-info');
        if (rawInfo is Map) info = Map<String, dynamic>.from(rawInfo);
      } catch (_) {}
      if (mounted) {
        setState(() {
          _accounts = List<Map<String, dynamic>>.from(
            list.map((e) => Map<String, dynamic>.from(e as Map)),
          );
          _modelInfo = info;
          if (_accounts.isNotEmpty) {
            _accountId = _accounts.first['id'].toString();
          }
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    }
  }

  Future<void> _pickAndParse() async {
    if (_busy) return;
    if (_accountId == null) {
      setState(() => _error = 'Create and select a bank account first.');
      return;
    }
    final auth = context.read<AuthController>();
    final picked = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['pdf', 'csv', 'jpg', 'jpeg', 'png'],
    );
    if (picked == null || picked.files.single.path == null) return;
    setState(() {
      _busy = true;
      _error = null;
      _parsed = null;
      _pendingConfirmRows = null;
      _nextChunkIndex = 0;
      _committedImported = 0;
      _committedSkipped = 0;
      _progressStage = 'Reading statement';
      _progressValue = 0.15;
    });
    try {
      final f = picked.files.single;
      final filePath = f.path!;
      final ext = (f.extension ?? '').toLowerCase();
      Map<String, dynamic> result;

      if ((ext == 'jpg' || ext == 'jpeg' || ext == 'png') &&
          OnDeviceOcrService.instance.isSupported) {
        if (mounted) {
          setState(() {
            _progressStage = 'Extracting transactions';
            _progressValue = 0.35;
          });
        }
        final ocr = await OnDeviceOcrService.instance.extractFromImage(
          filePath,
        );
        if (ocr.text.trim().isEmpty) {
          throw ApiException(
            message: ocr.warnings.isNotEmpty
                ? ocr.warnings.first
                : 'No text detected in image.',
          );
        }
        if (mounted) {
          setState(() {
            _progressStage = 'Categorising transactions';
            _progressValue = 0.65;
          });
        }
        final res = await auth.api.post(
          '/statements/parse-text',
          timeout: const Duration(seconds: 120),
          data: {
            'account_id': _accountId!,
            'filename': f.name,
            'raw_text': ocr.text,
            'page_count': ocr.pageCount,
            'bank_format': _bankFormat,
            'ocr_engine': 'google_mlkit_on_device',
          },
        );
        result = Map<String, dynamic>.from(res as Map);
        if (ocr.warnings.isNotEmpty) {
          result['warnings'] = [
            ...(result['warnings'] as List? ?? []),
            ...ocr.warnings,
          ];
        }
      } else {
        if (mounted) {
          setState(() {
            _progressStage = 'Extracting transactions';
            _progressValue = 0.4;
          });
        }
        final res = await auth.api.uploadStatement(
          accountId: _accountId!,
          filePath: filePath,
          fileName: f.name,
          bankFormat: _bankFormat,
          password: _passCtrl.text.trim(),
        );
        result = Map<String, dynamic>.from(res as Map);

        if (mounted) {
          setState(() {
            _progressStage = 'Checking duplicates';
            _progressValue = 0.8;
          });
        }

        final isScannedPdf =
            ext == 'pdf' &&
            result['is_scanned'] == true &&
            (result['extracted_count'] as num? ?? 0) == 0 &&
            _passCtrl.text.trim().isEmpty;
        if (isScannedPdf && OnDeviceOcrService.instance.isSupported) {
          if (mounted) {
            setState(() {
              _progressStage = 'Extracting transactions';
              _progressValue = 0.5;
            });
          }
          final ocr = await OnDeviceOcrService.instance.extractFromPdf(
            filePath,
          );
          if (ocr.text.trim().isNotEmpty) {
            if (mounted) {
              setState(() {
                _progressStage = 'Categorising transactions';
                _progressValue = 0.72;
              });
            }
            final ocrRes = await auth.api.post(
              '/statements/parse-text',
              timeout: const Duration(seconds: 120),
              data: {
                'account_id': _accountId!,
                'filename': f.name,
                'raw_text': ocr.text,
                'page_count': ocr.pageCount,
                'bank_format': _bankFormat,
                'ocr_engine': 'google_mlkit_on_device_pdf',
              },
            );
            result = Map<String, dynamic>.from(ocrRes as Map);
            if (ocr.warnings.isNotEmpty) {
              result['warnings'] = [
                ...(result['warnings'] as List? ?? []),
                ...ocr.warnings,
              ];
            }
          }
        }
      }

      if (mounted) {
        setState(() {
          _parsed = result;
          _importIdempotencyKey = const Uuid().v4();
          _progressStage = '';
          _progressValue = null;
          _busy = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _progressStage = '';
          _progressValue = null;
          _busy = false;
        });
      }
    }
  }

  Future<void> _confirmImport() async {
    if (_busy) return;
    final parsed = _parsed;
    if (parsed == null) return;
    final rowsToSend =
        _pendingConfirmRows ??
        List<Map<String, dynamic>>.from(
              (parsed['transactions'] as List? ?? []).map(
                (e) => Map<String, dynamic>.from(e as Map),
              ),
            )
            .where((t) => t['selected_for_import'] != false)
            .map(
              (t) => <String, dynamic>{
                'transaction_date': t['transaction_date'],
                'description': t['description'],
                'amount': t['amount'],
                'transaction_type': t['transaction_type'],
                'category': t['suggested_category'],
                'reference': t['reference'],
                'is_essential': t['is_essential'] ?? true,
              },
            )
            .toList();
    if (rowsToSend.isEmpty) return;

    final auth = context.read<AuthController>();
    final totalRows = rowsToSend.length;
    final totalChunks =
        (totalRows + _confirmChunkSize - 1) ~/ _confirmChunkSize;
    final baseKey = _importIdempotencyKey.isNotEmpty
        ? _importIdempotencyKey
        : const Uuid().v4();

    setState(() {
      _busy = true;
      _error = null;
      _pendingConfirmRows = rowsToSend;
      _importIdempotencyKey = baseKey;
      _progressStage = totalChunks > 1
          ? 'Saving transactions (${_nextChunkIndex * _confirmChunkSize}/$totalRows)'
          : 'Saving transactions';
      _progressValue = totalChunks > 1 ? _nextChunkIndex / totalChunks : 0.6;
    });

    try {
      for (var c = _nextChunkIndex; c < totalChunks; c++) {
        final start = c * _confirmChunkSize;
        final end = (start + _confirmChunkSize < totalRows)
            ? start + _confirmChunkSize
            : totalRows;
        final chunk = rowsToSend.sublist(start, end);
        final isLast = c == totalChunks - 1;
        if (mounted) {
          setState(() {
            _progressStage = 'Saving transactions ($end/$totalRows)';
            _progressValue = (c + 0.35) / totalChunks;
          });
        }
        final res =
            await auth.api.post(
                  '/statements/confirm',
                  timeout: const Duration(seconds: 90),
                  data: {
                    'import_id': isLast ? parsed['id'] : null,
                    'idempotency_key': '${baseKey}_c$c',
                    'account_id': _accountId,
                    'skip_duplicates': true,
                    'rows': chunk,
                  },
                )
                as Map<String, dynamic>;
        _committedImported += (res['imported_count'] as num?)?.toInt() ?? 0;
        _committedSkipped += (res['skipped_duplicates'] as num?)?.toInt() ?? 0;
        _nextChunkIndex = c + 1;
      }

      await UserDataCache.invalidate(auth.userId, const [
        'dashboard',
        'transactions_p1',
        'accounts_overview',
        'accounts_list',
        'analytics',
      ]);
      if (mounted) {
        setState(() {
          _progressStage = 'Import completed';
          _progressValue = 1.0;
          _pendingConfirmRows = null;
          _nextChunkIndex = 0;
          _busy = false;
        });
        auth.triggerRefresh();
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              'Import completed: $_committedImported saved, $_committedSkipped duplicate(s) skipped.',
            ),
          ),
        );
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error =
              'Save paused at batch ${_nextChunkIndex + 1}/$totalChunks: $e. Tap Retry Save to safely resume without duplicates.';
          _progressStage = '';
          _progressValue = null;
          _busy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final txns = List<Map<String, dynamic>>.from(
      ((_parsed?['transactions'] as List?) ?? []).map(
        (e) => Map<String, dynamic>.from(e as Map),
      ),
    );
    final warnings = List<String>.from(
      ((_parsed?['warnings'] as List?) ?? []).map((e) => e.toString()),
    );

    return Scaffold(
      appBar: AppBar(title: const Text('Bank Statement Import')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const DisclaimerChip(
            text:
                'Supports digital PDF, CSV (SBI, HDFC, ICICI, Axis & Generic), plus on-device Google ML Kit OCR for scanned PDFs and photos (zero cloud OCR cost). Never asks for banking passwords or PINs.',
          ),
          const SizedBox(height: 14),
          if (_accounts.isNotEmpty)
            DropdownButtonFormField<String>(
              initialValue: _accountId,
              decoration: const InputDecoration(labelText: 'Target Account'),
              items: _accounts
                  .map(
                    (a) => DropdownMenuItem(
                      value: a['id'].toString(),
                      child: Text(a['nickname'].toString()),
                    ),
                  )
                  .toList(),
              onChanged: (v) => setState(() => _accountId = v),
            ),
          const SizedBox(height: 12),
          DropdownButtonFormField<String>(
            initialValue: _bankFormat,
            decoration: const InputDecoration(labelText: 'Bank Format Preset'),
            items: const [
              DropdownMenuItem(
                value: 'sbi',
                child: Text('SBI (State Bank of India)'),
              ),
              DropdownMenuItem(value: 'hdfc', child: Text('HDFC Bank')),
              DropdownMenuItem(value: 'icici', child: Text('ICICI Bank')),
              DropdownMenuItem(value: 'axis', child: Text('Axis Bank')),
              DropdownMenuItem(
                value: 'generic',
                child: Text('Generic Auto-Detect'),
              ),
            ],
            onChanged: (v) => setState(() => _bankFormat = v!),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _passCtrl,
            obscureText: true,
            decoration: const InputDecoration(
              labelText: 'PDF Password (only if statement file is encrypted)',
              hintText: 'Leave blank for unlocked statements',
            ),
          ),
          const SizedBox(height: 14),
          FilledButton.icon(
            onPressed: _busy ? null : _pickAndParse,
            icon: const Icon(Icons.upload_file_rounded),
            label: Text(
              _busy
                  ? 'Processing...'
                  : 'Select Statement File (PDF / CSV / Image)',
            ),
          ),
          if (_busy || _progressStage.isNotEmpty) ...[
            const SizedBox(height: 12),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        if (_busy)
                          const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        else
                          const Icon(
                            Icons.check_circle,
                            size: 18,
                            color: AppColors.income,
                          ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Text(
                            _progressStage.isNotEmpty
                                ? _progressStage
                                : 'Processing...',
                            style: const TextStyle(fontWeight: FontWeight.w600),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    LinearProgressIndicator(value: _progressValue),
                  ],
                ),
              ),
            ),
          ],
          if (_error != null) ...[
            const SizedBox(height: 12),
            Card(
              color: AppColors.expense.withValues(alpha: 0.08),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      _error!,
                      style: const TextStyle(color: AppColors.expense),
                    ),
                    if (_pendingConfirmRows != null && !_busy) ...[
                      const SizedBox(height: 8),
                      OutlinedButton.icon(
                        onPressed: _confirmImport,
                        icon: const Icon(Icons.refresh),
                        label: const Text('Retry Save'),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ],
          if (_parsed != null) ...[
            const SizedBox(height: 16),
            Builder(
              builder: (_) {
                final pageCounts = List<Map<String, dynamic>>.from(
                  ((_parsed!['page_counts'] as List?) ?? []).map(
                    (e) => Map<String, dynamic>.from(e as Map),
                  ),
                );
                final rejected = List<Map<String, dynamic>>.from(
                  ((_parsed!['rejected_rows'] as List?) ?? []).map(
                    (e) => Map<String, dynamic>.from(e as Map),
                  ),
                );
                final opBal = _parsed!['opening_balance'] as num?;
                final clBal = _parsed!['closing_balance'] as num?;
                final totCr = _parsed!['total_credits'] as num?;
                final totDr = _parsed!['total_debits'] as num?;
                final isComplete = _parsed!['complete'] == true;
                return Card(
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
                                'Extraction Summary (${_parsed!['bank_format']})',
                                style: const TextStyle(
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            StatusPill(
                              label: isComplete
                                  ? 'Verified Complete'
                                  : 'Review Required',
                              color: isComplete
                                  ? AppColors.income
                                  : AppColors.warning,
                            ),
                          ],
                        ),
                        const SizedBox(height: 8),
                        Text(
                          'Extracted: ${_parsed!['extracted_count']}'
                          '${_parsed!['expected_count'] != null ? " / ${_parsed!['expected_count']}" : ""}'
                          ' | Duplicates: ${_parsed!['duplicate_count']}'
                          ' | Rejected: ${rejected.length}'
                          ' | Pages: ${_parsed!['page_count']}',
                          style: const TextStyle(fontSize: 12.5),
                        ),
                        if (opBal != null ||
                            clBal != null ||
                            totCr != null ||
                            totDr != null) ...[
                          const SizedBox(height: 6),
                          Wrap(
                            spacing: 12,
                            runSpacing: 4,
                            children: [
                              if (opBal != null)
                                Text(
                                  'Opening: ${AppFormatters.inr(opBal)}',
                                  style: const TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              if (totCr != null)
                                Text(
                                  'Credit: ${AppFormatters.inr(totCr)}',
                                  style: const TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.income,
                                  ),
                                ),
                              if (totDr != null)
                                Text(
                                  'Debit: ${AppFormatters.inr(totDr)}',
                                  style: const TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.expense,
                                  ),
                                ),
                              if (clBal != null)
                                Text(
                                  'Closing: ${AppFormatters.inr(clBal)}',
                                  style: const TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                            ],
                          ),
                        ],
                        if (_parsed!['reconciled'] != null) ...[
                          const SizedBox(height: 6),
                          Text(
                            _parsed!['reconciled'] == true
                                ? 'Opening/Closing Balance: Reconciled'
                                : 'Opening/Closing Balance: Mismatch warning',
                            style: TextStyle(
                              color: _parsed!['reconciled'] == true
                                  ? AppColors.income
                                  : AppColors.warning,
                              fontWeight: FontWeight.w600,
                              fontSize: 12.5,
                            ),
                          ),
                        ],
                        if (pageCounts.isNotEmpty) ...[
                          const SizedBox(height: 6),
                          ExpansionTile(
                            tilePadding: EdgeInsets.zero,
                            dense: true,
                            title: const Text(
                              'Per-Page Audit Counts',
                              style: TextStyle(
                                fontSize: 12.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            children: pageCounts
                                .map(
                                  (pc) => Align(
                                    alignment: Alignment.centerLeft,
                                    child: Padding(
                                      padding: const EdgeInsets.only(bottom: 3),
                                      child: Text(
                                        'Page ${pc['page']}: ${pc['extracted_rows']} extracted / ${pc['candidate_rows']} detected'
                                        '${(pc['rejected_rows'] as num? ?? 0) > 0 ? " • ${pc['rejected_rows']} rejected" : ""}',
                                        style: const TextStyle(fontSize: 12),
                                      ),
                                    ),
                                  ),
                                )
                                .toList(),
                          ),
                        ],
                        if (rejected.isNotEmpty) ...[
                          const SizedBox(height: 4),
                          ...rejected
                              .take(10)
                              .map(
                                (rj) => Text(
                                  'Rejected (Page ${rj['page']}, Row ${rj['candidate_row']}): ${rj['reason']}',
                                  style: const TextStyle(
                                    fontSize: 11.5,
                                    color: AppColors.expense,
                                  ),
                                ),
                              ),
                        ],
                        if (_parsed!['timings_ms'] is Map) ...[
                          const SizedBox(height: 4),
                          Builder(
                            builder: (_) {
                              final tm = _parsed!['timings_ms'] as Map;
                              return Text(
                                'Extract ${tm['pdf_extract_ms'] ?? '-'}ms • ML ${tm['ml_categorize_ms'] ?? '-'}ms • Dedup ${tm['dedup_ms'] ?? '-'}ms',
                                style: const TextStyle(
                                  fontSize: 11,
                                  color: AppColors.mutedLight,
                                ),
                              );
                            },
                          ),
                        ],
                        if (_progressStage.isNotEmpty) ...[
                          const SizedBox(height: 4),
                          Text(_progressStage),
                        ],
                      ],
                    ),
                  ),
                );
              },
            ),
            ...warnings.map(
              (w) => Padding(
                padding: const EdgeInsets.only(top: 8),
                child: DisclaimerChip(text: w),
              ),
            ),
            const SizedBox(height: 12),
            if (txns.isNotEmpty) ...[
              SectionHeader(title: 'Review Extracted Transactions'),
              ...txns.asMap().entries.map((entry) {
                final t = entry.value;
                return Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: CheckboxListTile(
                    value: t['selected_for_import'] != false,
                    onChanged: (v) {
                      setState(() {
                        t['selected_for_import'] = v ?? false;
                      });
                    },
                    title: Text(
                      t['description'].toString(),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    subtitle: Text(
                      '${t['transaction_date']} • ${t['suggested_category']}'
                      '${t['category_confidence'] != null ? " (${((t['category_confidence'] as num) * 100).round()}%)" : ""}'
                      '${t['needs_manual_review'] == true ? ' • REVIEW' : ''}'
                      '${t['is_duplicate'] == true ? ' • DUPLICATE' : ''}',
                      style: TextStyle(
                        fontSize: 12,
                        color:
                            (t['is_duplicate'] == true ||
                                t['needs_manual_review'] == true)
                            ? AppColors.warning
                            : null,
                      ),
                    ),
                    secondary: Text(
                      AppFormatters.inr(t['amount'] as num?, decimals: false),
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        color: t['direction'] == 'credit'
                            ? AppColors.income
                            : AppColors.expense,
                      ),
                    ),
                  ),
                );
              }),
              const SizedBox(height: 12),
              FilledButton(
                onPressed: _busy ? null : _confirmImport,
                child: Text(
                  _pendingConfirmRows != null
                      ? 'Retry Save (${_pendingConfirmRows!.length} Transactions)'
                      : 'Confirm & Import Selected Transactions',
                ),
              ),
            ],
          ],
          if (_modelInfo != null) ...[
            const SizedBox(height: 14),
            Card(
              child: ExpansionTile(
                leading: const Icon(
                  Icons.psychology_outlined,
                  color: AppColors.primary,
                ),
                title: const Text(
                  'ML Categoriser Model Information',
                  style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
                ),
                childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                expandedCrossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Builder(
                    builder: (_) {
                      final cat = _modelInfo!['categorizer'] as Map? ?? {};
                      return Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Model: ${cat['model_type'] ?? 'Unavailable'}',
                            style: const TextStyle(fontSize: 12),
                          ),
                          Text(
                            'Corpus: ${cat['training_corpus_size'] ?? '—'} deduplicated narrations • ${cat['classes_count'] ?? '—'} categories',
                            style: const TextStyle(fontSize: 12),
                          ),
                          Text(
                            '5-Fold CV F1: ${cat['cv_5fold_mean_f1'] ?? '—'} • Holdout Acc: ${cat['holdout_accuracy'] ?? '—'} • Unseen Acc: ${cat['unseen_accuracy'] ?? '—'}',
                            style: const TextStyle(fontSize: 12),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            cat['corpus_note']?.toString() ??
                                'Predictions are confidence-checked; low confidence triggers rules or manual review.',
                            style: const TextStyle(
                              fontSize: 11,
                              color: AppColors.mutedLight,
                            ),
                          ),
                        ],
                      );
                    },
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}
