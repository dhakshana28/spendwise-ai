import 'package:intl/intl.dart';

/// Indian numbering system currency and date formatting utilities.
class AppFormatters {
  AppFormatters._();

  static final NumberFormat _inr = NumberFormat.currency(
    locale: 'en_IN',
    symbol: '₹',
    decimalDigits: 2,
  );

  static final NumberFormat _inrCompact = NumberFormat.currency(
    locale: 'en_IN',
    symbol: '₹',
    decimalDigits: 0,
  );

  static String inr(num? value, {bool decimals = true}) {
    final v = (value ?? 0).toDouble();
    if (!v.isFinite) return '₹0';
    return decimals ? _inr.format(v) : _inrCompact.format(v);
  }

  static String compactInr(num? value) {
    final v = (value ?? 0).toDouble();
    final abs = v.abs();
    final sign = v < 0 ? '-' : '';
    if (abs >= 10000000) {
      return '$sign₹${(abs / 10000000).toStringAsFixed(2)}Cr';
    }
    if (abs >= 100000) return '$sign₹${(abs / 100000).toStringAsFixed(2)}L';
    if (abs >= 1000) return '$sign₹${(abs / 1000).toStringAsFixed(1)}k';
    return inr(v, decimals: false);
  }

  static String dateShort(String? iso) {
    if (iso == null || iso.isEmpty) return '—';
    try {
      final dt = DateTime.parse(iso);
      return DateFormat('dd MMM yyyy').format(dt);
    } catch (_) {
      return iso;
    }
  }

  static String todayIso() => DateFormat('yyyy-MM-dd').format(DateTime.now());

  static String monthLabel(String ym) {
    try {
      final dt = DateTime.parse('$ym-01');
      return DateFormat('MMM yy').format(dt);
    } catch (_) {
      return ym;
    }
  }
}
