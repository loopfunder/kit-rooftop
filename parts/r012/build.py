"""
r012 — Weatherproof Conduit Junction Box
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


def _add_cyl(bm, p0, p1, r0, r1=None, segs=16, cap=True):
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


def _gauge(dial, iron, bright, needle, center, radius, angle):
    """Rolled bezel, recessed enamel dial, engraved graduations and pointer."""
    x, y, z = center
    axis = (0, -1, 0)

    def scale(stations):
        return [(a * radius, b * radius) for a, b in stations]

    _turn(iron, center, scale([(-.08, .85), (.05, 1), (.27, .99), (.32, .88)]), 36, axis)
    _turn(bright, center, scale([(.22, .97), (.27, 1.03), (.39, 1.01),
                                  (.44, .95), (.44, .88), (.29, .88)]), 36, axis, True)
    _turn(dial, center, scale([(.30, .89), (.36, .89)]), 36, axis)
    for i in range(25):
        a = math.radians(-36 + i * 10.5)
        length = .20 if i % 4 == 0 else .10
        r = radius * (.80 - length * .5)
        offset = (x + r * math.cos(a), y - .357 * radius, z + r * math.sin(a))
        _add_box(iron, offset, (length * radius, .04 * radius, .036 * radius),
                 Matrix.Rotation(-a, 4, "Y"))
    for j in range(2):
        _add_box(iron, (x, y - .36 * radius, z - (.36 + j * .095) * radius),
                 ((.36 - .1 * j) * radius, .03 * radius, .04 * radius))
    p = Vector((x, y - .402 * radius, z))
    aim = radius * Vector((math.cos(angle), 0, math.sin(angle)))
    _add_cyl(needle, p - .20 * aim, p + .70 * aim, .070 * radius, .016 * radius, 8)
    _turn(bright, center, scale([(.33, .105), (.44, .10), (.475, .065)]), 12, axis)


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
    # 1. Grounded Chamfered Limestone Equipment Pad (z = 0.0 .. 0.10)
    bm_stone = bmesh.new()
    _add_box(bm_stone, (0.0, 0.0, 0.05), (0.78, 0.54, 0.10), bevel=0.012)
    _link_mesh("r012_limestone_pad", bm_stone, "limestone_coping", uv_scale=1.3)

    # 2. Cast-Iron Stanchion Frame & Weatherproof NEMA 4X Disconnect Enclosure
    bm_iron = bmesh.new()
    # Twin vertical stanchion posts at x = +/- 0.25, y = +0.06
    for sx in (-0.25, 0.25):
        _add_box(bm_iron, (sx, 0.06, 0.115), (0.14, 0.14, 0.030), bevel=0.004)
        for ox in (-0.045, 0.045):
            for oy in (-0.045, 0.045):
                _add_cyl(bm_iron, (sx + ox, 0.06 + oy, 0.125), (sx + ox, 0.06 + oy, 0.150), 0.008, 0.008, segs=6)
        _add_box(bm_iron, (sx, 0.06, 0.68), (0.052, 0.052, 1.12), bevel=0.004)
        # Post cap
        _add_box(bm_iron, (sx, 0.06, 1.25), (0.062, 0.062, 0.020), bevel=0.003)
        # Diagonal brace struts
        _add_cyl(bm_iron, (sx, -0.14, 0.10), (sx, 0.06, 0.42), 0.014, 0.014, segs=8)
        _add_box(bm_iron, (sx, -0.14, 0.108), (0.08, 0.08, 0.018), bevel=0.003)

    # Heavy NEMA 4X cast-iron enclosure box (0.44 x 0.24 x 0.56m, z = 0.56 .. 1.12)
    _add_box(bm_iron, (0.0, -0.08, 0.84), (0.44, 0.24, 0.56), bevel=0.010)
    # Sloped top rain hood overhanging front door
    _add_box(bm_iron, (0.0, -0.09, 1.135), (0.47, 0.28, 0.032), rot_mat=Matrix.Rotation(math.radians(8.0), 4, "X"), bevel=0.005)
    # Recessed gasketed front door leaf
    _add_box(bm_iron, (0.0, -0.205, 0.84), (0.40, 0.026, 0.51), bevel=0.006)
    # Raised panel ribbing on door
    _add_box(bm_iron, (0.0, -0.220, 0.84), (0.32, 0.012, 0.41), bevel=0.004)
    # 3 Heavy barrel hinges on left edge (-X)
    for hz in (0.66, 0.84, 1.02):
        _add_cyl(bm_iron, (-0.215, -0.208, hz - 0.028), (-0.215, -0.208, hz + 0.028), 0.012, 0.012, segs=10)
    # 2 Quarter-turn clamp latches on right edge (+X)
    for lz in (0.72, 0.96):
        _add_box(bm_iron, (0.215, -0.205, lz), (0.035, 0.032, 0.045), bevel=0.004)

    # Side rotary disconnect handle mechanism on +X side wall
    _add_box(bm_iron, (0.235, -0.08, 0.94), (0.035, 0.09, 0.11), bevel=0.004)
    _add_cyl(bm_iron, (0.25, -0.08, 0.94), (0.29, -0.08, 0.94), 0.016, 0.016, segs=10)
    _add_box(bm_iron, (0.29, -0.12, 0.99), (0.026, 0.032, 0.14), rot_mat=Matrix.Rotation(math.radians(32.0), 4, "X"), bevel=0.004)
    _link_mesh("r012_iron_stanchion_nema", bm_iron, "cast_iron_dark", uv_scale=1.5, smooth=True)

    # 3. Brushed Aluminum Twin Rigid Conduit Risers, Couplings, Elbows & Spec Plate
    bm_alu = bmesh.new()
    # Left & Right rigid conduit risers entering bottom of enclosure and extending above as mast
    for rx, r_rad in ((-0.12, 0.024), (0.12, 0.020)):
        # Bottom slab entry stub + elbow up into enclosure
        _add_cyl(bm_alu, (rx, -0.10, 0.10), (rx, -0.10, 0.56), r_rad, r_rad, segs=16)
        # Cast Myers hub & threaded coupling collar
        _add_cyl(bm_alu, (rx, -0.10, 0.53), (rx, -0.10, 0.57), r_rad * 1.45, r_rad * 1.45, segs=12)
        _add_cyl(bm_alu, (rx, -0.10, 0.30), (rx, -0.10, 0.34), r_rad * 1.30, r_rad * 1.30, segs=12)
        # Base escutcheon ring on pad
        _add_cyl(bm_alu, (rx, -0.10, 0.10), (rx, -0.10, 0.125), r_rad * 1.65, r_rad * 1.55, segs=16)

    # Tall top rigid conduit riser from top of box up to weatherhead at z = 1.32
    _add_cyl(bm_alu, (-0.11, -0.08, 1.12), (-0.11, -0.08, 1.29), 0.026, 0.026, segs=16)
    _add_cyl(bm_alu, (-0.11, -0.08, 1.12), (-0.11, -0.08, 1.16), 0.038, 0.038, segs=14)
    # Second side conduit sweeping out the right side & dropping to pad
    # One uninterrupted swept elbow with tangent tails and swaged ends.
    route = [(.211, -.08, .72)]
    for i in range(13):
        a = math.tau * i / 48
        route.append((.29 + .07 * math.sin(a), -.08, .65 + .07 * math.cos(a)))
    route.append((.36, -.08, .105))
    _wire(bm_alu, route, .018, (0, 1, 0), 16)
    _turn(bm_alu, (.218, -.08, .720), [(0, .029), (.024, .029), (.028, .022)], 8, (1, 0, 0))
    _turn(bm_alu, (.36, -.08, .327), [(-.022, .019), (-.018, .024), (.018, .024), (.022, .019)], 12)
    _add_cyl(bm_alu, (0.36, -0.08, 0.10), (0.36, -0.08, 0.125), 0.028, 0.028, segs=14)

    # Brushed aluminum nameplate & danger bezel on front door
    _add_box(bm_alu, (0, -.227, .930), (.212, .009, .187), bevel=.003)
    _add_box(bm_alu, (0, -.227, .735), (.145, .009, .128), bevel=.003)
    _link_mesh("r012_aluminum_conduit_risers", bm_alu, "brushed_aluminum", uv_scale=1.8, smooth=True)

    # 4. Galvanized Steel Strut Crossbars, Conduit Clamps & Weatherhead Cap
    bm_galv = bmesh.new()
    for cz in (0.34, 0.68, 1.00, 1.20):
        _add_box(bm_galv, (0.0, 0.03, cz), (0.56, 0.042, 0.042), bevel=0.004)
    # Strut U-clamps securing lower conduits
    for rx in (-0.12, 0.12):
        _add_box(bm_galv, (rx, -0.04, 0.34), (0.068, 0.11, 0.032), bevel=0.003)
    # Top conduit weatherhead hood at z = 1.29 .. 1.35
    _add_cyl(bm_galv, (-0.11, -0.08, 1.28), (-0.11, -0.08, 1.34), 0.042, 0.028, segs=14)
    _add_box(bm_galv, (-0.11, -0.11, 1.31), (0.065, 0.065, 0.055), bevel=0.005)
    _link_mesh("r012_galvanized_strut_channels", bm_galv, "galvanized_steel", uv_scale=1.7)

    # 5. Oxidized Copper Grounding Bus Lug & Braided Bonding Jumper
    bm_cu = bmesh.new()
    _add_box(bm_cu, (-0.23, -0.04, 0.42), (0.030, 0.07, 0.09), bevel=0.003)
    _add_cyl(bm_cu, (-0.23, -0.04, 0.42), (-0.23, -0.04, 0.12), 0.008, 0.008, segs=8)
    _add_box(bm_cu, (-0.23, -0.04, 0.115), (0.045, 0.045, 0.030), bevel=0.003)
    _link_mesh("r012_copper_ground_lug", bm_cu, "oxidized_copper", uv_scale=2.2)

    dial, iron, bright, copper = [bmesh.new() for _ in range(4)]
    _gauge(dial, iron, bright, copper, (0, -.231, .930), .081, 1.21)
    for dz in (.856, 1.004):
        for dx in (-.09, .09):
            _add_cyl(iron, (dx, -.228, dz), (dx, -.235, dz), .006, segs=6)
    # Enamel flash sign and a pressed zig-zag relief.
    triangle = [(0, .793), (-.066, .684), (.066, .684)]
    flash = [(.003, .765), (-.023, .724), (-.006, .724), (-.017, .698),
             (.023, .736), (.005, .736), (.017, .765)]
    for bm, y, points in ((iron, -.233, triangle), (dial, -.237, flash)):
        _stitch(bm, [[bm.verts.new((x, y + offset, z)) for x, z in points]
                     for offset in (.003, -.002)])

    # Twin over-center latches and the rolled leaves of each hinge.
    catches = bmesh.new()
    for level in (.72, .96):
        _add_box(catches, (.180, -.218, level), (.027, .023, .052), bevel=.004)
        _wire(catches, [(.221, -.219, level - .016), (.217, -.238, level - .016),
                        (.173, -.238, level - .016), (.168, -.238, level - .009),
                        (.168, -.238, level + .009), (.173, -.238, level + .016),
                        (.217, -.238, level + .016), (.221, -.219, level + .016)],
              .0045, (0, 1, 1), 8)
        _add_box(copper, (.213, -.231, level), (.014, .017, .046), bevel=.002)
    for z in (.66, .84, 1.02):
        for lift in (-.022, .022):
            _turn(catches, (-.215, -.208, z + lift),
                  [(-.009, .012), (-.006, .014), (.006, .014), (.009, .012)], 14)
        _add_box(catches, (-.193, -.215, z), (.044, .012, .029), bevel=.002)
        _add_cyl(iron, (-.18, -.218, z), (-.18, -.225, z), .005, segs=6)
    # Toggle grip, ferrules and captive nuts.
    grip = Matrix.Rotation(math.radians(32), 4, "X")
    _add_box(copper, (.290, -.144, 1.028), (.039, .044, .060), grip, .005)
    for x in (-.12, .12):
        for z in (.130, .523):
            _turn(bright, (x, -.10, z), [(-.014, .038), (.009, .038), (.015, .032)], 6)
        for z in (.309, .331):
            _ring(iron, (x, -.10, z), .031 if x < 0 else .026, .002, n=18, m=6)
    for x in (-.25, .25):
        for z in (.34, .68, 1.0, 1.2):
            _turn(bright, (x, .084, z), [(0, .015), (.009, .015), (.013, .010)], 6, (0, 1, 0))
    # Recessed rainhead and the quarter circle of travel on the handle.
    _add_box(iron, (-.11, -.143, 1.302), (.049, .004, .026), bevel=.001)
    for x in (-.124, -.110, -.096):
        _add_box(bright, (x, -.145, 1.302), (.004, .004, .028))
    _turn(bright, (-.11, -.08, 1.17), [(-.012, .037), (.005, .037), (.009, .030)], 8)
    _turn(bright, (.246, -.08, .94), [(0, .048), (.012, .048), (.015, .042)], 32, (1, 0, 0))
    arc = []
    for i in range(9):
        a = math.radians(35 + i * 14)
        v = Vector((0, -.041 * math.sin(a), .041 * math.cos(a)))
        p = Vector((.262, -.080, .940))
        arc.append(p + v)
        if i % 4 == 0:
            _add_cyl(iron, p + v * .64, p + v, .0027, segs=8)
    _wire(iron, arc, .0022, (1, 0, 0), 8)
    _turn(bright, (.300, -.080, .94), [(-.017, .012), (.008, .012), (.010, .009)], 6, (1, 0, 0))
    _link_mesh("r012_meter", dial, "limestone_coping", 1.4, smooth=True)
    _link_mesh("r012_panel_catches", catches, "brushed_aluminum", 1.7, smooth=True)
    _link_mesh("r012_scale_and_sign", iron, "cast_iron_dark", 1.8, smooth=True)
    _link_mesh("r012_conduit_glands", bright, "brushed_aluminum", 2.0, smooth=True)
    _link_mesh("r012_toggle", copper, "oxidized_copper", 2.0, smooth=True)


if __name__ == "__main__":
    build()
