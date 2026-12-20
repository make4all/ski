# Step 05 (Waterproof v1 — Shells, Hardware & Hand Guard):
#   Branched from working v20-v23 ski controller case into an isolated Fusion document:
#     python3 run.py waterproof-guide-case/steps/05_waterproof_v1_shells_and_hardware.py --write --project waterproof-guide-case --doc waterproof_case
#
#   Architecture (per SPEC_V2_WATERPROOF.md Draft v3.0):
#     - 100% single-material PETG, Supports: None on every part!
#     - Unbroken continuous Y = 0 Buna-N 70A 2.0 mm O-ring groove (straight-sided rounded rectangle:
#       |X| = 17.40 mm, Z = -59.00..+84.50 mm, R = 6.50 mm, 2.65 mm wide x 1.72 mm deep into Front Shell).
#     - Option A bolted waterproof perimeter: 8x recessed horizontal M3x16 mm bolts (4 symmetric pairs at
#       Z = +90.8, +44.5, -10.5, -55.0 mm), 100% outside O-ring loop. Every horizontal M3 bore/counterbore
#       prints as a 45-deg teardrop (Back Shell +Y entry) into a point-up 6-sided 5.80 mm AF exterior hex
#       nut socket (Front Shell -Y exit) -> ZERO flat bridges, ZERO nut sag!
#     - Retains ALL v20-v23 caliper-verified internals:
#       * StickS3 (24x48x14.08) + Joystick HAT (28.63x13.7) + Dual Button Unit (15.13 mm unpressed caps)
#       * Full 3-axis hardware isolation (±12.20 mm X-rails, Y = +8.15 mm Dual Button white-housing rails,
#         Y = +0.10 mm HAT rear stop, in_yb = 16.90 mm deepened plunger pocket, snap-captive button ribs)
#       * Integrated rear joystick anti-tilt rails (Y = -16.45 mm) + Ø 36.10 mm flat bearing pocket + runway
#       * External Hand Guard mortise shifted (+6.5 mm X, +2.7 mm Z) to clear M36x2 joystick nut (reuses
#         existing black PETG Hand Guard with zero reprint!)
#       * Flush -Y lower-front 8.50 mm wrist-strap lug shifted coplanar to Z = -63.00 mm flat bed.
#     - All 6 finger-cot waterproof seal recesses/grooves (zero cavity fastener penetrations):
#       1. Front Joystick (-Y, Z = 63.97): M36x2 horizontal internal thread w/ 12-o'clock bridge relief +
#          2x ±X anti-twist keyways + Ø 29.0 mm (R = 14.50 mm) smooth 2.0x0.80 U-groove (Ø 25.0 mm washer ID
#          drops straight over assembled v22 Ø 24.0 mm Wide Crown!).
#       2. Back Dual Buttons (+Y, Z = 25.5 & 46.5): flat Y = +25.00 mm pad + compact 25.8x37.8 mm U-groove +
#          6x M3x12 mm teardrop bores & point-up hex sockets outside cavity.
#       3. Front M5 Protruding (-Y, Z = 10.50): flat Y = -39.50 mm palm-swell pad + 18.4x14.0 mm U-groove +
#          4x M3x12 mm teardrop bores & 45-deg-peaked side-entry hex slots inside solid palm swell.
#       4-5. Guarded Side Power (-X, Z = 8.50) & Side Program (+X, Z = 24.00): flat |X| = 21.20 mm slim pads +
#          1.6x0.70 U-grooves (zero width added toward Y = 0!) + 2x M2x12 mm vertical (±Z) bores & 45-deg-peaked
#          front-entry M2 hex slots outside cavity.
#       6. Bottom USB-C (-Z, X = 0, Y = -9.90, Z = -63.00): 13.0x8.0 mm stadium bore (4.18 mm horizontal /
#          3.01 mm diagonal solid PETG clear of O-ring!) + 1.6x0.80 bottom U-groove + 2x M2x8 mm bores at
#          X = ±11.5 mm into blind front-entry M2 hex slots (3.6 mm unbroken solid PETG ceiling below cavity!).


def _rect_xy(x0, x1, y0, y1, z=0.0):
    return [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]


def _rect_xz(x0, x1, z0, z1, y=0.0):
    return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]


def _set_param(name, expr, comment=None):
    p = design.userParameters.itemByName(name)
    if p is None:
        design.userParameters.add(name, vi(expr), 'mm', comment or '')
    else:
        p.expression = expr
        if comment is not None:
            p.comment = comment


def _add_half_pill_profile(sketch, z_mm, rx, ry, sign_y):
    y_tan = sign_y * ry * 0.25
    pts_spline = [
        (-rx, y_tan, z_mm),
        (-rx * 0.94, sign_y * ry * 0.65, z_mm),
        (-rx * 0.72, sign_y * ry * 0.91, z_mm),
        (-rx * 0.38, sign_y * ry * 0.985, z_mm),
        (0.0, sign_y * ry, z_mm),
        (rx * 0.38, sign_y * ry * 0.985, z_mm),
        (rx * 0.72, sign_y * ry * 0.91, z_mm),
        (rx * 0.94, sign_y * ry * 0.65, z_mm),
        (rx, y_tan, z_mm),
    ]
    col = adsk.core.ObjectCollection.create()
    for p in pts_spline:
        col.add(sk_pt(sketch, p))
    sp = sketch.sketchCurves.sketchFittedSplines.add(col)
    lines = sketch.sketchCurves.sketchLines
    p_left_0 = sk_pt(sketch, (-rx, 0.0, z_mm))
    p_right_0 = sk_pt(sketch, (rx, 0.0, z_mm))
    l_right = lines.addByTwoPoints(sp.endSketchPoint, p_right_0)
    l_base = lines.addByTwoPoints(l_right.endSketchPoint, p_left_0)
    lines.addByTwoPoints(l_base.endSketchPoint, sp.startSketchPoint)
    return sketch.profiles.item(0)


def _add_front_ergo_profile(sketch, z_mm, rx, ry, x_bias, cheek_y_ratio, side_taper):
    y_side = -min(5.5, ry * 0.24)
    xl_mid = -rx * side_taper
    xr_mid = rx * side_taper + x_bias * 0.25
    y_mid = -min(15.0, ry * 0.62)
    pts_spline = [
        (-rx, y_side, z_mm),
        (xl_mid, y_mid, z_mm),
        (-rx * 0.74 + x_bias * 0.55, -ry * cheek_y_ratio, z_mm),
        (-rx * 0.36 + x_bias * 0.85, -ry * 0.99, z_mm),
        (x_bias, -ry, z_mm),
        (rx * 0.36 + x_bias * 0.85, -ry * 0.99, z_mm),
        (rx * 0.74 + x_bias * 0.55, -ry * cheek_y_ratio, z_mm),
        (xr_mid, y_mid, z_mm),
        (rx, y_side, z_mm),
    ]
    col = adsk.core.ObjectCollection.create()
    for p in pts_spline:
        col.add(sk_pt(sketch, p))
    sp = sketch.sketchCurves.sketchFittedSplines.add(col)
    lines = sketch.sketchCurves.sketchLines
    p_left_0 = sk_pt(sketch, (-rx, 0.0, z_mm))
    p_right_0 = sk_pt(sketch, (rx, 0.0, z_mm))
    l_right = lines.addByTwoPoints(sp.endSketchPoint, p_right_0)
    l_base = lines.addByTwoPoints(l_right.endSketchPoint, p_left_0)
    lines.addByTwoPoints(l_base.endSketchPoint, sp.startSketchPoint)
    return sketch.profiles.item(0)


def _loft_stations(component, stations, sign_y, prefix, name):
    lofts = component.features.loftFeatures
    lin = lofts.createInput(adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
    lin.isSolid = True
    sketches = []
    for idx, st in enumerate(stations):
        z_mm = st[0]
        pl = offset_plane(component, component.xYConstructionPlane, '%f mm' % z_mm,
                          name='pl %s s%d' % (prefix, idx))
        sk = component.sketches.add(pl)
        sk.name = 'sk %s s%d' % (prefix, idx)
        if len(st) == 3:
            prof = _add_half_pill_profile(sk, z_mm, st[1], st[2], sign_y)
        else:
            prof = _add_front_ergo_profile(sk, z_mm, st[1], st[2], st[3], st[4], st[5])
        lin.loftSections.add(prof)
        sketches.append(sk)
    f = lofts.add(lin)
    f.name = name
    for sk in sketches:
        sk.isLightBulbOn = False
    return f.bodies.item(0)


def _loft_rect_cut(component, body_target, z0, r0, z1, r1, name):
    pl0 = offset_plane(component, component.xYConstructionPlane, '%f mm' % z0, name='pl %s bot' % name)
    sk0 = component.sketches.add(pl0)
    sk0.name = 'sk %s bot' % name
    add_poly(sk0, _rect_xy(r0[0], r0[1], r0[2], r0[3], z0))

    pl1 = offset_plane(component, component.xYConstructionPlane, '%f mm' % z1, name='pl %s top' % name)
    sk1 = component.sketches.add(pl1)
    sk1.name = 'sk %s top' % name
    add_poly(sk1, _rect_xy(r1[0], r1[1], r1[2], r1[3], z1))

    lofts = component.features.loftFeatures
    lin = lofts.createInput(adsk.fusion.FeatureOperations.CutFeatureOperation)
    lin.isSolid = True
    lin.loftSections.add(profile_by_area(sk0))
    lin.loftSections.add(profile_by_area(sk1))
    lin.participantBodies = [body_target]
    f = lofts.add(lin)
    f.name = name
    sk0.isLightBulbOn = False
    sk1.isLightBulbOn = False
    return f


def _loft_rect_join(component, body_target, z0, r0, z1, r1, name):
    pl0 = offset_plane(component, component.xYConstructionPlane, '%f mm' % z0, name='pl %s bot' % name)
    sk0 = component.sketches.add(pl0)
    sk0.name = 'sk %s bot' % name
    add_poly(sk0, _rect_xy(r0[0], r0[1], r0[2], r0[3], z0))

    pl1 = offset_plane(component, component.xYConstructionPlane, '%f mm' % z1, name='pl %s top' % name)
    sk1 = component.sketches.add(pl1)
    sk1.name = 'sk %s top' % name
    add_poly(sk1, _rect_xy(r1[0], r1[1], r1[2], r1[3], z1))

    lofts = component.features.loftFeatures
    lin = lofts.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
    lin.isSolid = True
    lin.loftSections.add(profile_by_area(sk0))
    lin.loftSections.add(profile_by_area(sk1))
    lin.participantBodies = [body_target]
    f = lofts.add(lin)
    f.name = name
    sk0.isLightBulbOn = False
    sk1.isLightBulbOn = False
    return f


def _vertical_tilted_plane(component, p0_xy, u_xy, n_xy, s_mm, name):
    ox = p0_xy[0] + s_mm * n_xy[0]
    oy = p0_xy[1] + s_mm * n_xy[1]
    sk_ref = component.sketches.add(component.xYConstructionPlane)
    sk_ref.name = 'sk ref ' + name
    ln = sk_ref.sketchCurves.sketchLines.addByTwoPoints(
        sk_pt(sk_ref, (ox, oy, 0.0)),
        sk_pt(sk_ref, (ox + 25.0 * u_xy[0], oy + 25.0 * u_xy[1], 0.0)),
    )
    ln.isConstruction = True
    sk_ref.isLightBulbOn = False
    planes = component.constructionPlanes
    pin = planes.createInput()
    pin.setByAngle(ln, vi('90 deg'), component.xYConstructionPlane)
    pl = planes.add(pin)
    pl.name = name
    return pl


def _uz_pt(p0_xy, u_xy, n_xy, u_mm, s_mm, z_mm):
    return (
        p0_xy[0] + u_mm * u_xy[0] + s_mm * n_xy[0],
        p0_xy[1] + u_mm * u_xy[1] + s_mm * n_xy[1],
        z_mm,
    )


def _add_rounded_rect_yz(sketch, x_mm, yc, zc, wy, hz, r):
    y0, y1 = yc - wy / 2.0, yc + wy / 2.0
    z0, z1 = zc - hz / 2.0, zc + hz / 2.0
    r = min(r, wy / 2.0 - 0.05, hz / 2.0 - 0.05)
    pts = sketch.sketchPoints
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs
    k = 1.0 - 1.0 / math.sqrt(2.0)

    p_b0 = pts.add(sk_pt(sketch, (x_mm, y0 + r, z0)))
    p_b1 = pts.add(sk_pt(sketch, (x_mm, y1 - r, z0)))
    p_r0 = pts.add(sk_pt(sketch, (x_mm, y1, z0 + r)))
    p_r1 = pts.add(sk_pt(sketch, (x_mm, y1, z1 - r)))
    p_t1 = pts.add(sk_pt(sketch, (x_mm, y1 - r, z1)))
    p_t0 = pts.add(sk_pt(sketch, (x_mm, y0 + r, z1)))
    p_l1 = pts.add(sk_pt(sketch, (x_mm, y0, z1 - r)))
    p_l0 = pts.add(sk_pt(sketch, (x_mm, y0, z0 + r)))

    lines.addByTwoPoints(p_b0, p_b1)
    arcs.addByThreePoints(p_b1, sk_pt(sketch, (x_mm, y1 - k * r, z0 + k * r)), p_r0)
    lines.addByTwoPoints(p_r0, p_r1)
    arcs.addByThreePoints(p_r1, sk_pt(sketch, (x_mm, y1 - k * r, z1 - k * r)), p_t1)
    lines.addByTwoPoints(p_t1, p_t0)
    arcs.addByThreePoints(p_t0, sk_pt(sketch, (x_mm, y0 + k * r, z1 - k * r)), p_l1)
    lines.addByTwoPoints(p_l1, p_l0)
    arcs.addByThreePoints(p_l0, sk_pt(sketch, (x_mm, y0 + k * r, z0 + k * r)), p_b0)
    return profile_by_area(sketch)


def _add_teardrop_xz(sketch, xc, zc, dia, y_mm):
    """45-deg self-supporting teardrop bore in XZ plane (horizontal Y-axis hole, +Z peak)."""
    r = dia / 2.0
    s = r / math.sqrt(2.0)
    pts = sketch.sketchPoints
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs

    p_r = pts.add(sk_pt(sketch, (xc + s, y_mm, zc + s)))
    p_top = pts.add(sk_pt(sketch, (xc, y_mm, zc + r * math.sqrt(2.0))))
    p_l = pts.add(sk_pt(sketch, (xc - s, y_mm, zc + s)))
    lines.addByTwoPoints(p_r, p_top)
    lines.addByTwoPoints(p_top, p_l)
    arcs.addByThreePoints(p_l, sk_pt(sketch, (xc, y_mm, zc - r)), p_r)


def _add_teardrop_yz(sketch, x_mm, yc, zc, dia):
    """45-deg self-supporting teardrop bore in YZ plane (horizontal X-axis hole, +Z peak)."""
    r = dia / 2.0
    s = r / math.sqrt(2.0)
    pts = sketch.sketchPoints
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs

    p_r = pts.add(sk_pt(sketch, (x_mm, yc + s, zc + s)))
    p_top = pts.add(sk_pt(sketch, (x_mm, yc, zc + r * math.sqrt(2.0))))
    p_l = pts.add(sk_pt(sketch, (x_mm, yc - s, zc + s)))
    lines.addByTwoPoints(p_r, p_top)
    lines.addByTwoPoints(p_top, p_l)
    arcs.addByThreePoints(p_l, sk_pt(sketch, (x_mm, yc, zc - r)), p_r)


def _add_point_up_hex_xz(sketch, xc, zc, af, y_mm):
    """Point-up (+Z vertex, 30-deg-from-vertical top walls) 6-sided hex socket in XZ plane.
    Zero flat horizontal bridge -> zero nut sag on upright-printed PETG shells!"""
    h = af / 2.0
    r = af / math.sqrt(3.0)
    return add_poly(sketch, [
        (xc,     y_mm, zc + r),
        (xc + h, y_mm, zc + r / 2.0),
        (xc + h, y_mm, zc - r / 2.0),
        (xc,     y_mm, zc - r),
        (xc - h, y_mm, zc - r / 2.0),
        (xc - h, y_mm, zc + r / 2.0),
    ])


def _add_front_entry_hex_slot_xy(sketch, xc, yc, af, y_open_front, z_mm):
    h = af / 2.0
    r = af / math.sqrt(3.0)
    a = r / 2.0
    return add_poly(sketch, [
        (xc - h, y_open_front, z_mm),
        (xc - h, yc + a,       z_mm),
        (xc,     yc + r,       z_mm),
        (xc + h, yc + a,       z_mm),
        (xc + h, y_open_front, z_mm),
    ])


def _add_double_flat_xz(sketch, y_mm, z_center, dia, flat_width, flats_on_x=True, xc=0.0):
    r = dia / 2.0
    hf = flat_width / 2.0
    d_perp = math.sqrt(max(0.0, r * r - hf * hf))
    pts = sketch.sketchPoints
    arcs = sketch.sketchCurves.sketchArcs
    lines = sketch.sketchCurves.sketchLines

    if flats_on_x:
        sp_tr = pts.add(sk_pt(sketch, (xc + hf, y_mm, z_center + d_perp)))
        sp_tl = pts.add(sk_pt(sketch, (xc - hf, y_mm, z_center + d_perp)))
        sp_bl = pts.add(sk_pt(sketch, (xc - hf, y_mm, z_center - d_perp)))
        sp_br = pts.add(sk_pt(sketch, (xc + hf, y_mm, z_center - d_perp)))
        arcs.addByThreePoints(sp_tr, sk_pt(sketch, (xc, y_mm, z_center + r)), sp_tl)
        lines.addByTwoPoints(sp_tl, sp_bl)
        arcs.addByThreePoints(sp_bl, sk_pt(sketch, (xc, y_mm, z_center - r)), sp_br)
        lines.addByTwoPoints(sp_br, sp_tr)
    else:
        sp_tr = pts.add(sk_pt(sketch, (xc + d_perp, y_mm, z_center + hf)))
        sp_tl = pts.add(sk_pt(sketch, (xc - d_perp, y_mm, z_center + hf)))
        sp_bl = pts.add(sk_pt(sketch, (xc - d_perp, y_mm, z_center - hf)))
        sp_br = pts.add(sk_pt(sketch, (xc + d_perp, y_mm, z_center - hf)))
        lines.addByTwoPoints(sp_tr, sp_tl)
        arcs.addByThreePoints(sp_tl, sk_pt(sketch, (xc - r, y_mm, z_center)), sp_bl)
        lines.addByTwoPoints(sp_bl, sp_br)
        arcs.addByThreePoints(sp_br, sk_pt(sketch, (xc + r, y_mm, z_center)), sp_tr)
    return profile_by_area(sketch)


def _add_keyhole_pocket_xz(sketch, y_mm, z_center, r_circ, half_key_w, z_key_bot, top_shift_z=0.0):
    dz = math.sqrt(max(0.0, r_circ * r_circ - half_key_w * half_key_w))
    z_join = z_center - dz
    r_bot = half_key_w
    z_arc_c = z_key_bot + r_bot
    pts = sketch.sketchPoints
    arcs = sketch.sketchCurves.sketchArcs
    lines = sketch.sketchCurves.sketchLines

    p_jr = pts.add(sk_pt(sketch, ( half_key_w, y_mm, z_join)))
    p_jl = pts.add(sk_pt(sketch, (-half_key_w, y_mm, z_join)))
    p_bl = pts.add(sk_pt(sketch, (-half_key_w, y_mm, z_arc_c)))
    p_br = pts.add(sk_pt(sketch, ( half_key_w, y_mm, z_arc_c)))

    arcs.addByThreePoints(p_jr, sk_pt(sketch, (0.0, y_mm, z_center + r_circ + top_shift_z)), p_jl)
    lines.addByTwoPoints(p_jl, p_bl)
    arcs.addByThreePoints(p_bl, sk_pt(sketch, (0.0, y_mm, z_key_bot)), p_br)
    lines.addByTwoPoints(p_br, p_jr)
    return profile_by_area(sketch)


def _find_cyl_face_y(body_obj, target_r_mm, y_lo, y_hi, zc_mm, tol_r=0.45):
    best = None
    for f in body_obj.faces:
        if f.geometry.surfaceType == adsk.core.SurfaceTypes.CylinderSurfaceType:
            cyl = adsk.core.Cylinder.cast(f.geometry)
            r_mm = cyl.radius / MM
            ax = cyl.axis
            if abs(ax.y) > 0.95 and abs(r_mm - target_r_mm) < tol_r:
                ori = cyl.origin
                if abs(ori.x / MM) < 0.3 and abs(ori.z / MM - zc_mm) < 0.3:
                    bb = f.boundingBox
                    fy0, fy1 = bb.minPoint.y / MM, bb.maxPoint.y / MM
                    if fy0 >= y_lo - 0.8 and fy1 <= y_hi + 0.8:
                        span = fy1 - fy0
                        if best is None or span > best[0]:
                            best = (span, f)
    if best is None:
        raise RuntimeError('Could not find Y-axis cylinder face r=%.2f in Y=[%.2f, %.2f] zc=%.2f' %
                           (target_r_mm, y_lo, y_hi, zc_mm))
    return best[1]


def _apply_iso_metric_thread(component, cyl_face, designation, is_internal, name):
    tf = component.features.threadFeatures
    t_type = 'ISO Metric profile'
    t_class = '6H' if is_internal else '6g'
    t_info = tf.createThreadInfo(is_internal, t_type, designation, t_class)
    faces = adsk.core.ObjectCollection.create()
    faces.add(cyl_face)
    tin = tf.createInput(faces, t_info)
    tin.isFullLength = True
    tin.isModeled = True
    tin.isRightHanded = True
    f = tf.add(tin)
    f.name = name
    log('thread %r (%s %s): faces=%d' % (name, designation, t_class, f.faces.count))
    return f


def _cut_45deg_peaked_hex_slot_side(comp, body, x_open, x_center, yc, zc, af, t_nut, sx_open, name):
    """Cut a side-entry hex-nut slot along X (from x_open to x_center + af/sqrt(3)) with a 45-deg
    pitched roof in YZ so there is ZERO flat horizontal ceiling bridge on upright-printed shells!
    Nut sits centered at (x_center, yc, zc) with thickness t_nut along Y (axis along Y, bolt along Y)."""
    h_x = af / 2.0
    r_x = af / math.sqrt(3.0)
    # Cross section in YZ plane (normal X): nut spans Y = [yc - t_nut/2, yc + t_nut/2],
    # Z = [zc - h_z, zc + h_z] topped by a 45-deg roof apex so bridge width = 0!
    # Wait: for a bolt along Y, the hex flat-to-flat is in XZ (h_x = af/2, r_z = af/sqrt(3)),
    # so the slot enters from ±X, its width in Y is t_nut (e.g. 3.0 mm), and its Z profile is
    # a flat bottom at zc - h_x, vertical walls to zc + h_x, and a 45-deg roof peak at Y = yc!
    y0 = yc - t_nut / 2.0
    y1 = yc + t_nut / 2.0
    z0 = zc - h_x - 0.15
    z1 = zc + h_x + 0.15
    z_pk = z1 + t_nut / 2.0
    x_stop = x_center - sx_open * (r_x + 0.25)
    dist = abs(x_open - x_stop)
    dir_x = (-sx_open, 0, 0)
    pl = offset_plane(comp, comp.yZConstructionPlane, '%f mm' % x_open, name='pl %s' % name)
    sk = comp.sketches.add(pl)
    sk.name = 'sk %s' % name
    add_poly(sk, [
        (x_open, y0, z0),
        (x_open, y1, z0),
        (x_open, y1, z1),
        (x_open, yc, z_pk),
        (x_open, y0, z1),
    ])
    extrude(comp, profile_by_area(sk), adsk.fusion.FeatureOperations.CutFeatureOperation,
            '%f mm' % dist, dir_x, participants=[body], name=name)
    sk.isLightBulbOn = False


def _cut_45deg_peaked_hex_slot_front(comp, body, y_open, y_center, xc, zc, af, t_nut, name):
    """Cut a front-entry (-Y) hex-nut slot along Y (bolt axis along X) with a 45-deg pitched roof in XZ
    so there is ZERO flat horizontal bridge on upright-printed shells!"""
    h = af / 2.0
    r = af / math.sqrt(3.0)
    x0 = xc - t_nut / 2.0
    x1 = xc + t_nut / 2.0
    z0 = zc - h - 0.15
    z1 = zc + h + 0.15
    z_pk = z1 + t_nut / 2.0
    y_stop = y_center + r + 0.25
    dist = abs(y_stop - y_open)
    pl = offset_y_plane(comp, '%f mm' % y_open, name='pl %s' % name)
    sk = comp.sketches.add(pl)
    sk.name = 'sk %s' % name
    add_poly(sk, [
        (x0, y_open, z0),
        (x1, y_open, z0),
        (x1, y_open, z1),
        (xc, y_open, z_pk),
        (x0, y_open, z1),
    ])
    extrude(comp, profile_by_area(sk), adsk.fusion.FeatureOperations.CutFeatureOperation,
            '%f mm' % dist, (0, 1, 0), participants=[body], name=name)
    sk.isLightBulbOn = False


def run(_context: str):
    need_write('Step 05 builds Waterproof v1 Hardware, Front Shell, Back Shell, and Hand Guard')

    # Clean re-run support
    for gname in ['06 waterproof v1 controls and bezels', '05 waterproof v1 shells and hardware']:
        delete_group_by_name(gname)

    # Remove any leftover non-empty occurrences on a clean rebuild
    for i in range(root.occurrences.count - 1, -1, -1):
        root.occurrences.item(i).deleteMe()

    start = timeline().count

    with StepGuard('05 waterproof v1 shells and hardware'):
        # ---- User Parameters (Caliper-verified v23 + Waterproof v1) ----
        _set_param('stick_w', '24.0 mm', 'STL-verified M5StickS3 width')
        _set_param('stick_h', '48.0 mm', 'STL-verified M5StickS3 height')
        _set_param('stick_d', '15.0 mm', 'STL-verified M5StickS3 depth incl. M5 button')
        _set_param('joy_w', '24.0 mm', 'Drawing-verified Joystick HAT width')
        _set_param('joy_h', '28.63 mm', 'Drawing-verified Joystick HAT height')
        _set_param('joy_d', '13.7 mm', 'Drawing-verified Joystick HAT body depth')
        _set_param('joy_center_z', '15.97 mm', 'Drawing-verified shaft center above StickS3')
        _set_param('joy_shaft_d', '4.0 mm', 'Drawing-verified bare shaft diameter')
        _set_param('joy_shaft_len', '3.0 mm', 'Drawing-verified bare shaft protrusion')
        _set_param('btn_unit_w', '24.0 mm', 'STL-verified Dual Button Unit width')
        _set_param('btn_unit_h', '48.0 mm', 'STL-verified Dual Button Unit height')
        _set_param('btn_unit_d', '8.0 mm', 'Caliper-verified Dual Button flat base depth')
        _set_param('btn_cap_h', '7.13 mm', 'Caliper-verified total protrusion (15.13 - 8.00 mm)')
        _set_param('btn_pitch', '14.0 mm', 'STL-verified native button pitch')
        _set_param('btn_offset_z', '6.0 mm', 'Tunable vertical Z offset of Dual Button Unit')
        _set_param('cable_pocket_h', '55.0 mm', 'Extended v17-v23 bottom USB-C + Grove cable pocket')
        _set_param('usb_exit_y', '-9.9 mm', 'STL-verified StickS3 USB-C port centerline Y')
        _set_param('joy_opening_d', '15.6 mm', 'v20-v23 tight joystick bore')
        _set_param('oring_d', '2.0 mm', 'Owned Buna-N 70A O-ring cord diameter')
        _set_param('oring_groove_depth', '1.72 mm', 'Target ~14% squeeze on 2.0 mm Buna-N 70A cord')
        _set_param('oring_groove_w', '2.65 mm', '25% lateral fill room for 2.0 mm Buna-N cord')
        _set_param('cot_groove_w', '2.0 mm', 'Finger-cot bead-in-groove U-groove width')
        _set_param('cot_groove_d', '0.80 mm', 'Finger-cot bead-in-groove U-groove depth')
        _set_param('m3_bore_d', '3.55 mm', 'MK4IS PETG drop-through M3 bore (45-deg teardrop)')
        _set_param('m3_hex_af', '5.80 mm', 'MK4IS PETG point-up M3 hex nut socket AF')
        _set_param('m2_bore_d', '2.55 mm', 'MK4IS PETG drop-through M2 bore')
        _set_param('m2_hex_af', '4.30 mm', 'MK4IS PETG M2 hex nut socket AF')
        _set_param('joy_thread_clr', '0.24 mm', 'Perpendicular M36x2 flank clearance for horizontal PETG print')

        sw = pv('stick_w')                   # 24.0
        sh = pv('stick_h')                   # 48.0
        sd_body = 14.0
        jw = pv('joy_w')                     # 24.0
        jh = pv('joy_h')                     # 28.63
        jd = pv('joy_d')                     # 13.7
        jcz = pv('joy_center_z')             # 15.97
        jsd = pv('joy_shaft_d')              # 4.0
        jsl = pv('joy_shaft_len')            # 3.0
        bw = pv('btn_unit_w')                # 24.0
        bh = pv('btn_unit_h')                # 48.0
        bd = pv('btn_unit_d')                # 8.0
        boz = pv('btn_offset_z')             # 6.0
        bp = pv('btn_pitch')                 # 14.0
        cph = pv('cable_pocket_h')           # 55.0
        usb_y = pv('usb_exit_y')             # -9.9
        jod = pv('joy_opening_d')            # 15.6
        og_d = pv('oring_groove_depth')      # 1.72
        og_w = pv('oring_groove_w')          # 2.65
        cg_w = pv('cot_groove_w')            # 2.00
        cg_d = pv('cot_groove_d')            # 0.80
        m3_d = pv('m3_bore_d')               # 3.55
        m3_af = pv('m3_hex_af')              # 5.80
        m2_d = pv('m2_bore_d')               # 2.55
        m2_af = pv('m2_hex_af')              # 4.30

        # Caliper-verified v20-v23 internal datums
        cclr = 0.50
        in_x = 14.00
        rail_x = 12.20
        in_x_cab = 9.50
        in_xb_cab = 7.50
        in_yf = -17.00
        in_yf_cab = -14.50
        in_yb = 16.90                        # v21 deepened Dual Button pocket
        in_yb_cab = 9.50
        y_datum = -14.35
        y_db_stop = 8.15
        y_stick_back = -0.10
        y_stick_front = y_stick_back - sd_body   # -14.10
        y_db_front = -0.04
        y_db_back = y_db_front + bd              # +7.96

        in_z0 = -cph                         # -55.00
        in_z0_back = in_z0                   # -55.00 (flat bottom wall Z = -63..-55)
        in_z1 = sh + jh + 0.35               # 76.98 (tight top stop: 0.35 mm above Joystick HAT!)
        back_z1 = boz + bh + cclr            # 54.50
        z_f_shelf = -0.50
        z_b_shelf = 5.50

        z_joy = sh + jcz                     # 63.97
        z_m5_btn = 10.50
        z_pwr = 8.50
        z_prog = 24.00
        z_btn_low = boz + 23.0               # 29.0
        z_btn_high = z_btn_low + bp          # 43.0
        z_pad_low = z_btn_low - 3.5          # 25.5
        z_pad_high = z_btn_high + 3.5        # 46.5

        z_bot_dome = -63.00                  # 8.00 mm flat bottom wall (fits O-ring + USB-C blind M2 nuts!)
        z_top = 96.50                        # Fits Z = 84.50 top O-ring + Z = 90.80 top M3 bolts cleanly!

        # Unbroken straight-sided rounded-rect Y = 0 O-ring loop centerline
        or_hx = 17.40                        # |X| = 16.075..18.725 (2.075 mm outside in_x = 14.0!)
        or_z0 = -59.00                       # Z = -60.325..-57.675 (2.675 mm wall to cavity & bed!)
        or_z1 = 84.50                        # Z = 83.175..85.825 (2.075 mm above Z = 81.1 ceiling!)
        or_cz = 0.5 * (or_z0 + or_z1)        # 12.75
        or_w = 2.0 * or_hx                   # 34.80
        or_h = or_z1 - or_z0                 # 143.50
        or_r = 6.50

        # Hand Guard shifted (+6.5 mm X, +2.7 mm Z) to give +2.0 mm clearance outside M36x2 joystick nut
        # while preserving exact mortise/tenon fit for existing black PETG Hand Guard!
        g_ang = math.radians(25.0)
        g_u = (math.cos(g_ang), -math.sin(g_ang))
        g_n = (math.sin(g_ang),  math.cos(g_ang))
        g_p0 = (18.00, -14.50)
        g_zc_top = 80.50
        g_u_in = 6.50
        g_u_sh = 17.50
        g_u_face = 23.00
        g_clr = 35.00
        g_clr_top = 18.00
        g_leaf_t = 4.60
        g_w_top = 12.60
        g_w_bot = 24.60

        # Guarded side-button geometry (v20 internals, slim bezel pads at |X| = 21.20 mm)
        x_side_pad = 21.20
        side_btn_specs = [
            # (name, sx, y_col, z_col, bore_wy, bore_hz, bore_r, pkt_wy, pkt_hz, bolt_dz)
            ('Side Power Button',   -1.0, -8.80, z_pwr,  7.30,  9.10, 1.40, 9.60, 11.40, 8.20),
            ('Side Program Button',  1.0, -8.40, z_prog, 7.30, 12.10, 1.60, 9.60, 14.40, 9.70),
        ]

        # ==============================================================
        # 1. HARDWARE STAND-INS (Caliper-verified v21-v23)
        # ==============================================================
        occ_hw = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        hw = occ_hw.component
        hw.name = 'Hardware'

        sk = hw.sketches.add(hw.xYConstructionPlane)
        sk.name = 'sk hw stick'
        add_poly(sk, _rect_xy(-sw / 2.0, sw / 2.0, y_stick_front, y_stick_back, 0.0))
        f = extrude(hw, profile_by_area(sk), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                    'stick_h', (0, 0, 1), name='hw M5StickS3')
        stick_body = f.bodies.item(0)
        stick_body.name = 'M5StickS3'
        sk.isLightBulbOn = False

        pl_m5b = offset_y_plane(hw, '%f mm' % y_stick_front, name='pl hw m5btn')
        sk = hw.sketches.add(pl_m5b)
        sk.name = 'sk hw m5btn'
        add_poly(sk, _rect_xz(-5.8, 5.8, 9.5, 11.6, y_stick_front))
        extrude(hw, profile_by_area(sk), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '1 mm', (0, -1, 0), participants=[stick_body], name='hw M5 button')
        sk.isLightBulbOn = False

        pl_top = offset_plane(hw, hw.xYConstructionPlane, 'stick_h', name='pl stick top')
        sk = hw.sketches.add(pl_top)
        sk.name = 'sk hw joy body'
        add_poly(sk, _rect_xy(-jw / 2.0, jw / 2.0, y_stick_back - jd, y_stick_back, sh))
        f = extrude(hw, profile_by_area(sk), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                    'joy_h', (0, 0, 1), name='hw Joystick HAT')
        joy_body = f.bodies.item(0)
        joy_body.name = 'Joystick HAT'
        sk.isLightBulbOn = False

        pl_jf = offset_y_plane(hw, '%f mm' % (y_stick_back - jd), name='pl joy front')
        sk = hw.sketches.add(pl_jf)
        sk.name = 'sk hw joy shaft'
        prof_shaft = _add_double_flat_xz(sk, y_stick_back - jd, z_joy, jsd, 3.04, flats_on_x=True)
        extrude(hw, prof_shaft, adsk.fusion.FeatureOperations.JoinFeatureOperation,
                'joy_shaft_len', (0, -1, 0), participants=[joy_body], name='hw Joystick Shaft')
        sk.isLightBulbOn = False

        # Caliper-verified v21 Dual Button Unit (8.00 mm base + 17.78x4.09 mm white collar + 15.13 mm caps)
        pl_btn_z = offset_plane(hw, hw.xYConstructionPlane, 'btn_offset_z', name='pl btn bottom')
        sk = hw.sketches.add(pl_btn_z)
        sk.name = 'sk hw dual btn'
        add_poly(sk, _rect_xy(-bw / 2.0, bw / 2.0, y_db_front, y_db_back, boz))
        f = extrude(hw, profile_by_area(sk), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                    'btn_unit_h', (0, 0, 1), name='hw Dual Button Unit')
        btn_body = f.bodies.item(0)
        btn_body.name = 'Dual Button Unit'
        sk.isLightBulbOn = False

        pl_db_col = offset_y_plane(hw, '%f mm' % y_db_back, name='pl hw db collar')
        sk_dbc = hw.sketches.add(pl_db_col)
        sk_dbc.name = 'sk hw db collar'
        add_rounded_rect_xz(sk_dbc, 0.0, 0.5 * (z_btn_low + z_btn_high), 17.78, 31.78, 8.88, y_db_back)
        extrude(hw, profile_by_area(sk_dbc), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '4.09 mm', (0, 1, 0), participants=[btn_body], name='hw db white collar')
        sk_dbc.isLightBulbOn = False

        y_db_collar_top = y_db_back + 4.09   # +12.05
        pl_db_cap = offset_y_plane(hw, '%f mm' % y_db_collar_top, name='pl hw db caps')
        for label, zb in [('lower', z_btn_low), ('upper', z_btn_high)]:
            sk = hw.sketches.add(pl_db_cap)
            sk.name = 'sk hw btn %s' % label
            add_circle(sk, (0.0, y_db_collar_top, zb), 11.55)
            extrude(hw, profile_by_area(sk), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '3.04 mm', (0, 1, 0), participants=[btn_body], name='hw btn %s' % label)
            sk.isLightBulbOn = False

        sk = hw.sketches.add(hw.xYConstructionPlane)
        sk.name = 'sk hw cable keepout'
        add_poly(sk, _rect_xy(-7.0, 7.0, -12.0, 7.5, 0.0))
        f = extrude(hw, profile_by_area(sk), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                    '45.0 mm', (0, 0, -1), name='hw USB-C + Grove Keepout')
        f.bodies.item(0).name = 'Grove Cable Keepout'
        sk.isLightBulbOn = False

        # ==============================================================
        # 2. SCULPTED WATERPROOF PALM-GRIP SHELLS (Z = -63.0..+96.5 mm)
        #    rx >= 20.8 mm along entire Z = -63..+87.5 mm so the unbroken
        #    straight-sided |X| = 17.40 mm O-ring loop has >= 2.0 mm wall everywhere!
        # ==============================================================
        z_base_taper = in_z0 + 2.0           # -53.0
        front_stations = [
            (z_bot_dome,   20.8, 31.5, 1.5, 0.86, 0.94),
            (z_base_taper, 20.8, 35.0, 2.0, 0.87, 0.94),
            (-35.0,        20.8, 40.0, 2.5, 0.88, 0.94),
            (-15.0,        21.0, 41.0, 2.8, 0.88, 0.94),
            (0.0,          21.2, 40.5, 2.4, 0.88, 0.93),
            (15.0,         21.2, 39.8, 1.8, 0.88, 0.93),
            (30.0,         21.2, 31.0, 1.0, 0.88, 0.93),
            (46.0,         22.0, 23.0, 0.0, 0.95, 0.97),
            (63.0,         22.8, 22.6, 0.0, 0.97, 0.98),
            (80.5,         22.0, 22.2, 0.0, 0.95, 0.97),
            (87.5,         21.2, 21.6, 0.0, 0.93, 0.96),
            (z_top,        19.5, 20.5, 0.0, 0.90, 0.95),
        ]
        back_stations = [
            (z_bot_dome,   20.8, 15.0),
            (z_base_taper, 20.8, 17.0),
            (-35.0,        20.8, 19.5),
            (-15.0,        21.0, 21.8),
            (0.0,          21.2, 23.5),
            (15.0,         21.2, 25.0),
            (30.0,         21.2, 25.2),
            (46.0,         22.0, 25.2),
            (63.0,         22.8, 24.5),
            (80.5,         22.0, 24.0),
            (87.5,         21.2, 23.5),
            (z_top,        19.5, 22.0),
        ]

        # ==============================================================
        # 2A. FRONT SHELL
        # ==============================================================
        occ_f = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cf = occ_f.component
        cf.name = 'Front Shell'

        bf = _loft_stations(cf, front_stations, -1.0, 'f', 'front palm loft')
        bf.name = 'Front Shell'

        # External Top 25-deg Diagonal Hand-Guard Socket Boss (shifted +6.5 X, +2.7 Z to clear M36x2 nut!)
        pl_gboss = _vertical_tilted_plane(cf, g_p0, g_u, g_n, -8.40, 'pl f guard boss s0')
        sk_gtb = cf.sketches.add(pl_gboss)
        sk_gtb.name = 'sk f guard top boss'
        add_poly(sk_gtb, [
            _uz_pt(g_p0, g_u, g_n, 1.50,     -8.40, 53.00),
            _uz_pt(g_p0, g_u, g_n, g_u_face, -8.40, 72.20),
            _uz_pt(g_p0, g_u, g_n, g_u_face, -8.40, 90.70),
            _uz_pt(g_p0, g_u, g_n, 1.50,     -8.40, 90.70),
        ])
        extrude(cf, profile_by_area(sk_gtb), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '14.80 mm', (g_n[0], g_n[1], 0.0), participants=[bf], name='f guard top boss')
        sk_gtb.isLightBulbOn = False

        pl_gsock = _vertical_tilted_plane(cf, g_p0, g_u, g_n, -6.20, 'pl f guard sock s0')
        pl_gwin = _vertical_tilted_plane(cf, g_p0, g_u, g_n, 4.00, 'pl f guard win s0')

        sk_gs = cf.sketches.add(pl_gsock)
        sk_gs.name = 'sk f guard top socket'
        add_poly(sk_gs, [
            _uz_pt(g_p0, g_u, g_n, g_u_face + 2.0, -6.20, g_zc_top - 6.20),
            _uz_pt(g_p0, g_u, g_n, g_u_sh,         -6.20, g_zc_top - 6.20),
            _uz_pt(g_p0, g_u, g_n, g_u_sh,         -6.20, g_zc_top - 7.50),
            _uz_pt(g_p0, g_u, g_n, g_u_in,         -6.20, g_zc_top - 7.50),
            _uz_pt(g_p0, g_u, g_n, g_u_in,         -6.20, g_zc_top + 6.30),
            _uz_pt(g_p0, g_u, g_n, g_u_in + 1.20,  -6.20, g_zc_top + 7.50),
            _uz_pt(g_p0, g_u, g_n, g_u_sh,         -6.20, g_zc_top + 7.50),
            _uz_pt(g_p0, g_u, g_n, g_u_sh + 1.30,  -6.20, g_zc_top + 6.20),
            _uz_pt(g_p0, g_u, g_n, g_u_face + 2.0, -6.20, g_zc_top + 6.20),
        ])
        extrude(cf, profile_by_area(sk_gs), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '10.40 mm', (g_n[0], g_n[1], 0.0), participants=[bf], name='f guard top socket')
        sk_gs.isLightBulbOn = False

        sk_gw = cf.sketches.add(pl_gwin)
        sk_gw.name = 'sk f guard top release win'
        add_poly(sk_gw, [
            _uz_pt(g_p0, g_u, g_n, 8.00,  4.00, g_zc_top - 7.50),
            _uz_pt(g_p0, g_u, g_n, 16.80, 4.00, g_zc_top - 7.50),
            _uz_pt(g_p0, g_u, g_n, 16.80, 4.00, g_zc_top + 6.00),
            _uz_pt(g_p0, g_u, g_n, 15.30, 4.00, g_zc_top + 7.50),
            _uz_pt(g_p0, g_u, g_n, 8.00,  4.00, g_zc_top + 7.50),
        ])
        extrude(cf, profile_by_area(sk_gw), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '3.20 mm', (g_n[0], g_n[1], 0.0), participants=[bf], name='f guard top release win')
        sk_gw.isLightBulbOn = False

        # v04 Slimmed, Inset & Rounded Perimeter Bolt Ears on Front Shell (Pairs 2, 3, 4; Pair 1 inside top dome)
        # Bolts pulled inward |X| = 24.20 -> 22.30 mm (1.80 mm solid wall outside O-ring);
        # Ears slimmed |X| = 29.00 -> 26.60 mm (-4.80 mm narrower grip!) with smooth R = 3.5 mm outer nose curves
        # and 45-deg top & bottom tapers for comfortable palm feel!
        side_bolt_ears = [
            ('p2',  51.50, 22.30, False),  # Upper-mid (45-deg ramp stops at Z = 41.2 > Side Program top 37.4!)
            ('p3', -10.50, 22.30, False),  # Lower-mid (clears Side Power bottom -3.40!)
            ('p4', -52.50, 22.30, True),   # Bottom (sits flat on Z = -63.00 bed; leaves room below for zip-tie chute!)
        ]
        y_ear_front = -11.50
        y_ear_back = 11.50
        ear_hz = 9.80
        ear_r = 3.50
        k_arc = 1.0 - 1.0 / math.sqrt(2.0)

        def _add_rounded_ear_xy(sk_e, x_in_e, x_out_e, y_out, z_e, sx_e):
            pts = sk_e.sketchPoints
            lns = sk_e.sketchCurves.sketchLines
            acs = sk_e.sketchCurves.sketchArcs
            sy_e = -1.0 if y_out < 0 else 1.0
            r_loc = min(ear_r, abs(x_out_e - x_in_e) - 0.40, abs(y_out) - 0.40)
            # Square at Y = 0 split plane & inner shell wall; smooth rounded arc at outer (x_out_e, y_out) corner!
            p0 = pts.add(sk_pt(sk_e, (x_in_e, 0.0, z_e)))
            p1 = pts.add(sk_pt(sk_e, (x_out_e, 0.0, z_e)))
            p2 = pts.add(sk_pt(sk_e, (x_out_e, y_out - sy_e * r_loc, z_e)))
            p3 = pts.add(sk_pt(sk_e, (x_out_e - sx_e * r_loc, y_out, z_e)))
            p4 = pts.add(sk_pt(sk_e, (x_in_e, y_out, z_e)))
            lns.addByTwoPoints(p0, p1)
            lns.addByTwoPoints(p1, p2)
            acs.addByThreePoints(
                p2,
                sk_pt(sk_e, (x_out_e - sx_e * k_arc * r_loc, y_out - sy_e * k_arc * r_loc, z_e)),
                p3,
            )
            lns.addByTwoPoints(p3, p4)
            lns.addByTwoPoints(p4, p0)
            return profile_by_area(sk_e)

        for etag, ze, xe, on_bed in side_bolt_ears:
            z_e0 = z_bot_dome if on_bed else (ze - ear_hz / 2.0)
            z_e1 = ze + ear_hz / 2.0
            for sname, sx in [('L', -1.0), ('R', 1.0)]:
                x_in_e = sx * 17.00
                x_out_e = sx * (xe + 4.30)   # ±26.60 mm (slimmed -2.40 mm/side, 1.40 mm wall outside M3 hex!)
                pl_fe = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % z_e0, name='pl f ear %s %s' % (etag, sname))
                sk_fe = cf.sketches.add(pl_fe)
                sk_fe.name = 'sk f ear %s %s' % (etag, sname)
                _add_rounded_ear_xy(sk_fe, x_in_e, x_out_e, y_ear_front, z_e0, sx)
                extrude(cf, profile_by_area(sk_fe), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                        '%f mm' % (z_e1 - z_e0), (0, 0, 1), participants=[bf],
                        name='f bolt ear %s %s' % (etag, sname))
                sk_fe.isLightBulbOn = False
                if not on_bed:
                    dx_r = abs(x_out_e - sx * 21.20)  # 5.40 mm -> 45-deg ramp
                    pl_rb = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % (z_e0 - dx_r), name='pl f ear rb %s %s' % (etag, sname))
                    sk_rb = cf.sketches.add(pl_rb)
                    sk_rb.name = 'sk f ear rb %s %s' % (etag, sname)
                    pr_rb = _add_rounded_ear_xy(sk_rb, x_in_e, sx * 21.20, y_ear_front, z_e0 - dx_r, sx)
                    pl_rt = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % (z_e0 + 0.05), name='pl f ear rt %s %s' % (etag, sname))
                    sk_rt = cf.sketches.add(pl_rt)
                    sk_rt.name = 'sk f ear rt %s %s' % (etag, sname)
                    pr_rt = _add_rounded_ear_xy(sk_rt, x_in_e, x_out_e, y_ear_front, z_e0 + 0.05, sx)
                    lin_e = cf.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
                    lin_e.isSolid = True
                    lin_e.loftSections.add(pr_rb)
                    lin_e.loftSections.add(pr_rt)
                    lin_e.participantBodies = [bf]
                    cf.features.loftFeatures.add(lin_e).name = 'f bolt ear ramp %s %s' % (etag, sname)
                    sk_rb.isLightBulbOn = False
                    sk_rt.isLightBulbOn = False

                # Smooth 45-deg top taper cap on each ear (removes sharp upper edge under palm!)
                dz_cap = 1.80 if etag == 'p3' else 3.20
                x_cap_out = sx * (abs(x_out_e) - dz_cap)
                pl_cb = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % (z_e1 - 0.05), name='pl f ear cb %s %s' % (etag, sname))
                sk_cb = cf.sketches.add(pl_cb)
                sk_cb.name = 'sk f ear cb %s %s' % (etag, sname)
                pr_cb = _add_rounded_ear_xy(sk_cb, x_in_e, x_out_e, y_ear_front, z_e1 - 0.05, sx)
                pl_ct = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % (z_e1 + dz_cap), name='pl f ear ct %s %s' % (etag, sname))
                sk_ct = cf.sketches.add(pl_ct)
                sk_ct.name = 'sk f ear ct %s %s' % (etag, sname)
                pr_ct = _add_rounded_ear_xy(sk_ct, x_in_e, x_cap_out, y_ear_front, z_e1 + dz_cap, sx)
                lin_c = cf.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
                lin_c.isSolid = True
                lin_c.loftSections.add(pr_cb)
                lin_c.loftSections.add(pr_ct)
                lin_c.participantBodies = [bf]
                cf.features.loftFeatures.add(lin_c).name = 'f bolt ear top taper %s %s' % (etag, sname)
                sk_cb.isLightBulbOn = False
                sk_ct.isLightBulbOn = False

        # Stepped Front Cavity (Z = -55.0..+77.2 mm + 4.0 mm 45-deg ceiling -> stops at Z = 81.10 mm,
        # leaving 2.075 mm solid PETG below the Z = 84.50 mm top O-ring groove!)
        pl_fcab = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % in_z0, name='pl front cab cav')
        sk = cf.sketches.add(pl_fcab)
        sk.name = 'sk front cable cavity'
        add_poly(sk, _rect_xy(-in_x_cab, in_x_cab, in_yf_cab, 0.0, in_z0))
        extrude(cf, profile_by_area(sk), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (0.5 - in_z0), (0, 0, 1), participants=[bf], name='front cable cavity')
        sk.isLightBulbOn = False

        pl_felec = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % z_f_shelf, name='pl front elec cav')
        sk = cf.sketches.add(pl_felec)
        sk.name = 'sk front elec cavity'
        add_poly(sk, _rect_xy(-in_x, in_x, in_yf, 0.0, z_f_shelf))
        extrude(cf, profile_by_area(sk), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (in_z1 - z_f_shelf), (0, 0, 1), participants=[bf], name='front elec cavity')
        sk.isLightBulbOn = False

        f_pyr_h = 4.00                       # Z = 77.10 -> 81.10 mm (clean 13 mm Y bridge, clear of Z=84.5 O-ring!)
        _loft_rect_cut(
            cf, bf,
            in_z1 - 0.10, (-in_x, in_x, in_yf, 0.0),
            in_z1 - 0.10 + f_pyr_h, (-in_x + f_pyr_h, in_x - f_pyr_h, in_yf + f_pyr_h, 0.0),
            'front cavity 45deg ceiling',
        )

        # Flush lower-front (-Y) wrist-strap lug on Front Shell (coplanar on Z = -63.00 mm bed!)
        xc_flug = 1.50
        pl_fbase = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % z_bot_dome, name='pl front base lug')
        sk_flg = cf.sketches.add(pl_fbase)
        sk_flg.name = 'sk front wrist strap lug'
        add_poly(sk_flg, _rect_xy(xc_flug - 9.00, xc_flug + 9.00, -44.20, -26.00, z_bot_dome))
        extrude(cf, profile_by_area(sk_flg), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '8.50 mm', (0, 0, 1), participants=[bf], name='front wrist strap lug')
        sk_flg.isLightBulbOn = False

        pl_fss = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % (z_bot_dome - 1.0), name='pl front strap slot')
        sk_fss = cf.sketches.add(pl_fss)
        sk_fss.name = 'sk front strap slot'
        add_poly(sk_fss, _rect_xy(xc_flug - 5.00, xc_flug + 5.00, -41.20, -36.20, z_bot_dome - 1.0))
        extrude(cf, profile_by_area(sk_fss), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '10.50 mm', (0, 0, 1), participants=[bf], name='front wrist strap slot')
        sk_fss.isLightBulbOn = False

        flug_outer_edges = [
            e for e in bf.edges
            if e.geometry.curveType == adsk.core.Curve3DTypes.Line3DCurveType
            and abs(e.startVertex.geometry.x / MM - e.endVertex.geometry.x / MM) < 0.05
            and abs(e.startVertex.geometry.y / MM - e.endVertex.geometry.y / MM) < 0.05
            and abs(abs(e.startVertex.geometry.x / MM - xc_flug) - 9.00) < 0.12
            and abs(e.startVertex.geometry.y / MM - (-44.20)) < 0.12
        ]
        add_fillet(cf, flug_outer_edges, '2.5 mm', 'front wrist strap lug outer fillet')

        # Tighter ±12.20 mm Front X-rails + Front Y-datum ribs (identical to v20-v23)
        pl_fr_y = offset_y_plane(cf, '-0.2 mm', name='pl front xrails')
        for side_name, x_wall, x_in in [('left', -in_x, -rail_x), ('right', in_x, rail_x)]:
            sk = cf.sketches.add(pl_fr_y)
            sk.name = 'sk front xrail low %s' % side_name
            add_poly(sk, [(x_wall, -0.2, z_f_shelf), (x_in, -0.2, z_f_shelf),
                          (x_in, -0.2, sh), (x_wall, -0.2, sh)])
            extrude(cf, profile_by_area(sk), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % (abs(in_yf) - 0.2), (0, -1, 0), participants=[bf],
                    name='front xrail low %s' % side_name)
            sk.isLightBulbOn = False

            sk = cf.sketches.add(pl_fr_y)
            sk.name = 'sk front xrail hi %s' % side_name
            add_poly(sk, [(x_wall, -0.2, sh), (x_in, -0.2, sh),
                          (x_in, -0.2, in_z1), (x_wall, -0.2, in_z1)])
            extrude(cf, profile_by_area(sk), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '13.80 mm', (0, -1, 0), participants=[bf],
                    name='front xrail hi %s' % side_name)
            sk.isLightBulbOn = False

            # v02 Hard 45-deg self-supporting top-stop bevel on upper X-rails (Z = 76.98 -> 80.50 mm):
            # Narrows from |X| = 12.20 to 12.00 at Z = 77.18 so 24 mm Joystick HAT cannot ride upward off-center!
            sx_r = -1.0 if x_in < 0 else 1.0
            rx0_a, rx1_a = min(x_wall, x_in), max(x_wall, x_in)
            x_in_top = sx_r * (abs(x_in) - 3.52)
            rx0_b, rx1_b = min(x_wall, x_in_top), max(x_wall, x_in_top)
            _loft_rect_join(
                cf, bf,
                in_z1 - 0.15, (rx0_a, rx1_a, -13.50, -0.20),
                in_z1 + 3.52, (rx0_b, rx1_b, -13.50, -0.20),
                'front joyhat topstop %s' % side_name,
            )

        for side_name, x_start, direction in [('left', -in_x, (1, 0, 0)), ('right', in_x, (-1, 0, 0))]:
            pl_rib = offset_plane(cf, cf.yZConstructionPlane, '%f mm' % x_start, name='pl front yrib %s' % side_name)
            sk = cf.sketches.add(pl_rib)
            sk.name = 'sk front yrib %s' % side_name
            add_poly(sk, [(x_start, in_yf, z_f_shelf), (x_start, y_datum, z_f_shelf),
                          (x_start, y_datum, sh), (x_start, in_yf, sh)])
            extrude(cf, profile_by_area(sk), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '3.50 mm', direction, participants=[bf], name='front yrib %s' % side_name)
            sk.isLightBulbOn = False

        # Integrated Rear Joystick Anti-Tilt Rails + Ø 36.10 mm Bearing Pocket + Runway (identical to v20-v23)
        y_jpkt_front = -18.95
        y_jpkt_back = -16.45
        r_jpkt = 18.05
        for sname, sx in [('left', -1.0), ('right', 1.0)]:
            x_out_r = sx * in_x
            x_in0 = sx * rail_x
            x_in1 = sx * 9.00
            r0 = (min(x_out_r, x_in0), max(x_out_r, x_in0), -14.35, -14.00)
            r1 = (min(x_out_r, x_in1), max(x_out_r, x_in1), y_jpkt_back, -14.00)
            _loft_rect_join(cf, bf, 51.00, r0, 54.50, r1, 'front joy rear rail ramp %s' % sname)
            pl_jrr = offset_plane(cf, cf.xYConstructionPlane, '54.45 mm', name='pl f joy rrail %s' % sname)
            sk_jrr = cf.sketches.add(pl_jrr)
            sk_jrr.name = 'sk f joy rrail %s' % sname
            add_poly(sk_jrr, _rect_xy(r1[0], r1[1], y_jpkt_back, -14.00, 54.45))
            extrude(cf, profile_by_area(sk_jrr), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % (76.70 - 54.45), (0, 0, 1), participants=[bf],
                    name='front joy rear rail %s' % sname)
            sk_jrr.isLightBulbOn = False

        hw_jkey = 13.95
        z_jkey_bot = 21.00
        pl_jp0 = offset_y_plane(cf, '%f mm' % y_jpkt_front, name='pl f joy pkt front')
        sk_jp0 = cf.sketches.add(pl_jp0)
        sk_jp0.name = 'sk f joy pkt front'
        prof_jp0 = _add_keyhole_pocket_xz(sk_jp0, y_jpkt_front, z_joy, r_jpkt, hw_jkey, z_jkey_bot, top_shift_z=0.0)

        pl_jp1 = offset_y_plane(cf, '%f mm' % y_jpkt_back, name='pl f joy pkt back')
        sk_jp1 = cf.sketches.add(pl_jp1)
        sk_jp1.name = 'sk f joy pkt back'
        prof_jp1 = _add_keyhole_pocket_xz(sk_jp1, y_jpkt_back, z_joy, r_jpkt, hw_jkey, z_jkey_bot, top_shift_z=2.50)

        lofts_jp = cf.features.loftFeatures
        lin_jp = lofts_jp.createInput(adsk.fusion.FeatureOperations.CutFeatureOperation)
        lin_jp.isSolid = True
        lin_jp.loftSections.add(prof_jp0)
        lin_jp.loftSections.add(prof_jp1)
        lin_jp.participantBodies = [bf]
        f_jp = lofts_jp.add(lin_jp)
        f_jp.name = 'front joy flat bearing pocket'
        sk_jp0.isLightBulbOn = False
        sk_jp1.isLightBulbOn = False

        # ---- SEAL 1: Front Joystick M36x2 Drop-Over-Crown Threaded Bezel Boss ----
        #   - Boss cylinder OD = 40.00 mm (R = 20.00 mm) from Y = -19.00 -> -26.80 mm w/ 45-deg -Z underside ramp
        #   - Counterbore floor at Y = -21.50 mm (2.55 mm wall ahead of -18.95 pocket)
        #   - Smooth U-groove at r_g = 14.50 mm (Ø 29.00 mm), 2.00 mm wide x 0.80 mm deep (to Y = -20.70, 1.75 mm wall)
        #   - Washer counterbore R = 16.20 mm (Ø 32.40 mm), Y = -21.50..-23.15 mm
        #   - M36x2 6H internal thread pre-bore R = 17.00 mm (Ø 34.00 mm), Y = -23.15..-26.80 mm (3.65 mm = 1.8 turns)
        #   - 12-o'clock flat bridge-relief chord at Z = z_joy + 16.50 mm so horizontal thread prints Supports: None!
        y_jb_floor = -21.50
        y_jb_th0 = -23.15
        y_jb_face = -26.80
        r_jb_out = 20.00
        r_jb_rg = 14.50
        r_jb_cb = 16.20
        r_jb_th = 17.00

        # Outer circular boss with 45-deg -Z self-supporting skirt (blends cleanly down into Front Shell!)
        pl_jb_in = offset_y_plane(cf, '-19.00 mm', name='pl f joy bezel boss')
        sk_jbo = cf.sketches.add(pl_jb_in)
        sk_jbo.name = 'sk f joy bezel boss'
        add_circle(sk_jbo, (0.0, -19.00, z_joy), 2.0 * r_jb_out)
        extrude(cf, profile_by_area(sk_jbo), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '%f mm' % abs(y_jb_face - (-19.00)), (0, -1, 0), participants=[bf],
                name='f joy bezel outer boss')
        sk_jbo.isLightBulbOn = False

        # 45-deg self-supporting -Z skirt under the M36x2 boss (Y = -26.80 -> -21.00 = 5.8 mm drop below z_joy - 20)
        pl_jbsk = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % (z_joy - r_jb_out - 6.0), name='pl f joy boss ramp')
        _loft_rect_join(
            cf, bf,
            z_joy - r_jb_out - 6.5, (-12.0, 12.0, -21.5, -19.0),
            z_joy - r_jb_out + 1.5, (-12.0, 12.0, y_jb_face, -19.0),
            'f joy bezel 45deg under ramp',
        )

        # Revolved internal bore + U-groove + washer counterbore + M36x2 pre-thread bore (around Y-axis at X=0, Z=z_joy)
        sk_jrev = cf.sketches.add(cf.yZConstructionPlane)
        sk_jrev.name = 'sk f joy bezel cavity rev'
        r_gl = r_jb_rg - cg_w / 2.0          # 13.50
        r_gr = r_jb_rg + cg_w / 2.0          # 15.50
        y_gb = y_jb_floor + cg_d             # -20.70 (toward +Y into wall)
        r_bore = jod / 2.0                   # 7.80
        pts_jrev = [
            (0.0, -18.50,           z_joy),
            (0.0, -18.50,           z_joy + r_bore + 1.30),
            (0.0, -18.95,           z_joy + r_bore + 0.85),  # 45-deg inner mouth chamfer -> clears ±3.5 mm slide!
            (0.0, -19.80,           z_joy + r_bore),
            (0.0, y_jb_floor,       z_joy + r_bore),
            (0.0, y_jb_floor,       z_joy + r_gl),
            (0.0, y_gb,             z_joy + r_gl),
            (0.0, y_gb,             z_joy + r_gr),
            (0.0, y_jb_floor,       z_joy + r_gr),
            (0.0, y_jb_floor,       z_joy + r_cbore if False else z_joy + r_jb_cb),
            (0.0, y_jb_th0,         z_joy + r_jb_cb),
            (0.0, y_jb_th0,         z_joy + r_jb_th),
            (0.0, y_jb_face - 1.0,  z_joy + r_jb_th),
            (0.0, y_jb_face - 1.0,  z_joy),
        ]
        rev_lns = add_poly(sk_jrev, pts_jrev)
        axis_y = rev_lns[-1]
        revs = cf.features.revolveFeatures
        rin = revs.createInput(profile_by_area(sk_jrev), axis_y,
                               adsk.fusion.FeatureOperations.CutFeatureOperation)
        rin.setAngleExtent(False, vi('360 deg'))
        rin.participantBodies = [bf]
        f_jrev = revs.add(rin)
        f_jrev.name = 'f joy bezel cavity rev'
        sk_jrev.isLightBulbOn = False

        # Smooth fillets on U-groove bottom & lip edges (no sharp edge touches nitrile!)
        jb_bot_edges = [
            e for e in bf.edges
            if e.geometry.curveType == adsk.core.Curve3DTypes.Circle3DCurveType
            and abs(e.geometry.center.y / MM - y_gb) < 0.06
            and (abs(e.geometry.radius / MM - r_gl) < 0.06 or abs(e.geometry.radius / MM - r_gr) < 0.06)
        ]
        add_fillet(cf, jb_bot_edges, '0.45 mm', 'f joy u-groove bottom fillets')

        jb_lip_edges = [
            e for e in bf.edges
            if e.geometry.curveType == adsk.core.Curve3DTypes.Circle3DCurveType
            and abs(e.geometry.center.y / MM - y_jb_floor) < 0.06
            and any(abs(e.geometry.radius / MM - rr) < 0.06 for rr in (r_bore, r_gl, r_gr))
        ]
        add_fillet(cf, jb_lip_edges, '0.35 mm', 'f joy u-groove lip fillets')

        # Modeled M36x2 6H internal thread on Y = -26.80..-23.15 cylindrical bore
        th_face_f = _find_cyl_face_y(bf, r_jb_th, y_jb_face, y_jb_th0, z_joy)
        _apply_iso_metric_thread(cf, th_face_f, 'M36x2', True, 'f joy M36x2 internal thread')

        # 2 horizontal anti-rotation keyways at ±X (3.20 mm tall in Z, R = 15.2..17.6 mm, Y = -21.50..-27.5)
        pl_jkw = offset_y_plane(cf, '%f mm' % y_jb_floor, name='pl f joy keyways')
        for sname, sx in [('L', -1.0), ('R', 1.0)]:
            sk_kw = cf.sketches.add(pl_jkw)
            sk_kw.name = 'sk f joy keyway %s' % sname
            x0, x1 = (15.20, 18.20) if sx > 0 else (-18.20, -15.20)
            add_poly(sk_kw, _rect_xz(x0, x1, z_joy - 1.60, z_joy + 1.60, y_jb_floor))
            extrude(cf, profile_by_area(sk_kw), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '%f mm' % (abs(y_jb_face - y_jb_floor) + 1.0), (0, -1, 0), participants=[bf],
                    name='f joy keyway %s' % sname)
            sk_kw.isLightBulbOn = False

        # 12-o'clock flat bridge-relief chord on top of horizontal M36x2 thread (clears top droop for Supports: None!)
        pl_jtop = offset_y_plane(cf, '%f mm' % (y_jb_th0 + 0.1), name='pl f joy thread relief')
        sk_jt = cf.sketches.add(pl_jtop)
        sk_jt.name = 'sk f joy 12oclock relief'
        add_poly(sk_jt, _rect_xz(-5.50, 5.50, z_joy + 16.50, z_joy + 18.30, y_jb_th0 + 0.1))
        extrude(cf, profile_by_area(sk_jt), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (abs(y_jb_face - y_jb_th0) + 1.0), (0, -1, 0), participants=[bf],
                name='f joy 12oclock thread relief')
        sk_jt.isLightBulbOn = False

        # ---- SEAL 3: Front M5 Protruding Pocket + Flat Bezel Pad + U-Groove + 4x M3x12 Side-Entry Hex Slots ----
        # Internal snap-captive pocket (identical to v20-v23)
        pl_m5p0 = offset_y_plane(cf, '-16.80 mm', name='pl f m5 pkt in')
        sk_m5p0 = cf.sketches.add(pl_m5p0)
        sk_m5p0.name = 'sk f m5 pkt in'
        add_poly(sk_m5p0, _rect_xz(-9.90, 9.90, z_m5_btn - 7.50, z_m5_btn + 7.50, -16.80))

        pl_m5p1 = offset_y_plane(cf, '-17.80 mm', name='pl f m5 pkt mid')
        sk_m5p1 = cf.sketches.add(pl_m5p1)
        sk_m5p1.name = 'sk f m5 pkt mid'
        add_poly(sk_m5p1, _rect_xz(-9.90, 9.90, z_m5_btn - 7.50, z_m5_btn + 7.50, -17.80))

        pl_m5p2 = offset_y_plane(cf, '-21.20 mm', name='pl f m5 pkt out')
        sk_m5p2 = cf.sketches.add(pl_m5p2)
        sk_m5p2.name = 'sk f m5 pkt out'
        add_poly(sk_m5p2, _rect_xz(-6.50, 6.50, z_m5_btn - 4.10, z_m5_btn + 4.10, -21.20))

        lofts_m5 = cf.features.loftFeatures
        for ltag, s_a, s_b in [('straight', sk_m5p0, sk_m5p1), ('45deg seat', sk_m5p1, sk_m5p2)]:
            lin = lofts_m5.createInput(adsk.fusion.FeatureOperations.CutFeatureOperation)
            lin.isSolid = True
            lin.loftSections.add(profile_by_area(s_a))
            lin.loftSections.add(profile_by_area(s_b))
            lin.participantBodies = [bf]
            fm = lofts_m5.add(lin)
            fm.name = 'front m5btn pocket %s' % ltag
        sk_m5p0.isLightBulbOn = False
        sk_m5p1.isLightBulbOn = False
        sk_m5p2.isLightBulbOn = False

        # v02 Flush-recessed Front M5 Bezel pocket at Y = -33.20 mm (sinks 3.8 mm bezel + flush screw heads
        # inside the Y = -40.0 mm ergonomic palm swell -> ZERO boxy ridge or proud screw heads in palm!)
        y_m5_pad = -33.20
        pl_m5_trim = offset_y_plane(cf, '%f mm' % y_m5_pad, name='pl f m5 bezel pad')
        sk_m5pad = cf.sketches.add(pl_m5_trim)
        sk_m5pad.name = 'sk f m5 pad build'
        add_rounded_rect_xz(sk_m5pad, 0.0, z_m5_btn, 32.0, 27.0, 4.0, y_m5_pad)
        extrude(cf, profile_by_area(sk_m5pad), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '8.0 mm', (0, 1, 0), participants=[bf], name='f m5 bezel pad backing')
        sk_m5pad.isLightBulbOn = False

        # Recessed pocket (32.6 x 27.6 mm, R = 4.3 -> 0.30 mm clearance around 32.0 x 27.0 bezel) cut outward (-Y)
        sk_m5cut = cf.sketches.add(pl_m5_trim)
        sk_m5cut.name = 'sk f m5 pocket cut'
        add_rounded_rect_xz(sk_m5cut, 0.0, z_m5_btn, 32.6, 27.6, 4.3, y_m5_pad)
        extrude(cf, profile_by_area(sk_m5cut), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '12.0 mm', (0, -1, 0), participants=[bf], name='f m5 bezel pocket cut')
        sk_m5cut.isLightBulbOn = False

        # 45-deg self-supporting upper ceiling slope on recessed pocket (Supports: None, zero flat bridge!)
        _loft_rect_cut(
            cf, bf,
            z_m5_btn + 13.60, (-16.30, 16.30, -45.00, y_m5_pad),
            z_m5_btn + 18.80, (-16.30, 16.30, -45.00, y_m5_pad - 5.20),
            'f m5 pocket 45deg top relief',
        )

        # Smooth 45-deg bottom palm-dish bevel below the flush bezel outer face (Y = -37.0..-41.5 mm)
        _loft_rect_cut(
            cf, bf,
            z_m5_btn - 18.10, (-16.30, 16.30, -45.00, -41.50),
            z_m5_btn - 13.60, (-16.30, 16.30, -45.00, -37.00),
            'f m5 pocket 45deg bottom dish',
        )

        # M5 tunnel bore through to Y = -33.20 mm
        pl_fw = offset_y_plane(cf, '-46.0 mm', name='pl front outer cut')
        sk = cf.sketches.add(pl_fw)
        sk.name = 'sk front m5btn hole'
        add_poly(sk, [
            (-6.50, -46.0, z_m5_btn - 4.10),
            ( 6.50, -46.0, z_m5_btn - 4.10),
            ( 6.50, -46.0, z_m5_btn + 3.60),
            ( 4.30, -46.0, z_m5_btn + 5.80),
            (-4.30, -46.0, z_m5_btn + 5.80),
            (-6.50, -46.0, z_m5_btn + 3.60),
        ])
        extrude(cf, profile_by_area(sk), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '30.0 mm', (0, 1, 0), participants=[bf], name='front m5btn hole')
        sk.isLightBulbOn = False

        # Front M5 smooth U-groove (18.4 x 14.0 mm centerline, 2.0x0.80 mm) on Y = -33.20 mm
        sk_m5g = cf.sketches.add(pl_m5_trim)
        sk_m5g.name = 'sk f m5 u-groove'
        add_rounded_rect_xz(sk_m5g, 0.0, z_m5_btn, 18.4 + cg_w, 14.0 + cg_w, 3.5 + cg_w / 2.0, y_m5_pad)
        add_rounded_rect_xz(sk_m5g, 0.0, z_m5_btn, 18.4 - cg_w, 14.0 - cg_w, 3.5 - cg_w / 2.0, y_m5_pad)
        extrude(cf, annular_profile(sk_m5g), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % cg_d, (0, 1, 0), participants=[bf], name='f m5 u-groove cut')
        sk_m5g.isLightBulbOn = False

        # 4x M3x12 mm Front M5 bezel teardrop bores (11.5 mm deep -> Y = -21.70, 4.7 mm clear of cavity!)
        # + 45-deg-peaked side-entry hex slots at Y = -27.20 mm (6.0 mm behind recessed pad!)
        m5_bolts = [(-12.20, z_m5_btn - 9.00), (12.20, z_m5_btn - 9.00),
                    (-12.20, z_m5_btn + 9.00), (12.20, z_m5_btn + 9.00)]
        sk_m5b = cf.sketches.add(pl_m5_trim)
        sk_m5b.name = 'sk f m5 bolt bores'
        for bx, bz in m5_bolts:
            _add_teardrop_xz(sk_m5b, bx, bz, m3_d, y_m5_pad)
        extrude(cf, all_profiles(sk_m5b), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '11.5 mm', (0, 1, 0), participants=[bf], name='f m5 m3 bores')
        sk_m5b.isLightBulbOn = False

        for idx, (bx, bz) in enumerate(m5_bolts):
            sx_o = -1.0 if bx < 0 else 1.0
            _cut_45deg_peaked_hex_slot_side(
                cf, bf, sx_o * 22.0, bx, y_m5_pad + 6.00, bz, m3_af, 3.20, sx_o,
                'f m5 hex slot %d' % idx,
            )

        # Vertical 0-deg-overhang Snap-Past Entry Cheeks for Front M5 Button (identical to v20-v23)
        for sname, sx in [('left', -1.0), ('right', 1.0)]:
            r_c0 = (min(sx * 9.90, sx * 10.60), max(sx * 9.90, sx * 10.60), -17.05, -16.50)
            r_c1 = (min(sx * 9.90, sx * 10.60), max(sx * 9.90, sx * 10.60), -17.05, -14.60)
            _loft_rect_join(cf, bf, 1.60, r_c0, 3.60, r_c1, 'front m5 cheek ramp %s' % sname)
            pl_mc = offset_plane(cf, cf.xYConstructionPlane, '3.55 mm', name='pl f m5 cheek %s' % sname)
            sk_mc = cf.sketches.add(pl_mc)
            sk_mc.name = 'sk f m5 snap cheek %s' % sname
            add_poly(sk_mc, [
                (sx * 10.60, -17.05, 3.55), (sx * 9.90, -17.05, 3.55),
                (sx *  9.90, -15.30, 3.55), (sx * 9.16, -14.95, 3.55),
                (sx *  9.90, -14.60, 3.55), (sx * 10.60, -14.60, 3.55),
            ])
            extrude(cf, profile_by_area(sk_mc), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '13.90 mm', (0, 0, 1), participants=[bf], name='front m5 snap cheek %s' % sname)
            sk_mc.isLightBulbOn = False

        # ---- SEALS 4 & 5: Side Power (-X, Z = 8.50) & Side Program (+X, Z = 24.00) Slim Vertically-Bolted Bezels ----
        for (cname, sx, y_col, z_col, bore_wy, bore_hz, bore_r, pkt_wy, pkt_hz, bolt_dz) in side_btn_specs:
            tag = 'pwr' if sx < 0 else 'prog'
            x_pad = sx * x_side_pad          # ±21.20 mm
            pad_wy = 12.00                   # Y = y_col ± 6.0 -> back edge at -2.8..-2.4 mm (clear of Y=0 O-ring!)
            pad_hz = 2.0 * bolt_dz + 7.40    # Covers both ±Z M2 bolts with 3.7 mm margin

            # Flat side bezel pad extending from |X| = 16.0 -> 21.20 mm + outer trim at |X| = 21.20 mm!
            pl_sp = offset_plane(cf, cf.yZConstructionPlane, '%f mm' % (sx * 16.0), name='pl f %s pad' % tag)
            sk_sp = cf.sketches.add(pl_sp)
            sk_sp.name = 'sk f %s bezel pad' % tag
            _add_rounded_rect_yz(sk_sp, sx * 16.0, y_col, z_col, pad_wy, pad_hz, 2.50)
            extrude(cf, profile_by_area(sk_sp), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % (x_side_pad - 16.0), (sx, 0, 0), participants=[bf],
                    name='f %s bezel pad' % tag)
            sk_sp.isLightBulbOn = False

            # Trim any curved shell loft bulge protruding past |X| = 21.20 mm across side bezel footprint
            pl_spt = offset_plane(cf, cf.yZConstructionPlane, '%f mm' % x_pad, name='pl f %s pad trim' % tag)
            sk_spt = cf.sketches.add(pl_spt)
            sk_spt.name = 'sk f %s pad trim' % tag
            _add_rounded_rect_yz(sk_spt, x_pad, y_col, z_col, pad_wy + 1.0, pad_hz + 1.0, 2.50)
            extrude(cf, profile_by_area(sk_spt), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '3.50 mm', (sx, 0, 0), participants=[bf], name='f %s bezel pad trim' % tag)
            sk_spt.isLightBulbOn = False

            # 45-deg self-supporting -Z ramp below side bezel pad
            z_sp_bot = z_col - pad_hz / 2.0
            x_p0, x_p1 = min(sx * 18.5, x_pad), max(sx * 18.5, x_pad)
            r_sb = (min(sx * 18.5, sx * 19.3), max(sx * 18.5, sx * 19.3), y_col - 4.0, y_col + 4.0)
            r_st = (x_p0, x_p1, y_col - 4.0, y_col + 4.0)
            _loft_rect_join(cf, bf, z_sp_bot - 3.0, r_sb, z_sp_bot + 0.5, r_st, 'f %s pad 45deg ramp' % tag)

            # Guide bore through side pad
            pl_br = offset_plane(cf, cf.yZConstructionPlane, '%f mm' % (sx * 15.10), name='pl f %s bore' % tag)
            sk_br = cf.sketches.add(pl_br)
            sk_br.name = 'sk f %s bore' % tag
            _add_rounded_rect_yz(sk_br, sx * 15.10, y_col, z_col, bore_wy, bore_hz, bore_r)
            extrude(cf, profile_by_area(sk_br), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '8.0 mm', (sx, 0, 0), participants=[bf], name='f %s guide bore' % tag)
            sk_br.isLightBulbOn = False

            # Compact 1.60 x 0.70 mm smooth U-groove on |X| = 21.20 mm (stays >= 1.8 mm clear of Y=0 O-ring!)
            sg_w, sg_d = 1.60, 0.70
            sg_wy = bore_wy + 2.60           # 9.90 (outer edge = 11.50 -> y_col + 5.75 = -3.05/-2.65 mm!)
            sg_hz = bore_hz + 2.60
            pl_sg = offset_plane(cf, cf.yZConstructionPlane, '%f mm' % x_pad, name='pl f %s u-groove' % tag)
            sk_sg = cf.sketches.add(pl_sg)
            sk_sg.name = 'sk f %s u-groove' % tag
            _add_rounded_rect_yz(sk_sg, x_pad, y_col, z_col, sg_wy + sg_w, sg_hz + sg_w, 2.50)
            _add_rounded_rect_yz(sk_sg, x_pad, y_col, z_col, sg_wy - sg_w, sg_hz - sg_w, 1.70)
            extrude(cf, annular_profile(sk_sg), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '%f mm' % sg_d, (-sx, 0, 0), participants=[bf], name='f %s u-groove cut' % tag)
            sk_sg.isLightBulbOn = False

            # 2x M2x8 mm vertical (±Z) teardrop bores + 45-deg-peaked front-entry M2 hex slots
            # v02: |X| = 17.60 mm (x_side_pad - 3.60 -> 0.55 mm clear of Front M5 pocket & 0.90 mm clear of M3 nuts!)
            # and y_open = -35.0 mm so ALL 4 M2 nut slots break wide open out the curved front shoulders!
            sk_sb = cf.sketches.add(pl_sg)
            sk_sb.name = 'sk f %s m2 bores' % tag
            for sz_b in (-1.0, 1.0):
                _add_teardrop_yz(sk_sb, x_pad, y_col, z_col + sz_b * bolt_dz, m2_d)
            extrude(cf, all_profiles(sk_sb), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '6.6 mm', (-sx, 0, 0), participants=[bf], name='f %s m2 bores' % tag)
            sk_sb.isLightBulbOn = False

            for bidx, sz_b in enumerate((-1.0, 1.0)):
                _cut_45deg_peaked_hex_slot_front(
                    cf, bf, -35.0, y_col, sx * (x_side_pad - 3.20), z_col + sz_b * bolt_dz,
                    m2_af, 2.30, 'f %s m2 hex slot %d' % (tag, bidx),
                )

            # Internal snap-captive flange pocket + entry snap ribs (identical to v20-v23)
            x_pkt_in = sx * 12.05
            x_pkt_out = sx * 15.60
            pkt_dx = abs(x_pkt_out - x_pkt_in)
            y_pk0 = y_col - pkt_wy / 2.0
            y_pk1 = y_col + pkt_wy / 2.0
            z_pk0 = z_col - pkt_hz / 2.0
            z_pk1 = z_col + pkt_hz / 2.0
            pl_pk = offset_y_plane(cf, '%f mm' % y_pk0, name='pl f %s flange pocket' % tag)
            sk_pk = cf.sketches.add(pl_pk)
            sk_pk.name = 'sk f %s flange pocket' % tag
            add_poly(sk_pk, [(x_pkt_in, y_pk0, z_pk0), (x_pkt_out, y_pk0, z_pk0),
                             (x_pkt_out, y_pk0, z_pk1), (x_pkt_in, y_pk0, z_pk1 + pkt_dx)])
            extrude(cf, profile_by_area(sk_pk), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '%f mm' % pkt_wy, (0, 1, 0), participants=[bf], name='f %s flange pocket' % tag)
            sk_pk.isLightBulbOn = False

            pl_spb = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % z_pk0, name='pl f %s snap' % tag)
            for sside, y_wall, dy_in in [('front', y_pk0, 1.0), ('back', y_pk1, -1.0)]:
                sk_sb2 = cf.sketches.add(pl_spb)
                sk_sb2.name = 'sk f %s snap %s' % (tag, sside)
                add_poly(sk_sb2, [
                    (sx * 12.20, y_wall - dy_in * 0.15, z_pk0), (sx * 12.76, y_wall - dy_in * 0.15, z_pk0),
                    (sx * 12.76, y_wall, z_pk0), (sx * 12.48, y_wall + dy_in * 0.52, z_pk0),
                    (sx * 12.20, y_wall, z_pk0),
                ])
                extrude(cf, profile_by_area(sk_sb2), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                        '%f mm' % (pkt_hz - 0.80), (0, 0, 1), participants=[bf],
                        name='f %s snap rib %s' % (tag, sside))
                sk_sb2.isLightBulbOn = False

        # ---- SEAL 6: Bottom USB-C Stadium Bore (13.0 x 8.0 mm) + U-Groove + 2x Blind Front-Entry M2 Hex Slots ----
        pl_fbot = offset_plane(cf, cf.xYConstructionPlane, '%f mm' % z_bot_dome, name='pl f usb bottom')
        sk_ub = cf.sketches.add(pl_fbot)
        sk_ub.name = 'sk f usb stadium bore'
        add_rounded_rect_xy(sk_ub, 0.0, usb_y, 13.00, 8.00, 3.80, z_bot_dome)
        extrude(cf, profile_by_area(sk_ub), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '10.0 mm', (0, 0, 1), participants=[bf], name='f usb stadium bore')
        sk_ub.isLightBulbOn = False

        # Bottom U-groove (1.60 x 0.80 mm) around stadium bore (reaches Y = -3.60, Z = -62.20 -> 3.01 mm diag to O-ring!)
        sk_ug = cf.sketches.add(pl_fbot)
        sk_ug.name = 'sk f usb u-groove'
        add_rounded_rect_xy(sk_ug, 0.0, usb_y, 13.00 + 1.40 + 3.20, 8.00 + 1.40 + 3.20, 4.80, z_bot_dome)
        add_rounded_rect_xy(sk_ug, 0.0, usb_y, 13.00 + 1.40,        8.00 + 1.40,        4.00, z_bot_dome)
        extrude(cf, annular_profile(sk_ug), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '0.80 mm', (0, 0, 1), participants=[bf], name='f usb u-groove cut')
        sk_ug.isLightBulbOn = False

        # v04 Nut-Free, Screw-Free Dual Zip-Tie Bottom USB-C Clamp Chutes (X = ±12.20 mm, Y = -9.90 mm):
        # Poke a standard zip-tie straight into the outer side of Pair 4 ear (|X| = 26.6, Z = -60.8..-57.6,
        # 45-deg peaked roof -> Supports: None!) -> internal 45-deg deflector guides tail straight down through
        # the Z = -63.0 bottom opening & USB-C Clamp Plate slot! Zero nuts, zero screws, 5-second install!
        for uidx, sx_u in enumerate((-1.0, 1.0)):
            ux_in = sx_u * 10.60             # 1.80 mm solid wall outside U-groove lip |X| = 8.80 mm
            ux_out_slot = sx_u * 13.80       # 3.20 mm wide bottom drop opening centered at |X| = 12.20 mm
            ux_ext = sx_u * 28.00            # Breaks cleanly out the |X| = 26.60 mm outer side of Pair 4 ear

            # 1. Horizontal 45-deg-peaked side tunnel (Y = -12.0..-7.8 = 4.2 mm wide, Z = -60.8..-59.0 + 45-deg roof to -57.6)
            pl_uzt = offset_plane(cf, cf.yZConstructionPlane, '%f mm' % ux_ext, name='pl f usb zt horiz %d' % uidx)
            sk_uzt = cf.sketches.add(pl_uzt)
            sk_uzt.name = 'sk f usb zt horiz %d' % uidx
            add_poly(sk_uzt, [
                (ux_ext, usb_y - 2.10, -60.80),
                (ux_ext, usb_y + 2.10, -60.80),
                (ux_ext, usb_y + 2.10, -59.00),
                (ux_ext, usb_y + 0.70, -57.60),
                (ux_ext, usb_y - 0.70, -57.60),
                (ux_ext, usb_y - 2.10, -59.00),
            ])
            extrude(cf, profile_by_area(sk_uzt), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '%f mm' % abs(ux_ext - ux_in), (-sx_u, 0, 0), participants=[bf],
                    name='f usb ziptie horiz tunnel %d' % uidx)
            sk_uzt.isLightBulbOn = False

            # 2. Vertical bottom exit chute with built-in 45-deg deflector wall at |X| = 10.60 -> 13.80
            pl_uzv = offset_y_plane(cf, '%f mm' % (usb_y - 2.10), name='pl f usb zt vert %d' % uidx)
            sk_uzv = cf.sketches.add(pl_uzv)
            sk_uzv.name = 'sk f usb zt vert %d' % uidx
            add_poly(sk_uzv, [
                (ux_out_slot,          usb_y - 2.10, z_bot_dome - 0.2),
                (ux_in,                usb_y - 2.10, z_bot_dome - 0.2),
                (ux_in,                usb_y - 2.10, -60.60),
                (sx_u * 12.60,         usb_y - 2.10, -58.60),
                (ux_out_slot,          usb_y - 2.10, -58.60),
            ])
            extrude(cf, profile_by_area(sk_uzv), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '4.20 mm', (0, 1, 0), participants=[bf], name='f usb ziptie vert chute %d' % uidx)
            sk_uzv.isLightBulbOn = False

        # ---- UNBROKEN Y = 0 PERIMETER BUNA-N 70A O-RING GROOVE (on Front Shell) ----
        pl_fy0 = offset_y_plane(cf, '0.0 mm', name='pl f oring y0')
        sk_or = cf.sketches.add(pl_fy0)
        sk_or.name = 'sk f perimeter oring groove'
        add_rounded_rect_xz(sk_or, 0.0, or_cz, or_w + og_w, or_h + og_w, or_r + og_w / 2.0, 0.0)
        add_rounded_rect_xz(sk_or, 0.0, or_cz, or_w - og_w, or_h - og_w, or_r - og_w / 2.0, 0.0)
        extrude(cf, annular_profile(sk_or), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % og_d, (0, -1, 0), participants=[bf], name='f perimeter oring groove')
        sk_or.isLightBulbOn = False

        # ---- 8x ZERO-SAG PERIMETER M3x16 BOLT BORES & POINT-UP HEX SOCKETS ON FRONT SHELL ----
        perim_bolts = [
            ('p1L', -10.50,  90.80, -5.50), ('p1R', 10.50,  90.80, -5.50),
            ('p2L', -22.30,  51.50, -5.50), ('p2R', 22.30,  51.50, -5.50),
            ('p3L', -22.30, -10.50, -5.50), ('p3R', 22.30, -10.50, -5.50),
            ('p4L', -22.30, -52.50, -5.50), ('p4R', 22.30, -52.50, -5.50),
        ]
        sk_fpb = cf.sketches.add(pl_fy0)
        sk_fpb.name = 'sk f perim m3 bores'
        for _tag, bx, bz, _yhex in perim_bolts:
            _add_teardrop_xz(sk_fpb, bx, bz, m3_d, 0.0)
        extrude(cf, all_profiles(sk_fpb), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '24.0 mm', (0, -1, 0), participants=[bf], name='f perim m3 teardrop bores')
        sk_fpb.isLightBulbOn = False

        pl_fhex = offset_y_plane(cf, '-5.50 mm', name='pl f perim hex sockets')
        sk_fh = cf.sketches.add(pl_fhex)
        sk_fh.name = 'sk f perim m3 point-up hex'
        for _tag, bx, bz, _yhex in perim_bolts:
            _add_point_up_hex_xz(sk_fh, bx, bz, m3_af, -5.50)
        extrude(cf, all_profiles(sk_fh), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '20.0 mm', (0, -1, 0), participants=[bf], name='f perim m3 point-up hex sockets')
        sk_fh.isLightBulbOn = False

        # ==============================================================
        # 2B. BACK SHELL (v21 Deepened Dual-Button + Flat Y=0 O-Ring Land + 8x Teardrop Counterbores + Back Bezel)
        # ==============================================================
        occ_b = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cb = occ_b.component
        cb.name = 'Back Shell'

        bb = _loft_stations(cb, back_stations, 1.0, 'b', 'back palm loft')
        bb.name = 'Back Shell'

        # v04 Slimmed, Inset & Rounded Perimeter Bolt Ears on Back Shell (matching Front Shell Pairs 2, 3, 4)
        for etag, ze, xe, on_bed in side_bolt_ears:
            z_e0 = z_bot_dome if on_bed else (ze - ear_hz / 2.0)
            z_e1 = ze + ear_hz / 2.0
            for sname, sx in [('L', -1.0), ('R', 1.0)]:
                x_in_e = sx * 17.00
                x_out_e = sx * (xe + 4.30)
                pl_be = offset_plane(cb, cb.xYConstructionPlane, '%f mm' % z_e0, name='pl b ear %s %s' % (etag, sname))
                sk_be = cb.sketches.add(pl_be)
                sk_be.name = 'sk b ear %s %s' % (etag, sname)
                _add_rounded_ear_xy(sk_be, x_in_e, x_out_e, y_ear_back, z_e0, sx)
                extrude(cb, profile_by_area(sk_be), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                        '%f mm' % (z_e1 - z_e0), (0, 0, 1), participants=[bb],
                        name='b bolt ear %s %s' % (etag, sname))
                sk_be.isLightBulbOn = False
                if not on_bed:
                    dx_r = abs(x_out_e - sx * 21.20)
                    pl_rb = offset_plane(cb, cb.xYConstructionPlane, '%f mm' % (z_e0 - dx_r), name='pl b ear rb %s %s' % (etag, sname))
                    sk_rb = cb.sketches.add(pl_rb)
                    sk_rb.name = 'sk b ear rb %s %s' % (etag, sname)
                    pr_rb = _add_rounded_ear_xy(sk_rb, x_in_e, sx * 21.20, y_ear_back, z_e0 - dx_r, sx)
                    pl_rt = offset_plane(cb, cb.xYConstructionPlane, '%f mm' % (z_e0 + 0.05), name='pl b ear rt %s %s' % (etag, sname))
                    sk_rt = cb.sketches.add(pl_rt)
                    sk_rt.name = 'sk b ear rt %s %s' % (etag, sname)
                    pr_rt = _add_rounded_ear_xy(sk_rt, x_in_e, x_out_e, y_ear_back, z_e0 + 0.05, sx)
                    lin_e = cb.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
                    lin_e.isSolid = True
                    lin_e.loftSections.add(pr_rb)
                    lin_e.loftSections.add(pr_rt)
                    lin_e.participantBodies = [bb]
                    cb.features.loftFeatures.add(lin_e).name = 'b bolt ear ramp %s %s' % (etag, sname)
                    sk_rb.isLightBulbOn = False
                    sk_rt.isLightBulbOn = False

                dz_cap = 1.80 if etag == 'p3' else 3.20
                x_cap_out = sx * (abs(x_out_e) - dz_cap)
                pl_cb = offset_plane(cb, cb.xYConstructionPlane, '%f mm' % (z_e1 - 0.05), name='pl b ear cb %s %s' % (etag, sname))
                sk_cb = cb.sketches.add(pl_cb)
                sk_cb.name = 'sk b ear cb %s %s' % (etag, sname)
                pr_cb = _add_rounded_ear_xy(sk_cb, x_in_e, x_out_e, y_ear_back, z_e1 - 0.05, sx)
                pl_ct = offset_plane(cb, cb.xYConstructionPlane, '%f mm' % (z_e1 + dz_cap), name='pl b ear ct %s %s' % (etag, sname))
                sk_ct = cb.sketches.add(pl_ct)
                sk_ct.name = 'sk b ear ct %s %s' % (etag, sname)
                pr_ct = _add_rounded_ear_xy(sk_ct, x_in_e, x_cap_out, y_ear_back, z_e1 + dz_cap, sx)
                lin_c = cb.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
                lin_c.isSolid = True
                lin_c.loftSections.add(pr_cb)
                lin_c.loftSections.add(pr_ct)
                lin_c.participantBodies = [bb]
                cb.features.loftFeatures.add(lin_c).name = 'b bolt ear top taper %s %s' % (etag, sname)
                sk_cb.isLightBulbOn = False
                sk_ct.isLightBulbOn = False

        # Back Shell cavities (v21 deepened in_yb = 16.90 mm)
        pl_bcab = offset_plane(cb, cb.xYConstructionPlane, '%f mm' % in_z0_back, name='pl back cab cav')
        sk = cb.sketches.add(pl_bcab)
        sk.name = 'sk back cable cavity'
        add_poly(sk, _rect_xy(-in_xb_cab, in_xb_cab, 0.0, in_yb_cab, in_z0_back))
        extrude(cb, profile_by_area(sk), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (z_b_shelf + 0.5 - in_z0_back), (0, 0, 1), participants=[bb], name='back cable cavity')
        sk.isLightBulbOn = False

        pl_belec = offset_plane(cb, cb.xYConstructionPlane, '%f mm' % z_b_shelf, name='pl back elec cav')
        sk = cb.sketches.add(pl_belec)
        sk.name = 'sk back elec cavity'
        add_poly(sk, _rect_xy(-in_x, in_x, 0.0, in_yb, z_b_shelf))
        extrude(cb, profile_by_area(sk), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (back_z1 - z_b_shelf), (0, 0, 1), participants=[bb], name='back elec cavity')
        sk.isLightBulbOn = False

        b_attic_h = 12.50
        _loft_rect_cut(
            cb, bb,
            back_z1 - 0.1, (-in_x, in_x, 0.0, in_yb),
            back_z1 + b_attic_h, (-in_x + b_attic_h, in_x - b_attic_h, 0.0, in_yb - b_attic_h),
            'back cavity 45deg ceiling',
        )

        # Tighter ±12.20 mm Back X-rails + Y = +8.15 mm Dual Button white-housing stop rails (identical to v21)
        pl_br_y = offset_y_plane(cb, '0.2 mm', name='pl back xrails')
        for side_name, x_wall, x_in in [('left', -in_x, -rail_x), ('right', in_x, rail_x)]:
            sk = cb.sketches.add(pl_br_y)
            sk.name = 'sk back xrail %s' % side_name
            add_poly(sk, [(x_wall, 0.2, z_b_shelf), (x_in, 0.2, z_b_shelf),
                          (x_in, 0.2, back_z1), (x_wall, 0.2, back_z1)])
            extrude(cb, profile_by_area(sk), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % (in_yb - 0.2), (0, 1, 0), participants=[bb], name='back xrail %s' % side_name)
            sk.isLightBulbOn = False

        x_db_rail_in = 9.45
        dz_ramp = (in_yb + 0.20) - y_db_stop
        for sname, x0_p, dir_x in [('left', -12.35, (1, 0, 0)), ('right', 12.35, (-1, 0, 0))]:
            pl_bsr = offset_plane(cb, cb.yZConstructionPlane, '%f mm' % x0_p, name='pl b dbtn rail %s' % sname)
            sk_bsr = cb.sketches.add(pl_bsr)
            sk_bsr.name = 'sk b dbtn full rail %s' % sname
            add_poly(sk_bsr, [(x0_p, in_yb + 0.20, 5.50), (x0_p, y_db_stop, 5.50 + dz_ramp),
                              (x0_p, y_db_stop, back_z1), (x0_p, in_yb + 0.20, back_z1)])
            extrude(cb, profile_by_area(sk_bsr), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % (12.35 - x_db_rail_in), dir_x, participants=[bb],
                    name='b dbtn full housing rail %s' % sname)
            sk_bsr.isLightBulbOn = False

        pl_blp = offset_plane(cb, cb.yZConstructionPlane, '%f mm' % (-x_db_rail_in - 0.20), name='pl b dbtn low pad')
        sk_blp = cb.sketches.add(pl_blp)
        sk_blp.name = 'sk b dbtn low stop pad'
        add_poly(sk_blp, [(-x_db_rail_in - 0.20, in_yb + 0.20, 5.50),
                          (-x_db_rail_in - 0.20, y_db_stop, 5.50 + dz_ramp),
                          (-x_db_rail_in - 0.20, y_db_stop, 17.50),
                          (-x_db_rail_in - 0.20, in_yb + 0.20, 17.50)])
        extrude(cb, profile_by_area(sk_blp), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '%f mm' % (2.0 * (x_db_rail_in + 0.20)), (1, 0, 0), participants=[bb],
                name='b dbtn lower housing pad')
        sk_blp.isLightBulbOn = False

        # Coplanar Y = +0.10 mm upper Joystick HAT rear seat + 45-deg lower arches (identical to v20-v23)
        pl_bh_cut = offset_y_plane(cb, '-0.20 mm', name='pl b joyhat coplanar seat')
        sk_bhc = cb.sketches.add(pl_bh_cut)
        sk_bhc.name = 'sk b joyhat coplanar seat'
        add_poly(sk_bhc, _rect_xz(-12.30, 12.30, 63.00, 77.00, -0.20))
        extrude(cb, profile_by_area(sk_bhc), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '0.30 mm', (0, 1, 0), participants=[bb], name='b joyhat upper coplanar seat')
        sk_bhc.isLightBulbOn = False

        pl_bhat = offset_y_plane(cb, '0.10 mm', name='pl b joyhat backstop')
        for sname, sx in [('left', -1.0), ('right', 1.0)]:
            sk_bh = cb.sketches.add(pl_bhat)
            sk_bh.name = 'sk b joyhat backstop %s' % sname
            add_poly(sk_bh, [(sx * 13.80, 0.10, 54.40), (sx * 12.20, 0.10, 54.40),
                             (sx * 2.00, 0.10, 64.60), (sx * 2.00, 0.10, 76.60),
                             (sx * 13.80, 0.10, 76.60)])
            extrude(cb, profile_by_area(sk_bh), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '11.50 mm', (0, 1, 0), participants=[bb], name='b joyhat backstop %s' % sname)
            sk_bh.isLightBulbOn = False

        # ---- SEAL 2: Back Dual-Button Flat Bezel Pad (Y = +25.00 mm) + U-Groove + 6x M3x12 Teardrop & Hex Sockets ----
        y_b_pad = 25.00
        z_b_mid = 36.00
        pl_bpad = offset_y_plane(cb, '%f mm' % y_b_pad, name='pl b btn bezel pad')
        sk_bp = cb.sketches.add(pl_bpad)
        sk_bp.name = 'sk b btn pad build'
        add_rounded_rect_xz(sk_bp, 0.0, z_b_mid, 39.0, 48.0, 4.0, y_b_pad)
        extrude(cb, profile_by_area(sk_bp), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '8.0 mm', (0, -1, 0), participants=[bb], name='b btn bezel pad fill')
        sk_bp.isLightBulbOn = False

        sk_bpt = cb.sketches.add(pl_bpad)
        sk_bpt.name = 'sk b btn pad trim'
        add_rounded_rect_xz(sk_bpt, 0.0, z_b_mid, 40.0, 49.0, 4.0, y_b_pad)
        extrude(cb, profile_by_area(sk_bpt), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '4.0 mm', (0, 1, 0), participants=[bb], name='b btn bezel pad trim')
        sk_bpt.isLightBulbOn = False

        # 45-deg self-supporting -Z ramp below Back Button bezel pad
        _loft_rect_join(
            cb, bb,
            z_b_mid - 24.0 - 4.0, (-15.0, 15.0, 20.0, 22.0),
            z_b_mid - 23.5,       (-15.0, 15.0, 20.0, y_b_pad),
            'b btn pad 45deg ramp',
        )

        # Offset back button paddle slots (18.80 x 9.80 mm at Z = 25.5 & 46.5)
        pl_bw = offset_y_plane(cb, '30.0 mm', name='pl back btn cut')
        for label, zp in [('lower', z_pad_low), ('upper', z_pad_high)]:
            sk = cb.sketches.add(pl_bw)
            sk.name = 'sk back paddle hole %s' % label
            add_poly(sk, _rect_xz(-9.40, 9.40, zp - 4.90, zp + 4.90, 30.0))
            extrude(cb, profile_by_area(sk), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '15.0 mm', (0, -1, 0), participants=[bb], name='back paddle hole %s' % label)
            sk.isLightBulbOn = False

        # Vertical 0-deg-overhang Entry-Threshold Snap Ribs on X = ±9.45 mm rail walls (v21 Y = +12.90..+13.50 mm)
        for ptag, z_rib0, z_rib_h in [('low', 19.20, 15.20), ('hi', 37.30, 15.20)]:
            pl_brs = offset_plane(cb, cb.xYConstructionPlane, '%f mm' % z_rib0, name='pl b snap %s' % ptag)
            for sname, sx in [('left', -1.0), ('right', 1.0)]:
                sk_brs = cb.sketches.add(pl_brs)
                sk_brs.name = 'sk b plunger snap %s %s' % (ptag, sname)
                add_poly(sk_brs, [
                    (sx * (x_db_rail_in + 0.25), 12.90, z_rib0),
                    (sx * x_db_rail_in,          12.90, z_rib0),
                    (sx * 9.03,                  13.20, z_rib0),
                    (sx * x_db_rail_in,          13.50, z_rib0),
                    (sx * (x_db_rail_in + 0.25), 13.50, z_rib0),
                ])
                extrude(cb, profile_by_area(sk_brs), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                        '%f mm' % z_rib_h, (0, 0, 1), participants=[bb],
                        name='b plunger snap rib %s %s' % (ptag, sname))
                sk_brs.isLightBulbOn = False

        # Back Dual-Button smooth U-groove (23.8 x 35.8 mm centerline -> 25.8 x 37.8 mm outer, Coupon 2 proven!)
        sk_bg = cb.sketches.add(pl_bpad)
        sk_bg.name = 'sk b btn u-groove'
        add_rounded_rect_xz(sk_bg, 0.0, z_b_mid, 23.8 + cg_w, 35.8 + cg_w, 3.5 + cg_w / 2.0, y_b_pad)
        add_rounded_rect_xz(sk_bg, 0.0, z_b_mid, 23.8 - cg_w, 35.8 - cg_w, 3.5 - cg_w / 2.0, y_b_pad)
        extrude(cb, annular_profile(sk_bg), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % cg_d, (0, -1, 0), participants=[bb], name='b btn u-groove cut')
        sk_bg.isLightBulbOn = False

        # 6x M3x12 mm Back-Button Bezel bolts at X = ±16.00 mm (outside |X| = 14.0 cavity wall!)
        # + 45-deg-peaked side-entry M3 hex slots on Back Shell outer sides (zero cavity breach!)
        b_bezel_bolts = [(-16.00, 19.50), (-16.00, 36.00), (-16.00, 52.50),
                         ( 16.00, 19.50), ( 16.00, 36.00), ( 16.00, 52.50)]
        sk_bbz = cb.sketches.add(pl_bpad)
        sk_bbz.name = 'sk b btn m3 bores'
        for bx, bz in b_bezel_bolts:
            _add_teardrop_xz(sk_bbz, bx, bz, m3_d, y_b_pad)
        extrude(cb, all_profiles(sk_bbz), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '9.8 mm', (0, -1, 0), participants=[bb], name='b btn m3 bores')
        sk_bbz.isLightBulbOn = False

        for idx, (bx, bz) in enumerate(b_bezel_bolts):
            sx_o = -1.0 if bx < 0 else 1.0
            _cut_45deg_peaked_hex_slot_side(
                cb, bb, sx_o * 23.0, bx, y_b_pad - 6.00, bz, m3_af, 3.20, sx_o,
                'b btn m3 hex slot %d' % idx,
            )

        # ---- 8x ZERO-SAG PERIMETER M3x16 TEARDROP BORES & COUNTERBORES ON BACK SHELL ----
        pl_by0 = offset_y_plane(cb, '0.0 mm', name='pl b perim y0')
        sk_bpb = cb.sketches.add(pl_by0)
        sk_bpb.name = 'sk b perim m3 bores'
        for _tag, bx, bz, _yh in perim_bolts:
            _add_teardrop_xz(sk_bpb, bx, bz, m3_d, 0.0)
        extrude(cb, all_profiles(sk_bpb), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '26.0 mm', (0, 1, 0), participants=[bb], name='b perim m3 teardrop bores')
        sk_bpb.isLightBulbOn = False

        pl_bcb = offset_y_plane(cb, '4.50 mm', name='pl b perim m3 cbore')
        sk_bcb = cb.sketches.add(pl_bcb)
        sk_bcb.name = 'sk b perim m3 cbore'
        for _tag, bx, bz, _yh in perim_bolts:
            _add_teardrop_xz(sk_bcb, bx, bz, 6.80, 4.50)
        extrude(cb, all_profiles(sk_bcb), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '22.0 mm', (0, 1, 0), participants=[bb], name='b perim m3 teardrop cbore')
        sk_bcb.isLightBulbOn = False

        # ==============================================================
        # 2C. EXISTING HAND GUARD (unchanged v19-v23 geometry, positioned in shifted mortise!)
        # ==============================================================
        occ_hg = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        chg = occ_hg.component
        chg.name = 'Hand Guard'

        s_bed = -6.00
        pl_hg = _vertical_tilted_plane(chg, g_p0, g_u, g_n, s_bed, 'pl hg flat bed')
        u_bow0 = g_u_face + 0.20
        u_palm_proj = 28.00
        u_in_top = g_u_face + g_clr_top
        u_in_bow = u_palm_proj + g_clr
        u_out_bow = u_in_bow + g_leaf_t
        r_tip = g_leaf_t / 2.0
        z_tip_c = -19.30
        z_sh_in = g_zc_top - 9.00
        z_out_top = g_zc_top + 9.00

        sk_bow = chg.sketches.add(pl_hg)
        sk_bow.name = 'sk hg flex bow'
        pts_hg = sk_bow.sketchPoints
        lns_hg = sk_bow.sketchCurves.sketchLines
        arcs_hg = sk_bow.sketchCurves.sketchArcs

        p_t_sh_out = pts_hg.add(sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_bow0,         s_bed, z_out_top)))
        p_t_arc0   = pts_hg.add(sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_bow0 + 5.30,  s_bed, z_out_top)))
        p_r_out0   = pts_hg.add(sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_in_top + 7.20, s_bed, 64.20)))
        p_tip_out  = pts_hg.add(sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_out_bow,      s_bed, z_tip_c)))
        p_tip_in   = pts_hg.add(sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_in_bow,       s_bed, z_tip_c)))
        p_r_in0    = pts_hg.add(sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_in_top,       s_bed, 61.70)))
        p_t_iarc0  = pts_hg.add(sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_bow0 + 6.80,  s_bed, z_sh_in)))
        p_t_sh_in  = pts_hg.add(sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_bow0,         s_bed, z_sh_in)))

        lns_hg.addByTwoPoints(p_t_sh_out, p_t_arc0)
        arcs_hg.addByThreePoints(p_t_arc0, sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_in_top + 0.50, s_bed, z_out_top - 6.30)), p_r_out0)
        arcs_hg.addByThreePoints(p_r_out0, sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, 0.5 * (u_in_top + 7.20 + u_out_bow) + 1.10, s_bed, 22.70)), p_tip_out)
        arcs_hg.addByThreePoints(p_tip_out, sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_in_bow + r_tip, s_bed, z_tip_c - r_tip)), p_tip_in)
        arcs_hg.addByThreePoints(p_tip_in, sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, 0.5 * (u_in_top + u_in_bow) + 1.20, s_bed, 21.50)), p_r_in0)
        arcs_hg.addByThreePoints(p_r_in0, sk_pt(sk_bow, _uz_pt(g_p0, g_u, g_n, u_bow0 + 13.60, s_bed, z_sh_in - 3.00)), p_t_iarc0)
        lns_hg.addByTwoPoints(p_t_iarc0, p_t_sh_in)
        lns_hg.addByTwoPoints(p_t_sh_in, p_t_sh_out)

        f_bow = extrude(chg, profile_by_area(sk_bow), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                        '%f mm' % g_w_bot, (g_n[0], g_n[1], 0.0), name='hg open bow extrude')
        bhg = f_bow.bodies.item(0)
        bhg.name = 'Hand Guard'
        sk_bow.isLightBulbOn = False

        u_taper0 = 20.00
        s_top_up = s_bed + g_w_top
        s_top_lo = s_bed + g_w_bot
        z_fl_hi = 56.70
        z_fl_lo = -14.30
        pl_hg_taper = _vertical_tilted_plane(chg, g_p0, g_n, g_u, u_taper0, 'pl hg width taper u0')
        sk_tap = chg.sketches.add(pl_hg_taper)
        sk_tap.name = 'sk hg width flare cut'
        add_poly(sk_tap, [
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_up,        z_out_top + 4.00),
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_up,        z_fl_hi),
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_lo,        z_fl_lo),
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_lo + 4.00, z_fl_lo),
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_lo + 4.00, z_out_top + 4.00),
        ])
        extrude(chg, profile_by_area(sk_tap), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '55.00 mm', (g_u[0], g_u[1], 0.0), participants=[bhg], name='hg width flare cut')
        sk_tap.isLightBulbOn = False

        for ptag, sz in [('hi', 1.0), ('lo', -1.0)]:
            sk_pr = chg.sketches.add(pl_hg)
            sk_pr.name = 'sk hg top prong %s' % ptag
            add_poly(sk_pr, [
                _uz_pt(g_p0, g_u, g_n, u_bow0 + 2.50, s_bed, g_zc_top + sz * 2.10),
                _uz_pt(g_p0, g_u, g_n, 7.10,          s_bed, g_zc_top + sz * 2.10),
                _uz_pt(g_p0, g_u, g_n, 7.10,          s_bed, g_zc_top + sz * 5.20),
                _uz_pt(g_p0, g_u, g_n, 11.80,         s_bed, g_zc_top + sz * 7.10),
                _uz_pt(g_p0, g_u, g_n, 16.05,         s_bed, g_zc_top + sz * 7.10),
                _uz_pt(g_p0, g_u, g_n, 17.30,         s_bed, g_zc_top + sz * 6.00),
                _uz_pt(g_p0, g_u, g_n, u_bow0 + 2.50, s_bed, g_zc_top + sz * 6.00),
            ])
            extrude(chg, profile_by_area(sk_pr), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '10.00 mm', (g_n[0], g_n[1], 0.0), participants=[bhg], name='hg top prong %s' % ptag)
            sk_pr.isLightBulbOn = False

        sk_sl = chg.sketches.add(pl_hg)
        sk_sl.name = 'sk hg top flex relief'
        add_poly(sk_sl, [
            _uz_pt(g_p0, g_u, g_n, u_bow0 - 0.50, s_bed, g_zc_top - 2.10),
            _uz_pt(g_p0, g_u, g_n, u_bow0 + 2.20, s_bed, g_zc_top - 2.10),
            _uz_pt(g_p0, g_u, g_n, u_bow0 + 2.20, s_bed, g_zc_top + 2.10),
            _uz_pt(g_p0, g_u, g_n, u_bow0 - 0.50, s_bed, g_zc_top + 2.10),
        ])
        extrude(chg, profile_by_area(sk_sl), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '13.50 mm', (g_n[0], g_n[1], 0.0), participants=[bhg], name='hg top flex relief')
        sk_sl.isLightBulbOn = False

        design.activateRootComponent()

    group_since(start, '05 waterproof v1 shells and hardware')
    for occ in root.occurrences:
        for b in occ.component.bRepBodies:
            log(occ.name, '/', b.name, 'vol=', round(b.volume * 1000.0, 2), 'bbox=', bbox_mm(b))
    finish()
