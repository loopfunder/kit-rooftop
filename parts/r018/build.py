"""
r018 — Brick Parapet Corner Pier & Lamp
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


def build():
    # 1. Grounded Stepped Limestone Base Plinth & Heavy Coping Cap (z = 0.0 .. 0.24 and 1.24 .. 1.42)
    bm_stone = bmesh.new()
    # Grounded plinth steps
    _add_box(bm_stone, (0.0, 0.0, 0.075), (0.98, 0.98, 0.15), bevel=0.014)
    _add_box(bm_stone, (0.0, 0.0, 0.195), (0.86, 0.86, 0.09), bevel=0.012)
    # Mid architectural limestone belt course
    _add_box(bm_stone, (0.0, 0.0, 0.52), (0.80, 0.80, 0.065), bevel=0.008)
    # Overhanging chamfered pier coping cap + upper lamp pedestal block
    _add_box(bm_stone, (0.0, 0.0, 1.28), (1.02, 1.02, 0.08), bevel=0.014)
    _add_box(bm_stone, (0.0, 0.0, 1.35), (0.88, 0.88, 0.06), bevel=0.012)
    _add_box(bm_stone, (0.0, 0.0, 1.40), (0.48, 0.48, 0.045), bevel=0.008)
    _link_mesh("r018_limestone_plinth_cap", bm_stone, "limestone_coping", uv_scale=1.15)

    # 2. Aged Red Brick Pier Shaft with Corner Pilasters & Soldier-Course Dentils
    bm_brick = bmesh.new()
    # Recessed inner brick core (z = 0.24 .. 1.24)
    _add_box(bm_brick, (0.0, 0.0, 0.74), (0.70, 0.70, 1.00), bevel=0.008)
    # 4 Raised corner brick pilasters framing recessed panels
    for sx in (-0.30, 0.30):
        for sy in (-0.30, 0.30):
            _add_box(bm_brick, (sx, sy, 0.74), (0.17, 0.17, 0.98), bevel=0.006)
    # Upper projecting dentil brick course below coping (z = 1.18)
    for k in range(5):
        off = -0.24 + k * 0.12
        for sy in (-0.365, 0.365):
            _add_box(bm_brick, (off, sy, 1.18), (0.065, 0.045, 0.08), bevel=0.004)
        for sx in (-0.365, 0.365):
            _add_box(bm_brick, (sx, off, 1.18), (0.045, 0.065, 0.08), bevel=0.004)
    _link_mesh("r018_aged_brick_pier", bm_brick, "aged_red_brick", uv_scale=1.15)

    # 3. Oxidized Copper Base Flashing, Coping Saddle & Carriage Lantern Pagoda Hood
    bm_cu = bmesh.new()
    # Copper base counter-flashing skirt around brick pier
    _add_box(bm_cu, (0.0, 0.0, 0.265), (0.81, 0.81, 0.05), bevel=0.004)
    # Tiered pyramidal copper lantern roof hood (z = 1.72 .. 1.94)
    _add_box(bm_cu, (0.0, 0.0, 1.725), (0.42, 0.42, 0.028), bevel=0.004)
    _add_cyl(bm_cu, (0.0, 0.0, 1.732), (0.0, 0.0, 1.84), 0.26, 0.07, segs=4)
    _add_cyl(bm_cu, (0.0, 0.0, 1.84), (0.0, 0.0, 1.88), 0.065, 0.050, segs=12)
    _add_cyl(bm_cu, (0.0, 0.0, 1.88), (0.0, 0.0, 1.95), 0.024, 0.005, segs=12)
    _link_mesh("r018_copper_flashing_hood", bm_cu, "oxidized_copper", uv_scale=1.5)

    # 4. Cast-Iron Carriage Lantern Base Pedestal, Corner Mullions & Scroll Brackets
    bm_iron = bmesh.new()
    # Lantern base flange + 4 anchor bolts
    _add_box(bm_iron, (0.0, 0.0, 1.435), (0.38, 0.38, 0.032), bevel=0.005)
    for sx in (-0.145, 0.145):
        for sy in (-0.145, 0.145):
            _add_cyl(bm_iron, (sx, sy, 1.445), (sx, sy, 1.475), 0.010, 0.010, segs=6)
    # Tapered pedestal neck & lower gallery frame + internal lantern socket stem
    _add_box(bm_iron, (0.0, 0.0, 1.47), (0.28, 0.28, 0.045), bevel=0.006)
    _add_cyl(bm_iron, (0.0, 0.0, 1.47), (0.0, 0.0, 1.53), 0.028, 0.028, segs=12)
    # 4 splayed corner mullions from gallery (0.125) to hood (0.165)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            p0 = (sx * 0.125, sy * 0.125, 1.49)
            p1 = (sx * 0.165, sy * 0.165, 1.72)
            _add_cyl(bm_iron, p0, p1, 0.014, 0.014, segs=8)
            # Small decorative scroll bracket outside lower pier lantern corner
            _add_cyl(bm_iron, (sx * 0.18, sy * 0.18, 1.44), (sx * 0.14, sy * 0.14, 1.56), 0.010, 0.010, segs=8)
    # Horizontal mid-cage crossbars
    for sy in (-0.145, 0.145):
        _add_box(bm_iron, (0.0, sy, 1.605), (0.29, 0.016, 0.016), bevel=0.002)
    for sx in (-0.145, 0.145):
        _add_box(bm_iron, (sx, 0.0, 1.605), (0.016, 0.29, 0.016), bevel=0.002)
    _link_mesh("r018_iron_lantern_frame", bm_iron, "cast_iron_dark", uv_scale=1.6)

    # 5. Frosted Skylight Glass Tapered Lantern Panes
    bm_glass = bmesh.new()
    # Solid tapered 4-sided glass diffuser frustum
    _add_cyl(bm_glass, (0.0, 0.0, 1.495), (0.0, 0.0, 1.715), 0.155, 0.205, segs=4)
    _link_mesh("r018_frosted_lantern_panes", bm_glass, "frosted_skylight_glass", uv_scale=1.5)

    # 6. Warm Tungsten Lantern Core Bulb
    bm_glow = bmesh.new()
    _add_cyl(bm_glow, (0.0, 0.0, 1.52), (0.0, 0.0, 1.56), 0.036, 0.036, segs=16)
    bmesh.ops.create_uvsphere(
        bm_glow,
        u_segments=18,
        v_segments=12,
        radius=0.068,
        matrix=Matrix.Translation((0.0, 0.0, 1.61)),
    )
    _link_mesh("r018_warm_lantern_core", bm_glow, "warm_lantern_glow", uv_scale=2.2, smooth=True)


if __name__ == "__main__":
    build()
