# Stick ↔ Phone Bluetooth Protocol (version 1)

**Status:** implemented in the app ([`app/lib/core/protocol.dart`](../app/lib/core/protocol.dart)) and the stick firmware ([`ski_phone.h`](../firmware/libraries/SkiControl/src/ski_phone.h), [`phone_link.h`](../firmware/guide/phone_link.h)). **The two have not been tested together on real hardware yet:** see [`ble-bench-test.md`](ble-bench-test.md). Change this file, the app and the firmware together.

`app/lib/link/practice_transport.dart` is a stand-in stick that follows this file.

All numbers are little-endian. Rules for when Bluetooth may run (stopped only, any skiing control ends it) are in [`flutter-app-plan.md`](flutter-app-plan.md) §3 and §5.

## Service

- Advertised name: `SkiGuide-` plus the last 4 characters of the stick's address, such as `SkiGuide-A3F2`. The advertisement must include the service UUID, because iOS only finds the stick in the background that way.
- Every channel requires an encrypted, bonded connection.
- **The app must read `STATUS` before it subscribes to anything.** That read makes iOS ask to pair a new phone. The stick's Bluetooth library accepts a subscription without encryption, so subscribing first would not.
- The stick offers bonding only in the 60 s after a 5 s hold, and for one new phone. A phone that has not signed in within 10 s is disconnected.

| Channel | UUID | Properties |
|---|---|---|
| Service | `5d1a0001-7c3e-4b8f-9a52-3f6c2e8b1d70` | |
| `STATUS` | `5d1a0002-…` | Read, Notify |
| `CONFIG` | `5d1a0003-…` | Read, Write, Notify |
| `COMMAND` | `5d1a0004-…` | Write, Notify |
| `LOG_DATA` | `5d1a0005-…` | Notify |

## `STATUS` (24 bytes)

| Offset | Type | Meaning |
|---:|---|---|
| 0 | u8 | Protocol version, `1` |
| 1 | u8 | Bits: 0 skier linked, 1 sleeping, 2 settings locked, 3 stopped, 4 skiing resumed |
| 2 | u32 | `fw_tag` |
| 6 | u16 | Session |
| 8 | u8 | Battery %, `255` = unknown |
| 9 | u16 | Battery mV |
| 11 | u8 | Temperature: (°C + 40) × 2 |
| 12 | u32 | Flash used, bytes |
| 16 | u32 | Flash total, bytes |
| 20 | u32 | Records this phone does not have yet |

**Skiing resumed:** when a skiing control ends Bluetooth, the stick may send one last `STATUS` with bit 4 set so the app can say why. It must not wait for it: restoring the skier link comes first.

Notify at least every 5 s while a download is queued, so iOS keeps the app running.

## `CONFIG` (12 bytes)

| Offset | Meaning |
|---:|---|
| 0 | Protocol version, `1` |
| 1–5 | Steering, Stop button, E-Stop, speed cue, fall mode: the numbers used in `ski_plan_engine.h` |
| 6 | Log mode: 0 off, 1 on command (2 and 3 are kept for v2) |
| 7 | Log streams, bits: 0 IMU, 1 commands, 2 heartbeats |
| 8 | Heartbeat interval, seconds: 5, 15 or 30 |
| 9 | Clear after sync: 0 or 1 |
| 10 | Locked: 0 or 1 |
| 11 | Highest fall mode the firmware has. `6` today, `7` with `SKI+FALL`. Read only; ignored in writes |

A write is answered on `COMMAND` with code `0x20`. While locked, only a write that changes nothing but the lock is accepted. After a change, notify **both** phones with the new `CONFIG`, before sending the answer.

## `COMMAND`

Phone writes `[code, arguments…]`. The stick answers `[code | 0x80, result, payload…]`.

| Code | Command | Arguments | Answer payload |
|---|---|---|---|
| `0x01` | `SYNC_TIME` | i32 epoch s, i32 UTC offset s, u16 ms | |
| `0x02` | `LIST_FILES` | | See below |
| `0x03` | `DUMP_START` | u16 file, u32 byte offset | |
| `0x04` | `DUMP_ABORT` | | No answer needed |
| `0x05` | `CLEAR_LOGS` | u16 file, u32 size, u32 CRC-32 | |
| `0x06` | `START_DEMO` | | |
| `0x07` | `SIMULATE_LINK_LOSS` | | |
| `0x08` | `SET_NAME` | UTF-8, up to 20 bytes | |
| `0x09` | `SET_ROLE` | u8: 1 skier, 2 guide | |
| `0x0A` | `GET_INFO` | | See below |
| `0x0B` | `FORGET_PHONE` | u8 slot | |
| `0x0C` | `DONE` | optional u8: 1 = without every file | See below |
| `0x20` | Answer to a `CONFIG` write; never sent by the phone | | |

`0x08`–`0x0C` are additions to the table in the plan. They cover the stick name, phone role, paired phone list and "turn Bluetooth off now", which the plan describes without giving them a command.

**Results:** 0 ok, 1 not stopped, 2 locked, 3 bad request, 4 not found, 5 queued, 6 CRC mismatch, 7 not allowed, 8 failed.

**`GET_INFO` payload:** 2 bytes of ID (`A3 F2`), u8 this phone's role, u8 number of paired phones, one role byte for each, u8 name length, name, u8 this phone's slot (`0xFF` if none). Firmware from before 2026-12-28 evening leaves out the slot.

**`LIST_FILES` payload:** u8 total files, u8 index of the first entry, then 7 bytes for each: u16 file, u32 size, u8 bits (0 skier's phone has it, 1 guide's phone has it). Send several answers if they do not fit in one. First close the active log file if it is not empty.

**`CLEAR_LOGS` means "this phone has saved this file".** The stick checks size and CRC-32 and records it for that phone's role. It deletes the file only if **all** are true: the phone is the skier's, clear after sync is on, and no other phone is downloading it.

"Downloading it" includes a guide's phone that still may: files the guide's phone lacks are kept until that phone has finished, or until the 60 s window closes if it never connects.

**`CRC mismatch` for a file the phone saved earlier** means the stick reused the file number after its whole chip was erased. The app downloads the file again and keeps both copies.

**`DONE`:** A phone whose sync failed, or that never synced, adds the byte `1`. It counts as finished, but files the guide's phone lacks are then kept until Bluetooth goes off, so it can fetch them next time. Bluetooth turns off when every paired phone has sent it. Until then, or until the 60 s window closes, the stick keeps a finished phone connected; otherwise iOS would reconnect it at once and it would sync again. An app that disconnects by itself must wait 70 s before it asks iOS to reconnect. A phone that does nothing for 10 minutes counts as finished.

**`START_DEMO`, `SIMULATE_LINK_LOSS`:** answer, disconnect the phones, restore ESP-NOW, then run.

## `LOG_DATA`

- **Part of a file:** `[2, u16 sequence, u8 record count, records…]`. The sequence starts at 0 for each `DUMP_START` and wraps. Send whole 24-byte records only, sized to the negotiated MTU.
- **End of a file:** `[3, u16 file, u32 size, u32 CRC-32]`. Size and CRC-32 cover the whole file, even when the download began part way through.

One phone downloads at a time, the skier's first. The stick answers `queued` to the other and starts sending when it is free; the app waits up to 3 minutes. A gap in the sequence or 10 s of silence makes the app stop, keep what it has, and continue from there next time.

`TIME_SYNC` records store the milliseconds in `p2`.
