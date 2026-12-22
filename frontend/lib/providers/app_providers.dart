import 'dart:async';

import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../core/constants/app_constants.dart';
import '../core/network/api_client.dart';
import '../core/services/notification_service.dart';
import '../core/utils/user_data_cache.dart';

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

/// Genuine Firebase Authentication controller backed by `firebase_auth` & `cloud_firestore`.
///
/// Security guarantees:
/// - Never stores plaintext passwords anywhere (Firebase Auth manages credentials securely).
/// - Always supplies fresh Firebase ID tokens to [ApiClient] and force-refreshes on expiry.
/// - Zero dummy/local/dev authentication paths.
/// - Persists session automatically across app restarts via FirebaseAuth's native storage.
class AuthController extends ChangeNotifier {
  AuthController({
    required this.storage,
    required this.api,
    FirebaseAuth? firebaseAuth,
    FirebaseFirestore? firestore,
  })  : _auth = firebaseAuth ?? FirebaseAuth.instance,
        _firestore = firestore ?? FirebaseFirestore.instance {
    api.setTokenProvider(getFreshIdToken);
    _init();
  }

  final FlutterSecureStorage storage;
  final ApiClient api;
  final FirebaseAuth _auth;
  final FirebaseFirestore _firestore;
  StreamSubscription<User?>? _authSub;

  bool isInitialized = false;
  bool isAuthenticated = false;
  bool onboardingDone = false;
  bool emailVerified = true;
  bool isLoading = false;
  String? userId;
  String? email;
  String? displayName;
  String? error;

  int refreshTick = 0;

  void triggerRefresh() {
    refreshTick++;
    notifyListeners();
  }

  /// Fetches a valid Firebase ID token, optionally forcing refresh via Google Auth servers.
  Future<String?> getFreshIdToken({bool forceRefresh = false}) async {
    final user = _auth.currentUser;
    if (user == null) return null;
    try {
      final token = await user.getIdToken(forceRefresh);
      if (token != null && token.isNotEmpty) {
        await storage.write(key: AppConstants.keyAuthToken, value: token);
      }
      return token;
    } catch (_) {
      return null;
    }
  }

  Future<void> _init() async {
    final prefs = await SharedPreferences.getInstance();
    onboardingDone = prefs.getBool(AppConstants.keyOnboardingDone) ?? false;

    // Immediately scrub any legacy dev token or stale localhost/wrong Render URL.
    final cachedToken = await storage.read(key: AppConstants.keyAuthToken);
    if (cachedToken != null && cachedToken.startsWith('dev:')) {
      await storage.delete(key: AppConstants.keyAuthToken);
    }
    final cachedUrl = await storage.read(key: AppConstants.keyApiBaseUrl);
    if (cachedUrl != null && AppConstants.isDeprecatedOrInvalidProdUrl(cachedUrl)) {
      await storage.delete(key: AppConstants.keyApiBaseUrl);
    }

    // Bind native Firebase Auth state listener for persistent login & logout sync.
    _authSub = _auth.authStateChanges().listen((user) async {
      if (user != null) {
        isAuthenticated = true;
        userId = user.uid;
        email = user.email;
        displayName = user.displayName;
        emailVerified = true; // Allow immediate app usage; user can verify email in profile
        await storage.write(key: AppConstants.keyUserId, value: user.uid);
        if (user.email != null) {
          await storage.write(key: AppConstants.keyUserEmail, value: user.email);
        }
        await getFreshIdToken(forceRefresh: false);
      } else {
        isAuthenticated = false;
        userId = null;
        email = null;
        displayName = null;
        await storage.delete(key: AppConstants.keyAuthToken);
        await storage.delete(key: AppConstants.keyUserId);
        await storage.delete(key: AppConstants.keyUserEmail);
      }
      isInitialized = true;
      notifyListeners();
    });
  }

  Future<void> _ensureUserDocument(User user, {String? fullName}) async {
    try {
      final ref = _firestore.collection('users').doc(user.uid);
      final snap = await ref.get();
      final nowIso = DateTime.now().toUtc().toIso8601String();
      if (!snap.exists) {
        await ref.set({
          'uid': user.uid,
          'email': user.email ?? '',
          'full_name': (fullName != null && fullName.isNotEmpty)
              ? fullName
              : (user.displayName ?? ''),
          'created_at': nowIso,
          'updated_at': nowIso,
        });
      }
    } catch (_) {
      // Backend also manages user-scoped subcollections using verified Firebase UID.
    }
  }

  String _mapAuthException(FirebaseAuthException e) {
    return switch (e.code) {
      'operation-not-allowed' =>
        'Email/Password sign-in is not yet enabled in Firebase Console (spendwise-ai-fin2026 → Authentication → Sign-in method → Email/Password).',
      'email-already-in-use' => 'An account with this email already exists. Please sign in instead.',
      'invalid-credential' ||
      'wrong-password' ||
      'user-not-found' =>
        'Incorrect email address or password.',
      'invalid-email' => 'Enter a valid email address.',
      'weak-password' => 'Password is too weak. Use at least 8 characters with uppercase, lowercase, and numbers.',
      'user-disabled' => 'This account has been disabled.',
      'too-many-requests' => 'Too many failed attempts. Please wait a few minutes and try again.',
      'network-request-failed' => 'Network error. Check your mobile data or Wi-Fi connection and retry.',
      _ => e.message ?? 'Authentication failed (${e.code}).',
    };
  }

  Future<void> completeOnboarding() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(AppConstants.keyOnboardingDone, true);
    onboardingDone = true;
    notifyListeners();
  }

  /// Registers a new user directly in Firebase Authentication and initializes Firestore profile.
  Future<bool> registerWithEmailPassword({
    required String fullName,
    required String email,
    required String password,
  }) async {
    isLoading = true;
    error = null;
    notifyListeners();
    try {
      final cred = await _auth.createUserWithEmailAndPassword(
        email: email.trim(),
        password: password,
      );
      final user = cred.user;
      if (user == null) {
        throw ApiException(message: 'Registration completed without a user session. Please sign in.');
      }

      await user.updateDisplayName(fullName.trim());
      await _ensureUserDocument(user, fullName: fullName.trim());

      // Force-mint a fresh verified Firebase ID token for the Render backend.
      final freshToken = await user.getIdToken(true);
      if (freshToken != null && freshToken.isNotEmpty) {
        await storage.write(key: AppConstants.keyAuthToken, value: freshToken);
      }

      // Send verification email (best effort; non-blocking).
      try {
        await user.sendEmailVerification();
      } catch (_) {}

      // Save initial profile details on backend (Firestore under users/{uid}/financial_profile/main).
      try {
        await api.put('/profile', data: {
          'full_name': fullName.trim(),
          'employment_type': 'salaried',
        });
      } catch (_) {
        // User can update profile later; account creation in Firebase already succeeded.
      }

      userId = user.uid;
      this.email = user.email;
      displayName = fullName.trim();
      isAuthenticated = true;
      isLoading = false;
      notifyListeners();
      return true;
    } on FirebaseAuthException catch (e) {
      isLoading = false;
      error = _mapAuthException(e);
      notifyListeners();
      return false;
    } catch (e) {
      isLoading = false;
      error = e.toString();
      notifyListeners();
      return false;
    }
  }

  /// Authenticates an existing user directly with Firebase Authentication and verifies against Render.
  Future<bool> signInWithEmailPassword({
    required String email,
    required String password,
  }) async {
    isLoading = true;
    error = null;
    notifyListeners();
    try {
      final cred = await _auth.signInWithEmailAndPassword(
        email: email.trim(),
        password: password,
      );
      final user = cred.user;
      if (user == null) {
        throw ApiException(message: 'Sign-in succeeded without a user session.');
      }

      final freshToken = await user.getIdToken(true);
      if (freshToken != null && freshToken.isNotEmpty) {
        await storage.write(key: AppConstants.keyAuthToken, value: freshToken);
      }
      await _ensureUserDocument(user);

      // Verify Firebase ID token with Render FastAPI backend.
      await api.get('/auth/me');

      userId = user.uid;
      this.email = user.email;
      displayName = user.displayName;
      isAuthenticated = true;
      isLoading = false;
      notifyListeners();
      return true;
    } on FirebaseAuthException catch (e) {
      isLoading = false;
      error = _mapAuthException(e);
      notifyListeners();
      return false;
    } catch (e) {
      isLoading = false;
      error = e.toString();
      notifyListeners();
      return false;
    }
  }

  Future<String?> sendPasswordReset(String email) async {
    try {
      await _auth.sendPasswordResetEmail(email: email.trim());
      return null;
    } on FirebaseAuthException catch (e) {
      return _mapAuthException(e);
    } catch (e) {
      return e.toString();
    }
  }

  Future<void> markEmailVerified() async {
    await _auth.currentUser?.reload();
    emailVerified = true;
    notifyListeners();
  }

  Future<void> signOut() async {
    final oldUid = userId;
    await _auth.signOut();
    await UserDataCache.clearForUser(oldUid);
    await UserDataCache.clearAll();
    await NotificationService.instance.clearForUser(oldUid);
    await storage.delete(key: AppConstants.keyAuthToken);
    await storage.delete(key: AppConstants.keyRefreshToken);
    await storage.delete(key: AppConstants.keyUserId);
    await storage.delete(key: AppConstants.keyUserEmail);
    await storage.delete(key: AppConstants.keyEmailVerified);
    isAuthenticated = false;
    userId = null;
    email = null;
    displayName = null;
    error = null;
    notifyListeners();
  }

  @override
  void dispose() {
    _authSub?.cancel();
    super.dispose();
  }
}
