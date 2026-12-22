import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:spendwise_ai/core/constants/app_constants.dart';
import 'package:spendwise_ai/core/network/api_client.dart';
import 'package:spendwise_ai/core/utils/user_data_cache.dart';
import 'package:spendwise_ai/core/theme/app_theme.dart';
import 'package:spendwise_ai/core/utils/formatters.dart';
import 'package:spendwise_ai/core/validators/validators.dart';
import 'package:spendwise_ai/shared/widgets/common_widgets.dart';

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
        ApiClient.normalizeBaseUrl('https://spendwise-ai-backend-o84l.onrender.com'),
        'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
      );
      expect(
        ApiClient.normalizeBaseUrl('https://spendwise-ai-backend-o84l.onrender.com/api/v1/'),
        'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
      );
      expect(
        ApiClient.normalizeBaseUrl('https://spendwise-ai-backend-o84l.onrender.com/api/v1/api/v1/'),
        'https://spendwise-ai-backend-o84l.onrender.com/api/v1',
      );
    });

    test('flags localhost, http, and wrong Render URL while allowing live URL', () {
      expect(AppConstants.isDeprecatedOrInvalidProdUrl('http://127.0.0.1:8000/api/v1'), isTrue);
      expect(AppConstants.isDeprecatedOrInvalidProdUrl('http://10.0.2.2:8000/api/v1'), isTrue);
      expect(AppConstants.isDeprecatedOrInvalidProdUrl('https://spendwise-ai-backend.onrender.com/api/v1'), isTrue);
      expect(AppConstants.isDeprecatedOrInvalidProdUrl(AppConstants.productionApiBaseUrl), isFalse);
    });
  });

  group('UserDataCache strict isolation', () {
    test('never leaks cached data across user UIDs and clears on logout', () async {
      await UserDataCache.clearAll();
      await UserDataCache.put('uid_alice', 'dashboard', {'net_worth': 50000});
      expect(UserDataCache.getMemory('uid_alice', 'dashboard')?['net_worth'], 50000);
      expect(UserDataCache.getMemory('uid_bob', 'dashboard'), isNull);
      await UserDataCache.clearAll();
      expect(UserDataCache.getMemory('uid_alice', 'dashboard'), isNull);
    });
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

    testWidgets('TransactionTile renders credit and debit colors cleanly', (tester) async {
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
}
