# Bench Test: Phone Bluetooth on the Guide Unit

**Status:** the firmware builds and its laptop tests pass. Tested on the spare guide unit on 2026-12-28; results are below, and an empty result means not done. **Do not ski with this firmware until every *Must pass* row passes.** The `main` branch is still the ski-tested code.

You need the guide unit, the skier unit (worn or on a table where you can hear the motors), both iPhones, and a laptop. Write the result next to each row.

## Before flashing

1. Pull the logs to the laptop: `make -C firmware logs-pull`, then `make -C firmware logs-clear`.
2. Install the one new library: `arduino-cli lib install "NimBLE-Arduino@2.6.1"`.
3. From the `flutter-app` branch: `make -C firmware flash T=guide`. The skier unit needs no new firmware.
4. Leave the serial monitor open. Bluetooth lines start with `PHONE:`.

The first start changes the four control settings to the Dec 26 values, once. Fall detection keeps its saved value.

To go back: `git switch main`, then flash the guide again. The old firmware reads the same settings, but not logs already closed into `/logs`, so pull the logs first.

## A. Skiing still works (Must pass)

| # | Do this | Expect | Result |
|---|---|---|---|
| A1 | Steer, Faster, Slower, Stop, E-Stop | Same as before the update | Pass, 12-28 (reported) |
| A2 | Leave it 2 minutes, then move the stick | Both units sleep, then both wake | Pass, 12-28: slept after 2 min, link back in 117 ms |
| A3 | While awake, press the side button once and wait 10 s | Screen asks `Both stopped?`. Steering keeps working. The skier feels nothing | Pass, 12-28 (earlier build) |
| A4 | Steer, then press the side button twice within 10 s | Low refusal tone. The skier link stays up | Pass, 12-28 (earlier build) |

## B. Bluetooth never gets in the way (Must pass)

| # | Do this | Expect | Result |
|---|---|---|---|
| B1 | Awake and linked: press the side button twice | The skier feels the sleep cue, **not** the link-lost alarm. Screen shows `BT READY` | Pass, 12-28: no alarm |
| B2 | With `BT READY` showing, push the stick. Repeat 10 times | Skier link back within 0.5 s. Serial shows `Bluetooth off (reason 0)`, then `skier link back in … ms (Bluetooth was on)`. That number must be 500 or less every time | Pass, 12-28: 18 pushes over all builds, 113–292 ms. 5 of them on the latest build, 113–222 ms |
| B3 | Same, during a download. Repeat 10 times | Same. The app says the guide is skiing | Partly, 12-28: at least one push during a download, 169 ms. Most were with the phone connected but idle |
| B4 | During a download, take the phone out of range or turn off its Bluetooth, and push the stick at the same moment. Repeat 5 times | Same. This is the slowest case | Not hit yet: the phone was already gone each time |
| B5 | Hold E-Stop while Bluetooth is on | E-Stop reaches the skier as soon as the link is back | Pass, 12-28 (reported fast) |
| B6 | Turn Bluetooth on and off 30 times | No restart, and B2 still passes afterwards | |
| B7 | Let Bluetooth time out, wait 1 minute on battery, move the stick | Normal wake | |
| B8 | With both units asleep, press the side button twice. Repeat 5 times with different gaps, up to 10 s | Bluetooth stays on every time. No restart. Pushing the stick turns it off | Partly, 12-28: double presses work awake. Different gaps while asleep not recorded |
| B9 | Bench build only: type `RESTART` with Bluetooth off, then again with it on | The stick starts normally and the skier link comes back both times | Bluetooth off: pass, 12-28. Bluetooth on: not done |

For B3 and B4 the logs must be large enough to take a while. A spare stick can be filled with made-up records: build with `-DSKI_BENCH_TOOLS` (`arduino-cli compile --build-property "compiler.cpp.extra_flags=-DSKI_BENCH_TOOLS"`), let both units fall asleep, and type `LOG FILL 40`. `LOG CLEAR` removes them. Never use that build for skiing.

If the stick ever prints `restarting`, write down what you were doing. It restarts on purpose if Bluetooth will not let go of the radio, because that brings the skier link back.

## C. Pairing and sync

| # | Do this | Expect | Result |
|---|---|---|---|
| C1 | Hold the side button 5 s, then pair the first phone in the app | iPhone asks to pair. The app shows the settings | Pass, 12-28 |
| C2 | Pair the second phone the same way | Both work | |
| C3 | Hold 5 s and try a third phone | Refused. Screen says `2 phones already` | |
| C4 | Without holding, try to connect a phone that is not paired | Refused | |
| C5 | Press the button once with both phones locked in pockets | Both sync, and each buzzes 2. The stick then plays a rising chime | One phone: pass, 12-28, about 11,800 records in 12 s, 2 buzzes. Two phones: not done |
| C6 | Compare an export with `make -C firmware logs-pull` from before the sync | Same records | |
| C7 | Interrupt a large download (B3), then sync again | It continues from where it stopped | Probably pass, 12-28: stopped at 95%, next sync took 6 s |
| C8 | Change a setting on one phone while the other is open | The other phone shows it. The stick keeps it after a restart | |
| C9 | Turn on the lock, then try to change a setting | Refused | Pass, 12-28 (reported) |
| C10 | App diagnostics: start the demo, then simulate link loss | Bluetooth turns off first, then it runs. Pushing the stick cancels it | Pass, 12-28: both ran |
| C11 | Repeat C5 after the phones have been locked for 2 hours | Same as C5 | |

## D. Battery

| # | Do this | Expect | Result |
|---|---|---|---|
| D1 | Asleep on battery for 1 hour after one sync | Same drain as before the update (about 0.6–0.7 %/min on two earlier long sleeps) | |
