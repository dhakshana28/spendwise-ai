import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../core/constants/app_constants.dart';
import '../core/network/api_client.dart';

/// Persisted light/dark/system theme controller.
class ThemeController extends ChangeNotifier {
  ThemeController() {
    _load();
  }

  ThemeMode _mode = ThemeMode.system;
  ThemeMode get mode => _mode;

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(AppConstants.keyThemeMode) ?? 'system';
    _mode = switch (raw) {
      'light' => ThemeMode.light,
      'dark' => ThemeMode.dark,
      _ => ThemeMode.system,
    };
    notifyListeners();
  }

  Future<void> setMode(ThemeMode mode) async {
    _mode = mode;
    notifyListeners();
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(
      AppConstants.keyThemeMode,
      switch (mode) {
        ThemeMode.light => 'light',
        ThemeMode.dark => 'dark',
        ThemeMode.system => 'system',
      },
    );
  }
}

/// Manages authenticated session state securely via FlutterSecureStorage.
/// Never stores banking passwords, PINs, OTPs, or plaintext user passwords.
class AuthController extends ChangeNotifier {
  AuthController({required this.storage, required this.api}) {
    restoreSession();
  }

  final FlutterSecureStorage storage;
  final ApiClient api;

  bool isInitialized = false;
  bool isAuthenticated = false;
  bool onboardingDone = false;
  bool emailVerified = true;
  bool isLoading = false;
  String? userId;
  String? email;
  String? error;

  /// Incremented whenever financial records mutate so dashboard/lists refresh cleanly.
  int refreshTick = 0;

  void triggerRefresh() {
    refreshTick++;
    notifyListeners();
  }

  Future<void> restoreSession() async {
    final prefs = await SharedPreferences.getInstance();
    onboardingDone = prefs.getBool(AppConstants.keyOnboardingDone) ?? false;
    final token = await storage.read(key: AppConstants.keyAuthToken);
    final uid = await storage.read(key: AppConstants.keyUserId);
    final savedEmail = await storage.read(key: AppConstants.keyUserEmail);
    final verifiedRaw = await storage.read(key: AppConstants.keyEmailVerified);

    if (token != null && token.isNotEmpty && uid != null && uid.isNotEmpty) {
      isAuthenticated = true;
      userId = uid;
      email = savedEmail;
      emailVerified = verifiedRaw != 'false';
    } else {
      isAuthenticated = false;
    }
    isInitialized = true;
    notifyListeners();
  }

  Future<void> completeOnboarding() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(AppConstants.keyOnboardingDone, true);
    onboardingDone = true;
    notifyListeners();
  }

  Future<bool> signInWithToken({required String token, required String email}) async {
    isLoading = true;
    error = null;
    notifyListeners();
    try {
      await storage.write(key: AppConstants.keyAuthToken, value: token.trim());
      final me = await api.get('/auth/me') as Map<String, dynamic>;
      userId = me['uid']?.toString() ?? '';
      this.email = me['email']?.toString() ?? email.trim();
      emailVerified = me['email_verified'] == true;
      await storage.write(key: AppConstants.keyUserId, value: userId);
      await storage.write(key: AppConstants.keyUserEmail, value: this.email);
      await storage.write(key: AppConstants.keyEmailVerified, value: emailVerified.toString());
      isAuthenticated = true;
      isLoading = false;
      notifyListeners();
      return true;
    } catch (e) {
      await storage.delete(key: AppConstants.keyAuthToken);
      isLoading = false;
      error = e.toString();
      notifyListeners();
      return false;
    }
  }

  Future<bool> signInLocalDev({required String email}) async {
    final slug = email
        .trim()
        .toLowerCase()
        .replaceAll(RegExp(r'[^a-z0-9]'), '_')
        .replaceAll(RegExp(r'_+'), '_');
    return signInWithToken(token: 'dev:$slug', email: email);
  }

  Future<void> markEmailVerified() async {
    await storage.write(key: AppConstants.keyEmailVerified, value: 'true');
    emailVerified = true;
    notifyListeners();
  }

  Future<void> signOut() async {
    await storage.delete(key: AppConstants.keyAuthToken);
    await storage.delete(key: AppConstants.keyUserId);
    await storage.delete(key: AppConstants.keyUserEmail);
    await storage.delete(key: AppConstants.keyEmailVerified);
    isAuthenticated = false;
    userId = null;
    email = null;
    error = null;
    notifyListeners();
  }
}
