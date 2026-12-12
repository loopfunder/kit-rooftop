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


def _chain(bm, hook, ear, count):
    """Equal-length links on a hanging curve. Alternate each eye by 90 degrees."""
    path = []
    lengths = [0]
    for i in range(81):
        t = i / 80
        drop = 4 * t * (1 - t)
        p = hook.lerp(ear, t) - Vector((0, .032, .119)) * drop
        if i:
            lengths.append(lengths[-1] + (p - path[-1]).length)
        path.append(p)
    joints = []
    for i in range(count + 1):
        s = lengths[-1] * i / count
        k = next(j for j in range(1, len(lengths)) if lengths[j] >= s - 1e-9)
        t = (s - lengths[k - 1]) / (lengths[k] - lengths[k - 1])
        joints.append(path[k - 1].lerp(path[k], t))
    side = (ear - hook).cross(Vector((0, 0, 1))).normalized()
    for i in range(count):
        a, b = joints[i:i + 2]
        axis = (b - a).normalized()
        up = axis.cross(side).normalized()
        tangent = up if i % 2 else up.cross(axis).normalized()
        normal = axis.cross(tangent).normalized()
        rings = []
        for sign in (-1, 1):
            center = a + .007 * axis if sign < 0 else b - .007 * axis
            for step in range(6):
                angle = math.pi * (step / 5 - .5)
                along = sign * (axis * math.cos(angle) + tangent * math.sin(angle))
                ring = []
                for k in range(6):
                    theta = math.tau * k / 6
                    delta = along * math.cos(theta) + normal * math.sin(theta)
                    ring.append(bm.verts.new(center + .010 * along + .0035 * delta))
                rings.append(ring)
        _stitch(bm, rings, True)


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
    # 1. Grounded Chamfered Limestone Roof Curb Pad (z = 0.0 .. 0.11)
    bm_stone = bmesh.new()
    _add_box(bm_stone, (0.0, 0.0, 0.055), (0.70, 0.70, 0.11), bevel=0.014)
    _link_mesh("r016_limestone_curb", bm_stone, "limestone_coping", uv_scale=1.3)

    # 2. Red-Iron Standpipe Riser, Siamese Y-Manifold & Valve Body (terracotta_clay red oxide tone)
    bm_red = bmesh.new()
    # Vertical main standpipe riser (z = 0.14 .. 0.88)
    _add_cyl(bm_red, (0.0, 0.0, 0.14), (0.0, 0.0, 0.62), 0.095, 0.095, segs=24)
    # Center cast Siamese manifold body & upper bonnet neck
    _turn(bm_red, (0, 0, .60), [(.003, .094), (.012, .108), (.033, .115),
                                 (.131, .112), (.210, .103), (.241, .095),
                                 (.256, .081), (.265, .058)], 30)
    for z in (.18, .383, .466, .596):
        _turn(bm_red, (0, 0, z), [(-.012, .094), (-.006, .107), (.006, .107), (.012, .094)], 26)
    _turn(bm_red, (0, 0, .86), [(-.009, .064), (.024, .068), (.036, .057),
                                (.130, .053), (.159, .078), (.170, .079)], 28)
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
    # A lobed handwheel, with the swept ribs meeting the underside of the rim.
    wheel = bmesh.new()
    ribs = []
    for i in range(60):
        a = math.tau * i / 60
        ring = []
        for j in range(8):
            theta = math.tau * j / 8
            r = .164 + .004 * math.cos(15 * a) + .017 * math.cos(theta)
            ring.append(wheel.verts.new((r * math.cos(a), r * math.sin(a), 1.153 + .016 * math.sin(theta))))
        ribs.append(ring)
    _stitch(wheel, ribs, True)
    for k in range(5):
        rib = []
        for j in range(6):
            t = j / 5
            a = math.tau * k / 5 + .28 * math.sin(t * math.pi * .80)
            r = .029 + t * .133
            rib.append((r * math.cos(a), r * math.sin(a), 1.134 + t * .019))
        _wire(wheel, rib, .0125, (0, 0, 1))
    _link_mesh("r016_handwheel", wheel, "cast_iron_dark", 1.8, smooth=True)
    _link_mesh("r016_iron_flanges_wheel", bm_iron, "cast_iron_dark", uv_scale=1.6, smooth=True)

    # 4. Oxidized Copper/Brass Hose Couplings, Lugged Caps & Retaining Chains
    bm_cu, chain = bmesh.new(), bmesh.new()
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
        # Forged chain ears, separate oval links and an embossed cap boss.
        p_hook = Vector((sx * .098, -.064, .551))
        down = -dir_v.cross(perp)
        p_ear = p_swivel + .023 * dir_v + .070 * down
        _add_cyl(bm_cu, p_ear - .022 * down, p_ear + .006 * down, .015, .012, 12)
        _turn(bm_cu, p_cap, [(-.006, .049), (.003, .046), (.006, .042)], 22, dir_v)
        _turn(bm_cu, p_cap, [(.002, .020), (.022, .020), (.025, .016)], 4, dir_v)
        _add_box(bm_cu, p_hook, (.032, .031, .033), bevel=.003)
        _chain(chain, p_hook, p_ear, 12)
    _link_mesh("r016_cap_chain", chain, "brushed_aluminum", 2.1, smooth=True)
    # Valve stem nut at very top
    _add_cyl(bm_cu, (0.0, 0.0, 1.17), (0.0, 0.0, 1.215), 0.022, 0.020, segs=6)
    _link_mesh("r016_copper_hose_caps", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)

    # 5. Brushed Aluminum Pressure Gauge & Inspection Tag Plate
    bm_alu = bmesh.new()
    # Pressure gauge mounted forward on bonnet neck
    _add_cyl(bm_alu, (0.0, -0.05, 0.94), (0.0, -0.10, 0.94), 0.012, 0.012, segs=10)
    _turn(bm_alu, (0, -.09, .94), [(-.008, .026), (.002, .051), (.020, .061)], 28, (0, -1, 0))
    dial, scales, hand = [bmesh.new() for _ in range(3)]
    _gauge(dial, scales, bm_alu, hand, (0, -.108, .94), .067, .92)
    _link_mesh("r016_pressure_dial", dial, "limestone_coping", 1.7, smooth=True)
    _link_mesh("r016_calibration", scales, "cast_iron_dark", 1.8, smooth=True)
    _link_mesh("r016_pointer", hand, "terracotta_clay", 1.6, smooth=True)
    # Stamped inspection plate on main riser
    _add_box(bm_alu, (0.0, -0.098, 0.30), (0.11, 0.010, 0.065), bevel=0.002)
    # Captive nuts on the curb, split flanges and bonnet.
    for level, count, radius in ((.157, 8, .16), (.449, 6, .116), (1.059, 6, .066)):
        for i in range(count):
            a = math.tau * i / count
            p = (radius * math.cos(a), radius * math.sin(a), level)
            _turn(bm_alu, p, [(-.005, .013), (.012, .013), (.015, .0095)], 6)
    for side in (-1, 1):
        _turn(bm_alu, (.14 * side, -.09, .817),
              [(-.005, .019), (.013, .019), (.016, .014)], 6)
    _turn(bm_alu, (0, 0, 1.171), [(-.007, .030), (.005, .030), (.010, .024)], 22)
    _link_mesh("r016_aluminum_gauge_plate", bm_alu, "brushed_aluminum", uv_scale=2.0, smooth=True)

    # Cast FIRE lettering. The raised strokes remain geometry in every viewer.
    letters = bmesh.new()
    glyphs = [
        [[(0, 0), (0, 6), (3, 6)], [(0, 3), (2.5, 3)]],
        [[(0, 0), (3, 0)], [(1.5, 0), (1.5, 6)], [(0, 6), (3, 6)]],
        [[(0, 0), (0, 6), (2.5, 6), (3, 5), (3, 4), (2.5, 3), (0, 3)], [(1, 3), (3, 0)]],
        [[(3, 0), (0, 0), (0, 6), (3, 6)], [(0, 3), (2.5, 3)]],
    ]
    for k, glyph in enumerate(glyphs):
        for stroke in glyph:
            for p, q in zip(stroke, stroke[1:]):
                x = -.041 + k * .023 + .00225 * (p[0] + q[0])
                z = .286 + .00225 * (p[1] + q[1])
                tilt = math.atan2(q[1] - p[1], q[0] - p[0])
                _add_box(letters, (x, -.103, z), (.0045 * math.dist(p, q) + .003, .003, .0035),
                         Matrix.Rotation(-tilt, 4, "Y"))
    _link_mesh("r016_fire_plate", letters, "cast_iron_dark", 1.9)


if __name__ == "__main__":
    build()
