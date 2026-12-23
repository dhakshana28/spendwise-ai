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
    await prefs.setString(AppConstants.keyThemeMode, switch (mode) {
      ThemeMode.light => 'light',
      ThemeMode.dark => 'dark',
      ThemeMode.system => 'system',
    });
  }
}

/// Persisted user experience preferences (Beginner vs Advanced Mode, Language EN/TA).
/// Switching modes never resets form state or changes financial calculations.
class ExperienceController extends ChangeNotifier {
  ExperienceController({bool? initialAdvanced, String? initialLanguage})
    : _isAdvancedMode = initialAdvanced ?? false,
      _languageCode = initialLanguage ?? 'en' {
    if (initialAdvanced == null || initialLanguage == null) {
      _load();
    }
  }

  static const String keyAdvancedMode = 'sw_advanced_mode';
  static const String keyLanguageCode = 'sw_language_code';

  bool _isAdvancedMode;
  String _languageCode;
  bool _disposed = false;

  bool get isAdvancedMode => _isAdvancedMode;
  String get languageCode => _languageCode;
  bool get isTamil => _languageCode == 'ta';

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    final adv = prefs.getBool(keyAdvancedMode);
    final lang = prefs.getString(keyLanguageCode);
    var changed = false;
    if (adv != null && adv != _isAdvancedMode) {
      _isAdvancedMode = adv;
      changed = true;
    }
    if ((lang == 'en' || lang == 'ta') && lang != _languageCode) {
      _languageCode = lang!;
      changed = true;
    }
    if (changed && !_disposed) notifyListeners();
  }

  Future<void> setAdvancedMode(bool value) async {
    if (_isAdvancedMode == value) return;
    _isAdvancedMode = value;
    if (!_disposed) notifyListeners();
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(keyAdvancedMode, value);
  }

  Future<void> setLanguage(String code) async {
    final normalized = code == 'ta' ? 'ta' : 'en';
    if (_languageCode == normalized) return;
    _languageCode = normalized;
    if (!_disposed) notifyListeners();
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(keyLanguageCode, normalized);
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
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
  }) : _auth = firebaseAuth ?? FirebaseAuth.instance,
       _firestore = firestore ?? FirebaseFirestore.instance {
    api.setTokenProvider(getFreshIdToken);
    _init();
  }

  final FlutterSecureStorage storage;
  final ApiClient api;
  final FirebaseAuth _auth;
  final FirebaseFirestore _firestore;
  StreamSubscription<User?>? _authSub;
  bool _disposed = false;
  bool _authFlowInProgress = false;

  bool isInitialized = false;
  bool isAuthenticated = false;
  bool onboardingDone = false;
  bool emailVerified = true;
  bool isLoading = false;
  bool pendingProfileSync = false;
  String? profileSyncError;
  String? userId;
  String? email;
  String? displayName;
  String? error;

  int refreshTick = 0;

  static String _pendingProfileKey(String uid) =>
      'sw_pending_profile_name_$uid';

  void _safeNotify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  void triggerRefresh() {
    refreshTick++;
    _safeNotify();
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
    if (cachedUrl != null &&
        AppConstants.isDeprecatedOrInvalidProdUrl(cachedUrl)) {
      await storage.delete(key: AppConstants.keyApiBaseUrl);
    }

    // Bind native Firebase Auth state listener for persistent login & logout sync.
    _authSub = _auth.authStateChanges().listen((user) async {
      // Avoid racing mid-registration/sign-in while those methods manage state atomically.
      if (_authFlowInProgress) return;

      if (user != null) {
        final switchedUser = userId != null && userId != user.uid;
        if (switchedUser) {
          await UserDataCache.clearForUser(userId);
        }
        isAuthenticated = true;
        userId = user.uid;
        email = user.email;
        displayName = user.displayName;
        emailVerified =
            true; // Allow immediate app usage; user can verify email in profile
        await Future.wait([
          storage.write(key: AppConstants.keyUserId, value: user.uid),
          if (user.email != null)
            storage.write(key: AppConstants.keyUserEmail, value: user.email),
          getFreshIdToken(forceRefresh: false),
        ]);
        // Resume any pending idempotent backend profile sync left from a cold start / offline registration.
        unawaited(_resumePendingProfileIfAny(user.uid, user.displayName));
      } else {
        isAuthenticated = false;
        userId = null;
        email = null;
        displayName = null;
        pendingProfileSync = false;
        profileSyncError = null;
        await Future.wait([
          storage.delete(key: AppConstants.keyAuthToken),
          storage.delete(key: AppConstants.keyUserId),
          storage.delete(key: AppConstants.keyUserEmail),
        ]);
      }
      isInitialized = true;
      _safeNotify();
    });
  }

  Future<void> _ensureUserDocument(User user, {String? fullName}) async {
    try {
      final ref = _firestore.collection('users').doc(user.uid);
      final nowIso = DateTime.now().toUtc().toIso8601String();
      final resolvedName = (fullName != null && fullName.isNotEmpty)
          ? fullName
          : (user.displayName ?? '');
      // Single idempotent write (merge: true) avoids extra .get() round trip during registration.
      await ref.set({
        'uid': user.uid,
        'email': user.email ?? '',
        if (resolvedName.isNotEmpty) 'full_name': resolvedName,
        'updated_at': nowIso,
      }, SetOptions(merge: true));
    } catch (_) {
      // Backend also manages user-scoped subcollections using verified Firebase UID.
    }
  }

  Future<void> _resumePendingProfileIfAny(
    String uid,
    String? fallbackName,
  ) async {
    try {
      final sp = await SharedPreferences.getInstance();
      final pendingName = sp.getString(_pendingProfileKey(uid));
      if (pendingName == null || pendingName.isEmpty) return;
      pendingProfileSync = true;
      profileSyncError = null;
      _safeNotify();
      await _syncBackendProfile(
        uid: uid,
        fullName: pendingName.isNotEmpty ? pendingName : (fallbackName ?? ''),
      );
    } catch (_) {}
  }

  Future<void> _syncBackendProfile({
    required String uid,
    required String fullName,
  }) async {
    try {
      await api.put(
        '/profile',
        data: {
          'full_name': fullName.trim().isNotEmpty
              ? fullName.trim()
              : 'SpendWise User',
          'employment_type': 'salaried',
        },
      );
      final sp = await SharedPreferences.getInstance();
      await sp.remove(_pendingProfileKey(uid));
      if (userId == uid) {
        pendingProfileSync = false;
        profileSyncError = null;
        _safeNotify();
      }
    } catch (e) {
      if (userId == uid) {
        pendingProfileSync = true;
        profileSyncError = e.toString();
        _safeNotify();
      }
    }
  }

  /// Retries an incomplete idempotent backend profile sync without creating duplicate accounts.
  Future<void> retryProfileSync() async {
    final uid = userId;
    if (uid == null || uid.isEmpty) return;
    final sp = await SharedPreferences.getInstance();
    final name = sp.getString(_pendingProfileKey(uid)) ?? displayName ?? '';
    profileSyncError = null;
    _safeNotify();
    await _syncBackendProfile(uid: uid, fullName: name);
  }

  String _mapAuthException(FirebaseAuthException e) {
    return switch (e.code) {
      'operation-not-allowed' =>
        'Email/Password sign-in is not yet enabled in Firebase Console (spendwise-ai-fin2026 → Authentication → Sign-in method → Email/Password).',
      'email-already-in-use' =>
        'An account with this email already exists. Please sign in instead.',
      'invalid-credential' ||
      'wrong-password' ||
      'user-not-found' => 'Incorrect email address or password.',
      'invalid-email' => 'Enter a valid email address.',
      'weak-password' =>
        'Password is too weak. Use at least 8 characters with uppercase, lowercase, and numbers.',
      'user-disabled' => 'This account has been disabled.',
      'too-many-requests' =>
        'Too many failed attempts. Please wait a few minutes and try again.',
      'network-request-failed' =>
        'Network error. Check your mobile data or Wi-Fi connection and retry.',
      _ => e.message ?? 'Authentication failed (${e.code}).',
    };
  }

  Future<void> completeOnboarding() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(AppConstants.keyOnboardingDone, true);
    onboardingDone = true;
    _safeNotify();
  }

  /// Registers a new user directly in Firebase Authentication and navigates to Home immediately.
  ///
  /// Performance & safety design:
  /// - Prevents duplicate submissions while a registration request is already running.
  /// - Suppresses premature `authStateChanges()` transitions until state is finalized.
  /// - Parallelizes `updateDisplayName`, idempotent Firestore user doc merge, and ID token caching.
  /// - Does NOT block Home navigation on `sendEmailVerification()` or backend `PUT /profile`
  ///   (which can take 10–60s on a Render free-tier cold start). Both run idempotently in background
  ///   and resume automatically on retry/restart if temporarily offline.
  Future<bool> registerWithEmailPassword({
    required String fullName,
    required String email,
    required String password,
  }) async {
    if (isLoading || _authFlowInProgress) return false;
    final cleanName = fullName.trim();
    final cleanEmail = email.trim();

    _authFlowInProgress = true;
    isLoading = true;
    error = null;
    _safeNotify();
    try {
      final cred = await _auth.createUserWithEmailAndPassword(
        email: cleanEmail,
        password: password,
      );
      final user = cred.user;
      if (user == null) {
        throw ApiException(
          message:
              'Registration completed without a user session. Please sign in.',
        );
      }

      // Parallelize independent Firebase essentials (reuses freshly minted token, no extra forceRefresh round trip).
      final sp = await SharedPreferences.getInstance();
      await Future.wait([
        user.updateDisplayName(cleanName),
        _ensureUserDocument(user, fullName: cleanName),
        storage.write(key: AppConstants.keyUserId, value: user.uid),
        if (user.email != null)
          storage.write(key: AppConstants.keyUserEmail, value: user.email),
        getFreshIdToken(forceRefresh: false),
        sp.setString(_pendingProfileKey(user.uid), cleanName),
      ]);

      // Clear any cached data from a previous user before entering Home.
      if (userId != null && userId != user.uid) {
        await UserDataCache.clearForUser(userId);
      }

      userId = user.uid;
      this.email = user.email;
      displayName = cleanName;
      isAuthenticated = true;
      isInitialized = true;
      pendingProfileSync = true;
      profileSyncError = null;
      isLoading = false;
      _authFlowInProgress = false;
      _safeNotify();

      // Non-blocking background tasks: never delay first-time Home screen navigation.
      unawaited(user.sendEmailVerification().catchError((_) {}));
      unawaited(_syncBackendProfile(uid: user.uid, fullName: cleanName));
      return true;
    } on FirebaseAuthException catch (e) {
      isLoading = false;
      _authFlowInProgress = false;
      error = _mapAuthException(e);
      _safeNotify();
      return false;
    } catch (e) {
      isLoading = false;
      _authFlowInProgress = false;
      error = e.toString();
      _safeNotify();
      return false;
    }
  }

  /// Authenticates an existing user directly with Firebase Authentication.
  Future<bool> signInWithEmailPassword({
    required String email,
    required String password,
  }) async {
    if (isLoading || _authFlowInProgress) return false;

    _authFlowInProgress = true;
    isLoading = true;
    error = null;
    _safeNotify();
    try {
      final cred = await _auth.signInWithEmailAndPassword(
        email: email.trim(),
        password: password,
      );
      final user = cred.user;
      if (user == null) {
        throw ApiException(
          message: 'Sign-in succeeded without a user session.',
        );
      }

      // Parallelize local session persistence & token caching (ApiClient auto-refreshes if ever 401).
      await Future.wait([
        storage.write(key: AppConstants.keyUserId, value: user.uid),
        if (user.email != null)
          storage.write(key: AppConstants.keyUserEmail, value: user.email),
        getFreshIdToken(forceRefresh: false),
      ]);

      if (userId != null && userId != user.uid) {
        await UserDataCache.clearForUser(userId);
      }

      userId = user.uid;
      this.email = user.email;
      displayName = user.displayName;
      isAuthenticated = true;
      isInitialized = true;
      isLoading = false;
      _authFlowInProgress = false;
      _safeNotify();

      // Non-blocking background sync (Firestore user doc + pending profile retry if incomplete).
      unawaited(_ensureUserDocument(user));
      unawaited(_resumePendingProfileIfAny(user.uid, user.displayName));
      return true;
    } on FirebaseAuthException catch (e) {
      isLoading = false;
      _authFlowInProgress = false;
      error = _mapAuthException(e);
      _safeNotify();
      return false;
    } catch (e) {
      isLoading = false;
      _authFlowInProgress = false;
      error = e.toString();
      _safeNotify();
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
    _safeNotify();
  }

  Future<void> signOut() async {
    final oldUid = userId;
    await _auth.signOut();
    if (oldUid != null && oldUid.isNotEmpty) {
      final sp = await SharedPreferences.getInstance();
      await sp.remove(_pendingProfileKey(oldUid));
    }
    await UserDataCache.clearForUser(oldUid);
    await UserDataCache.clearAll();
    await NotificationService.instance.clearForUser(oldUid);
    await storage.delete(key: AppConstants.keyAuthToken);
    await storage.delete(key: AppConstants.keyRefreshToken);
    await storage.delete(key: AppConstants.keyUserId);
    await storage.delete(key: AppConstants.keyUserEmail);
    await storage.delete(key: AppConstants.keyEmailVerified);
    isAuthenticated = false;
    pendingProfileSync = false;
    profileSyncError = null;
    userId = null;
    email = null;
    displayName = null;
    error = null;
    _safeNotify();
  }

  @override
  void dispose() {
    _disposed = true;
    _authSub?.cancel();
    super.dispose();
  }
}
