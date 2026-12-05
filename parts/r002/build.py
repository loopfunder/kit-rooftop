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
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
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
        edges = list({e for v in verts for e in v.link_edges})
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
            _add_box(bm_iron, (cx, cy * 1.05, 0.18), (0.06, 0.05, 0.07), bevel=0.006)

    # Recessed black gasket frames around 3 access service doors on front & rear
    door_xs = (-0.62, -0.12, 0.38)
    for side_y in (-0.615, 0.615):
        for dx in door_xs:
            _add_box(bm_iron, (dx, side_y, 0.80), (0.43, 0.022, 0.88), bevel=0.004)

    # Twin exhaust fan motor hubs, 5 pitched impeller blades, & protective wire grilles
    fan_xs = (-0.45, 0.23)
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
        for b_idx in range(5):
            ang = (2.0 * math.pi * b_idx) / 5.0
            rot = Matrix.Rotation(ang, 4, "Z") @ Matrix.Rotation(0.42, 4, "X")
            bx = fx + 0.185 * math.cos(ang)
            by = 0.185 * math.sin(ang)
            _add_box(bm_iron, (bx, by, 1.50), (0.21, 0.075, 0.012), rot_mat=rot, bevel=0.002)
        # Protective domed wire safety grille (4 concentric rings + 6 radial spokes)
        for gr, gz in ((0.10, 1.71), (0.19, 1.70), (0.27, 1.685), (0.34, 1.665)):
            segs_g = 24
            for k in range(segs_g):
                a0 = (2.0 * math.pi * k) / segs_g
                a1 = (2.0 * math.pi * (k + 1)) / segs_g
                _add_cyl(
                    bm_iron,
                    (fx + gr * math.cos(a0), gr * math.sin(a0), gz),
                    (fx + gr * math.cos(a1), gr * math.sin(a1), gz),
                    0.006, 0.006, segs=6,
                )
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
    _add_cyl(bm_iron, (0.64, -0.68, 0.66), (0.68, -0.68, 0.74), 0.012, 0.012, segs=8)
    _add_box(bm_iron, (0.68, -0.68, 0.75), (0.035, 0.045, 0.035), bevel=0.004)

    _link_mesh("r002_cast_iron_hardware", bm_iron, "cast_iron_dark", uv_scale=1.6, smooth=False)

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

    _link_mesh("r002_galvanized_cabinet", bm_galv, "galvanized_steel", uv_scale=1.1, smooth=False)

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
    for off_y, rad in ((-0.32, 0.020), (-0.42, 0.015)):
        _add_cyl(bm_cu, (0.69, off_y, 0.42), (0.86, off_y, 0.42), rad, rad, segs=12)
        _add_cyl(bm_cu, (0.86, off_y, 0.42), (0.86, off_y, 0.16), rad, rad, segs=12)
        _add_cyl(bm_cu, (0.86, off_y, 0.28), (0.86, off_y, 0.31), rad * 1.45, rad * 1.45, segs=12)
    _link_mesh("r002_copper_refrigerant_lines", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)


if __name__ == "__main__":
    build()
