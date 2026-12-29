/// Bluetooth message layouts. The written definition is docs/ble-protocol.md;
/// change both together.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'log_record.dart';

const protocolVersion = 1;

const serviceUuid = '5d1a0001-7c3e-4b8f-9a52-3f6c2e8b1d70';

enum Channel {
  status('5d1a0002-7c3e-4b8f-9a52-3f6c2e8b1d70'),
  config('5d1a0003-7c3e-4b8f-9a52-3f6c2e8b1d70'),
  command('5d1a0004-7c3e-4b8f-9a52-3f6c2e8b1d70'),
  logData('5d1a0005-7c3e-4b8f-9a52-3f6c2e8b1d70');

  const Channel(this.uuid);
  final String uuid;
}

abstract final class Cmd {
  static const syncTime = 0x01;
  static const listFiles = 0x02;
  static const dumpStart = 0x03;
  static const dumpAbort = 0x04;
  static const clearLogs = 0x05;
  static const startDemo = 0x06;
  static const simulateLinkLoss = 0x07;
  static const setName = 0x08;
  static const setRole = 0x09;
  static const getInfo = 0x0A;
  static const forgetPhone = 0x0B;
  static const done = 0x0C;

  /// Not sent. The stick uses this code to answer a write to `CONFIG`.
  static const configWrite = 0x20;
}

/// Second byte of every answer from the stick.
enum Ack {
  ok,
  notStopped,
  locked,
  badRequest,
  notFound,
  queued,
  crcMismatch,
  notAllowed,
  failed;

  static Ack from(int v) => v < values.length ? values[v] : failed;
}

enum PhoneRole {
  unset,
  skier,
  guide;

  static PhoneRole from(int v) => v < values.length ? values[v] : unset;
}

class ProtocolError implements Exception {
  const ProtocolError(this.message, [this.ack]);
  final String message;
  final Ack? ack;
  @override
  String toString() => 'ProtocolError: $message${ack == null ? '' : ' (${ack!.name})'}';
}

ByteData _open(Uint8List b, int need, String what) {
  if (b.length < need) throw ProtocolError('$what is ${b.length} bytes, need $need');
  if (b[0] != protocolVersion) throw ProtocolError('$what version ${b[0]} is not supported');
  return ByteData.sublistView(b);
}

class StickStatus {
  const StickStatus({
    this.skierLinked = false,
    this.sleeping = false,
    this.locked = false,
    this.stopped = true,
    this.skiingResumed = false,
    this.fwTag = 0,
    this.sessionId = 0,
    this.batteryPct,
    this.batteryMv = 0,
    this.tempC = 0,
    this.flashUsed = 0,
    this.flashTotal = 0,
    this.pendingRecords = 0,
  });

  static const size = 24;

  final bool skierLinked, sleeping, locked, stopped, skiingResumed;
  final int fwTag, sessionId, batteryMv, flashUsed, flashTotal, pendingRecords;
  final int? batteryPct;
  final double tempC;

  factory StickStatus.parse(Uint8List b) {
    final d = _open(b, size, 'STATUS');
    final f = b[1];
    return StickStatus(
      skierLinked: f & 1 != 0,
      sleeping: f & 2 != 0,
      locked: f & 4 != 0,
      stopped: f & 8 != 0,
      skiingResumed: f & 16 != 0,
      fwTag: d.getUint32(2, Endian.little),
      sessionId: d.getUint16(6, Endian.little),
      batteryPct: b[8] == 255 ? null : b[8],
      batteryMv: d.getUint16(9, Endian.little),
      tempC: b[11] * 0.5 - 40,
      flashUsed: d.getUint32(12, Endian.little),
      flashTotal: d.getUint32(16, Endian.little),
      pendingRecords: d.getUint32(20, Endian.little),
    );
  }

  Uint8List toBytes() {
    final d = ByteData(size)
      ..setUint8(0, protocolVersion)
      ..setUint8(
          1,
          (skierLinked ? 1 : 0) |
              (sleeping ? 2 : 0) |
              (locked ? 4 : 0) |
              (stopped ? 8 : 0) |
              (skiingResumed ? 16 : 0))
      ..setUint32(2, fwTag, Endian.little)
      ..setUint16(6, sessionId, Endian.little)
      ..setUint8(8, batteryPct ?? 255)
      ..setUint16(9, batteryMv, Endian.little)
      ..setUint8(11, ((tempC + 40) * 2).round().clamp(0, 255))
      ..setUint32(12, flashUsed, Endian.little)
      ..setUint32(16, flashTotal, Endian.little)
      ..setUint32(20, pendingRecords, Endian.little);
    return d.buffer.asUint8List();
  }
}

abstract final class LogMode {
  static const off = 0;
  static const onCommand = 1;
}

const skiFallMode = 7;

class StickConfig {
  const StickConfig({
    this.steer = 6,
    this.stop = 2,
    this.estop = 1,
    this.speed = 2,
    this.fall = 1,
    this.fallMax = 6,
    this.logMode = LogMode.onCommand,
    this.logImu = true,
    this.logCommands = true,
    this.logHeartbeats = true,
    this.heartbeatS = 5,
    this.autoClear = true,
    this.locked = false,
  });

  static const size = 12;

  final int steer, stop, estop, speed, fall, logMode, heartbeatS;

  /// Highest fall mode this stick's firmware has. `SKI+FALL` needs 7.
  final int fallMax;
  final bool logImu, logCommands, logHeartbeats, autoClear, locked;

  bool get hasSkiFall => fallMax >= skiFallMode;

  factory StickConfig.parse(Uint8List b) {
    _open(b, size, 'CONFIG');
    return StickConfig(
      steer: b[1],
      stop: b[2],
      estop: b[3],
      speed: b[4],
      fall: b[5],
      logMode: b[6],
      logImu: b[7] & 1 != 0,
      logCommands: b[7] & 2 != 0,
      logHeartbeats: b[7] & 4 != 0,
      heartbeatS: b[8],
      autoClear: b[9] != 0,
      locked: b[10] != 0,
      fallMax: b[11],
    );
  }

  Uint8List toBytes() => Uint8List.fromList([
        protocolVersion, steer, stop, estop, speed, fall, logMode, //
        (logImu ? 1 : 0) | (logCommands ? 2 : 0) | (logHeartbeats ? 4 : 0),
        heartbeatS, autoClear ? 1 : 0, locked ? 1 : 0, fallMax,
      ]);

  StickConfig copyWith({
    int? steer,
    int? stop,
    int? estop,
    int? speed,
    int? fall,
    int? logMode,
    bool? logImu,
    bool? logCommands,
    bool? logHeartbeats,
    int? heartbeatS,
    bool? autoClear,
    bool? locked,
  }) =>
      StickConfig(
        steer: steer ?? this.steer,
        stop: stop ?? this.stop,
        estop: estop ?? this.estop,
        speed: speed ?? this.speed,
        fall: fall ?? this.fall,
        fallMax: fallMax,
        logMode: logMode ?? this.logMode,
        logImu: logImu ?? this.logImu,
        logCommands: logCommands ?? this.logCommands,
        logHeartbeats: logHeartbeats ?? this.logHeartbeats,
        heartbeatS: heartbeatS ?? this.heartbeatS,
        autoClear: autoClear ?? this.autoClear,
        locked: locked ?? this.locked,
      );

  /// Control modes from the end of Dec 26. Fall detection moves to `SKI+FALL`
  /// only on firmware that has it; older firmware keeps its current mode.
  StickConfig withDec26Controls() =>
      copyWith(steer: 6, stop: 2, estop: 1, speed: 2, fall: hasSkiFall ? skiFallMode : fall);

  @override
  bool operator ==(Object other) =>
      other is StickConfig && _listEquals(toBytes(), other.toBytes());
  @override
  int get hashCode => Object.hashAll(toBytes());
}

bool _listEquals(List<int> a, List<int> b) {
  if (a.length != b.length) return false;
  for (var i = 0; i < a.length; i++) {
    if (a[i] != b[i]) return false;
  }
  return true;
}

/// Answer to `GET_INFO`.
class StickInfo {
  const StickInfo({required this.stickId, this.name = '', this.myRole = PhoneRole.unset, this.phones = const [], this.mySlot});

  /// Last 4 characters of the stick's Bluetooth address, such as `A3F2`.
  final String stickId;
  final String name;
  final PhoneRole myRole;

  /// Role of every phone paired with the stick, by slot.
  final List<PhoneRole> phones;

  /// This phone's place in [phones], if the stick said.
  final int? mySlot;

  /// Older firmware does not send the slot; then the role settles it, if only one phone has it.
  int? get ownSlot {
    if (mySlot != null) return mySlot;
    final same = [for (final (i, r) in phones.indexed) if (r == myRole) i];
    return same.length == 1 ? same.single : null;
  }

  String get label => name.isEmpty ? stickId : name;

  factory StickInfo.parse(Uint8List b) {
    if (b.length < 5) throw const ProtocolError('GET_INFO answer is too short');
    final count = b[3];
    if (b.length < 5 + count || b.length < 5 + count + b[4 + count]) {
      throw const ProtocolError('GET_INFO answer is cut off');
    }
    final hex = ((b[0] << 8) | b[1]).toRadixString(16).toUpperCase().padLeft(4, '0');
    final at = 5 + count, end = at + b[4 + count];
    final slot = b.length > end ? b[end] : 0xFF;
    return StickInfo(
      stickId: hex,
      myRole: PhoneRole.from(b[2]),
      phones: [for (var i = 0; i < count; i++) PhoneRole.from(b[4 + i])],
      name: utf8.decode(b.sublist(at, end), allowMalformed: true),
      mySlot: slot < count ? slot : null,
    );
  }

  Uint8List toBytes() {
    final id = int.parse(stickId, radix: 16);
    final n = utf8.encode(name);
    return Uint8List.fromList(
        [id >> 8, id & 0xFF, myRole.index, phones.length, ...phones.map((p) => p.index), n.length, ...n, ?mySlot]);
  }
}

class StickFile {
  const StickFile(this.id, this.size, {this.skierHas = false, this.guideHas = false});
  final int id, size;
  final bool skierHas, guideHas;

  bool hasFor(PhoneRole r) => switch (r) {
        PhoneRole.skier => skierHas,
        PhoneRole.guide => guideHas,
        PhoneRole.unset => false,
      };
}

/// One part of a `LIST_FILES` answer: total count, index of the first entry, entries.
class FileListPart {
  const FileListPart(this.total, this.start, this.files);
  final int total, start;
  final List<StickFile> files;

  factory FileListPart.parse(Uint8List b) {
    if (b.length < 2 || (b.length - 2) % 7 != 0) {
      throw const ProtocolError('LIST_FILES answer has a bad length');
    }
    final d = ByteData.sublistView(b);
    return FileListPart(b[0], b[1], [
      for (var o = 2; o < b.length; o += 7)
        StickFile(d.getUint16(o, Endian.little), d.getUint32(o + 2, Endian.little),
            skierHas: b[o + 6] & 1 != 0, guideHas: b[o + 6] & 2 != 0),
    ]);
  }

  Uint8List toBytes() {
    final d = ByteData(2 + files.length * 7)
      ..setUint8(0, total)
      ..setUint8(1, start);
    for (var i = 0; i < files.length; i++) {
      final o = 2 + i * 7, f = files[i];
      d
        ..setUint16(o, f.id, Endian.little)
        ..setUint32(o + 2, f.size, Endian.little)
        ..setUint8(o + 6, (f.skierHas ? 1 : 0) | (f.guideHas ? 2 : 0));
    }
    return d.buffer.asUint8List();
  }
}

sealed class LogFrame {
  static LogFrame parse(Uint8List b) {
    if (b.isEmpty) throw const ProtocolError('empty LOG_DATA frame');
    final d = ByteData.sublistView(b);
    if (b[0] == 2 && b.length >= 4) {
      final n = b[3] * recordSize;
      if (b.length != 4 + n) throw const ProtocolError('LOG_DATA frame has a bad length');
      return DumpChunk(d.getUint16(1, Endian.little), Uint8List.sublistView(b, 4));
    }
    if (b[0] == 3 && b.length == 11) {
      return DumpEnd(d.getUint16(1, Endian.little), d.getUint32(3, Endian.little), d.getUint32(7, Endian.little));
    }
    throw ProtocolError('unknown LOG_DATA frame ${b[0]}');
  }

  Uint8List toBytes();
}

class DumpChunk extends LogFrame {
  DumpChunk(this.seq, this.data);
  final int seq;
  final Uint8List data;
  @override
  Uint8List toBytes() =>
      Uint8List.fromList([2, seq & 0xFF, (seq >> 8) & 0xFF, data.length ~/ recordSize, ...data]);
}

class DumpEnd extends LogFrame {
  DumpEnd(this.fileId, this.size, this.crc);
  final int fileId, size, crc;
  @override
  Uint8List toBytes() {
    final d = ByteData(11)
      ..setUint8(0, 3)
      ..setUint16(1, fileId, Endian.little)
      ..setUint32(3, size, Endian.little)
      ..setUint32(7, crc, Endian.little);
    return d.buffer.asUint8List();
  }
}

/// Builds a `COMMAND` write.
class CmdWriter {
  CmdWriter(int code) {
    u8(code);
  }
  final _b = BytesBuilder();
  void u8(int v) => _b.addByte(v & 0xFF);
  void u16(int v) => _b.add([v & 0xFF, (v >> 8) & 0xFF]);
  void u32(int v) => _b.add([v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF]);
  void bytes(List<int> v) => _b.add(v);
  Uint8List done() => _b.toBytes();
}

Uint8List syncTimeCommand(DateTime now) {
  final ms = now.millisecondsSinceEpoch;
  return (CmdWriter(Cmd.syncTime)
        ..u32(ms ~/ 1000)
        ..u32(now.timeZoneOffset.inSeconds)
        ..u16(ms % 1000))
      .done();
}
