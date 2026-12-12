"""
r004 — Cedar & Steel Rooftop Planter Box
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


def _add_leaf_blade(bm, base_pt, az, elev, length, width, arch=0.55):
    """Build a crisp folded botanical leaf or ornamental grass blade with 4 arched segments."""
    ca, sa = math.cos(az), math.sin(az)
    tx, ty = -sa, ca
    bx, by, bz = base_pt
    segs = 4
    rows = []
    for i in range(segs + 1):
        t = i / float(segs)
        # Outward & upward parabolic curve
        fwd = length * (math.cos(elev) * t + 0.28 * arch * t * t)
        up = length * (math.sin(elev) * t - 0.42 * arch * t * t)
        # Tapered elliptical leaf profile (widest near 35% of length, pointed tip)
        w = width * math.sin(max(0.05, min(0.98, t)) * math.pi) ** 0.72 * 0.5
        if i == segs:
            w = 0.002
        px = bx + ca * fwd
        py = by + sa * fwd
        pz = bz + up
        # Fold a thin triangular section at each station. Raising both
        # margins above the keel leaves a closed solid, including at the tip.
        fold = w * .23 + .0006
        rows.append([bm.verts.new((px - tx * w, py - ty * w, pz + fold)),
                     bm.verts.new((px, py, pz)),
                     bm.verts.new((px + tx * w, py + ty * w, pz + fold))])
    _stitch(bm, rows)


def _add_evergreen_rosette(bm, center, radius, leaf_count, seed_idx):
    """Add a layered architectural boxwood/agave/rosemary botanical rosette made of crisp leaves."""
    cx, cy, cz = center
    # Central woody stem/foliage core anchoring all leaf bases solidly into the rosette
    _add_cyl(
        bm,
        (cx, cy, .724),
        (cx, cy, cz + radius * 0.24),
        radius * 0.16,
        radius * .08,
        segs=8,
    )
    golden = 2.39996323
    for k in range(leaf_count):
        frac = k / float(max(1, leaf_count - 1))
        az = k * golden + seed_idx * 1.37
        # Inner leaves point steeper up; outer leaves fan gracefully outward
        elev = 1.22 * (1.0 - frac * 0.78) + 0.08 * math.sin(k * 2.1 + seed_idx)
        length = radius * (0.58 + 0.52 * frac) * (0.90 + 0.18 * math.cos(k * 3.3 + seed_idx))
        width = radius * (0.28 - 0.06 * frac)
        arch = 0.42 + 0.38 * frac
        r_off = radius * .061 * frac
        base = (cx + r_off * math.cos(az), cy + r_off * math.sin(az), cz + (1.0 - frac) * radius * 0.22)
        _add_leaf_blade(bm, base, az, elev, length, width, arch=arch)


def _add_grass_blade(bm, base_pt, angle_z, length, arch, width):
    """Add a slender arching ornamental fountain grass ribbon blade."""
    x, y, z = base_pt
    shoot = (x + .025 * math.cos(angle_z), y + .025 * math.sin(angle_z), z)
    _add_leaf_blade(bm, shoot, angle_z, elev=1.18, length=length, width=width, arch=arch)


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
    # Planter outer box dimensions: 2.04m long (X), 0.78m deep (Y), 0.78m rim height (Z)
    half_x = 1.02
    half_y = 0.39

    # 1. Grounded Honed Limestone Plinth Feet (z = 0.0 .. 0.09)
    bm_stone = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            _add_box(bm_stone, (sx * 0.86, sy * 0.28, 0.045), (0.24, 0.20, 0.09), bevel=0.012)
    # Center support stone plinth
    _add_box(bm_stone, (0.0, 0.0, 0.045), (0.26, 0.56, 0.09), bevel=0.012)
    _link_mesh("r004_limestone_plinth_feet", bm_stone, "limestone_coping", uv_scale=1.4)

    # 2. Cast-Iron Corner Brackets, Perimeter Base/Top Angle Rails, Rivets & Sconce Housing
    bm_iron = bmesh.new()
    # Bottom perimeter steel channel skirt (z = 0.09 .. 0.15)
    _add_box(bm_iron, (0.0, -half_y, 0.12), (2.06, 0.045, 0.065), bevel=0.005)
    _add_box(bm_iron, (0.0, half_y, 0.12), (2.06, 0.045, 0.065), bevel=0.005)
    _add_box(bm_iron, (-half_x, 0.0, 0.12), (0.045, 0.80, 0.065), bevel=0.005)
    _add_box(bm_iron, (half_x, 0.0, 0.12), (0.045, 0.80, 0.065), bevel=0.005)
    # Structural bottom floor pan
    _add_box(bm_iron, (0, 0, .135), (2.026, .77, .03), bevel=0.004)

    # Three crossmembers bear on the stone feet. Each end is seated
    # in the steel channel and the floor pan rests above it.
    for x in (-.86, 0, .86):
        _add_box(bm_iron, (x, 0, .106), (.100, .778, .038), bevel=.004)

    # 4 heavy L-angle corner steel posts (z = 0.09 .. 0.76) with exposed rivets
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx = sx * (half_x + 0.004)
            cy = sy * (half_y + 0.004)
            # X-wing and Y-wing of L-angle iron
            _add_box(bm_iron, (cx - sx * 0.05, cy, 0.425), (0.115, 0.024, 0.67), bevel=0.004)
            _add_box(bm_iron, (cx, cy - sy * 0.05, 0.425), (0.024, 0.115, 0.67), bevel=0.004)
            # 5 rivets on each wing
            for r_idx in range(5):
                rz = 0.19 + r_idx * 0.12
                _add_cyl(
                    bm_iron,
                    (cx - sx * 0.068, cy, rz),
                    (cx - sx * 0.068, cy + sy * 0.024, rz),
                    0.009, 0.007, segs=8,
                )
                _add_cyl(
                    bm_iron,
                    (cx, cy - sy * 0.068, rz),
                    (cx + sx * 0.024, cy - sy * 0.068, rz),
                    0.009, 0.007, segs=8,
                )

    # Center vertical steel stiffening straps on long sides (front & back)
    for mx in (-0.34, 0.34):
        for sy in (-1, 1):
            _add_box(bm_iron, (mx, sy * (half_y + 0.006), 0.425), (0.055, 0.020, 0.65), bevel=0.004)
            for rz in (0.19, 0.43, 0.67):
                _add_cyl(
                    bm_iron,
                    (mx, sy * (half_y + 0.01), rz),
                    (mx, sy * (half_y + 0.026), rz),
                    0.008, 0.006, segs=8,
                )

    # Upper perimeter steel shadow-gap collar under cedar coping rail
    _add_box(bm_iron, (0.0, -half_y, 0.745), (2.06, 0.04, 0.032), bevel=0.004)
    _add_box(bm_iron, (0.0, half_y, 0.745), (2.06, 0.04, 0.032), bevel=0.004)
    _add_box(bm_iron, (-half_x, 0.0, 0.745), (0.04, 0.80, 0.032), bevel=0.004)
    _add_box(bm_iron, (half_x, 0.0, 0.745), (0.04, 0.80, 0.032), bevel=0.004)

    # Integrated hooded architectural path sconce on front-center (-Y) face
    _add_box(bm_iron, (0.0, -half_y - 0.038, 0.46), (0.18, 0.065, 0.11), bevel=0.006)
    _add_box(bm_iron, (0.0, -half_y - 0.052, 0.515), (0.20, 0.095, 0.022), bevel=0.004)
    # 3 slim glare-shield louver bars across sconce lens
    for lx in (-0.05, 0.0, 0.05):
        _add_box(bm_iron, (lx, -half_y - 0.072, 0.455), (0.010, 0.012, 0.085), bevel=0.002)

    _link_mesh("r004_cast_iron_frame", bm_iron, "cast_iron_dark", uv_scale=1.6)

    # 3. Weathered Cedar Slatted Cladding, Mitered Coping Rail & Woody Shrub Stems
    bm_cedar = bmesh.new()
    # 6 horizontal beveled cedar slats on all 4 sides (with crisp 9mm shadow reveals)
    num_slats = 6
    slat_h = 0.086
    slat_pitch = 0.095
    for i in range(num_slats):
        sz = 0.195 + i * slat_pitch
        # Front & back slats
        for sy in (-1, 1):
            _add_box(bm_cedar, (0.0, sy * (half_y - 0.012), sz), (1.96, 0.034, slat_h), bevel=0.005)
        # Left & right end slats
        for sx in (-1, 1):
            _add_box(bm_cedar, (sx * (half_x - 0.012), 0.0, sz), (0.034, 0.72, slat_h), bevel=0.005)

    # Wide chamfered cedar top coping rim (z = 0.76 .. 0.815)
    _add_box(bm_cedar, (0.0, -half_y + 0.025, .785), (2.10, .115, .052), bevel=0.008)
    _add_box(bm_cedar, (0.0, half_y - 0.025, .785), (2.10, .115, .052), bevel=0.008)
    _add_box(bm_cedar, (-half_x + 0.025, 0.0, .785), (.115, .607, .052), bevel=0.008)
    _add_box(bm_cedar, (half_x - 0.025, 0.0, .785), (.115, .607, .052), bevel=0.008)

    # Woody multi-stem trunks/branches rising out of soil into evergreen canopies
    stem_specs = [
        ((-0.62, 0.04, 0.70), (-0.68, 0.06, 1.06), 0.024, 0.012),
        ((-0.56, -0.04, 0.70), (-0.48, -0.06, 1.00), 0.020, 0.010),
        ((0.02, 0.03, 0.70), (-0.04, 0.05, 1.16), 0.028, 0.013),
        ((0.06, -0.03, 0.70), (0.14, -0.05, 1.08), 0.022, 0.011),
        ((0.64, 0.02, 0.70), (0.60, 0.06, 1.04), 0.023, 0.011),
        ((0.70, -0.05, 0.70), (0.76, -0.06, 0.96), 0.018, 0.009),
    ]
    for p0, p1, r0, r1 in stem_specs:
        _add_cyl(bm_cedar, p0, p1, r0, r1, segs=8)

    _link_mesh("r004_weathered_cedar_box", bm_cedar, "weathered_cedar", uv_scale=1.1)

    # 4. Terracotta Inner Liner Lip & Companion Terracotta Herb Crock
    bm_terra = bmesh.new()
    # Inner terracotta drainage edge liner inside cedar coping
    _add_box(bm_terra, (0.0, -0.30, 0.74), (1.84, 0.028, 0.08), bevel=0.004)
    _add_box(bm_terra, (0.0, 0.30, 0.74), (1.84, 0.028, 0.08), bevel=0.004)
    _add_box(bm_terra, (-0.91, 0.0, 0.74), (0.028, .594, .08), bevel=0.004)
    _add_box(bm_terra, (0.91, 0.0, 0.74), (0.028, .594, .08), bevel=0.004)
    # Small architectural kiln-fired clay watering olla neck peeking in soil
    _turn(bm_terra, (-.30, -.14, 0), [(.721, .062), (.791, .049),
          (.795, .056), (.811, .056), (.816, .051), (.816, .038),
          (.761, .038), (.721, .054)], n=20, close=True)
    _link_mesh("r004_terracotta_liner", bm_terra, "terracotta_clay", uv_scale=1.6)

    # 5. Warm Tungsten Path Sconce Glass Diffuser
    bm_glow = bmesh.new()
    _add_box(bm_glow, (0.0, -half_y - .061, .455), (0.145, 0.024, 0.072), bevel=0.003)
    _link_mesh("r004_sconce_lantern_glass", bm_glow, "warm_lantern_glow", uv_scale=2.0)

    # 6. Rich Architectural Evergreen Plantings (Layered Leaf Rosettes + Arching Fountain Grasses)
    bm_foliage = bmesh.new()
    # Sculpted dark humus soil bed inside planter
    _add_box(bm_foliage, (0.0, 0.0, 0.70), (1.82, 0.58, 0.09), bevel=0.02)

    # Layered evergreen architectural rosettes (boxwood / dwarf mountain pine / rosemary clusters)
    rosettes = [
        # Left multi-tier shrub
        ((-0.66, 0.03, 0.86), 0.32, 24, 1),
        ((-0.58, 0.05, 1.04), 0.24, 18, 2),
        ((-0.78, -0.05, 0.80), 0.22, 16, 3),
        # Center tall hero architectural ornamental clump
        ((0.00, 0.02, 0.88), 0.36, 26, 4),
        ((0.02, 0.04, 1.12), 0.28, 22, 5),
        ((-0.18, -0.06, 0.82), 0.24, 16, 6),
        ((0.20, -0.05, 0.84), 0.24, 16, 7),
        # Right multi-tier shrub
        ((0.64, 0.02, 0.86), 0.32, 24, 8),
        ((0.62, 0.04, 1.04), 0.23, 18, 9),
        ((0.78, -0.05, 0.80), 0.21, 15, 10),
        # Subtle trailing herb sprigs near front rim
        ((-0.36, -0.22, 0.78), 0.18, 12, 11),
        ((0.36, -0.22, 0.78), 0.18, 12, 12),
    ]
    for ctr, rad, cnt, sidx in rosettes:
        _add_evergreen_rosette(bm_foliage, ctr, rad, cnt, sidx)

    # 36 graceful arching ornamental fountain grass blades rising between shrubs
    tuft_bases = [(-0.34, 0.06, 0.74), (0.00, 0.04, 0.74), (0.34, 0.05, 0.74)]
    for t_idx, base in enumerate(tuft_bases):
        for k in range(12):
            ang = (2.0 * math.pi * k) / 12.0 + t_idx * 0.42
            length = 0.56 + 0.18 * math.sin(k * 2.3 + t_idx)
            arch = 0.88 + 0.28 * math.cos(k * 1.9)
            _add_grass_blade(bm_foliage, base, ang, length, arch, width=0.036)

    _link_mesh("r004_botanical_foliage", bm_foliage, "dark_soil_foliage", uv_scale=1.8, smooth=True)

    # Thin drip lines follow the clay liner. The riser seats against the
    # neck of the olla, beside the two front herb rosettes.
    grid = bmesh.new()
    for side in (-1, 1):
        y = side * .265
        _add_cyl(grid, (-.864, y, .746), (.864, y, .746), .009, segs=12)
        for x in (-.70, -.50, 0, .50, .70):
            _add_cyl(grid, (x, y, .746), (x, y - .068 * side, .746), .0055, segs=8)
    for x in (-.861, -.30, .861):
        _add_cyl(grid, (x, -.268, .744), (x, .268, .744), .007, segs=10)
    _link_mesh("r004_watering_grid", grid, "cast_iron_dark", 2.5, smooth=True)

    # Small clusters of star-shaped red flowers on arching stems.
    stems, blooms, pollen = bmesh.new(), bmesh.new(), bmesh.new()
    # The short buds cluster at the lip. Several taller stems turn
    # toward the back so neither long face of the bed is blank.
    accents = [(-.82, -.155, .943), (-.74, -.080, 1.084), (-.68, -.22, .972),
               (-.50, .174, 1.137), (-.43, .183, 1.036),
               (-.27, -.184, .968), (-.22, -.217, 1.024), (-.158, -.164, .919),
               (.102, .144, 1.155), (.213, .189, 1.013),
               (.39, -.175, .929), (.46, -.190, 1.008), (.545, -.156, .969),
               (.706, .137, 1.137), (.815, .113, 1.040)]
    for i, (x, y, height) in enumerate(accents):
        side = -1 if y < 0 else 1
        x1, y1 = x + .043 * math.cos(i * 1.67), y + side * .061
        path = [(x, y, .729), (x, y, .814), ((x + x1) / 2, y + side * .020, height - .045),
                (x1, y1, height)]
        _wire(stems, path, .0058, (1, 0, 0), n=7)
        _add_cyl(pollen, (x1, y1 - side * .006, height - .006),
                 (x1, y1 + side * .012, height + .010), .013, .010, segs=10)
        for j in range(6):
            a = math.tau * j / 6 + .68 * i
            direction = Vector((math.cos(a), -side * .76 * math.sin(a), .65 * math.sin(a)))
            across = Vector((-math.sin(a), -side * .76 * math.cos(a), .65 * math.cos(a)))
            normal = Vector((0, side * .65, .76))
            rows = []
            for t, w, rise in ((.004, .004, 0), (.029, .016, .006), (.043, .008, .012)):
                mid = Vector((x1, y1, height)) + direction * t + normal * rise
                rows.append([blooms.verts.new(mid + across * w),
                             blooms.verts.new(mid - normal * .004),
                             blooms.verts.new(mid - across * w)])
            _stitch(blooms, rows)
    _link_mesh("r004_blooms", blooms, "terracotta_clay", 1.7, smooth=True)
    _link_mesh("r004_flower_stems", stems, "dark_soil_foliage", 1.4)
    _link_mesh("r004_stamens", pollen, "limestone_coping", 2.1)


if __name__ == "__main__":
    build()
