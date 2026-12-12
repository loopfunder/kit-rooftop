"""
r013 — Copper Lightning Rod Arrestor Mast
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


def _add_torus_ring(bm, center, r_major, r_minor, maj_segs=24, min_segs=10):
    cx, cy, cz = center
    rings = []
    for i in range(maj_segs):
        a = (2.0 * math.pi * i) / maj_segs
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(min_segs):
            b = (2.0 * math.pi * j) / min_segs
            cb, sb = math.cos(b), math.sin(b)
            rad = r_major + r_minor * cb
            ring.append(bm.verts.new((cx + rad * ca, cy + rad * sa, cz + r_minor * sb)))
        rings.append(ring)
    for i in range(maj_segs):
        inext = (i + 1) % maj_segs
        for j in range(min_segs):
            jnext = (j + 1) % min_segs
            bm.faces.new((rings[i][j], rings[inext][j], rings[inext][jnext], rings[i][jnext]))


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
    # 1. Grounded Heavy Limestone Anchor Block (z = 0.0 .. 0.30)
    bm_stone = bmesh.new()
    _add_box(bm_stone, (0.0, 0.0, 0.10), (0.64, 0.64, 0.20), bevel=0.015)
    _add_box(bm_stone, (0.0, 0.0, 0.24), (0.50, 0.50, 0.08), bevel=0.012)
    _add_box(bm_stone, (0.0, 0.0, 0.29), (0.38, 0.38, 0.03), bevel=0.006)
    _link_mesh("r013_limestone_anchor_block", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Cast-Iron Base Flange, Radial Gusset Ribs & Standoff Saddles
    bm_iron = bmesh.new()
    _add_cyl(bm_iron, (0.0, 0.0, 0.30), (0.0, 0.0, 0.34), 0.16, 0.15, segs=24)
    for k in range(6):
        a = (2.0 * math.pi * k) / 6.0
        _add_cyl(bm_iron, (0.125 * math.cos(a), 0.125 * math.sin(a), 0.33), (0.125 * math.cos(a), 0.125 * math.sin(a), 0.365), 0.011, 0.011, segs=6)
    # 4 radial cast-iron strengthening gussets
    for k in range(4):
        a = k * math.pi * 0.5
        rot_z = Matrix.Rotation(a, 4, "Z")
        _add_box(bm_iron, (0.085 * math.cos(a), 0.085 * math.sin(a), 0.42), (0.07, 0.020, 0.16), rot_mat=rot_z, bevel=0.003)
    # 3 Standoff saddle brackets along mast for braided down-conductor strap
    for sz in (0.72, 1.34, 1.96):
        _add_cyl(bm_iron, (0.0, 0.0, sz - 0.016), (0.0, 0.0, sz + 0.016), 0.048, 0.048, segs=18)
        _add_box(bm_iron, (0.065, 0.0, sz), (0.09, 0.032, 0.026), bevel=0.003)
    _link_mesh("r013_iron_flange_standoffs", bm_iron, "cast_iron_dark", uv_scale=1.6)

    # 3. Oxidized Copper Tapered Mast, Multi-Point Air Terminal Spire & Braided Ground Strap
    bm_cu = bmesh.new()
    # Stepped lower copper socket & main tapered arrestor mast (z = 0.34 .. 2.38)
    _add_cyl(bm_cu, (0.0, 0.0, 0.34), (0.0, 0.0, 0.56), 0.056, 0.046, segs=24)
    _add_cyl(bm_cu, (0.0, 0.0, 0.56), (0.0, 0.0, 2.36), 0.042, 0.022, segs=24)
    # Decorative turned bronze/copper transition rings
    for cz, rm in ((0.56, 0.054), (1.15, 0.044), (1.75, 0.038), (2.36, 0.040)):
        _add_torus_ring(bm_cu, (0.0, 0.0, cz), rm, 0.010, maj_segs=22, min_segs=10)
    # Central sharp copper air-terminal spire (z = 2.36 .. 2.72)
    _add_cyl(bm_cu, (0.0, 0.0, 2.36), (0.0, 0.0, 2.72), 0.022, 0.003, segs=20)
    # 3 Splayed peripheral collector points around crown (Franklin-style multi-point head)
    for k in range(3):
        a = (2.0 * math.pi * k) / 3.0
        ca, sa = math.cos(a), math.sin(a)
        p_root = (0.024 * ca, 0.024 * sa, 2.36)
        p_tip = (0.145 * ca, 0.145 * sa, 2.58)
        _add_cyl(bm_cu, p_root, p_tip, 0.008, 0.002, segs=10)

    # Braided copper down-conductor strap running through standoffs down to ground clamp
    # Three stranded conductors run through the saddle blocks. Their common
    # tail follows the actual stepped outline of the stone, clear of the face.
    for strand in range(3):
        cable = []
        for i in range(109):
            z = .549 + (1.966 - .549) * i / 108
            a = math.tau * (i / 9 + strand / 3)
            cable.append((.105 + .006 * math.cos(a), .006 * math.sin(a), z))
        _wire(bm_cu, cable, .00535, (1, 0, 0), 6)
    tail = [(.105, 0, .568), (.105, 0, .531), (.114, 0, .504),
            (.168, 0, .435), (.183, 0, .371), (.202, 0, .331),
            (.241, 0, .311), (.266, 0, .286), (.276, 0, .251),
            (.294, 0, .230), (.325, 0, .218), (.337, 0, .196),
            (.337, 0, .098)]
    _wire(bm_cu, tail, .012, (0, 1, 0))
    _turn(bm_cu, (0, 0, 2.345), [(-.041, .023), (-.019, .032), (-.014, .044),
                                (.005, .038), (.029, .038), (.036, .026), (.051, .022)])
    _link_mesh("r013_copper_arrestor_spire", bm_cu, "oxidized_copper", uv_scale=1.8, smooth=True)

    # 4. Brushed Aluminum Compression Couplings & Ceramic/Alu Insulator Collars
    bm_alu = bmesh.new()
    for sz in (0.72, 1.34, 1.96):
        _add_box(bm_alu, (0.105, 0.0, sz), (0.026, 0.044, 0.036), bevel=0.003)
    _add_cyl(bm_alu, (0.0, 0.0, 1.12), (0.0, 0.0, 1.18), 0.048, 0.048, segs=20)
    _add_cyl(bm_alu, (0.0, 0.0, 1.72), (0.0, 0.0, 1.78), 0.042, 0.042, segs=20)
    _link_mesh("r013_aluminum_tension_collars", bm_alu, "brushed_aluminum", uv_scale=2.0, smooth=True)

    # 5. Galvanized Steel Guy Anchor Eyelets & Ground Plate Clamp
    bm_galv = bmesh.new()
    tensioners, clamps = bmesh.new(), bmesh.new()
    for k in range(3):
        a = (2.0 * math.pi * k) / 3.0 + math.radians(60.0)
        ca, sa = math.cos(a), math.sin(a)
        # Twin jaws and two screw ends leave a real opening between the rods.
        anchor = Vector((.24 * ca, .24 * sa, .272))
        shoulder = Vector((.040 * ca, .040 * sa, 1.15))
        axis = (shoulder - anchor).normalized()
        tangent = Vector((-sa, ca, 0))
        normal = tangent.cross(axis)
        start = anchor + axis * .088
        end = anchor + axis * .217
        _add_cyl(bm_galv, anchor, start + .017 * axis, .006, segs=8)
        _add_cyl(bm_galv, end - .018 * axis, shoulder, .006, segs=8)
        for p in (start, end):
            _turn(clamps, p, [(-.016, .010), (-.011, .016), (.011, .016), (.016, .010)], 8, axis)
        for sign in (-1, 1):
            offset = tangent * sign * .015
            _wire(tensioners, [start + .43 * offset, start + axis * .009 + offset * .81,
                               start + axis * .018 + offset, end - axis * .018 + offset,
                               end - axis * .009 + offset * .81, end + .43 * offset], .0045, normal, 8)
        for station in (.068, .237):
            _turn(tensioners, anchor + station * axis,
                  [(-.007, .009), (-.005, .012), (.005, .012), (.007, .009)], 6, axis)
        _turn(tensioners, anchor, [(0, .012), (.021, .013), (.028, .008)], 12, axis)
        _add_box(bm_galv, (0.24 * ca, 0.24 * sa, 0.27), (0.045, 0.045, 0.032), rot_mat=Matrix.Rotation(a, 4, "Z"), bevel=0.003)
    # Ground bonding clamp bar on plinth side
    _add_box(bm_galv, (0.326, 0.0, 0.09), (0.034, 0.12, 0.055), bevel=0.003)
    _link_mesh("r013_galvanized_guy_anchors", bm_galv, "galvanized_steel", uv_scale=2.0)

    # Compression sleeves, standoff screws and two shoes on the earth pad.
    for z in (.72, 1.34, 1.96):
        _turn(clamps, (.105, 0, z), [(-.033, .013), (-.027, .016), (.027, .016), (.033, .013)], 12)
        for y in (-.016, .016):
            _turn(clamps, (.113, y, z), [(0, .005), (.009, .005)], 6, (1, 0, 0))
    for y in (-.041, .041):
        _turn(tensioners, (.341, y, .09), [(0, .010), (.009, .010), (.013, .007)], 6, (1, 0, 0))
    _turn(tensioners, (.105, 0, .550), [(-.025, .013), (-.018, .017), (.018, .017), (.025, .013)], 12)
    _turn(clamps, (.337, 0, .118), [(-.014, .018), (.015, .018), (.019, .012)], 10)
    # Bright terminal, isolator washers and a recessed earthing symbol.
    _turn(tensioners, (0, 0, 2.62), [(0, .0086), (.008, .011), (.015, .011), (.101, .003)], 16)
    for k in range(6):
        a = math.tau * k / 6
        center = (.125 * math.cos(a), .125 * math.sin(a), .34)
        _turn(tensioners, center, [(-.003, .019), (.005, .019)], 12)
        _turn(clamps, center, [(.007, .014), (.018, .014), (.021, .010)], 6)
    _add_box(clamps, (0, -.322, .10), (.159, .011, .102), bevel=.004)
    _add_box(tensioners, (0, -.328, .120), (.007, .004, .033))
    for i in range(3):
        _add_box(tensioners, (0, -.328, .102 - .016 * i), (.077 - .022 * i, .004, .008))
    for x in (-.064, .064):
        _add_cyl(tensioners, (x, -.327, .10), (x, -.332, .10), .006, segs=6)
    _link_mesh("r013_tensioners", tensioners, "brushed_aluminum", 1.9, smooth=True)
    _link_mesh("r013_earth_clamps", clamps, "oxidized_copper", 2.1, smooth=True)


if __name__ == "__main__":
    build()
