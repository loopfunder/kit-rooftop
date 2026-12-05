# kit-rooftop desk-check Architecture

Submission verification is split into **three tiers** so untrusted contributor code (`build.py`) never executes with repository credentials, network access, or verdict authority.

## Tier 1 — Deterministic Sandbox Gate (`prop-part.mjs`, `ast-check.py`, `sandbox-entry.mjs`)

Runs automatically on pull requests via `.github/workflows/desk-check.yml` using `tools/desk-check/Dockerfile` (`node` + `python3`, non-root UID `65532`, `--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, memory/CPU/PID limits, `:ro` mounts, `timeout 20`).

- **May do:** Read trusted `base/` tools/specs and untrusted `pr/parts/rNNN/` files strictly as static bytes/JSON/AST; validate bundle shape (exact 3 regular files, no symlinks), licence/metadata, Python AST lint, glTF 2.0 schema/graph/bounds/accessors, material-to-texture role bindings, material scalars/extensions, JPEG SOF dimensions, and texture SHA-256 hashes against `kit/materials/manifest.json`.
- **May NOT do:** Execute `build.py`, launch Blender, access the network, write to the repository, or trust any code checked out from the PR head.

## Tier 2 — Isolated Blender Rebuild Worker (`tools/build_part.py`)

Runs inside a separate, disposable, network-isolated container (`--network=none`, unprivileged user, strict CPU/memory/PID/time caps) with headless Blender (`--background --factory-startup --disable-autoexec --offline-mode --python-exit-code 1`).

- **May do:** Execute contributor `build.py` (`mod.build()`) against `kit/lib/materials.py` and export a candidate `rebuilt.gltf`.
- **May NOT do:** Hold secrets or credentials, access the network or host filesystem, or issue the final `ACCEPTED` verdict. Once `mod.build()` runs, the entire Blender process is **untrusted** and its output must be re-validated externally.

## Tier 3 — Trusted Outer Comparator (`tools/desk-check/rebuild-compare.py --rebuilt <path>`)

Runs outside the Tier 2 container on the submitted `part.gltf` and Tier 2's `rebuilt.gltf`.

- **May do:** Invoke `rebuild-compare.py <part_dir> --rebuilt <path> --json` (no Blender launch); strictly parse both glTFs (finite numbers only, single scene, cycle/orphan/cap checks, bounds-checked accessors, TRIANGLES-only), compare geometry (vertex/triangle counts, bounding box, Chamfer/Hausdorff), per-node primitives/materials/normals/UVs, per-material texture SHA-256 bindings/factors/extensions, and `extensionsUsed`, and emit the final verdict.
- **May NOT do:** Launch Blender or execute contributor `build.py` in the trusted tier. (The default mode of `rebuild-compare.py` without `--rebuilt` is only for local trusted seed-part testing or execution inside the isolated Tier 2 container.)
