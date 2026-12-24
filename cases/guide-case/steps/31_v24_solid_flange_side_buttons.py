# Step 31 (v24 — Solid-Flange PETG-Hardened Side Power & Side Program Buttons):
#   Fixes the IMG_3907.HEIC PETG overhang-curl failure on Side Power Button & Side Program Button
#   in a single named timeline group `31 v24 solid flange side buttons` (Supports: None, zero shell
#   reprint needed — 100% drop-in compatible with already-printed v20-v23 Front Shell!):
#     - Removes the fragile 0.95 mm-deep `side snap flex groove` cuts that sliced through the 45-deg
#       flange flare and spawned razor-thin 0.70 mm curling PETG walls on the overhang.
#     - Slims solid rounded flange width from 8.80 -> 8.64 mm (0.14 mm/side crisp snap-past over
#       Front Shell's 8.36 mm snap ribs while staying +0.67 mm/side wider than the 7.30 mm bore).
#     - Preserves exact v20-v23 shaft length (|X| = 19.25 mm), 45-deg flare (15.35 -> 14.25 mm),
#       flange inner face (14.10 mm), and trimmed actuator nose (|X| = 12.75 mm).
#
# Way back to v23: suppress timeline group `31 v24 solid flange side buttons`, or open
# guide-case/versions/case_v23_glide_plungers_m5btn_curved_guard.f3d.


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


def _add_chamfer(component, edges, dist_expr, name):
    if not edges:
        return None
    ec = adsk.core.ObjectCollection.create()
    for e in edges:
        ec.add(e)
    cf = component.features.chamferFeatures
    ci = cf.createInput2()
    ci.chamferEdgeSets.addEqualDistanceChamferEdgeSet(ec, vi(dist_expr), False)
    f = cf.add(ci)
    f.name = name
    return f


def _remove_bodies(comp):
    rem = comp.features.removeFeatures
    for b in list(comp.bRepBodies):
        rem.add(b)


def run(_context: str):
    need_write('v24 solid-flange PETG-hardened Side Power & Side Program Buttons')

    tl = timeline()
    for i in range(tl.count - 1, -1, -1):
        it = tl.item(i)
        if it.isGroup and it.name == '31 v24 solid flange side buttons':
            it.deleteMe(True)
            log('deleted previous 31 v24 solid flange side buttons group')

    start = timeline().count

    with StepGuard('31 v24 solid flange side buttons'):
        z_pwr = 8.50
        z_prog = 24.00
        x_tip_abs = 19.25

        # Solid unbroken 45-deg flange: fl_wy = 8.64 mm (was 8.80 mm w/ fragile 0.95 mm flex grooves)
        side_specs = [
            ('Side Power Button',   -1.0, -8.80, z_pwr,  6.60,  8.40, 1.10, 8.64, 10.60, 1.50, -9.25, 2.30, 3.10),
            ('Side Program Button',  1.0, -8.40, z_prog, 6.60, 11.40, 1.30, 8.64, 13.60, 1.70, -8.65, 3.50, 6.80),
        ]

        for (cname, sx, y_col, z_col, sh_wy, sh_hz, sh_r,
             fl_wy, fl_hz, fl_r, nose_y, nose_wy, nose_hz) in side_specs:
            cs = body(cname, cname).parentComponent
            _remove_bodies(cs)

            x_tip_s = sx * x_tip_abs             # ±19.25
            x_sh_in = sx * 15.35                 # 3.90 mm guided shaft
            x_fl_mid = sx * 14.25                # 1.10 mm 45-deg flange flare
            x_fl_in = sx * 14.10                 # 1.34 mm outside |X| = 12.76 mm snap rib -> 1.25 mm free stroke!
            x_nose_in = sx * 12.75               # 1.35 mm proud of flange, +0.75 mm zero-preload air gap!

            pl_st = offset_plane(cs, cs.yZConstructionPlane, '%f mm' % x_tip_s, name='pl v24 side tip')
            sk_st = cs.sketches.add(pl_st)
            sk_st.name = 'sk v24 side shaft'
            _add_rounded_rect_yz(sk_st, x_tip_s, y_col, z_col, sh_wy, sh_hz, sh_r)
            bs = extrude(cs, profile_by_area(sk_st), adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                         '%f mm' % abs(x_tip_s - x_sh_in), (-sx, 0, 0), name='v24 side shaft').bodies.item(0)
            bs.name = cname
            sk_st.isLightBulbOn = False

            pl_f0 = offset_plane(cs, cs.yZConstructionPlane, '%f mm' % x_sh_in, name='pl v24 side flare0')
            sk_f0 = cs.sketches.add(pl_f0)
            sk_f0.name = 'sk v24 side flare0'
            p_f0 = _add_rounded_rect_yz(sk_f0, x_sh_in, y_col, z_col, sh_wy, sh_hz, sh_r)

            pl_f1 = offset_plane(cs, cs.yZConstructionPlane, '%f mm' % x_fl_mid, name='pl v24 side flare1')
            sk_f1 = cs.sketches.add(pl_f1)
            sk_f1.name = 'sk v24 side flare1'
            p_f1 = _add_rounded_rect_yz(sk_f1, x_fl_mid, y_col, z_col, fl_wy, fl_hz, fl_r)

            lin_s = cs.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
            lin_s.isSolid = True
            lin_s.loftSections.add(p_f0)
            lin_s.loftSections.add(p_f1)
            lin_s.participantBodies = [bs]
            cs.features.loftFeatures.add(lin_s).name = 'v24 side 45deg solid flare'
            sk_f0.isLightBulbOn = False
            sk_f1.isLightBulbOn = False

            sk_fr = cs.sketches.add(pl_f1)
            sk_fr.name = 'sk v24 side flange rim'
            _add_rounded_rect_yz(sk_fr, x_fl_mid, y_col, z_col, fl_wy, fl_hz, fl_r)
            extrude(cs, profile_by_area(sk_fr), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(x_fl_mid - x_fl_in), (-sx, 0, 0), participants=[bs],
                    name='v24 side flange rim')
            sk_fr.isLightBulbOn = False

            pl_ns = offset_plane(cs, cs.yZConstructionPlane, '%f mm' % x_fl_in, name='pl v24 side nose')
            sk_ns = cs.sketches.add(pl_ns)
            sk_ns.name = 'sk v24 side nose'
            _add_rounded_rect_yz(sk_ns, x_fl_in, nose_y, z_col, nose_wy, nose_hz, 0.55)
            extrude(cs, profile_by_area(sk_ns), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(x_fl_in - x_nose_in), (-sx, 0, 0), participants=[bs],
                    name='v24 side actuator nose')
            sk_ns.isLightBulbOn = False

            nose_tip_edges = [
                e for e in bs.edges
                if abs(e.startVertex.geometry.x / MM - x_nose_in) < 0.05
                and abs(e.endVertex.geometry.x / MM - x_nose_in) < 0.05
            ]
            _add_chamfer(cs, nose_tip_edges, '0.25 mm', '%s nose chamfer' % cname)

        design.activateRootComponent()

    group_since(start, '31 v24 solid flange side buttons')
    for cname in ('Side Power Button', 'Side Program Button'):
        b = body(cname, cname)
        log(cname, 'vol=', round(b.volume * 1000.0, 2), 'bbox=', bbox_mm(b))
    finish()
