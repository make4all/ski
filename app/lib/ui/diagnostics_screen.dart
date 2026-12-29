import 'package:material_ui/material_ui.dart';

import '../app_model.dart';
import '../core/protocol.dart';
import 'parts.dart';

class DiagnosticsScreen extends StatelessWidget {
  const DiagnosticsScreen({super.key, required this.model});
  final AppModel model;

  @override
  Widget build(BuildContext context) {
    final m = model, s = m.status, i = m.info, h = m.lastHeartbeat;
    final live = m.isConnected && m.syncPercent == null;
    final canRun = live && !(m.config?.locked ?? true);
    return Scaffold(
      appBar: AppBar(title: const Text('Diagnostics')),
      bottomNavigationBar: SafeArea(top: false, child: StatusBanner(model: m)),
      body: PageBody(children: [
        const SectionTitle('Stick'),
        if (s == null || i == null)
          const Text('Not connected', style: TextStyle(fontSize: 18))
        else
          FactCard([
            ('Name', i.label),
            ('ID', i.stickId),
            ('Firmware', '${s.fwTag}'),
            ('Memory used', '${s.flashTotal == 0 ? 0 : 100 * s.flashUsed ~/ s.flashTotal}% of ${kilobytes(s.flashTotal)}'),
            ('Battery', '${s.batteryMv} mV'),
            ('Temperature', '${s.tempC.toStringAsFixed(1)} °C'),
            ('Clock last set', m.clockSetAt == null ? 'Unknown' : clock(m.clockSetAt!)),
          ]),
        const SectionTitle('Skier radio, last synced day'),
        if (h == null)
          const Text('No synced logs yet', style: TextStyle(fontSize: 18))
        else
          FactCard([
            ('Signal', '${h['rssi_avg']} dBm'),
            ('Round trip', '${h['rtt_avg_ms']} ms'),
            ('Delivered', '${h['rx_delivery_pct']}%'),
            ('Skier restarts', '${m.skierReboots}'),
          ]),
        const SectionTitle('Tests'),
        const Text('Both people must be stopped. The phone disconnects while a test runs.',
            style: TextStyle(fontSize: 16)),
        BigButton(
            label: 'Demo skier signals',
            spoken: 'demo skier signals',
            onPressed: canRun
                ? () async {
                    if (await confirm(
                        context, 'Demo. Start only when stopped', 'Skier motors will buzz.', 'Start demo')) {
                      await m.runOnStick(Cmd.startDemo);
                    }
                  }
                : null),
        BigButton(
            label: 'Simulate link loss',
            onPressed: canRun
                ? () async {
                    if (await confirm(context, 'Link loss test. Start only when stopped',
                        'The skier will feel the link lost signal.', 'Start test')) {
                      await m.runOnStick(Cmd.simulateLinkLoss);
                    }
                  }
                : null),
        const SectionTitle('Recent messages'),
        if (m.history.isEmpty)
          const Text('None', style: TextStyle(fontSize: 18))
        else
          FactCard([for (final h in m.history.take(12)) (_when(h), _what(h))]),
        const SectionTitle('Paired sticks'),
        if (m.pairedSticks.isEmpty) const Text('None', style: TextStyle(fontSize: 18)),
        if (live && i != null)
          BigButton(
              label: 'Rename ${i.label}',
              onPressed: () async {
                final n = await askText(context, 'Rename stick', i.name);
                if (n != null && n.trim().isNotEmpty) await m.setName(n);
              }),
        for (final e in m.pairedSticks.entries)
          BigButton(
              label: 'Forget stick ${e.value}',
              danger: true,
              onPressed: () async {
                if (await confirm(context, 'Forget ${e.value}?',
                    'This phone will stop connecting to it. Saved logs stay on the phone.', 'Forget', danger: true)) {
                  await m.forgetStick(e.key);
                }
              }),
        if (live && i != null) ...[
          const SectionTitle('Phones paired with this stick'),
          for (final (slot, r) in i.phones.indexed)
            BigButton(
                label: slot == i.ownSlot ? 'Remove this phone' : 'Remove ${_phone(r)}',
                danger: true,
                onPressed: () async {
                  if (await confirm(context, slot == i.ownSlot ? 'Remove this phone?' : 'Remove ${_phone(r)}?', 'It must be paired again to connect.', 'Remove',
                      danger: true)) {
                    await m.forgetPhone(slot);
                  }
                }),
          BigButton(label: 'Disconnect', onPressed: m.disconnect),
        ],
      ]),
    );
  }

  static String _when(Map<String, dynamic> h) {
    final t = DateTime.parse(h['at'] as String);
    return '${clock(t)} and ${t.second} s';
  }

  static String _what(Map<String, dynamic> h) => [
        '${h['text']}',
        if (h['buzzes'] != 0) '${h['buzzes']} ${h['buzzes'] == 1 ? 'buzz' : 'buzzes'}${h['locked'] == true ? ', locked' : ''}',
        if (h['why'] != null) 'Reason: ${h['why']}',
      ].join('. ');

  static String _phone(PhoneRole r) => switch (r) {
        PhoneRole.skier => "skier's phone",
        PhoneRole.guide => "guide's phone",
        PhoneRole.unset => 'unnamed phone',
      };
}

/// Label and value pairs; each pair is one focus stop.
class FactCard extends StatelessWidget {
  const FactCard(this.facts, {super.key});
  final List<(String, String)> facts;
  @override
  Widget build(BuildContext context) => CardGroup(children: [
        for (final (k, v) in facts)
          MergeSemantics(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
              child: Wrap(alignment: WrapAlignment.spaceBetween, spacing: 16, children: [
                Text(k, style: const TextStyle(fontSize: 18)),
                SizedBox(
                    width: double.infinity,
                    child: Text(v, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600))),
              ]),
            ),
          ),
      ]);
}
