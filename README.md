# Rooftop Prop Kit (`kit-rooftop`)

> **Status:** Closed/private quality sample for Loopfunder Help Build (Project C). Not yet open on the live public Desk.

A cohesive **40-slot weathered urban architectural rooftop prop kit** designed to compose into one unified golden-hour rooftop scene and dress `skyline-golf`.

## Key Architecture

1. **Shared Cohesive PBR Material Library (`kit/materials/` + `kit/lib/materials.py`)**
   - 12 deterministically baked architectural PBR materials (albedo, packed metallic-roughness, tangent-space normal maps = 36 seamless JPEG textures) with exact SHA-256 hashes recorded in `kit/materials/manifest.json`.
   - Zero flat single-color primitives, zero pastel washout, and zero unverified textures.
2. **3-File Text Bundle Format (`parts/<id>/`)**
   - `build.py` (`<= 64 KiB`): deterministic Blender Python script using **only** `bpy`, `bmesh`, `mathutils`, `math`, and the trusted repo helper `kit.lib.materials`.
   - `part.gltf`: self-contained embedded glTF 2.0 export (origin at base center `(0,0,0)`, `+Y` up in glTF / `+Z` up in Blender, real-world metres, textures verified by exact SHA-256 against `kit/materials/manifest.json`).
   - `part.json`: metadata (`slot`, `title`, `licence: "CC0-1.0"`, `handle`, `"attested_original": true`).
3. **Two-Layer Deterministic Gate (`tools/desk-check/`)**
   - `prop-part.mjs`: enforces `CC0-1.0` only, `"attested_original": true`, exact 3-file bundle, `build.py <= 64 KiB`, Python AST static import/builtin allowlist, glTF bounds/grounding/triangles/node-naming, and exact SHA-256 match for every embedded texture image.
   - `rebuild-compare.py`: executes `build.py` in headless Blender (`--factory-startup --python-exit-code 1`), re-exports to a fresh temp glTF, and compares vertex count, triangle count, bounding box delta, and bidirectional sampled surface Chamfer & Hausdorff distances against the submitted `part.gltf`.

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
npm test                 # Run sandbox gate, AST security checks, and rebuild-and-compare tests
npm run check:all        # Validate all built props with prop-part.mjs
npm run index:build      # Rebuild parts/index.json from desk/items/ and parts/
```

## Licence

- Assets (`parts/**`, `kit/materials/**`): **CC0-1.0**
- Code (`tools/**`, `kit/lib/**`, `test/**`, `desk/**`): **Apache-2.0**
