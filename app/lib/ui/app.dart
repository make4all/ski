import 'package:material_ui/material_ui.dart';

import '../app_model.dart';
import 'home_screen.dart';
import 'logs_screen.dart';
import 'parts.dart';
import 'settings_screen.dart';

class SkiGuideApp extends StatelessWidget {
  const SkiGuideApp({super.key, required this.model});
  final AppModel model;

  static ThemeData _theme(Brightness b) {
    final dark = b == Brightness.dark;
    final scheme = ColorScheme.fromSeed(seedColor: const Color(0xFF00458A), brightness: b, contrastLevel: 1);
    return ThemeData(
      colorScheme: scheme,
      scaffoldBackgroundColor: dark ? Colors.black : Colors.white,
      materialTapTargetSize: MaterialTapTargetSize.padded,
    );
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'Ski Guide',
        debugShowCheckedModeBanner: false,
        theme: _theme(Brightness.light),
        darkTheme: _theme(Brightness.dark),
        home: ListenableBuilder(listenable: model, builder: (_, _) => Shell(model: model)),
      );
}

class Shell extends StatefulWidget {
  const Shell({super.key, required this.model});
  final AppModel model;
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  int _tab = 0;

  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    return Scaffold(
      body: SafeArea(
        child: switch (_tab) {
          0 => HomeScreen(model: m, openSettings: () => setState(() => _tab = 1)),
          1 => SettingsScreen(model: m),
          _ => LogsScreen(model: m),
        },
      ),
      bottomNavigationBar: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          StatusBanner(model: m),
          NavigationBar(
            selectedIndex: _tab,
            onDestinationSelected: (i) => setState(() => _tab = i),
            destinations: const [
              NavigationDestination(icon: Icon(Icons.home_outlined), label: 'Home', tooltip: ''),
              NavigationDestination(icon: Icon(Icons.tune), label: 'Settings', tooltip: ''),
              NavigationDestination(icon: Icon(Icons.list_alt), label: 'Logs', tooltip: ''),
            ],
          ),
        ],
      ),
    );
  }
}
