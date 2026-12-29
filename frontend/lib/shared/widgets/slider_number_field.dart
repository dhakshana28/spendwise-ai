import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../core/content/financial_glossary.dart';
import '../../core/validators/validators.dart';

/// Two-way synchronized interactive slider + editable numerical text field.
///
/// Key UX guarantees:
/// - Dragging the slider updates the exact text field value immediately.
/// - Typing an exact value updates the slider position immediately.
/// - Values beyond the initial slider [max] are NEVER destructively clamped:
///   the slider's visual range adapts upward cleanly so precise large amounts remain editable.
/// - Accessible in light & dark mode, and safe on narrow 320dp/360dp viewports.
class SliderNumberField extends StatelessWidget {
  const SliderNumberField({
    super.key,
    required this.label,
    required this.controller,
    required this.min,
    required this.max,
    required this.onChanged,
    this.divisions,
    this.step,
    this.prefixText,
    this.suffixText,
    this.helperText,
    this.infoTermKey,
    this.decimals = 0,
    this.signed = false,
  });

  final String label;
  final TextEditingController controller;
  final double min;
  final double max;
  final int? divisions;
  final double? step;
  final String? prefixText;
  final String? suffixText;
  final String? helperText;
  final String? infoTermKey;
  final int decimals;
  final bool signed;
  final ValueChanged<double> onChanged;

  double _currentValue() {
    final parsed = AppValidators.parseFiniteAmount(controller.text);
    if (parsed == null) return min;
    return parsed;
  }

  String _format(double v) {
    if (decimals == 0) return v.round().toString();
    return v.toStringAsFixed(decimals);
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final rawVal = _currentValue();
    // Adaptive upper bound so manually entered larger amounts never break Slider assertions.
    final effectiveMin = math.min(min, rawVal);
    final effectiveMax = math.max(max, rawVal > max ? rawVal : max);
    final safeSpan = (effectiveMax - effectiveMin).abs() < 0.0001
        ? 1.0
        : (effectiveMax - effectiveMin);
    final clamped = rawVal.clamp(effectiveMin, effectiveMin + safeSpan);

    int? effectiveDivs = divisions;
    if (effectiveDivs == null && step != null && step! > 0) {
      final calc = (safeSpan / step!).round();
      if (calc >= 1 && calc <= 400) effectiveDivs = calc;
    }

    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  label,
                  style: const TextStyle(
                    fontSize: 12.8,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
              if (infoTermKey != null)
                FinancialInfoButton(termKey: infoTermKey!, size: 17),
            ],
          ),
          const SizedBox(height: 4),
          Row(
            children: [
              Expanded(
                flex: 3,
                child: SliderTheme(
                  data: SliderTheme.of(context).copyWith(
                    trackHeight: 4,
                    thumbShape: const RoundSliderThumbShape(
                      enabledThumbRadius: 8,
                    ),
                    overlayShape: const RoundSliderOverlayShape(
                      overlayRadius: 16,
                    ),
                  ),
                  child: Slider(
                    value: clamped,
                    min: effectiveMin,
                    max: effectiveMin + safeSpan,
                    divisions: effectiveDivs,
                    onChanged: (v) {
                      final snapped = step != null && step! > 0
                          ? ((v / step!).round() * step!).clamp(
                              effectiveMin,
                              effectiveMin + safeSpan,
                            )
                          : v;
                      final formatted = _format(snapped);
                      controller.value = TextEditingValue(
                        text: formatted,
                        selection: TextSelection.collapsed(
                          offset: formatted.length,
                        ),
                      );
                      onChanged(snapped);
                    },
                  ),
                ),
              ),
              const SizedBox(width: 8),
              SizedBox(
                width: 118,
                child: TextField(
                  controller: controller,
                  keyboardType: TextInputType.numberWithOptions(
                    decimal: decimals > 0,
                    signed: signed,
                  ),
                  textAlign: TextAlign.end,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                  decoration: InputDecoration(
                    isDense: true,
                    contentPadding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 10,
                    ),
                    prefixText: prefixText,
                    suffixText: suffixText,
                  ),
                  onChanged: (txt) {
                    final parsed = AppValidators.parseFiniteAmount(txt);
                    if (parsed != null) onChanged(parsed);
                  },
                ),
              ),
            ],
          ),
          if (helperText != null)
            Text(
              helperText!,
              style: TextStyle(fontSize: 11, color: scheme.onSurfaceVariant),
            ),
        ],
      ),
    );
  }
}
