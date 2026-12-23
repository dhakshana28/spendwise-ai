/// Reusable frontend form validators matching backend Pydantic constraints.
class AppValidators {
  AppValidators._();

  static final RegExp _emailRegex = RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$');

  static String? requiredField(String? value, {String label = 'This field'}) {
    if (value == null || value.trim().isEmpty) {
      return '$label is required';
    }
    return null;
  }

  static String? email(String? value) {
    if (value == null || value.trim().isEmpty) {
      return 'Email address is required';
    }
    if (!_emailRegex.hasMatch(value.trim())) {
      return 'Enter a valid email address';
    }
    return null;
  }

  static String? strongPassword(String? value) {
    if (value == null || value.isEmpty) return 'Password is required';
    if (value.length < 8) return 'Password must be at least 8 characters';
    if (!RegExp(r'[A-Z]').hasMatch(value)) {
      return 'Include at least one uppercase letter';
    }
    if (!RegExp(r'[a-z]').hasMatch(value)) {
      return 'Include at least one lowercase letter';
    }
    if (!RegExp(r'[0-9]').hasMatch(value)) return 'Include at least one number';
    return null;
  }

  static String? positiveAmount(String? value, {String label = 'Amount'}) {
    if (value == null || value.trim().isEmpty) return '$label is required';
    final parsed = double.tryParse(value.trim().replaceAll(',', ''));
    if (parsed == null || !parsed.isFinite) return 'Enter a valid number';
    if (parsed <= 0) return '$label must be greater than zero';
    return null;
  }

  static String? nonNegativeAmount(String? value, {String label = 'Value'}) {
    if (value == null || value.trim().isEmpty) return '$label is required';
    final parsed = double.tryParse(value.trim().replaceAll(',', ''));
    if (parsed == null || !parsed.isFinite) return 'Enter a valid number';
    if (parsed < 0) return '$label cannot be negative';
    return null;
  }

  static String? interestRate(String? value) {
    if (value == null || value.trim().isEmpty) {
      return 'Interest rate is required';
    }
    final parsed = double.tryParse(value.trim());
    if (parsed == null || !parsed.isFinite) return 'Enter a valid rate';
    if (parsed < 0 || parsed > 60) return 'Rate must be between 0% and 60%';
    return null;
  }

  static String? tenureMonths(String? value) {
    if (value == null || value.trim().isEmpty) return 'Tenure is required';
    final parsed = int.tryParse(value.trim());
    if (parsed == null || parsed < 1 || parsed > 600) {
      return 'Tenure must be between 1 and 600 months';
    }
    return null;
  }
}
