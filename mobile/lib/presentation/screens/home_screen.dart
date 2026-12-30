import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:timetracker_mobile/data/models/project.dart';
import 'package:timetracker_mobile/data/models/time_entry.dart';
import 'package:timetracker_mobile/core/theme/app_theme.dart';
import 'package:timetracker_mobile/core/theme/app_tokens.dart';
import '../providers/attendance_provider.dart';
import '../providers/timer_provider.dart';
import '../providers/time_entries_provider.dart';
import '../providers/projects_provider.dart';
import '../providers/user_prefs_provider.dart';
import 'package:timetracker_mobile/utils/date_format_utils.dart';
import 'package:timetracker_mobile/core/services/idle_detection_service.dart';
import 'package:timetracker_mobile/core/services/notification_service.dart';
import '../widgets/empty_state.dart';
import '../widgets/start_timer_sheet.dart';
import '../widgets/workday_card.dart';
import 'timer_screen.dart';
import 'projects_screen.dart';
import 'time_entries_screen.dart';
import 'settings_screen.dart';
import 'finance_workforce_screen.dart';
import 'more_hub_screen.dart';
import 'dart:async';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _currentIndex = 0;
  bool _showingIdleDialog = false;

  @override
  void initState() {
    super.initState();
    NotificationService.instance.onIdlePromptOpened = _showIdlePromptDialog;
    // The app may have been cold-started by tapping the idle notification.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (NotificationService.instance.consumePendingPromptOpened()) {
        _showIdlePromptDialog();
      }
    });
  }

  @override
  void dispose() {
    NotificationService.instance.onIdlePromptOpened = null;
    super.dispose();
  }

  void _showIdlePromptDialog() {
    final idle = IdleDetectionService.instance;
    if (!mounted || _showingIdleDialog || !idle.isRunning) return;
    setState(() => _showingIdleDialog = true);
    showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) {
        final promptActive = idle.isPromptActive;
        return AlertDialog(
          title: Text(promptActive ? 'Still working?' : 'Timer needs review'),
          content: Text(
            promptActive
                ? 'You have been idle. Keep the timer running?'
                : 'You were idle and did not answer. The timer kept running — trim the idle time or stop it in the timer screen.',
          ),
          actions: [
            if (promptActive)
              TextButton(
                onPressed: () {
                  Navigator.of(dialogContext).pop();
                  _showingIdleDialog = false;
                  idle.respondToIdlePrompt(IdlePromptAction.stop);
                },
                child: const Text('No, stop timer'),
              ),
            TextButton(
              onPressed: () {
                Navigator.of(dialogContext).pop();
                _showingIdleDialog = false;
                if (promptActive) {
                  idle.respondToIdlePrompt(IdlePromptAction.stillWorking);
                }
              },
              child: Text(promptActive ? 'Yes, still working' : 'OK'),
            ),
          ],
        );
      },
    ).then((_) => _showingIdleDialog = false);
  }

  final List<Widget> _screens = [
    const DashboardTab(),
    const ProjectsScreen(),
    const TimeEntriesScreen(),
    const FinanceWorkforceScreen(),
    const MoreHubScreen(),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(
        index: _currentIndex,
        children: _screens,
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _currentIndex,
        onDestinationSelected: (index) {
          setState(() {
            _currentIndex = index;
          });
        },
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.home_outlined),
            selectedIcon: Icon(Icons.home),
            label: 'Home',
          ),
          NavigationDestination(
            icon: Icon(Icons.folder_outlined),
            selectedIcon: Icon(Icons.folder),
            label: 'Projects',
          ),
          NavigationDestination(
            icon: Icon(Icons.history_outlined),
            selectedIcon: Icon(Icons.history),
            label: 'Entries',
          ),
          NavigationDestination(
            icon: Icon(Icons.account_balance_wallet_outlined),
            selectedIcon: Icon(Icons.account_balance_wallet),
            label: 'Finance',
          ),
          NavigationDestination(
            icon: Icon(Icons.more_horiz),
            selectedIcon: Icon(Icons.more_horiz),
            label: 'More',
          ),
        ],
      ),
    );
  }
}

class DashboardTab extends ConsumerStatefulWidget {
  const DashboardTab({super.key});

  @override
  ConsumerState<DashboardTab> createState() => _DashboardTabState();
}

class _DashboardTabState extends ConsumerState<DashboardTab> {
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 1), (timer) {
      if (mounted) {
        setState(() {});
      }
    });

    // Load data on init
    WidgetsBinding.instance.addPostFrameCallback((_) {
      ref.read(timerProvider.notifier).checkTimerStatus();
      ref.read(attendanceProvider.notifier).refresh();
      ref.read(projectsProvider.notifier).loadProjects();
      final now = DateTime.now();
      ref.read(timeEntriesProvider.notifier).loadTimeEntries(
        startDate: now.toIso8601String().split('T')[0],
        endDate: now.toIso8601String().split('T')[0],
      );
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  String _entryLabel(TimeEntry entry, List<Project> projects) {
    if (entry.projectId != null) {
      try {
        return projects.firstWhere((p) => p.id == entry.projectId).name;
      } catch (_) {
        /* fall through */
      }
    }
    return entry.displayLabel == 'Time entry' ? 'Unknown project' : entry.displayLabel;
  }

  @override
  Widget build(BuildContext context) {
    final timerState = ref.watch(timerProvider);
    final entriesState = ref.watch(timeEntriesProvider);
    final projectsState = ref.watch(projectsProvider);
    final theme = Theme.of(context);

    // Calculate today's total
    final todayTotal = entriesState.entries.fold<int>(
      0,
      (sum, entry) => sum + (entry.durationSeconds ?? 0),
    );

    final hours = todayTotal ~/ 3600;
    final minutes = (todayTotal % 3600) ~/ 60;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Home'),
        actions: [
          IconButton(
            icon: const Icon(Icons.settings_outlined),
            tooltip: 'Settings',
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => const SettingsScreen()),
            ),
          ),
        ],
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _timerCard(timerState, projectsState.projects),
            const SizedBox(height: AppSpacing.md),
            const WorkdayCard(),
            const SizedBox(height: AppSpacing.md),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(AppSpacing.md),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('Today', style: theme.textTheme.titleMedium),
                          const SizedBox(height: AppSpacing.xxs),
                          Text(
                            entriesState.entries.length == 1
                                ? '1 entry'
                                : '${entriesState.entries.length} entries',
                            style: theme.textTheme.bodyMedium?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ],
                      ),
                    ),
                    Text(
                      entriesState.isLoading ? '…' : '${hours}h ${minutes}m',
                      style: theme.textTheme.headlineMedium?.copyWith(
                        fontFeatures: AppTheme.tabularFigures,
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: AppSpacing.lg),
            Text(
              'Recent entries',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: AppSpacing.sm),
            if (entriesState.isLoading)
              const Center(
                child: Padding(
                  padding: EdgeInsets.all(AppSpacing.xl),
                  child: CircularProgressIndicator(),
                ),
              )
            else if (entriesState.entries.isEmpty)
              const EmptyState(
                icon: Icons.history,
                title: 'No recent entries',
                subtitle: 'Start a timer or add a time entry to see them here.',
              )
            else
              ...entriesState.entries.take(5).map((entry) {
                final projectName = _entryLabel(entry, projectsState.projects);
                final subtitle = (entry.notes != null && entry.notes!.trim().isNotEmpty)
                    ? entry.notes!.trim()
                    : formatDateRange(
                        entry.startTime,
                        entry.endTime,
                        ref.watch(userPrefsProvider).valueOrNull?.dateFormatKey,
                      );
                return Card(
                  margin: const EdgeInsets.only(bottom: AppSpacing.sm),
                  child: ListTile(
                    title: Text(
                      projectName,
                      style: projectName == 'Unknown project'
                          ? theme.textTheme.bodyMedium?.copyWith(
                              color: theme.colorScheme.onSurfaceVariant,
                            )
                          : null,
                    ),
                    subtitle: Text(
                      subtitle,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    trailing: Text(
                      entry.formattedDuration,
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontFeatures: AppTheme.tabularFigures,
                      ),
                    ),
                  ),
                );
              }),
          ],
        ),
      ),
    );
  }

  /// The first thing on the screen: what is running, or a way to start.
  Widget _timerCard(TimerState timerState, List<Project> projects) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final timer = timerState.activeTimer;
    if (timer == null) {
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.md),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text('No timer running', style: theme.textTheme.titleLarge),
              const SizedBox(height: AppSpacing.xs),
              Text(
                'Pick a project and start tracking.',
                style: theme.textTheme.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
              ),
              const SizedBox(height: AppSpacing.md),
              FilledButton.icon(
                onPressed: timerState.isLoading ? null : () => showStartTimerSheet(context),
                icon: const Icon(Icons.play_arrow),
                label: const Text('Start timer'),
              ),
            ],
          ),
        ),
      );
    }

    final paused = timerState.isPaused;
    final accent = paused ? colors.onSurfaceVariant : colors.live;
    final project = projects.where((p) => p.id == timer.projectId).firstOrNull;
    final notes = timer.notes?.trim() ?? '';
    return Card(
      shape: RoundedRectangleBorder(
        borderRadius: AppRadii.brMd,
        side: BorderSide(color: accent),
      ),
      child: InkWell(
        onTap: () => Navigator.push(
          context,
          MaterialPageRoute(builder: (_) => const TimerScreen()),
        ),
        child: Padding(
          padding: const EdgeInsets.all(AppSpacing.md),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Icon(paused ? Icons.pause_circle_outline : Icons.timer, size: 18, color: accent),
                  const SizedBox(width: AppSpacing.xs),
                  Text(
                    paused ? 'Paused' : 'Running',
                    style: theme.textTheme.labelLarge?.copyWith(color: accent),
                  ),
                  const Spacer(),
                  Icon(Icons.chevron_right, color: colors.onSurfaceVariant),
                ],
              ),
              const SizedBox(height: AppSpacing.xs),
              Text(
                timer.formattedElapsed,
                style: theme.textTheme.displaySmall?.copyWith(
                  fontWeight: FontWeight.w700,
                  fontFeatures: AppTheme.tabularFigures,
                ),
              ),
              const SizedBox(height: AppSpacing.xs),
              Text(project?.name ?? timer.displayLabel, style: theme.textTheme.titleMedium),
              if (notes.isNotEmpty)
                Text(
                  notes,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
