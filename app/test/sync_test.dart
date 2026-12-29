import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:archive/archive.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ski_guide/app_model.dart';
import 'package:ski_guide/core/protocol.dart';
import 'package:ski_guide/data/log_store.dart';
import 'package:ski_guide/feedback.dart';
import 'package:ski_guide/link/practice_transport.dart';
import 'package:ski_guide/link/transport.dart';

class FakeFeedback implements Feedback {
  final open = <PhoneSignal>[], locked = <PhoneSignal>[];
  @override
  Future<void> play(PhoneSignal s, {int times = 1}) async => open.add(s);
  @override
  Future<void> buzzLocked(PhoneSignal s, String text, {Duration after = Duration.zero, LockedBuzz how = LockedBuzz.direct}) async => locked.add(s);
  @override
  Future<bool> allowNotifications() async => true;
  @override
  Future<void> openSettings() async {}
}

void main() {
  late Directory dir;
  late PracticeTransport stick;
  late LogStore store;
  late FakeFeedback buzz;
  late AppModel app;
  final said = <String>[];

  Future<void> make({Map<int, Uint8List>? files, PhoneRole role = PhoneRole.skier}) async {
    dir = await Directory.systemTemp.createTemp('ski');
    stick = PracticeTransport(files: files ?? {1: practiceLog(records: 300)})
      ..role = role
      ..name = 'Primary';
    store = LogStore(dir);
    await store.load();
    store.settings['paired'] = <String, dynamic>{PracticeTransport.address: 'Primary'};
    buzz = FakeFeedback();
    said.clear();
    app = AppModel(transport: stick, store: store, feedback: buzz, secondTry: const Duration(milliseconds: 150))
      ..announce = said.add;
    await app.start();
  }

  Future<void> until(bool Function() f) async {
    for (var i = 0; i < 400 && !f(); i++) {
      await Future<void>.delayed(const Duration(milliseconds: 5));
    }
    expect(f(), isTrue, reason: 'last status: ${app.statusLine}');
  }

  tearDown(() async {
    app.dispose();
    await store.settled;
    await dir.delete(recursive: true);
  });

  test('locked phone syncs by itself and buzzes only the result', () async {
    await make();
    app.onScreen = false;
    stick.pressSideButton();
    await until(() => buzz.locked.isNotEmpty && app.phase == LinkPhase.off);
    expect(buzz.locked, [PhoneSignal.done]);
    expect(buzz.open, isEmpty);
    expect(PhoneSignal.done.count, 2);
    expect(PhoneSignal.problem.count, 5);
    expect(stick.isConnected, isFalse, reason: 'Bluetooth must be off afterwards');
    expect(stick.commands, contains(Cmd.syncTime));
    expect(stick.files, isEmpty, reason: "the skier's phone has it, so the stick may delete it");
    expect(app.days.single.recordCount, 300);
  });

  test('a failed first try is not buzzed if the second works', () async {
    await make();
    app.onScreen = false;
    stick.failSetUp('timed out');
    await Future<void>.delayed(const Duration(milliseconds: 30));
    stick.pressSideButton();
    await until(() => buzz.locked.isNotEmpty && app.phase == LinkPhase.off);
    await Future<void>.delayed(const Duration(milliseconds: 250));
    expect(buzz.locked, [PhoneSignal.done]);
    expect(app.history.first['text'], startsWith('Sync done'));
    expect(app.history.first['buzzes'], 2);
    expect(app.history.last['why'], 'timed out');
  });

  test('repeated failed tries buzz the problem once', () async {
    await make();
    app.onScreen = false;
    stick.failSetUp('timed out');
    await Future<void>.delayed(const Duration(milliseconds: 60));
    stick.failSetUp('not encrypted');
    await until(() => buzz.locked.isNotEmpty);
    await Future<void>.delayed(const Duration(milliseconds: 250));
    expect(buzz.locked, [PhoneSignal.problem]);
    expect(app.history.first['why'], 'not encrypted');
    // The reasons survive a restart.
    final again = LogStore(dir);
    await again.load();
    expect((again.settings['history'] as List).length, app.history.length);
  });

  test('a drop keeps the logs, buzzes 5, and the next sync continues', () async {
    await make();
    final original = stick.files[1]!;
    stick.dropAfterFrames = 12;
    app.onScreen = false;
    stick.pressSideButton();
    await until(() => buzz.locked.isNotEmpty);
    expect(buzz.locked, [PhoneSignal.problem]);
    expect(app.statusLine, contains('Logs are safe on stick'));
    expect(stick.files, contains(1));

    stick.pressSideButton();
    await until(() => buzz.locked.length == 2 && app.phase == LinkPhase.off);
    expect(buzz.locked.last, PhoneSignal.done);
    expect(stick.offsetsAsked, [0, 12 * 240]);
    expect(app.days.single.data, original);
  });

  test('a damaged download is retried from the start', () async {
    await make();
    final original = stick.files[1]!;
    stick.corruptDownloads = 1;
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    expect(stick.offsetsAsked, [0, 0]);
    expect(app.days.single.data, original);
  });

  test('twice-damaged download fails and never tells the stick it was saved', () async {
    await make();
    stick.corruptDownloads = 2;
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    expect(buzz.open.last, PhoneSignal.problem);
    expect(stick.commands, isNot(contains(Cmd.clearLogs)));
    expect(stick.files, contains(1));
    expect(app.days, isEmpty);
  });

  test("the guide's phone never makes the stick delete logs", () async {
    await make(role: PhoneRole.guide);
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    expect(stick.guideHas, {1});
    expect(stick.files, contains(1));
    // A second sync downloads nothing again.
    await app.sync();
    expect(stick.offsetsAsked, [0]);
    expect(app.statusLine, 'Sync done, nothing new');
  });

  test('many files, and waiting for the other phone', () async {
    await make(files: {for (var i = 1; i <= 80; i++) i: practiceLog(session: i, records: 12)});
    stick.queueFirst = true;
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    expect(app.statusLine, 'Sync done, 960 records');
  });

  test('progress is announced each 25%', () async {
    await make(files: {1: practiceLog(records: 1000)});
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    expect(said.where((s) => s.endsWith('%')), ['25%', '50%', '75%']);
    expect(said.last, 'Sync done, 1,000 records');
  });

  test('locked stick refuses changes but can be unlocked', () async {
    await make();
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.save(app.config!.copyWith(locked: true));
    expect(app.statusLine, 'Saved to stick');
    await app.save(app.config!.copyWith(steer: 1));
    expect(app.statusLine, 'Settings locked');
    expect(buzz.open.last, PhoneSignal.problem);
    expect(stick.stickConfig.steer, 6);
    await app.save(app.config!.copyWith(locked: false));
    expect(app.config!.locked, isFalse);
  });

  test('a save from the other phone is shown and announced', () async {
    await make();
    stick.pressSideButton();
    await until(() => app.isConnected);
    stick.otherPhoneSaves(app.config!.copyWith(steer: 2));
    await until(() => app.config!.steer == 2);
    expect(said.last, 'Settings changed on other phone');
  });

  test('defaults leave fall detection alone until the stick has SKI+FALL', () async {
    await make();
    expect(const StickConfig(fall: 3, fallMax: 6).withDec26Controls().fall, 3);
    expect(const StickConfig(fall: 3, fallMax: 7).withDec26Controls().fall, 7);
  });

  test('skiing ends the connection with a reason', () async {
    await make();
    stick.pressSideButton();
    await until(() => app.isConnected);
    stick.drop(skiing: true);
    await until(() => app.phase == LinkPhase.off);
    expect(app.statusLine, 'Disconnected. Guide is skiing');
  });

  test('pairing a new phone', () async {
    await make(role: PhoneRole.unset);
    store.settings.remove('paired');
    await app.search();
    await until(() => app.found.isNotEmpty);
    expect(app.statusLine, 'Found stick A3F2. Pair?');
    await app.pair(app.found.single);
    await until(() => app.isConnected);
    expect(app.statusLine, 'Paired with Primary');
    expect(app.needsRole, isTrue);
    await app.sync();
    expect(stick.files, contains(1), reason: 'no sync until the phone has a role');
    await app.setRole(PhoneRole.skier);
    expect(app.needsRole, isFalse);
    expect(app.pairedSticks, {PracticeTransport.address: 'Primary'});
  });

  test('declined pairing explains what to do', () async {
    await make();
    store.settings.remove('paired');
    stick.declinePairing = true;
    await app.pair(const FoundStick('x', 'A3F2'));
    expect(app.phase, LinkPhase.off);
    expect(app.statusLine, startsWith('Not paired.'));
  });

  test('days survive a restart, export, and deletion without coming back', () async {
    await make(files: {
      1: practiceLog(session: 1, records: 50, start: DateTime(2026, 12, 26, 10)),
      2: practiceLog(session: 2, records: 60, start: DateTime(2026, 12, 27, 10)),
    }, role: PhoneRole.guide);
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    expect(app.days.map((d) => d.day), ['2026-12-27', '2026-12-26']);

    final again = LogStore(dir);
    await again.load();
    expect(await again.days(), hasLength(2));

    final (name, zip) = buildExport(app.days.last, DateTime(2026, 12, 28));
    expect(name, 'ski_A3F2_2026-12-26_095958.zip');
    final files = ZipDecoder().decodeBytes(zip).files.map((f) => f.name);
    expect(files, ['ski_log.bin', 'events.csv', 'heartbeats.csv', 'summary.md']);

    await app.deleteDay(app.days.first);
    expect(app.days.single.day, '2026-12-26');
    await app.sync();
    expect(app.days.single.day, '2026-12-26');
  });

  test('a session split across two files uses one time fix', () async {
    final whole = practiceLog(session: 5, records: 100, start: DateTime(2026, 12, 26, 10));
    await make(files: {1: whole.sublist(0, 24 * 40), 2: whole.sublist(24 * 40)});
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    final d = app.days.single;
    expect(d.data, whole);
    expect(d.timeKnown, isTrue);
    expect(d.decode().events.every((e) => e['wall_time'] != ''), isTrue);
  });

  test('a stick whose chip was erased never overwrites or hides older logs', () async {
    final old1 = practiceLog(session: 1, records: 50, start: DateTime(2026, 12, 20, 10));
    final old2 = practiceLog(session: 2, records: 60, start: DateTime(2026, 12, 21, 10));
    // Same file numbers, same sizes and same session numbers, a week later.
    final new1 = practiceLog(session: 1, records: 50, start: DateTime(2026, 12, 27, 10));
    final new2 = practiceLog(session: 2, records: 60, start: DateTime(2026, 12, 28, 10));
    await make(files: {1: old1, 2: old2}, role: PhoneRole.guide);
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();

    stick.files.addAll({1: new1, 2: new2});
    stick.guideHas.clear();
    await app.sync();
    expect(app.statusLine, 'Sync done, 110 records');
    final again = LogStore(dir);
    await again.load();
    final days = await again.days();
    expect({for (final d in days) d.day: d.data},
        {'2026-12-20': old1, '2026-12-21': old2, '2026-12-27': new1, '2026-12-28': new2});

    await app.sync();
    expect(app.statusLine, 'Sync done, nothing new');
    await app.deleteDay(app.days.firstWhere((d) => d.day == '2026-12-27'));
    expect(app.days.map((d) => d.day), ['2026-12-28', '2026-12-21', '2026-12-20']);
  });

  test('an index from an earlier app version still finds its files', () async {
    final log = practiceLog(session: 1, records: 50, start: DateTime(2026, 12, 20, 10));
    await make(files: {1: log}, role: PhoneRole.guide);
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    final index = File('${dir.path}/index.json');
    final j = jsonDecode(await index.readAsString()) as Map<String, dynamic>;
    for (final f in j['files'] as List) {
      (f as Map).remove('name');
      f.remove('era');
    }
    await index.writeAsString(jsonEncode(j));
    final again = LogStore(dir);
    await again.load();
    expect((await again.days()).single.data, log);
  });

  test('connecting again right after a disconnect looks for paired sticks', () async {
    await make();
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.disconnect();
    stick.armed.clear();
    await app.search();
    expect(stick.armed, [PracticeTransport.address]);
    stick.pressSideButton();
    await until(() => app.isConnected);
  });

  test('a failed sync tells the stick this phone still lacks logs', () async {
    await make(role: PhoneRole.guide);
    app.onScreen = false;
    stick.corruptDownloads = 2;
    stick.pressSideButton();
    await until(() => buzz.locked.isNotEmpty && app.phase == LinkPhase.off);
    expect(buzz.locked, [PhoneSignal.problem]);
    expect(stick.doneFlags, [1]);
    stick.pressSideButton();
    await until(() => buzz.locked.length == 2 && app.phase == LinkPhase.off);
    expect(buzz.locked.last, PhoneSignal.done);
    expect(stick.doneFlags, [1, 0]);
  });

  test('renaming one of two sticks updates that one', () async {
    await make();
    store.settings['paired'] = <String, dynamic>{'other': 'Spare', PracticeTransport.address: 'Primary'};
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.setName('Red');
    expect(app.pairedSticks, {'other': 'Spare', PracticeTransport.address: 'Red'});
  });

  test('removing this phone also forgets the stick', () async {
    await make();
    stick
      ..phones = [PhoneRole.skier, PhoneRole.skier]
      ..mySlot = 1;
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.forgetPhone(0);
    expect(app.statusLine, 'Phone removed');
    expect(app.pairedSticks, hasLength(1));
    await app.forgetPhone(1);
    expect(app.pairedSticks, isEmpty);
    expect(stick.forgotten, [PracticeTransport.address]);
    expect(app.phase, LinkPhase.off);
    expect(buzz.open, isNot(contains(PhoneSignal.problem)));
  });

  test('runs synced after an export make the day not exported again', () async {
    await make(files: {1: practiceLog(session: 1, records: 50, start: DateTime(2026, 12, 26, 10))}, role: PhoneRole.guide);
    stick.pressSideButton();
    await until(() => app.isConnected);
    await app.sync();
    await app.exported(app.days.single);
    expect(app.days.single.exported, isTrue);
    stick.files[2] = practiceLog(session: 2, records: 60, start: DateTime(2026, 12, 26, 14));
    await app.sync();
    expect(app.days.single.recordCount, 110);
    expect(app.days.single.exported, isFalse);
  });

  test('logs show the name of their stick, even after it is unpaired', () async {
    await make();
    expect(app.stickLabel('A3F2'), 'A3F2');
    stick.pressSideButton();
    await until(() => app.isConnected);
    expect(app.stickLabel('A3F2'), 'Primary');
    await app.setName('Red');
    await app.forgetStick(PracticeTransport.address);
    expect(app.stickLabel('A3F2'), 'Red');
  });
}
