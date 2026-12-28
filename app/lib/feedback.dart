import 'package:flutter/services.dart';

/// One buzz: starts at [atMs], lasts [forMs], strength 0–1.
typedef Pulse = ({int atMs, int forMs, double strength});

List<Pulse> _count(int n) => [for (var i = 0; i < n; i++) (atMs: i * 1000, forMs: 400, strength: 1)];

/// The v1 phone signals. IDs match the design doc.
enum PhoneSignal {
  connected('H2', 'Connected', 'App open only', 1),
  done('H1', 'Done', 'Settings saved or sync finished', 2),
  problem('H3', 'Problem', 'Sync failed or action refused', 5),
  searching('H4', 'Searching', 'Repeats every 2 seconds', 0);

  const PhoneSignal(this.id, this.label, this.meaning, this.count);
  final String id, label, meaning;

  /// Number of buzzes; 0 for the short search pulse.
  final int count;

  List<Pulse> get pattern => this == searching ? const [(atMs: 0, forMs: 120, strength: 1)] : _count(count);

  String get description => switch (count) {
        0 => '1 short pulse. $meaning',
        1 => '1 buzz. $meaning',
        _ => '$count buzzes. $meaning',
      };
}

/// Ways to buzz a locked phone. Compared on an iPhone 14, 2026-12-28:
/// notifications 1 or 2 s apart were felt as one buzz, 4 s apart were separate,
/// and direct vibration 1 s apart was separate.
enum LockedBuzz {
  /// Used for the real signals. The app must be running, which it is just after
  /// a sync or a dropped connection.
  direct('Direct vibration, 1 second apart', 1),

  /// Backup if iOS stops [direct] when Bluetooth, not a person, woke the app.
  notify('Notifications, 4 seconds apart', 4);

  const LockedBuzz(this.label, this.gapS);
  final String label;
  final int gapS;
}

abstract class Feedback {
  /// Plays the pattern now, [times] times, 2 s apart. Works only while the app
  /// is open.
  Future<void> play(PhoneSignal s, {int times = 1});

  /// Buzzes a locked phone [PhoneSignal.count] times.
  Future<void> buzzLocked(PhoneSignal s, String text,
      {Duration after = Duration.zero, LockedBuzz how = LockedBuzz.direct});

  /// Asks for notification permission, needed only by [LockedBuzz.notify].
  Future<bool> allowNotifications();
  Future<void> openSettings();
}

/// Implemented in ios/Runner/FeedbackPlugin.swift.
class PhoneFeedback implements Feedback {
  static const _channel = MethodChannel('ski_guide/feedback');

  Future<T?> _call<T>(String m, [Object? args]) async {
    try {
      return await _channel.invokeMethod<T>(m, args);
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }

  @override
  Future<void> play(PhoneSignal s, {int times = 1}) => _call<void>('play', [
        for (var i = 0; i < times; i++)
          for (final p in s.pattern) {'at': p.atMs / 1000 + i * 2, 'for': p.forMs / 1000, 'strength': p.strength},
      ]);

  @override
  Future<void> buzzLocked(PhoneSignal s, String text,
          {Duration after = Duration.zero, LockedBuzz how = LockedBuzz.direct}) =>
      _call<void>('buzzLocked', {'count': s.count, 'text': text, 
        'after': after.inMilliseconds / 1000,
        'gap': how.gapS.toDouble(),
        'direct': how == LockedBuzz.direct,
      });

  @override
  Future<bool> allowNotifications() async => await _call<bool>('allowNotifications') ?? false;

  @override
  Future<void> openSettings() => _call<void>('openSettings');
}
