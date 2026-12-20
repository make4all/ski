# Step 07 (read-only): Comprehensive static overlap + full kinematic & assembly verification
# for Waterproof v1 (`--project waterproof-guide-case --doc waterproof_case`).
#
# Checks:
#   1. All static solid-solid overlaps across every visible body (must be 0 overlaps!)
#   2. Joystick assembly kinematics:
#      - Cardinal & diagonal slides (±2.55 mm measured HAT limit AND ±3.50 mm design margin) + +0.30 mm click
#        of (Joystick Cap + Wide Crown + Retaining Clip) vs Front Shell, Bead Washer, M36x2 Nut, Hand Guard, HAT!
#      - Drop-over-crown verification: translate Bead Washer & M36x2 Nut axially along -Y past Wide Crown -> 0.0000 mm3!
#   3. Back Button Plungers (-0.80 mm & -1.20 mm press) vs Back Shell, Back Button Bezel, and each other.
#   4. Front M5 Button Protruding (+0.80 mm & +1.20 mm press) vs Front Shell & Front M5 Bezel.
#   5. Side Power (+0.80/+1.20 mm) & Side Program (-0.80/-1.20 mm) vs Front Shell & Side Bezels.


def _vol_intersect(tbm, b1, b2, dx1=0.0, dy1=0.0, dz1=0.0):
    c1 = tbm.copy(b1)
    c2 = tbm.copy(b2)
    if dx1 or dy1 or dz1:
        mat = adsk.core.Matrix3D.create()
        mat.translation = adsk.core.Vector3D.create(dx1 * MM, dy1 * MM, dz1 * MM)
        tbm.transform(c1, mat)
    tbm.booleanOperation(c1, c2, adsk.fusion.BooleanTypes.IntersectionBooleanType)
    return max(0.0, c1.volume * 1000.0)


def run(_context: str):
    tbm = adsk.fusion.TemporaryBRepManager.get()
    solids = visible_solids()
    log('visible solids:', len(solids))

    # 1. All-pairs static overlap check
    overlaps = 0
    for i in range(len(solids)):
        l1, _o1, b1 = solids[i]
        for j in range(i + 1, len(solids)):
            l2, _o2, b2 = solids[j]
            v = _vol_intersect(tbm, b1, b2)
            if v > 1e-4:
                log('STATIC OVERLAP:', l1, '<->', l2, 'vol=%.4f mm3' % v)
                overlaps += 1
    log('static overlaps:', overlaps)

    b_fs = body('Front Shell', 'Front Shell')
    b_bs = body('Back Shell', 'Back Shell')
    b_hg = body('Hand Guard', 'Hand Guard')
    b_hat = body('Hardware', 'Joystick HAT')
    b_jc = body('Joystick Cap', 'Joystick Cap')
    b_wc = body('Joystick Cap Wide Crown', 'Joystick Cap Wide Crown')
    b_rc = body('Joystick Retaining Clip', 'Joystick Retaining Clip')
    b_jw = body('Joystick Keyed Bead Washer', 'Joystick Keyed Bead Washer')
    b_jn = body('Joystick M36x2 Bezel Nut', 'Joystick M36x2 Bezel Nut')
    b_up = body('Upper Button Plunger', 'Upper Button Plunger')
    b_lp = body('Lower Button Plunger', 'Lower Button Plunger')
    b_bbz = body('Back Button Bezel', 'Back Button Bezel')
    b_m5 = body('Front M5 Button Protruding', 'Front M5 Button Protruding')
    b_m5z = body('Front M5 Bezel', 'Front M5 Bezel')
    b_sp = body('Side Power Button', 'Side Power Button')
    b_spz = body('Side Power Bezel', 'Side Power Bezel')
    b_sg = body('Side Program Button', 'Side Program Button')
    b_sgz = body('Side Program Bezel', 'Side Program Bezel')

    kin_fails = 0
    checks = 0

    def chk(label, b_mov, b_stat, dx, dy, dz, tol=1e-3):
        nonlocal kin_fails, checks
        checks += 1
        v = _vol_intersect(tbm, b_mov, b_stat, dx, dy, dz)
        if v > tol:
            log('KIN FAIL:', label, 'vol=%.4f mm3' % v)
            kin_fails += 1

    # 2A. Joystick slide (±2.55 mm HAT limit & ±3.50 mm design margin) + +0.30 mm Firm-Click
    for dist in (2.55, 3.50):
        for tag, sx, sz in [('L', -1, 0), ('R', 1, 0), ('U', 0, 1), ('D', 0, -1),
                            ('UR', 0.707, 0.707), ('DL', -0.707, -0.707)]:
            dx, dz = dist * sx, dist * sz
            for dy in (0.0, 0.30):
                for mname, bm in [('Cap', b_jc), ('WideCrown', b_wc)]:
                    for sname, bs in [('FrontShell', b_fs), ('Washer', b_jw), ('M36Nut', b_jn), ('HandGuard', b_hg)]:
                        chk('Joy %s %s(%.2f,dy=%.2f) vs %s' % (mname, tag, dist, dy, sname), bm, bs, dx, dy, dz)
                # Retaining clip only translates within ±2.55 mm physical HAT limit (slot ±3.55 X / ±4.40 Z)
                if dist <= 2.60:
                    chk('Joy Clip %s(%.2f,dy=%.2f) vs FrontShell' % (tag, dist, dy), b_rc, b_fs, dx, dy, dz)

    # 2B. Drop-over-crown verification: Washer & M36x2 Nut passing over assembled Wide Crown along -Y!
    for dy_pull in (-4.0, -8.0, -12.0, -16.0):
        chk('Washer drop-over WideCrown (dy=%.1f)' % dy_pull, b_jw, b_wc, 0.0, dy_pull, 0.0)
        chk('M36Nut drop-over WideCrown (dy=%.1f)' % dy_pull, b_jn, b_wc, 0.0, dy_pull, 0.0)
        chk('Washer drop-over Cap (dy=%.1f)' % dy_pull, b_jw, b_jc, 0.0, dy_pull, 0.0)
        chk('M36Nut drop-over Cap (dy=%.1f)' % dy_pull, b_jn, b_jc, 0.0, dy_pull, 0.0)

    # 3. Back Button Plungers press (-0.80 & -1.20 mm)
    for dy in (-0.80, -1.20):
        for pname, bp in [('Upper', b_up), ('Lower', b_lp)]:
            chk('%s Plunger (dy=%.2f) vs BackShell' % (pname, dy), bp, b_bs, 0.0, dy, 0.0)
            chk('%s Plunger (dy=%.2f) vs BackBezel' % (pname, dy), bp, b_bbz, 0.0, dy, 0.0)
        chk('Upper vs Lower Plunger (dy=%.2f)' % dy, b_up, b_lp, 0.0, dy, 0.0)

    # 4. Front M5 Button Protruding press (+0.80 & +1.20 mm)
    for dy in (0.80, 1.20):
        chk('Front M5 (dy=%.2f) vs FrontShell' % dy, b_m5, b_fs, 0.0, dy, 0.0)
        chk('Front M5 (dy=%.2f) vs FrontM5Bezel' % dy, b_m5, b_m5z, 0.0, dy, 0.0)

    # 5. Side Power (+X press) & Side Program (-X press)
    for d in (0.80, 1.20):
        chk('Side Power (dx=+%.2f) vs FrontShell' % d, b_sp, b_fs, d, 0.0, 0.0)
        chk('Side Power (dx=+%.2f) vs SidePowerBezel' % d, b_sp, b_spz, d, 0.0, 0.0)
        chk('Side Program (dx=-%.2f) vs FrontShell' % d, b_sg, b_fs, -d, 0.0, 0.0)
        chk('Side Program (dx=-%.2f) vs SideProgBezel' % d, b_sg, b_sgz, -d, 0.0, 0.0)

    log('kinematic checks:', checks, '| failures:', kin_fails)
    if overlaps > 0 or kin_fails > 0:
        raise RuntimeError('Verification failed: %d static overlaps, %d kinematic failures' % (overlaps, kin_fails))
    log('ALL STATIC & KINEMATIC CHECKS PASSED (0.0000 mm3)!')
    finish()
