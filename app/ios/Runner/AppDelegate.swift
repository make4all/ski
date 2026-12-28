import Flutter
import UIKit

@main
@objc class AppDelegate: FlutterAppDelegate {
  /// Started here, not with the first screen: iOS can relaunch the app in the
  /// background for a waiting Bluetooth connection, when there is no screen.
  let flutterEngine = FlutterEngine(name: "ski_guide", project: nil, allowHeadlessExecution: true)

  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    flutterEngine.run()
    GeneratedPluginRegistrant.register(with: flutterEngine)
    if let registrar = flutterEngine.registrar(forPlugin: "FeedbackPlugin") {
      FeedbackPlugin.register(with: registrar)
    }
    return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }
}
