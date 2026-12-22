import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:spendwise_ai/core/constants/app_constants.dart';
import 'package:spendwise_ai/core/network/api_client.dart';
import 'package:spendwise_ai/core/theme/app_theme.dart';
import 'package:spendwise_ai/core/utils/formatters.dart';
import 'package:spendwise_ai/core/utils/user_data_cache.dart';
import 'package:spendwise_ai/core/validators/validators.dart';
import 'package:spendwise_ai/features/accounts/accounts_screen.dart';
import 'package:spendwise_ai/features/authentication/auth_screens.dart';
import 'package:spendwise_ai/features/dashboard/home_dashboard_screen.dart';
import 'package:spendwise_ai/providers/app_providers.dart';
import 'package:spendwise_ai/shared/widgets/common_widgets.dart';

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
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
            child: MaterialApp(
              theme: AppTheme.light(),
              home: HomeDashboardScreen(onNavigateTab: (_) {}),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Zero Provider assertions & real empty-state guidance rendered
        expect(tester.takeException(), isNull);
        expect(find.text('Get Started with Real Data'), findsOneWidget);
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
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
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
        expect(find.text('Get Started with Real Data'), findsOneWidget);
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
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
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
        expect(find.text('Get Started with Real Data'), findsOneWidget);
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
          ChangeNotifierProvider<AuthController>.value(
            value: auth,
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
}
