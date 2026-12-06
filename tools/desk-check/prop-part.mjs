#!/usr/bin/env node
// Deterministic Sandbox Gate for kit-rooftop (3-file bundle: build.py + part.gltf + part.json).
// Enforces CC0-1.0 licence, attested_original, bundle size & file count, Python AST lint,
// glTF 2.0 document shape, geometry/bounds/grounding/node-naming, material->texture binding &
// scalar/extension rules, JPEG SOF dimensions, and exact SHA-256 verification of every
// embedded texture image against kit/materials/manifest.json.

import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { existsSync, lstatSync, readdirSync, readFileSync, realpathSync, statSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const ROOT = resolve(__dirname, '..', '..');

export const ALLOWED_LICENCES = Object.freeze(['CC0-1.0']);
export const REQUIRED_BUNDLE_FILES = Object.freeze(['build.py', 'part.gltf', 'part.json']);
export const MAX_BUNDLE_FILES = 3;
export const MAX_BUILD_PY_BYTES = 65536;
export const MAX_NODES = 256;
export const ALLOWED_EXTENSIONS = new Set([
  'KHR_materials_emissive_strength',
  'KHR_materials_clearcoat',
]);

const SLOT_ID_RE = /^r\d{3}$/;
const COMPONENT_SIZE = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const TYPE_COUNT = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT2: 4, MAT3: 9, MAT4: 16 };
const FORBIDDEN_NODE_NAMES = new Set(['Cube', 'Sphere', 'Cylinder', 'Plane', 'Cone', 'Mesh', 'Object']);
const JPEG_SOF_MARKERS = new Set([
  0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf,
]);
const SCALAR_TOL = 1e-3;
const UNIT_TOL = 1e-6;

function isPlainObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function isNonNegInt(v) {
  return Number.isInteger(v) && v >= 0;
}

function isFiniteNumberArray(arr, expectedLen) {
  return (
    Array.isArray(arr) &&
    arr.length === expectedLen &&
    arr.every((v) => typeof v === 'number' && Number.isFinite(v))
  );
}

function loadMaterialManifest() {
  const p = join(ROOT, 'kit', 'materials', 'manifest.json');
  return JSON.parse(readFileSync(p, 'utf8'));
}

function loadSlotSpec(slotId) {
  if (typeof slotId !== 'string' || !SLOT_ID_RE.test(slotId)) return null;
  const p = join(ROOT, 'desk', 'items', `${slotId}.json`);
  if (!existsSync(p)) return null;
  return JSON.parse(readFileSync(p, 'utf8'));
}

function decodeDataUri(uri) {
  if (typeof uri !== 'string') return null;
  const m = /^data:([^;,]+);base64,(.+)$/s.exec(uri);
  if (!m) return null;
  return { mime: m[1], bytes: Buffer.from(m[2], 'base64') };
}

export function parseJpegDimensions(buf) {
  if (!Buffer.isBuffer(buf) || buf.length < 4) return null;
  if (buf[0] !== 0xff || buf[1] !== 0xd8) return null; // SOI
  let pos = 2;
  while (pos < buf.length) {
    if (buf[pos] !== 0xff) return null;
    while (pos < buf.length && buf[pos] === 0xff) pos++;
    if (pos >= buf.length) return null;
    const marker = buf[pos++];

    // Standalone markers with no payload length
    if (marker === 0x00 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd8)) {
      continue;
    }
    if (marker === 0xd9 || marker === 0xda) {
      // EOI or SOS before any SOF marker
      return null;
    }

    if (pos + 2 > buf.length) return null;
    const segLen = buf.readUInt16BE(pos);
    if (segLen < 2 || pos + segLen > buf.length) return null;

    if (JPEG_SOF_MARKERS.has(marker)) {
      if (segLen < 7) return null;
      const height = buf.readUInt16BE(pos + 3);
      const width = buf.readUInt16BE(pos + 5);
      return { width, height };
    }
    pos += segLen;
  }
  return null;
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

function validateAndComputeLocalMatrix(node, nodeIdx, errors) {
  let ok = true;
  if (node.matrix !== undefined) {
    if (!isFiniteNumberArray(node.matrix, 16)) {
      errors.push(`Node ${nodeIdx} has invalid or non-finite 'matrix' (must be 16 finite numbers)`);
      ok = false;
    }
  }
  if (node.translation !== undefined) {
    if (!isFiniteNumberArray(node.translation, 3)) {
      errors.push(`Node ${nodeIdx} has invalid or non-finite 'translation' (must be 3 finite numbers)`);
      ok = false;
    }
  }
  if (node.rotation !== undefined) {
    if (!isFiniteNumberArray(node.rotation, 4)) {
      errors.push(`Node ${nodeIdx} has invalid or non-finite 'rotation' (must be 4 finite numbers)`);
      ok = false;
    }
  }
  if (node.scale !== undefined) {
    if (!isFiniteNumberArray(node.scale, 3)) {
      errors.push(`Node ${nodeIdx} has invalid or non-finite 'scale' (must be 3 finite numbers)`);
      ok = false;
    }
  }
  if (!ok) return null;

  const mat = node.matrix !== undefined
    ? node.matrix
    : mat4FromTRS(node.translation, node.rotation, node.scale);
  if (!mat.every((v) => Number.isFinite(v))) {
    errors.push(`Node ${nodeIdx} local transform produced non-finite matrix entries`);
    return null;
  }
  return mat;
}

function transformPoint(m, x, y, z) {
  return [
    m[0] * x + m[4] * y + m[8] * z + m[12],
    m[1] * x + m[5] * y + m[9] * z + m[13],
    m[2] * x + m[6] * y + m[10] * z + m[14],
  ];
}

function validateAccessor(doc, buffers, accIdx, opts = {}) {
  const { label = `accessor ${accIdx}`, allowedComponentTypes, allowedTypes } = opts;
  const accessors = doc.accessors;
  const bufferViews = doc.bufferViews;

  if (!Array.isArray(accessors) || !isNonNegInt(accIdx) || accIdx >= accessors.length) {
    return { ok: false, error: `${label}: invalid accessor index ${accIdx}` };
  }
  const acc = accessors[accIdx];
  if (!isPlainObject(acc)) {
    return { ok: false, error: `${label}: accessor ${accIdx} is not an object` };
  }
  if (acc.sparse !== undefined) {
    return { ok: false, error: `${label}: sparse accessors are disallowed (accessor ${accIdx})` };
  }
  const compSize = COMPONENT_SIZE[acc.componentType];
  if (!compSize) {
    return { ok: false, error: `${label}: unsupported componentType ${acc.componentType}` };
  }
  if (allowedComponentTypes && !allowedComponentTypes.includes(acc.componentType)) {
    return { ok: false, error: `${label}: invalid componentType ${acc.componentType}` };
  }
  const typeCount = TYPE_COUNT[acc.type];
  if (!typeCount) {
    return { ok: false, error: `${label}: unsupported accessor type '${acc.type}'` };
  }
  if (allowedTypes && !allowedTypes.includes(acc.type)) {
    return { ok: false, error: `${label}: invalid accessor type '${acc.type}'` };
  }
  if (!isNonNegInt(acc.count)) {
    return { ok: false, error: `${label}: invalid accessor count ${acc.count}` };
  }
  if (!Array.isArray(bufferViews) || !isNonNegInt(acc.bufferView) || acc.bufferView >= bufferViews.length) {
    return { ok: false, error: `${label}: accessor ${accIdx} missing or invalid bufferView` };
  }
  const bv = bufferViews[acc.bufferView];
  if (!isPlainObject(bv)) {
    return { ok: false, error: `${label}: bufferView ${acc.bufferView} is not an object` };
  }
  if (!isNonNegInt(bv.buffer) || bv.buffer >= buffers.length) {
    return { ok: false, error: `${label}: bufferView ${acc.bufferView} has invalid buffer index ${bv.buffer}` };
  }
  const buf = buffers[bv.buffer];
  const bvByteOffset = bv.byteOffset === undefined ? 0 : bv.byteOffset;
  const bvByteLength = bv.byteLength;
  if (!isNonNegInt(bvByteOffset) || !isNonNegInt(bvByteLength)) {
    return { ok: false, error: `${label}: bufferView ${acc.bufferView} has invalid byteOffset/byteLength` };
  }
  if (bvByteOffset + bvByteLength > buf.length) {
    return {
      ok: false,
      error: `${label}: bufferView ${acc.bufferView} (${bvByteOffset}+${bvByteLength}) exceeds buffer length (${buf.length})`,
    };
  }
  const accByteOffset = acc.byteOffset === undefined ? 0 : acc.byteOffset;
  if (!isNonNegInt(accByteOffset)) {
    return { ok: false, error: `${label}: accessor ${accIdx} has invalid byteOffset ${accByteOffset}` };
  }

  const elementSize = compSize * typeCount;
  const stride = bv.byteStride === undefined ? elementSize : bv.byteStride;
  if (!Number.isInteger(stride) || stride < elementSize) {
    return { ok: false, error: `${label}: invalid byteStride ${stride} (min ${elementSize})` };
  }

  if (acc.count > 0) {
    const endInView = accByteOffset + (acc.count - 1) * stride + elementSize;
    if (endInView > bvByteLength) {
      return {
        ok: false,
        error: `${label}: accessor ${accIdx} range (${endInView}) exceeds bufferView byteLength (${bvByteLength})`,
      };
    }
    const endInBuf = bvByteOffset + endInView;
    if (endInBuf > buf.length) {
      return {
        ok: false,
        error: `${label}: accessor ${accIdx} range (${endInBuf}) exceeds buffer length (${buf.length})`,
      };
    }
  }

  return {
    ok: true,
    acc,
    bv,
    buf,
    base: bvByteOffset + accByteOffset,
    stride,
    elementSize,
  };
}

function runAstCheck(buildPyPath) {
  const astScript = join(__dirname, 'ast-check.py');
  try {
    const out = execFileSync('python3', [astScript, buildPyPath], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
      timeout: 5000,
      maxBuffer: 65536,
      killSignal: 'SIGKILL',
    });
    return JSON.parse(out);
  } catch (err) {
    if (err && err.stdout) {
      try {
        return JSON.parse(err.stdout);
      } catch {
        // fall through
      }
    }
    return { ok: false, errors: [`AST checker failed: ${err?.message || String(err)}`] };
  }
}

function checkPropBundleInner(partDirInput, slotId) {
  const errors = [];
  const warnings = [];

  // A.2: Validate slot id strictly before constructing any path
  if (typeof slotId !== 'string' || !SLOT_ID_RE.test(slotId)) {
    errors.push(`Invalid slot id '${slotId}': must match /^r\\d{3}$/`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }

  const manifest = loadMaterialManifest();
  const allowedHashes = manifest.allowed_sha256 || {};
  const manifestMaterials = manifest.materials || {};
  const slotDoc = loadSlotSpec(slotId);

  if (!slotDoc) {
    errors.push(`Unknown slot '${slotId}': missing desk/items/${slotId}.json`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }
  if (
    !isPlainObject(slotDoc) ||
    !isPlainObject(slotDoc.spec) ||
    !isPlainObject(slotDoc.spec.limits) ||
    !isPlainObject(slotDoc.spec.bounds_m) ||
    !Array.isArray(slotDoc.spec.allowed_materials)
  ) {
    errors.push(`Malformed slot spec for '${slotId}': missing spec.limits, spec.bounds_m, or spec.allowed_materials`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }

  const limits = slotDoc.spec.limits;
  const boundsSpec = slotDoc.spec.bounds_m;
  const allowedMaterialsSet = new Set(slotDoc.spec.allowed_materials);

  const partDir = resolve(partDirInput);

  // A.1: Exact 3-file bundle check using lstatSync (no symlinks, no .DS_Store exemption)
  let dirStat;
  try {
    dirStat = lstatSync(partDir);
  } catch {
    errors.push(`Part directory missing: ${partDir}`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }
  if (dirStat.isSymbolicLink() || !dirStat.isDirectory()) {
    errors.push(`Part path must be a real directory (not a symlink): ${partDir}`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: {} };
  }

  const entries = readdirSync(partDir).sort();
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
    const st = lstatSync(join(partDir, f));
    if (st.isSymbolicLink()) {
      errors.push(`Bundle entry '${f}' must not be a symlink`);
    } else if (!st.isFile()) {
      errors.push(`Bundle entry '${f}' must be a regular file`);
    }
  }

  if (errors.length > 0) {
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: { files: entries } };
  }

  const buildPyPath = join(partDir, 'build.py');
  const partGltfPath = join(partDir, 'part.gltf');
  const partJsonPath = join(partDir, 'part.json');

  const buildPyBytes = lstatSync(buildPyPath).size;
  const gltfBytes = lstatSync(partGltfPath).size;
  const jsonBytes = lstatSync(partJsonPath).size;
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
    if (!isPlainObject(partMeta)) {
      errors.push('part.json root must be a JSON object');
      partMeta = null;
    }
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
    if (typeof partMeta.handle !== 'string' || !/^~?[a-z0-9][a-z0-9_-]{1,38}$/i.test(partMeta.handle)) {
      errors.push(`Invalid or missing maker handle '${partMeta.handle}'`);
    }
    if (partMeta.attested_original !== true) {
      errors.push('part.json must include `"attested_original": true`');
    }
  }

  // 3. Static AST lint check on build.py
  const astRes = runAstCheck(buildPyPath);
  if (!astRes.ok) {
    for (const e of astRes.errors || ['AST check failed']) {
      errors.push(`build.py AST policy violation: ${e}`);
    }
  }

  // 4. glTF 2.0 validation
  let doc = null;
  try {
    doc = JSON.parse(readFileSync(partGltfPath, 'utf8'));
  } catch (e) {
    errors.push(`Invalid JSON in part.gltf: ${e.message}`);
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: { totalBytes, buildPyBytes } };
  }
  if (!isPlainObject(doc)) {
    errors.push('part.gltf root must be a JSON object');
    return { status: 'REJECTED', slot: slotId, errors, warnings, metrics: { totalBytes, buildPyBytes } };
  }

  if (!isPlainObject(doc.asset) || doc.asset.version !== '2.0') {
    errors.push(`glTF asset.version must be '2.0' (got '${doc.asset?.version}')`);
  }

  // A.4: Document shape & disallowed top-level fields / extensions
  if (doc.extensionsUsed !== undefined && !Array.isArray(doc.extensionsUsed)) {
    errors.push('glTF extensionsUsed must be an array');
  }
  if (doc.extensionsRequired !== undefined && !Array.isArray(doc.extensionsRequired)) {
    errors.push('glTF extensionsRequired must be an array');
  }
  for (const ext of [
    ...(Array.isArray(doc.extensionsUsed) ? doc.extensionsUsed : []),
    ...(Array.isArray(doc.extensionsRequired) ? doc.extensionsRequired : []),
  ]) {
    if (!ALLOWED_EXTENSIONS.has(ext)) {
      errors.push(`Disallowed glTF extension '${ext}'`);
    }
  }
  if (doc.extensions !== undefined) {
    if (!isPlainObject(doc.extensions)) {
      errors.push('glTF top-level extensions must be an object');
    } else {
      for (const ext of Object.keys(doc.extensions)) {
        if (ext === 'KHR_lights_punctual' || !ALLOWED_EXTENSIONS.has(ext)) {
          errors.push(`Disallowed top-level glTF extension '${ext}'`);
        }
      }
    }
  }
  if (doc.cameras !== undefined) errors.push('glTF cameras are disallowed');
  if (doc.animations !== undefined) errors.push('glTF animations are disallowed');
  if (doc.skins !== undefined) errors.push('glTF skins are disallowed');
  if (doc.extras !== undefined) errors.push('glTF top-level extras are disallowed');

  const scenes = Array.isArray(doc.scenes) ? doc.scenes : [];
  if (!Array.isArray(doc.scenes) || scenes.length !== 1) {
    errors.push(`glTF must contain exactly 1 scene (got ${Array.isArray(doc.scenes) ? scenes.length : typeof doc.scenes})`);
  }
  if (doc.scene !== undefined && doc.scene !== 0) {
    errors.push(`glTF doc.scene must be absent or 0 (got ${JSON.stringify(doc.scene)})`);
  }

  const nodes = Array.isArray(doc.nodes) ? doc.nodes : [];
  if (!Array.isArray(doc.nodes) || nodes.length === 0) {
    errors.push('glTF must contain at least one node');
  } else if (nodes.length > MAX_NODES) {
    errors.push(`glTF has ${nodes.length} nodes (max ${MAX_NODES})`);
  }

  // Decode buffers (must all be embedded data URIs)
  const buffers = [];
  const rawBuffers = Array.isArray(doc.buffers) ? doc.buffers : [];
  for (let i = 0; i < rawBuffers.length; i++) {
    const b = rawBuffers[i];
    const decoded = isPlainObject(b) ? decodeDataUri(b.uri) : null;
    if (!decoded) {
      errors.push(`Buffer ${i} uses an external or non-base64 URI (must be embedded)`);
      buffers.push(Buffer.alloc(0));
    } else {
      buffers.push(decoded.bytes);
    }
  }

  // A.6: Reject any sparse accessor globally
  if (Array.isArray(doc.accessors)) {
    for (let i = 0; i < doc.accessors.length; i++) {
      if (isPlainObject(doc.accessors[i]) && doc.accessors[i].sparse !== undefined) {
        errors.push(`Accessor ${i} uses disallowed sparse storage`);
      }
    }
  }

  // Decode images, check JPEG SOF dimensions (A.10), & verify SHA-256 against manifest
  const images = Array.isArray(doc.images) ? doc.images : [];
  if (images.length === 0) {
    errors.push('part.gltf embeds 0 textures; all props must use baked PBR textures from kit/materials/');
  }
  if (images.length > limits.max_textures) {
    errors.push(`part.gltf has ${images.length} images (max ${limits.max_textures})`);
  }

  const verifiedTextures = [];
  const imageInfo = new Array(images.length).fill(null);
  const usedMaterials = new Set();
  for (let i = 0; i < images.length; i++) {
    const img = images[i];
    const decoded = isPlainObject(img) ? decodeDataUri(img.uri) : null;
    if (!decoded) {
      errors.push(`Image ${i} ('${img?.name || ''}') uses external or invalid URI (must be embedded data URI)`);
      continue;
    }

    // A.10: Decode JPEG SOF width/height and enforce max_texture_dim
    const dims = parseJpegDimensions(decoded.bytes);
    if (!dims) {
      errors.push(`Image ${i} ('${img.name || ''}') is not a valid JPEG or missing SOF dimensions`);
    } else if (
      dims.width <= 0 ||
      dims.height <= 0 ||
      dims.width > limits.max_texture_dim ||
      dims.height > limits.max_texture_dim
    ) {
      errors.push(
        `Image ${i} ('${img.name || ''}') dimensions ${dims.width}x${dims.height} exceed max_texture_dim (${limits.max_texture_dim})`
      );
    }

    const sha = createHash('sha256').update(decoded.bytes).digest('hex');
    const match = allowedHashes[sha];
    if (!match) {
      errors.push(`Image ${i} ('${img.name || ''}') SHA-256 ${sha} is NOT in kit/materials/manifest.json`);
    } else {
      usedMaterials.add(match.material);
      const info = { index: i, file: match.file, material: match.material, role: match.role, sha256: sha };
      verifiedTextures.push(info);
      imageInfo[i] = info;
    }
  }

  const materials = Array.isArray(doc.materials) ? doc.materials : [];
  const textures = Array.isArray(doc.textures) ? doc.textures : [];
  const meshes = Array.isArray(doc.meshes) ? doc.meshes : [];

  if (materials.length < 2) {
    errors.push(`part.gltf has only ${materials.length} material(s); expected multi-material architectural detail (>= 2)`);
  }

  // Iterative scene graph traversal with visited set (A.4, A.5, A.6, A.7)
  let triangles = 0;
  let vertices = 0;
  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  const nodeNames = [];
  const referencedMaterials = new Set();
  const visited = new Set();
  let stoppedEarlyForTriangles = false;

  if (scenes.length === 1 && (doc.scene === undefined || doc.scene === 0) && nodes.length > 0 && nodes.length <= MAX_NODES) {
    const sceneObj = scenes[0];
    const rootNodes = isPlainObject(sceneObj) && Array.isArray(sceneObj.nodes) ? sceneObj.nodes : null;
    if (!rootNodes) {
      errors.push('glTF scene[0].nodes must be an array');
    } else {
      const stack = [];
      for (let i = rootNodes.length - 1; i >= 0; i--) {
        stack.push({ nodeIdx: rootNodes[i], parentMat: mat4Identity() });
      }

      while (stack.length > 0 && !stoppedEarlyForTriangles) {
        const { nodeIdx, parentMat } = stack.pop();
        if (!isNonNegInt(nodeIdx) || nodeIdx >= nodes.length) {
          errors.push(`Scene graph references invalid node index ${JSON.stringify(nodeIdx)}`);
          continue;
        }
        if (visited.has(nodeIdx)) {
          errors.push(`Node ${nodeIdx} is visited more than once (cycle or shared child in scene graph)`);
          continue;
        }
        visited.add(nodeIdx);

        const node = nodes[nodeIdx];
        if (!isPlainObject(node)) {
          errors.push(`Node ${nodeIdx} is not an object`);
          continue;
        }
        if (node.extensions !== undefined) {
          if (!isPlainObject(node.extensions)) {
            errors.push(`Node ${nodeIdx} extensions must be an object`);
          } else {
            for (const ext of Object.keys(node.extensions)) {
              if (ext === 'KHR_lights_punctual' || !ALLOWED_EXTENSIONS.has(ext)) {
                errors.push(`Node ${nodeIdx} uses disallowed extension '${ext}'`);
              }
            }
          }
        }

        const name = typeof node.name === 'string' ? node.name : '';
        nodeNames.push(name);
        if (!name || FORBIDDEN_NODE_NAMES.has(name) || !name.startsWith(`${slotId}_`)) {
          errors.push(`Node ${nodeIdx} has invalid name '${name}' (must start with '${slotId}_')`);
        }

        const localMat = validateAndComputeLocalMatrix(node, nodeIdx, errors);
        let worldMat = null;
        if (localMat) {
          worldMat = mat4Mul(parentMat, localMat);
          if (!worldMat.every((v) => Number.isFinite(v))) {
            errors.push(`Node ${nodeIdx} world transform produced non-finite values`);
            worldMat = null;
          }
        }

        if (node.mesh !== undefined) {
          if (!isNonNegInt(node.mesh) || node.mesh >= meshes.length || !isPlainObject(meshes[node.mesh])) {
            errors.push(`Node ${nodeIdx} references invalid mesh index ${JSON.stringify(node.mesh)}`);
          } else {
            const mesh = meshes[node.mesh];
            const prims = Array.isArray(mesh.primitives) ? mesh.primitives : [];
            for (const prim of prims) {
              if (!isPlainObject(prim)) {
                errors.push(`Mesh '${mesh.name || node.mesh}' contains a non-object primitive`);
                continue;
              }
              // A.7: primitive mode
              if (prim.mode !== undefined && prim.mode !== 4) {
                errors.push(`Mesh '${mesh.name || node.mesh}' primitive has disallowed mode ${prim.mode} (only 4/TRIANGLES allowed)`);
              }
              // A.7: primitive material
              if (!isNonNegInt(prim.material) || prim.material >= materials.length) {
                errors.push(`Mesh '${mesh.name || node.mesh}' primitive missing or invalid material index '${prim.material}'`);
              } else {
                referencedMaterials.add(prim.material);
              }

              const attrs = isPlainObject(prim.attributes) ? prim.attributes : {};
              if (attrs.POSITION == null) {
                errors.push(`Mesh '${mesh.name || node.mesh}' primitive missing POSITION`);
                continue;
              }
              if (attrs.NORMAL == null) {
                errors.push(`Mesh '${mesh.name || node.mesh}' primitive missing NORMAL`);
              } else {
                const normCheck = validateAccessor(doc, buffers, attrs.NORMAL, {
                  label: `Mesh '${mesh.name || node.mesh}' NORMAL`,
                  allowedComponentTypes: [5126],
                  allowedTypes: ['VEC3'],
                });
                if (!normCheck.ok) errors.push(normCheck.error);
              }
              if (attrs.TEXCOORD_0 == null) {
                errors.push(`Mesh '${mesh.name || node.mesh}' primitive missing TEXCOORD_0`);
              } else {
                const uvCheck = validateAccessor(doc, buffers, attrs.TEXCOORD_0, {
                  label: `Mesh '${mesh.name || node.mesh}' TEXCOORD_0`,
                  allowedComponentTypes: [5126, 5121, 5123],
                  allowedTypes: ['VEC2'],
                });
                if (!uvCheck.ok) errors.push(uvCheck.error);
              }

              // A.6: POSITION must be FLOAT VEC3 with bufferView & bounds-checked before reading
              const posCheck = validateAccessor(doc, buffers, attrs.POSITION, {
                label: `Mesh '${mesh.name || node.mesh}' POSITION`,
                allowedComponentTypes: [5126],
                allowedTypes: ['VEC3'],
              });
              if (!posCheck.ok) {
                errors.push(posCheck.error);
                continue;
              }

              let primTris = 0;
              if (prim.indices !== undefined) {
                const idxCheck = validateAccessor(doc, buffers, prim.indices, {
                  label: `Mesh '${mesh.name || node.mesh}' indices`,
                  allowedComponentTypes: [5121, 5123, 5125],
                  allowedTypes: ['SCALAR'],
                });
                if (!idxCheck.ok) {
                  errors.push(idxCheck.error);
                  continue;
                }
                primTris = Math.floor(idxCheck.acc.count / 3);
              } else {
                primTris = Math.floor(posCheck.acc.count / 3);
              }

              vertices += posCheck.acc.count;
              triangles += primTris;

              // A.6: Enforce max_triangles during the walk (stop early)
              if (triangles > limits.max_triangles) {
                errors.push(`Triangle count exceeds slot maximum ${limits.max_triangles} (stopped early at ${triangles})`);
                stoppedEarlyForTriangles = true;
                break;
              }

              if (worldMat) {
                const { acc, buf, base, stride } = posCheck;
                let nonFiniteInPrim = false;
                for (let i = 0; i < acc.count; i++) {
                  const off = base + i * stride;
                  const px = buf.readFloatLE(off);
                  const py = buf.readFloatLE(off + 4);
                  const pz = buf.readFloatLE(off + 8);
                  if (!Number.isFinite(px) || !Number.isFinite(py) || !Number.isFinite(pz)) {
                    errors.push(`Mesh '${mesh.name || node.mesh}' contains non-finite POSITION value at vertex ${i}`);
                    nonFiniteInPrim = true;
                    break;
                  }
                  const [wx, wy, wz] = transformPoint(worldMat, px, py, pz);
                  if (!Number.isFinite(wx) || !Number.isFinite(wy) || !Number.isFinite(wz)) {
                    errors.push(`Mesh '${mesh.name || node.mesh}' produced non-finite world position at vertex ${i}`);
                    nonFiniteInPrim = true;
                    break;
                  }
                  if (wx < minX) minX = wx;
                  if (wy < minY) minY = wy;
                  if (wz < minZ) minZ = wz;
                  if (wx > maxX) maxX = wx;
                  if (wy > maxY) maxY = wy;
                  if (wz > maxZ) maxZ = wz;
                }
                if (nonFiniteInPrim) continue;
              }
            }
          }
        }

        if (stoppedEarlyForTriangles) break;

        if (node.children !== undefined) {
          if (!Array.isArray(node.children)) {
            errors.push(`Node ${nodeIdx} children must be an array`);
          } else {
            for (let i = node.children.length - 1; i >= 0; i--) {
              stack.push({ nodeIdx: node.children[i], parentMat: worldMat || mat4Identity() });
            }
          }
        }
      }

      if (!stoppedEarlyForTriangles && visited.size !== nodes.length) {
        errors.push(`${nodes.length - visited.size} unreachable/orphan node(s) not reachable from scene 0`);
      }
    }
  }

  // A.8 & A.9: Material -> texture binding, role & kit material consistency, scalars & extensions
  const usedImageIndices = new Set();
  for (let mIdx = 0; mIdx < materials.length; mIdx++) {
    const mat = materials[mIdx];
    const matLabel = `Material ${mIdx} ('${isPlainObject(mat) && mat.name ? mat.name : ''}')`;
    if (!isPlainObject(mat)) {
      errors.push(`${matLabel} is not an object`);
      continue;
    }
    const isReferenced = referencedMaterials.has(mIdx);
    if (!stoppedEarlyForTriangles && !isReferenced) {
      errors.push(`${matLabel} is not referenced by any primitive`);
    }

    const pbr = isPlainObject(mat.pbrMetallicRoughness) ? mat.pbrMetallicRoughness : null;
    if (!pbr) {
      errors.push(`${matLabel} missing pbrMetallicRoughness`);
      continue;
    }

    const resolveSlot = (texRef, slotName, expectedRole) => {
      if (!isPlainObject(texRef) || !isNonNegInt(texRef.index) || texRef.index >= textures.length) {
        errors.push(`${matLabel} missing or invalid ${slotName} texture index`);
        return null;
      }
      const texObj = textures[texRef.index];
      if (!isPlainObject(texObj) || !isNonNegInt(texObj.source) || texObj.source >= images.length) {
        errors.push(`${matLabel} ${slotName} texture ${texRef.index} has invalid image source`);
        return null;
      }
      const imgIdx = texObj.source;
      if (isReferenced) usedImageIndices.add(imgIdx);
      const info = imageInfo[imgIdx];
      if (!info) {
        errors.push(`${matLabel} ${slotName} references unverified image ${imgIdx}`);
        return null;
      }
      if (info.role !== expectedRole) {
        errors.push(`${matLabel} ${slotName} has role '${info.role}', expected '${expectedRole}'`);
        return null;
      }
      return info;
    };

    const albInfo = resolveSlot(pbr.baseColorTexture, 'baseColorTexture', 'albedo');
    const mrInfo = resolveSlot(pbr.metallicRoughnessTexture, 'metallicRoughnessTexture', 'metallic_roughness');
    const nrmInfo = resolveSlot(mat.normalTexture, 'normalTexture', 'normal');

    let boundKitMat = null;
    if (albInfo && mrInfo && nrmInfo) {
      if (albInfo.material !== mrInfo.material || albInfo.material !== nrmInfo.material) {
        errors.push(
          `${matLabel} mixes textures from different kit materials (${albInfo.material}, ${mrInfo.material}, ${nrmInfo.material})`
        );
      } else {
        boundKitMat = albInfo.material;
        if (!allowedMaterialsSet.has(boundKitMat)) {
          errors.push(`${matLabel} binds kit material '${boundKitMat}' which is not in slot allowed_materials`);
        }
      }
    }

    // A.9: Material scalars & manifest-declared extensions
    if (pbr.baseColorFactor !== undefined) {
      if (
        !isFiniteNumberArray(pbr.baseColorFactor, 4) ||
        !pbr.baseColorFactor.every((v) => Math.abs(v - 1) <= UNIT_TOL)
      ) {
        errors.push(`${matLabel} baseColorFactor must be absent or [1,1,1,1]`);
      }
    }
    if (pbr.metallicFactor !== undefined) {
      if (typeof pbr.metallicFactor !== 'number' || !Number.isFinite(pbr.metallicFactor) || Math.abs(pbr.metallicFactor - 1) > UNIT_TOL) {
        errors.push(`${matLabel} metallicFactor must be absent or 1`);
      }
    }
    if (pbr.roughnessFactor !== undefined) {
      if (typeof pbr.roughnessFactor !== 'number' || !Number.isFinite(pbr.roughnessFactor) || Math.abs(pbr.roughnessFactor - 1) > UNIT_TOL) {
        errors.push(`${matLabel} roughnessFactor must be absent or 1`);
      }
    }

    const kitProps = (boundKitMat && isPlainObject(manifestMaterials[boundKitMat]?.properties))
      ? manifestMaterials[boundKitMat].properties
      : {};

    if (mat.emissiveFactor !== undefined) {
      if (!Array.isArray(kitProps.emissive_color)) {
        errors.push(`${matLabel} declares emissiveFactor, which is not permitted by kit material '${boundKitMat || 'unknown'}'`);
      } else if (
        !isFiniteNumberArray(mat.emissiveFactor, 3) ||
        mat.emissiveFactor.some((v, idx) => Math.abs(v - kitProps.emissive_color[idx]) > SCALAR_TOL)
      ) {
        errors.push(`${matLabel} emissiveFactor does not match manifest properties for '${boundKitMat}'`);
      }
    }

    if (mat.extensions !== undefined) {
      if (!isPlainObject(mat.extensions)) {
        errors.push(`${matLabel} extensions must be an object`);
      } else {
        for (const [extName, extVal] of Object.entries(mat.extensions)) {
          if (!ALLOWED_EXTENSIONS.has(extName)) {
            errors.push(`${matLabel} uses disallowed material extension '${extName}'`);
            continue;
          }
          if (!isPlainObject(extVal)) {
            errors.push(`${matLabel} extension '${extName}' must be an object`);
            continue;
          }
          if (extName === 'KHR_materials_emissive_strength') {
            if (typeof kitProps.emissive_strength !== 'number') {
              errors.push(`${matLabel} uses KHR_materials_emissive_strength, which is not declared by '${boundKitMat || 'unknown'}'`);
            } else if (
              typeof extVal.emissiveStrength !== 'number' ||
              !Number.isFinite(extVal.emissiveStrength) ||
              Math.abs(extVal.emissiveStrength - kitProps.emissive_strength) > SCALAR_TOL
            ) {
              errors.push(
                `${matLabel} emissiveStrength (${extVal.emissiveStrength}) does not match manifest (${kitProps.emissive_strength})`
              );
            }
          } else if (extName === 'KHR_materials_clearcoat') {
            if (typeof kitProps.clearcoat !== 'number') {
              errors.push(`${matLabel} uses KHR_materials_clearcoat, which is not declared by '${boundKitMat || 'unknown'}'`);
            } else {
              const expectedRoughness = typeof kitProps.clearcoat_roughness === 'number' ? kitProps.clearcoat_roughness : 0.1;
              if (
                typeof extVal.clearcoatFactor !== 'number' ||
                !Number.isFinite(extVal.clearcoatFactor) ||
                Math.abs(extVal.clearcoatFactor - kitProps.clearcoat) > SCALAR_TOL
              ) {
                errors.push(
                  `${matLabel} clearcoatFactor (${extVal.clearcoatFactor}) does not match manifest (${kitProps.clearcoat})`
                );
              }
              if (
                extVal.clearcoatRoughnessFactor !== undefined &&
                (typeof extVal.clearcoatRoughnessFactor !== 'number' ||
                  !Number.isFinite(extVal.clearcoatRoughnessFactor) ||
                  Math.abs(extVal.clearcoatRoughnessFactor - expectedRoughness) > SCALAR_TOL)
              ) {
                errors.push(
                  `${matLabel} clearcoatRoughnessFactor (${extVal.clearcoatRoughnessFactor}) does not match manifest (${expectedRoughness})`
                );
              }
              for (const k of Object.keys(extVal)) {
                if (k !== 'clearcoatFactor' && k !== 'clearcoatRoughnessFactor') {
                  errors.push(`${matLabel} KHR_materials_clearcoat has disallowed property '${k}'`);
                }
              }
            }
          }
        }
      }
    }
  }

  // A.8: Reject images that no referenced material uses
  if (!stoppedEarlyForTriangles) {
    for (let i = 0; i < images.length; i++) {
      if (!usedImageIndices.has(i)) {
        errors.push(`Image ${i} ('${images[i]?.name || ''}') is not used by any referenced material`);
      }
    }
  }

  // Bounds & triangle count checks
  const sizeX = maxX - minX;
  const sizeY = maxY - minY; // glTF +Y up = height
  const sizeZ = maxZ - minZ;
  const centerX = 0.5 * (minX + maxX);
  const centerZ = 0.5 * (minZ + maxZ);

  if (!stoppedEarlyForTriangles && triangles < limits.min_triangles) {
    errors.push(`Triangle count ${triangles} below slot minimum ${limits.min_triangles}`);
  }
  if (!stoppedEarlyForTriangles && triangles > limits.max_triangles) {
    errors.push(`Triangle count ${triangles} exceeds slot maximum ${limits.max_triangles}`);
  }

  const boundsFinite = [minX, minY, minZ, maxX, maxY, maxZ, sizeX, sizeY, sizeZ, centerX, centerZ].every((v) =>
    Number.isFinite(v)
  );
  if (!boundsFinite) {
    if (!stoppedEarlyForTriangles) {
      errors.push('Computed geometry bounding box is non-finite or empty');
    }
  } else {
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
    bbox_gltf_yup: boundsFinite
      ? {
          min: [+minX.toFixed(4), +minY.toFixed(4), +minZ.toFixed(4)],
          max: [+maxX.toFixed(4), +maxY.toFixed(4), +maxZ.toFixed(4)],
          size: [+sizeX.toFixed(4), +sizeY.toFixed(4), +sizeZ.toFixed(4)],
        }
      : null,
  };

  return {
    status: errors.length === 0 ? 'ACCEPTED' : 'REJECTED',
    slot: slotId,
    errors,
    warnings,
    metrics,
  };
}

export function checkPropBundle(partDirInput, options = {}) {
  let slotId = 'unknown';
  try {
    if (options && options.slot !== undefined) {
      slotId = String(options.slot);
    } else if (typeof partDirInput === 'string' && partDirInput.length > 0) {
      slotId = basename(resolve(partDirInput));
    }
    return checkPropBundleInner(partDirInput, slotId);
  } catch (err) {
    return {
      status: 'REJECTED',
      slot: slotId,
      errors: [`Unexpected checker error: ${err?.message || String(err)}`],
      warnings: [],
      metrics: {},
    };
  }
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
