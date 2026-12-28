/// Decoder for the stick's 24-byte log records.
///
/// This must give the same rows as `firmware/tools/pull_logs.py`; the test in
/// `test/parity_test.dart` compares the two.
library;

import 'dart:typed_data';

const recordSize = 24;
const logMagic = 0x53;
const logVersion = 1;
const _minEpoch = 1700000000;

const recTypes = {
  1: 'BOOT',
  2: 'TIME_SYNC',
  3: 'CONFIG',
  4: 'STEER',
  5: 'SPEED',
  6: 'STOP',
  7: 'ESTOP',
  8: 'CHECK',
  9: 'SLEEP',
  10: 'LINK',
  11: 'FAULT',
  12: 'DEMO',
  13: 'POWER_OFF',
  14: 'HEARTBEAT',
};

/// `RecType::kImuBurst` in docs/fall-detection-plan.md. Not in the firmware yet.
const imuBurstType = 15;

const steerNames = {
  1: 'RABBIT',
  2: 'SWIPE',
  3: '2-ARM',
  4: 'PHANTOM',
  5: 'DYN-PAN',
  6: 'RABBIT2',
  7: '1-SIDE',
};
const stopNames = {1: 'STICK_CLK', 2: 'FRONT_M5'};
const estopNames = {1: 'BOTH_BK_ON', 2: 'BOTH_BK_OFF', 3: 'LATCH_5S'};
const speedNames = {1: 'SPLIT_HI/LO', 2: '2-MTR_SPLIT', 3: 'SPLIT_RAMP', 4: 'SPLIT_PULSE'};
const fallNames = {
  1: 'OFF',
  2: 'IMPACT',
  3: 'FREEFALL',
  4: 'IMP+STILL',
  5: 'SPIN+IMP',
  6: 'VERT_DROP',
  7: 'SKI+FALL',
};

const _cfgEvents = {0: 'ENTER', 1: 'CHANGE', 2: 'SAVED', 3: 'TIMEOUT'};
const _sleepEvents = {
  0: 'PROMPT',
  1: 'SLEEP_GUIDE',
  2: 'SLEEP_SKIER',
  3: 'WAKE_GUIDE',
  4: 'WAKE_SKIER',
};
const _linkEvents = {
  0: 'LINK_UP',
  1: 'LINK_LOST',
  2: 'ALARM_MUTED',
  3: 'ALARM_REARMED',
  4: 'FAKE_DISCONNECT',
  5: 'INPUT_WHILE_DOWN',
  6: 'SKIER_REBOOT',
  7: 'PAIR_FALLBACK_OPEN',
  8: 'PEER_LEARNED',
  9: 'PHONE_ON',
  10: 'PHONE_OFF',
};
const _faultEvents = {
  0: 'JOY_FAULT_START',
  1: 'JOY_FAULT_CLEAR',
  2: 'BTN_FAULT_START',
  3: 'BTN_FAULT_CLEAR',
  4: 'LOW_BATTERY',
  5: 'HIGH_G_IMPACT',
  6: 'FALL_START',
  7: 'FALL_END',
  8: 'STICK_GLITCH',
  9: 'FLUSH_SLOW',
  10: 'RADIO_RESUME_FAIL',
  11: 'SLEEP_NO_ACK',
};
const _demoEvents = {
  0: 'START_BOOT',
  1: 'START_SKIER',
  2: 'EXIT_GUIDE',
  3: 'EXIT_SKIER',
  4: 'COMPLETED',
  5: 'REFUSED_BUSY',
  6: 'START_APP',
};
const _phoneOffReasons = {0: 'SKIING', 1: 'DONE', 2: 'TIMEOUT', 3: 'BUTTON', 4: 'COMMAND', 5: 'FAILED'};
const _estopSources = {0: 'DEDICATED_BTN', 1: 'BOTH_BACK', 2: 'STICK_FAULT'};
const _powerOffEvents = {0: 'CLEAN', 1: 'AUTO_SLEEP'};
const _resetReasons = {
  0: 'UNKNOWN',
  1: 'POWERON',
  3: 'SW',
  4: 'PANIC',
  5: 'INT_WDT',
  6: 'TASK_WDT',
  7: 'WDT',
  8: 'DEEPSLEEP',
  9: 'BROWNOUT',
  11: 'USB',
  12: 'JTAG',
};

const eventCols = [
  'session_id', 'ts_ms', 'wall_time', 'unix_s', 'type', 'subtype', 'duration_ms', //
  'steer_mode', 'stop_btn', 'estop_mode', 'speed_mode', 'fall_mode',
  'detail', 'flags', 'p0', 'p1', 'p2',
];
const heartbeatCols = [
  'session_id', 'ts_ms', 'wall_time', 'unix_s', 'connected', 'sleeping', 'charging', //
  'screen_on', 'joy_ok', 'buttons_ok', 'alarm_muted', 'demo_active',
  'steer_mode', 'stop_btn', 'estop_mode', 'speed_mode', 'fall_mode',
  'batt_pct', 'batt_mv', 'temp_c', 'rssi_avg', 'rssi_min', 'rtt_avg_ms',
  'rx_delivery_pct', 'imu_peak_g', 'imu_peak_dps', 'loop_max_us',
];
const burstCols = [
  'session_id', 'ts_ms', 'wall_time', 'unix_s', 'sample', 'flags', //
  'ax_g', 'ay_g', 'az_g', 'gx_dps', 'gy_dps', 'gz_dps',
];

class RawRecord {
  const RawRecord(
      this.type, this.flags, this.session, this.aux, this.tsMs, this.p0, this.p1, this.p2);

  final int type, flags, session, aux, tsMs, p0, p1, p2;

  static RawRecord read(ByteData b, int o) => RawRecord(
        b.getUint8(o + 2),
        b.getUint8(o + 3),
        b.getUint16(o + 4, Endian.little),
        b.getUint16(o + 6, Endian.little),
        b.getUint32(o + 8, Endian.little),
        b.getInt32(o + 12, Endian.little),
        b.getInt32(o + 16, Endian.little),
        b.getInt32(o + 20, Endian.little),
      );

  Uint8List toBytes() {
    final b = ByteData(recordSize)
      ..setUint8(0, logMagic)
      ..setUint8(1, logVersion)
      ..setUint8(2, type)
      ..setUint8(3, flags)
      ..setUint16(4, session, Endian.little)
      ..setUint16(6, aux, Endian.little)
      ..setUint32(8, tsMs, Endian.little)
      ..setInt32(12, p0, Endian.little)
      ..setInt32(16, p1, Endian.little)
      ..setInt32(20, p2, Endian.little);
    return b.buffer.asUint8List();
  }
}

/// A wall-clock fix for one session.
class TimeAnchor {
  const TimeAnchor(this.tsMs, this.epochS, this.tzS, [this.ms = 0]);
  final int tsMs, epochS, tzS, ms;

  double unixAt(int ts) => epochS + (ts - tsMs + ms) / 1000.0;

  /// Local date (`2026-12-28`) at [ts].
  String dayAt(int ts) => isoLocal(unixAt(ts), tzS).substring(0, 10);
}

/// Chooses the time fix nearest to each record. A BOOT fix is used only when
/// the session has no TIME_SYNC.
class TimeAnchors {
  final _sync = <int, List<TimeAnchor>>{};
  final _boot = <int, TimeAnchor>{};

  void add(RawRecord r) {
    if (r.p0 <= _minEpoch) return;
    if (r.type == 2) {
      final ms = r.p2 >= 0 && r.p2 < 1000 ? r.p2 : 0;
      (_sync[r.session] ??= []).add(TimeAnchor(r.tsMs, r.p0, r.p1, ms));
    } else if (r.type == 1) {
      _boot.putIfAbsent(r.session, () => TimeAnchor(r.tsMs, r.p0, 0));
    }
  }

  TimeAnchor? nearest(int session, int ts) {
    final list = _sync[session];
    if (list == null) return _boot[session];
    var best = list.first;
    for (final a in list.skip(1)) {
      if ((a.tsMs - ts).abs() < (best.tsMs - ts).abs()) best = a;
    }
    return best;
  }
}

class DecodedLog {
  final events = <Map<String, Object>>[];
  final heartbeats = <Map<String, Object>>[];
  final bursts = <Map<String, Object>>[];
  int skipped = 0;

  /// Records of a type this app does not know. They stay in `ski_log.bin`.
  int unknown = 0;

  int get recordCount => events.length + heartbeats.length + bursts.length + unknown;
}

DecodedLog decodeLog(Uint8List blob, {TimeAnchors? anchors}) {
  final out = DecodedLog();
  final view = ByteData.sublistView(blob);
  final recs = <RawRecord>[];
  var pos = 0;
  while (pos + recordSize <= blob.length) {
    if (blob[pos] != logMagic || blob[pos + 1] != logVersion) {
      pos++;
      out.skipped++;
      continue;
    }
    final type = blob[pos + 2];
    if (!recTypes.containsKey(type) && type != imuBurstType) {
      // A whole record from newer firmware is followed by another record or the
      // end of the file. Anything else is damage, so resynchronise.
      final next = pos + recordSize;
      final whole = next == blob.length ||
          (next + 1 < blob.length && blob[next] == logMagic && blob[next + 1] == logVersion);
      if (whole) {
        out.unknown++;
        pos = next;
      } else {
        pos++;
        out.skipped++;
      }
      continue;
    }
    recs.add(RawRecord.read(view, pos));
    pos += recordSize;
  }
  out.skipped += blob.length - pos;

  final a = anchors ?? TimeAnchors();
  if (anchors == null) recs.forEach(a.add);

  for (final r in recs) {
    final anchor = a.nearest(r.session, r.tsMs);
    final unix = anchor?.unixAt(r.tsMs);
    final head = <String, Object>{
      'session_id': r.session,
      'ts_ms': r.tsMs,
      'wall_time': unix == null ? '' : isoLocal(unix, anchor!.tzS),
      'unix_s': unix == null ? '' : unix.toStringAsFixed(3),
    };
    switch (r.type) {
      case 14:
        out.heartbeats.add(_heartbeat(r, head));
      case imuBurstType:
        out.bursts.addAll(_burst(r, head));
      default:
        out.events.add(_event(r, head));
    }
  }
  return out;
}

Map<String, Object> unpackModes(int aux) {
  String name(Map<int, String> m, int v) => m[v] ?? '$v';
  return {
    'steer_mode': name(steerNames, aux & 7),
    'stop_btn': name(stopNames, (aux >> 3) & 3),
    'estop_mode': name(estopNames, (aux >> 5) & 3),
    'speed_mode': name(speedNames, (aux >> 7) & 7),
    'fall_mode': name(fallNames, (aux >> 10) & 7),
  };
}

int _bit(int v, int mask) => (v & mask) != 0 ? 1 : 0;

Map<String, Object> _heartbeat(RawRecord r, Map<String, Object> head) {
  final a = r.p0.toUnsigned(32), b = r.p1.toUnsigned(32), c = r.p2.toUnsigned(32);
  final pct = (a >> 16) & 0xFF;
  const flagCols = [
    'connected', 'sleeping', 'charging', 'screen_on', //
    'joy_ok', 'buttons_ok', 'alarm_muted', 'demo_active',
  ];
  return {
    ...head,
    for (var i = 0; i < 8; i++) flagCols[i]: _bit(r.flags, 1 << i),
    ...unpackModes(r.aux),
    'batt_pct': pct == 255 ? '' : pct,
    'batt_mv': a & 0xFFFF,
    'temp_c': ((a >> 24) & 0xFF) * 0.5 - 40.0,
    'rssi_avg': (b & 0xFF).toSigned(8),
    'rssi_min': ((b >> 8) & 0xFF).toSigned(8),
    'rtt_avg_ms': (b >> 16) & 0xFF,
    'rx_delivery_pct': (b >> 24) & 0xFF,
    'imu_peak_g': (c & 0xFFF) / 100.0,
    'imu_peak_dps': (c >> 12) & 0x3FF,
    'loop_max_us': ((c >> 22) & 0x3FF) * 10,
  };
}

/// Two samples of accel (1/16 g per step) then gyro (16 deg/s per step).
Iterable<Map<String, Object>> _burst(RawRecord r, Map<String, Object> head) sync* {
  final b = ByteData(12)
    ..setInt32(0, r.p0, Endian.little)
    ..setInt32(4, r.p1, Endian.little)
    ..setInt32(8, r.p2, Endian.little);
  for (var s = 0; s < 2; s++) {
    double g(int i) => b.getInt8(s * 6 + i) / 16.0;
    int dps(int i) => b.getInt8(s * 6 + 3 + i) * 16;
    yield {
      ...head,
      'sample': r.aux.toSigned(16) + s,
      'flags': r.flags,
      'ax_g': g(0), 'ay_g': g(1), 'az_g': g(2), //
      'gx_dps': dps(0), 'gy_dps': dps(1), 'gz_dps': dps(2),
    };
  }
}

Map<String, Object> _event(RawRecord r, Map<String, Object> head) {
  final f = r.flags, p0 = r.p0, p1 = r.p1, p2 = r.p2;
  Object subtype = '', dur = '';
  var detail = '';
  switch (r.type) {
    case 1:
      subtype = _resetReasons[f] ?? 'REASON_$f';
      detail = 'joy=${_bit(p1, 1)} peer=${_bit(p1, 2)} demo=${_bit(p1, 4)} '
          'wdt=${_bit(p1, 8)} fw=$p2';
    case 2:
      subtype = 'SYNC';
      detail = 'epoch=$p0 tz_s=$p1';
    case 3:
      subtype = _cfgEvents[f] ?? '$f';
      if (f == 2 || f == 3) dur = p1;
      if (p0 != 0) detail = 'step=$p0';
    case 4:
      subtype = _bit(f, 1) == 1 ? 'RIGHT' : 'LEFT';
      dur = p0;
      final py = (p2 & 0xFFFF).toSigned(16), my = ((p2 >> 16) & 0xFFFF).toSigned(16);
      detail = 'peak_x=${pyFixed((p1 & 0xFFFF) / 1000.0, 2)} '
          'mean_x=${pyFixed(((p1 >> 16) & 0xFFFF) / 1000.0, 2)} '
          'peak_y=${_signed(py / 1000.0)} mean_y=${_signed(my / 1000.0)} '
          'conn=${_bit(f, 2)} with_speed=${_bit(f, 4)}';
    case 5:
      subtype = _bit(f, 1) == 1 ? 'SLOWER' : 'FASTER';
      dur = p1;
      detail = 'hold_ms=$p0 held=${_bit(f, 8)} conn=${_bit(f, 2)} with_steer=${_bit(f, 4)}';
    case 6:
      subtype = 'STOP';
      dur = p1;
      detail = 'hold_ms=$p0 conn=${_bit(f, 1)} btn=${_bit(f, 2) == 1 ? 'FRONT_M5' : 'STICK_CLK'}';
    case 7:
      final end = _bit(f, 0x80) == 1;
      subtype = '${end ? 'END' : 'START'}_${_estopSources[f & 3] ?? '${f & 3}'}';
      if (end) dur = p0;
      detail = 'conn=${_bit(f, 4)} both_arms=${_bit(f, 8)} rssi=$p1 rtt_ms=$p2';
    case 8:
      subtype = _bit(f, 1) == 1 ? 'OK' : 'NO_LINK';
      detail = 'rssi=$p0 rtt_ms=$p1';
    case 9:
      subtype = _sleepEvents[f] ?? '$f';
      if (f == 3 || f == 4) dur = p0;
      if (p1 >= 0) detail = 'batt_pct=${pyFixed(p1 / 10.0, 1)}';
    case 10:
      subtype = _linkEvents[f] ?? '$f';
      if (f == 0 || f == 1 || f == 4 || f == 10) dur = p0;
      if (f == 0) {
        detail = 'outage_ms=$p0 rssi=$p1 rtt_ms=$p2';
      } else if (f == 1) {
        detail = 'up_ms=$p0 rssi=$p1 rtt_ms=${p2 & 0xFFFF} skier_lost=${_bit(p2, 0x10000)}';
      } else if (f == 6) {
        detail = 'prev_uptime_ms=$p0 new_uptime_ms=$p1 rssi=$p2';
      } else if (f == 9) {
        detail = 'pairing=$p0';
      } else if (f == 10) {
        detail = 'reason=${_phoneOffReasons[p1] ?? p1} stop_ms=$p2';
      } else if (f == 8) {
        final mac = [p1 >> 8, p1, p0 >> 24, p0 >> 16, p0 >> 8, p0];
        detail = 'mac=${mac.map((v) => (v & 0xFF).toRadixString(16).toUpperCase().padLeft(2, '0')).join(':')}';
      }
    case 11:
      subtype = _faultEvents[f] ?? '$f';
      final fall = fallNames[p2] ?? '$p2';
      if (f == 4) {
        detail = 'batt_pct=${pyFixed(p0 / 10.0, 1)} batt_mv=$p1';
      } else if (f == 5) {
        detail = 'peak_g=${pyFixed(p0 / 1000.0, 2)} peak_dps=${pyFixed(p1 / 10.0, 1)} fall_fired=$p2';
      } else if (f == 6) {
        detail = 'peak_g=${pyFixed(p0 / 1000.0, 2)} peak_dps=${pyFixed(p1 / 10.0, 1)} mode=$fall';
      } else if (f == 7) {
        dur = p0;
        detail = 'peak_g=${pyFixed(p1 / 1000.0, 2)} mode=$fall';
      } else if (f == 8) {
        detail = 'err_delta=$p0 wrap_delta=$p1';
      }
    case 12:
      subtype = _demoEvents[f] ?? '$f';
      if (p1 > 0) dur = p1;
      if (p0 > 0) detail = 'segments=$p0';
    case 13:
      subtype = _powerOffEvents[f] ?? '$f';
      detail = 'batt_pct=${pyFixed(p0 / 10.0, 1)} batt_mv=$p1 temp_c=${pyFixed(p2 / 10.0, 1)}';
  }
  return {
    ...head,
    'type': recTypes[r.type]!,
    'subtype': subtype,
    'duration_ms': dur,
    ...unpackModes(r.aux),
    'detail': detail,
    'flags': f, 'p0': p0, 'p1': p1, 'p2': p2, //
  };
}

String _signed(double v) => v < 0 ? pyFixed(v, 2) : '+${pyFixed(v, 2)}';

/// Fixed-point text with Python's rounding: exact ties go to the even digit.
String pyFixed(double v, int digits) {
  final exact = v.abs().toStringAsFixed(20);
  final cut = exact.length - 20 + digits;
  final tail = exact.substring(cut);
  final tie = tail.startsWith('5') && !tail.substring(1).contains(RegExp('[1-9]'));
  if (tie) {
    final kept = digits == 0 ? exact.substring(0, cut - 1) : exact.substring(0, cut);
    if (int.parse(kept[kept.length - 1]).isEven) return v < 0 ? '-$kept' : kept;
  }
  return v.toStringAsFixed(digits);
}

/// Python's `datetime.isoformat(timespec='milliseconds')` in a fixed offset.
String isoLocal(double unixS, int tzS) {
  final whole = unixS.floor();
  final micros = ((unixS - whole) * 1e6).round();
  final t = DateTime.fromMicrosecondsSinceEpoch((whole + tzS) * 1000000 + micros, isUtc: true);
  String two(int n) => n.toString().padLeft(2, '0');
  final o = tzS.abs();
  return '${t.year}-${two(t.month)}-${two(t.day)}T${two(t.hour)}:${two(t.minute)}:${two(t.second)}'
      '.${t.millisecond.toString().padLeft(3, '0')}'
      '${tzS < 0 ? '-' : '+'}${two(o ~/ 3600)}:${two(o % 3600 ~/ 60)}'
      '${o % 60 == 0 ? '' : ':${two(o % 60)}'}';
}

String toCsv(List<String> cols, List<Map<String, Object>> rows) {
  String cell(Object? v) {
    final s = '${v ?? ''}';
    return s.contains(RegExp('[",\r\n]')) ? '"${s.replaceAll('"', '""')}"' : s;
  }

  final b = StringBuffer()..write('${cols.join(',')}\r\n');
  for (final r in rows) {
    b.write('${cols.map((c) => cell(r[c])).join(',')}\r\n');
  }
  return b.toString();
}
