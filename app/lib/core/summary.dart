/// `summary.md`, matching `build_summary` in `firmware/tools/pull_logs.py`.
library;

import 'dart:math';

import 'log_record.dart';

/// Totals shown on the Day Detail screen.
class DayStats {
  DayStats(DecodedLog log) {
    final hb = log.heartbeats;
    var awakeMs = 0;
    for (var i = 1; i < hb.length; i++) {
      final a = hb[i - 1], b = hb[i];
      if (a['session_id'] != b['session_id'] || a['sleeping'] == 1 || b['sleeping'] == 1) continue;
      awakeMs += ((b['ts_ms'] as int) - (a['ts_ms'] as int)).clamp(0, 60000);
    }
    activeMinutes = awakeMs / 60000;
    linkPct = hb.isEmpty ? null : 100 * hb.where((h) => h['connected'] == 1).length / hb.length;
    final batt = [for (final h in hb) if (h['batt_pct'] is int) h['batt_pct'] as int];
    if (batt.isNotEmpty) battery = (batt.first, batt.last);
    if (hb.isNotEmpty) maxTempC = hb.map((h) => h['temp_c'] as double).reduce(max);
    int n(bool Function(Map<String, Object>) f) => log.events.where(f).length;
    steers = n((e) => e['type'] == 'STEER');
    speeds = n((e) => e['type'] == 'SPEED');
    stops = n((e) => e['type'] == 'STOP');
    estops = n((e) => e['type'] == 'ESTOP' && '${e['subtype']}'.startsWith('START'));
    falls = n((e) => e['subtype'] == 'FALL_START');
    drops = n((e) => e['subtype'] == 'LINK_LOST');
    if (hb.isNotEmpty) modes = '${hb.last['steer_mode']}, ${hb.last['speed_mode']}';
  }

  late final double activeMinutes;
  double? linkPct, maxTempC;
  (int, int)? battery;
  late final int steers, speeds, stops, estops, falls, drops;
  String modes = '';
}

String buildSummary(DecodedLog log, {required String generated}) {
  final ev = log.events, hbs = log.heartbeats;
  final sessions = {
    for (final r in ev.followedBy(hbs)) r['session_id'] as int,
  }.toList()
    ..sort();
  final out = <String>[
    '# Ski Guide Session Summary',
    '',
    '- **Generated:** $generated',
    '- **Sessions:** ${sessions.length} (${sessions.isEmpty ? 'none' : sessions.join(', ')})',
    '- **Records decoded:** ${ev.length} events, ${hbs.length} heartbeats'
        '${log.skipped > 0 ? ' (${log.skipped} corrupt/tail bytes skipped)' : ''}',
    if (log.bursts.isNotEmpty) '- **IMU burst samples:** ${log.bursts.length}',
    if (log.unknown > 0)
      '- **Unknown record types:** ${log.unknown} (kept in ski_log.bin; update the app to read them)',
    '',
  ];

  if (sessions.isNotEmpty) {
    out
      ..add('## Sessions & Active Time')
      ..add('| Session | Boot Reason | Duration | Awake HBs | Sleep HBs | Link Up % | Batt Start→End | Max Temp |')
      ..add('|---:|---|---:|---:|---:|---:|---|---:|');
    for (final sid in sessions) {
      final sev = ev.where((e) => e['session_id'] == sid).toList();
      final shb = hbs.where((h) => h['session_id'] == sid).toList();
      final boots = sev.where((e) => e['type'] == 'BOOT');
      final ts = [for (final r in sev.followedBy(shb)) r['ts_ms'] as int];
      final span = ts.length >= 2 ? (ts.reduce(max) - ts.reduce(min)) / 1000.0 : 0.0;
      final asleep = shb.where((h) => h['sleeping'] == 1).length;
      final up = shb.where((h) => h['connected'] == 1).length;
      final link = shb.isEmpty ? 0.0 : 100.0 * up / shb.length;
      final batt = [for (final h in shb) if (h['batt_pct'] != '') h['batt_pct']];
      final temp = shb.isEmpty ? 0.0 : shb.map((h) => h['temp_c'] as double).reduce(max);
      out.add('| $sid | ${boots.isEmpty ? '?' : boots.first['subtype']} | '
          '${pyFixed(span / 60.0, 1)} min | ${shb.length - asleep} | $asleep | '
          '${pyFixed(link, 0)}% | ${batt.isEmpty ? '?' : '${batt.first}% → ${batt.last}%'} | '
          '${pyFixed(temp, 1)} °C |');
    }
    out.add('');
  }

  out.add('## Commands Used');
  final counts = <(String, String), int>{};
  final durs = <(String, String), List<int>>{};
  final byMode = <(String, String, String), int>{};
  void count(String t, String sub, Object dur) {
    counts.update((t, sub), (n) => n + 1, ifAbsent: () => 1);
    if (dur is int) (durs[(t, sub)] ??= []).add(dur);
  }

  for (final e in ev) {
    final t = e['type'] as String, sub = '${e['subtype']}';
    if (const {'STEER', 'SPEED', 'STOP', 'CHECK', 'SLEEP', 'DEMO'}.contains(t)) {
      count(t, sub, e['duration_ms']!);
      if (t == 'STEER' || t == 'SPEED') {
        final m = '${e[t == 'STEER' ? 'steer_mode' : 'speed_mode']}';
        byMode.update((t, sub, m), (n) => n + 1, ifAbsent: () => 1);
      }
    } else if (t == 'ESTOP' && sub.startsWith('END_')) {
      count(t, sub.substring(4), e['duration_ms']!);
    }
  }
  if (counts.isEmpty) {
    out.add('_No commands recorded yet._');
  } else {
    out
      ..add('| Command | Subtype | Count | Total Time | Mean Dur | Max Dur |')
      ..add('|---|---|---:|---:|---:|---:|');
    final keys = counts.keys.toList()
      ..sort((a, b) => a.$1 != b.$1 ? a.$1.compareTo(b.$1) : a.$2.compareTo(b.$2));
    for (final k in keys) {
      final d = durs[k] ?? const <int>[];
      final sum = d.fold(0, (a, b) => a + b);
      final cells = d.isEmpty
          ? '- | - | -'
          : '${pyFixed(sum / 1000.0, 1)} s | ${pyFixed(sum / d.length, 0)} ms | ${d.reduce(max)} ms';
      out.add('| ${k.$1} | ${k.$2} | ${counts[k]} | $cells |');
    }
  }
  out.add('');

  if (byMode.isNotEmpty) {
    out
      ..add('### Steering & Speed Breakdown by Active Mode')
      ..add('| Command | Direction | Active Mode | Count |')
      ..add('|---|---|---|---:|');
    final keys = byMode.keys.toList()
      ..sort((a, b) => '${a.$1}\x00${a.$2}\x00${a.$3}'.compareTo('${b.$1}\x00${b.$2}\x00${b.$3}'));
    for (final k in keys) {
      out.add('| ${k.$1} | ${k.$2} | ${k.$3} | ${byMode[k]} |');
    }
    out.add('');
  }

  int link(String s) => ev.where((e) => e['type'] == 'LINK' && e['subtype'] == s).length;
  final conn = hbs.where((h) => h['connected'] == 1 && (h['rssi_avg'] as int) < 0).toList();
  out.add('## Radio, Hardware & IMU Highlights');
  if (conn.isNotEmpty) {
    final rssi = [for (final h in conn) h['rssi_avg'] as int]..sort();
    final rtt = [for (final h in conn) h['rtt_avg_ms'] as int]..sort();
    final low = conn.map((h) => h['rssi_min'] as int).reduce(min);
    out
      ..add('- **RSSI:** median ${rssi[rssi.length ~/ 2]} dBm, '
          '10th-percentile ${rssi[rssi.length ~/ 10]} dBm, min $low dBm')
      ..add('- **RTT:** median ${rtt[rtt.length ~/ 2]} ms, '
          'p95 ${rtt[min(rtt.length - 1, (rtt.length * 0.95).toInt())]} ms');
  }
  out.add('- **Link drops:** ${link('LINK_LOST')} · **Skier reboots detected:** ${link('SKIER_REBOOT')}');
  if (hbs.isNotEmpty) {
    num top(String k) => hbs.map((h) => h[k] as num).reduce(max);
    out.add('- **Peak IMU (5 s windows):** ${pyFixed(top('imu_peak_g').toDouble(), 2)} g, '
        '${top('imu_peak_dps')} °/s · **Max loop pass:** ${top('loop_max_us')} µs');
  }
  final faults = <String, int>{};
  for (final e in ev.where((e) => e['type'] == 'FAULT')) {
    faults.update('${e['subtype']}', (n) => n + 1, ifAbsent: () => 1);
  }
  if (faults.isNotEmpty) {
    final k = faults.keys.toList()..sort();
    out.add('- **Faults & impacts:** ${k.map((f) => '$f=${faults[f]}').join(', ')}');
  }
  out.add('');
  return out.join('\n');
}
