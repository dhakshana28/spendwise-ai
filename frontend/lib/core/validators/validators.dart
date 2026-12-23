/// Reusable frontend form validators matching backend Pydantic constraints.
class AppValidators {
  AppValidators._();

  static final RegExp _emailRegex = RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$');
  static final RegExp _plainNumberRegex = RegExp(r'^-?\d+(?:\.\d+)?$');
  static final RegExp _isoDateRegex = RegExp(r'^\d{4}-\d{2}-\d{2}$');

  /// Strips INR symbol, spaces, and Indian thousands commas without allowing scientific notation.
  static String _cleanNumber(String raw) {
    return raw
        .trim()
        .replaceAll('₹', '')
        .replaceAll('Rs.', '')
        .replaceAll('Rs', '')
        .replaceAll('INR', '')
        .replaceAll(',', '')
        .replaceAll(' ', '');
  }

  static double? parseFiniteAmount(String? raw) {
    if (raw == null) return null;
    final cleaned = _cleanNumber(raw);
    if (cleaned.isEmpty || !_plainNumberRegex.hasMatch(cleaned)) return null;
    final parsed = double.tryParse(cleaned);
    if (parsed == null || !parsed.isFinite) return null;
    return parsed;
  }

  static String? requiredField(String? value, {String label = 'This field'}) {
    if (value == null || value.trim().isEmpty) {
      return '$label is required. Please enter a value.';
    }
    return null;
  }

  static String? email(String? value) {
    if (value == null || value.trim().isEmpty) {
      return 'Email address is required.';
    }
    if (!_emailRegex.hasMatch(value.trim())) {
      return 'Enter a valid email address (for example, name@example.com).';
    }
    return null;
  }

  static String? strongPassword(String? value) {
    if (value == null || value.isEmpty) return 'Password is required.';
    if (value.length < 8) return 'Password must be at least 8 characters long.';
    if (!RegExp(r'[A-Z]').hasMatch(value)) {
      return 'Include at least one uppercase letter (A–Z).';
    }
    if (!RegExp(r'[a-z]').hasMatch(value)) {
      return 'Include at least one lowercase letter (a–z).';
    }
    if (!RegExp(r'[0-9]').hasMatch(value)) {
      return 'Include at least one number (0–9).';
    }
    return null;
  }

  static String? confirmPassword(String? value, String original) {
    if (value == null || value.isEmpty) {
      return 'Please re-enter your password to confirm.';
    }
    if (value != original) {
      return 'Passwords do not match. Re-enter the same password.';
    }
    return null;
  }

  static String? positiveAmount(
    String? value, {
    String label = 'Amount',
    double max = 100000000000,
  }) {
    if (value == null || value.trim().isEmpty) {
      return '$label is required.';
    }
    final parsed = parseFiniteAmount(value);
    if (parsed == null) {
      return 'Enter a valid $label using digits only (no NaN or letters).';
    }
    if (parsed <= 0) {
      return 'Enter a $label greater than ₹0.';
    }
    if (parsed > max) {
      return '$label exceeds the supported maximum limit.';
    }
    return null;
  }

  static String? nonNegativeAmount(
    String? value, {
    String label = 'Value',
    double max = 100000000000,
  }) {
    if (value == null || value.trim().isEmpty) {
      return '$label is required.';
    }
    final parsed = parseFiniteAmount(value);
    if (parsed == null) {
      return 'Enter a valid $label using digits only.';
    }
    if (parsed < 0) {
      return '$label cannot be negative. Enter ₹0 or higher.';
    }
    if (parsed > max) {
      return '$label exceeds the supported maximum limit.';
    }
    return null;
  }

  static String? transferAmount(String? value, {double? availableBalance}) {
    final baseErr = positiveAmount(value, label: 'Transfer amount');
    if (baseErr != null) return baseErr;
    final parsed = parseFiniteAmount(value)!;
    if (availableBalance != null && parsed > availableBalance) {
      return 'You have ₹${availableBalance.toStringAsFixed(0)} available in this account. Enter a transfer amount within your balance.';
    }
    return null;
  }

  static String? downPayment(String? value, {required double purchaseCost}) {
    final baseErr = nonNegativeAmount(value, label: 'Down payment');
    if (baseErr != null) return baseErr;
    final parsed = parseFiniteAmount(value)!;
    if (parsed > purchaseCost) {
      return 'Down payment cannot exceed the purchase cost of ₹${purchaseCost.toStringAsFixed(0)}.';
    }
    return null;
  }

  static String? interestRate(
    String? value, {
    double min = 0,
    double max = 60,
    String label = 'Interest rate',
  }) {
    if (value == null || value.trim().isEmpty) {
      return '$label is required.';
    }
    final parsed = parseFiniteAmount(value);
    if (parsed == null) {
      return 'Enter a valid $label percentage (for example, 9.2).';
    }
    if (parsed < min || parsed > max) {
      return '$label must be between ${min.toStringAsFixed(0)}% and ${max.toStringAsFixed(0)}%.';
    }
    return null;
  }

  static String? tenureMonths(String? value, {int max = 600}) {
    if (value == null || value.trim().isEmpty) return 'Tenure is required.';
    final parsed = int.tryParse(value.trim());
    if (parsed == null || parsed < 1 || parsed > max) {
      return 'Enter a repayment period between 1 and $max months.';
    }
    return null;
  }

  static String? isoDate(String? value, {String label = 'Date'}) {
    if (value == null || value.trim().isEmpty) return '$label is required.';
    final clean = value.trim();
    if (!_isoDateRegex.hasMatch(clean)) {
      return 'Enter $label as YYYY-MM-DD (for example, 2026-12-31).';
    }
    final dt = DateTime.tryParse(clean);
    if (dt == null) return 'Enter a valid calendar date.';
    final roundTrip =
        '${dt.year.toString().padLeft(4, '0')}-${dt.month.toString().padLeft(2, '0')}-${dt.day.toString().padLeft(2, '0')}';
    if (roundTrip != clean) return 'Enter a valid calendar date.';
    return null;
  }
}
