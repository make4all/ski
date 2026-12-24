# Step 30 (v23): Free-Gliding Back Plungers + Print-Hardened Front M5 Buttons + 2-Axis Curved Hand Guard
#   Built from physical v21/v22 testing, IMG_3901.HEIC print crash analysis, & IMG_3902.HEIC Hand Guard fit test:
#
#   ZERO changes to `Back Shell`, `Front Shell`, `Joystick Cap`, `Joystick Cap Wide Crown`,
#   `Joystick Retaining Clip`, or `Side Power/Program` buttons — 100% compatible with already-printed shells!
#
#   5 printable bodies are rebuilt in their own undoable timeline group
#   `30 v23 free glide plungers m5btn` (`Supports: None` on all 5):
#
#   1. `Upper Button Plunger` & `Lower Button Plunger` (`upper_button_plunger.stl`, `lower_button_plunger.stl`):
#      - Shrinks paddle shaft from `18.20 x 9.20 mm` -> `17.50 x 8.30 mm` (shifted `-0.15 mm` in `Z`), increasing
#        `X` clearance `2.2x` (`0.30 -> 0.65 mm/side`), `-Z` floor clearance `2.0x` (`0.30 -> 0.60 mm`), and `+Z`
#        ceiling clearance `3.0x` (`0.30 -> 0.90 mm`, plus a hidden `0.45 mm` mid-span `+Z` bridge-sag scoop inside
#        the tunnel for **`1.35 mm` total mid-span bridge clearance**).
#      - Adds `R = 1.10 mm` vertical shaft corner fillets, `0.35 mm` skyward flange perimeter chamfers, reduced
#        `17.60 mm` (`±8.80 mm`) main flange width (`18.28 mm` only at compliant spring-slot snap ears), and `3x`
#        wider inter-plunger Z-gap (`0.60 -> 1.80 mm`).
#
#   2. `Front M5 Button Flush` & `Front M5 Button Protruding` (`front_m5_button_flush.stl`, `front_m5_button_protruding.stl`):
#      - Eliminates the `Z_print = 19.85 / 25.25 mm` floating overhang strip (`IMG_3901.HEIC` X-stepper crash):
#        keeps the `0.68 mm`-deep skyward snap-flex grooves strictly inside a `0.82 mm` full-width vertical flange
#        rim (`Y = -17.97..-17.15 mm`, `0.14 mm` above the overhang ramp) and rounds all 4 vertical corners
#        (`R = 1.20 -> 2.75 mm` over `ΔY = 3.56 mm`) so true 3D overhang never exceeds `44.9 deg` anywhere.
#
#   3. `Hand Guard` (`hand_guard.stl` — 2-Axis Ergonomic Hand-Back Curve & Cup, `IMG_3902.HEIC`):
#      - **Axis 1 (Lengthwise C-curve wrap):** Preserves the `18.0 mm` top thumb-web gap and mid-palm mitten
#        clearance (`u_in = 58.2 mm` opposite the palm swell), then curves the lower paddle **inward `-9.0 mm`
#        toward the case** (`u_tip_in: 63.0 -> 54.0 mm` at `Z = -22.0 mm`) to hug the pinky side of the hand.
#      - **Axis 2 (Transverse hand-back cup across the `12.6 -> 24.6 mm` flared blade):** Lofts 5 parallel `s`
#        stations (`s = -6.00 .. +18.60 mm`) along an `R = 48.0 mm` circular transverse hand-back arc, cupping the
#        flared `+s` edge **`6.78 mm` inward toward the back of the hand** while keeping `s = -6.00 mm` dead-flat
#        on the build plate (`max 30.8 deg` overhang -> `Supports: None`!), preserving `4.60 mm` leaf-spring flex,
#        and keeping the top snap tenon 100% identical for the already-printed `Front Shell`!
#
# Way back to v22: suppress timeline group `30 v23 free glide plungers m5btn`, or open
# `guide-case/versions/case_v22_garmin_twist_wide_crown.f3d`.


def _rect_xz(x0, x1, z0, z1, y=0.0):
    return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]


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


def _add_round_rect_xz(sketch, xc, z0, z1, hx, r_corner, y_mm):
    """Add an 8-segment CCW rounded rectangle in the XZ plane at y = y_mm with exact shared endpoints."""
    xL = xc - hx
    xR = xc + hx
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


def _add_eared_flange_xz(sketch, y_mm, zf0, zf1, ze0, ze1, hx_body=8.80, hx_ear=9.14, ramp_z=0.45):
    """Flange outline in XZ with reduced ±8.80 mm low-drag side width and symmetric ±9.14 mm
    45-deg lead-in snap-retention ears across Z = [ze0..ze1]."""
    poly = [
        (-hx_body, y_mm, zf0),
        ( hx_body, y_mm, zf0),
        ( hx_body, y_mm, ze0),
        ( hx_ear,  y_mm, ze0 + ramp_z),
        ( hx_ear,  y_mm, ze1 - ramp_z),
        ( hx_body, y_mm, ze1),
        ( hx_body, y_mm, zf1),
        (-hx_body, y_mm, zf1),
        (-hx_body, y_mm, ze1),
        (-hx_ear,  y_mm, ze1 - ramp_z),
        (-hx_ear,  y_mm, ze0 + ramp_z),
        (-hx_body, y_mm, ze0),
    ]
    add_poly(sketch, poly)
    return profile_by_area(sketch)


def _add_curved_hg_bow_section(sketch, g_p0, g_u, g_n, s_mm, u_bow0, u_in_top, z_sh_in, z_out_top,
                               g_leaf_t, z_tip_c, u_mid_in, u_tip_in):
    """8-segment Hand Guard bow profile at transverse station `s_mm`, keeping top shoulder & elbow
    endpoints fixed so the top mortise mount stays 100% rigid and straight, while curving the lower
    paddle along both Z (C-curve) and s (transverse cup)."""
    r_tip = g_leaf_t / 2.0
    u_mid_out = u_mid_in + g_leaf_t
    u_tip_out = u_tip_in + g_leaf_t

    pts_hg = sketch.sketchPoints
    lns_hg = sketch.sketchCurves.sketchLines
    arcs_hg = sketch.sketchCurves.sketchArcs

    p_t_sh_out = pts_hg.add(sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_bow0,          s_mm, z_out_top)))
    p_t_arc0   = pts_hg.add(sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_bow0 + 5.30,   s_mm, z_out_top)))
    p_r_out0   = pts_hg.add(sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_in_top + 7.20, s_mm, 61.50)))
    p_tip_out  = pts_hg.add(sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_tip_out,       s_mm, z_tip_c)))
    p_tip_in   = pts_hg.add(sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_tip_in,        s_mm, z_tip_c)))
    p_r_in0    = pts_hg.add(sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_in_top,        s_mm, 59.00)))
    p_t_iarc0  = pts_hg.add(sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_bow0 + 6.80,   s_mm, z_sh_in)))
    p_t_sh_in  = pts_hg.add(sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_bow0,          s_mm, z_sh_in)))

    lns_hg.addByTwoPoints(p_t_sh_out, p_t_arc0)
    arcs_hg.addByThreePoints(
        p_t_arc0,
        sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_in_top + 0.50, s_mm, z_out_top - 6.30)),
        p_r_out0,
    )
    arcs_hg.addByThreePoints(
        p_r_out0,
        sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_mid_out, s_mm, 17.50)),
        p_tip_out,
    )
    arcs_hg.addByThreePoints(
        p_tip_out,
        sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_tip_in + r_tip, s_mm, z_tip_c - r_tip)),
        p_tip_in,
    )
    arcs_hg.addByThreePoints(
        p_tip_in,
        sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_mid_in, s_mm, 16.00)),
        p_r_in0,
    )
    arcs_hg.addByThreePoints(
        p_r_in0,
        sk_pt(sketch, _uz_pt(g_p0, g_u, g_n, u_bow0 + 13.60, s_mm, z_sh_in - 3.00)),
        p_t_iarc0,
    )
    lns_hg.addByTwoPoints(p_t_iarc0, p_t_sh_in)
    lns_hg.addByTwoPoints(p_t_sh_in, p_t_sh_out)
    return profile_by_area(sketch)


def _add_fillet(component, edges, radius_expr, name):
    if not edges:
        log('fillet skipped (0 edges):', name)
        return
    col = adsk.core.ObjectCollection.create()
    for e in edges:
        col.add(e)
    fils = component.features.filletFeatures
    fin = fils.createInput()
    fin.addConstantRadiusEdgeSet(col, vi(radius_expr), True)
    f = fils.add(fin)
    f.name = name
    log('fillet %r: %d edges, r=%s' % (name, len(edges), radius_expr))


def _add_chamfer(component, edges, dist_expr, name):
    if not edges:
        log('chamfer skipped (0 edges):', name)
        return
    col = adsk.core.ObjectCollection.create()
    for e in edges:
        col.add(e)
    chams = component.features.chamferFeatures
    cin = chams.createInput2()
    cin.chamferEdgeSets.addEqualDistanceChamferEdgeSet(col, vi(dist_expr), True)
    f = chams.add(cin)
    f.name = name
    log('chamfer %r: %d edges, d=%s' % (name, len(edges), dist_expr))


def _remove_bodies(comp):
    rm_feats = comp.features.removeFeatures
    for idx in range(comp.bRepBodies.count - 1, -1, -1):
        b = comp.bRepBodies.item(idx)
        rf = rm_feats.add(b)
        rf.name = 'rm v22 ' + b.name


def run(_context: str):
    tl = timeline()

    for idx in range(tl.count - 1, -1, -1):
        it = tl.item(idx)
        if it.isGroup and it.name == '30 v23 free glide plungers m5btn':
            it.deleteMe(True)
            log('deleted previous 30 v23 free glide plungers m5btn group')

    start = tl.count
    with StepGuard('30 v23 free glide plungers m5btn'):
        boz = pv('btn_offset_z')             # 6.0
        bp = pv('btn_pitch')                 # 14.0
        b_low_end = pv('btn_low_from_end')   # 23.0
        poff = pv('paddle_offset_z')         # 3.5
        p_prot = pv('plunger_protrusion')    # 6.0

        g_clr_top = pv('guard_clear_top')    # 18.0
        g_leaf_t = pv('guard_leaf_t')        # 4.6
        g_w_top = pv('guard_width_top')      # 12.6
        g_w_bot = pv('guard_width_bot')      # 24.6

        z_btn_low = boz + b_low_end          # 29.0
        z_btn_high = z_btn_low + bp          # 43.0
        z_pad_low = z_btn_low - poff         # 25.5
        z_pad_high = z_btn_high + poff       # 46.5
        z_m5_btn = 10.50

        # ==============================================================
        # 1. REBUILD `Upper Button Plunger` & `Lower Button Plunger`
        #    (100% drop-in fit for existing printed v21 Back Shell!)
        # ==============================================================
        back_outer_y_btn = 24.0
        y_flange0 = 15.50                    # +0.41 mm air gap over +15.09 mm unpressed Red/Blue caps
        flange_t = 1.20
        y_pad0 = y_flange0 + flange_t        # 16.70
        y_tip = back_outer_y_btn + p_prot    # 30.00
        pad_len = y_tip - y_pad0             # 13.30

        hx_shaft = 8.75                      # 17.50 mm shaft in 18.80 mm hole -> 0.65 mm/side X clearance!
        dz_shaft_lo = -4.30                  # 0.60 mm -Z floor clearance above zp - 4.90
        dz_shaft_hi = 4.00                   # 0.90 mm +Z roof clearance below zp + 4.90 (1.35 mm w/ mid-span scoop!)
        r_shaft_corner = 1.10

        plunger_specs = [
            ('Upper Button Plunger', z_pad_high, 36.90, 53.60, 37.55, 41.45, True),
            ('Lower Button Plunger', z_pad_low,  18.40, 35.10, 30.25, 34.15, False),
        ]

        for cname, z_pad, zf0, zf1, ze0, ze1, add_ridge in plunger_specs:
            cp = body(cname, cname).parentComponent
            _remove_bodies(cp)

            pl_f = offset_y_plane(cp, '%f mm' % y_flange0, name='pl v23 flange')
            sk_f = cp.sketches.add(pl_f)
            sk_f.name = 'sk v23 flange'
            prof_f = _add_eared_flange_xz(sk_f, y_flange0, zf0, zf1, ze0, ze1, hx_body=8.80, hx_ear=9.14, ramp_z=0.45)
            f_fl = extrude(cp, prof_f, adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                           '%f mm' % flange_t, (0, 1, 0), name='paddle v23 flange')
            bp_body = f_fl.bodies.item(0)
            bp_body.name = cname
            sk_f.isLightBulbOn = False

            for sx_f in (-1.0, 1.0):
                sk_flx = cp.sketches.add(pl_f)
                sk_flx.name = 'sk v23 plunger flex'
                xc_slot = sx_f * 7.80
                add_poly(sk_flx, _rect_xz(xc_slot - 0.45, xc_slot + 0.45, ze0 + 0.10, ze1 - 0.10, y_flange0))
                extrude(cp, profile_by_area(sk_flx), adsk.fusion.FeatureOperations.CutFeatureOperation,
                        '%f mm' % (flange_t + 0.30), (0, 1, 0), participants=[bp_body],
                        name='plunger v23 snap flex slot')
                sk_flx.isLightBulbOn = False

            pl_c = offset_y_plane(cp, '%f mm' % y_pad0, name='pl v23 paddle')
            sk_p = cp.sketches.add(pl_c)
            sk_p.name = 'sk v23 paddle'
            prof_p = _add_round_rect_xz(sk_p, 0.0, z_pad + dz_shaft_lo, z_pad + dz_shaft_hi,
                                        hx_shaft, r_shaft_corner, y_pad0)
            extrude(cp, prof_p, adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % pad_len, (0, 1, 0), participants=[bp_body], name='paddle v23 body')
            sk_p.isLightBulbOn = False

            fl_top_edges = [
                e for e in bp_body.edges
                if e.geometry.curveType == adsk.core.Curve3DTypes.Line3DCurveType
                and abs(e.startVertex.geometry.y / MM - y_pad0) < 0.05
                and abs(e.endVertex.geometry.y / MM - y_pad0) < 0.05
                and (abs(e.pointOnEdge.z / MM - zf0) < 0.08
                     or abs(e.pointOnEdge.z / MM - zf1) < 0.08
                     or (abs(e.pointOnEdge.x / MM) > 8.78
                         and (min(e.startVertex.geometry.z, e.endVertex.geometry.z) / MM > z_pad + dz_shaft_hi - 0.05
                              or max(e.startVertex.geometry.z, e.endVertex.geometry.z) / MM < z_pad + dz_shaft_lo + 0.05)))
            ]
            _add_chamfer(cp, fl_top_edges, '0.35 mm', '%s v23 flange skyward chamfer' % cname)

            z_scoop_top = z_pad + dz_shaft_hi + 0.30
            y_sc0 = y_pad0 + 0.02
            y_sc1 = 25.40
            y_sc2 = 26.15

            def _scoop_poly(y_mm, depth_z):
                zb = z_pad + dz_shaft_hi - depth_z
                return [
                    (-6.25, y_mm, z_scoop_top),
                    (-6.25, y_mm, z_pad + dz_shaft_hi + 0.06),
                    (-5.80, y_mm, zb),
                    ( 5.80, y_mm, zb),
                    ( 6.25, y_mm, z_pad + dz_shaft_hi + 0.06),
                    ( 6.25, y_mm, z_scoop_top),
                ]

            pl_s0 = offset_y_plane(cp, '%f mm' % y_sc0, name='pl v23 scoop0')
            sk_s0 = cp.sketches.add(pl_s0)
            sk_s0.name = 'sk v23 scoop0'
            add_poly(sk_s0, _scoop_poly(y_sc0, 0.45))
            extrude(cp, profile_by_area(sk_s0), adsk.fusion.FeatureOperations.CutFeatureOperation,
                    '%f mm' % (y_sc1 - y_sc0), (0, 1, 0), participants=[bp_body], name='paddle v23 bridge scoop')
            sk_s0.isLightBulbOn = False

            pl_s1 = offset_y_plane(cp, '%f mm' % y_sc1, name='pl v23 scoop1')
            sk_s1 = cp.sketches.add(pl_s1)
            sk_s1.name = 'sk v23 scoop1'
            add_poly(sk_s1, _scoop_poly(y_sc1, 0.45))

            pl_s2 = offset_y_plane(cp, '%f mm' % y_sc2, name='pl v23 scoop2')
            sk_s2 = cp.sketches.add(pl_s2)
            sk_s2.name = 'sk v23 scoop2'
            add_poly(sk_s2, _scoop_poly(y_sc2, -0.05))

            lofts_sc = cp.features.loftFeatures
            lin_sc = lofts_sc.createInput(adsk.fusion.FeatureOperations.CutFeatureOperation)
            lin_sc.isSolid = True
            lin_sc.loftSections.add(profile_by_area(sk_s1))
            lin_sc.loftSections.add(profile_by_area(sk_s2))
            lin_sc.participantBodies = [bp_body]
            f_sc = lofts_sc.add(lin_sc)
            f_sc.name = 'paddle v23 bridge scoop ramp'
            sk_s1.isLightBulbOn = False
            sk_s2.isLightBulbOn = False

            tip_edges = [
                e for e in bp_body.edges
                if abs(e.startVertex.geometry.y / MM - y_tip) < 0.08
                and abs(e.endVertex.geometry.y / MM - y_tip) < 0.08
                and abs(e.pointOnEdge.y / MM - y_tip) < 0.08
            ]
            _add_fillet(cp, tip_edges, '1.25 mm', '%s v23 tip rim fillet' % cname)

            if add_ridge:
                z_ridge = z_pad + 1.35
                pl_t = offset_y_plane(cp, '%f mm' % y_tip, name='pl v23 ridge')
                sk_r = cp.sketches.add(pl_t)
                sk_r.name = 'sk v23 tactile ridge'
                add_poly(sk_r, _rect_xz(-6.0, 6.0, z_ridge - 1.20, z_ridge + 1.20, y_tip))
                extrude(cp, profile_by_area(sk_r), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                        '1.80 mm', (0, 1, 0), participants=[bp_body], name='tactile v23 ridge')
                sk_r.isLightBulbOn = False

        # ==============================================================
        # 2. REBUILD `Front M5 Button Flush` & `Front M5 Button Protruding`
        #    (Unbroken <= 44.9-deg rounded overhang collar; flex grooves stay 100% inside
        #     the 0.82 mm full-width vertical rim so Z=19.85/25.25 mm NEVER spawns a curl strip!)
        # ==============================================================
        m5_hx_sh, m5_hz_sh, m5_r_sh = 5.90, 3.50, 1.20
        m5_hx_fl, m5_hz_fl, m5_r_fl = 9.28, 5.85, 2.75
        m5_y_sh_in = -21.68
        m5_y_fl_mid = -17.97
        m5_y_fl_in = -17.15
        m5_y_nose_in = -15.80

        m5_hat_specs = [
            ('Front M5 Button Flush',       0.0, -38.10, 0.45),
            ('Front M5 Button Protruding', -42.0, -43.50, 0.70),
        ]

        for cname, xc, y_m5_tip, d_cham in m5_hat_specs:
            cm = body(cname, cname).parentComponent
            _remove_bodies(cm)

            pl_mt = offset_y_plane(cm, '%f mm' % y_m5_tip, name='pl v23 m5 tip')
            sk_mt = cm.sketches.add(pl_mt)
            sk_mt.name = 'sk v23 m5 shaft'
            prof_mt = _add_round_rect_xz(sk_mt, xc, z_m5_btn - m5_hz_sh, z_m5_btn + m5_hz_sh,
                                         m5_hx_sh, m5_r_sh, y_m5_tip)
            f_ms = extrude(cm, prof_mt, adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                           '%f mm' % abs(m5_y_sh_in - y_m5_tip), (0, 1, 0), name='m5 v23 shaft')
            bm = f_ms.bodies.item(0)
            bm.name = cname
            sk_mt.isLightBulbOn = False

            pl_mf0 = offset_y_plane(cm, '%f mm' % m5_y_sh_in, name='pl v23 m5 flare0')
            sk_mf0 = cm.sketches.add(pl_mf0)
            sk_mf0.name = 'sk v23 m5 flare0'
            prof_mf0 = _add_round_rect_xz(sk_mf0, xc, z_m5_btn - m5_hz_sh, z_m5_btn + m5_hz_sh,
                                          m5_hx_sh, m5_r_sh, m5_y_sh_in)

            pl_mf1 = offset_y_plane(cm, '%f mm' % m5_y_fl_mid, name='pl v23 m5 flare1')
            sk_mf1 = cm.sketches.add(pl_mf1)
            sk_mf1.name = 'sk v23 m5 flare1'
            prof_mf1 = _add_round_rect_xz(sk_mf1, xc, z_m5_btn - m5_hz_fl, z_m5_btn + m5_hz_fl,
                                          m5_hx_fl, m5_r_fl, m5_y_fl_mid)

            lofts_m = cm.features.loftFeatures
            lin_m = lofts_m.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
            lin_m.isSolid = True
            lin_m.loftSections.add(prof_mf0)
            lin_m.loftSections.add(prof_mf1)
            lin_m.participantBodies = [bm]
            f_ml = lofts_m.add(lin_m)
            f_ml.name = 'm5 v23 rounded flange flare'
            sk_mf0.isLightBulbOn = False
            sk_mf1.isLightBulbOn = False

            sk_mfr = cm.sketches.add(pl_mf1)
            sk_mfr.name = 'sk v23 m5 flange rim'
            prof_mfr = _add_round_rect_xz(sk_mfr, xc, z_m5_btn - m5_hz_fl, z_m5_btn + m5_hz_fl,
                                          m5_hx_fl, m5_r_fl, m5_y_fl_mid)
            extrude(cm, prof_mfr, adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(m5_y_fl_in - m5_y_fl_mid), (0, 1, 0), participants=[bm],
                    name='m5 v23 flange rim')
            sk_mfr.isLightBulbOn = False

            pl_mn = offset_y_plane(cm, '%f mm' % m5_y_fl_in, name='pl v23 m5 nose')
            sk_mn = cm.sketches.add(pl_mn)
            sk_mn.name = 'sk v23 m5 actuator nose'
            add_poly(sk_mn, _rect_xz(xc - 4.80, xc + 4.80,
                                     z_m5_btn - 1.25, z_m5_btn + 1.25, m5_y_fl_in))
            extrude(cm, profile_by_area(sk_mn), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(m5_y_nose_in - m5_y_fl_in), (0, 1, 0), participants=[bm],
                    name='m5 v23 actuator nose')
            sk_mn.isLightBulbOn = False

            for sx_m in (-1.0, 1.0):
                sk_mfx = cm.sketches.add(pl_mn)
                sk_mfx.name = 'sk v23 m5 snap flex'
                add_poly(sk_mfx, _rect_xz(xc + sx_m * 7.93 - 0.41, xc + sx_m * 7.93 + 0.41,
                                          z_m5_btn - 3.05, z_m5_btn + 3.05, m5_y_fl_in))
                extrude(cm, profile_by_area(sk_mfx), adsk.fusion.FeatureOperations.CutFeatureOperation,
                        '0.68 mm', (0, -1, 0), participants=[bm], name='m5 v23 snap flex groove')
                sk_mfx.isLightBulbOn = False

            m5_tip_edges = [
                e for e in bm.edges
                if abs(e.startVertex.geometry.y / MM - y_m5_tip) < 0.08
                and abs(e.endVertex.geometry.y / MM - y_m5_tip) < 0.08
                and abs(e.pointOnEdge.y / MM - y_m5_tip) < 0.08
            ]
            _add_chamfer(cm, m5_tip_edges, '%f mm' % d_cham, '%s v23 tip bed chamfer' % cname)

            m5_nose_edges = [
                e for e in bm.edges
                if e.geometry.curveType == adsk.core.Curve3DTypes.Line3DCurveType
                and abs(e.startVertex.geometry.y / MM - m5_y_nose_in) < 0.08
                and abs(e.endVertex.geometry.y / MM - m5_y_nose_in) < 0.08
            ]
            _add_chamfer(cm, m5_nose_edges, '0.30 mm', '%s v23 nose chamfer' % cname)

        # ==============================================================
        # 3. REBUILD `Hand Guard` WITH 2-AXIS HAND-WRAPPING CURVE & CUP
        #    - Axis 1 (lengthwise C-curve): u_tip_in pulled -9.0 mm inward (63.0 -> 54.0 mm at Z = -22 mm)
        #      while preserving 18 mm top thumb-web gap & ~34 mm mid-palm mitten space (u_mid_in = 57.8 mm).
        #    - Axis 2 (transverse hand-back cup across s = -6.0 .. +18.6 mm): 5-station loft along an
        #      R = 48.0 mm circular hand-back arc cupping +6.78 mm inward toward the hand (max 30.8 deg
        #      overhang off s = -6.00 mm flat bed -> Supports: None! Top tenon 100% unchanged!)
        # ==============================================================
        chg = body('Hand Guard', 'Hand Guard').parentComponent
        _remove_bodies(chg)

        g_ang = math.radians(25.0)
        g_u = (math.cos(g_ang), -math.sin(g_ang))
        g_n = (math.sin(g_ang),  math.cos(g_ang))
        g_p0 = (11.50, -14.50)
        g_zc_top = 77.80
        g_u_face = 23.00

        s_bed = -6.00
        u_bow0 = g_u_face + 0.20             # 23.20
        u_in_top = g_u_face + g_clr_top      # 41.00
        z_tip_c = -22.00
        z_sh_in = g_zc_top - 9.00            # 68.80
        z_out_top = g_zc_top + 9.00          # 86.80

        u_mid_base = 57.80                   # Preserves mid-palm mitten clearance opposite palm swell
        u_tip_base = 54.00                   # Curled -9.00 mm inward (from 63.00 -> 54.00 mm) around pinky!
        r_cup_trans = 48.00                  # Ø 96 mm natural hand-back cylinder -> 6.78 mm cup, max 30.8 deg slope!

        s_heights = [0.00, 5.00, 10.50, 17.50, g_w_bot]   # g_w_bot = 24.60 -> s = -6.00 .. +18.60 mm
        lofts_hg = chg.features.loftFeatures
        lin_hg = lofts_hg.createInput(adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        lin_hg.isSolid = True
        hg_sketches = []
        pl_hg_bed = None

        for idx, h_s in enumerate(s_heights):
            s_cur = s_bed + h_s
            cup_du = r_cup_trans - math.sqrt(max(0.0, r_cup_trans * r_cup_trans - h_s * h_s))
            pl_s = _vertical_tilted_plane(chg, g_p0, g_u, g_n, s_cur, 'pl v23 hg s%d' % idx)
            if idx == 0:
                pl_hg_bed = pl_s
            sk_s = chg.sketches.add(pl_s)
            sk_s.name = 'sk v23 hg bow s%d' % idx
            prof_s = _add_curved_hg_bow_section(
                sk_s, g_p0, g_u, g_n, s_cur,
                u_bow0, u_in_top, z_sh_in, z_out_top,
                g_leaf_t, z_tip_c,
                u_mid_base - 0.80 * cup_du,
                u_tip_base - 1.00 * cup_du,
            )
            lin_hg.loftSections.add(prof_s)
            hg_sketches.append(sk_s)

        f_hg_loft = lofts_hg.add(lin_hg)
        f_hg_loft.name = 'hg v23 2axis curved loft'
        bhg = f_hg_loft.bodies.item(0)
        bhg.name = 'Hand Guard'
        for sk_s in hg_sketches:
            sk_s.isLightBulbOn = False

        # Width flare cut: keeps top mount at 12.60 mm (s = -6.00..+6.60) and flares to 24.60 mm (s = +18.60) toward bottom
        u_taper0 = 20.00
        s_top_up = s_bed + g_w_top           # +6.60
        s_top_lo = s_bed + g_w_bot           # +18.60
        z_fl_hi = 54.00
        z_fl_lo = -17.00
        pl_hg_taper = _vertical_tilted_plane(chg, g_p0, g_n, g_u, u_taper0, 'pl v23 hg width taper')
        sk_tap = chg.sketches.add(pl_hg_taper)
        sk_tap.name = 'sk v23 hg width flare cut'
        add_poly(sk_tap, [
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_up,        z_out_top + 4.00),
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_up,        z_fl_hi),
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_lo,        z_fl_lo),
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_lo + 4.00, z_fl_lo),
            _uz_pt(g_p0, g_u, g_n, u_taper0, s_top_lo + 4.00, z_out_top + 4.00),
        ])
        extrude(chg, profile_by_area(sk_tap), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '55.00 mm', (g_u[0], g_u[1], 0.0), participants=[bhg],
                name='hg v23 width flare cut')
        sk_tap.isLightBulbOn = False

        # Smooth 20 mm transition fillet at the Z = 54 mm (s = +6.60) flare knee
        hg_flare_creases = []
        for e in bhg.edges:
            pm = e.pointOnEdge
            sm = (pm.x / MM - g_p0[0]) * g_n[0] + (pm.y / MM - g_p0[1]) * g_n[1]
            zm = pm.z / MM
            p1, p2 = e.startVertex.geometry, e.endVertex.geometry
            if abs(p1.z / MM - p2.z / MM) < 0.08 and sm > 6.0 and (
                (abs(zm - z_fl_hi) < 0.20 and abs(sm - s_top_up) < 0.25)
                or (abs(zm - z_fl_lo) < 0.20 and abs(sm - s_top_lo) < 0.25)
            ):
                hg_flare_creases.append(e)
        _add_fillet(chg, hg_flare_creases, '20.0 mm', 'hg v23 flare transition fillet')

        # Unchanged top split-fork cantilever snap tenon + flex relief slot (mates existing Front Shell!)
        for ptag, sz in [('hi', 1.0), ('lo', -1.0)]:
            sk_pr = chg.sketches.add(pl_hg_bed)
            sk_pr.name = 'sk v23 hg top prong %s' % ptag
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
                    '10.00 mm', (g_n[0], g_n[1], 0.0), participants=[bhg],
                    name='hg v23 top prong %s' % ptag)
            sk_pr.isLightBulbOn = False

        sk_sl = chg.sketches.add(pl_hg_bed)
        sk_sl.name = 'sk v23 hg top flex relief'
        add_poly(sk_sl, [
            _uz_pt(g_p0, g_u, g_n, u_bow0 - 0.50, s_bed, g_zc_top - 2.10),
            _uz_pt(g_p0, g_u, g_n, u_bow0 + 2.20, s_bed, g_zc_top - 2.10),
            _uz_pt(g_p0, g_u, g_n, u_bow0 + 2.20, s_bed, g_zc_top + 2.10),
            _uz_pt(g_p0, g_u, g_n, u_bow0 - 0.50, s_bed, g_zc_top + 2.10),
        ])
        extrude(chg, profile_by_area(sk_sl), adsk.fusion.FeatureOperations.CutFeatureOperation,
                '13.50 mm', (g_n[0], g_n[1], 0.0), participants=[bhg],
                name='hg v23 top flex relief')
        sk_sl.isLightBulbOn = False

        # Comfort 0.80 mm chamfer on skyward (+s > +5.5 mm) upper/flared bow rims (leaving s = -6.00 mm bed crisp & flat!)
        hg_sky_edges = []
        for e in bhg.edges:
            p1, p2 = e.startVertex.geometry, e.endVertex.geometry
            pm = e.pointOnEdge
            u1 = (p1.x / MM - g_p0[0]) * g_u[0] + (p1.y / MM - g_p0[1]) * g_u[1]
            u2 = (p2.x / MM - g_p0[0]) * g_u[0] + (p2.y / MM - g_p0[1]) * g_u[1]
            s1 = (p1.x / MM - g_p0[0]) * g_n[0] + (p1.y / MM - g_p0[1]) * g_n[1]
            s2 = (p2.x / MM - g_p0[0]) * g_n[0] + (p2.y / MM - g_p0[1]) * g_n[1]
            sm = (pm.x / MM - g_p0[0]) * g_n[0] + (pm.y / MM - g_p0[1]) * g_n[1]
            zm = pm.z / MM
            is_tangent_rib = (abs(s1 - s2) < 0.08 and abs(p1.z / MM - p2.z / MM) < 0.08 and -19.0 < zm < 58.0)
            is_cross_s_edge = abs(s1 - s2) > 3.0 and abs(u1 - u2) < 8.0 and zm < -19.0
            if u1 > 27.0 and u2 > 27.0 and s1 > 5.5 and s2 > 5.5 and sm > 5.5 and not is_tangent_rib and not is_cross_s_edge:
                hg_sky_edges.append(e)
        _add_chamfer(chg, hg_sky_edges, '0.80 mm', 'hg v23 skyward bow comfort chamfer')

        design.activateRootComponent()

    group_since(start, '30 v23 free glide plungers m5btn')
    for occ in root.occurrences:
        for b in occ.component.bRepBodies:
            log(occ.name, '/', b.name, 'vol=', round(b.volume * 1000.0, 2), 'bbox=', bbox_mm(b))
    finish()
