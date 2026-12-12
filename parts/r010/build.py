"""
r010 — Galvanized Fire Escape Roof Hatch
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
    # Hatch curb outer footprint ~1.36 x 1.36m, height <= 0.86m (lid cracked open 20 deg around +Y hinge)
    hinge_y = 0.50
    hinge_z = 0.37
    lid_ang = math.radians(-20.0)  # lifts front (-Y) edge upward
    rot_lid = Matrix.Rotation(lid_ang, 4, "X")
    lid_rot3 = rot_lid.to_3x3()
    hinge_pt = Vector((0.0, hinge_y, hinge_z))

    def lid_pt(lx, ly, lz):
        return hinge_pt + lid_rot3 @ Vector((lx, ly - hinge_y, lz))

    # 1. Grounded Limestone Curb Pad (z = 0.0 .. 0.09)
    bm_stone = bmesh.new()
    for side in (-1, 1):
        _add_box(bm_stone, (0, side * .555, .045), (1.38, .270, .090), bevel=.008)
        _add_box(bm_stone, (side * .555, 0, .045), (.270, .839, .090), bevel=.008)
    _link_mesh("r010_limestone_curb_pad", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Galvanized Steel Insulated Curb Walls, Counterflashing Skirt & Ribbed Hatch Lid
    bm_galv = bmesh.new()
    # Hollow insulated curb walls (4 walls forming 1.06 x 1.06m outer, 0.86 x 0.86m clear opening)
    _add_box(bm_galv, (0.0, -0.48, 0.225), (1.06, 0.10, 0.27), bevel=0.006)
    _add_box(bm_galv, (0.0, 0.48, 0.225), (1.06, 0.10, 0.27), bevel=0.006)
    _add_box(bm_galv, (-0.48, 0.0, 0.225), (.10, .867, .27), bevel=0.006)
    _add_box(bm_galv, (0.48, 0.0, 0.225), (.10, .867, .27), bevel=0.006)
    # Perimeter roof flange skirt
    for sx in (-1, 1):
        _add_box(bm_galv, (sx * 0.56, 0.0, 0.11), (0.12, 1.24, 0.03), bevel=0.004)
    for sy in (-1, 1):
        _add_box(bm_galv, (0.0, sy * 0.56, 0.11), (1.12, 0.12, 0.03), bevel=0.004)

    # Hinged insulated hatch lid (1.12 x 1.12m) with deep drip skirt & 6 standing stiffening ribs
    _add_box(bm_galv, lid_pt(0.0, 0.0, 0.045), (1.12, 1.12, 0.055), rot_mat=rot_lid, bevel=0.006)
    # Lid perimeter drip lip
    _add_box(bm_galv, lid_pt(0.0, -0.545, 0.015), (1.14, 0.03, 0.055), rot_mat=rot_lid, bevel=0.003)
    _add_box(bm_galv, lid_pt(0.0, 0.545, 0.015), (1.14, 0.03, 0.055), rot_mat=rot_lid, bevel=0.003)
    _add_box(bm_galv, lid_pt(-0.545, 0.0, 0.015), (0.03, 1.08, 0.055), rot_mat=rot_lid, bevel=0.003)
    _add_box(bm_galv, lid_pt(0.545, 0.0, 0.015), (0.03, 1.08, 0.055), rot_mat=rot_lid, bevel=0.003)
    for rx in (-0.42, -0.25, -0.08, 0.08, 0.25, 0.42):
        _add_box(bm_galv, lid_pt(rx, 0.0, 0.080), (0.035, 1.02, 0.022), rot_mat=rot_lid, bevel=0.003)
    _link_mesh("r010_galvanized_hatch_curb", bm_galv, "galvanized_steel", uv_scale=1.2)

    # 3. Cast-Iron Curb Flange, Hinges, Counterbalance Springs, Grab Rail & Latch Hasp
    bm_iron = bmesh.new()
    # Heavy bolted curb top gasket flange
    _add_box(bm_iron, (0.0, -0.48, 0.365), (1.08, 0.11, 0.022), bevel=0.004)
    _add_box(bm_iron, (0.0, 0.48, 0.365), (1.08, 0.11, 0.022), bevel=0.004)
    _add_box(bm_iron, (-0.48, 0.0, 0.365), (0.11, 0.86, 0.022), bevel=0.004)
    _add_box(bm_iron, (0.48, 0.0, 0.365), (0.11, 0.86, 0.022), bevel=0.004)
    # 3 heavy barrel hinges along rear (+Y)
    for hx in (-0.36, 0.0, 0.36):
        _add_cyl(bm_iron, (hx - 0.05, 0.54, 0.37), (hx + 0.05, 0.54, 0.37), 0.020, 0.020, segs=12)
        _add_box(bm_iron, (hx, 0.55, 0.29), (0.06, 0.03, 0.14), bevel=0.003)
        _add_box(bm_iron, lid_pt(hx, 0.44, 0.072), (0.055, 0.22, 0.018), rot_mat=rot_lid, bevel=0.003)

    # Twin counterbalance spring cylinders inside left & right curb walls
    for sx in (-0.40, 0.40):
        p_base = Vector((sx, 0.28, 0.16))
        p_top = lid_pt(sx, 0.05, 0.01)
        _add_cyl(bm_iron, p_base, p_base.lerp(p_top, .55), 0.028, 0.028, segs=14)
        _add_cyl(bm_iron, p_base.lerp(p_top, .55), p_top, 0.016, 0.016, segs=10)
        # Latch hold-open arm anchored solidly from left curb wall to underside of tilted lid
        if sx < 0:
            p_arm_bot = Vector((-0.445, -0.02, 0.32))
            p_arm_top = lid_pt(-0.42, -0.25, 0.035)
            _add_cyl(bm_iron, p_arm_bot, p_arm_top, 0.011, 0.011, segs=8)

    # Exterior padlock latch hasp & staple at front (-Y)
    _add_box(bm_iron, (0.0, -0.55, 0.32), (0.12, 0.03, 0.10), bevel=0.004)
    _add_box(bm_iron, lid_pt(0.0, -0.56, 0.01), (0.055, 0.025, 0.09), rot_mat=rot_lid, bevel=0.003)

    # Heavy tubular rooftop safety grab rail rising on right (+X) side (z = 0.22 .. 0.85)
    rail = [(.56, -.34, .22), (.56, -.34, .756)]
    for side in (-1, 1):
        for j in range(11):
            a = math.pi * (j if side == -1 else 10 - j) / 20
            rail.append((.56, side * (.274 + .066 * math.cos(a)), .776 + .066 * math.sin(a)))
    rail.append((.56, .34, .22))
    _wire(bm_iron, rail, .018, (1, 0, 0), n=14)
    _add_cyl(bm_iron, (0.56, -0.34, 0.54), (0.56, 0.34, 0.54), 0.014, 0.014, segs=10)
    for sy in (-0.34, 0.34):
        _add_cyl(bm_iron, (0.48, sy, 0.24), (0.56, sy, 0.24), 0.018, 0.018, segs=10)
        _add_cyl(bm_iron, (0.48, sy, 0.34), (0.56, sy, 0.34), 0.016, 0.016, segs=10)
    _link_mesh("r010_iron_hardware_rail", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 4. Brushed Aluminum Pull Handle, Spec Plate & Curb Flange Bolts
    bm_alu = bmesh.new()
    # Front lid grab handle
    p_h0 = lid_pt(-0.12, -0.44, 0.085)
    p_h1 = lid_pt(0.12, -0.44, 0.085)
    _add_cyl(bm_alu, p_h0 + lid_rot3 @ Vector((0, 0, -0.02)), p_h0 + lid_rot3 @ Vector((0, 0, 0.045)), 0.011, 0.011, segs=10)
    _add_cyl(bm_alu, p_h1 + lid_rot3 @ Vector((0, 0, -0.02)), p_h1 + lid_rot3 @ Vector((0, 0, 0.045)), 0.011, 0.011, segs=10)
    _add_cyl(bm_alu, p_h0 + lid_rot3 @ Vector((0, 0, 0.045)), p_h1 + lid_rot3 @ Vector((0, 0, 0.045)), 0.012, 0.012, segs=12)
    # Nameplate on front curb face
    _add_box(bm_alu, (0.28, -0.535, 0.24), (0.18, 0.012, 0.08), bevel=0.002)
    # Flange perimeter anchor bolts
    for i in range(5):
        off = -0.46 + i * 0.23
        for sy in (-0.58, 0.58):
            _add_cyl(bm_alu, (off, sy, 0.12), (off, sy, 0.145), 0.009, 0.009, segs=6)
        for sx in (-0.58, 0.58):
            _add_cyl(bm_alu, (sx, off, 0.12), (sx, off, 0.145), 0.009, 0.009, segs=6)
    _link_mesh("r010_aluminum_latch_trim", bm_alu, "brushed_aluminum", uv_scale=1.8)

    # 5. Oxidized Copper Corner Flashing Gussets & Hinge/Latch Pins
    bm_cu = bmesh.new()
    for sx in (-0.54, 0.54):
        for sy in (-0.54, 0.54):
            _add_box(bm_cu, (sx, sy, 0.125), (0.14, 0.14, 0.036), bevel=0.004)
    for hx in (-0.36, 0.0, 0.36):
        _add_cyl(bm_cu, (hx - 0.06, 0.54, 0.37), (hx + 0.06, 0.54, 0.37), 0.011, 0.011, segs=10)
    _link_mesh("r010_copper_flashing_pins", bm_cu, "oxidized_copper", uv_scale=2.0)

    # The curb opens all the way through the stone. Leave the first two
    # ladder rungs and their knurled anti-slip sleeves visible in the well.
    rungs, grip, pins, latch = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    for side in (-1, 1):
        x = .217 * side
        _add_cyl(rungs, (x, .319, .011), (x, .319, .351), .018, segs=18)
        for z in (.095, .298):
            _add_cyl(rungs, (x, .319, z), (x, .438, z), .014, segs=16)
        for y in (-.34, .34):
            _turn(pins, (.56, y, .24 if side == -1 else .34),
                  [(-.024, .024), (-.020, .026), (.019, .026), (.025, .024)], n=16)
    for z in (.085, .296):
        _add_cyl(rungs, (-.222, .319, z), (.222, .319, z), .014, segs=16)
        for i in range(13):
            x = -.170 + .028 * i
            _add_cyl(grip, (x - .008, .319, z), (x + .008, .319, z), .016, segs=12)
    _link_mesh("r010_rungs", rungs, "brushed_aluminum", 2.2, smooth=True)

    # Hasp staple with a turned cam and separate keeper on the free edge.
    _wire(latch, [(-.033, -.558, .325), (-.033, -.582, .325),
                  (-.025, -.596, .325), (.025, -.596, .325),
                  (.033, -.582, .325), (.033, -.558, .325)], .006, (0, 0, 1), n=12)
    _add_cyl(latch, lid_pt(-.048, -.561, -.018), lid_pt(.048, -.561, -.018), .011, segs=16)
    _add_box(latch, lid_pt(0, -.568, .010), (.077, .015, .046), rot_lid, bevel=.004)
    for z in (.297, .349):
        for x in (-.042, .042):
            _add_cyl(pins, (x, -.563, z), (x, -.570, z), .006, segs=6)
    for x in (-.36, 0, .36):
        for i in (-1, 1):
            _add_cyl(pins, lid_pt(x, .428 + i * .068, .079),
                     lid_pt(x, .428 + i * .068, .088), .009, segs=6)
    for y in (-.34, .34):
        _turn(grip, (.56, y, .678), [(-.085, .018), (-.077, .022),
                                     (.071, .022), (.079, .018)], n=20)
    _add_cyl(grip, lid_pt(-.084, -.44, .130), lid_pt(.084, -.44, .130), .015, segs=16)
    # Knuckle pins and a wound return spring around each counterbalance.
    for x in (-.40, .40):
        bottom, top = Vector((x, .28, .16)), lid_pt(x, .05, .01)
        axis = (top - bottom).normalized()
        v = Vector((1, 0, 0))
        w = axis.cross(v)
        path = []
        for k in range(81):
            t = k / 80
            angle = 8 * math.tau * t
            p = bottom.lerp(top, .52 + .375 * t)
            path.append(p + .024 * (v * math.cos(angle) + w * math.sin(angle)))
        _wire(latch, path, .0044, axis, n=7)
        _add_cyl(pins, top - .029 * v, top + .029 * v, .017, segs=12)
    for x in (.209, .351):
        for z in (.214, .266):
            _add_cyl(latch, (x, -.540, z), (x, -.545, z), .005, segs=8)
    for j in range(3):
        _add_box(grip, (.257, -.541, .254 - .011 * j),
                 (.059 + .017 * j, .002, .003))
    for i in range(12):
        _add_box(grip, (.301 + .0036 * i, -.541, .241), (.0015, .002, .025 + i % 2 * .007))
    _link_mesh("r010_grip_sleeves", grip, "roof_membrane_slate", 2.5, smooth=True)
    _link_mesh("r010_toggle_latch", latch, "oxidized_copper", 2.4, smooth=True)
    _link_mesh("r010_rail_fittings", pins, "brushed_aluminum", 1.9, smooth=True)


if __name__ == "__main__":
    build()
