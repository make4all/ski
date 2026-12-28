# Ski Guide phone app

iPhone app for the ski guide stick: settings, log sync and export. Plan: [`docs/flutter-app-plan.md`](../docs/flutter-app-plan.md). Bluetooth messages: [`docs/ble-protocol.md`](../docs/ble-protocol.md).

**The app and the stick's Bluetooth firmware have not been tested together yet.** Work through [`docs/ble-bench-test.md`](../docs/ble-bench-test.md) first. The practice stick needs no hardware.

## Set up (once)

1. Install Xcode from the App Store and open it once. Then run `sudo xcode-select -s /Applications/Xcode.app`.
2. Install Flutter: `brew install --cask flutter`. Run `flutter doctor` and fix anything it lists for iOS.
3. Open `ios/Runner.xcworkspace`. Under Runner > Signing & Capabilities, click **All** and choose your team. The app ID is `edu.create.sportic`.

## Run

```bash
cd app
flutter run --release --dart-define=PRACTICE=true   # practice stick, for trying screens, Braille and buzzes
flutter run --release                               # real stick
```

Use `--release` on a phone you will unplug: debug builds do not start from the home screen.

## Test

```bash
flutter analyze
flutter test
```

`test/parity_test.dart` checks that exports match `firmware/tools/pull_logs.py`. After changing the log format, run `python3 app/tool/make_golden.py` from the repository root.

## Where things are

- `lib/core`: log decoder, summary and Bluetooth message layouts
- `lib/link`: Bluetooth, the practice stick, and sync
- `lib/data`: saved logs and export
- `lib/app_model.dart`: app state, messages and buzzes
- `lib/ui`: screens
- `ios/Runner/FeedbackPlugin.swift`: buzz patterns and locked-phone buzzes
