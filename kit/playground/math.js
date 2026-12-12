// Pure placement, clamping, rotation, bounding-box, and stacking math for the Rooftop Kitbash Playground.

export const DECK_BOUNDS = Object.freeze({
  minX: -6.5,
  maxX: 6.5,
  minZ: -4.5,
  maxZ: 4.5,
});

export const STARTER_PRESET = Object.freeze([
  { propId: 'r001', x: -3.8, y: 0, z: -2.2, rotDeg: 18 },
  { propId: 'r002', x: -2.6, y: 0, z: 1.6, rotDeg: 8 },
  { propId: 'r003', x: -0.4, y: 0, z: -2.9, rotDeg: 0 },
  { propId: 'r004', x: 2.3, y: 0, z: 1.9, rotDeg: -20 },
  { propId: 'r005', x: 2.8, y: 0, z: -1.8, rotDeg: -12 },
  // The limestone curb belongs on the deck, clear of both HVAC exhausts.
  { propId: 'r011', x: -0.4, y: 0, z: 1.29, rotDeg: 8 },
  { propId: 'r020', x: 4.2, y: 0, z: 2.4, rotDeg: 0 },
]);

export function degToRad(deg) {
  return (Number(deg) || 0) * (Math.PI / 180);
}

export function normalizeDeg(deg) {
  const n = Number(deg) || 0;
  return ((n % 360) + 360) % 360;
}

export function snapValue(value, step) {
  const s = Number(step);
  if (!Number.isFinite(s) || s <= 0) return Number(value) || 0;
  return Math.round((Number(value) || 0) / s) * s;
}

// Compute world-space rotated AABB of a placed prop whose local origin is grounded at y = 0.
export function propAABB(item) {
  const size = Array.isArray(item?.size) ? item.size : [1, 1, 1];
  const w = Math.max(0.05, Number(size[0]) || 1);
  const h = Math.max(0.05, Number(size[1]) || 1);
  const d = Math.max(0.05, Number(size[2]) || 1);
  const rad = degToRad(item?.rotDeg || 0);
  const c = Math.abs(Math.cos(rad));
  const s = Math.abs(Math.sin(rad));
  const hw = (w * c + d * s) * 0.5;
  const hd = (w * s + d * c) * 0.5;
  const x = Number(item?.x) || 0;
  const y = Math.max(0, Number(item?.y) || 0);
  const z = Number(item?.z) || 0;
  return {
    minX: x - hw,
    maxX: x + hw,
    minY: y,
    maxY: y + h,
    minZ: z - hd,
    maxZ: z + hd,
    width: hw * 2,
    height: h,
    depth: hd * 2,
  };
}

export function boxesOverlapXZ(a, b, margin = 0.02) {
  return (
    a.minX + margin < b.maxX
    && b.minX + margin < a.maxX
    && a.minZ + margin < b.maxZ
    && b.minZ + margin < a.maxZ
  );
}

// Clamp an item's (x, z) so its rotated footprint remains inside the parapet deck interior.
export function clampToDeck(x, z, size, rotDeg = 0, bounds = DECK_BOUNDS) {
  const box = propAABB({ x: 0, y: 0, z: 0, size, rotDeg });
  const hw = box.width * 0.5;
  const hd = box.depth * 0.5;
  const minX = bounds.minX + hw;
  const maxX = bounds.maxX - hw;
  const minZ = bounds.minZ + hd;
  const maxZ = bounds.maxZ - hd;
  const cx = minX <= maxX ? Math.min(maxX, Math.max(minX, Number(x) || 0)) : 0;
  const cz = minZ <= maxZ ? Math.min(maxZ, Math.max(minZ, Number(z) || 0)) : 0;
  return {
    x: Number(cx.toFixed(3)),
    z: Number(cz.toFixed(3)),
  };
}

// Compute the resting Y height for a candidate prop at (x, z, rotDeg) given existing placed items.
// Returns the highest top surface (maxY) among overlapping items, or 0 if resting directly on the deck.
export function computeStackedY(candidate, placedItems, excludeInstanceId = null) {
  const list = Array.isArray(placedItems) ? placedItems : [];
  const candBox = propAABB({ ...candidate, y: 0 });
  let topY = 0;
  for (const other of list) {
    if (!other || (excludeInstanceId !== null && other.instanceId === excludeInstanceId)) continue;
    const ob = propAABB(other);
    if (boxesOverlapXZ(candBox, ob)) {
      if (ob.maxY > topY) topY = ob.maxY;
    }
  }
  return Number(topY.toFixed(4));
}

// Compute exact placement directly centered on top of a target prop.
export function stackOnTarget(candidateSize, targetItem, rotDeg = 0) {
  if (!targetItem) {
    return { x: 0, y: 0, z: 0, rotDeg: normalizeDeg(rotDeg) };
  }
  const tb = propAABB(targetItem);
  const clamped = clampToDeck(targetItem.x, targetItem.z, candidateSize, rotDeg);
  return {
    x: clamped.x,
    y: Number(tb.maxY.toFixed(4)),
    z: clamped.z,
    rotDeg: normalizeDeg(rotDeg),
  };
}

// Find a clean open spot on the rooftop deck for a newly spawned prop without overlapping existing ones.
export function findOpenDeckSpot(size, placedItems, bounds = DECK_BOUNDS) {
  const list = Array.isArray(placedItems) ? placedItems : [];
  // Try center first, then expanding grid rings
  const candidates = [[0, 0]];
  const step = 1.2;
  for (let ring = 1; ring <= 6; ring++) {
    for (let gx = -ring; gx <= ring; gx++) {
      for (let gz = -ring; gz <= ring; gz++) {
        if (Math.abs(gx) !== ring && Math.abs(gz) !== ring) continue;
        candidates.push([gx * step, gz * step]);
      }
    }
  }
  for (const [rx, rz] of candidates) {
    const pos = clampToDeck(rx, rz, size, 0, bounds);
    const box = propAABB({ x: pos.x, y: 0, z: pos.z, size, rotDeg: 0 });
    let hits = false;
    for (const item of list) {
      if (boxesOverlapXZ(box, propAABB(item), 0.05)) {
        hits = true;
        break;
      }
    }
    if (!hits) return { x: pos.x, y: 0, z: pos.z };
  }
  // Fallback: stack at center
  const y = computeStackedY({ x: 0, z: 0, size, rotDeg: 0 }, list);
  return { x: 0, y, z: 0 };
}

export function parseSizeString(sizeText) {
  if (Array.isArray(sizeText) && sizeText.length >= 3) {
    return [Number(sizeText[0]) || 1, Number(sizeText[1]) || 1, Number(sizeText[2]) || 1];
  }
  const nums = String(sizeText || '').match(/[0-9]+(?:\.[0-9]+)?/g);
  if (nums && nums.length >= 3) {
    // PROPS size string is "W × D × H" (e.g. "2.40m × 2.40m × 4.73m" where 4.73m is height)
    return [Number(nums[0]), Number(nums[2]), Number(nums[1])];
  }
  return [1.2, 1.2, 1.2];
}
