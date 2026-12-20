# Handoff: Waterproof Ski Controller Case & Coupons (`waterproof-guide-case/`)

Subproject of [SPEC_V2_WATERPROOF.md](../SPEC_V2_WATERPROOF.md) (Draft v3.0). Kept completely isolated from the active non-waterproof `guide_case` Fusion document (`v22`/`v23`).

## Where things stand

- **Full Waterproof Case (`waterproof_case_v04` — BUILT & VERIFIED 2026-12-20):**
  - Fusion document tag: `waterproof_case` (`python3 run.py waterproof-guide-case/steps/<NAME>.py --project waterproof-guide-case --doc waterproof_case`)
  - Latest saved version: **`waterproof-guide-case/versions/waterproof_case_v04.f3d`** (`23` bodies, `0` static overlaps, `242/242` kinematic & drop-over-crown checks at `0.0000 mm³`, `0` unhealthy timeline items across `873` features)
  - `v04` upgrades (only **3 parts** changed vs `v03` — `wp_front_shell.stl`, `wp_back_shell.stl`, `wp_usbc_clamp_plate.stl`): slimmed, inset (`|X| = 22.3 mm`), rounded (`R = 3.5 mm`), and `45°` top/bottom-tapered perimeter bolt ears (`-4.8 mm` slimmer grip!) + 100% nut-free, screw-free **dual zip-tie bottom USB-C clamp** with built-in `45°` deflector chutes exiting straight out the outer sides of `Pair 4`.
  - Exported STLs: **all 19 pre-oriented, grounded (`min_z = 0`), `Supports: None` binary STLs** in `waterproof-guide-case/stl_case/` *(already-printed black PETG `Hand Guard`, `v22` `Wide Crown`, and `v21` Double-D `Joystick Retaining Clip` are 100% compatible)*.
  - Fasteners (all from confirmed owned `M2/M3` stainless kit): `8× M3 × 16 mm` perimeter bolts + M3 hex/locknuts, `10× M3 × 12 mm` (`6` back bezel + `4` Front M5 bezel) + M3 thin standard hex nuts, `4× M2 × 8 mm` (side bezels) + M2 thin standard hex nuts, and `4×` small zip-ties (`2` bottom USB-C clamp + `1` turtleneck neck + `1` strain-relief tab).
  - Assembly guide with annotated figures: `waterproof-guide-case/ASSEMBLY.md`.
- **Stage 1 Coupons (`coupons_v01_stage1.f3d`, tag `fingercot_coupons`):** Archived/paused in `versions/coupons_v01_stage1.f3d` and `stl/`.

## Bought / Real Parts Used in Coupons 1–3

| Part | Source / Model | Dimensions & Notes |
|---|---|---|
| CONOVOZON Disposable Nitrile Finger Cots (Blue, 100-ct, Medium) | Amazon ASIN `B0BNJDT8M5` | **DATASHEET:** Nitrile (latex-free, powder-free, textured), Medium (Asian sizing — runs slightly snug). **ESTIMATE:** ~`20–24 mm` flat unstretched width (~`40–48 × 60–65 mm` slit open). Coupon 2 outer groove kept compact at `25.8 × 37.8 mm` so one slit cot clears with ≥ 7 mm margin per side. |
| 2.0 mm Buna-N 70A O-ring cord | Already owned (`0.079"`, `-30°F` to `250°F`) | **DATASHEET:** `Ø 2.0 mm` cord, spliced at `45°` with thin liquid CA super glue into a `~110 mm` loop (`109.7 mm` centerline on Coupon 3). |
| M5StickC Joystick HAT + `v9` `Joystick Cap` | Existing hardware + `../stl/joystick_cap.stl` | **STL/DRAWING-VERIFIED:** `Ø 8.5 mm` stem, `±4.0 mm` radial slide, `+0.8 mm` click, `Ø 24 mm` thumb pad; `9.0 mm` block height matches `v9` Front Shell standoff. |
| Mini Dual Button Unit + `v9` `Upper/Lower Button Plungers` | Existing hardware + `../stl/*_button_plunger.stl` | **STL-VERIFIED:** Two `18.8 × 9.8 mm` paddle slots at `21.0 mm` center pitch, `6.0 mm` plate thickness matches `v9` Back Shell wall. |
| Fasteners (304 stainless) | Already owned kit | 6× M2.5 pan-head screws + M2.5 hex/locknuts (Coupon 2); 4× M3 screws + M3 hex/locknuts (Coupon 3). |

## Manufacturing & Print Settings

- **Material:** 100% PETG (Bambu or Prusa MK4, `0.4 mm` nozzle, zero TPU, zero supports).
- **Coupon 1:** `0.12–0.16 mm` layers, 5 perimeters, axis-vertical (all 3 parts flat on `Z = 0`).
- **Coupon 2:** `0.16–0.20 mm` layers, 5 perimeters (`C2 Button Plate` bottom-down, `C2 Bead Bezel` top-down so clamping bead prints facing `+Z` support-free).
- **Coupon 3:** `0.20 mm` layers, 5 perimeters, `102%` outer wall flow, **printed upright** (O-ring groove & mating face vertical to match `v2` shell layer lines). Lightly lap `C3 Flat Lid` mating face 15 s on `320-grit` sandpaper on a flat table.

## Orientation & Units

- Units: `mm`. `+Z` is print-bed up (build plate at `Z = 0` for all exported STLs).
- In the combined `fingercot_coupons` Fusion assembly, Coupons 1, 2, and 3 are laid out side-by-side along `+X` (with Coupon 1 & 2 clamping hardware positioned in-situ for interference verification, and Coupon 3 halves upright).
