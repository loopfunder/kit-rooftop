"""
r006 — Parabolic Satellite Dish Mount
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


def _add_parabolic_dish(bm, origin, rot_mat, dish_r=0.58, focal_len=0.42, thick=0.018, rings=14, segs=40):
    """Build a solid revolved parabolic dish shell with rolled rim."""
    front_rings = []
    back_rings = []

    # Center pole vertices
    c_front = bm.verts.new(origin + rot_mat @ Vector((0.0, 0.0, 0.0)))
    c_back = bm.verts.new(origin + rot_mat @ Vector((0.0, 0.0, -thick)))

    for ir in range(1, rings + 1):
        frac = ir / rings
        r = dish_r * frac
        z_f = (r * r) / (4.0 * focal_len)
        z_b = z_f - thick * (1.0 - 0.15 * frac)
        rf, rb = [], []
        for k in range(segs):
            a = (2.0 * math.pi * k) / segs
            ca, sa = math.cos(a), math.sin(a)
            pf = origin + rot_mat @ Vector((r * ca, r * sa, z_f))
            pb = origin + rot_mat @ Vector((r * ca, r * sa, z_b))
            rf.append(bm.verts.new(pf))
            rb.append(bm.verts.new(pb))
        front_rings.append(rf)
        back_rings.append(rb)

    # Rolled outer lip ring
    lip_r = dish_r + 0.022
    lip_z_f = (dish_r * dish_r) / (4.0 * focal_len) + 0.010
    lip_z_b = lip_z_f - thick * 1.15
    lip_f, lip_b = [], []
    for k in range(segs):
        a = (2.0 * math.pi * k) / segs
        ca, sa = math.cos(a), math.sin(a)
        lip_f.append(bm.verts.new(origin + rot_mat @ Vector((lip_r * ca, lip_r * sa, lip_z_f))))
        lip_b.append(bm.verts.new(origin + rot_mat @ Vector((lip_r * ca, lip_r * sa, lip_z_b))))

    # Center fan
    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((c_front, front_rings[0][k], front_rings[0][kn]))
        bm.faces.new((c_back, back_rings[0][kn], back_rings[0][k]))

    # Quad bands
    for ir in range(rings - 1):
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new((front_rings[ir][k], front_rings[ir + 1][k], front_rings[ir + 1][kn], front_rings[ir][kn]))
            bm.faces.new((back_rings[ir][kn], back_rings[ir + 1][kn], back_rings[ir + 1][k], back_rings[ir][k]))

    # Rim bridge
    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((front_rings[-1][k], lip_f[k], lip_f[kn], front_rings[-1][kn]))
        bm.faces.new((lip_f[k], lip_b[k], lip_b[kn], lip_f[kn]))
        bm.faces.new((lip_b[k], back_rings[-1][k], back_rings[-1][kn], lip_b[kn]))


def build():
    # Dish center & aim transform (tilted 38 deg upward facing -Y)
    dish_pivot = Vector((0.0, -0.02, 1.32))
    dish_tilt = Matrix.Rotation(math.radians(52.0), 4, "X") @ Matrix.Rotation(math.radians(10.0), 4, "Z")
    dish_rot3 = dish_tilt.to_3x3()
    dish_origin = dish_pivot + dish_rot3 @ Vector((0.0, 0.0, 0.14))

    # 1. Limestone Ballast Blocks & Center Footpad (z = 0.0 .. 0.17)
    bm_stone = bmesh.new()
    _add_cyl(bm_stone, (0.0, 0.0, 0.0), (0.0, 0.0, 0.09), 0.24, 0.22, segs=24)
    for sx in (-1, 1):
        for sy in (-1, 1):
            bx, by = sx * 0.56, sy * 0.56
            _add_box(bm_stone, (bx, by, 0.075), (0.36, 0.36, 0.15), bevel=0.012)
            _add_box(bm_stone, (bx, by, 0.16), (0.30, 0.30, 0.03), bevel=0.006)
    _link_mesh("r006_limestone_ballast", bm_stone, "limestone_coping", uv_scale=1.2)

    # 2. Cast-Iron Tripod Mast, Ballast Frame, Elevation Yoke & Backing Cradle
    bm_iron = bmesh.new()
    # Non-penetrating weighted sled base frame
    for sy in (-0.56, 0.56):
        _add_box(bm_iron, (0.0, sy, 0.035), (1.36, 0.09, 0.055), bevel=0.005)
    for sx in (-0.56, 0.56):
        _add_box(bm_iron, (sx, 0.0, 0.035), (0.09, 1.36, 0.055), bevel=0.005)
    # Cross-arms linking tripod base to ballast blocks
    for a_idx in range(3):
        ang = math.radians(30.0 + 120.0 * a_idx)
        ca, sa = math.cos(ang), math.sin(ang)
        p_foot = (0.64 * ca, 0.64 * sa, 0.08)
        p_top = (0.08 * ca, 0.08 * sa, 0.88)
        _add_cyl(bm_iron, (0.0, 0.0, 0.08), p_foot, 0.028, 0.028, segs=10)
        _add_cyl(bm_iron, p_foot, p_top, 0.032, 0.028, segs=12)
        _add_box(bm_iron, p_foot, (0.14, 0.14, 0.035), rot_mat=Matrix.Rotation(ang, 4, "Z"), bevel=0.004)
        for bo in (-0.045, 0.045):
            _add_cyl(bm_iron, (p_foot[0] + bo, p_foot[1], 0.095), (p_foot[0] + bo, p_foot[1], 0.12), 0.010, 0.010, segs=6)

    # Central heavy steel mast & bolted base flange
    _add_cyl(bm_iron, (0.0, 0.0, 0.09), (0.0, 0.0, 0.13), 0.17, 0.16, segs=24)
    for k in range(6):
        a = (2.0 * math.pi * k) / 6.0
        _add_cyl(bm_iron, (0.13 * math.cos(a), 0.13 * math.sin(a), 0.125), (0.13 * math.cos(a), 0.13 * math.sin(a), 0.155), 0.011, 0.011, segs=6)
    _add_cyl(bm_iron, (0.0, 0.0, 0.13), (0.0, 0.0, 1.18), 0.072, 0.068, segs=24)
    # Tripod upper clamp collar & azimuth degree ring
    _add_cyl(bm_iron, (0.0, 0.0, 0.85), (0.0, 0.0, 0.94), 0.105, 0.105, segs=20)
    _add_cyl(bm_iron, (0.0, 0.0, 1.14), (0.0, 0.0, 1.24), 0.115, 0.115, segs=24)

    # Azimuth-elevation fork yoke & elevation turnbuckle jackscrew
    _add_box(bm_iron, (0.0, -0.01, 1.27), (0.28, 0.16, 0.06), bevel=0.006)
    for sx in (-0.12, 0.12):
        _add_box(bm_iron, (sx, -0.01, 1.33), (0.045, 0.14, 0.14), bevel=0.005)
    _add_cyl(bm_iron, (-0.17, -0.01, 1.32), (0.17, -0.01, 1.32), 0.018, 0.018, segs=12)
    # Elevation actuator strut behind dish
    act_p0 = Vector((0.0, 0.12, 1.04))
    act_p1 = dish_origin + dish_rot3 @ Vector((0.0, 0.24, -0.08))
    _add_cyl(bm_iron, act_p0, (act_p0 + act_p1) * 0.5, 0.022, 0.022, segs=12)
    _add_cyl(bm_iron, (act_p0 + act_p1) * 0.5, act_p1, 0.014, 0.014, segs=10)

    # Rear circular mounting hub & 6 radial backing cradle arms behind parabolic shell
    hub_back = dish_origin + dish_rot3 @ Vector((0.0, 0.0, -0.08))
    _add_cyl(bm_iron, dish_origin + dish_rot3 @ Vector((0.0, 0.0, -0.01)), hub_back, 0.14, 0.11, segs=20)
    for k in range(6):
        a = (2.0 * math.pi * k) / 6.0 + 0.12
        p_rib_end = dish_origin + dish_rot3 @ Vector((0.46 * math.cos(a), 0.46 * math.sin(a), 0.095))
        _add_cyl(bm_iron, hub_back, p_rib_end, 0.016, 0.012, segs=8)

    _link_mesh("r006_iron_tripod_yoke", bm_iron, "cast_iron_dark", uv_scale=1.5)

    # 3. Brushed Aluminum Parabolic Dish, Perforated Rim Studs & LNB Feed Boom
    bm_alu = bmesh.new()
    _add_parabolic_dish(bm_alu, dish_origin, dish_rot3, dish_r=0.58, focal_len=0.42, thick=0.018, rings=14, segs=40)

    # 24 perforated/riveted rim stiffening gusset tabs embedded around dish perimeter (r = 0.54)
    rim_z = (0.54 * 0.54) / (4.0 * 0.42) - 0.006
    for k in range(24):
        a = (2.0 * math.pi * k) / 24.0
        p_stud = dish_origin + dish_rot3 @ Vector((0.54 * math.cos(a), 0.54 * math.sin(a), rim_z))
        p_stud_up = dish_origin + dish_rot3 @ Vector((0.54 * math.cos(a), 0.54 * math.sin(a), rim_z + 0.016))
        _add_cyl(bm_alu, p_stud, p_stud_up, 0.012, 0.010, segs=8)

    # Lower cantilevered LNB feed boom arm + twin upper side stabilizer struts
    boom_root = dish_origin + dish_rot3 @ Vector((0.0, -0.32, 0.03))
    boom_elbow = dish_origin + dish_rot3 @ Vector((0.0, -0.44, 0.24))
    lnb_focus = dish_origin + dish_rot3 @ Vector((0.0, 0.0, 0.42))
    _add_cyl(bm_alu, boom_root, boom_elbow, 0.022, 0.020, segs=12)
    _add_cyl(bm_alu, boom_elbow, lnb_focus, 0.020, 0.018, segs=12)
    for sx in (-0.42, 0.42):
        strut_base = dish_origin + dish_rot3 @ Vector((sx, 0.22, 0.14))
        _add_cyl(bm_alu, strut_base, lnb_focus, 0.009, 0.009, segs=8)
    # LNB clamp collar
    _add_box(bm_alu, lnb_focus, (0.065, 0.065, 0.055), rot_mat=dish_tilt, bevel=0.005)
    _link_mesh("r006_aluminum_parabolic_dish", bm_alu, "brushed_aluminum", uv_scale=1.6, smooth=True)

    # 4. Galvanized Steel Coaxial Conduit & Junction Box
    bm_galv = bmesh.new()
    _add_box(bm_galv, (0.14, 0.08, 0.26), (0.14, 0.11, 0.18), bevel=0.006)
    p_c0 = lnb_focus + dish_rot3 @ Vector((0.025, -0.02, -0.03))
    p_c1 = boom_elbow + dish_rot3 @ Vector((0.025, -0.01, -0.01))
    p_c2 = Vector((0.08, 0.07, 0.92))
    p_c3 = Vector((0.14, 0.08, 0.35))
    _add_cyl(bm_galv, p_c0, p_c1, 0.011, 0.011, segs=10, cap=False)
    _add_cyl(bm_galv, p_c1, p_c2, 0.011, 0.011, segs=10, cap=False)
    _add_cyl(bm_galv, p_c2, p_c3, 0.012, 0.012, segs=10, cap=False)
    for jp in (p_c0, p_c1, p_c2):
        bmesh.ops.create_icosphere(bm_galv, subdivisions=1, radius=0.014, matrix=Matrix.Translation(jp))
    for cz in (0.48, 0.72, 0.92):
        _add_cyl(bm_galv, (0.0, 0.0, cz - 0.012), (0.0, 0.0, cz + 0.012), 0.084, 0.084, segs=16)
    _link_mesh("r006_galvanized_conduit", bm_galv, "galvanized_steel", uv_scale=1.8, smooth=True)

    # 5. Oxidized Copper Feed Horn, Cooling Fins & RF Collars
    bm_cu = bmesh.new()
    horn_tip = lnb_focus + dish_rot3 @ Vector((0.0, 0.0, -0.085))
    horn_back = lnb_focus + dish_rot3 @ Vector((0.0, 0.0, 0.085))
    _add_cyl(bm_cu, horn_tip, lnb_focus, 0.044, 0.026, segs=20)
    _add_cyl(bm_cu, lnb_focus, horn_back, 0.032, 0.024, segs=20)
    for fi in range(4):
        z_f = 0.02 + fi * 0.016
        pf0 = lnb_focus + dish_rot3 @ Vector((0.0, 0.0, z_f))
        pf1 = lnb_focus + dish_rot3 @ Vector((0.0, 0.0, z_f + 0.005))
        _add_cyl(bm_cu, pf0, pf1, 0.042, 0.042, segs=20)
    # Grounding lug at mast base
    _add_box(bm_cu, (-0.11, 0.0, 0.16), (0.04, 0.04, 0.06), bevel=0.003)
    _link_mesh("r006_copper_feed_horn", bm_cu, "oxidized_copper", uv_scale=2.0, smooth=True)


if __name__ == "__main__":
    build()
