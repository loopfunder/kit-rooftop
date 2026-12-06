"""
r016 — Red Iron Rooftop Fire Standpipe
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


def _add_torus_ring(bm, center, r_major, r_minor, maj_segs=24, min_segs=10):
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
            ring.append(bm.verts.new((cx + rad * ca, cy + rad * sa, cz + r_minor * sb)))
        rings.append(ring)
    for i in range(maj_segs):
        inext = (i + 1) % maj_segs
        for j in range(min_segs):
            jnext = (j + 1) % min_segs
            bm.faces.new((rings[i][j], rings[inext][j], rings[inext][jnext], rings[i][jnext]))


def build():
    # 1. Grounded Chamfered Limestone Roof Curb Pad (z = 0.0 .. 0.11)
    bm_stone = bmesh.new()
    _add_box(bm_stone, (0.0, 0.0, 0.055), (0.70, 0.70, 0.11), bevel=0.014)
    _link_mesh("r016_limestone_curb", bm_stone, "limestone_coping", uv_scale=1.3)

    # 2. Red-Iron Standpipe Riser, Siamese Y-Manifold & Valve Body (terracotta_clay red oxide tone)
    bm_red = bmesh.new()
    # Vertical main standpipe riser (z = 0.14 .. 0.88)
    _add_cyl(bm_red, (0.0, 0.0, 0.14), (0.0, 0.0, 0.62), 0.095, 0.095, segs=24)
    # Center cast Siamese manifold body & upper bonnet neck
    _add_cyl(bm_red, (0.0, 0.0, 0.62), (0.0, 0.0, 0.86), 0.115, 0.088, segs=24)
    _add_cyl(bm_red, (0.0, 0.0, 0.86), (0.0, 0.0, 1.04), 0.058, 0.052, segs=20)
    # Twin 45-degree Siamese hose outlet branches (-X/-Y and +X/-Y facing forward)
    for sx in (-1.0, 1.0):
        p_in = (sx * 0.04, -0.02, 0.68)
        p_out = (sx * 0.25, -0.18, 0.78)
        _add_cyl(bm_red, p_in, p_out, 0.072, 0.068, segs=20)
        # Ribbed clapper boss on side of Y branch
        _add_cyl(bm_red, (sx * 0.14, -0.09, 0.72), (sx * 0.14, -0.09, 0.82), 0.045, 0.040, segs=16)
    # Handwheel hub & rim accent
    _add_cyl(bm_red, (0.0, 0.0, 1.12), (0.0, 0.0, 1.17), 0.042, 0.036, segs=16)
    _link_mesh("r016_red_iron_standpipe_body", bm_red, "terracotta_clay", uv_scale=1.5, smooth=True)

    # 3. Cast-Iron Anchor Flange, Pipe Clamps, Stanchion Brace & 5-Spoke Valve Handwheel
    bm_iron = bmesh.new()
    # Heavy bolted floor flange (z = 0.11 .. 0.155)
    _add_cyl(bm_iron, (0.0, 0.0, 0.11), (0.0, 0.0, 0.155), 0.20, 0.19, segs=24)
    for k in range(8):
        a = (2.0 * math.pi * k) / 8.0
        _add_cyl(bm_iron, (0.16 * math.cos(a), 0.16 * math.sin(a), 0.15), (0.16 * math.cos(a), 0.16 * math.sin(a), 0.18), 0.011, 0.011, segs=6)
    # Intermediate flanged joint collar at z = 0.42
    _add_cyl(bm_iron, (0.0, 0.0, 0.40), (0.0, 0.0, 0.45), 0.135, 0.135, segs=24)
    for k in range(6):
        a = (2.0 * math.pi * k) / 6.0
        _add_cyl(bm_iron, (0.116 * math.cos(a), 0.116 * math.sin(a), 0.39), (0.116 * math.cos(a), 0.116 * math.sin(a), 0.46), 0.009, 0.009, segs=6)
    # Rear diagonal structural support stanchion brace anchored to curb
    _add_box(bm_iron, (0.0, 0.24, 0.125), (0.14, 0.14, 0.030), bevel=0.004)
    _add_cyl(bm_iron, (0.0, 0.24, 0.14), (0.0, 0.05, 0.56), 0.022, 0.020, segs=12)
    _add_cyl(bm_iron, (0.0, 0.0, 0.54), (0.0, 0.0, 0.58), 0.115, 0.115, segs=20)
    # Bonnet flange & valve stem
    _add_cyl(bm_iron, (0.0, 0.0, 1.02), (0.0, 0.0, 1.06), 0.088, 0.088, segs=20)
    _add_cyl(bm_iron, (0.0, 0.0, 1.06), (0.0, 0.0, 1.20), 0.016, 0.016, segs=12)
    # 5-spoke cast-iron valve handwheel (z = 1.15)
    _add_torus_ring(bm_iron, (0.0, 0.0, 1.15), 0.165, 0.016, maj_segs=28, min_segs=10)
    for k in range(5):
        a = (2.0 * math.pi * k) / 5.0
        _add_cyl(bm_iron, (0.03 * math.cos(a), 0.03 * math.sin(a), 1.15), (0.165 * math.cos(a), 0.165 * math.sin(a), 1.15), 0.011, 0.011, segs=8)
    _link_mesh("r016_iron_flanges_wheel", bm_iron, "cast_iron_dark", uv_scale=1.6)

    # 4. Oxidized Copper/Brass Hose Couplings, Lugged Caps & Retaining Chains
    bm_cu = bmesh.new()
    for sx in (-1.0, 1.0):
        p_neck = Vector((sx * 0.24, -0.172, 0.775))
        dir_v = Vector((sx * 0.21, -0.16, 0.10)).normalized()
        p_swivel = p_neck + dir_v * 0.055
        p_cap = p_swivel + dir_v * 0.048
        _add_cyl(bm_cu, p_neck, p_swivel, 0.078, 0.078, segs=20)
        _add_cyl(bm_cu, p_swivel, p_cap, 0.072, 0.068, segs=6)
        # Rocker lugs on swivel collar
        perp = Vector((-dir_v.y, dir_v.x, 0.0)).normalized()
        for ls in (-1.0, 1.0):
            lp = p_neck + dir_v * 0.025 + perp * (ls * 0.082)
            _add_box(bm_cu, lp, (0.024, 0.024, 0.024), bevel=0.003)
        # Hanging retaining tether loop from cap tip down to manifold collar (continuous connected segments)
        p_hook = Vector((sx * 0.10, -0.05, 0.56))
        p_cap_lug = p_cap - dir_v * 0.010
        _add_cyl(bm_cu, p_cap - dir_v * 0.018, p_cap + dir_v * 0.012, 0.010, 0.008, segs=8)
        _add_box(bm_cu, p_hook, (0.022, 0.022, 0.022), bevel=0.002)
        n_segs = 10
        pts = []
        for ci in range(n_segs + 1):
            t = ci / n_segs
            sag = -0.09 * math.sin(t * math.pi)
            y_bow = -0.025 * math.sin(t * math.pi)
            pts.append(p_cap_lug.lerp(p_hook, t) + Vector((0.0, y_bow, sag)))
        for ci in range(n_segs):
            seg_dir = (pts[ci + 1] - pts[ci]).normalized()
            _add_cyl(bm_cu, pts[ci] - seg_dir * 0.003, pts[ci + 1] + seg_dir * 0.003, 0.0055, 0.0055, segs=8)
    # Valve stem nut at very top
    _add_cyl(bm_cu, (0.0, 0.0, 1.17), (0.0, 0.0, 1.215), 0.022, 0.020, segs=6)
    _link_mesh("r016_copper_hose_caps", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)

    # 5. Brushed Aluminum Pressure Gauge & Inspection Tag Plate
    bm_alu = bmesh.new()
    # Pressure gauge mounted forward on bonnet neck
    _add_cyl(bm_alu, (0.0, -0.05, 0.94), (0.0, -0.10, 0.94), 0.012, 0.012, segs=10)
    _add_cyl(bm_alu, (0.0, -0.09, 0.94), (0.0, -0.14, 0.94), 0.054, 0.054, segs=20)
    _add_cyl(bm_alu, (0.0, -0.14, 0.94), (0.0, -0.148, 0.94), 0.044, 0.044, segs=20)
    # Stamped inspection plate on main riser
    _add_box(bm_alu, (0.0, -0.098, 0.30), (0.11, 0.010, 0.065), bevel=0.002)
    _link_mesh("r016_aluminum_gauge_plate", bm_alu, "brushed_aluminum", uv_scale=2.0, smooth=True)


if __name__ == "__main__":
    build()
