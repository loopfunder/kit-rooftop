"""
r015 — Cedar & Iron Bistro Rooftop Table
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
    # 1. Grounded Limestone Center Pedestal Ballast Weight (z = 0.0 .. 0.06)
    bm_stone = bmesh.new()
    _add_cyl(bm_stone, (0.0, 0.0, 0.0), (0.0, 0.0, 0.055), 0.24, 0.22, segs=24)
    _link_mesh("r015_limestone_base_weight", bm_stone, "limestone_coping", uv_scale=1.3)

    # 2. Cast-Iron Splayed Pedestal Base, Fluted Column & Spider Frame
    bm_iron = bmesh.new()
    # 4 splayed cast-iron pedestal legs with leveling foot pads at z = 0.0
    for k in range(4):
        a = k * math.pi * 0.5 + math.radians(45.0)
        ca, sa = math.cos(a), math.sin(a)
        rot_z = Matrix.Rotation(a, 4, "Z")
        # Foot pad touching z=0
        _add_cyl(bm_iron, (0.42 * ca, 0.42 * sa, 0.0), (0.42 * ca, 0.42 * sa, 0.025), 0.045, 0.042, segs=12)
        # Tapered curved-feel two-segment leg strut
        _add_cyl(bm_iron, (0.42 * ca, 0.42 * sa, 0.025), (0.24 * ca, 0.24 * sa, 0.12), 0.024, 0.032, segs=10)
        _add_cyl(bm_iron, (0.24 * ca, 0.24 * sa, 0.12), (0.07 * ca, 0.07 * sa, 0.20), 0.032, 0.038, segs=10)
        # Under-table spider mounting arm (reaches out to perimeter apron & overlaps tabletop underside)
        _add_box(bm_iron, (0.28 * ca, 0.28 * sa, 0.716), (0.56, 0.036, 0.036), rot_mat=rot_z, bevel=0.004)

    # Fluted central pedestal column (z = 0.055 .. 0.715, overlapping spider hub)
    _add_cyl(bm_iron, (0.0, 0.0, 0.055), (0.0, 0.0, 0.22), 0.10, 0.082, segs=20)
    _add_cyl(bm_iron, (0.0, 0.0, 0.22), (0.0, 0.0, 0.715), 0.064, 0.056, segs=20)
    for k in range(10):
        a = (2.0 * math.pi * k) / 10.0
        _add_cyl(bm_iron, (0.064 * math.cos(a), 0.064 * math.sin(a), 0.24), (0.057 * math.cos(a), 0.057 * math.sin(a), 0.65), 0.009, 0.008, segs=6)
    for cz, rm in ((0.22, 0.088), (0.44, 0.068), (0.67, 0.066)):
        _add_torus_ring(bm_iron, (0.0, 0.0, cz), rm, 0.014, maj_segs=24, min_segs=10)
    # Spider hub plate (overlaps column top and tabletop underside)
    _add_box(bm_iron, (0.0, 0.0, 0.712), (0.24, 0.24, 0.040), bevel=0.005)
    # Perimeter under-frame steel apron rails (overlapping outer cedar frame underside)
    for sy in (-0.44, 0.44):
        _add_box(bm_iron, (0.0, sy, 0.716), (0.91, 0.032, 0.036), bevel=0.003)
    for sx in (-0.44, 0.44):
        _add_box(bm_iron, (sx, 0.0, 0.716), (0.032, 0.85, 0.036), bevel=0.003)
    # Two underside cast-iron battens bridging all 7 slats solidly to the outer frame
    for by in (-0.26, 0.26):
        _add_box(bm_iron, (0.0, by, 0.722), (0.94, 0.042, 0.024), bevel=0.003)
    _link_mesh("r015_iron_pedestal_spider", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Weathered Cedar Square Plank Tabletop (1.04 x 1.04m, z = 0.724 .. 0.776)
    bm_cedar = bmesh.new()
    # Mitered outer picture-frame apron slats
    _add_box(bm_cedar, (0.0, -0.475, 0.750), (1.04, 0.09, 0.052), bevel=0.006)
    _add_box(bm_cedar, (0.0, 0.475, 0.750), (1.04, 0.09, 0.052), bevel=0.006)
    _add_box(bm_cedar, (-0.475, 0.0, 0.750), (0.09, 0.84, 0.052), bevel=0.006)
    _add_box(bm_cedar, (0.475, 0.0, 0.750), (0.09, 0.84, 0.052), bevel=0.006)
    # 7 Inner weathered cedar slats with drainage gaps (rest solidly on underside battens)
    for i in range(7):
        sx = -0.36 + i * 0.12
        if i == 3:
            # Split middle slat around center umbrella grommet (anchored into grommet collar)
            _add_box(bm_cedar, (sx, -0.225, 0.752), (0.104, 0.37, 0.044), bevel=0.005)
            _add_box(bm_cedar, (sx, 0.225, 0.752), (0.104, 0.37, 0.044), bevel=0.005)
        else:
            _add_box(bm_cedar, (sx, 0.0, 0.752), (0.104, 0.82, 0.044), bevel=0.005)
    _link_mesh("r015_cedar_plank_top", bm_cedar, "weathered_cedar", uv_scale=1.15)

    # 4. Oxidized Copper Center Umbrella Grommet & Corner Splines
    bm_cu = bmesh.new()
    _add_cyl(bm_cu, (0.0, 0.0, 0.720), (0.0, 0.0, 0.780), 0.045, 0.045, segs=20)
    _add_cyl(bm_cu, (0.0, 0.0, 0.776), (0.0, 0.0, 0.786), 0.054, 0.050, segs=20)
    for sx in (-0.475, 0.475):
        for sy in (-0.475, 0.475):
            _add_box(bm_cu, (sx, sy, 0.777), (0.055, 0.055, 0.008), rot_mat=Matrix.Rotation(math.radians(45.0), 4, "Z"), bevel=0.002)
    _link_mesh("r015_copper_umbrella_grommet", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)

    # 5. Brushed Aluminum Under-Table Corner Brackets & Bolts
    bm_alu = bmesh.new()
    for sx in (-0.42, 0.42):
        for sy in (-0.42, 0.42):
            _add_box(bm_alu, (sx, sy, 0.722), (0.075, 0.075, 0.024), bevel=0.002)
            _add_cyl(bm_alu, (sx, sy, 0.702), (sx, sy, 0.736), 0.009, 0.009, segs=6)
    for k in range(4):
        a = k * math.pi * 0.5 + math.radians(45.0)
        _add_cyl(bm_alu, (0.34 * math.cos(a), 0.34 * math.sin(a), 0.694), (0.34 * math.cos(a), 0.34 * math.sin(a), 0.736), 0.009, 0.009, segs=6)
    _link_mesh("r015_aluminum_fasteners", bm_alu, "brushed_aluminum", uv_scale=2.2)


if __name__ == "__main__":
    build()
