"""
r009 — Cedar & Louver Solar Pergola Canopy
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
    # Hero pergola footprint: posts at (+/-1.72, +/-1.32), canopy spans ~4.04 x 3.24 x 2.86m
    px, py = 1.72, 1.32
    beam_z = 2.48
    louver_z = 2.66

    # 1. Grounded Limestone Column Plinth Bases (z = 0.0 .. 0.24)
    bm_stone = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * px, sy * py
            _add_box(bm_stone, (cx, cy, 0.08), (0.44, 0.44, 0.16), bevel=0.015)
            _add_box(bm_stone, (cx, cy, 0.195), (0.34, 0.34, 0.07), bevel=0.010)
    _link_mesh("r009_limestone_column_bases", bm_stone, "limestone_coping", uv_scale=1.1)

    # 2. Cast-Iron Post Shoes, Structural Tie Brackets, Actuator Linkage & Sconce Housings
    bm_iron = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * px, sy * py
            # Base plate + anchor bolts + column shoe
            _add_box(bm_iron, (cx, cy, 0.242), (0.28, 0.28, 0.024), bevel=0.004)
            _add_box(bm_iron, (cx, cy, 0.33), (0.21, 0.21, 0.16), bevel=0.005)
            for ox in (-0.105, 0.105):
                for oy in (-0.105, 0.105):
                    _add_cyl(bm_iron, (cx + ox, cy + oy, 0.25), (cx + ox, cy + oy, 0.28), 0.012, 0.012, segs=8)
            # Top T-gusset bracket plates at beam junction
            _add_box(bm_iron, (cx, cy - sy * 0.10, 2.42), (0.24, 0.03, 0.28), bevel=0.004)
            _add_box(bm_iron, (cx - sx * 0.10, cy, 2.42), (0.03, 0.24, 0.28), bevel=0.004)
            # Down-post warm sconce hood frame on inner corner face
            lx, ly = cx - sx * 0.105, cy - sy * 0.105
            _add_box(bm_iron, (lx, ly, 2.08), (0.07, 0.07, 0.24), rot_mat=Matrix.Rotation(math.radians(45.0), 4, "Z"), bevel=0.004)

    # Perimeter steel fascia channel rails supporting louver pivots (along X at +/-py)
    for sy in (-1, 1):
        _add_box(bm_iron, (0.0, sy * (py - 0.13), louver_z), (3.44, 0.04, 0.11), bevel=0.004)
    # Central steel louver actuator linkage bar + hand-crank gearbox on -X/+Y post
    _add_cyl(bm_iron, (-1.52, 0.0, louver_z + 0.055), (1.52, 0.0, louver_z + 0.055), 0.016, 0.016, segs=10)
    _add_box(bm_iron, (-px + 0.09, -py + 0.09, 1.38), (0.08, 0.08, 0.16), bevel=0.005)
    _add_cyl(bm_iron, (-px + 0.09, -py + 0.10, 1.38), (-px + 0.09, -py + 0.10, 2.66), 0.012, 0.012, segs=8)
    _link_mesh("r009_iron_brackets_beams", bm_iron, "cast_iron_dark", uv_scale=1.4)

    # 3. Weathered Cedar Heavy Posts, Perimeter Beams, Rafters & Knee Braces
    bm_cedar = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * px, sy * py
            _add_box(bm_cedar, (cx, cy, 1.44), (0.18, 0.18, 2.28), bevel=0.008)
            # Diagonal timber knee braces in X and Y directions
            b_rot_x = Matrix.Rotation(sx * math.radians(45.0), 4, "Y")
            _add_box(bm_cedar, (cx - sx * 0.34, cy, 2.16), (0.11, 0.11, 0.68), rot_mat=b_rot_x, bevel=0.005)
            b_rot_y = Matrix.Rotation(-sy * math.radians(45.0), 4, "X")
            _add_box(bm_cedar, (cx, cy - sy * 0.34, 2.16), (0.11, 0.11, 0.68), rot_mat=b_rot_y, bevel=0.005)

    # Double longitudinal ledger beams along X (at y = +/- py +/- 0.11)
    for sy in (-1, 1):
        for y_off in (-0.115, 0.115):
            _add_box(bm_cedar, (0.0, sy * py + y_off, beam_z), (4.00, 0.075, 0.24), bevel=0.006)
    # 5 Heavy transverse rafters along Y (spanning 3.16m)
    for rx in (-1.72, -0.86, 0.0, 0.86, 1.72):
        _add_box(bm_cedar, (rx, 0.0, beam_z + 0.18), (0.095, 3.16, 0.18), bevel=0.006)
    _link_mesh("r009_cedar_timber_frame", bm_cedar, "weathered_cedar", uv_scale=0.95)

    # 4. Brushed Aluminum Angled Sun Louver Blades & Pivot Pins
    bm_alu = bmesh.new()
    rot_louver = Matrix.Rotation(math.radians(32.0), 4, "Y")
    # 20 blades organized into 4 clean structural bays between rafters
    bay_centers = (-1.29, -0.43, 0.43, 1.29)
    for bc in bay_centers:
        for bi in range(5):
            lx = bc - 0.30 + bi * 0.15
            _add_box(bm_alu, (lx, 0.0, louver_z), (0.145, 2.38, 0.022), rot_mat=rot_louver, bevel=0.004)
            # Pivot pins at both ends into steel side channels
            _add_cyl(bm_alu, (lx, -1.21, louver_z), (lx, 1.21, louver_z), 0.009, 0.009, segs=8)
            # Actuator link tab
            _add_box(bm_alu, (lx, 0.0, louver_z + 0.032), (0.022, 0.032, 0.048), bevel=0.002)
    _link_mesh("r009_aluminum_sun_louvers", bm_alu, "brushed_aluminum", uv_scale=1.6)

    # 5. Oxidized Copper Post Top Caps & Rafter Weather Flashing
    bm_cu = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * px, sy * py
            _add_box(bm_cu, (cx, cy, 2.605), (0.21, 0.21, 0.035), bevel=0.005)
            _add_cyl(bm_cu, (cx, cy, 2.62), (cx, cy, 2.68), 0.11, 0.02, segs=4)
    for rx in (-1.72, -0.86, 0.0, 0.86, 1.72):
        _add_box(bm_cu, (rx, 0.0, beam_z + 0.278), (0.112, 3.18, 0.020), bevel=0.003)
    _link_mesh("r009_copper_post_caps", bm_cu, "oxidized_copper", uv_scale=1.4)

    # 6. Warm Tungsten Under-Beam Sconce Glow Strips
    bm_glow = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            lx, ly = sx * (px - 0.116), sy * (py - 0.116)
            _add_box(bm_glow, (lx, ly, 2.08), (0.048, 0.048, 0.19), rot_mat=Matrix.Rotation(math.radians(45.0), 4, "Z"), bevel=0.003)
    _link_mesh("r009_warm_underbeam_lights", bm_glow, "warm_lantern_glow", uv_scale=2.2)


if __name__ == "__main__":
    build()
