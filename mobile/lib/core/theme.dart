import 'package:material_ui/material_ui.dart';

/// TradeMind AI — Institutional Dark Trading Terminal Design System.
class AppColors {
  AppColors._();

  // Backgrounds & surfaces (Black & deep dark navy)
  static const Color bg = Color(0xFF060A13);
  static const Color bgSecondary = Color(0xFF0B1120);
  static const Color surface = Color(0xFF0F172A);
  static const Color card = Color(0xFF131D33);
  static const Color cardElevated = Color(0xFF1A2642);
  static const Color border = Color(0xFF233252);
  static const Color borderSubtle = Color(0xFF1B2741);

  // Financial semantics
  static const Color bull = Color(0xFF00D68F); // Emerald green
  static const Color bullDim = Color(0x2600D68F);
  static const Color bear = Color(0xFFFF4D6A); // Precision crimson
  static const Color bearDim = Color(0x26FF4D6A);
  static const Color neutral = Color(0xFFF59E0B); // Amber
  static const Color neutralDim = Color(0x26F59E0B);

  // AI accents (Blue & Purple)
  static const Color aiBlue = Color(0xFF3B82F6);
  static const Color aiPurple = Color(0xFF8B5CF6);
  static const Color aiCyan = Color(0xFF06B6D4);
  static const Color aiDim = Color(0x263B82F6);

  // Text hierarchy
  static const Color textPrimary = Color(0xFFF1F5F9);
  static const Color textSecondary = Color(0xFF94A3B8);
  static const Color textMuted = Color(0xFF64748B);

  static const LinearGradient aiGradient = LinearGradient(
    colors: [aiBlue, aiPurple],
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
  );

  static const LinearGradient cardGradient = LinearGradient(
    colors: [Color(0xFF131D33), Color(0xFF0F172A)],
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
  );

  static Color trendColor(String? trend) {
    final t = (trend ?? '').toUpperCase();
    if (t.contains('BULL') || t == 'BUY' || t == 'UP' || t == 'POSITIVE') {
      return bull;
    }
    if (t.contains('BEAR') || t == 'SELL' || t == 'DOWN' || t == 'NEGATIVE') {
      return bear;
    }
    return neutral;
  }

  static Color riskColor(String? level) {
    switch ((level ?? '').toUpperCase()) {
      case 'LOW':
        return bull;
      case 'MEDIUM':
        return neutral;
      case 'HIGH':
        return const Color(0xFFFF7849);
      case 'EXTREME':
        return bear;
      default:
        return textSecondary;
    }
  }
}

ThemeData buildTradeMindTheme({Color accent = AppColors.aiBlue}) {
  final scheme = ColorScheme.dark(
    primary: accent,
    secondary: AppColors.aiPurple,
    surface: AppColors.surface,
    error: AppColors.bear,
    onPrimary: Colors.white,
    onSecondary: Colors.white,
    onSurface: AppColors.textPrimary,
    onError: Colors.white,
  );

  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.dark,
    colorScheme: scheme,
    scaffoldBackgroundColor: AppColors.bg,
    canvasColor: AppColors.bg,
    cardColor: AppColors.card,
    dividerColor: AppColors.borderSubtle,
    fontFamily: 'Roboto',
    appBarTheme: const AppBarTheme(
      backgroundColor: AppColors.bg,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      titleTextStyle: TextStyle(
        color: AppColors.textPrimary,
        fontSize: 19,
        fontWeight: FontWeight.w700,
        letterSpacing: -0.3,
      ),
      iconTheme: IconThemeData(color: AppColors.textPrimary),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: AppColors.bgSecondary,
      indicatorColor: accent.withValues(alpha: 0.18),
      surfaceTintColor: Colors.transparent,
      labelTextStyle: WidgetStateProperty.resolveWith((states) {
        final selected = states.contains(WidgetState.selected);
        return TextStyle(
          fontSize: 11,
          fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
          color: selected ? accent : AppColors.textMuted,
        );
      }),
      iconTheme: WidgetStateProperty.resolveWith((states) {
        final selected = states.contains(WidgetState.selected);
        return IconThemeData(
          size: 22,
          color: selected ? accent : AppColors.textMuted,
        );
      }),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: AppColors.surface,
      hintStyle: const TextStyle(color: AppColors.textMuted, fontSize: 14),
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: AppColors.border),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: AppColors.border),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: accent, width: 1.4),
      ),
    ),
    snackBarTheme: SnackBarThemeData(
      backgroundColor: AppColors.cardElevated,
      contentTextStyle: const TextStyle(color: AppColors.textPrimary),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      behavior: SnackBarBehavior.floating,
    ),
  );
}
