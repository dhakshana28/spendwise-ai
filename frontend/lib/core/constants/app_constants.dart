import 'package:flutter/foundation.dart';

/// Application-wide constants and separate development/production API configuration.
class AppConstants {
  AppConstants._();

  static const String appName = 'SpendWise AI';
  static const String tagline = 'Smart Loan & Investment Planning';

  /// Verified live Render production API base URL (never uses localhost or old URLs).
  static const String productionApiBaseUrl =
      'https://spendwise-ai-backend-o84l.onrender.com/api/v1';

  /// Previous misrouted Render hostname to purge if cached in older installs.
  static const String deprecatedWrongRenderHost =
      'spendwise-ai-backend.onrender.com';

  /// Build-time environment flag: defaults to `production` in release builds.
  static const String apiEnv = String.fromEnvironment(
    'API_ENV',
    defaultValue: kReleaseMode ? 'production' : 'development',
  );

  static bool get isProduction =>
      apiEnv.toLowerCase() == 'production' || kReleaseMode;

  /// Optional override via `--dart-define=API_BASE_URL=...`; defaults to verified production URL.
  static const String configuredApiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: '',
  );

  static String get defaultApiBaseUrl {
    if (configuredApiBaseUrl.trim().isNotEmpty) {
      return configuredApiBaseUrl.trim().replaceAll(RegExp(r'/+$'), '');
    }
    return productionApiBaseUrl;
  }

  /// Firebase Web/Client API key passed at build time via `--dart-define=FIREBASE_WEB_API_KEY=...`.
  /// Never hardcoded in source control.
  static const String firebaseWebApiKey = String.fromEnvironment(
    'FIREBASE_WEB_API_KEY',
    defaultValue: '',
  );

  static bool isLocalhostUrl(String url) {
    final low = url.toLowerCase();
    return low.contains('127.0.0.1') ||
        low.contains('localhost') ||
        low.contains('10.0.2.2');
  }

  static bool isDeprecatedOrInvalidProdUrl(String url) {
    final low = url.toLowerCase();
    return isLocalhostUrl(low) ||
        !low.startsWith('https://') ||
        low.contains('//$deprecatedWrongRenderHost');
  }

  /// Secure storage keys (never store banking passwords, PINs, or OTPs)
  static const String keyAuthToken = 'sw_auth_token';
  static const String keyRefreshToken = 'sw_refresh_token';
  static const String keyUserId = 'sw_user_id';
  static const String keyUserEmail = 'sw_user_email';
  static const String keyApiBaseUrl = 'sw_api_base_url';
  static const String keyOnboardingDone = 'sw_onboarding_done';
  static const String keyThemeMode = 'sw_theme_mode';
  static const String keyEmailVerified = 'sw_email_verified';

  static const List<String> incomeCategories = [
    'Salary',
    'Business',
    'Freelancing',
    'Rental income',
    'Interest income',
    'Other income',
  ];

  static const List<String> expenseCategories = [
    'Food',
    'Shopping',
    'Transport',
    'Rent',
    'Electricity',
    'Education',
    'Healthcare',
    'Entertainment',
    'Insurance',
    'Subscriptions',
    'Other expenses',
  ];
}
