# Waterproof Ski Controller Case (`waterproof_case_v04`) — Assembly Guide

Step-by-step build, sealing, and cold-water test instructions for the `v23`-based balloon-free bolted waterproof case (`waterproof-guide-case/stl_case/`).

![Figure 1: Waterproof Case Overview (waterproof_case_v04)](docs/fig1_overview.png)

---

## 1. Parts, Hardware & Tools Needed

### Printed PETG Parts (`Supports: None`, pre-oriented `min_z = 0`)
- **Print new (15 parts from `waterproof-guide-case/stl_case/`):**
  - Shells (2): `wp_front_shell.stl`, `wp_back_shell.stl`
  - Bezels / Washers / Nut / Clamp (7): `wp_joy_keyed_bead_washer.stl`, `wp_joy_m36_bezel_nut.stl`, `wp_back_button_bezel.stl`, `wp_front_m5_bezel.stl`, `wp_side_power_bezel.stl`, `wp_side_program_bezel.stl`, `wp_usbc_clamp_plate.stl`
  - Controls (6): `wp_joystick_cap.stl`, `wp_upper_button_plunger.stl`, `wp_lower_button_plunger.stl`, `wp_front_m5_button_protruding.stl`, `wp_side_power_button.stl`, `wp_side_program_button.stl`
- **Reuse from your regular `v22`/`v23` case (3 parts — spares also in `stl_case/`):**
  - `Hand Guard`
  - `Joystick Cap Wide Crown` (`v22` `Ø 24 mm` 12-bump twist-lock ring)
  - `Joystick Retaining Clip` (`v21` Double-D horizontal-keyhole skirt)

### Bought Hardware & Sealing Consumables
- **Electronics:** `M5StickS3` + `M5StickC Joystick HAT` + `Mini Dual Button Unit` + `Grove HY2.0-4P` cable + dedicated ski USB-C cable (`3.5 mm` cord)
- **Fasteners (304 stainless, from your owned kit):**
  - `8× M3 × 16 mm` pan-head screws + `8× M3` standard hex nuts *(or M3 nylon locknuts)* — **perimeter O-ring seam**
  - `10× M3 × 12 mm` pan-head screws + `10× M3` **standard hex nuts** *(use thin standard hex nuts, not tall locknuts, in the side-entry bezel slots)* — **`6×` Back Button Bezel + `4×` Front M5 Bezel**
  - `4× M2 × 8 mm` pan-head screws + `4× M2` **standard hex nuts** — **`2×` Side Power Bezel + `2×` Side Program Bezel**
- **Sealing Materials:**
  - **2.0 mm Buna-N 70A O-ring cord** (`~345 mm` cut length) + **thin liquid CA super glue** (e.g., Loctite Super Glue / Krazy Glue — avoid thick gel)
  - **5–6× CONOVOZON Medium nitrile finger cots** (`B0BNJDT8M5`)
  - **4× small nylon zip-ties** (`2.5–3.6 mm` wide: `2×` clamp the bottom USB-C plate with zero nuts/screws, `1×` turtleneck neck, `1×` strain-relief tab)
  - **Camera / GoPro wrist strap**

### Tools
- Phillips screwdriver (for M2 & M3 pan-head screws)
- Fresh single-edge razor blade + rubbing alcohol (for O-ring scarf splice)
- Fine scissors (for slitting/trimming finger cots)
- `320-grit` sandpaper on a dead-flat table (15-second O-ring land prep)
- Small tweezers or needle-nose pliers (to slide nuts into bezel slots)

---

## 2. Prep the Prints & Splice the O-Ring (5 Minutes)

![Figure 2: Unbroken Y = 0 Buna-N O-Ring & 8-Bolt Perimeter Clamp](docs/fig2_oring_and_bolts.png)

1. **Remove brims & dry-test threads:**
   - Peel the outer brims cleanly off all parts.
   - Dry-thread **`wp_joy_m36_bezel_nut.stl`** into **`wp_front_shell.stl`** a few times by hand so the horizontal `M36 × 2` PETG threads burnish smooth.
   - Verify **`wp_joy_keyed_bead_washer.stl`** slides straight into `wp_front_shell.stl` with its two `±X` tabs seated in the horizontal keyways (zero rotation).
2. **Flat-lap `Back Shell`'s `Y = 0` O-ring mating face (IMPORTANT):**
   - Place a sheet of **`320-grit` sandpaper** on a flat table and rub `wp_back_shell.stl`'s flat `Y = 0` split face in gentle figure-8s for **~15 seconds**. This flattens upright-print vertical micro-grooves so the Buna-N O-ring seals cleanly with zero capillary weeping. Wipe away dust.
3. **Cut & CA-splice the `2.0 mm` Buna-N 70A O-ring (`~345 mm` loop):**
   - Press the unglued `2.0 mm` Buna-N cord all the way around `wp_front_shell.stl`'s `Y = 0` groove to mark exact length (`~345 mm`) with **zero stretching** — make the join fall along the **middle of a straight vertical side** (never on a corner).
   - Cut both ends at a matching **`45°` diagonal scarf angle** with a fresh razor blade, wipe both cut faces with rubbing alcohol, apply one tiny dot of **thin liquid CA super glue**, press aligned for **20 seconds**, and let cure 2 minutes. Gently tug-test the splice, then seat the continuous loop into `Front Shell`'s groove.

---

## 3. Pre-Load Captive Nuts & Snap-In Internal Buttons (Do Before Electronics!)

> **Order matters:** It is much easier to seat all internal buttons and bezel nuts **before** installing the electronics and **before** clamping the finger cots.

### Step A — `Back Shell` (`wp_back_shell.stl`)
1. **Install `Upper` & `Lower Button Plungers`:**
   - From **inside** `Back Shell`, push **`wp_upper_button_plunger.stl`** (the one with the raised horizontal tactile ridge) outward into the **upper** slot until its flex-slotted ears **click past** the vertical snap ribs (`Upper` glides freely with zero friction and stays captive).
   - Push **`wp_lower_button_plunger.stl`** (smooth face) into the **lower** slot until it clicks past its snap ribs.
2. **Pre-load 6× `M3` standard hex nuts:**
   - Slide `6× M3` standard hex nuts into the 6 `45°`-peaked side-entry slots along the left and right outer edges of `Back Shell`'s back bezel pad (`3` on `-X`, `3` on `+X`). *(A short M3 screw poked in from the back helps align each nut cleanly.)*
3. **Install Back Dual-Button Finger Cot & Bezel:**
   - Take **1 finger cot**, slit it lengthwise down one side (trimming off just the thick rolled cuff ring and closed tip), and cut/leave the flat sheet at **`42–45 mm` wide (`X`) × `55–60 mm` tall (`Z`)**:
     - **`42–45 mm` wide:** spans past the `6× M3` screw holes with generous grab margin around the entire `25.8 mm`-wide U-groove — **you can screw the `M3 × 12 mm` screws straight through the nitrile** (no need to stay inside the holes).
     - **`55–60 mm` tall:** gives extra vertical drape slack over both protruding plungers so clamping never preloads/presses the buttons down.
   - Lay the flat nitrile sheet centered across both protruding back plungers and the surrounding U-groove on `Back Shell`.
   - Place **`wp_back_button_bezel.stl`** (clamping bead facing **inward** into the U-groove!) over the nitrile sheet.
   - Drive **`6× M3 × 12 mm`** screws through the bezel and straight through the nitrile into the 6 captive M3 nuts, tightening evenly in a crisscross pattern until snug (don't over-torque; just pull the bezel flush so the bead pinches the nitrile uniformly). Trim any loose excess nitrile outside the bezel edges.
   - **Check:** Press both paddles from outside through the nitrile — both should sit fully unpressed at rest, travel smoothly, and spring back freely.

### Step B — `Front Shell` (`wp_front_shell.stl`) Internal Buttons & Joystick Skirt

![Figure 3: Joystick, Front M5 & Guarded Side Button Seals](docs/fig3_front_and_sides.png)

1. **Install `Front M5`, `Side Power`, and `Side Program` buttons:**
   - From **inside** `Front Shell`, gently push **`wp_front_m5_button_protruding.stl`** outward into the front `M5` tunnel until its flange clicks past the vertical snap cheeks.
   - Push **`wp_side_power_button.stl`** outward into the `-X` (left, lower) side bore until it clicks past its snap ribs.
   - Push **`wp_side_program_button.stl`** outward into the `+X` (right, upper) side bore until it clicks past its snap ribs.
2. **Install the Double-D `Joystick Retaining Clip` & `wp_joystick_cap.stl`:**
   - Hold your **`Joystick Retaining Clip`** (`v21` Double-D skirt) sideways (`21.3 mm` flats across `X`), angle it `~15°` past `Front Shell`'s lower cradle ribs onto the lower runway, rotate `90°` flat, and slide it straight up (`+Z`) under both upper anti-tilt rails.
   - Shift the skirt **Right (`+X`)**, poke **`wp_joystick_cap.stl`** inward from the outside through the `Ø 9.5 mm` keyhole opening on the left, and push both to center (`X = 0`) until the keyhole jaws **click** around the cap's neck.
   - Drop **`Joystick Cap Wide Crown`** (`v22` 12-bump ring) over `wp_joystick_cap.stl` rotated `~45°` counter-clockwise, then **twist `~45°` clockwise until it clicks tight**. *(No finger cot yet — you'll pull 1 intact finger cot over the assembled `Wide Crown` and clamp it with the keyed washer & `M36 × 2` nut in **Section 5, Step 3** below, or right now if you prefer!)*
3. **Seal `Front M5 Button Protruding`:**
   - Slide **`4× M3` standard hex nuts** into the 4 `45°`-peaked side-entry slots on the left/right edges of `Front Shell`'s palm swell.
   - Pull **1 intact finger cot** smoothly over the protruding `Front M5` tip (avoid stretching a flat sheet drum-tight so the button stays fully proud!) and flatten its skirt across the recessed `Front M5` U-groove.
   - Nest **`wp_front_m5_bezel.stl`** (bead facing **inward**, counterbored screw pockets facing **outward**) flush into the curved palm recess over the cot and drive **`4× M3 × 12 mm`** screws straight through the nitrile evenly in an X-pattern until the screw heads seat flush inside the counterbores. Trim excess outer nitrile.
4. **Seal `Side Power` (`-X`) & `Side Program` (`+X`):**
   - Slide **`4× M2` standard hex nuts** (`2` on `-X`, `2` on `+X`) into the 4 `45°`-peaked front-entry slots just above and below each side bezel pad.
   - Cut **1 slit finger cot** into two flat patches: **`~18–20 × 26–28 mm`** for `Side Power` (`-X`) and **`~18–20 × 28–30 mm`** for `Side Program` (`+X`).
   - Lay one patch over `-X` `Side Power`, place **`wp_side_power_bezel.stl`** (bead facing **inward**), and drive **`2× M2 × 8 mm`** screws straight through the nitrile evenly.
   - Lay the second patch over `+X` `Side Program`, place **`wp_side_program_bezel.stl`** (bead facing **inward**), and drive **`2× M2 × 8 mm`** screws straight through the nitrile evenly. Trim excess outer nitrile.
   - **Check:** Press all 3 buttons (`Front M5`, `Side Power`, `Side Program`) from outside through the nitrile — confirm clean glide and that the two side buttons sit `~0.9 mm` sub-flush inside their bezel guard collars.

---

## 4. Route the USB-C Cable & Seal the Bottom Exit (100% Zip-Tie — Zero Nuts!)

![Figure 4: Bottom USB-C Finger-Cot "Turtleneck" & Strain-Relief Cleat](docs/fig4_usbc_bottom.png)

> **Do this before closing the clamshell!**

1. **Prepare the finger-cot "turtleneck" on your dedicated ski USB-C cable:**
   - Take **1 finger cot** and snip a **tiny `2–3 mm` pinhole** right in the center of its closed tip.
   - Stretch that tiny pinhole over the USB-C plug (a tiny drop of soapy water makes it glide right over) and slide it down onto the `3.5 mm` cable jacket (leaving `~40 mm` of cable + plug above the cot tip to plug into M5StickS3, with the cot's **open skirt facing UP** toward the USB-C plug).
   - Cinch **zip-tie #1** snugly (not crushing the wire) around the stretched nitrile neck gripping the `3.5 mm` cord.
2. **Thread through `USB-C Clamp Plate` & `Front Shell`:**
   - Pass the USB-C plug UP through the `13.2 × 8.2 mm` stadium window of **`wp_usbc_clamp_plate.stl`** (clamping bead facing **UP** toward `Front Shell`, coplanar strain-relief tab pointing **forward `-Y`** toward the wrist-strap lug).
   - Pass the USB-C plug UP through `Front Shell`'s bottom `13.0 × 8.0 mm` stadium bore into the cable pocket.
3. **Zip-tie clamp the turtleneck skirt & anchor strain relief (5 seconds, zero nuts!):**
   - Spread the finger cot's open skirt smoothly across `Front Shell`'s bottom U-groove (`Z = -63.0 mm`) and press **`wp_usbc_clamp_plate.stl`** flush upward into the U-groove.
   - Poke **zip-tie #2** straight into the **left side-entry chute** below the bottom bolt ear (`Pair 4`) — the internal `45°` deflector automatically guides the tail straight out the bottom slot! Feed it through the left slot in `wp_usbc_clamp_plate.stl`, wrap around the outer edge of the plate, and cinch **firmly tight**.
   - Repeat on the **right side-entry chute** with **zip-tie #3**, pulling both sides evenly so the `360°` bead pinches the nitrile uniformly into the bottom U-groove.
   - Loop **zip-tie #4** through the two slots on the coplanar `-Y` strain-relief tab and cinch the `3.5 mm` USB-C cord firmly to the PETG tab **below** the nitrile turtleneck. Tug the cord gently to confirm the PETG tab takes 100% of the pull.

---

## 5. Install Electronics & Seal the Joystick

![Figure 5: Internal Electronics Stack & Captive Back Dual Buttons](docs/fig5_back_buttons.png)

1. **Assemble & plug in electronics:**
   - Plug the **Joystick HAT** firmly into `M5StickS3`, plug the **Grove HY2.0-4P** cable between `M5StickS3` and the **Mini Dual Button Unit**, and plug your routed **USB-C cable** into the bottom of `M5StickS3`.
2. **Seat electronics in `Front Shell`:**
   - Guide the Joystick HAT's bare double-flat post into the back socket of `wp_joystick_cap.stl` while lowering `M5StickS3` between `Front Shell`'s `±12.20 mm` X-rails (tuck the Grove loop cleanly into the `55 mm` bottom pocket).
   - Fold the **Mini Dual Button Unit** onto the back of `M5StickS3` with the Red/Blue buttons facing outward (`+Y`).
3. **Seal the Joystick (10-second drop-over-crown clamp):**
   - Pull **1 intact finger cot** straight over the assembled `Ø 24 mm` `Wide Crown` and lay its skirt smoothly across `Front Shell`'s circular U-groove inside the `M36 × 2` recess.
   - Drop **`wp_joy_keyed_bead_washer.stl`** (bead facing **inward** toward the shell, `±X` anti-rotation tabs aligned with the keyways) straight over `Wide Crown` onto the nitrile.
   - Drop **`wp_joy_m36_bezel_nut.stl`** straight over `Wide Crown` and thread it clockwise until firmly hand-tight (the keyed washer prevents twisting/tearing the nitrile!).
   - **Check:** Deflect the joystick full 360° and press center-click — confirm smooth motion and clean automatic recentering!

---

## 6. Bolt the Clamshell Shut & Attach `Hand Guard` + Wrist Strap

1. **Final O-ring check:** Confirm the CA-spliced `2.0 mm` Buna-N O-ring is seated cleanly all the way around `Front Shell`'s `Y = 0` groove with no pinched wires or stray nitrile.
2. **Close & bolt the 8× perimeter `M3 × 16 mm` screws:**
   - Drop **`8× M3` hex nuts** (or M3 nylon locknuts) into the 8 point-up exterior hex sockets on `Front Shell` (`2` at top, `2` upper-mid, `2` lower-mid, `2` at bottom).
   - Close **`Back Shell`** straight onto `Front Shell` along `Y = 0` (confirm the Dual Button Unit seats inside `Back Shell`'s `Y = +8.15 mm` rails without pinching).
   - Insert **`8× M3 × 16 mm`** screws from `Back Shell`'s `+Y` teardrop counterbores and tighten **gradually in an alternating crisscross star pattern** (top → bottom → mid → repeat) so the `2.0 mm` Buna-N O-ring compresses evenly all around the `Y = 0` seam until the shells meet flush.
3. **Click on `Hand Guard` & attach wrist strap:**
   - Push your existing **`Hand Guard`** snap tenons into `Front Shell`'s upper-right mortise until they click locked.
   - Lark's-head knot your camera wrist strap through the flush `-Y` lower-front wrist-strap lug.

---

## 7. Mandatory Pre-Ski Slush (or Kitchen Ice-Water) & Freezer Test

1. **Dry paper-towel test first:** Assemble the full waterproof case with a **dry paper towel** packed inside instead of electronics (touching the `Y = 0` seam, behind buttons/joystick, and wrapped around the routed & clamped USB-C cable). *(Optional: dot the paper towel with washable marker so even one drop shows immediately.)*
2. **Freeze for 2 hours** at `-15°C` to `-20°C`.
3. **Wet slush OR kitchen ice-water bath test (exercise every control cold & wet):**
   - **With snow:** Pack in wet melting slush for 15 minutes while flexing all controls.
   - **Without snow (at home):** Submerge the cold case **1–2 inches deep in a bowl of ice cubes + cold water** and flex every control while wet (full 360° joystick + center-click 10×, plus 10–20× presses on `Upper`, `Lower`, `Front M5`, `Side Power`, and `Side Program`) — watch for tiny air bubbles that pinpoint any under-tightened bezel. Leave soaking in the ice bath (including the bottom USB-C turtleneck) for **10–15 minutes**, optionally finishing with a gentle 1–2 min cold sink-faucet rinse on all 6 sides.
4. **Dry outside thoroughly & inspect:** Towel-dry the exterior completely (shake/blot water out of the `M36 × 2` joystick recess and bezel edges), unbolt the 8 `M3` screws, and confirm the paper towel inside is **100% bone dry** before installing electronics for the mountain.
