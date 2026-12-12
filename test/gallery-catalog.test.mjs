// A new prop only needs the three normal kit files. The published index, gallery,
// scene and playground must follow the same measured sizes and non-contiguous IDs.
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync, existsSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { sceneBounds } from '../tools/remix/lib.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = (name) => readFileSync(join(root, name), 'utf8');
const parse = (name) => JSON.parse(read(name));
const index = parse('parts/index.json');
const ids = readdirSync(join(root, 'parts')).filter((id) => /^r\d{3}$/.test(id)
  && ['build.py','part.json','part.gltf'].every((file) => existsSync(join(root, 'parts', id, file)))).sort();
const gallery = () => import('../kit/playground/catalog.js');

test('the checked-in index covers every complete bundle and only complete bundles', () => {
  assert.deepEqual(index.slots.filter((s) => s.status === 'built').map((s) => s.id), ids);
  assert.equal(index.built_slots, ids.length);
  assert.equal(index.total_slots, index.slots.length);
});

test('measured bounds, triangles, materials, bytes and identity agree with the files', () => {
  for (const id of ids) {
    const slot = index.slots.find((row) => row.id === id);
    const base = 'parts/' + id + '/';
    const meta = parse(base+'part.json');
    const gltf = parse(base+'part.gltf');
    assert.ok(slot.geometry, id + ' has no geometry');
    assert.equal(slot.handle, meta.handle);
    assert.equal(slot.licence, meta.licence);
    assert.equal(slot.title, meta.title);
    const png = join(root, 'renders', 'contact-' + id + '.png');
    const jpg = join(root, 'renders', 'previews', 'contact-' + id + '.jpg');
    if (existsSync(png) && existsSync(jpg)) {
      assert.equal(slot.sheet.bytes, statSync(png).size, id);
    } else {
      assert.equal(slot.sheet, undefined, id);
    }
    assert.deepEqual(slot.geometry.size_m, sceneBounds(gltf).size.map((x) => Number(x.toFixed(4))), id);
    let tris = 0;
    const mats = new Set();
    for (const node of gltf.nodes) {
      if (node.mesh === undefined) continue;
      for (const p of gltf.meshes[node.mesh].primitives) {
        tris += gltf.accessors[p.indices ?? p.attributes.POSITION].count / 3;
        mats.add(gltf.materials[p.material].name);
      }
    }
    assert.equal(slot.geometry.triangles, tris, id);
    assert.deepEqual(slot.geometry.materials, [...mats].sort(), id);
    for (const {path,bytes,sha256} of Object.values(slot.files)) {
      assert.equal(bytes, statSync(join(root,path)).size, path);
      assert.equal(sha256, createHash('sha256').update(readFileSync(join(root,path))).digest('hex'), path);
    }
  }
});

test('the page and palette derive their counts and dimensions from the bundles', () => {
  const html = read('index.html');
  const playground = read('kit/playground/playground.js');
  assert.ok(!/const PROPS\s*=\s*\[|r001–r020|20 \/ 40 props|20\/20|about 8 MB|2\.4 MB/.test(html));
  assert.ok(!/20 Rooftop Props|r001–r020/.test(playground));
  assert.ok(html.includes('parts/index.json') && html.includes('propsFromIndex('));
  assert.ok(html.includes('sceneCatalog(') && html.includes('propsList:'));
  assert.ok(playground.includes('catalogItems.length') && playground.includes('p.size_m'));
});

test('one measured list feeds the cards and palette even with sparse IDs', async () => {
  const { propsFromIndex } = await gallery();
  const props = propsFromIndex(index);
  assert.deepEqual(props.map((p) => p.id),ids);
  for (const prop of props) {
    const slot = index.slots.find((s) => s.id === prop.id);
    const [width, height, depth] = slot.geometry.size_m;
    assert.equal(prop.size, [width,depth,height].map((v) => v.toFixed(2)+'m').join(' × '));
    assert.deepEqual(prop.size_m,[width,height,depth]);
    assert.equal(prop.gltfMb,(slot.files.part_gltf.bytes/1048576).toFixed(2)+' MiB');
    assert.equal(prop.tris,slot.geometry.triangles);
    assert.equal(prop.maker,slot.handle);
    assert.deepEqual(prop.mats,slot.geometry.materials);
  }
});

test('a lagging desk catalogue keeps its credits but cannot hide a local model or shrink its bounds', async () => {
  const { propsFromIndex, sceneCatalog } = await gallery();
  const props = propsFromIndex(index);
  const desk = parse('test/fixtures/desk-catalog.json');
  desk.pieces[0].maker = '~desk-attribution';
  desk.pieces[0].size_m = [.01,.01,.01];
  const base = 'https://example.org/kit-rooftop/index.html';
  for (const remote of [desk,null]) {
    const scene = sceneCatalog(props,remote,base);
    assert.deepEqual(scene.pieces.map((piece) => piece.item_id),ids);
    for (const [i,piece] of scene.pieces.entries()) {
      assert.deepEqual(piece.size_m,props[i].size_m);
      assert.equal(piece.files.glb, undefined, 'ignore a potentially stale remote GLB');
      assert.equal(piece.title,props[i].title);
      assert.equal(piece.files.gltf.url, new URL('./parts/'+piece.item_id+'/part.gltf',base).href);
      assert.equal(piece.maker,remote?.pieces.find((p) => p.item_id===piece.item_id)?.maker ?? props[i].maker);
    }
  }
});

test('new bundles without optional photos still have a complete card and scene record', async () => {
  const { propsFromIndex, sceneCatalog } = await gallery();
  const slot = { ...index.slots.find((s) => s.status === 'built'), id: 'r999' };
  delete slot.sheet;
  delete slot.thumb;
  const [prop] = propsFromIndex({ slots: [{ id: 'r998', status: 'open' }, slot] });
  assert.equal(prop.id, 'r999');
  assert.equal(prop.sheet, undefined);
  assert.equal(prop.thumb, undefined);
  const scene = sceneCatalog([prop], null, 'https://example.org/k/');
  assert.equal(scene.pieces[0].thumbnail_url, undefined);
  assert.equal(scene.pieces[0].piece_url, 'https://loopfunder.com/help-build/kit-rooftop/piece/r999');
});

test('the live camera can visit every sparse ID, then return to the reference view', () => {
  const html = read('index.html');
  assert.match(html, /<select id="live-focus"/);
  assert.match(html, /for \(const piece of catalog\.pieces\)/);
  assert.match(html, /viewer\.focus\(focus\.value\)/);
  assert.match(html, /viewer\.setCamera\(STILL_VIEWER_CAMERA\)/);
});

test('the starter camera makes room for the outer tanks on portrait stages', async () => {
  const { starterCameraDistance } = await import('../kit/playground/playground.js');
  assert.equal(starterCameraDistance(700, 540), 15.5);
  for (const [width, height] of [[348, 380], [278, 380]]) {
    const distance = starterCameraDistance(width, height);
    const halfWidth = distance * Math.tan(20 * Math.PI / 180) * width / height;
    assert.ok(halfWidth >= 6.5, 'the camera crops the width of the deck');
  }
  assert.equal(starterCameraDistance(0, 0), 15.5);
});

test('the live close-up clears the low front row and frames the measured model', async () => {
  const { propsFromIndex, propCamera } = await gallery();
  for (const prop of propsFromIndex(index)) {
    const at = { position: [2, 0, -3], rotationY: Math.PI / 4 };
    const [w, h, d] = prop.size_m;
    const camera = propCamera(prop, at, 1.33);
    assert.deepEqual(camera.target, [2,h / 2,-3]);
    assert.ok(camera.elevation >= 30 && camera.elevation <= 45);
    assert.ok(camera.distance > Math.hypot(w,h,d) / 2);
    const portrait = propCamera(prop, at, 0.8);
    assert.ok(portrait.distance >= camera.distance);
  }
});
