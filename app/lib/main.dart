import 'dart:async';
import 'dart:io';

import 'package:flutter/semantics.dart';
import 'package:flutter/widgets.dart';
import 'package:path_provider/path_provider.dart';

import 'app_model.dart';
import 'data/log_store.dart';
import 'feedback.dart';
import 'link/ble_transport.dart';
import 'link/practice_transport.dart';
import 'link/transport.dart';
import 'ui/app.dart';

/// `flutter run --dart-define=PRACTICE=true` uses a pretend stick.
const _practice = bool.fromEnvironment('PRACTICE');

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final StickTransport transport = _practice
      ? PracticeTransport(frameDelay: const Duration(milliseconds: 40), files: {
          1: practiceLog(records: 900),
          2: practiceLog(session: 86, records: 520, start: DateTime.now().subtract(const Duration(hours: 1))),
        })
      : await BleTransport.start();
  // Documents shows in the Files app, so it holds only exports. The app's own files stay out of reach.
  const folder = _practice ? 'practice' : 'logs';
  final docs = await getApplicationDocumentsDirectory(), private = await getApplicationSupportDirectory();
  final store = LogStore(await moveStore(Directory('${docs.path}/$folder'), Directory('${private.path}/$folder')));
  await store.load();
  final model = AppModel(transport: transport, store: store, feedback: PhoneFeedback());
  model.announce = (text) {
    final view = WidgetsBinding.instance.platformDispatcher.views.firstOrNull;
    if (view != null && model.onScreen) {
      SemanticsService.sendAnnouncement(view, text, TextDirection.ltr);
    }
  };
  model.onScreen = WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed;
  AppLifecycleListener(onStateChange: (s) => model.onScreen = s == AppLifecycleState.resumed);
  unawaited(model.start());
  runApp(SkiGuideApp(model: model));
}
