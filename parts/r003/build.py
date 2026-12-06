"""
r003 — Aged Brick Chimney & Vent Stack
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


def _add_cyl(bm, p0, p1, r0, r1=None, segs=18, cap=True):
    if r1 is None:
        r1 = r0
    v0, v1 = Vector(p0), Vector(p1)
    diff = v1 - v0
    length = diff.length
    if length < 1e-6:
        return
    rot = Vector((0.0, 0.0, 1.0)).rotation_difference(diff.normalized()).to_matrix().to_4x4()
    mat = Matrix.Translation((v0 + v1) * 0.5) @ rot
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


def _add_chimney_pot(bm, cx, cy, z0):
    """Build a detailed octagonal/fluted hollow terracotta chimney pot with stepped collars."""
    # Profile: (z_rel, r_out, r_in)
    profile = [
        (0.00, 0.165, 0.110),
        (0.08, 0.165, 0.110),
        (0.11, 0.145, 0.105),
        (0.46, 0.125, 0.095),
        (0.50, 0.152, 0.095),
        (0.55, 0.152, 0.098),
        (0.58, 0.134, 0.098),
        (0.66, 0.140, 0.105),
    ]
    segs = 8
    rings_o = []
    rings_i = []
    for zr, ro, ri in profile:
        z = z0 + zr
        vo, vi = [], []
        for k in range(segs):
            a = (2.0 * math.pi * k) / segs + math.pi / 8.0
            ca, sa = math.cos(a), math.sin(a)
            vo.append(bm.verts.new((cx + ro * ca, cy + ro * sa, z)))
            vi.append(bm.verts.new((cx + ri * ca, cy + ri * sa, z)))
        rings_o.append(vo)
        rings_i.append(vi)

    for lvl in range(len(profile) - 1):
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new((rings_o[lvl][k], rings_o[lvl][kn], rings_o[lvl + 1][kn], rings_o[lvl + 1][k]))
            bm.faces.new((rings_i[lvl][kn], rings_i[lvl][k], rings_i[lvl + 1][k], rings_i[lvl + 1][kn]))

    # Top and bottom annular caps
    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((rings_i[-1][k], rings_o[-1][k], rings_o[-1][kn], rings_i[-1][kn]))
        bm.faces.new((rings_o[0][k], rings_i[0][k], rings_i[0][kn], rings_o[0][kn]))

    # Decorative vertical flute ribs on shaft
    for k in range(segs):
        a = (2.0 * math.pi * k) / segs + math.pi / 8.0
        _add_cyl(
            bm,
            (cx + 0.145 * math.cos(a), cy + 0.145 * math.sin(a), z0 + 0.11),
            (cx + 0.126 * math.cos(a), cy + 0.126 * math.sin(a), z0 + 0.46),
            0.011, 0.010, segs=6,
        )


def build():
    # Shift chimney slightly left (-0.12) so chimney + side vent stack balance around (0, 0)
    cx = -0.14

    # 1. Honed Limestone Ground Plinth, Auxiliary Vent Curb & Overhanging Crown Slab
    bm_stone = bmesh.new()
    # Grounded chimney plinth curb (z = 0.0 .. 0.16)
    _add_box(bm_stone, (cx, 0.0, 0.08), (1.38, 1.06, 0.16), bevel=0.015)
    # Auxiliary vent pipe curb pad on right side (+X)
    _add_box(bm_stone, (0.68, -0.04, 0.07), (0.42, 0.42, 0.14), bevel=0.012)
    # Mid architectural stringcourse limestone belt
    _add_box(bm_stone, (cx, 0.0, 0.96), (1.16, 0.86, 0.08), bevel=0.010)
    # Heavy overhanging beveled limestone crown slab (z = 2.40 .. 2.56)
    _add_box(bm_stone, (cx, 0.0, 2.48), (1.28, 0.98, 0.16), bevel=0.018)
    # Raised mortar haunch plinths around the twin pots
    for px in (cx - 0.27, cx + 0.27):
        _add_cyl(bm_stone, (px, 0.0, 2.55), (px, 0.0, 2.61), 0.21, 0.175, segs=8)
    _link_mesh("r003_limestone_caps", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Aged Red Brick Multi-Tier Corbeled Chimney Stack
    bm_brick = bmesh.new()
    # Lower base shaft (z = 0.16 .. 0.92)
    _add_box(bm_brick, (cx, 0.0, 0.54), (1.14, 0.84, 0.76), bevel=0.012)
    # Upper main flue shaft (z = 1.00 .. 2.08), stepped slightly narrower
    _add_box(bm_brick, (cx, 0.0, 1.54), (1.02, 0.74, 1.08), bevel=0.012)
    # Architectural raised corner brick pilasters framing recessed panels on front/back
    for sx in (-1, 1):
        for sy in (-1, 1):
            _add_box(
                bm_brick,
                (cx + sx * 0.44, sy * 0.34, 1.54),
                (0.18, 0.10, 1.06),
                bevel=0.008,
            )
    # 4 Stepped Corbeled Brick Crown Courses (z = 2.08 .. 2.40)
    corbels = [
        (2.12, 1.08, 0.80, 0.08),
        (2.20, 1.14, 0.86, 0.08),
        (2.28, 1.18, 0.90, 0.08),
        (2.36, 1.22, 0.94, 0.08),
    ]
    for cz, cw, cd, ch in corbels:
        _add_box(bm_brick, (cx, 0.0, cz), (cw, cd, ch), bevel=0.009)
    # Decorative dentil brick headers under top corbel course
    for i in range(6):
        dx = cx - 0.45 + i * 0.18
        for sy in (-1, 1):
            _add_box(bm_brick, (dx, sy * 0.44, 2.24), (0.09, 0.055, 0.07), bevel=0.005)
    for j in range(4):
        dy = -0.30 + j * 0.20
        for sx in (-1, 1):
            _add_box(bm_brick, (cx + sx * 0.58, dy, 2.24), (0.055, 0.09, 0.07), bevel=0.005)
    _link_mesh("r003_aged_brick_stack", bm_brick, "aged_red_brick", uv_scale=1.15)

    # 3. Oxidized Copper Counter-Flashing Skirt & Cricket Apron
    bm_cu = bmesh.new()
    # Stepped copper flashing collar around chimney base (z = 0.14 .. 0.36)
    _add_box(bm_cu, (cx, 0.0, 0.21), (1.22, 0.92, 0.14), bevel=0.008)
    _add_box(bm_cu, (cx, 0.0, 0.31), (1.18, 0.88, 0.09), bevel=0.006)
    # Reglet drip strip on top of flashing
    _add_box(bm_cu, (cx, 0.0, 0.36), (1.19, 0.89, 0.018), bevel=0.003)
    # Copper flashing boot around auxiliary vent stack base
    _add_cyl(bm_cu, (0.68, -0.04, 0.13), (0.68, -0.04, 0.34), 0.185, 0.125, segs=20)
    # Copper drip flashing under limestone crown overhang
    _add_box(bm_cu, (cx, 0.0, 2.395), (1.26, 0.96, 0.018), bevel=0.003)
    _link_mesh("r003_copper_flashing", bm_cu, "oxidized_copper", uv_scale=1.3, smooth=False)

    # 4. Twin Octagonal Fluted Terracotta Chimney Pots (z = 2.58 .. 3.24)
    bm_terra = bmesh.new()
    _add_chimney_pot(bm_terra, cx - 0.27, 0.0, 2.58)
    _add_chimney_pot(bm_terra, cx + 0.27, 0.0, 2.58)
    _link_mesh("r003_terracotta_pots", bm_terra, "terracotta_clay", uv_scale=1.5, smooth=False)

    # 5. Galvanized Auxiliary Vent Flue Stack Pipe
    bm_galv = bmesh.new()
    vx, vy = 0.68, -0.04
    _add_cyl(bm_galv, (vx, vy, 0.14), (vx, vy, 2.62), 0.112, 0.112, segs=24)
    # Crimped slip-joint collars every 0.65m
    for fz in (0.72, 1.38, 2.04, 2.58):
        _add_cyl(bm_galv, (vx, vy, fz - 0.022), (vx, vy, fz + 0.022), 0.128, 0.128, segs=24)
    # Slanted storm rain collar near turbine neck
    _add_cyl(bm_galv, (vx, vy, 2.52), (vx, vy, 2.64), 0.155, 0.120, segs=24)
    _link_mesh("r003_galvanized_vent_pipe", bm_galv, "galvanized_steel", uv_scale=1.4, smooth=True)

    # 6. Brushed Aluminum Multi-Vane Whirlybird Turbine Ventilator Dome (z = 2.62 .. 3.06)
    bm_alu = bmesh.new()
    # Neck ring, base rotor collar & central vertical rotor spindle connecting to top dome cap
    _add_cyl(bm_alu, (vx, vy, 2.62), (vx, vy, 2.68), 0.125, 0.145, segs=24)
    _add_cyl(bm_alu, (vx, vy, 2.62), (vx, vy, 3.04), 0.024, 0.024, segs=16)
    # 16 curved pitched turbine airfoil vanes forming an onion dome
    num_vanes = 16
    for i in range(num_vanes):
        a0 = (2.0 * math.pi * i) / num_vanes
        # Build each curved vane from 4 stacked tilted blades along dome arc + spine rib
        vane_pts = []
        for step in range(4):
            t0 = step / 4.0
            t1 = (step + 1) / 4.0
            tm = 0.5 * (t0 + t1)
            z_mid = 2.68 + tm * 0.34
            rad = 0.14 + 0.095 * math.sin(tm * math.pi)
            ang = a0 + tm * 0.42
            rot = Matrix.Rotation(ang + 0.55, 4, "Z") @ Matrix.Rotation(0.35 * (0.5 - tm), 4, "Y")
            px = vx + rad * math.cos(ang)
            py = vy + rad * math.sin(ang)
            vane_pts.append((px, py, z_mid))
            _add_box(bm_alu, (px, py, z_mid), (0.048, 0.008, 0.092), rot_mat=rot, bevel=0.001)
        for k in range(len(vane_pts) - 1):
            _add_cyl(bm_alu, vane_pts[k], vane_pts[k + 1], 0.005, 0.005, segs=6)
        _add_cyl(bm_alu, (vx + 0.135 * math.cos(a0), vy + 0.135 * math.sin(a0), 2.665), vane_pts[0], 0.005, 0.005, segs=6)
        _add_cyl(bm_alu, vane_pts[-1], (vx + 0.125 * math.cos(a0 + 0.42), vy + 0.125 * math.sin(a0 + 0.42), 2.995), 0.005, 0.005, segs=6)
    # Top spinning dome cap & bearing finial
    _add_cyl(bm_alu, (vx, vy, 2.98), (vx, vy, 3.04), 0.135, 0.045, segs=24)
    _add_cyl(bm_alu, (vx, vy, 3.04), (vx, vy, 3.07), 0.045, 0.025, segs=16)
    _link_mesh("r003_aluminum_turbine_vent", bm_alu, "brushed_aluminum", uv_scale=2.0, smooth=False)

    # 7. Cast-Iron Cleanout Access Hatch, Vent Pipe Saddle Brackets & Anchor Straps
    bm_iron = bmesh.new()
    # Recessed cast-iron cleanout hatch door on lower front (-Y) brick face
    _add_box(bm_iron, (cx, -0.425, 0.60), (0.30, 0.036, 0.26), bevel=0.006)
    _add_box(bm_iron, (cx, -0.442, 0.60), (0.24, 0.024, 0.20), bevel=0.005)
    # Hinge barrels & thumb-turn latch handle
    for hz in (0.54, 0.66):
        _add_cyl(bm_iron, (cx - 0.125, -0.45, hz - 0.02), (cx - 0.125, -0.45, hz + 0.02), 0.009, 0.009, segs=8)
    _add_box(bm_iron, (cx + 0.095, -0.46, 0.60), (0.045, 0.024, 0.018), bevel=0.003)

    # 3 heavy steel saddle bracing brackets anchoring the galvanized vent pipe to the brickwork
    for bz in (0.72, 1.48, 2.18):
        # Pipe clamp band
        _add_cyl(bm_iron, (vx, vy, bz - 0.018), (vx, vy, bz + 0.018), 0.124, 0.124, segs=20)
        # Twin rigid steel tie bars into masonry wall
        for off_y in (-0.11, 0.11):
            _add_box(bm_iron, (0.50, vy + off_y, bz), (0.36, 0.022, 0.032), bevel=0.003)
        # Masonry anchor backplate with 2 bolt heads
        _add_box(bm_iron, (0.37, vy, bz), (0.022, 0.28, 0.08), bevel=0.004)
        for by_o in (-0.09, 0.09):
            _add_cyl(bm_iron, (0.37, vy + by_o, bz), (0.40, vy + by_o, bz), 0.011, 0.011, segs=6)

    # Decorative iron masonry tie-rod star anchors on upper shaft
    for side_y in (-0.38, 0.38):
        _add_box(bm_iron, (cx, side_y, 1.82), (0.22, 0.022, 0.035), bevel=0.004)
        _add_box(bm_iron, (cx, side_y, 1.82), (0.035, 0.022, 0.22), bevel=0.004)
        _add_cyl(bm_iron, (cx, side_y - 0.018, 1.82), (cx, side_y + 0.018, 1.82), 0.025, 0.025, segs=8)

    _link_mesh("r003_cast_iron_hardware", bm_iron, "cast_iron_dark", uv_scale=1.6, smooth=False)


if __name__ == "__main__":
    build()
