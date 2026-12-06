#!/usr/bin/env python3
"""
4-View Cycles Quality Gauntlet Contact Sheet Renderer for kit-rooftop.

Imports the actual exported `parts/<id>/part.gltf` (verifying embedded PBR textures render cleanly),
places it on a dark architectural slate/limestone lookdev plinth under golden-hour physical Nishita
sky + AgX Medium High Contrast, renders 4 camera angles via Cycles (Metal GPU if available):
  1. Hero 3/4
  2. Opposite 3/4
  3. Low Dramatic Angle
  4. Macro Material Close-Up

Usage:
  blender --background --factory-startup --python-exit-code 1 \
    --python tools/render_gauntlet.py -- parts/r001 --out renders/contact-r001.png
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
from mathutils import Vector, Matrix

sys.dont_write_bytecode = True


def parse_args():
    argv = sys.argv
    args = argv[argv.index("--") + 1:]
    part_dir = Path(args[0]).resolve()
    out_path = part_dir.parent.parent / "renders" / f"contact-{part_dir.name}.png"
    if "--out" in args:
        out_path = Path(args[args.index("--out") + 1]).resolve()
    samples = 48
    if "--samples" in args:
        samples = int(args[args.index("--samples") + 1])
    return part_dir, out_path, samples


def configure_cycles(scene, width: int, height: int, samples: int):
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6

    # Enable Apple Metal GPU when present
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        has_gpu = any(d.type == "METAL" for d in prefs.devices)
        if has_gpu:
            for d in prefs.devices:
                d.use = d.type == "METAL"
            scene.cycles.device = "GPU"
        else:
            scene.cycles.device = "CPU"
    except Exception:
        scene.cycles.device = "CPU"

    # Cinema-grade AgX lookdev (calibrated for physical Multiple-Scattering sky, zero pastel washout)
    scene.view_settings.view_transform = "AgX"
    for look in ("AgX - High Contrast", "AgX - Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look
            break
        except Exception:
            continue
    scene.view_settings.exposure = -0.65


def setup_golden_hour_world(scene):
    world = bpy.data.worlds.new("GauntletGoldenHour")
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


def add_lookdev_plinth(radius: float, repo_root: Path):
    """Add a realistic weathered slate roof deck plinth with limestone rim (top flush at z=0)."""
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from kit.lib.materials import load_material, apply_box_uv

    # Large slate roof membrane deck (extends to horizon so low angle never clips edge)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 0, -0.10)) @ Matrix.Diagonal((radius * 26.0, radius * 26.0, 0.20, 1.0)))
    mesh = bpy.data.meshes.new("_gauntlet_deck")
    bm.to_mesh(mesh)
    bm.free()
    apply_box_uv(mesh, scale=0.45)
    obj = bpy.data.objects.new("_gauntlet_deck", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(bpy.data.materials.get("roof_membrane_slate") or load_material("roof_membrane_slate"))

    # Subtle dark slate reference pad framed by honed limestone coping border (flush at z=-0.002)
    pad = max(1.6, radius * 1.45)
    bm_p = bmesh.new()
    bmesh.ops.create_cube(bm_p, size=1.0, matrix=Matrix.Translation((0, 0, -0.018)) @ Matrix.Diagonal((pad * 2.0, pad * 2.0, 0.032, 1.0)))
    mp = bpy.data.meshes.new("_gauntlet_pad")
    bm_p.to_mesh(mp)
    bm_p.free()
    apply_box_uv(mp, scale=0.55)
    op = bpy.data.objects.new("_gauntlet_pad", mp)
    bpy.context.collection.objects.link(op)
    op.data.materials.append(bpy.data.materials.get("limestone_coping") or load_material("limestone_coping"))


def compute_prop_bounds(objs):
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    tris = 0
    for o in objs:
        if o.type != "MESH":
            continue
        tris += sum(max(0, len(p.vertices) - 2) for p in o.data.polygons)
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
    radius = max(size.x, size.y, size.z) * 0.5
    return mins, maxs, center, size, radius, tris


def aim_camera(cam_obj, loc, target, lens_mm=50.0):
    cam_obj.location = Vector(loc)
    direction = Vector(target) - Vector(loc)
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    cam_obj.data.lens = lens_mm
    cam_obj.data.clip_start = 0.05
    cam_obj.data.clip_end = 500.0


def main():
    part_dir, out_path, samples = parse_args()
    repo_root = Path(__file__).resolve().parent.parent
    gltf_path = part_dir / "part.gltf"
    meta = json.loads((part_dir / "part.json").read_text(encoding="utf-8"))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_cycles(scene, 800, 600, samples)
    setup_golden_hour_world(scene)

    # Import actual submitted glTF 2.0 bundle
    bpy.ops.import_scene.gltf(filepath=str(gltf_path))
    prop_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    mins, maxs, center, size, radius, tris = compute_prop_bounds(prop_objs)

    add_lookdev_plinth(radius, repo_root)

    # Subtle warm rim/fill area light to reveal dark cast-iron micro-detail on shadow side
    fill_data = bpy.data.lights.new("CoolSkyFill", type="AREA")
    fill_data.energy = 120.0 * (radius * radius)
    fill_data.color = (0.76, 0.85, 1.0)
    fill_data.size = radius * 2.5
    fill_obj = bpy.data.objects.new("CoolSkyFill", fill_data)
    bpy.context.collection.objects.link(fill_obj)
    fill_obj.location = (center.x - radius * 2.8, center.y + radius * 2.5, center.z + radius * 2.2)
    fill_obj.rotation_euler = (center - fill_obj.location).to_track_quat("-Z", "Y").to_euler()

    cam_data = bpy.data.cameras.new("GauntletCam")
    cam_obj = bpy.data.objects.new("GauntletCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    # 4 Cinematic Quality Gauntlet Angles
    d_hero = max(radius * 3.15, max(size.x, size.y) * 1.9 + size.z * 0.9)
    views = [
        (
            "1. HERO 3/4",
            (center.x + d_hero * 0.72, center.y - d_hero * 0.82, center.z + size.z * 0.28 + 0.35),
            (center.x, center.y, center.z * 0.96),
            48.0,
        ),
        (
            "2. OPPOSITE 3/4",
            (center.x - d_hero * 0.78, center.y + d_hero * 0.76, center.z + size.z * 0.32 + 0.35),
            (center.x, center.y, center.z * 0.96),
            48.0,
        ),
        (
            "3. LOW DRAMATIC ANGLE",
            (center.x - d_hero * 0.62, center.y - d_hero * 0.86, max(0.32, size.z * 0.14)),
            (center.x, center.y, center.z * 1.06),
            38.0,
        ),
        (
            "4. MACRO MATERIAL CLOSE-UP",
            (center.x + radius * 1.25, center.y - radius * 1.42, center.z + size.z * 0.14),
            (center.x + size.x * 0.08, center.y - size.y * 0.12, center.z + size.z * 0.06),
            65.0,
        ),
    ]

    tmp_dir = Path(tempfile.mkdtemp(prefix=f"gauntlet_{part_dir.name}_"))
    try:
        quad_paths = []
        for idx, (label, loc, target, lens) in enumerate(views):
            aim_camera(cam_obj, loc, target, lens_mm=lens)
            qp = tmp_dir / f"v{idx}.png"
            scene.render.filepath = str(qp)
            bpy.ops.render.render(write_still=True)
            quad_paths.append((label, str(qp)))

        # Composite 2x2 contact sheet via system python + PIL (Blender's Python has no PIL)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({
            "slot": meta["slot"],
            "title": meta["title"],
            "tris": tris,
            "size": [round(size.x, 2), round(size.y, 2), round(size.z, 2)],
            "quads": quad_paths,
            "out": str(out_path),
        })
        compose_code = """
import json, sys
from PIL import Image, ImageDraw, ImageFont

cfg = json.loads(sys.argv[1])
W, H = 800, 600
HEADER = 54
sheet = Image.new("RGB", (W * 2, H * 2 + HEADER), (16, 18, 22))
draw = ImageDraw.Draw(sheet)

try:
    font_lg = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 22)
    font_sm = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 15)
except Exception:
    font_lg = ImageFont.load_default()
    font_sm = ImageFont.load_default()

title = f"{cfg['slot'].upper()} — {cfg['title']}   |   {cfg['tris']:,} tris   |   {cfg['size'][0]}m × {cfg['size'][1]}m × {cfg['size'][2]}m   |   Cycles Metal AgX"
draw.text((18, 15), title, fill=(242, 236, 224), font=font_lg)

for idx, (label, path) in enumerate(cfg["quads"]):
    im = Image.open(path).convert("RGB").resize((W, H))
    ox = (idx % 2) * W
    oy = HEADER + (idx // 2) * H
    sheet.paste(im, (ox, oy))
    # Subtle dark pill label
    draw.rectangle([ox + 12, oy + 12, ox + 280, oy + 40], fill=(16, 18, 22))
    draw.text((ox + 20, oy + 18), label, fill=(240, 218, 178), font=font_sm)

# Crisp hairline grid dividers
draw.line([(W, HEADER), (W, HEADER + H * 2)], fill=(44, 48, 56), width=2)
draw.line([(0, HEADER + H), (W * 2, HEADER + H)], fill=(44, 48, 56), width=2)
draw.line([(0, HEADER), (W * 2, HEADER)], fill=(64, 68, 78), width=2)

sheet.save(cfg["out"], format="PNG", optimize=True)
print("Saved contact sheet:", cfg["out"])
"""
        subprocess.run(["python3", "-c", compose_code, payload], check=True)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
