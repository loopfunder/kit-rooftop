"""
r020 — Cast-Iron Rooftop Bollard Lantern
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


def _add_louver_cone_ring(bm, z_bot, r_out, r_in, height=0.022, thick=0.008, segs=28):
    """Add a downward-angled glare-shield louver ring around Z axis."""
    z_top = z_bot + height
    r_i_bot = r_in
    r_o_bot = r_out
    r_i_top = r_in - 0.014
    r_o_top = r_out - 0.022
    v_ib, v_ob, v_it, v_ot = [], [], [], []
    for k in range(segs):
        a = (2.0 * math.pi * k) / segs
        ca, sa = math.cos(a), math.sin(a)
        v_ib.append(bm.verts.new((r_i_bot * ca, r_i_bot * sa, z_bot)))
        v_ob.append(bm.verts.new((r_o_bot * ca, r_o_bot * sa, z_bot)))
        v_it.append(bm.verts.new((r_i_top * ca, r_i_top * sa, z_top + thick)))
        v_ot.append(bm.verts.new((r_o_top * ca, r_o_top * sa, z_top)))
    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((v_ob[k], v_ob[kn], v_ot[kn], v_ot[k]))
        bm.faces.new((v_ot[k], v_ot[kn], v_it[kn], v_it[k]))
        bm.faces.new((v_it[k], v_it[kn], v_ib[kn], v_ib[k]))
        bm.faces.new((v_ib[k], v_ib[kn], v_ob[kn], v_ob[k]))


def build():
    # 1. Grounded Chamfered Limestone Base Collar (z = 0.0 .. 0.10)
    bm_stone = bmesh.new()
    _add_box(bm_stone, (0.0, 0.0, 0.045), (0.40, 0.40, 0.09), bevel=0.012)
    _add_cyl(bm_stone, (0.0, 0.0, 0.085), (0.0, 0.0, 0.115), 0.175, 0.165, segs=24)
    _link_mesh("r020_limestone_collar", bm_stone, "limestone_coping", uv_scale=1.4)

    # 2. Cast-Iron Fluted Column, Stacked Louver Rings, Head Struts & Domed Top Cap
    bm_iron = bmesh.new()
    # Circular anchor flange + 6 perimeter hex bolts
    _add_cyl(bm_iron, (0.0, 0.0, 0.115), (0.0, 0.0, 0.145), 0.155, 0.150, segs=24)
    for k in range(6):
        a = (2.0 * math.pi * k) / 6.0
        _add_cyl(bm_iron, (0.130 * math.cos(a), 0.130 * math.sin(a), 0.14), (0.130 * math.cos(a), 0.130 * math.sin(a), 0.165), 0.009, 0.009, segs=6)

    # Fluted main cylindrical bollard shaft (z = 0.145 .. 0.64)
    _add_cyl(bm_iron, (0.0, 0.0, 0.145), (0.0, 0.0, 0.64), 0.108, 0.102, segs=28)
    for k in range(12):
        a = (2.0 * math.pi * k) / 12.0
        _add_cyl(bm_iron, (0.108 * math.cos(a), 0.108 * math.sin(a), 0.18), (0.102 * math.cos(a), 0.102 * math.sin(a), 0.61), 0.009, 0.008, segs=6)
    # Shoulder gallery collar ring
    _add_cyl(bm_iron, (0.0, 0.0, 0.625), (0.0, 0.0, 0.660), 0.122, 0.124, segs=28)

    # 4 Vertical head frame struts holding the stacked louver rings & dome cap
    for k in range(4):
        a = k * math.pi * 0.5 + math.radians(45.0)
        ca, sa = math.cos(a), math.sin(a)
        _add_cyl(bm_iron, (0.108 * ca, 0.108 * sa, 0.65), (0.108 * ca, 0.108 * sa, 0.94), 0.011, 0.011, segs=8)

    # 5 Stacked conical glare-shield louver rings (z = 0.68 .. 0.90)
    for lz in (0.68, 0.735, 0.79, 0.845, 0.90):
        _add_louver_cone_ring(bm_iron, lz, r_out=0.132, r_in=0.102, height=0.020, thick=0.007, segs=28)

    # Domed cast-iron weather cap + turned top finial (z = 0.935 .. 1.04)
    _add_cyl(bm_iron, (0.0, 0.0, 0.935), (0.0, 0.0, 0.975), 0.135, 0.115, segs=28)
    _add_cyl(bm_iron, (0.0, 0.0, 0.975), (0.0, 0.0, 1.015), 0.115, 0.045, segs=28)
    _add_cyl(bm_iron, (0.0, 0.0, 1.015), (0.0, 0.0, 1.045), 0.028, 0.010, segs=16)
    _link_mesh("r020_iron_bollard_body", bm_iron, "cast_iron_dark", uv_scale=1.6, smooth=True)

    # 3. Brushed Aluminum Service Access Cover & Inner Down-Reflector Cone
    bm_alu = bmesh.new()
    _add_box(bm_alu, (0.0, -0.105, 0.34), (0.075, 0.014, 0.14), bevel=0.003)
    for sz in (0.285, 0.395):
        _add_cyl(bm_alu, (0.0, -0.112, sz), (0.0, -0.118, sz), 0.005, 0.005, segs=6)
    # Inner reflector cone under top cap
    _add_cyl(bm_alu, (0.0, 0.0, 0.90), (0.0, 0.0, 0.935), 0.045, 0.095, segs=24)
    _link_mesh("r020_aluminum_trim", bm_alu, "brushed_aluminum", uv_scale=2.0, smooth=True)

    # 4. Frosted Skylight Glass Cylindrical Diffuser Sleeve
    bm_glass = bmesh.new()
    _add_cyl(bm_glass, (0.0, 0.0, 0.66), (0.0, 0.0, 0.935), 0.092, 0.092, segs=28)
    _link_mesh("r020_frosted_diffuser_sleeve", bm_glass, "frosted_skylight_glass", uv_scale=1.6, smooth=True)

    # 5. Warm Tungsten Core Lamp Inside Diffuser
    bm_glow = bmesh.new()
    _add_cyl(bm_glow, (0.0, 0.0, 0.68), (0.0, 0.0, 0.89), 0.056, 0.056, segs=22)
    bmesh.ops.create_uvsphere(
        bm_glow,
        u_segments=18,
        v_segments=10,
        radius=0.056,
        matrix=Matrix.Translation((0.0, 0.0, 0.89)),
    )
    _link_mesh("r020_warm_tungsten_core", bm_glow, "warm_lantern_glow", uv_scale=2.2, smooth=True)


if __name__ == "__main__":
    build()
