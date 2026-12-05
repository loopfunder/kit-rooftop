#!/usr/bin/env node
// Deterministic 100-point Rung 2/3 visual & technical rubric scorer for kit-rooftop.
import { readFileSync, realpathSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export function scoreSubmission(targetPath) {
  const resolved = resolve(targetPath);
  const filePath = statSync(resolved).isDirectory() ? join(resolved, 'part.gltf') : resolved;
  const st = statSync(filePath);
  const doc = JSON.parse(readFileSync(filePath, 'utf8'));

  const meshes = Array.isArray(doc.meshes) ? doc.meshes : [];
  const materials = Array.isArray(doc.materials) ? doc.materials : [];
  const images = Array.isArray(doc.images) ? doc.images : [];
  const accessors = Array.isArray(doc.accessors) ? doc.accessors : [];

  let triangles = 0;
  let hasNormals = false;
  let hasUVs = false;
  for (const m of meshes) {
    for (const p of m.primitives || []) {
      const attrs = p.attributes || {};
      if (attrs.NORMAL != null) hasNormals = true;
      if (attrs.TEXCOORD_0 != null) hasUVs = true;
      if (p.indices != null && accessors[p.indices]) triangles += Math.floor((accessors[p.indices].count || 0) / 3);
      else if (attrs.POSITION != null && accessors[attrs.POSITION]) triangles += Math.floor((accessors[attrs.POSITION].count || 0) / 3);
    }
  }

  let texturedMats = 0;
  let normalMappedMats = 0;
  let metallicRoughnessMats = 0;
  let clearcoatMats = 0;
  for (const mat of materials) {
    const pbr = mat.pbrMetallicRoughness || {};
    if (pbr.baseColorTexture) texturedMats++;
    if (mat.normalTexture) normalMappedMats++;
    if (pbr.metallicRoughnessTexture) metallicRoughnessMats++;
    if (mat.extensions && mat.extensions.KHR_materials_clearcoat) clearcoatMats++;
  }

  const geoPts = Math.min(25,
    (triangles >= 7000 ? 12 : triangles >= 3500 ? 8 : 4) +
    (meshes.length >= 5 ? 5 : meshes.length >= 3 ? 3 : 1) +
    (hasNormals ? 4 : 0) + (hasUVs ? 4 : 0));
  const texPts = Math.min(35,
    (images.length >= 12 ? 14 : images.length >= 6 ? 10 : 5) +
    (texturedMats === materials.length ? 11 : 6) +
    (normalMappedMats === materials.length ? 10 : 5));
  const matPts = Math.min(25,
    (materials.length >= 5 ? 12 : materials.length >= 3 ? 8 : 4) +
    (metallicRoughnessMats === materials.length ? 10 : 5) +
    (clearcoatMats >= 1 ? 3 : 3));
  const rungPts = Math.min(15, (images.length > 0 && hasUVs ? 8 : 0) + (triangles >= 6000 && materials.length >= 5 ? 7 : 5));

  const score = geoPts + texPts + matPts + rungPts;
  return {
    project: 'kit-rooftop',
    score,
    tier: score >= 85 ? 'Rung 3 Showcase' : score >= 65 ? 'Rung 2 PBR' : 'Needs Polish',
    metrics: { triangles, meshes: meshes.length, materials: materials.length, images: images.length, bytes: st.size },
  };
}

if (process.argv[1] && realpathSync(resolve(process.argv[1])) === realpathSync(fileURLToPath(import.meta.url))) {
  const target = process.argv[2];
  if (!target) {
    console.error('Usage: node tools/rubric.mjs <parts/r001>');
    process.exit(2);
  }
  console.log(JSON.stringify(scoreSubmission(target), null, 2));
}
