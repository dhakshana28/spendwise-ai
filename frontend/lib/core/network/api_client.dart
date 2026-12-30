import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;
import '../constants/app_constants.dart';

typedef IdTokenProvider = Future<String?> Function({bool forceRefresh});

/// Lightweight cancellation token allowing UI screens (e.g., AI Chat) to abort
/// in-flight HTTP requests and cold-start wake-up loops immediately.
class ApiCancelToken {
  bool _cancelled = false;
  final List<void Function()> _listeners = [];

  bool get isCancelled => _cancelled;

  void addListener(void Function() cb) {
    if (_cancelled) {
      cb();
      return;
    }
    _listeners.add(cb);
  }

  void removeListener(void Function() cb) {
    _listeners.remove(cb);
  }

  void cancel() {
    if (_cancelled) return;
    _cancelled = true;
    final copy = List<void Function()>.from(_listeners);
    _listeners.clear();
    for (final cb in copy) {
      try {
        cb();
      } catch (_) {}
    }
  }
}

class ApiException implements Exception {
  ApiException({required this.message, this.statusCode, this.code});

  final String message;
  final int? statusCode;
  final String? code;

  @override
  String toString() => message;
}

/// Centralized cloud-ready REST API client using `package:http`.
///
/// Security & reliability guarantees:
/// - Always fetches a fresh Firebase ID token via [tokenProvider] before requests.
/// - On HTTP 401, automatically forces a single token refresh (`forceRefresh: true`)
///   and retries once so 1-hour Firebase token expirations never break UX.
/// - Automatically purges stale localhost / old wrong Render URLs in production.
/// - Handles Render free-tier cold starts (65s timeout + backoff retries on safe calls).
class ApiClient {
  ApiClient({
    required FlutterSecureStorage secureStorage,
    http.Client? httpClient,
    String? baseUrl,
    IdTokenProvider? tokenProvider,
  }) : _storage = secureStorage,
       _client = httpClient ?? http.Client(),
       _hasInjectedClient = httpClient != null,
       _tokenProvider = tokenProvider,
       _baseUrl = (baseUrl ?? AppConstants.defaultApiBaseUrl).replaceAll(
         RegExp(r'/+$'),
         '',
       );

  final FlutterSecureStorage _storage;
  final http.Client _client;
  final bool _hasInjectedClient;
  IdTokenProvider? _tokenProvider;
  String _baseUrl;
  final Map<String, Future<dynamic>> _inFlightGets = {};
  Future<bool>? _inFlightWakeUp;
  DateTime? _lastReadyAt;

  static const Duration _requestTimeout = Duration(seconds: 45);
  static const Duration _tokenTimeout = Duration(seconds: 10);
  static const int _maxColdStartRetries = 2;

  String get currentBaseUrl => _baseUrl;

  /// Attach live Firebase ID token provider from [AuthController].
  void setTokenProvider(IdTokenProvider provider) {
    _tokenProvider = provider;
  }

  /// Normalize base URL so `/api/v1` is always present exactly once and never duplicated.
  static String normalizeBaseUrl(String raw) {
    var cleaned = raw.trim().replaceAll(RegExp(r'/+$'), '');
    if (cleaned.isEmpty) return '';
    cleaned = cleaned.replaceAll(RegExp(r'(/api/v1)+$'), '/api/v1');
    if (!cleaned.endsWith('/api/v1')) {
      cleaned = '$cleaned/api/v1';
    }
    return cleaned;
  }

  Future<void> setBaseUrl(String url) async {
    final cleaned = normalizeBaseUrl(url);
    if (cleaned.isEmpty) {
      await _storage.delete(key: AppConstants.keyApiBaseUrl);
      _baseUrl = normalizeBaseUrl(AppConstants.defaultApiBaseUrl);
      return;
    }
    final parsed = Uri.tryParse(cleaned);
    if (parsed == null || !parsed.hasScheme || !parsed.hasAuthority) {
      throw ApiException(
        message:
            'Enter a valid server URL starting with https:// (e.g. https://spendwise-ai-backend-o84l.onrender.com/api/v1).',
      );
    }
    if (AppConstants.isProduction &&
        AppConstants.isDeprecatedOrInvalidProdUrl(cleaned)) {
      throw ApiException(
        message:
            'Production builds require a valid public HTTPS backend URL (localhost and deprecated URLs are not allowed).',
      );
    }
    await _storage.write(key: AppConstants.keyApiBaseUrl, value: cleaned);
    _baseUrl = cleaned;
  }

  Future<String> _resolveBaseUrl() async {
    final savedUrl = await _storage.read(key: AppConstants.keyApiBaseUrl);
    if (savedUrl != null && savedUrl.trim().isNotEmpty) {
      final normSaved = normalizeBaseUrl(savedUrl);
      if (AppConstants.isProduction &&
          AppConstants.isDeprecatedOrInvalidProdUrl(normSaved)) {
        await _storage.delete(key: AppConstants.keyApiBaseUrl);
        _baseUrl = normalizeBaseUrl(AppConstants.defaultApiBaseUrl);
      } else {
        _baseUrl = normSaved;
      }
    } else if (_baseUrl.isEmpty) {
      _baseUrl = normalizeBaseUrl(AppConstants.defaultApiBaseUrl);
    } else {
      _baseUrl = normalizeBaseUrl(_baseUrl);
    }
    if (_baseUrl.isEmpty) {
      _baseUrl = AppConstants.productionApiBaseUrl;
    }
    return _baseUrl;
  }

  Future<Uri> _buildUri(String path, [Map<String, dynamic>? query]) async {
    final base = await _resolveBaseUrl();
    var cleanPath = path.startsWith('/') ? path : '/$path';
    if (base.endsWith('/api/v1') && cleanPath.startsWith('/api/v1/')) {
      cleanPath = cleanPath.substring('/api/v1'.length);
    }
    final uri = Uri.parse('$base$cleanPath');
    if (query == null || query.isEmpty) return uri;
    final params = <String, String>{};
    query.forEach((k, v) {
      if (v != null && v.toString().isNotEmpty) params[k] = v.toString();
    });
    return uri.replace(queryParameters: params);
  }

  Future<Map<String, String>> _headers({
    bool jsonBody = true,
    bool forceRefreshToken = false,
  }) async {
    final headers = <String, String>{'Accept': 'application/json'};
    if (jsonBody) headers['Content-Type'] = 'application/json';

    String? token;
    if (_tokenProvider != null) {
      try {
        token = await _tokenProvider!(
          forceRefresh: forceRefreshToken,
        ).timeout(_tokenTimeout);
      } on TimeoutException {
        throw ApiException(
          code: 'auth_timeout',
          message:
              'Secure sign-in check timed out. Please check your internet connection and retry.',
        );
      }
    }
    if (token == null || token.isEmpty) {
      token = await _storage.read(key: AppConstants.keyAuthToken);
    }
    // Never send stale local dev tokens in production.
    if (token != null &&
        token.isNotEmpty &&
        !(AppConstants.isProduction && token.startsWith('dev:'))) {
      headers['Authorization'] = 'Bearer $token';
    }
    return headers;
  }

  /// Pings `/health` to wake a sleeping cloud instance and verify live connectivity.
  Future<Map<String, dynamic>> checkHealth() async {
    final res = await get('/health');
    if (res is Map<String, dynamic>) return res;
    return {'status': 'ok'};
  }

  /// Ensures the cloud backend is awake with a single deduplicated, cancellable
  /// readiness loop. Returns `true` immediately when warm (cached for 45s).
  Future<bool> ensureServerReady({
    ApiCancelToken? cancelToken,
    Duration maxWait = const Duration(seconds: 70),
    void Function(String stage)? onStage,
  }) async {
    if (cancelToken?.isCancelled == true) {
      throw ApiException(code: 'cancelled', message: 'Request cancelled.');
    }
    if (_lastReadyAt != null &&
        DateTime.now().difference(_lastReadyAt!) <
            const Duration(seconds: 45)) {
      return true;
    }
    if (_inFlightWakeUp != null) {
      onStage?.call('Connecting to the financial assistant...');
      final ok = await _inFlightWakeUp!;
      if (cancelToken?.isCancelled == true) {
        throw ApiException(code: 'cancelled', message: 'Request cancelled.');
      }
      return ok;
    }

    final completer = Completer<bool>();
    _inFlightWakeUp = completer.future;
    () async {
      final deadline = DateTime.now().add(maxWait);
      var attempt = 0;
      try {
        while (DateTime.now().isBefore(deadline)) {
          if (cancelToken?.isCancelled == true) {
            completer.complete(false);
            return;
          }
          if (attempt == 0) {
            onStage?.call('Connecting to the financial assistant...');
          } else {
            onStage?.call('Server is waking up — please wait a moment...');
          }
          attempt++;
          final perAttempt = attempt == 1
              ? const Duration(seconds: 8)
              : const Duration(seconds: 12);
          final uri = await _buildUri('/health');
          final reqClient = _hasInjectedClient ? _client : http.Client();
          void onCancel() {
            if (!_hasInjectedClient) reqClient.close();
          }

          cancelToken?.addListener(onCancel);
          try {
            final res = await reqClient
                .get(uri, headers: const {'Accept': 'application/json'})
                .timeout(perAttempt);
            if (res.statusCode >= 200 && res.statusCode < 300) {
              _lastReadyAt = DateTime.now();
              completer.complete(true);
              return;
            }
          } catch (_) {
            // Cold start (502/503/timeout) — continue bounded loop until deadline.
          } finally {
            cancelToken?.removeListener(onCancel);
            if (!_hasInjectedClient) reqClient.close();
          }
          if (cancelToken?.isCancelled == true) {
            completer.complete(false);
            return;
          }
          final waitSec = (attempt * 2).clamp(2, 6);
          await Future<void>.delayed(Duration(seconds: waitSec));
        }
        completer.complete(false);
      } finally {
        _inFlightWakeUp = null;
      }
    }();

    final ready = await completer.future;
    if (cancelToken?.isCancelled == true) {
      throw ApiException(code: 'cancelled', message: 'Request cancelled.');
    }
    return ready;
  }

  /// Checks/refreshes Firebase ID token within a strict timeout so UI can show
  /// "Connecting securely..." only while authentication actually runs.
  Future<void> ensureTokenReady() async {
    if (_tokenProvider == null) return;
    try {
      await _tokenProvider!(forceRefresh: false).timeout(_tokenTimeout);
    } on TimeoutException {
      throw ApiException(
        code: 'auth_timeout',
        message:
            'Secure sign-in check timed out. Please check your internet connection and retry.',
      );
    }
  }

  Future<dynamic> get(String path, {Map<String, dynamic>? query}) async {
    final uri = await _buildUri(path, query);
    final key = uri.toString();
    final existing = _inFlightGets[key];
    if (existing != null) {
      return existing;
    }
    final future = _exec(
      (forceRefresh) async => _client
          .get(
            uri,
            headers: await _headers(
              jsonBody: false,
              forceRefreshToken: forceRefresh,
            ),
          )
          .timeout(_requestTimeout),
      allowRetry: true,
      allowAuthRefresh: path != '/health',
    );
    _inFlightGets[key] = future;
    try {
      return await future;
    } finally {
      _inFlightGets.remove(key);
    }
  }

  Future<List<int>> getBytes(String path) async {
    final uri = await _buildUri(path);
    var refreshedAuth = false;
    for (var attempt = 0; attempt <= _maxColdStartRetries; attempt++) {
      try {
        final res = await _client
            .get(
              uri,
              headers: await _headers(
                jsonBody: false,
                forceRefreshToken: refreshedAuth,
              ),
            )
            .timeout(_requestTimeout);
        if (res.statusCode >= 200 && res.statusCode < 300) return res.bodyBytes;
        if (res.statusCode == 401 && !refreshedAuth && _tokenProvider != null) {
          refreshedAuth = true;
          continue;
        }
        if (_isColdStartStatus(res.statusCode) &&
            attempt < _maxColdStartRetries) {
          await Future<void>.delayed(Duration(seconds: 2 * (attempt + 1)));
          continue;
        }
        throw _errorFromResponse(res);
      } on TimeoutException {
        if (attempt < _maxColdStartRetries) {
          await Future<void>.delayed(Duration(seconds: 2 * (attempt + 1)));
          continue;
        }
        throw ApiException(
          code: 'timeout',
          message:
              'Cloud server took too long to respond (it may still be waking up). Please retry in a few seconds.',
        );
      } on SocketException {
        throw _connectionError();
      } on http.ClientException {
        throw _connectionError();
      }
    }
    throw _connectionError();
  }

  Future<dynamic> post(
    String path, {
    dynamic data,
    ApiCancelToken? cancelToken,
    Duration? timeout,
  }) async {
    if (cancelToken?.isCancelled == true) {
      throw ApiException(code: 'cancelled', message: 'Request cancelled.');
    }
    final uri = await _buildUri(path);
    final body = data == null ? null : jsonEncode(data);
    final effTimeout = timeout ?? _requestTimeout;
    if (cancelToken != null && !_hasInjectedClient) {
      final reqClient = http.Client();
      void onCancel() => reqClient.close();
      cancelToken.addListener(onCancel);
      try {
        final result = await _exec(
          (forceRefresh) async => reqClient
              .post(
                uri,
                headers: await _headers(forceRefreshToken: forceRefresh),
                body: body,
              )
              .timeout(effTimeout),
          allowRetry: false,
          allowAuthRefresh: true,
          cancelToken: cancelToken,
        );
        _lastReadyAt = DateTime.now();
        return result;
      } finally {
        cancelToken.removeListener(onCancel);
        reqClient.close();
      }
    }
    final result = await _exec(
      (forceRefresh) async => _client
          .post(
            uri,
            headers: await _headers(forceRefreshToken: forceRefresh),
            body: body,
          )
          .timeout(effTimeout),
      allowRetry: false,
      allowAuthRefresh: true,
      cancelToken: cancelToken,
    );
    _lastReadyAt = DateTime.now();
    return result;
  }

  Future<List<int>> postBytes(String path, {dynamic data}) async {
    final uri = await _buildUri(path);
    final body = data == null ? null : jsonEncode(data);
    var refreshedAuth = false;
    for (var attempt = 0; attempt < 2; attempt++) {
      try {
        final res = await _client
            .post(
              uri,
              headers: await _headers(forceRefreshToken: refreshedAuth),
              body: body,
            )
            .timeout(_requestTimeout);
        if (res.statusCode >= 200 && res.statusCode < 300) return res.bodyBytes;
        if (res.statusCode == 401 && !refreshedAuth && _tokenProvider != null) {
          refreshedAuth = true;
          continue;
        }
        throw _errorFromResponse(res);
      } on SocketException {
        throw _connectionError();
      } on http.ClientException {
        throw _connectionError();
      } on TimeoutException {
        throw ApiException(
          code: 'timeout',
          message: 'PDF generation timed out. Please retry.',
        );
      }
    }
    throw _connectionError();
  }

  Future<dynamic> put(String path, {dynamic data}) async {
    final uri = await _buildUri(path);
    final body = data == null ? null : jsonEncode(data);
    return _exec(
      (forceRefresh) async => _client
          .put(
            uri,
            headers: await _headers(forceRefreshToken: forceRefresh),
            body: body,
          )
          .timeout(_requestTimeout),
      allowRetry: true,
      allowAuthRefresh: true,
    );
  }

  Future<dynamic> patch(String path, {dynamic data}) async {
    final uri = await _buildUri(path);
    final body = data == null ? null : jsonEncode(data);
    return _exec(
      (forceRefresh) async => _client
          .patch(
            uri,
            headers: await _headers(forceRefreshToken: forceRefresh),
            body: body,
          )
          .timeout(_requestTimeout),
      allowRetry: false,
      allowAuthRefresh: true,
    );
  }

  Future<dynamic> delete(String path) async {
    final uri = await _buildUri(path);
    return _exec(
      (forceRefresh) async => _client
          .delete(
            uri,
            headers: await _headers(
              jsonBody: false,
              forceRefreshToken: forceRefresh,
            ),
          )
          .timeout(_requestTimeout),
      allowRetry: false,
      allowAuthRefresh: true,
    );
  }

  Future<dynamic> uploadStatement({
    required String accountId,
    required String filePath,
    required String fileName,
    String? bankFormat,
    String? password,
    Map<String, String>? columnMapping,
  }) async {
    final uri = await _buildUri('/statements/parse');
    for (var attempt = 0; attempt < 2; attempt++) {
      try {
        final req = http.MultipartRequest('POST', uri);
        req.headers.addAll(
          await _headers(jsonBody: false, forceRefreshToken: attempt > 0),
        );
        req.fields['account_id'] = accountId;
        if (bankFormat != null && bankFormat.isNotEmpty) {
          req.fields['bank_format'] = bankFormat;
        }
        if (password != null && password.isNotEmpty) {
          req.fields['password'] = password;
        }
        if (columnMapping != null && columnMapping.isNotEmpty) {
          req.fields['column_mapping_json'] = jsonEncode(columnMapping);
        }
        req.files.add(
          await http.MultipartFile.fromPath(
            'file',
            filePath,
            filename: fileName,
          ),
        );
        final streamed = await _client
            .send(req)
            .timeout(const Duration(seconds: 120));
        final res = await http.Response.fromStream(streamed);
        if (res.statusCode == 401 && attempt == 0 && _tokenProvider != null) {
          continue;
        }
        return _decodeResponse(res);
      } on TimeoutException {
        throw ApiException(
          code: 'timeout',
          message:
              'Statement processing timed out. If the server is waking up, retry in a moment.',
        );
      } on SocketException {
        throw _connectionError();
      } on http.ClientException {
        throw _connectionError();
      }
    }
    throw _connectionError();
  }

  bool _isColdStartStatus(int code) =>
      code == 502 || code == 503 || code == 504;

  ApiException _connectionError() {
    if (AppConstants.isLocalhostUrl(_baseUrl)) {
      return ApiException(
        code: 'localhost_unreachable',
        message:
            'We could not connect to the local server. Please connect to the SpendWise cloud service and try again.',
      );
    }
    return ApiException(
      code: 'network_error',
      message:
          'No internet connection or unable to reach SpendWise right now. Please check Wi-Fi or mobile data and try again.',
    );
  }

  Future<dynamic> _exec(
    Future<http.Response> Function(bool forceRefresh) fn, {
    required bool allowRetry,
    required bool allowAuthRefresh,
    ApiCancelToken? cancelToken,
  }) async {
    final maxRetries = allowRetry ? _maxColdStartRetries : 0;
    var didForceRefresh = false;

    for (var attempt = 0; attempt <= maxRetries; attempt++) {
      if (cancelToken?.isCancelled == true) {
        throw ApiException(code: 'cancelled', message: 'Request cancelled.');
      }
      try {
        final res = await fn(didForceRefresh);
        if (cancelToken?.isCancelled == true) {
          throw ApiException(code: 'cancelled', message: 'Request cancelled.');
        }
        // Automatically refresh expired Firebase ID token once on HTTP 401.
        if (res.statusCode == 401 &&
            allowAuthRefresh &&
            !didForceRefresh &&
            _tokenProvider != null) {
          didForceRefresh = true;
          final refreshedRes = await fn(true);
          return _decodeResponse(refreshedRes);
        }
        if (_isColdStartStatus(res.statusCode) && attempt < maxRetries) {
          await Future<void>.delayed(Duration(seconds: 2 * (attempt + 1)));
          continue;
        }
        return _decodeResponse(res);
      } on ApiException {
        rethrow;
      } on TimeoutException {
        if (cancelToken?.isCancelled == true) {
          throw ApiException(code: 'cancelled', message: 'Request cancelled.');
        }
        if (allowRetry && attempt < 1) {
          await Future<void>.delayed(const Duration(seconds: 2));
          continue;
        }
        throw ApiException(
          code: 'timeout',
          message:
              'Request timed out. The cloud server may be waking up from sleep — please wait a few seconds and retry.',
        );
      } on SocketException {
        if (cancelToken?.isCancelled == true) {
          throw ApiException(code: 'cancelled', message: 'Request cancelled.');
        }
        if (attempt < maxRetries) {
          await Future<void>.delayed(Duration(seconds: 2 * (attempt + 1)));
          continue;
        }
        throw _connectionError();
      } on http.ClientException {
        if (cancelToken?.isCancelled == true) {
          throw ApiException(code: 'cancelled', message: 'Request cancelled.');
        }
        if (attempt < maxRetries) {
          await Future<void>.delayed(Duration(seconds: 2 * (attempt + 1)));
          continue;
        }
        throw _connectionError();
      } on FormatException {
        throw ApiException(
          message: 'Received an unexpected response format from server.',
        );
      }
    }
    throw _connectionError();
  }

  dynamic _decodeResponse(http.Response res) {
    if (res.statusCode >= 200 && res.statusCode < 300) {
      if (res.body.isEmpty) return null;
      return jsonDecode(res.body);
    }
    throw _errorFromResponse(res);
  }

  ApiException _errorFromResponse(http.Response res) {
    try {
      final decoded = jsonDecode(res.body);
      if (decoded is Map<String, dynamic>) {
        final err = decoded['error'];
        if (err is Map<String, dynamic> && err['message'] != null) {
          return ApiException(
            message: err['message'].toString(),
            statusCode: res.statusCode,
            code: err['code']?.toString(),
          );
        }
        if (decoded['detail'] != null) {
          return ApiException(
            message: decoded['detail'].toString(),
            statusCode: res.statusCode,
          );
        }
      }
    } catch (_) {}
    if (res.statusCode == 404) {
      return ApiException(
        message:
            'This feature is not available on the server yet. Please update or redeploy the backend and try again.',
        statusCode: 404,
        code: 'not_found',
      );
    }
    if (res.statusCode == 401) {
      return ApiException(
        message:
            'Your login session expired or could not be verified. Please sign in again to continue.',
        statusCode: 401,
        code: 'auth_failed',
      );
    }
    if (res.statusCode == 403) {
      return ApiException(
        message: 'You do not have permission to perform this action.',
        statusCode: 403,
        code: 'forbidden',
      );
    }
    if (res.statusCode == 422) {
      return ApiException(
        message:
            'Some entered values look invalid. Please double-check your inputs and try again.',
        statusCode: 422,
        code: 'validation_error',
      );
    }
    if (_isColdStartStatus(res.statusCode)) {
      return ApiException(
        message:
            'Our cloud server is waking up from sleep. Please wait 20–40 seconds and try again.',
        statusCode: res.statusCode,
        code: 'cold_start',
      );
    }
    return ApiException(
      message:
          'The server encountered an error while completing your request. Please try again.',
      statusCode: res.statusCode,
      code: 'server_error',
    );
  }
}
