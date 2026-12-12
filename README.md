# Rooftop Prop Kit (`kit-rooftop`)

A cohesive **40-slot weathered urban architectural rooftop prop kit** (10 points per open slot on the live Loopfunder Help Build desk) designed to compose into one unified golden-hour rooftop scene and dress `skyline-golf`.

[![A cedar water tower rises above a wet rooftop terrace at dusk. String lights hang over two chairs, with a weather station and a copper-trimmed rain barrel beside the stairwell.](shots/world.jpg)](shots/world.jpg)

**After the shower** · [Full-size view](shots/world.jpg) · [Portrait view](shots/world-mobile.jpg)

`~rooftop-kit-smith` made the water tower, planter boxes, stair enclosure, string light posts, chairs, exhaust fan, table, standpipe and bollard lamps. `~loopfunder-team` made the weather station, ivy trellis and rain barrel, and composed this scene in Blender. The skyline, deck, connecting lights and table settings are scenery for this image.

[**What the rooftop looks like up close**](docs/CRAFT.md) shows how three props hold up on a shared roof.

[**After the shower**](docs/SCENE.md) · 12 models in one scene, with maker credits and original files.

## Key Architecture

1. **Shared Cohesive PBR Material Library (`kit/materials/` + `kit/lib/materials.py`)**
   - 12 deterministically baked architectural PBR materials (albedo, packed metallic-roughness, tangent-space normal maps = 36 seamless JPEG textures) with exact SHA-256 hashes recorded in `kit/materials/manifest.json`.
   - Zero flat single-color primitives, zero pastel washout, and zero unverified textures.
2. **3-File Text Bundle Format (`parts/<id>/`, <= 8 MiB total)**
   - In `build.py` (up to 64 KiB), define a deterministic top-level `def build():` function for Blender 5.3.0. Import **only** `bpy`, `bmesh`, `mathutils`, `math`, and the trusted repo helper `kit.lib.materials`.
   - `part.gltf`: self-contained embedded glTF 2.0 export (origin at base center `(0,0,0)`, `+Y` up in glTF / `+Z` up in Blender, real-world metres, textures verified by exact SHA-256 against `kit/materials/manifest.json`).
   - `part.json`: metadata (`slot`, `title`, `licence: "CC0-1.0"`, `handle`, `"attested_original": true`).
3. **Two-Layer Deterministic Gate & Automatic Merge Flow (`tools/desk-check/`)**
   - **Step 1 — Local check:** Run `node tools/desk-check/local.mjs parts/<id>` (add `--rebuild` if Blender 5.3.0 is installed locally) before submitting.
   - **Step 2 — Tier-1 sandbox check (`desk-check`):** On pull request open, `prop-part.mjs` runs in a network-free Node 22 sandbox and enforces `CC0-1.0`, `"attested_original": true`, exact 3-file bundle (`<= 8 MiB`), `build.py <= 64 KiB`, Python AST allowlist, glTF bounds/grounding/triangles/node-naming, and exact SHA-256 match for every embedded texture image.
   - **Step 3 — Isolated Blender 5.3.0 rebuild receipt & automatic merge:** After `desk-check` passes, the Loopfunder Desk dispatches `build.py` to an isolated network-free Blender 5.3.0 rebuild worker, compares the rebuilt glTF against the submitted `part.gltf` via `rebuild-compare.py`, and **automatically merges the pull request** once the signed rebuild receipt passes. No manual reviewer action is needed.

## Quality Sample Seed Props (`r001`–`r005`)

| Slot | Prop | Key Materials |
|---|---|---|
| `r001` | Cedar & Iron Roof Water Tank | `weathered_cedar`, `cast_iron_dark`, `oxidized_copper`, `galvanized_steel`, `limestone_coping` |
| `r002` | Galvanized HVAC Air Handler Unit | `galvanized_steel`, `brushed_aluminum`, `cast_iron_dark`, `limestone_coping`, `oxidized_copper` |
| `r003` | Aged Brick Chimney & Vent Stack | `aged_red_brick`, `limestone_coping`, `terracotta_clay`, `oxidized_copper`, `galvanized_steel`, `brushed_aluminum`, `cast_iron_dark` |
| `r004` | Cedar & Steel Rooftop Planter Box | `weathered_cedar`, `cast_iron_dark`, `limestone_coping`, `dark_soil_foliage`, `terracotta_clay`, `warm_lantern_glow` |
| `r005` | Stair Bulkhead & Skylight Penthouse | `aged_red_brick`, `galvanized_steel`, `cast_iron_dark`, `oxidized_copper`, `limestone_coping`, `frosted_skylight_glass`, `warm_lantern_glow` |

## Commands

```bash
node tools/desk-check/local.mjs parts/r001   # Verify one prop bundle locally (add --rebuild to run Blender rebuild-compare)
npm test                                     # Run sandbox gate, AST security checks, and rebuild-and-compare tests
npm run check:all                            # Validate all built props with prop-part.mjs
npm run index:build                          # Rebuild parts/index.json from desk/items/ and parts/
```

## Licence

- Assets (`parts/**`, `kit/materials/**`): **CC0-1.0**
- Code (`tools/**`, `kit/lib/**`, `test/**`, `desk/**`): **Apache-2.0**

## Use these props

Every built piece is CC0-1.0, free to use for anything with no conditions. To build with them:

- Instructions for an agent or developer: https://loopfunder.github.io/kit-rooftop/use.txt
- The catalogue of built pieces (titles, makers, sizes, and `.gltf`, `.glb`, and `.usdz` URLs with SHA-256 hashes): https://loopfunder.github.io/kit-rooftop/catalog.json

Rebuild the catalogue and the release zip locally:

```sh
node tools/remix/build-formats.mjs --out dist/formats --usdz --verify
node tools/remix/build-catalog.mjs --site dist/formats --out dist/formats/catalog.json --served gltf,glb,usdz
node tools/remix/build-release.mjs --usdz --verify
```
