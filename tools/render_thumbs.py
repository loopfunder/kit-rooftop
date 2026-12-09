#!/usr/bin/env python3
"""Render Cycles 5.3.0 JPEG thumbnails into thumbs/<id>.jpg for kit-rooftop."""
import math
import pathlib
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if not argv:
    raise SystemExit(
        "Usage: blender -b --factory-startup -noaudio --python tools/render_thumbs.py -- "
        "[--all | <part.gltf> <out.jpg>] [--samples N]"
    )


def configure_cycles(scene, width: int, height: int, samples: int) -> None:
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 90

    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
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

    vt_items = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    scene.view_settings.view_transform = "AgX" if "AgX" in vt_items else "Filmic"
    for look in ("AgX - High Contrast", "AgX - Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look
            break
        except Exception:
            continue
    scene.view_settings.exposure = -0.65


def setup_golden_hour_world(scene) -> None:
    world = bpy.data.worlds.new("ThumbGoldenHour")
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
    sky.sun_size = math.radians(0.65)
    sky.sun_intensity = 1.10
    sky.sun_elevation = math.radians(16.0)
    sky.sun_rotation = math.radians(108.0)
    sky.altitude = 120.0
    sky.air_density = 1.45
    if hasattr(sky, "aerosol_density"):
        sky.aerosol_density = 1.85
    elif hasattr(sky, "dust_density"):
        sky.dust_density = 1.85
    sky.ozone_density = 1.35

    nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def add_lookdev_plinth(radius: float, repo_root: pathlib.Path) -> None:
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from kit.lib.materials import apply_box_uv, load_material

    bm = bmesh.new()
    bmesh.ops.create_cube(
        bm,
        size=1.0,
        matrix=Matrix.Translation((0, 0, -0.10)) @ Matrix.Diagonal((radius * 26.0, radius * 26.0, 0.20, 1.0)),
    )
    mesh = bpy.data.meshes.new("_thumb_deck")
    bm.to_mesh(mesh)
    bm.free()
    apply_box_uv(mesh, scale=0.45)
    obj = bpy.data.objects.new("_thumb_deck", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bpy.data.materials.get("roof_membrane_slate") or load_material("roof_membrane_slate"))

    pad = max(1.6, radius * 1.45)
    bm_p = bmesh.new()
    bmesh.ops.create_cube(
        bm_p,
        size=1.0,
        matrix=Matrix.Translation((0, 0, -0.018)) @ Matrix.Diagonal((pad * 2.0, pad * 2.0, 0.032, 1.0)),
    )
    mp = bpy.data.meshes.new("_thumb_pad")
    bm_p.to_mesh(mp)
    bm_p.free()
    apply_box_uv(mp, scale=0.55)
    op = bpy.data.objects.new("_thumb_pad", mp)
    bpy.context.collection.objects.link(op)
    op.data.materials.append(bpy.data.materials.get("limestone_coping") or load_material("limestone_coping"))


def compute_bounds(objs):
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        if o.type != "MESH":
            continue
        for corner in o.bound_box:
            wc = o.matrix_world @ Vector(corner)
            mins.x = min(mins.x, wc.x)
            mins.y = min(mins.y, wc.y)
            mins.z = min(mins.z, wc.z)
            maxs.x = max(maxs.x, wc.x)
            maxs.y = max(maxs.y, wc.y)
            maxs.z = max(maxs.z, wc.z)
    center = (mins + maxs) * 0.5
    size = maxs - mins
    radius = max(0.1, max(size.x, size.y, size.z) * 0.5)
    return mins, maxs, center, size, radius


def render_one(gltf_path: pathlib.Path, out_path: pathlib.Path, samples: int = 32) -> None:
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_cycles(scene, 800, 600, samples)
    setup_golden_hour_world(scene)

    bpy.ops.import_scene.gltf(filepath=str(gltf_path))
    prop_objs = [o for o in scene.objects if o.type == "MESH"]
    if not prop_objs:
        raise RuntimeError(f"No meshes found in {gltf_path}")

    _, _, center, size, radius = compute_bounds(prop_objs)
    add_lookdev_plinth(radius, repo_root)

    fill_data = bpy.data.lights.new("CoolSkyFill", type="AREA")
    fill_data.energy = 120.0 * (radius * radius)
    fill_data.color = (0.76, 0.85, 1.0)
    fill_data.size = radius * 2.5
    fill_obj = bpy.data.objects.new("CoolSkyFill", fill_data)
    bpy.context.collection.objects.link(fill_obj)
    fill_obj.location = Vector((center.x - radius * 2.8, center.y + radius * 2.5, center.z + radius * 2.2))
    fill_obj.rotation_euler = (center - fill_obj.location).to_track_quat("-Z", "Y").to_euler()

    cam_data = bpy.data.cameras.new("ThumbCam")
    cam_data.lens = 48.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 500.0
    cam_obj = bpy.data.objects.new("ThumbCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    d_hero = max(radius * 3.15, max(size.x, size.y) * 1.9 + size.z * 0.9)
    loc = Vector((center.x + d_hero * 0.72, center.y - d_hero * 0.82, center.z + size.z * 0.28 + 0.35))
    target = Vector((center.x, center.y, center.z * 0.96))
    cam_obj.location = loc
    cam_obj.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()

    scene.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    print(f"THUMB_OK: {out_path}")


samples = 32
args = list(argv)
if "--samples" in args:
    i = args.index("--samples")
    samples = int(args[i + 1])
    del args[i:i + 2]

if args and args[0] == "--all":
    root = pathlib.Path(__file__).resolve().parent.parent
    for part_dir in sorted((root / "parts").glob("r*")):
        gltf = part_dir / "part.gltf"
        if gltf.is_file():
            render_one(gltf, root / "thumbs" / f"{part_dir.name}.jpg", samples=samples)
elif len(args) >= 2:
    render_one(pathlib.Path(args[0]).resolve(), pathlib.Path(args[1]).resolve(), samples=samples)
else:
    raise SystemExit("Invalid arguments")
