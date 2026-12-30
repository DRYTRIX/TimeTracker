import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'app_tokens.dart';

/// TimeTracker brand colors aligned with the webapp (input.css / tailwind.config.js).
class AppColors {
  // Primary & secondary (webapp)
  static const Color primary = Color(0xFF1B4D89);
  static const Color primaryLight = Color(0xFF7EABD9); // primary on dark backgrounds
  static const Color onPrimaryLight = Color(0xFF0A1829);
  static const Color secondary = Color(0xFF2DD4BF);
  static const Color secondaryDark = Color(0xFF0F766E);

  // Light mode (webapp)
  static const Color bgLight = Color(0xFFF8FAFC);
  static const Color bgLightSecondary = Color(0xFFFFFFFF);
  static const Color textLight = Color(0xFF0F172A);
  static const Color textLightSecondary = Color(0xFF64748B);
  static const Color textLightMuted = Color(0xFF64748B);
  static const Color borderLight = Color(0xFFE2E8F0);

  // Dark mode (webapp)
  static const Color bgDark = Color(0xFF0B1220);
  static const Color bgDarkSecondary = Color(0xFF0F172A);
  static const Color textDark = Color(0xFFE2E8F0);
  static const Color textDarkSecondary = Color(0xFF94A3B8);
  static const Color textDarkMuted = Color(0xFF94A3B8);
  static const Color borderDark = Color(0xFF334155);

  // Status (webapp)
  static const Color success = Color(0xFF10B981);
  static const Color warning = Color(0xFFF59E0B);
  static const Color error = Color(0xFFEF4444);
  static const Color info = Color(0xFF3B82F6);

  // Running timer (webapp --brand-live), lighter on dark backgrounds
  static const Color live = Color(0xFFC2410C);
  static const Color liveOnDark = Color(0xFFFB923C);

  // Input and button outlines: borderLight is too faint for a control
  static const Color controlLight = Color(0xFFCBD5E1);
  static const Color controlDark = Color(0xFF475569);
}

extension LiveColor on ColorScheme {
  /// Copper accent of a running timer, as in the webapp.
  Color get live =>
      brightness == Brightness.dark ? AppColors.liveOnDark : AppColors.live;
}

class AppTheme {
  /// Body text: Inter. Headings: IBM Plex Sans. The same pair as the webapp.
  static const String bodyFont = 'Inter';
  static const String displayFont = 'IBM Plex Sans';

  /// Digits of equal width, so running times don't jump around.
  static const List<FontFeature> tabularFigures = [FontFeature.tabularFigures()];

  static TextTheme _textTheme({
    required Brightness brightness,
    required ColorScheme colorScheme,
  }) {
    // englishLike holds the sizes; without it they are missing wherever a style
    // is used outside a Theme (app bar, dialogs, navigation labels).
    final base = Typography.material2021()
        .englishLike
        .merge(ThemeData(
          brightness: brightness,
          useMaterial3: true,
          fontFamily: bodyFont,
        ).textTheme)
        .apply(
          bodyColor: colorScheme.onSurface,
          displayColor: colorScheme.onSurface,
        );
    TextStyle? heading(TextStyle? style, [FontWeight weight = FontWeight.w600]) =>
        style?.copyWith(fontFamily: displayFont, fontWeight: weight, letterSpacing: -0.2);
    TextStyle? body(TextStyle? style, [FontWeight? weight]) =>
        style?.copyWith(fontWeight: weight, letterSpacing: 0);
    return base.copyWith(
      displayLarge: heading(base.displayLarge),
      displayMedium: heading(base.displayMedium),
      displaySmall: heading(base.displaySmall),
      headlineLarge: heading(base.headlineLarge, FontWeight.w700),
      headlineMedium: heading(base.headlineMedium, FontWeight.w700),
      headlineSmall: heading(base.headlineSmall),
      titleLarge: heading(base.titleLarge),
      titleMedium: body(base.titleMedium, FontWeight.w600),
      titleSmall: body(base.titleSmall, FontWeight.w600),
      bodyLarge: body(base.bodyLarge),
      bodyMedium: body(base.bodyMedium),
      bodySmall: body(base.bodySmall),
      labelLarge: body(base.labelLarge, FontWeight.w600),
      labelMedium: body(base.labelMedium, FontWeight.w600),
      labelSmall: body(base.labelSmall, FontWeight.w600),
    );
  }

  /// Light color scheme matching the webapp (brand-colors.css, tailwind).
  static ColorScheme get _lightColorScheme => ColorScheme.light(
        primary: AppColors.primary,
        onPrimary: Colors.white,
        primaryContainer: const Color(0xFFDCE7F3),
        onPrimaryContainer: AppColors.primary,
        secondary: AppColors.secondary,
        onSecondary: AppColors.textLight,
        secondaryContainer: const Color(0xFFDCE7F3),
        onSecondaryContainer: AppColors.primary,
        tertiary: AppColors.secondaryDark,
        onTertiary: Colors.white,
        tertiaryContainer: AppColors.secondaryDark.withValues(alpha: 0.25),
        onTertiaryContainer: AppColors.textLight,
        error: AppColors.error,
        onError: Colors.white,
        errorContainer: AppColors.error.withValues(alpha: 0.15),
        onErrorContainer: AppColors.error,
        surface: AppColors.bgLight,
        onSurface: AppColors.textLight,
        onSurfaceVariant: AppColors.textLightMuted,
        outline: AppColors.controlLight,
        outlineVariant: AppColors.borderLight,
        surfaceContainerHighest: AppColors.bgLightSecondary,
        surfaceContainerLowest: AppColors.bgLightSecondary,
      );

  /// Dark color scheme matching the webapp dark mode.
  static ColorScheme get _darkColorScheme => ColorScheme.dark(
        primary: AppColors.primaryLight,
        onPrimary: AppColors.onPrimaryLight,
        primaryContainer: const Color(0xFF1E3A5C),
        onPrimaryContainer: AppColors.textDark,
        secondary: AppColors.secondary,
        onSecondary: AppColors.textLight,
        secondaryContainer: const Color(0xFF1E3A5C),
        onSecondaryContainer: AppColors.primaryLight,
        tertiary: AppColors.secondaryDark,
        onTertiary: Colors.white,
        tertiaryContainer: AppColors.secondaryDark.withValues(alpha: 0.3),
        onTertiaryContainer: AppColors.textDark,
        error: AppColors.error,
        onError: Colors.white,
        errorContainer: AppColors.error.withValues(alpha: 0.25),
        onErrorContainer: const Color(0xFFFCA5A5),
        surface: AppColors.bgDark,
        onSurface: AppColors.textDark,
        onSurfaceVariant: AppColors.textDarkSecondary,
        outline: AppColors.controlDark,
        outlineVariant: AppColors.borderDark,
        surfaceContainerHighest: AppColors.bgDarkSecondary,
        surfaceContainerLowest: AppColors.bgDarkSecondary,
      );

  static ThemeData get lightTheme => _theme(_lightColorScheme, AppColors.bgLightSecondary);

  static ThemeData get darkTheme => _theme(_darkColorScheme, AppColors.bgDarkSecondary);

  /// Transparent system bars with icons that stay readable (edge to edge).
  static SystemUiOverlayStyle overlayStyle(Brightness brightness) {
    final icons = brightness == Brightness.dark ? Brightness.light : Brightness.dark;
    return SystemUiOverlayStyle(
      statusBarColor: Colors.transparent,
      statusBarIconBrightness: icons,
      statusBarBrightness: brightness,
      systemNavigationBarColor: Colors.transparent,
      systemNavigationBarDividerColor: Colors.transparent,
      systemNavigationBarIconBrightness: icons,
      systemNavigationBarContrastEnforced: false,
    );
  }

  static ThemeData _theme(ColorScheme colors, Color card) {
    final text = _textTheme(brightness: colors.brightness, colorScheme: colors);
    final hairline = BorderSide(color: colors.outlineVariant);
    const buttonShape = RoundedRectangleBorder(borderRadius: AppRadii.brSm);
    const buttonPadding = EdgeInsets.symmetric(horizontal: 20, vertical: 12);
    const buttonSize = Size(64, 48);

    OutlineInputBorder field(Color color, [double width = 1]) => OutlineInputBorder(
          borderRadius: AppRadii.brSm,
          borderSide: BorderSide(color: color, width: width),
        );

    return ThemeData(
      useMaterial3: true,
      colorScheme: colors,
      fontFamily: bodyFont,
      textTheme: text,
      scaffoldBackgroundColor: colors.surface,
      appBarTheme: AppBarTheme(
        centerTitle: false,
        elevation: 0,
        scrolledUnderElevation: 0,
        backgroundColor: colors.surface,
        foregroundColor: colors.onSurface,
        titleTextStyle: text.titleLarge,
        systemOverlayStyle: overlayStyle(colors.brightness),
      ),
      cardTheme: CardThemeData(
        elevation: 0,
        margin: EdgeInsets.zero,
        color: card,
        clipBehavior: Clip.antiAlias,
        shape: RoundedRectangleBorder(borderRadius: AppRadii.brMd, side: hairline),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: buttonSize,
          padding: buttonPadding,
          shape: buttonShape,
          textStyle: text.labelLarge,
        ),
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          elevation: 0,
          backgroundColor: colors.primary,
          foregroundColor: colors.onPrimary,
          minimumSize: buttonSize,
          padding: buttonPadding,
          shape: buttonShape,
          textStyle: text.labelLarge,
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          minimumSize: buttonSize,
          padding: buttonPadding,
          shape: buttonShape,
          side: BorderSide(color: colors.outline),
          textStyle: text.labelLarge,
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(shape: buttonShape, textStyle: text.labelLarge),
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        backgroundColor: colors.primary,
        foregroundColor: colors.onPrimary,
        elevation: 2,
        shape: const RoundedRectangleBorder(borderRadius: AppRadii.brLg),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: card,
        surfaceTintColor: Colors.transparent,
        elevation: 0,
        height: 68,
        indicatorColor: colors.primaryContainer,
        iconTheme: WidgetStateProperty.resolveWith(
          (states) => IconThemeData(
            color: states.contains(WidgetState.selected) ? colors.primary : colors.onSurfaceVariant,
          ),
        ),
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => text.labelMedium?.copyWith(
            color: states.contains(WidgetState.selected) ? colors.primary : colors.onSurfaceVariant,
          ),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: card,
        border: field(colors.outline),
        enabledBorder: field(colors.outline),
        focusedBorder: field(colors.primary, 2),
        errorBorder: field(colors.error),
        focusedErrorBorder: field(colors.error, 2),
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        helperMaxLines: 3,
        errorMaxLines: 3,
      ),
      searchBarTheme: SearchBarThemeData(
        elevation: const WidgetStatePropertyAll(0),
        backgroundColor: WidgetStatePropertyAll(card),
        surfaceTintColor: const WidgetStatePropertyAll(Colors.transparent),
        side: WidgetStatePropertyAll(BorderSide(color: colors.outline)),
        shape: const WidgetStatePropertyAll(
          RoundedRectangleBorder(borderRadius: AppRadii.brSm),
        ),
        constraints: const BoxConstraints(minHeight: 48),
        textStyle: WidgetStatePropertyAll(text.bodyLarge),
        hintStyle: WidgetStatePropertyAll(
          text.bodyLarge?.copyWith(color: colors.onSurfaceVariant),
        ),
      ),
      dividerTheme: DividerThemeData(thickness: 1, space: 1, color: colors.outlineVariant),
      chipTheme: ChipThemeData(
        shape: const RoundedRectangleBorder(borderRadius: AppRadii.brLg),
        side: hairline,
        backgroundColor: colors.surface,
        labelStyle: text.labelMedium?.copyWith(color: colors.onSurface),
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        shape: buttonShape,
        contentTextStyle: text.bodyMedium?.copyWith(color: colors.onInverseSurface),
      ),
      dialogTheme: DialogThemeData(
        backgroundColor: card,
        surfaceTintColor: Colors.transparent,
        shape: const RoundedRectangleBorder(borderRadius: AppRadii.brLg),
        titleTextStyle: text.titleLarge,
      ),
      bottomSheetTheme: BottomSheetThemeData(
        showDragHandle: true,
        backgroundColor: card,
        modalBackgroundColor: card,
        surfaceTintColor: Colors.transparent,
        shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(AppRadii.xl)),
        ),
      ),
      popupMenuTheme: PopupMenuThemeData(
        color: card,
        surfaceTintColor: Colors.transparent,
        textStyle: text.bodyMedium,
      ),
      listTileTheme: ListTileThemeData(
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
        minLeadingWidth: 32,
        iconColor: colors.onSurfaceVariant,
        titleTextStyle: text.bodyLarge?.copyWith(fontWeight: FontWeight.w500),
        subtitleTextStyle: text.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
      ),
    );
  }
}
