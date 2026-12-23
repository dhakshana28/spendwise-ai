import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:provider/provider.dart';

import 'core/constants/app_constants.dart';
import 'core/network/api_client.dart';
import 'core/services/notification_service.dart';
import 'core/theme/app_theme.dart';
import 'features/accounts/accounts_screen.dart';
import 'features/assistant/assistant_screen.dart';
import 'features/authentication/auth_screens.dart';
import 'features/dashboard/home_dashboard_screen.dart';
import 'features/planner/planner_hub_screen.dart';
import 'features/profile/profile_screens.dart';
import 'l10n/app_strings.dart';
import 'providers/app_providers.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Firebase.initializeApp();
  await NotificationService.instance.initialize();
  const storage = FlutterSecureStorage();
  final api = ApiClient(secureStorage: storage);
  runApp(
    MultiProvider(
      providers: [
        ChangeNotifierProvider(create: (_) => ThemeController()),
        ChangeNotifierProvider(create: (_) => ExperienceController()),
        ChangeNotifierProvider(
          create: (_) => AuthController(storage: storage, api: api),
        ),
      ],
      child: const SpendWiseApp(),
    ),
  );
}

class SpendWiseApp extends StatelessWidget {
  const SpendWiseApp({super.key});

  @override
  Widget build(BuildContext context) {
    final theme = context.watch<ThemeController>();
    return MaterialApp(
      title: AppConstants.appName,
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light(),
      darkTheme: AppTheme.dark(),
      themeMode: theme.mode,
      home: const _AuthGate(),
    );
  }
}

class _AuthGate extends StatelessWidget {
  const _AuthGate();

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    if (!auth.isInitialized) return const SplashScreen();
    if (!auth.onboardingDone) return const OnboardingScreen();
    if (!auth.isAuthenticated) return const LoginScreen();
    if (!auth.emailVerified) return const EmailVerificationScreen();
    return const MainShell();
  }
}

/// Five-tab bottom navigation shell preserving state across tabs.
class MainShell extends StatefulWidget {
  const MainShell({super.key});

  @override
  State<MainShell> createState() => _MainShellState();
}

class _MainShellState extends State<MainShell> {
  int _index = 0;
  late final List<Widget> _pages;

  @override
  void initState() {
    super.initState();
    _pages = [
      HomeDashboardScreen(onNavigateTab: (i) => setState(() => _index = i)),
      const AccountsHubScreen(),
      const PlannerHubScreen(),
      const AiAssistantScreen(),
      const ProfileScreen(),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final lang = context.select<ExperienceController, String>(
      (e) => e.languageCode,
    );
    return Scaffold(
      body: IndexedStack(index: _index, children: _pages),
      bottomNavigationBar: SafeArea(
        top: false,
        child: NavigationBar(
          selectedIndex: _index,
          onDestinationSelected: (i) => setState(() => _index = i),
          destinations: [
            NavigationDestination(
              icon: const Icon(Icons.home_outlined),
              selectedIcon: const Icon(Icons.home_rounded),
              label: AppStrings.t(lang, 'navHome'),
            ),
            NavigationDestination(
              icon: const Icon(Icons.account_balance_outlined),
              selectedIcon: const Icon(Icons.account_balance_rounded),
              label: AppStrings.t(lang, 'navAccounts'),
            ),
            NavigationDestination(
              icon: const Icon(Icons.tune_outlined),
              selectedIcon: const Icon(Icons.tune_rounded),
              label: AppStrings.t(lang, 'navPlanner'),
            ),
            NavigationDestination(
              icon: const Icon(Icons.auto_awesome_outlined),
              selectedIcon: const Icon(Icons.auto_awesome_rounded),
              label: AppStrings.t(lang, 'navAi'),
            ),
            NavigationDestination(
              icon: const Icon(Icons.person_outline_rounded),
              selectedIcon: const Icon(Icons.person_rounded),
              label: AppStrings.t(lang, 'navProfile'),
            ),
          ],
        ),
      ),
    );
  }
}
