import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_blue_plus/flutter_blue_plus.dart';

import '../core/protocol.dart';
import 'transport.dart';

/// The real stick, through iOS Bluetooth.
///
/// UW may use flutter_blue_plus under its nonprofit and education terms.
class BleTransport implements StickTransport {
  final _up = StreamController<String>.broadcast();
  final _down = StreamController<String>.broadcast();
  final _failed = StreamController<String>.broadcast();
  final _armed = <String>{};
  final _notes = StreamController<(Channel, Uint8List)>.broadcast();
  final _watching = <String, StreamSubscription<BluetoothConnectionState>>{};
  final _noteSubs = <StreamSubscription<List<int>>>[];
  final _chars = <Channel, BluetoothCharacteristic>{};
  BluetoothDevice? _device;
  String? _settingUp;

  /// Must run before any other Bluetooth call, so iOS can relaunch the app
  /// for a waiting connection.
  static Future<BleTransport> start() async {
    await FlutterBluePlus.setOptions(restoreState: true, showPowerAlert: false);
    return BleTransport();
  }

  @override
  bool get isPractice => false;

  @override
  Stream<PhoneBluetooth> get bluetooth => FlutterBluePlus.adapterState.map((s) => switch (s) {
        BluetoothAdapterState.on => PhoneBluetooth.on,
        BluetoothAdapterState.off => PhoneBluetooth.off,
        BluetoothAdapterState.unauthorized => PhoneBluetooth.denied,
        _ => PhoneBluetooth.unknown,
      });

  @override
  Stream<String> get connected => _up.stream;
  @override
  Stream<String> get disconnected => _down.stream;
  @override
  Stream<String> get setUpFailed => _failed.stream;
  @override
  Stream<(Channel, Uint8List)> get notifications => _notes.stream;

  @override
  Stream<List<FoundStick>> scan(Duration timeout) async* {
    await FlutterBluePlus.startScan(withServices: [Guid(serviceUuid)], timeout: timeout);
    yield* FlutterBluePlus.scanResults
        .map((r) => [for (final s in r) FoundStick(s.device.remoteId.str, _idFrom(s.advertisementData.advName))])
        .timeout(timeout, onTimeout: (sink) => sink.close());
  }

  /// `SkiGuide-A3F2` gives `A3F2`.
  static String _idFrom(String advName) => advName.split('-').last;

  @override
  Future<void> stopScan() => FlutterBluePlus.stopScan();

  void _watch(BluetoothDevice d) {
    _watching[d.remoteId.str] ??= d.connectionState.listen((s) {
      if (s == BluetoothConnectionState.connected) {
        // A failure here has already been handled by disconnecting.
        _setUp(d).ignore();
      } else if (_device?.remoteId == d.remoteId) {
        _clear();
        _down.add(d.remoteId.str);
      }
    });
  }

  void _clear() {
    for (final s in _noteSubs) {
      s.cancel();
    }
    _noteSubs.clear();
    _chars.clear();
    _device = null;
  }

  Future<void>? _setUpWork;

  /// Finds the service and subscribes. The first subscription makes iOS show
  /// its pairing request when the phone is new.
  Future<void> _setUp(BluetoothDevice d) {
    if (_settingUp == d.remoteId.str && _setUpWork != null) return _setUpWork!;
    if (_device?.remoteId == d.remoteId) return Future.value();
    _settingUp = d.remoteId.str;
    return _setUpWork = _doSetUp(d).whenComplete(() {
      _settingUp = null;
      _setUpWork = null;
    });
  }

  Future<void> _doSetUp(BluetoothDevice d) async {
    try {
      final service = (await d.discoverServices()).firstWhere((s) => s.uuid == Guid(serviceUuid),
          orElse: () => throw const ProtocolError('this device is not a ski guide stick'));
      // Reading STATUS first makes iOS ask to pair a new phone. Subscribing alone
      // would not: the stick's Bluetooth library lets anyone subscribe.
      final status = service.characteristics.firstWhere((x) => x.uuid == Guid(Channel.status.uuid),
          orElse: () => throw const ProtocolError('stick has no status channel'));
      // Long enough to answer the iOS pairing request with VoiceOver and Braille.
      if ((await status.read(timeout: 60)).isEmpty) throw NotPaired();
      for (final c in Channel.values) {
        final ch = service.characteristics.firstWhere((x) => x.uuid == Guid(c.uuid),
            orElse: () => throw ProtocolError('stick has no ${c.name} channel'));
        _chars[c] = ch;
        _noteSubs.add(ch.onValueReceived.listen((v) {
          if (!_reading.contains(c)) _notes.add((c, Uint8List.fromList(v)));
        }));
        await ch.setNotifyValue(true);
      }
      _device = d;
      _up.add(d.remoteId.str);
    } catch (e) {
      _clear();
      // This also cancels the waiting connection, so ask iOS for it again.
      await d.disconnect().catchError((_) {});
      if (_armed.contains(d.remoteId.str)) {
        _failed.add(d.remoteId.str);
        reconnectWhenSeen(d.remoteId.str).ignore();
      }
      final text = '$e'.toLowerCase();
      if (text.contains('encrypt') || text.contains('authent') || text.contains('pairing')) throw NotPaired();
      rethrow;
    }
  }

  @override
  Future<void> connect(String address) async {
    final d = BluetoothDevice.fromId(address);
    await d.connect(license: License.nonprofit, timeout: const Duration(seconds: 20), mtu: null);
    _watch(d);
    await _setUp(d);
  }

  @override
  Future<void> reconnectWhenSeen(String address) async {
    _armed.add(address);
    final d = BluetoothDevice.fromId(address);
    _watch(d);
    await d.connect(license: License.nonprofit, autoConnect: true, mtu: null);
  }

  @override
  Future<void> forget(String address) async {
    _armed.remove(address);
    await _watching.remove(address)?.cancel();
    if (_device?.remoteId.str == address) {
      _clear();
      _down.add(address);
    }
    await BluetoothDevice.fromId(address).disconnect();
  }

  @override
  Future<void> disconnect() async => _device?.disconnect();

  final _reading = <Channel>{};

  BluetoothCharacteristic _char(Channel c) => _chars[c] ?? (throw const ProtocolError('not connected'));

  @override
  Future<Uint8List> read(Channel c) async {
    final ch = _char(c);
    // onValueReceived also reports reads; do not treat those as changes.
    _reading.add(c);
    try {
      return Uint8List.fromList(await ch.read());
    } finally {
      _reading.remove(c);
    }
  }

  @override
  Future<void> write(Channel c, Uint8List data) => _char(c).write(data);
}
