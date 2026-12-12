"""
r021 - Ballasted Dual-Panel Solar Rack

Two portrait photovoltaic modules on a 25 degree tilted brushed-aluminium rafter and
purlin frame, standing in three galvanized ballast trays loaded with honed limestone
ballast blocks on rubber slip pads, with a rear combiner box and galvanized junction
conduit running out along the roof deck.

Deterministic builder using only bpy, bmesh, mathutils, math and kit.lib.materials.
Origin at base centre (0, 0, 0), +Z up in Blender (+Y up in glTF), real-world metres.
"""

import math
import bpy
import bmesh
from mathutils import Matrix, Vector
from kit.lib.materials import load_material, apply_box_uv

TILT = math.radians(25.0)
COS_T = math.cos(TILT)
SIN_T = math.sin(TILT)
ROT_T = Matrix.Rotation(TILT, 4, "X")

# Module geometry (portrait 1.00 m x 1.65 m, 35 mm frame)
MOD_W = 1.00
MOD_L = 1.65
MOD_T = 0.035
MOD_GAP = 0.03
MOD_X = (-(MOD_W + MOD_GAP) * 0.5, (MOD_W + MOD_GAP) * 0.5)
FRONT_Y = -0.745
FRONT_Z = 0.30

TRAY_X = (-0.90, 0.0, 0.90)
TRAY_Y0 = -0.66
TRAY_Y1 = 0.70
PAD_T = 0.008
TRAY_BASE = PAD_T
TRAY_PLATE = 0.004

PURLIN_U = (0.36, 1.29)
FRONT_POST_U = 0.22
REAR_POST_U = 1.44

CONDUIT_Y = 0.80
CONDUIT_Z = 0.11
CONDUIT_R = 0.0125
CONDUIT_END_X = 1.08
CONDUIT_SLEEPERS = (0.34, 0.80)


def slope_point(x, u, h):
    """World point on the tilted module plane: u along the slope from the front edge, h along its normal."""
    return Vector((x, FRONT_Y + u * COS_T - h * SIN_T, FRONT_Z + u * SIN_T + h * COS_T))


def finish_mesh(name, bm, mat_name, uv_scale=1.0, sharp_deg=38.0):
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    # Stable vertex, face and loop order across Blender processes, including
    # bevels. Keep the original winding and apply the kit UV projection below.
    vertices = sorted(bm.verts, key=lambda v: tuple(v.co))
    indices = {v: i for i, v in enumerate(vertices)}
    faces = []
    for face in bm.faces:
        ring = [indices[v] for v in face.verts]
        start = ring.index(min(ring))
        faces.append(ring[start:] + ring[:start])
    mesh.from_pydata([v.co[:] for v in vertices], [], sorted(faces))
    mesh.update()
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.set_sharp_from_angle(angle=math.radians(sharp_deg))
    apply_box_uv(mesh, scale=uv_scale)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(load_material(mat_name))
    return obj


def add_box(bm, center, size, rot=None, bevel=0.0, segs=2):
    m = Matrix.Translation(Vector(center))
    if rot is not None:
        m = m @ rot
    m = m @ Matrix.Diagonal((size[0], size[1], size[2], 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    if bevel > 0.0:
        bm.edges.index_update()
        edges = sorted({e for v in res["verts"] for e in v.link_edges}, key=lambda edge: edge.index)
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=segs, affect="EDGES",
                        profile=0.5, clamp_overlap=True)


def add_slope_box(bm, x, u, h, size, bevel=0.0, segs=2):
    """Box aligned to the module plane; size = (along X, along slope, along normal)."""
    add_box(bm, slope_point(x, u, h), size, rot=ROT_T, bevel=bevel, segs=segs)


def add_cyl(bm, p0, p1, r0, r1=None, segs=16):
    if r1 is None:
        r1 = r0
    v0, v1 = Vector(p0), Vector(p1)
    axis = v1 - v0
    if axis.length < 1e-6:
        return
    rot = Vector((0.0, 0.0, 1.0)).rotation_difference(axis.normalized()).to_matrix().to_4x4()
    m = Matrix.Translation((v0 + v1) * 0.5) @ rot
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                          radius1=r0, radius2=r1, depth=axis.length, matrix=m)


def rounded_path(points, radius, steps=6):
    """Polyline with every inner corner replaced by a circular-ish fillet (conduit bends)."""
    pts = [Vector(p) for p in points]
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        da = (a - b).normalized()
        dc = (c - b).normalized()
        r = min(radius, (a - b).length * 0.45, (c - b).length * 0.45)
        p_in = b + da * r
        p_out = b + dc * r
        for k in range(steps + 1):
            t = k / steps
            q = p_in * (1 - t) ** 2 + b * 2 * (1 - t) * t + p_out * t * t
            out.append(q)
    out.append(pts[-1])
    return out


def smooth_path(points, samples=6):
    """Catmull-Rom resampling for drooping cables."""
    pts = [Vector(p) for p in points]
    out = []
    n = len(pts)
    for i in range(n - 1):
        p0 = pts[max(i - 1, 0)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(i + 2, n - 1)]
        for k in range(samples):
            t = k / samples
            t2, t3 = t * t, t * t * t
            q = 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                       + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
            out.append(q)
    out.append(pts[-1])
    return out


def add_tube(bm, path, radius, segs=12):
    """Sweep a closed circular section along a path using parallel-transport frames, capped."""
    pts = [Vector(p) for p in path]
    clean = [pts[0]]
    for p in pts[1:]:
        if (p - clean[-1]).length > 1e-5:
            clean.append(p)
    pts = clean
    if len(pts) < 2:
        return
    tangents = []
    for i in range(len(pts)):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == len(pts) - 1:
            t = pts[-1] - pts[-2]
        else:
            t = (pts[i + 1] - pts[i]).normalized() + (pts[i] - pts[i - 1]).normalized()
        tangents.append(t.normalized())
    ref = Vector((0.0, 0.0, 1.0))
    if abs(tangents[0].dot(ref)) > 0.9:
        ref = Vector((1.0, 0.0, 0.0))
    nrm = tangents[0].cross(ref).normalized()
    rings = []
    for i, p in enumerate(pts):
        if i > 0:
            rot = tangents[i - 1].rotation_difference(tangents[i])
            nrm = (rot @ nrm).normalized()
        bin_ = tangents[i].cross(nrm).normalized()
        ring = []
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            ring.append(bm.verts.new(p + (nrm * math.cos(a) + bin_ * math.sin(a)) * radius))
        rings.append(ring)
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(segs):
            k2 = (k + 1) % segs
            bm.faces.new((r0[k], r0[k2], r1[k2], r1[k]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])


def add_hex_bolt(bm, base, up, r=0.009, head=0.007):
    p0 = Vector(base)
    add_cyl(bm, p0, p0 + Vector(up) * head, r, r, segs=6)
    add_cyl(bm, p0 + Vector(up) * head, p0 + Vector(up) * (head + 0.006), r * 0.55, r * 0.5, segs=8)


def _stitch(bm, rings, close=False):
    for i in range(len(rings) if close else len(rings) - 1):
        a, b = rings[i], rings[(i + 1) % len(rings)]
        for j in range(len(a)):
            bm.faces.new((a[j - 1], a[j], b[j], b[j - 1]))
    if not close:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])


def build():
    tray_top = TRAY_BASE + TRAY_PLATE

    # ------------------------------------------------------------------ 1. Rubber slip pads
    bm = bmesh.new()
    for tx in TRAY_X:
        add_box(bm, (tx, (TRAY_Y0 + TRAY_Y1) * 0.5, PAD_T * 0.5),
                (0.34, TRAY_Y1 - TRAY_Y0 + 0.04, PAD_T), bevel=0.003, segs=1)
    # conduit sleeper pads under the deck run
    for sx in CONDUIT_SLEEPERS:
        add_box(bm, (sx, CONDUIT_Y, (CONDUIT_Z - CONDUIT_R) * 0.5), (0.16, 0.10, CONDUIT_Z - CONDUIT_R),
                bevel=0.006, segs=2)
    # EPDM roof-jack boot where the conduit drops through the deck
    add_cyl(bm, (CONDUIT_END_X, CONDUIT_Y, 0.0), (CONDUIT_END_X, CONDUIT_Y, 0.012), 0.095, 0.092, segs=24)
    add_cyl(bm, (CONDUIT_END_X, CONDUIT_Y, 0.012), (CONDUIT_END_X, CONDUIT_Y, 0.085), 0.060, 0.019, segs=24)
    finish_mesh("r021_rubber_slip_pads", bm, "roof_membrane_slate", uv_scale=1.4)

    # ------------------------------------------------------------------ 2. Galvanized ballast trays + braces
    bm = bmesh.new()
    tray_w = 0.30
    wall_h = 0.075
    length = TRAY_Y1 - TRAY_Y0
    cy = (TRAY_Y0 + TRAY_Y1) * 0.5
    for tx in TRAY_X:
        # Form the base, sides and rolled return lips from a single section.
        half = tray_w * .5
        h = TRAY_BASE + wall_h
        edge = [(half - .006, TRAY_BASE), (half, TRAY_BASE + .006),
                (half, h - .003), (half - .003, h), (half - .024, h),
                (half - .024, h - .004), (half - .004, h - .004),
                (half - .004, tray_top + .004), (half - .008, tray_top)]
        outline = edge + [(-x, z) for x, z in reversed(edge)]
        _stitch(bm, [[bm.verts.new((tx + x, y, z)) for x, z in outline]
                     for y in (cy - .5 * length, cy + .5 * length)])
        for ey in (TRAY_Y0 + .002, TRAY_Y1 - .002):
            add_box(bm, (tx, ey, TRAY_BASE + wall_h * .5),
                    (tray_w - .006, .004, wall_h - .004), bevel=.001, segs=1)
        # Two stamped ribs directly under each block.
        for ry in (-.35, -.09, .075, .32):
            add_box(bm, (tx, ry, tray_top + .003), (tray_w - .014, .031, .007), bevel=.002, segs=1)

    # diagonal flat-bar sway braces: rear post foot -> rafter mid
    for tx in (TRAY_X[0], TRAY_X[2]):
        foot = slope_point(tx, REAR_POST_U, -0.105)
        foot = Vector((tx + 0.03 * (1 if tx > 0 else -1), foot.y - 0.02, tray_top + 0.04))
        top = slope_point(tx + 0.03 * (1 if tx > 0 else -1), 0.80, -0.10)
        axis = top - foot
        rot = Vector((0.0, 0.0, 1.0)).rotation_difference(axis.normalized()).to_matrix().to_4x4()
        add_box(bm, (foot + top) * 0.5, (0.005, 0.032, axis.length), rot=rot, bevel=0.0015, segs=1)
        for p in (foot, top):
            add_cyl(bm, p - Vector((0.022 * (1 if tx > 0 else -1), 0, 0)),
                    p + Vector((0.018 * (1 if tx > 0 else -1), 0, 0)), 0.008, 0.008, segs=6)

    # rear tie rail linking the trays (keeps the array square)
    add_box(bm, (0.0, TRAY_Y1 - 0.06, tray_top + 0.055), (2.0, 0.04, 0.03), bevel=0.003, segs=1)
    finish_mesh("r021_galvanized_ballast_trays", bm, "galvanized_steel", uv_scale=3.2)

    # ------------------------------------------------------------------ 3. Limestone ballast blocks
    bm = bmesh.new()
    block = (0.20, 0.38, 0.10)
    yaw = (0.012, -0.018, 0.009, -0.006, 0.015, -0.011)
    k = 0
    for tx in TRAY_X:
        for by in (-0.22, 0.20):
            rot = Matrix.Rotation(yaw[k % len(yaw)], 4, "Z")
            add_box(bm, (tx + 0.004 * ((k % 3) - 1), by, tray_top + 0.006 + block[2] * 0.5), block,
                    rot=rot, bevel=0.010, segs=2)
            k += 1
    # stacked second course on the centre tray (heavier wind zone at the seam)
    add_box(bm, (0.006, 0.0, tray_top + 0.006 + block[2] * 1.5 - .0002), (0.20, 0.38, 0.10),
            rot=Matrix.Rotation(0.02, 4, "Z"), bevel=0.010, segs=2)
    finish_mesh("r021_limestone_ballast_blocks", bm, "limestone_coping", uv_scale=1.8)

    # ------------------------------------------------------------------ 4. Brushed aluminium posts, rafters, purlins
    bm = bmesh.new()
    rafter_h = -0.041 - 0.030
    for tx in TRAY_X:
        # A single pressed section carries the web and both flanges to each post.
        section = [(-.003, -.024), (-.003, .030), (.044, .030), (.044, .024),
                   (.003, .024), (.003, -.030), (-.044, -.030), (-.044, -.024)]
        _stitch(bm, [[bm.verts.new(slope_point(tx + x, u, rafter_h + dh))
                      for x, dh in section] for u in (.10, 1.55)])
        if tx:
            add_slope_box(bm, tx, .8, rafter_h - .02, (.073, .076, .016), bevel=.002, segs=1)
        # front and rear square-tube posts with base plates
        for u, post_h in ((FRONT_POST_U, 0.0), (REAR_POST_U, 0.0)):
            top = slope_point(tx, u, rafter_h - 0.03)
            base_z = tray_top
            add_box(bm, (tx, top.y, (base_z + 0.008 + top.z) * 0.5), (0.05, 0.05, top.z - base_z - 0.008),
                    bevel=0.004, segs=2)
            add_box(bm, (tx, top.y, base_z + 0.004), (0.13, 0.11, 0.008), bevel=0.002, segs=1)
            # saddle bracket hugging the rafter
            add_slope_box(bm, tx, u, rafter_h - 0.02, (0.075, 0.08, 0.012), bevel=0.002, segs=1)
    # purlins (strut channel) across both modules
    for u in PURLIN_U:
        add_slope_box(bm, 0.0, u, -0.0205, (2.10, 0.041, 0.041), bevel=0.003, segs=2)
        for ex in (-1.05, 1.05):
            add_slope_box(bm, ex, u, -0.0205, (0.004, 0.045, 0.045), bevel=0.001, segs=1)
    finish_mesh("r021_aluminium_rack_frame", bm, "brushed_aluminum", uv_scale=1.6)

    # ------------------------------------------------------------------ 5. Module frames (aluminium)
    bm = bmesh.new()
    prof = 0.034
    for mx in MOD_X:
        # long side rails
        for side in (-1.0, 1.0):
            add_slope_box(bm, mx + side * (MOD_W - prof) * 0.5, MOD_L * 0.5, MOD_T * 0.5,
                          (prof, MOD_L, MOD_T), bevel=0.003, segs=2)
        # short end rails
        for u in (prof * 0.5, MOD_L - prof * 0.5):
            add_slope_box(bm, mx, u, MOD_T * 0.5, (MOD_W - 2 * prof + 0.002, prof, MOD_T),
                          bevel=0.003, segs=2)
    finish_mesh("r021_module_frames", bm, "brushed_aluminum", uv_scale=2.2)

    # ------------------------------------------------------------------ 6. Light backsheet under clear-coated cover glass
    bm = bmesh.new()
    inner_w = MOD_W - 2 * prof
    inner_l = MOD_L - 2 * prof
    for mx in MOD_X:
        add_slope_box(bm, mx, MOD_L * 0.5, 0.0195, (inner_w + 0.002, inner_l + 0.002, 0.021))
    finish_mesh("r021_module_glass_backsheet", bm, "frosted_skylight_glass", uv_scale=1.2)

    # ------------------------------------------------------------------ 7. Dark crystalline PV cells
    ribbons = bmesh.new()
    bm = bmesh.new()
    cols, rows = 6, 10
    pitch_x = inner_w / cols
    pitch_u = inner_l / rows
    cell_x = pitch_x - 0.0045
    cell_u = pitch_u - 0.0045
    for mx in MOD_X:
        for c in range(cols):
            x = mx - inner_w * 0.5 + pitch_x * (c + 0.5)
            # Low-relief silver tabs span the cell rows.
            for side in (-1, 1):
                add_slope_box(ribbons, x + side * .034, MOD_L / 2, .0331,
                              (.0016, inner_l - .021, .0006))
            for r in range(rows):
                u = prof + pitch_u * (r + 0.5)
                # Octagonal wafer corners expose small diamonds of backsheet.
                w, l, d = cell_x / 2, cell_u / 2, .012
                corners = [(-w + d, -l), (w - d, -l), (w, -l + d), (w, l - d),
                           (w - d, l), (-w + d, l), (-w, l - d), (-w, -l + d)]
                _stitch(bm, [[bm.verts.new(slope_point(x + dx, u + du, h))
                              for dx, du in corners] for h in (.0299, .033)])
    finish_mesh("r021_cell_ribbons", ribbons, "brushed_aluminum", uv_scale=1.6)
    finish_mesh("r021_pv_cells", bm, "cast_iron_dark", uv_scale=4.5)

    # ------------------------------------------------------------------ 8. Clamps, junction boxes, combiner, cables
    bm = bmesh.new()
    for u in PURLIN_U:
        # mid clamp over the module seam
        add_slope_box(bm, 0.0, u, MOD_T + 0.004, (0.07, 0.045, 0.008), bevel=0.002, segs=1)
        add_slope_box(bm, 0.0, u, MOD_T * 0.5, (MOD_GAP - 0.004, 0.04, MOD_T), bevel=0.001, segs=1)
        p = slope_point(0.0, u, MOD_T + 0.008)
        n = slope_point(0.0, u, 1.0) - slope_point(0.0, u, 0.0)
        add_hex_bolt(bm, p, n, r=0.008, head=0.006)
        # end clamps
        for ex, s in ((-1.0, -1.0), (1.0, 1.0)):
            edge_x = s * (MOD_W + MOD_GAP * 0.5)
            add_slope_box(bm, edge_x + s * 0.012, u, MOD_T * 0.5 + 0.003, (0.03, 0.045, MOD_T + 0.006),
                          bevel=0.002, segs=1)
            add_slope_box(bm, edge_x - s * 0.004, u, MOD_T + 0.004, (0.026, 0.045, 0.008), bevel=0.002, segs=1)
            p = slope_point(edge_x + s * 0.012, u, MOD_T + 0.006)
            add_hex_bolt(bm, p, n, r=0.007, head=0.005)
    finish_mesh("r021_module_clamps", bm, "cast_iron_dark", uv_scale=2.0)
    bm = bmesh.new()
    # junction boxes on module backs
    for mx in MOD_X:
        add_slope_box(bm, mx, 1.42, -0.004, (0.13, 0.11, 0.028), bevel=0.004, segs=2)
        add_slope_box(bm, mx, 1.42, -0.020, (0.10, 0.08, 0.006), bevel=0.002, segs=1)
    # combiner box on the centre rear post
    rp = slope_point(0.0, REAR_POST_U, rafter_h - 0.03)
    cb_c = Vector((0.0, rp.y + 0.025 + 0.045, 0.40))
    add_box(bm, cb_c, (0.22, 0.09, 0.26), bevel=0.008, segs=2)
    add_box(bm, cb_c + Vector((0.0, 0.048, 0.0)), (0.19, 0.008, 0.23), bevel=0.003, segs=1)
    add_box(bm, cb_c + Vector((0.0, 0.0, 0.142)), (0.24, 0.11, 0.016), bevel=0.004, segs=1)
    for hz in (0.07, -0.07):
        add_cyl(bm, cb_c + Vector((0.098, 0.052, hz)), cb_c + Vector((0.098, 0.066, hz)), 0.008, 0.008, segs=10)
    # post clamp straps
    for dz in (0.09, -0.09):
        add_box(bm, (0.0, rp.y, cb_c.z + dz), (0.066, 0.066, 0.02), bevel=0.003, segs=1)
    # drooping DC leads from junction boxes to the combiner glands
    for mx in MOD_X:
        jb = slope_point(mx, 1.42, -0.025)
        mid = Vector((mx * 0.55, jb.y + 0.06, jb.z - 0.22))
        low = Vector((mx * 0.25, cb_c.y - 0.01, cb_c.z + 0.26))
        gland = Vector((math.copysign(0.06, mx), cb_c.y, cb_c.z + 0.15))
        add_tube(bm, smooth_path([jb, mid, low, gland], samples=7), 0.0055, segs=8)
        add_cyl(bm, gland - Vector((0, 0, 0.004)), gland + Vector((0, 0, 0.02)), 0.011, 0.011, segs=10)
    finish_mesh("r021_cast_iron_fittings", bm, "cast_iron_dark", uv_scale=2.0)

    # ------------------------------------------------------------------ 9. Galvanized junction conduit run
    bm = bmesh.new()
    start = cb_c + Vector((0.0, 0.0, -0.13))
    path = rounded_path([
        start,
        Vector((0.0, start.y, CONDUIT_Z)),
        Vector((0.0, CONDUIT_Y, CONDUIT_Z)),
        Vector((CONDUIT_END_X, CONDUIT_Y, CONDUIT_Z)),
        Vector((CONDUIT_END_X, CONDUIT_Y, 0.05)),
    ], radius=0.075, steps=8)
    add_tube(bm, path, CONDUIT_R, segs=14)
    # compression couplings at joints
    add_cyl(bm, start + Vector((0, 0, -0.004)), start + Vector((0, 0, -0.036)), 0.0165, 0.0165, segs=14)
    add_cyl(bm, (0.55, CONDUIT_Y, CONDUIT_Z), (0.59, CONDUIT_Y, CONDUIT_Z), 0.0165, 0.0165, segs=14)
    # one-hole pipe straps screwed to the sleeper pads
    for sx in CONDUIT_SLEEPERS:
        top = CONDUIT_Z + CONDUIT_R + 0.002
        add_box(bm, (sx, CONDUIT_Y, top), (0.03, 0.034, 0.004), bevel=0.001, segs=1)
        for s in (-1.0, 1.0):
            add_box(bm, (sx, CONDUIT_Y + s * 0.0145, (top + CONDUIT_Z - CONDUIT_R) * 0.5), (0.03, 0.004, top - CONDUIT_Z + CONDUIT_R),
                    bevel=0.001, segs=1)
            add_box(bm, (sx, CONDUIT_Y + s * 0.028, CONDUIT_Z - CONDUIT_R + 0.002), (0.03, 0.026, 0.004),
                    bevel=0.001, segs=1)
    # storm collar where the conduit enters the boot
    add_cyl(bm, (CONDUIT_END_X, CONDUIT_Y, 0.082), (CONDUIT_END_X, CONDUIT_Y, 0.098), 0.024, 0.017, segs=16)
    finish_mesh("r021_galvanized_conduit", bm, "galvanized_steel", uv_scale=4.0)
    # Bond the two frames below the rear edge. Ring lugs and captive washers
    # are separate from the DC leads that feed the combiner enclosure.
    lead, fittings = bmesh.new(), bmesh.new()
    cord = []
    for i in range(17):
        t = i / 16
        cord.append(slope_point(-.25 + t * .50, 1.632, -.011 - .405 * t * (1 - t)))
    add_tube(lead, cord, .005, segs=8)
    for x in (-.25, .25):
        p = slope_point(x, 1.632, .001)
        add_cyl(fittings, p, p - .015 * n, .015, segs=14)
        add_hex_bolt(fittings, p - .014 * n, -n, r=.010)
    for u in PURLIN_U:
        for x in (-1.027, 0, 1.027):
            p = slope_point(x, u, MOD_T + .008)
            add_cyl(fittings, p - .002 * n, p + .002 * n, .012, segs=12)
    for side in (-1, 1):
        for dz in (-.090, .090):
            p = cb_c + Vector((.076 * side, .050, dz))
            add_hex_bolt(fittings, p, (0, 1, 0), .006, .004)
        p = cb_c + Vector((.06 * side, 0, .162))
        add_cyl(fittings, p, p + Vector((0, 0, .008)), .014, segs=6)
    # Formed stainless strike plate and raised flash on the combiner.
    add_box(fittings, cb_c + Vector((0, .053, .025)), (.134, .007, .134), bevel=.002, segs=1)
    flash = [(.004, .051), (-.034, -.005), (-.007, -.005), (-.021, -.053),
             (.034, .012), (.006, .012), (.024, .051)]
    _stitch(lead, [[lead.verts.new(cb_c + Vector((x, y, z + .025))) for x, z in flash]
                   for y in (.055, .060)])
    for h in (-.068, .068):
        add_box(fittings, cb_c + Vector((-.093, .054, h)), (.031, .014, .039), bevel=.003, segs=1)
        add_cyl(lead, cb_c + Vector((-.103, .061, h - .027)),
                cb_c + Vector((-.103, .061, h + .027)), .007, segs=10)
    for tx in TRAY_X:
        for u in (FRONT_POST_U, REAR_POST_U):
            p = slope_point(tx, u, rafter_h - .03)
            for side in (-1, 1):
                add_hex_bolt(lead, (tx + side * .046, p.y, tray_top + .007),
                             (0, 0, 1), r=.010, head=.008)
    finish_mesh("r021_bonding_lead", lead, "cast_iron_dark", uv_scale=2.0)
    finish_mesh("r021_terminal_lugs", fittings, "brushed_aluminum", uv_scale=2.0)


if __name__ == "__main__":
    build()
