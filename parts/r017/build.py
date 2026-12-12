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
    if mat_name == "weathered_cedar":
        _timber_uv(mesh)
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


def _timber_uv(mesh):
    """Cut each board along its own grain, with one cedar strip across its width."""
    coords = [v.co.copy() for v in mesh.vertices]
    neighbours = [[] for _ in coords]
    for edge in mesh.edges:
        a, b = edge.vertices
        neighbours[a].append(b)
        neighbours[b].append(a)
    boards = {}
    for first in range(len(coords)):
        if first in boards:
            continue
        stack, indices = [first], {first}
        axis = Vector((0, 0, 0))
        while stack:
            i = stack.pop()
            for j in neighbours[i]:
                delta = coords[j] - coords[i]
                if delta.length_squared > axis.length_squared:
                    axis = delta
                if j not in indices:
                    stack.append(j)
                    indices.add(j)
        axis.normalize()
        center = sum((coords[i] for i in sorted(indices)), Vector()) / len(indices)
        breadth = max((coords[i] - center).cross(axis).length for i in indices)
        for i in indices:
            boards[i] = (axis, center, breadth, first)
    uv = mesh.uv_layers.active.data
    for face in mesh.polygons:
        axis, center, half_width, seed = boards[face.vertices[0]]
        across = face.normal.cross(axis)
        if across.length < .25 or half_width < .001:
            continue
        across.normalize()
        for k in face.loop_indices:
            delta = coords[mesh.loops[k].vertex_index] - center
            uv[k].uv = (delta.dot(axis) * .73 + (seed * .618) % 1,
                        ((seed * 5 % 7) % 6 + .5 + .40 * delta.dot(across) / half_width) / 6)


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
        _add_box(bm_iron, (sx, -0.04, .566), (0.042, 0.46, 0.032), bevel=0.005)
        _add_box(bm_iron, (sx, -.21, .481), (.040, .038, .162), bevel=0.004)
        _add_box(bm_iron, (sx, .16, .481), (.040, .038, .162), bevel=0.004)
    _link_mesh("r017_iron_cantilever_legs", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Weathered Cedar Contoured Seat & Backrest Slats (length 2.08m)
    bm_cedar = bmesh.new()
    # 6 thick contoured seat slats (front bullnose slat slightly dipped)
    for i in range(6):
        sy = -0.235 + i * 0.088
        sz = 0.423 if i > 0 else 0.408
        rot_s = Matrix.Rotation(math.radians(16.0), 4, "X") if i == 0 else Matrix.Identity(4)
        _add_box(bm_cedar, (0.0, sy, sz), (2.06, 0.074, 0.036), rot_mat=rot_s, bevel=0.006)
    # 3 thicker angled backrest slats (z = 0.48 .. 0.65)
    rot_back = Matrix.Rotation(math.radians(74.0), 4, "X")
    back_up = (rot_back.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    back_norm = (rot_back.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    back_origin = Vector((0.0, 0.24, 0.51))
    for i in range(3):
        off = -0.065 + i * 0.082
        p = back_origin + back_up * off + back_norm * .022
        _add_box(bm_cedar, p, (2.06, 0.068, 0.032), rot_mat=rot_back, bevel=0.006)
    _link_mesh("r017_cedar_bench_slats", bm_cedar, "weathered_cedar", uv_scale=1.1)

    # 4. Brushed Aluminum Carriage Bolts Across All Slats
    bm_alu = bmesh.new()
    for lx in leg_xs:
        for i in range(6):
            sy = -0.235 + i * 0.088
            sz = (0.423 if i > 0 else 0.408) + .014
            for ox in (-0.018, 0.018):
                _add_cyl(bm_alu, (lx + ox, sy, sz), (lx + ox, sy, sz + .007), 0.007, 0.005, segs=8)
        for i in range(3):
            off = -0.065 + i * 0.082
            p = back_origin + back_up * off + back_norm * .035
            for ox in (-0.018, 0.018):
                _add_cyl(bm_alu, p + Vector((ox, 0.0, 0.0)), p + Vector((ox, 0, 0)) + back_norm * .007, 0.007, 0.005, segs=8)
    _link_mesh("r017_aluminum_carriage_bolts", bm_alu, "brushed_aluminum", uv_scale=2.2)

    # 5. Oxidized Copper End-Grain Trim Caps on Armrests & Bench Ends
    bm_cu = bmesh.new()
    for sx in (-1.038, 1.038):
        _add_box(bm_cu, (sx, -0.02, 0.415), (0.016, 0.48, 0.042), bevel=0.003)
    for sx in (-0.98, 0.98):
        _add_box(bm_cu, (sx, -.275, .566), (0.046, 0.020, 0.036), bevel=0.003)
    _link_mesh("r017_copper_end_trim", bm_cu, "oxidized_copper", uv_scale=2.0)

    # The two armrests have hand-rubbed wooden tops and a separate
    # scroll casting with a spiral terminal picked out in copper.
    wood, iron, copper, bolts = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    for side in (-1, 1):
        x = .98 * side
        _add_box(wood, (x, -.04, .586), (.064, .44, .024), bevel=.008)
        points = [(x, .160, .466), (x, .082, .467), (x, .044, .480),
                  (x, .003, .501), (x, -.051, .527), (x, -.117, .542)]
        for k in range(22):
            a = math.pi * (.5 + k * 1.48 / 21)
            r = .042 - .0009 * k
            points.append((x, -.152 + r * math.cos(a), .5 + r * math.sin(a)))
        _wire(iron, points, .011, (1, 0, 0), n=12)
        _add_cyl(copper, (x - .017, -.152, .500), (x + .017, -.152, .500), .019, .019, segs=20)
        for y in (-.21, .16):
            _add_cyl(copper, (x, y, .592), (x, y, .599), .009, .008, segs=16)
        # Reinforced end ties pick up both the cedar and the side caps.
        for j in range(6):
            sy = -.235 + .088 * j
            _turn(bolts, (side * 1.043, sy, .415), [(-.004, .009), (.005, .009), (.007, .007)],
                  n=12, axis=(side, 0, 0))
    for x in leg_xs:
        for y, z in ((-.207, .38), (.101, .38), (.249, .521)):
            _add_cyl(bolts, (x - .038, y, z), (x + .038, y, z), .013, segs=16)
            for side in (-1, 1):
                _turn(copper, (x + side * .036, y, z), [(-.004, .015), (.006, .015)],
                      n=6, axis=(side, 0, 0))
        # Curved web beneath the cantilever echoes the arms.
        points = [(x, .044 - .195 * math.sin(t * math.pi / 38),
                   .364 - .168 * math.cos(t * math.pi / 38)) for t in range(20)]
        _wire(iron, points, .011, (1, 0, 0))
        _add_box(copper, (x, .08, .120), (.060, .117, .019), bevel=.003)
    # Recessed three-bar motif on each wood arm cap.
    for side in (-1, 1):
        for j in range(3):
            _add_box(copper, (side * .98 + .009 * (j - 1), -.027, .598),
                     (.0035, .211 - .050 * abs(j - 1), .0016))
    # One round bronze medallion marks the center of the back rail.
    center = back_origin + .099 * back_up + back_norm * .038
    _turn(copper, center, [(-.001, .030), (.001, .030), (.002, .028)], n=32, axis=back_norm)
    _turn(bolts, center, [(.001, .009), (.003, .009)], n=20, axis=back_norm)
    for k in range(9):
        a = math.pi * k / 8
        mid = center + Vector((.018 * math.cos(a), 0, 0)) + .018 * math.sin(a) * back_up
        _add_box(bolts, mid + back_norm * .002, (.011, .002, .0016),
                 rot_back @ Matrix.Rotation(a, 4, "Z"))
    _link_mesh("r017_arm_scrolls", iron, "cast_iron_dark", 2.2, smooth=True)
    _link_mesh("r017_tie_bolts", bolts, "brushed_aluminum", 2.7, smooth=True)
    _link_mesh("r017_scroll_rosettes", copper, "oxidized_copper", 2.1, smooth=True)
    _link_mesh("r017_cedar_arm_pads", wood, "weathered_cedar", 1.2)


if __name__ == "__main__":
    build()
