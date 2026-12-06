"""
r014 — Steel Crossover Catwalk Bridge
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


def _add_cyl(bm, p0, p1, r0, r1=None, segs=14, cap=True):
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
    # Crossover bridge spans along X: total length ~2.44m, width Y ~0.98m, height Z ~1.44m
    # Top landing deck at z = 0.58m, spanning x = [-0.46, +0.46]; stairs descend on both sides
    deck_z = 0.58
    deck_half_x = 0.45
    stair_base_x = 1.12
    walk_w = 0.78  # clear walkway width in Y

    # 1. Grounded Limestone Sleeper Footpads (z = 0.0 .. 0.06)
    bm_stone = bmesh.new()
    for sx in (-stair_base_x, -0.45, 0.45, stair_base_x):
        for sy in (-0.42, 0.42):
            _add_box(bm_stone, (sx, sy, 0.03), (0.24, 0.22, 0.06), bevel=0.008)
    _link_mesh("r014_limestone_footpads", bm_stone, "limestone_coping", uv_scale=1.3)

    # 2. Galvanized Steel Diamond-Tread Landing, Stair Treads, Stringers & Toe-Kicks
    bm_galv = bmesh.new()
    # Top crossover deck plate + ribbed grating bars + side toe-kick plates
    _add_box(bm_galv, (0.0, 0.0, deck_z), (0.92, walk_w, 0.045), bevel=0.004)
    for gx in range(9):
        rx = -0.40 + gx * 0.10
        _add_box(bm_galv, (rx, 0.0, deck_z + 0.025), (0.022, walk_w - 0.06, 0.008), bevel=0.001)
    for sy in (-walk_w * 0.5 + 0.015, walk_w * 0.5 - 0.015):
        _add_box(bm_galv, (0.0, sy, deck_z + 0.085), (0.90, 0.016, 0.12), bevel=0.002)

    # 3 Stair treads descending on left (-X) and right (+X)
    stair_dx = (stair_base_x - deck_half_x) / 3.0
    stair_dz = (deck_z - 0.06) / 3.0
    stair_ang = math.atan2(deck_z - 0.06, stair_base_x - deck_half_x)
    str_len = math.hypot(stair_base_x - deck_half_x, deck_z - 0.06)
    for side in (-1.0, 1.0):
        # Sloped stringer channels on +/- Y
        rot_str = Matrix.Rotation(-side * stair_ang, 4, "Y")
        mid_x = side * (deck_half_x + stair_base_x) * 0.5
        mid_z = (deck_z + 0.06) * 0.5 + 0.015
        for sy in (-walk_w * 0.5 - 0.018, walk_w * 0.5 + 0.018):
            _add_box(bm_galv, (mid_x, sy, mid_z), (str_len, 0.036, 0.11), rot_mat=rot_str, bevel=0.004)
        # 3 Stepped treads per stair flight
        for step_i in range(3):
            tx = side * (deck_half_x + (step_i + 0.5) * stair_dx)
            tz = deck_z - (step_i + 0.65) * stair_dz
            _add_box(bm_galv, (tx, 0.0, tz), (0.21, walk_w + 0.020, 0.032), bevel=0.004)
            # Traction ribs on tread
            for ry in (-0.26, 0.0, 0.26):
                _add_box(bm_galv, (tx, ry, tz + 0.018), (0.14, 0.18, 0.006), bevel=0.001)
    _link_mesh("r014_galvanized_treads_deck", bm_galv, "galvanized_steel", uv_scale=1.2)

    # 3. Cast-Iron Anchor Shoes, Support Legs, Stanchions & Tubular Handrails
    bm_iron = bmesh.new()
    # Base anchor plates & corner posts under landing & stair feet
    for sx in (-stair_base_x, -deck_half_x, deck_half_x, stair_base_x):
        for sy in (-0.41, 0.41):
            _add_box(bm_iron, (sx, sy, 0.068), (0.14, 0.14, 0.018), bevel=0.003)
            # Vertical handrail stanchions (z = 0.06 .. top rail height)
            rail_top_z = (deck_z + 0.84) if abs(sx) < 0.8 else (0.06 + 0.84)
            _add_cyl(bm_iron, (sx, sy, 0.07), (sx, sy, rail_top_z), 0.020, 0.020, segs=12)
            # Anchor bolts
            for bx in (-0.045, 0.045):
                _add_cyl(bm_iron, (sx + bx, sy, 0.075), (sx + bx, sy, 0.10), 0.008, 0.008, segs=6)

    # Under-deck longitudinal & transverse girder beams
    for sy in (-0.41, 0.41):
        _add_box(bm_iron, (0.0, sy, deck_z - 0.055), (0.94, 0.048, 0.075), bevel=0.004)
    for sx in (-0.45, 0.45):
        _add_box(bm_iron, (sx, 0.0, deck_z - 0.055), (0.048, 0.82, 0.075), bevel=0.004)

    # Continuous top handrails & mid-rails on both sides (+/- Y)
    for sy in (-0.41, 0.41):
        for h_off in (0.84, 0.45):
            # Level bridge section
            _add_cyl(bm_iron, (-deck_half_x, sy, deck_z + h_off), (deck_half_x, sy, deck_z + h_off), 0.019, 0.019, segs=12)
            # Left sloped rail
            _add_cyl(bm_iron, (-stair_base_x, sy, 0.06 + h_off), (-deck_half_x, sy, deck_z + h_off), 0.019, 0.019, segs=12)
            # Right sloped rail
            _add_cyl(bm_iron, (deck_half_x, sy, deck_z + h_off), (stair_base_x, sy, 0.06 + h_off), 0.019, 0.019, segs=12)
            # Elbow joint spheres
            for jx, jz in ((-stair_base_x, 0.06 + h_off), (-deck_half_x, deck_z + h_off), (deck_half_x, deck_z + h_off), (stair_base_x, 0.06 + h_off)):
                bmesh.ops.create_uvsphere(bm_iron, u_segments=10, v_segments=6, radius=0.023, matrix=Matrix.Translation((jx, sy, jz)))
    _link_mesh("r014_iron_handrails_frame", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 4. Brushed Aluminum Anti-Slip Stair Nosings & Flange Bolts
    bm_alu = bmesh.new()
    for side in (-1.0, 1.0):
        # Deck edge nosing
        _add_box(bm_alu, (side * 0.455, 0.0, deck_z + 0.022), (0.024, walk_w, 0.012), bevel=0.002)
        for step_i in range(3):
            tx = side * (deck_half_x + (step_i + 0.5) * stair_dx)
            tz = deck_z - (step_i + 0.65) * stair_dz
            _add_box(bm_alu, (tx + side * 0.095, 0.0, tz + 0.015), (0.024, walk_w, 0.010), bevel=0.002)
    _link_mesh("r014_aluminum_nosing_bolts", bm_alu, "brushed_aluminum", uv_scale=1.8)

    # 5. Oxidized Copper Utility Pipe Stub Crossing Underneath Bridge (context pipe)
    bm_cu = bmesh.new()
    _add_cyl(bm_cu, (0.0, -0.52, 0.22), (0.0, 0.52, 0.22), 0.085, 0.085, segs=20)
    for fy in (-0.49, 0.49):
        _add_cyl(bm_cu, (0.0, fy - 0.015, 0.22), (0.0, fy + 0.015, 0.22), 0.115, 0.115, segs=20)
    # Pipe saddle support blocks grounded at z=0
    for py in (-0.36, 0.36):
        _add_box(bm_cu, (0.0, py, 0.075), (0.14, 0.09, 0.15), bevel=0.005)
    _link_mesh("r014_copper_pipe_markers", bm_cu, "oxidized_copper", uv_scale=1.5, smooth=True)


if __name__ == "__main__":
    build()
