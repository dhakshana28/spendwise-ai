import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Real Android local notification manager for SpendWise AI.
///
/// Features:
/// - Requests Android 13+ POST_NOTIFICATIONS runtime permission safely.
/// - Dispatches real EMI, maturity, cash-flow, emergency fund, goal, and spending alerts.
/// - Respects user notification preference flags from `/api/v1/settings`.
/// - Strictly deduplicates per Firebase `uid` so the same alert never fires repeatedly.
class NotificationService {
  NotificationService._();

  static final NotificationService instance = NotificationService._();

  final FlutterLocalNotificationsPlugin _plugin = FlutterLocalNotificationsPlugin();
  bool _initialized = false;

  static const String _channelId = 'spendwise_financial_alerts';
  static const String _channelName = 'SpendWise Financial Alerts';
  static const String _channelDesc =
      'Reminders for upcoming EMIs, maturities, emergency fund gaps, and spending alerts.';

  static String _sentKey(String uid) => 'sw_notified_ids_$uid';

  Future<void> initialize() async {
    if (_initialized || kIsWeb) return;
    try {
      const androidInit = AndroidInitializationSettings('@mipmap/ic_launcher');
      const settings = InitializationSettings(android: androidInit);
      await _plugin.initialize(settings: settings);

      final androidPlugin = _plugin.resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin>();
      await androidPlugin?.requestNotificationsPermission();
      _initialized = true;
    } catch (_) {
      // Safe no-op on unsupported desktop/test hosts.
    }
  }

  /// Dispatches only unseen alerts allowed by the user's saved [prefs].
  Future<int> dispatchAlerts({
    required String? uid,
    required List<Map<String, dynamic>> alerts,
    Map<String, dynamic>? prefs,
  }) async {
    if (!_initialized || uid == null || uid.isEmpty || alerts.isEmpty) return 0;
    if (prefs != null && prefs['notifications_enabled'] == false) return 0;

    final sp = await SharedPreferences.getInstance();
    final sent = (sp.getStringList(_sentKey(uid)) ?? const []).toSet();
    var fired = 0;

    for (final alert in alerts) {
      final id = alert['id']?.toString() ?? '';
      if (id.isEmpty || sent.contains(id) || alert['is_read'] == true) continue;
      if (!_isTypeEnabled(alert['type']?.toString() ?? '', prefs)) continue;

      final title = alert['title']?.toString() ?? 'SpendWise AI Alert';
      final body = alert['message']?.toString() ?? '';
      try {
        await _plugin.show(
          id: id.hashCode & 0x7fffffff,
          title: title,
          body: body,
          notificationDetails: const NotificationDetails(
            android: AndroidNotificationDetails(
              _channelId,
              _channelName,
              channelDescription: _channelDesc,
              importance: Importance.high,
              priority: Priority.high,
            ),
          ),
          payload: id,
        );
        sent.add(id);
        fired++;
      } catch (_) {}
    }

    if (fired > 0) {
      // Keep last 200 sent IDs bounded
      final list = sent.toList();
      final trimmed = list.length > 200 ? list.sublist(list.length - 200) : list;
      await sp.setStringList(_sentKey(uid), trimmed);
    }
    return fired;
  }

  bool _isTypeEnabled(String type, Map<String, dynamic>? prefs) {
    if (prefs == null) return true;
    return switch (type) {
      'emi_reminder' => prefs['emi_reminders'] != false,
      'maturity_reminder' => prefs['fd_maturity_reminders'] != false,
      'sip_reminder' => prefs['sip_reminders'] != false,
      'goal_reminder' => prefs['goal_reminders'] != false,
      'unusual_spending' => prefs['unusual_spending_alerts'] != false,
      'emergency_fund_warning' => prefs['emergency_fund_warnings'] != false,
      _ => true,
    };
  }

  Future<void> clearForUser(String? uid) async {
    if (uid == null || uid.isEmpty) return;
    try {
      final sp = await SharedPreferences.getInstance();
      await sp.remove(_sentKey(uid));
    } catch (_) {}
  }
}
