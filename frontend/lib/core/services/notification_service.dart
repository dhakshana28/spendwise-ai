import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timezone/data/latest.dart' as tz_data;
import 'package:timezone/timezone.dart' as tz;

/// Real Android local & scheduled notification manager for SpendWise AI.
///
/// Features:
/// - Requests Android 13+ POST_NOTIFICATIONS runtime permission safely.
/// - Dispatches immediate alerts for EMI, maturity, cash-flow, emergency fund, goal, and spending alerts.
/// - Schedules recurring & future local reminders via `zonedSchedule` (`inexactAllowWhileIdle`,
///   no restricted exact-alarm permission required) for:
///   1. Monthly EMI payment reminders (liabilities with `monthly_emi > 0`)
///   2. Recurring expense/subscription reminders (`is_recurring == true`)
///   3. Financial goal milestone reminders (30 days before target date or monthly check-in)
/// - Respects user notification preference flags from `/api/v1/settings`.
/// - Strictly deduplicates and scopes scheduled notification IDs per Firebase `uid`.
class NotificationService {
  NotificationService._();

  static final NotificationService instance = NotificationService._();

  final FlutterLocalNotificationsPlugin _plugin =
      FlutterLocalNotificationsPlugin();
  bool _initialized = false;

  static const String _channelId = 'spendwise_financial_alerts';
  static const String _channelName = 'SpendWise Financial Alerts';
  static const String _channelDesc =
      'Reminders for upcoming EMIs, recurring payments, goals, maturities, and spending alerts.';

  static const String _schedChannelId = 'spendwise_scheduled_reminders';
  static const String _schedChannelName = 'SpendWise Scheduled Reminders';
  static const String _schedChannelDesc =
      'Scheduled reminders for monthly EMIs, recurring bills, and financial goal deadlines.';

  static String _sentKey(String uid) => 'sw_notified_ids_$uid';
  static String _schedIdsKey(String uid) => 'sw_scheduled_ids_$uid';
  static String _calSchedIdsKey(String uid) => 'sw_cal_scheduled_ids_$uid';

  Future<void> initialize() async {
    if (_initialized || kIsWeb) return;
    try {
      tz_data.initializeTimeZones();
      // Default to India Standard Time (UTC+05:30) matching INR default locale.
      try {
        tz.setLocalLocation(tz.getLocation('Asia/Kolkata'));
      } catch (_) {
        tz.setLocalLocation(tz.UTC);
      }

      const androidInit = AndroidInitializationSettings('@mipmap/ic_launcher');
      const settings = InitializationSettings(android: androidInit);
      await _plugin.initialize(settings: settings);

      final androidPlugin = _plugin
          .resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin
          >();
      await androidPlugin?.requestNotificationsPermission();
      _initialized = true;
    } catch (_) {
      // Safe no-op on unsupported desktop/test hosts.
    }
  }

  /// Dispatches only unseen immediate alerts allowed by the user's saved [prefs].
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
      final list = sent.toList();
      final trimmed = list.length > 200
          ? list.sublist(list.length - 200)
          : list;
      await sp.setStringList(_sentKey(uid), trimmed);
    }
    return fired;
  }

  /// Schedules Android local reminders for EMIs, recurring transactions, goals, and confirmed calendar events.
  /// Replaces previous scheduled IDs for [uid] cleanly to prevent duplicates.
  Future<int> syncScheduledReminders({
    required String? uid,
    required List<Map<String, dynamic>> liabilities,
    required List<Map<String, dynamic>> recurringTransactions,
    required List<Map<String, dynamic>> goals,
    List<Map<String, dynamic>> calendarEvents = const [],
    Map<String, dynamic>? prefs,
  }) async {
    if (!_initialized || uid == null || uid.isEmpty) return 0;
    final sp = await SharedPreferences.getInstance();

    // Cancel old scheduled reminders for this user before rescheduling cleanly.
    final oldIds = sp.getStringList(_schedIdsKey(uid)) ?? const [];
    for (final raw in oldIds) {
      final parsed = int.tryParse(raw);
      if (parsed != null) {
        try {
          await _plugin.cancel(id: parsed);
        } catch (_) {}
      }
    }
    await sp.remove(_schedIdsKey(uid));

    if (prefs != null && prefs['notifications_enabled'] == false) return 0;

    final now = tz.TZDateTime.now(tz.local);
    final scheduledIds = <String>[];
    const details = NotificationDetails(
      android: AndroidNotificationDetails(
        _schedChannelId,
        _schedChannelName,
        channelDescription: _schedChannelDesc,
        importance: Importance.defaultImportance,
        priority: Priority.defaultPriority,
      ),
    );

    // 1. Monthly EMI payment reminders (uses due_day if supplied, else 5th at 09:00 IST)
    if (_isTypeEnabled('emi_reminder', prefs)) {
      for (final l in liabilities) {
        final emi = (l['monthly_emi'] as num?)?.toDouble() ?? 0.0;
        if (emi <= 0) continue;
        final rawId = 'emi_${uid}_${l['id'] ?? l['name']}';
        final notifId = (rawId.hashCode & 0x3fffffff) + 100000;
        final dueDay = ((l['due_day'] as num?)?.toInt() ?? 5).clamp(1, 28);
        var nextDate = tz.TZDateTime(
          tz.local,
          now.year,
          now.month,
          dueDay,
          9,
          0,
        );
        // Remind 2 days prior if possible, otherwise next monthly cycle.
        var remindDate = nextDate.subtract(const Duration(days: 2));
        if (!remindDate.isAfter(now)) {
          nextDate = tz.TZDateTime(
            tz.local,
            now.year,
            now.month + 1,
            dueDay,
            9,
            0,
          );
          remindDate = nextDate.subtract(const Duration(days: 2));
        }
        try {
          await _plugin.zonedSchedule(
            id: notifId,
            title: 'Upcoming EMI: ${l['name'] ?? 'Loan'}',
            body:
                'Scheduled EMI ₹${emi.toStringAsFixed(0)} due on day $dueDay. Ensure sufficient bank balance.',
            scheduledDate: remindDate,
            notificationDetails: details,
            androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
            matchDateTimeComponents: DateTimeComponents.dayOfMonthAndTime,
            payload: rawId,
          );
          scheduledIds.add(notifId.toString());
        } catch (_) {}
      }
    }

    // 2. Recurring payment reminders (next month from transaction_date day at 10:00 IST)
    if (_isTypeEnabled('sip_reminder', prefs)) {
      final seenDescriptions = <String>{};
      for (final t in recurringTransactions) {
        if (t['is_recurring'] != true) continue;
        final desc = (t['description'] ?? 'Recurring Payment')
            .toString()
            .trim();
        final dedup = desc.toLowerCase();
        if (seenDescriptions.contains(dedup)) continue;
        seenDescriptions.add(dedup);

        final amt = (t['amount'] as num?)?.toDouble() ?? 0.0;
        final txDate = DateTime.tryParse(
          t['transaction_date']?.toString() ?? '',
        );
        final day = (txDate?.day ?? 1).clamp(1, 28);
        var remindDate = tz.TZDateTime(
          tz.local,
          now.year,
          now.month,
          day,
          10,
          0,
        );
        if (!remindDate.isAfter(now)) {
          remindDate = tz.TZDateTime(
            tz.local,
            now.year,
            now.month + 1,
            day,
            10,
            0,
          );
        }
        final rawId = 'rec_${uid}_${t['id'] ?? dedup}';
        final notifId = (rawId.hashCode & 0x3fffffff) + 200000;
        try {
          await _plugin.zonedSchedule(
            id: notifId,
            title: 'Recurring Payment Reminder: $desc',
            body:
                'Expected monthly debit of ₹${amt.toStringAsFixed(0)} around day $day.',
            scheduledDate: remindDate,
            notificationDetails: details,
            androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
            matchDateTimeComponents: DateTimeComponents.dayOfMonthAndTime,
            payload: rawId,
          );
          scheduledIds.add(notifId.toString());
        } catch (_) {}
        if (seenDescriptions.length >= 10) break;
      }
    }

    // 3. Financial goal deadline reminders (30 days before target date at 09:30 IST, if in future)
    if (_isTypeEnabled('goal_reminder', prefs)) {
      for (final g in goals) {
        final targetDate = DateTime.tryParse(
          g['target_date']?.toString() ?? '',
        );
        if (targetDate == null) continue;
        var remindDate = tz.TZDateTime(
          tz.local,
          targetDate.year,
          targetDate.month,
          targetDate.day,
          9,
          30,
        ).subtract(const Duration(days: 30));
        if (!remindDate.isAfter(now)) {
          // If less than 30 days left and target is still ahead, schedule a check-in tomorrow morning.
          final actualTarget = tz.TZDateTime(
            tz.local,
            targetDate.year,
            targetDate.month,
            targetDate.day,
            9,
            30,
          );
          if (!actualTarget.isAfter(now)) continue;
          remindDate = tz.TZDateTime(
            tz.local,
            now.year,
            now.month,
            now.day + 1,
            9,
            30,
          );
        }
        final rawId = 'goal_${uid}_${g['id'] ?? g['name']}';
        final notifId = (rawId.hashCode & 0x3fffffff) + 300000;
        final pct = ((g['completion_percent'] as num?)?.toDouble() ?? 0.0)
            .toStringAsFixed(0);
        try {
          await _plugin.zonedSchedule(
            id: notifId,
            title: 'Goal Milestone: ${g['name'] ?? 'Financial Goal'}',
            body:
                'Currently $pct% complete. Target date: ${g['target_date']}. Review your monthly contribution.',
            scheduledDate: remindDate,
            notificationDetails: details,
            androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
            payload: rawId,
          );
          scheduledIds.add(notifId.toString());
        } catch (_) {}
      }
    }

    if (scheduledIds.isNotEmpty) {
      await sp.setStringList(_schedIdsKey(uid), scheduledIds);
    }
    if (calendarEvents.isNotEmpty) {
      final calCount = await syncCalendarReminders(
        uid: uid,
        calendarEvents: calendarEvents,
        prefs: prefs,
      );
      return scheduledIds.length + calCount;
    }
    return scheduledIds.length;
  }

  /// Schedules reminders ONLY for user-confirmed custom calendar events (never duplicates EMI/goal alerts).
  /// Uses a dedicated SharedPreferences key so updating the calendar never cancels EMI/goal schedules.
  Future<int> syncCalendarReminders({
    required String? uid,
    required List<Map<String, dynamic>> calendarEvents,
    Map<String, dynamic>? prefs,
  }) async {
    if (!_initialized || uid == null || uid.isEmpty) return 0;
    final sp = await SharedPreferences.getInstance();

    final oldIds = sp.getStringList(_calSchedIdsKey(uid)) ?? const [];
    for (final raw in oldIds) {
      final parsed = int.tryParse(raw);
      if (parsed != null) {
        try {
          await _plugin.cancel(id: parsed);
        } catch (_) {}
      }
    }
    await sp.remove(_calSchedIdsKey(uid));

    if (prefs != null && prefs['notifications_enabled'] == false) return 0;
    if (!_isTypeEnabled('calendar_reminder', prefs)) return 0;

    final now = tz.TZDateTime.now(tz.local);
    final scheduledIds = <String>[];
    const details = NotificationDetails(
      android: AndroidNotificationDetails(
        _schedChannelId,
        _schedChannelName,
        channelDescription: _schedChannelDesc,
        importance: Importance.defaultImportance,
        priority: Priority.defaultPriority,
      ),
    );

    final seenKeys = <String>{};
    for (final ev in calendarEvents) {
      // Only schedule confirmed custom events (EMIs & goals already have dedicated schedules).
      if (ev['event_type'] != 'confirmed' || ev['source'] != 'user_confirmed') {
        continue;
      }
      final key = (ev['event_key'] ?? ev['id'] ?? ev['title'] ?? '').toString();
      if (key.isEmpty || seenKeys.contains(key)) continue;
      seenKeys.add(key);

      final evDate = DateTime.tryParse(ev['event_date']?.toString() ?? '');
      if (evDate == null) continue;
      var remindDate = tz.TZDateTime(
        tz.local,
        evDate.year,
        evDate.month,
        evDate.day,
        9,
        0,
      ).subtract(const Duration(days: 1));
      if (!remindDate.isAfter(now)) {
        final sameDay = tz.TZDateTime(
          tz.local,
          evDate.year,
          evDate.month,
          evDate.day,
          9,
          0,
        );
        if (!sameDay.isAfter(now)) continue;
        remindDate = sameDay;
      }
      final rawId = 'cal_${uid}_$key';
      final notifId = (rawId.hashCode & 0x3fffffff) + 400000;
      final amt = (ev['amount'] as num?)?.toDouble() ?? 0.0;
      final dir = ev['direction']?.toString() ?? 'outflow';
      final prefix = dir == 'inflow'
          ? 'Expected Inflow'
          : (dir == 'milestone' ? 'Reminder' : 'Upcoming Payment');
      try {
        await _plugin.zonedSchedule(
          id: notifId,
          title: '$prefix: ${ev['title'] ?? 'Event'}',
          body: amt > 0
              ? 'Scheduled for ${ev['event_date']} — ₹${amt.toStringAsFixed(0)}.'
              : 'Scheduled for ${ev['event_date']}.',
          scheduledDate: remindDate,
          notificationDetails: details,
          androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
          payload: rawId,
        );
        scheduledIds.add(notifId.toString());
      } catch (_) {}
      if (scheduledIds.length >= 25) break;
    }

    if (scheduledIds.isNotEmpty) {
      await sp.setStringList(_calSchedIdsKey(uid), scheduledIds);
    }
    return scheduledIds.length;
  }

  Future<int> getScheduledCount(String? uid) async {
    if (uid == null || uid.isEmpty) return 0;
    try {
      final sp = await SharedPreferences.getInstance();
      return (sp.getStringList(_schedIdsKey(uid)) ?? const []).length;
    } catch (_) {
      return 0;
    }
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
      'calendar_reminder' => prefs['bill_reminders_enabled'] != false,
      _ => true,
    };
  }

  Future<void> clearForUser(String? uid) async {
    if (uid == null || uid.isEmpty) return;
    try {
      final sp = await SharedPreferences.getInstance();
      final oldIds = [
        ...(sp.getStringList(_schedIdsKey(uid)) ?? const []),
        ...(sp.getStringList(_calSchedIdsKey(uid)) ?? const []),
      ];
      for (final raw in oldIds) {
        final parsed = int.tryParse(raw);
        if (parsed != null) {
          try {
            await _plugin.cancel(id: parsed);
          } catch (_) {}
        }
      }
      await sp.remove(_sentKey(uid));
      await sp.remove(_schedIdsKey(uid));
      await sp.remove(_calSchedIdsKey(uid));
    } catch (_) {}
  }
}
