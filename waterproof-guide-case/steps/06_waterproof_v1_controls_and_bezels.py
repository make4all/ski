# Step 06 (Waterproof v1 — Controls & All 7 Waterproof Clamping Bezels):
#   Builds all 15 remaining printable bodies in-situ in `--doc waterproof_case` (Supports: None on all parts!):
#     - Joystick Keyed Bead Washer   (Ø 31.80 OD x Ø 25.00 ID x 1.50 mm + 1.4x0.70 bead + 2x ±X anti-twist tabs)
#     - Joystick M36x2 Bezel Nut     (M36x2 6g external thread w/ -0.24 mm FDM flank clearance, Ø 25.00 ID, Ø 39.2 flange)
#     - Joystick Cap                 (v22 Garmin 45-deg twist-lock barrel shifted +2.90 mm forward for M36x2 clearance)
#     - Joystick Cap Wide Crown      (v22 Ø 24.00 mm 12-bump raised ring at Y = -28.70..-35.10 mm, drops through Ø 25 ID!)
#     - Joystick Retaining Clip      (v21 Ø 27.20 x 21.30 x 2.05 mm Double-D horizontal-keyhole skirt)
#     - Upper & Lower Button Plungers(v23 free-glide anti-jam plungers extended +2.0 mm to Y = +32.00 mm, R=1.8 smooth rims)
#     - Back Button Bezel            (39x48x3.0 mm 6-bolt M3 bead bezel, 23.8x35.8 bead, Ø 3.55 drop-through holes)
#     - Front M5 Button Protruding   (v23 unbroken-overhang 44.9-deg flare extended +2.5 mm to Y = -46.00 mm, R=2.0 tip)
#     - Front M5 Bezel               (32x27x2.5 mm 4-bolt M3 bead bezel, 18.4x14.0 bead, Ø 3.55 drop-through holes)
#     - Side Power & Program Buttons (v20 snap-captive air-gapped buttons extended to |X| = 22.90 mm, 0.92 mm sub-flush!)
#     - Side Power & Program Bezels  (slim 12.0 mm wide 2-bolt M2 raised-collar guard bezels at |X| = 21.32..23.82 mm)
#     - USB-C Clamp Plate            (29x15.6x2.5 mm unbroken 360-deg bead clamp plate + coplanar -Y zip-tie strain-relief tab)


def _rect_xy(x0, x1, y0, y1, z=0.0):
    return [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]


def _rect_xz(x0, x1, z0, z1, y=0.0):
    return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]


def _add_round_rect_xz(sketch, xc, z0, z1, hx, r_corner, y_mm):
    xL, xR = xc - hx, xc + hx
    r = min(r_corner, hx - 0.15, 0.5 * (z1 - z0) - 0.15)
    s = r * (1.0 - 1.0 / math.sqrt(2.0))
    pts = sketch.sketchPoints
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs

    p_b0 = pts.add(sk_pt(sketch, (xL + r, y_mm, z0)))
    p_b1 = pts.add(sk_pt(sketch, (xR - r, y_mm, z0)))
    p_r0 = pts.add(sk_pt(sketch, (xR,     y_mm, z0 + r)))
    p_r1 = pts.add(sk_pt(sketch, (xR,     y_mm, z1 - r)))
    p_t1 = pts.add(sk_pt(sketch, (xR - r, y_mm, z1)))
    p_t0 = pts.add(sk_pt(sketch, (xL + r, y_mm, z1)))
    p_l1 = pts.add(sk_pt(sketch, (xL,     y_mm, z1 - r)))
    p_l0 = pts.add(sk_pt(sketch, (xL,     y_mm, z0 + r)))

    lines.addByTwoPoints(p_b0, p_b1)
    arcs.addByThreePoints(p_b1, sk_pt(sketch, (xR - s, y_mm, z0 + s)), p_r0)
    lines.addByTwoPoints(p_r0, p_r1)
    arcs.addByThreePoints(p_r1, sk_pt(sketch, (xR - s, y_mm, z1 - s)), p_t1)
    lines.addByTwoPoints(p_t1, p_t0)
    arcs.addByThreePoints(p_t0, sk_pt(sketch, (xL + s, y_mm, z1 - s)), p_l1)
    lines.addByTwoPoints(p_l1, p_l0)
    arcs.addByThreePoints(p_l0, sk_pt(sketch, (xL + s, y_mm, z0 + s)), p_b0)
    return profile_by_area(sketch)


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


def _add_double_d_xz(sketch, y_mm, z_center, dia, flat_h):
    r = dia / 2.0
    hz = flat_h / 2.0
    dx = math.sqrt(max(0.0, r * r - hz * hz))
    pts = sketch.sketchPoints
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs
    p_tr = pts.add(sk_pt(sketch, ( dx, y_mm, z_center + hz)))
    p_tl = pts.add(sk_pt(sketch, (-dx, y_mm, z_center + hz)))
    p_bl = pts.add(sk_pt(sketch, (-dx, y_mm, z_center - hz)))
    p_br = pts.add(sk_pt(sketch, ( dx, y_mm, z_center - hz)))
    lines.addByTwoPoints(p_tr, p_tl)
    arcs.addByThreePoints(p_tl, sk_pt(sketch, (-r, y_mm, z_center)), p_bl)
    lines.addByTwoPoints(p_bl, p_br)
    arcs.addByThreePoints(p_br, sk_pt(sketch, ( r, y_mm, z_center)), p_tr)
    return profile_by_area(sketch)


def _add_stadium_slot_horiz_xz(sketch, y_mm, x0, x1, zc, half_h):
    pts = sketch.sketchPoints
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs
    p_tl = pts.add(sk_pt(sketch, (x0, y_mm, zc + half_h)))
    p_bl = pts.add(sk_pt(sketch, (x0, y_mm, zc - half_h)))
    p_br = pts.add(sk_pt(sketch, (x1, y_mm, zc - half_h)))
    p_tr = pts.add(sk_pt(sketch, (x1, y_mm, zc + half_h)))
    arcs.addByThreePoints(p_tl, sk_pt(sketch, (x0 - half_h, y_mm, zc)), p_bl)
    lines.addByTwoPoints(p_bl, p_br)
    arcs.addByThreePoints(p_br, sk_pt(sketch, (x1 + half_h, y_mm, zc)), p_tr)
    lines.addByTwoPoints(p_tr, p_tl)
    return profile_by_area(sketch)


def _add_keyhole_snap_bore_horiz_xz(sketch, y_mm, xc_grip, r_grip, xc_entry, r_entry, half_throat, zc):
    pts = sketch.sketchPoints
    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs
    dx_g = math.sqrt(max(0.0, r_grip * r_grip - half_throat * half_throat))
    z_lead = half_throat + 0.45
    dx_e = math.sqrt(max(0.0, r_entry * r_entry - z_lead * z_lead))
    x_pinch = xc_grip - dx_g - 0.70

    p_gt = pts.add(sk_pt(sketch, (xc_grip - dx_g, y_mm, zc + half_throat)))
    p_gb = pts.add(sk_pt(sketch, (xc_grip - dx_g, y_mm, zc - half_throat)))
    p_pb = pts.add(sk_pt(sketch, (x_pinch,        y_mm, zc - half_throat)))
    p_eb = pts.add(sk_pt(sketch, (xc_entry + dx_e, y_mm, zc - z_lead)))
    p_et = pts.add(sk_pt(sketch, (xc_entry + dx_e, y_mm, zc + z_lead)))
    p_pt = pts.add(sk_pt(sketch, (x_pinch,        y_mm, zc + half_throat)))

    arcs.addByThreePoints(p_gb, sk_pt(sketch, (xc_grip + r_grip, y_mm, zc)), p_gt)
    lines.addByTwoPoints(p_gt, p_pt)
    lines.addByTwoPoints(p_pt, p_et)
    arcs.addByThreePoints(p_et, sk_pt(sketch, (xc_entry - r_entry, y_mm, zc)), p_eb)
    lines.addByTwoPoints(p_eb, p_pb)
    lines.addByTwoPoints(p_pb, p_gb)
    return profile_by_area(sketch)


def _add_eared_flange_xz(sketch, y_mm, zf0, zf1, ze0, ze1, hx_body=8.80, hx_ear=9.14, ramp_z=0.45):
    add_poly(sketch, [
        (-hx_body, y_mm, zf0), ( hx_body, y_mm, zf0),
        ( hx_body, y_mm, ze0), ( hx_ear,  y_mm, ze0 + ramp_z),
        ( hx_ear,  y_mm, ze1 - ramp_z), ( hx_body, y_mm, ze1),
        ( hx_body, y_mm, zf1), (-hx_body, y_mm, zf1),
        (-hx_body, y_mm, ze1), (-hx_ear,  y_mm, ze1 - ramp_z),
        (-hx_ear,  y_mm, ze0 + ramp_z), (-hx_body, y_mm, ze0),
    ])
    return profile_by_area(sketch)


def _make_radial_y_plane(comp, xc, zc, theta_deg, name):
    pl_yz = offset_plane(comp, comp.yZConstructionPlane, '%f mm' % xc, name='pl %s yzref' % name)
    sk_ax = comp.sketches.add(pl_yz)
    sk_ax.name = 'sk %s yaxis' % name
    y_line = sk_ax.sketchCurves.sketchLines.addByTwoPoints(
        sk_pt(sk_ax, (xc, -38.0, zc)), sk_pt(sk_ax, (xc, -10.0, zc))
    )
    sk_ax.isLightBulbOn = False
    delta = theta_deg - 90.0
    planes = comp.constructionPlanes
    pin = planes.createInput()
    pin.setByAngle(y_line, vi('%f deg' % delta), pl_yz)
    pl = planes.add(pin)
    pl.name = name
    rad_v = adsk.core.Vector3D.create(math.cos(math.radians(theta_deg)), 0.0,
                                      math.sin(math.radians(theta_deg)))
    if abs(pl.geometry.normal.dotProduct(rad_v)) > 0.05:
        pl.deleteMe()
        pin2 = planes.createInput()
        pin2.setByAngle(y_line, vi('%f deg' % (-delta)), pl_yz)
        pl = planes.add(pin2)
        pl.name = name
    return pl, y_line


def _helical_y_wedge_sector(comp, target_body, xc, zc, theta_start_deg, theta_span_deg,
                            dy_total, ry_poly, n_slices, name):
    lofts = comp.features.loftFeatures
    lin = lofts.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
    lin.isSolid = True
    sketches = []
    for i in range(n_slices + 1):
        frac = float(i) / float(n_slices)
        th_deg = theta_start_deg + theta_span_deg * frac
        dy = dy_total * frac
        pl_i, _ = _make_radial_y_plane(comp, xc, zc, th_deg, 'pl %s s%d' % (name, i))
        sk_i = comp.sketches.add(pl_i)
        sk_i.name = 'sk %s s%d' % (name, i)
        ux = math.cos(math.radians(th_deg))
        uz = math.sin(math.radians(th_deg))
        add_poly(sk_i, [(xc + r * ux, y + dy, zc + r * uz) for (r, y) in ry_poly])
        lin.loftSections.add(profile_by_area(sk_i))
        sketches.append(sk_i)
    lin.participantBodies = [target_body]
    f = lofts.add(lin)
    f.name = name
    for sk in sketches:
        sk.isLightBulbOn = False
    return f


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
        raise RuntimeError('Could not find Y-axis cylinder face r=%.2f in Y=[%.2f, %.2f]' % (target_r_mm, y_lo, y_hi))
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


def _round_bead_edges(comp, body, axis_idx, tip_coord, r_fillet, name):
    """Fillet the two longitudinal edges on the protruding tip of an extruded bead."""
    edges = []
    for e in body.edges:
        bb = e.boundingBox
        cmin = [bb.minPoint.x, bb.minPoint.y, bb.minPoint.z][axis_idx] / MM
        cmax = [bb.maxPoint.x, bb.maxPoint.y, bb.maxPoint.z][axis_idx] / MM
        if abs(cmin - tip_coord) < 0.06 and abs(cmax - tip_coord) < 0.06:
            edges.append(e)
    add_fillet(comp, edges, '%f mm' % r_fillet, name)


def run(_context: str):
    need_write('Step 06 builds Waterproof v1 Controls & All 7 Clamping Bezels')

    delete_group_by_name('06 waterproof v1 controls and bezels')

    start = timeline().count

    with StepGuard('06 waterproof v1 controls and bezels'):
        z_joy = 48.0 + 15.97                 # 63.97
        z_m5_btn = 10.50
        z_pwr = 8.50
        z_prog = 24.00
        z_pad_low = 25.50
        z_pad_high = 46.50
        z_b_mid = 36.00
        usb_y = -9.90
        z_bot_dome = -63.00

        m3_d = pv('m3_bore_d')               # 3.55
        m2_d = pv('m2_bore_d')               # 2.55
        t_clr = pv('joy_thread_clr')         # 0.24

        # ==============================================================
        # 1. JOYSTICK KEYED BEAD WASHER (Y = -21.62 .. -23.12 mm, Ø 25.00 ID drops over Wide Crown!)
        # ==============================================================
        occ_jw = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cjw = occ_jw.component
        cjw.name = 'Joystick Keyed Bead Washer'

        y_w0 = -21.62                        # 0.12 mm nitrile pinch gap ahead of Y = -21.50 floor
        y_w1 = y_w0 - 1.50                   # -23.12
        r_wi = 12.50                         # Ø 25.00 mm ID (> Ø 24.00 mm Wide Crown!)
        r_wo = 15.90                         # Ø 31.80 mm OD (0.30 mm radial clearance inside R=16.20 cbore)
        r_jg = 14.50                         # Matches Front Shell U-groove centerline
        bw_j, bh_j = 1.40, 0.70

        sk_jw = cjw.sketches.add(cjw.yZConstructionPlane)
        sk_jw.name = 'sk joy washer rev'
        wl = sk_jw.sketchCurves.sketchLines
        wa = sk_jw.sketchCurves.sketchArcs

        l1 = wl.addByTwoPoints(sk_pt(sk_jw, (0.0, y_w0, z_joy + r_wi)),
                               sk_pt(sk_jw, (0.0, y_w0, z_joy + r_jg - bw_j / 2.0)))
        a_b = wa.addByThreePoints(
            l1.endSketchPoint,
            sk_pt(sk_jw, (0.0, y_w0 + bh_j, z_joy + r_jg)),
            sk_pt(sk_jw, (0.0, y_w0, z_joy + r_jg + bw_j / 2.0)),
        )
        l2 = wl.addByTwoPoints(a_b.endSketchPoint, sk_pt(sk_jw, (0.0, y_w0, z_joy + r_wo)))
        l3 = wl.addByTwoPoints(l2.endSketchPoint,  sk_pt(sk_jw, (0.0, y_w1, z_joy + r_wo)))
        l4 = wl.addByTwoPoints(l3.endSketchPoint,  sk_pt(sk_jw, (0.0, y_w1, z_joy + r_wi)))
        wl.addByTwoPoints(l4.endSketchPoint, l1.startSketchPoint)

        ax_jw = wl.addByTwoPoints(sk_pt(sk_jw, (0.0, -18.0, z_joy)), sk_pt(sk_jw, (0.0, -28.0, z_joy)))
        ax_jw.isConstruction = True

        revs_w = cjw.features.revolveFeatures
        rin_w = revs_w.createInput(all_profiles(sk_jw), ax_jw,
                                   adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        rin_w.setAngleExtent(False, vi('360 deg'))
        bjw = revs_w.add(rin_w).bodies.item(0)
        bjw.name = 'Joystick Keyed Bead Washer'
        sk_jw.isLightBulbOn = False

        # 2 anti-rotation tabs at ±X (2.60 mm tall in Z, R = 15.20..17.60 mm, Y = -21.62..-23.12 mm)
        pl_jwt = offset_y_plane(cjw, '%f mm' % y_w0, name='pl joy washer tabs')
        for sname, sx in [('L', -1.0), ('R', 1.0)]:
            sk_t = cjw.sketches.add(pl_jwt)
            sk_t.name = 'sk joy washer tab %s' % sname
            x0, x1 = (15.20, 17.60) if sx > 0 else (-17.60, -15.20)
            add_poly(sk_t, _rect_xz(x0, x1, z_joy - 1.30, z_joy + 1.30, y_w0))
            extrude(cjw, profile_by_area(sk_t), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '1.50 mm', (0, -1, 0), participants=[bjw], name='joy washer tab %s' % sname)
            sk_t.isLightBulbOn = False

        # ==============================================================
        # 2. JOYSTICK M36x2 BEZEL NUT (Y = -23.22 .. -28.05 mm, Ø 25.00 ID drops over Wide Crown!)
        # ==============================================================
        occ_jn = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cjn = occ_jn.component
        cjn.name = 'Joystick M36x2 Bezel Nut'

        y_n0 = -23.22                        # 0.10 mm clear of washer (-23.12)
        y_fl0 = -26.85                       # 0.05 mm clear of Front Shell boss (-26.80)
        y_n1 = -28.05                        # 1.20 mm low-profile scalloped flange
        r_ni = 12.50                         # Ø 25.00 mm ID (> Ø 24.00 mm Wide Crown!)
        r_nth = 18.00                        # Ø 36.00 mm pre-thread cylinder for M36x2 6g
        r_nfl = 19.60                        # Ø 39.20 mm outer grip flange (+1.94 mm clear of Hand Guard!)

        sk_jn = cjn.sketches.add(cjn.yZConstructionPlane)
        sk_jn.name = 'sk joy nut rev'
        add_poly(sk_jn, [
            (0.0, y_n0,  z_joy + r_ni),
            (0.0, y_n0,  z_joy + r_nth),
            (0.0, y_fl0, z_joy + r_nth),
            (0.0, y_fl0, z_joy + r_nfl),
            (0.0, y_n1,  z_joy + r_nfl),
            (0.0, y_n1,  z_joy + r_ni),
        ])
        ax_jn = sk_jn.sketchCurves.sketchLines.addByTwoPoints(
            sk_pt(sk_jn, (0.0, -20.0, z_joy)), sk_pt(sk_jn, (0.0, -32.0, z_joy)))
        ax_jn.isConstruction = True

        revs_n = cjn.features.revolveFeatures
        rin_n = revs_n.createInput(profile_by_area(sk_jn), ax_jn,
                                   adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        rin_n.setAngleExtent(False, vi('360 deg'))
        bjn = revs_n.add(rin_n).bodies.item(0)
        bjn.name = 'Joystick M36x2 Bezel Nut'
        sk_jn.isLightBulbOn = False

        th_face_n = _find_cyl_face_y(bjn, r_nth, y_fl0, y_n0, z_joy)
        f_nth = _apply_iso_metric_thread(cjn, th_face_n, 'M36x2', False, 'joy nut M36x2 external thread')

        off_faces = [f for f in f_nth.faces if f.geometry.surfaceType != adsk.core.SurfaceTypes.PlaneSurfaceType]
        if off_faces:
            of_feats = cjn.features.offsetFacesFeatures
            of_in = of_feats.createInput(off_faces, vi('-%f mm' % t_clr))
            f_off = of_feats.add(of_in)
            f_off.name = 'joy nut FDM thread clearance'
            log('M36x2 nut offsetFaces applied: -%.2f mm (%d faces)' % (t_clr, len(off_faces)))

        # 8 gentle finger-grip scallops around Ø 39.20 mm flange
        pl_jsc = offset_y_plane(cjn, '%f mm' % (y_fl0 + 0.1), name='pl joy nut scallops')
        sk_jsc = cjn.sketches.add(pl_jsc)
        sk_jsc.name = 'sk joy nut scallops'
        for k in range(8):
            ang = math.radians(k * 45.0 + 22.5)
            add_circle(sk_jsc, (20.40 * math.cos(ang), y_fl0 + 0.1, z_joy + 20.40 * math.sin(ang)), 4.0)
        extrude(cjn, all_profiles(sk_jsc), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '2.0 mm', (0, -1, 0), participants=[bjn], name='joy nut grip scallops')
        sk_jsc.isLightBulbOn = False

        # ==============================================================
        # 3. JOYSTICK CAP & GARMIN TWIST-LOCK WIDE CROWN (+2.90 mm forward vs v22)
        # ==============================================================
        dy_joy = -2.90                       # Shifts Wide Crown to Y = -28.70..-35.10 (+0.65 mm clear of -28.05 nut!)
        sock_d, sock_flat = 4.52, 3.46

        occ_jc = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cjc = occ_jc.component
        cjc.name = 'Joystick Cap'

        y_neck_base = -14.30
        y_sock_bot = -16.90
        y_clip_back = -16.83
        y_clip_front = -18.88
        y_sh_seat = -18.35
        y_cap_front = -30.80 + dy_joy        # -33.70
        r_barrel = 7.75
        r_lug = 9.05

        sk_jc = cjc.sketches.add(cjc.yZConstructionPlane)
        sk_jc.name = 'sk wp joy cap profile'
        add_poly(sk_jc, [
            (0.0, y_neck_base,            z_joy + 0.00),
            (0.0, y_neck_base,            z_joy + 3.75),
            (0.0, -15.50,                 z_joy + 3.75),
            (0.0, -15.50,                 z_joy + 4.50),
            (0.0, y_clip_back,            z_joy + 4.50),
            (0.0, y_clip_back,            z_joy + 2.95),
            (0.0, y_sh_seat,              z_joy + 2.95),
            (0.0, y_sh_seat,              z_joy + 5.10),
            (0.0, y_clip_front,           z_joy + 5.10),
            (0.0, -20.18,                 z_joy + 3.80),
            (0.0, -23.10 + dy_joy,        z_joy + 3.80),
            (0.0, -27.05 + dy_joy,        z_joy + r_barrel),
            (0.0, y_cap_front,            z_joy + r_barrel),
            (0.0, y_cap_front,            z_joy + 5.45),
            (0.0, -29.20 + dy_joy,        z_joy + 3.85),
            (0.0, -29.20 + dy_joy,        z_joy + 0.00),
        ])
        ax_jc = sk_jc.sketchCurves.sketchLines.addByTwoPoints(
            sk_pt(sk_jc, (0.0, -13.0, z_joy)), sk_pt(sk_jc, (0.0, -36.0, z_joy)))
        ax_jc.isConstruction = True

        revs_jc = cjc.features.revolveFeatures
        rin_jc = revs_jc.createInput(profile_by_area(sk_jc), ax_jc,
                                     adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        rin_jc.setAngleExtent(False, vi('360 deg'))
        bjc = revs_jc.add(rin_jc).bodies.item(0)
        bjc.name = 'Joystick Cap'
        sk_jc.isLightBulbOn = False

        # Two true-radial 45-deg Helical Garmin bayonet wedge lugs (exact v22 6-pt cone geometry: 0.074 mm seated clearance!)
        cap_lug_poly = [
            (r_barrel - 0.45, -29.65 + dy_joy),
            (r_barrel,        -29.65 + dy_joy),
            (r_lug,           -28.35 + dy_joy),
            (r_lug,           -27.75 + dy_joy),
            (r_barrel,        -26.45 + dy_joy),
            (r_barrel - 0.45, -26.45 + dy_joy),
        ]
        for ltag, th0 in [('lugA', 68.0), ('lugB', 248.0)]:
            _helical_y_wedge_sector(cjc, bjc, 0.0, z_joy, th0, 42.0, -0.50, cap_lug_poly, 5, 'jcap %s' % ltag)

        pl_cstop, _ = _make_radial_y_plane(cjc, 0.0, z_joy, 65.5, 'pl jcap stop')
        for sgn, stag in [(1.0, 'A'), (-1.0, 'B')]:
            sk_cs = cjc.sketches.add(pl_cstop)
            sk_cs.name = 'sk jcap stop %s' % stag
            ux_s, uz_s = math.cos(math.radians(65.5)), math.sin(math.radians(65.5))
            add_poly(sk_cs, [
                (sgn * (r_barrel - 0.45) * ux_s, -29.65 + dy_joy, z_joy + sgn * (r_barrel - 0.45) * uz_s),
                (sgn * r_barrel * ux_s,          -29.65 + dy_joy, z_joy + sgn * r_barrel * uz_s),
                (sgn * r_lug * ux_s,             -28.35 + dy_joy, z_joy + sgn * r_lug * uz_s),
                (sgn * r_lug * ux_s,             -26.00 + dy_joy, z_joy + sgn * r_lug * uz_s),
                (sgn * (r_barrel - 0.45) * ux_s, -26.00 + dy_joy, z_joy + sgn * (r_barrel - 0.45) * uz_s),
            ])
            extrude_through(cjc, profile_by_area(sk_cs), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                            '1.10 mm', participants=[bjc], name='jcap cw stop %s' % stag)
            sk_cs.isLightBulbOn = False

        # Tapered double-flat Firm-Click post socket (Y = -14.30 -> -16.90 mm)
        pl_js0 = offset_y_plane(cjc, '%f mm' % y_neck_base, name='pl jcap sock0')
        sk_js0 = cjc.sketches.add(pl_js0)
        sk_js0.name = 'sk jcap sock0'
        prof_df0 = _add_double_flat_xz(sk_js0, y_neck_base, z_joy, sock_d, sock_flat, flats_on_x=True)

        pl_js1 = offset_y_plane(cjc, '%f mm' % y_sock_bot, name='pl jcap sock1')
        sk_js1 = cjc.sketches.add(pl_js1)
        sk_js1.name = 'sk jcap sock1'
        prof_df1 = _add_double_flat_xz(sk_js1, y_sock_bot, z_joy, sock_d - 0.20, sock_flat - 0.20, flats_on_x=True)

        lofts_js = cjc.features.loftFeatures
        lin_js = lofts_js.createInput(adsk.fusion.FeatureOperations.CutFeatureOperation)
        lin_js.isSolid = True
        lin_js.loftSections.add(prof_df0)
        lin_js.loftSections.add(prof_df1)
        lin_js.participantBodies = [bjc]
        lofts_js.add(lin_js).name = 'jcap firm-click double-flat socket'
        sk_js0.isLightBulbOn = False
        sk_js1.isLightBulbOn = False

        # Joystick Cap Wide Crown (Ø 24.00 mm 12-bump raised ring at Y = -28.70..-35.10 mm)
        occ_wc = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cwc = occ_wc.component
        cwc.name = 'Joystick Cap Wide Crown'

        y_crown_back = -25.80 + dy_joy       # -28.70 (+0.65 mm clear ahead of -28.05 nut!)
        y_crown_rim = -31.40 + dy_joy        # -34.30
        r_crown_out = 12.00
        r_crown_bore_hi = 7.90
        r_crown_skirt_in = 9.20

        sk_wc = cwc.sketches.add(cwc.yZConstructionPlane)
        sk_wc.name = 'sk wp wide crown rev'
        add_poly(sk_wc, [
            (0.0, y_crown_back,          z_joy + r_crown_skirt_in),
            (0.0, y_crown_back,          z_joy + 10.20),
            (0.0, -27.60 + dy_joy,       z_joy + r_crown_out),
            (0.0, y_crown_rim,           z_joy + r_crown_out),
            (0.0, y_crown_rim,           z_joy + 9.60),
            (0.0, -30.95 + dy_joy,       z_joy + 7.40),
            (0.0, -30.95 + dy_joy,       z_joy + r_crown_bore_hi),
            (0.0, -30.25 + dy_joy,       z_joy + r_crown_bore_hi),
            (0.0, -28.95 + dy_joy,       z_joy + r_crown_skirt_in),
        ])
        ax_wc = sk_wc.sketchCurves.sketchLines.addByTwoPoints(
            sk_pt(sk_wc, (0.0, -24.0 + dy_joy, z_joy)), sk_pt(sk_wc, (0.0, -36.0 + dy_joy, z_joy)))
        ax_wc.isConstruction = True

        revs_wc = cwc.features.revolveFeatures
        rin_wc = revs_wc.createInput(profile_by_area(sk_wc), ax_wc,
                                     adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        rin_wc.setAngleExtent(False, vi('360 deg'))
        bwc = revs_wc.add(rin_wc).bodies.item(0)
        bwc.name = 'Joystick Cap Wide Crown'
        sk_wc.isLightBulbOn = False

        crown_hook_poly = [
            (r_crown_skirt_in + 0.45, y_crown_back),
            (r_crown_bore_hi,         y_crown_back),
            (r_crown_bore_hi,         -26.55 + dy_joy),
            (r_crown_skirt_in,        -27.85 + dy_joy),
            (r_crown_skirt_in + 0.45, -27.85 + dy_joy),
        ]
        for htag, th0 in [('hookA', 70.0), ('hookB', 250.0)]:
            _helical_y_wedge_sector(cwc, bwc, 0.0, z_joy, th0, 38.0, -0.4524, crown_hook_poly, 5, 'wc %s' % htag)

        # 12 proud 0.80 mm tactile grip bumps on top ring face (Y = -34.30..-35.10 mm)
        pl_wcr = offset_y_plane(cwc, '%f mm' % y_crown_rim, name='pl wc top bumps')
        sk_wcr = cwc.sketches.add(pl_wcr)
        sk_wcr.name = 'sk wc 12 bumps'
        for k in range(12):
            ang = math.radians(k * 30.0)
            ca, sa = math.cos(ang), math.sin(ang)
            tx, tz = -0.60 * sa, 0.60 * ca
            add_poly(sk_wcr, [
                (9.70 * ca - tx,  y_crown_rim, z_joy + 9.70 * sa - tz),
                (11.75 * ca - tx, y_crown_rim, z_joy + 11.75 * sa - tz),
                (11.75 * ca + tx, y_crown_rim, z_joy + 11.75 * sa + tz),
                (9.70 * ca + tx,  y_crown_rim, z_joy + 9.70 * sa + tz),
            ])
        extrude(cwc, all_profiles(sk_wcr), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '0.80 mm', (0, -1, 0), participants=[bwc], name='wc 12 tactile bumps')
        sk_wcr.isLightBulbOn = False

        # ==============================================================
        # 4. JOYSTICK RETAINING CLIP (v21 Double-D Horizontal-Keyhole Skirt, Ø 27.20 x 21.30 x 2.05 mm)
        # ==============================================================
        occ_rc = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        crc = occ_rc.component
        crc.name = 'Joystick Retaining Clip'

        y_clip0 = -18.88
        clip_t = 2.05
        pl_rc = offset_y_plane(crc, '%f mm' % y_clip0, name='pl wp joy double-d')
        sk_rc = crc.sketches.add(pl_rc)
        sk_rc.name = 'sk wp joy double-d outer'
        prof_rc = _add_double_d_xz(sk_rc, y_clip0, z_joy, 27.20, 21.30)
        brc = extrude(crc, prof_rc, adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                      '%f mm' % clip_t, (0, 1, 0), name='wp joy double-d extrude').bodies.item(0)
        brc.name = 'Joystick Retaining Clip'
        sk_rc.isLightBulbOn = False

        sk_rcs = crc.sketches.add(pl_rc)
        sk_rcs.name = 'sk wp joy shoulder seat'
        prof_rcs = _add_stadium_slot_horiz_xz(sk_rcs, y_clip0, -6.80, 0.0, z_joy, 5.30)
        extrude(crc, prof_rcs, adsk.fusion.FeatureOperations.CutFeatureOperation,
                '0.53 mm', (0, 1, 0), participants=[brc], name='wp joy shoulder seat')
        sk_rcs.isLightBulbOn = False

        sk_rcb = crc.sketches.add(pl_rc)
        sk_rcb.name = 'sk wp joy keyhole bore'
        prof_rcb = _add_keyhole_snap_bore_horiz_xz(sk_rcb, y_clip0, 0.0, 3.12, -6.80, 4.75, 2.86, z_joy)
        extrude(crc, prof_rcb, adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (clip_t + 0.4), (0, 1, 0), participants=[brc], name='wp joy keyhole bore')
        sk_rcb.isLightBulbOn = False

        for sname, zc_flex in [('top', z_joy + 6.50), ('bot', z_joy - 6.50)]:
            sk_rf = crc.sketches.add(pl_rc)
            sk_rf.name = 'sk wp joy flex %s' % sname
            prof_rf = _add_stadium_slot_horiz_xz(sk_rf, y_clip0, -5.20, 1.35, zc_flex, 0.65)
            extrude(crc, prof_rf, adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '%f mm' % (clip_t + 0.4), (0, 1, 0), participants=[brc], name='wp joy flex %s' % sname)
            sk_rf.isLightBulbOn = False

        # ==============================================================
        # 5. BACK BUTTON BEZEL + v23 FREE-GLIDE BACK BUTTON PLUNGERS (extended +2.0 mm to Y = +32.00 mm)
        # ==============================================================
        occ_bbz = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cbbz = occ_bbz.component
        cbbz.name = 'Back Button Bezel'

        y_bbz0 = 25.12                       # 0.12 mm nitrile pinch gap behind Y = +25.00 pad
        bbz_t = 3.00                         # Outer face Y = +28.12 mm
        pl_bbz = offset_y_plane(cbbz, '%f mm' % y_bbz0, name='pl back btn bezel')
        sk_bbz = cbbz.sketches.add(pl_bbz)
        sk_bbz.name = 'sk back btn bezel body'
        add_rounded_rect_xz(sk_bbz, 0.0, z_b_mid, 39.0, 48.0, 4.0, y_bbz0)
        bbbz = extrude(cbbz, profile_by_area(sk_bbz), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                       '%f mm' % bbz_t, (0, 1, 0), name='back btn bezel body').bodies.item(0)
        bbbz.name = 'Back Button Bezel'
        sk_bbz.isLightBulbOn = False

        # Two tightened paddle windows (18.4 x 9.2 mm, R = 1.25 -> 0.45 mm/side around 17.5 x 8.3 plungers!)
        sk_bw = cbbz.sketches.add(pl_bbz)
        sk_bw.name = 'sk back bezel windows'
        for zp in (z_pad_low, z_pad_high):
            add_rounded_rect_xz(sk_bw, 0.0, zp, 18.4, 9.2, 1.25, y_bbz0)
        extrude(cbbz, all_profiles(sk_bw), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (bbz_t + 1.0), (0, 1, 0), participants=[bbbz], name='back bezel windows')
        sk_bw.isLightBulbOn = False

        # 6x M3x12 mm drop-through holes (Ø 3.55 mm)
        b_bezel_bolts = [(-16.00, 19.50), (-16.00, 36.00), (-16.00, 52.50),
                         ( 16.00, 19.50), ( 16.00, 36.00), ( 16.00, 52.50)]
        sk_bh = cbbz.sketches.add(pl_bbz)
        sk_bh.name = 'sk back bezel m3 holes'
        for bx, bz in b_bezel_bolts:
            add_circle(sk_bh, (bx, y_bbz0, bz), m3_d)
        extrude(cbbz, all_profiles(sk_bh), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (bbz_t + 1.0), (0, 1, 0), participants=[bbbz], name='back bezel m3 holes')
        sk_bh.isLightBulbOn = False

        # Continuous 1.40 x 0.70 mm rounded clamping bead protruding -Y to Y = +24.42 mm
        sk_bbd = cbbz.sketches.add(pl_bbz)
        sk_bbd.name = 'sk back bezel bead'
        add_rounded_rect_xz(sk_bbd, 0.0, z_b_mid, 23.8 + 1.40, 35.8 + 1.40, 3.5 + 0.70, y_bbz0)
        add_rounded_rect_xz(sk_bbd, 0.0, z_b_mid, 23.8 - 1.40, 35.8 - 1.40, 3.5 - 0.70, y_bbz0)
        extrude(cbbz, annular_profile(sk_bbd), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '0.70 mm', (0, -1, 0), participants=[bbbz], name='back bezel clamping bead')
        sk_bbd.isLightBulbOn = False
        _round_bead_edges(cbbz, bbbz, 1, y_bbz0 - 0.70, 0.60, 'back bezel bead round')

        # v23 Free-Glide Back Button Plungers (extended +2.0 mm to Y = +32.00 mm, R=1.6 smooth rims for nitrile!)
        y_flange0 = 15.50
        flange_t = 1.20
        y_pad0 = y_flange0 + flange_t        # 16.70
        y_tip = 32.00                        # +3.88 mm proud of Y = +28.12 bezel!
        pad_len = y_tip - y_pad0             # 15.30
        plunger_specs = [
            ('Upper Button Plunger', z_pad_high, 36.90, 53.60, 41.00, 49.00, True),
            ('Lower Button Plunger', z_pad_low,  18.40, 35.10, 22.00, 30.00, False),
        ]
        for cname, z_pad, zf0, zf1, ze0, ze1, add_ridge in plunger_specs:
            occ_p = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
            cp = occ_p.component
            cp.name = cname

            pl_f = offset_y_plane(cp, '%f mm' % y_flange0, name='pl flange')
            sk_f = cp.sketches.add(pl_f)
            sk_f.name = 'sk flange'
            _add_eared_flange_xz(sk_f, y_flange0, zf0, zf1, ze0, ze1, hx_body=8.80, hx_ear=9.14, ramp_z=0.45)
            bp_body = extrude(cp, profile_by_area(sk_f), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                              '%f mm' % flange_t, (0, 1, 0), name='paddle flange').bodies.item(0)
            bp_body.name = cname
            sk_f.isLightBulbOn = False

            pl_c = offset_y_plane(cp, '%f mm' % y_pad0, name='pl paddle')
            sk_c = cp.sketches.add(pl_c)
            sk_c.name = 'sk paddle'
            zc_sh = z_pad - 0.15
            _add_round_rect_xz(sk_c, 0.0, zc_sh - 4.15, zc_sh + 4.15, 8.75, 1.10, y_pad0)
            extrude(cp, profile_by_area(sk_c), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % pad_len, (0, 1, 0), participants=[bp_body], name='paddle shaft')
            sk_c.isLightBulbOn = False

            # Hidden mid-span +Z bridge-sag scoop (identical to v23!)
            pl_sc = offset_plane(cp, cp.yZConstructionPlane, '-5.80 mm', name='pl sag scoop')
            sk_sc = cp.sketches.add(pl_sc)
            sk_sc.name = 'sk sag scoop'
            z_sh_top = zc_sh + 4.15
            add_poly(sk_sc, [
                (-5.80, y_pad0 - 0.05, z_sh_top - 0.45),
                (-5.80, 26.50,         z_sh_top - 0.45),
                (-5.80, 27.15,         z_sh_top + 0.10),
                (-5.80, y_pad0 - 0.05, z_sh_top + 0.10),
            ])
            extrude(cp, profile_by_area(sk_sc), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '11.60 mm', (1, 0, 0), participants=[bp_body], name='bridge sag scoop')
            sk_sc.isLightBulbOn = False

            # Compliant skyward-open flex slots behind ±9.14 mm snap ears
            for sx_b in (-1.0, 1.0):
                sk_fx = cp.sketches.add(pl_f)
                sk_fx.name = 'sk snap flex'
                xc_s = sx_b * 7.80
                add_poly(sk_fx, _rect_xz(xc_s - 0.42, xc_s + 0.42, ze0 - 0.60, ze1 + 0.60, y_flange0))
                extrude(cp, profile_by_area(sk_fx), adsk.fusion.FeatureOperations.CutFeatureOperation,
                        '%f mm' % (flange_t + 0.2), (0, 1, 0), participants=[bp_body], name='snap flex slot')
                sk_fx.isLightBulbOn = False

            # Softened nitrile-friendly outer tip fillet (R = 1.60 mm)
            tip_edges = [
                e for e in bp_body.edges
                if abs(e.boundingBox.minPoint.y / MM - y_tip) < 0.06
                and abs(e.boundingBox.maxPoint.y / MM - y_tip) < 0.06
            ]
            add_fillet(cp, tip_edges, '1.60 mm', '%s nitrile tip fillet' % cname)

            if add_ridge:
                pl_r = offset_y_plane(cp, '%f mm' % (y_tip - 0.1), name='pl tactile ridge')
                sk_r = cp.sketches.add(pl_r)
                sk_r.name = 'sk tactile ridge'
                add_rounded_rect_xz(sk_r, 0.0, zc_sh + 0.80, 11.5, 2.2, 1.0, y_tip - 0.1)
                extrude(cp, profile_by_area(sk_r), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                        '1.50 mm', (0, 1, 0), participants=[bp_body], name='upper tactile ridge')
                sk_r.isLightBulbOn = False

        # ==============================================================
        # 6. v02 FLUSH-RECESSED FRONT M5 BEZEL + EXTENDED FRONT M5 BUTTON PROTRUDING (Y = -44.20 mm)
        # ==============================================================
        occ_m5b = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cm5b = occ_m5b.component
        cm5b.name = 'Front M5 Bezel'

        y_m5z0 = -33.32                      # 0.12 mm nitrile pinch gap ahead of recessed Y = -33.20 pocket
        m5z_t = 3.80                         # Outer face Y = -37.12 mm (recessed ~2.9 mm inside Y = -40 palm swell!)
        pl_m5z = offset_y_plane(cm5b, '%f mm' % y_m5z0, name='pl m5 bezel')
        sk_m5z = cm5b.sketches.add(pl_m5z)
        sk_m5z.name = 'sk m5 bezel body'
        add_rounded_rect_xz(sk_m5z, 0.0, z_m5_btn, 32.0, 27.0, 4.0, y_m5z0)
        bm5z = extrude(cm5b, profile_by_area(sk_m5z), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                       '%f mm' % m5z_t, (0, -1, 0), name='m5 bezel body').bodies.item(0)
        bm5z.name = 'Front M5 Bezel'
        sk_m5z.isLightBulbOn = False

        # Tightened button guide window (12.6 x 7.8 mm, R = 1.3 -> 0.40 mm/side around 11.8 x 7.0 shaft -> zero wiggle!)
        sk_m5w = cm5b.sketches.add(pl_m5z)
        sk_m5w.name = 'sk m5 bezel window'
        add_rounded_rect_xz(sk_m5w, 0.0, z_m5_btn, 12.6, 7.8, 1.3, y_m5z0)
        extrude(cm5b, profile_by_area(sk_m5w), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (m5z_t + 1.0), (0, -1, 0), participants=[bm5z], name='m5 bezel window')
        sk_m5w.isLightBulbOn = False

        m5_bolts = [(-12.20, z_m5_btn - 9.00), (12.20, z_m5_btn - 9.00),
                    (-12.20, z_m5_btn + 9.00), (12.20, z_m5_btn + 9.00)]
        sk_m5h = cm5b.sketches.add(pl_m5z)
        sk_m5h.name = 'sk m5 bezel m3 holes'
        for bx, bz in m5_bolts:
            add_circle(sk_m5h, (bx, y_m5z0, bz), m3_d)
        extrude(cm5b, all_profiles(sk_m5h), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (m5z_t + 1.0), (0, -1, 0), participants=[bm5z], name='m5 bezel m3 holes')
        sk_m5h.isLightBulbOn = False

        # Flush M3 screw-head counterbores (Ø 5.95 x 2.00 mm deep from outer face Y = -37.12 -> -35.12 mm)
        pl_m5cb = offset_y_plane(cm5b, '%f mm' % (y_m5z0 - m5z_t), name='pl m5 bezel cbore')
        sk_m5cb = cm5b.sketches.add(pl_m5cb)
        sk_m5cb.name = 'sk m5 bezel m3 cbores'
        for bx, bz in m5_bolts:
            add_circle(sk_m5cb, (bx, y_m5z0 - m5z_t, bz), 5.95)
        extrude(cm5b, all_profiles(sk_m5cb), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '2.00 mm', (0, 1, 0), participants=[bm5z], name='m5 bezel m3 cbores')
        sk_m5cb.isLightBulbOn = False

        sk_m5bd = cm5b.sketches.add(pl_m5z)
        sk_m5bd.name = 'sk m5 bezel bead'
        add_rounded_rect_xz(sk_m5bd, 0.0, z_m5_btn, 18.4 + 1.40, 14.0 + 1.40, 3.5 + 0.70, y_m5z0)
        add_rounded_rect_xz(sk_m5bd, 0.0, z_m5_btn, 18.4 - 1.40, 14.0 - 1.40, 3.5 - 0.70, y_m5z0)
        extrude(cm5b, annular_profile(sk_m5bd), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '0.70 mm', (0, 1, 0), participants=[bm5z], name='m5 bezel clamping bead')
        sk_m5bd.isLightBulbOn = False
        _round_bead_edges(cm5b, bm5z, 1, y_m5z0 + 0.70, 0.60, 'm5 bezel bead round')

        # v03 Front M5 Button Protruding (in-situ, Y = -41.50 -> +4.38 mm above bezel / +1.50 mm above palm swell)
        # + Front M5 Button Low (offset X = -48.0, Y = -40.70 -> +3.58 mm above bezel / +0.70 mm above palm swell)
        y_m5_sh1 = -21.53
        y_m5_fl0 = -17.97
        y_m5_fl_in = -17.15
        y_m5_nose_in = -15.80

        for m5_cname, m5_xc, y_m5_tip in [
            ('Front M5 Button Protruding',  0.0, -41.50),
            ('Front M5 Button Low',       -48.0, -40.70),
        ]:
            occ_m5 = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
            cm5 = occ_m5.component
            cm5.name = m5_cname

            pl_m5t = offset_y_plane(cm5, '%f mm' % y_m5_tip, name='pl m5 tip')
            sk_m5t = cm5.sketches.add(pl_m5t)
            sk_m5t.name = 'sk m5 shaft'
            _add_round_rect_xz(sk_m5t, m5_xc, z_m5_btn - 3.50, z_m5_btn + 3.50, 5.90, 1.20, y_m5_tip)
            bm5 = extrude(cm5, profile_by_area(sk_m5t), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                          '%f mm' % abs(y_m5_sh1 - y_m5_tip), (0, 1, 0), name='m5 shaft').bodies.item(0)
            bm5.name = m5_cname
            sk_m5t.isLightBulbOn = False

            pl_mf0 = offset_y_plane(cm5, '%f mm' % y_m5_sh1, name='pl m5 flare0')
            sk_mf0 = cm5.sketches.add(pl_mf0)
            sk_mf0.name = 'sk m5 flare0'
            p_mf0 = _add_round_rect_xz(sk_mf0, m5_xc, z_m5_btn - 3.50, z_m5_btn + 3.50, 5.90, 1.20, y_m5_sh1)

            pl_mf1 = offset_y_plane(cm5, '%f mm' % y_m5_fl0, name='pl m5 flare1')
            sk_mf1 = cm5.sketches.add(pl_mf1)
            sk_mf1.name = 'sk m5 flare1'
            p_mf1 = _add_round_rect_xz(sk_mf1, m5_xc, z_m5_btn - 5.85, z_m5_btn + 5.85, 9.28, 2.75, y_m5_fl0)

            lin_mf = cm5.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
            lin_mf.isSolid = True
            lin_mf.loftSections.add(p_mf0)
            lin_mf.loftSections.add(p_mf1)
            lin_mf.participantBodies = [bm5]
            cm5.features.loftFeatures.add(lin_mf).name = 'm5 44.9deg unbroken flare'
            sk_mf0.isLightBulbOn = False
            sk_mf1.isLightBulbOn = False

            sk_mfr = cm5.sketches.add(pl_mf1)
            sk_mfr.name = 'sk m5 flange rim'
            _add_round_rect_xz(sk_mfr, m5_xc, z_m5_btn - 5.85, z_m5_btn + 5.85, 9.28, 2.75, y_m5_fl0)
            extrude(cm5, profile_by_area(sk_mfr), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(y_m5_fl_in - y_m5_fl0), (0, 1, 0), participants=[bm5], name='m5 flange rim')
            sk_mfr.isLightBulbOn = False

            pl_mn = offset_y_plane(cm5, '%f mm' % y_m5_fl_in, name='pl m5 nose')
            sk_mn = cm5.sketches.add(pl_mn)
            sk_mn.name = 'sk m5 nose'
            add_poly(sk_mn, _rect_xz(m5_xc - 4.80, m5_xc + 4.80, z_m5_btn - 1.25, z_m5_btn + 1.25, y_m5_fl_in))
            extrude(cm5, profile_by_area(sk_mn), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(y_m5_nose_in - y_m5_fl_in), (0, 1, 0), participants=[bm5], name='m5 actuator nose')
            sk_mn.isLightBulbOn = False

            # v23 shallow 0.68 mm skyward-open flex grooves (stops 0.14 mm above ramp!)
            for sx_m in (-1.0, 1.0):
                sk_mfx = cm5.sketches.add(pl_mn)
                sk_mfx.name = 'sk m5 flex'
                add_poly(sk_mfx, _rect_xz(m5_xc + sx_m * 7.85 - 0.41, m5_xc + sx_m * 7.85 + 0.41,
                                          z_m5_btn - 4.40, z_m5_btn + 4.40, y_m5_fl_in))
                extrude(cm5, profile_by_area(sk_mfx), adsk.fusion.FeatureOperations.CutFeatureOperation,
                        '0.68 mm', (0, -1, 0), participants=[bm5], name='m5 snap flex groove')
                sk_mfx.isLightBulbOn = False

            m5_tip_edges = [
                e for e in bm5.edges
                if abs(e.boundingBox.minPoint.y / MM - y_m5_tip) < 0.06
                and abs(e.boundingBox.maxPoint.y / MM - y_m5_tip) < 0.06
            ]
            add_fillet(cm5, m5_tip_edges, '1.60 mm', '%s nitrile tip fillet' % m5_cname)

        # ==============================================================
        # 7. SIDE POWER (-X) & SIDE PROGRAM (+X) BUTTONS + SLIM GUARD-COLLAR BEZELS
        # ==============================================================
        x_side_pad = 21.20
        x_sbz0 = x_side_pad + 0.12           # 21.32
        sbz_t = 2.50                         # Outer face |X| = 23.82 mm
        x_side_tip = 22.90                   # 0.92 mm sub-flush inside 23.82 mm guard-collar bezel!

        # v03 Solid-flange PETG-hardened side buttons (fl_wy = 8.64 mm, 0.14 mm/side snap-past, ZERO flex grooves!)
        side_specs = [
            ('Side Power',   -1.0, -8.80, z_pwr,  7.30,  9.10, 1.40, 6.60,  8.40, 1.10, 8.64, 10.60, 1.50, -9.25, 2.30, 3.10, 8.20),
            ('Side Program',  1.0, -8.40, z_prog, 7.30, 12.10, 1.60, 6.60, 11.40, 1.30, 8.64, 13.60, 1.70, -8.65, 3.50, 6.80, 9.70),
        ]
        for (base_name, sx, y_col, z_col, bore_wy, bore_hz, bore_r,
             sh_wy, sh_hz, sh_r, fl_wy, fl_hz, fl_r,
             nose_y, nose_wy, nose_hz, bolt_dz) in side_specs:
            # --- 7A. Side Bezel ---
            occ_sb = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
            csb = occ_sb.component
            csb.name = '%s Bezel' % base_name

            pad_wy = 12.00
            pad_hz = 2.0 * bolt_dz + 7.40
            x_bz_in = sx * x_sbz0
            pl_sb = offset_plane(csb, csb.yZConstructionPlane, '%f mm' % x_bz_in, name='pl %s bezel' % base_name)
            sk_sb = csb.sketches.add(pl_sb)
            sk_sb.name = 'sk %s bezel' % base_name
            _add_rounded_rect_yz(sk_sb, x_bz_in, y_col, z_col, pad_wy, pad_hz, 2.50)
            bsb = extrude(csb, profile_by_area(sk_sb), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                          '%f mm' % sbz_t, (sx, 0, 0), name='%s bezel body' % base_name).bodies.item(0)
            bsb.name = '%s Bezel' % base_name
            sk_sb.isLightBulbOn = False

            sk_sbw = csb.sketches.add(pl_sb)
            sk_sbw.name = 'sk %s window' % base_name
            _add_rounded_rect_yz(sk_sbw, x_bz_in, y_col, z_col, bore_wy + 0.50, bore_hz + 0.50, bore_r + 0.20)
            extrude(csb, profile_by_area(sk_sbw), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '%f mm' % (sbz_t + 1.0), (sx, 0, 0), participants=[bsb], name='%s bezel window' % base_name)
            sk_sbw.isLightBulbOn = False

            sk_sbh = csb.sketches.add(pl_sb)
            sk_sbh.name = 'sk %s m2 holes' % base_name
            for sz_b in (-1.0, 1.0):
                add_circle(sk_sbh, (x_bz_in, y_col, z_col + sz_b * bolt_dz), m2_d)
            extrude(csb, all_profiles(sk_sbh), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '%f mm' % (sbz_t + 1.0), (sx, 0, 0), participants=[bsb], name='%s bezel m2 holes' % base_name)
            sk_sbh.isLightBulbOn = False

            # Continuous 1.10 x 0.60 mm clamping bead protruding inward toward Front Shell U-groove
            sg_wy = bore_wy + 2.60
            sg_hz = bore_hz + 2.60
            sk_sbd = csb.sketches.add(pl_sb)
            sk_sbd.name = 'sk %s bead' % base_name
            _add_rounded_rect_yz(sk_sbd, x_bz_in, y_col, z_col, sg_wy + 1.10, sg_hz + 1.10, 2.30)
            _add_rounded_rect_yz(sk_sbd, x_bz_in, y_col, z_col, sg_wy - 1.10, sg_hz - 1.10, 1.80)
            extrude(csb, annular_profile(sk_sbd), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '0.60 mm', (-sx, 0, 0), participants=[bsb], name='%s bezel bead' % base_name)
            sk_sbd.isLightBulbOn = False
            _round_bead_edges(csb, bsb, 0, sx * (x_sbz0 - 0.60), 0.45, '%s bead round' % base_name)

            # --- 7B. Side Button (v20 internals, tip extended to |X| = 22.90 mm) ---
            occ_s = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
            cs = occ_s.component
            cs.name = '%s Button' % base_name

            x_tip_s = sx * x_side_tip
            x_sh_in = sx * 15.35
            x_fl_mid = sx * 14.25
            x_fl_in = sx * 14.10
            x_nose_in = sx * 12.75

            pl_st = offset_plane(cs, cs.yZConstructionPlane, '%f mm' % x_tip_s, name='pl side tip')
            sk_st = cs.sketches.add(pl_st)
            sk_st.name = 'sk side shaft'
            _add_rounded_rect_yz(sk_st, x_tip_s, y_col, z_col, sh_wy, sh_hz, sh_r)
            bs = extrude(cs, profile_by_area(sk_st), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                         '%f mm' % abs(x_tip_s - x_sh_in), (-sx, 0, 0), name='side shaft').bodies.item(0)
            bs.name = '%s Button' % base_name
            sk_st.isLightBulbOn = False

            pl_f0 = offset_plane(cs, cs.yZConstructionPlane, '%f mm' % x_sh_in, name='pl side flare0')
            sk_f0 = cs.sketches.add(pl_f0)
            sk_f0.name = 'sk side flare0'
            p_f0 = _add_rounded_rect_yz(sk_f0, x_sh_in, y_col, z_col, sh_wy, sh_hz, sh_r)

            pl_f1 = offset_plane(cs, cs.yZConstructionPlane, '%f mm' % x_fl_mid, name='pl side flare1')
            sk_f1 = cs.sketches.add(pl_f1)
            sk_f1.name = 'sk side flare1'
            p_f1 = _add_rounded_rect_yz(sk_f1, x_fl_mid, y_col, z_col, fl_wy, fl_hz, fl_r)

            lin_s = cs.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
            lin_s.isSolid = True
            lin_s.loftSections.add(p_f0)
            lin_s.loftSections.add(p_f1)
            lin_s.participantBodies = [bs]
            cs.features.loftFeatures.add(lin_s).name = 'side 45deg flange flare'
            sk_f0.isLightBulbOn = False
            sk_f1.isLightBulbOn = False

            sk_fr = cs.sketches.add(pl_f1)
            sk_fr.name = 'sk side flange rim'
            _add_rounded_rect_yz(sk_fr, x_fl_mid, y_col, z_col, fl_wy, fl_hz, fl_r)
            extrude(cs, profile_by_area(sk_fr), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(x_fl_mid - x_fl_in), (-sx, 0, 0), participants=[bs], name='side flange rim')
            sk_fr.isLightBulbOn = False

            pl_ns = offset_plane(cs, cs.yZConstructionPlane, '%f mm' % x_fl_in, name='pl side nose')
            sk_ns = cs.sketches.add(pl_ns)
            sk_ns.name = 'sk side nose'
            _add_rounded_rect_yz(sk_ns, x_fl_in, nose_y, z_col, nose_wy, nose_hz, 0.55)
            extrude(cs, profile_by_area(sk_ns), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(x_fl_in - x_nose_in), (-sx, 0, 0), participants=[bs], name='side actuator nose')
            sk_ns.isLightBulbOn = False

            # v03: Flex grooves intentionally removed (solid 8.64 mm unbroken 45-deg flange -> zero PETG curl strips!)

            s_tip_edges = [
                e for e in bs.edges
                if abs(e.boundingBox.minPoint.x / MM - x_tip_s) < 0.06
                and abs(e.boundingBox.maxPoint.x / MM - x_tip_s) < 0.06
            ]
            add_fillet(cs, s_tip_edges, '0.70 mm', '%s nitrile tip fillet' % base_name)

        # ==============================================================
        # 8. v04 NUT-FREE DUAL ZIP-TIE BOTTOM USB-C CLAMP PLATE + STRAIN-RELIEF TAB (Z = -63.12..-65.62 mm)
        # ==============================================================
        occ_up = root.occurrences.addNewComponent(adsk.core.Matrix3D.create())
        cup = occ_up.component
        cup.name = 'USB-C Clamp Plate'

        z_up0 = z_bot_dome - 0.12            # -63.12 (0.12 mm nitrile pinch gap below Z = -63.00 base)
        up_t = 2.50                          # Bottom face Z = -65.62 mm
        pl_up = offset_plane(cup, cup.xYConstructionPlane, '%f mm' % z_up0, name='pl usb clamp plate')
        sk_up = cup.sketches.add(pl_up)
        sk_up.name = 'sk usb plate body'
        add_rounded_rect_xy(sk_up, 0.0, usb_y, 31.4, 15.6, 3.5, z_up0)
        bup = extrude(cup, profile_by_area(sk_up), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                      '%f mm' % up_t, (0, 0, -1), name='usb clamp plate body').bodies.item(0)
        bup.name = 'USB-C Clamp Plate'
        sk_up.isLightBulbOn = False

        # Coplanar -Y rigid PETG zip-tie strain-relief tab (Y = -17.0..-25.0 mm, clear of -36.2..-41.2 strap slot!)
        sk_utab = cup.sketches.add(pl_up)
        sk_utab.name = 'sk usb strain relief tab'
        add_rounded_rect_xy(sk_utab, 0.0, -21.00, 14.0, 10.0, 2.5, z_up0)
        extrude(cup, profile_by_area(sk_utab), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '%f mm' % up_t, (0, 0, -1), participants=[bup], name='usb strain relief tab')
        sk_utab.isLightBulbOn = False

        # Two zip-tie slots on strain-relief tab (left & right of 3.5 mm cord -> anchors cord cleanly to solid PETG!)
        sk_uz = cup.sketches.add(pl_up)
        sk_uz.name = 'sk usb ziptie slots'
        for sx_z in (-1.0, 1.0):
            add_rounded_rect_xy(sk_uz, sx_z * 4.20, -21.80, 2.40, 4.60, 0.80, z_up0)
        extrude(cup, all_profiles(sk_uz), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (up_t + 1.0), (0, 0, -1), participants=[bup], name='usb ziptie slots')
        sk_uz.isLightBulbOn = False

        # Unbroken 360-deg stadium pass-through window (13.2 x 8.2 mm, passes USB-C plug & finger-cot turtleneck!)
        sk_uw = cup.sketches.add(pl_up)
        sk_uw.name = 'sk usb plate window'
        add_rounded_rect_xy(sk_uw, 0.0, usb_y, 13.20, 8.20, 3.80, z_up0)
        extrude(cup, profile_by_area(sk_uw), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (up_t + 1.0), (0, 0, -1), participants=[bup], name='usb plate window')
        sk_uw.isLightBulbOn = False

        # 2x wide-open zip-tie clamping slots at (X = ±12.20, Y = -9.90) -> replaces impossible blind M2 nuts!
        sk_uh = cup.sketches.add(pl_up)
        sk_uh.name = 'sk usb plate ziptie clamp slots'
        for ux in (-12.20, 12.20):
            add_rounded_rect_xy(sk_uh, ux, usb_y, 2.60, 4.60, 0.80, z_up0)
        extrude(cup, all_profiles(sk_uh), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '%f mm' % (up_t + 1.0), (0, 0, -1), participants=[bup], name='usb plate ziptie clamp slots')
        sk_uh.isLightBulbOn = False

        # Unbroken 360-deg 1.10 x 0.60 mm clamping bead rising +Z to Z = -62.52 mm into Front Shell bottom U-groove!
        sk_ubd = cup.sketches.add(pl_up)
        sk_ubd.name = 'sk usb plate bead'
        add_rounded_rect_xy(sk_ubd, 0.0, usb_y, 13.00 + 3.00 + 1.10, 8.00 + 3.00 + 1.10, 4.65, z_up0)
        add_rounded_rect_xy(sk_ubd, 0.0, usb_y, 13.00 + 3.00 - 1.10, 8.00 + 3.00 - 1.10, 4.15, z_up0)
        extrude(cup, annular_profile(sk_ubd), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                '0.60 mm', (0, 0, 1), participants=[bup], name='usb plate clamping bead')
        sk_ubd.isLightBulbOn = False
        _round_bead_edges(cup, bup, 2, z_up0 + 0.60, 0.45, 'usb plate bead round')

        design.activateRootComponent()

    group_since(start, '06 waterproof v1 controls and bezels')
    for occ in root.occurrences:
        for b in occ.component.bRepBodies:
            log(occ.name, '/', b.name, 'vol=', round(b.volume * 1000.0, 2), 'bbox=', bbox_mm(b))
    finish()
