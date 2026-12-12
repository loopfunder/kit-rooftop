"""
r026 - Rooftop Architectural Flagpole Base

A 3.45 m tapered brushed-aluminium mast standing in a cast-iron tilting shoe:
bolted base plate with corner gussets and galvanized anchor nuts, twin hinge
cheeks carrying a galvanized pivot pin and a lower lock pin, and a butt sleeve
that lets the mast be lowered for maintenance. A cast cleat with a galvanized
halyard cable, a revolving truck and an oxidized-copper finial ball finish the
top. The shoe sits on a slate roof-membrane pad.

Kestrel Workshop, CC0-1.0. Deterministic: bpy, bmesh, mathutils, math and
kit.lib.materials only. Origin at base centre, +Z up in Blender, metres.
"""

import math
import bpy
import bmesh
from mathutils import Matrix, Vector
from kit.lib.materials import load_material, apply_box_uv

PAD_T = 0.02
PLATE_T = 0.025
PLATE_Z = PAD_T + PLATE_T
PIVOT_Z = 0.27
CHEEK_X = 0.082
SLEEVE_R = 0.062
SLEEVE_Z0 = PLATE_Z + 0.03
SLEEVE_Z1 = 0.47
MAST_Z0 = SLEEVE_Z1
MAST_Z1 = 3.45
MAST_R0 = 0.05
MAST_R1 = 0.026
CLEAT_Z = 1.25


def finish_mesh(name, bm, mat_name, uv_scale=1.0, sharp_deg=40.0):
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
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
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.set_sharp_from_angle(angle=math.radians(sharp_deg))
    apply_box_uv(mesh, scale=uv_scale)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(load_material(mat_name))
    return obj


def add_box(bm, center, size, bevel=0.0, segs=2):
    m = Matrix.Translation(Vector(center)) @ Matrix.Diagonal((size[0], size[1], size[2], 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    if bevel > 0.0:
        bm.edges.index_update()
        edges = sorted({e for v in res["verts"] for e in v.link_edges}, key=lambda edge: edge.index)
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=segs, affect="EDGES",
                        profile=0.5, clamp_overlap=True)


def add_lathe(bm, profile, segs=32, origin=(0.0, 0.0, 0.0), axis=None):
    """Revolve (r, t) pairs around local Z; axis matrix (3x3) re-orients it."""
    ox, oy, oz = origin
    rot = axis if axis is not None else Matrix.Identity(3)
    rings = []
    for r, t in profile:
        if r <= 1e-9:
            rings.append([bm.verts.new(Vector((ox, oy, oz)) + rot @ Vector((0.0, 0.0, t)))])
            continue
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            ring.append(bm.verts.new(Vector((ox, oy, oz)) + rot @ Vector((r * math.cos(a), r * math.sin(a), t))))
        rings.append(ring)
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        for s in range(segs):
            s1 = (s + 1) % segs
            if len(a) == 1:
                bm.faces.new((a[0], b[s1], b[s]))
            elif len(b) == 1:
                bm.faces.new((a[s], a[s1], b[0]))
            else:
                bm.faces.new((a[s], a[s1], b[s1], b[s]))


def add_cyl(bm, p0, p1, r, segs=16):
    p0 = Vector(p0)
    p1 = Vector(p1)
    d = p1 - p0
    rot = d.normalized().to_track_quat("Z", "Y").to_matrix()
    add_lathe(bm, [(0.0, 0.0), (r, 0.0), (r, d.length), (0.0, d.length)], segs=segs, origin=p0, axis=rot)


def add_hex_nut(bm, x, y, z0, af=0.03, h=0.022):
    r = af / math.sqrt(3.0)
    add_lathe(bm, [(0.0, 0.0), (r, 0.0), (r, h * 0.85), (r * 0.9, h), (0.0, h)], segs=6, origin=(x, y, z0))
    add_lathe(bm, [(0.0, 0.0), (0.009, 0.0), (0.009, h + 0.012), (0.007, h + 0.015), (0.0, h + 0.015)], segs=12, origin=(x, y, z0))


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
    # 1. Slate roof-membrane walk pad under the shoe
    bm = bmesh.new()
    add_box(bm, (0.0, 0.0, PAD_T * 0.5), (0.86, 0.86, PAD_T), bevel=0.006, segs=2)
    finish_mesh("r026_membrane_pad", bm, "roof_membrane_slate", uv_scale=1.6)

    # 2. Cast-iron tilting shoe: plate, cheeks, gussets, butt sleeve
    bm = bmesh.new()
    add_box(bm, (0.0, 0.0, PAD_T + PLATE_T * 0.5), (0.52, 0.52, PLATE_T), bevel=0.008, segs=2)
    for sx in (-1.0, 1.0):
        add_box(bm, (sx * CHEEK_X, 0.0, PLATE_Z + 0.17), (0.028, 0.26, 0.34), bevel=0.006, segs=2)
        # pivot boss on the outside of each cheek
        add_cyl(bm, (sx * (CHEEK_X + 0.012), 0.0, PIVOT_Z), (sx * (CHEEK_X + 0.034), 0.0, PIVOT_Z), 0.04, segs=24)
        add_cyl(bm, (sx * (CHEEK_X + 0.012), 0.0, PLATE_Z + 0.08), (sx * (CHEEK_X + 0.03), 0.0, PLATE_Z + 0.08), 0.03, segs=20)
        # triangular gussets fore and aft of each cheek
        for sy in (-1.0, 1.0):
            g = bmesh.new()
            y0 = sy * 0.13
            y1 = sy * 0.23
            v = [g.verts.new((sx * CHEEK_X - 0.009, y0, PLATE_Z)), g.verts.new((sx * CHEEK_X - 0.009, y1, PLATE_Z)),
                 g.verts.new((sx * CHEEK_X - 0.009, y0, PLATE_Z + 0.24)),
                 g.verts.new((sx * CHEEK_X + 0.009, y0, PLATE_Z)), g.verts.new((sx * CHEEK_X + 0.009, y1, PLATE_Z)),
                 g.verts.new((sx * CHEEK_X + 0.009, y0, PLATE_Z + 0.24))]
            g.faces.new((v[0], v[1], v[2]))
            g.faces.new((v[5], v[4], v[3]))
            g.faces.new((v[0], v[3], v[4], v[1]))
            g.faces.new((v[1], v[4], v[5], v[2]))
            g.faces.new((v[2], v[5], v[3], v[0]))
            me = bpy.data.meshes.new("_g")
            g.to_mesh(me)
            g.free()
            bm.from_mesh(me)
            bpy.data.meshes.remove(me)
    # butt sleeve between the cheeks, flared foot and banded collar
    add_lathe(bm, [(0.0, SLEEVE_Z0), (SLEEVE_R + 0.008, SLEEVE_Z0), (SLEEVE_R, SLEEVE_Z0 + 0.02),
                   (SLEEVE_R, SLEEVE_Z1 - 0.05), (SLEEVE_R + 0.01, SLEEVE_Z1 - 0.045), (SLEEVE_R + 0.01, SLEEVE_Z1 - 0.01),
                   (MAST_R0 + 0.006, SLEEVE_Z1), (0.0, SLEEVE_Z1)], segs=40)
    finish_mesh("r026_cast_iron_shoe", bm, "cast_iron_dark", uv_scale=4.0)

    # 3. Galvanized hardware: anchor nuts, pivot pin, lock pin, halyard
    bm = bmesh.new()
    for sx in (-0.205, 0.205):
        for sy in (-0.205, 0.205):
            add_hex_nut(bm, sx, sy, PLATE_Z)
            add_lathe(bm, [(0.0, 0.0), (0.024, 0.0), (0.024, 0.004), (0.0, 0.004)], segs=20, origin=(sx, sy, PLATE_Z - 0.001))
    add_cyl(bm, (-(CHEEK_X + 0.05), 0.0, PIVOT_Z), (CHEEK_X + 0.05, 0.0, PIVOT_Z), 0.016, segs=20)
    add_cyl(bm, (-(CHEEK_X + 0.045), 0.0, PLATE_Z + 0.08), (CHEEK_X + 0.045, 0.0, PLATE_Z + 0.08), 0.012, segs=16)
    for sx in (-1.0, 1.0):
        add_lathe(bm, [(0.0, 0.0), (0.024, 0.0), (0.024, 0.012), (0.02, 0.016), (0.0, 0.016)], segs=6,
                  origin=(sx * (CHEEK_X + 0.034), 0.0, PIVOT_Z),
                  axis=Matrix.Rotation(sx * math.pi * 0.5, 3, "Y"))
        # lock pin R-clip ring
        add_lathe(bm, [(0.0, 0.0), (0.016, 0.0), (0.016, 0.006), (0.0, 0.006)], segs=12,
                  origin=(sx * (CHEEK_X + 0.03), 0.0, PLATE_Z + 0.08),
                  axis=Matrix.Rotation(sx * math.pi * 0.5, 3, "Y"))
    # Rear pin keepers, visible from the maintenance side.
    for side in (-1, 1):
        _ring(bm, (side * .126, 0, PLATE_Z + .068), .019, .003,
              axis=(1, 0, 0), n=18, m=6)
    finish_mesh("r026_galvanized_hardware", bm, "galvanized_steel", uv_scale=6.0)

    # 4. Brushed-aluminium tapered mast with ferrule rings
    bm = bmesh.new()
    prof = [(0.0, MAST_Z0 - 0.04), (MAST_R0, MAST_Z0 - 0.04)]
    n = 24
    for i in range(n + 1):
        t = i / n
        z = MAST_Z0 + (MAST_Z1 - MAST_Z0) * t
        prof.append((MAST_R0 + (MAST_R1 - MAST_R0) * t, z))
    prof.append((0.0, MAST_Z1))
    add_lathe(bm, prof, segs=36)
    for zr in (MAST_Z0 + 0.02, 2.0):
        rr = MAST_R0 + (MAST_R1 - MAST_R0) * (zr - MAST_Z0) / (MAST_Z1 - MAST_Z0)
        add_lathe(bm, [(0.0, zr), (rr + 0.006, zr), (rr + 0.008, zr + 0.01), (rr + 0.008, zr + 0.03),
                       (rr + 0.006, zr + 0.04), (0.0, zr + 0.04)], segs=36)
    finish_mesh("r026_aluminium_mast", bm, "brushed_aluminum", uv_scale=3.0, sharp_deg=60.0)

    # 5. Cast cleat, revolving truck
    bm = bmesh.new()
    rc = MAST_R0 + (MAST_R1 - MAST_R0) * (CLEAT_Z - MAST_Z0) / (MAST_Z1 - MAST_Z0)
    add_lathe(bm, [(0.0, CLEAT_Z - 0.07), (rc + 0.012, CLEAT_Z - 0.07), (rc + 0.012, CLEAT_Z + 0.07), (0.0, CLEAT_Z + 0.07)], segs=32)
    for dz in (-0.045, 0.045):
        add_box(bm, (0.0, rc + 0.028, CLEAT_Z + dz), (0.024, 0.04, 0.03), bevel=0.004, segs=2)
    add_lathe(bm, [(0.0, -0.14), (0.006, -0.138), (0.011, -0.12), (0.016, -0.05), (0.018, 0.0),
                   (0.016, 0.05), (0.011, 0.12), (0.006, 0.138), (0.0, 0.14)], segs=16,
              origin=(0.0, rc + 0.052, CLEAT_Z))
    add_lathe(bm, [(0.0, MAST_Z1 - 0.02), (MAST_R1 + 0.012, MAST_Z1 - 0.02), (0.045, MAST_Z1 + 0.02), (0.045, MAST_Z1 + 0.08),
                   (0.03, MAST_Z1 + 0.095), (0.0, MAST_Z1 + 0.095)], segs=32)
    for sy in (-1.0, 1.0):
        add_cyl(bm, (0.0, sy * 0.03, MAST_Z1 + 0.06), (0.0, sy * 0.058, MAST_Z1 + 0.06), 0.022, segs=16)
    finish_mesh("r026_cast_cleat_truck", bm, "cast_iron_dark", uv_scale=8.0)

    # 6. Oxidized-copper finial ball on a short spindle
    bm = bmesh.new()
    zb = MAST_Z1 + 0.095
    add_lathe(bm, [(0.0, zb - 0.005), (0.014, zb - 0.005), (0.01, zb + 0.03), (0.016, zb + 0.045), (0.0, zb + 0.05)], segs=24)
    ring = [(0.0, zb + 0.04)]
    rb = 0.075
    for i in range(1, 16):
        a = math.pi * i / 16
        ring.append((rb * math.sin(a), zb + 0.04 + rb - rb * math.cos(a)))
    ring.append((0.0, zb + 0.04 + 2 * rb))
    add_lathe(bm, ring, segs=32)
    finish_mesh("r026_copper_finial", bm, "oxidized_copper", uv_scale=8.0, sharp_deg=80.0)

    # The truck carries an exposed sheave. Its two returning strands
    # cross in a figure eight around the cleat horns and finish in a coil.
    line, clips, sheave = bmesh.new(), bmesh.new(), bmesh.new()
    axle = Vector((0, .064, MAST_Z1 + .059))
    _turn(sheave, axle, [(-.012, .032), (-.008, .034), (-.004, .026),
                         (.004, .026), (.008, .034), (.012, .032)],
          n=24, axis=(0, 1, 0))
    add_cyl(clips, (0, .046, MAST_Z1 + .059), (0, .082, MAST_Z1 + .059), .009, segs=12)
    path = [(-.006, .094, CLEAT_Z - .061), (.014, .092, CLEAT_Z - .092),
            (.020, .093, CLEAT_Z - .056), (-.021, .089, CLEAT_Z + .069),
            (-.029, .087, CLEAT_Z + .199), (-.031, .076, 2.33), (-.030, .067, 3.43)]
    for k in range(19):
        a = math.pi * (1 - k / 18)
        path.append(axle + Vector((.029 * math.cos(a), 0, .029 * math.sin(a))))
    path.extend([(.030, .067, 3.41), (.032, .074, 2.36), (.031, .087, CLEAT_Z + .20),
                 (.014, .114, CLEAT_Z + .082), (-.006, .115, CLEAT_Z + .096),
                 (-.020, .108, CLEAT_Z + .067), (.022, .103, CLEAT_Z - .035),
                 (.010, .113, CLEAT_Z - .078), (0, .116, CLEAT_Z - .091)])
    _wire(line, path, .004, (0, 1, 0), n=8)
    path = []
    for j in range(121):
        a = math.tau * j / 30
        path.append((.056 * math.sin(a), .100 + .008 * j / 30,
                     1.050 + .132 * math.cos(a)))
    _wire(line, path, .0042, (0, 1, 0), n=7)
    for j in range(3):
        add_cyl(sheave, (-.038, .122, 1.147 + .009 * j),
                (.038, .122, 1.147 + .009 * j), .005, segs=10)
    # Two sprung snap hooks terminate in swivels on the standing part.
    for z in (2.47, 3.25):
        _turn(clips, (.032, .071, z), [(-.018, .008), (.018, .008)], n=14)
        _ring(clips, (.047, .071, z), .014, .0035, axis=(0, 1, 0), n=18, m=7)
        hook = [(.057, .071, z), (.077, .071, z + .006), (.092, .071, z + .004),
                (.100, .071, z - .009), (.094, .071, z - .024),
                (.081, .071, z - .025), (.069, .071, z - .009)]
        _wire(sheave, hook, .004, (0, 1, 0), n=9)
        add_cyl(clips, (.061, .071, z), (.088, .071, z - .024), .0028, segs=8)
    # Spun equatorial seam on the two-piece finial ball and
    # paired ferrules that distinguish the mast sections from a distance.
    _ring(sheave, (0, 0, zb + .04 + rb), rb, .003, n=32)
    for z, radius in ((.492, .057), (1.179, .055), (1.319, .055), (2.013, .045)):
        _turn(sheave, (0, 0, z), [(-.007, radius - .006), (-.007, radius + .002),
                                   (.007, radius + .002), (.007, radius - .006)],
              n=24, close=True)
    finish_mesh("r026_halyard", line, "galvanized_steel", uv_scale=4.0)
    finish_mesh("r026_flag_clips", clips, "brushed_aluminum", uv_scale=5.0)
    finish_mesh("r026_truck_sheave", sheave, "oxidized_copper", uv_scale=6.0)


if __name__ == "__main__":
    build()
