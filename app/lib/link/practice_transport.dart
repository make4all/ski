import 'dart:async';
import 'dart:math';
import 'dart:typed_data';

import 'package:archive/archive.dart' show getCrc32;

import '../core/log_record.dart';
import '../core/protocol.dart';
import 'transport.dart';

/// A stand-in stick that speaks the real protocol, byte for byte.
///
/// Used by the tests, and by `--dart-define=PRACTICE=true` so the screens and
/// Braille wording can be tried before the stick has Bluetooth.
class PracticeTransport implements StickTransport {
  PracticeTransport({this.stickId = 'A3F2', this.frameDelay = Duration.zero, Map<int, Uint8List>? files})
      : files = files ?? {};

  final String stickId;
  final Duration frameDelay;
  final Map<int, Uint8List> files;
  final skierHas = <int>{}, guideHas = <int>{};

  String name = '';
  PhoneRole role = PhoneRole.unset;
  bool stopped = true;
  bool declinePairing = false;
  StickConfig stickConfig = const StickConfig();

  /// Drop the connection after this many frames of the next download.
  int? dropAfterFrames;

  /// Damage this many downloads before behaving.
  int corruptDownloads = 0;
  bool queueFirst = false;
  final offsetsAsked = <int>[];
  final commands = <int>[];

  /// The byte after each DONE: 1 = without every log.
  final doneFlags = <int>[];
  final armed = <String>[], forgotten = <String>[];

  /// Roles of all paired phones, when there are more than this one.
  List<PhoneRole>? phones;
  int mySlot = 0;

  bool isConnected = false;
  bool _abort = false;
  static const address = 'practice';

  final _bt = StreamController<PhoneBluetooth>.broadcast();
  final _up = StreamController<String>.broadcast();
  final _down = StreamController<String>.broadcast();
  final _notes = StreamController<(Channel, Uint8List)>.broadcast();

  @override
  bool get isPractice => true;
  @override
  Stream<PhoneBluetooth> get bluetooth async* {
    yield PhoneBluetooth.on;
    yield* _bt.stream;
  }

  @override
  Stream<String> get connected => _up.stream;
  @override
  Stream<String> get disconnected => _down.stream;
  @override
  Stream<String> get setUpFailed => _failed.stream;
  final _failed = StreamController<String>.broadcast();

  /// The next connection gets no further than this.
  void failSetUp(String why) => _failed.add(why);
  @override
  Stream<(Channel, Uint8List)> get notifications => _notes.stream;

  void setBluetooth(PhoneBluetooth b) => _bt.add(b);

  @override
  Stream<List<FoundStick>> scan(Duration timeout) async* {
    // About 7 s in practice, long enough to feel the search pulse repeat.
    await Future<void>.delayed(frameDelay * 175);
    yield [FoundStick(address, stickId)];
  }

  @override
  Future<void> stopScan() async {}

  @override
  Future<void> connect(String address) async {
    if (declinePairing) throw NotPaired();
    isConnected = true;
    _up.add(address);
  }

  @override
  Future<void> reconnectWhenSeen(String address) async => armed.add(address);
  @override
  Future<void> forget(String address) async {
    forgotten.add(address);
    drop();
  }

  /// The guide pressed the side button, so a paired phone reconnects.
  void pressSideButton() {
    isConnected = true;
    _up.add(address);
  }

  void drop({bool skiing = false}) {
    if (!isConnected) return;
    if (skiing) _notes.add((Channel.status, _statusNow(skiing: true).toBytes()));
    isConnected = false;
    _down.add(address);
  }

  @override
  Future<void> disconnect() async => drop();

  StickStatus _statusNow({bool skiing = false}) => StickStatus(
        sleeping: stopped,
        stopped: stopped,
        locked: stickConfig.locked,
        skiingResumed: skiing,
        fwTag: 20261228,
        sessionId: 85,
        batteryPct: 84,
        batteryMv: 3980,
        tempC: 26,
        flashUsed: files.values.fold(0, (s, f) => s + f.length),
        flashTotal: 1500000,
        pendingRecords: [
          for (final e in files.entries)
            if (!(role == PhoneRole.guide ? guideHas : skierHas).contains(e.key)) e.value.length ~/ recordSize,
        ].fold(0, (a, b) => a + b),
      );

  void _need() {
    if (!isConnected) throw const ProtocolError('not connected');
  }

  @override
  Future<Uint8List> read(Channel c) async {
    _need();
    return c == Channel.status ? _statusNow().toBytes() : stickConfig.toBytes();
  }

  void _ack(int cmd, Ack a, [List<int> payload = const []]) =>
      _notes.add((Channel.command, Uint8List.fromList([cmd | 0x80, a.index, ...payload])));

  /// The other phone saved new settings.
  void otherPhoneSaves(StickConfig c) {
    stickConfig = c;
    _notes.add((Channel.config, c.toBytes()));
  }

  @override
  Future<void> write(Channel c, Uint8List data) async {
    _need();
    if (c == Channel.config) {
      final next = StickConfig.parse(data);
      final onlyUnlock = next == stickConfig.copyWith(locked: next.locked);
      final verdict = stickConfig.locked && !onlyUnlock
          ? Ack.locked
          : !stopped
              ? Ack.notStopped
              : Ack.ok;
      if (verdict == Ack.ok) otherPhoneSaves(next);
      _ack(Cmd.configWrite, verdict);
      return;
    }
    final d = ByteData.sublistView(data);
    commands.add(data[0]);
    switch (data[0]) {
      case Cmd.getInfo:
        _ack(data[0], Ack.ok, StickInfo(stickId: stickId, name: name, myRole: role, phones: phones ?? [role], mySlot: mySlot).toBytes());
      case Cmd.setRole:
        role = PhoneRole.from(data[1]);
        _ack(data[0], Ack.ok);
      case Cmd.setName:
        name = String.fromCharCodes(data.sublist(1));
        _ack(data[0], Ack.ok);
      case Cmd.listFiles:
        final ids = files.keys.toList()..sort();
        const per = 34;
        if (ids.isEmpty) _ack(data[0], Ack.ok, const FileListPart(0, 0, []).toBytes());
        for (var i = 0; i < ids.length; i += per) {
          _ack(
              data[0],
              Ack.ok,
              FileListPart(ids.length, i, [
                for (final id in ids.skip(i).take(per))
                  StickFile(id, files[id]!.length, skierHas: skierHas.contains(id), guideHas: guideHas.contains(id)),
              ]).toBytes());
        }
      case Cmd.dumpStart:
        final id = d.getUint16(1, Endian.little), offset = d.getUint32(3, Endian.little);
        offsetsAsked.add(offset);
        if (!files.containsKey(id)) return _ack(data[0], Ack.notFound);
        _ack(data[0], queueFirst ? Ack.queued : Ack.ok);
        unawaited(_dump(id, offset));
      case Cmd.dumpAbort:
        _abort = true;
      case Cmd.clearLogs:
        final id = d.getUint16(1, Endian.little);
        final f = files[id];
        if (f == null) return _ack(data[0], Ack.notFound);
        if (d.getUint32(3, Endian.little) != f.length || d.getUint32(7, Endian.little) != getCrc32(f)) {
          return _ack(data[0], Ack.crcMismatch);
        }
        (role == PhoneRole.guide ? guideHas : skierHas).add(id);
        if (role == PhoneRole.skier && stickConfig.autoClear) files.remove(id);
        _ack(data[0], Ack.ok);
        _notes.add((Channel.status, _statusNow().toBytes()));
      case Cmd.startDemo || Cmd.simulateLinkLoss:
        final a = stickConfig.locked
            ? Ack.locked
            : !stopped
                ? Ack.notStopped
                : Ack.ok;
        _ack(data[0], a);
        if (a == Ack.ok) scheduleMicrotask(drop);
      case Cmd.done:
        doneFlags.add(data.length > 1 ? data[1] : 0);
        _ack(data[0], Ack.ok);
        scheduleMicrotask(drop);
      default:
        _ack(data[0], Ack.ok);
    }
  }

  Future<void> _dump(int id, int offset) async {
    _abort = false;
    final f = files[id]!;
    final bad = corruptDownloads > 0;
    if (bad) corruptDownloads--;
    var seq = 0;
    for (var o = offset; o < f.length; o += 240) {
      await Future<void>.delayed(frameDelay);
      if (_abort || !isConnected) return;
      if (dropAfterFrames != null && seq >= dropAfterFrames!) {
        dropAfterFrames = null;
        return drop();
      }
      final chunk = Uint8List.fromList(f.sublist(o, min(o + 240, f.length)));
      if (bad && o == offset) chunk[20] ^= 0xFF;
      _notes.add((Channel.logData, DumpChunk(seq++, chunk).toBytes()));
    }
    await Future<void>.delayed(frameDelay);
    if (!_abort && isConnected) _notes.add((Channel.logData, DumpEnd(id, f.length, getCrc32(f)).toBytes()));
  }
}

/// A made-up ski day for the practice stick.
Uint8List practiceLog({int session = 85, int records = 1420, DateTime? start}) {
  final t0 = start ?? DateTime.now().subtract(const Duration(hours: 3));
  final rng = Random(session);
  const modes = 6 | (2 << 3) | (1 << 5) | (2 << 7) | (1 << 10);
  final b = BytesBuilder();
  void rec(int type, int flags, int ts, [int p0 = 0, int p1 = 0, int p2 = 0]) =>
      b.add(RawRecord(type, flags, session, modes, ts, p0, p1, p2).toBytes());
  rec(1, 1, 100, 0, 3, 20261228);
  rec(2, 0, 2000, t0.millisecondsSinceEpoch ~/ 1000, t0.timeZoneOffset.inSeconds);
  var ts = 2000;
  for (var i = 2; i < records; i++) {
    ts += 2500;
    if (i.isEven) {
      final batt = 98 - 14 * i ~/ records;
      rec(14, 0x31, ts, 3980 | (batt << 16) | (120 << 24), (0xC4 | (0xBC << 8) | (7 << 16) | (99 << 24)).toSigned(32),
          120 | (40 << 12) | (60 << 22));
    } else if (i % 7 == 0) {
      rec(5, rng.nextInt(2) | 2, ts, 180, 480);
    } else if (i % 41 == 0) {
      rec(6, 3, ts, 200, 1200);
    } else {
      rec(4, rng.nextInt(2) | 2, ts, 300 + rng.nextInt(900), 700 | (500 << 16));
    }
  }
  return b.toBytes();
}
