import 'package:flutter/material.dart';
import 'package:timetracker_mobile/core/theme/app_theme.dart';

/// The app icon as a tile, for the splash and sign-in screens.
class AppLogo extends StatelessWidget {
  const AppLogo({super.key, this.size = 72});

  final double size;

  @override
  Widget build(BuildContext context) {
    return SizedBox.square(
      dimension: size,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: AppColors.primary,
          borderRadius: BorderRadius.circular(size * 0.23),
        ),
        child: Image.asset(
          'assets/icon/app_icon_foreground.png',
          fit: BoxFit.contain,
          semanticLabel: 'TimeTracker logo',
        ),
      ),
    );
  }
}
