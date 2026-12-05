"""
Trusted PBR Material Library loader for kit-rooftop.

Prop build.py scripts MUST call `load_material(name)` from this module rather than
creating flat colors or loading arbitrary external texture paths. Every loaded texture
is resolved strictly from `kit/materials/manifest.json` inside the repository.
"""

import json
from pathlib import Path
import bpy

_MAT_DIR = Path(__file__).resolve().parent.parent / "materials"
_MANIFEST_PATH = _MAT_DIR / "manifest.json"
_MANIFEST = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))

VALID_MATERIALS = tuple(_MANIFEST["materials"].keys())

# Tracks materials actually constructed by load_material() in this process so we never
# silently hand back a pre-existing bpy.data.materials entry created by untrusted code.
_CREATED_MATERIALS = {}


def _load_image_once(filename: str, colorspace: str) -> bpy.types.Image:
    full_path = (_MAT_DIR / filename).resolve()
    if full_path.parent != _MAT_DIR.resolve():
        raise ValueError(f"Illegal texture path outside kit/materials: {filename}")
    key = filename
    existing = bpy.data.images.get(key)
    if existing is not None:
        return existing
    img = bpy.data.images.load(str(full_path), check_existing=True)
    img.name = key
    img.colorspace_settings.name = colorspace
    return img


def load_material(name: str) -> bpy.types.Material:
    """Return a Blender PBR Material backed strictly by kit/materials/<name>_*.jpg."""
    if name not in _MANIFEST["materials"]:
        raise ValueError(
            f"Unknown rooftop kit material '{name}'. Allowed: {', '.join(VALID_MATERIALS)}"
        )

    existing = bpy.data.materials.get(name)
    if existing is not None:
        tracked = _CREATED_MATERIALS.get(name)
        is_ours = False
        if tracked is not None:
            try:
                is_ours = (tracked == existing)
            except ReferenceError:
                is_ours = False
        if not is_ours:
            raise RuntimeError(
                f"Refusing to return pre-existing bpy.data.materials['{name}'] "
                "not created by kit.lib.materials in this process"
            )
        return existing

    spec = _MANIFEST["materials"][name]
    tex = spec["textures"]
    props = spec.get("properties", {})

    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # 1. Albedo (sRGB)
    t_alb = nt.nodes.new("ShaderNodeTexImage")
    t_alb.location = (-360, 260)
    t_alb.image = _load_image_once(tex["albedo"]["file"], "sRGB")
    nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

    # 2. Packed Metallic-Roughness (Non-Color: G=Roughness, B=Metallic)
    t_mr = nt.nodes.new("ShaderNodeTexImage")
    t_mr.location = (-360, -20)
    t_mr.image = _load_image_once(tex["metallic_roughness"]["file"], "Non-Color")
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.location = (-40, -20)
    nt.links.new(t_mr.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    # 3. Tangent-Space Normal Map (Non-Color)
    t_nrm = nt.nodes.new("ShaderNodeTexImage")
    t_nrm.location = (-360, -300)
    t_nrm.image = _load_image_once(tex["normal"]["file"], "Non-Color")
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.location = (-40, -300)
    nmap.inputs["Strength"].default_value = 1.0
    nt.links.new(t_nrm.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    # 4. Optional Clearcoat (e.g. frosted_skylight_glass)
    if "clearcoat" in props:
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = float(props["clearcoat"])
            bsdf.inputs["Coat Roughness"].default_value = float(props.get("clearcoat_roughness", 0.1))

    # 5. Optional Emissive (e.g. warm_lantern_glow)
    if "emissive_color" in props:
        col = props["emissive_color"]
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (col[0], col[1], col[2], 1.0)
            bsdf.inputs["Emission Strength"].default_value = float(props.get("emissive_strength", 2.0))

    _CREATED_MATERIALS[name] = mat
    return mat


# Faces whose normal sits within float noise of a 45-degree diagonal must project
# along the same axis on every CPU, or a rebuild on other hardware produces
# different UVs. Ties inside BOX_UV_EPS resolve by fixed priority: z, then x, then y.
BOX_UV_EPS = 1e-4


def box_uv_axis(nx: float, ny: float, nz: float) -> str:
    """Projection axis ('x', 'y' or 'z') for a face normal, stable under float noise."""
    ax, ay, az = abs(nx), abs(ny), abs(nz)
    if az + BOX_UV_EPS >= ax and az + BOX_UV_EPS >= ay:
        return "z"
    if ax + BOX_UV_EPS >= ay and ax + BOX_UV_EPS >= az:
        return "x"
    return "y"


def apply_box_uv(mesh: bpy.types.Mesh, scale: float = 1.0):
    """Apply clean deterministic world-unit triplanar box UV projection to a mesh."""
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(mesh)
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        axis = box_uv_axis(n.x, n.y, n.z)
        for loop in face.loops:
            co = loop.vert.co
            if axis == "z":
                u, v = co.x * scale, co.y * scale
            elif axis == "x":
                u, v = co.y * scale, co.z * scale
            else:
                u, v = co.x * scale, co.z * scale
            loop[uv_layer].uv = (u, v)
    bm.to_mesh(mesh)
    bm.free()
