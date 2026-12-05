#!/usr/bin/env python3
"""
Blender builder & embedded glTF 2.0 exporter for kit-rooftop.

SECURITY NOTE: This process executes contributor `build.py` (`mod.build()`).
Once `mod.build()` runs, this entire Blender process is UNTRUSTED — its memory,
scene state, and exported output cannot be trusted on their own. The output glTF
MUST be re-validated outside this process by the trusted comparator
(`tools/desk-check/rebuild-compare.py --rebuilt <path>`).

Usage:
  blender --background --factory-startup --disable-autoexec --offline-mode \
    --python-exit-code 1 --python tools/build_part.py -- parts/r001 [--out /path/to/out.gltf]
"""

import base64
import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path

import bpy

sys.dont_write_bytecode = True


def parse_cli_args():
    argv = sys.argv
    if "--" not in argv:
        raise SystemExit("Usage: blender -b --factory-startup -P tools/build_part.py -- <part_dir> [--out <path>]")
    args = argv[argv.index("--") + 1:]
    if not args:
        raise SystemExit("Missing <part_dir> argument")
    part_dir = Path(args[0]).resolve()
    out_path = part_dir / "part.gltf"
    if "--out" in args:
        idx = args.index("--out")
        out_path = Path(args[idx + 1]).resolve()
    return part_dir, out_path


def _resolve_contained(base_dir: Path, rel_uri: str, kind: str) -> Path:
    if not rel_uri or rel_uri.startswith("/") or "\\" in rel_uri:
        raise ValueError(f"Disallowed {kind} URI: {rel_uri!r}")
    resolved = (base_dir / rel_uri).resolve()
    if not resolved.is_relative_to(base_dir):
        raise ValueError(f"{kind.capitalize()} URI escapes export directory: {rel_uri!r}")
    return resolved


def _decode_data_uri(uri: str) -> bytes:
    if not uri.startswith("data:") or ";base64," not in uri:
        raise ValueError("Expected base64 data URI")
    return base64.b64decode(uri.split(";base64,", 1)[1], validate=True)


def inline_gltf(sep_gltf_path: Path, out_gltf_path: Path, allowed_sha256: dict):
    """Inline GLTF_SEPARATE .bin and .jpg files into a single self-contained embedded glTF 2.0 JSON."""
    base_dir = sep_gltf_path.parent.resolve()
    doc = json.loads(sep_gltf_path.read_text(encoding="utf-8"))

    for buf in doc.get("buffers", []):
        uri = buf.get("uri", "")
        if uri and not uri.startswith("data:"):
            buf_file = _resolve_contained(base_dir, uri, "buffer")
            raw = buf_file.read_bytes()
            buf["uri"] = "data:application/octet-stream;base64," + base64.b64encode(raw).decode("ascii")

    for img in doc.get("images", []):
        uri = img.get("uri", "")
        if not uri:
            raise RuntimeError("Exported image is missing a URI (bufferView images are disallowed)")
        if uri.startswith("data:"):
            raw = _decode_data_uri(uri)
            sha = hashlib.sha256(raw).hexdigest()
            if sha not in allowed_sha256:
                raise RuntimeError(
                    f"Embedded data: texture has SHA-256 {sha} which is NOT in kit/materials/manifest.json!"
                )
        else:
            img_file = _resolve_contained(base_dir, uri, "image")
            raw = img_file.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            if sha not in allowed_sha256:
                raise RuntimeError(
                    f"Exported texture '{uri}' has SHA-256 {sha} which is NOT in kit/materials/manifest.json!"
                )
            mime = img.get("mimeType") or "image/jpeg"
            img["mimeType"] = mime
            img["uri"] = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")

    # Deterministic JSON formatting (no volatile whitespace)
    out_gltf_path.parent.mkdir(parents=True, exist_ok=True)
    out_gltf_path.write_text(json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")


def main():
    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    manifest_path = repo_root / "kit" / "materials" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    allowed_sha256 = manifest["allowed_sha256"]

    part_dir, out_path = parse_cli_args()
    build_py = part_dir / "build.py"
    if not build_py.is_file():
        raise FileNotFoundError(f"Missing build.py at {build_py}")

    # Clean factory-empty scene
    bpy.ops.wm.read_factory_settings(use_empty=True)

    # Load and execute contributor build.py (process is untrusted after this point)
    spec = importlib.util.spec_from_file_location("prop_build", str(build_py))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "build") or not callable(mod.build):
        raise RuntimeError(f"{build_py} must define a callable build() function")
    mod.build()

    # Export to temp dir as GLTF_SEPARATE (preserving exact JPEG bytes), then inline into embedded glTF
    tmp_dir = Path(tempfile.mkdtemp(prefix="kit_rooftop_export_"))
    try:
        sep_gltf = tmp_dir / "part.gltf"
        bpy.ops.export_scene.gltf(
            filepath=str(sep_gltf),
            export_format="GLTF_SEPARATE",
            export_image_format="AUTO",
            export_yup=True,
            export_apply=True,
            export_texcoords=True,
            export_normals=True,
            export_materials="EXPORT",
            export_cameras=False,
            export_lights=False,
        )
        inline_gltf(sep_gltf, out_path, allowed_sha256)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    size_kb = out_path.stat().st_size / 1024.0
    print(f"Built {part_dir.name} -> {out_path} ({size_kb:.1f} KiB)")


if __name__ == "__main__":
    main()
