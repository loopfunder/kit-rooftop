#!/usr/bin/env node
// Deterministic Sandbox Gate for kit-rooftop (3-file bundle: build.py + part.gltf + part.json).
// Enforces CC0-1.0 licence, attested_original, bundle size & file count, Python AST allowlist,
// glTF 2.0 geometry/bounds/grounding/node-naming, and exact SHA-256 verification of every
// embedded texture image against kit/materials/manifest.json.

import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync, realpathSync, statSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const ROOT = resolve(__dirname, '..', '..');

export const ALLOWED_LICENCES = Object.freeze(['CC0-1.0']);
export const REQUIRED_BUNDLE_FILES = Object.freeze(['build.py', 'part.gltf', 'part.json']);
export const MAX_BUNDLE_FILES = 3;
export const MAX_BUILD_PY_BYTES = 65536;
export const ALLOWED_EXTENSIONS = new Set([
  'KHR_texture_transform',
  'KHR_materials_emissive_strength',
  'KHR_materials_clearcoat',
]);

const COMPONENT_SIZE = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const TYPE_COUNT = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT2: 4, MAT3: 9, MAT4: 16 };
const FORBIDDEN_NODE_NAMES = new Set(['Cube', 'Sphere', 'Cylinder', 'Plane', 'Cone', 'Mesh', 'Object']);

function loadMaterialManifest() {
  const p = join(ROOT, 'kit', 'materials', 'manifest.json');
  return JSON.parse(readFileSync(p, 'utf8'));
}

function loadSlotSpec(slotId) {
  const p = join(ROOT, 'desk', 'items', `${slotId}.json`);
  if (!existsSync(p)) return null;
  return JSON.parse(readFileSync(p, 'utf8'));
}

function decodeDataUri(uri) {
  const m = /^data:([^;,]+);base64,(.+)$/s.exec(uri || '');
  if (!m) return null;
  return { mime: m[1], bytes: Buffer.from(m[2], 'base64') };
}

function mat4Identity() {
  return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
}

function mat4Mul(a, b) {
  // Column-major 4x4 multiplication (glTF convention)
  const out = new Array(16).fill(0);
  for (let c = 0; c < 4; c++) {
    for (let r = 0; r < 4; r++) {
      let s = 0;
      for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k];
      out[c * 4 + r] = s;
    }
  }
  return out;
}

function mat4FromTRS(t = [0, 0, 0], r = [0, 0, 0, 1], s = [1, 1, 1]) {
  const [x, y, z, w] = r;
  const x2 = x + x, y2 = y + y, z2 = z + z;
  const xx = x * x2, xy = x * y2, xz = x * z2;
  const yy = y * y2, yz = y * z2, zz = z * z2;
  const wx = w * x2, wy = w * y2, wz = w * z2;
  const [sx, sy, sz] = s;
  return [
    (1 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0,
    (xy - wz) * sy, (1 - (xx + zz)) * sy, (yz + wx) * sy, 0,
    (xz + wy) * sz, (yz - wx) * sz, (1 - (xx + yy)) * sz, 0,
    t[0], t[1], t[2], 1,
  ];
}

function nodeLocalMatrix(node) {
  if (Array.isArray(node.matrix) && node.matrix.length === 16) return node.matrix;
  return mat4FromTRS(node.translation, node.rotation, node.scale);
}

function transformPoint(m, x, y, z) {
  return [
    m[0] * x + m[4] * y + m[8] * z + m[12],
    m[1] * x + m[5] * y + m[9] * z + m[13],
    m[2] * x + m[6] * y + m[10] * z + m[14],
  ];
}

function readPositions(doc, buffers, accessorIdx) {
  const acc = doc.accessors[accessorIdx];
  const bv = doc.bufferViews[acc.bufferView];
  const buf = buffers[bv.buffer];
  const stride = bv.byteStride || (COMPONENT_SIZE[acc.componentType] * TYPE_COUNT[acc.type]);
  const base = (bv.byteOffset || 0) + (acc.byteOffset || 0);
  const pts = new Float64Array(acc.count * 3);
  for (let i = 0; i < acc.count; i++) {
    const off = base + i * stride;
    pts[i * 3 + 0] = buf.readFloatLE(off);
    pts[i * 3 + 1] = buf.readFloatLE(off + 4);
    pts[i * 3 + 2] = buf.readFloatLE(off + 8);
  }
  return pts;
}

function runAstCheck(buildPyPath) {
  const astScript = join(__dirname, 'ast-check.py');
  try {
    const out = execFileSync('python3', [astScript, buildPyPath], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
    return JSON.parse(out);
  } catch (err) {
    if (err.stdout) {
      try {
        return JSON.parse(err.stdout);
      } catch {
        // fall through
      }
    }
    return { ok: false, errors: [`AST checker failed: ${err.message}`] };
  }
}

export function checkPropBundle(partDirInput, options = {}) {
  const partDir = resolve(partDirInput);
  const slotId = options.slot || basename(partDir);
  const errors = [];
  const warnings = [];
  const manifest = loadMaterialManifest();
  const allowedHashes = manifest.allowed_sha256 || {};
  const slotDoc = loadSlotSpec(slotId);

  if (!slotDoc) {
    errors.push(`Unknown slot '${slotId}': missing desk/items/${slotId}.json`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }

  const limits = slotDoc.spec.limits;
  const boundsSpec = slotDoc.spec.bounds_m;

  // 1. Exact 3-file bundle check
  if (!existsSync(partDir) || !statSync(partDir).isDirectory()) {
    errors.push(`Part directory missing: ${partDir}`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }

  const entries = readdirSync(partDir).filter((f) => f !== '.DS_Store').sort();
  if (entries.length > MAX_BUNDLE_FILES) {
    errors.push(`Bundle has ${entries.length} files (max_bundle_files = ${MAX_BUNDLE_FILES}): ${entries.join(', ')}`);
  }
  for (const reqFile of REQUIRED_BUNDLE_FILES) {
    if (!entries.includes(reqFile)) {
      errors.push(`Missing required bundle file '${reqFile}'`);
    }
  }
  for (const f of entries) {
    if (!REQUIRED_BUNDLE_FILES.includes(f)) {
      errors.push(`Unexpected extra file in bundle: '${f}'`);
    }
    const st = statSync(join(partDir, f));
    if (!st.isFile()) {
      errors.push(`Bundle entry '${f}' must be a regular file`);
    }
  }

  if (errors.length > 0) {
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: { files: entries } };
  }

  const buildPyPath = join(partDir, 'build.py');
  const partGltfPath = join(partDir, 'part.gltf');
  const partJsonPath = join(partDir, 'part.json');

  const buildPyBytes = statSync(buildPyPath).size;
  const gltfBytes = statSync(partGltfPath).size;
  const jsonBytes = statSync(partJsonPath).size;
  const totalBytes = buildPyBytes + gltfBytes + jsonBytes;

  if (buildPyBytes > (limits.max_build_py_bytes || MAX_BUILD_PY_BYTES)) {
    errors.push(`build.py is ${buildPyBytes} bytes (limit ${limits.max_build_py_bytes || MAX_BUILD_PY_BYTES})`);
  }
  if (totalBytes > limits.max_bytes) {
    errors.push(`Bundle total size ${totalBytes} bytes exceeds max_bytes ${limits.max_bytes}`);
  }

  // 2. part.json metadata, CC0-1.0 licence, and attested_original check
  let partMeta = null;
  try {
    partMeta = JSON.parse(readFileSync(partJsonPath, 'utf8'));
  } catch (e) {
    errors.push(`Invalid JSON in part.json: ${e.message}`);
  }

  if (partMeta) {
    if (partMeta.slot !== slotId) {
      errors.push(`part.json slot '${partMeta.slot}' does not match directory '${slotId}'`);
    }
    if (typeof partMeta.title !== 'string' || partMeta.title.trim().length < 3) {
      errors.push('part.json must include a non-empty title (>= 3 chars)');
    }
    if (!ALLOWED_LICENCES.includes(partMeta.licence)) {
      errors.push(`Invalid licence '${partMeta.licence}'. Allowed: ${ALLOWED_LICENCES.join(', ')}`);
    }
    if (typeof partMeta.handle !== 'string' || !/^[a-z0-9][a-z0-9_-]{1,38}$/i.test(partMeta.handle)) {
      errors.push(`Invalid or missing maker handle '${partMeta.handle}'`);
    }
    if (partMeta.attested_original !== true) {
      errors.push('part.json must include `"attested_original": true`');
    }
  }

  // 3. Static AST import & builtin allowlist check on build.py
  const astRes = runAstCheck(buildPyPath);
  if (!astRes.ok) {
    for (const e of astRes.errors || ['AST check failed']) {
      errors.push(`build.py AST policy violation: ${e}`);
    }
  }

  // 4. glTF 2.0 validation, bounds, triangles, node naming, and exact SHA-256 texture manifest check
  let doc = null;
  try {
    doc = JSON.parse(readFileSync(partGltfPath, 'utf8'));
  } catch (e) {
    errors.push(`Invalid JSON in part.gltf: ${e.message}`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: { totalBytes, buildPyBytes } };
  }

  if (!doc.asset || doc.asset.version !== '2.0') {
    errors.push(`glTF asset.version must be '2.0' (got '${doc.asset?.version}')`);
  }
  for (const ext of [...(doc.extensionsUsed || []), ...(doc.extensionsRequired || [])]) {
    if (!ALLOWED_EXTENSIONS.has(ext)) {
      errors.push(`Disallowed glTF extension '${ext}'`);
    }
  }

  // Decode buffers (must all be embedded data URIs)
  const buffers = [];
  for (let i = 0; i < (doc.buffers || []).length; i++) {
    const b = doc.buffers[i];
    const decoded = decodeDataUri(b.uri);
    if (!decoded) {
      errors.push(`Buffer ${i} uses an external or non-base64 URI (must be embedded)`);
      buffers.push(Buffer.alloc(0));
    } else {
      buffers.push(decoded.bytes);
    }
  }

  // Decode images & verify exact SHA-256 against kit/materials/manifest.json
  const images = doc.images || [];
  if (images.length === 0) {
    errors.push('part.gltf embeds 0 textures; all props must use baked PBR textures from kit/materials/');
  }
  if (images.length > limits.max_textures) {
    errors.push(`part.gltf has ${images.length} images (max ${limits.max_textures})`);
  }

  const verifiedTextures = [];
  const usedMaterials = new Set();
  for (let i = 0; i < images.length; i++) {
    const img = images[i];
    const decoded = decodeDataUri(img.uri);
    if (!decoded) {
      errors.push(`Image ${i} ('${img.name || ''}') uses external or invalid URI (must be embedded data URI)`);
      continue;
    }
    const sha = createHash('sha256').update(decoded.bytes).digest('hex');
    const match = allowedHashes[sha];
    if (!match) {
      errors.push(`Image ${i} ('${img.name || ''}') SHA-256 ${sha} is NOT in kit/materials/manifest.json`);
    } else {
      usedMaterials.add(match.material);
      verifiedTextures.push({ index: i, file: match.file, material: match.material, role: match.role, sha256: sha });
    }
  }

  // Material PBR texture completeness check (no flat single-color primitives!)
  const materials = doc.materials || [];
  if (materials.length < 2) {
    errors.push(`part.gltf has only ${materials.length} material(s); expected multi-material architectural detail (>= 2)`);
  }
  for (const mat of materials) {
    const pbr = mat.pbrMetallicRoughness || {};
    if (!pbr.baseColorTexture) errors.push(`Material '${mat.name}' missing baseColorTexture`);
    if (!pbr.metallicRoughnessTexture) errors.push(`Material '${mat.name}' missing metallicRoughnessTexture`);
    if (!mat.normalTexture) errors.push(`Material '${mat.name}' missing normalTexture`);
  }

  // Node naming & world-space geometry traversal
  const nodes = doc.nodes || [];
  const meshes = doc.meshes || [];
  const scenes = doc.scenes || [];
  const rootNodes = scenes.length > 0 ? (scenes[doc.scene || 0]?.nodes || []) : nodes.map((_, i) => i);

  let triangles = 0;
  let vertices = 0;
  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  const nodeNames = [];

  function walkNode(nodeIdx, parentMat) {
    const node = nodes[nodeIdx];
    if (!node) return;
    const name = node.name || '';
    nodeNames.push(name);
    if (!name || FORBIDDEN_NODE_NAMES.has(name) || !name.startsWith(`${slotId}_`)) {
      errors.push(`Node ${nodeIdx} has invalid name '${name}' (must start with '${slotId}_')`);
    }
    const worldMat = mat4Mul(parentMat, nodeLocalMatrix(node));
    if (node.mesh != null && meshes[node.mesh]) {
      const mesh = meshes[node.mesh];
      for (const prim of mesh.primitives || []) {
        const attrs = prim.attributes || {};
        if (attrs.POSITION == null) {
          errors.push(`Mesh '${mesh.name}' primitive missing POSITION`);
          continue;
        }
        if (attrs.NORMAL == null) errors.push(`Mesh '${mesh.name}' primitive missing NORMAL`);
        if (attrs.TEXCOORD_0 == null) errors.push(`Mesh '${mesh.name}' primitive missing TEXCOORD_0`);

        const posAcc = doc.accessors[attrs.POSITION];
        vertices += posAcc.count;
        if (prim.indices != null) {
          triangles += Math.floor(doc.accessors[prim.indices].count / 3);
        } else {
          triangles += Math.floor(posAcc.count / 3);
        }

        const pts = readPositions(doc, buffers, attrs.POSITION);
        for (let i = 0; i < posAcc.count; i++) {
          const [wx, wy, wz] = transformPoint(worldMat, pts[i * 3], pts[i * 3 + 1], pts[i * 3 + 2]);
          if (wx < minX) minX = wx;
          if (wy < minY) minY = wy;
          if (wz < minZ) minZ = wz;
          if (wx > maxX) maxX = wx;
          if (wy > maxY) maxY = wy;
          if (wz > maxZ) maxZ = wz;
        }
      }
    }
    for (const childIdx of node.children || []) {
      walkNode(childIdx, worldMat);
    }
  }

  for (const rIdx of rootNodes) {
    walkNode(rIdx, mat4Identity());
  }

  const sizeX = maxX - minX;
  const sizeY = maxY - minY; // glTF +Y up = height
  const sizeZ = maxZ - minZ;
  const centerX = 0.5 * (minX + maxX);
  const centerZ = 0.5 * (minZ + maxZ);

  if (triangles < limits.min_triangles) {
    errors.push(`Triangle count ${triangles} below slot minimum ${limits.min_triangles}`);
  }
  if (triangles > limits.max_triangles) {
    errors.push(`Triangle count ${triangles} exceeds slot maximum ${limits.max_triangles}`);
  }
  if (sizeX > boundsSpec.max_width_x + 0.01) {
    errors.push(`Width X (${sizeX.toFixed(3)}m) exceeds max_width_x (${boundsSpec.max_width_x}m)`);
  }
  if (sizeZ > boundsSpec.max_depth_z + 0.01) {
    errors.push(`Depth Z (${sizeZ.toFixed(3)}m) exceeds max_depth_z (${boundsSpec.max_depth_z}m)`);
  }
  if (sizeY > boundsSpec.max_height_y + 0.01) {
    errors.push(`Height Y (${sizeY.toFixed(3)}m) exceeds max_height_y (${boundsSpec.max_height_y}m)`);
  }
  if (Math.abs(minY) > boundsSpec.ground_tolerance_m) {
    errors.push(`Prop is not grounded at Y=0: minY=${minY.toFixed(4)}m (tolerance ±${boundsSpec.ground_tolerance_m}m)`);
  }
  if (Math.hypot(centerX, centerZ) > boundsSpec.center_tolerance_m) {
    errors.push(`Base center (${centerX.toFixed(3)}, ${centerZ.toFixed(3)}) exceeds center_tolerance_m ${boundsSpec.center_tolerance_m}m`);
  }

  const metrics = {
    files: entries,
    build_py_bytes: buildPyBytes,
    part_gltf_bytes: gltfBytes,
    total_bundle_bytes: totalBytes,
    triangles,
    vertices,
    meshes: meshes.length,
    materials: materials.length,
    used_kit_materials: [...usedMaterials].sort(),
    verified_textures: verifiedTextures.length,
    bbox_gltf_yup: {
      min: [+minX.toFixed(4), +minY.toFixed(4), +minZ.toFixed(4)],
      max: [+maxX.toFixed(4), +maxY.toFixed(4), +maxZ.toFixed(4)],
      size: [+sizeX.toFixed(4), +sizeY.toFixed(4), +sizeZ.toFixed(4)],
    },
  };

  return {
    status: errors.length === 0 ? 'ACCEPTED' : 'REJECTED',
    slot: slotId,
    errors,
    warnings,
    metrics,
  };
}

// CLI entrypoint
if (process.argv[1] && realpathSync(resolve(process.argv[1])) === realpathSync(__filename)) {
  const args = process.argv.slice(2);
  const jsonMode = args.includes('--json');
  const filtered = args.filter((a) => a !== '--json');

  let targets = [];
  if (filtered.includes('--all')) {
    const partsDir = join(ROOT, 'parts');
    targets = readdirSync(partsDir)
      .filter((d) => /^r\d{3}$/.test(d) && statSync(join(partsDir, d)).isDirectory())
      .sort()
      .map((d) => join(partsDir, d));
  } else if (filtered.length > 0) {
    targets = filtered.map((p) => resolve(p));
  } else {
    console.error('Usage: node tools/desk-check/prop-part.mjs <parts/r001 | --all> [--json]');
    process.exit(2);
  }

  const results = targets.map((t) => checkPropBundle(t));
  const allOk = results.every((r) => r.status === 'ACCEPTED');

  if (jsonMode) {
    console.log(JSON.stringify(results.length === 1 ? results[0] : results, null, 2));
  } else {
    for (const r of results) {
      const m = r.metrics;
      if (r.status === 'ACCEPTED') {
        console.log(
          `ACCEPTED ${r.slot} | tris=${m.triangles} verts=${m.vertices} mats=${m.materials} ` +
          `tex=${m.verified_textures} size=${(m.total_bundle_bytes / 1024).toFixed(1)}KiB ` +
          `bbox=${m.bbox_gltf_yup.size.join('x')}m`
        );
      } else {
        console.log(`REJECTED ${r.slot}`);
        for (const e of r.errors) console.log(`  - ${e}`);
      }
    }
  }

  process.exit(allOk ? 0 : 1);
}
