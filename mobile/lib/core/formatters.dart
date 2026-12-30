import 'package:intl/intl.dart';

class Fmt {
  Fmt._();

  static String currencySymbol(String? currency) {
    switch ((currency ?? 'USD').toUpperCase()) {
      case 'INR':
        return '₹';
      case 'JPY':
        return '¥';
      case 'EUR':
        return '€';
      case 'GBP':
        return '£';
      default:
        return r'$';
    }
  }

  static String price(num? value, {String? currency}) {
    if (value == null) return '—';
    final prefix = currency == null ? '' : currencySymbol(currency);
    final absV = value.abs();
    if (absV >= 1000) {
      return '$prefix${NumberFormat('#,##0.00').format(value)}';
    } else if (absV >= 1) {
      return '$prefix${NumberFormat('0.00##').format(value)}';
    }
    return '$prefix${value.toStringAsFixed(5)}';
  }

  static String pct(num? value, {bool showSign = true}) {
    if (value == null) return '—';
    final sign = showSign && value > 0 ? '+' : '';
    return '$sign${value.toStringAsFixed(2)}%';
  }

  static String compactVol(num? value) {
    if (value == null || value == 0) return '—';
    return NumberFormat.compact().format(value);
  }

  static String shortTime(String? iso) {
    if (iso == null || iso.isEmpty) return '';
    try {
      final dt = DateTime.parse(iso).toLocal();
      return DateFormat('HH:mm').format(dt);
    } catch (_) {
      return '';
    }
  }

  static String dateTime(String? iso) {
    if (iso == null || iso.isEmpty) return '—';
    try {
      final dt = DateTime.parse(iso).toLocal();
      return DateFormat('dd MMM, HH:mm').format(dt);
    } catch (_) {
      return iso;
    }
  }

  static String numStr(num? v, {int digits = 2}) {
    if (v == null) return '—';
    return v.toStringAsFixed(digits);
  }
}
