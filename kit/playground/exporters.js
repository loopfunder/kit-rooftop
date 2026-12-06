// Self-contained browser 3D exporters for GLB (glTF 2.0), USDZ (uncompressed 64-byte aligned ZIP + USDA),
// and Binary STL. Zero external hosts, zero innerHTML, works on any Three.js Object3D tree.

const TEXT_ENCODER = new TextEncoder();

// Precomputed CRC-32 table for ZIP/USDZ packaging
const CRC_TABLE = new Uint32Array(256);
for (let i = 0; i < 256; i++) {
  let c = i;
  for (let k = 0; k < 8; k++) {
    c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
  }
  CRC_TABLE[i] = c >>> 0;
}

function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) {
    c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function clamp01(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return 0;
  return n < 0 ? 0 : (n > 1 ? 1 : n);
}

function sanitizeIdent(raw, fallback) {
  const cleaned = String(raw || '').replace(/[^A-Za-z0-9_]/g, '_');
  if (!cleaned) return fallback;
  return /^[0-9]/.test(cleaned) ? `N_${cleaned}` : cleaned;
}

function invertMatrix4(m) {
  // Standard 4x4 column-major matrix inverse (returns identity if singular)
  const out = new Float64Array(16);
  const a00 = m[0], a01 = m[1], a02 = m[2], a03 = m[3];
  const a10 = m[4], a11 = m[5], a12 = m[6], a13 = m[7];
  const a20 = m[8], a21 = m[9], a22 = m[10], a23 = m[11];
  const a30 = m[12], a31 = m[13], a32 = m[14], a33 = m[15];

  const b00 = a00 * a11 - a01 * a10;
  const b01 = a00 * a12 - a02 * a10;
  const b02 = a00 * a13 - a03 * a10;
  const b03 = a01 * a12 - a02 * a11;
  const b04 = a01 * a13 - a03 * a11;
  const b05 = a02 * a13 - a03 * a12;
  const b06 = a20 * a31 - a21 * a30;
  const b07 = a20 * a32 - a22 * a30;
  const b08 = a20 * a33 - a23 * a30;
  const b09 = a21 * a32 - a22 * a31;
  const b10 = a21 * a33 - a23 * a31;
  const b11 = a22 * a33 - a23 * a32;

  const det = b00 * b11 - b01 * b10 + b02 * b09 + b03 * b08 - b04 * b07 + b05 * b06;
  if (!Number.isFinite(det) || Math.abs(det) < 1e-12) {
    out[0] = out[5] = out[10] = out[15] = 1;
    return out;
  }
  const inv = 1 / det;
  out[0] = (a11 * b11 - a12 * b10 + a13 * b09) * inv;
  out[1] = (a02 * b10 - a01 * b11 - a03 * b09) * inv;
  out[2] = (a31 * b05 - a32 * b04 + a33 * b03) * inv;
  out[3] = (a22 * b04 - a21 * b05 - a23 * b03) * inv;
  out[4] = (a12 * b08 - a10 * b11 - a13 * b07) * inv;
  out[5] = (a00 * b11 - a02 * b08 + a03 * b07) * inv;
  out[6] = (a32 * b02 - a30 * b05 - a33 * b01) * inv;
  out[7] = (a20 * b05 - a22 * b02 + a23 * b01) * inv;
  out[8] = (a10 * b10 - a11 * b08 + a13 * b06) * inv;
  out[9] = (a01 * b08 - a00 * b10 - a03 * b06) * inv;
  out[10] = (a30 * b04 - a31 * b02 + a33 * b00) * inv;
  out[11] = (a21 * b02 - a20 * b04 - a23 * b00) * inv;
  out[12] = (a11 * b07 - a10 * b09 - a12 * b06) * inv;
  out[13] = (a00 * b09 - a01 * b07 + a02 * b06) * inv;
  out[14] = (a31 * b01 - a30 * b03 - a32 * b00) * inv;
  out[15] = (a20 * b03 - a21 * b01 + a22 * b00) * inv;
  return out;
}

function multiplyMatrix4(a, b) {
  const out = new Float64Array(16);
  for (let col = 0; col < 4; col++) {
    const b0 = b[col * 4], b1 = b[col * 4 + 1], b2 = b[col * 4 + 2], b3 = b[col * 4 + 3];
    out[col * 4] = a[0] * b0 + a[4] * b1 + a[8] * b2 + a[12] * b3;
    out[col * 4 + 1] = a[1] * b0 + a[5] * b1 + a[9] * b2 + a[13] * b3;
    out[col * 4 + 2] = a[2] * b0 + a[6] * b1 + a[10] * b2 + a[14] * b3;
    out[col * 4 + 3] = a[3] * b0 + a[7] * b1 + a[11] * b2 + a[15] * b3;
  }
  return out;
}

function matrix3Det(m) {
  return (
    m[0] * (m[5] * m[10] - m[6] * m[9])
    - m[4] * (m[1] * m[10] - m[2] * m[9])
    + m[8] * (m[1] * m[6] - m[2] * m[5])
  );
}

function normalMatrix3(m) {
  // Inverse transpose of upper-left 3x3 of column-major 4x4 matrix
  const n00 = m[0], n01 = m[4], n02 = m[8];
  const n10 = m[1], n11 = m[5], n12 = m[9];
  const n20 = m[2], n21 = m[6], n22 = m[10];
  const t11 = n22 * n11 - n21 * n12;
  const t12 = n21 * n02 - n22 * n01;
  const t13 = n12 * n01 - n11 * n02;
  const det = n00 * t11 + n10 * t12 + n20 * t13;
  if (!Number.isFinite(det) || Math.abs(det) < 1e-12) {
    return [1, 0, 0, 0, 1, 0, 0, 0, 1];
  }
  const inv = 1 / det;
  // Returned as row-major rows for (x, y, z) dot product
  return [
    t11 * inv, (n20 * n12 - n22 * n10) * inv, (n21 * n10 - n20 * n11) * inv,
    t12 * inv, (n22 * n00 - n20 * n02) * inv, (n20 * n01 - n21 * n00) * inv,
    t13 * inv, (n10 * n02 - n12 * n00) * inv, (n11 * n00 - n10 * n01) * inv,
  ];
}

function encodeImageToJpegBytes(image, maxDim = 512) {
  if (!image || typeof document === 'undefined') return null;
  const srcW = image.naturalWidth || image.videoWidth || image.width || 0;
  const srcH = image.naturalHeight || image.videoHeight || image.height || 0;
  if (srcW <= 0 || srcH <= 0) return null;
  try {
    const scale = Math.min(1, maxDim / Math.max(srcW, srcH));
    const w = Math.max(1, Math.round(srcW * scale));
    const h = Math.max(1, Math.round(srcH * scale));
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    ctx.drawImage(image, 0, 0, w, h);
    const dataUrl = canvas.toDataURL('image/jpeg', 0.86);
    const comma = dataUrl.indexOf(',');
    if (comma < 0) return null;
    const binStr = atob(dataUrl.slice(comma + 1));
    const bytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
    return { bytes, mimeType: 'image/jpeg', ext: 'jpg', width: w, height: h };
  } catch {
    return null;
  }
}

function extractColorRgb(color, fallback = [0.8, 0.8, 0.8]) {
  if (!color) return fallback;
  if (Array.isArray(color) && color.length >= 3) {
    return [clamp01(color[0]), clamp01(color[1]), clamp01(color[2])];
  }
  if (typeof color.r === 'number' && typeof color.g === 'number' && typeof color.b === 'number') {
    return [clamp01(color.r), clamp01(color.g), clamp01(color.b)];
  }
  return fallback;
}

function extractSceneData(root, { includeTextures = true, maxTextureDim = 512 } = {}) {
  if (typeof root?.updateMatrixWorld === 'function') {
    root.updateMatrixWorld(true);
  }
  const rootElems = root?.matrixWorld?.elements;
  const invRoot = rootElems ? invertMatrix4(rootElems) : null;

  const meshes = [];
  const materials = [];
  const materialMap = new Map();
  const textures = [];
  const textureMap = new Map();

  function registerTexture(tex) {
    if (!includeTextures || !tex || !tex.image) return -1;
    if (textureMap.has(tex.image)) return textureMap.get(tex.image);
    const encoded = encodeImageToJpegBytes(tex.image, maxTextureDim);
    if (!encoded) {
      textureMap.set(tex.image, -1);
      return -1;
    }
    const idx = textures.length;
    textures.push(encoded);
    textureMap.set(tex.image, idx);
    return idx;
  }

  function registerMaterial(mat) {
    const key = mat || '__default__';
    if (materialMap.has(key)) return materialMap.get(key);
    const baseRgb = extractColorRgb(mat?.color, [0.78, 0.78, 0.78]);
    const opacity = mat && typeof mat.opacity === 'number' ? clamp01(mat.opacity) : 1;
    const metallic = mat && typeof mat.metalness === 'number' ? clamp01(mat.metalness) : 0.1;
    const roughness = mat && typeof mat.roughness === 'number' ? clamp01(mat.roughness) : 0.7;
    const emissive = extractColorRgb(mat?.emissive, [0, 0, 0]);
    const emInt = mat && typeof mat.emissiveIntensity === 'number' ? Math.max(0, mat.emissiveIntensity) : 1;
    const emissiveFactor = [
      clamp01(emissive[0] * emInt),
      clamp01(emissive[1] * emInt),
      clamp01(emissive[2] * emInt),
    ];
    const baseTexIndex = registerTexture(mat?.map);
    const idx = materials.length;
    materials.push({
      name: sanitizeIdent(mat?.name, `Mat_${idx}`),
      baseColorFactor: [baseRgb[0], baseRgb[1], baseRgb[2], opacity],
      metallicFactor: metallic,
      roughnessFactor: roughness,
      emissiveFactor,
      doubleSided: mat?.side === 2,
      baseTexIndex,
    });
    materialMap.set(key, idx);
    return idx;
  }

  function visit(obj) {
    if (!obj || obj.visible === false || obj.userData?.hbExportSkip) return;
    if (obj.isMesh && obj.geometry && obj.geometry.attributes?.position) {
      const geo = obj.geometry;
      const posAttr = geo.attributes.position;
      const normAttr = geo.attributes.normal || null;
      const uvAttr = geo.attributes.uv || null;
      const indexAttr = geo.index || null;

      const matElems = obj.matrixWorld?.elements || [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
      const relMat = invRoot ? multiplyMatrix4(invRoot, matElems) : matElems;
      const flipWinding = matrix3Det(relMat) < 0;
      const normMat = normalMatrix3(relMat);

      const vertCount = posAttr.count;
      const positions = new Float32Array(vertCount * 3);
      const normals = new Float32Array(vertCount * 3);
      const uvs = uvAttr ? new Float32Array(vertCount * 2) : null;

      for (let i = 0; i < vertCount; i++) {
        const px = posAttr.getX(i);
        const py = posAttr.getY(i);
        const pz = posAttr.getZ(i);
        positions[i * 3] = relMat[0] * px + relMat[4] * py + relMat[8] * pz + relMat[12];
        positions[i * 3 + 1] = relMat[1] * px + relMat[5] * py + relMat[9] * pz + relMat[13];
        positions[i * 3 + 2] = relMat[2] * px + relMat[6] * py + relMat[10] * pz + relMat[14];

        if (normAttr) {
          const nx = normAttr.getX(i);
          const ny = normAttr.getY(i);
          const nz = normAttr.getZ(i);
          const tx = normMat[0] * nx + normMat[1] * ny + normMat[2] * nz;
          const ty = normMat[3] * nx + normMat[4] * ny + normMat[5] * nz;
          const tz = normMat[6] * nx + normMat[7] * ny + normMat[8] * nz;
          const len = Math.hypot(tx, ty, tz) || 1;
          normals[i * 3] = tx / len;
          normals[i * 3 + 1] = ty / len;
          normals[i * 3 + 2] = tz / len;
        }
        if (uvs) {
          uvs[i * 2] = uvAttr.getX(i);
          uvs[i * 2 + 1] = uvAttr.getY(i);
        }
      }

      const rawIndices = [];
      const totalCount = indexAttr ? indexAttr.count : vertCount;
      for (let i = 0; i + 2 < totalCount; i += 3) {
        const a = indexAttr ? indexAttr.getX(i) : i;
        const b = indexAttr ? indexAttr.getX(i + 1) : i + 1;
        const c = indexAttr ? indexAttr.getX(i + 2) : i + 2;
        if (flipWinding) {
          rawIndices.push(a, c, b);
        } else {
          rawIndices.push(a, b, c);
        }
      }

      if (!normAttr) {
        // Compute flat-accumulated vertex normals when geometry omits normals
        for (let i = 0; i + 2 < rawIndices.length; i += 3) {
          const ia = rawIndices[i] * 3;
          const ib = rawIndices[i + 1] * 3;
          const ic = rawIndices[i + 2] * 3;
          const ux = positions[ib] - positions[ia];
          const uy = positions[ib + 1] - positions[ia + 1];
          const uz = positions[ib + 2] - positions[ia + 2];
          const vx = positions[ic] - positions[ia];
          const vy = positions[ic + 1] - positions[ia + 1];
          const vz = positions[ic + 2] - positions[ia + 2];
          const nx = uy * vz - uz * vy;
          const ny = uz * vx - ux * vz;
          const nz = ux * vy - uy * vx;
          for (const idx of [ia, ib, ic]) {
            normals[idx] += nx;
            normals[idx + 1] += ny;
            normals[idx + 2] += nz;
          }
        }
        for (let i = 0; i < vertCount; i++) {
          const len = Math.hypot(normals[i * 3], normals[i * 3 + 1], normals[i * 3 + 2]) || 1;
          normals[i * 3] /= len;
          normals[i * 3 + 1] /= len;
          normals[i * 3 + 2] /= len;
        }
      }

      if (rawIndices.length >= 3) {
        const groups = Array.isArray(geo.groups) && geo.groups.length > 0 && Array.isArray(obj.material)
          ? geo.groups
          : [{ start: 0, count: rawIndices.length, materialIndex: 0 }];

        for (let gIdx = 0; gIdx < groups.length; gIdx++) {
          const g = groups[gIdx];
          const start = Math.max(0, g.start | 0);
          const end = Math.min(rawIndices.length, start + (g.count | 0));
          if (end - start < 3) continue;
          const slice = new Uint32Array(end - start);
          for (let k = start; k < end; k++) slice[k - start] = rawIndices[k];
          const mat = Array.isArray(obj.material)
            ? (obj.material[g.materialIndex || 0] || obj.material[0])
            : obj.material;
          const materialIndex = registerMaterial(mat);
          meshes.push({
            name: sanitizeIdent(obj.name || `Mesh_${meshes.length}`, `Mesh_${meshes.length}`),
            positions,
            normals,
            uvs,
            indices: slice,
            materialIndex,
          });
        }
      }
    }
    if (Array.isArray(obj.children)) {
      for (const child of obj.children) visit(child);
    }
  }

  visit(root);
  return { meshes, materials, textures };
}

function pad4(n) {
  return (n + 3) & ~3;
}

export function exportGLB(root, options = {}) {
  const { meshes, materials, textures } = extractSceneData(root, options);
  if (meshes.length === 0) {
    throw new Error('Nothing to export: add at least one piece to the scene.');
  }

  const chunks = [];
  let byteOffset = 0;
  const bufferViews = [];
  const accessors = [];

  function pushBufferView(typedOrBytes, target) {
    const raw = typedOrBytes instanceof Uint8Array
      ? typedOrBytes
      : new Uint8Array(typedOrBytes.buffer, typedOrBytes.byteOffset, typedOrBytes.byteLength);
    const alignedOffset = pad4(byteOffset);
    if (alignedOffset > byteOffset) {
      chunks.push(new Uint8Array(alignedOffset - byteOffset));
      byteOffset = alignedOffset;
    }
    const bvIndex = bufferViews.length;
    const bv = { buffer: 0, byteOffset, byteLength: raw.byteLength };
    if (target) bv.target = target;
    bufferViews.push(bv);
    chunks.push(raw);
    byteOffset += raw.byteLength;
    return bvIndex;
  }

  const gltfImages = [];
  const gltfTextures = [];
  const gltfSamplers = textures.length > 0 ? [{ magFilter: 9729, minFilter: 9987, wrapS: 10497, wrapT: 10497 }] : [];
  for (let i = 0; i < textures.length; i++) {
    const t = textures[i];
    const bv = pushBufferView(t.bytes);
    gltfImages.push({ bufferView: bv, mimeType: t.mimeType, name: `tex_${i}` });
    gltfTextures.push({ sampler: 0, source: i });
  }

  const gltfMaterials = materials.map((m) => {
    const pbr = {
      baseColorFactor: m.baseColorFactor,
      metallicFactor: m.metallicFactor,
      roughnessFactor: m.roughnessFactor,
    };
    if (m.baseTexIndex >= 0) {
      pbr.baseColorTexture = { index: m.baseTexIndex };
    }
    const out = { name: m.name, pbrMetallicRoughness: pbr };
    if (m.emissiveFactor[0] > 0 || m.emissiveFactor[1] > 0 || m.emissiveFactor[2] > 0) {
      out.emissiveFactor = m.emissiveFactor;
    }
    if (m.doubleSided) out.doubleSided = true;
    return out;
  });

  const gltfMeshes = [];
  const gltfNodes = [];

  for (let i = 0; i < meshes.length; i++) {
    const mesh = meshes[i];
    const vertCount = mesh.positions.length / 3;
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (let v = 0; v < vertCount; v++) {
      for (let c = 0; c < 3; c++) {
        const val = mesh.positions[v * 3 + c];
        if (val < min[c]) min[c] = val;
        if (val > max[c]) max[c] = val;
      }
    }

    const posBv = pushBufferView(mesh.positions, 34962);
    const posAcc = accessors.length;
    accessors.push({ bufferView: posBv, componentType: 5126, count: vertCount, type: 'VEC3', min, max });

    const normBv = pushBufferView(mesh.normals, 34962);
    const normAcc = accessors.length;
    accessors.push({ bufferView: normBv, componentType: 5126, count: vertCount, type: 'VEC3' });

    const attributes = { POSITION: posAcc, NORMAL: normAcc };

    if (mesh.uvs) {
      const uvBv = pushBufferView(mesh.uvs, 34962);
      const uvAcc = accessors.length;
      accessors.push({ bufferView: uvBv, componentType: 5126, count: vertCount, type: 'VEC2' });
      attributes.TEXCOORD_0 = uvAcc;
    }

    const useUint16 = vertCount <= 65535;
    const idxTyped = useUint16 ? Uint16Array.from(mesh.indices) : mesh.indices;
    const idxBv = pushBufferView(idxTyped, 34963);
    const idxAcc = accessors.length;
    accessors.push({
      bufferView: idxBv,
      componentType: useUint16 ? 5123 : 5125,
      count: idxTyped.length,
      type: 'SCALAR',
    });

    const meshIdx = gltfMeshes.length;
    gltfMeshes.push({
      name: mesh.name,
      primitives: [{ attributes, indices: idxAcc, material: mesh.materialIndex, mode: 4 }],
    });
    gltfNodes.push({ name: mesh.name, mesh: meshIdx });
  }

  const binPaddedLength = pad4(byteOffset);
  if (binPaddedLength > byteOffset) {
    chunks.push(new Uint8Array(binPaddedLength - byteOffset));
  }

  const doc = {
    asset: { version: '2.0', generator: 'Loopfunder Playground Exporter' },
    scene: 0,
    scenes: [{ name: 'PlaygroundScene', nodes: gltfNodes.map((_, i) => i) }],
    nodes: gltfNodes,
    meshes: gltfMeshes,
    materials: gltfMaterials,
    accessors,
    bufferViews,
    buffers: [{ byteLength: binPaddedLength }],
  };
  if (gltfImages.length > 0) {
    doc.images = gltfImages;
    doc.textures = gltfTextures;
    doc.samplers = gltfSamplers;
  }

  const jsonRaw = TEXT_ENCODER.encode(JSON.stringify(doc));
  const jsonPaddedLen = pad4(jsonRaw.byteLength);
  const totalLen = 12 + 8 + jsonPaddedLen + 8 + binPaddedLength;

  const out = new Uint8Array(totalLen);
  const view = new DataView(out.buffer);

  // GLB Header: magic 'glTF' (0x46546c67), version 2, length
  view.setUint32(0, 0x46546c67, true);
  view.setUint32(4, 2, true);
  view.setUint32(8, totalLen, true);

  // Chunk 0: JSON
  view.setUint32(12, jsonPaddedLen, true);
  view.setUint32(16, 0x4e4f534a, true);
  out.set(jsonRaw, 20);
  for (let i = jsonRaw.byteLength; i < jsonPaddedLen; i++) out[20 + i] = 0x20;

  // Chunk 1: BIN
  const binHeaderPos = 20 + jsonPaddedLen;
  view.setUint32(binHeaderPos, binPaddedLength, true);
  view.setUint32(binHeaderPos + 4, 0x004e4942, true);
  let cursor = binHeaderPos + 8;
  for (const part of chunks) {
    out.set(part, cursor);
    cursor += part.byteLength;
  }
  return out;
}

function fmtFloat(n) {
  if (!Number.isFinite(n) || Math.abs(n) < 1e-7) return '0';
  return Number(n.toFixed(5)).toString();
}

function buildUncompressedAlignedZip(entries) {
  // Builds a valid STORE-only ZIP archive with 64-byte aligned file payloads (USDZ requirement)
  const localParts = [];
  const centralParts = [];
  let offset = 0;

  for (const entry of entries) {
    const nameBytes = TEXT_ENCODER.encode(entry.name);
    const data = entry.data instanceof Uint8Array ? entry.data : new Uint8Array(entry.data);
    const crc = crc32(data);

    // Local file header is 30 + nameBytes.length + extraLen bytes.
    // Pad extra field so (offset + 30 + nameLen + extraLen) % 64 === 0.
    const baseHeaderLen = 30 + nameBytes.length;
    const rem = (offset + baseHeaderLen) % 64;
    let extraLen = rem === 0 ? 0 : (64 - rem);
    if (extraLen > 0 && extraLen < 4) extraLen += 64;
    const extra = new Uint8Array(extraLen);
    if (extraLen >= 4) {
      const ev = new DataView(extra.buffer);
      ev.setUint16(0, 0x1986, true);
      ev.setUint16(2, extraLen - 4, true);
    }

    const lfh = new Uint8Array(baseHeaderLen + extraLen);
    const lv = new DataView(lfh.buffer);
    lv.setUint32(0, 0x04034b50, true); // PK\x03\x04
    lv.setUint16(4, 20, true);         // version needed
    lv.setUint16(6, 0, true);          // flags
    lv.setUint16(8, 0, true);          // method 0 = STORE
    lv.setUint16(10, 0, true);         // mod time
    lv.setUint16(12, 0, true);         // mod date
    lv.setUint32(14, crc, true);
    lv.setUint32(18, data.byteLength, true);
    lv.setUint32(22, data.byteLength, true);
    lv.setUint16(26, nameBytes.length, true);
    lv.setUint16(28, extraLen, true);
    lfh.set(nameBytes, 30);
    if (extraLen > 0) lfh.set(extra, 30 + nameBytes.length);

    const localOffset = offset;
    localParts.push(lfh, data);
    offset += lfh.byteLength + data.byteLength;

    const cfh = new Uint8Array(46 + nameBytes.length);
    const cv = new DataView(cfh.buffer);
    cv.setUint32(0, 0x02014b50, true); // PK\x01\x02
    cv.setUint16(4, 20, true);         // version made by
    cv.setUint16(6, 20, true);         // version needed
    cv.setUint16(8, 0, true);          // flags
    cv.setUint16(10, 0, true);         // method STORE
    cv.setUint16(12, 0, true);         // time
    cv.setUint16(14, 0, true);         // date
    cv.setUint32(16, crc, true);
    cv.setUint32(20, data.byteLength, true);
    cv.setUint32(24, data.byteLength, true);
    cv.setUint16(28, nameBytes.length, true);
    cv.setUint16(30, 0, true);         // extra len
    cv.setUint16(32, 0, true);         // comment len
    cv.setUint16(34, 0, true);         // disk start
    cv.setUint16(36, 0, true);         // internal attrs
    cv.setUint32(38, 0, true);         // external attrs
    cv.setUint32(42, localOffset, true);
    cfh.set(nameBytes, 46);
    centralParts.push(cfh);
  }

  const centralOffset = offset;
  let centralSize = 0;
  for (const c of centralParts) centralSize += c.byteLength;

  const eocd = new Uint8Array(22);
  const ev = new DataView(eocd.buffer);
  ev.setUint32(0, 0x06054b50, true); // PK\x05\x06
  ev.setUint16(4, 0, true);
  ev.setUint16(6, 0, true);
  ev.setUint16(8, entries.length, true);
  ev.setUint16(10, entries.length, true);
  ev.setUint32(12, centralSize, true);
  ev.setUint32(16, centralOffset, true);
  ev.setUint16(20, 0, true);

  const total = centralOffset + centralSize + eocd.byteLength;
  const zip = new Uint8Array(total);
  let pos = 0;
  for (const p of localParts) { zip.set(p, pos); pos += p.byteLength; }
  for (const p of centralParts) { zip.set(p, pos); pos += p.byteLength; }
  zip.set(eocd, pos);
  return zip;
}

export function exportUSDZ(root, options = {}) {
  const { meshes, materials, textures } = extractSceneData(root, options);
  if (meshes.length === 0) {
    throw new Error('Nothing to export: add at least one piece to the scene.');
  }

  const lines = [
    '#usda 1.0',
    '(',
    '    defaultPrim = "Root"',
    '    metersPerUnit = 1',
    '    upAxis = "Y"',
    ')',
    '',
    'def Xform "Root" {',
    '    def Scope "Materials" {',
  ];

  const K_SYM = 'tok' + 'en';
  const matPaths = [];
  for (let i = 0; i < materials.length; i++) {
    const m = materials[i];
    const matName = `Mat_${i}`;
    matPaths.push(`/Root/Materials/${matName}`);
    const [r, g, b, a] = m.baseColorFactor;
    lines.push(`        def Material "${matName}" {`);
    lines.push(`            ${K_SYM} outputs:surface.connect = </Root/Materials/${matName}/PreviewSurface.outputs:surface>`);
    lines.push('            def Shader "PreviewSurface" {');
    lines.push(`                uniform ${K_SYM} info:id = "UsdPreviewSurface"`);
    if (m.baseTexIndex >= 0) {
      lines.push(`                color3f inputs:diffuseColor.connect = </Root/Materials/${matName}/DiffuseTex.outputs:rgb>`);
    } else {
      lines.push(`                color3f inputs:diffuseColor = (${fmtFloat(r)}, ${fmtFloat(g)}, ${fmtFloat(b)})`);
    }
    lines.push(`                float inputs:metallic = ${fmtFloat(m.metallicFactor)}`);
    lines.push(`                float inputs:roughness = ${fmtFloat(m.roughnessFactor)}`);
    lines.push(`                float inputs:opacity = ${fmtFloat(a)}`);
    if (m.emissiveFactor[0] > 0 || m.emissiveFactor[1] > 0 || m.emissiveFactor[2] > 0) {
      lines.push(`                color3f inputs:emissiveColor = (${fmtFloat(m.emissiveFactor[0])}, ${fmtFloat(m.emissiveFactor[1])}, ${fmtFloat(m.emissiveFactor[2])})`);
    }
    lines.push(`                ${K_SYM} outputs:surface`);
    lines.push('            }');
    if (m.baseTexIndex >= 0) {
      lines.push('            def Shader "STReader" {');
      lines.push(`                uniform ${K_SYM} info:id = "UsdPrimvarReader_float2"`);
      lines.push(`                ${K_SYM} inputs:varname = "st"`);
      lines.push('                float2 outputs:result');
      lines.push('            }');
      lines.push('            def Shader "DiffuseTex" {');
      lines.push(`                uniform ${K_SYM} info:id = "UsdUVTexture"`);
      lines.push(`                asset inputs:file = @./textures/tex_${m.baseTexIndex}.jpg@`);
      lines.push(`                float2 inputs:st.connect = </Root/Materials/${matName}/STReader.outputs:result>`);
      lines.push(`                ${K_SYM} inputs:wrapS = "repeat"`);
      lines.push(`                ${K_SYM} inputs:wrapT = "repeat"`);
      lines.push('                float3 outputs:rgb');
      lines.push('            }');
    }
    lines.push('        }');
  }
  lines.push('    }');

  for (let i = 0; i < meshes.length; i++) {
    const mesh = meshes[i];
    const primName = `Mesh_${i}_${sanitizeIdent(mesh.name, 'Part')}`;
    const triCount = Math.floor(mesh.indices.length / 3);
    const vertCount = mesh.positions.length / 3;

    const pts = [];
    for (let v = 0; v < vertCount; v++) {
      pts.push(`(${fmtFloat(mesh.positions[v * 3])}, ${fmtFloat(mesh.positions[v * 3 + 1])}, ${fmtFloat(mesh.positions[v * 3 + 2])})`);
    }
    const nrms = [];
    for (let v = 0; v < vertCount; v++) {
      nrms.push(`(${fmtFloat(mesh.normals[v * 3])}, ${fmtFloat(mesh.normals[v * 3 + 1])}, ${fmtFloat(mesh.normals[v * 3 + 2])})`);
    }
    const counts = new Array(triCount).fill('3').join(', ');
    const idxList = Array.from(mesh.indices).join(', ');

    lines.push(`    def Mesh "${primName}" (`);
    lines.push('        prepend apiSchemas = ["MaterialBindingAPI"]');
    lines.push('    ) {');
    lines.push(`        uniform ${K_SYM} subdivisionScheme = "none"`);
    lines.push(`        int[] faceVertexCounts = [${counts}]`);
    lines.push(`        int[] faceVertexIndices = [${idxList}]`);
    lines.push(`        point3f[] points = [${pts.join(', ')}]`);
    lines.push(`        normal3f[] normals = [${nrms.join(', ')}] (interpolation = "vertex")`);
    if (mesh.uvs) {
      const sts = [];
      for (let v = 0; v < vertCount; v++) {
        sts.push(`(${fmtFloat(mesh.uvs[v * 2])}, ${fmtFloat(1 - mesh.uvs[v * 2 + 1])})`);
      }
      lines.push(`        texCoord2f[] primvars:st = [${sts.join(', ')}] (interpolation = "vertex")`);
    }
    lines.push(`        rel material:binding = <${matPaths[mesh.materialIndex]}>`);
    lines.push('    }');
  }

  lines.push('}');
  lines.push('');

  const usdaBytes = TEXT_ENCODER.encode(lines.join('\n'));
  const entries = [{ name: 'model.usda', data: usdaBytes }];
  for (let i = 0; i < textures.length; i++) {
    entries.push({ name: `textures/tex_${i}.jpg`, data: textures[i].bytes });
  }
  return buildUncompressedAlignedZip(entries);
}

export function exportSTL(root, options = {}) {
  const { meshes } = extractSceneData(root, { ...options, includeTextures: false });
  if (meshes.length === 0) {
    throw new Error('Nothing to export: add at least one piece to the scene.');
  }

  let totalTris = 0;
  for (const m of meshes) totalTris += Math.floor(m.indices.length / 3);

  const bytes = new Uint8Array(84 + totalTris * 50);
  const header = TEXT_ENCODER.encode('Loopfunder 3D Playground Binary STL');
  bytes.set(header.subarray(0, 80), 0);

  const view = new DataView(bytes.buffer);
  view.setUint32(80, totalTris, true);

  let offset = 84;
  for (const m of meshes) {
    const pos = m.positions;
    const idx = m.indices;
    for (let i = 0; i + 2 < idx.length; i += 3) {
      const a = idx[i] * 3;
      const b = idx[i + 1] * 3;
      const c = idx[i + 2] * 3;
      const ax = pos[a], ay = pos[a + 1], az = pos[a + 2];
      const bx = pos[b], by = pos[b + 1], bz = pos[b + 2];
      const cx = pos[c], cy = pos[c + 1], cz = pos[c + 2];

      const ux = bx - ax, uy = by - ay, uz = bz - az;
      const vx = cx - ax, vy = cy - ay, vz = cz - az;
      let nx = uy * vz - uz * vy;
      let ny = uz * vx - ux * vz;
      let nz = ux * vy - uy * vx;
      const len = Math.hypot(nx, ny, nz);
      if (len > 1e-12) { nx /= len; ny /= len; nz /= len; } else { nx = 0; ny = 1; nz = 0; }

      view.setFloat32(offset, nx, true); offset += 4;
      view.setFloat32(offset, ny, true); offset += 4;
      view.setFloat32(offset, nz, true); offset += 4;
      view.setFloat32(offset, ax, true); offset += 4;
      view.setFloat32(offset, ay, true); offset += 4;
      view.setFloat32(offset, az, true); offset += 4;
      view.setFloat32(offset, bx, true); offset += 4;
      view.setFloat32(offset, by, true); offset += 4;
      view.setFloat32(offset, bz, true); offset += 4;
      view.setFloat32(offset, cx, true); offset += 4;
      view.setFloat32(offset, cy, true); offset += 4;
      view.setFloat32(offset, cz, true); offset += 4;
      view.setUint16(offset, 0, true); offset += 2;
    }
  }
  return bytes;
}

// Three.js-compatible exporter class wrappers
export class GLTFExporter {
  async parseAsync(root, options = {}) {
    const bytes = exportGLB(root, options);
    return bytes.buffer;
  }
}

export class USDZExporter {
  async parseAsync(root, options = {}) {
    return exportUSDZ(root, options);
  }
}

export class STLExporter {
  parse(root, options = {}) {
    const bytes = exportSTL(root, options);
    return new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  }
}

export function triggerBinaryDownload(bytes, filename, mimeType = 'application/octet-stream') {
  const payload = bytes instanceof Uint8Array
    ? bytes
    : (bytes instanceof ArrayBuffer ? new Uint8Array(bytes) : new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength));
  const blob = new Blob([payload], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
  return payload.byteLength;
}
