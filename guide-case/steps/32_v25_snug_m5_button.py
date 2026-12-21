# Step 32 (v25 — Snug 6-Sided Tunnel-Matched & Full-Flange Front M5 Buttons):
#   Fixes IMG_3911.MOV looseness/rattle on the regular guide-case Front M5 Button WITHOUT
#   reprinting the orange Front Shell (100% drop-in compatible with v20-v24 shells!):
#     1. Reshapes the button shaft from a loose 11.8 x 7.0 mm rectangle to a snug 6-sided
#        chamfered-top profile matching Front Shell's exact octagonal M5 tunnel (±6.20 mm X inside
#        ±6.50, -3.80 mm bottom inside -4.10, and 45-deg pitched roof (±6.20, +3.30)->(±4.15, +5.35)
#        inside (±6.50, +3.60)->(±4.30, +5.80)) -> fills the huge top gap and kills side/vertical wiggle!
#     2. Restores full-size snug 45-deg seating flange (±9.28 x -6.90..+6.90 mm, Y = -20.90..-17.50)
#        matching Front Shell's -21.20..-17.80 45-deg cone seat (eliminates v23's 2.1 mm vertical
#        shrinkage & axial in-and-out rattle!).
#     3. PETG-hardened 100% solid unbroken flange rim (Y = -17.50..-16.90, ZERO flex grooves,
#        0.12 mm/side crisp snap-past over Front Shell's ±9.16 mm snap cheeks; max overhang 42.4 deg!).
#
# Way back to v24: suppress timeline group `32 v25 snug m5 button`, or open
# guide-case/versions/case_v24_solid_side_buttons.f3d.


def _rect_xz(x0, x1, z0, z1, y=0.0):
    return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]


def _add_chamfered_top_hex_xz(sketch, xc, y_mm, hx, z_bot, z_sh, hx_top, z_top):
    """6-sided flat-bottom, 45-deg-chamfered-top profile in XZ matching Front Shell's M5 tunnel."""
    add_poly(sketch, [
        (xc - hx,     y_mm, z_bot),
        (xc + hx,     y_mm, z_bot),
        (xc + hx,     y_mm, z_sh),
        (xc + hx_top, y_mm, z_top),
        (xc - hx_top, y_mm, z_top),
        (xc - hx,     y_mm, z_sh),
    ])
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
    need_write('v25 snug 6-sided tunnel-matched Front M5 Buttons')

    tl = timeline()
    for i in range(tl.count - 1, -1, -1):
        it = tl.item(i)
        if it.isGroup and it.name == '32 v25 snug m5 button':
            it.deleteMe(True)
            log('deleted previous 32 v25 snug m5 button group')

    start = timeline().count

    with StepGuard('32 v25 snug m5 button'):
        z_m5_btn = 10.50

        # Snug 6-sided shaft (0.30 mm sides/bottom, matched 45-deg pitched roof clearing Front Shell's
        # -21.20..-17.80 45-deg seat cone by >= 0.20 mm everywhere!)
        sh_hx = 6.20
        sh_z0 = z_m5_btn - 3.80              # 6.70 (vs 6.40 shell floor)
        sh_zs = z_m5_btn + 2.65              # 13.15 (matches 45-deg upper shoulder)
        sh_ht = 4.15                         # 45-deg roof width (vs 4.30 shell roof)
        sh_z1 = z_m5_btn + 4.70              # 15.20 (+1.20 mm taller than v23; strictly inside cone at Y=-20.40!)

        # Matching full-size 6-sided 45-deg seating flange (0.50 mm crisp axial seat vs shell cone!)
        fl_hx = 9.28                         # 0.12 mm/side crisp snap-past over ±9.16 mm snap cheeks!
        fl_z0 = z_m5_btn - 6.90              # 3.60 (0.60 mm clear of 3.00 pocket floor)
        fl_zs = z_m5_btn + 4.85              # 15.35 (matches 45-deg top chamfer)
        fl_ht = 7.23                         # 9.28 - 2.05 = 7.23 -> 1-to-1 <= 44.8-deg loft!
        fl_z1 = z_m5_btn + 6.90              # 17.40 (0.60 mm clear of 18.00 pocket top)

        m5_y_sh_in = -20.40                  # Strictly inside Front Shell's ±4.90 mm cone at Y=-20.40!
        m5_y_fl_mid = -17.30                 # 3.10 mm flare -> max 45.0 deg overhang!
        m5_y_fl_in = -16.80                  # 0.50 mm solid unbroken rim (zero flex grooves!)
        m5_y_nose_in = -15.80                # +0.70 mm air gap to StickS3 switch

        m5_hat_specs = [
            ('Front M5 Button Flush',       0.0, -38.10, 0.45),
            ('Front M5 Button Protruding', -42.0, -43.50, 0.70),
        ]

        for cname, xc, y_m5_tip, d_cham in m5_hat_specs:
            cm = body(cname, cname).parentComponent
            _remove_bodies(cm)

            pl_mt = offset_y_plane(cm, '%f mm' % y_m5_tip, name='pl v25 m5 tip')
            sk_mt = cm.sketches.add(pl_mt)
            sk_mt.name = 'sk v25 m5 shaft'
            prof_mt = _add_chamfered_top_hex_xz(sk_mt, xc, y_m5_tip, sh_hx, sh_z0, sh_zs, sh_ht, sh_z1)
            bm = extrude(cm, prof_mt, adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
                         '%f mm' % abs(m5_y_sh_in - y_m5_tip), (0, 1, 0), name='v25 m5 shaft').bodies.item(0)
            bm.name = cname
            sk_mt.isLightBulbOn = False

            pl_mf0 = offset_y_plane(cm, '%f mm' % m5_y_sh_in, name='pl v25 m5 flare0')
            sk_mf0 = cm.sketches.add(pl_mf0)
            sk_mf0.name = 'sk v25 m5 flare0'
            prof_mf0 = _add_chamfered_top_hex_xz(sk_mf0, xc, m5_y_sh_in, sh_hx, sh_z0, sh_zs, sh_ht, sh_z1)

            pl_mf1 = offset_y_plane(cm, '%f mm' % m5_y_fl_mid, name='pl v25 m5 flare1')
            sk_mf1 = cm.sketches.add(pl_mf1)
            sk_mf1.name = 'sk v25 m5 flare1'
            prof_mf1 = _add_chamfered_top_hex_xz(sk_mf1, xc, m5_y_fl_mid, fl_hx, fl_z0, fl_zs, fl_ht, fl_z1)

            lin_m = cm.features.loftFeatures.createInput(adsk.fusion.FeatureOperations.JoinFeatureOperation)
            lin_m.isSolid = True
            lin_m.loftSections.add(prof_mf0)
            lin_m.loftSections.add(prof_mf1)
            lin_m.participantBodies = [bm]
            cm.features.loftFeatures.add(lin_m).name = 'v25 m5 42deg matched flare'
            sk_mf0.isLightBulbOn = False
            sk_mf1.isLightBulbOn = False

            sk_mfr = cm.sketches.add(pl_mf1)
            sk_mfr.name = 'sk v25 m5 flange rim'
            prof_mfr = _add_chamfered_top_hex_xz(sk_mfr, xc, m5_y_fl_mid, fl_hx, fl_z0, fl_zs, fl_ht, fl_z1)
            extrude(cm, prof_mfr, adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(m5_y_fl_in - m5_y_fl_mid), (0, 1, 0), participants=[bm],
                    name='v25 m5 solid flange rim')
            sk_mfr.isLightBulbOn = False

            pl_mn = offset_y_plane(cm, '%f mm' % m5_y_fl_in, name='pl v25 m5 nose')
            sk_mn = cm.sketches.add(pl_mn)
            sk_mn.name = 'sk v25 m5 actuator nose'
            add_poly(sk_mn, _rect_xz(xc - 4.80, xc + 4.80,
                                     z_m5_btn - 1.25, z_m5_btn + 1.25, m5_y_fl_in))
            extrude(cm, profile_by_area(sk_mn), adsk.fusion.FeatureOperations.JoinFeatureOperation,
                    '%f mm' % abs(m5_y_nose_in - m5_y_fl_in), (0, 1, 0), participants=[bm],
                    name='v25 m5 actuator nose')
            sk_mn.isLightBulbOn = False

            # Soften outer thumb-facing tip edges & inner nose edges (Supports: None, tip prints flat on Z = 0!)
            m5_tip_edges = [
                e for e in bm.edges
                if abs(e.boundingBox.minPoint.y / MM - y_m5_tip) < 0.05
                and abs(e.boundingBox.maxPoint.y / MM - y_m5_tip) < 0.05
            ]
            _add_chamfer(cm, m5_tip_edges, '%f mm' % d_cham, '%s tip bed chamfer' % cname)

            m5_nose_edges = [
                e for e in bm.edges
                if abs(e.boundingBox.minPoint.y / MM - m5_y_nose_in) < 0.05
                and abs(e.boundingBox.maxPoint.y / MM - m5_y_nose_in) < 0.05
            ]
            _add_chamfer(cm, m5_nose_edges, '0.30 mm', '%s nose chamfer' % cname)

        design.activateRootComponent()

    group_since(start, '32 v25 snug m5 button')
    for cname in ('Front M5 Button Flush', 'Front M5 Button Protruding'):
        b = body(cname, cname)
        log(cname, 'vol=', round(b.volume * 1000.0, 2), 'bbox=', bbox_mm(b))
    finish()
