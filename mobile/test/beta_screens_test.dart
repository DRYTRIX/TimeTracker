import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timetracker_mobile/core/constants/demo_server.dart';
import 'package:timetracker_mobile/core/theme/app_theme.dart';
import 'package:timetracker_mobile/presentation/providers/timer_provider.dart';
import 'package:timetracker_mobile/presentation/screens/login_screen.dart';
import 'package:timetracker_mobile/presentation/widgets/app_logo.dart';
import 'package:timetracker_mobile/utils/money_format.dart';

void main() {
  group('sign-in screen', () {
    Future<void> open(WidgetTester tester, {Size size = const Size(411, 900)}) async {
      SharedPreferences.setMockInitialValues({});
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ProviderScope(child: MaterialApp(theme: AppTheme.lightTheme, home: const LoginScreen())),
      );
      await tester.pump();
    }

    testWidgets('logo keeps its square shape', (tester) async {
      await open(tester);
      expect(tester.getSize(find.byType(AppLogo)), const Size(72, 72));
    });

    testWidgets('offers the demo, over https', (tester) async {
      await open(tester);
      expect(find.text('Try the demo'), findsOneWidget);
      expect(DemoServer.url, startsWith('https://'));
    });

    testWidgets('token sign-in opens on request', (tester) async {
      await open(tester);
      expect(find.text('Connect with token'), findsNothing);
      await tester.tap(find.text('Use an API token instead'));
      await tester.pump();
      expect(find.text('Connect with token'), findsOneWidget);
    });

    testWidgets('fits a small phone with large text', (tester) async {
      tester.platformDispatcher.textScaleFactorTestValue = 1.6;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await open(tester, size: const Size(320, 568));
      expect(tester.takeException(), isNull);
    });
  });

  test('app bar and dialog titles have a size of their own', () {
    for (final theme in [AppTheme.lightTheme, AppTheme.darkTheme]) {
      expect(theme.appBarTheme.titleTextStyle?.fontSize, greaterThanOrEqualTo(20));
      expect(theme.dialogTheme.titleTextStyle?.fontSize, greaterThanOrEqualTo(20));
      expect(theme.textTheme.bodyMedium?.fontFamily, 'Inter');
    }
  });

  testWidgets('timer polling stops when the user signs out', (tester) async {
    final container = ProviderContainer();
    container.read(timerProvider);
    container.dispose();
    await tester.pump(const Duration(seconds: 10));
    expect(tester.takeException(), isNull);
  });

  test('money', () {
    expect(formatMoney(2450.0, 'EUR'), 'EUR 2,450.00');
    expect(formatMoney('18.4'), '18.40');
    expect(formatMoney(null, 'EUR'), '-');
  });
}
