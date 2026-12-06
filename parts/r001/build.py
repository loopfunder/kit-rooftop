"""
r001 — Cedar & Iron Roof Water Tank
Deterministic Blender builder using only bpy, bmesh, mathutils, math, and kit.lib.materials.
Origin at base center (0, 0, 0), +Z up in Blender (exported +Y up in glTF), real-world meters.
"""

import math
import bpy
import bmesh
from mathutils import Matrix, Vector
from kit.lib.materials import load_material, apply_box_uv


def _link_mesh(name: str, bm: bmesh.types.BMesh, mat_name: str, uv_scale: float = 1.0, smooth: bool = False):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    apply_box_uv(mesh, scale=uv_scale)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(load_material(mat_name))
    return obj


def _add_box(bm, center, size, rot_mat=None, bevel=0.0):
    sx, sy, sz = size
    mat = Matrix.Translation(Vector(center))
    if rot_mat is not None:
        mat = mat @ rot_mat
    mat = mat @ Matrix.Diagonal((sx, sy, sz, 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    if bevel > 0.0:
        verts = res["verts"]
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=2, affect="EDGES", clamp_overlap=True)


def _add_cyl(bm, p0, p1, r0, r1=None, segs=16, cap=True):
    if r1 is None:
        r1 = r0
    v0 = Vector(p0)
    v1 = Vector(p1)
    diff = v1 - v0
    length = diff.length
    if length < 1e-6:
        return
    z_axis = diff.normalized()
    up = Vector((0.0, 0.0, 1.0))
    rot = up.rotation_difference(z_axis).to_matrix().to_4x4()
    mid = (v0 + v1) * 0.5
    mat = Matrix.Translation(mid) @ rot
    bmesh.ops.create_cone(
        bm,
        cap_ends=cap,
        cap_tris=False,
        segments=segs,
        radius1=r0,
        radius2=r1,
        depth=length,
        matrix=mat,
    )


def _add_ring_tube(bm, center_z, radius, half_h, thick, segs=40):
    """Add a flat tensioned barrel hoop ring around Z axis."""
    verts_in_b = []
    verts_out_b = []
    verts_in_t = []
    verts_out_t = []
    r_in = radius
    r_out = radius + thick
    zb = center_z - half_h
    zt = center_z + half_h
    for i in range(segs):
        a = (2.0 * math.pi * i) / segs
        ca, sa = math.cos(a), math.sin(a)
        verts_in_b.append(bm.verts.new((r_in * ca, r_in * sa, zb)))
        verts_out_b.append(bm.verts.new((r_out * ca, r_out * sa, zb)))
        verts_in_t.append(bm.verts.new((r_in * ca, r_in * sa, zt)))
        verts_out_t.append(bm.verts.new((r_out * ca, r_out * sa, zt)))
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new((verts_out_b[i], verts_out_b[j], verts_out_t[j], verts_out_t[i]))
        bm.faces.new((verts_in_b[j], verts_in_b[i], verts_in_t[i], verts_in_t[j]))
        bm.faces.new((verts_in_t[i], verts_out_t[i], verts_out_t[j], verts_in_t[j]))
        bm.faces.new((verts_out_b[i], verts_in_b[i], verts_in_b[j], verts_out_b[j]))


def build():
    # 1. Grounded Limestone Anchor Footpads + Pipe Pedestal (z = 0.0 .. 0.14)
    bm_stone = bmesh.new()
    leg_bot = 0.88
    leg_top = 0.66
    deck_z = 1.54
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = sx * leg_bot, sy * leg_bot
            _add_box(bm_stone, (px, py, 0.065), (0.34, 0.34, 0.13), bevel=0.014)
            _add_box(bm_stone, (px, py, 0.14), (0.26, 0.26, 0.03), bevel=0.006)
    # Center frost-box concrete/limestone collar pad
    _add_cyl(bm_stone, (0.0, 0.0, 0.0), (0.0, 0.0, 0.12), 0.24, 0.21, segs=20)
    _link_mesh("r001_limestone_footpads", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Cast-Iron Trestle Legs, X-Bracing, Dunnage Beams, Hoops & Access Ladder
    bm_iron = bmesh.new()
    corners_b = [(sx * leg_bot, sy * leg_bot, 0.15) for sx in (-1, 1) for sy in (-1, 1)]
    corners_t = [(sx * leg_top, sy * leg_top, deck_z) for sx in (-1, 1) for sy in (-1, 1)]

    # Anchor baseplates + 4 corner bolts per leg
    for bx, by, bz in corners_b:
        _add_box(bm_iron, (bx, by, 0.162), (0.22, 0.22, 0.022), bevel=0.004)
        for ox in (-0.075, 0.075):
            for oy in (-0.075, 0.075):
                _add_cyl(bm_iron, (bx + ox, by + oy, 0.17), (bx + ox, by + oy, 0.195), 0.012, 0.012, segs=8)

    # 4 splayed structural steel trestle legs (double-flange profile via paired posts)
    for p0, p1 in zip(corners_b, corners_t):
        _add_cyl(bm_iron, p0, p1, 0.056, 0.052, segs=8)
        # Outer reinforcing rib
        v0 = Vector(p0)
        v1 = Vector(p1)
        out_dir = Vector((p0[0], p0[1], 0.0)).normalized() * 0.035
        _add_cyl(bm_iron, v0 + out_dir, v1 + out_dir * 0.8, 0.022, 0.022, segs=6)

    # Perimeter tie-beams at mid-height & top + diagonal X-bracing on all 4 bays
    bay_pairs = [(0, 1), (1, 3), (3, 2), (2, 0)]
    mid_z = 0.82
    t_mid = (mid_z - 0.15) / (deck_z - 0.15)
    corners_m = [
        (
            corners_b[i][0] * (1.0 - t_mid) + corners_t[i][0] * t_mid,
            corners_b[i][1] * (1.0 - t_mid) + corners_t[i][1] * t_mid,
            mid_z,
        )
        for i in range(4)
    ]

    for a, b in bay_pairs:
        # Mid & top horizontal girders
        _add_cyl(bm_iron, corners_m[a], corners_m[b], 0.030, 0.030, segs=8)
        _add_cyl(bm_iron, corners_t[a], corners_t[b], 0.044, 0.044, segs=8)
        # Lower bay X-brace
        _add_cyl(bm_iron, corners_b[a], corners_m[b], 0.016, 0.016, segs=8)
        _add_cyl(bm_iron, corners_b[b], corners_m[a], 0.016, 0.016, segs=8)
        # Upper bay X-brace
        _add_cyl(bm_iron, corners_m[a], corners_t[b], 0.016, 0.016, segs=8)
        _add_cyl(bm_iron, corners_m[b], corners_t[a], 0.016, 0.016, segs=8)
        # Center gusset bosses
        for c_lo, c_hi in ((corners_b, corners_m), (corners_m, corners_t)):
            mid_x = 0.25 * (c_lo[a][0] + c_lo[b][0] + c_hi[a][0] + c_hi[b][0])
            mid_y = 0.25 * (c_lo[a][1] + c_lo[b][1] + c_hi[a][1] + c_hi[b][1])
            mid_zc = 0.25 * (c_lo[a][2] + c_lo[b][2] + c_hi[a][2] + c_hi[b][2])
            _add_box(bm_iron, (mid_x, mid_y, mid_zc), (0.09, 0.09, 0.09), bevel=0.008)

    # Steel I-beam dunnage grillage under tank floor (z = 1.54 .. 1.66)
    for y_off in (-0.66, -0.22, 0.22, 0.66):
        span = 1.88 if abs(y_off) < 0.4 else 1.54
        _add_box(bm_iron, (0.0, y_off, 1.60), (span, 0.065, 0.11), bevel=0.005)
        _add_box(bm_iron, (0.0, y_off, 1.655), (span, 0.115, 0.022), bevel=0.003)
        _add_box(bm_iron, (0.0, y_off, 1.545), (span, 0.115, 0.022), bevel=0.003)

    # 7 Tensioned Steel Barrel Hoops (tighter near bottom for hydrostatic pressure)
    tank_z0 = 1.80
    tank_z1 = 3.86
    r_bot = 1.02
    r_top = 0.96
    hoop_zs = [1.92, 2.09, 2.29, 2.53, 2.82, 3.16, 3.58, 3.78]
    for idx, hz in enumerate(hoop_zs):
        frac = (hz - tank_z0) / (tank_z1 - tank_z0)
        hr = r_bot * (1.0 - frac) + r_top * frac + 0.012
        _add_ring_tube(bm_iron, hz, hr, half_h=0.022, thick=0.016, segs=44)
        # Cast-iron turnbuckle lug + threaded tension bolt alternating around barrel
        ang = idx * 0.85 + 0.4
        lx = (hr + 0.032) * math.cos(ang)
        ly = (hr + 0.032) * math.sin(ang)
        rot_z = Matrix.Rotation(ang, 4, "Z")
        _add_box(bm_iron, (lx, ly, hz), (0.055, 0.13, 0.062), rot_mat=rot_z, bevel=0.006)
        # Bolt head extensions
        tx = -math.sin(ang) * 0.095
        ty = math.cos(ang) * 0.095
        _add_cyl(bm_iron, (lx - tx, ly - ty, hz), (lx + tx, ly + ty, hz), 0.012, 0.012, segs=8)

    # Full-Height Caged Access Ladder on front-right (+X, -Y side)
    lad_ang = -math.pi * 0.25
    lad_dir = Vector((math.cos(lad_ang), math.sin(lad_ang), 0.0))
    lad_tan = Vector((-math.sin(lad_ang), math.cos(lad_ang), 0.0))
    lad_r = 1.18
    rail_w = 0.19
    for side in (-1.0, 1.0):
        base_pt = lad_dir * lad_r + lad_tan * (side * rail_w)
        _add_cyl(bm_iron, (base_pt.x, base_pt.y, 0.0), (base_pt.x, base_pt.y, 4.02), 0.020, 0.020, segs=10)
        # Gooseneck return at top over eaves
        top_in = lad_dir * (lad_r - 0.18) + lad_tan * (side * rail_w)
        _add_cyl(bm_iron, (base_pt.x, base_pt.y, 4.02), (top_in.x, top_in.y, 4.08), 0.018, 0.018, segs=8)
    # 13 Ladder rungs
    for i in range(13):
        rz = 0.28 + i * 0.30
        p_l = lad_dir * lad_r - lad_tan * rail_w
        p_r = lad_dir * lad_r + lad_tan * rail_w
        _add_cyl(bm_iron, (p_l.x, p_l.y, rz), (p_r.x, p_r.y, rz), 0.012, 0.012, segs=8)
    # Ladder standoff brackets into trestle/barrel
    for bz in (0.82, 1.54, 2.40, 3.45):
        for side in (-1.0, 1.0):
            p_out = lad_dir * lad_r + lad_tan * (side * rail_w)
            p_in = lad_dir * (lad_r - 0.24) + lad_tan * (side * rail_w)
            _add_cyl(bm_iron, (p_out.x, p_out.y, bz), (p_in.x, p_in.y, bz), 0.014, 0.014, segs=6)
    # 3 Curved ladder safety-cage hoops (upper section) + horizontal tie returns into ladder rails
    for cz in (2.35, 3.05, 3.72):
        cage_segs = 14
        cage_r = 0.30
        cage_center = lad_dir * (lad_r + 0.14)
        pts = []
        for k in range(cage_segs + 1):
            a = lad_ang - math.pi * 0.62 + (math.pi * 1.24 * k) / cage_segs
            pts.append(Vector((cage_center.x + cage_r * math.cos(a), cage_center.y + cage_r * math.sin(a), cz)))
        for k in range(cage_segs):
            _add_cyl(bm_iron, pts[k], pts[k + 1], 0.011, 0.011, segs=6)
        # Connect left and right hoop endpoints solidly into the ladder side rails
        rail_l = lad_dir * lad_r - lad_tan * rail_w
        rail_r = lad_dir * lad_r + lad_tan * rail_w
        _add_cyl(bm_iron, (rail_l.x, rail_l.y, cz), pts[0], 0.011, 0.011, segs=6)
        _add_cyl(bm_iron, (rail_r.x, rail_r.y, cz), pts[-1], 0.011, 0.011, segs=6)
    # 3 vertical cage straps tying hoops
    for a_off in (-0.75, 0.0, 0.75):
        a = lad_ang + a_off
        cage_center = lad_dir * (lad_r + 0.14)
        px = cage_center.x + 0.30 * math.cos(a)
        py = cage_center.y + 0.30 * math.sin(a)
        _add_cyl(bm_iron, (px, py, 2.35), (px, py, 3.72), 0.010, 0.010, segs=6)

    _link_mesh("r001_cast_iron_structure", bm_iron, "cast_iron_dark", uv_scale=1.4, smooth=False)

    # 3. Weathered Cedar Chime Joists, Floor Deck & 28 Beveled Vertical Barrel Staves
    bm_cedar = bmesh.new()
    # 7 horizontal timber chime joists (z = 1.66 .. 1.78)
    for x_off in (-0.78, -0.52, -0.26, 0.0, 0.26, 0.52, 0.78):
        chord = 2.0 * math.sqrt(max(0.15, 1.03 * 1.03 - x_off * x_off))
        _add_box(bm_cedar, (x_off, 0.0, 1.72), (0.09, chord, 0.115), bevel=0.006)
    # Circular cedar bottom floor deck
    _add_cyl(bm_cedar, (0.0, 0.0, 1.77), (0.0, 0.0, 1.84), 1.035, 1.035, segs=32)

    # 28 individual vertical beveled cedar staves with subtle shadow gaps & upward taper
    num_staves = 28
    d_ang = (2.0 * math.pi) / num_staves
    stave_thick = 0.068
    for i in range(num_staves):
        ang = i * d_ang
        half_a = d_ang * 0.465  # narrow vertical stave seam gap
        a0, a1 = ang - half_a, ang + half_a
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        rb_o, rb_i = r_bot, r_bot - stave_thick
        rt_o, rt_i = r_top, r_top - stave_thick
        # 8 corners of tapered trapezoidal stave
        v = [
            bm_cedar.verts.new((rb_i * c0, rb_i * s0, tank_z0)),
            bm_cedar.verts.new((rb_o * c0, rb_o * s0, tank_z0)),
            bm_cedar.verts.new((rb_o * c1, rb_o * s1, tank_z0)),
            bm_cedar.verts.new((rb_i * c1, rb_i * s1, tank_z0)),
            bm_cedar.verts.new((rt_i * c0, rt_i * s0, tank_z1)),
            bm_cedar.verts.new((rt_o * c0, rt_o * s0, tank_z1)),
            bm_cedar.verts.new((rt_o * c1, rt_o * s1, tank_z1)),
            bm_cedar.verts.new((rt_i * c1, rt_i * s1, tank_z1)),
        ]
        bm_cedar.faces.new((v[1], v[2], v[6], v[5]))  # outer face
        bm_cedar.faces.new((v[3], v[0], v[4], v[7]))  # inner face
        bm_cedar.faces.new((v[0], v[1], v[5], v[4]))  # side 0
        bm_cedar.faces.new((v[2], v[3], v[7], v[6]))  # side 1
        bm_cedar.faces.new((v[4], v[5], v[6], v[7]))  # top
        bm_cedar.faces.new((v[3], v[2], v[1], v[0]))  # bottom

    # Subtle bevel on all stave outer edges for crisp golden-hour highlights
    bmesh.ops.recalc_face_normals(bm_cedar, faces=bm_cedar.faces)
    mesh_cedar = bpy.data.meshes.new("r001_cedar_staves")
    bm_cedar.to_mesh(mesh_cedar)
    bm_cedar.free()

    # Rotate box UVs 90 deg on vertical faces so wood grain runs vertically along staves
    bm_uv = bmesh.new()
    bm_uv.from_mesh(mesh_cedar)
    uv_layer = bm_uv.loops.layers.uv.verify()
    for face in bm_uv.faces:
        n = face.normal
        if abs(n.z) > 0.7:
            for loop in face.loops:
                co = loop.vert.co
                loop[uv_layer].uv = (co.x * 0.9, co.y * 0.9)
        else:
            for loop in face.loops:
                co = loop.vert.co
                ang = math.atan2(co.y, co.x)
                # Horizontal plank texture rotated 90 deg -> vertical wood fibers along Z
                loop[uv_layer].uv = (co.z * 0.65, ang * 1.15)
    bm_uv.to_mesh(mesh_cedar)
    bm_uv.free()

    obj_cedar = bpy.data.objects.new("r001_cedar_staves", mesh_cedar)
    bpy.context.collection.objects.link(obj_cedar)
    obj_cedar.data.materials.append(load_material("weathered_cedar"))

    # 4. Conical Standing-Seam Oxidized Copper Roof Cap & Finial Vent
    bm_copper = bmesh.new()
    eaves_z = 3.84
    peak_z = 4.48
    eaves_r = 1.16
    # Eaves fascia skirt ring
    _add_cyl(bm_copper, (0.0, 0.0, eaves_z - 0.06), (0.0, 0.0, eaves_z + 0.02), eaves_r, eaves_r, segs=32)
    # Main conical roof shell
    _add_cyl(bm_copper, (0.0, 0.0, eaves_z), (0.0, 0.0, peak_z), eaves_r, 0.08, segs=32)
    # 16 Standing-seam copper roof ribs radiating down the cone
    for i in range(16):
        a = (2.0 * math.pi * i) / 16.0
        p0 = (eaves_r * 0.99 * math.cos(a), eaves_r * 0.99 * math.sin(a), eaves_z + 0.01)
        p1 = (0.09 * math.cos(a), 0.09 * math.sin(a), peak_z + 0.01)
        _add_cyl(bm_copper, p0, p1, 0.015, 0.012, segs=6)
    # Peak vent collar & finial spire
    _add_cyl(bm_copper, (0.0, 0.0, peak_z - 0.02), (0.0, 0.0, peak_z + 0.08), 0.14, 0.12, segs=20)
    _add_cyl(bm_copper, (0.0, 0.0, peak_z + 0.08), (0.0, 0.0, peak_z + 0.18), 0.18, 0.015, segs=20)
    _add_cyl(bm_copper, (0.0, 0.0, peak_z + 0.18), (0.0, 0.0, peak_z + 0.25), 0.028, 0.008, segs=12)
    # Roof hatch dormer lip near ladder top
    hatch_dir = lad_dir * 0.66
    rot_h = Matrix.Rotation(lad_ang, 4, "Z") @ Matrix.Rotation(0.45, 4, "Y")
    _add_box(bm_copper, (hatch_dir.x, hatch_dir.y, 4.16), (0.36, 0.42, 0.10), rot_mat=rot_h, bevel=0.012)
    _link_mesh("r001_copper_conical_roof", bm_copper, "oxidized_copper", uv_scale=1.1, smooth=True)

    # 5. Galvanized Steel Frost-Box Riser Pipe & Side Overflow Pipe
    bm_galv = bmesh.new()
    # Center insulated riser pipe with bolted flange collars
    _add_cyl(bm_galv, (0.0, 0.0, 0.10), (0.0, 0.0, 1.80), 0.115, 0.115, segs=20)
    for fz in (0.35, 0.90, 1.45):
        _add_cyl(bm_galv, (0.0, 0.0, fz - 0.02), (0.0, 0.0, fz + 0.02), 0.145, 0.145, segs=20)
    # Side overflow pipe running down (-X, -Y) side with top elbow into barrel
    ov_x, ov_y = -0.78, -0.78
    _add_cyl(bm_galv, (ov_x, ov_y, 0.02), (ov_x, ov_y, 3.62), 0.042, 0.042, segs=14)
    _add_cyl(bm_galv, (ov_x, ov_y, 3.62), (-0.64, -0.64, 3.62), 0.042, 0.042, segs=14)
    # Discharge elbow spout at base
    _add_cyl(bm_galv, (ov_x, ov_y, 0.14), (ov_x - 0.16, ov_y - 0.16, 0.07), 0.042, 0.042, segs=14)
    for cz in (0.82, 1.54, 2.30, 3.15):
        _add_cyl(bm_galv, (ov_x, ov_y, cz - 0.022), (ov_x, ov_y, cz + 0.022), 0.056, 0.056, segs=14)
    _link_mesh("r001_galvanized_piping", bm_galv, "galvanized_steel", uv_scale=1.6, smooth=True)


if __name__ == "__main__":
    build()
