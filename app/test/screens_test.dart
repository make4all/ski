import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:ski_guide/app_model.dart';
import 'package:ski_guide/core/protocol.dart';
import 'package:ski_guide/data/log_store.dart';
import 'package:ski_guide/link/practice_transport.dart';
import 'package:ski_guide/ui/app.dart';

import 'sync_test.dart' show FakeFeedback;

void main() {
  late Directory dir;
  late PracticeTransport stick;
  late AppModel app;

  Future<void> open(WidgetTester t,
      {double text = 1, bool connect = true, bool sync = false, bool dark = false, PhoneRole role = PhoneRole.skier}) async {
    t.view
      ..physicalSize = const Size(390, 844) * 3
      ..devicePixelRatio = 3;
    t.platformDispatcher.textScaleFactorTestValue = text;
    t.platformDispatcher.platformBrightnessTestValue = dark ? Brightness.dark : Brightness.light;
    addTearDown(t.view.reset);
    addTearDown(t.platformDispatcher.clearAllTestValues);
    await t.runAsync(() async {
      dir = await Directory.systemTemp.createTemp('ski');
      stick = PracticeTransport(files: {1: practiceLog()})
        ..name = 'Primary'
        ..role = role;
      final store = LogStore(dir);
      await store.load();
      store.settings['paired'] = <String, dynamic>{PracticeTransport.address: 'Primary'};
      app = AppModel(transport: stick, store: store, feedback: FakeFeedback());
      await app.start();
      if (connect) {
        stick.pressSideButton();
        while (!app.statusLine.startsWith('Connected')) {
          await Future<void>.delayed(const Duration(milliseconds: 5));
        }
        await store.settled;
      }
      if (sync) await app.sync();
    });
    addTearDown(() {
      app.dispose();
      dir.deleteSync(recursive: true);
    });
    await t.pumpWidget(SkiGuideApp(model: app));
    await t.pumpAndSettle();
  }

  Future<void> tab(WidgetTester t, String name) async {
    await t.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text(name)));
    await t.pumpAndSettle();
  }

  testWidgets('home reads as the design doc says', (t) async {
    final h = t.ensureSemantics();
    await open(t);
    expect(find.bySemanticsLabel(RegExp(r'^Connected, Primary\n84% battery, stick\nSkier asleep')), findsOneWidget);
    expect(find.bySemanticsLabel('Sync logs, 1,420 new'), findsOneWidget);
    h.dispose();
  });

  testWidgets('settings read as the design doc says', (t) async {
    final h = t.ensureSemantics();
    await open(t);
    await tab(t, 'Settings');
    for (final label in [
      'Lock settings',
      'Steering, Rabbit 2',
      'Stop, front button. E-Stop, stick click',
      'E-Stop, both back buttons',
      'Speed cue, 2 motor split',
      'demo phone signals',
    ]) {
      expect(find.bySemanticsLabel(label), findsOneWidget, reason: label);
    }
    h.dispose();
  });

  testWidgets('silent fall detection always says logging only', (t) async {
    final h = t.ensureSemantics();
    await open(t);
    stick.otherPhoneSaves(const StickConfig(fall: 7, fallMax: 7));
    await t.pumpAndSettle();
    expect(find.text('Fall detection, logging only'), findsOneWidget);
    await tab(t, 'Settings');
    expect(find.bySemanticsLabel('Fall detection, logging only'), findsOneWidget);
    h.dispose();
  });

  testWidgets('SKI+FALL is not offered by a stick without it', (t) async {
    await open(t);
    await tab(t, 'Settings');
    await t.ensureVisible(find.text('Fall detection'));
    await t.pumpAndSettle();
    await t.tap(find.text('Fall detection'));
    await t.pumpAndSettle();
    expect(find.text('Freefall'), findsOneWidget);
    expect(find.textContaining('Ski fall'), findsNothing);
  });

  testWidgets('turning off IMU logging warns first', (t) async {
    await open(t);
    await tab(t, 'Settings');
    await t.ensureVisible(find.text('IMU logging'));
    await t.pumpAndSettle();
    await t.tap(find.text('IMU logging'));
    await t.pumpAndSettle();
    expect(find.text('Turn off IMU logging?'), findsOneWidget);
    await t.tap(find.text('Cancel'));
    await t.pumpAndSettle();
    expect(stick.stickConfig.logImu, isTrue);
  });

  testWidgets('a new phone is asked whose it is', (t) async {
    await open(t, role: PhoneRole.unset);
    expect(find.text('Whose phone is this?'), findsOneWidget);
    expect(find.textContaining('Sync logs'), findsNothing);
  });

  testWidgets('a pocket test keeps its instruction on screen, then says it is over', (t) async {
    await open(t);
    final said = <String>[];
    app.announce = said.add;
    await tab(t, 'Settings');
    await t.ensureVisible(find.text('Demo phone signals'));
    await t.pumpAndSettle();
    await t.tap(find.text('Demo phone signals'));
    await t.pumpAndSettle();
    final row = find.text('Pocket test, done');
    await t.ensureVisible(row);
    await t.pumpAndSettle();
    await t.tap(row);
    await t.pumpAndSettle();
    const start = 'Pocket test. Lock the phone now. 2 buzzes in 10 seconds';
    const over = 'Pocket test over. You should have felt 2 buzzes';
    expect(find.text(start), findsOneWidget);
    await t.pump(const Duration(seconds: 9));
    expect(find.text(start), findsOneWidget);
    await t.pump(const Duration(seconds: 6));
    expect(find.text(over), findsOneWidget);
    expect(said, [start, over]);
  });

  testWidgets('deleting a day just exported says so, and diagnostics shows the clock', (t) async {
    await open(t, sync: true);
    await tab(t, 'Logs');
    await t.tap(find.text('1,420 records, 33 KB\nStick Primary. Ready to export'));
    await t.pumpAndSettle();
    await t.runAsync(() => app.exported(app.days.single));
    await t.pumpAndSettle();
    final delete = find.textContaining('Delete ');
    await t.ensureVisible(delete);
    await t.pumpAndSettle();
    await t.tap(delete);
    await t.pumpAndSettle();
    expect(find.textContaining('They were exported.'), findsOneWidget);
    await t.tap(find.text('Cancel'));
    await t.pumpAndSettle();
    await t.pageBack();
    await t.pumpAndSettle();
    await tab(t, 'Home');
    await t.tap(find.byIcon(Icons.build_outlined));
    await t.pumpAndSettle();
    expect(find.textContaining('Clock last set'), findsOneWidget);
  });

  // Every screen, at normal and at the largest iPhone accessibility text size.
  for (final (text, dark) in [(1.0, false), (1.0, true), (3.1, false)]) {
    testWidgets('screens fit and meet contrast and target sizes, text x$text${dark ? ' dark' : ''}', (t) async {
      final h = t.ensureSemantics();
      await open(t, text: text, dark: dark, sync: true);
      Future<void> check(String where) async {
        expect(t.takeException(), isNull, reason: where);
        await expectLater(t, meetsGuideline(iOSTapTargetGuideline), reason: where);
        await expectLater(t, meetsGuideline(labeledTapTargetGuideline), reason: where);
        await expectLater(t, meetsGuideline(textContrastGuideline), reason: where);
      }

      await check('home');
      await tab(t, 'Settings');
      await check('settings');
      await t.drag(find.byType(SingleChildScrollView).first, const Offset(0, -900));
      await t.pumpAndSettle();
      await check('settings, scrolled');
      await t.ensureVisible(find.text('Demo phone signals'));
      await t.pumpAndSettle();
      await t.tap(find.text('Demo phone signals'));
      await t.pumpAndSettle();
      await check('signals');
      await t.pageBack();
      await t.pumpAndSettle();
      await tab(t, 'Logs');
      await check('logs');
      final row = find.text('1,420 records, 33 KB\nStick Primary. Ready to export');
      await t.ensureVisible(row);
      await t.pumpAndSettle();
      await t.tap(row);
      await t.pumpAndSettle();
      await check('day');
      await t.pageBack();
      await t.pumpAndSettle();
      await tab(t, 'Home');
      await t.tap(find.byIcon(Icons.build_outlined));
      await t.pumpAndSettle();
      await check('diagnostics');
      h.dispose();
    });
  }
}
