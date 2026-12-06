"""
r012 — Weatherproof Conduit Junction Box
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


def _add_elbow(bm, center, r_bend, r_tube, axis_u, axis_v, a0, a1, steps=12, segs=14):
    """Sweep a circular conduit elbow arc in the plane spanned by (axis_u, axis_v)."""
    u = Vector(axis_u).normalized()
    v = Vector(axis_v).normalized()
    c = Vector(center)
    pts = [c + (u * math.cos(a0 + (a1 - a0) * i / steps) + v * math.sin(a0 + (a1 - a0) * i / steps)) * r_bend for i in range(steps + 1)]
    for i in range(steps):
        _add_cyl(bm, pts[i], pts[i + 1], r_tube, r_tube, segs=segs)


def build():
    # 1. Grounded Chamfered Limestone Equipment Pad (z = 0.0 .. 0.10)
    bm_stone = bmesh.new()
    _add_box(bm_stone, (0.0, 0.0, 0.05), (0.78, 0.54, 0.10), bevel=0.012)
    _link_mesh("r012_limestone_pad", bm_stone, "limestone_coping", uv_scale=1.3)

    # 2. Cast-Iron Stanchion Frame & Weatherproof NEMA 4X Disconnect Enclosure
    bm_iron = bmesh.new()
    # Twin vertical stanchion posts at x = +/- 0.25, y = +0.06
    for sx in (-0.25, 0.25):
        _add_box(bm_iron, (sx, 0.06, 0.115), (0.14, 0.14, 0.030), bevel=0.004)
        for ox in (-0.045, 0.045):
            for oy in (-0.045, 0.045):
                _add_cyl(bm_iron, (sx + ox, 0.06 + oy, 0.125), (sx + ox, 0.06 + oy, 0.150), 0.008, 0.008, segs=6)
        _add_box(bm_iron, (sx, 0.06, 0.68), (0.052, 0.052, 1.12), bevel=0.004)
        # Post cap
        _add_box(bm_iron, (sx, 0.06, 1.25), (0.062, 0.062, 0.020), bevel=0.003)
        # Diagonal brace struts
        _add_cyl(bm_iron, (sx, -0.14, 0.10), (sx, 0.06, 0.42), 0.014, 0.014, segs=8)
        _add_box(bm_iron, (sx, -0.14, 0.108), (0.08, 0.08, 0.018), bevel=0.003)

    # Heavy NEMA 4X cast-iron enclosure box (0.44 x 0.24 x 0.56m, z = 0.56 .. 1.12)
    _add_box(bm_iron, (0.0, -0.08, 0.84), (0.44, 0.24, 0.56), bevel=0.010)
    # Sloped top rain hood overhanging front door
    _add_box(bm_iron, (0.0, -0.09, 1.135), (0.47, 0.28, 0.032), rot_mat=Matrix.Rotation(math.radians(8.0), 4, "X"), bevel=0.005)
    # Recessed gasketed front door leaf
    _add_box(bm_iron, (0.0, -0.205, 0.84), (0.40, 0.026, 0.51), bevel=0.006)
    # Raised panel ribbing on door
    _add_box(bm_iron, (0.0, -0.220, 0.84), (0.32, 0.012, 0.41), bevel=0.004)
    # 3 Heavy barrel hinges on left edge (-X)
    for hz in (0.66, 0.84, 1.02):
        _add_cyl(bm_iron, (-0.215, -0.208, hz - 0.028), (-0.215, -0.208, hz + 0.028), 0.012, 0.012, segs=10)
    # 2 Quarter-turn clamp latches on right edge (+X)
    for lz in (0.72, 0.96):
        _add_box(bm_iron, (0.215, -0.205, lz), (0.035, 0.032, 0.045), bevel=0.004)

    # Side rotary disconnect handle mechanism on +X side wall
    _add_box(bm_iron, (0.235, -0.08, 0.94), (0.035, 0.09, 0.11), bevel=0.004)
    _add_cyl(bm_iron, (0.25, -0.08, 0.94), (0.29, -0.08, 0.94), 0.016, 0.016, segs=10)
    _add_box(bm_iron, (0.29, -0.12, 0.99), (0.026, 0.032, 0.14), rot_mat=Matrix.Rotation(math.radians(32.0), 4, "X"), bevel=0.004)
    _link_mesh("r012_iron_stanchion_nema", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Brushed Aluminum Twin Rigid Conduit Risers, Couplings, Elbows & Spec Plate
    bm_alu = bmesh.new()
    # Left & Right rigid conduit risers entering bottom of enclosure and extending above as mast
    for rx, r_rad in ((-0.12, 0.024), (0.12, 0.020)):
        # Bottom slab entry stub + elbow up into enclosure
        _add_cyl(bm_alu, (rx, -0.10, 0.10), (rx, -0.10, 0.56), r_rad, r_rad, segs=16)
        # Cast Myers hub & threaded coupling collar
        _add_cyl(bm_alu, (rx, -0.10, 0.53), (rx, -0.10, 0.57), r_rad * 1.45, r_rad * 1.45, segs=12)
        _add_cyl(bm_alu, (rx, -0.10, 0.30), (rx, -0.10, 0.34), r_rad * 1.30, r_rad * 1.30, segs=12)
        # Base escutcheon ring on pad
        _add_cyl(bm_alu, (rx, -0.10, 0.10), (rx, -0.10, 0.125), r_rad * 1.65, r_rad * 1.55, segs=16)

    # Tall top rigid conduit riser from top of box up to weatherhead at z = 1.32
    _add_cyl(bm_alu, (-0.11, -0.08, 1.12), (-0.11, -0.08, 1.29), 0.026, 0.026, segs=16)
    _add_cyl(bm_alu, (-0.11, -0.08, 1.12), (-0.11, -0.08, 1.16), 0.038, 0.038, segs=14)
    # Second side conduit sweeping out the right side & dropping to pad
    _add_cyl(bm_alu, (0.22, -0.08, 0.72), (0.29, -0.08, 0.72), 0.018, 0.018, segs=14)
    _add_elbow(bm_alu, (0.29, -0.08, 0.65), 0.07, 0.018, (0, 0, 1), (1, 0, 0), 0.0, math.pi * 0.5, steps=10, segs=12)
    _add_cyl(bm_alu, (0.36, -0.08, 0.65), (0.36, -0.08, 0.10), 0.018, 0.018, segs=14)
    _add_cyl(bm_alu, (0.36, -0.08, 0.10), (0.36, -0.08, 0.125), 0.028, 0.028, segs=14)

    # Brushed aluminum nameplate & danger bezel on front door
    _add_box(bm_alu, (0.0, -0.228, 0.96), (0.18, 0.008, 0.07), bevel=0.002)
    _add_box(bm_alu, (0.0, -0.228, 0.74), (0.12, 0.008, 0.045), bevel=0.002)
    _link_mesh("r012_aluminum_conduit_risers", bm_alu, "brushed_aluminum", uv_scale=1.8, smooth=True)

    # 4. Galvanized Steel Strut Crossbars, Conduit Clamps & Weatherhead Cap
    bm_galv = bmesh.new()
    for cz in (0.34, 0.68, 1.00, 1.20):
        _add_box(bm_galv, (0.0, 0.03, cz), (0.56, 0.042, 0.042), bevel=0.004)
    # Strut U-clamps securing lower conduits
    for rx in (-0.12, 0.12):
        _add_box(bm_galv, (rx, -0.04, 0.34), (0.068, 0.11, 0.032), bevel=0.003)
    # Top conduit weatherhead hood at z = 1.29 .. 1.35
    _add_cyl(bm_galv, (-0.11, -0.08, 1.28), (-0.11, -0.08, 1.34), 0.042, 0.028, segs=14)
    _add_box(bm_galv, (-0.11, -0.11, 1.31), (0.065, 0.065, 0.055), bevel=0.005)
    _link_mesh("r012_galvanized_strut_channels", bm_galv, "galvanized_steel", uv_scale=1.7)

    # 5. Oxidized Copper Grounding Bus Lug & Braided Bonding Jumper
    bm_cu = bmesh.new()
    _add_box(bm_cu, (-0.23, -0.04, 0.42), (0.030, 0.07, 0.09), bevel=0.003)
    _add_cyl(bm_cu, (-0.23, -0.04, 0.42), (-0.23, -0.04, 0.12), 0.008, 0.008, segs=8)
    _add_box(bm_cu, (-0.23, -0.04, 0.115), (0.045, 0.045, 0.030), bevel=0.003)
    _link_mesh("r012_copper_ground_lug", bm_cu, "oxidized_copper", uv_scale=2.2)


if __name__ == "__main__":
    build()
