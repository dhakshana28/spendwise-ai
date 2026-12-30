import 'dart:convert';
import 'dart:io';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';
import 'package:provider/provider.dart';
import 'package:share_plus/share_plus.dart';
import '../../core/network/api_client.dart';
import '../../core/services/notification_service.dart';
import '../../core/theme/app_theme.dart';
import '../../core/utils/user_data_cache.dart';
import '../../core/validators/validators.dart';
import '../../l10n/app_strings.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';
import '../planner/financial_glossary_screen.dart';

class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  List<Map<String, dynamic>> _items = [];
  int _scheduledCount = 0;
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
      final auth = context.read<AuthController>();
      final results = await Future.wait([
        auth.api.get('/notifications'),
        auth.api.get('/settings'),
        auth.api.get('/accounts/overview'),
        auth.api.get('/goals'),
        auth.api.get('/transactions?page_size=100'),
      ]);
      final res = results[0] as Map<String, dynamic>;
      final prefs = results[1] as Map<String, dynamic>?;
      final overview = results[2] as Map<String, dynamic>;
      final goalsRaw = results[3] as List? ?? [];
      final txResp = results[4] as Map<String, dynamic>;

      final parsed = List<Map<String, dynamic>>.from(
        (res['items'] as List? ?? []).map(
          (e) => Map<String, dynamic>.from(e as Map),
        ),
      );
      final liabilities = List<Map<String, dynamic>>.from(
        (overview['liabilities'] as List? ?? []).map(
          (e) => Map<String, dynamic>.from(e as Map),
        ),
      );
      final goals = List<Map<String, dynamic>>.from(
        goalsRaw.map((e) => Map<String, dynamic>.from(e as Map)),
      );
      final txList = List<Map<String, dynamic>>.from(
        (txResp['items'] as List? ?? []).map(
          (e) => Map<String, dynamic>.from(e as Map),
        ),
      ).where((t) => t['is_recurring'] == true).toList();

      await NotificationService.instance.dispatchAlerts(
        uid: auth.userId,
        alerts: parsed,
        prefs: prefs,
      );
      final schedCount = await NotificationService.instance
          .syncScheduledReminders(
            uid: auth.userId,
            liabilities: liabilities,
            recurringTransactions: txList,
            goals: goals,
            prefs: prefs,
          );
      if (mounted) {
        setState(() {
          _items = parsed;
          _scheduledCount = schedCount;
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
    return Scaffold(
      appBar: AppBar(title: const Text('Notifications & Alerts')),
      body: _loading
          ? const LoadingSkeletonList()
          : _error != null
          ? ErrorBannerView(message: _error!, onRetry: _load)
          : _items.isEmpty && _scheduledCount == 0
          ? const EmptyStateView(
              icon: Icons.notifications_none_rounded,
              title: 'All Caught Up',
              message:
                  'Alerts and scheduled reminders are generated dynamically from your real EMIs, recurring bills, goals, maturities, and emergency fund status.',
            )
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                if (_scheduledCount > 0)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: DisclaimerChip(
                      text:
                          '$_scheduledCount scheduled Android reminder(s) synced for your EMIs, recurring payments, and goal target dates (persists across device reboot).',
                    ),
                  ),
                ..._items.map((n) {
                  final sev = n['severity']?.toString();
                  final color = sev == 'critical'
                      ? AppColors.expense
                      : (sev == 'warning' ? AppColors.warning : AppColors.info);
                  return Card(
                    margin: const EdgeInsets.only(bottom: 10),
                    child: ListTile(
                      leading: Icon(
                        Icons.notifications_active_outlined,
                        color: color,
                      ),
                      title: Text(
                        n['title'].toString(),
                        style: const TextStyle(fontWeight: FontWeight.w700),
                      ),
                      subtitle: Text(n['message'].toString()),
                      trailing: n['is_read'] == true
                          ? const Icon(
                              Icons.done_all,
                              size: 18,
                              color: AppColors.mutedLight,
                            )
                          : TextButton(
                              onPressed: () async {
                                await context.read<AuthController>().api.post(
                                  '/notifications/${n['id']}/read',
                                );
                                _load();
                              },
                              child: const Text('Mark read'),
                            ),
                    ),
                  );
                }),
              ],
            ),
    );
  }
}

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  bool _busy = false;

  Future<void> _downloadStatementPdf() async {
    setState(() => _busy = true);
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
          text: 'SpendWise AI Full Transaction Statement (INR)',
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('Statement export failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _downloadReport({String period = 'monthly'}) async {
    setState(() => _busy = true);
    try {
      final bytes = await context.read<AuthController>().api.getBytes(
        '/reports/pdf?period=$period',
      );
      final dir = await getTemporaryDirectory();
      final file = File('${dir.path}/SpendWise_${period}_Report.pdf');
      await file.writeAsBytes(bytes, flush: true);
      await SharePlus.instance.share(
        ShareParams(
          files: [XFile(file.path)],
          text: 'SpendWise AI $period Financial Report',
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('Report failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _exportJson() async {
    setState(() => _busy = true);
    try {
      final data = await context.read<AuthController>().api.get(
        '/auth/export-data',
      );
      final dir = await getTemporaryDirectory();
      final file = File('${dir.path}/SpendWise_Data_Export.json');
      await file.writeAsString(
        const JsonEncoder.withIndent('  ').convert(data),
      );
      await SharePlus.instance.share(
        ShareParams(
          files: [XFile(file.path)],
          text: 'SpendWise AI Data Export',
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('Export failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteAllData() async {
    final ok = await confirmDestructiveAction(
      context,
      title: 'Delete All Financial Data',
      message:
          'This permanently removes all your accounts, transactions, loans, goals, and reports from the server. This cannot be undone.',
      confirmLabel: 'Purge Data',
    );
    if (!ok || !mounted) return;
    try {
      await context.read<AuthController>().api.delete('/auth/delete-data');
      await UserDataCache.clearAll();
      if (mounted) {
        context.read<AuthController>().triggerRefresh();
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('All financial data deleted.')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  Future<void> _deleteAccount() async {
    final ok = await confirmDestructiveAction(
      context,
      title: 'Delete Account Permanently',
      message:
          'This deletes all your financial records from Cloud Firestore and attempts to delete your Firebase login account. This cannot be undone.',
      confirmLabel: 'Delete Account',
    );
    if (!ok || !mounted) return;
    final auth = context.read<AuthController>();
    final messenger = ScaffoldMessenger.of(context);
    try {
      await auth.api.delete('/auth/delete-data');
      await UserDataCache.clearAll();
      try {
        await FirebaseAuth.instance.currentUser?.delete();
      } catch (_) {
        // Requires recent sign-in if Firebase Auth rejects stale credential.
      }
      await auth.signOut();
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.toString())));
    }
  }

  String _initials(String? name, String? email) {
    final clean = (name ?? '').trim();
    if (clean.isNotEmpty) {
      final parts = clean.split(RegExp(r'\s+'));
      if (parts.length >= 2) {
        return '${parts.first[0]}${parts.last[0]}'.toUpperCase();
      }
      return clean.substring(0, clean.length >= 2 ? 2 : 1).toUpperCase();
    }
    final e = (email ?? '').trim();
    if (e.isNotEmpty) return e[0].toUpperCase();
    return 'S';
  }

  Future<void> _sendPasswordReset() async {
    final auth = context.read<AuthController>();
    final email = auth.email;
    if (email == null || email.isEmpty) return;
    final messenger = ScaffoldMessenger.of(context);
    final err = await auth.sendPasswordReset(email);
    messenger.showSnackBar(
      SnackBar(content: Text(err ?? 'Password reset link sent to $email.')),
    );
  }

  void _showAboutDialog() {
    showAboutDialog(
      context: context,
      applicationName: 'SpendWise AI',
      applicationVersion: '1.0.0',
      applicationIcon: Container(
        padding: const EdgeInsets.all(8),
        decoration: BoxDecoration(
          color: AppColors.primary.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(12),
        ),
        child: const Icon(
          Icons.account_balance_wallet_rounded,
          color: AppColors.primary,
          size: 28,
        ),
      ),
      children: const [
        Text(
          'AI-based smart loan and investment planning assistant with real cloud persistence, on-device OCR statement parsing, ML categorisation, forecasting, and constraint-based optimisation.',
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final theme = context.watch<ThemeController>();
    final exp = context.watch<ExperienceController>();
    final lang = exp.languageCode;
    final scheme = Theme.of(context).colorScheme;
    final user = FirebaseAuth.instance.currentUser;
    final isVerified = user?.emailVerified ?? auth.emailVerified;
    final fullName = (auth.displayName ?? '').trim().isNotEmpty
        ? auth.displayName!.trim()
        : 'SpendWise Member';

    return Scaffold(
      appBar: AppBar(title: Text(AppStrings.t(lang, 'profileTitle'))),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // Personal Information Header (NO Firebase UID displayed!)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  CircleAvatar(
                    radius: 28,
                    backgroundColor: AppColors.primary,
                    child: Text(
                      _initials(auth.displayName, auth.email),
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 18,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          fullName,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 17,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          auth.email ?? 'Signed-in account',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 13,
                            color: scheme.onSurfaceVariant,
                          ),
                        ),
                        const SizedBox(height: 6),
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 3,
                          ),
                          decoration: BoxDecoration(
                            color:
                                (isVerified
                                        ? AppColors.income
                                        : AppColors.warning)
                                    .withValues(alpha: 0.14),
                            borderRadius: BorderRadius.circular(99),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                isVerified
                                    ? Icons.verified_rounded
                                    : Icons.schedule_rounded,
                                size: 13,
                                color: isVerified
                                    ? AppColors.income
                                    : AppColors.warning,
                              ),
                              const SizedBox(width: 4),
                              Text(
                                isVerified
                                    ? 'Email verified'
                                    : 'Verification pending',
                                style: TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w700,
                                  color: isVerified
                                      ? AppColors.income
                                      : AppColors.warning,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 18),

          const SectionHeader(title: 'Personal Information'),
          const SizedBox(height: 6),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.edit_outlined),
                  title: const Text('Edit Profile'),
                  subtitle: const Text('Update your name and personal details'),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const FinancialProfileScreen(),
                    ),
                  ),
                ),
                if (!isVerified) ...[
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(
                      Icons.mark_email_unread_outlined,
                      color: AppColors.warning,
                    ),
                    title: const Text('Verify Email Address'),
                    subtitle: const Text(
                      'Send a fresh verification link to your inbox',
                    ),
                    trailing: const Icon(Icons.send_outlined, size: 18),
                    onTap: () async {
                      final messenger = ScaffoldMessenger.of(context);
                      try {
                        await user?.sendEmailVerification();
                        messenger.showSnackBar(
                          const SnackBar(
                            content: Text('Verification email sent.'),
                          ),
                        );
                      } catch (e) {
                        messenger.showSnackBar(
                          SnackBar(content: Text('Could not send email: $e')),
                        );
                      }
                    },
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: 18),

          const SectionHeader(title: 'Financial Settings'),
          const SizedBox(height: 6),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.badge_outlined),
                  title: const Text('Financial Profile'),
                  subtitle: const Text(
                    'Income, living expenses, risk tolerance & emergency months',
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const FinancialProfileScreen(),
                    ),
                  ),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(
                    Icons.picture_as_pdf_outlined,
                    color: AppColors.expense,
                  ),
                  title: const Text('Monthly PDF Report'),
                  trailing: _busy
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.share_outlined),
                  onTap: _busy
                      ? null
                      : () => _downloadReport(period: 'monthly'),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(
                    Icons.summarize_outlined,
                    color: AppColors.primary,
                  ),
                  title: const Text('Yearly PDF Report'),
                  trailing: _busy
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.share_outlined),
                  onTap: _busy ? null : () => _downloadReport(period: 'yearly'),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(
                    Icons.receipt_long_outlined,
                    color: AppColors.primary,
                  ),
                  title: const Text('Full Transaction Statement PDF'),
                  subtitle: const Text(
                    'All recorded transactions with running balances (green credit / red debit)',
                    style: TextStyle(fontSize: 12),
                  ),
                  trailing: _busy
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.chevron_right_rounded),
                  onTap: _busy ? null : _downloadStatementPdf,
                ),
              ],
            ),
          ),
          const SizedBox(height: 18),

          const SectionHeader(title: 'Preferences'),
          const SizedBox(height: 6),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.notifications_outlined),
                  title: const Text('Notifications & Reminders'),
                  subtitle: const Text(
                    'EMI, recurring payment, goal & spending alerts',
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const NotificationsScreen(),
                    ),
                  ),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(Icons.menu_book_outlined),
                  title: Text(AppStrings.t(lang, 'glossaryTitle')),
                  subtitle: const Text(
                    'Plain-language explanations for EMI, FD, RD, SIP, SWP & tax',
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const FinancialGlossaryScreen(),
                    ),
                  ),
                ),
                const Divider(height: 1),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          const Icon(Icons.emoji_objects_outlined, size: 22),
                          const SizedBox(width: 12),
                          Text(
                            AppStrings.t(lang, 'modeLabel'),
                            style: const TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w500,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      SizedBox(
                        width: double.infinity,
                        child: SegmentedButton<bool>(
                          segments: [
                            ButtonSegment(
                              value: false,
                              label: Text(AppStrings.t(lang, 'beginnerMode')),
                            ),
                            ButtonSegment(
                              value: true,
                              label: Text(AppStrings.t(lang, 'advancedMode')),
                            ),
                          ],
                          selected: {exp.isAdvancedMode},
                          onSelectionChanged: (s) =>
                              exp.setAdvancedMode(s.first),
                        ),
                      ),
                    ],
                  ),
                ),
                const Divider(height: 1),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          const Icon(Icons.translate_rounded, size: 22),
                          const SizedBox(width: 12),
                          Text(
                            AppStrings.t(lang, 'languageLabel'),
                            style: const TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w500,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      SizedBox(
                        width: double.infinity,
                        child: SegmentedButton<String>(
                          segments: const [
                            ButtonSegment(value: 'en', label: Text('English')),
                            ButtonSegment(value: 'ta', label: Text('தமிழ்')),
                          ],
                          selected: {lang},
                          onSelectionChanged: (s) => exp.setLanguage(s.first),
                        ),
                      ),
                    ],
                  ),
                ),
                const Divider(height: 1),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Row(
                        children: [
                          Icon(Icons.palette_outlined, size: 22),
                          SizedBox(width: 12),
                          Text(
                            'Appearance',
                            style: TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w500,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      SizedBox(
                        width: double.infinity,
                        child: SegmentedButton<ThemeMode>(
                          segments: const [
                            ButtonSegment(
                              value: ThemeMode.system,
                              label: Text('System'),
                            ),
                            ButtonSegment(
                              value: ThemeMode.light,
                              label: Text('Light'),
                            ),
                            ButtonSegment(
                              value: ThemeMode.dark,
                              label: Text('Dark'),
                            ),
                          ],
                          selected: {theme.mode},
                          onSelectionChanged: (s) => theme.setMode(s.first),
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 18),

          const SectionHeader(title: 'Privacy & Data'),
          const SizedBox(height: 6),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.psychology_outlined),
                  title: const Text('AI Privacy & Notification Settings'),
                  subtitle: const Text(
                    'Control AI financial context sharing & alert toggles',
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(
                      builder: (_) => const SettingsPreferencesScreen(),
                    ),
                  ),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(Icons.download_outlined),
                  title: const Text('Export Financial Data (JSON)'),
                  onTap: _busy ? null : _exportJson,
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(
                    Icons.delete_sweep_outlined,
                    color: AppColors.expense,
                  ),
                  title: const Text(
                    'Delete All Financial Data',
                    style: TextStyle(color: AppColors.expense),
                  ),
                  onTap: _deleteAllData,
                ),
              ],
            ),
          ),
          const SizedBox(height: 18),

          const SectionHeader(title: 'Account'),
          const SizedBox(height: 6),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.lock_reset_outlined),
                  title: const Text('Change or Reset Password'),
                  onTap: _sendPasswordReset,
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(Icons.info_outline_rounded),
                  title: const Text('Help & About'),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: _showAboutDialog,
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(Icons.logout_rounded),
                  title: const Text('Sign Out'),
                  onTap: () => auth.signOut(),
                ),
                const Divider(height: 1),
                ListTile(
                  leading: const Icon(
                    Icons.person_remove_outlined,
                    color: AppColors.expense,
                  ),
                  title: const Text(
                    'Delete Account Permanently',
                    style: TextStyle(color: AppColors.expense),
                  ),
                  onTap: _deleteAccount,
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
        ],
      ),
    );
  }
}

class FinancialProfileScreen extends StatefulWidget {
  const FinancialProfileScreen({super.key});

  @override
  State<FinancialProfileScreen> createState() => _FinancialProfileScreenState();
}

class _FinancialProfileScreenState extends State<FinancialProfileScreen> {
  final _nameCtrl = TextEditingController();
  final _salaryCtrl = TextEditingController(text: '0');
  final _addIncCtrl = TextEditingController(text: '0');
  final _expCtrl = TextEditingController(text: '0');
  final _obCtrl = TextEditingController(text: '0');
  final _emMonthsCtrl = TextEditingController(text: '6');
  String _empType = 'salaried';
  String _risk = 'moderate';
  bool _loading = true;
  bool _saving = false;
  bool _dirty = false;
  String? _loadError;
  String? _saveError;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _salaryCtrl.dispose();
    _addIncCtrl.dispose();
    _expCtrl.dispose();
    _obCtrl.dispose();
    _emMonthsCtrl.dispose();
    super.dispose();
  }

  Future<void> _load({bool showSpinner = false}) async {
    final auth = context.read<AuthController>();
    final uid = auth.userId;
    if (uid != null && !showSpinner) {
      final cached = await UserDataCache.get(uid, 'financial_profile');
      if (cached != null && mounted) {
        _applyProfile(cached);
        setState(() => _loading = false);
      }
    }
    if (showSpinner && mounted) {
      setState(() {
        _loading = true;
        _loadError = null;
      });
    }
    try {
      final res = await auth.api.get('/profile');
      if (!mounted) return;
      if (res is Map) {
        final map = Map<String, dynamic>.from(res);
        if (uid != null) {
          await UserDataCache.put(uid, 'financial_profile', map);
        }
        if (!_dirty) _applyProfile(map);
      }
      setState(() {
        _loadError = null;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      final msg = e is ApiException
          ? e.message
          : 'Could not load your profile. Check your connection and retry.';
      setState(() {
        _loadError = msg;
        _loading = false;
      });
    }
  }

  void _applyProfile(Map<String, dynamic> res) {
    _nameCtrl.text = res['full_name']?.toString() ?? '';
    _salaryCtrl.text = (res['monthly_take_home_salary'] ?? 0).toString();
    _addIncCtrl.text = (res['additional_monthly_income'] ?? 0).toString();
    _expCtrl.text = (res['monthly_living_expenses_estimate'] ?? 0).toString();
    _obCtrl.text = (res['existing_obligations_estimate'] ?? 0).toString();
    _emMonthsCtrl.text = (res['preferred_emergency_months'] ?? 6).toString();
    final emp = res['employment_type']?.toString() ?? 'salaried';
    if (const {
      'salaried',
      'self_employed',
      'irregular',
      'student',
      'retired',
    }.contains(emp)) {
      _empType = emp;
    }
    final rk = res['risk_tolerance']?.toString() ?? 'moderate';
    if (const {'conservative', 'moderate', 'aggressive'}.contains(rk)) {
      _risk = rk;
    }
  }

  Future<void> _save() async {
    if (_saving) return;
    final name = _nameCtrl.text.trim();
    if (name.isEmpty) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('Full name is required.')));
      return;
    }
    final salary = AppValidators.parseFiniteAmount(_salaryCtrl.text) ?? -1;
    final addInc = AppValidators.parseFiniteAmount(_addIncCtrl.text) ?? -1;
    final exp = AppValidators.parseFiniteAmount(_expCtrl.text) ?? -1;
    final ob = AppValidators.parseFiniteAmount(_obCtrl.text) ?? -1;
    final emMo = int.tryParse(_emMonthsCtrl.text.trim()) ?? -1;
    if (salary < 0 ||
        addInc < 0 ||
        exp < 0 ||
        ob < 0 ||
        emMo < 1 ||
        emMo > 36) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Enter valid non-negative INR amounts and emergency coverage between 1–36 months.',
          ),
        ),
      );
      return;
    }

    setState(() {
      _saving = true;
      _saveError = null;
    });
    final auth = context.read<AuthController>();
    final uid = auth.userId;
    final payload = {
      'full_name': name,
      'employment_type': _empType,
      'monthly_take_home_salary': salary,
      'additional_monthly_income': addInc,
      'monthly_living_expenses_estimate': exp,
      'existing_obligations_estimate': ob,
      'preferred_emergency_months': emMo,
      'risk_tolerance': _risk,
    };
    try {
      final saved = await auth.api.put('/profile', data: payload);
      if (saved is Map && uid != null) {
        await UserDataCache.put(
          uid,
          'financial_profile',
          Map<String, dynamic>.from(saved),
        );
      }
      if (name.isNotEmpty) {
        auth.displayName = name;
      }
      if (mounted) {
        _dirty = false;
        auth.triggerRefresh();
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Financial profile saved.')),
        );
        Navigator.pop(context);
      }
    } catch (e) {
      if (mounted) {
        final msg = e is ApiException
            ? e.message
            : 'Could not save your profile. Please retry.';
        setState(() => _saveError = msg);
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(msg)));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Financial Profile Setup')),
      body: _loading
          ? const LoadingSkeletonList()
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                if (_loadError != null) ...[
                  ErrorBannerView(
                    message: _loadError!,
                    onRetry: () => _load(showSpinner: true),
                  ),
                  const SizedBox(height: 10),
                ],
                if (_saveError != null) ...[
                  Card(
                    color: AppColors.expense.withValues(alpha: 0.1),
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Text(
                        _saveError!,
                        style: const TextStyle(
                          color: AppColors.expense,
                          fontSize: 12.5,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 10),
                ],
                const DisclaimerChip(
                  text:
                      'Profile estimates are stored separately from actual recorded transactions to prevent double counting.',
                ),
                const SizedBox(height: 14),
                TextField(
                  controller: _nameCtrl,
                  onChanged: (_) => _dirty = true,
                  decoration: const InputDecoration(labelText: 'Full Name'),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: _empType,
                  decoration: const InputDecoration(
                    labelText: 'Employment Type',
                  ),
                  items: const [
                    DropdownMenuItem(
                      value: 'salaried',
                      child: Text('Salaried'),
                    ),
                    DropdownMenuItem(
                      value: 'self_employed',
                      child: Text('Self-Employed'),
                    ),
                    DropdownMenuItem(
                      value: 'irregular',
                      child: Text('Irregular Income'),
                    ),
                    DropdownMenuItem(value: 'student', child: Text('Student')),
                    DropdownMenuItem(value: 'retired', child: Text('Retired')),
                  ],
                  onChanged: (v) => setState(() => _empType = v!),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _salaryCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Monthly Take-Home Salary (INR)',
                    prefixText: '₹ ',
                  ),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _addIncCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Additional Monthly Income (INR)',
                    prefixText: '₹ ',
                  ),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _expCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Estimated Monthly Living Expenses (INR)',
                    prefixText: '₹ ',
                  ),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _obCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Existing Monthly Obligations / EMIs (INR)',
                    prefixText: '₹ ',
                  ),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _emMonthsCtrl,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Preferred Emergency Fund Coverage (months)',
                  ),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: _risk,
                  decoration: const InputDecoration(
                    labelText: 'Risk Tolerance',
                  ),
                  items: const [
                    DropdownMenuItem(
                      value: 'conservative',
                      child: Text('Conservative'),
                    ),
                    DropdownMenuItem(
                      value: 'moderate',
                      child: Text('Moderate'),
                    ),
                    DropdownMenuItem(
                      value: 'aggressive',
                      child: Text('Aggressive'),
                    ),
                  ],
                  onChanged: (v) => setState(() => _risk = v!),
                ),
                const SizedBox(height: 20),
                FilledButton(
                  onPressed: _saving ? null : _save,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      if (_saving) ...[
                        const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        ),
                        const SizedBox(width: 10),
                      ],
                      Text(_saving ? 'Saving...' : 'Save Financial Profile'),
                    ],
                  ),
                ),
              ],
            ),
    );
  }
}

class SettingsPreferencesScreen extends StatefulWidget {
  const SettingsPreferencesScreen({super.key});

  @override
  State<SettingsPreferencesScreen> createState() =>
      _SettingsPreferencesScreenState();
}

class _SettingsPreferencesScreenState extends State<SettingsPreferencesScreen> {
  bool _loading = true;
  bool _saving = false;
  bool _notifEnabled = true;
  bool _emi = true;
  bool _fd = true;
  bool _sip = true;
  bool _goals = true;
  bool _spending = true;
  bool _emergency = true;
  bool _aiConsent = false;
  bool _aiTxnSummaries = false;
  String _dateFormat = 'dd MMM yyyy';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final res =
          await context.read<AuthController>().api.get('/settings')
              as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _notifEnabled = res['notifications_enabled'] != false;
          _emi = res['emi_reminders'] != false;
          _fd = res['fd_maturity_reminders'] != false;
          _sip = res['sip_reminders'] != false;
          _goals = res['goal_reminders'] != false;
          _spending = res['unusual_spending_alerts'] != false;
          _emergency = res['emergency_fund_warnings'] != false;
          _aiConsent = res['ai_data_consent'] == true;
          _aiTxnSummaries = res['ai_include_transaction_summaries'] == true;
          _dateFormat = res['date_format']?.toString() ?? 'dd MMM yyyy';
        });
      }
    } catch (_) {}
    if (mounted) setState(() => _loading = false);
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    try {
      await context.read<AuthController>().api.put(
        '/settings',
        data: {
          'notifications_enabled': _notifEnabled,
          'emi_reminders': _emi,
          'fd_maturity_reminders': _fd,
          'sip_reminders': _sip,
          'goal_reminders': _goals,
          'unusual_spending_alerts': _spending,
          'emergency_fund_warnings': _emergency,
          'ai_data_consent': _aiConsent,
          'ai_include_transaction_summaries': _aiTxnSummaries,
          'date_format': _dateFormat,
        },
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Settings saved to cloud.')),
        );
        Navigator.pop(context);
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
      appBar: AppBar(title: const Text('Preferences & Privacy')),
      body: _loading
          ? const LoadingSkeletonList()
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                SectionHeader(title: 'Notification Preferences'),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Enable Notifications'),
                  value: _notifEnabled,
                  onChanged: (v) => setState(() => _notifEnabled = v),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('EMI Payment Reminders'),
                  value: _emi,
                  onChanged: _notifEnabled
                      ? (v) => setState(() => _emi = v)
                      : null,
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('FD Maturity Reminders'),
                  value: _fd,
                  onChanged: _notifEnabled
                      ? (v) => setState(() => _fd = v)
                      : null,
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('SIP Contribution Reminders'),
                  value: _sip,
                  onChanged: _notifEnabled
                      ? (v) => setState(() => _sip = v)
                      : null,
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Financial Goal Reminders'),
                  value: _goals,
                  onChanged: _notifEnabled
                      ? (v) => setState(() => _goals = v)
                      : null,
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Unusual Spending Alerts'),
                  value: _spending,
                  onChanged: _notifEnabled
                      ? (v) => setState(() => _spending = v)
                      : null,
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Emergency Fund Warnings'),
                  value: _emergency,
                  onChanged: _notifEnabled
                      ? (v) => setState(() => _emergency = v)
                      : null,
                ),
                const Divider(height: 24),
                SectionHeader(title: 'AI Privacy & Consent'),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text(
                    'Allow Gemini AI to read summarized balances',
                  ),
                  subtitle: const Text(
                    'Only calculated financial summaries are sent server-side when enabled.',
                  ),
                  value: _aiConsent,
                  onChanged: (v) => setState(() => _aiConsent = v),
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Include transaction summary context'),
                  value: _aiTxnSummaries,
                  onChanged: _aiConsent
                      ? (v) => setState(() => _aiTxnSummaries = v)
                      : null,
                ),
                const Divider(height: 24),
                DropdownButtonFormField<String>(
                  initialValue: _dateFormat,
                  decoration: const InputDecoration(
                    labelText: 'Preferred Date Format',
                  ),
                  items: const [
                    DropdownMenuItem(
                      value: 'dd MMM yyyy',
                      child: Text('22 Dec 2026'),
                    ),
                    DropdownMenuItem(
                      value: 'dd/MM/yyyy',
                      child: Text('22/12/2026'),
                    ),
                    DropdownMenuItem(
                      value: 'yyyy-MM-dd',
                      child: Text('2026-12-22'),
                    ),
                  ],
                  onChanged: (v) => setState(() => _dateFormat = v!),
                ),
                const SizedBox(height: 20),
                FilledButton(
                  onPressed: _saving ? null : _save,
                  child: const Text('Save Preferences'),
                ),
              ],
            ),
    );
  }
}
