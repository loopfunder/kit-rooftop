#!/usr/bin/env python3
"""
Reference Rooftop Scene Composition Renderer for kit-rooftop (1600x1000 Cycles Metal).

Constructs a realistic weathered architectural rooftop deck styled to dress `skyline-golf`:
  - 14m x 10m bitumen/slate membrane roof deck with subtle architectural drainage joints
  - Aged red brick perimeter parapet walls capped with honed limestone coping & copper flashing
  - Cedar & stone walkway sleeper deck path connecting the stair bulkhead and planter
  - Distant urban skyline silhouette blocks catching warm golden-hour rim light
  - Imports all 5 exported glTF props (`r001`..`r005`) at their exact catalog `scene_anchor`
    positions, verifies every prop sits grounded at z=0 inside the parapet interior with zero
    inter-prop bounding-box collision, and renders `rooftop-scene.jpg` (1600x1000).

Usage:
  blender --background --factory-startup --python-exit-code 1 \
    --python tools/render_scene.py -- --out renders/rooftop-scene.jpg --check-json renders/scene-check.json
"""

import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import bpy
import bmesh
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True


def parse_args():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    repo_root = Path(__file__).resolve().parent.parent
    out_path = repo_root / "renders" / "rooftop-scene.jpg"
    check_json = repo_root / "renders" / "scene-check.json"
    samples = 96
    if "--out" in args:
        out_path = Path(args[args.index("--out") + 1]).resolve()
    if "--check-json" in args:
        check_json = Path(args[args.index("--check-json") + 1]).resolve()
    if "--samples" in args:
        samples = int(args[args.index("--samples") + 1])
    return repo_root, out_path, check_json, samples


def configure_cycles(scene, width: int, height: int, samples: int):
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6

    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        if any(d.type == "METAL" for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == "METAL"
            scene.cycles.device = "GPU"
        else:
            scene.cycles.device = "CPU"
    except Exception:
        scene.cycles.device = "CPU"

    scene.view_settings.view_transform = "AgX"
    for look in ("AgX - High Contrast", "AgX - Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look
            break
        except Exception:
            continue
    scene.view_settings.exposure = -0.55


def setup_golden_hour_world(scene):
    world = bpy.data.worlds.new("RooftopGoldenHour")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.22

    sky = nt.nodes.new("ShaderNodeTexSky")
    for stype in ("MULTIPLE_SCATTERING", "NISHITA", "SINGLE_SCATTERING"):
        try:
            sky.sky_type = stype
            break
        except Exception:
            continue
    sky.sun_disc = True
    sky.sun_size = math.radians(0.75)
    sky.sun_intensity = 1.20
    sky.sun_elevation = math.radians(15.5)
    sky.sun_rotation = math.radians(118.0)
    sky.altitude = 85.0
    sky.air_density = 1.55
    if hasattr(sky, "aerosol_density"):
        sky.aerosol_density = 2.15
    elif hasattr(sky, "dust_density"):
        sky.dust_density = 2.15
    sky.ozone_density = 1.45

    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def add_box(bm, center, size, bevel=0.0):
    sx, sy, sz = size
    mat = Matrix.Translation(Vector(center)) @ Matrix.Diagonal((sx, sy, sz, 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    if bevel > 0.0:
        verts = res["verts"]
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=2, affect="EDGES", clamp_overlap=True)


def link_mesh(name, bm, mat, uv_scale=1.0):
    from kit.lib.materials import apply_box_uv
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    apply_box_uv(mesh, scale=uv_scale)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def build_rooftop_stage(repo_root: Path):
    """Build the 14m x 10m architectural rooftop deck, brick parapets, limestone coping & skyline context."""
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from kit.lib.materials import load_material

    half_x, half_y = 7.0, 5.0
    wall_t = 0.42
    wall_h = 0.96

    # 1. Slate Membrane Roof Deck (top flush at z = 0.0)
    bm_deck = bmesh.new()
    add_box(bm_deck, (0.0, 0.0, -0.25), (half_x * 2.0 + 0.6, half_y * 2.0 + 0.6, 0.50))
    # Subtle bitumen cap-sheet expansion joints across the roof deck
    for y_seam in (-2.5, 0.0, 2.5):
        add_box(bm_deck, (0.0, y_seam, 0.002), (half_x * 2.0 - 0.5, 0.06, 0.004))
    link_mesh("_env_roof_deck", bm_deck, load_material("roof_membrane_slate"), uv_scale=0.35)

    # 2. Aged Red Brick Perimeter Parapet Walls (low on camera-front -Y side so view is open!)
    bm_brick = bmesh.new()
    # Rear (+Y), Left (-X), Right (+X) full parapets
    add_box(bm_brick, (0.0, half_y, wall_h * 0.5), (half_x * 2.0 + wall_t, wall_t, wall_h), bevel=0.012)
    add_box(bm_brick, (-half_x, 0.0, wall_h * 0.5), (wall_t, half_y * 2.0, wall_h), bevel=0.012)
    add_box(bm_brick, (half_x, 0.0, wall_h * 0.5), (wall_t, half_y * 2.0, wall_h), bevel=0.012)
    # Front (-Y) low curb wall (0.38m) so hero camera sees full grounded feet of foreground props!
    add_box(bm_brick, (0.0, -half_y, 0.19), (half_x * 2.0 + wall_t, wall_t, 0.38), bevel=0.012)
    # Corner brick piers on rear & sides
    for sx in (-1, 1):
        add_box(bm_brick, (sx * half_x, half_y, (wall_h + 0.24) * 0.5), (0.64, 0.64, wall_h + 0.24), bevel=0.012)
    # Lower building facade drop beneath roof slab
    add_box(bm_brick, (0.0, 0.0, -4.5), (half_x * 2.0 + 0.4, half_y * 2.0 + 0.4, 8.2))
    link_mesh("_env_parapet_brick", bm_brick, load_material("aged_red_brick"), uv_scale=0.85)

    # 3. Honed Limestone Parapet Coping Stones & Rooftop Walkway Pavers
    bm_stone = bmesh.new()
    add_box(bm_stone, (0.0, half_y, wall_h + 0.055), (half_x * 2.0 + 0.56, wall_t + 0.12, 0.11), bevel=0.015)
    add_box(bm_stone, (-half_x, 0.0, wall_h + 0.055), (wall_t + 0.12, half_y * 2.0 + 0.12, 0.11), bevel=0.015)
    add_box(bm_stone, (half_x, 0.0, wall_h + 0.055), (wall_t + 0.12, half_y * 2.0 + 0.12, 0.11), bevel=0.015)
    add_box(bm_stone, (0.0, -half_y, 0.42), (half_x * 2.0 + 0.56, wall_t + 0.12, 0.09), bevel=0.012)
    for sx in (-1, 1):
        add_box(bm_stone, (sx * half_x, half_y, wall_h + 0.30), (0.74, 0.74, 0.12), bevel=0.015)
    # Architectural limestone stepping pavers guiding from stair bulkhead door toward terrace foreground
    paver_pts = [(1.8, -0.3), (0.7, -0.7), (-0.4, -1.1), (-0.4, -2.2), (0.6, -2.8)]
    for px, py in paver_pts:
        add_box(bm_stone, (px, py, 0.014), (0.78, 0.58, 0.028), bevel=0.008)
    link_mesh("_env_limestone_coping", bm_stone, load_material("limestone_coping"), uv_scale=0.9)

    # 4. Oxidized Copper Parapet Base Counter-Flashing Skirt
    bm_cu = bmesh.new()
    add_box(bm_cu, (0.0, half_y - wall_t * 0.5 - 0.02, 0.09), (half_x * 2.0 - 0.4, 0.04, 0.18), bevel=0.004)
    add_box(bm_cu, (-half_x + wall_t * 0.5 + 0.02, 0.0, 0.09), (0.04, half_y * 2.0 - 0.4, 0.18), bevel=0.004)
    add_box(bm_cu, (half_x - wall_t * 0.5 - 0.02, 0.0, 0.09), (0.04, half_y * 2.0 - 0.4, 0.18), bevel=0.004)
    link_mesh("_env_copper_flashing", bm_cu, load_material("oxidized_copper"), uv_scale=1.1)

    # 5. Subtle Distant Urban Skyline Silhouettes (far on horizon so golden-hour sky dominates
    #    and zero distant tower blocks the low golden-hour sun hitting our rooftop props!)
    bm_city = bmesh.new()
    # (x, y, width, depth, roof_top_z_above_deck) — far north (+Y = 120..220m), clean low skyline
    skyline = [
        (-95.0, 145.0, 22.0, 18.0, 9.0),
        (-62.0, 165.0, 18.0, 16.0, 14.0),
        (-30.0, 190.0, 20.0, 18.0, 11.0),
        (6.0, 210.0, 22.0, 18.0, 17.0),
        (42.0, 180.0, 19.0, 16.0, 12.0),
        (78.0, 155.0, 21.0, 18.0, 10.0),
        (112.0, 140.0, 20.0, 18.0, 8.0),
    ]
    for bx, by, bw, bd, top_z in skyline:
        bh = top_z + 36.0
        add_box(bm_city, (bx, by, top_z - bh * 0.5), (bw, bd, bh))
        add_box(bm_city, (bx, by, top_z + 1.1), (bw * 0.42, bd * 0.42, 2.2))
    link_mesh("_env_distant_skyline", bm_city, load_material("roof_membrane_slate"), uv_scale=0.04)


def import_and_place_prop(repo_root: Path, slot_id: str):
    item = json.loads((repo_root / "desk" / "items" / f"{slot_id}.json").read_text(encoding="utf-8"))
    anchor = item["spec"]["scene_anchor"]
    gltf_path = repo_root / "parts" / slot_id / "part.gltf"

    before = set(bpy.context.scene.objects)
    bpy.ops.import_scene.gltf(filepath=str(gltf_path))
    imported = [o for o in bpy.context.scene.objects if o not in before]

    # Parent top-level imported objects to an anchor Empty so rotation + translation apply cleanly
    parent = bpy.data.objects.new(f"anchor_{slot_id}", None)
    bpy.context.collection.objects.link(parent)
    for o in imported:
        if o.parent is None:
            o.parent = parent

    parent.location = (anchor["x"], anchor["y"], anchor["z"])
    parent.rotation_euler = (0.0, 0.0, math.radians(anchor.get("yaw_deg", 0.0)))
    bpy.context.view_layer.update()

    # Compute exact world-space bounds after anchor placement
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    for o in imported:
        if o.type != "MESH":
            continue
        for c in o.bound_box:
            wc = o.matrix_world @ Vector(c)
            mins.x = min(mins.x, wc.x)
            mins.y = min(mins.y, wc.y)
            mins.z = min(mins.z, wc.z)
            maxs.x = max(maxs.x, wc.x)
            maxs.y = max(maxs.y, wc.y)
            maxs.z = max(maxs.z, wc.z)

    return {
        "slot": slot_id,
        "title": item["title"],
        "anchor": anchor,
        "world_min": [round(mins.x, 4), round(mins.y, 4), round(mins.z, 4)],
        "world_max": [round(maxs.x, 4), round(maxs.y, 4), round(maxs.z, 4)],
        "inside_parapet": bool(-6.7 <= mins.x and maxs.x <= 6.7 and -4.7 <= mins.y and maxs.y <= 4.7),
        "grounded_ok": bool(abs(mins.z) <= 0.025),
    }


def check_overlaps(placements):
    overlaps = []
    for i in range(len(placements)):
        for j in range(i + 1, len(placements)):
            a, b = placements[i], placements[j]
            ox = min(a["world_max"][0], b["world_max"][0]) - max(a["world_min"][0], b["world_min"][0])
            oy = min(a["world_max"][1], b["world_max"][1]) - max(a["world_min"][1], b["world_min"][1])
            if ox > 0 and oy > 0:
                overlaps.append({"a": a["slot"], "b": b["slot"], "overlap_xy_m": [round(ox, 4), round(oy, 4)]})
    return overlaps


def main():
    repo_root, out_path, check_json, samples = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_cycles(scene, 1600, 1000, samples)
    setup_golden_hour_world(scene)

    build_rooftop_stage(repo_root)

    placements = []
    for sid in ("r001", "r002", "r003", "r004", "r005"):
        placements.append(import_and_place_prop(repo_root, sid))

    overlaps = check_overlaps(placements)
    composition_ok = all(p["inside_parapet"] and p["grounded_ok"] for p in placements) and len(overlaps) == 0

    check_data = {
        "scene": "kit-rooftop reference rooftop scene (skyline-golf lookdev)",
        "deck_interior_m": {"x": [-6.7, 6.7], "y": [-4.7, 4.7]},
        "composition_ok": composition_ok,
        "overlaps": overlaps,
        "placements": placements,
    }
    check_json.parent.mkdir(parents=True, exist_ok=True)
    check_json.write_text(json.dumps(check_data, indent=2) + "\n", encoding="utf-8")

    # Warm point lights tucked gently inside the two lantern sconces for golden-hour charm
    for lname, loc, energy in [
        ("LanternBulkhead", (2.8 + 0.80, 1.8 - 1.15, 1.72), 45.0),
        ("LanternPlanter", (2.4 - 0.16, -2.0 - 0.48, 0.45), 18.0),
    ]:
        ld = bpy.data.lights.new(lname, type="POINT")
        ld.energy = energy
        ld.color = (1.0, 0.68, 0.30)
        ld.shadow_soft_size = 0.08
        lo = bpy.data.objects.new(lname, ld)
        bpy.context.collection.objects.link(lo)
        lo.location = loc

    # Hero architectural camera overlooking all 5 props silhouetted against the golden-hour skyline
    cam_data = bpy.data.cameras.new("HeroRooftopCam")
    cam_data.lens = 32.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 600.0
    cam_obj = bpy.data.objects.new("HeroRooftopCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    cam_loc = Vector((-0.65, -10.5, 2.95))
    cam_target = Vector((-0.10, 1.10, 1.75))
    cam_obj.location = cam_loc
    cam_obj.rotation_euler = (cam_target - cam_loc).to_track_quat("-Z", "Y").to_euler()

    tmp_dir = Path(tempfile.mkdtemp(prefix="rooftop_scene_"))
    try:
        tmp_png = tmp_dir / "scene.png"
        scene.render.filepath = str(tmp_png)
        bpy.ops.render.render(write_still=True)

        # Save high-quality 1600x1000 JPEG via system python + PIL
        out_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "python3",
                "-c",
                "import sys; from PIL import Image; "
                "Image.open(sys.argv[1]).convert('RGB').save(sys.argv[2], format='JPEG', quality=93, subsampling=0, optimize=True)",
                str(tmp_png),
                str(out_path),
            ],
            check=True,
        )
        print(f"Rendered Reference Rooftop Scene -> {out_path} (composition_ok={composition_ok})")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
