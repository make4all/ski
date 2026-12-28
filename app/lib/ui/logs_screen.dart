import 'dart:io';
import 'dart:isolate';

import 'package:material_ui/material_ui.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';

import '../app_model.dart';
import '../core/summary.dart';
import '../data/log_store.dart';
import 'diagnostics_screen.dart';
import 'parts.dart';

class LogsScreen extends StatelessWidget {
  const LogsScreen({super.key, required this.model});
  final AppModel model;

  @override
  Widget build(BuildContext context) => PageBody(children: [
        const ScreenTitle('Ski Logs'),
        if (model.days.isEmpty)
          const Text('No logs on this phone. Connect to the stick and sync.', style: TextStyle(fontSize: 18)),
        for (final d in model.days) ...[
          CardGroup(children: [
            OpenRow(
              title: dayName(d.day, year: true),
              detail: '${thousands(d.recordCount)} records, ${kilobytes(d.data.length)}\n'
                  'Stick ${d.stickId}. ${d.exported ? 'Exported' : 'Ready to export'}'
                  '${d.timeKnown ? '' : '\nTime unknown. Shown on the day it was synced'}',
              spoken: '${dayName(d.day)}, ${thousands(d.recordCount)} records, '
                  '${d.exported ? 'exported' : 'not exported'}${d.timeKnown ? '' : ', time unknown'}',
              onTap: () => Navigator.of(context)
                  .push(MaterialPageRoute<void>(builder: (_) => DayScreen(model: model, day: d))),
            ),
          ]),
          Builder(
              builder: (context) => BigButton(
                  label: 'Export ${dayName(d.day)}', onPressed: () => exportDay(context, model, d))),
        ],
      ]);
}

Future<void> exportDay(BuildContext context, AppModel model, LogDay d) async {
  final box = context.findRenderObject() as RenderBox?;
  final origin = box == null ? null : box.localToGlobal(Offset.zero) & box.size;
  try {
    final now = DateTime.now();
    final (name, zip) = await Isolate.run(() => buildExport(d, now));
    final file = File('${(await getTemporaryDirectory()).path}/$name');
    await file.writeAsBytes(zip, flush: true);
    final r = await SharePlus.instance.share(ShareParams(
        files: [XFile(file.path, mimeType: 'application/zip')], subject: name, sharePositionOrigin: origin));
    if (r.status == ShareResultStatus.success) await model.exported(d);
  } catch (_) {
    model.reportProblem('Export failed. Logs are still on this phone');
  }
}

class DayScreen extends StatelessWidget {
  DayScreen({super.key, required this.model, required this.day});
  final AppModel model;
  final LogDay day;

  late final _log = day.decode();
  late final _stats = DayStats(_log);
  late final _summary = buildSummary(_log, generated: DateTime.now().toIso8601String().substring(0, 19));

  @override
  Widget build(BuildContext context) {
    final s = _stats, name = dayName(day.day);
    String opt(num? v, String unit) => v == null ? 'Unknown' : '${v.round()}$unit';
    return Scaffold(
      appBar: AppBar(title: Text(dayName(day.day, year: true))),
      bottomNavigationBar:
          SafeArea(top: false, child: ListenableBuilder(listenable: model, builder: (_, _) => StatusBanner(model: model))),
      body: PageBody(children: [
        Builder(
            builder: (context) => BigButton(
                label: 'Export $name',
                detail: 'AirDrop, Mail or Files',
                spoken: 'Export $name',
                onPressed: () => exportDay(context, model, day))),
        const SectionTitle('Summary'),
        FactCard([
          ('Active time', '${s.activeMinutes.round()} min'),
          ('Skier link', opt(s.linkPct, '%')),
          ('Battery', s.battery == null ? 'Unknown' : '${s.battery!.$1}% to ${s.battery!.$2}%'),
          ('Highest temperature', opt(s.maxTempC, ' °C')),
          ('Steer', '${s.steers}'),
          ('Speed', '${s.speeds}'),
          ('Stop', '${s.stops}'),
          ('E-Stop', '${s.estops}'),
          ('Fall alarms', '${s.falls}'),
          ('Link drops', '${s.drops}'),
        ]),
        const SectionTitle('Full summary'),
        for (final line in _summary.split('\n'))
          if (line.trim().isNotEmpty && !line.startsWith('|-'))
            Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: Text(line, style: const TextStyle(fontSize: 15))),
        const SizedBox(height: 24),
        BigButton(
            label: 'Delete $name',
            danger: true,
            onPressed: () async {
              if (await confirm(context, 'Delete $name?',
                  'This removes the logs from this phone. ${day.exported ? 'They were exported.' : 'They have not been exported.'}',
                  'Delete', danger: true)) {
                await model.deleteDay(day);
                if (context.mounted) Navigator.pop(context);
              }
            }),
      ]),
    );
  }
}
