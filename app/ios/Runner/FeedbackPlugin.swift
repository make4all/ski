import AudioToolbox
import CoreHaptics
import Flutter
import UIKit
import UserNotifications

/// Buzz patterns while the app is open, and counted notification buzzes while
/// the phone is locked. The Dart side is lib/feedback.dart.
final class FeedbackPlugin: NSObject, FlutterPlugin {
  private var engine: CHHapticEngine?

  static func register(with registrar: FlutterPluginRegistrar) {
    let channel = FlutterMethodChannel(name: "ski_guide/feedback", binaryMessenger: registrar.messenger())
    registrar.addMethodCallDelegate(FeedbackPlugin(), channel: channel)
  }

  func handle(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
    switch call.method {
    case "play":
      do {
        try play(call.arguments as? [[String: Double]] ?? [])
        result(nil)
      } catch {
        engine = nil
        result(FlutterError(code: "haptics", message: error.localizedDescription, details: nil))
      }
    case "buzzLocked":
      let args = call.arguments as? [String: Any] ?? [:]
      let count = args["count"] as? Int ?? 0
      let after = args["after"] as? Double ?? 0
      let gap = args["gap"] as? Double ?? 1
      if args["direct"] as? Bool ?? false {
        vibrate(count: count, after: after, gap: gap)
        result(nil)
      } else {
        buzzLocked(count: count, text: args["text"] as? String ?? "", after: after, gap: gap, result: result)
      }
    case "allowNotifications":
      UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { ok, _ in
        DispatchQueue.main.async { result(ok) }
      }
    case "openSettings":
      if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
      result(nil)
    default:
      result(FlutterMethodNotImplemented)
    }
  }

  private func play(_ pulses: [[String: Double]]) throws {
    guard CHHapticEngine.capabilitiesForHardware().supportsHaptics else { return }
    if engine == nil {
      let e = try CHHapticEngine()
      e.playsHapticsOnly = true
      e.isAutoShutdownEnabled = true
      e.resetHandler = { [weak self] in self?.engine = nil }
      engine = e
    }
    let events = pulses.map { p -> CHHapticEvent in
      let length = p["for"] ?? 0.1
      let parameters = [
        CHHapticEventParameter(parameterID: .hapticIntensity, value: Float(p["strength"] ?? 1)),
        CHHapticEventParameter(parameterID: .hapticSharpness, value: 0.5),
      ]
      return CHHapticEvent(
        eventType: length < 0.05 ? .hapticTransient : .hapticContinuous,
        parameters: parameters, relativeTime: p["at"] ?? 0, duration: length)
    }
    try engine?.start()
    let player = try engine?.makePlayer(with: CHHapticPattern(events: events, parameters: []))
    try player?.start(atTime: CHHapticTimeImmediate)
  }

  /// Vibrates without notifications. Works only while the app is running, so it
  /// asks iOS for a little background time. Tested on a locked iPhone 14.
  private func vibrate(count: Int, after: Double, gap: Double) {
    let app = UIApplication.shared
    var task = UIBackgroundTaskIdentifier.invalid
    let end = {
      if task != .invalid { app.endBackgroundTask(task) }
      task = .invalid
    }
    task = app.beginBackgroundTask(withName: "buzz", expirationHandler: end)
    for i in 0..<max(0, count) {
      DispatchQueue.main.asyncAfter(deadline: .now() + after + Double(i) * gap) {
        AudioServicesPlaySystemSound(kSystemSoundID_Vibrate)
      }
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + after + Double(count) * gap, execute: end)
  }

  /// Backup way. iOS merges notifications less than about 4 s apart into one buzz.
  /// All are handed to iOS at once, so they arrive even if the app is suspended.
  private func buzzLocked(count: Int, text: String, after: Double, gap: Double, result: @escaping FlutterResult) {
    let center = UNUserNotificationCenter.current()
    let batch = UUID().uuidString
    let group = DispatchGroup()
    var failure: Error?
    for i in 0..<max(0, count) {
      let content = UNMutableNotificationContent()
      content.title = "Ski Guide"
      content.body = text
      content.sound = .default
      let trigger = UNTimeIntervalNotificationTrigger(timeInterval: after + 0.1 + Double(i) * gap, repeats: false)
      group.enter()
      center.add(UNNotificationRequest(identifier: "\(batch)-\(i)", content: content, trigger: trigger)) { error in
        DispatchQueue.main.async {
          failure = failure ?? error
          group.leave()
        }
      }
    }
    group.notify(queue: .main) {
      result(failure.map { FlutterError(code: "notify", message: $0.localizedDescription, details: nil) })
    }
  }
}
