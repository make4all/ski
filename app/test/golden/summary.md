# Ski Guide Session Summary

- **Generated:** 2026-12-28T15:40:51
- **Sessions:** 4 (81, 82, 83, 84)
- **Records decoded:** 1269 events, 338 heartbeats (77 corrupt/tail bytes skipped)

## Sessions & Active Time
| Session | Boot Reason | Duration | Awake HBs | Sleep HBs | Link Up % | Batt Start→End | Max Temp |
|---:|---|---:|---:|---:|---:|---|---:|
| 81 | REASON_42 | 29.7 min | 38 | 44 | 56% | 97% → 29% | 85.5 °C |
| 82 | SW | 29.5 min | 37 | 33 | 36% | 15% → 17% | 87.5 °C |
| 83 | POWERON | 30.3 min | 35 | 54 | 43% | 252% → 185% | 86.0 °C |
| 84 | BROWNOUT | 30.0 min | 56 | 41 | 41% | 147% → 78% | 87.5 °C |

## Commands Used
| Command | Subtype | Count | Total Time | Mean Dur | Max Dur |
|---|---|---:|---:|---:|---:|
| CHECK | NO_LINK | 38 | - | - | - |
| CHECK | OK | 55 | - | - | - |
| DEMO | 10 | 11 | 47.5 s | 4319 ms | 8271 ms |
| DEMO | 11 | 4 | 13.9 s | 3463 ms | 6562 ms |
| DEMO | 12 | 10 | 54.5 s | 5447 ms | 8738 ms |
| DEMO | 7 | 3 | 17.2 s | 5747 ms | 8349 ms |
| DEMO | 8 | 5 | 24.0 s | 4805 ms | 7362 ms |
| DEMO | 9 | 9 | 49.3 s | 5473 ms | 8841 ms |
| DEMO | COMPLETED | 5 | 16.7 s | 3334 ms | 8793 ms |
| DEMO | EXIT_GUIDE | 10 | 46.8 s | 4675 ms | 8051 ms |
| DEMO | EXIT_SKIER | 6 | 28.3 s | 4718 ms | 8482 ms |
| DEMO | REFUSED_BUSY | 7 | 35.0 s | 4996 ms | 7015 ms |
| DEMO | START_APP | 8 | 33.9 s | 4236 ms | 8433 ms |
| DEMO | START_BOOT | 11 | 68.1 s | 6191 ms | 8886 ms |
| DEMO | START_SKIER | 5 | 34.3 s | 6852 ms | 7442 ms |
| ESTOP | 3 | 13 | 73.0 s | 5612 ms | 8704 ms |
| ESTOP | BOTH_BACK | 19 | 80.9 s | 4259 ms | 7708 ms |
| ESTOP | DEDICATED_BTN | 7 | 34.1 s | 4876 ms | 8531 ms |
| ESTOP | STICK_FAULT | 11 | 49.3 s | 4484 ms | 8856 ms |
| SLEEP | 10 | 9 | - | - | - |
| SLEEP | 11 | 12 | - | - | - |
| SLEEP | 12 | 5 | - | - | - |
| SLEEP | 5 | 7 | - | - | - |
| SLEEP | 6 | 6 | - | - | - |
| SLEEP | 7 | 10 | - | - | - |
| SLEEP | 8 | 8 | - | - | - |
| SLEEP | 9 | 10 | - | - | - |
| SLEEP | PROMPT | 6 | - | - | - |
| SLEEP | SLEEP_GUIDE | 8 | - | - | - |
| SLEEP | SLEEP_SKIER | 4 | - | - | - |
| SLEEP | WAKE_GUIDE | 5 | 29.3 s | 5857 ms | 8562 ms |
| SLEEP | WAKE_SKIER | 4 | 16.4 s | 4108 ms | 8894 ms |
| SPEED | FASTER | 95 | 415.9 s | 4378 ms | 8787 ms |
| SPEED | SLOWER | 88 | 367.2 s | 4173 ms | 8852 ms |
| STEER | LEFT | 103 | 201.3 s | 1955 ms | 3939 ms |
| STEER | RIGHT | 143 | 295.8 s | 2069 ms | 3926 ms |
| STOP | STOP | 105 | 445.0 s | 4238 ms | 8931 ms |

### Steering & Speed Breakdown by Active Mode
| Command | Direction | Active Mode | Count |
|---|---|---|---:|
| SPEED | FASTER | 0 | 5 |
| SPEED | FASTER | 2-MTR_SPLIT | 62 |
| SPEED | FASTER | 5 | 7 |
| SPEED | FASTER | 6 | 8 |
| SPEED | FASTER | 7 | 3 |
| SPEED | FASTER | SPLIT_HI/LO | 6 |
| SPEED | FASTER | SPLIT_PULSE | 1 |
| SPEED | FASTER | SPLIT_RAMP | 3 |
| SPEED | SLOWER | 0 | 4 |
| SPEED | SLOWER | 2-MTR_SPLIT | 66 |
| SPEED | SLOWER | 5 | 7 |
| SPEED | SLOWER | 6 | 2 |
| SPEED | SLOWER | 7 | 1 |
| SPEED | SLOWER | SPLIT_HI/LO | 3 |
| SPEED | SLOWER | SPLIT_PULSE | 2 |
| SPEED | SLOWER | SPLIT_RAMP | 3 |
| STEER | LEFT | 0 | 4 |
| STEER | LEFT | 1-SIDE | 3 |
| STEER | LEFT | 2-ARM | 2 |
| STEER | LEFT | DYN-PAN | 1 |
| STEER | LEFT | PHANTOM | 4 |
| STEER | LEFT | RABBIT | 5 |
| STEER | LEFT | RABBIT2 | 79 |
| STEER | LEFT | SWIPE | 5 |
| STEER | RIGHT | 0 | 7 |
| STEER | RIGHT | 1-SIDE | 6 |
| STEER | RIGHT | 2-ARM | 7 |
| STEER | RIGHT | DYN-PAN | 4 |
| STEER | RIGHT | PHANTOM | 10 |
| STEER | RIGHT | RABBIT | 7 |
| STEER | RIGHT | RABBIT2 | 98 |
| STEER | RIGHT | SWIPE | 4 |

## Radio, Hardware & IMU Highlights
- **RSSI:** median -48 dBm, 10th-percentile -108 dBm, min -127 dBm
- **RTT:** median 123 ms, p95 234 ms
- **Link drops:** 9 · **Skier reboots detected:** 6
- **Peak IMU (5 s windows):** 40.93 g, 1016 °/s · **Max loop pass:** 10180 µs
- **Faults & impacts:** 12=2, BTN_FAULT_CLEAR=7, BTN_FAULT_START=14, FALL_END=4, FALL_START=8, FLUSH_SLOW=3, HIGH_G_IMPACT=9, JOY_FAULT_CLEAR=8, JOY_FAULT_START=10, LOW_BATTERY=4, RADIO_RESUME_FAIL=3, SLEEP_NO_ACK=3, STICK_GLITCH=8
