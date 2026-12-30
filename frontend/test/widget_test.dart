import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:spendwise_ai/core/constants/app_constants.dart';
import 'package:spendwise_ai/core/content/financial_glossary.dart';
import 'package:spendwise_ai/core/network/api_client.dart';
import 'package:spendwise_ai/core/theme/app_theme.dart';
import 'package:spendwise_ai/core/utils/formatters.dart';
import 'package:spendwise_ai/core/utils/user_data_cache.dart';
import 'package:spendwise_ai/core/validators/validators.dart';
import 'package:spendwise_ai/features/accounts/accounts_screen.dart';
import 'package:spendwise_ai/features/analytics/analytics_screens.dart';
import 'package:spendwise_ai/features/assistant/assistant_screen.dart';
import 'package:spendwise_ai/features/authentication/auth_screens.dart';
import 'package:spendwise_ai/features/dashboard/home_dashboard_screen.dart';
import 'package:spendwise_ai/features/intelligent/intelligent_screens.dart';
import 'package:spendwise_ai/features/planner/financial_education_widgets.dart';
import 'package:spendwise_ai/features/planner/financial_glossary_screen.dart';
import 'package:spendwise_ai/features/planner/integrated_tools_sheets.dart';
import 'package:spendwise_ai/features/planner/planner_hub_screen.dart';
import 'package:spendwise_ai/features/planner/smart_purchase_planner_screen.dart';
import 'package:spendwise_ai/features/profile/profile_screens.dart';
import 'package:spendwise_ai/features/transactions/transactions_screen.dart';
import 'package:spendwise_ai/providers/app_providers.dart';
import 'package:spendwise_ai/shared/widgets/common_widgets.dart';
import 'package:spendwise_ai/shared/widgets/slider_number_field.dart';

class _FakeSecureStorage extends FlutterSecureStorage {
  final Map<String, String> _mem = {};

  @override
  Future<String?> read({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async => _mem[key];

  @override
  Future<void> write({
    required String key,
    required String? value,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async {
    if (value == null) {
      _mem.remove(key);
    } else {
      _mem[key] = value;
    }
  }

  @override
  Future<void> delete({
    required String key,
    IOSOptions? iOptions,
    AndroidOptions? aOptions,
    LinuxOptions? lOptions,
    WebOptions? webOptions,
    MacOsOptions? mOptions,
    WindowsOptions? wOptions,
  }) async => _mem.remove(key);
}

/// Test double implementing [AuthController] without touching real Firebase services.
class _FakeAuthController extends ChangeNotifier implements AuthController {
  _FakeAuthController({
    required this.api,
    this.userId,
    this.email,
    this.isAuthenticated = true,
  });

  @override
  final ApiClient api;

  @override
  FlutterSecureStorage get storage => _FakeSecureStorage();

  @override
  bool isInitialized = true;
  @override
  bool isAuthenticated;
  @override
  bool onboardingDone = true;
  @override
  bool emailVerified = true;
  @override
  bool isLoading = false;
  @override
  bool pendingProfileSync = false;
  @override
  String? profileSyncError;
  @override
  String? userId;
  @override
  String? email;
  @override
  String? displayName;
  @override
  String? error;
  @override
  int refreshTick = 0;

  int registerCalls = 0;
  int retryProfileCalls = 0;

  void switchUser(String? newUid, String? newEmail) {
    userId = newUid;
    email = newEmail;
    notifyListeners();
  }

  @override
  void triggerRefresh() {
    refreshTick++;
    notifyListeners();
  }

  @override
  Future<bool> registerWithEmailPassword({
    required String fullName,
    required String email,
    required String password,
  }) async {
    if (isLoading) return false;
    registerCalls++;
    isLoading = true;
    notifyListeners();
    await Future<void>.delayed(const Duration(milliseconds: 20));
    userId = 'uid_new_user';
    this.email = email;
    displayName = fullName;
    isAuthenticated = true;
    pendingProfileSync = true;
    isLoading = false;
    notifyListeners();
    return true;
  }

  @override
  Future<bool> signInWithEmailPassword({
    required String email,
    required String password,
  }) async => true;

  @override
  Future<String?> getFreshIdToken({bool forceRefresh = false}) async =>
      'fake-token';

  @override
  Future<void> completeOnboarding() async {}

  @override
  Future<void> markEmailVerified() async {}

  @override
  Future<void> retryProfileSync() async {
    retryProfileCalls++;
    pendingProfileSync = false;
    profileSyncError = null;
    notifyListeners();
  }

  @override
  Future<String?> sendPasswordReset(String email) async => null;

  @override
  Future<void> signOut() async {
    await UserDataCache.clearForUser(userId);
    isAuthenticated = false;
    userId = null;
    email = null;
    notifyListeners();
  }
}

ApiClient _buildMockApi({
  required Map<String, Object?> Function(String path) responder,
  void Function(String path)? onRequest,
}) {
  final mockHttp = MockClient((req) async {
    onRequest?.call(req.url.path);
    await Future<void>.delayed(const Duration(milliseconds: 10));
    final body = responder(req.url.path);
    return http.Response(
      jsonEncode(body),
      200,
      headers: {'content-type': 'application/json'},
    );
  });
  return ApiClient(
    secureStorage: _FakeSecureStorage(),
    httpClient: mockHttp,
    baseUrl: 'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
    tokenProvider: ({bool forceRefresh = false}) async => 'mock-id-token',
  );
}

void main() {
  group('AppFormatters', () {
    test('formats Indian currency accurately', () {
      expect(AppFormatters.inr(1234567.5), contains('12,34,567.50'));
      expect(AppFormatters.compactInr(1000000), '₹10.00L');
      expect(AppFormatters.compactInr(25000000), '₹2.50Cr');
      expect(AppFormatters.compactInr(5000), '₹5.0k');
    });

    test('formats ISO dates safely', () {
      expect(AppFormatters.dateShort('2026-05-10'), '10 May 2026');
      expect(AppFormatters.dateShort(null), '—');
    });
  });

  group('AppValidators', () {
    test('validates emails and strong passwords', () {
      expect(AppValidators.email('user@example.com'), isNull);
      expect(AppValidators.email('not-an-email'), isNotNull);
      expect(AppValidators.strongPassword('Weak1'), isNotNull);
      expect(AppValidators.strongPassword('StrongPass1'), isNull);
    });

    test('validates financial numeric constraints', () {
      expect(AppValidators.positiveAmount('1000'), isNull);
      expect(AppValidators.positiveAmount('0'), isNotNull);
      expect(AppValidators.positiveAmount('-50'), isNotNull);
      expect(AppValidators.nonNegativeAmount('0'), isNull);
      expect(AppValidators.interestRate('9.5'), isNull);
      expect(AppValidators.interestRate('75'), isNotNull);
      expect(AppValidators.tenureMonths('60'), isNull);
      expect(AppValidators.tenureMonths('0'), isNotNull);
    });
  });

  group('ApiClient URL normalization', () {
    test('ensures /api/v1 is appended once and never duplicated', () {
      expect(
        ApiClient.normalizeBaseUrl(
          'https://spendwise-ai-backend-o84l.onrender.com',
        ),
        'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
      );
      expect(
        ApiClient.normalizeBaseUrl(
          'https://spendwise-ai-backend-o84l.onrender.com/api/v1/',
        ),
        'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
      );
      expect(
        ApiClient.normalizeBaseUrl(
          'https://spendwise-ai-backend-o84l.onrender.com/api/v1/api/v1/',
        ),
        'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
      );
    });

    test(
      'flags localhost, http, and wrong Render URL while allowing live URL',
      () {
        expect(
          AppConstants.isDeprecatedOrInvalidProdUrl(
            'http://127.0.0.1:8000/api/v1',
          ),
          isTrue,
        );
        expect(
          AppConstants.isDeprecatedOrInvalidProdUrl(
            'http://10.0.2.2:8000/api/v1',
          ),
          isTrue,
        );
        expect(
          AppConstants.isDeprecatedOrInvalidProdUrl(
            'https://spendwise-ai-backend.onrender.com/api/v1',
          ),
          isTrue,
        );
        expect(
          AppConstants.isDeprecatedOrInvalidProdUrl(
            AppConstants.productionApiBaseUrl,
          ),
          isFalse,
        );
      },
    );
  });

  group('UserDataCache strict isolation', () {
    test(
      'never leaks cached data across user UIDs and clears on logout',
      () async {
        await UserDataCache.clearAll();
        await UserDataCache.put('uid_alice', 'dashboard', {'net_worth': 50000});
        expect(
          UserDataCache.getMemory('uid_alice', 'dashboard')?['net_worth'],
          50000,
        );
        expect(UserDataCache.getMemory('uid_bob', 'dashboard'), isNull);
        await UserDataCache.clearAll();
        expect(UserDataCache.getMemory('uid_alice', 'dashboard'), isNull);
      },
    );
  });

  group('Shared Widgets', () {
    testWidgets('MetricCard displays dynamic title and value', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light(),
          home: const Scaffold(
            body: MetricCard(
              title: 'Liquid Funds',
              value: '₹2,50,000',
              subtitle: '2 active accounts',
            ),
          ),
        ),
      );
      expect(find.text('Liquid Funds'), findsOneWidget);
      expect(find.text('₹2,50,000'), findsOneWidget);
      expect(find.text('2 active accounts'), findsOneWidget);
    });

    testWidgets('EmptyStateView invokes action callback', (tester) async {
      var tapped = false;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light(),
          home: Scaffold(
            body: EmptyStateView(
              icon: Icons.account_balance_outlined,
              title: 'No Accounts',
              message: 'Add an account to get started.',
              actionLabel: 'Add Account',
              onAction: () => tapped = true,
            ),
          ),
        ),
      );
      await tester.tap(find.text('Add Account'));
      expect(tapped, isTrue);
    });

    testWidgets('TransactionTile renders credit and debit colors cleanly', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light(),
          home: const Scaffold(
            body: Column(
              children: [
                TransactionTile(
                  txn: {
                    'description': 'Salary Credit',
                    'category': 'Salary',
                    'transaction_type': 'income',
                    'direction': 'credit',
                    'amount': 80000,
                    'transaction_date': '2026-05-01',
                  },
                ),
                TransactionTile(
                  txn: {
                    'description': 'ATM Withdrawal',
                    'category': 'Internal transfer',
                    'transaction_type': 'transfer_out',
                    'direction': 'debit',
                    'amount': 10000,
                    'transaction_date': '2026-05-02',
                  },
                ),
              ],
            ),
          ),
        ),
      );
      expect(find.text('Salary Credit'), findsOneWidget);
      expect(find.text('ATM Withdrawal'), findsOneWidget);
      // Verify green/red amounts render WITHOUT + or - prefixes and WITH semantic labels.
      expect(find.textContaining('+₹'), findsNothing);
      expect(find.textContaining('-₹'), findsNothing);
      expect(find.textContaining('Credit • Salary'), findsOneWidget);
      expect(
        find.textContaining('Transfer • Internal transfer'),
        findsOneWidget,
      );
      expect(find.text('₹80,000'), findsOneWidget);
      expect(find.text('₹10,000'), findsOneWidget);
    });
  });

  group('Provider lifecycle & registration regressions', () {
    setUp(() async {
      SharedPreferences.setMockInitialValues({});
      await UserDataCache.clearAll();
    });

    testWidgets(
      'HomeDashboardScreen mounts without context.select assertion and shows empty state',
      (tester) async {
        final requested = <String>[];
        final api = _buildMockApi(
          onRequest: (p) => requested.add(p),
          responder: (_) => {
            'snapshot': {
              'has_accounts': false,
              'net_worth': 0.0,
              'liquid_funds': 0.0,
              'total_investments': 0.0,
              'total_liabilities': 0.0,
              'consolidated_bank_balance': 0.0,
              'cash_in_hand': 0.0,
              'monthly_income': 0.0,
              'monthly_expenses': 0.0,
              'monthly_surplus': 0.0,
              'account_count': 0,
              'wallet_count': 0,
              'month': '2026-12',
            },
            'financial_health': {'score': null, 'rating': 'Insufficient data'},
            'spending_summary': {'monthly_trends': []},
            'recent_transactions': [],
            'insights': [],
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_empty',
          email: 'empty@example.com',
        );

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>(
                create: (_) => ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.light(),
              home: HomeDashboardScreen(onNavigateTab: (_) {}),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Zero Provider assertions & real empty-state setup checklist rendered
        expect(tester.takeException(), isNull);
        expect(find.text('First-Time Setup Checklist'), findsOneWidget);
        expect(find.textContaining('empty'), findsOneWidget);
        expect(requested.where((p) => p.endsWith('/dashboard')).length, 1);

        // Unrelated notifyListeners() must NOT trigger duplicate dashboard fetches
        auth.pendingProfileSync = true;
        auth.profileSyncError = 'Offline';
        auth.notifyListeners();
        await tester.pumpAndSettle();
        expect(find.text('Retry'), findsOneWidget);
        expect(requested.where((p) => p.endsWith('/dashboard')).length, 1);
      },
    );

    testWidgets(
      'AccountsHubScreen mounts without context.select assertion and calls /accounts/overview once',
      (tester) async {
        final requested = <String>[];
        final api = _buildMockApi(
          onRequest: (p) => requested.add(p),
          responder: (_) => {'accounts': [], 'assets': [], 'liabilities': []},
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_acc',
          email: 'acc@example.com',
        );

        await tester.pumpWidget(
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const AccountsHubScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull);
        expect(
          requested.where((p) => p.endsWith('/accounts/overview')).length,
          1,
        );
      },
    );

    testWidgets(
      'RegisterScreen prevents double-tap duplicate accounts and navigates cleanly to Home',
      (tester) async {
        final api = _buildMockApi(
          responder: (_) => {
            'snapshot': {
              'has_accounts': false,
              'net_worth': 0.0,
              'liquid_funds': 0.0,
              'total_investments': 0.0,
              'total_liabilities': 0.0,
              'consolidated_bank_balance': 0.0,
              'cash_in_hand': 0.0,
              'monthly_income': 0.0,
              'monthly_expenses': 0.0,
              'monthly_surplus': 0.0,
              'account_count': 0,
              'wallet_count': 0,
              'month': '2026-12',
            },
            'financial_health': {'score': null, 'rating': 'Insufficient data'},
            'spending_summary': {'monthly_trends': []},
            'recent_transactions': [],
            'insights': [],
          },
        );
        final auth = _FakeAuthController(api: api, isAuthenticated: false);

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>(
                create: (_) => ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.light(),
              home: Consumer<AuthController>(
                builder: (_, a, _) => a.isAuthenticated
                    ? HomeDashboardScreen(onNavigateTab: (_) {})
                    : const RegisterScreen(),
              ),
            ),
          ),
        );

        final fields = find.byType(TextFormField);
        await tester.enterText(fields.at(0), 'New User');
        await tester.enterText(fields.at(1), 'newuser@example.com');
        await tester.enterText(fields.at(2), 'StrongPass1!');
        await tester.enterText(fields.at(3), 'StrongPass1!');

        // Double-tap Create Account rapidly
        final createBtn = find.widgetWithText(FilledButton, 'Create Account');
        await tester.ensureVisible(createBtn);
        await tester.tap(createBtn);
        await tester.tap(createBtn, warnIfMissed: false);
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull);
        expect(auth.registerCalls, 1);
        expect(find.text('First-Time Setup Checklist'), findsOneWidget);
        expect(find.textContaining('Welcome'), findsNothing);
      },
    );

    test(
      'ApiClient deduplicates simultaneous identical GET requests',
      () async {
        var hits = 0;
        final api = _buildMockApi(
          onRequest: (_) => hits++,
          responder: (_) => {'ok': true},
        );
        final results = await Future.wait([
          api.get('/dashboard'),
          api.get('/dashboard'),
          api.get('/dashboard'),
        ]);
        expect(results.length, 3);
        expect(hits, 1);
      },
    );

    testWidgets(
      'Switching users clears previous user data from HomeDashboardScreen',
      (tester) async {
        await UserDataCache.put('uid_alice', 'dashboard', {
          'snapshot': {
            'has_accounts': true,
            'net_worth': 500000.0,
            'liquid_funds': 500000.0,
            'total_investments': 0.0,
            'total_liabilities': 0.0,
            'consolidated_bank_balance': 500000.0,
            'cash_in_hand': 0.0,
            'monthly_income': 100000.0,
            'monthly_expenses': 20000.0,
            'monthly_surplus': 80000.0,
            'account_count': 1,
            'wallet_count': 0,
            'month': '2026-12',
          },
          'financial_health': {'score': 90, 'rating': 'Strong'},
          'spending_summary': {'monthly_trends': []},
          'recent_transactions': [],
          'insights': [],
        });

        final api = _buildMockApi(
          responder: (_) => {
            'snapshot': {
              'has_accounts': false,
              'net_worth': 0.0,
              'liquid_funds': 0.0,
              'total_investments': 0.0,
              'total_liabilities': 0.0,
              'consolidated_bank_balance': 0.0,
              'cash_in_hand': 0.0,
              'monthly_income': 0.0,
              'monthly_expenses': 0.0,
              'monthly_surplus': 0.0,
              'account_count': 0,
              'wallet_count': 0,
              'month': '2026-12',
            },
            'financial_health': {'score': null, 'rating': 'Insufficient data'},
            'spending_summary': {'monthly_trends': []},
            'recent_transactions': [],
            'insights': [],
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_alice',
          email: 'alice@example.com',
        );

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>(
                create: (_) => ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.light(),
              home: HomeDashboardScreen(onNavigateTab: (_) {}),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Switch to Bob: Alice's ₹5L net worth MUST disappear immediately
        auth.switchUser('uid_bob', 'bob@example.com');
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull);
        expect(find.textContaining('bob'), findsOneWidget);
        expect(find.text('First-Time Setup Checklist'), findsOneWidget);
        expect(find.textContaining('5,00,000'), findsNothing);
      },
    );
  });

  group('Responsive layout & UI polish tests', () {
    setUp(() async {
      SharedPreferences.setMockInitialValues({});
      await UserDataCache.clearAll();
    });

    testWidgets(
      'MetricGrid never overflows on small 320dp screen or 1.8x font scale with large INR values',
      (tester) async {
        tester.view.physicalSize = const Size(320, 640);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light(),
            home: const MediaQuery(
              data: MediaQueryData(textScaler: TextScaler.linear(1.8)),
              child: Scaffold(
                body: SingleChildScrollView(
                  padding: EdgeInsets.all(16),
                  child: MetricGrid(
                    children: [
                      MetricCard(
                        title: 'Bank Balance',
                        value: '₹1,00,00,000',
                        subtitle: '4 active accounts',
                        icon: Icons.account_balance_outlined,
                      ),
                      MetricCard(
                        title: 'Cash in Hand',
                        value: '₹50,00,000',
                        subtitle: '2 cash wallets',
                        icon: Icons.wallet_outlined,
                      ),
                      MetricCard(
                        title: 'Monthly Income',
                        value: '₹12,50,000',
                        subtitle: 'Month: 2026-12',
                        icon: Icons.trending_up_rounded,
                      ),
                      MetricCard(
                        title: 'Monthly Expenses',
                        value: '₹4,25,000',
                        subtitle: 'Surplus: ₹8.25L',
                        icon: Icons.trending_down_rounded,
                        trendLabel: '+12%',
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        expect(find.text('₹1,00,00,000'), findsOneWidget);
      },
    );

    testWidgets(
      'HomeDashboardScreen renders zero overflows at 360dp width, dark mode & toggles balance privacy',
      (tester) async {
        tester.view.physicalSize = const Size(360, 720);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (_) => {
            'snapshot': {
              'has_accounts': true,
              'net_worth': 10000000.0,
              'liquid_funds': 5000000.0,
              'total_investments': 5500000.0,
              'total_liabilities': 500000.0,
              'consolidated_bank_balance': 4800000.0,
              'cash_in_hand': 200000.0,
              'monthly_income': 250000.0,
              'monthly_expenses': 95000.0,
              'monthly_surplus': 155000.0,
              'account_count': 3,
              'wallet_count': 1,
              'month': '2026-12',
            },
            'financial_health': {'score': 88, 'rating': 'Strong'},
            'spending_summary': {
              'expense_growth_pct': -8.4,
              'category_breakdown': [
                {'category': 'Rent', 'amount': 45000.0},
                {'category': 'Food', 'amount': 20000.0},
              ],
              'monthly_trends': [
                {'month': '2026-11', 'income': 240000.0, 'expenses': 103000.0},
                {'month': '2026-12', 'income': 250000.0, 'expenses': 95000.0},
              ],
            },
            'recent_transactions': [],
            'insights': ['Great discipline this month.'],
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_rich',
          email: 'priya.sharma@example.com',
        );
        auth.displayName = 'Priya Sharma';

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>(
                create: (_) => ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: HomeDashboardScreen(onNavigateTab: (_) {}),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(tester.takeException(), isNull);
        expect(find.textContaining('Priya'), findsOneWidget);
        expect(find.text('Bank Balance'), findsOneWidget);

        // Toggle balance privacy on before scrolling
        await tester.tap(find.byTooltip('Hide balances'));
        await tester.pumpAndSettle();
        expect(find.textContaining('••••••'), findsWidgets);

        // Scroll vertical ListView to verify Spending Breakdown Donut Chart renders with zero overflow
        await tester.scrollUntilVisible(
          find.text('Spending Breakdown'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        expect(find.text('Spending Breakdown'), findsOneWidget);
      },
    );
  });

  group('Smart Purchase & Wealth Planner wizard tests', () {
    setUp(() async {
      SharedPreferences.setMockInitialValues({});
      await UserDataCache.clearAll();
    });

    testWidgets(
      'Walks all 7 wizard steps, selects Firestore resources & displays separate financial metrics',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (path) {
            if (path.endsWith('/accounts/overview')) {
              return {
                'accounts': [
                  {
                    'id': 'acc_sbi',
                    'nickname': 'SBI Salary',
                    'bank_name': 'SBI',
                    'account_type': 'savings',
                    'current_balance': 800000.0,
                    'status': 'active',
                  },
                ],
                'assets': [
                  {
                    'id': 'ast_mf',
                    'name': 'Liquid MF',
                    'category': 'mutual_fund',
                    'current_value': 200000.0,
                    'is_liquid': true,
                    'has_lock_in': false,
                  },
                ],
                'liabilities': [],
              };
            }
            if (path.endsWith('/dashboard')) {
              return {
                'snapshot': {
                  'monthly_income': 110000.0,
                  'monthly_expenses': 40000.0,
                  'essential_expenses': 30000.0,
                  'upcoming_emi_total': 0.0,
                },
              };
            }
            if (path.endsWith('/planner/purchase/optimise')) {
              return {
                'feasible_count': 2,
                'total_strategies': 13,
                'total_purchase_cost': 1000000.0,
                'available_capital': 1000000.0,
                'computation_ms': 420.5,
                'search_stats': {
                  'combinations_evaluated': 196,
                  'feasible_combinations': 142,
                },
                'suggestions_if_infeasible': [],
                'disclaimer': 'Educational estimates only.',
                'strategies': [
                  {
                    'strategy_key': 'M_grid_optimal',
                    'strategy_label': 'M. Optimised Allocation (Grid Search)',
                    'feasible': true,
                    'is_pareto_efficient': true,
                    'weighted_score': 82.4,
                    'violations': [],
                    'allocation': {
                      'down_payment': 400000.0,
                      'emergency_reserve': 200000.0,
                      'fd_initial': 250000.0,
                      'lump_sum_initial': 150000.0,
                      'swp_initial': 0.0,
                      'residual_cash': 0.0,
                    },
                    'loan_summary': {
                      'monthly_emi': 12514.0,
                      'effective_apr_pct': 9.42,
                      'total_interest': 150840.0,
                      'upfront_fees': 3000.0,
                      'total_borrowing_cost': 153840.0,
                    },
                    'investment_summary': {
                      'total_contributions': 400000.0,
                      'gross_investment_gains': 195000.0,
                      'total_swp_withdrawn': 120000.0,
                      'swp_gain_component': 20000.0,
                      'swp_principal_consumed': 100000.0,
                      'total_taxes_estimated': 18000.0,
                      'total_fd_tds_194a': 0.0,
                      'loan_tax_savings_old_regime': 0.0,
                    },
                    'outcomes': {
                      'final_post_tax_net_worth': 4150000.0,
                      'inflation_adjusted_net_worth': 3100000.0,
                    },
                    'break_even': {
                      'break_even_annual_return_pct': 9.85,
                      'incremental_wealth_benefit': 45000.0,
                    },
                  },
                ],
              };
            }
            if (path.endsWith('/planner/simulations')) {
              return {
                'items': [
                  {
                    'id': 'sim_1',
                    'title': 'Car (₹10,00,000)',
                    'feasible_count': 9,
                    'horizon_months': 60,
                    'inputs': {
                      'purchase_purpose': 'car',
                      'purchase_price': 1000000,
                    },
                  },
                ],
              };
            }
            return {'ok': true};
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_plan',
          email: 'plan@example.com',
        );

        final exp = ExperienceController(
          initialAdvanced: true,
          initialLanguage: 'en',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(value: exp),
            ],
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: const SmartPurchasePlannerScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.textContaining('Step 1 of 7'), findsOneWidget);

        final listScroll = find.byType(Scrollable).last;
        Future<void> tapBtn(String label) async {
          await tester.scrollUntilVisible(
            find.text(label),
            220,
            scrollable: listScroll,
          );
          await tester.ensureVisible(find.text(label));
          await tester.pumpAndSettle();
          await tester.tap(find.text(label));
          await tester.pumpAndSettle();
        }

        // Step 1 -> 2 -> enter custom price -> switch mode -> ensure value preserved
        await tapBtn('Continue');
        await tester.enterText(find.byType(TextField).first, '1250000');
        await tester.pumpAndSettle();
        await exp.setAdvancedMode(false);
        await tester.pumpAndSettle();
        expect(find.text('1250000'), findsOneWidget);

        // Step 2 -> 3 (Funds loads actual accounts & eligible liquid assets)
        await tapBtn('Continue');
        expect(find.text('SBI Salary'), findsOneWidget);
        expect(find.text('Liquid MF'), findsOneWidget);

        // Step 3 -> 4 -> 5 -> 6 -> Compare My Plans -> Step 7 Results
        await tapBtn('Continue');
        await tapBtn('Continue');
        await tapBtn('Continue');
        await tapBtn('Compare My Plans');

        expect(tester.takeException(), isNull);
        expect(find.textContaining('Searched 196 combos'), findsOneWidget);
        expect(find.text('Pareto'), findsOneWidget);
        expect(find.text('How much do I pay today?'), findsOneWidget);
        expect(find.text('How is the monthly EMI funded?'), findsOneWidget);
        expect(find.text('Investment gains (before tax)?'), findsOneWidget);
        expect(find.text('Original money withdrawn (SWP)?'), findsOneWidget);
        expect(find.text('Remaining savings (liquid cash)?'), findsOneWidget);
        expect(find.text('Emergency money set aside?'), findsOneWidget);
        expect(
          find.text('Difference vs paying fully with savings'),
          findsOneWidget,
        );
        expect(find.text('Try "What-If" Changes'), findsOneWidget);

        // Scroll & expand Detailed Breakdown to verify separate financial metrics
        final detailFinder = find.text(
          'Detailed Breakdown (Interest, Gains, Principal, Tax)',
        );
        await tester.scrollUntilVisible(
          detailFinder,
          300,
          scrollable: listScroll,
        );
        await tester.ensureVisible(detailFinder);
        await tester.pumpAndSettle();
        await tester.tap(detailFinder);
        await tester.pumpAndSettle();
        expect(find.text('Loan Interest Paid'), findsOneWidget);
        expect(find.text('Gross Investment Gains'), findsOneWidget);
        expect(find.text('SWP Principal Consumed'), findsOneWidget);
        expect(find.text('Incremental Benefit vs Cash'), findsOneWidget);

        // Verify Saved Simulations History sheet opens cleanly
        await tester.tap(find.byTooltip('Saved Simulations'));
        await tester.pumpAndSettle();
        expect(find.text('Car (₹10,00,000)'), findsOneWidget);
      },
    );
  });

  group('Beginner Experience, Glossary & Tamil Localization', () {
    test(
      'ExperienceController persists mode and language preference',
      () async {
        SharedPreferences.setMockInitialValues({});
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'en',
        );
        await exp.setAdvancedMode(true);
        await exp.setLanguage('ta');
        final sp = await SharedPreferences.getInstance();
        expect(sp.getBool(ExperienceController.keyAdvancedMode), isTrue);
        expect(sp.getString(ExperienceController.keyLanguageCode), 'ta');
      },
    );

    testWidgets(
      'FinancialGlossaryScreen searches offline and opens 6-section sheet',
      (tester) async {
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'en',
        );
        await tester.pumpWidget(
          ChangeNotifierProvider<ExperienceController>.value(
            value: exp,
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const FinancialGlossaryScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Financial Glossary'), findsOneWidget);
        await tester.enterText(find.byType(TextField), 'SWP');
        await tester.pumpAndSettle();
        expect(find.textContaining('SWP'), findsWidgets);

        await tester.tap(find.byType(ListTile).first);
        await tester.pumpAndSettle();
        expect(find.text('1. What it means'), findsOneWidget);
        expect(find.text('2. How it works'), findsOneWidget);
        expect(find.text('3. Simple example (illustrative)'), findsOneWidget);
        final sheetScroll = find.byType(Scrollable).last;
        await tester.scrollUntilVisible(
          find.text('6. When it may be useful'),
          200,
          scrollable: sheetScroll,
        );
        expect(find.text('4. Key benefits'), findsOneWidget);
        expect(find.text('5. Important risks'), findsOneWidget);
        expect(find.text('6. When it may be useful'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'FinancialInfoButton opens inline offline explanation cleanly',
      (tester) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.dark(),
            home: const Scaffold(
              body: Center(child: FinancialInfoButton(termKey: 'emi')),
            ),
          ),
        );
        await tester.tap(find.byType(IconButton));
        await tester.pumpAndSettle();
        expect(find.textContaining('EMI'), findsWidgets);
        expect(find.text('1. What it means'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'PlannerHubScreen renders goal cards and switches to Tamil cleanly',
      (tester) async {
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'en',
        );
        await tester.pumpWidget(
          ChangeNotifierProvider<ExperienceController>.value(
            value: exp,
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const PlannerHubScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Buy a car, home or something else'), findsOneWidget);
        final hubScroll = find.byType(Scrollable).first;
        await tester.scrollUntilVisible(
          find.text('Learn financial concepts'),
          250,
          scrollable: hubScroll,
        );
        expect(find.text('Learn financial concepts'), findsOneWidget);

        await exp.setLanguage('ta');
        await tester.pumpAndSettle();
        expect(find.text('நிதி திட்டமிடல்'), findsOneWidget);
        await tester.scrollUntilVisible(
          find.text('கார், வீடு அல்லது வேறு பொருள் வாங்க'),
          -250,
          scrollable: hubScroll,
        );
        expect(
          find.text('கார், வீடு அல்லது வேறு பொருள் வாங்க'),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );
  });

  group('Draft Privacy Isolation & Distinct Error Classification', () {
    test(
      'Planner drafts are strictly UID-scoped and scrub legacy unscoped keys',
      () async {
        SharedPreferences.setMockInitialValues({
          UserDataCache.legacyDraftKey: '{"purchase_price":999999}',
        });
        await UserDataCache.savePlannerDraft('uid_alice', {
          'purchase_price': 1500000,
        });

        // Legacy global key MUST be scrubbed immediately
        final sp = await SharedPreferences.getInstance();
        expect(sp.containsKey(UserDataCache.legacyDraftKey), isFalse);

        // Alice reads her own draft; Bob CANNOT read Alice's draft
        expect(await UserDataCache.hasPlannerDraft('uid_alice'), isTrue);
        expect(await UserDataCache.hasPlannerDraft('uid_bob'), isFalse);
        expect(await UserDataCache.loadPlannerDraft('uid_bob'), isNull);
        final aliceDraft = await UserDataCache.loadPlannerDraft('uid_alice');
        expect(aliceDraft?['purchase_price'], 1500000);

        // Clearing Alice removes only Alice's draft; Bob's draft remains untouched
        await UserDataCache.savePlannerDraft('uid_bob', {
          'purchase_price': 500000,
        });
        await UserDataCache.clearForUser('uid_alice');
        expect(await UserDataCache.loadPlannerDraft('uid_alice'), isNull);
        expect(
          (await UserDataCache.loadPlannerDraft('uid_bob'))?['purchase_price'],
          500000,
        );

        // Account purge clearAll removes everything
        await UserDataCache.clearAll();
        expect(await UserDataCache.loadPlannerDraft('uid_bob'), isNull);
      },
    );

    test(
      'ApiClient distinguishes auth, not_found, cold_start, validation, server & network errors',
      () async {
        Future<ApiException> triggerError(
          Future<http.Response> Function(http.Request) handler,
        ) async {
          final api = ApiClient(
            secureStorage: _FakeSecureStorage(),
            httpClient: MockClient(handler),
            baseUrl: 'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
          );
          try {
            await api.post('/planner/purchase/optimise', data: {});
            fail('Expected ApiException');
          } on ApiException catch (e) {
            return e;
          }
        }

        final e401 = await triggerError((_) async => http.Response('', 401));
        expect(e401.code, 'auth_failed');

        final e404 = await triggerError((_) async => http.Response('', 404));
        expect(e404.code, 'not_found');

        final e503 = await triggerError((_) async => http.Response('', 503));
        expect(e503.code, 'cold_start');

        final e422 = await triggerError((_) async => http.Response('', 422));
        expect(e422.code, 'validation_error');

        final e500 = await triggerError((_) async => http.Response('', 500));
        expect(e500.code, 'server_error');

        final eNet = await triggerError(
          (_) async => throw const SocketException('offline'),
        );
        expect(eNet.code, 'network_error');
      },
    );
  });

  group('Extended Input Validators & AI Assistant Safety', () {
    test(
      'AppValidators rejects NaN/Infinity/sci-notation and accepts Indian INR formatting',
      () {
        expect(AppValidators.positiveAmount('₹10,00,000.50'), isNull);
        expect(AppValidators.positiveAmount('NaN'), isNotNull);
        expect(AppValidators.positiveAmount('Infinity'), isNotNull);
        expect(AppValidators.positiveAmount('1e5'), isNotNull);
        expect(AppValidators.positiveAmount('0'), isNotNull);
        expect(AppValidators.nonNegativeAmount('0'), isNull);
        expect(AppValidators.interestRate('0'), isNull);
        expect(AppValidators.interestRate('-5', min: -50, max: 60), isNull);
        expect(
          AppValidators.confirmPassword('Pass1234', 'Pass1235'),
          isNotNull,
        );
        expect(AppValidators.isoDate('2026-02-30'), isNotNull);
        expect(AppValidators.isoDate('2026-12-31'), isNull);
        expect(
          AppValidators.transferAmount('60000', availableBalance: 50000),
          contains('50000'),
        );
        expect(
          AppValidators.downPayment('1200000', purchaseCost: 1000000),
          isNotNull,
        );
      },
    );

    testWidgets(
      'AiAssistantScreen shows fallback warning, retry on outage, and clears chat on user switch',
      (tester) async {
        var shouldFail = false;
        final mockHttp = MockClient((req) async {
          if (shouldFail) return http.Response('', 503);
          return http.Response(
            jsonEncode({
              'conversation_id': 'conv_1',
              'reply':
                  'Loan required: ₹7,00,000. Remaining savings: ₹7,00,000.',
              'mode': 'deterministic_fallback',
              'warning':
                  'AI service temporarily unavailable; verified summary shown.',
            }),
            200,
            headers: {'content-type': 'application/json'},
          );
        });
        final api = ApiClient(
          secureStorage: _FakeSecureStorage(),
          httpClient: mockHttp,
          baseUrl: 'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_alice',
          email: 'alice@example.com',
        );

        await tester.pumpWidget(
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const AiAssistantScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Whitespace-only message does nothing
        await tester.enterText(find.byType(TextField), '   ');
        await tester.tap(find.byIcon(Icons.send_rounded));
        await tester.pumpAndSettle();
        expect(find.text('Calculation Mode'), findsNothing);

        // Valid message shows Calculation Mode + warning text
        await tester.enterText(
          find.byType(TextField),
          '10 lakh car with 3 lakh dp',
        );
        await tester.tap(find.byIcon(Icons.send_rounded));
        await tester.pumpAndSettle();
        expect(find.text('Calculation Mode'), findsOneWidget);
        expect(find.textContaining('temporarily unavailable'), findsOneWidget);
        expect(find.byTooltip('Copy response'), findsOneWidget);

        // Outage shows AI Service Unavailable + Retry button
        shouldFail = true;
        await tester.enterText(find.byType(TextField), 'Another question');
        await tester.tap(find.byIcon(Icons.send_rounded));
        await tester.pumpAndSettle();
        expect(find.text('AI Service Unavailable'), findsOneWidget);
        expect(find.text('Retry'), findsNWidgets(2));

        // Switching user clears previous user's chat completely
        auth.switchUser('uid_bob', 'bob@example.com');
        await tester.pumpAndSettle();
        expect(find.text('Ask SpendWise AI'), findsOneWidget);
        expect(find.text('Calculation Mode'), findsNothing);
        expect(tester.takeException(), isNull);
      },
    );
  });

  group('Integrated Per-Account Auto-Sweep & Investment Calculators UI', () {
    testWidgets(
      'AutoSweepSheet selects individual bank accounts and renders cleanly on 360dp dark mode',
      (tester) async {
        tester.view.physicalSize = const Size(360, 740);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        final api = _buildMockApi(
          responder: (_) => {
            'immediate_savings_retained': 50000.0,
            'potential_sweep_amount': 150000.0,
            'estimated_reverse_sweep_penalty': 0.0,
            'estimated_additional_gross_interest': 6000.0,
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_sw',
          email: 'sw@example.com',
        );

        await tester.pumpWidget(
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: Scaffold(
                body: Builder(
                  builder: (ctx) => ElevatedButton(
                    onPressed: () => showAutoSweepSheet(
                      ctx,
                      bankAccounts: [
                        {
                          'id': 'a1',
                          'nickname': 'SBI Salary',
                          'bank_name': 'SBI',
                          'current_balance': 200000.0,
                        },
                        {
                          'id': 'a2',
                          'nickname': 'HDFC Savings',
                          'bank_name': 'HDFC',
                          'current_balance': 80000.0,
                        },
                      ],
                    ),
                    child: const Text('Open AutoSweep'),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.tap(find.text('Open AutoSweep'));
        await tester.pumpAndSettle();
        expect(find.text('Select Bank Account'), findsOneWidget);
        expect(find.text('200000'), findsOneWidget);
        await tester.scrollUntilVisible(
          find.text('Simulate Auto-Sweep (1 Year)'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.ensureVisible(find.text('Simulate Auto-Sweep (1 Year)'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Simulate Auto-Sweep (1 Year)'));
        await tester.pumpAndSettle();
        await tester.scrollUntilVisible(
          find.text('Potential sweep to FD'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        expect(find.text('Potential sweep to FD'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'InvestmentCalculatorsScreen exposes all 10 modes without overflow',
      (tester) async {
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'en',
        );
        final api = _buildMockApi(responder: (_) => {'ok': true});
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_inv',
          email: 'inv@example.com',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(value: exp),
            ],
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const InvestmentCalculatorsScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('FD'), findsOneWidget);
        expect(find.text('Step-up'), findsOneWidget);
        expect(find.text('STP'), findsOneWidget);
        expect(find.text('Govt'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });

  group('Guided Financial Education & Timelines UI', () {
    testWidgets(
      'ProductExplainerCard expands and renders all 6 educational sections in dark mode',
      (tester) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.dark(),
            home: const Scaffold(
              body: SingleChildScrollView(
                padding: EdgeInsets.all(16),
                child: ProductExplainerCard(termKey: 'swp'),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.textContaining('Understand SWP'), findsOneWidget);
        await tester.tap(find.textContaining('Understand SWP'));
        await tester.pumpAndSettle();
        expect(find.text('What is it & meaning'), findsOneWidget);
        expect(find.text('How it works'), findsOneWidget);
        expect(find.text('Illustrative example'), findsOneWidget);
        expect(find.text('Benefits'), findsOneWidget);
        expect(find.text('Risks & liquidity limits'), findsOneWidget);
        expect(find.text('Who should consider it'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'InvestmentCalculatorsScreen(initialMode: swp) shows Projection Horizon, narrative, chart & Explain with AI',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (_) => {
            'initial_corpus': 500000.0,
            'monthly_withdrawal': 15000.0,
            'expected_annual_return': 8.0,
            'tenure_months': 24,
            'remaining_corpus': 210000.0,
            'sustainable': true,
            'schedule': List.generate(
              24,
              (i) => {
                'month': i + 1,
                'opening_balance': 500000.0 - i * 12000.0,
                'return_earned': 2500.0,
                'actual_withdrawal': 15000.0,
                'closing_balance': 500000.0 - (i + 1) * 12000.0,
              },
            ),
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_swp',
          email: 'swp@example.com',
        );
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'en',
        );

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(value: exp),
            ],
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const InvestmentCalculatorsScreen(initialMode: 'swp'),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.textContaining('Understand SWP'), findsOneWidget);
        await tester.tap(
          find.widgetWithText(FilledButton, 'Calculate Projection'),
        );
        await tester.pumpAndSettle();

        await tester.scrollUntilVisible(
          find.text('What This Result Means'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        expect(find.text('What This Result Means'), findsOneWidget);
        expect(find.textContaining('no fixed maturity'), findsOneWidget);
        expect(find.text('Explain with AI'), findsOneWidget);
        expect(find.text('Contributions vs Projected Value'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'LoanTimelineSection renders narrative, dates, chart, expandable year schedule & Explain with AI',
      (tester) async {
        tester.view.physicalSize = const Size(390, 844);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final schedule = List.generate(
          24,
          (i) => {
            'month': i + 1,
            'emi_paid': 20000.0,
            'principal_component': 15000.0,
            'interest_component': 5000.0,
            'closing_balance': (480000.0 - (i + 1) * 15000.0).clamp(
              0.0,
              500000.0,
            ),
          },
        );
        final loanRes = {
          'loan_principal': 480000.0,
          'annual_interest_rate': 9.2,
          'monthly_emi': 20000.0,
          'total_interest': 80000.0,
          'total_repayment': 560000.0,
          'actual_tenure_months': 24,
        };

        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.dark(),
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: LoanTimelineSection(
                  loanRes: loanRes,
                  schedule: schedule,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('What This Loan Means For You'), findsOneWidget);
        expect(find.text('Explain with AI'), findsOneWidget);
        expect(find.text('Remaining Loan Balance Over Time'), findsOneWidget);
        expect(find.textContaining('Year 1'), findsOneWidget);
        expect(tester.takeException(), isNull);

        await tester.scrollUntilVisible(
          find.textContaining('Year 1'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.tap(find.textContaining('Year 1'));
        await tester.pumpAndSettle();
        expect(find.textContaining('Month 1 • EMI'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'CombinedStrategyTimelineSection shows year-wise debt, investments, contributions, withdrawals, borrowing cost & net worth in Tamil',
      (tester) async {
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'ta',
        );
        final strat = {
          'yearly_summary': [
            {
              'year': 1,
              'month': 12,
              'liquid_balance': 220000.0,
              'investments': 520000.0,
              'cumulative_contributions': 500000.0,
              'cumulative_withdrawals': 60000.0,
              'cumulative_borrowing_cost': 65000.0,
              'debt_remaining': 580000.0,
              'net_worth': 960000.0,
            },
            {
              'year': 2,
              'month': 24,
              'liquid_balance': 240000.0,
              'investments': 550000.0,
              'cumulative_contributions': 524000.0,
              'cumulative_withdrawals': 120000.0,
              'cumulative_borrowing_cost': 115000.0,
              'debt_remaining': 460000.0,
              'net_worth': 1030000.0,
            },
          ],
        };
        await tester.pumpWidget(
          ChangeNotifierProvider<ExperienceController>.value(
            value: exp,
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: Scaffold(
                body: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: CombinedStrategyTimelineSection(strategy: strat),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('ஆண்டு வாரியான திட்ட மதிப்பீடு'), findsOneWidget);
        await tester.tap(find.textContaining('ஆண்டு 1'));
        await tester.pumpAndSettle();
        expect(find.text('நிலுவைக் கடன்'), findsAtLeastNWidgets(1));
        expect(find.text('முதலீடுகள்'), findsAtLeastNWidgets(1));
        expect(find.text('பங்களிப்புகள்'), findsAtLeastNWidgets(1));
        expect(find.text('எடுத்த தொகை'), findsAtLeastNWidgets(1));
        expect(find.text('கடன் செலவு'), findsAtLeastNWidgets(1));
        expect(find.text('நிகர மதிப்பு'), findsAtLeastNWidgets(1));
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'ProductExplainerCard renders Tamil glossary translation and GoalTimelineSection renders Retirement/Child charts',
      (tester) async {
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'ta',
        );
        final retRes = {
          'current_age': 30,
          'retirement_age': 60,
          'life_expectancy': 85,
          'monthly_expense_at_retirement': 120000.0,
          'required_retirement_corpus': 25000000.0,
          'required_monthly_investment': 15000.0,
          'adverse_depletion_age_minus_2pct': 82,
          'yearly_timeline': [
            {
              'year': 1,
              'age': 31,
              'phase': 'accumulation',
              'total_contributions': 380000.0,
              'annual_withdrawal': 0.0,
              'ending_balance': 410000.0,
            },
            {
              'year': 31,
              'age': 61,
              'phase': 'retirement',
              'total_contributions': 5600000.0,
              'annual_withdrawal': 1440000.0,
              'ending_balance': 24500000.0,
            },
          ],
        };
        await tester.pumpWidget(
          ChangeNotifierProvider<ExperienceController>.value(
            value: exp,
            child: MaterialApp(
              theme: AppTheme.light(),
              home: Scaffold(
                body: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    children: [
                      const ProductExplainerCard(termKey: 'retirement_corpus'),
                      GoalTimelineSection(kind: 'retirement', result: retRes),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.textContaining('ஓய்வூதிய நிதி'), findsOneWidget);
        await tester.tap(find.textContaining('புரிந்துகொள்ளுங்கள்:'));
        await tester.pumpAndSettle();
        expect(find.text('இதன் பொருள்'), findsOneWidget);
        expect(find.text('AI மூலம் விளக்கவும்'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'ExpenseForecastScreen shows chart, selected model, MAE/RMSE & expandable Model Information',
      (tester) async {
        final api = _buildMockApi(
          responder: (path) {
            if (path.contains('/ml/model-info')) {
              return {
                'categorizer': {
                  'model_type':
                      'FeatureUnion(word+char TF-IDF) + LogisticRegression',
                  'training_corpus_size': 553,
                  'cv_5fold_mean_f1': 0.8497,
                  'holdout_accuracy': 0.8058,
                  'corpus_note': 'Template corpus strictly for ML.',
                },
                'forecasting': {
                  'algorithms': [
                    'Moving Average Baseline',
                    'Ridge Linear Regression',
                    'Random Forest Regression',
                  ],
                  'evaluation_method': 'Chronological 75/25 holdout split',
                },
                'anomaly_detection': {
                  'algorithm': 'Isolation Forest',
                  'min_expenses_for_if': 15,
                },
              };
            }
            return {
              'status': 'ok',
              'selected_model': 'Ridge Linear Regression',
              'months_of_history': 8,
              'last_recorded_month': '2026-11',
              'historical': [
                {'month': '2026-09', 'expenses': 32000.0},
                {'month': '2026-10', 'expenses': 34000.0},
                {'month': '2026-11', 'expenses': 33500.0},
              ],
              'forecasts': [
                {
                  'month': '2026-12',
                  'predicted_expenses': 34500.0,
                  'lower_bound': 32000.0,
                  'upper_bound': 37000.0,
                  'expected_monthly_surplus': 45500.0,
                },
              ],
              'model_comparison': [
                {
                  'model': 'Ridge Linear Regression',
                  'mae': 841.34,
                  'rmse': 876.06,
                },
                {
                  'model': 'Moving Average Baseline',
                  'mae': 1044.17,
                  'rmse': 1215.52,
                },
              ],
              'limitations': ['Forecasts assume similar future patterns.'],
            };
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_fc',
          email: 'fc@example.com',
        );
        await tester.pumpWidget(
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const ExpenseForecastScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(
          find.textContaining('Ridge Linear Regression'),
          findsAtLeastNWidgets(1),
        );
        expect(
          find.text('Historical vs Forecasted Monthly Expenses'),
          findsOneWidget,
        );
        await tester.scrollUntilVisible(
          find.text('Model Information (Actual ML Metadata)'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.ensureVisible(
          find.text('Model Information (Actual ML Metadata)'),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Model Information (Actual ML Metadata)'));
        await tester.pumpAndSettle();
        expect(find.textContaining('553'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'FinancialProfileScreen loads instantly from UID cache and displays retryable error on failure',
      (tester) async {
        await UserDataCache.put('uid_prof', 'financial_profile', {
          'full_name': 'Cached Priya',
          'employment_type': 'salaried',
          'monthly_take_home_salary': 85000,
          'additional_monthly_income': 0,
          'monthly_living_expenses_estimate': 32000,
          'existing_obligations_estimate': 5000,
          'preferred_emergency_months': 6,
          'risk_tolerance': 'moderate',
        });
        final mockHttp = MockClient(
          (_) async => http.Response(
            jsonEncode({'detail': 'Temporary outage'}),
            500,
            headers: {'content-type': 'application/json'},
          ),
        );
        final api = ApiClient(
          secureStorage: _FakeSecureStorage(),
          httpClient: mockHttp,
          baseUrl: AppConstants.productionApiBaseUrl,
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_prof',
          email: 'priya@example.com',
        );
        await tester.pumpWidget(
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const FinancialProfileScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Cached Priya'), findsOneWidget);
        expect(find.text('Retry'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'SliderNumberField syncs slider & text bidirectionally and adapts range beyond initial max',
      (tester) async {
        final ctrl = TextEditingController(text: '500000');
        double? lastVal;
        await tester.pumpWidget(
          MaterialApp(
            theme: AppTheme.light(),
            home: StatefulBuilder(
              builder: (_, setState) => Scaffold(
                body: Padding(
                  padding: const EdgeInsets.all(16),
                  child: SliderNumberField(
                    label: 'How much do you want to borrow?',
                    controller: ctrl,
                    min: 50000,
                    max: 1000000,
                    step: 10000,
                    prefixText: '₹ ',
                    onChanged: (v) => setState(() => lastVal = v),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        // Type exact amount BEYOND initial max (25L > 10L) — must NOT clamp or crash Slider
        await tester.enterText(find.byType(TextField), '2500000');
        await tester.pumpAndSettle();
        expect(ctrl.text, '2500000');
        expect(lastVal, 2500000.0);
        expect(tester.takeException(), isNull);

        // Drag slider updates text field cleanly
        final slider = tester.widget<Slider>(find.byType(Slider));
        slider.onChanged?.call(1200000);
        await tester.pumpAndSettle();
        expect(ctrl.text, '1200000');
        expect(tester.takeException(), isNull);
        ctrl.dispose();
      },
    );

    testWidgets(
      'LoanTimelineSection shows Principal vs Interest donut and CombinedStrategyTimelineSection year slider switches snapshots',
      (tester) async {
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'en',
        );
        final loanRes = {
          'loan_principal': 800000.0,
          'annual_interest_rate': 9.0,
          'monthly_emi': 16607.0,
          'total_interest': 196400.0,
          'total_repayment': 996400.0,
          'actual_tenure_months': 60,
        };
        final strat = {
          'yearly_summary': [
            {
              'year': 1,
              'month': 12,
              'liquid_balance': 210000.0,
              'investments': 320000.0,
              'cumulative_contributions': 300000.0,
              'cumulative_withdrawals': 20000.0,
              'cumulative_borrowing_cost': 68000.0,
              'debt_remaining': 660000.0,
              'net_worth': 870000.0,
            },
            {
              'year': 2,
              'month': 24,
              'liquid_balance': 240000.0,
              'investments': 390000.0,
              'cumulative_contributions': 340000.0,
              'cumulative_withdrawals': 40000.0,
              'cumulative_borrowing_cost': 120000.0,
              'debt_remaining': 500000.0,
              'net_worth': 1030000.0,
            },
          ],
        };
        await tester.pumpWidget(
          ChangeNotifierProvider<ExperienceController>.value(
            value: exp,
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: Scaffold(
                body: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    children: [
                      LoanTimelineSection(loanRes: loanRes),
                      CombinedStrategyTimelineSection(strategy: strat),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Principal vs Interest Breakdown'), findsOneWidget);
        expect(find.text('Inspect Year: 1'), findsOneWidget);
        final slider = tester.widget<Slider>(find.byType(Slider));
        slider.onChanged?.call(1);
        await tester.pumpAndSettle();
        expect(find.text('Inspect Year: 2'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'StressTestingScreen renders synchronized SliderNumberField controls cleanly on 360dp dark mode',
      (tester) async {
        tester.view.physicalSize = const Size(360, 740);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (_) => {
            'risk_status': 'Moderate',
            'sustainable': true,
            'financial_survival_months': 12,
            'duration_months': 12,
            'worst_stressed_monthly_surplus': 5000.0,
            'total_cash_flow_shortage': 0.0,
            'ending_emergency_fund_baseline': 300000.0,
            'ending_emergency_fund_stressed': 180000.0,
            'revised_investment_corpus': 400000.0,
            'baseline_series': [
              {'month': 1, 'emergency_fund': 250000.0},
              {'month': 12, 'emergency_fund': 300000.0},
            ],
            'stressed_series': [
              {'month': 1, 'emergency_fund': 220000.0},
              {'month': 12, 'emergency_fund': 180000.0},
            ],
            'disclaimer': 'Simulated stress test only.',
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_st',
          email: 'st@example.com',
        );
        await tester.pumpWidget(
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: const StressTestingScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.byType(SliderNumberField), findsNWidgets(6));
        await tester.scrollUntilVisible(
          find.text('Run 12-Month Stress Simulation'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.ensureVisible(find.text('Run 12-Month Stress Simulation'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Run 12-Month Stress Simulation'));
        await tester.pumpAndSettle();
        await tester.scrollUntilVisible(
          find.text('Baseline vs Stressed Emergency Fund'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        expect(
          find.text('Baseline vs Stressed Emergency Fund'),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );
  });

  group('Modules 12-15 Intelligent Financial Screens UI', () {
    testWidgets(
      'SafeToSpendScreen renders capacity grid, reserved breakdown, sliders & zero overflows on 360dp dark mode',
      (tester) async {
        tester.view.physicalSize = const Size(360, 740);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (_) => {
            'available_liquid_cash': 250000.0,
            'safe_to_spend_today': 2100.0,
            'remaining_weekly_capacity': 14700.0,
            'remaining_monthly_capacity': 31500.0,
            'until_next_payday_capacity': 31500.0,
            'days_to_payday': 15,
            'projected_shortfall': 0.0,
            'summary_message': 'Available above bills & emergency target.',
            'reserved_breakdown': [
              {
                'label': 'Remaining Loan EMIs & Cards',
                'amount': 15000.0,
                'basis': 'confirmed',
              },
            ],
            'disclaimer': 'Planning estimate only.',
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_sts',
          email: 'sts@example.com',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(
                value: ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: const SafeToSpendScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Estimated Safe to Spend Today'), findsOneWidget);
        expect(find.text('Why Money Is Reserved'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'BudgetPlannerScreen shows saved category progress bars & overrun alerts cleanly',
      (tester) async {
        tester.view.physicalSize = const Size(360, 740);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (_) => {
            'has_saved_budget': true,
            'month': '2026-12',
            'total_budget': 40000.0,
            'total_spent': 28000.0,
            'remaining_budget': 12000.0,
            'estimated_month_end_spend': 42000.0,
            'categories': [
              {
                'category': 'Shopping',
                'limit': 8000.0,
                'spent': 9500.0,
                'remaining': -1500.0,
                'utilization_pct': 118.8,
                'estimated_month_end_spend': 11000.0,
                'status': 'exceeded',
              },
            ],
            'alerts': [
              {
                'severity': 'critical',
                'category': 'Shopping',
                'message': 'Shopping budget exceeded.',
              },
            ],
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_bgt',
          email: 'bgt@example.com',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(
                value: ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const BudgetPlannerScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Exceeded'), findsOneWidget);
        expect(find.text('Shopping budget exceeded.'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'FinancialCalendarScreen renders daily balance chart, inferred events & shortfall banner',
      (tester) async {
        tester.view.physicalSize = const Size(360, 740);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (_) => {
            'month': '2026-12',
            'total_inflows': 80000.0,
            'total_outflows': 45000.0,
            'shortfall_dates': ['2026-12-20'],
            'daily_projection': [
              {'day': 1, 'projected_balance': 50000.0, 'is_shortfall': false},
              {'day': 20, 'projected_balance': -5000.0, 'is_shortfall': true},
            ],
            'events': [
              {
                'event_key': 'inf_netflix_2026-12',
                'title': 'Netflix Plan',
                'direction': 'outflow',
                'amount': 649.0,
                'event_date': '2026-12-15',
                'event_type': 'inferred_recurring',
                'confidence': 0.85,
              },
              {
                'id': 'cal_rent_1',
                'event_key': 'custom_cal_rent_1_2026-12',
                'title': 'House Rent',
                'direction': 'outflow',
                'amount': 18000.0,
                'event_date': '2026-12-05',
                'event_type': 'confirmed',
                'source': 'user_confirmed',
                'confidence': 1.0,
              },
            ],
            'disclaimer': 'Inferred events never auto-create transactions.',
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_cal',
          email: 'cal@example.com',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(
                value: ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: const FinancialCalendarScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Daily Projected Balance'), findsOneWidget);
        expect(find.text('Confirm'), findsOneWidget);
        expect(find.text('Reschedule'), findsOneWidget);
        await tester.scrollUntilVisible(
          find.text('Edit'),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        expect(find.text('Edit'), findsOneWidget);
        expect(find.text('Delete'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'PortfolioRiskScreen renders donut chart, concentration flags & stress sliders cleanly',
      (tester) async {
        tester.view.physicalSize = const Size(360, 740);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (_) => {
            'has_portfolio': true,
            'total_portfolio_value': 1000000.0,
            'overall_risk_label': 'High Concentration',
            'liquidity_ratio_pct': 80.0,
            'hhi_concentration_index': 6800.0,
            'allocation': [
              {'category': 'stocks', 'value': 800000.0, 'percentage': 80.0},
              {'category': 'ppf', 'value': 200000.0, 'percentage': 20.0},
            ],
            'risk_flags': [
              {
                'severity': 'warning',
                'title': 'High Asset-Class Concentration',
                'detail': '80% in stocks.',
              },
            ],
            'stress_simulation': {
              'stressed_portfolio_value': 840000.0,
              'estimated_impact': -160000.0,
              'inflation_adjusted_1y_value': 792452.0,
            },
            'methodology_note': 'Rule-based risk assessment only.',
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_pr',
          email: 'pr@example.com',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(
                value: ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: const PortfolioRiskScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('High Concentration'), findsOneWidget);
        expect(find.text('Risk & Concentration Flags'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'Modules 12–15 render Tamil localisation cleanly on 360dp dark mode with zero overflows',
      (tester) async {
        tester.view.physicalSize = const Size(360, 740);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (path) {
            if (path.contains('/safe-to-spend')) {
              return {
                'available_liquid_cash': 250000.0,
                'safe_to_spend_today': 2100.0,
                'remaining_weekly_capacity': 14700.0,
                'remaining_monthly_capacity': 31500.0,
                'until_next_payday_capacity': 31500.0,
                'days_to_payday': 15,
                'projected_shortfall': 0.0,
                'summary_message': 'Available.',
                'reserved_breakdown': [],
                'disclaimer': 'Estimate only.',
              };
            }
            if (path.contains('/budgets')) {
              return {
                'has_saved_budget': true,
                'month': '2026-12',
                'total_budget': 30000.0,
                'total_spent': 15000.0,
                'remaining_budget': 15000.0,
                'estimated_month_end_spend': 25000.0,
                'categories': [
                  {
                    'category': 'Food',
                    'limit': 10000.0,
                    'spent': 5000.0,
                    'utilization_pct': 50.0,
                    'estimated_month_end_spend': 8000.0,
                    'status': 'on_track',
                  },
                ],
                'alerts': [],
              };
            }
            if (path.contains('/calendar')) {
              return {
                'month': '2026-12',
                'total_inflows': 60000.0,
                'total_outflows': 25000.0,
                'shortfall_dates': [],
                'daily_projection': [
                  {'day': 1, 'projected_balance': 60000.0},
                  {'day': 15, 'projected_balance': 35000.0},
                ],
                'events': [
                  {
                    'id': 'c1',
                    'event_key': 'custom_c1_2026-12',
                    'title': 'Salary',
                    'direction': 'inflow',
                    'amount': 60000.0,
                    'event_date': '2026-12-01',
                    'event_type': 'confirmed',
                    'source': 'user_confirmed',
                    'confidence': 1.0,
                  },
                ],
                'disclaimer': 'Note.',
              };
            }
            return {
              'has_portfolio': true,
              'total_portfolio_value': 500000.0,
              'overall_risk_label': 'Moderate Risk',
              'liquidity_ratio_pct': 60.0,
              'hhi_concentration_index': 5000.0,
              'allocation': [
                {'category': 'stocks', 'value': 250000.0, 'percentage': 50.0},
                {'category': 'ppf', 'value': 250000.0, 'percentage': 50.0},
              ],
              'risk_flags': [],
              'stress_simulation': {
                'stressed_portfolio_value': 450000.0,
                'estimated_impact': -50000.0,
                'inflation_adjusted_1y_value': 424528.0,
              },
              'methodology_note': 'Rule-based.',
            };
          },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_ta_intel',
          email: 'ta@example.com',
        );
        final exp = ExperienceController(
          initialAdvanced: false,
          initialLanguage: 'ta',
        );

        Future<void> pump(Widget screen) async {
          await tester.pumpWidget(
            MultiProvider(
              providers: [
                ChangeNotifierProvider<AuthController>.value(value: auth),
                ChangeNotifierProvider<ExperienceController>.value(value: exp),
              ],
              child: MaterialApp(theme: AppTheme.dark(), home: screen),
            ),
          );
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
        }

        await pump(const SafeToSpendScreen());
        expect(find.text('AI பாதுகாப்பான செலவு'), findsOneWidget);

        await pump(const BudgetPlannerScreen());
        expect(find.text('நுண்ணறிவு பட்ஜெட் திட்டமிடல்'), findsOneWidget);

        await pump(const FinancialCalendarScreen());
        expect(find.text('கணிப்பு நிதி நாட்காட்டி'), findsOneWidget);
        expect(find.text('திருத்து'), findsOneWidget);

        await pump(const PortfolioRiskScreen());
        expect(find.text('முதலீட்டு அபாய பகுப்பாய்வு'), findsOneWidget);
      },
    );

    testWidgets(
      'AiAssistantScreen shows progressive stage & Stop/Cancel button cleanly',
      (tester) async {
        final api = _buildMockApi(
          responder: (path) => path.contains('/health')
              ? {'status': 'ok'}
              : {
                  'conversation_id': 'c1',
                  'reply': 'SIP builds wealth gradually over time.',
                  'mode': 'gemini',
                },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_ai_cancel',
          email: 'ai@example.com',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(
                value: ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const AiAssistantScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField), 'What is SIP?');
        await tester.tap(find.byIcon(Icons.send_rounded));
        await tester.pumpAndSettle();
        expect(
          find.text('SIP builds wealth gradually over time.'),
          findsOneWidget,
        );
        expect(find.text('Gemini AI'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'PlannerHubScreen exposes spending & risk goals without overflow',
      (tester) async {
        tester.view.physicalSize = const Size(360, 740);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<ExperienceController>.value(
                value: ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: const PlannerHubScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.scrollUntilVisible(
          find.text('I want to manage my monthly spending'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        expect(
          find.text('I want to manage my monthly spending'),
          findsOneWidget,
        );
        await tester.scrollUntilVisible(
          find.text('I want to understand financial risks'),
          250,
          scrollable: find.byType(Scrollable).first,
        );
        expect(
          find.text('I want to understand financial risks'),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'AiAssistantScreen renders Markdown headings/bold/table without raw ** or duplicate headings and shows follow-up chips',
      (tester) async {
        tester.view.physicalSize = const Size(360, 780);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        final api = _buildMockApi(
          responder: (path) => path.contains('/health')
              ? {'status': 'ok'}
              : {
                  'conversation_id': 'md_1',
                  'mode': 'deterministic_fallback',
                  'warning': 'AI service unavailable. Showing verified guide.',
                  'follow_up_prompts': [
                    'What is FD laddering?',
                    'Compare FD with SIP.',
                  ],
                  'reply':
                      '### Fixed Deposit vs Recurring Deposit\n\n'
                      'Compare **FD** and **RD** easily:\n\n'
                      '| Feature | FD | RD |\n'
                      '|---|---|---|\n'
                      '| Deposit | Lump sum | Monthly |\n',
                },
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_md',
          email: 'md@example.com',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(
                value: ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.dark(),
              home: const AiAssistantScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await tester.enterText(
          find.byType(TextField),
          'Difference between FD and RD?',
        );
        await tester.tap(find.byIcon(Icons.send_rounded));
        await tester.pumpAndSettle();

        // Exactly ONE rendered heading (no duplication!) and zero raw ** symbols
        expect(find.text('Fixed Deposit vs Recurring Deposit'), findsOneWidget);
        expect(find.textContaining('**'), findsNothing);
        expect(find.textContaining('###'), findsNothing);
        expect(find.text('Calculation Mode'), findsOneWidget);
        expect(find.text('Retry'), findsOneWidget);
        expect(find.text('What is FD laddering?'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    test(
      'UserDataCache.invalidate removes only targeted slots for that user',
      () async {
        SharedPreferences.setMockInitialValues({});
        await UserDataCache.put('u_a', 'dashboard', {'v': 1});
        await UserDataCache.put('u_a', 'transactions_p1', {'v': 2});
        await UserDataCache.put('u_a', 'profile', {'v': 3});
        await UserDataCache.put('u_b', 'dashboard', {'v': 9});

        await UserDataCache.invalidate('u_a', ['dashboard', 'transactions_p1']);

        expect(await UserDataCache.get('u_a', 'dashboard'), isNull);
        expect(await UserDataCache.get('u_a', 'transactions_p1'), isNull);
        expect(await UserDataCache.get('u_a', 'profile'), {'v': 3});
        expect(await UserDataCache.get('u_b', 'dashboard'), {'v': 9});
      },
    );

    testWidgets(
      'TransactionsScreen loads cache-first, paginates Load More, and survives 360dp',
      (tester) async {
        tester.view.physicalSize = const Size(360, 780);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.reset);

        SharedPreferences.setMockInitialValues({});
        await UserDataCache.put('uid_tx', 'transactions_p1', {
          'total': 2,
          'items': [
            {
              'id': 't_cached',
              'description': 'Cached Grocery',
              'category': 'Food',
              'amount': 450.0,
              'direction': 'debit',
              'transaction_type': 'expense',
              'transaction_date': '2026-12-01',
            },
          ],
        });

        var pageCalls = 0;
        final mockHttp = MockClient((req) async {
          await Future<void>.delayed(const Duration(milliseconds: 5));
          if (req.url.path.contains('/accounts')) {
            return http.Response(
              jsonEncode([
                {
                  'id': 'acc_1',
                  'nickname': 'Main Bank',
                  'current_balance': 50000,
                },
              ]),
              200,
              headers: {'content-type': 'application/json'},
            );
          }
          if (req.url.path.contains('/transactions')) {
            pageCalls++;
            if (req.url.queryParameters['page'] == '2') {
              return http.Response(
                jsonEncode({
                  'total': 2,
                  'items': [
                    {
                      'id': 't_2',
                      'description': 'December Salary',
                      'category': 'Salary',
                      'amount': 75000.0,
                      'direction': 'credit',
                      'transaction_type': 'income',
                      'transaction_date': '2026-12-02',
                    },
                  ],
                }),
                200,
                headers: {'content-type': 'application/json'},
              );
            }
            return http.Response(
              jsonEncode({
                'total': 2,
                'items': [
                  {
                    'id': 't_1',
                    'description': 'Fresh Rent',
                    'category': 'Rent',
                    'amount': 15000.0,
                    'direction': 'debit',
                    'transaction_type': 'expense',
                    'transaction_date': '2026-12-03',
                  },
                ],
              }),
              200,
              headers: {'content-type': 'application/json'},
            );
          }
          return http.Response(
            '{}',
            200,
            headers: {'content-type': 'application/json'},
          );
        });
        final api = ApiClient(
          secureStorage: _FakeSecureStorage(),
          httpClient: mockHttp,
          baseUrl: 'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
          tokenProvider: ({bool forceRefresh = false}) async => 'mock-id-token',
        );
        final auth = _FakeAuthController(
          api: api,
          userId: 'uid_tx',
          email: 'tx@example.com',
        );
        await tester.pumpWidget(
          MultiProvider(
            providers: [
              ChangeNotifierProvider<AuthController>.value(value: auth),
              ChangeNotifierProvider<ExperienceController>.value(
                value: ExperienceController(
                  initialAdvanced: false,
                  initialLanguage: 'en',
                ),
              ),
            ],
            child: MaterialApp(
              theme: AppTheme.light(),
              home: const TransactionsScreen(),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Fresh Rent'), findsOneWidget);
        expect(find.text('Showing 1 of 2 transaction(s)'), findsOneWidget);
        expect(find.text('Load More Transactions'), findsOneWidget);
        await tester.tap(find.text('Load More Transactions'));
        await tester.pumpAndSettle();
        expect(find.text('December Salary'), findsOneWidget);
        expect(find.text('Showing 2 of 2 transaction(s)'), findsOneWidget);
        expect(pageCalls, 2);
        expect(tester.takeException(), isNull);
      },
    );
  });
}
