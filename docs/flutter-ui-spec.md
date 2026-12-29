# Ski Guide Flutter App — UI, Accessibility & Interaction Spec (v0.5)

> **Exact wording, haptic patterns and pairing steps live in the [design doc](https://claude.ai/artifact/Y3WPy1E62qY8tLXmzyMFjV)** and are awaiting the skier's review *(export into `docs/` in git once finalized)*. Where this spec and that doc differ, the design doc wins.
>
> **v1:** On-Command sync, settings, export, two paired phones. **v2:** Chairlift Burst, then live phone alerts. For the current StickS3 guide unit only.

## 1. Core Design Principles (DeafBlind-Accessible & Ski-Mountain Ready)

This app will be used by **both the guide and the skier (who is DeafBlind)**, so accessibility is a core architectural requirement—not an afterthought:

1. **Full Screen-Reader & Refreshable Braille Display Support (iOS VoiceOver + Android TalkBack):**
   - **Concise, front-loaded `Semantics` labels** optimized for 14–40 cell Braille displays (e.g., `"Sync logs, 1,420 new"`). VoiceOver adds the role and on/off state itself, so labels leave out words like "button".
   - **Grouped rows (`MergeSemantics`):** Every status card and settings row is a single logical focus stop so swiping or panning a Braille display never gets stuck on fragmented labels.
   - **Explicit roles & states:** Proper `header: true`, `button: true`, `toggled: ...`, `selected: ...`, and `enabled: ...` on all controls (including the `"Lock settings"` switch and disabled Control Mode rows).
   - **No ephemeral-only feedback:** Never rely on auto-dismissing snackbars/toasts alone. Every action (`Saved to StickS3`, `Sync complete`, `Error`) updates a **persistent status banner** on screen AND triggers `SemanticsService.announce` + a tactile haptic confirmation so a Braille user never misses it.
   - **Throttled progress announcements:** During log downloads, announce milestones (`25%`, `50%`, `75%`, `Complete`) rather than flooding VoiceOver/Braille every 100 ms.
2. **Haptic-First Phone Feedback (Never Audio-Only or Color-Only):**
   - Phone patterns must not feel like a different message on the skier's shirt. Current draft (IDs match the design doc):
     - **v1 — Done (H1):** 2 buzzes (S2).
     - **v1 — Phone connected (H2, app open only):** 1 buzz (S1). *Dropped for background auto-syncs on a locked phone so a quick sync never merges into a false error count.*
     - **v1 — Error / refused (H3):** 5 buzzes (S3).
     - **v1 — Searching (H4):** 1 short full-strength pulse (`120 ms`) every `2 s`. A light tick could not be felt (iPhone 14, 2026-12-28).
     - **v2 — Skier link lost (H5):** 5 fast strong pulses (`100 ms ON / 60 ms OFF`), repeating after `600 ms` until the link recovers or it is dismissed.
     - **v2 — Skier link back (H6):** 1 buzz, the same as phone connected.
     - **v2 — Low battery (H7; `< 20%` / `< 10%`):** strong → medium → weak, 3 times, matching the shirt's low-battery cue.
     - **v2 — Stick / button fault (H8):** 1 long (`600 ms`), 2 short, repeated 3 times.
   - **Locked phone (v1 and v2):** on the slopes the skier has only phone buzzes: no screen reader, Braille or sound. H4, H5, H7 and H8 apply only when the app is open. For background auto-syncs, `S1` (connect) is omitted and the phone buzzes only the final outcome using direct vibration about 1 s apart, not notifications, which iOS merges into one buzz: **2** = done (S2), **5** = problem (S3). With the app open, **1** = connected (S1), **2** = done (S2), **5** = problem (S3). v2 adds link lost as 1 buzz every second for 10 s (S4). Prototype on a locked iPhone first.
   - **Alerts-off state (v2):** when alerts cannot be delivered, say so in the status line (`"Alerts off. Stick not connected"`).
   - v2 alerts work in **Haptic Only** mode (default-friendly for DeafBlind users) or **Haptic + Audio** mode (siren/chime routed via `AVAudioSession` playback / Bluetooth helmet speakers).
3. **Glove-Friendly & Snow-Glare Readable:**
   - Minimum `56–64 pt` height for primary buttons and interactive rows, generous spacing, high-contrast WCAG AAA text (≥ 7:1), full Dynamic Type (`MediaQuery.textScaler`) support without clipped text, and automatic Dark Mode support.
4. **Zero State Ambiguity:**
   - Always clearly separate **Phone ↔ StickS3 (BLE)** from **StickS3 ↔ Skier (ESP-NOW)**.
5. **Skiing Always Wins:**
   - Bluetooth runs only while stopped in v1. Touching a skiing control disconnects the phone, and the app says why (`"Disconnected. Guide is skiing"`).
   - The stick itself refuses control changes and demos when locked or not stopped. The app shows the refusal; it is not the only safeguard.

### Pairing (Summary)

- **New phone (at home, with VoiceOver/Braille; the skier can do it alone):** choose Connect in the app, then hold the stick's large side button for `5 s` while stopped. No code to read. Up to two phones. iOS requires a tap to approve pairing. The app asks whose phone it is (skier or guide). Finish with a pocket check on the locked phone.
- **Paired phone (on the slopes, buzzes only):** the guide or skier presses the large side button twice while stopped. (Once is enough if the stick is asleep; extra presses do nothing. Only a skiing control turns Bluetooth off early.) Both locked phones reconnect, sync and buzz the result. If it does not connect there is no buzz, and the stick's screen tells the guide.
- **Stick name:** screens show the stick's name (e.g., `Primary`). Until it is named, they show the last 4 characters of its Bluetooth address (e.g., `A3F2`). The name is saved on the stick so both phones show it.
- **Connection state:** for background auto-syncs on a locked phone, `S1` is dropped — **2 buzzes** means synced and disconnected, and **5 buzzes** means a problem (including a dropped connection before sync finishes). With the app open, **1** = connected, **2** = done, **5** = problem. No check gesture in v1 (iPhone 14 has no Action button).
- **Two phones:** both can be connected at once and both can change settings. The latest save wins, and the other phone shows the change.

---

## 2. Tab 1: Home (Stick & Sync)

```text
+------------------------------------------+
|  Ski Guide                        [🔧]   |  <- "Diagnostics, button"
+------------------------------------------+
|  +------------------------------------+  |
|  |  Connected, Primary                |  |  <- Merged semantic card
|  |  Stick Battery: 84% (3.98V)  26°C  |  |
|  |  Skier Link:    Asleep (ESP-NOW)   |  |
|  |  Active Mode:   RABBIT2, FRONT M5, |  |
|  |                 2-MTR SPLIT        |  |
|  |  Fall:          Logging only       |  |  <- Always explicit while SKI+FALL is silent
|  +------------------------------------+  |
|                                          |
|  +------------------------------------+  |
|  |         [  SYNC LOGS NOW  ]        |  |  <- 64pt primary button
|  |    1,420 new records (34 KB)       |  |     (progress bar + CRC ✓)
|  +------------------------------------+  |
|                                          |
|  (When disconnected, primary button is:  |
|   [ CONNECT TO GUIDE STICK ]             |
|   "Stop, then press side button")        |  <- Large side button
|                                          |
|  +------------------------------------+  |
|  |  Logging: On-Command               |  |  <- 1-tap shortcut to Settings
|  |  IMU: ON                          >|  |
|  +------------------------------------+  |
|                                          |
|  Status: Last sync 11:42 AM · Time OK ✓  |  <- Persistent status line (liveRegion)
+------------------------------------------+
|   [ Home ]     [ Settings ]    [ Logs ]  |
+------------------------------------------+
```

---

## 3. Tab 2: Settings (Control, Alerts & Logging)

```text
+------------------------------------------+
|  Settings          [Connected: Primary]  |
+------------------------------------------+
|  +------------------------------------+  |
|  | Lock settings               [OFF]  |  |  <- Switch; stored and enforced on the stick
|  +------------------------------------+  |
|                                          |
|  CONTROL MODE (Saved on StickS3)         |  <- Semantic header
|  +------------------------------------+  |
|  | Steering Style         RABBIT2  >  |  |  <- Opens accessible radio list
|  | Fast merging rabbit (25ms taps)    |  |
|  +------------------------------------+  |
|  | Stop / E-Stop Btn     FRONT M5  >  |  |
|  | Stop: Front M5 · E-Stop: Stick Clk |  |
|  +------------------------------------+  |
|  | Both Back E-Stop            [ ON ] |  |
|  | Blue + Red squeezed together       |  |
|  +------------------------------------+  |
|  | Speed Cue          2-MTR SPLIT  >  |  |
|  | 2x lower=Faster · 1x upper=Slower  |  |
|  +------------------------------------+  |
|  | Fall Detection         SKI+FALL >  |  |  <- "Fall detection, logging only"
|  | Logging only, no alarm yet         |  |     until the plan's criteria are met
|  +------------------------------------+  |
|  |       Reset to Dec 26 Defaults     |  |  <- Confirmation dialog
|  +------------------------------------+  |
|                                          |
|  PHONE ALERTS (v2, Smart Continuous)     |  <- Semantic header
|  +------------------------------------+  |
|  | Alert Style                        |  |
|  | [ Haptic Only | Haptic + Audio ]   |  |  <- Never audio-only!
|  +------------------------------------+  |
|  | Skier Disconnect Alarm      [ ON ] |  |  <- H5
|  | Urgent phone buzz if link drops    |  |
|  +------------------------------------+  |
|  | Low Battery & Fault Alerts  [ ON ] |  |  <- H7 and H8
|  +------------------------------------+  |
|  | Feel phone buzzes               >  |  |  <- v1 shows H1–H4; v2 adds H5–H8
|  +------------------------------------+  |
|                                          |
|  DATA LOGGING & BATTERY                  |  <- Semantic header
|  +------------------------------------+  |
|  | Connection & Logging Mode          |  |
|  | On-Command                      >  |  |  <- v1: On-Command, Off
|  | <1%/day · Sync when you ask        |  |     v2 adds Burst, Smart Continuous
|  +------------------------------------+  |
|  | IMU Logging                 [ ON ] |  |  <- Warn before OFF: fall data stops too
|  | 20Hz peaks & >2.5g impacts         |  |
|  +------------------------------------+  |
|  | Commands (Steer/Speed/Stop) [ ON ] |  |
|  +------------------------------------+  |
|  | Heartbeats (5s)             [ ON ] |  |  <- Tap to pick 5s / 15s / 30s
|  +------------------------------------+  |
|  | System, faults, E-Stop   Always on |  |  <- Plain text, not a switch
|  +------------------------------------+  |
|  | Clear Stick Flash After Sync[ ON ] |  |  <- Only after the skier's phone has the logs
|  +------------------------------------+  |
+------------------------------------------+
|   [ Home ]     [ Settings ]    [ Logs ]  |
+------------------------------------------+
```

> **Accessibility detail:** **Connection & Logging Mode** is a full-width picker row (like Steering Style), not a segmented bar, so labels stay readable at large Dynamic Type sizes and on Braille displays, including when v2 brings it to 4 options.
> **"Feel phone buzzes"** lets both the skier and guide learn each pattern before hitting the snow.

---

## 4. Tab 3: Logs & Export

```text
+------------------------------------------+
|  Ski Logs                                |
+------------------------------------------+
|  +------------------------------------+  |
|  | Dec 28, 2026                 [↑]   |  |  <- "Export Dec 28 logs, button"
|  | 5,230 records · 112 KB             |  |
|  | Primary · RABBIT2 / 2-MTR SPLIT    |  |
|  | Status: Ready to export            |  |
|  +------------------------------------+  |
|                                          |
|  +------------------------------------+  |
|  | Dec 26, 2026                 [↑]   |  |
|  | 38,170 records · 184 KB (zip)      |  |
|  | Primary · Exported ✓               |  |
|  +------------------------------------+  |
+------------------------------------------+
|   [ Home ]     [ Settings ]    [ Logs ]  |
+------------------------------------------+
```

### Day Detail Screen
- Summary metrics card (Active time, Link %, Battery start→end, Max temp, Steer/Speed/Stop/E-Stop/Fall/Drop counts) formatted as clean accessible list rows.
- Primary 64 pt **"Export .zip (AirDrop / Share)"** button → native iOS Share Sheet (`ski_log.bin` + `events.csv` + `heartbeats.csv` + `summary.md`).
- Accessible plain-text preview of `summary.md`.
- Red **"Delete Day from iPhone"** button with confirmation dialog.

---

## 5. Diagnostics Sheet (Top-Right 🔧 Button on Home)

- **StickS3 Info:** Firmware version (`fw_tag`), Stick name and ID (`Primary`, `A3F2`), Flash used (`4% / 1.5 MB`), Battery mV, Die Temp, Last `TIME_SYNC`.
- **Skier Radio Health:** Last RSSI, RTT, delivery %, skier reboot count.
- **12-Cue Learning Walkthrough:** **"Start Skier Demo"** button (with explicit confirmation: *"Skier motors will buzz. Start only when stopped"*). The stick refuses it unless stopped. In v1 the phone disconnects while the demo runs, and the app says so first.
- **Test Link-Loss Alarm:** **"Simulate Link Loss"** button, with the same stopped-only rule and disconnect.
- **Manage Paired Sticks:** Rename sticks (e.g., `"Primary"`, `"Spare"`) or forget a device.
- **Manage Paired Phones:** Remove one of the two phones paired with this stick.
