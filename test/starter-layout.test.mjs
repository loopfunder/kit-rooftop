import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { STARTER_PRESET, boxesOverlapXZ, clampToDeck, propAABB } from '../kit/playground/math.js';

// The kit exports baked coordinates. Match the loader's measured, centered bounds.
function measuredSize(id) {
  const gltf = JSON.parse(readFileSync(new URL('../parts/' + id + '/part.gltf', import.meta.url)));
  const positions = gltf.meshes.flatMap((mesh) =>
    mesh.primitives.map((p) => gltf.accessors[p.attributes.POSITION]));
  return [0, 1, 2].map((axis) => {
    const lo = Math.min(...positions.map((p) => p.min[axis]));
    const hi = Math.max(...positions.map((p) => p.max[axis]));
    return Math.max(0.1, Number((hi - lo).toFixed(3)));
  });
}

test('the starter uses the deck for support and leaves the twin HVAC fans clear', () => {
  const items = STARTER_PRESET.map((p) => ({ ...p, size: measuredSize(p.propId) }));
  assert.ok(items.some((p) => p.propId === 'r002'));
  assert.ok(items.some((p) => p.propId === 'r011'));
  for (const [i, item] of items.entries()) {
    const { propId, x, y, z, rotDeg, size } = item;
    assert.equal(y, 0, propId + ' must rest on the deck');
    const clamped = clampToDeck(x, z, size, rotDeg);
    assert.equal(clamped.x, x, propId);
    assert.equal(clamped.z, z, propId);
    for (const other of items.slice(0, i)) {
      assert.equal(boxesOverlapXZ(propAABB(item), propAABB(other), 0), false,
        propId + ' overlaps ' + other.propId);
    }
  }
});
