import 'package:material_ui/material_ui.dart';

import '../app_model.dart';
import '../core/protocol.dart';
import 'diagnostics_screen.dart';
import 'labels.dart';
import 'parts.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, required this.model, required this.openSettings});
  final AppModel model;
  final VoidCallback openSettings;

  @override
  Widget build(BuildContext context) {
    final m = model;
    return PageBody(children: [
      ScreenTitle('Ski Guide',
          trailing: IconButton(
              iconSize: 32,
              constraints: const BoxConstraints(minWidth: 56, minHeight: 56),
              tooltip: 'Diagnostics',
              icon: const Icon(Icons.build_outlined),
              onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
                  builder: (_) =>
                      ListenableBuilder(listenable: m, builder: (_, _) => DiagnosticsScreen(model: m)))))),
      if (m.transport.isPractice)
        const Padding(
          padding: EdgeInsets.all(4),
          child: Text('Practice stick. Nothing here reaches a real stick',
              style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
        ),
      _StickCard(model: m),
      if (m.needsRole) _roleCard(m),
      if (!m.needsRole && m.needsName) _nameCard(context, m),
      for (final s in m.found)
        BigButton(
            label: 'Pair with ${s.stickId}',
            detail: 'Found stick ${s.stickId}',
            spoken: 'Pair with stick ${s.stickId}',
            onPressed: () => m.pair(s)),
      if (!m.needsRole) _mainButton(m),
      if (m.syncPercent != null)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: ExcludeSemantics(child: LinearProgressIndicator(value: m.syncPercent! / 100, minHeight: 12)),
        ),
      if (m.config case final c?)
        CardGroup(children: [
          OpenRow(
            title: 'Logging',
            value: c.logMode == LogMode.off ? 'Off' : 'On command',
            detail: 'IMU: ${c.logImu ? 'on' : 'off'}',
            spoken: 'Logging, ${c.logMode == LogMode.off ? 'off' : 'on command'}. IMU ${c.logImu ? 'on' : 'off'}',
            onTap: openSettings,
          ),
        ]),
    ]);
  }

  Widget _mainButton(AppModel m) {
    if (m.isConnected) {
      final busy = m.syncPercent != null;
      final n = m.status?.pendingRecords ?? 0;
      return BigButton(
        label: busy ? 'Syncing ${m.syncPercent}%' : 'Sync logs',
        detail: busy ? null : '${thousands(n)} new',
        spoken: busy ? null : 'Sync logs, ${thousands(n)} new',
        onPressed: busy ? null : m.sync,
      );
    }
    return switch (m.phase) {
      LinkPhase.searching => BigButton(
          label: 'Stop searching',
          detail: 'New phone: hold large side button 5 seconds. Paired phone: press it once',
          onPressed: m.cancelSearch),
      LinkPhase.connecting => const BigButton(label: 'Connecting', onPressed: null),
      _ => BigButton(
          label: 'Connect to stick', detail: 'Stop skiing, then press the large side button', onPressed: m.search),
    };
  }

  Widget _roleCard(AppModel m) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const SectionTitle('Whose phone is this?'),
        const Text("The stick keeps logs until the skier's phone has them.", style: TextStyle(fontSize: 16)),
        BigButton(label: "Skier's phone", onPressed: () => m.setRole(PhoneRole.skier)),
        BigButton(label: "Guide's phone", onPressed: () => m.setRole(PhoneRole.guide)),
      ]);

  Widget _nameCard(BuildContext context, AppModel m) =>
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const SectionTitle('Name this stick?'),
        BigButton(
            label: 'Name stick ${m.info!.stickId}',
            onPressed: () async {
              final n = await askText(context, 'Name this stick', '');
              if (n != null && n.trim().isNotEmpty) await m.setName(n);
            }),
        BigButton(label: 'Skip name', onPressed: m.skipName),
      ]);
}

class _StickCard extends StatelessWidget {
  const _StickCard({required this.model});
  final AppModel model;

  @override
  Widget build(BuildContext context) {
    final m = model, s = m.status, c = m.config;
    final lines = <String>[
      switch (m.phase) {
        LinkPhase.connected => 'Connected, ${m.info!.label}',
        LinkPhase.searching => 'Searching for stick',
        LinkPhase.connecting => 'Connecting',
        LinkPhase.off => 'Not connected',
      },
      if (s != null) ...[
        switch (s.batteryPct) {
          null => 'Battery unknown, stick',
          final p when p < 20 => '$p%, low battery, stick',
          final p => '$p% battery, stick',
        },
        s.skierLinked
            ? 'Skier linked'
            : s.sleeping
                ? 'Skier asleep'
                : 'Skier not linked',
      ],
      if (c != null) ...[
        'Steering, ${titleOf(steering, c.steer)}',
        if (c.fall == skiFallMode)
          'Fall detection, logging only'
        else
          'Fall detection, ${titleOf(fallModes, c.fall).toLowerCase()}',
      ],
      if (m.lastSync case final t?) 'Synced ${clock(t)}',
    ];
    return MergeSemantics(
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (final (i, l) in lines.indexed)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Text(l, style: TextStyle(fontSize: i == 0 ? 22 : 18, fontWeight: i == 0 ? FontWeight.w700 : null)),
              ),
          ]),
        ),
      ),
    );
  }
}
