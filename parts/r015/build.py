"""
r015 — Cedar & Iron Bistro Rooftop Table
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
    # 1. Grounded Limestone Center Pedestal Ballast Weight (z = 0.0 .. 0.06)
    bm_stone = bmesh.new()
    _add_cyl(bm_stone, (0.0, 0.0, 0.0), (0.0, 0.0, 0.055), 0.24, 0.22, segs=24)
    _link_mesh("r015_limestone_base_weight", bm_stone, "limestone_coping", uv_scale=1.3)

    # 2. Cast-Iron Splayed Pedestal Base, Fluted Column & Spider Frame
    bm_iron = bmesh.new()
    # 4 splayed cast-iron pedestal legs with leveling foot pads at z = 0.0
    for k in range(4):
        a = k * math.pi * 0.5 + math.radians(45.0)
        ca, sa = math.cos(a), math.sin(a)
        rot_z = Matrix.Rotation(a, 4, "Z")
        # Foot pad touching z=0
        _add_cyl(bm_iron, (0.42 * ca, 0.42 * sa, .008), (0.42 * ca, 0.42 * sa, .030), 0.045, 0.042, segs=12)
        # Tapered curved-feel two-segment leg strut
        _add_cyl(bm_iron, (0.42 * ca, 0.42 * sa, 0.025), (0.24 * ca, 0.24 * sa, 0.12), 0.024, 0.032, segs=10)
        _add_cyl(bm_iron, (.239 * ca, .239 * sa, .121), (0.07 * ca, 0.07 * sa, 0.20), 0.032, 0.038, segs=10)
        # Under-table spider mounting arm (reaches out to perimeter apron & overlaps tabletop underside)
        _add_box(bm_iron, (.325 * ca, .325 * sa, .716), (.470, .036, .036), rot_mat=rot_z, bevel=0.004)

    # Fluted central pedestal column (z = 0.055 .. 0.715, overlapping spider hub)
    _add_cyl(bm_iron, (0.0, 0.0, 0.055), (0.0, 0.0, 0.22), 0.10, 0.082, segs=20)
    _add_cyl(bm_iron, (0.0, 0.0, 0.22), (0.0, 0.0, 0.715), 0.064, 0.056, segs=20)
    for k in range(10):
        a = (2.0 * math.pi * k) / 10.0
        _add_cyl(bm_iron, (0.064 * math.cos(a), 0.064 * math.sin(a), 0.24), (0.057 * math.cos(a), 0.057 * math.sin(a), 0.65), 0.009, 0.008, segs=6)
    for cz, rm in ((0.22, 0.088), (0.44, 0.068), (0.67, 0.066)):
        _add_torus_ring(bm_iron, (0.0, 0.0, cz), rm, 0.014, maj_segs=24, min_segs=10)
    # Spider hub plate (overlaps column top and tabletop underside)
    _add_box(bm_iron, (0.0, 0.0, 0.712), (0.24, 0.24, 0.040), bevel=0.005)
    # Perimeter under-frame steel apron rails (overlapping outer cedar frame underside)
    for sy in (-0.44, 0.44):
        _add_box(bm_iron, (0.0, sy, 0.716), (0.91, 0.032, 0.036), bevel=0.003)
    for sx in (-0.44, 0.44):
        _add_box(bm_iron, (sx, 0.0, 0.716), (0.032, 0.85, 0.036), bevel=0.003)
    # Two underside cast-iron battens bridging all 7 slats solidly to the outer frame
    for by in (-0.26, 0.26):
        _add_box(bm_iron, (0.0, by, 0.722), (0.94, 0.042, 0.024), bevel=0.003)
    _link_mesh("r015_iron_pedestal_spider", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Weathered Cedar Square Plank Tabletop (1.04 x 1.04m, z = 0.724 .. 0.776)
    bm_cedar = bmesh.new()
    # Mitered outer picture-frame apron slats
    _add_box(bm_cedar, (0.0, -0.475, 0.750), (1.04, 0.09, 0.052), bevel=0.006)
    _add_box(bm_cedar, (0.0, 0.475, 0.750), (1.04, 0.09, 0.052), bevel=0.006)
    _add_box(bm_cedar, (-0.475, 0.0, 0.750), (0.09, 0.84, 0.052), bevel=0.006)
    _add_box(bm_cedar, (0.475, 0.0, 0.750), (0.09, 0.84, 0.052), bevel=0.006)
    # 7 Inner weathered cedar slats with drainage gaps (rest solidly on underside battens)
    for i in range(7):
        sx = -0.36 + i * 0.12
        if i == 3:
            # Split middle slat around center umbrella grommet (anchored into grommet collar)
            _add_box(bm_cedar, (sx, -0.225, 0.752), (0.104, 0.37, 0.044), bevel=0.005)
            _add_box(bm_cedar, (sx, 0.225, 0.752), (0.104, 0.37, 0.044), bevel=0.005)
        else:
            _add_box(bm_cedar, (sx, 0.0, 0.752), (0.104, 0.82, 0.044), bevel=0.005)
    _link_mesh("r015_cedar_plank_top", bm_cedar, "weathered_cedar", uv_scale=1.15)

    # 4. Oxidized Copper Center Umbrella Grommet & Corner Splines
    bm_cu = bmesh.new()
    # Real socket with a rolled brass lip and a recessed iron stop.
    _turn(bm_cu, (0, 0, 0), [(.720, .045), (.774, .045), (.775, .053),
                               (.781, .055), (.785, .053), (.786, .035),
                               (.782, .032), (.720, .032)], n=48, close=True)
    for sx in (-0.475, 0.475):
        for sy in (-0.475, 0.475):
            _add_box(bm_cu, (sx, sy, 0.777), (0.055, 0.055, 0.008), rot_mat=Matrix.Rotation(math.radians(45.0), 4, "Z"), bevel=0.002)
    _link_mesh("r015_copper_umbrella_grommet", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)

    # 5. Brushed Aluminum Under-Table Corner Brackets & Bolts
    bm_alu = bmesh.new()
    for sx in (-0.42, 0.42):
        for sy in (-0.42, 0.42):
            _add_box(bm_alu, (sx, sy, 0.722), (0.075, 0.075, 0.024), bevel=0.002)
            _add_cyl(bm_alu, (sx, sy, 0.702), (sx, sy, 0.736), 0.009, 0.009, segs=6)
    for k in range(4):
        a = k * math.pi * 0.5 + math.radians(45.0)
        _add_cyl(bm_alu, (0.34 * math.cos(a), 0.34 * math.sin(a), 0.694), (0.34 * math.cos(a), 0.34 * math.sin(a), 0.736), 0.009, 0.009, segs=6)
    _link_mesh("r015_aluminum_fasteners", bm_alu, "brushed_aluminum", uv_scale=2.2)

    # Radially set points on each of the four corner plates. The larger
    # four-point lozenge is shared with the slatted bench and chair.
    inlay, glides, edge, trim = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    for k in range(4):
        a = math.pi * k / 2
        dx, dy = math.cos(a), math.sin(a)
        rot = Matrix.Rotation(a, 4, "Z")
        for offset in (-.018, .018):
            x, y = (.475 + offset) * dx, (.475 + offset) * dy
            _add_box(edge, (x, y, .7759), (.0035, .810, .0013), rot)
        for end in (-1, 1):
            for j, width in enumerate((.058, .042, .022)):
                x = .475 * dx - end * dy * (.347 + .024 * j)
                y = .475 * dy + end * dx * (.347 + .024 * j)
                _add_box(inlay, (x, y, .7762), (width, .008, .0018), rot)
        x, y = .475 * (dx - dy), .475 * (dy + dx)
        _turn(inlay, (x, y, .780), [(0, .013), (.002, .013), (.004, .011)], n=24)
        _add_box(edge, (x, y, .784), (.016, .002, .0015), rot)
        ca, sa = math.cos(a + math.pi / 4), math.sin(a + math.pi / 4)
        _turn(glides, (.42 * ca, .42 * sa, 0),
              [(0, .041), (.003, .045), (.010, .045), (.012, .042)], n=24)
        _turn(inlay, (.42 * ca, .42 * sa, 0), [(.014, .044), (.019, .044)], n=24)
        # Curved iron brackets between column and spider. Anchor to the
        # diagonals under the apron rather than the center of a cedar slat.
        rib = []
        for i in range(19):
            t = math.pi * i / 36
            r = .270 - .216 * math.cos(t)
            rib.append((ca * r, sa * r, .479 + .225 * math.sin(t)))
        _wire(trim, rib, .012, (-sa, ca, 0))
        for index in (5, 12):
            x, y, z = rib[index]
            _add_cyl(trim, (x, y, z), (x, y, .710), .0055, segs=10)
    for x in (-.36, -.24, -.12, 0, .12, .24, .36):
        for y in (-.26, .26):
            _add_cyl(inlay, (x, y, .771), (x, y, .775), .007, .006, segs=12)
    _ring(inlay, (0, 0, .785), .041, .0019, n=40)
    for i in range(8):
        a = math.tau * i / 8
        x, y = .049 * math.cos(a), .049 * math.sin(a)
        _add_cyl(inlay, (x, y, .782), (x, y, .786), .0025, .0022, segs=10)
    _link_mesh("r015_table_inlay", inlay, "brushed_aluminum", 2.4, smooth=True)
    _link_mesh("r015_foot_glides", glides, "roof_membrane_slate", 1.8, smooth=True)
    _link_mesh("r015_copper_filets", edge, "oxidized_copper", 1.8)
    _link_mesh("r015_cast_brackets", trim, "cast_iron_dark", 2.2, smooth=True)


if __name__ == "__main__":
    build()
