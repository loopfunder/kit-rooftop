import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  DECK_BOUNDS,
  STARTER_PRESET,
  boxesOverlapXZ,
  clampToDeck,
  computeStackedY,
  findOpenDeckSpot,
  normalizeDeg,
  parseSizeString,
  propAABB,
  stackOnTarget,
} from '../kit/playground/math.js';
import {
  GLTFExporter,
  STLExporter,
  USDZExporter,
  exportGLB,
  exportSTL,
  exportUSDZ,
} from '../kit/playground/exporters.js';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');

function makeFakeCubeMesh(name = 'test_box', tx = 0, ty = 0, tz = 0) {
  // Unit cube (8 verts, 12 triangles)
  const verts = new Float32Array([
    -0.5, 0, -0.5,  0.5, 0, -0.5,  0.5, 1, -0.5, -0.5, 1, -0.5,
    -0.5, 0,  0.5,  0.5, 0,  0.5,  0.5, 1,  0.5, -0.5, 1,  0.5,
  ]);
  const indices = new Uint16Array([
    0, 1, 2,  0, 2, 3,
    4, 6, 5,  4, 7, 6,
    0, 4, 5,  0, 5, 1,
    3, 2, 6,  3, 6, 7,
    1, 5, 6,  1, 6, 2,
    0, 3, 7,  0, 7, 4,
  ]);
  return {
    name,
    visible: true,
    isMesh: true,
    matrixWorld: {
      elements: [
        1, 0, 0, 0,
        0, 1, 0, 0,
        0, 0, 1, 0,
        tx, ty, tz, 1,
      ],
    },
    geometry: {
      attributes: {
        position: {
          count: 8,
          getX: (i) => verts[i * 3],
          getY: (i) => verts[i * 3 + 1],
          getZ: (i) => verts[i * 3 + 2],
        },
      },
      index: {
        count: indices.length,
        getX: (i) => indices[i],
      },
    },
    material: {
      name: 'galvanized_steel',
      color: { r: 0.65, g: 0.68, b: 0.72 },
      metalness: 0.7,
      roughness: 0.35,
    },
    children: [],
  };
}

test('propAABB computes exact axis-aligned footprint under 0 and 90 degree rotations', () => {
  const b0 = propAABB({ x: 1, y: 0, z: 2, size: [2.5, 1.7, 1.4], rotDeg: 0 });
  assert.ok(Math.abs(b0.width - 2.5) < 1e-6);
  assert.ok(Math.abs(b0.depth - 1.4) < 1e-6);
  assert.ok(Math.abs(b0.maxY - 1.7) < 1e-6);

  const b90 = propAABB({ x: 1, y: 0, z: 2, size: [2.5, 1.7, 1.4], rotDeg: 90 });
  assert.ok(Math.abs(b90.width - 1.4) < 1e-6);
  assert.ok(Math.abs(b90.depth - 2.5) < 1e-6);
});

test('clampToDeck keeps rotated props strictly inside the parapet interior', () => {
  const clamped = clampToDeck(12.0, -9.0, [2.4, 4.7, 2.4], 0, DECK_BOUNDS);
  const box = propAABB({ x: clamped.x, y: 0, z: clamped.z, size: [2.4, 4.7, 2.4], rotDeg: 0 });
  assert.ok(box.maxX <= DECK_BOUNDS.maxX + 1e-6);
  assert.ok(box.minZ >= DECK_BOUNDS.minZ - 1e-6);
});

test('computeStackedY snaps a prop onto the top of overlapping props and supports multi-tier stacks', () => {
  const hvac = { instanceId: 'a', x: 0, y: 0, z: 0, size: [2.5, 1.72, 1.4], rotDeg: 0 };
  const fan = { instanceId: 'b', x: 0.1, y: 1.72, z: 0, size: [1.08, 0.99, 1.08], rotDeg: 0 };

  // Overlapping HVAC returns 1.72m
  const y1 = computeStackedY({ x: 0.2, z: 0, size: [1.0, 1.0, 1.0], rotDeg: 0 }, [hvac]);
  assert.equal(y1, 1.72);

  // Overlapping both HVAC and stacked fan returns 1.72 + 0.99 = 2.71m
  const y2 = computeStackedY({ x: 0.1, z: 0, size: [0.5, 0.8, 0.5], rotDeg: 0 }, [hvac, fan]);
  assert.ok(Math.abs(y2 - 2.71) < 1e-4);

  // Clear of existing props drops back to deck (y = 0)
  const yClear = computeStackedY({ x: 4.0, z: 3.0, size: [1.0, 1.0, 1.0], rotDeg: 0 }, [hvac, fan]);
  assert.equal(yClear, 0);

  // Excludes self when recomputing own height
  assert.equal(computeStackedY(fan, [hvac, fan], 'b'), 1.72);
});

test('stackOnTarget centers a new prop directly on top of the selected prop', () => {
  const base = { instanceId: 'base', x: -2.0, y: 0, z: 1.5, size: [2.5, 1.72, 1.4], rotDeg: 0 };
  const top = stackOnTarget([1.0, 0.99, 1.0], base, 45);
  assert.equal(top.x, -2.0);
  assert.equal(top.z, 1.5);
  assert.equal(top.y, 1.72);
  assert.equal(top.rotDeg, 45);
});

test('findOpenDeckSpot places a new prop without overlapping existing items', () => {
  const existing = [
    { instanceId: 'a', x: 0, y: 0, z: 0, size: [2.0, 1.5, 2.0], rotDeg: 0 },
  ];
  const spot = findOpenDeckSpot([1.0, 1.0, 1.0], existing, DECK_BOUNDS);
  assert.equal(spot.y, 0);
  assert.equal(
    boxesOverlapXZ(
      propAABB({ ...spot, size: [1.0, 1.0, 1.0], rotDeg: 0 }),
      propAABB(existing[0]),
    ),
    false,
  );
  assert.equal(normalizeDeg(-90), 270);
  assert.deepEqual(parseSizeString('2.53m × 1.41m × 1.72m'), [2.53, 1.72, 1.41]);
  assert.ok(STARTER_PRESET.length >= 5);
});

test('GLTFExporter, USDZExporter, and STLExporter produce valid binary outputs', async () => {
  const root = {
    name: 'kitbash_root',
    visible: true,
    children: [
      makeFakeCubeMesh('hvac_base', 0, 0, 0),
      makeFakeCubeMesh('fan_top', 0, 1, 0),
    ],
  };

  // 1. Binary GLB
  const glbBuf = await new GLTFExporter().parseAsync(root, { binary: true });
  const glb = new Uint8Array(glbBuf);
  assert.ok(glb.byteLength > 200);
  assert.equal(Buffer.from(glb.subarray(0, 4)).toString('ascii'), 'glTF');
  const glbView = new DataView(glb.buffer, glb.byteOffset, glb.byteLength);
  assert.equal(glbView.getUint32(4, true), 2);
  assert.equal(glbView.getUint32(8, true), glb.byteLength);
  const jsonLen = glbView.getUint32(12, true);
  assert.equal(glbView.getUint32(16, true), 0x4e4f534a);
  const doc = JSON.parse(Buffer.from(glb.subarray(20, 20 + jsonLen)).toString('utf8'));
  assert.equal(doc.asset.version, '2.0');
  assert.equal(doc.meshes.length, 2);
  assert.equal(exportGLB(root).byteLength, glb.byteLength);

  // 2. Binary USDZ (uncompressed ZIP with PK\x03\x04 magic & 64-byte aligned model.usda)
  const usdz = await new USDZExporter().parseAsync(root);
  assert.ok(usdz.byteLength > 200);
  assert.equal(usdz[0], 0x50); // 'P'
  assert.equal(usdz[1], 0x4b); // 'K'
  assert.equal(usdz[2], 0x03);
  assert.equal(usdz[3], 0x04);
  const usdzText = Buffer.from(usdz).toString('utf8');
  assert.match(usdzText, /model\.usda/);
  assert.match(usdzText, /#usda 1\.0/);
  assert.match(usdzText, /UsdPreviewSurface/);
  assert.equal(exportUSDZ(root).byteLength, usdz.byteLength);

  // 3. Binary STL (84 + 50 * triCount exact bytes)
  const stlView = new STLExporter().parse(root, { binary: true });
  const triCount = stlView.getUint32(80, true);
  assert.equal(triCount, 24); // 2 cubes * 12 triangles
  assert.equal(stlView.byteLength, 84 + triCount * 50);
  assert.equal(exportSTL(root).byteLength, stlView.byteLength);
});

test('playground scripts contain zero innerHTML and zero third-party CDNs', () => {
  const dir = join(ROOT, 'kit/playground');
  for (const file of readdirSync(dir).filter((f) => f.endsWith('.js'))) {
    const src = readFileSync(join(dir, file), 'utf8');
    assert.doesNotMatch(src, /\.innerHTML\b/, `kit/playground/${file} must not use innerHTML`);
    assert.doesNotMatch(
      src,
      /https?:\/\/[^"'\s]*(?:cdn|unpkg|jsdelivr|googleapis|cdnjs|esm\.sh|skypack)/i,
      `kit/playground/${file} must not reference third-party CDNs`,
    );
  }
  const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
  assert.match(html, /id="tab-playground"/);
  assert.match(html, /kit\/playground\/playground\.js/);
});
