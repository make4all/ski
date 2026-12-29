import 'dart:async';

import 'package:flutter/foundation.dart';

import 'core/log_record.dart';
import 'core/protocol.dart';
import 'data/log_store.dart';
import 'feedback.dart';
import 'link/stick_client.dart';
import 'link/sync_engine.dart';
import 'link/transport.dart';

enum LinkPhase { off, searching, connecting, connected }

/// All app state. The screens only read this and call its methods.
class AppModel extends ChangeNotifier {
  AppModel({
    required this.transport,
    required this.store,
    required this.feedback,
    this.announce,
    this.searchTime = const Duration(seconds: 60),
    this.secondTry = const Duration(seconds: 8),
    SyncEngine Function(StickClient, LogStore)? engine,
  }) {
    client = StickClient(transport);
    _engine = (engine ?? SyncEngine.new)(client, store);
  }

  final StickTransport transport;
  final LogStore store;
  final Feedback feedback;
  final Duration searchTime;

  /// How long a failed first connection may take to come good.
  final Duration secondTry;

  /// Sends text to VoiceOver and the Braille display.
  void Function(String text)? announce;

  late final StickClient client;
  late final SyncEngine _engine;
  final _subs = <StreamSubscription<Object?>>[];

  LinkPhase phase = LinkPhase.off;
  PhoneBluetooth bluetooth = PhoneBluetooth.unknown;
  StickInfo? info;

  /// Address of the stick last connected.
  String? _address;

  /// When this phone last set the stick's clock, on connecting.
  DateTime? clockSetAt;

  /// This connection has fetched every log.
  bool _gotAll = false;
  StickStatus? status;
  StickConfig? config;
  List<FoundStick> found = [];
  List<LogDay> days = [];
  Map<String, Object>? lastHeartbeat;
  int skierReboots = 0;

  /// Percent while syncing, otherwise null.
  int? syncPercent;
  bool saving = false;

  /// True while the app is on screen. When false, only locked-phone buzzes work.
  bool _onScreen = true;
  bool get onScreen => _onScreen;
  set onScreen(bool v) {
    _onScreen = v;
    // iOS may pause the app soon, so do not leave this to the timer.
    if (!v && (_rearm?.isActive ?? false)) _reconnectAll();
  }

  /// Always visible, so an announcement can be reread.
  String statusLine = 'Not connected';

  bool _expectDrop = false, _skiing = false, _syncOnConnect = false;
  bool _pairing = false;
  StreamSubscription<List<FoundStick>>? _scan;
  Timer? _tick, _giveUp, _rearm, _failure;

  bool get isConnected => phase == LinkPhase.connected;
  bool get needsRole => isConnected && info?.myRole == PhoneRole.unset;
  bool get needsName => isConnected && _justPaired && (info?.name.isEmpty ?? false);
  bool _justPaired = false;

  Map<String, dynamic> get _paired =>
      (store.settings['paired'] ??= <String, dynamic>{}) as Map<String, dynamic>;

  /// Sticks this phone is paired with: address to name.
  void _rememberName(String address) {
    _paired[address] = info!.label;
    ((store.settings['names'] ??= <String, dynamic>{}) as Map)[info!.stickId] = info!.label;
  }

  /// The name of a stick seen before, or its ID. Kept after unpairing, for its logs.
  String stickLabel(String stickId) => '${(store.settings['names'] as Map?)?[stickId] ?? stickId}';

  Map<String, String> get pairedSticks => _paired.map((k, v) => MapEntry(k, '$v'));

  DateTime? get lastSync => DateTime.tryParse('${store.settings['lastSync']}');

  Future<void> start() async {
    _subs
      ..add(transport.bluetooth.listen(_onBluetooth))
      ..add(transport.connected.listen(_onConnected))
      ..add(transport.disconnected.listen((_) => _onDropped()))
      ..add(transport.setUpFailed.listen(_onSetUpFailed))
      ..add(client.statusChanges.listen((s) {
        status = s;
        if (s.skiingResumed) _skiing = true;
        notifyListeners();
      }))
      ..add(client.configChanges.listen((c) {
        final changed = config != null && c != config;
        config = c;
        if (changed && !saving) _say('Settings changed on other phone');
        notifyListeners();
      }));
    // Ask iOS for these first: it may have relaunched the app for one of them.
    _reconnectAll();
    final last = lastSync;
    if (last != null) statusLine = 'Synced ${clock(last)}';
    await refreshDays();
  }

  // --- Messages and buzzes ---

  void _say(String text) {
    statusLine = text;
    announce?.call(text);
    notifyListeners();
  }

  /// Recent results with their buzzes and exact reasons, newest first. Shown in
  /// Diagnostics.
  List<Map<String, dynamic>> get history => ((store.settings['history'] ?? const []) as List).cast();

  void _note(String text, {int buzzes = 0, String? why}) {
    store.settings['history'] = [
      {
        'at': DateTime.now().toIso8601String(),
        'text': text,
        'buzzes': buzzes,
        'locked': !onScreen,
        'why': ?why,
      },
      ...history.take(39),
    ];
    store.saveIndex().ignore();
  }

  /// A waiting connection often fails once and works on the next try, a second
  /// or two later. Report it only if that does not happen: a locked phone must
  /// buzz one result.
  void _onSetUpFailed(String why) {
    _note('First try failed, trying again', why: why);
    _failure?.cancel();
    _failure = Timer(secondTry, () => _signal(PhoneSignal.problem, 'Sync failed. Logs are safe on stick', why: why));
  }

  void _signal(PhoneSignal s, String text, {String? why}) {
    _failure?.cancel();
    _note(text, buzzes: onScreen || s != PhoneSignal.connected ? s.count : 0, why: why);
    _say(text);
    if (onScreen) {
      feedback.play(s);
    } else if (s != PhoneSignal.connected) {
      // A locked phone buzzes only the result, so counts never run together.
      feedback.buzzLocked(s, text);
    }
  }

  Timer? _pocket;

  /// Buzzes a locked phone after a wait. What to do, and when it is over, stay
  /// in the status banner: an announcement alone is easy to miss in Braille.
  Future<void> pocketTest(PhoneSignal s, {required Duration after, LockedBuzz how = LockedBuzz.direct}) async {
    _pocket?.cancel();
    await feedback.buzzLocked(s, '${s.label} test', after: after, how: how);
    final text = 'Pocket test. Lock the phone now. ${s.count} buzzes in ${after.inSeconds} seconds';
    _say(text);
    _pocket = Timer(after + Duration(milliseconds: (how.gapS * s.count * 1000).round() + 1000), () {
      // Leave newer news alone.
      if (statusLine == text) _say('Pocket test over. You should have felt ${s.count} buzzes');
    });
  }

  void _onBluetooth(PhoneBluetooth b) {
    bluetooth = b;
    if (b == PhoneBluetooth.off || b == PhoneBluetooth.denied) {
      _stopSearch();
      if (!isConnected) phase = LinkPhase.off;
      _say(b == PhoneBluetooth.off ? 'Bluetooth off. Turn on in Settings' : 'Bluetooth denied. Open Settings');
    }
    notifyListeners();
  }

  // --- Finding and connecting ---

  // The stick connects after one press if it is asleep. Two always works, so that is all we teach.
  static const buttonHelp = 'Paired phone: press large side button twice. New phone: hold it 5 seconds';
  static const _notFoundHelp = 'Check the stick is on. $buttonHelp';
  static const _notPaired = 'Not paired. Hold large side button 5 seconds, then try again';

  Future<void> search() async {
    if (phase != LinkPhase.off) return;
    if (bluetooth == PhoneBluetooth.off || bluetooth == PhoneBluetooth.denied) {
      return _onBluetooth(bluetooth);
    }
    phase = LinkPhase.searching;
    found = [];
    // After a disconnect, paired sticks wait 70 s before they may reconnect. The user is asking now.
    if (_rearm?.isActive ?? false) _reconnectAll();
    _say('Searching for stick');
    feedback.play(PhoneSignal.searching);
    _tick = Timer.periodic(const Duration(seconds: 2), (_) {
      if (onScreen) feedback.play(PhoneSignal.searching);
    });
    _giveUp = Timer(searchTime, _notFound);
    _scan = transport.scan(searchTime).listen((sticks) {
      if (phase != LinkPhase.searching) return;
      // A paired stick connects by itself; only new ones need a choice.
      final fresh = sticks.where((s) => !_paired.containsKey(s.address)).toList();
      if (fresh.length == found.length) return;
      found = fresh;
      _say(fresh.length == 1
          ? 'Found stick ${fresh.first.stickId}. Pair?'
          : '${fresh.length} sticks found. Choose one');
    }, onError: (Object _) => _notFound());
  }

  void _notFound() {
    if (phase != LinkPhase.searching) return;
    _stopSearch();
    // Sticks already listed stay on screen so they can still be chosen.
    phase = LinkPhase.off;
    if (found.isEmpty) {
      _signal(PhoneSignal.problem, 'No stick found. $_notFoundHelp');
    } else {
      notifyListeners();
    }
  }

  void _stopSearch() {
    _tick?.cancel();
    _giveUp?.cancel();
    _scan?.cancel();
    _scan = null;
    transport.stopScan().ignore();
  }

  void cancelSearch() {
    if (phase != LinkPhase.searching) return;
    _stopSearch();
    phase = LinkPhase.off;
    found = [];
    _say('Not connected');
  }

  Future<void> pair(FoundStick s) async {
    _stopSearch();
    phase = LinkPhase.connecting;
    _pairing = true;
    _say('Pairing with stick ${s.stickId}');
    try {
      await transport.connect(s.address);
    } catch (e) {
      _pairing = false;
      phase = LinkPhase.off;
      found = [];
      _signal(PhoneSignal.problem,
          e is NotPaired ? _notPaired : 'Could not connect. $_notFoundHelp');
    }
  }

  Future<void> _onConnected(String address) async {
    _failure?.cancel();
    _stopSearch();
    final wasPairing = _pairing;
    _pairing = false;
    _expectDrop = _skiing = _gotAll = false;
    _address = address;
    phase = LinkPhase.connecting;
    found = [];
    notifyListeners();
    try {
      info = await client.info();
      await client.syncTime();
      clockSetAt = DateTime.now();
      status = await client.status();
      config = await client.config();
    } catch (_) {
      _expectDrop = true;
      await transport.disconnect().catchError((_) {});
      _reconnectLater();
      phase = LinkPhase.off;
      _signal(PhoneSignal.problem, wasPairing ? _notPaired : 'Connection failed. Logs are safe on stick');
      return;
    }
    phase = LinkPhase.connected;
    _justPaired = !_paired.containsKey(address);
    if (_paired[address] != info!.label || stickLabel(info!.stickId) != info!.label) {
      _rememberName(address);
      await store.saveIndex();
    }
    if (_justPaired) {
      transport.reconnectWhenSeen(address).ignore();
      _signal(PhoneSignal.connected,
          info!.name.isEmpty ? 'Paired with stick ${info!.stickId}' : 'Paired with ${info!.name}');
    } else {
      _signal(PhoneSignal.connected, 'Connected, ${info!.label}');
    }
    // On the slopes the phone is locked: sync, buzz the result, let go.
    if (!onScreen || _syncOnConnect) {
      _syncOnConnect = false;
      await sync();
    }
  }

  void _onDropped() {
    final wasBusy = syncPercent != null;
    if (phase == LinkPhase.off) return;
    phase = LinkPhase.off;
    status = null;
    config = null;
    if (_skiing) {
      _say('Disconnected. Guide is skiing');
    } else if (!_expectDrop && !wasBusy) {
      // During a sync, sync() reports the failure.
      _say('Not connected');
    }
    notifyListeners();
  }

  /// Ask iOS to connect to every paired stick whenever it next appears.
  void _reconnectAll() {
    _rearm?.cancel();
    for (final a in pairedSticks.keys) {
      transport.reconnectWhenSeen(a).ignore();
    }
  }

  /// Disconnecting on purpose also cancels the waiting connection. Ask for it
  /// again, but only once the stick has stopped searching (60 s), or this
  /// phone would reconnect at once.
  void _reconnectLater() {
    _rearm?.cancel();
    _rearm = Timer(const Duration(seconds: 70), _reconnectAll);
  }

  Future<void> disconnect() async {
    _expectDrop = true;
    await client.finish(complete: _gotAll).catchError((_) {});
    await transport.disconnect().catchError((_) {});
    _reconnectLater();
    if (phase != LinkPhase.off) _onDropped();
    _say('Not connected');
  }

  // --- Setup ---

  Future<void> setRole(PhoneRole role) => _do('Saved to stick', () async {
        await client.setRole(role);
        info = await client.info();
      });

  Future<void> setName(String name) => _do('Saved to stick', () async {
        await client.setName(name);
        info = await client.info();
        _rememberName(_address!);
        _justPaired = false;
        await store.saveIndex();
      });

  void skipName() {
    _justPaired = false;
    notifyListeners();
  }

  Future<void> forgetPhone(int slot) async {
    if (slot != info?.ownSlot) {
      return _do('Phone removed', () async {
        await client.forgetPhone(slot);
        info = await client.info();
      });
    }
    // The stick now drops this phone. Forget the stick too, or iOS would keep
    // reconnecting to a stick that refuses it.
    try {
      await client.forgetPhone(slot);
    } on ProtocolError catch (e) {
      return _refused(e.ack);
    } catch (_) {
      return _refused(null);
    }
    await forgetStick(_address!);
  }

  Future<void> forgetStick(String address) async {
    if (address == _address) _expectDrop = true;
    await transport.forget(address).catchError((_) {});
    _paired.remove(address);
    await store.saveIndex();
    _say('Stick removed. Also remove it in iPhone Bluetooth settings');
  }

  Future<void> _do(String done, Future<void> Function() work) async {
    try {
      await work();
      _signal(PhoneSignal.done, done);
    } on ProtocolError catch (e) {
      _refused(e.ack);
    } catch (_) {
      _refused(null);
    }
  }

  void _refused(Ack? a) => _signal(
      PhoneSignal.problem,
      switch (a) {
        Ack.locked => 'Settings locked',
        Ack.notStopped => 'Save failed. Stop skiing first',
        _ => 'Save failed',
      });

  // --- Settings ---

  Future<void> save(StickConfig next) async {
    if (!isConnected || saving || next == config) return;
    saving = true;
    notifyListeners();
    try {
      final ack = await client.saveConfig(next);
      if (ack == Ack.ok) {
        config = await client.config();
        _signal(PhoneSignal.done, 'Saved to stick');
      } else {
        _refused(ack);
      }
    } catch (_) {
      _refused(null);
    } finally {
      saving = false;
      notifyListeners();
    }
  }

  /// The demo and the link-loss test need the skier radio, so the stick
  /// answers, then drops the phone.
  Future<void> runOnStick(int command) async {
    _expectDrop = true;
    try {
      final r = await client.ask(CmdWriter(command).done());
      if (r.code == Ack.ok) {
        _signal(PhoneSignal.done, 'Started. Phone disconnects while it runs');
      } else {
        _expectDrop = false;
        _signal(PhoneSignal.problem, r.code == Ack.locked ? 'Settings locked' : 'Refused. Stop skiing first');
      }
    } catch (_) {
      _expectDrop = false;
      _signal(PhoneSignal.problem, 'Not started');
    }
  }

  // --- Sync ---

  Future<void> sync() async {
    if (syncPercent != null) return;
    if (!isConnected) {
      _syncOnConnect = true;
      return search();
    }
    final role = info!.myRole;
    if (role == PhoneRole.unset) return _say('Choose whose phone this is first');
    syncPercent = 0;
    _gotAll = false;
    _say('Syncing');
    var milestone = 25;
    try {
      final n = await _engine.run(info!.stickId, role, (p) {
        if (p == syncPercent) return;
        syncPercent = p;
        if (p >= milestone && p < 100) {
          final passed = p ~/ 25 * 25;
          milestone = passed + 25;
          _say('$passed%');
        }
        notifyListeners();
      });
      _gotAll = true;
      store.settings['lastSync'] = DateTime.now().toIso8601String();
      await store.saveIndex();
      await refreshDays();
      if (isConnected) status = await client.status().catchError((_) => status!);
      syncPercent = null;
      _signal(PhoneSignal.done, n == 0 ? 'Sync done, nothing new' : 'Sync done, ${thousands(n)} records');
    } on SyncFailed catch (e) {
      syncPercent = null;
      _signal(PhoneSignal.problem,
          '${_skiing ? 'Guide is skiing. ' : ''}Sync failed at ${e.percent}%. Logs are safe on stick',
          why: e.reason);
    } catch (e) {
      syncPercent = null;
      _signal(PhoneSignal.problem, 'Sync failed. Logs are safe on stick', why: '$e');
    } finally {
      syncPercent = null;
      notifyListeners();
    }
    if (!onScreen && isConnected) {
      _expectDrop = true;
      await client.finish(complete: _gotAll).catchError((_) {});
    }
  }

  // --- Saved logs ---

  Future<void> refreshDays() async {
    days = await store.days();
    lastHeartbeat = null;
    skierReboots = 0;
    if (days.isNotEmpty) {
      final log = days.first.decode();
      if (log.heartbeats.isNotEmpty) lastHeartbeat = log.heartbeats.last;
      skierReboots = log.events.where((e) => e['subtype'] == _reboot).length;
    }
    notifyListeners();
  }

  static const _reboot = 'SKIER_REBOOT';

  Future<void> deleteDay(LogDay d) async {
    await store.deleteDay(d);
    await refreshDays();
    _signal(PhoneSignal.done, 'Deleted ${dayName(d.day)}');
  }

  Future<void> exported(LogDay d) async {
    await store.markExported(d);
    await refreshDays();
    _signal(PhoneSignal.done, 'Exported ${dayName(d.day)}');
  }

  void reportProblem(String text) => _signal(PhoneSignal.problem, text);

  @override
  void dispose() {
    _stopSearch();
    _rearm?.cancel();
    _failure?.cancel();
    _pocket?.cancel();
    for (final s in _subs) {
      s.cancel();
    }
    client.dispose();
    super.dispose();
  }
}

String thousands(int n) => '$n'.replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+$)'), (m) => '${m[1]},');

String clock(DateTime t) =>
    '${t.hour % 12 == 0 ? 12 : t.hour % 12}:${t.minute.toString().padLeft(2, '0')} ${t.hour < 12 ? 'AM' : 'PM'}';

const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/// `2026-12-28` gives `Dec 28`.
String dayName(String day, {bool year = false}) {
  final p = day.split('-');
  return '${_months[int.parse(p[1]) - 1]} ${int.parse(p[2])}${year ? ', ${p[0]}' : ''}';
}

String kilobytes(int bytes) => bytes < 1024 ? '$bytes B' : '${(bytes / 1024).round()} KB';

int recordsIn(int bytes) => bytes ~/ recordSize;
