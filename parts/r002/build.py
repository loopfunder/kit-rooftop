"""
r002 — Galvanized HVAC Air Handler Unit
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


def _add_hollow_shroud(bm, cx, cy, z0, z1, r_in, r_out, flare_out, segs=32):
    """Build a spun cylindrical exhaust fan shroud with flared top bellmouth rim."""
    zs = [z0, z0 + (z1 - z0) * 0.72, z1 - 0.03, z1]
    r_outs = [r_out + 0.035, r_out, flare_out, flare_out]
    r_ins = [r_in, r_in, r_in + 0.025, r_in + 0.045]

    ring_o = []
    ring_i = []
    for z, ro, ri in zip(zs, r_outs, r_ins):
        vo, vi = [], []
        for k in range(segs):
            a = (2.0 * math.pi * k) / segs
            ca, sa = math.cos(a), math.sin(a)
            vo.append(bm.verts.new((cx + ro * ca, cy + ro * sa, z)))
            vi.append(bm.verts.new((cx + ri * ca, cy + ri * sa, z)))
        ring_o.append(vo)
        ring_i.append(vi)

    for lvl in range(len(zs) - 1):
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new((ring_o[lvl][k], ring_o[lvl][kn], ring_o[lvl + 1][kn], ring_o[lvl + 1][k]))
            bm.faces.new((ring_i[lvl][kn], ring_i[lvl][k], ring_i[lvl + 1][k], ring_i[lvl + 1][kn]))

    # Top and bottom annular caps
    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((ring_i[-1][k], ring_o[-1][k], ring_o[-1][kn], ring_i[-1][kn]))
        bm.faces.new((ring_o[0][k], ring_i[0][k], ring_i[0][kn], ring_o[0][kn]))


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
    # 1. Honed Limestone Curb Pads & Ductwork Roof-Curb Collar (z = 0.0 .. 0.12)
    bm_stone = bmesh.new()
    for px in (-0.82, 0.56):
        for py in (-0.54, 0.54):
            _add_box(bm_stone, (px, py, 0.05), (0.30, 0.24, 0.10), bevel=0.012)
    # Right-side ductwork curb base collar grounded at z = 0
    _add_box(bm_stone, (0.98, 0.0, 0.09), (0.52, 0.94, 0.18), bevel=0.014)
    _link_mesh("r002_limestone_curbs", bm_stone, "limestone_coping", uv_scale=1.4)

    # 2. Cast-Iron Vibration Rails, Door Gaskets, Fan Blades, Grille & Disconnect Box
    bm_iron = bmesh.new()
    # Two longitudinal steel C-channel vibration skid rails
    for py in (-0.54, 0.54):
        _add_box(bm_iron, (-0.13, py, 0.175), (1.84, 0.09, 0.11), bevel=0.006)
        _add_box(bm_iron, (-0.13, py, 0.225), (1.86, 0.12, 0.022), bevel=0.003)
        _add_box(bm_iron, (-0.13, py, 0.125), (1.86, 0.12, 0.022), bevel=0.003)
    # Cross structural sleepers & vibration isolator cylinders
    for px in (-0.82, -0.13, 0.56):
        _add_box(bm_iron, (px, 0.0, 0.165), (0.08, 1.06, 0.08), bevel=0.004)
    for px in (-0.82, 0.56):
        for py in (-0.54, 0.54):
            _add_cyl(bm_iron, (px, py, 0.095), (px, py, 0.135), 0.052, 0.052, segs=12)

    # Corner vertical cabinet bumpers & lifting lugs
    for cx in (-0.93, 0.69):
        for cy in (-0.61, 0.61):
            _add_box(bm_iron, (cx, cy, 0.80), (0.045, 0.045, 1.15), bevel=0.005)
            # Bottom lifting lug ear
            _add_box(bm_iron, (cx, cy * 1.05, 0.18), (0.06, 0.05, 0.105), bevel=0.006)

    # Recessed black gasket frames around 3 access service doors on front & rear
    door_xs = (-0.62, -0.12, 0.38)
    for side_y in (-0.615, 0.615):
        for dx in door_xs:
            _add_box(bm_iron, (dx, side_y, 0.80), (0.43, 0.032, 0.88), bevel=0.004)

    # Twin exhaust fan motor hubs, 5 pitched impeller blades, & protective wire grilles
    fan_xs = (-0.504, 0.264)
    cage = bmesh.new()
    for fx in fan_xs:
        # Motor hub + 4 stator struts
        _add_cyl(bm_iron, (fx, 0.0, 1.38), (fx, 0.0, 1.56), 0.085, 0.075, segs=16)
        for s_idx in range(4):
            ang = s_idx * math.pi * 0.5 + 0.4
            _add_cyl(
                bm_iron,
                (fx + 0.07 * math.cos(ang), 0.07 * math.sin(ang), 1.44),
                (fx + 0.30 * math.cos(ang), 0.30 * math.sin(ang), 1.44),
                0.011, 0.011, segs=6,
            )
        # 5 pitched axial fan blades
        # Six stations along each blade soften its sweep and wash the pitch
        # out toward the bell mouth. Start inside the hub, clear of the stays.
        for b_idx in range(5):
            sections = []
            for r, drift, width, pitch in ((.068, .000, .028, .72),
                                            (.108, .005, .041, .58),
                                            (.173, .015, .057, .39),
                                            (.236, .033, .064, .30),
                                            (.276, .054, .052, .23),
                                            (.290, .070, .028, .17)):
                a = math.tau * b_idx / 5 + drift / r
                frame = Matrix.Rotation(a, 4, "Z") @ Matrix.Rotation(pitch, 4, "X")
                points = [(-1, 0), (-.84, .007), (-.22, .012),
                          (.72, .005), (1, -.002), (.22, -.004), (-.70, -.003)]
                sections.append([bm_iron.verts.new(Vector((fx, 0, 1.511)) +
                                                     frame @ Vector((r, u * width, dz)))
                                 for u, dz in points])
            _stitch(bm_iron, sections)
        for gr in (.086, .147, .208, .269, .330):
            gz = 1.715 - .055 * (gr - .04) / .32
            _ring(cage, (fx, 0, gz), gr, .0058, n=36, m=6)
        _turn(cage, (fx, 0, 1.704), [(0, .052), (.012, .057), (.019, .043)], 24)
        _turn(bm_iron, (fx, 0, 1.722), [(-.01, .018), (.007, .018), (.01, .013)], 6)
        for k in range(6):
            a = (2.0 * math.pi * k) / 6.0
            _add_cyl(
                bm_iron,
                (fx + 0.04 * math.cos(a), 0.04 * math.sin(a), 1.715),
                (fx + 0.36 * math.cos(a), 0.36 * math.sin(a), 1.66),
                0.006, 0.006, segs=6,
            )

    # NEMA weatherproof electrical disconnect switch box on front-right (-Y)
    _add_box(bm_iron, (0.52, -0.68, 0.62), (0.22, 0.12, 0.30), bevel=0.008)
    # Disconnect toggle lever on side of box
    _add_cyl(bm_iron, (0.625, -0.68, 0.66), (0.68, -0.68, 0.74), 0.012, 0.012, segs=8)
    _add_box(bm_iron, (0.68, -0.68, 0.75), (0.035, 0.045, 0.035), bevel=0.004)

    _link_mesh("r002_fan_rings", cage, "brushed_aluminum", 1.6, smooth=True)
    _link_mesh("r002_cast_iron_hardware", bm_iron, "cast_iron_dark", uv_scale=1.6, smooth=True)

    # 3. Main Galvanized Steel Cabinet, Service Doors, Louver Hood, Twin Shrouds & Ductwork
    bm_galv = bmesh.new()
    # Main insulated cabinet housing
    _add_box(bm_galv, (-0.12, 0.0, 0.80), (1.62, 1.20, 1.14), bevel=0.016)
    # Standing roof cap drip pan overhanging cabinet slightly
    _add_box(bm_galv, (-0.12, 0.0, 1.385), (1.68, 1.26, 0.045), bevel=0.008)
    # Vertical structural mullion ribs between panels
    for mx in (-0.37, 0.13):
        for side_y in (-0.61, 0.61):
            _add_box(bm_galv, (mx, side_y, 0.80), (0.04, 0.03, 1.12), bevel=0.004)

    # Raised bolted service access door panels (front & rear)
    for side_y in (-0.625, 0.625):
        for dx in door_xs:
            _add_box(bm_galv, (dx, side_y, 0.80), (0.39, 0.025, 0.84), bevel=0.006)

    # Left-side (-X) intake weather plenum hood
    # Side cheeks, sloped top rain visor, bottom sill
    _add_box(bm_galv, (-1.08, -0.50, 0.82), (0.32, 0.045, 0.90), bevel=0.006)
    _add_box(bm_galv, (-1.08, 0.50, 0.82), (0.32, 0.045, 0.90), bevel=0.006)
    _add_box(bm_galv, (-1.08, 0.0, 0.39), (0.32, 1.04, 0.045), bevel=0.006)
    rot_visor = Matrix.Rotation(-0.22, 4, "Y")
    _add_box(bm_galv, (-1.10, 0.0, 1.27), (0.38, 1.06, 0.045), rot_mat=rot_visor, bevel=0.006)

    # Twin spun exhaust fan shrouds on top
    for fx in fan_xs:
        _add_hollow_shroud(bm_galv, fx, 0.0, 1.39, 1.67, r_in=0.31, r_out=0.34, flare_out=0.38, segs=32)
        # Base mounting flange collar with bolts
        _add_box(bm_galv, (fx, 0.0, 1.405), (0.76, 0.76, 0.024), bevel=0.005)

    # Right-side (+X) supply & return rectangular ductwork transition elbows down to curb
    # Horizontal trunk emerging from cabinet
    _add_box(bm_galv, (0.94, 0.0, 0.92), (0.50, 0.82, 0.48), bevel=0.014)
    # Crimped flange joint rib
    _add_box(bm_galv, (0.76, 0.0, 0.92), (0.04, 0.88, 0.54), bevel=0.005)
    # Vertical drop leg descending into limestone curb
    _add_box(bm_galv, (0.98, 0.0, 0.46), (0.44, 0.82, 0.62), bevel=0.014)
    # Mid flange rib on vertical drop
    _add_box(bm_galv, (0.98, 0.0, 0.64), (0.50, 0.88, 0.036), bevel=0.005)
    _add_box(bm_galv, (0.98, 0.0, 0.22), (0.50, 0.88, 0.036), bevel=0.005)

    _link_mesh("r002_galvanized_cabinet", bm_galv, "galvanized_steel", uv_scale=1.1, smooth=True)

    # 4. Brushed Aluminum Intake Louvers, Door Latches, Hinges & Rigid Conduit
    bm_alu = bmesh.new()
    # 11 angled stormproof intake louver blades inside left plenum
    rot_blade = Matrix.Rotation(0.55, 4, "Y")
    for i in range(11):
        lz = 0.45 + i * 0.072
        _add_box(bm_alu, (-1.06, 0.0, lz), (0.14, 0.95, 0.016), rot_mat=rot_blade, bevel=0.002)
    # Central vertical louver stiffener bar
    _add_box(bm_alu, (-1.06, 0.0, 0.82), (0.03, 0.024, 0.84), bevel=0.003)

    # Service door compression latches & hinges (front & rear)
    for side_y, sgn in ((-0.642, -1.0), (0.642, 1.0)):
        for dx in door_xs:
            # 2 compression latch handles on right edge of each door
            for lz in (0.60, 0.98):
                _add_box(bm_alu, (dx + 0.14, side_y, lz), (0.055, 0.024, 0.030), bevel=0.004)
                _add_box(bm_alu, (dx + 0.15, side_y + sgn * 0.018, lz), (0.075, 0.014, 0.016), bevel=0.002)
            # 2 heavy hinge barrels on left edge
            for hz in (0.55, 1.05):
                _add_cyl(bm_alu, (dx - 0.185, side_y, hz - 0.04), (dx - 0.185, side_y, hz + 0.04), 0.012, 0.012, segs=10)

    # Nameplate spec plaque on middle front door
    _add_box(bm_alu, (-0.12, -0.64, 1.06), (0.18, 0.008, 0.09), bevel=0.002)

    # Rigid electrical conduit riser from NEMA disconnect box down to deck curb
    _add_cyl(bm_alu, (0.52, -0.68, 0.47), (0.52, -0.68, 0.12), 0.018, 0.018, segs=12)
    _add_cyl(bm_alu, (0.52, -0.68, 0.12), (0.78, -0.68, 0.12), 0.018, 0.018, segs=12)
    _add_cyl(bm_alu, (0.78, -0.68, 0.12), (0.78, -0.45, 0.12), 0.018, 0.018, segs=12)
    # Conduit coupling collars
    for cz in (0.20, 0.38):
        _add_cyl(bm_alu, (0.52, -0.68, cz - 0.015), (0.52, -0.68, cz + 0.015), 0.025, 0.025, segs=12)

    _link_mesh("r002_aluminum_louvers_hardware", bm_alu, "brushed_aluminum", uv_scale=1.8, smooth=False)

    # 5. Twin Oxidized Copper Refrigerant Lines with Flanged Couplings
    bm_cu = bmesh.new()
    # Carry the two lines around the duct, with a rolled elbow at each bend.
    for off_x, height, rad in ((.887, .410, .020), (1.012, .518, .015)):
        points = [(.668, -.512, height)]
        for i in range(7):
            a = math.pi * i / 12
            points.append((off_x - .060 + .060 * math.sin(a), -.512,
                           height - .060 + .060 * math.cos(a)))
        points.extend([(off_x, -.512, .231), (off_x, -.501, .204),
                       (off_x, -.47, .186), (off_x, -.415, .172)])
        _wire(bm_cu, points, rad, (0, 1, 0))
        for level in (height - .125, .257):
            _turn(bm_cu, (off_x, -.512, level),
                  [(-.016, rad), (-.010, rad * 1.4), (.010, rad * 1.4), (.016, rad)], 12)
    _link_mesh("r002_copper_refrigerant_lines", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)

    dial, frame, bezel, hand = [bmesh.new() for _ in range(4)]
    for dx, angle in ((-.62, 2.08), (-.12, .74)):
        _gauge(dial, frame, bezel, hand, (dx, -.637, .82), .081, angle)
    # NEMA box with raised cover, slotted screws and a gloved lever.
    _add_box(bezel, (.52, -.741, .622), (.177, .016, .218), bevel=.005)
    _add_box(frame, (.52, -.750, .622), (.141, .013, .19), bevel=.003)
    _turn(hand, (.52, -.755, .622), [(0, .049), (.015, .052), (.023, .045)], 28, (0, -1, 0))
    _add_box(bezel, (.52, -.785, .622), (.024, .022, .105), Matrix.Rotation(.62, 4, "Y"), .004)
    for dx in (.444, .596):
        for dz in (.526, .718):
            _add_cyl(frame, (dx, -.747, dz), (dx, -.753, dz), .005, segs=6)
    # Stamped alignment marks and double draw bands on the square throat.
    for k in range(6):
        _add_box(frame, (-.177 + k * .022, -.644, 1.065),
                 (.011, .003, .029 if k % 3 else .049))
    for sx in (.854, 1.104):
        _add_box(bezel, (sx, 0, 1.161), (.028, .820, .012), bevel=.002)
        for sy in (-.41, .41):
            _add_box(bezel, (sx, sy, .926), (.028, .015, .48), bevel=.003)
            _add_box(frame, (sx, sy * 1.02, .936), (.050, .017, .045), bevel=.004)
            _add_cyl(bezel, (sx, sy * 1.03, .936), (sx, sy * 1.058, .936), .010, segs=6)
    _link_mesh("r002_inspection_dials", dial, "limestone_coping", 1.4, smooth=True)
    _link_mesh("r002_gauge_indices", frame, "cast_iron_dark", 1.8, smooth=True)
    _link_mesh("r002_bezels", bezel, "brushed_aluminum", 2.0, smooth=True)
    _link_mesh("r002_needles", hand, "oxidized_copper", 2.0, smooth=True)


if __name__ == "__main__":
    build()
