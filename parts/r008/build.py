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
        drop = -.009 if i == 0 else (-.003 if i == 1 else .004)
        p = seat_center + seat_fwd * off + seat_up * drop
        slat_rot = rot_seat @ (Matrix.Rotation(math.radians(18.0), 4, "X") if i == 0 else Matrix.Identity(4))
        _add_box(bm_cedar, p, (0.68, 0.072, 0.024), rot_mat=slat_rot, bevel=0.004)

    # 8 backrest slats
    back_center = Vector((0.0, 0.33, 0.57))
    back_up_dir = (rot_back.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    back_norm = (rot_back.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    for i in range(8):
        off = -0.24 + i * 0.074
        p = back_center + back_up_dir * off + back_norm * .028
        _add_box(bm_cedar, p, (0.66, 0.060, 0.022), rot_mat=rot_back, bevel=0.004)

    # Wide sculpted cedar armrests
    for sx in (-0.36, 0.36):
        _add_box(bm_cedar, (sx, -0.06, 0.555), (0.095, 0.64, 0.028), bevel=0.006)
    _link_mesh("r008_cedar_slats", bm_cedar, "weathered_cedar", uv_scale=1.4)

    # 4. Brushed Aluminum Carriage Bolts & Pivot Pins
    bm_alu = bmesh.new()
    for i in range(7):
        off = -0.27 + i * 0.088
        drop = -.009 if i == 0 else (-.003 if i == 1 else .004)
        slat_rot3 = (rot_seat @ (Matrix.Rotation(math.radians(18.0), 4, "X") if i == 0 else Matrix.Identity(4))).to_3x3()
        p = seat_center + seat_fwd * off + seat_up * drop
        bolt_n = slat_rot3 @ Vector((0.0, 0.0, 1.0))
        p_b0 = p + bolt_n * 0.008
        p_b1 = p + bolt_n * .016
        for sx in (-0.30, 0.30):
            _add_cyl(bm_alu, p_b0 + Vector((sx, 0.0, 0.0)), p_b1 + Vector((sx, 0.0, 0.0)), 0.009, 0.007, segs=8)
    for i in range(8):
        off = -0.24 + i * 0.074
        p = back_center + back_up_dir * off + back_norm * .035
        for sx in (-0.29, 0.29):
            _add_cyl(bm_alu, p + Vector((sx, 0.0, 0.0)), p + Vector((sx, 0, 0)) + back_norm * .009, 0.008, 0.006, segs=8)
    for sx in (-0.385, 0.385):
        _add_cyl(bm_alu, (sx, 0.25, 0.28), (sx * 0.82, 0.25, 0.28), 0.012, 0.012, segs=10)
    _link_mesh("r008_aluminum_fasteners", bm_alu, "brushed_aluminum", uv_scale=2.0)

    # 5. Oxidized Copper Armrest Tip Caps
    bm_cu = bmesh.new()
    for sx in (-0.36, 0.36):
        _add_box(bm_cu, (sx, -0.378, 0.555), (0.098, 0.024, 0.032), bevel=0.004)
    _link_mesh("r008_copper_armrest_caps", bm_cu, "oxidized_copper", uv_scale=2.0)

    # Iron quadrant with six stepped pawl stops, pivot bosses and a bright
    # washer on each side. The quadrant is centered on the lower back hinge.
    stops, pins, ends = bmesh.new(), bmesh.new(), bmesh.new()
    for side in (-1, 1):
        x = .370 * side
        center = Vector((x, .25, .28))
        outer = Vector((side, 0, 0))
        _turn(stops, center, [(-.018, .041), (.007, .041), (.010, .035)], n=32, axis=outer)
        _turn(pins, center, [(.009, .029), (.014, .029), (.017, .024)], n=24, axis=outer)
        _turn(stops, center, [(.015, .012), (.021, .012)], n=6, axis=outer)
        for k in range(6):
            a = math.radians(36 + k * 12)
            c = center + Vector((0, .084 * math.cos(a), .084 * math.sin(a)))
            _add_box(stops, c, (.018, .025, .013), Matrix.Rotation(a, 4, "X"), bevel=.002)
        curve = []
        for k in range(21):
            a = math.radians(29 + k * 3.6)
            curve.append(center + Vector((0, .069 * math.cos(a), .069 * math.sin(a))))
        _wire(stops, curve, .010, outer)
        for k in (3, 17):
            _add_cyl(stops, center, curve[k], .008, .010, segs=12)
        # Adjustable kickstand foot and slotted lock behind the seat.
        _add_box(stops, (x, .395, .059), (.045, .11, .018), bevel=.004)
        for j in range(3):
            _add_box(pins, (x, .365 + .031 * j, .068), (.034, .011, .009), bevel=.002)
        # Copper caps protect the end grain of each arm from rain.
        _add_box(ends, (side * .36, .256, .555), (.097, .021, .031), bevel=.004)
        for y in (-.316, .204):
            for dx in (-.022, .022):
                xx = side * .36 + dx
                _add_cyl(pins, (xx, y, .566), (xx, y, .570), .007, .006, segs=16)
                _add_box(stops, (xx, y, .570), (.007, .0013, .0008))
        for i in range(8):
            height = -.24 + .074 * i
            center = back_center + back_up_dir * height + back_norm * .028
            _add_box(ends, center + Vector((.328 * side, 0, 0)),
                     (.013, .059, .023), rot_back, bevel=.002)
    # Slats sit ahead of the braces and share a transverse cap.
    _add_box(ends, back_center + back_up_dir * .295 + back_norm * .012,
             (.684, .025, .058), rot_back, bevel=.004)
    # Rising sun marquetry recessed into the top slat.
    emblem = back_center + .258 * back_up_dir + .039 * back_norm
    _turn(pins, emblem, [(-.001, .012), (.001, .011)], n=24, axis=back_norm)
    for k in range(9):
        a = math.pi * k / 8
        mark = emblem + Vector((.023 * math.cos(a), 0, 0)) + .020 * math.sin(a) * back_up_dir
        _add_box(ends, mark, (.012, .003, .0016), rot_back @ Matrix.Rotation(a, 4, "Z"))
    for side in (-1, 1):
        for j in range(3):
            _add_box(ends, emblem + Vector((.143 * side, 0, 0)) + .006 * (j - 1) * back_up_dir,
                     (.145 - .026 * abs(j - 1), .0028, .0017), rot_back)
    _link_mesh("r008_slat_caps", ends, "oxidized_copper", 1.8)
    _link_mesh("r008_ratchet", stops, "cast_iron_dark", 2.4, smooth=True)
    _link_mesh("r008_hinge_escutcheons", pins, "brushed_aluminum", 2.4, smooth=True)


if __name__ == "__main__":
    build()
