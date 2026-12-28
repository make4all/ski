import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:ski_guide/core/log_record.dart';
import 'package:ski_guide/core/summary.dart';

/// Compares the app with firmware/tools/pull_logs.py. Remake the reference
/// files with tool/make_golden.py.
void main() {
  String golden(String f) => File('test/golden/$f').readAsStringSync();
  final log = decodeLog(File('test/golden/ski_log.bin').readAsBytesSync());

  void sameLines(String got, String want) {
    final a = got.split('\n'), b = want.split('\n');
    for (var i = 0; i < b.length && i < a.length; i++) {
      expect(a[i], b[i], reason: 'line ${i + 1}');
    }
    expect(a.length, b.length);
  }

  test('events.csv matches', () => sameLines(toCsv(eventCols, log.events), golden('events.csv')));
  test('heartbeats.csv matches', () => sameLines(toCsv(heartbeatCols, log.heartbeats), golden('heartbeats.csv')));
  test('summary.md matches', () {
    String cut(String s) => s.replaceFirst(RegExp(r'\*\*Generated:\*\* \S+'), '');
    sameLines(cut(buildSummary(log, generated: 'now')), cut(golden('summary.md')));
  });

  test('a burst record gives two samples', () {
    final r = const RawRecord(imuBurstType, 0, 9, 65535, 1000, 0x02F01010, 0x20000001, 0x017F8000);
    final d = decodeLog(r.toBytes());
    expect(d.bursts, hasLength(2));
    expect(d.bursts.first['sample'], -1);
    expect(d.bursts.first['ax_g'], 1.0);
    expect(d.bursts.first['az_g'], -1.0);
    expect(d.bursts.first['gx_dps'], 32);
  });

  test('newer record types are counted, not treated as damage', () {
    final d = decodeLog(const RawRecord(40, 0, 9, 0, 1000, 1, 2, 3).toBytes());
    expect((d.unknown, d.skipped), (1, 0));
  });

  test('ties round to even, like Python', () {
    expect(pyFixed(2.125, 2), '2.12');
    expect(pyFixed(2.375, 2), '2.38');
    expect(pyFixed(-0.125, 2), '-0.12');
    expect(pyFixed(2.5, 0), '2');
    expect(pyFixed(0.3, 1), '0.3');
  });
}
