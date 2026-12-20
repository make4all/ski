# Step 08 (read-only): Export all 18 printable Waterproof v1 PETG bodies to waterproof-guide-case/stl_case/
# pre-oriented flat on the build plate (min_z = 0, centered in X/Y, Supports: None on EVERY part!).

import struct

_G_CA = math.cos(math.radians(25.0))
_G_SA = math.sin(math.radians(25.0))


def _rot_identity(v):
    return v


def _rot_flip_z(v):
    """180 deg around X -> flips -Z face skyward (for USB-C Clamp Plate: outer flat face Z=-65.62 down, bead +Z!)."""
    return (v[0], -v[1], -v[2])


def _rot_hand_guard_flat(v):
    return (
        v[0] * _G_CA - v[1] * _G_SA,
        -v[2],
        v[0] * _G_SA + v[1] * _G_CA,
    )


def _rot_x_plus90(v):
    """Maps -Y -> -Z (bed) and +Y -> +Z (skyward)."""
    return (v[0], -v[2], v[1])


def _rot_x_minus90(v):
    """Maps +Y -> -Z (bed) and -Y -> +Z (skyward)."""
    return (v[0], v[2], -v[1])


def _rot_neg_x_down(v):
    """Maps -X -> -Z (bed) and +X -> +Z (skyward)."""
    return (-v[2], v[1], v[0])


def _rot_pos_x_down(v):
    """Maps +X -> -Z (bed) and -X -> +Z (skyward)."""
    return (v[2], v[1], -v[0])


PRINTABLE = [
    # Shells (upright on Z = -63.00 mm flat base)
    ('Front Shell', 'Front Shell', 'wp_front_shell.stl', _rot_identity),
    ('Back Shell', 'Back Shell', 'wp_back_shell.stl', _rot_identity),
    # Existing compatible Hand Guard (laid flat on s = -6.00 side)
    ('Hand Guard', 'Hand Guard', 'wp_hand_guard.stl', _rot_hand_guard_flat),
    # Joystick seal & controls
    ('Joystick Keyed Bead Washer', 'Joystick Keyed Bead Washer', 'wp_joy_keyed_bead_washer.stl', _rot_x_plus90),     # flat back -Y down, bead +Z!
    ('Joystick M36x2 Bezel Nut', 'Joystick M36x2 Bezel Nut', 'wp_joy_m36_bezel_nut.stl', _rot_x_plus90),             # scalloped flange -Y down, threads +Z!
    ('Joystick Cap', 'Joystick Cap', 'wp_joystick_cap.stl', _rot_x_plus90),                                          # outer rim -Y down, socket +Z!
    ('Joystick Cap Wide Crown', 'Joystick Cap Wide Crown', 'wp_joystick_cap_wide_crown.stl', _rot_x_minus90),        # back face +Y down, 12 bumps +Z!
    ('Joystick Retaining Clip', 'Joystick Retaining Clip', 'wp_joystick_retaining_clip.stl', _rot_x_minus90),        # flat rear +Y down, shoulder seat +Z!
    # Back dual buttons & bezel
    ('Back Button Bezel', 'Back Button Bezel', 'wp_back_button_bezel.stl', _rot_x_minus90),                          # flat outer +Y down, bead +Z!
    ('Upper Button Plunger', 'Upper Button Plunger', 'wp_upper_button_plunger.stl', _rot_x_plus90),                  # inner flange -Y down, paddle +Z!
    ('Lower Button Plunger', 'Lower Button Plunger', 'wp_lower_button_plunger.stl', _rot_x_plus90),                  # inner flange -Y down, paddle +Z!
    # Front M5 protruding & low-profile buttons + bezel
    ('Front M5 Bezel', 'Front M5 Bezel', 'wp_front_m5_bezel.stl', _rot_x_plus90),                                    # flat outer -Y down, bead +Z!
    ('Front M5 Button Protruding', 'Front M5 Button Protruding', 'wp_front_m5_button_protruding.stl', _rot_x_plus90),# flat outer tip -Y down (+1.5 mm palm swell), nose +Z!
    ('Front M5 Button Low', 'Front M5 Button Low', 'wp_front_m5_button_low.stl', _rot_x_plus90),                     # flat outer tip -Y down (+0.7 mm palm swell), nose +Z!
    # Guarded side buttons & slim bezels
    ('Side Power Bezel', 'Side Power Bezel', 'wp_side_power_bezel.stl', _rot_neg_x_down),                            # flat outer -X down, bead +Z!
    ('Side Power Button', 'Side Power Button', 'wp_side_power_button.stl', _rot_neg_x_down),                         # flat outer tip -X down, nose +Z!
    ('Side Program Bezel', 'Side Program Bezel', 'wp_side_program_bezel.stl', _rot_pos_x_down),                      # flat outer +X down, bead +Z!
    ('Side Program Button', 'Side Program Button', 'wp_side_program_button.stl', _rot_pos_x_down),                   # flat outer tip +X down, nose +Z!
    # Bottom USB-C clamp & strain-relief plate
    ('USB-C Clamp Plate', 'USB-C Clamp Plate', 'wp_usbc_clamp_plate.stl', _rot_identity),                            # flat bottom Z=-65.62 down, bead +Z!
]


def _reorient_binary_stl(path, rot_fn):
    with open(path, 'rb') as f:
        header = f.read(80)
        count_bytes = f.read(4)
        count = struct.unpack('<I', count_bytes)[0]
        tris = []
        mins = [1e9, 1e9, 1e9]
        maxs = [-1e9, -1e9, -1e9]
        for _ in range(count):
            data = struct.unpack('<12fH', f.read(50))
            n = rot_fn(data[0:3])
            v1 = rot_fn(data[3:6])
            v2 = rot_fn(data[6:9])
            v3 = rot_fn(data[9:12])
            attr = data[12]
            for v in (v1, v2, v3):
                for i in range(3):
                    if v[i] < mins[i]:
                        mins[i] = v[i]
                    if v[i] > maxs[i]:
                        maxs[i] = v[i]
            tris.append((n, v1, v2, v3, attr))

    dx = -(mins[0] + maxs[0]) / 2.0
    dy = -(mins[1] + maxs[1]) / 2.0
    dz = -mins[2]
    with open(path, 'wb') as f:
        f.write(header)
        f.write(count_bytes)
        for n, v1, v2, v3, attr in tris:
            f.write(struct.pack(
                '<12fH',
                n[0], n[1], n[2],
                v1[0] + dx, v1[1] + dy, v1[2] + dz,
                v2[0] + dx, v2[1] + dy, v2[2] + dz,
                v3[0] + dx, v3[1] + dy, v3[2] + dz,
                attr,
            ))
    return (round(maxs[0] - mins[0], 2), round(maxs[1] - mins[1], 2), round(maxs[2] - mins[2], 2)), count


def run(_context: str):
    folder = out_dir('stl_case')
    em = design.exportManager
    for cname, bname, fname, rot_fn in PRINTABLE:
        b = body(cname, bname)
        path = os.path.join(folder, fname)
        opts = em.createSTLExportOptions(b, path)
        opts.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementHigh
        ok = em.execute(opts)
        size = os.path.getsize(path) if os.path.exists(path) else 0
        dims, tris = _reorient_binary_stl(path, rot_fn) if ok and size > 84 else ((0, 0, 0), 0)
        log('stl:', fname, 'ok=', ok, 'tris=', tris, 'size_mm=', dims, 'bytes=', size)
    finish()
