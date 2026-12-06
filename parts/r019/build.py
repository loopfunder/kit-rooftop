"""
r019 — Galvanized Spiral Ductwork Run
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


def _add_cyl(bm, p0, p1, r0, r1=None, segs=20, cap=True):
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


def _add_spiral_rib(bm, x0, x1, cz, radius, pitch=0.16, tube_r=0.009, segs_per_turn=18):
    """Add a continuous spiral-lock seam rib wrapping around a horizontal X-axis duct."""
    turns = (x1 - x0) / pitch
    steps = max(12, int(turns * segs_per_turn))
    pts = []
    for i in range(steps + 1):
        t = i / steps
        x = x0 + (x1 - x0) * t
        ang = 2.0 * math.pi * turns * t
        pts.append(Vector((x, radius * math.cos(ang), cz + radius * math.sin(ang))))
    for i in range(steps):
        _add_cyl(bm, pts[i], pts[i + 1], tube_r, tube_r, segs=6)


def build():
    # Horizontal duct centered along X at z = 0.72m, r = 0.24m; total length ~3.02m, width ~0.82m, height ~1.08m
    duct_z = 0.72
    duct_r = 0.24
    trapeze_xs = (-1.02, -0.18, 0.66)

    # 1. Grounded Limestone Sleeper Pads & Elbow Roof Curb (z = 0.0 .. 0.12)
    bm_stone = bmesh.new()
    for tx in trapeze_xs:
        for sy in (-0.30, 0.30):
            _add_box(bm_stone, (tx, sy, 0.045), (0.24, 0.22, 0.09), bevel=0.008)
    # Elbow vertical drop roof curb pad grounded at z = 0.0
    _add_box(bm_stone, (1.20, 0.0, 0.065), (0.64, 0.64, 0.13), bevel=0.012)
    _link_mesh("r019_limestone_sleepers", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Cast-Iron Trapeze H-Frame Struts, Top Crossbeams & Pipe Saddle Hangers
    bm_iron = bmesh.new()
    for tx in trapeze_xs:
        for sy in (-0.30, 0.30):
            # Baseplate + anchor bolts
            _add_box(bm_iron, (tx, sy, 0.100), (0.14, 0.14, 0.020), bevel=0.003)
            _add_box(bm_iron, (tx, sy, 0.59), (0.048, 0.048, 0.98), bevel=0.004)
            _add_box(bm_iron, (tx, sy, 1.08), (0.058, 0.058, 0.020), bevel=0.003)
        # Upper & lower Unistrut trapeze crossbars
        _add_box(bm_iron, (tx, 0.0, 1.03), (0.050, 0.68, 0.048), bevel=0.004)
        _add_box(bm_iron, (tx, 0.0, 0.42), (0.044, 0.64, 0.040), bevel=0.004)
        # Twin vertical hanger rods from upper crossbar down to pipe clamp ring
        for sy in (-0.27, 0.27):
            _add_cyl(bm_iron, (tx, sy, 0.72), (tx, sy, 1.03), 0.010, 0.010, segs=8)
        # Circular steel saddle hanger strap clamping around duct
        for k in range(20):
            a0 = (2.0 * math.pi * k) / 20.0
            a1 = (2.0 * math.pi * (k + 1)) / 20.0
            p0 = (tx, (duct_r + 0.018) * math.cos(a0), duct_z + (duct_r + 0.018) * math.sin(a0))
            p1 = (tx, (duct_r + 0.018) * math.cos(a1), duct_z + (duct_r + 0.018) * math.sin(a1))
            _add_cyl(bm_iron, p0, p1, 0.013, 0.013, segs=6)
    _link_mesh("r019_iron_trapeze_hangers", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Galvanized Steel Spiral-Seam Round Ductwork, Bolted Flanges & 90° Mitered Elbow Drop
    bm_galv = bmesh.new()
    # Main straight horizontal spiral duct (x = -1.36 .. +0.86)
    _add_cyl(bm_galv, (-1.36, 0.0, duct_z), (0.86, 0.0, duct_z), duct_r, duct_r, segs=28)
    # Raised spiral-lock seam rib wrapping along straight duct
    _add_spiral_rib(bm_galv, -1.32, 0.82, duct_z, duct_r + 0.004, pitch=0.18, tube_r=0.008, segs_per_turn=14)

    # Bolted intermediate companion flange rings + end-cap blind flange at x = -1.36
    for fx in (-1.36, -0.58, 0.24, 0.86):
        _add_cyl(bm_galv, (fx - 0.022, 0.0, duct_z), (fx + 0.022, 0.0, duct_z), duct_r + 0.042, duct_r + 0.042, segs=28)
    # End cap dome/collar on -X end
    _add_cyl(bm_galv, (-1.40, 0.0, duct_z), (-1.36, 0.0, duct_z), duct_r * 0.92, duct_r, segs=24)

    # Segmented 5-gore mitered 90° elbow curving down into roof curb at x = 1.20
    bend_cx, bend_cz = 0.86, 0.38
    bend_r = 0.34
    gore_steps = 5
    pts = []
    for i in range(gore_steps + 1):
        ang = math.pi * 0.5 * (1.0 - i / gore_steps)  # pi/2 (top) -> 0 (right)
        pts.append((bend_cx + bend_r * math.cos(ang), 0.0, bend_cz + bend_r * math.sin(ang)))
    for i in range(gore_steps):
        _add_cyl(bm_galv, pts[i], pts[i + 1], duct_r, duct_r, segs=24)
        bmesh.ops.create_uvsphere(bm_galv, u_segments=20, v_segments=12, radius=duct_r, matrix=Matrix.Translation(pts[i]))

    # Vertical drop into square galvanized roof curb (z = 0.13 .. 0.38)
    _add_cyl(bm_galv, (1.20, 0.0, 0.24), (1.20, 0.0, 0.39), duct_r, duct_r, segs=24)
    _add_box(bm_galv, (1.20, 0.0, 0.20), (0.56, 0.56, 0.14), bevel=0.008)
    _add_box(bm_galv, (1.20, 0.0, 0.275), (0.60, 0.60, 0.025), bevel=0.004)
    _link_mesh("r019_galvanized_spiral_duct", bm_galv, "galvanized_steel", uv_scale=1.15, smooth=True)

    # 4. Brushed Aluminum Flange Bolts, Damper Quadrant Handle & Inspection Door Latches
    bm_alu = bmesh.new()
    for fx in (-1.36, -0.58, 0.24, 0.86):
        for k in range(10):
            a = (2.0 * math.pi * k) / 10.0
            by = (duct_r + 0.026) * math.cos(a)
            bz = duct_z + (duct_r + 0.026) * math.sin(a)
            _add_cyl(bm_alu, (fx - 0.032, by, bz), (fx + 0.032, by, bz), 0.008, 0.008, segs=6)
    # Volume damper quadrant & lever handle on -Y duct side at x = -0.90
    _add_cyl(bm_alu, (-0.90, -duct_r + 0.01, duct_z), (-0.90, -duct_r - 0.04, duct_z), 0.055, 0.055, segs=14)
    _add_box(bm_alu, (-0.84, -duct_r - 0.045, duct_z + 0.04), (0.14, 0.016, 0.024), rot_mat=Matrix.Rotation(math.radians(32.0), 4, "Y"), bevel=0.002)
    # Rectangular airflow access door + latches at x = 0.02
    _add_box(bm_alu, (0.02, -duct_r - 0.012, duct_z), (0.28, 0.018, 0.18), bevel=0.004)
    _link_mesh("r019_aluminum_flange_hardware", bm_alu, "brushed_aluminum", uv_scale=1.9)

    # 5. Oxidized Copper Condensate Drain & Static-Pressure Sensor Tubing
    bm_cu = bmesh.new()
    _add_cyl(bm_cu, (0.48, -0.10, duct_z - duct_r), (0.48, -0.10, 0.14), 0.012, 0.012, segs=10)
    _add_cyl(bm_cu, (0.48, -0.10, 0.14), (0.62, -0.10, 0.14), 0.012, 0.012, segs=10)
    _add_box(bm_cu, (0.48, -0.10, duct_z - duct_r + 0.01), (0.045, 0.045, 0.030), bevel=0.003)
    _link_mesh("r019_copper_condensate_drain", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)


if __name__ == "__main__":
    build()
