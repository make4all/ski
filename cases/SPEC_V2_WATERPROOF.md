# Design Specification: v23-Based Balloon-Free Waterproof Ski Controller Case

**Status:** Draft v3.0 Spec (Updated from working `v22`/`v23` case baseline — CAD not started; active `guide_case` untouched)  
**CAD Branch Target:** New isolated Fusion document in `waterproof-guide-case/` branched from **`v23`** (`guide-case/steps/27_v20` + `28_v21` + `29_v22` + `30_v23`).  
**Target Waterproofing:** **Dropped-in-slush / wet-snow / rain / soaked-glove proof (IP65/IP66 equivalent) with ZERO balloon around the electronics and ZERO TPU/NinjaFlex printing required.** *(Full pressurized underwater submersion / IP67–IP68 is NOT required.)*

---

## 1. Core Architectural Decisions

| Area | Waterproof Choice | Rationale |
|---|---|---|
| **Baseline Geometry** | Branched from working **`v23`** (`Front Shell`, `Back Shell`, `Hand Guard`, Double-D `Joystick Retaining Clip`, Garmin twist-lock `Wide Crown`, `v23` free-glide back plungers, `Front M5 Button Protruding`, guarded `Side Power` & `Side Program`) | Reuses every caliper-verified internal cradle, ergonomic contour, `55 mm` cable pocket, `+20 mm` lower-front palm swell, `-Y` wrist-strap lug, and existing black PETG `Hand Guard`. |
| **Main Perimeter Seal (`Y = 0`)** | **2.0 mm Buna-N 70A O-ring cord** (already owned, `-30°F` to `250°F`), CA-glued `45°` scarf splice into a **100% unbroken loop** (`~385 mm` perimeter) | Smooth non-porous elastomer seals reliably at low clamp force in freezing cold; zero cable or fastener crosses `Y = 0`. |
| **Clamshell Clamping (Option A)** | **Bolted waterproof perimeter — 8× recessed horizontal `M3` stainless screws + point-up hex-nut sockets** (4 pairs along `±X` at `Z = +88, +42, -10, -54 mm`; removes top PATIKIL latch & bottom hinge) | Because seating the M5StickS3 on the joystick is fiddly and rarely repeated, indoor hex-key assembly beats a single top latch `153.5 mm` from a bottom hinge: delivers uniform O-ring squeeze at top, middle, and bottom, cannot pop open in a crash, and **eliminates flat-bridge nut sag completely**. |
| **Zero-Sag Nut & Hole Hardening** | All horizontal `Y`-axis M3 bores/counterbores print as **`45°` teardrops**; all M3 hex sockets print **point-up (`30°`-from-vertical top walls, `5.80 mm` across-flats)**; all M3/M2 bezel holes are oversized for MK4IS PETG drop-through (`Ø 3.55 mm` for M3, `Ø 2.55 mm` for M2) with **`0.20 mm` sacrificial bridge diaphragms** | Directly resolves past PETG bridge-sag nut seating struggles and Print Test 6 tight-hole/inner-brim issues with `Supports: None`, using only `M3` and `M2` screws (`8 / 12 / 16 / 20 mm`) already on hand. |
| **Dynamic Seals (All 6 Penetrations)** | **User-owned CONOVOZON Medium nitrile finger cots** (`B0BNJDT8M5`) clamped by rigid PETG bezels using smooth rounded **bead-in-groove** pinch geometry *(zero NinjaFlex/TPU required)* | Factory-molded, zero-porosity, ultra-thin, stays supple at `-20°C` with near-zero drag on Joystick HAT and all 5 buttons, already owned, and quick to replace. |
| **Joystick Seal (`-Y`, `Z = 64.0`)** | **Intact closed finger cot** over assembled `v22` `Ø 24.0 mm` 12-bump `Wide Crown`, clamped 360° by a **`M34 × 2.0` threaded PETG bezel nut + keyed anti-twist bead washer (`Ø 25.0 mm` ID)** | `Ø 25.0 mm` washer/nut ID drops straight over the `Ø 24.0 mm` `Wide Crown` — 10-second tool-free cot swap without un-twisting the crown, preserving `v21`'s Double-D skirt & `v20` anti-tilt rails. |
| **Back Dual Buttons (`+Y`, `Z = 25.5 & 46.5`)** | **1 slit-open finger cot sheet** over dry internal `v23` free-glide `Upper`/`Lower Button Plungers`, clamped by a **6-bolt `M3 × 12 mm` PETG bead bezel** (`Ø 3.55 mm` holes, `2.0 mm` snag-guard rim) | Preserves `v23` crisp click, `21.0 mm` glove spacing, and upper tactile ridge with zero cavity penetrations. |
| **`Front M5 Button Protruding` (`-Y`, `Z = 10.5`)** | **1 intact/trimmed finger cot** over dry internal `v23` `Front M5 Button Protruding` (`+5.5 mm` proud), clamped by a **4-bolt `M3 × 12 mm` PETG bead bezel** into blind point-up M3 hex pockets in the `+20 mm` palm swell | Keeps protruding thumb/palm-accessible `M5` E-Stop/Stop fully sealed with zero cavity breach. |
| **`Side Power` (`-X`, `Z = 8.5`) & `Side Program` (`+X`, `Z = 24.0`)** | **2 slim vertically-bolted (`2× M2 × 12 mm` at `+Z`/`-Z`) raised-collar PETG bead bezels** clamping trimmed finger-cot patches over the dry internal `v20` guarded plungers | Placing the 2 slim `M2` bolts vertically (`±Z`) adds **zero width toward `Y = 0`** (clear of the O-ring) while keeping `v20`'s recessed ski-glove guard collars so Power & Setup/`BtnB` stay operable without opening the case. |
| **Bottom USB-C Exit (`-Z`, `X = 0, Y = -9.9`)** | **Finger-cot "turtleneck" gaiter** (`2–3 mm` tip pinhole stretched onto measured `3.5 mm` cord + tiny zip-tie) clamped over a **`13.0 × 8.0 mm` wide-along-X stadium bore** in an `8.0 mm` flat bottom wall (`Z = -63.0..-55.0 mm`) + **rigid PETG zip-tie strain-relief tab** | Keeps `4.18 mm` horizontally (`3.01 mm` diagonally) of solid PETG to the unbroken `Y = 0` O-ring groove, passes the measured `11.90 × 6.35 mm` USB-C plug cleanly, keeps shells + flush `-Y` strap lug dead-flat on `Z = -63.0 mm`, and catches cord tugs in solid PETG. |

---

## 2. Inherited Caliper-Verified Baseline from `v23`

All internal hardware dimensions, clearances, and cradles are inherited directly from `v20`–`v23` ([SPEC.md](SPEC.md), [PRINT_LOG.md](PRINT_LOG.md)):
- **Coordinate System & Units:** `mm`; `+Z` up (Joystick HAT), `-Y` front (thumb / Joystick / Front M5 / palm swell / wrist-strap lug), `+Y` back (index & middle triggers), `-X` left (`Side Power`), `+X` right (`Side Program` & external `Hand Guard`), `Y = 0` dead-flat split plane, `Z = 0` M5StickS3 bottom face.
- **Caliper- & STL-Verified Hardware:**
  - `M5StickS3`: `24.0 × 48.0 × 14.08 mm` body (`+1.0 mm` centered M5 button at `Z = 10.50 mm`; USB-C at `X = 0, Y = -9.9 mm`; Grove at `X = 0, Y = -4.6 mm`; rear-hinged `-X` Power at `Z = 8.50 mm`; `+X` Program/`BtnB` at `Z = 24.00 mm`).
  - `M5StickC Joystick HAT`: `24.0 × 28.63 × 13.7 mm` body (`76.63 mm` combined height; `8.14 mm` housing opening; `Ø 4.0 / 3.04 mm` double-flat post at `Z = 63.97 mm`; `±2.55 mm` measured physical travel, `0.30 mm` center-click).
  - `Mini Dual Button Unit`: `24.0 × 48.0 × 8.00 mm` white housing + `17.78 × 4.09 mm` (`12.09 mm`) white stadium collar + **`15.13 mm` unpressed → `14.35 mm` clicked** Red & Blue caps (`14.0 mm` pitch at `Z = 29.0 & 43.0 mm`); back-to-back housing stack = `22.14 mm`.
  - **USB-C power cable (`PRINT_LOG.md` & `vibraforge-cases/HANDOFF.md`):** `3.5 mm` flexible cord OD; `5.6 mm` strain-relief jacket extending `25.8 mm` below StickS3; plug body `11.90 × 6.35 × 18.40 mm` (plenty of room inside `55.0 mm` bottom pocket).
- **Retained `v20`–`v23` Mechanical Wins:**
  - Full 3-axis hardware isolation (`Front` `±12.20 mm` X-rails, `Back` full-height `Y = +8.15 mm` white-housing stop rails, `Y = +0.10 mm` HAT rear stop, `in_yb = 16.90 mm` deepened Dual-Button pocket).
  - Integrated rear joystick anti-tilt rails (`Y = -16.45 mm`), `v21` Double-D horizontal-keyhole `Joystick Retaining Clip`, `v22` Garmin `45°` helical twist-lock `Ø 24.0 mm` 12-bump `Wide Crown`, and `v23` free-glide anti-jam back plungers & print-hardened `Front M5 Button Protruding`.
  - Existing removable black PETG `Hand Guard` plugs straight into the unchanged external `+X/-Y` mortise boss on `Front Shell` (`Z = +80.3 mm`).
  - Flush `-Y` lower-front `8.50 mm` wrist-strap lug shifts coplanar `-3.0 mm` with the flat base (`Z = -63.0..-54.5 mm`, `Supports: None`).

---

## 3. Detailed Waterproofing Subsystems

### 3.1 Unbroken `Y = 0` Perimeter O-Ring Seal & 8-Bolt Sag-Free Clamping
- **O-Ring Material:** `2.0 mm` (`0.079"`) Buna-N 70A cord stock (owned, `-30°F` to `250°F`), spliced with a clean `45°` razor scarf cut + thin liquid CA super glue (seated on a straight vertical run, never a corner).
- **Groove Design (in `Front Shell` `Y = 0` face; flat mating land on `Back Shell`):**
  - **Target squeeze:** **`12–15%`** (`0.24–0.30 mm` compression).
  - **Groove depth (`oring_groove_depth`):** **`1.72 mm`** *(parameterized; tune via Coupon 3: `1.65 / 1.72 / 1.78 mm`)*.
  - **Groove width (`oring_groove_w`):** **`2.65 mm`** *(~25% lateral fill room + tiny `0.15 mm` retention nibs every `~35 mm` so cord stays seated when opened)*.
  - **Minimum corner centerline radius:** **`≥ 6.0 mm`**.
  - **Minimum rim land width:** **`≥ 6.5 mm`** (`≥ 1.9 mm` inner wall + `2.65 mm` groove + `≥ 1.9 mm` outer wall). Widens `v23` `rx` smoothly by `+1.5..+2.0 mm` only across `Z = 0..30 mm` (`19.0 → 20.8 mm`) so the whole `Y = 0` perimeter meets `≥ 6.5 mm`.
  - **Mating face prep:** Flat-lap `Back Shell`'s `Y = 0` face on `320-grit` sandpaper for ~15 seconds to remove upright-print vertical micro-grooves across the O-ring track.
- **8× Recessed Horizontal `M3 × 16 mm` Perimeter Clamping Bolts (4 symmetric pairs, `~46–52 mm` uniform pitch, 100% outside O-ring loop):**
  - **Pair 1 (Top):** `Z = +88.0 mm`, `X = ±10.5 mm` *(above top O-ring run at `Z ≈ +81.5 mm`; clears `Hand Guard` mortise at `Z = +80.3 mm`)*.
  - **Pair 2 (Upper-Mid):** `Z = +42.0 mm`, `X = ±23.8 mm` on `45°`-ramped external ears *(11+ mm above `Side Program` bezel, outside `|X| ≈ 17.5 mm` O-ring track)*.
  - **Pair 3 (Lower-Mid):** `Z = -10.0 mm`, `X = ±22.8 mm` on `45°`-ramped external ears *(13+ mm below `Side Power` bezel, outside `|X| ≈ 14.5 mm` O-ring track)*.
  - **Pair 4 (Bottom):** `Z = -54.0 mm`, `X = ±21.2 mm` on `45°`-ramped external ears *(clamps bottom O-ring corners tightly; clears `-Y` wrist-strap lug)*.
  - **Zero-Sag Horizontal Print Geometry (all 8 bolts):**
    - `Back Shell` (`+Y` entry): **`45°` teardrop counterbore (`Ø 6.8 mm`)** + **`45°` teardrop clearance bore (`Ø 3.55 mm`)** for `M3` stainless pan-head screws.
    - `Front Shell` (`-Y` exit): **`45°` teardrop bore (`Ø 3.55 mm`)** opening into a **point-up (`+Z` vertex, `30°`-from-vertical top walls) 6-sided exterior M3 hex-nut socket (`5.80 mm` across-flats)** — zero flat horizontal bridges anywhere, zero blind narrow slots, drops nuts straight in from outside!

### 3.2 Unified Smooth Bead-in-Groove Pinch Clamp (All 6 Finger-Cot Seals)
Every thin nitrile finger-cot seal uses the same non-cutting "embroidery-hoop" clamp proven on Coupon 1:
- **Shell recess:** Continuous smooth U-groove (`2.0 mm` wide × `0.80 mm` deep, `R ≥ 0.5 mm` softened edge fillets so no sharp corner touches nitrile).
- **Clamping bezel / washer / plate:** Continuous matching rounded semi-cylindrical bead (`1.4 mm` wide × `0.70 mm` tall, `~0.10 mm` pinch gap).
- **MK4IS PETG Bezel Fastener Standard (Print Test 6 verified):** Uses only confirmed owned sizes (`M3` and `M2` in `8 / 12 / 16 / 20 mm`) — `Ø 3.55 mm` drop-through holes / `5.80 mm` AF hex sockets for `M3`, `Ø 2.55 mm` drop-through holes / `4.30 mm` AF hex sockets for `M2`, with **`0.20 mm` sacrificial bridge diaphragms** over bed-facing counterbores/hex pockets.

### 3.3 Front Joystick Seal (`Front Shell`, `-Y`, `Z = 63.97 mm`)
- **Drop-Over-Crown `M34 × 2.0` Threaded Bezel:**
  - Circular stepped counterbore (`Ø 30.0 mm` bead groove centerline, `2.0 × 0.80 mm` U-groove) on `Front Shell`'s `44.0 mm`-wide thumb head, ringed by coarse `M34 × 2.0` PETG threads (`-0.22 mm` flank / `~0.254 mm` radial clearance — proven on Coupon 1!).
  - **Keyed `1.50 mm` PETG anti-twist bead washer (`Ø 25.0 mm` center ID):** Slides straight down over `v22`'s assembled **`Ø 24.0 mm` 12-bump `Wide Crown`** without un-twisting it; 2 outer anti-rotation tabs ride in slots so tightening never twists the nitrile.
  - **Screw-on `M34 × 2.0` PETG bezel nut:** Clamps 1 intact **CONOVOZON Medium nitrile finger cot** stretched directly over `Wide Crown` (all 12 raised bumps remain crisp by feel through the thin nitrile) — 10-second tool-free swap.
  - Preserves `v21` Double-D `Joystick Retaining Clip`, `v20` `Y = -16.45 mm` anti-tilt rails, and `v22` Garmin twist-lock `Wide Crown`.

### 3.4 Back Dual Buttons Seal (`Back Shell`, `+Y`, `Z = 25.5 & 46.5 mm`)
- `v23` free-glide anti-jam `Upper` & `Lower Button Plungers` stay dry inside `Back Shell` (softened `R ≥ 2.0 mm` outer paddle rims + rounded upper tactile ridge).
- **Membrane:** 1 slit-open CONOVOZON Medium nitrile finger cot trimmed to **`42–45 mm` wide (`X`) × `55–60 mm` tall (`Z`)** spanning both paddle slots (`23.8 × 35.8 mm` bead centerline / `25.8 × 37.8 mm` U-groove outer lip). Bench-verified: the `6× M3` screws can be driven straight through the nitrile cleanly (so `42–45 mm` width gives full margin past the groove), while `55–60 mm` height leaves generous drape slack across both protruding plungers so clamping never preloads the buttons.
- **Clamping bezel:** Rigid 6-bolt **`M3 × 12 mm`** PETG bead bezel (`Ø 3.55 mm` holes, `2.0 mm` raised perimeter snag-guard rim) bolting into 6 isolated point-up M3 hex-nut pockets outside the button cavity (zero cavity penetrations).

### 3.5 `Front M5 Button Protruding` Seal (`Front Shell`, `-Y`, `Z = 10.50 mm`)
- `v23` print-hardened **`Front M5 Button Protruding`** (`+5.5 mm` proud, softened `R = 2.5 mm` outer tip fillets) stays dry inside `Front Shell`'s `+20 mm` lower-front palm swell.
- **Membrane:** 1 intact (or trimmed-tip) CONOVOZON nitrile finger cot draped over the protruding button tip.
- **Clamping bezel:** Compact **4-bolt `M3 × 12 mm` PETG bead-in-groove bezel** (`Ø 3.55 mm` holes, `2.0 mm` raised snag-guard rim) bolting into 4 blind point-up M3 hex pockets embedded cleanly inside the thick `+20 mm` solid palm swell (zero cavity penetration).

### 3.6 Guarded Side Buttons (`Side Power` `-X, Z = 8.50` & `Side Program` `+X, Z = 24.00`)
- Both `v20` captive plungers stay dry inside `Front Shell` (softened outer push faces).
- **Slim Vertically-Bolted Raised-Collar Bead Bezels (`2× M2 × 12 mm` per button, placed at `+Z` and `-Z`):**
  - Placing the 2 slim `M2` bolts **above and below (`±Z`)** adds **zero width toward `Y = 0`**, keeping clean solid PETG between the side clamping U-groove (`Y_back ≈ -3.6 mm`) and the `Y = 0` O-ring groove (`Y = 0..-1.72 mm`).
  - Each bezel integrates a **`~1.5 mm` raised protective ski-glove guard collar** around the recessed nitrile-covered button face (preserving `v20`'s accidental-press immunity while letting a bare finger trigger Power or Setup/`BtnB` without opening the case!).
  - Captive M2 hex-nut sockets (`4.30 mm` AF, point-up) sit in blind `±Z` bosses completely outside the electronics cavity.

### 3.7 Bottom USB-C Exit (`Front Shell`, `-Z`, `X = 0, Y = -9.9 mm`, `Z = -63.0 mm`) — Section-Verified

Shift `Front Shell`, `Back Shell`, and the flush `-Y` lower-front wrist-strap lug coplanar down `3.0 mm` (`Z = -60.0 → -63.0 mm`, giving an **`8.0 mm`** solid flat bottom wall — 100% flat-bed printable, `Supports: None`):

```text
YZ SECTION AT X = 0 (Bottom Wall, Z = -55.0 .. -63.0 mm, scale approx)

             -Y (Front)                                        Y = 0 (Split)      +Y (Back)
   Y=-31.5      Y=-13.9       Y=-9.9       Y=-5.9  Y=-3.6 Y=-1.72 |                 Y=+14.0
     |             |            :            |       |      |     |                    |
Z=-55.0 ───────────┘  [Cavity]  :  [Cavity]  └───────┴──────┴─────┼── [Back Cavity] ───┤
     |  17.6 mm    |  USB-C     :  Stadium   |  4.18 mm     |2.2mm|                    |
     | solid PETG  | 13(X)×8(Y) :   Bore     | solid PETG   |─────|                    |
Z=-57.2 (+strap    |  (clears   : 11.9×6.35  |              |O-rng|  Back Shell flat   |
     |   lug)      |   plug)    :   plug)    |   3.01 mm    |groov|  Y=0 mating land   |
Z=-59.85           |            :            |  diag. PETG  |─────|                    |
     |             |            :            |       |3.15mm|     |                    |
Z=-62.2            |            :            |  [U-groove]  |     |                    |
Z=-63.0 ───────────┴────────────:────────────┴───────┴──────┴─────┴───[Flat Bed Base]──┘
     └──────────[ 2.5 mm bolted PETG bead clamp plate (2× M2×8 @ X=±11.5) ]
                           |  ▲  |  ← Finger-cot "turtleneck" + tiny zip-tie on 3.5 mm cord
                           |  │  |  ← Rigid PETG zip-tie strain-relief tab below neck
```

- **Verified clearances:** `4.18 mm` horizontal / `3.01 mm` diagonal solid PETG to the unbroken `Y = 0` O-ring groove; `17.6 mm` solid front wall (`Y = -31.5..-13.9`); 2× **`M2 × 8 mm`** screws at `(X = ±11.5, Y = -9.9 mm)` into blind front-entry M2 hex-nut slots (`4.30 × 1.90 mm` at `Z = -60.5..-58.6 mm`, `0.35 mm` ceiling bridge-sag relief channels, **`3.6 mm` unbroken solid PETG roof** below `Z = -55.0 mm` cavity floor).
- **Seal & strain relief:** Snip a `2–3 mm` pinhole in 1 finger cot tip → stretch over the `11.90 × 6.35 mm` USB-C plug onto the `3.5 mm` cord + 1 tiny zip-tie → clamp open rim under the 2-bolt C-slotted PETG bead plate → zip-tie cord to the integrated rigid PETG strain-relief tab below the latex neck.

---

## 4. Bill of Materials & MK4IS PETG Print Settings

- **100% Single-Material PETG** (zero TPU/NinjaFlex required; `Supports: None` on every part):
  - **MK4IS verified settings ([PRINT_LOG.md](PRINT_LOG.md)):** `0.4 mm` nozzle, `0.20 mm` layers on shells (`0.12–0.16 mm` on `M34` joystick bezel/washer/nut), **4–5 perimeters**, `25%` gyroid infill, `EM = 1.00`, `Travel = 200 mm/s`, `Accel ≤ 2000 mm/s²`, straight `0.4 mm` Z-hop (ramping lift OFF), **`Outer brim only` (`0.0 mm` separation gap, `10 mm` on shells, `5 mm` on small parts)**.
- **Already-owned hardware (nothing major to buy!):**
  - `M5StickS3`, `Joystick HAT`, `Mini Dual Button Unit`, `Grove HY2.0-4P`, ski USB-C cable (`3.5 mm` cord / `11.9 × 6.35 mm` plug)
  - Existing black PETG `Hand Guard` (reused directly!)
  - **2.0 mm Buna-N 70A O-ring cord** (10 ft, `-30°F` to `250°F`) + thin liquid **CA super glue** for `45°` scarf splice
  - **CONOVOZON Medium nitrile finger cots** (`B0BNJDT8M5`) — uses **5–6×** per full assembly (1 joystick, 1 slit back buttons, 1 Front M5, 1–2 split for Side Power/Program, 1 USB-C turtleneck)
  - **304 stainless screws & hex/locknuts** (all confirmed on hand): `8× M3 × 16 mm` perimeter bolts + M3 hex/locknuts, `10× M3 × 12 mm` (`6` back bezel + `4` Front M5 bezel) + M3 hex/locknuts, `4× M2 × 12 mm` (side button bezels) + M2 hex nuts, `2× M2 × 8 mm` (bottom USB-C clamp plate) + M2 hex nuts
  - **2× tiny zip-ties** (USB-C turtleneck neck & PETG strain-relief tab) + camera wrist strap

---

## 5. Verification Plan (Coupon Finish → Full `v23`-Waterproof Build)

1. **Stage 1 — Finish Water/Freezer Checks on Existing Coupons (`waterproof-guide-case/`):**
   - **Coupon 1 (already printed):** Run 15-min slush/water puddle test + 2-hour `-15°C` freezer recentering test on Joystick HAT.
   - **Coupon 3 (O-ring depth & splice):** Reprint with Print Test 6 fixes (`45°` sloped ceiling, square bed base, `0.0 mm` brim gap) to verify exact `oring_groove_depth` (`1.65 / 1.72 / 1.78 mm`) and `45°` CA scarf splice.
   - *(Optional mini-coupon for `M34 × 2.0` drop-over-crown nut + 1 slim `Side Power` 2-bolt bezel if desired before full shell print.)*
2. **Stage 2 — Full Waterproof CAD in `waterproof-guide-case/`:**
   - Branch from `v23` in a brand-new tagged Fusion document (`waterproof_case`), leaving `guide_case` (`v22`/`v23`) 100% untouched.
   - Verify `0` overlaps (`check_overlaps.py`), `0.0000 mm³` kinematic clearance across all controls (including `±2.55 mm` / `±4.0 mm` joystick + `Wide Crown` + Double-D skirt drop-in + all 5 buttons), unbroken `Y = 0` O-ring track, zero cavity penetrations, and `Supports: None` on every part.
3. **Stage 3 — Full Freezer + 15-Minute Slush Immersion Test:**
   - Seal a dry paper towel + routed USB-C cable inside the bolted waterproof case (zero internal balloon).
   - Freeze 2 hours at `-15°C`, actuate joystick, Back Triggers, Front M5, Side Power, and Side Program in gloves/fingers, bury in wet melting slush for 15 minutes, and verify **bone-dry paper towel**.

---

## 6. Open Items Before Starting Full Waterproof CAD

- [ ] **Coupon 1 slush/freezer result** (optional pre-check: confirm `CONOVOZON` Medium nitrile finger cot passes 15-min water pool + `-15°C` recentering).
- [ ] **Coupon 3 groove depth result** (optional pre-check: confirm `1.65 / 1.72 / 1.78 mm` optimal squeeze for `2.0 mm` Buna-N 70A cord on upright-printed MK4IS PETG).
- [x] **Screw kit sizes confirmed:** `M2 / M3 / M4 / M5` in `8, 12, 16, 20 mm` + matching hex & nylon locknuts (all fasteners in spec mapped to owned `M3 × 16`, `M3 × 12`, `M2 × 12`, and `M2 × 8 mm`).
