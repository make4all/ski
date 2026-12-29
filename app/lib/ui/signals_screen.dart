import 'package:material_ui/material_ui.dart';

import '../app_model.dart';
import '../feedback.dart';
import 'parts.dart';

/// Lets both people learn each buzz, including on a locked phone.
class SignalsScreen extends StatelessWidget {
  const SignalsScreen({super.key, required this.model});
  final AppModel model;

  static const delay = Duration(seconds: 10);

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Phone signals')),
        bottomNavigationBar: SafeArea(
            top: false, child: ListenableBuilder(listenable: model, builder: (_, _) => StatusBanner(model: model))),
        body: PageBody(children: [
          const SectionTitle('App open'),
          CardGroup(children: [
            for (final s in PhoneSignal.values)
              OpenRow(
                  title: s.label,
                  detail: s.description,
                  spoken: '${s.label}, ${s.description}',
                  // Searching repeats in real use, so let its rhythm be felt.
                  onTap: () => model.feedback.play(s, times: s == PhoneSignal.searching ? 4 : 1)),
          ]),
          const SectionTitle('Phone locked'),
          const Text('Choose one, lock the phone and put it in its pocket. It buzzes after 10 seconds.',
              style: TextStyle(fontSize: 16)),
          CardGroup(children: [
            for (final s in const [PhoneSignal.done, PhoneSignal.problem])
              OpenRow(
                  title: 'Pocket test, ${s.label.toLowerCase()}',
                  detail: '${s.count} buzzes',
                  spoken: 'Pocket test, ${s.label.toLowerCase()}, ${s.count} buzzes',
                  onTap: () => _pocketTest(context, s)),
          ]),
          const SectionTitle('Backup way to buzz'),
          const Text('Slower, and leaves notifications on the lock screen. The app does not use it now.',
              style: TextStyle(fontSize: 16)),
          CardGroup(children: [
            OpenRow(
                title: 'Backup test',
                detail: '5 buzzes, 4 seconds apart',
                spoken: 'Backup test, 5 buzzes, 4 seconds apart',
                onTap: () => _pocketTest(context, PhoneSignal.problem, LockedBuzz.notify)),
          ]),
        ]),
      );

  Future<void> _pocketTest(BuildContext context, PhoneSignal s, [LockedBuzz how = LockedBuzz.direct]) async {
    if (how == LockedBuzz.notify && !await model.feedback.allowNotifications()) {
      if (!context.mounted) return;
      if (await confirm(context, 'Notifications are off', 'The backup test needs them.', 'Open Settings')) {
        await model.feedback.openSettings();
      }
      return;
    }
    await model.pocketTest(s, after: delay, how: how);
  }
}
