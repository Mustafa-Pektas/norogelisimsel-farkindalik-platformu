import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Merkezi renk token'ları — sıcak kâğıt yüzeyi, derin botanik orman-adaçayı
/// vurgu yüzeyleri ve sıcak toprak-kehribar ikincil tonlarıyla editoryal tasarım sistemi.
abstract final class AppColors {
  static const Color canvas = Color(0xFFF5F2EB);
  static const Color surface = Color(0xFFFFFFFF);
  static const Color surfaceMuted = Color(0xFFECE7DC);
  static const Color surfaceSubtle = Color(0xFFFAF8F3);

  static const Color ink = Color(0xFF13221C);
  static const Color inkSecondary = Color(0xFF42524A);
  static const Color inkMuted = Color(0xFF6B7971);

  static const Color border = Color(0xFFE6E0D4);
  static const Color borderStrong = Color(0xFFD0C8B8);

  /// Derin botanik orman — ana eylemler, editoryal hero ve yüzer alt çubuk.
  static const Color forestDeep = Color(0xFF122B22);
  static const Color forestMid = Color(0xFF1E4939);
  static const Color primary = Color(0xFF1B4332);
  static const Color primarySoft = Color(0xFFE6F0EA);
  static const Color primaryInk = Color(0xFF122E23);

  static const Color teal = Color(0xFF215E53);
  static const Color tealSoft = Color(0xFFE8F3EF);

  static const Color emerald = Color(0xFF1D6B46);
  static const Color emeraldSoft = Color(0xFFE7F5EC);

  /// Sıcak toprak / kehribar — amblem tohumu ve ikincil yaratıcı akış vurgusu.
  static const Color amber = Color(0xFFB35C28);
  static const Color amberGlow = Color(0xFFE9A065);
  static const Color amberSoft = Color(0xFFFCF1E6);
  static const Color amberBorder = Color(0xFFEDD0B3);

  static const Color rose = Color(0xFFB53B48);
  static const Color roseSoft = Color(0xFFFDEFF0);
}

abstract final class AppShadows {
  static List<BoxShadow> get card => [
    BoxShadow(
      color: AppColors.forestDeep.withValues(alpha: 0.05),
      blurRadius: 18,
      offset: const Offset(0, 6),
    ),
    BoxShadow(
      color: AppColors.forestDeep.withValues(alpha: 0.025),
      blurRadius: 4,
      offset: const Offset(0, 1),
    ),
  ];

  static List<BoxShadow> get hero => [
    BoxShadow(
      color: AppColors.forestDeep.withValues(alpha: 0.20),
      blurRadius: 28,
      offset: const Offset(0, 12),
    ),
    BoxShadow(
      color: AppColors.forestDeep.withValues(alpha: 0.08),
      blurRadius: 8,
      offset: const Offset(0, 3),
    ),
  ];

  static List<BoxShadow> get dock => [
    BoxShadow(
      color: AppColors.forestDeep.withValues(alpha: 0.28),
      blurRadius: 26,
      offset: const Offset(0, 10),
    ),
  ];
}

abstract final class AppTheme {
  static const String fontFamily = 'PlusJakartaSans';
  static const String displayFont = 'EditorialSerif';

  static TextStyle display({
    double fontSize = 22,
    Color color = AppColors.ink,
    double height = 1.18,
    double letterSpacing = -0.35,
  }) => TextStyle(
    fontFamily: displayFont,
    fontSize: fontSize,
    fontWeight: FontWeight.w400,
    color: color,
    height: height,
    letterSpacing: letterSpacing,
  );

  static ThemeData get light {
    final colorScheme = ColorScheme.fromSeed(
      seedColor: AppColors.primary,
      primary: AppColors.primary,
      secondary: AppColors.teal,
      tertiary: AppColors.amber,
      surface: AppColors.surface,
      brightness: Brightness.light,
    ).copyWith(
      onPrimary: Colors.white,
      primaryContainer: AppColors.primarySoft,
      onPrimaryContainer: AppColors.primaryInk,
      secondaryContainer: AppColors.tealSoft,
      onSecondaryContainer: AppColors.teal,
      surfaceContainerHighest: AppColors.surfaceMuted,
      outline: AppColors.borderStrong,
      outlineVariant: AppColors.border,
    );

    return ThemeData(
      useMaterial3: true,
      colorScheme: colorScheme,
      scaffoldBackgroundColor: AppColors.canvas,
      fontFamily: fontFamily,
      appBarTheme: const AppBarTheme(
        backgroundColor: AppColors.canvas,
        foregroundColor: AppColors.ink,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
        systemOverlayStyle: SystemUiOverlayStyle(
          statusBarColor: Colors.transparent,
          statusBarIconBrightness: Brightness.dark,
          statusBarBrightness: Brightness.light,
        ),
        iconTheme: IconThemeData(color: AppColors.ink, size: 21),
        actionsIconTheme: IconThemeData(color: AppColors.ink, size: 20),
        titleTextStyle: TextStyle(
          fontFamily: displayFont,
          color: AppColors.ink,
          fontSize: 19.5,
          fontWeight: FontWeight.w400,
          letterSpacing: -0.3,
        ),
      ),
      cardTheme: CardThemeData(
        color: AppColors.surface,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: const BorderSide(color: AppColors.border),
        ),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: AppColors.surface,
        surfaceTintColor: Colors.transparent,
        elevation: 8,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(22),
          side: const BorderSide(color: AppColors.border),
        ),
      ),
      dividerTheme: const DividerThemeData(
        color: AppColors.border,
        thickness: 0.75,
        space: 1,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: AppColors.forestDeep,
          foregroundColor: const Color(0xFFFAF7F0),
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14.5),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 14,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.15,
          ),
        ),
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          elevation: 0,
          backgroundColor: AppColors.forestDeep,
          foregroundColor: const Color(0xFFFAF7F0),
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14.5),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 14,
            fontWeight: FontWeight.w700,
            letterSpacing: -0.15,
          ),
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: AppColors.ink,
          backgroundColor: AppColors.surface,
          side: const BorderSide(color: AppColors.borderStrong),
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(14),
          ),
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w600,
            letterSpacing: -0.1,
          ),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: AppColors.primary,
          textStyle: const TextStyle(
            fontFamily: fontFamily,
            fontSize: 13.5,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: AppColors.surfaceSubtle,
        contentPadding: const EdgeInsets.symmetric(horizontal: 15, vertical: 13),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.borderStrong),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.primary, width: 1.6),
        ),
        labelStyle: const TextStyle(fontSize: 13, color: AppColors.inkSecondary),
        hintStyle: const TextStyle(fontSize: 13, color: AppColors.inkMuted),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: AppColors.surfaceSubtle,
        selectedColor: AppColors.primarySoft,
        side: const BorderSide(color: AppColors.border),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(11),
        ),
        labelStyle: const TextStyle(
          fontFamily: fontFamily,
          fontSize: 12.5,
          fontWeight: FontWeight.w600,
          color: AppColors.ink,
        ),
      ),
      segmentedButtonTheme: SegmentedButtonThemeData(
        style: ButtonStyle(
          backgroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return AppColors.forestDeep;
            }
            return AppColors.surface;
          }),
          foregroundColor: WidgetStateProperty.resolveWith((states) {
            if (states.contains(WidgetState.selected)) {
              return const Color(0xFFFAF7F0);
            }
            return AppColors.inkSecondary;
          }),
          side: WidgetStateProperty.all(
            const BorderSide(color: AppColors.borderStrong),
          ),
          shape: WidgetStateProperty.all(
            RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
          ),
        ),
      ),
      expansionTileTheme: const ExpansionTileThemeData(
        shape: Border(),
        collapsedShape: Border(),
        tilePadding: EdgeInsets.symmetric(horizontal: 14, vertical: 2),
        childrenPadding: EdgeInsets.fromLTRB(14, 0, 14, 14),
        iconColor: AppColors.inkSecondary,
        collapsedIconColor: AppColors.inkMuted,
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        backgroundColor: AppColors.forestDeep,
        contentTextStyle: const TextStyle(
          fontFamily: fontFamily,
          color: Color(0xFFFAF7F0),
          fontSize: 13,
          fontWeight: FontWeight.w500,
        ),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
        ),
      ),
    );
  }
}
