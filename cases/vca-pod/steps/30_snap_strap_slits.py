# Step 30: add two zero-support +Y / -Y Velcro/elastic strap slits to VCA Snap Cap.
#   Matches the small round pods' (v15-v17) strap capacity (20-26 mm woven Velcro/elastic straps):
#   - Two top-flush U-shaped strap bridges at Z = 14.80..17.20 mm (2.40 mm Z-height, flat on Z = Z_TOP so the
#     upside-down print keeps 0 deg overhangs and Supports: None).
#   - Slit opening: 28.60 mm wide in X (+-14.30 mm) x 3.20 mm gap in Y (|Y| = 24.10..27.30 mm across the flat end
#     wall, widening along SC_BODY's R8.85 corners to 4.18 mm at the ends), with R1.00 mm inner corners.
#   - Keeper bar: 2.80 mm wide in Y (|Y| = 27.30..30.10 mm) x 2.40 mm tall in Z, outer bridge width 38.20 mm
#     (flush with SC_BODY's +-19.10 mm side walls, R3.60 mm outer corners).
#   - Anchored strictly to the solid +-X corner shoulders (|X| = 14.30..19.10 mm, 0.60 mm outside the +-13.70 mm
#     unit pocket and 8.50 mm outside the +-5.80 mm squeeze-arm U-cuts), leaving Z = 6.50..14.80 mm (8.30 mm)
#     open above VCA Snap Base's latch posts so fingers can pinch both +-Y squeeze arms freely.
#   - Chafe-free 0.60 mm top chamfer (matching top_chamfer) and 0.45 mm underside comfort chamfer (inward top
#     bevel when printed upside down: 0 deg overhang).

STRAP_SLIT_HX = 14.3       # 28.6 mm slit width along X (+2.6 mm over a 26 mm strap; 0.6 mm outside POCKET_W/2 = 13.7)
STRAP_SLIT_GAP = 3.2       # 3.2 mm slit thickness along Y (same as small pods v15)
STRAP_BAR_W = 2.8          # 2.8 mm keeper bar width along Y (same as small pods v15)
STRAP_BAR_H = 2.4          # 2.4 mm keeper bar Z-height (Z 14.8..17.2, same as small pods v15)
STRAP_OUT_HX = 19.1        # 38.2 mm outer bridge width, flush with SC_BODY[0]/2
STRAP_ANCHOR_Y0 = 14.5     # overlaps 0.75 mm onto SC_BODY's straight +-19.1 side walls (corner tangent is |Y| 15.25)
STRAP_OUT_R = 3.6          # outer vertical corner radius
STRAP_IN_R = 1.0           # inner slit vertical corner radius
STRAP_Z0 = Z_TOP - STRAP_BAR_H   # 14.80 mm


def _add_strap_bridge_profile(sketch, px, py, sy, z):
    """Closed U-shaped strap bridge profile on +Y (sy=+1) or -Y (sy=-1) at height z."""
    Y = lambda v: py + sy * v
    x_out, x_in = STRAP_OUT_HX, STRAP_SLIT_HX
    y0 = STRAP_ANCHOR_Y0
    y_slit = 24.1 + STRAP_SLIT_GAP     # 27.3
    y_out = y_slit + STRAP_BAR_W       # 30.1
    ro, ri = STRAP_OUT_R, STRAP_IN_R
    do = ro * (1.0 - math.sqrt(0.5))
    di = ri * (1.0 - math.sqrt(0.5))

    pts = sketch.sketchPoints
    p1 = pts.add(sk_pt(sketch, (px - x_out,      Y(y0),          z)))
    p2 = pts.add(sk_pt(sketch, (px - x_out,      Y(y_out - ro),  z)))
    p3 = pts.add(sk_pt(sketch, (px - x_out + ro, Y(y_out),       z)))
    p4 = pts.add(sk_pt(sketch, (px + x_out - ro, Y(y_out),       z)))
    p5 = pts.add(sk_pt(sketch, (px + x_out,      Y(y_out - ro),  z)))
    p6 = pts.add(sk_pt(sketch, (px + x_out,      Y(y0),          z)))
    p7 = pts.add(sk_pt(sketch, (px + x_in,       Y(y0),          z)))
    p8 = pts.add(sk_pt(sketch, (px + x_in,       Y(y_slit - ri), z)))
    p9 = pts.add(sk_pt(sketch, (px + x_in - ri,  Y(y_slit),      z)))
    p10 = pts.add(sk_pt(sketch, (px - x_in + ri, Y(y_slit),      z)))
    p11 = pts.add(sk_pt(sketch, (px - x_in,      Y(y_slit - ri), z)))
    p12 = pts.add(sk_pt(sketch, (px - x_in,      Y(y0),          z)))

    lines = sketch.sketchCurves.sketchLines
    arcs = sketch.sketchCurves.sketchArcs
    lines.addByTwoPoints(p1, p2)
    arcs.addByThreePoints(p2, sk_pt(sketch, (px - x_out + do, Y(y_out - do), z)), p3)
    lines.addByTwoPoints(p3, p4)
    arcs.addByThreePoints(p4, sk_pt(sketch, (px + x_out - do, Y(y_out - do), z)), p5)
    lines.addByTwoPoints(p5, p6)
    lines.addByTwoPoints(p6, p7)
    lines.addByTwoPoints(p7, p8)
    arcs.addByThreePoints(p8, sk_pt(sketch, (px + x_in - di, Y(y_slit - di), z)), p9)
    lines.addByTwoPoints(p9, p10)
    arcs.addByThreePoints(p10, sk_pt(sketch, (px - x_in + di, Y(y_slit - di), z)), p11)
    lines.addByTwoPoints(p11, p12)
    lines.addByTwoPoints(p12, p1)
    return profile_by_area(sketch)


def _is_horiz_vert_edge(e):
    """True when edge e joins a horizontal face (|nz| > 0.98) to a vertical face (|nz| < 0.05)."""
    if e.faces.count != 2:
        return False
    nzs = []
    for i in range(2):
        f = e.faces.item(i)
        ok, n = f.evaluator.getNormalAtPoint(e.pointOnEdge)
        if not ok:
            return False
        nzs.append(abs(n.z))
    nzs.sort()
    return nzs[0] < 0.05 and nzs[1] > 0.98


def add_snap_strap_slits(c, b, px, py, tag='snap cap'):
    pl_s = zplane(c, STRAP_Z0, 'pl %s strap bot' % tag)
    for sy, lab in ((1.0, 'posY'), (-1.0, 'negY')):
        sk = c.sketches.add(pl_s)
        sk.name = 'sk %s strap bridge %s' % (tag, lab)
        prof = _add_strap_bridge_profile(sk, px, py, sy, STRAP_Z0)
        extrude(c, prof, JOIN, '%f mm' % STRAP_BAR_H, (0, 0, 1), participants=[b],
                name='%s strap bridge %s' % (tag, lab))
        sk.isLightBulbOn = False

    # 0.60 mm top rim & slit-entry chamfer at Z = Z_TOP (matches existing top_chamfer, skips already-chamfered edges)
    top_new = edges_where(
        b,
        lambda e, lo, hi: at_z(lo, hi, Z_TOP)
        and min(abs(lo[1] - py), abs(hi[1] - py)) > STRAP_ANCHOR_Y0 - 0.05
        and e.length / MM > 1.2
        and _is_horiz_vert_edge(e)
    )
    _add_chamfer(c, top_new, '0.6 mm', '%s strap top chamfer' % tag)

    # 0.45 mm underside comfort chamfer at Z = STRAP_Z0 (0 deg overhang upside-down; softens strap & finger edges)
    bot_new = edges_where(
        b,
        lambda e, lo, hi: at_z(lo, hi, STRAP_Z0)
        and min(abs(lo[1] - py), abs(hi[1] - py)) > STRAP_ANCHOR_Y0 + 0.05
        and e.length / MM > 1.2
        and _is_horiz_vert_edge(e)
    )
    _add_chamfer(c, bot_new, '0.45 mm', '%s strap bottom chamfer' % tag)


def run(_context: str):
    need_write('Adding strap slits to VCA Snap Cap')
    c = comp('VCA Snap Cap')
    b = body('VCA Snap Cap', 'VCA Snap Cap')
    v_before = volume_mm3(b)
    bb_before = bbox_mm(b)
    start = timeline().count
    with StepGuard('VCA snap strap slits'):
        px, py = VARIANT_ORIGIN['snap']
        add_snap_strap_slits(c, b, px, py)
        design.activateRootComponent()
        log('VCA Snap Cap before: %.2f mm3, bbox %s' % (v_before, bb_before))
        log('VCA Snap Cap after:  %.2f mm3, bbox %s, faces %d' % (volume_mm3(b), bbox_mm(b), b.faces.count))
    group_since(start, 'VCA snap strap slits')
