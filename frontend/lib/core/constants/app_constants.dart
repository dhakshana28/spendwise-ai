import 'package:flutter/foundation.dart';

/// Application-wide constants and separate development/production API configuration.
class AppConstants {
  AppConstants._();

  static const String appName = 'SpendWise AI';
  static const String tagline = 'Smart Loan & Investment Planning';

  /// Build-time environment flag: pass `--dart-define=API_ENV=production` for cloud builds.
  static const String apiEnv = String.fromEnvironment(
    'API_ENV',
    defaultValue: kReleaseMode ? 'production' : 'development',
  );

  static bool get isProduction => apiEnv.toLowerCase() == 'production' || kReleaseMode;

  /// Cloud HTTPS backend URL injected at build time:
  ///   `flutter build apk --release --dart-define=API_ENV=production --dart-define=API_BASE_URL=https://YOUR-SERVICE.onrender.com/api/v1`
  /// Never defaults to localhost (`127.0.0.1` or `10.0.2.2`) in production builds.
  static const String configuredApiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: '',
  );

  static String get defaultApiBaseUrl {
    if (configuredApiBaseUrl.trim().isNotEmpty) {
      return configuredApiBaseUrl.trim().replaceAll(RegExp(r'/+$'), '');
    }
    // Never fall back to localhost/127.0.0.1 in production or release builds.
    return '';
  }

  static bool isLocalhostUrl(String url) {
    final low = url.toLowerCase();
    return low.contains('127.0.0.1') ||
        low.contains('localhost') ||
        low.contains('10.0.2.2');
  }

  /// Secure storage keys (never store banking passwords, PINs, or OTPs)
  static const String keyAuthToken = 'sw_auth_token';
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
