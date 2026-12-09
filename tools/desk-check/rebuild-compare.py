#!/usr/bin/env python3
"""
Deterministic Rebuild-and-Compare Gate for kit-rooftop (Tier 2 / Tier 3 Comparator).

SECURITY WARNING:
  Default mode (without `--rebuilt`) executes contributor `build.py` inside headless Blender.
  Because contributor Python code is untrusted, the default mode MUST ONLY be used inside
  the isolated Tier 2 container (network=none, read-only rootfs, unprivileged user) or on
  trusted seed parts.
  The trusted outer tier (Tier 3) MUST pass `--rebuilt <path>` to compare an already-produced
  glTF without launching Blender in the trusted environment.

Checks performed:
1. (Default mode) Runs static Python AST lint on parts/<id>/build.py and rebuilds inside
   isolated headless Blender (`--background --factory-startup --disable-autoexec
   --offline-mode --python-exit-code 1`).
2. Strictly parses BOTH submitted `part.gltf` and rebuilt `rebuilt.gltf` (iterative scene
   walk with cycle/shared-child rejection, node/vertex/triangle caps, finite-only JSON and
   geometry, bounds-checked accessors, no sparse accessors, TRIANGLES-only primitives).
3. Compares:
   - exact vertex & triangle counts, world-space bounding box delta, bidirectional surface
     & vertex-cloud Chamfer/Hausdorff distances
   - per-node-name primitive count, material name per primitive, and order-independent
     world-space [POSITION | NORMAL | TEXCOORD_0] comparison
   - per-material-name texture slot SHA-256 bindings (albedo, metallic_roughness, normal),
     factors, doubleSided, alphaMode, and material extensions
   - extensionsUsed, embedded texture SHA-256 set against kit/materials/manifest.json,
     and absence of cameras/animations/skins/extras on submitted file

Usage:
  python3 tools/desk-check/rebuild-compare.py parts/r001 [--submitted /path/to/sub.gltf] [--rebuilt /path/to/reb.gltf] [--json]
"""

import argparse
import base64
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
AST_CHECK = ROOT / "tools" / "desk-check" / "ast-check.py"
BUILD_PART = ROOT / "tools" / "build_part.py"
MANIFEST_PATH = ROOT / "kit" / "materials" / "manifest.json"
PROJECT_JSON = ROOT / "desk" / "project.json"

MAX_NODES = 256
MAX_VERTICES = 200_000
MAX_TRIANGLES = 200_000
ATTR_TOL = 1e-4
ATTR_MAX_WINDOW = 4096
MAT_SCALAR_TOL = 1e-4

DEFAULT_TOLERANCES = {
    "vertex_count_diff": 0,
    "triangle_count_diff": 0,
    "bbox_max_delta_m": 0.0005,
    "chamfer_m": 0.001,
    "hausdorff_m": 0.0025,
}

COMP_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
TYPE_LEN = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def _reject_json_constant(val: str):
    raise ValueError(f"Non-finite JSON constant '{val}' is disallowed")


def _parse_finite_float(s: str) -> float:
    val = float(s)
    if not math.isfinite(val):
        raise ValueError(f"Non-finite float literal '{s}' is disallowed")
    return val


def load_strict_json(path: Path) -> dict:
    raw_text = path.read_text(encoding="utf-8")
    doc = json.loads(
        raw_text,
        parse_constant=_reject_json_constant,
        parse_float=_parse_finite_float,
    )
    if not isinstance(doc, dict):
        raise ValueError(f"{path.name}: glTF root must be a JSON object")
    return doc


def _is_nonneg_int(val) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def _is_finite_num(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _is_finite_num_list(val, expected_len: int) -> bool:
    return (
        isinstance(val, list)
        and len(val) == expected_len
        and all(_is_finite_num(x) for x in val)
    )


def decode_data_uri(uri: str) -> bytes:
    if not isinstance(uri, str) or not uri.startswith("data:") or ";base64," not in uri:
        raise ValueError("Expected embedded base64 data URI")
    try:
        return base64.b64decode(uri.split(";base64,", 1)[1], validate=True)
    except Exception as exc:
        raise ValueError(f"Invalid base64 data URI: {exc}") from exc


def trs_to_mat4(node: dict, node_idx: int) -> np.ndarray:
    if "matrix" in node:
        if not _is_finite_num_list(node["matrix"], 16):
            raise ValueError(f"Node {node_idx} has invalid/non-finite matrix")
        mat = np.array(node["matrix"], dtype=np.float64).reshape((4, 4), order="F")
        if not np.all(np.isfinite(mat)):
            raise ValueError(f"Node {node_idx} matrix contains non-finite values")
        return mat

    t_raw = node.get("translation", [0.0, 0.0, 0.0])
    q_raw = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s_raw = node.get("scale", [1.0, 1.0, 1.0])
    if not _is_finite_num_list(t_raw, 3):
        raise ValueError(f"Node {node_idx} has invalid/non-finite translation")
    if not _is_finite_num_list(q_raw, 4):
        raise ValueError(f"Node {node_idx} has invalid/non-finite rotation")
    if not _is_finite_num_list(s_raw, 3):
        raise ValueError(f"Node {node_idx} has invalid/non-finite scale")

    t = np.array(t_raw, dtype=np.float64)
    q = np.array(q_raw, dtype=np.float64)
    s = np.array(s_raw, dtype=np.float64)
    x, y, z, w = q
    rot = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), 0.0],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x), 0.0],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y), 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=np.float64)
    scale_m = np.diag([s[0], s[1], s[2], 1.0])
    trans_m = np.eye(4, dtype=np.float64)
    trans_m[:3, 3] = t
    mat = trans_m @ rot @ scale_m
    if not np.all(np.isfinite(mat)):
        raise ValueError(f"Node {node_idx} TRS transform produced non-finite matrix")
    return mat


def read_accessor(
    doc: dict,
    buffers: list,
    idx: int,
    *,
    allowed_comp_types=None,
    allowed_types=None,
    label: str = "accessor",
) -> np.ndarray:
    accessors = doc.get("accessors")
    buffer_views = doc.get("bufferViews")
    if not isinstance(accessors, list) or not _is_nonneg_int(idx) or idx >= len(accessors):
        raise ValueError(f"{label}: invalid accessor index {idx!r}")
    acc = accessors[idx]
    if not isinstance(acc, dict):
        raise ValueError(f"{label}: accessor {idx} is not an object")
    if "sparse" in acc:
        raise ValueError(f"{label}: sparse accessor {idx} is disallowed")

    comp_type = acc.get("componentType")
    acc_type = acc.get("type")
    if comp_type not in COMP_DTYPE:
        raise ValueError(f"{label}: unsupported componentType {comp_type!r}")
    if allowed_comp_types is not None and comp_type not in allowed_comp_types:
        raise ValueError(f"{label}: disallowed componentType {comp_type!r}")
    if acc_type not in TYPE_LEN:
        raise ValueError(f"{label}: unsupported accessor type {acc_type!r}")
    if allowed_types is not None and acc_type not in allowed_types:
        raise ValueError(f"{label}: disallowed accessor type {acc_type!r}")

    count = acc.get("count")
    if not _is_nonneg_int(count):
        raise ValueError(f"{label}: invalid accessor count {count!r}")

    bv_idx = acc.get("bufferView")
    if not isinstance(buffer_views, list) or not _is_nonneg_int(bv_idx) or bv_idx >= len(buffer_views):
        raise ValueError(f"{label}: accessor {idx} missing or invalid bufferView {bv_idx!r}")
    bv = buffer_views[bv_idx]
    if not isinstance(bv, dict):
        raise ValueError(f"{label}: bufferView {bv_idx} is not an object")

    buf_idx = bv.get("buffer")
    if not _is_nonneg_int(buf_idx) or buf_idx >= len(buffers):
        raise ValueError(f"{label}: bufferView {bv_idx} invalid buffer index {buf_idx!r}")
    buf = buffers[buf_idx]

    bv_offset = bv.get("byteOffset", 0)
    bv_length = bv.get("byteLength")
    acc_offset = acc.get("byteOffset", 0)
    if not _is_nonneg_int(bv_offset) or not _is_nonneg_int(bv_length) or not _is_nonneg_int(acc_offset):
        raise ValueError(f"{label}: invalid byteOffset/byteLength on accessor {idx}")
    if bv_offset + bv_length > len(buf):
        raise ValueError(
            f"{label}: bufferView {bv_idx} ({bv_offset}+{bv_length}) exceeds buffer size ({len(buf)})"
        )

    dtype = COMP_DTYPE[comp_type]
    ncomp = TYPE_LEN[acc_type]
    item_bytes = np.dtype(dtype).itemsize * ncomp
    stride = bv.get("byteStride")
    if stride is None:
        stride = item_bytes
    elif not _is_nonneg_int(stride) or stride < item_bytes:
        raise ValueError(f"{label}: invalid byteStride {stride!r} (min {item_bytes})")

    if count == 0:
        return np.zeros((0, ncomp), dtype=dtype) if ncomp > 1 else np.zeros((0,), dtype=dtype)

    end_in_view = acc_offset + (count - 1) * stride + item_bytes
    if end_in_view > bv_length:
        raise ValueError(
            f"{label}: accessor {idx} range ({end_in_view}) exceeds bufferView byteLength ({bv_length})"
        )
    offset = bv_offset + acc_offset
    if bv_offset + end_in_view > len(buf):
        raise ValueError(
            f"{label}: accessor {idx} range exceeds buffer size ({len(buf)})"
        )

    if stride == item_bytes:
        arr = np.frombuffer(buf, dtype=dtype, count=count * ncomp, offset=offset)
        return arr.reshape((count, ncomp)).copy() if ncomp > 1 else arr.copy()

    out = np.empty((count, ncomp), dtype=dtype)
    for i in range(count):
        row = np.frombuffer(buf, dtype=dtype, count=ncomp, offset=offset + i * stride)
        out[i] = row
    return out if ncomp > 1 else out.reshape((count,))


def _extract_material_signature(mat: dict, textures: list, image_hashes: list, mat_idx: int) -> dict:
    if not isinstance(mat, dict):
        raise ValueError(f"Material {mat_idx} is not an object")
    name = mat.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError(f"Material {mat_idx} missing valid name")

    pbr = mat.get("pbrMetallicRoughness")
    if not isinstance(pbr, dict):
        raise ValueError(f"Material '{name}' missing pbrMetallicRoughness")

    def resolve_tex_hash(tex_ref, slot_name):
        if not isinstance(tex_ref, dict):
            raise ValueError(f"Material '{name}' missing {slot_name}")
        t_idx = tex_ref.get("index")
        if not _is_nonneg_int(t_idx) or t_idx >= len(textures):
            raise ValueError(f"Material '{name}' {slot_name} has invalid texture index {t_idx!r}")
        tex_obj = textures[t_idx]
        if not isinstance(tex_obj, dict):
            raise ValueError(f"Material '{name}' texture {t_idx} is not an object")
        src = tex_obj.get("source")
        if not _is_nonneg_int(src) or src >= len(image_hashes):
            raise ValueError(f"Material '{name}' texture {t_idx} has invalid image source {src!r}")
        return image_hashes[src]

    albedo_sha = resolve_tex_hash(pbr.get("baseColorTexture"), "baseColorTexture")
    mr_sha = resolve_tex_hash(pbr.get("metallicRoughnessTexture"), "metallicRoughnessTexture")
    normal_sha = resolve_tex_hash(mat.get("normalTexture"), "normalTexture")

    bcf = pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])
    if not _is_finite_num_list(bcf, 4):
        raise ValueError(f"Material '{name}' has invalid baseColorFactor")
    mf = pbr.get("metallicFactor", 1.0)
    rf = pbr.get("roughnessFactor", 1.0)
    if not _is_finite_num(mf) or not _is_finite_num(rf):
        raise ValueError(f"Material '{name}' has invalid metallicFactor/roughnessFactor")

    ef = mat.get("emissiveFactor", [0.0, 0.0, 0.0])
    if not _is_finite_num_list(ef, 3):
        raise ValueError(f"Material '{name}' has invalid emissiveFactor")

    nrm_scale = mat.get("normalTexture", {}).get("scale", 1.0)
    if not _is_finite_num(nrm_scale):
        raise ValueError(f"Material '{name}' has invalid normalTexture.scale")

    double_sided = mat.get("doubleSided", False)
    if not isinstance(double_sided, bool):
        raise ValueError(f"Material '{name}' has non-boolean doubleSided")

    alpha_mode = mat.get("alphaMode", "OPAQUE")
    if not isinstance(alpha_mode, str):
        raise ValueError(f"Material '{name}' has invalid alphaMode")

    alpha_cutoff = mat.get("alphaCutoff", 0.5)
    if not _is_finite_num(alpha_cutoff):
        raise ValueError(f"Material '{name}' has invalid alphaCutoff")

    exts = mat.get("extensions", {})
    if not isinstance(exts, dict):
        raise ValueError(f"Material '{name}' extensions must be an object")

    return {
        "name": name,
        "textures": {
            "albedo": albedo_sha,
            "metallic_roughness": mr_sha,
            "normal": normal_sha,
        },
        "baseColorFactor": [float(x) for x in bcf],
        "metallicFactor": float(mf),
        "roughnessFactor": float(rf),
        "emissiveFactor": [float(x) for x in ef],
        "normalScale": float(nrm_scale),
        "doubleSided": double_sided,
        "alphaMode": alpha_mode,
        "alphaCutoff": float(alpha_cutoff),
        "extensions": exts,
    }


def extract_gltf_scene(gltf_path: Path, *, reject_disallowed_top_level: bool = True) -> dict:
    """Strictly parse a glTF file into validated geometry, per-node primitives, and material metadata."""
    doc = load_strict_json(gltf_path)

    if reject_disallowed_top_level:
        for field in ("cameras", "animations", "skins", "extras"):
            if field in doc:
                raise ValueError(f"glTF contains disallowed top-level field '{field}'")
        if isinstance(doc.get("extensions"), dict) and "KHR_lights_punctual" in doc["extensions"]:
            raise ValueError("glTF contains disallowed extension 'KHR_lights_punctual'")

    scenes = doc.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != 1:
        raise ValueError(f"glTF must contain exactly 1 scene (got {len(scenes) if isinstance(scenes, list) else type(scenes).__name__})")
    scene_idx = doc.get("scene", 0)
    if scene_idx != 0 or isinstance(scene_idx, bool):
        raise ValueError(f"glTF doc.scene must be absent or 0 (got {scene_idx!r})")
    scene0 = scenes[0]
    if not isinstance(scene0, dict) or not isinstance(scene0.get("nodes"), list):
        raise ValueError("glTF scenes[0].nodes must be a list")

    nodes = doc.get("nodes")
    if not isinstance(nodes, list) or len(nodes) == 0:
        raise ValueError("glTF must contain at least one node")
    if len(nodes) > MAX_NODES:
        raise ValueError(f"glTF node count {len(nodes)} exceeds cap {MAX_NODES}")

    raw_buffers = doc.get("buffers", [])
    if not isinstance(raw_buffers, list):
        raise ValueError("glTF buffers must be a list")
    buffers = []
    for i, b in enumerate(raw_buffers):
        if not isinstance(b, dict) or "uri" not in b:
            raise ValueError(f"Buffer {i} missing embedded URI")
        buffers.append(decode_data_uri(b["uri"]))

    raw_images = doc.get("images", [])
    if not isinstance(raw_images, list):
        raise ValueError("glTF images must be a list")
    image_hashes = []
    for i, im in enumerate(raw_images):
        if not isinstance(im, dict) or "uri" not in im:
            raise ValueError(f"Image {i} missing embedded URI")
        image_hashes.append(hashlib.sha256(decode_data_uri(im["uri"])).hexdigest())
    tex_hashes = set(image_hashes)

    # Globally reject sparse accessors
    accessors = doc.get("accessors", [])
    if not isinstance(accessors, list):
        raise ValueError("glTF accessors must be a list")
    for i, acc in enumerate(accessors):
        if isinstance(acc, dict) and "sparse" in acc:
            raise ValueError(f"Accessor {i} uses disallowed sparse storage")

    textures = doc.get("textures", [])
    if not isinstance(textures, list):
        raise ValueError("glTF textures must be a list")

    raw_materials = doc.get("materials", [])
    if not isinstance(raw_materials, list):
        raise ValueError("glTF materials must be a list")
    materials_by_name = {}
    material_names_by_idx = []
    for m_idx, mat in enumerate(raw_materials):
        sig = _extract_material_signature(mat, textures, image_hashes, m_idx)
        mname = sig["name"]
        if mname in materials_by_name:
            raise ValueError(f"Duplicate material name '{mname}'")
        materials_by_name[mname] = sig
        material_names_by_idx.append(mname)

    meshes = doc.get("meshes", [])
    if not isinstance(meshes, list):
        raise ValueError("glTF meshes must be a list")

    extensions_used = doc.get("extensionsUsed", [])
    extensions_required = doc.get("extensionsRequired", [])
    if not isinstance(extensions_used, list) or not all(isinstance(x, str) for x in extensions_used):
        raise ValueError("glTF extensionsUsed must be a list of strings")
    if not isinstance(extensions_required, list) or not all(isinstance(x, str) for x in extensions_required):
        raise ValueError("glTF extensionsRequired must be a list of strings")

    # Iterative scene walk with visited set (detects cycles, shared children, and unreachable nodes)
    all_verts = []
    all_tris = []
    nodes_by_name = {}
    v_offset = 0
    total_verts = 0
    total_tris = 0
    visited = set()

    roots = scene0["nodes"]
    stack = [(r, np.eye(4, dtype=np.float64)) for r in reversed(roots)]

    while stack:
        n_idx, parent_m = stack.pop()
        if not _is_nonneg_int(n_idx) or n_idx >= len(nodes):
            raise ValueError(f"Invalid node index {n_idx!r} in scene graph")
        if n_idx in visited:
            raise ValueError(f"Node {n_idx} visited more than once (cycle or shared child)")
        visited.add(n_idx)

        node = nodes[n_idx]
        if not isinstance(node, dict):
            raise ValueError(f"Node {n_idx} is not an object")
        node_name = node.get("name")
        if not isinstance(node_name, str) or not node_name:
            raise ValueError(f"Node {n_idx} missing valid name")
        if node_name in nodes_by_name:
            raise ValueError(f"Duplicate node name '{node_name}'")

        local_m = trs_to_mat4(node, n_idx)
        world_m = parent_m @ local_m
        if not np.all(np.isfinite(world_m)):
            raise ValueError(f"Node {n_idx} ('{node_name}') world transform is non-finite")

        node_prims = []
        if "mesh" in node:
            mesh_idx = node["mesh"]
            if not _is_nonneg_int(mesh_idx) or mesh_idx >= len(meshes) or not isinstance(meshes[mesh_idx], dict):
                raise ValueError(f"Node '{node_name}' references invalid mesh index {mesh_idx!r}")
            mesh = meshes[mesh_idx]
            prims = mesh.get("primitives", [])
            if not isinstance(prims, list):
                raise ValueError(f"Mesh {mesh_idx} primitives must be a list")

            # Normal matrix: inverse-transpose of upper-left 3x3
            m3 = world_m[:3, :3]
            try:
                norm_m = np.linalg.inv(m3).T
            except np.linalg.LinAlgError:
                norm_m = m3
            if not np.all(np.isfinite(norm_m)):
                raise ValueError(f"Node '{node_name}' normal matrix is non-finite")

            for p_idx, prim in enumerate(prims):
                if not isinstance(prim, dict):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} is not an object")
                mode = prim.get("mode", 4)
                if mode != 4 or isinstance(mode, bool):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} has disallowed mode {mode!r} (only 4/TRIANGLES allowed)")

                mat_idx = prim.get("material")
                if not _is_nonneg_int(mat_idx) or mat_idx >= len(material_names_by_idx):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} missing or invalid material index {mat_idx!r}")
                mat_name = material_names_by_idx[mat_idx]

                attrs = prim.get("attributes")
                if not isinstance(attrs, dict):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} missing attributes")
                for req_attr in ("POSITION", "NORMAL", "TEXCOORD_0"):
                    if req_attr not in attrs:
                        raise ValueError(f"Node '{node_name}' primitive {p_idx} missing attribute '{req_attr}'")

                pos_raw = read_accessor(
                    doc, buffers, attrs["POSITION"],
                    allowed_comp_types=(5126,), allowed_types=("VEC3",),
                    label=f"Node '{node_name}' POSITION",
                ).astype(np.float64)
                if not np.all(np.isfinite(pos_raw)):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} contains non-finite POSITION values")

                nverts = pos_raw.shape[0]
                if total_verts + nverts > MAX_VERTICES:
                    raise ValueError(f"Total vertex count exceeds cap {MAX_VERTICES}")

                norm_raw = read_accessor(
                    doc, buffers, attrs["NORMAL"],
                    allowed_comp_types=(5126,), allowed_types=("VEC3",),
                    label=f"Node '{node_name}' NORMAL",
                ).astype(np.float64)
                if norm_raw.shape[0] != nverts or not np.all(np.isfinite(norm_raw)):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} has invalid or non-finite NORMAL values")

                uv_raw = read_accessor(
                    doc, buffers, attrs["TEXCOORD_0"],
                    allowed_comp_types=(5121, 5123, 5126), allowed_types=("VEC2",),
                    label=f"Node '{node_name}' TEXCOORD_0",
                ).astype(np.float64)
                if uv_raw.shape[0] != nverts or not np.all(np.isfinite(uv_raw)):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} has invalid or non-finite TEXCOORD_0 values")

                if "indices" in prim:
                    idx_arr = read_accessor(
                        doc, buffers, prim["indices"],
                        allowed_comp_types=(5121, 5123, 5125), allowed_types=("SCALAR",),
                        label=f"Node '{node_name}' indices",
                    ).astype(np.int64)
                    if len(idx_arr) > 0 and (idx_arr.min() < 0 or idx_arr.max() >= nverts):
                        raise ValueError(f"Node '{node_name}' primitive {p_idx} has out-of-range vertex index")
                else:
                    idx_arr = np.arange(nverts, dtype=np.int64)

                ntris = len(idx_arr) // 3
                if total_tris + ntris > MAX_TRIANGLES:
                    raise ValueError(f"Total triangle count exceeds cap {MAX_TRIANGLES}")

                hom = np.hstack([pos_raw, np.ones((nverts, 1), dtype=np.float64)])
                wpos = (hom @ world_m.T)[:, :3]
                if not np.all(np.isfinite(wpos)):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} produced non-finite world positions")

                wnorm = norm_raw @ norm_m.T
                nlen = np.linalg.norm(wnorm, axis=1, keepdims=True)
                wnorm = np.where(nlen > 1e-12, wnorm / np.where(nlen > 1e-12, nlen, 1.0), 0.0)
                if not np.all(np.isfinite(wnorm)):
                    raise ValueError(f"Node '{node_name}' primitive {p_idx} produced non-finite world normals")

                tris = idx_arr[: ntris * 3].reshape((ntris, 3)) + v_offset
                all_verts.append(wpos)
                all_tris.append(tris)
                v_offset += nverts
                total_verts += nverts
                total_tris += ntris

                node_prims.append({
                    "material": mat_name,
                    "nverts": nverts,
                    "ntris": ntris,
                    "pos": wpos,
                    "norm": wnorm,
                    "uv": uv_raw,
                })

        nodes_by_name[node_name] = node_prims

        children = node.get("children", [])
        if not isinstance(children, list):
            raise ValueError(f"Node '{node_name}' children must be a list")
        for c_idx in reversed(children):
            stack.append((c_idx, world_m))

    if len(visited) != len(nodes):
        raise ValueError(f"{len(nodes) - len(visited)} unreachable/orphan node(s) outside scene 0")

    verts = np.vstack(all_verts) if all_verts else np.zeros((0, 3), dtype=np.float64)
    tris = np.vstack(all_tris) if all_tris else np.zeros((0, 3), dtype=np.int64)
    if len(verts) > 0 and not np.all(np.isfinite(verts)):
        raise ValueError("Extracted vertices contain non-finite values")

    return {
        "verts": verts,
        "tris": tris,
        "tex_hashes": tex_hashes,
        "nodes": nodes_by_name,
        "materials": materials_by_name,
        "extensions_used": set(extensions_used),
        "extensions_required": set(extensions_required),
    }


def extract_gltf_geometry(gltf_path: Path):
    """Return world-space (vertices_Nx3, triangles_Mx3, texture_sha256_set)."""
    scene = extract_gltf_scene(gltf_path)
    return scene["verts"], scene["tris"], scene["tex_hashes"]


def canonicalize_triangles(verts: np.ndarray, tris: np.ndarray):
    """Return a permutation-invariant canonical triangle soup (V_tri: Mx3x3) sorted by rounded centroid."""
    if len(tris) == 0:
        return np.zeros((0, 3, 3), dtype=np.float64)
    tri_pts = verts[tris]  # (M, 3, 3)
    centroids = np.round(tri_pts.mean(axis=1), 5)
    mins = np.round(tri_pts.min(axis=1), 5)
    maxs = np.round(tri_pts.max(axis=1), 5)
    order = np.lexsort((
        maxs[:, 2], maxs[:, 1], maxs[:, 0],
        mins[:, 2], mins[:, 1], mins[:, 0],
        centroids[:, 2], centroids[:, 1], centroids[:, 0],
    ))
    return tri_pts[order]


def sample_surface_from_soup(tri_pts: np.ndarray, n_samples: int = 4096, seed: int = 2026) -> np.ndarray:
    """Deterministically sample uniform area-weighted points on a canonicalized triangle soup."""
    if len(tri_pts) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    v0 = tri_pts[:, 0]
    v1 = tri_pts[:, 1]
    v2 = tri_pts[:, 2]
    areas = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    total_area = areas.sum()
    if total_area <= 0:
        return v0[:n_samples]
    probs = areas / total_area
    rng = np.random.default_rng(seed)
    chosen = rng.choice(len(tri_pts), size=n_samples, p=probs)
    r1 = np.sqrt(rng.random(n_samples))
    r2 = rng.random(n_samples)
    a = 1.0 - r1
    b = r1 * (1.0 - r2)
    c = r1 * r2
    return a[:, None] * v0[chosen] + b[:, None] * v1[chosen] + c[:, None] * v2[chosen]


def unique_vertices(verts: np.ndarray, decimals: int = 6) -> np.ndarray:
    """Deduplicate identical corner positions (split normals/UVs) for exact full-cloud vertex comparison."""
    if len(verts) == 0:
        return verts
    rounded = np.round(verts, decimals)
    _, uniq_idx = np.unique(rounded, axis=0, return_index=True)
    return verts[np.sort(uniq_idx)]


def directed_surface_dists(pts_a: np.ndarray, pts_b: np.ndarray, chunk: int = 512) -> np.ndarray:
    """Exact nearest Euclidean distance from each point in pts_a to pts_b (chunked NumPy)."""
    n = len(pts_a)
    if n == 0:
        return np.zeros((0,), dtype=np.float64)
    mins = np.empty(n, dtype=np.float64)
    b_sq = np.sum(pts_b * pts_b, axis=1)[None, :]
    for i in range(0, n, chunk):
        pa = pts_a[i: i + chunk]
        a_sq = np.sum(pa * pa, axis=1)[:, None]
        d2 = a_sq + b_sq - 2.0 * (pa @ pts_b.T)
        d2 = np.maximum(d2, 0.0)
        mins[i: i + chunk] = np.sqrt(np.min(d2, axis=1))
    return mins


def point_to_triangles_exact(pts: np.ndarray, tri_v0: np.ndarray, tri_v1: np.ndarray, tri_v2: np.ndarray) -> np.ndarray:
    """
    Vectorized exact point-to-triangle Euclidean distance (Ericson RTCD §5.1.5).
    pts: (N, 3), tri_v*: (N, K, 3) -> returns (N,) minimum distance over K triangles per point.
    """
    p = pts[:, None, :]  # (N, 1, 3)
    ab = tri_v1 - tri_v0
    ac = tri_v2 - tri_v0
    ap = p - tri_v0

    d1 = np.sum(ab * ap, axis=-1)
    d2 = np.sum(ac * ap, axis=-1)

    bp = p - tri_v1
    d3 = np.sum(ab * bp, axis=-1)
    d4 = np.sum(ac * bp, axis=-1)

    cp = p - tri_v2
    d5 = np.sum(ab * cp, axis=-1)
    d6 = np.sum(ac * cp, axis=-1)

    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4

    denom = va + vb + vc
    safe_denom = np.where(np.abs(denom) > 1e-18, denom, 1.0)
    v_face = vb / safe_denom
    w_face = vc / safe_denom
    closest = tri_v0 + ab * v_face[..., None] + ac * w_face[..., None]

    edge_bc = (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    w_bc = np.clip((d4 - d3) / np.where(np.abs((d4 - d3) + (d5 - d6)) > 1e-18, (d4 - d3) + (d5 - d6), 1.0), 0.0, 1.0)
    closest = np.where(edge_bc[..., None], tri_v1 + (tri_v2 - tri_v1) * w_bc[..., None], closest)

    edge_ac = (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    w_ac = np.clip(d2 / np.where(np.abs(d2 - d6) > 1e-18, d2 - d6, 1.0), 0.0, 1.0)
    closest = np.where(edge_ac[..., None], tri_v0 + ac * w_ac[..., None], closest)

    edge_ab = (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    v_ab = np.clip(d1 / np.where(np.abs(d1 - d3) > 1e-18, d1 - d3, 1.0), 0.0, 1.0)
    closest = np.where(edge_ab[..., None], tri_v0 + ab * v_ab[..., None], closest)

    vert_c = (d6 >= 0.0) & (d5 <= d6)
    closest = np.where(vert_c[..., None], tri_v2, closest)
    vert_b = (d3 >= 0.0) & (d4 <= d3)
    closest = np.where(vert_b[..., None], tri_v1, closest)
    vert_a = (d1 <= 0.0) & (d2 <= 0.0)
    closest = np.where(vert_a[..., None], tri_v0, closest)

    dists = np.linalg.norm(p - closest, axis=-1)
    return np.min(dists, axis=1)


def directed_point_to_mesh_dists(pts: np.ndarray, verts: np.ndarray, tris: np.ndarray, top_k: int = 32, chunk: int = 128) -> np.ndarray:
    """
    Exact point-to-triangle-mesh distance using AABB lower-bound candidate pruning.
    """
    if len(pts) == 0 or len(tris) == 0:
        return np.zeros((len(pts),), dtype=np.float64)
    tri_pts = verts[tris]  # (M, 3, 3)
    t_min = tri_pts.min(axis=1)  # (M, 3)
    t_max = tri_pts.max(axis=1)  # (M, 3)
    k_base = min(top_k, len(tris))
    out = np.empty(len(pts), dtype=np.float64)

    for i in range(0, len(pts), chunk):
        p = pts[i: i + chunk]
        dx = np.maximum(np.maximum(t_min[None, :, 0] - p[:, None, 0], p[:, None, 0] - t_max[None, :, 0]), 0.0)
        dy = np.maximum(np.maximum(t_min[None, :, 1] - p[:, None, 1], p[:, None, 1] - t_max[None, :, 1]), 0.0)
        dz = np.maximum(np.maximum(t_min[None, :, 2] - p[:, None, 2], p[:, None, 2] - t_max[None, :, 2]), 0.0)
        lb2 = dx * dx + dy * dy + dz * dz

        zero_counts = np.sum(lb2 <= 1e-9, axis=1)
        k_need = int(min(len(tris), max(k_base, int(zero_counts.max()) + 8)))
        cand_idx = np.argpartition(lb2, k_need - 1, axis=1)[:, :k_need]
        c_v0 = tri_pts[cand_idx, 0]
        c_v1 = tri_pts[cand_idx, 1]
        c_v2 = tri_pts[cand_idx, 2]
        out[i: i + chunk] = point_to_triangles_exact(p, c_v0, c_v1, c_v2)

    return out


def _directed_attr_delta(a_rows: np.ndarray, b_rows: np.ndarray, tol: float) -> float:
    """
    For each row of a_rows, the L-inf distance to its nearest row in b_rows; returns the largest.

    Rows are matched by value, never by array index or sort position, so the result does not change when
    Blender emits the same vertices in a different order (bmesh bevel order differs across platforms and
    hash seeds) or when floats differ by rounding noise. Candidates are found through a 1-D projection:
    two rows within `tol` in every component are within `tol * sum(|w|)` along any direction w, so only
    rows inside that window can match and each window is checked exactly.
    """
    dims = a_rows.shape[1]
    rng = np.random.default_rng(20261205)
    w = rng.uniform(0.5, 1.0, size=dims) * rng.choice([-1.0, 1.0], size=dims)
    window = tol * float(np.abs(w).sum()) * 1.0001 + 1e-12

    b_proj = b_rows @ w
    order = np.argsort(b_proj, kind="stable")
    b_sorted = b_rows[order]
    b_proj = b_proj[order]
    a_proj = a_rows @ w
    lo = np.searchsorted(b_proj, a_proj - window, side="left")
    hi = np.searchsorted(b_proj, a_proj + window, side="right")

    best = np.full(len(a_rows), np.inf, dtype=np.float64)
    # A row with an empty window has no possible match; report its distance to the nearest row by projection.
    empty = hi <= lo
    if np.any(empty):
        near = np.clip(np.searchsorted(b_proj, a_proj[empty]), 0, len(b_rows) - 1)
        best[empty] = np.max(np.abs(a_rows[empty] - b_sorted[near]), axis=1)
    width = int((hi - lo).max()) if len(a_rows) else 0
    if width > ATTR_MAX_WINDOW:
        # Thousands of near-identical vertices: not something a real part has, and unbounded work to check.
        return float("inf")
    for j in range(width):
        idx = lo + j
        live = idx < hi
        if not np.any(live):
            break
        d = np.max(np.abs(a_rows[live] - b_sorted[idx[live]]), axis=1)
        best[live] = np.minimum(best[live], d)
    return float(best.max())


def _compare_primitive_attrs(sp: dict, rp: dict, tol: float = ATTR_TOL) -> float:
    """
    Vertex-order-independent comparison of [pos | normal | uv] rows. Returns the largest distance from any
    vertex on either side to its nearest counterpart on the other (L-inf over all 8 components), so a
    vertex whose normal or UV was changed has no counterpart and is reported, while a pure reordering of
    the same vertices is 0.
    """
    s_rows = np.hstack([sp["pos"], sp["norm"], sp["uv"]]).astype(np.float64)
    r_rows = np.hstack([rp["pos"], rp["norm"], rp["uv"]]).astype(np.float64)
    if len(s_rows) == 0 and len(r_rows) == 0:
        return 0.0
    if len(s_rows) != len(r_rows):
        return float("inf")
    return max(_directed_attr_delta(s_rows, r_rows, tol), _directed_attr_delta(r_rows, s_rows, tol))


def _values_match(a, b, tol: float = MAT_SCALAR_TOL) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tol
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_values_match(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a.keys()) == set(b.keys()) and all(_values_match(a[k], b[k], tol) for k in a)
    return a == b


def compare_geometries(sub_gltf: Path, reb_gltf: Path, allowed_hashes: dict, tolerances: dict):
    try:
        sub = extract_gltf_scene(sub_gltf, reject_disallowed_top_level=True)
    except Exception as exc:
        return {
            "status": "REJECTED",
            "errors": [f"Submitted glTF validation failed: {exc}"],
            "tolerances": tolerances,
            "metrics": {},
        }

    try:
        reb = extract_gltf_scene(reb_gltf, reject_disallowed_top_level=True)
    except Exception as exc:
        return {
            "status": "REJECTED",
            "errors": [f"Rebuilt glTF validation failed: {exc}"],
            "tolerances": tolerances,
            "metrics": {},
        }

    v_sub, t_sub, h_sub = sub["verts"], sub["tris"], sub["tex_hashes"]
    v_reb, t_reb, h_reb = reb["verts"], reb["tris"], reb["tex_hashes"]

    vert_diff = abs(len(v_sub) - len(v_reb))
    tri_diff = abs(len(t_sub) - len(t_reb))

    bb_sub_min = v_sub.min(axis=0) if len(v_sub) else np.zeros(3)
    bb_sub_max = v_sub.max(axis=0) if len(v_sub) else np.zeros(3)
    bb_reb_min = v_reb.min(axis=0) if len(v_reb) else np.zeros(3)
    bb_reb_max = v_reb.max(axis=0) if len(v_reb) else np.zeros(3)
    bbox_delta = float(max(np.max(np.abs(bb_sub_min - bb_reb_min)), np.max(np.abs(bb_sub_max - bb_reb_max))))

    errors = []
    if len(v_sub) == 0 or len(t_sub) == 0:
        errors.append("Submitted glTF contains no triangles/vertices")
    if len(v_reb) == 0 or len(t_reb) == 0:
        errors.append("Rebuilt glTF contains no triangles/vertices")

    if len(v_sub) > 0 and len(t_sub) > 0 and len(v_reb) > 0 and len(t_reb) > 0:
        soup_sub = canonicalize_triangles(v_sub, t_sub)
        soup_reb = canonicalize_triangles(v_reb, t_reb)
        pts_sub = sample_surface_from_soup(soup_sub, n_samples=2048, seed=2026)
        pts_reb = sample_surface_from_soup(soup_reb, n_samples=2048, seed=9001)

        d_s2r_surf = directed_point_to_mesh_dists(pts_sub, v_reb, t_reb)
        d_r2s_surf = directed_point_to_mesh_dists(pts_reb, v_sub, t_sub)
        surf_chamfer = float(0.5 * (d_s2r_surf.mean() + d_r2s_surf.mean()))
        surf_hausdorff = float(max(d_s2r_surf.max(), d_r2s_surf.max()))

        uv_sub = unique_vertices(v_sub)
        uv_reb = unique_vertices(v_reb)
        vd_s2r = directed_surface_dists(uv_sub, uv_reb)
        vd_r2s = directed_surface_dists(uv_reb, uv_sub)
        vertex_chamfer = float(0.5 * (vd_s2r.mean() + vd_r2s.mean()))
        vertex_hausdorff = float(max(vd_s2r.max(), vd_r2s.max()))
    else:
        surf_chamfer = surf_hausdorff = vertex_chamfer = vertex_hausdorff = float("inf")

    chamfer_m = max(surf_chamfer, vertex_chamfer)
    hausdorff_m = max(surf_hausdorff, vertex_hausdorff)

    if vert_diff > tolerances["vertex_count_diff"]:
        errors.append(f"Vertex count mismatch: submitted={len(v_sub)} rebuilt={len(v_reb)} (diff={vert_diff})")
    if tri_diff > tolerances["triangle_count_diff"]:
        errors.append(f"Triangle count mismatch: submitted={len(t_sub)} rebuilt={len(t_reb)} (diff={tri_diff})")
    if not math.isfinite(bbox_delta) or bbox_delta > tolerances["bbox_max_delta_m"]:
        errors.append(f"Bounding box delta {bbox_delta:.6f}m exceeds tolerance {tolerances['bbox_max_delta_m']}m")
    if not math.isfinite(chamfer_m) or chamfer_m > tolerances["chamfer_m"]:
        errors.append(f"Bidirectional Chamfer distance {chamfer_m:.6f}m exceeds tolerance {tolerances['chamfer_m']}m")
    if not math.isfinite(hausdorff_m) or hausdorff_m > tolerances["hausdorff_m"]:
        errors.append(f"Bidirectional Hausdorff distance {hausdorff_m:.6f}m exceeds tolerance {tolerances['hausdorff_m']}m")

    # Texture SHA-256 set check
    unknown_sub = sorted(h_sub - set(allowed_hashes.keys()))
    if unknown_sub:
        errors.append(f"Submitted glTF contains {len(unknown_sub)} texture hash(es) not in kit/materials/manifest.json")
    if h_sub != h_reb:
        errors.append(f"Embedded texture SHA-256 set mismatch (submitted={len(h_sub)}, rebuilt={len(h_reb)})")

    # extensionsUsed / extensionsRequired comparison
    if sub["extensions_used"] != reb["extensions_used"]:
        errors.append(
            f"extensionsUsed mismatch: submitted={sorted(sub['extensions_used'])} rebuilt={sorted(reb['extensions_used'])}"
        )
    if sub["extensions_required"] != reb["extensions_required"]:
        errors.append(
            f"extensionsRequired mismatch: submitted={sorted(sub['extensions_required'])} rebuilt={sorted(reb['extensions_required'])}"
        )

    # Per-node comparison (names, primitive counts, material names, normals & UVs)
    sub_node_names = set(sub["nodes"].keys())
    reb_node_names = set(reb["nodes"].keys())
    max_attr_delta = 0.0
    if sub_node_names != reb_node_names:
        missing = sorted(reb_node_names - sub_node_names)
        extra = sorted(sub_node_names - reb_node_names)
        errors.append(f"Node name set mismatch: missing={missing} extra={extra}")
    else:
        for nname in sorted(sub_node_names):
            s_prims = sorted(sub["nodes"][nname], key=lambda p: (p["material"], p["nverts"], p["ntris"]))
            r_prims = sorted(reb["nodes"][nname], key=lambda p: (p["material"], p["nverts"], p["ntris"]))
            if len(s_prims) != len(r_prims):
                errors.append(f"Node '{nname}' primitive count mismatch: submitted={len(s_prims)} rebuilt={len(r_prims)}")
                continue
            for p_idx, (sp, rp) in enumerate(zip(s_prims, r_prims)):
                if sp["material"] != rp["material"]:
                    errors.append(
                        f"Node '{nname}' primitive {p_idx} material mismatch: submitted='{sp['material']}' rebuilt='{rp['material']}'"
                    )
                    continue
                if sp["nverts"] != rp["nverts"] or sp["ntris"] != rp["ntris"]:
                    errors.append(
                        f"Node '{nname}' primitive {p_idx} size mismatch: "
                        f"submitted=({sp['nverts']}v,{sp['ntris']}t) rebuilt=({rp['nverts']}v,{rp['ntris']}t)"
                    )
                    continue
                delta = _compare_primitive_attrs(sp, rp, tol=ATTR_TOL)
                if math.isfinite(delta):
                    max_attr_delta = max(max_attr_delta, delta)
                if not math.isfinite(delta) or delta > ATTR_TOL:
                    errors.append(
                        f"Node '{nname}' primitive {p_idx} (material '{sp['material']}') "
                        f"POSITION/NORMAL/TEXCOORD_0 delta {delta:.6f} exceeds tolerance {ATTR_TOL}"
                    )

    # Per-material comparison (slot SHA-256s, factors, doubleSided, alphaMode, extensions)
    sub_mat_names = set(sub["materials"].keys())
    reb_mat_names = set(reb["materials"].keys())
    if sub_mat_names != reb_mat_names:
        errors.append(
            f"Material name set mismatch: missing={sorted(reb_mat_names - sub_mat_names)} extra={sorted(sub_mat_names - reb_mat_names)}"
        )
    else:
        for mname in sorted(sub_mat_names):
            sm = sub["materials"][mname]
            rm = reb["materials"][mname]
            for slot_name in ("albedo", "metallic_roughness", "normal"):
                if sm["textures"][slot_name] != rm["textures"][slot_name]:
                    errors.append(f"Material '{mname}' {slot_name} texture SHA-256 mismatch")
            for prop in ("baseColorFactor", "metallicFactor", "roughnessFactor", "emissiveFactor", "normalScale"):
                if not _values_match(sm[prop], rm[prop], tol=MAT_SCALAR_TOL):
                    errors.append(f"Material '{mname}' {prop} mismatch: submitted={sm[prop]} rebuilt={rm[prop]}")
            if sm["doubleSided"] != rm["doubleSided"]:
                errors.append(f"Material '{mname}' doubleSided mismatch: submitted={sm['doubleSided']} rebuilt={rm['doubleSided']}")
            if sm["alphaMode"] != rm["alphaMode"]:
                errors.append(f"Material '{mname}' alphaMode mismatch: submitted={sm['alphaMode']} rebuilt={rm['alphaMode']}")
            if sm["alphaMode"] == "MASK" and not _values_match(sm["alphaCutoff"], rm["alphaCutoff"], tol=MAT_SCALAR_TOL):
                errors.append(f"Material '{mname}' alphaCutoff mismatch: submitted={sm['alphaCutoff']} rebuilt={rm['alphaCutoff']}")
            if not _values_match(sm["extensions"], rm["extensions"], tol=MAT_SCALAR_TOL):
                errors.append(f"Material '{mname}' extensions mismatch: submitted={sm['extensions']} rebuilt={rm['extensions']}")

    return {
        "status": "ACCEPTED" if not errors else "REJECTED",
        "errors": errors,
        "tolerances": tolerances,
        "metrics": {
            "submitted_vertices": int(len(v_sub)),
            "rebuilt_vertices": int(len(v_reb)),
            "vertex_count_diff": int(vert_diff),
            "submitted_triangles": int(len(t_sub)),
            "rebuilt_triangles": int(len(t_reb)),
            "triangle_count_diff": int(tri_diff),
            "bbox_max_delta_m": round(bbox_delta, 8) if math.isfinite(bbox_delta) else None,
            "chamfer_m": round(chamfer_m, 8) if math.isfinite(chamfer_m) else None,
            "hausdorff_m": round(hausdorff_m, 8) if math.isfinite(hausdorff_m) else None,
            "vertex_chamfer_m": round(vertex_chamfer, 8) if math.isfinite(vertex_chamfer) else None,
            "vertex_hausdorff_m": round(vertex_hausdorff, 8) if math.isfinite(vertex_hausdorff) else None,
            "mc_surface_chamfer_m": round(surf_chamfer, 6) if math.isfinite(surf_chamfer) else None,
            "mc_surface_hausdorff_m": round(surf_hausdorff, 6) if math.isfinite(surf_hausdorff) else None,
            "max_attr_delta": round(max_attr_delta, 8),
            "texture_hashes_match": h_sub == h_reb and not unknown_sub,
            "texture_count": len(h_sub),
            "submitted_bbox_min": [round(float(x), 5) for x in bb_sub_min],
            "submitted_bbox_max": [round(float(x), 5) for x in bb_sub_max],
        },
    }


def _emit_and_exit(verdict: dict, json_mode: bool):
    if json_mode:
        print(json.dumps(verdict, indent=2))
    else:
        slot = verdict.get("slot", "unknown")
        m = verdict.get("metrics") or {}
        if verdict["status"] == "ACCEPTED":
            print(
                f"ACCEPTED {slot} | verts={m['submitted_vertices']} (diff={m['vertex_count_diff']}) "
                f"tris={m['submitted_triangles']} (diff={m['triangle_count_diff']}) "
                f"bbox_delta={m['bbox_max_delta_m']:.6f}m chamfer={m['chamfer_m']:.6f}m "
                f"hausdorff={m['hausdorff_m']:.6f}m attr_delta={m['max_attr_delta']:.6f} "
                f"textures={m['texture_count']}/ok"
            )
        else:
            print(f"REJECTED {slot}")
            for e in verdict.get("errors", []):
                print(f"  - {e}")
    sys.exit(0 if verdict["status"] == "ACCEPTED" else 1)


def _find_blender() -> tuple[str, str]:
    env_bin = os.environ.get("BLENDER_BIN")
    if env_bin and Path(env_bin).is_file():
        resolved = Path(env_bin).resolve()
        return str(resolved), str(resolved.parent)
    found = shutil.which("blender")
    if found:
        resolved = Path(found).resolve()
        return str(resolved), str(resolved.parent)
    homebrew = Path("/opt/homebrew/bin/blender")
    if homebrew.is_file():
        return str(homebrew), str(homebrew.parent)
    return "blender", "/opt/homebrew/bin"


def main():
    parser = argparse.ArgumentParser(description="Rebuild-and-compare deterministic checker for kit-rooftop")
    parser.add_argument("part_dir", help="Path to part bundle directory (e.g. parts/r001)")
    parser.add_argument("--submitted", help="Optional override path to submitted part.gltf (for tampering tests)")
    parser.add_argument("--rebuilt", help="Path to an already-rebuilt glTF (skips Blender launch; for Tier 3 outer comparator)")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    slot_id = "unknown"
    try:
        part_dir = Path(args.part_dir).resolve()
        slot_id = part_dir.name
        build_py = part_dir / "build.py"
        sub_gltf = Path(args.submitted).resolve() if args.submitted else (part_dir / "part.gltf")

        if not sub_gltf.is_file():
            _emit_and_exit({
                "status": "REJECTED",
                "slot": slot_id,
                "errors": [f"Submitted glTF not found: {sub_gltf}"],
                "metrics": {},
            }, args.json)

        tolerances = dict(DEFAULT_TOLERANCES)
        if PROJECT_JSON.is_file():
            pj = json.loads(PROJECT_JSON.read_text(encoding="utf-8"))
            tolerances.update(pj.get("rebuild_worker", {}).get("tolerances", {}))

        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

        if args.rebuilt:
            reb_gltf = Path(args.rebuilt).resolve()
            if not reb_gltf.is_file():
                _emit_and_exit({
                    "status": "REJECTED",
                    "slot": slot_id,
                    "errors": [f"Rebuilt glTF not found: {reb_gltf}"],
                    "metrics": {},
                }, args.json)
            verdict = compare_geometries(sub_gltf, reb_gltf, manifest["allowed_sha256"], tolerances)
            verdict["slot"] = slot_id
            verdict["submitted_path"] = str(sub_gltf)
            _emit_and_exit(verdict, args.json)

        # Default mode (Tier 2 isolated container or trusted seed parts only):
        # Step 1: Static AST lint BEFORE launching Blender
        try:
            ast_proc = subprocess.run(
                [sys.executable, str(AST_CHECK), str(build_py)],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            _emit_and_exit({
                "status": "REJECTED",
                "slot": slot_id,
                "errors": ["AST lint subprocess timed out after 10s"],
                "metrics": {},
            }, args.json)

        if ast_proc.returncode != 0:
            try:
                ast_data = json.loads(ast_proc.stdout) if ast_proc.stdout.strip() else {"errors": [ast_proc.stderr]}
            except json.JSONDecodeError:
                ast_data = {"errors": [ast_proc.stdout.strip() or ast_proc.stderr.strip() or "AST check failed"]}
            _emit_and_exit({
                "status": "REJECTED",
                "slot": slot_id,
                "errors": [f"AST policy rejection: {e}" for e in ast_data.get("errors", [])],
                "metrics": {},
            }, args.json)

        # Step 2: Run build.py in clean headless Blender and export to fresh temp glTF
        tmp_dir = Path(tempfile.mkdtemp(prefix=f"rebuild_{slot_id}_"))
        try:
            reb_gltf = tmp_dir / "rebuilt.gltf"
            blender_bin, blender_dir = _find_blender()
            path_parts = [p for p in (blender_dir, "/usr/bin", "/bin") if p]
            clean_env = {
                "PATH": ":".join(dict.fromkeys(path_parts)),
                "HOME": str(tmp_dir),
                "TMPDIR": str(tmp_dir),
            }
            cmd = [
                blender_bin,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--offline-mode",
                "--python-exit-code",
                "1",
                "--python",
                str(BUILD_PART),
                "--",
                str(part_dir),
                "--out",
                str(reb_gltf),
            ]
            try:
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=180,
                    cwd=str(tmp_dir),
                    env=clean_env,
                )
            except subprocess.TimeoutExpired:
                _emit_and_exit({
                    "status": "REJECTED",
                    "slot": slot_id,
                    "errors": ["Headless Blender rebuild timed out after 180s"],
                    "metrics": {},
                }, args.json)

            if res.returncode != 0 or not reb_gltf.is_file():
                _emit_and_exit({
                    "status": "REJECTED",
                    "slot": slot_id,
                    "errors": [f"Headless Blender rebuild failed (rc={res.returncode}): {res.stderr[-500:]}"],
                    "metrics": {},
                }, args.json)

            # Step 3: Full geometric, attribute, material & texture hash comparison
            verdict = compare_geometries(sub_gltf, reb_gltf, manifest["allowed_sha256"], tolerances)
            verdict["slot"] = slot_id
            verdict["submitted_path"] = str(sub_gltf)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        _emit_and_exit(verdict, args.json)
    except SystemExit:
        raise
    except Exception as exc:
        _emit_and_exit({
            "status": "REJECTED",
            "slot": slot_id,
            "errors": [f"Unexpected comparator error: {exc}"],
            "metrics": {},
        }, args.json)


if __name__ == "__main__":
    main()
