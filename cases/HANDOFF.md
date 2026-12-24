# Handoff: Ski Controller Case for Claude

The agent reads this at the start of every session and updates it at the end. Keep it short: current facts only, no history (history goes in `CHANGELOG.md`).

## Where things stand

- Latest version: `v25` (`guide-case/versions/case_v25_snug_m5_button.f3d`, 17 bodies, 0 overlaps, 0 unhealthy timeline items — **ALL 13 main PETG STLs print with `Supports: None`!**; `v24` hardened side buttons with solid flanges, `v25` reshaped `front_m5_button_protruding.stl` & `front_m5_button_flush.stl` into a snug 6-sided tunnel-matched piston w/ full-size solid `45°` seating flange fixing `IMG_3911.MOV` looseness — drop-in compatible with existing `v20`–`v24` shells!)
- Folder layout: Main ski guide case CAD assets (`steps/`, `stl/`, `versions/`, `renders/`, `gcode/`, `backup/`) live in `guide-case/` (`guide-case/fusion_doc.txt` routes `--doc guide_case` to the `guide_case`-tagged tab in multi-tab Fusion) — invoke runner with `python3 run.py guide-case/steps/<NAME>.py --project guide-case --doc guide_case`. Waterproof v2 subproject lives in `waterproof-guide-case/` (renamed from `fingercot-versions/`).
- Print test log: `PRINT_LOG.md` (append every physical print critique, caliper measurement, and what worked/failed here)
- Target deadline: **2026-12-21** (working v1 ready for skiing)
- Last session stopped at: Built **`v23`** (`guide-case/steps/30_v23_free_glide_plungers_m5btn.py`) on top of `v22` (`guide-case/steps/29_v22_garmin_twist_wide_crown.py`) — keeping `Front Shell`, `Back Shell`, all `v22` Garmin twist-lock joystick parts, Double-D skirt, and side buttons **100% untouched** while upgrading 5 parts (`Supports: None`, `0` triangles `> 44.6°`):
  1. **Free-gliding `Upper` & `Lower Button Plungers`** (`upper_button_plunger.stl`, `lower_button_plunger.stl` — drop straight into already-printed `v21` `Back Shell`): slimmed shafts to `17.50 × 8.30 mm` (`0.65 mm`/side `X`, `0.60 mm` `-Z`, `0.90 mm` `+Z` clearance + hidden `0.45 mm` mid-span `+Z` bridge-sag scoop for **`1.35 mm` mid-span bridge clearance**), `R = 1.10 mm` rounded vertical corners, `17.60 mm` low-drag main flange (`18.28 mm` only on spring-slot snap ears), and `1.80 mm` inter-plunger Z-gap (`0.0000 mm³` binding even under `±2.0°` off-axis press tilt).
  2. **Crash-proof rounded `Front M5 Button Flush` & `Protruding`** (`front_m5_button_flush.stl`, `front_m5_button_protruding.stl` — fixes `IMG_3901.HEIC` `Z = 19.85 mm` X-stepper crash): kept `0.68 mm`-deep skyward snap-flex grooves strictly inside a `0.82 mm` solid full-width vertical flange rim (`0.14 mm` above the overhang ramp so zero `0.28 mm` floating strips form) and rounded all 4 vertical corners (`R = 1.20 → 2.75 mm`, max `44.6°` true 3D overhang everywhere).
  3. **2-Axis Curved & Cupped `Hand Guard`** (`hand_guard.stl` — `IMG_3902.HEIC`, plugs straight into existing `Front Shell`): curved lower paddle `-9.0 mm` inward along length (`u_tip_in: 63.0 → 54.0 mm` at `Z = -22.0 mm`) and cupped `+6.78 mm` inward across the `12.6 → 24.6 mm` flared blade along an `R = 48.0 mm` circular hand-back arc (`1022 mm²` flat bed contact, max `31.8°` overhang). Verified `0` overlaps across 17 bodies, `70/70` kinematic checks clean, inspected 14 renders, exported all 13 STLs (`min_z = 0`), and saved `guide-case/versions/case_v23_glide_plungers_m5btn_curved_guard.f3d`.
- Not done or not verified:
  - Reprint the **`v23` updated PETG parts** in `guide-case/stl/` (`Supports: None`):
    - **For existing black PETG `v20`/`v21` assembly:** `upper_button_plunger.stl`, `lower_button_plunger.stl`, `hand_guard.stl` *(2-axis curved/cupped)*, and *(if needed)* `front_m5_button_flush.stl` / `front_m5_button_protruding.stl`, plus `v22`'s `joystick_cap.stl` + `joystick_cap_wide_crown.stl`.
    - **Plate splitting & MK4IS PETG anti-crash slicer rules (`IMG_3901.HEIC`):** **Separate 6–7 hr shells (`front_shell.stl` / `back_shell.stl`) from small button/cap parts** so a small part can never stall a long shell print; clean charred PETG off the Nextruder heater block (and install a silicone sock if available); `Supports: None`, `Outer brim only` (`10 mm` on shells, `5 mm` on `hand_guard.stl` & small parts, **`0.0 mm` separation gap**), `Avoid crossing perimeters = ON`, `EM = 1.00`, `Travel = 200 mm/s`, `Infill/Perimeter/Travel/Default accel ≤ 2000 mm/s²`, **Ramping lift OFF** → straight **`0.6 mm` Z-hop**.
  - Commit & push `v10`–`v17` to `origin/main` when requested.
  - **Waterproof Case BUILT & VERIFIED (`waterproof-guide-case/versions/waterproof_case_v05.f3d`, `--doc waterproof_case`, 19 pre-oriented STLs in `waterproof-guide-case/stl_case/`):** Full `v23`-based balloon-free bolted waterproof case (`0` static overlaps across 23 bodies, `242/242` kinematic & drop-over-crown checks at `0.0000 mm³`, `0` unhealthy timeline items, `Supports: None` on all 19 STLs; `v04` added slimmed/rounded `-4.8 mm` perimeter bolt ears + nut-free dual zip-tie bottom USB-C clamp; `v05` upgraded `wp_front_m5_button_protruding.stl` & `wp_front_m5_button_low.stl` with full-height `18.56 × 13.80 mm` solid seating flanges without touching shells or bezels). See `waterproof-guide-case/HANDOFF.md`, `waterproof-guide-case/ASSEMBLY.md`, & `SPEC_V2_WATERPROOF.md`.

## Goal

A handheld, snow- and splash-proof controller case for Claude used while skiing (needed by **2026-12-21**). Held in one hand with a purchased camera wrist strap so it cannot be dropped, and operated blindly (no screen needed) with bulky ski gloves or thinner photographer gloves:
- **Thumb** operates the M5StickC Joystick HAT (with a 3D-printed, glove-friendly joystick cap).
- **Index and middle fingers** operate the Mini Dual Button Unit on the back (trigger/paddle style, with glove-friendly protruding actuators and a parameterized vertical position to tune for hand fit).
- **Tool-free quick access** on the slope via a hinged clamshell + bought over-center draw latch so the user can swap in a warm spare M5StickS3 (or charge via USB-C indoors) without tools or loose screws.
- No access needed to the screen, speaker, or microphone while sealed; M5StickS3 Power (`-X`) and Program/`BtnB` (`+X`) side buttons are guarded inside raised protective collars (`1.6 mm` sub-flush captive plungers) so they cannot trigger by mistake.

### Phased Strategy
1. **v1 (Fast / Ski-Ready by 12/21):** Hinged PETG clamshell + bought mini draw latch + purchased camera wrist strap, with the hardware stack placed inside a **latex balloon** for waterproofing. Protruding joystick cap and back-button plungers actuate cleanly through/over the balloon.
2. **v2 (Upgraded / Easier Slope Swaps):** Evolve the same parametric shell to add a **TPU 95A / silicone cord perimeter gasket** and **clamped local latex membranes** over only the joystick and back buttons so the user can swap the M5StickS3 without removing/re-inserting a balloon.

## How it will be made

- Process: FDM 3D printing on Bambu and Prusa printers (0.4 mm nozzle, 0.2 mm layer height; design for clean print orientation and minimal supports).
- Materials (recommended; user will purchase as needed):
  - **PETG** for rigid shell halves, joystick cap, button plungers, and retaining bezels (stays tough in freezing ski temperatures, unlike brittle PLA).
  - **TPU 95A** (optional/recommended) for a printed perimeter gasket (or use 2 mm silicone O-ring cord).
  - **Latex sheet / balloon** (or thin nitrile/silicone membrane) for flexible waterproof sealing over the joystick and buttons.
- Machine limits: Standard Bambu/Prusa build volume (easily fits handheld case), 0.4 mm nozzle, min wall thickness >= 2.0–2.4 mm for cold-weather durability.
- Hardware to buy / integrate:
  - Off-the-shelf compact **over-center draw latch / toggle clip** (e.g. mini stainless or spring-loaded draw latch, ~25–35 mm body) + small fasteners (M2/M2.5/M3 screws + nuts or heat-set inserts) to mount latch and hinge pin.
  - Standard **wrist strap / lanyard** (e.g. camera/paracord wrist strap).
  - **2 mm silicone O-ring cord** (or printed TPU gasket) if using a sealed clamshell seam.

## Hard rules

- Handheld, operable with bulky ski gloves (or thinner photographer gloves): joystick cap and back buttons must stick out and be easy to find and actuate by feel.
- Tool-free opening/closing on the slope (no loose bolts/screws to drop in snow).
- Snow-, wet-glove-, and splash-proof (full underwater submersion is NOT required).
- Diagonal hinge-bypassing bottom USB-C cable exit (`4.6 mm` lay-in U-slot routing from `(0, -9.9)` to `(-9.6, 0.0)` outside the `X = -3.8..+23.4 mm` `M3 × 25 mm` bottom hinge, with mating `Back Shell` diagonal clamping keeper tongue below `55.0 mm` cable pocket so the cord lifts out with the hinge bolt installed); no screen window and no mic/speaker holes; guarded `~0.75 mm` sub-flush captive buttons over both M5StickS3 side buttons.
- Integrated, sturdy **wrist strap loop**.
- **Parameterized dimensions**: Every unmeasured M5Stack dimension AND the back-button vertical offset (`btn_offset_z`) must be named Fusion user parameters so they can be updated once parts are measured or after a hand-fit test.
- Aside from being comfortably handheld, no strict outer size or weight limit.

## Design intent

- Design history export: none yet
- Original documentation and photos: none yet (using M5Stack datasheets + parameterized estimates until user measures physical parts)

## Real parts

Model simplified stand-in bodies for all three M5Stack parts first, driven by named parameters.

| Part | Model or drawing | Notes (Datasheet vs. Estimate) |
|---|---|---|
| M5StickS3 ESP32-S3 Mini IoT Dev Kit (SKU: K150) | [Product page](https://shop.m5stack.com/products/m5sticks3-esp32s3-mini-iot-dev-kit) (no STEP) | **Datasheet:** 48.0 × 24.0 × 15.0 mm. Top (+Z): Hat2-bus 2×8-pin 2.54 mm header. Bottom (-Z): USB-C + Grove HY2.0-4P port. **Estimate:** corner radius ~2 mm, Grove port offset. |
| M5StickC Joystick HAT (SKU: U073) | [Product page](https://shop.m5stack.com/products/m5stickc-joystick-hat), [Docs](https://docs.m5stack.com/en/hat/hat-joystick) (no STEP) | **Datasheet:** 24.0 × 30.0 × 17.0 mm (L × W × H). Plugs into top header of M5StickS3; omnidirectional deflection + center press. **Estimate:** plugged-in Z height above StickS3 ~26–30 mm, joystick center Z offset, shaft diameter (~4 mm) & stick protrusion (~5–6 mm), deflection angle (~25°). |
| Mini Dual Button Unit (SKU: U025) | [Product page](https://shop.m5stack.com/products/mini-dual-button-unit), [Docs](https://docs.m5stack.com/en/unit/dual_button), [Official STL](https://github.com/m5stack/M5_Hardware/blob/master/Products/U025_Unit_Dual_Button/Structures/Unit_Dual_Button.stl) | **Caliper-Measured (`v21`):** `48.0 × 24.0 × 8.0 mm` flat white base + **`17.78 × 4.09 mm` (`12.09 mm`) raised white stadium collar** + **`15.13 mm` unpressed → `14.35 mm` clicked** Red & Blue button cap height *(note: official `Unit_Dual_Button.stl` stops at `12.00 mm` and omits the `+3.04 mm` button cap protrusion!)*. |
| Grove HY2.0-4P cable | Standard M5Stack cable | Connects bottom of M5StickS3 to end of Mini Dual Button Unit. **Estimate:** needs ~12–15 mm internal bend-radius pocket below the bottom edge so cable isn't pinched. |
| Mini over-center draw latch | User-selected flat stainless toggle latch | **Datasheet (from listing):** Flat/straight stainless draw latch; 38.2 mm overall, latch body 30.5 × 15 mm, catch plate 22 × 13 mm. Fits across +X clamshell seam (catch on Back Shell, toggle body on Front Shell). **Estimate:** exact screw hole pitch & dia (~M3) to be measured on arrival. |
| Wrist strap / lanyard | Standard camera/paracord strap | Attaches to integrated bottom/side strap loop (~6 × 3 mm pass-through). |

## Orientation and units

- Up is `+Z` (toward the Joystick HAT / top of the controller when held vertically).
- Front is `-Y` (thumb side / Joystick HAT face).
- Back is `+Y` (finger side / Mini Dual Button Unit face).
- Left / Right are `-X` / `+X` (symmetric palm-grip sides w/ guarded `-X` Power & `+X` Program buttons; offset horizontal `M3 × 25 mm` hinge at `-Z` bottom `X = -3.8..+23.4 mm` with diagonal `-X` USB-C cord exit; PATIKIL toggle latch at `+Z` top `180°` opposite with `-X` side-entry M3 nut slots on `Back Shell`).
- Units are `mm`.
- Part names: `Front Shell` (thumb/joystick/integrated rear joystick anti-tilt rails/`+20 mm` lower-front palm-heel swell/flush `-Y` lower-front wrist-strap lug/snap-captive M5 & guarded side button pockets/top push-fit guard socket/-Y front-entry top-latch nut slots), `Back Shell` (finger/full-height `Y = +8.15 mm` Dual-Button white-housing rails/snap-captive Z-flange plunger pockets/`-X` hinge bolt access tunnel/`-X` side-entry top-latch nut slots), `Hand Guard` (removable flat-printed `25°` open-bottom `35 mm` flexible `4.6 mm` PETG leaf-spring back-of-hand guard flaring `12.6 → 24.6 mm`), `Joystick Cap` (1-piece monolithic `Ø 24.0 mm` 12-ribbed `Firm-Click` mitten crown), `Joystick Cap Cup` (swappable 1-piece monolithic `Ø 18.0 mm` `Firm-Click` compact concave cup), `Joystick Retaining Clip` (`Ø 27.4 × 2.05 mm` anti-tilt keyhole spring-jaw glide puck w/ `0.53 mm` front shoulder recess), `Upper Button Plunger`, `Lower Button Plunger`, `Front M5 Button Flush`, `Front M5 Button Protruding`, `Side Power Button`, `Side Program Button`.

## Designs to borrow from

None specified.
