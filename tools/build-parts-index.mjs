#!/usr/bin/env node
// Builds parts/index.json from desk/items/*.json and any completed bundles under parts/r*/.
import { createHash } from 'node:crypto';
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const ITEMS_DIR = join(ROOT, 'desk', 'items');
const PARTS_DIR = join(ROOT, 'parts');

function sha256File(p) {
  return createHash('sha256').update(readFileSync(p)).digest('hex');
}

const itemFiles = readdirSync(ITEMS_DIR)
  .filter((f) => /^r\d{3}\.json$/.test(f))
  .sort();

const slots = [];
let builtCount = 0;

for (const fname of itemFiles) {
  const item = JSON.parse(readFileSync(join(ITEMS_DIR, fname), 'utf8'));
  const id = item.item_id;
  const partDir = join(PARTS_DIR, id);
  const partJsonPath = join(partDir, 'part.json');
  const partGltfPath = join(partDir, 'part.gltf');
  const buildPyPath = join(partDir, 'build.py');

  const isBuilt = existsSync(partJsonPath) && existsSync(partGltfPath) && existsSync(buildPyPath);
  const entry = {
    id,
    title: item.title,
    tier: item.spec.tier,
    status: isBuilt ? 'built' : 'open',
    bounds_m: item.spec.bounds_m,
    ...(item.spec.scene_anchor ? { scene_anchor: item.spec.scene_anchor } : {}),
  };

  if (isBuilt) {
    builtCount++;
    const meta = JSON.parse(readFileSync(partJsonPath, 'utf8'));
    entry.handle = meta.handle;
    entry.licence = meta.licence;
    entry.attested_original = meta.attested_original;
    entry.files = {
      build_py: {
        path: `parts/${id}/build.py`,
        bytes: statSync(buildPyPath).size,
        sha256: sha256File(buildPyPath),
      },
      part_gltf: {
        path: `parts/${id}/part.gltf`,
        bytes: statSync(partGltfPath).size,
        sha256: sha256File(partGltfPath),
      },
      part_json: {
        path: `parts/${id}/part.json`,
        bytes: statSync(partJsonPath).size,
        sha256: sha256File(partJsonPath),
      },
    };
  }

  slots.push(entry);
}

const index = {
  kit: 'kit-rooftop',
  version: 2,
  licence: 'CC0-1.0',
  material_manifest: 'kit/materials/manifest.json',
  total_slots: slots.length,
  built_slots: builtCount,
  slots,
};

writeFileSync(join(PARTS_DIR, 'index.json'), JSON.stringify(index, null, 2) + '\n');
console.log(`Wrote parts/index.json (${builtCount}/${slots.length} built)`);
