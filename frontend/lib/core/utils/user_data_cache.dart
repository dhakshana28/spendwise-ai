import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

/// Strict user-scoped stale-while-revalidate cache (in-memory + SharedPreferences).
///
/// Security guarantees:
/// - Every key is namespaced by authenticated Firebase `uid`.
/// - Reading never crosses user boundaries (mismatched uids are ignored & cleared).
/// - [clearForUser] and [clearAll] purge cached financial data and planner drafts completely on logout.
class UserDataCache {
  UserDataCache._();

  static final Map<String, Map<String, dynamic>> _mem = {};
  static const String _prefix = 'sw_ucache_';
  static const String legacyDraftKey = 'sw_planner_draft_v1';
  static const String _draftPrefix = 'sw_planner_draft_v1_';

  static String draftKeyForUser(String uid) => '$_draftPrefix$uid';

  static String _key(String uid, String slot) => '$_prefix${uid}_$slot';

  /// Synchronously returns in-memory cached JSON for instant (<1ms) renders.
  static Map<String, dynamic>? getMemory(String? uid, String slot) {
    if (uid == null || uid.isEmpty) return null;
    final entry = _mem[_key(uid, slot)];
    if (entry == null || entry['_uid'] != uid) return null;
    return entry['payload'] as Map<String, dynamic>?;
  }

  /// Reads cached JSON from memory first, then persistent SharedPreferences.
  static Future<Map<String, dynamic>?> get(String? uid, String slot) async {
    if (uid == null || uid.isEmpty) return null;
    final mem = getMemory(uid, slot);
    if (mem != null) return mem;
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(_key(uid, slot));
      if (raw == null || raw.isEmpty) return null;
      final decoded = jsonDecode(raw) as Map<String, dynamic>;
      if (decoded['_uid'] != uid) {
        await prefs.remove(_key(uid, slot));
        return null;
      }
      _mem[_key(uid, slot)] = decoded;
      return decoded['payload'] as Map<String, dynamic>?;
    } catch (_) {
      return null;
    }
  }

  /// Stores JSON payload strictly scoped to [uid].
  static Future<void> put(
    String? uid,
    String slot,
    Map<String, dynamic> payload,
  ) async {
    if (uid == null || uid.isEmpty) return;
    final record = {
      '_uid': uid,
      '_cached_at': DateTime.now().toUtc().toIso8601String(),
      'payload': payload,
    };
    _mem[_key(uid, slot)] = record;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_key(uid, slot), jsonEncode(record));
    } catch (_) {}
  }

  /// Removes specific cached slots for [uid] after targeted mutations (e.g. transaction import/edit).
  static Future<void> invalidate(String? uid, List<String> slots) async {
    if (uid == null || uid.isEmpty || slots.isEmpty) return;
    for (final slot in slots) {
      _mem.remove(_key(uid, slot));
    }
    try {
      final prefs = await SharedPreferences.getInstance();
      for (final slot in slots) {
        await prefs.remove(_key(uid, slot));
      }
    } catch (_) {}
  }

  /// Removes all cached slots and planner drafts for a single user (safe on logout).
  static Future<void> clearForUser(String? uid) async {
    if (uid != null && uid.isNotEmpty) {
      final userPrefix = '$_prefix${uid}_';
      _mem.removeWhere((k, _) => k.startsWith(userPrefix));
    }
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(legacyDraftKey);
      if (uid != null && uid.isNotEmpty) {
        final userPrefix = '$_prefix${uid}_';
        final keys = prefs
            .getKeys()
            .where((k) => k.startsWith(userPrefix))
            .toList();
        for (final k in keys) {
          await prefs.remove(k);
        }
        await prefs.remove(draftKeyForUser(uid));
      }
    } catch (_) {}
  }

  /// Clears every SpendWise cached entry and planner draft across all users on logout/data purge.
  static Future<void> clearAll() async {
    _mem.clear();
    try {
      final prefs = await SharedPreferences.getInstance();
      final keys = prefs
          .getKeys()
          .where(
            (k) =>
                k.startsWith(_prefix) ||
                k.startsWith(_draftPrefix) ||
                k == legacyDraftKey,
          )
          .toList();
      for (final k in keys) {
        await prefs.remove(k);
      }
    } catch (_) {}
  }

  /// Saves a planner draft strictly scoped to [uid].
  static Future<void> savePlannerDraft(
    String? uid,
    Map<String, dynamic> payload,
  ) async {
    if (uid == null || uid.isEmpty) return;
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(legacyDraftKey);
    final wrapped = {
      '_owner_uid': uid,
      '_saved_at': DateTime.now().toUtc().toIso8601String(),
      'payload': payload,
    };
    await prefs.setString(draftKeyForUser(uid), jsonEncode(wrapped));
  }

  /// Checks whether [uid] owns a saved planner draft (and scrubs legacy unscoped keys).
  static Future<bool> hasPlannerDraft(String? uid) async {
    if (uid == null || uid.isEmpty) return false;
    final prefs = await SharedPreferences.getInstance();
    if (prefs.containsKey(legacyDraftKey)) {
      await prefs.remove(legacyDraftKey);
    }
    return prefs.containsKey(draftKeyForUser(uid));
  }

  /// Loads a planner draft only if its embedded owner UID matches [uid].
  static Future<Map<String, dynamic>?> loadPlannerDraft(String? uid) async {
    if (uid == null || uid.isEmpty) return null;
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(legacyDraftKey);
    final raw = prefs.getString(draftKeyForUser(uid));
    if (raw == null || raw.isEmpty) return null;
    try {
      final decoded = Map<String, dynamic>.from(jsonDecode(raw) as Map);
      if (decoded['_owner_uid'] != uid) {
        await prefs.remove(draftKeyForUser(uid));
        return null;
      }
      final payload = decoded['payload'];
      if (payload is Map) {
        return Map<String, dynamic>.from(payload);
      }
      return null;
    } catch (_) {
      await prefs.remove(draftKeyForUser(uid));
      return null;
    }
  }
}
