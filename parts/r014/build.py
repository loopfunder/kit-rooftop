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
    # Stable vertex, face and loop order across Blender processes, including
    # bevels. Keep the original winding and apply the kit UV projection below.
    vertices = sorted(bm.verts, key=lambda v: tuple(v.co))
    indices = {v: i for i, v in enumerate(vertices)}
    faces = []
    for face in bm.faces:
        ring = [indices[v] for v in face.verts]
        start = ring.index(min(ring))
        faces.append(ring[start:] + ring[:start])
    mesh.from_pydata([v.co[:] for v in vertices], [], sorted(faces))
    mesh.update()
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
        mesh.set_sharp_from_angle(angle=math.radians(36))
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
        bm.edges.index_update()
        edges = sorted({e for v in verts for e in v.link_edges}, key=lambda edge: edge.index)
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


def _checkerplate(bm, x, z, n):
    """Pressed diamonds with a flat crown alternate directions on each pitch."""
    shape = [(.043, 0), (0, .010), (-.043, 0), (0, -.010)]
    for i in range(n):
        for j in range(9):
            center = Vector((x + (i - (n - 1) * .5) * .078, (j - 4) * .078, z))
            frame = Matrix.Rotation(math.pi / 4 if (i + j) % 2 else -math.pi / 4, 4, "Z")
            sections = []
            for h, scale in ((-.001, 1), (.005, .68)):
                sections.append([bm.verts.new(center + frame @ Vector((u * scale, v * scale, h)))
                                 for u, v in shape])
            _stitch(bm, sections)


def _turn(bm, center, profile, n=32, axis=(0, 0, 1), close=False):
    """Lathe a sequence of (height, radius) stations. Closed profiles leave a bore."""
    origin = Vector(center)
    frame = Vector((0, 0, 1)).rotation_difference(Vector(axis).normalized())
    rings = []
    for z, radius in profile:
        ring = []
        for j in range(n):
            a = math.tau * j / n
            point = Vector((radius * math.cos(a), radius * math.sin(a), z))
            ring.append(bm.verts.new(origin + frame @ point))
        rings.append(ring)
    _stitch(bm, rings, close)


def _wire(bm, path, radius, normal, n=10):
    """Carry a circular section along a bent wire or cast rib."""
    path = [Vector(p) for p in path]
    u = Vector(normal).normalized()
    rings = []
    for j, p in enumerate(path):
        axis = (path[min(j + 1, len(path) - 1)] - path[max(0, j - 1)]).normalized()
        v = axis.cross(u).normalized()
        u = v.cross(axis).normalized()
        ring = []
        for k in range(n):
            a = math.tau * k / n
            ring.append(bm.verts.new(p + radius * (math.cos(a) * u + math.sin(a) * v)))
        rings.append(ring)
    _stitch(bm, rings)


def _stitch(bm, rings, close=False):
    for i in range(len(rings) if close else len(rings) - 1):
        a, b = rings[i], rings[(i + 1) % len(rings)]
        for j in range(len(a)):
            bm.faces.new((a[j - 1], a[j], b[j], b[j - 1]))
    if not close:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])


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
    # Top crossover deck plate + stamped diamonds + side toe-kick plates
    _add_box(bm_galv, (0.0, 0.0, deck_z), (0.92, walk_w, 0.045), bevel=0.004)
    grips = bmesh.new()
    _checkerplate(grips, 0, deck_z + .0225, 11)
    for sy in (-walk_w * 0.5 + 0.015, walk_w * 0.5 - 0.015):
        _add_box(bm_galv, (0.0, sy, deck_z + 0.081), (0.90, 0.016, 0.12), bevel=0.002)

    # 3 Stair treads descending on left (-X) and right (+X)
    stair_dx = (stair_base_x - deck_half_x) / 3.0
    stair_dz = (deck_z - 0.06) / 4.0
    stair_ang = math.atan2(deck_z - 0.06, stair_base_x - deck_half_x)
    str_len = math.hypot(stair_base_x - deck_half_x, deck_z - 0.06)
    for side in (-1.0, 1.0):
        # Sloped stringer channels on +/- Y
        rot_str = Matrix.Rotation(side * stair_ang, 4, "Y")
        mid_x = side * (deck_half_x + stair_base_x) * 0.5
        mid_z = (deck_z + 0.06) * 0.5 + 0.015
        for sy in (-walk_w * 0.5 - 0.018, walk_w * 0.5 + 0.018):
            _add_box(bm_galv, (mid_x, sy, mid_z), (str_len, 0.036, 0.11), rot_mat=rot_str, bevel=0.004)
        # 3 Stepped treads per stair flight
        for step_i in range(3):
            tx = side * (deck_half_x + (step_i + 0.5) * stair_dx)
            tz = deck_z - (step_i + 1) * stair_dz
            _add_box(bm_galv, (tx, 0.0, tz), (0.21, walk_w + 0.020, 0.032), bevel=0.004)
            _checkerplate(grips, tx, tz + .016, 2)
            _add_box(bm_galv, (tx - side * .096, 0, tz - .015),
                     (.016, walk_w, .062), bevel=.002)
    _link_mesh("r014_step_grips", grips, "brushed_aluminum", 1.8)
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
            # Quadratic return bends keep the tubular rail continuous.
            a = Vector((stair_base_x, sy, .06 + h_off))
            b = Vector((deck_half_x, sy, deck_z + h_off))
            direction = (a - b).normalized()
            half = [a + .031 * direction]
            for k in range(6):
                t = k / 5
                half.append(b + .090 * ((1 - t) ** 2 * direction - t * t * Vector((1, 0, 0))))
            path = [(-v.x, v.y, v.z) for v in half] + list(reversed(half))
            _wire(bm_iron, path, .020, (0, 1, 0), 14)
    _link_mesh("r014_iron_handrails_frame", bm_iron, "cast_iron_dark", uv_scale=1.5, smooth=True)

    # 4. Brushed Aluminum Anti-Slip Stair Nosings & Flange Bolts
    bm_alu = bmesh.new()
    for side in (-1.0, 1.0):
        # Deck edge nosing
        _add_box(bm_alu, (side * 0.455, 0.0, deck_z + 0.022), (0.024, walk_w, 0.012), bevel=0.002)
        for step_i in range(3):
            tx = side * (deck_half_x + (step_i + 0.5) * stair_dx)
            tz = deck_z - (step_i + 1) * stair_dz
            _add_box(bm_alu, (tx + side * 0.095, 0.0, tz + 0.015), (0.024, walk_w, 0.010), bevel=0.002)
    _link_mesh("r014_aluminum_nosing_bolts", bm_alu, "brushed_aluminum", uv_scale=1.8)

    # 5. Oxidized Copper Utility Pipe Stub Crossing Underneath Bridge (context pipe)
    bm_cu = bmesh.new()
    # Hollow pipe with two open flange faces, bolt heads and U-shaped saddles.
    axis = (0, 1, 0)
    _turn(bm_cu, (0, 0, .22), [(-.52, .085), (.52, .085), (.52, .074), (-.52, .074)],
          32, axis, close=True)
    saddles, bolts = bmesh.new(), bmesh.new()
    for direction in (-1, 1):
        fy = direction * .49
        _turn(bm_cu, (0, fy, .22), [(-.015, .109), (-.012, .115), (.012, .115),
                                     (.015, .109), (.015, .083), (-.015, .083)],
              30, axis, close=True)
        for i in range(8):
            a = math.tau * i / 8
            p = (.098 * math.cos(a), fy, .22 + .098 * math.sin(a))
            _turn(bolts, p, [(-.023, .009), (.023, .009)], 6, axis)
        py = direction * .36
        _add_box(bm_cu, (0, py, .075), (.14, .09, .15), bevel=.005)
        _add_box(saddles, (0, py, .014), (.252, .118, .028), bevel=.005)
        _add_box(saddles, (0, py, .138), (.236, .092, .02), bevel=.003)
        strap = [(.091, py, .117)]
        for i in range(17):
            a = math.pi * i / 16
            strap.append((.091 * math.cos(a), py, .22 + .091 * math.sin(a)))
        strap.append((-.091, py, .117))
        _wire(saddles, strap, .008, (0, 1, 0), 8)
        for x in (-.091, .091):
            _turn(bolts, (x, py, .120), [(0, .014), (.013, .014)], 6)
    # Socket fittings and two visible fasteners per stringer/tread joint.
    for y in (-.41, .41):
        for x in (-stair_base_x, -deck_half_x, deck_half_x, stair_base_x):
            high = deck_z if abs(x) < 1 else .06
            _turn(saddles, (x, y, .074), [(0, .046), (.013, .046), (.023, .030), (.063, .026)], 16)
            for z in (.134, high + .45):
                _turn(bolts, (x, y, z), [(-.012, .027), (.010, .027), (.014, .023)], 14)
            _add_cyl(bolts, (x, y, high + .444), (x, y * 1.086, high + .444), .008, segs=6)
        for side in (-1, 1):
            for i in range(3):
                tx = side * (deck_half_x + (i + 1) * (stair_base_x - deck_half_x) / 4)
                tz = deck_z - (i + 1) * stair_dz
                for offset in (-.021, .021):
                    _add_cyl(bolts, (tx + offset, y, tz), (tx + offset, y * 1.066, tz), .009, segs=6)
    _link_mesh("r014_pipe_saddles", saddles, "cast_iron_dark", 1.8, smooth=True)
    _link_mesh("r014_flange_nuts", bolts, "brushed_aluminum", 1.6)
    _link_mesh("r014_copper_pipe_markers", bm_cu, "oxidized_copper", uv_scale=1.5, smooth=True)


if __name__ == "__main__":
    build()
