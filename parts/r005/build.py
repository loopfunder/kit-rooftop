"""
r005 — Stair Bulkhead & Skylight Penthouse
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


def _add_sloped_prism(bm, x0, x1, y0, y1, z_bot_y0, z_top_y0, z_top_y1, z_bot_y1=None):
    """Add an architectural sloped prism from z_bot_y0..z_bot_y1 up to z_top_y0 (at y0) .. z_top_y1 (at y1)."""
    if z_bot_y1 is None:
        z_bot_y1 = z_bot_y0
    v = [
        bm.verts.new((x0, y0, z_bot_y0)),
        bm.verts.new((x1, y0, z_bot_y0)),
        bm.verts.new((x1, y1, z_bot_y1)),
        bm.verts.new((x0, y1, z_bot_y1)),
        bm.verts.new((x0, y0, z_top_y0)),
        bm.verts.new((x1, y0, z_top_y0)),
        bm.verts.new((x1, y1, z_top_y1)),
        bm.verts.new((x0, y1, z_top_y1)),
    ]
    bm.faces.new((v[3], v[2], v[1], v[0]))  # bottom
    bm.faces.new((v[4], v[5], v[6], v[7]))  # top sloped roof
    bm.faces.new((v[0], v[1], v[5], v[4]))  # front (-Y)
    bm.faces.new((v[2], v[3], v[7], v[6]))  # back (+Y)
    bm.faces.new((v[3], v[0], v[4], v[7]))  # left (-X)
    bm.faces.new((v[1], v[2], v[6], v[5]))  # right (+X)


def build():
    # Penthouse core footprint: 3.04m wide (X: -1.52..1.52), 2.00m deep (Y: -1.00..1.00)
    # Front (-Y) higher eaves at z=2.56m, rear (+Y) lower eaves at z=2.24m (shed slope)
    hx = 1.52
    hy = 1.00
    z_front = 2.56
    z_rear = 2.24
    door_cx = -0.34
    door_w = 0.96

    def roof_z_at(y):
        t = (y + hy) / (2.0 * hy)
        return z_front * (1.0 - t) + z_rear * t

    # 1. Grounded Honed Limestone Perimeter Curb, Door Step & Mid Water-Table Sill
    bm_stone = bmesh.new()
    # Grounded perimeter curb plinth (z = 0.0 .. 0.16)
    _add_box(bm_stone, (0.0, 0.0, 0.08), (3.18, 2.16, 0.16), bevel=0.015)
    # Concrete/limestone entry stoop landing pad in front of door (-Y)
    _add_box(bm_stone, (door_cx, -1.21, 0.06), (1.28, 0.34, 0.12), bevel=0.014)
    # Water-table architectural limestone belt course above brick dado (z = 1.00 .. 1.09),
    # split around the front doorway opening!
    # Rear, Left, Right continuous bands
    _add_box(bm_stone, (0.0, hy + 0.015, 1.045), (3.16, 0.12, 0.09), bevel=0.010)
    _add_box(bm_stone, (-hx - 0.015, 0.0, 1.045), (0.12, 2.10, 0.09), bevel=0.010)
    _add_box(bm_stone, (hx + 0.015, 0.0, 1.045), (0.12, 2.10, 0.09), bevel=0.010)
    # Front band left of door & right of door
    _add_box(bm_stone, (-1.20, -hy - 0.015, 1.045), (0.76, 0.12, 0.09), bevel=0.010)
    _add_box(bm_stone, (0.87, -hy - 0.015, 1.045), (1.42, 0.12, 0.09), bevel=0.010)
    _link_mesh("r005_limestone_curb_sills", bm_stone, "limestone_coping", uv_scale=1.1)

    # 2. Aged Red Brick Lower Architectural Wainscot Dado (z = 0.16 .. 1.00)
    bm_brick = bmesh.new()
    _add_box(bm_brick, (0.0, 0.0, 0.58), (3.08, 2.04, 0.84), bevel=0.010)
    _link_mesh("r005_aged_brick_dado", bm_brick, "aged_red_brick", uv_scale=1.15)

    # 3. Corrugated Galvanized Steel Upper Bulkhead Cladding (z = 1.09 .. sloped roof)
    bm_galv = bmesh.new()
    # Core sloped upper enclosure box
    _add_sloped_prism(bm_galv, -hx, hx, -hy, hy, 1.08, z_front, z_rear)

    # Vertical corrugated standing-seam cladding ribs along all 4 walls
    # Front (-Y) ribs (skipping doorway span [door_cx - 0.54, door_cx + 0.54])
    for i in range(19):
        rx = -1.44 + i * 0.16
        if door_cx - 0.54 < rx < door_cx + 0.54:
            # Short ribs above doorway lintel (z = 2.22 .. z_front)
            _add_box(bm_galv, (rx, -hy - 0.016, 2.38), (0.036, 0.032, 0.34), bevel=0.004)
        else:
            _add_box(bm_galv, (rx, -hy - 0.016, 1.82), (0.036, 0.032, 1.46), bevel=0.004)
    # Rear (+Y) ribs
    for i in range(19):
        rx = -1.44 + i * 0.16
        _add_box(bm_galv, (rx, hy + 0.016, 1.66), (0.036, 0.032, 1.15), bevel=0.004)
    # Left (-X) & Right (+X) side wall ribs sloping with roof line
    for j in range(12):
        ry = -0.88 + j * 0.16
        rz_top = roof_z_at(ry) - 0.02
        rh = rz_top - 1.09
        for sx in (-1, 1):
            _add_box(bm_galv, (sx * (hx + 0.016), ry, 1.09 + rh * 0.5), (0.032, 0.036, rh), bevel=0.004)

    # Small upper louvered stairwell exhaust vent grille on right wall (+X)
    _add_box(bm_galv, (hx + 0.032, 0.20, 1.86), (0.06, 0.52, 0.38), bevel=0.006)
    _link_mesh("r005_galvanized_cladding", bm_galv, "galvanized_steel", uv_scale=1.05)

    # 4. Oxidized Copper Standing-Seam Roof Overhang, Base Flashing & Gutter Downspout
    bm_cu = bmesh.new()
    # Perimeter copper base counter-flashing skirt wrapping lower brick curb
    _add_box(bm_cu, (0.0, hy + 0.02, 0.22), (3.14, 0.03, 0.14), bevel=0.004)
    _add_box(bm_cu, (-hx - 0.02, 0.0, 0.22), (0.03, 2.08, 0.14), bevel=0.004)
    _add_box(bm_cu, (hx + 0.02, 0.0, 0.22), (0.03, 2.08, 0.14), bevel=0.004)
    # Sloped overhanging standing-seam copper roof slab (sleek 9cm fascia parallel to shed slope!)
    oh_x = hx + 0.14
    oh_y = hy + 0.15
    z_f_oh = roof_z_at(-oh_y)
    z_r_oh = roof_z_at(oh_y)
    _add_sloped_prism(bm_cu, -oh_x, oh_x, -oh_y, oh_y, z_f_oh - 0.02, z_f_oh + 0.085, z_r_oh + 0.085, z_bot_y1=z_r_oh - 0.02)
    # 11 standing-seam copper roof ribs flush along the negative-Y-to-positive-Y downward slope
    # Because Z decreases as Y increases (dz/dy < 0), rotation around +X is -slope_ang!
    slope_ang = math.atan2(z_f_oh - z_r_oh, 2.0 * oh_y)
    rot_slope = Matrix.Rotation(-slope_ang, 4, "X")
    roof_len = math.hypot(2.0 * oh_y, z_f_oh - z_r_oh)
    for i in range(11):
        rx = -1.50 + i * 0.30
        _add_box(bm_cu, (rx, 0.0, 0.5 * (z_f_oh + z_r_oh) + 0.098), (0.024, roof_len - 0.04, 0.030), rot_mat=rot_slope, bevel=0.004)

    # Rear (+Y) copper collector gutter trough & corner downspout dropping to z = 0.06
    for y in (oh_y - .007, oh_y + .076):
        _add_box(bm_cu, (0, y, z_r_oh + .01), (3.32, .013, .085), bevel=.003)
    _add_box(bm_cu, (0, oh_y + .035, z_r_oh - .026), (3.32, .092, .013), bevel=.003)
    # Downspout elbow & vertical drop at rear-right corner
    ds_x, ds_y = hx + 0.10, hy + 0.12
    _add_cyl(bm_cu, (ds_x, oh_y + 0.035, z_r_oh - 0.02), (ds_x, ds_y, z_r_oh - 0.16), 0.036, 0.036, segs=12)
    _add_cyl(bm_cu, (ds_x, ds_y, z_r_oh - 0.16), (ds_x, ds_y, 0.14), 0.036, 0.036, segs=12)
    _add_cyl(bm_cu, (ds_x, ds_y, 0.14), (ds_x + 0.12, ds_y + 0.12, 0.06), 0.036, 0.036, segs=12)
    _link_mesh("r005_copper_roof_gutter", bm_cu, "oxidized_copper", uv_scale=1.15)

    # 5. Cast-Iron Heavy Paneled Service Door, Frame, Canopy, Corner Trim, Skylight Mullions & Lantern Cage
    bm_iron = bmesh.new()
    # 4 structural L-corner trim angles from dado up to roof eaves
    for sx in (-1, 1):
        for sy in (-1, 1):
            zt = z_front if sy < 0 else z_rear
            _add_box(bm_iron, (sx * (hx + 0.02), sy * (hy + 0.02), 1.09 + 0.5 * (zt - 1.09)), (0.065, 0.065, zt - 1.09), bevel=0.006)

    # Heavy steel doorway outer jamb frame & header lintel (-Y face)
    _add_box(bm_iron, (door_cx - 0.51, -hy - 0.04, 1.15), (0.08, 0.12, 2.04), bevel=0.006)
    _add_box(bm_iron, (door_cx + 0.51, -hy - 0.04, 1.15), (0.08, 0.12, 2.04), bevel=0.006)
    _add_box(bm_iron, (door_cx, -hy - 0.04, 2.19), (1.10, 0.13, 0.09), bevel=0.006)
    # Protective sloped rain canopy hood above doorway with steel diagonal brackets
    rot_can = Matrix.Rotation(0.18, 4, "X")
    _add_box(bm_iron, (door_cx, -hy - 0.24, 2.27), (1.24, 0.44, 0.038), rot_mat=rot_can, bevel=0.006)
    for bx in (door_cx - 0.52, door_cx + 0.52):
        _add_cyl(bm_iron, (bx, -hy - 0.04, 1.98), (bx, -hy - 0.36, 2.24), 0.016, 0.016, segs=8)

    # Heavy four-panel steel service door leaf (recessed slightly inside jamb)
    dy = -hy - 0.028
    _add_box(bm_iron, (door_cx, dy, 1.14), (door_w, 0.055, 2.00), bevel=0.005)
    # Recessed stiles & raised panel moldings (2 pairs of architectural panels)
    for px_off in (-0.21, 0.21):
        for pz, ph in ((1.78, 0.42), (1.20, 0.46)):
            _add_box(bm_iron, (door_cx + px_off, dy - 0.032, pz), (0.32, 0.022, ph), bevel=0.006)
    # Lower horizontal door louver vent frame (z = 0.56)
    _add_box(bm_iron, (door_cx, dy - 0.032, 0.56), (0.68, 0.026, 0.32), bevel=0.005)
    # 3 heavy barrel hinges on left door jamb
    for hz in (0.45, 1.15, 1.85):
        _add_cyl(bm_iron, (door_cx - 0.48, dy - 0.034, hz - 0.05), (door_cx - 0.48, dy - 0.034, hz + 0.05), 0.016, 0.016, segs=10)

    # Architectural Sloped Clerestory Skylight Bay rising cleanly from roof deck
    sky_cx, sky_cy = 0.14, 0.0
    sky_w, sky_d = 1.92, 1.08
    sky_y0, sky_y1 = sky_cy - sky_d * 0.5, sky_cy + sky_d * 0.5
    sky_zf = roof_z_at(sky_y0) + 0.38
    sky_zr = roof_z_at(sky_y1) + 0.26
    # Hollow-feel perimeter skylight iron curb base seated deep into roof deck
    _add_sloped_prism(
        bm_iron,
        sky_cx - sky_w * 0.5, sky_cx + sky_w * 0.5,
        sky_y0, sky_y1,
        roof_z_at(sky_y0) - 0.02, sky_zf, sky_zr,
        z_bot_y1=roof_z_at(sky_y1) - 0.02,
    )
    # Skylight outer perimeter cap rails + 4 sloped mullions flush with the skylight slope (-sky_slope!)
    sky_slope = math.atan2(sky_zf - sky_zr, sky_d)
    rot_sky = Matrix.Rotation(-sky_slope, 4, "X")
    sky_diag = math.hypot(sky_d + 0.08, sky_zf - sky_zr)
    sky_z_mid = 0.5 * (sky_zf + sky_zr) + 0.025
    for mx in (sky_cx - 0.96, sky_cx - 0.32, sky_cx + 0.32, sky_cx + 0.96):
        _add_box(bm_iron, (mx, sky_cy, sky_z_mid), (0.058, sky_diag, 0.056), rot_mat=rot_sky, bevel=0.006)
    # Front & rear skylight sill/ridge cap bars
    _add_box(bm_iron, (sky_cx, sky_y0 - 0.01, sky_zf + 0.025), (sky_w + 0.08, 0.072, 0.056), rot_mat=rot_sky, bevel=0.006)
    _add_box(bm_iron, (sky_cx, sky_y1 + 0.01, sky_zr + 0.025), (sky_w + 0.08, 0.072, 0.056), rot_mat=rot_sky, bevel=0.006)

    # Caged industrial bulkhead wall lantern beside door (x = +0.58, y = -hy, z = 1.72)
    lx, ly, lz = 0.58, -hy - 0.03, 1.74
    _add_cyl(bm_iron, (lx, ly + 0.02, lz), (lx, ly - 0.04, lz), 0.095, 0.088, segs=16)
    # Protective wire cage bars around globe
    _add_cyl(bm_iron, (lx, ly - 0.13, lz), (lx, ly - 0.15, lz), 0.068, 0.055, segs=16)
    for k in range(4):
        a = k * math.pi * 0.5 + 0.4
        ox, oz = 0.078 * math.cos(a), 0.078 * math.sin(a)
        _add_cyl(bm_iron, (lx + ox, ly - 0.03, lz + oz), (lx + ox * 0.85, ly - 0.145, lz + oz * 0.85), 0.008, 0.008, segs=6)

    _link_mesh("r005_cast_iron_door_skylight", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 6. Brushed Aluminum Door Hardware (Threshold, Kickplate, Lever Handle, Louver Blades)
    bm_alu = bmesh.new()
    # Threshold sill plate & door bottom kickplate
    _add_box(bm_alu, (door_cx, -hy - 0.05, 0.15), (1.02, 0.16, 0.022), bevel=0.004)
    _add_box(bm_alu, (door_cx, dy - 0.032, 0.25), (0.88, 0.010, 0.19), bevel=0.002)
    # Mortise lock escutcheon plate, cylinder & commercial lever handle
    hx_l = door_cx + 0.38
    _add_box(bm_alu, (hx_l, dy - 0.036, 1.04), (0.055, 0.016, 0.22), bevel=0.004)
    _add_cyl(bm_alu, (hx_l, dy - 0.04, 1.00), (hx_l, dy - 0.10, 1.00), 0.015, 0.015, segs=12)
    _add_cyl(bm_alu, (hx_l, dy - 0.095, 1.00), (hx_l - 0.125, dy - 0.095, 1.00), 0.012, 0.011, segs=10)
    # Deadbolt thumb cylinder above lever
    _add_cyl(bm_alu, (hx_l, dy - 0.04, 1.11), (hx_l, dy - 0.065, 1.11), 0.018, 0.018, segs=12)
    # 6 angled louver blades inside lower door vent & 5 blades inside side wall vent
    rot_dl = Matrix.Rotation(0.45, 4, "X")
    for i in range(6):
        _add_box(bm_alu, (door_cx, dy - 0.038, 0.44 + i * 0.045), (0.62, 0.032, 0.012), rot_mat=rot_dl, bevel=0.001)
    rot_sl = Matrix.Rotation(-0.45, 4, "Y")
    for i in range(5):
        _add_box(bm_alu, (hx + 0.052, 0.20, 1.72 + i * 0.068), (0.042, 0.46, 0.014), rot_mat=rot_sl, bevel=0.001)
    # Rigid electrical conduit feeding wall lantern
    _add_cyl(bm_alu, (lx + 0.09, -hy - 0.03, lz), (lx + 0.26, -hy - 0.03, lz), 0.014, 0.014, segs=10)
    _add_cyl(bm_alu, (lx + 0.26, -hy - 0.03, lz), (lx + 0.26, -hy - 0.03, 1.12), 0.014, 0.014, segs=10)
    _link_mesh("r005_aluminum_hardware", bm_alu, "brushed_aluminum", uv_scale=1.8)

    # 7. Frosted Clearcoat Architectural Skylight Glass Panes (3 glazed bays)
    bm_glass = bmesh.new()
    for gx in (sky_cx - 0.64, sky_cx, sky_cx + 0.64):
        _add_box(bm_glass, (gx, sky_cy, sky_z_mid - 0.008), (0.59, sky_diag - 0.07, 0.024), rot_mat=rot_sky, bevel=0.002)
    _link_mesh("r005_frosted_skylight_glass", bm_glass, "frosted_skylight_glass", uv_scale=1.2)

    # 8. Warm Tungsten Bulkhead Wall Lantern Globe
    bm_glow = bmesh.new()
    _add_cyl(bm_glow, (lx, ly - 0.03, lz), (lx, ly - 0.135, lz), 0.066, 0.056, segs=18)
    _link_mesh("r005_bulkhead_lantern_glow", bm_glow, "warm_lantern_glow", uv_scale=2.2, smooth=True)

    # A folded head flashing and shallow copper drip edge around the door.
    canopy, trim, fixings, plaque = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    def hood(x, y, z):
        return Vector((door_cx, -1.24, 2.27)) + rot_can.to_3x3() @ Vector((x, y, z))
    _add_box(canopy, hood(0, -.211, .020), (1.26, .021, .065), rot_can, bevel=.004)
    for x in (-.609, .609):
        _add_box(canopy, hood(x, 0, .017), (.032, .437, .057), rot_can, bevel=.004)
    for k in range(7):
        _add_box(canopy, hood(.163 * (k - 3), 0, .022),
                 (.011, .410, .017), rot_can, bevel=.002)
    # A recessed porcelain roof sign with dark block lettering.
    _add_box(canopy, (door_cx, -1.073, 1.806), (.522, .021, .188), bevel=.006)
    _add_box(plaque, (door_cx, -1.084, 1.806), (.497, .009, .160), bevel=.003)
    for x in (-.229, .229):
        for z in (1.753, 1.859):
            _add_cyl(fixings, (door_cx + x, -1.086, z),
                     (door_cx + x, -1.094, z), .007, segs=8)
    letters = bmesh.new()
    strokes = {"R": "00 06 56 65 64 53 03/33 60",
               "O": "10 01 05 16 56 65 61 50 10",
               "F": "66 06 00/03 53"}
    for k, letter in enumerate("ROOF"):
        for line in strokes[letter].split("/"):
            route = [(door_cx + .100 * (k - 1.5) + .011 * (int(p[0]) - 3),
                      1.806 + .016 * (int(p[1]) - 3)) for p in line.split()]
            for (x, z), (xx, zz) in zip(route, route[1:]):
                length = math.hypot(xx - x, zz - z)
                _add_box(letters, ((x + xx) * .5, -1.090, (z + zz) * .5),
                         (length + .006, .005, .011),
                         Matrix.Rotation(-math.atan2(zz - z, xx - x), 4, "Y"))
    _link_mesh("r005_roof_letters", letters, "cast_iron_dark", 2.0)
    # Down-facing linear diffuser and a gutter bead shelter the opening.
    lamp = bmesh.new()
    _add_box(lamp, hood(0, .024, -.022), (.713, .036, .014),
             rot_can, bevel=.003)
    for sign in (-1, 1):
        _add_box(canopy, (door_cx + sign * .510, -1.100, 1.153),
                 (.018, .008, 1.966), bevel=.002)
        _add_box(canopy, hood(.37 * sign, .024, -.022),
                 (.034, .048, .022), rot_can, bevel=.003)
    _link_mesh("r005_entry_diffuser", lamp, "warm_lantern_glow", 2.0)
    _link_mesh("r005_door_canopy", canopy, "oxidized_copper", 1.3)
    _link_mesh("r005_enamel_plaque", plaque, "limestone_coping", 1.8)

    # Narrow caps over the skylight glazing bars with a pair of clips
    # on each lower edge. The glazed roof remains a separate component.
    for x in (sky_cx - .96, sky_cx - .32, sky_cx + .32, sky_cx + .96):
        _add_box(trim, (x, 0, sky_z_mid + .029), (.025, sky_diag, .012),
                 rot_sky, bevel=.002)
        for side in (-1, 1):
            mid = Vector((x, 0, sky_z_mid)) + rot_sky.to_3x3() @ Vector((0, .430 * side, .033))
            _add_box(fixings, mid, (.076, .040, .014), rot_sky, bevel=.002)
    for level in (.613, 1.212, 1.907):
        _add_box(trim, (1.573, 1.069, level), (.177, .040, .034),
                 Matrix.Rotation(math.pi / 4, 4, "Z"), bevel=.004)
        _add_cyl(fixings, (ds_x, ds_y, level - .021), (ds_x, ds_y, level + .021),
                 .040, segs=16)
    _link_mesh("r005_skylight_frame", trim, "oxidized_copper", 1.8)
    _link_mesh("r005_clips_and_letters", fixings, "brushed_aluminum", 2.1)


if __name__ == "__main__":
    build()
