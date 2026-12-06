"""
r007 — Cast-Iron String Light Stanchion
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


def _add_torus_ring(bm, center, r_major, r_minor, maj_segs=24, min_segs=10, axis="Z"):
    cx, cy, cz = center
    rings = []
    for i in range(maj_segs):
        a = (2.0 * math.pi * i) / maj_segs
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(min_segs):
            b = (2.0 * math.pi * j) / min_segs
            cb, sb = math.cos(b), math.sin(b)
            rad = r_major + r_minor * cb
            if axis == "Z":
                pt = (cx + rad * ca, cy + rad * sa, cz + r_minor * sb)
            elif axis == "Y":
                pt = (cx + rad * ca, cy + r_minor * sb, cz + rad * sa)
            else:
                pt = (cx + r_minor * sb, cy + rad * ca, cz + rad * sa)
            ring.append(bm.verts.new(pt))
        rings.append(ring)
    for i in range(maj_segs):
        inext = (i + 1) % maj_segs
        for j in range(min_segs):
            jnext = (j + 1) % min_segs
            bm.faces.new((rings[i][j], rings[inext][j], rings[inext][jnext], rings[i][jnext]))


def build():
    # 1. Grounded Chamfered Limestone Plinth (z = 0.0 .. 0.26)
    bm_stone = bmesh.new()
    _add_box(bm_stone, (0.0, 0.0, 0.09), (0.62, 0.62, 0.18), bevel=0.015)
    _add_box(bm_stone, (0.0, 0.0, 0.21), (0.50, 0.50, 0.08), bevel=0.012)
    _add_box(bm_stone, (0.0, 0.0, 0.255), (0.40, 0.40, 0.03), bevel=0.006)
    _link_mesh("r007_limestone_plinth", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Cast-Iron Fluted Stanchion Post, Cross-Arm Brackets, Guy Eyelets & Lantern Cage
    bm_iron = bmesh.new()
    # Heavy bolted base flange
    _add_box(bm_iron, (0.0, 0.0, 0.285), (0.32, 0.32, 0.035), bevel=0.005)
    for sx in (-0.115, 0.115):
        for sy in (-0.115, 0.115):
            _add_cyl(bm_iron, (sx, sy, 0.295), (sx, sy, 0.335), 0.014, 0.014, segs=8)
    # 4 base gusset ribs
    for k in range(4):
        a = k * math.pi * 0.5
        rot_z = Matrix.Rotation(a, 4, "Z")
        _add_box(bm_iron, (0.105 * math.cos(a), 0.105 * math.sin(a), 0.37), (0.08, 0.024, 0.15), rot_mat=rot_z, bevel=0.003)

    # Fluted octagonal lower pedestal (z = 0.30 .. 0.92)
    _add_cyl(bm_iron, (0.0, 0.0, 0.30), (0.0, 0.0, 0.88), 0.095, 0.072, segs=16)
    for k in range(12):
        a = (2.0 * math.pi * k) / 12.0
        _add_cyl(bm_iron, (0.088 * math.cos(a), 0.088 * math.sin(a), 0.34), (0.068 * math.cos(a), 0.068 * math.sin(a), 0.86), 0.010, 0.008, segs=6)
    # Decorative torus collars
    for cz, rm in ((0.32, 0.105), (0.88, 0.088), (0.94, 0.074), (1.78, 0.062), (2.34, 0.056)):
        _add_torus_ring(bm_iron, (0.0, 0.0, cz), rm, 0.016, maj_segs=24, min_segs=10, axis="Z")

    # Tapered upper cast-iron mast (z = 0.88 .. 2.48)
    _add_cyl(bm_iron, (0.0, 0.0, 0.88), (0.0, 0.0, 2.44), 0.062, 0.044, segs=20)

    # Cross-arm brackets at z = 2.34 (spanning along X to +/-0.34m) + diagonal braces
    _add_box(bm_iron, (0.0, 0.0, 2.34), (0.68, 0.055, 0.048), bevel=0.006)
    for sx in (-1.0, 1.0):
        _add_cyl(bm_iron, (0.0, 0.0, 2.08), (sx * 0.27, 0.0, 2.33), 0.014, 0.014, segs=10)
        # Tension guy eyelet rings at cross-arm tips
        _add_torus_ring(bm_iron, (sx * 0.31, 0.0, 2.292), 0.026, 0.008, maj_segs=18, min_segs=8, axis="Y")
        # Decorative scrolled finial tip
        _add_cyl(bm_iron, (sx * 0.34, 0.0, 2.34), (sx * 0.37, 0.0, 2.34), 0.022, 0.006, segs=10)

    # Top string-line guy eyelet ring below lantern base
    _add_torus_ring(bm_iron, (0.0, 0.07, 2.36), 0.024, 0.007, maj_segs=16, min_segs=8, axis="X")
    _add_torus_ring(bm_iron, (0.0, -0.07, 2.36), 0.024, 0.007, maj_segs=16, min_segs=8, axis="X")

    # Lantern gallery base, protective 6-rib cage & stepped pagoda cap (z = 2.42 .. 2.90)
    _add_cyl(bm_iron, (0.0, 0.0, 2.42), (0.0, 0.0, 2.48), 0.068, 0.125, segs=20)
    _add_cyl(bm_iron, (0.0, 0.0, 2.48), (0.0, 0.0, 2.51), 0.135, 0.135, segs=20)
    _add_torus_ring(bm_iron, (0.0, 0.0, 2.63), 0.145, 0.008, maj_segs=24, min_segs=8, axis="Z")
    for k in range(6):
        a = (2.0 * math.pi * k) / 6.0
        ca, sa = math.cos(a), math.sin(a)
        _add_cyl(bm_iron, (0.125 * ca, 0.125 * sa, 2.50), (0.142 * ca, 0.142 * sa, 2.63), 0.008, 0.008, segs=8)
        _add_cyl(bm_iron, (0.142 * ca, 0.142 * sa, 2.63), (0.115 * ca, 0.115 * sa, 2.75), 0.008, 0.008, segs=8)
    # Lantern conical weather cap, finial spire & internal pendant socket stem
    _add_cyl(bm_iron, (0.0, 0.0, 2.74), (0.0, 0.0, 2.83), 0.155, 0.045, segs=24)
    _add_cyl(bm_iron, (0.0, 0.0, 2.83), (0.0, 0.0, 2.90), 0.028, 0.006, segs=14)
    _add_cyl(bm_iron, (0.0, 0.0, 2.685), (0.0, 0.0, 2.755), 0.022, 0.022, segs=12)
    _link_mesh("r007_iron_stanchion_post", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Brushed Aluminum Weatherproof Junction Box, Conduit Glands & Reflector Ring
    bm_alu = bmesh.new()
    _add_box(bm_alu, (0.0, -0.095, 1.38), (0.11, 0.075, 0.16), bevel=0.006)
    _add_box(bm_alu, (0.0, -0.134, 1.38), (0.09, 0.012, 0.13), bevel=0.003)
    # Strain relief cable glands & clamping collars
    _add_cyl(bm_alu, (0.0, -0.095, 1.46), (0.0, -0.095, 1.51), 0.016, 0.014, segs=10)
    _add_cyl(bm_alu, (0.0, -0.095, 1.25), (0.0, -0.095, 1.30), 0.016, 0.014, segs=10)
    _add_cyl(bm_alu, (0.0, 0.0, 1.34), (0.0, 0.0, 1.42), 0.064, 0.064, segs=18)
    _add_cyl(bm_alu, (0.0, 0.0, 2.72), (0.0, 0.0, 2.75), 0.125, 0.145, segs=24)
    _link_mesh("r007_aluminum_hardware", bm_alu, "brushed_aluminum", uv_scale=1.8, smooth=True)

    # 4. Frosted Skylight Glass Outer Diffuser Globe
    bm_glass = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_glass,
        u_segments=24,
        v_segments=14,
        radius=0.116,
        matrix=Matrix.Translation((0.0, 0.0, 2.625)),
    )
    _link_mesh("r007_frosted_lantern_lens", bm_glass, "frosted_skylight_glass", uv_scale=1.5, smooth=True)

    # 5. Warm Tungsten Lantern Globe Core
    bm_glow = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_glow,
        u_segments=20,
        v_segments=12,
        radius=0.076,
        matrix=Matrix.Translation((0.0, 0.0, 2.625)),
    )
    _link_mesh("r007_warm_tungsten_globe", bm_glow, "warm_lantern_glow", uv_scale=2.0, smooth=True)


if __name__ == "__main__":
    build()
