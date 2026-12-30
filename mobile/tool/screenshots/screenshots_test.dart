// Renders the main screens with sample data, in light and dark.
//
// Used to review the look of the app and for the Google Play listing. It is not
// part of `flutter test`; run it by hand from `mobile/`:
//
//   flutter test --update-goldens tool/screenshots/screenshots_test.dart
//
// The images land in `tool/screenshots/out/` (not committed).
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hive/hive.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timetracker_mobile/core/services/idle_detection_service.dart';
import 'package:timetracker_mobile/core/theme/app_theme.dart';
import 'package:timetracker_mobile/data/storage/local_storage.dart';
import 'package:timetracker_mobile/presentation/screens/home_screen.dart';
import 'package:timetracker_mobile/presentation/screens/login_screen.dart';
import 'package:timetracker_mobile/presentation/screens/timer_screen.dart';

String _at(int hour, [int minute = 0, int daysAgo = 0]) {
  final n = DateTime.now();
  return DateTime(n.year, n.month, n.day - daysAgo, hour, minute).toIso8601String();
}

Map<String, dynamic> _entry(int id, int project, String name, String notes, int from, int minutes) => {
      'id': id,
      'user_id': 1,
      'project_id': project,
      'project': name,
      'start_time': _at(from),
      'end_time': _at(from + minutes ~/ 60, minutes % 60),
      'duration_seconds': minutes * 60,
      'notes': notes,
      'billable': id.isEven,
    };

bool _timerRunning = true;

Map<String, dynamic> _reply(String path) {
  const projects = [
    {'id': 1, 'name': 'Website redesign', 'client': 'Harbour Studio', 'status': 'active', 'billable': true},
    {'id': 2, 'name': 'Monthly bookkeeping', 'client': 'Oak & Pine', 'status': 'active', 'billable': true},
    {'id': 3, 'name': 'Internal', 'status': 'active', 'billable': false},
    {'id': 4, 'name': 'Mobile app launch', 'client': 'Northwind', 'status': 'active', 'billable': true},
  ];
  final replies = <String, Map<String, dynamic>>{
    '/api/v1/users/me': {
      'user': {
        'id': 1,
        'username': 'sam',
        'is_admin': true,
        'date_format': 'DD/MM/YYYY',
        'time_format': '24h',
        'timezone': 'UTC',
      },
      'enabled_modules': ['reports', 'calendar', 'kanban', 'deals', 'mileage', 'per_diem', 'issues'],
    },
    '/api/v1/timer/status': _timerRunning
        ? {
            'active': true,
            'timer': {
              'id': 9,
              'user_id': 1,
              'project_id': 1,
              'project': 'Website redesign',
              'start_time': DateTime.now().subtract(const Duration(hours: 1, minutes: 24, seconds: 7)).toIso8601String(),
              'notes': 'Homepage wireframes',
            },
          }
        : {'active': false},
    '/api/v1/projects': {'projects': projects},
    '/api/v1/clients': {
      'clients': [
        {'id': 1, 'name': 'Harbour Studio', 'email': 'hello@harbour.example'},
        {'id': 2, 'name': 'Oak & Pine', 'email': 'office@oakpine.example'},
        {'id': 3, 'name': 'Northwind', 'email': ''},
      ],
    },
    '/api/v1/time-entries': {
      'time_entries': [
        _entry(1, 1, 'Website redesign', 'Client call and notes', 9, 45),
        _entry(2, 2, 'Monthly bookkeeping', 'Matched bank statements', 10, 90),
        _entry(3, 4, 'Mobile app launch', '', 13, 130),
      ],
    },
    '/api/v1/invoices': {
      'invoices': [
        {'id': 1, 'invoice_number': 'INV-2026-041', 'client_name': 'Harbour Studio', 'status': 'sent', 'total_amount': 2450.0, 'currency_code': 'EUR'},
        {'id': 2, 'invoice_number': 'INV-2026-040', 'client_name': 'Oak & Pine', 'status': 'paid', 'total_amount': 780.5, 'currency_code': 'EUR'},
      ],
    },
    '/api/v1/expenses': {
      'expenses': [
        {'id': 1, 'title': 'Train to Ghent', 'category': 'travel', 'expense_date': '2026-12-28', 'amount': 18.4, 'currency_code': 'EUR', 'status': 'pending'},
      ],
    },
    '/api/v1/reports/summary': {
      'summary': {'total_hours': 126.5, 'billable_hours': 98.25},
    },
  };
  return replies[path] ?? (path.contains('workday') || path.contains('attendance') ? {'work_active': true, 'break_active': false} : {});
}

Future<void> _loadFonts() async {
  final manifest = jsonDecode(await rootBundle.loadString('FontManifest.json')) as List<dynamic>;
  for (final family in manifest.cast<Map<String, dynamic>>()) {
    final loader = FontLoader(family['family'] as String);
    for (final font in (family['fonts'] as List<dynamic>).cast<Map<String, dynamic>>()) {
      loader.addFont(rootBundle.load(font['asset'] as String));
    }
    await loader.load();
  }
}

void main() {
  late HttpServer server;

  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    HttpOverrides.global = null;
    final dir = Directory.systemTemp.createTempSync('tt_shots');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('plugins.flutter.io/path_provider'),
      (_) async => dir.path,
    );
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('dev.fluttercommunity.plus/connectivity'),
      (_) async => ['wifi'],
    );
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((req) {
      req.response.headers.contentType = ContentType.json;
      req.response.write(jsonEncode(_reply(req.uri.path)));
      req.response.close();
    });
    PackageInfo.setMockInitialValues(
      appName: 'TimeTracker',
      packageName: 'com.timetracker.mobile',
      version: '5.26.0',
      buildNumber: '14',
      buildSignature: '',
    );
    Hive.init(dir.path);
    await _loadFonts();
  });

  tearDownAll(() => server.close(force: true));

  Future<void> shoot(
    WidgetTester tester,
    String name,
    Widget screen, {
    required bool dark,
    int? tab,
    bool timer = true,
  }) async {
    _timerRunning = timer;
    SharedPreferences.setMockInitialValues({
      if (screen is! LoginScreen) 'server_url': 'http://127.0.0.1:${server.port}',
    });
    FlutterSecureStorage.setMockInitialValues({'api_token': 'tt_sample'});
    // A fresh box in memory; file access never finishes in a widget test.
    await tester.runAsync(() async {
      await Hive.close();
      await Hive.openBox<String>('timetracker_local_v1', bytes: Uint8List(0));
      await LocalStorage.init();
    });
    // 9:16, as Google Play wants phone screenshots.
    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 2.625;
    tester.view.padding = const FakeViewPadding(top: 63, bottom: 42);
    tester.view.viewPadding = const FakeViewPadding(top: 63, bottom: 42);
    addTearDown(tester.view.reset);

    Future<void> settle() async {
      for (var i = 0; i < 14; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 60)));
        await tester.pump(const Duration(milliseconds: 120));
      }
    }

    debugDisableShadows = false;
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: dark ? AppTheme.darkTheme : AppTheme.lightTheme,
          home: screen,
        ),
      ),
    );
    await tester.runAsync(() async {
      for (final e in find.byType(Image).evaluate()) {
        await precacheImage((e.widget as Image).image, e);
      }
    });
    await settle();
    if (tab != null) {
      await tester.tap(find.descendant(of: find.byType(NavigationBar), matching: find.byType(NavigationDestination)).at(tab));
      await settle();
    }
    await expectLater(find.byType(MaterialApp), matchesGoldenFile('out/$name-${dark ? 'dark' : 'light'}.png'));
    debugDisableShadows = true;
    await tester.pumpWidget(const SizedBox());
    IdleDetectionService.instance.stop();
    // Run out the network timeouts, which count in fake time.
    await tester.pump(const Duration(minutes: 2));
  }

  for (final dark in [false, true]) {
    final mode = dark ? 'dark' : 'light';
    testWidgets('login $mode', (t) => shoot(t, 'login', const LoginScreen(), dark: dark));
    testWidgets('home $mode', (t) => shoot(t, 'home', const HomeScreen(), dark: dark));
    testWidgets('home idle $mode', (t) => shoot(t, 'home-idle', const HomeScreen(), dark: dark, timer: false));
    testWidgets('timer $mode', (t) => shoot(t, 'timer', const TimerScreen(), dark: dark));
    testWidgets('projects $mode', (t) => shoot(t, 'projects', const HomeScreen(), dark: dark, tab: 1));
    testWidgets('entries $mode', (t) => shoot(t, 'entries', const HomeScreen(), dark: dark, tab: 2));
    testWidgets('finance $mode', (t) => shoot(t, 'finance', const HomeScreen(), dark: dark, tab: 3));
    testWidgets('more $mode', (t) => shoot(t, 'more', const HomeScreen(), dark: dark, tab: 4));
  }
}
