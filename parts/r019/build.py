"""
r019 — Galvanized Spiral Ductwork Run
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


def _add_spiral_rib(bm, x0, x1, cz, radius, pitch=0.16, tube_r=0.009, segs_per_turn=18):
    """Add a continuous spiral-lock seam rib wrapping around a horizontal X-axis duct."""
    turns = (x1 - x0) / pitch
    steps = max(12, int(turns * segs_per_turn))
    pts = []
    for i in range(steps + 1):
        t = i / steps
        x = x0 + (x1 - x0) * t
        ang = 2.0 * math.pi * turns * t
        pts.append(Vector((x, radius * math.cos(ang), cz + radius * math.sin(ang))))
    _wire(bm, pts, tube_r, (1, 0, 0), 6)


def _panel(bm, center, width, span, radius, height):
    """Roll the inspection cover and perimeter seal to the diameter of the duct."""
    x, z = center
    rows = []
    for i in range(11):
        a = span * (i / 5 - 1)
        corners = [(-width / 2, radius), (width / 2, radius),
                   (width / 2, radius + height), (-width / 2, radius + height)]
        rows.append([bm.verts.new((x + dx, -r * math.cos(a), z + r * math.sin(a)))
                     for dx, r in corners])
    _stitch(bm, rows)


def _ring(bm, center, radius, bead, axis=(0, 0, 1), n=24, m=8):
    profile = [(bead * math.sin(math.tau * i / m),
                radius + bead * math.cos(math.tau * i / m)) for i in range(m)]
    _turn(bm, center, profile, n, axis, close=True)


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
    # Horizontal duct centered along X at z = 0.72m, r = 0.24m; total length ~3.02m, width ~0.82m, height ~1.08m
    duct_z = 0.72
    duct_r = 0.24
    trapeze_xs = (-1.02, -0.18, 0.66)

    # 1. Grounded Limestone Sleeper Pads & Elbow Roof Curb (z = 0.0 .. 0.12)
    bm_stone = bmesh.new()
    for tx in trapeze_xs:
        for sy in (-0.30, 0.30):
            _add_box(bm_stone, (tx, sy, 0.045), (0.24, 0.22, 0.09), bevel=0.008)
    # Elbow vertical drop roof curb pad grounded at z = 0.0
    _add_box(bm_stone, (1.20, 0.0, 0.065), (0.64, 0.64, 0.13), bevel=0.012)
    _link_mesh("r019_limestone_sleepers", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Cast-Iron Trapeze H-Frame Struts, Top Crossbeams & Pipe Saddle Hangers
    bm_iron = bmesh.new()
    for tx in trapeze_xs:
        for sy in (-0.30, 0.30):
            # Baseplate + anchor bolts
            _add_box(bm_iron, (tx, sy, 0.100), (0.14, 0.14, 0.020), bevel=0.003)
            _add_box(bm_iron, (tx, sy, 0.59), (0.048, 0.048, 0.98), bevel=0.004)
            _add_box(bm_iron, (tx, sy, 1.08), (0.058, 0.058, 0.020), bevel=0.003)
        # Upper & lower Unistrut trapeze crossbars
        _add_box(bm_iron, (tx, 0.0, 1.03), (0.050, 0.68, 0.048), bevel=0.004)
        _add_box(bm_iron, (tx, 0.0, 0.42), (0.044, 0.64, 0.040), bevel=0.004)
        # Twin vertical hanger rods from upper crossbar down to pipe clamp ring
        for sy in (-0.27, 0.27):
            _add_cyl(bm_iron, (tx, sy, 0.72), (tx, sy, 1.03), 0.010, 0.010, segs=8)
        # Circular steel saddle hanger strap clamping around duct
        _turn(bm_iron, (tx, 0, duct_z), [(-.022, .238), (-.022, .262),
                                             (.022, .262), (.022, .238)], 30, (1, 0, 0), close=True)
        for y in (-.266, .266):
            _add_box(bm_iron, (tx, y, duct_z), (.055, .039, .041), bevel=.004)
    _link_mesh("r019_iron_trapeze_hangers", bm_iron, "cast_iron_dark", uv_scale=1.5, smooth=True)

    # 3. Galvanized Steel Spiral-Seam Round Ductwork, Bolted Flanges & 90° Mitered Elbow Drop
    bm_galv = bmesh.new()
    # Main straight horizontal spiral duct (x = -1.36 .. +0.86)
    _add_cyl(bm_galv, (-1.36, 0.0, duct_z), (.868, 0.0, duct_z), duct_r, duct_r, segs=36)
    # Raised spiral-lock seam rib wrapping along straight duct
    seams = bmesh.new()
    _add_spiral_rib(seams, -1.346, .850, duct_z, duct_r + .003, pitch=.18, tube_r=.007, segs_per_turn=28)

    # Bolted intermediate companion flange rings + end-cap blind flange at x = -1.36
    for fx in (-1.36, -0.58, 0.24, 0.86):
        _add_cyl(bm_galv, (fx - 0.022, 0.0, duct_z), (fx + 0.022, 0.0, duct_z), duct_r + 0.042, duct_r + 0.042, segs=28)
    # End cap dome/collar on -X end
    _add_cyl(bm_galv, (-1.40, 0.0, duct_z), (-1.36, 0.0, duct_z), duct_r * 0.92, duct_r, segs=24)

    # The centerline is tangent to the straight run and the vertical drop.
    # Roll four standing seams around the outside of the five elbow sections.
    rows = []
    for i in range(16):
        a = math.pi * i / 30
        p = Vector((.86 + .34 * math.sin(a), 0, .38 + .34 * math.cos(a)))
        tangent = Vector((math.cos(a), 0, -math.sin(a)))
        normal = Vector((math.sin(a), 0, math.cos(a)))
        row = []
        for j in range(32):
            b = math.tau * j / 32
            direction = normal * math.cos(b) + Vector((0, math.sin(b), 0))
            row.append(bm_galv.verts.new(p + duct_r * direction))
        rows.append(row)
        if i and i % 3 == 0:
            _ring(seams, p, .241, .009, tangent, n=28, m=6)
    rows.append([bm_galv.verts.new(v.co - Vector((0, 0, .131))) for v in rows[-1]])
    _stitch(bm_galv, rows)
    _link_mesh("r019_duct_seams", seams, "galvanized_steel", 1.7, smooth=True)
    _add_box(bm_galv, (1.20, 0.0, 0.20), (0.56, 0.56, 0.14), bevel=0.008)
    _add_box(bm_galv, (1.20, 0.0, 0.275), (0.60, 0.60, 0.025), bevel=0.004)
    _link_mesh("r019_galvanized_spiral_duct", bm_galv, "galvanized_steel", uv_scale=1.15, smooth=True)

    # 4. Brushed Aluminum Flange Bolts, Damper Quadrant Handle & Inspection Door Latches
    bm_alu = bmesh.new()
    for fx in (-1.36, -0.58, 0.24, 0.86):
        for k in range(10):
            a = (2.0 * math.pi * k) / 10.0
            by = (duct_r + 0.026) * math.cos(a)
            bz = duct_z + (duct_r + 0.026) * math.sin(a)
            _add_cyl(bm_alu, (fx - 0.032, by, bz), (fx + 0.032, by, bz), 0.008, 0.008, segs=6)
    # Volume damper quadrant & lever handle on -Y duct side at x = -0.90
    _add_cyl(bm_alu, (-0.90, -duct_r + 0.01, duct_z), (-0.90, -duct_r - 0.04, duct_z), 0.055, 0.055, segs=14)
    _add_box(bm_alu, (-0.84, -duct_r - 0.045, duct_z + 0.04), (0.14, 0.016, 0.024), rot_mat=Matrix.Rotation(math.radians(-32.0), 4, "Y"), bevel=0.003)
    # Inspection door seals and two lifting catches.
    seal, plate = bmesh.new(), bmesh.new()
    _panel(seal, (.02, duct_z), .303, .44, .234, .020)
    _panel(plate, (.02, duct_z), .277, .391, .251, .012)
    for z in (.677, .763):
        _add_cyl(seal, (-.118, -.261, z - .030), (-.118, -.261, z + .030), .012, segs=12)
        _add_box(plate, (.148, -.260, z), (.062, .019, .036), bevel=.003)
        _add_box(seal, (.141, -.270, z), (.038, .010, .016), bevel=.002)
        _add_cyl(plate, (.132, -.274, z), (.132, -.280, z), .006, segs=6)
    _wire(seal, [(-.055, -.258, .72), (-.055, -.292, .72),
                 (-.043, -.303, .72), (.064, -.303, .72),
                 (.076, -.292, .72), (.076, -.258, .72)], .009, (0, 0, 1))
    # Capped drive, indexed quadrant and a service plug on the blind end.
    _turn(seal, (-.90, -.268, duct_z), [(0, .073), (.009, .074), (.011, .070)],
          28, (0, -1, 0))
    _turn(plate, (-.90, -.29, duct_z), [(-.021, .014), (.011, .014)], 6, (0, -1, 0))
    for i in range(9):
        a = math.radians(-66 + 16.5 * i)
        v = Vector((math.cos(a), 0, math.sin(a)))
        p = Vector((-.90, -.279, duct_z))
        _add_cyl(plate, p + .058 * v, p + .069 * v, .0025, segs=6)
    _ring(plate, (-1.398, 0, duct_z), .175, .009, (-1, 0, 0), n=32, m=8)
    _ring(seal, (-1.395, 0, duct_z), .202, .007, (-1, 0, 0), n=32, m=6)
    _turn(plate, (-1.391, 0, duct_z), [(0, .075), (.014, .075), (.021, .068)],
          24, (-1, 0, 0))
    _turn(seal, (-1.410, 0, duct_z), [(0, .037), (.018, .037), (.024, .029)],
          6, (-1, 0, 0))
    # Captive foot bolts and the locking nuts on the suspension rods.
    for tx in trapeze_xs:
        for y in (-.30, .30):
            for dx in (-.048, .048):
                _turn(plate, (tx + dx, y, .109), [(-.002, .011), (.018, .011)], 6)
        for y in (-.27, .27):
            _turn(plate, (tx, y, 1.047), [(0, .016), (.020, .016), (.024, .010)], 6)
            _turn(plate, (tx, y, .745), [(-.006, .015), (.013, .015)], 6)
    _link_mesh("r019_access_plate", plate, "brushed_aluminum", 1.8, smooth=True)
    _link_mesh("r019_access_handle", seal, "cast_iron_dark", 1.5, smooth=True)
    _link_mesh("r019_aluminum_flange_hardware", bm_alu, "brushed_aluminum", uv_scale=1.9)

    # 5. Oxidized Copper Condensate Drain & Static-Pressure Sensor Tubing
    bm_cu = bmesh.new()
    drain = [(.48, -.10, .512)]
    for i in range(7):
        a = math.pi * i / 12
        drain.append((.535 - .055 * math.cos(a), -.10, .195 - .055 * math.sin(a)))
    for i in range(7):
        a = math.pi * i / 12
        drain.append((1.00 + .044 * math.sin(a), -.10, .096 + .044 * math.cos(a)))
    _wire(bm_cu, drain, .012, (0, 1, 0), 10)
    _turn(bm_cu, (.48, -.10, .441), [(-.018, .014), (-.012, .019), (.014, .019)], 8)
    _add_box(bm_cu, (0.48, -0.10, duct_z - duct_r + 0.01), (0.045, 0.045, 0.030), bevel=0.003)
    _link_mesh("r019_copper_condensate_drain", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)


if __name__ == "__main__":
    build()
