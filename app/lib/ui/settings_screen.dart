import 'package:material_ui/material_ui.dart';

import '../app_model.dart';
import '../core/protocol.dart';
import 'labels.dart';
import 'parts.dart';
import 'signals_screen.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key, required this.model});
  final AppModel model;

  @override
  Widget build(BuildContext context) {
    final m = model, c = m.config;
    if (c == null) {
      return PageBody(children: [
        const ScreenTitle('Settings'),
        const Text('Connect to the stick to change its settings. The stick keeps its last saved settings.',
            style: TextStyle(fontSize: 18)),
        if (m.phase == LinkPhase.off) BigButton(label: 'Connect to stick', onPressed: m.search),
        const SectionTitle('Phone'),
        _signals(context),
      ]);
    }
    final canEdit = !c.locked && !m.saving;

    Widget pick(String title, String spoken, List<Choice<int>> options, int value, StickConfig Function(int) apply,
            {String? detail}) =>
        OpenRow(
          title: title,
          value: titleOf(options, value),
          detail: detail,
          spoken: spoken,
          onTap: canEdit
              ? () async {
                  final v = await choose(context, title, options, value);
                  if (v != null) await m.save(apply(v));
                }
              : null,
        );
    Widget toggle(String title, bool value, StickConfig Function(bool) apply, {String? detail, String? spoken}) =>
        SwitchRow(
            title: title,
            detail: detail,
            spoken: spoken,
            value: value,
            onChanged: canEdit ? (v) => m.save(apply(v)) : null);

    final falls = fallModes.where((f) => f.value <= c.fallMax).toList();
    return PageBody(children: [
      const ScreenTitle('Settings'),
      CardGroup(children: [
        SwitchRow(
            title: 'Lock settings',
            detail: 'The stick refuses changes while locked',
            spoken: 'Lock settings',
            value: c.locked,
            onChanged: m.saving ? null : (v) => m.save(c.copyWith(locked: v))),
      ]),
      const SectionTitle('Control mode'),
      CardGroup(children: [
        pick('Steering', 'Steering, ${titleOf(steering, c.steer)}', steering, c.steer, (v) => c.copyWith(steer: v)),
        pick(
            'Stop',
            c.stop == 2 ? 'Stop, front button. E-Stop, stick click' : 'Stop, stick click. E-Stop, front button',
            stopButtons,
            c.stop,
            (v) => c.copyWith(stop: v),
            detail: c.stop == 2 ? 'E-Stop: stick click' : 'E-Stop: front button'),
        toggle('Both back buttons E-Stop', c.estop == 1, (v) => c.copyWith(estop: v ? 1 : 2),
            detail: 'Blue and red squeezed together', spoken: 'E-Stop, both back buttons'),
        pick('Speed cue', 'Speed cue, ${titleOf(speedCues, c.speed)}', speedCues, c.speed,
            (v) => c.copyWith(speed: v)),
        pick(
            'Fall detection',
            c.fall == skiFallMode
                ? 'Fall detection, logging only'
                : 'Fall detection, ${titleOf(fallModes, c.fall).toLowerCase()}',
            falls,
            c.fall,
            (v) => c.copyWith(fall: v),
            detail: c.fall == skiFallMode ? 'Logging only, no alarm yet' : null),
      ]),
      BigButton(
          label: 'Reset to Dec 26 defaults',
          onPressed: canEdit
              ? () async {
                  final keeps = c.hasSkiFall ? '' : ' Fall detection stays as it is.';
                  if (await confirm(
                      context,
                      'Reset control mode?',
                      'Steering Rabbit 2, Stop front button, both back buttons E-Stop, 2 motor split.$keeps',
                      'Reset')) {
                    await m.save(c.withDec26Controls());
                  }
                }
              : null),
      const SectionTitle('Logging and battery'),
      CardGroup(children: [
        pick(
            'Logging mode',
            'Logging, ${c.logMode == LogMode.off ? 'off' : 'on command'}',
            const [
              Choice(LogMode.onCommand, 'On command', 'Sync when you ask. Under 1% battery a day'),
              Choice(LogMode.off, 'Off', 'Nothing is recorded'),
            ],
            c.logMode,
            (v) => c.copyWith(logMode: v)),
        SwitchRow(
            title: 'IMU logging',
            detail: 'Motion peaks, impacts and fall recordings',
            value: c.logImu,
            onChanged: canEdit
                ? (v) async {
                    if (!v &&
                        !await confirm(
                            context,
                            'Turn off IMU logging?',
                            'This also stops the fall recordings needed to decide when the fall alarm can be used.',
                            'Turn off')) {
                      return;
                    }
                    await m.save(c.copyWith(logImu: v));
                  }
                : null),
        toggle('Commands', c.logCommands, (v) => c.copyWith(logCommands: v), detail: 'Steer, speed, stop, check'),
        toggle('Heartbeats', c.logHeartbeats, (v) => c.copyWith(logHeartbeats: v), detail: 'Battery and radio health'),
        if (c.logHeartbeats)
          pick(
              'Heartbeat every',
              'Heartbeat every ${c.heartbeatS} seconds',
              const [
                Choice(5, '5 seconds', 'Most detail'),
                Choice(15, '15 seconds', 'Less memory'),
                Choice(30, '30 seconds', 'Least memory'),
              ],
              c.heartbeatS,
              (v) => c.copyWith(heartbeatS: v)),
        toggle('Clear stick after sync', c.autoClear, (v) => c.copyWith(autoClear: v),
            detail: "Only after the skier's phone has the logs"),
        const ListTile(
            minTileHeight: 64,
            title: Text('System, faults and E-Stop', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
            subtitle: Text('Always recorded', style: TextStyle(fontSize: 15))),
      ]),
      const SectionTitle('Phone'),
      _signals(context),
    ]);
  }

  Widget _signals(BuildContext context) => CardGroup(children: [
        OpenRow(
            title: 'Demo phone signals',
            detail: 'Feel what each buzz means',
            spoken: 'demo phone signals',
            onTap: () => Navigator.of(context)
                .push(MaterialPageRoute<void>(builder: (_) => SignalsScreen(model: model)))),
      ]);
}
