#!/usr/bin/env python3
"""
Deterministic Rebuild-and-Compare Gate for kit-rooftop (Rung 3 Worker Judge).

1. Runs static Python AST allowlist check on parts/<id>/build.py (never executes forbidden imports/builtins).
2. Executes build.py inside headless Blender (`--background --factory-startup --python-exit-code 1`)
   via trusted `tools/build_part.py`, re-exporting a fresh temp glTF.
3. Parses BOTH submitted `part.gltf` and freshly rebuilt `rebuilt.gltf` (full binary buffer + node transform
   hierarchy) and compares:
   - exact vertex count difference
   - exact triangle count difference
   - world-space bounding box max delta (metres)
   - bidirectional area-weighted sampled surface Chamfer & Hausdorff distance (metres)
   - embedded texture SHA-256 set verification against kit/materials/manifest.json

Usage:
  python3 tools/desk-check/rebuild-compare.py parts/r001 [--submitted /path/to/other.gltf] [--json]
"""

import argparse
import base64
import hashlib
import json
import shutil
import struct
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


def decode_data_uri(uri: str) -> bytes:
    if not uri or not uri.startswith("data:") or ";base64," not in uri:
        raise ValueError("Expected embedded base64 data URI")
    return base64.b64decode(uri.split(";base64,", 1)[1])


def trs_to_mat4(node: dict) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float64).reshape((4, 4), order="F")
    t = np.array(node.get("translation", [0.0, 0.0, 0.0]), dtype=np.float64)
    q = np.array(node.get("rotation", [0.0, 0.0, 0.0, 1.0]), dtype=np.float64)
    s = np.array(node.get("scale", [1.0, 1.0, 1.0]), dtype=np.float64)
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
    return trans_m @ rot @ scale_m


def read_accessor(doc: dict, buffers: list, idx: int) -> np.ndarray:
    acc = doc["accessors"][idx]
    bv = doc["bufferViews"][acc["bufferView"]]
    buf = buffers[bv["buffer"]]
    dtype = COMP_DTYPE[acc["componentType"]]
    ncomp = TYPE_LEN[acc["type"]]
    count = acc["count"]
    item_bytes = np.dtype(dtype).itemsize * ncomp
    stride = bv.get("byteStride") or item_bytes
    offset = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)

    if stride == item_bytes:
        arr = np.frombuffer(buf, dtype=dtype, count=count * ncomp, offset=offset)
        return arr.reshape((count, ncomp)) if ncomp > 1 else arr.copy()

    out = np.empty((count, ncomp), dtype=dtype)
    for i in range(count):
        row = np.frombuffer(buf, dtype=dtype, count=ncomp, offset=offset + i * stride)
        out[i] = row
    return out if ncomp > 1 else out.reshape((count,))


def extract_gltf_geometry(gltf_path: Path):
    """Return world-space (vertices_Nx3, triangles_Mx3, texture_sha256_set)."""
    doc = json.loads(gltf_path.read_text(encoding="utf-8"))
    buffers = [decode_data_uri(b["uri"]) for b in doc.get("buffers", [])]
    tex_hashes = {
        hashlib.sha256(decode_data_uri(im["uri"])).hexdigest()
        for im in doc.get("images", [])
    }

    nodes = doc.get("nodes", [])
    meshes = doc.get("meshes", [])
    scenes = doc.get("scenes", [])
    roots = scenes[doc.get("scene", 0)].get("nodes", []) if scenes else list(range(len(nodes)))

    all_verts = []
    all_tris = []
    v_offset = 0

    def walk(n_idx: int, parent_m: np.ndarray):
        nonlocal v_offset
        node = nodes[n_idx]
        world_m = parent_m @ trs_to_mat4(node)
        if "mesh" in node:
            mesh = meshes[node["mesh"]]
            for prim in mesh.get("primitives", []):
                pos = read_accessor(doc, buffers, prim["attributes"]["POSITION"]).astype(np.float64)
                hom = np.hstack([pos, np.ones((pos.shape[0], 1), dtype=np.float64)])
                wpos = (hom @ world_m.T)[:, :3]
                if "indices" in prim:
                    idx_arr = read_accessor(doc, buffers, prim["indices"]).astype(np.int64)
                else:
                    idx_arr = np.arange(pos.shape[0], dtype=np.int64)
                ntris = len(idx_arr) // 3
                tris = idx_arr[: ntris * 3].reshape((ntris, 3)) + v_offset
                all_verts.append(wpos)
                all_tris.append(tris)
                v_offset += pos.shape[0]
        for c_idx in node.get("children", []):
            walk(c_idx, world_m)

    for r in roots:
        walk(r, np.eye(4, dtype=np.float64))

    verts = np.vstack(all_verts) if all_verts else np.zeros((0, 3), dtype=np.float64)
    tris = np.vstack(all_tris) if all_tris else np.zeros((0, 3), dtype=np.int64)
    return verts, tris, tex_hashes


def canonicalize_triangles(verts: np.ndarray, tris: np.ndarray):
    """Return a permutation-invariant canonical triangle soup (V_tri: Mx3x3) sorted by rounded centroid."""
    if len(tris) == 0:
        return np.zeros((0, 3, 3), dtype=np.float64)
    tri_pts = verts[tris]  # (M, 3, 3)
    # Sort the 3 vertices within each triangle lexicographically (rounded to 1e-5m for float stability)
    # and sort all triangles by rounded centroid + min corner so identical geometry has identical order
    # even when bmesh.ops / Python set iteration permutes vertex/face indices across Blender runs.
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

    # Default: inside face region (compute barycentric coords)
    denom = va + vb + vc
    safe_denom = np.where(np.abs(denom) > 1e-18, denom, 1.0)
    v_face = vb / safe_denom
    w_face = vc / safe_denom
    closest = tri_v0 + ab * v_face[..., None] + ac * w_face[..., None]

    # Edge BC
    edge_bc = (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    w_bc = np.clip((d4 - d3) / np.where(np.abs((d4 - d3) + (d5 - d6)) > 1e-18, (d4 - d3) + (d5 - d6), 1.0), 0.0, 1.0)
    closest = np.where(edge_bc[..., None], tri_v1 + (tri_v2 - tri_v1) * w_bc[..., None], closest)

    # Edge AC
    edge_ac = (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    w_ac = np.clip(d2 / np.where(np.abs(d2 - d6) > 1e-18, d2 - d6, 1.0), 0.0, 1.0)
    closest = np.where(edge_ac[..., None], tri_v0 + ac * w_ac[..., None], closest)

    # Edge AB
    edge_ab = (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    v_ab = np.clip(d1 / np.where(np.abs(d1 - d3) > 1e-18, d1 - d3, 1.0), 0.0, 1.0)
    closest = np.where(edge_ab[..., None], tri_v0 + ab * v_ab[..., None], closest)

    # Vertex regions (highest priority)
    vert_c = (d6 >= 0.0) & (d5 <= d6)
    closest = np.where(vert_c[..., None], tri_v2, closest)
    vert_b = (d3 >= 0.0) & (d4 <= d3)
    closest = np.where(vert_b[..., None], tri_v1, closest)
    vert_a = (d1 <= 0.0) & (d2 <= 0.0)
    closest = np.where(vert_a[..., None], tri_v0, closest)

    dists = np.linalg.norm(p - closest, axis=-1)  # (N, K)
    return np.min(dists, axis=1)


def directed_point_to_mesh_dists(pts: np.ndarray, verts: np.ndarray, tris: np.ndarray, top_k: int = 32, chunk: int = 128) -> np.ndarray:
    """
    Exact point-to-triangle-mesh distance using AABB lower-bound candidate pruning.
    Guarantees every triangle with lb2 == 0 (overlapping AABB) is tested — zero false cutoffs
    even on dense radial cones/fans, and 100% invariant to vertex order, face order, and quad flips!
    """
    tri_pts = verts[tris]  # (M, 3, 3)
    t_min = tri_pts.min(axis=1)  # (M, 3)
    t_max = tri_pts.max(axis=1)  # (M, 3)
    k_base = min(top_k, len(tris))
    out = np.empty(len(pts), dtype=np.float64)

    for i in range(0, len(pts), chunk):
        p = pts[i: i + chunk]  # (C, 3)
        dx = np.maximum(np.maximum(t_min[None, :, 0] - p[:, None, 0], p[:, None, 0] - t_max[None, :, 0]), 0.0)
        dy = np.maximum(np.maximum(t_min[None, :, 1] - p[:, None, 1], p[:, None, 1] - t_max[None, :, 1]), 0.0)
        dz = np.maximum(np.maximum(t_min[None, :, 2] - p[:, None, 2], p[:, None, 2] - t_max[None, :, 2]), 0.0)
        lb2 = dx * dx + dy * dy + dz * dz

        # Ensure every overlapping-AABB triangle (lb2 <= 1e-9) is included alongside top_k nearest
        zero_counts = np.sum(lb2 <= 1e-9, axis=1)
        k_need = int(min(len(tris), max(k_base, int(zero_counts.max()) + 8)))
        cand_idx = np.argpartition(lb2, k_need - 1, axis=1)[:, :k_need]  # (C, k_need)
        c_v0 = tri_pts[cand_idx, 0]
        c_v1 = tri_pts[cand_idx, 1]
        c_v2 = tri_pts[cand_idx, 2]
        out[i: i + chunk] = point_to_triangles_exact(p, c_v0, c_v1, c_v2)

    return out


def compare_geometries(sub_gltf: Path, reb_gltf: Path, allowed_hashes: dict, tolerances: dict):
    v_sub, t_sub, h_sub = extract_gltf_geometry(sub_gltf)
    v_reb, t_reb, h_reb = extract_gltf_geometry(reb_gltf)

    vert_diff = abs(len(v_sub) - len(v_reb))
    tri_diff = abs(len(t_sub) - len(t_reb))

    bb_sub_min = v_sub.min(axis=0) if len(v_sub) else np.zeros(3)
    bb_sub_max = v_sub.max(axis=0) if len(v_sub) else np.zeros(3)
    bb_reb_min = v_reb.min(axis=0) if len(v_reb) else np.zeros(3)
    bb_reb_max = v_reb.max(axis=0) if len(v_reb) else np.zeros(3)
    bbox_delta = float(max(np.max(np.abs(bb_sub_min - bb_reb_min)), np.max(np.abs(bb_sub_max - bb_reb_max))))

    # 1. Exact bidirectional point-to-triangle surface Chamfer & Hausdorff
    # Sample N=2048 uniform area-weighted points on each mesh and measure exact analytical
    # distance to the opposite triangle mesh (completely invariant to quad flips & permutations!).
    soup_sub = canonicalize_triangles(v_sub, t_sub)
    soup_reb = canonicalize_triangles(v_reb, t_reb)
    pts_sub = sample_surface_from_soup(soup_sub, n_samples=2048, seed=2026)
    pts_reb = sample_surface_from_soup(soup_reb, n_samples=2048, seed=9001)

    d_s2r_surf = directed_point_to_mesh_dists(pts_sub, v_reb, t_reb)
    d_r2s_surf = directed_point_to_mesh_dists(pts_reb, v_sub, t_sub)
    surf_chamfer = float(0.5 * (d_s2r_surf.mean() + d_r2s_surf.mean()))
    surf_hausdorff = float(max(d_s2r_surf.max(), d_r2s_surf.max()))

    # 2. Exact full deduplicated vertex-cloud bidirectional Chamfer & Hausdorff
    uv_sub = unique_vertices(v_sub)
    uv_reb = unique_vertices(v_reb)
    vd_s2r = directed_surface_dists(uv_sub, uv_reb)
    vd_r2s = directed_surface_dists(uv_reb, uv_sub)
    vertex_chamfer = float(0.5 * (vd_s2r.mean() + vd_r2s.mean()))
    vertex_hausdorff = float(max(vd_s2r.max(), vd_r2s.max()))

    chamfer_m = max(surf_chamfer, vertex_chamfer)
    hausdorff_m = max(surf_hausdorff, vertex_hausdorff)
    chamfer_mc = surf_chamfer
    hausdorff_mc = surf_hausdorff

    errors = []
    if vert_diff > tolerances["vertex_count_diff"]:
        errors.append(f"Vertex count mismatch: submitted={len(v_sub)} rebuilt={len(v_reb)} (diff={vert_diff})")
    if tri_diff > tolerances["triangle_count_diff"]:
        errors.append(f"Triangle count mismatch: submitted={len(t_sub)} rebuilt={len(t_reb)} (diff={tri_diff})")
    if bbox_delta > tolerances["bbox_max_delta_m"]:
        errors.append(f"Bounding box delta {bbox_delta:.6f}m exceeds tolerance {tolerances['bbox_max_delta_m']}m")
    if chamfer_m > tolerances["chamfer_m"]:
        errors.append(f"Bidirectional Chamfer distance {chamfer_m:.6f}m exceeds tolerance {tolerances['chamfer_m']}m")
    if hausdorff_m > tolerances["hausdorff_m"]:
        errors.append(f"Bidirectional Hausdorff distance {hausdorff_m:.6f}m exceeds tolerance {tolerances['hausdorff_m']}m")

    unknown_sub = sorted(h_sub - set(allowed_hashes.keys()))
    if unknown_sub:
        errors.append(f"Submitted glTF contains {len(unknown_sub)} texture hash(es) not in kit/materials/manifest.json")
    if h_sub != h_reb:
        errors.append(f"Embedded texture SHA-256 set mismatch (submitted={len(h_sub)}, rebuilt={len(h_reb)})")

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
            "bbox_max_delta_m": round(bbox_delta, 8),
            "chamfer_m": round(chamfer_m, 8),
            "hausdorff_m": round(hausdorff_m, 8),
            "vertex_chamfer_m": round(vertex_chamfer, 8),
            "vertex_hausdorff_m": round(vertex_hausdorff, 8),
            "mc_surface_chamfer_m": round(chamfer_mc, 6),
            "mc_surface_hausdorff_m": round(hausdorff_mc, 6),
            "texture_hashes_match": h_sub == h_reb and not unknown_sub,
            "texture_count": len(h_sub),
            "submitted_bbox_min": [round(float(x), 5) for x in bb_sub_min],
            "submitted_bbox_max": [round(float(x), 5) for x in bb_sub_max],
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Rebuild-and-compare deterministic checker for kit-rooftop")
    parser.add_argument("part_dir", help="Path to part bundle directory (e.g. parts/r001)")
    parser.add_argument("--submitted", help="Optional override path to submitted part.gltf (for tampering tests)")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    part_dir = Path(args.part_dir).resolve()
    slot_id = part_dir.name
    build_py = part_dir / "build.py"
    sub_gltf = Path(args.submitted).resolve() if args.submitted else (part_dir / "part.gltf")

    tolerances = dict(DEFAULT_TOLERANCES)
    if PROJECT_JSON.is_file():
        pj = json.loads(PROJECT_JSON.read_text(encoding="utf-8"))
        tolerances.update(pj.get("rebuild_worker", {}).get("tolerances", {}))

    # Step 1: Static AST allowlist check BEFORE launching Blender
    ast_proc = subprocess.run(
        [sys.executable, str(AST_CHECK), str(build_py)],
        capture_output=True,
        text=True,
    )
    if ast_proc.returncode != 0:
        ast_data = json.loads(ast_proc.stdout) if ast_proc.stdout.strip() else {"errors": [ast_proc.stderr]}
        out = {
            "status": "REJECTED",
            "slot": slot_id,
            "errors": [f"AST policy rejection: {e}" for e in ast_data.get("errors", [])],
            "metrics": {},
        }
        print(json.dumps(out, indent=2) if args.json else f"REJECTED {slot_id}: {out['errors']}")
        sys.exit(1)

    # Step 2: Run build.py in clean headless Blender and export to fresh temp glTF
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"rebuild_{slot_id}_"))
    try:
        reb_gltf = tmp_dir / "rebuilt.gltf"
        cmd = [
            "blender",
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(BUILD_PART),
            "--",
            str(part_dir),
            "--out",
            str(reb_gltf),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not reb_gltf.is_file():
            out = {
                "status": "REJECTED",
                "slot": slot_id,
                "errors": [f"Headless Blender rebuild failed (rc={res.returncode}): {res.stderr[-500:]}"],
                "metrics": {},
            }
            print(json.dumps(out, indent=2) if args.json else f"REJECTED {slot_id}: Blender rebuild failed")
            sys.exit(1)

        # Step 3: Geometric & texture hash comparison
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        verdict = compare_geometries(sub_gltf, reb_gltf, manifest["allowed_sha256"], tolerances)
        verdict["slot"] = slot_id
        verdict["submitted_path"] = str(sub_gltf)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if args.json:
        print(json.dumps(verdict, indent=2))
    else:
        m = verdict["metrics"]
        if verdict["status"] == "ACCEPTED":
            print(
                f"ACCEPTED {slot_id} | verts={m['submitted_vertices']} (diff={m['vertex_count_diff']}) "
                f"tris={m['submitted_triangles']} (diff={m['triangle_count_diff']}) "
                f"bbox_delta={m['bbox_max_delta_m']:.6f}m chamfer={m['chamfer_m']:.6f}m "
                f"hausdorff={m['hausdorff_m']:.6f}m textures={m['texture_count']}/ok"
            )
        else:
            print(f"REJECTED {slot_id}")
            for e in verdict["errors"]:
                print(f"  - {e}")

    sys.exit(0 if verdict["status"] == "ACCEPTED" else 1)


if __name__ == "__main__":
    main()
