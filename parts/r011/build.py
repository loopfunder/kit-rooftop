"""
r011 — Spun Aluminum Mushroom Exhaust Fan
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


def _add_revolved_profile(bm, profile_rz, segs=40):
    """Revolve a closed 2D (r, z) polygon profile around the Z axis."""
    n = len(profile_rz)
    rings = []
    for k in range(segs):
        a = (2.0 * math.pi * k) / segs
        ca, sa = math.cos(a), math.sin(a)
        rings.append([bm.verts.new((r * ca, r * sa, z)) for r, z in profile_rz])
    for k in range(segs):
        kn = (k + 1) % segs
        for i in range(n):
            inext = (i + 1) % n
            bm.faces.new((rings[k][i], rings[kn][i], rings[kn][inext], rings[k][inext]))


def _spun_uv(mesh, profiles):
    """Align the brushed texture with the lathe, preserving profile distances."""
    rows = {}
    for profile in profiles:
        v = 0
        for i, station in enumerate(profile):
            if i:
                v += math.dist(profile[i - 1], station)
            rows[station] = v
    uv = mesh.uv_layers.active.data
    for face in mesh.polygons:
        coords = [mesh.vertices[i].co for i in face.vertices]
        rz = [(round(math.hypot(p.x, p.y), 5), round(p.z, 5)) for p in coords]
        if any(point not in rows for point in rz):
            continue
        base = math.atan2(coords[0].y, coords[0].x)
        for i, loop in enumerate(face.loop_indices):
            delta = math.remainder(math.atan2(coords[i].y, coords[i].x) - base, math.tau)
            uv[loop].uv = (4 * (base + delta) / math.tau, 1.8 * rows[rz[i]])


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
    # 1. Grounded Chamfered Limestone Roof Curb Base (z = 0.0 .. 0.10)
    bm_stone = bmesh.new()
    _add_box(bm_stone, (0.0, 0.0, 0.05), (1.06, 1.06, 0.10), bevel=0.012)
    _link_mesh("r011_limestone_curb_base", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Galvanized Insulated Duct Curb, Flashing Skirt & Throat Collar (z = 0.10 .. 0.55)
    bm_galv = bmesh.new()
    # Insulated square roof curb box with slight inward taper
    _add_box(bm_galv, (0.0, 0.0, 0.25), (0.86, 0.86, 0.30), bevel=0.010)
    # Base flashing apron
    _add_box(bm_galv, (0.0, 0.0, 0.115), (0.98, 0.98, 0.03), bevel=0.004)
    # Corner seam cleats
    for sx in (-0.43, 0.43):
        for sy in (-0.43, 0.43):
            _add_box(bm_galv, (sx, sy, 0.25), (0.035, 0.035, 0.30), bevel=0.003)
    # Top curb counter-flashing cap apron
    _add_box(bm_galv, (0.0, 0.0, 0.415), (0.92, 0.92, 0.035), bevel=0.006)
    # Circular transition throat collar (z = 0.43 .. 0.56)
    _add_cyl(bm_galv, (0.0, 0.0, 0.43), (0.0, 0.0, 0.56), 0.34, 0.31, segs=32)
    # Lower inlet baffle ring
    _add_cyl(bm_galv, (0.0, 0.0, 0.54), (0.0, 0.0, 0.57), 0.36, 0.36, segs=32)
    _link_mesh("r011_galvanized_curb_skirt", bm_galv, "galvanized_steel", uv_scale=1.25)

    # 3. Spun Aluminum Mushroom Dome Cowl, Bird-Screen Intake Louvers & Impeller Blades
    bm_alu = bmesh.new()
    # Upper spun-aluminum mushroom shroud (hollow solid shell profile, z = 0.62 .. 0.96)
    # The rolled lower skirt, shoulder and return are one folded shell.
    cowl_profile = [
        (.512, .642), (.514, .632), (.523, .626), (.533, .628),
        (.540, .636), (.541, .649), (.537, .702), (.518, .757),
        (.490, .797), (.448, .837), (.401, .875), (.349, .906),
        (.286, .931), (.210, .950), (.180, .930), (.180, .910),
        (.280, .899), (.369, .862), (.447, .807), (.488, .754), (.505, .694),
    ]
    _add_revolved_profile(bm_alu, cowl_profile, segs=64)

    # Recessed top spun aluminum louver cap (z = 0.925 .. 0.99, seated solidly onto cowl top rim)
    cap_profile = [
        (0.02, 0.99),
        (0.18, 0.98),
        (0.23, 0.95),
        (0.21, 0.925),
        (0.02, 0.935),
    ]
    _add_revolved_profile(bm_alu, cap_profile, segs=48)

    # Lower bellmouth spun drip apron ring (z = 0.54 .. 0.61)
    apron_profile = [
        (0.31, 0.56),
        (0.46, 0.54),
        (0.48, 0.56),
        (0.45, 0.58),
        (0.32, 0.59),
    ]
    _add_revolved_profile(bm_alu, apron_profile, segs=48)

    # 20 vertical bird-screen guard bars around perimeter anchored between apron and cowl rim
    for k in range(20):
        a = (2.0 * math.pi * k) / 20.0
        ca, sa = math.cos(a), math.sin(a)
        _add_cyl(bm_alu, (0.43 * ca, 0.43 * sa, 0.56), (0.505 * ca, 0.505 * sa, 0.66), 0.006, 0.006, segs=6)
    # 10 radial backward-inclined centrifugal impeller blades inside intake gap
    for k in range(10):
        a = (2.0 * math.pi * k) / 10.0
        rot_b = Matrix.Rotation(a, 4, "Z") @ Matrix.Rotation(math.radians(24.0), 4, "Z") @ Matrix.Rotation(math.radians(15.0), 4, "X")
        bx = 0.24 * math.cos(a)
        by = 0.24 * math.sin(a)
        _add_box(bm_alu, (bx, by, 0.62), (0.18, 0.012, 0.11), rot_mat=rot_b, bevel=0.002)

    spun = _link_mesh("r011_aluminum_mushroom_cowl", bm_alu, "brushed_aluminum", uv_scale=1.5, smooth=True)

    # 4. Cast-Iron Motor Bell Housing, Support Struts, Flange Bolts & NEMA Disconnect Box
    _spun_uv(spun.data, [cowl_profile, cap_profile, apron_profile])
    cage = bmesh.new()
    for level in (.582, .604, .626, .648):
        _ring(cage, (0, 0, level), .43 + .75 * (level - .56), .004, n=60, m=6)
    _link_mesh("r011_intake_cage", cage, "brushed_aluminum", 1.6, smooth=True)
    cage = bmesh.new()
    # Stand-off studs, nut and a neoprene washer close the raised center.
    _turn(cage, (0, 0, .983), [(-.018, .038), (.009, .047), (.014, .045)], 32)
    _ring(cage, (0, 0, .953), .219, .006, n=56, m=6)
    _link_mesh("r011_cowl_seals", cage, "cast_iron_dark", 1.6, smooth=True)
    bm_iron = bmesh.new()
    # Center motor hub & cooling fins
    _add_cyl(bm_iron, (0.0, 0.0, 0.56), (0.0, 0.0, 0.88), 0.11, 0.10, segs=20)
    for fz in (0.64, 0.68, 0.72, 0.76):
        _add_cyl(bm_iron, (0.0, 0.0, fz), (0.0, 0.0, fz + 0.010), 0.128, 0.128, segs=20)
    # 4 heavy cast-iron cowl support struts anchored from apron into cowl wall
    for k in range(4):
        a = k * math.pi * 0.5 + math.radians(45.0)
        ca, sa = math.cos(a), math.sin(a)
        _add_cyl(bm_iron, (0.32 * ca, 0.32 * sa, 0.56), (0.395 * ca, 0.395 * sa, 0.85), 0.015, 0.015, segs=8)
    # Curb mounting perimeter anchor bolts
    for i in range(4):
        off = -0.33 + i * 0.22
        for sy in (-0.46, 0.46):
            _add_cyl(bm_iron, (off, sy, 0.125), (off, sy, 0.15), 0.009, 0.009, segs=6)
        for sx in (-0.46, 0.46):
            _add_cyl(bm_iron, (sx, off, 0.125), (sx, off, 0.15), 0.009, 0.009, segs=6)
    # Side-mounted weatherproof NEMA disconnect switch box (on -Y curb wall)
    _add_box(bm_iron, (0.18, -0.46, 0.26), (0.16, 0.08, 0.20), bevel=0.006)
    _add_box(bm_iron, (0.18, -0.505, 0.26), (0.13, 0.015, 0.17), bevel=0.003)
    # Rotary switch handle
    _add_box(bm_iron, (0.275, -0.46, 0.29), (0.035, 0.04, 0.07), rot_mat=Matrix.Rotation(math.radians(-25.0), 4, "X"), bevel=0.003)
    _link_mesh("r011_iron_motor_disconnect", bm_iron, "cast_iron_dark", uv_scale=1.6)

    # 5. Oxidized Copper Conduit & Grounding Strap
    bm_cu = bmesh.new()
    elbow = [(.18, -.46, .35)]
    for i in range(8):
        a = i * math.pi / 14
        elbow.append((.18, -.422 - .038 * math.cos(a), .435 + .038 * math.sin(a)))
    elbow.extend([(.18, -.344, .473), (.18, -.321, .464), (.18, -.306, .435)])
    _wire(bm_cu, elbow, .012, (1, 0, 0))
    _turn(bm_cu, (.18, -.46, .351), [(0, .025), (.019, .025), (.028, .017)], 8)
    _turn(bm_cu, (0, 0, .995), [(-.010, .027), (.018, .027), (.025, .019)], 6)
    _turn(bm_cu, (0, 0, 1.018), [(-.004, .014), (.005, .014), (.010, .009)], 16)
    _add_box(bm_cu, (-0.18, -0.44, 0.16), (0.05, 0.03, 0.07), bevel=0.003)
    _link_mesh("r011_copper_ground_conduit", bm_cu, "oxidized_copper", uv_scale=2.0)

    switch, plate = bmesh.new(), bmesh.new()
    _turn(plate, (.18, -.510, .26), [(0, .051), (.009, .052), (.013, .045)], 28, (0, -1, 0))
    _turn(switch, (.18, -.520, .26), [(0, .037), (.011, .033), (.015, .029)], 24, (0, -1, 0))
    _add_box(switch, (.18, -.539, .260), (.019, .018, .084), Matrix.Rotation(.53, 4, "Y"), .003)
    for dx in (-.049, .049):
        for dz in (-.067, .067):
            _add_cyl(plate, (.18 + dx, -.510, .26 + dz), (.18 + dx, -.517, .26 + dz), .005, segs=6)
    for a in range(8):
        x, y = .392 * math.cos(a * math.tau / 8), .392 * math.sin(a * math.tau / 8)
        _turn(plate, (x, y, .431), [(-.002, .020), (.006, .020)], 12)
        _turn(switch, (x, y, .435), [(0, .014), (.016, .014), (.019, .010)], 6)
    # Four removable spring clips return underneath the apron.
    for j in range(4):
        a = j * math.tau / 4 + math.pi / 4
        radial = Vector((math.cos(a), math.sin(a), 0))
        across = Vector((-math.sin(a), math.cos(a), 0))
        route = [(.456, .548), (.480, .552), (.493, .561),
                 (.538, .625), (.546, .636), (.546, .649),
                 (.539, .688), (.532, .719)]
        ribs = []
        for r, z in route:
            p = radial * r + Vector((0, 0, z))
            ribs.append([switch.verts.new(p + across * u + radial * v) for u, v in
                         [(-.016, -.0035), (.016, -.0035), (.016, .0035), (-.016, .0035)]])
        _stitch(switch, ribs)
        _turn(plate, radial * .526 + Vector((0, 0, .703)),
              [(0, .011), (.015, .011), (.018, .008)], 6, radial)
    _link_mesh("r011_disconnect_switch", switch, "oxidized_copper", 1.9, smooth=True)
    _link_mesh("r011_faceplate", plate, "brushed_aluminum", 1.5, smooth=True)


if __name__ == "__main__":
    build()
