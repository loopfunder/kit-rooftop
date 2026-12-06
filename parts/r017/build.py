"""
r017 — Weathered Timber Parapet Bench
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


def _add_cyl(bm, p0, p1, r0, r1=None, segs=12, cap=True):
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


def build():
    # Bench max_width_x = 2.2m, max_depth_z = 0.8m, max_height_y = 0.7m
    leg_xs = (-0.78, 0.0, 0.78)

    # 1. Grounded Limestone Foot Pads (z = 0.0 .. 0.05)
    bm_stone = bmesh.new()
    for lx in leg_xs:
        _add_box(bm_stone, (lx, 0.02, 0.025), (0.24, 0.42, 0.05), bevel=0.008)
    _link_mesh("r017_limestone_footpads", bm_stone, "limestone_coping", uv_scale=1.3)

    # 2. Cast-Iron Cantilevered Leg Brackets, Under-Seat Spine & Armrests
    bm_iron = bmesh.new()
    for lx in leg_xs:
        # Bolted baseplate
        _add_box(bm_iron, (lx, 0.02, 0.060), (0.16, 0.34, 0.020), bevel=0.003)
        for ox in (-0.055, 0.055):
            for oy in (-0.12, 0.12):
                _add_cyl(bm_iron, (lx + ox, 0.02 + oy, 0.068), (lx + ox, 0.02 + oy, 0.092), 0.008, 0.008, segs=6)
        # Cantilevered upright pedestal leg + forward/rear seat cantilever arms
        _add_box(bm_iron, (lx, 0.08, 0.23), (0.055, 0.11, 0.32), bevel=0.005)
        _add_box(bm_iron, (lx, -0.02, 0.385), (0.048, 0.50, 0.048), bevel=0.005)
        # Diagonal cantilever gusset under front seat overhang
        _add_cyl(bm_iron, (lx, 0.04, 0.16), (lx, -0.22, 0.37), 0.016, 0.014, segs=10)
        # Rear angled backrest support bracket (stays <= 0.65m height)
        rot_bk = Matrix.Rotation(math.radians(74.0), 4, "X")
        _add_box(bm_iron, (lx, 0.25, 0.51), (0.044, 0.28, 0.036), rot_mat=rot_bk, bevel=0.004)

    # Continuous longitudinal steel under-seat box beam
    _add_box(bm_iron, (0.0, 0.04, 0.35), (1.72, 0.075, 0.065), bevel=0.005)

    # Sculpted outer cast-iron armrests at ends (+/- 0.99m)
    for sx in (-0.98, 0.98):
        _add_box(bm_iron, (sx, -0.04, 0.48), (0.042, 0.46, 0.032), bevel=0.005)
        _add_box(bm_iron, (sx, -0.21, 0.43), (0.040, 0.045, 0.11), bevel=0.004)
        _add_box(bm_iron, (sx, 0.16, 0.45), (0.040, 0.045, 0.13), bevel=0.004)
    _link_mesh("r017_iron_cantilever_legs", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Weathered Cedar Contoured Seat & Backrest Slats (length 2.08m)
    bm_cedar = bmesh.new()
    # 6 thick contoured seat slats (front bullnose slat slightly dipped)
    for i in range(6):
        sy = -0.235 + i * 0.088
        sz = 0.415 if i > 0 else 0.402
        rot_s = Matrix.Rotation(math.radians(-16.0), 4, "X") if i == 0 else Matrix.Identity(4)
        _add_box(bm_cedar, (0.0, sy, sz), (2.06, 0.074, 0.036), rot_mat=rot_s, bevel=0.006)
    # 3 thicker angled backrest slats (z = 0.48 .. 0.65)
    rot_back = Matrix.Rotation(math.radians(74.0), 4, "X")
    back_up = (rot_back.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    back_norm = (rot_back.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    back_origin = Vector((0.0, 0.24, 0.51))
    for i in range(3):
        off = -0.065 + i * 0.082
        p = back_origin + back_up * off - back_norm * 0.026
        _add_box(bm_cedar, p, (2.06, 0.068, 0.032), rot_mat=rot_back, bevel=0.006)
    _link_mesh("r017_cedar_bench_slats", bm_cedar, "weathered_cedar", uv_scale=1.1)

    # 4. Brushed Aluminum Carriage Bolts Across All Slats
    bm_alu = bmesh.new()
    for lx in leg_xs:
        for i in range(6):
            sy = -0.235 + i * 0.088
            sz = (0.415 if i > 0 else 0.402) + 0.018
            for ox in (-0.018, 0.018):
                _add_cyl(bm_alu, (lx + ox, sy, sz), (lx + ox, sy, sz + 0.008), 0.007, 0.005, segs=8)
        for i in range(3):
            off = -0.065 + i * 0.082
            p = back_origin + back_up * off - back_norm * 0.042
            for ox in (-0.018, 0.018):
                _add_cyl(bm_alu, p + Vector((ox, 0.0, 0.0)), p + Vector((ox, -0.009, 0.003)), 0.007, 0.005, segs=8)
    _link_mesh("r017_aluminum_carriage_bolts", bm_alu, "brushed_aluminum", uv_scale=2.2)

    # 5. Oxidized Copper End-Grain Trim Caps on Armrests & Bench Ends
    bm_cu = bmesh.new()
    for sx in (-1.038, 1.038):
        _add_box(bm_cu, (sx, -0.02, 0.415), (0.016, 0.48, 0.042), bevel=0.003)
    for sx in (-0.98, 0.98):
        _add_box(bm_cu, (sx, -0.275, 0.48), (0.046, 0.020, 0.036), bevel=0.003)
    _link_mesh("r017_copper_end_trim", bm_cu, "oxidized_copper", uv_scale=2.0)


if __name__ == "__main__":
    build()
