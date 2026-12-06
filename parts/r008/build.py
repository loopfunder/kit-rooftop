"""
r008 — Slatted Cedar Rooftop Deck Chair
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
    # Seat geometry: faces -Y (front), leans back toward +Y
    seat_slope = math.radians(-11.0)
    back_slope = math.radians(67.0)
    rot_seat = Matrix.Rotation(seat_slope, 4, "X")
    rot_back = Matrix.Rotation(back_slope, 4, "X")

    # 1. Grounded Non-Slip Limestone Foot Pads (z = 0.0 .. 0.028)
    bm_stone = bmesh.new()
    for sx in (-0.36, 0.36):
        for sy in (-0.39, 0.39):
            _add_box(bm_stone, (sx, sy, 0.014), (0.14, 0.14, 0.028), bevel=0.004)
    _link_mesh("r008_limestone_pads", bm_stone, "limestone_coping", uv_scale=1.6)

    # 2. Cast-Iron Sled Runners, Side Stringers, Armrest Uprights & Cross-Bracing
    bm_iron = bmesh.new()
    for sx in (-0.36, 0.36):
        # Grounded sled runner rail
        _add_box(bm_iron, (sx, 0.0, 0.044), (0.036, 0.90, 0.032), bevel=0.004)
        # Front upright leg -> armrest front support
        _add_box(bm_iron, (sx, -0.35, 0.30), (0.034, 0.040, 0.51), bevel=0.004)
        # Rear upright leg -> backrest lower pivot
        _add_box(bm_iron, (sx, 0.25, 0.17), (0.034, 0.040, 0.25), bevel=0.004)
        # Diagonal gusset under seat
        _add_cyl(bm_iron, (sx, -0.34, 0.06), (sx, 0.22, 0.26), 0.014, 0.014, segs=10)
        # Armrest support bracket from rear leg up to armrest rear
        _add_cyl(bm_iron, (sx, 0.25, 0.28), (sx, 0.22, 0.54), 0.015, 0.015, segs=10)
        # Angled seat side stringer bar
        _add_box(bm_iron, (sx * 0.90, -0.05, 0.33), (0.028, 0.64, 0.042), rot_mat=rot_seat, bevel=0.004)
        # Angled backrest side stringer bar
        _add_box(bm_iron, (sx * 0.90, 0.33, 0.57), (0.028, 0.62, 0.042), rot_mat=rot_back, bevel=0.004)

    # Cross-stretchers joining left and right frames & stringers
    _add_box(bm_iron, (0.0, -0.35, 0.12), (0.72, 0.032, 0.032), bevel=0.004)
    _add_box(bm_iron, (0.0, 0.25, 0.12), (0.72, 0.032, 0.032), bevel=0.004)
    _add_box(bm_iron, (0.0, 0.22, 0.34), (0.72, 0.030, 0.030), bevel=0.004)
    # Reclining ratchet notched brace bar behind backrest (anchored to sled runners & backrest stringers)
    _add_cyl(bm_iron, (-0.36, 0.42, 0.044), (-0.324, 0.292, 0.48), 0.011, 0.011, segs=8)
    _add_cyl(bm_iron, (0.36, 0.42, 0.044), (0.324, 0.292, 0.48), 0.011, 0.011, segs=8)
    _add_cyl(bm_iron, (-0.335, 0.292, 0.48), (0.335, 0.292, 0.48), 0.012, 0.012, segs=10)
    _link_mesh("r008_iron_sled_frame", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Weathered Cedar Contoured Seat Slats, Backrest Slats & Wide Armrests
    bm_cedar = bmesh.new()
    # 7 contoured seat slats
    seat_center = Vector((0.0, -0.05, 0.355))
    seat_fwd = (rot_seat.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    seat_up = (rot_seat.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    for i in range(7):
        off = -0.27 + i * 0.088
        drop = -0.024 if i == 0 else (-0.008 if i == 1 else 0.0)
        p = seat_center + seat_fwd * off + seat_up * drop
        slat_rot = rot_seat @ (Matrix.Rotation(math.radians(-18.0), 4, "X") if i == 0 else Matrix.Identity(4))
        _add_box(bm_cedar, p, (0.68, 0.072, 0.024), rot_mat=slat_rot, bevel=0.004)

    # 8 backrest slats
    back_center = Vector((0.0, 0.33, 0.57))
    back_up_dir = (rot_back.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    back_norm = (rot_back.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    for i in range(8):
        off = -0.24 + i * 0.074
        p = back_center + back_up_dir * off - back_norm * 0.018
        _add_box(bm_cedar, p, (0.66, 0.060, 0.022), rot_mat=rot_back, bevel=0.004)

    # Wide sculpted cedar armrests
    for sx in (-0.36, 0.36):
        _add_box(bm_cedar, (sx, -0.06, 0.555), (0.095, 0.64, 0.028), bevel=0.006)
    _link_mesh("r008_cedar_slats", bm_cedar, "weathered_cedar", uv_scale=1.4)

    # 4. Brushed Aluminum Carriage Bolts & Pivot Pins
    bm_alu = bmesh.new()
    for i in range(7):
        off = -0.27 + i * 0.088
        drop = -0.024 if i == 0 else (-0.008 if i == 1 else 0.0)
        slat_rot3 = (rot_seat @ (Matrix.Rotation(math.radians(-18.0), 4, "X") if i == 0 else Matrix.Identity(4))).to_3x3()
        p = seat_center + seat_fwd * off + seat_up * drop
        bolt_n = slat_rot3 @ Vector((0.0, 0.0, 1.0))
        p_b0 = p + bolt_n * 0.008
        p_b1 = p + bolt_n * 0.020
        for sx in (-0.30, 0.30):
            _add_cyl(bm_alu, p_b0 + Vector((sx, 0.0, 0.0)), p_b1 + Vector((sx, 0.0, 0.0)), 0.009, 0.007, segs=8)
    for i in range(8):
        off = -0.24 + i * 0.074
        p = back_center + back_up_dir * off - back_norm * 0.031
        for sx in (-0.29, 0.29):
            _add_cyl(bm_alu, p + Vector((sx, 0.0, 0.0)), p + Vector((sx, -0.010, 0.004)), 0.008, 0.006, segs=8)
    for sx in (-0.385, 0.385):
        _add_cyl(bm_alu, (sx, 0.25, 0.28), (sx * 0.82, 0.25, 0.28), 0.012, 0.012, segs=10)
    _link_mesh("r008_aluminum_fasteners", bm_alu, "brushed_aluminum", uv_scale=2.0)

    # 5. Oxidized Copper Armrest Tip Caps
    bm_cu = bmesh.new()
    for sx in (-0.36, 0.36):
        _add_box(bm_cu, (sx, -0.378, 0.555), (0.098, 0.024, 0.032), bevel=0.004)
    _link_mesh("r008_copper_armrest_caps", bm_cu, "oxidized_copper", uv_scale=2.0)


if __name__ == "__main__":
    build()
