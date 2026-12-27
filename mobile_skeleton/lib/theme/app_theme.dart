import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../widgets/editorial_motion.dart';

/// Safir Klinik Hassasiyet (MedTech Pro) renk sistemi:
/// Soğuk cerrahi beyaz zemin (#F3F6FA), derin safir-lacivert komuta başlıkları (#0B1F3A -> #16456E),
/// elektrik buz mavisi telemetri vurgusu (#0284C7 / #38BDF8) ve saf beyaz yükseltilmiş klinik kartlar.
abstract final class AppColors {
  static const Color canvas = Color(0xFFF3F6FA);
  static const Color surface = Color(0xFFFFFFFF);
  static const Color surfaceMuted = Color(0xFFE9EFF6);
  static const Color surfaceSubtle = Color(0xFFF8FAFC);

  static const Color ink = Color(0xFF0B192C);
  static const Color inkSecondary = Color(0xFF334863);
  static const Color inkMuted = Color(0xFF556982); // >= 5.4:1 AA on #F3F6FA

  static const Color border = Color(0xFFDCE4EE);
  static const Color borderStrong = Color(0xFFC0CEE0);

  static const Color sapphireDeep = Color(0xFF0B1F3A);
  static const Color sapphireMid = Color(0xFF13335C);
  static const Color forestDeep = Color(0xFF0B1F3A);
  static const Color forestMid = Color(0xFF13335C);
  static const Color primary = Color(0xFF0B1F3A);
  static const Color primarySoft = Color(0xFFE5F0FA);
  static const Color primaryInk = Color(0xFF08172C);

  static const Color sky = Color(0xFF0284C7);
  static const Color skyGlow = Color(0xFF38BDF8);
  static const Color skySoft = Color(0xFFE0F2FE);

  static const Color teal = Color(0xFF0284C7);
  static const Color tealSoft = Color(0xFFE0F2FE);

  static const Color emerald = Color(0xFF059669);
  static const Color emeraldSoft = Color(0xFFE6F7F0);

  static const Color amber = Color(0xFFD97706);
  static const Color amberGlow = Color(0xFF38BDF8);
  static const Color amberSoft = Color(0xFFFFFBEB);
  static const Color amberBorder = Color(0xFFFDE68A);

  static const Color rose = Color(0xFFDC2626);
  static const Color roseSoft = Color(0xFFFEF2F2);

  /// Derin safir-lacivert komuta yüzeyleri için üstten alta kesintisiz mimari gradyan.
  static const LinearGradient focalSurfaceGradient = LinearGradient(
    begin: Alignment.topCenter,
    end: Alignment.bottomCenter,
    stops: [0.0, 0.52, 1.0],
    colors: [Color(0xFF0B1F3A), Color(0xFF112F54), Color(0xFF174973)],
  );
}

abstract final class AppShadows {
  /// Yükseltilmiş saf beyaz klinik enstrüman kartları için kontrollü safir derinlik.
  static List<BoxShadow> get card => [
    BoxShadow(
      color: AppColors.sapphireDeep.withValues(alpha: 0.055),
      blurRadius: 18,
      offset: const Offset(0, 6),
    ),
    BoxShadow(
      color: AppColors.sapphireDeep.withValues(alpha: 0.025),
      blurRadius: 4,
      offset: const Offset(0, 1),
    ),
  ];

  /// Yüzer alt çubuk ve odak eylem kartı için belirgin katman derinliği.
  static List<BoxShadow> get floating => [
    BoxShadow(
      color: AppColors.sapphireDeep.withValues(alpha: 0.11),
      blurRadius: 26,
      offset: const Offset(0, 10),
    ),
    BoxShadow(
      color: AppColors.sapphireDeep.withValues(alpha: 0.04),
      blurRadius: 6,
      offset: const Offset(0, 2),
    ),
  ];

  static List<BoxShadow> get media => [
    BoxShadow(
      color: AppColors.sapphireDeep.withValues(alpha: 0.16),
      blurRadius: 22,
      offset: const Offset(0, 10),
    ),
  ];
}

abstract final class AppTheme {
  static const String fontFamily = 'PlusJakartaSans';
  static const String displayFont = 'PlusJakartaSans';

  static TextStyle display({
    double fontSize = 24,
    Color color = AppColors.ink,
    FontWeight fontWeight = FontWeight.w700,
    double height = 1.18,
    double letterSpacing = -0.45,
  }) => TextStyle(
    fontFamily: displayFont,
    fontSize: fontSize,
    fontWeight: fontWeight == FontWeight.w600 ? FontWeight.w700 : fontWeight,
    color: color,
    height: height,
    letterSpacing: letterSpacing,
  );

  static const TextStyle tabularMono = TextStyle(
    fontFamily: fontFamily,
    fontFeatures: [FontFeature.tabularFigures()],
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
      onPrimary: const Color(0xFFF8FBFA),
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
      pageTransitionsTheme: const PageTransitionsTheme(
        builders: {
          TargetPlatform.android: EditorialPageTransitionsBuilder(),
          TargetPlatform.iOS: EditorialPageTransitionsBuilder(),
          TargetPlatform.windows: EditorialPageTransitionsBuilder(),
          TargetPlatform.macOS: EditorialPageTransitionsBuilder(),
          TargetPlatform.linux: EditorialPageTransitionsBuilder(),
        },
      ),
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
        iconTheme: IconThemeData(color: AppColors.ink, size: 22),
        actionsIconTheme: IconThemeData(color: AppColors.inkSecondary, size: 21),
        titleTextStyle: TextStyle(
          fontFamily: fontFamily,
          color: AppColors.ink,
          fontSize: 17,
          fontWeight: FontWeight.w700,
          letterSpacing: -0.35,
        ),
      ),
      cardTheme: CardThemeData(
        color: AppColors.surface,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: const BorderSide(color: AppColors.border),
        ),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: AppColors.surface,
        surfaceTintColor: Colors.transparent,
        elevation: 6,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: const BorderSide(color: AppColors.border),
        ),
      ),
      dividerTheme: const DividerThemeData(
        color: AppColors.border,
        thickness: 0.8,
        space: 1,
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          backgroundColor: AppColors.forestDeep,
          foregroundColor: const Color(0xFFF8FBFA),
          minimumSize: const Size(0, 48),
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 13.5),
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
          foregroundColor: const Color(0xFFF8FBFA),
          minimumSize: const Size(0, 48),
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 13.5),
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
          minimumSize: const Size(0, 48),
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
          minimumSize: const Size(48, 44),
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
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: AppColors.borderStrong),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: const BorderSide(color: AppColors.primary, width: 1.5),
        ),
        labelStyle: const TextStyle(fontSize: 13, color: AppColors.inkSecondary),
        hintStyle: const TextStyle(fontSize: 13, color: AppColors.inkMuted),
      ),
      chipTheme: ChipThemeData(
        backgroundColor: AppColors.surfaceSubtle,
        selectedColor: AppColors.primarySoft,
        side: const BorderSide(color: AppColors.border),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(10),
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
              return const Color(0xFFF8FBFA);
            }
            return AppColors.inkSecondary;
          }),
          side: WidgetStateProperty.all(
            const BorderSide(color: AppColors.borderStrong),
          ),
          shape: WidgetStateProperty.all(
            RoundedRectangleBorder(borderRadius: BorderRadius.circular(11)),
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
        backgroundColor: AppColors.ink,
        contentTextStyle: const TextStyle(
          fontFamily: fontFamily,
          color: Color(0xFFF8FBFA),
          fontSize: 13,
          fontWeight: FontWeight.w500,
        ),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
        ),
      ),
    );
  }
}
