// The page shows the composed rooftop still next to a live scene drawn by the shared Loopfunder
// viewer (https://loopfunder.com/js/hb-viewer/v1/hb-viewer.js). The layout code lives inline in
// index.html between the rooftop-layout markers (the Pages workflow publishes index.html, not a
// js/ folder), so these tests lift that block out and import it as a module.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const HTML = readFileSync(join(ROOT, 'index.html'), 'utf8');
const SCENE_CHECK = JSON.parse(readFileSync(join(ROOT, 'renders/scene-check.json'), 'utf8'));
const CATALOG = JSON.parse(readFileSync(join(ROOT, 'test/fixtures/desk-catalog.json'), 'utf8'));
const VIEWER_URL = 'https://loopfunder.com/js/hb-viewer/v1/hb-viewer.js';
const START = '/* rooftop-layout:start */';
const END = '/* rooftop-layout:end */';

async function loadLayout() {
  const a = HTML.indexOf(START);
  const b = HTML.indexOf(END);
  assert.ok(a >= 0 && b > a, 'index.html has no rooftop-layout block');
  const src = HTML.slice(a + START.length, b);
  return import(`data:text/javascript;charset=utf-8,${encodeURIComponent(src)}`);
}

// Axis-aligned box of a placement on the ground, in viewer axes (x right, z toward the camera).
function box(p, piece) {
  const [w, , d] = piece.size_m;
  const c = Math.abs(Math.cos(p.rotationY));
  const s = Math.abs(Math.sin(p.rotationY));
  const hw = (w * c + d * s) / 2;
  const hd = (w * s + d * c) / 2;
  return { x0: p.position[0] - hw, x1: p.position[0] + hw, z0: p.position[2] - hd, z1: p.position[2] + hd };
}
function overlaps(a, b) {
  return a.x0 < b.x1 && b.x0 < a.x1 && a.z0 < b.z1 && b.z0 < a.z1;
}
const close = (a, b, eps = 1e-9) => Math.abs(a - b) <= eps;

test('a Blender scene anchor maps to viewer axes (x, up, -y) with yaw in radians', async () => {
  const { anchorPlacement } = await loadLayout();
  const p = anchorPlacement({ x: -3.8, y: 2.2, z: 0, yaw_deg: 18 });
  assert.deepEqual(p.position, [-3.8, 0, -2.2]);
  assert.ok(close(p.rotationY, (18 * Math.PI) / 180));
  assert.equal(p.scale, 1);
});

test('the five composed pieces stand where the rendered still put them', async () => {
  const { layoutRooftop } = await loadLayout();
  const layout = layoutRooftop(CATALOG.pieces, SCENE_CHECK, { theta: 0 });
  for (const placed of SCENE_CHECK.placements) {
    const p = layout.get(placed.slot);
    assert.ok(p, `${placed.slot} missing`);
    assert.ok(close(p.position[0], placed.anchor.x), `${placed.slot} x`);
    assert.ok(close(p.position[2], -placed.anchor.y), `${placed.slot} z`);
    assert.ok(close(p.rotationY, (placed.anchor.yaw_deg * Math.PI) / 180), `${placed.slot} yaw`);
  }
});

test('every built piece gets a place, and no two pieces overlap on the ground', async () => {
  const { layoutRooftop } = await loadLayout();
  const layout = layoutRooftop(CATALOG.pieces, SCENE_CHECK, { theta: 0 });
  assert.equal(layout.size, CATALOG.pieces.length);
  const boxes = CATALOG.pieces.map((piece) => ({ id: piece.item_id, b: box(layout.get(piece.item_id), piece) }));
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      assert.equal(overlaps(boxes[i].b, boxes[j].b), false, `${boxes[i].id} overlaps ${boxes[j].id}`);
    }
  }
});

test('pieces without a scene anchor stand in rows behind the composed group, inside the deck width', async () => {
  const { layoutRooftop } = await loadLayout();
  const layout = layoutRooftop(CATALOG.pieces, SCENE_CHECK, { theta: 0 });
  const composedBack = Math.min(...SCENE_CHECK.placements.map((p) => -p.world_max[1]));
  const [x0, x1] = SCENE_CHECK.deck_interior_m.x;
  const anchored = new Set(SCENE_CHECK.placements.map((p) => p.slot));
  for (const piece of CATALOG.pieces) {
    if (anchored.has(piece.item_id)) continue;
    const b = box(layout.get(piece.item_id), piece);
    assert.ok(b.z1 < composedBack, `${piece.item_id} is not behind the composed group`);
    assert.ok(b.x0 >= x0 - 1e-9 && b.x1 <= x1 + 1e-9, `${piece.item_id} is outside the deck width`);
  }
});

// hb-viewer v1 loads at most 10 pieces at once, nearest the camera first (distance to the piece's
// centre minus its radius). The composed five must win those places from the opening view.
test('from the still camera side, the composed five are nearer than every other piece', async () => {
  const { layoutRooftop, STILL_CAMERA } = await loadLayout();
  const layout = layoutRooftop(CATALOG.pieces, SCENE_CHECK, { theta: 0 });
  const [bx, by, bz] = STILL_CAMERA.position;
  const cam = [bx, bz, -by];
  const anchored = new Set(SCENE_CHECK.placements.map((p) => p.slot));
  const reach = (piece) => {
    const p = layout.get(piece.item_id);
    const [w, h, d] = piece.size_m;
    const c = [p.position[0], h / 2, p.position[2]];
    return Math.hypot(c[0] - cam[0], c[1] - cam[1], c[2] - cam[2]) - 0.5 * Math.hypot(w, h, d);
  };
  const composed = CATALOG.pieces.filter((p) => anchored.has(p.item_id)).map(reach);
  const others = CATALOG.pieces.filter((p) => !anchored.has(p.item_id)).map(reach);
  assert.ok(Math.max(...composed) < Math.min(...others),
    `farthest composed ${Math.max(...composed).toFixed(2)} vs nearest other ${Math.min(...others).toFixed(2)}`);
});

test('a newly merged piece is placed with no code change', async () => {
  const { layoutRooftop } = await loadLayout();
  const extra = { item_id: 'r021', title: 'New piece', maker: '~someone', size_m: [1.2, 1.0, 0.9] };
  const pieces = [...CATALOG.pieces, extra];
  const layout = layoutRooftop(pieces, SCENE_CHECK, { theta: 0 });
  assert.equal(layout.size, pieces.length);
  const nb = box(layout.get('r021'), extra);
  for (const piece of CATALOG.pieces) {
    assert.equal(overlaps(nb, box(layout.get(piece.item_id), piece)), false, `r021 overlaps ${piece.item_id}`);
  }
});

test('by default the layout keeps true still coordinates so the viewer camera option frames them directly', async () => {
  const { layoutRooftop, STILL_VIEWER_CAMERA, PARAPET_REAR_Z } = await loadLayout();
  const flat = layoutRooftop(CATALOG.pieces, SCENE_CHECK, { theta: 0 });
  const def = layoutRooftop(CATALOG.pieces, SCENE_CHECK);
  for (const [id, p] of flat) {
    const q = def.get(id);
    assert.deepEqual(q.position, p.position, `${id} position`);
    assert.equal(q.rotationY, p.rotationY, `${id} yaw`);
  }
  assert.equal(STILL_VIEWER_CAMERA.azimuth, -3);
  assert.equal(STILL_VIEWER_CAMERA.elevation, 12);
  assert.equal(STILL_VIEWER_CAMERA.distance, 11.7);
  assert.deepEqual(STILL_VIEWER_CAMERA.target, [-0.1, 1.75, -1.1]);
  assert.equal(STILL_VIEWER_CAMERA.fov, 39);

  // Extra pieces behind the rear parapet never intersect the rear wall
  const anchored = new Set(SCENE_CHECK.placements.map((p) => p.slot));
  for (const piece of CATALOG.pieces) {
    if (anchored.has(piece.item_id)) continue;
    const b = box(def.get(piece.item_id), piece);
    assert.ok(b.z1 < PARAPET_REAR_Z - 0.21, `${piece.item_id} intersects rear parapet`);
  }
});

test('rooftop extras builds the brick parapet, limestone coping, and five stepping pavers from the still', async () => {
  const { buildRooftopExtras, PAVER_POINTS } = await loadLayout();
  assert.equal(PAVER_POINTS.length, 5);
  const created = [];
  class FakeObj {
    constructor(name = '') {
      this.name = name;
      this.children = [];
      this.position = { x: 0, y: 0, z: 0, set(x, y, z) { this.x = x; this.y = y; this.z = z; } };
    }
    add(...items) { this.children.push(...items); }
  }
  const fakeTHREE = {
    Group: class extends FakeObj {},
    BoxGeometry: class { constructor(...args) { this.args = args; } },
    MeshStandardMaterial: class { constructor(opts) { this.opts = opts; } },
    Mesh: class extends FakeObj {
      constructor(geo, mat) {
        super();
        this.geo = geo;
        this.mat = mat;
        this.castShadow = false;
        this.receiveShadow = false;
        created.push(this);
      }
    },
  };
  const group = buildRooftopExtras(fakeTHREE);
  assert.ok(group.children.length >= 17, 'expected parapet walls, corner piers, coping stones, and 5 pavers');
  assert.equal(created.length, group.children.length);
  assert.ok(created.every((m) => m.receiveShadow === true));
});

test('the place function hands the viewer each piece by item_id', async () => {
  const { layoutRooftop, makePlace } = await loadLayout();
  const layout = layoutRooftop(CATALOG.pieces, SCENE_CHECK);
  const place = makePlace(layout);
  const p = place(CATALOG.pieces[3], 3);
  assert.deepEqual(p, layout.get(CATALOG.pieces[3].item_id));
  assert.equal(place({ item_id: 'unknown' }, 0), undefined);
});

test('the live scene uses the shared viewer and no hand-written WebGL', () => {
  assert.ok(HTML.includes(`import("${VIEWER_URL}")`) || HTML.includes(`import('${VIEWER_URL}')`),
    'the shared viewer is not imported');
  assert.equal(/from\s+["'][^"']*three[^"']*["']/.test(HTML), false, 'page imports three.js itself');
  assert.equal(/getContext\(\s*["'](?:webgl|webgl2|experimental-webgl)/.test(HTML), false, 'page makes its own WebGL context');
  assert.equal(/<script[^>]+src=["'][^"']*hb-viewer/.test(HTML), false, 'viewer must load on request, not on first load');
  assert.equal(/import\s[^;(]*from\s+["']https:\/\/loopfunder\.com\/js\/hb-viewer/.test(HTML), false,
    'a static import would download the viewer on first load');
});

test('the viewer is mounted with the desk catalogue, slate ground, still camera, r001-r005 priority, footprint placeholders, and parapet extras', () => {
  assert.match(HTML, /https:\/\/loopfunder\.com\/catalog\/kit-rooftop\.json/);
  assert.match(HTML, /\.\/renders\/scene-check\.json/);
  assert.match(HTML, /place:\s*makePlace\(/);
  assert.match(HTML, /look:\s*["']day["']/);
  assert.match(HTML, /ground:\s*\{\s*kind:\s*["']slate["']\s*\}/);
  assert.match(HTML, /placeholder:\s*["']footprint["']/);
  assert.match(HTML, /priority:\s*PRIORITY_IDS/);
  assert.match(HTML, /camera:\s*STILL_VIEWER_CAMERA/);
  assert.match(HTML, /labels:\s*true/);
  assert.match(HTML, /extras:\s*buildRooftopExtras/);
  assert.match(HTML, /mode:\s*["']scene["']/);
});

test('the still and the live scene sit side by side in one block', () => {
  const m = HTML.match(/<section class="scene-pair"[\s\S]*?<\/section>/);
  assert.ok(m, 'no scene-pair section');
  assert.match(m[0], /src="\.\/renders\/rooftop-scene\.jpg"/);
  assert.match(m[0], /id="live-scene"/);
  assert.match(m[0], /<button[^>]*id="live-start"/);
  assert.match(HTML, /\.scene-pair\s*\{[^}]*display:\s*grid/);
});

test('the current measured bundles fit in the live scene even when the desk is behind', async () => {
  const { propsFromIndex, sceneCatalog } = await import('../kit/playground/catalog.js');
  const index = JSON.parse(readFileSync(join(ROOT, 'parts/index.json'), 'utf8'));
  const { pieces } = sceneCatalog(propsFromIndex(index), CATALOG, 'https://example.org/kit-rooftop/');
  const { layoutRooftop } = await loadLayout();
  const layout = layoutRooftop(pieces, SCENE_CHECK);
  assert.equal(layout.size, index.built_slots);
  const boxes = pieces.map((p) => ({ id: p.item_id, bounds: box(layout.get(p.item_id), p) }));
  for (const [i, { id, bounds }] of boxes.entries()) {
    for (const other of boxes.slice(0, i)) {
      assert.ok(!overlaps(bounds, other.bounds), id + ' overlaps ' + other.id);
    }
  }
});

test('the live scene fits its frame even at the mobile minimum height', () => {
  // When the flex item has auto width, WebKit can transfer its 240px
  // minimum height through the 4:3 aspect ratio and force a 320px stage.
  const rule = /\.live-stage\s*\{([^}]*)\}/.exec(HTML)?.[1];
  assert.ok(rule, 'Missing live stage styles');
  assert.match(rule, /(?:^|;)\s*(?:width|inline-size)\s*:\s*100%\s*(?:;|$)/);
});
