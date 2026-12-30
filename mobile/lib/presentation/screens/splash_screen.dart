import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:timetracker_mobile/presentation/widgets/app_logo.dart';
import '../../core/config/app_config.dart';
import '../../core/constants/app_constants.dart';
import '../../core/services/notification_service.dart';
import '../../data/api/api_client.dart';
import '../../domain/usecases/sync_usecase.dart';

class SplashScreen extends ConsumerStatefulWidget {
  const SplashScreen({super.key});

  @override
  ConsumerState<SplashScreen> createState() => _SplashScreenState();
}

class _SplashScreenState extends ConsumerState<SplashScreen> {
  @override
  void initState() {
    super.initState();
    _checkAuthStatus();
  }

  void _checkAuthStatus() {
    _continueAuthCheck();
  }

  Future<void> _continueAuthCheck() async {
    final start = DateTime.now();
    final serverUrl = await AppConfig.getServerUrl();
    const storage = FlutterSecureStorage();
    final token = await storage.read(key: AppConfig.apiTokenKey);
    final hasToken = token != null && token.isNotEmpty;
    final route = (serverUrl != null && serverUrl.isNotEmpty && hasToken)
        ? AppConstants.routeHome
        : AppConstants.routeLogin;
    if (route == AppConstants.routeHome) {
      // ignore: unawaited_futures
      SyncUseCase.shared.startPeriodicSync();
      // Re-register FCM token on cold start when already logged in (Issue #722).
      try {
        final trusted = await AppConfig.getTrustedInsecureHosts();
        final client = ApiClient(
          baseUrl: serverUrl!,
          trustedInsecureHosts: trusted,
        );
        await client.setAuthToken(token!);
        unawaited(NotificationService.instance.registerDeviceToken(client));
      } catch (_) {
        // Non-fatal — idle wake-up still works via server poll / FGS.
      }
    }
    final elapsed = DateTime.now().difference(start).inMilliseconds;
    const minDisplayMs = 800;
    if (elapsed < minDisplayMs) {
      await Future.delayed(Duration(milliseconds: minDisplayMs - elapsed));
    }
    if (!mounted) return;
    Navigator.of(context).pushReplacementNamed(route);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              const AppLogo(size: 88),
              const SizedBox(height: 24),
              Text(
                'TimeTracker',
                style: Theme.of(context).textTheme.headlineLarge,
              ),
              const SizedBox(height: 48),
              const CircularProgressIndicator(),
            ],
          ),
        ),
      ),
    );
  }
}
