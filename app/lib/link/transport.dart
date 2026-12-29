import 'dart:typed_data';

import '../core/protocol.dart';

enum PhoneBluetooth { unknown, on, off, denied }

class FoundStick {
  const FoundStick(this.address, this.stickId);

  /// iOS's private identifier for the stick on this phone.
  final String address;
  final String stickId;
}

/// The stick refused an encrypted read, so this phone is not paired with it.
class NotPaired implements Exception {}

/// Raw Bluetooth. Message contents are handled by `StickClient`.
abstract class StickTransport {
  /// True when this is the built-in practice stick, not real hardware.
  bool get isPractice;

  Stream<PhoneBluetooth> get bluetooth;

  /// Address of a stick that has just connected and is ready for messages.
  Stream<String> get connected;
  Stream<String> get disconnected;
  /// A paired stick connected but could not be made ready. Gives the reason.
  /// iOS has already been asked to connect again.
  Stream<String> get setUpFailed;
  Stream<(Channel, Uint8List)> get notifications;

  /// Sticks found so far. Ends after [timeout].
  Stream<List<FoundStick>> scan(Duration timeout);
  Future<void> stopScan();

  /// Connects to a new stick; success is reported on [connected].
  Future<void> connect(String address);

  /// Leaves a request with iOS to connect whenever this stick appears, even
  /// with the phone locked.
  Future<void> reconnectWhenSeen(String address);
  Future<void> forget(String address);
  Future<void> disconnect();

  Future<Uint8List> read(Channel c);
  Future<void> write(Channel c, Uint8List data);
}
