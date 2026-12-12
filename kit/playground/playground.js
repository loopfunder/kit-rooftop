// Interactive Rooftop Kitbash Playground built on hb-viewer/v1 + Three.js GLTFLoader.
// Zero innerHTML, zero third-party CDNs, zero hand-written WebGL contexts.

import {
  GLTFExporter,
  STLExporter,
  USDZExporter,
  triggerBinaryDownload,
} from './exporters.js';
import {
  DECK_BOUNDS,
  STARTER_PRESET,
  clampToDeck,
  computeStackedY,
  degToRad,
  findOpenDeckSpot,
  normalizeDeg,
  parseSizeString,
  propAABB,
  stackOnTarget,
} from './math.js';

const VIEWER_URL = 'https://loopfunder.com/js/hb-viewer/v1/hb-viewer.js';
const GLTF_LOADER_URL = 'https://loopfunder.com/js/hb-viewer/v1/vendor/GLTFLoader.js';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function fmtBytes(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

function buildRooftopSlabGroup(THREE) {
  const slab = new THREE.Group();
  slab.name = 'rooftop_slab';

  const deckMat = new THREE.MeshStandardMaterial({
    name: 'roof_membrane_slate',
    color: 0x3b3d40,
    roughness: 0.92,
    metalness: 0.04,
  });
  const brickMat = new THREE.MeshStandardMaterial({
    name: 'aged_red_brick',
    color: 0x8a422e,
    roughness: 0.9,
    metalness: 0.02,
  });
  const stoneMat = new THREE.MeshStandardMaterial({
    name: 'limestone_coping',
    color: 0xc9c2b4,
    roughness: 0.88,
    metalness: 0.02,
  });

  const addBox = (name, sx, sy, sz, px, py, pz, mat, cast = true) => {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(sx, sy, sz), mat);
    mesh.name = name;
    mesh.position.set(px, py, pz);
    mesh.castShadow = cast;
    mesh.receiveShadow = true;
    slab.add(mesh);
    return mesh;
  };

  // Main tar-and-gravel rooftop concrete slab (top surface sits just below y = 0 to avoid z-fighting with viewer ground)
  addBox('rooftop_deck_slab', 14.4, 0.36, 10.4, 0, -0.184, 0, deckMat, false);

  // Brick parapet walls + corner piers + limestone coping
  const halfX = 7.0;
  const halfZ = 5.0;
  const wallT = 0.42;
  const wallH = 0.96;

  addBox('parapet_rear', halfX * 2 + wallT, wallH, wallT, 0, wallH * 0.5, -halfZ, brickMat);
  addBox('parapet_left', wallT, wallH, halfZ * 2, -halfX, wallH * 0.5, 0, brickMat);
  addBox('parapet_right', wallT, wallH, halfZ * 2, halfX, wallH * 0.5, 0, brickMat);
  addBox('parapet_front_curb', halfX * 2 + wallT, 0.38, wallT, 0, 0.19, halfZ, brickMat);
  for (const sx of [-1, 1]) {
    addBox(`parapet_pier_${sx < 0 ? 'l' : 'r'}`, 0.64, wallH + 0.24, 0.64, sx * halfX, (wallH + 0.24) * 0.5, -halfZ, brickMat);
  }

  addBox('coping_rear', halfX * 2 + 0.56, 0.11, wallT + 0.12, 0, wallH + 0.055, -halfZ, stoneMat);
  addBox('coping_left', wallT + 0.12, 0.11, halfZ * 2 + 0.12, -halfX, wallH + 0.055, 0, stoneMat);
  addBox('coping_right', wallT + 0.12, 0.11, halfZ * 2 + 0.12, halfX, wallH + 0.055, 0, stoneMat);
  addBox('coping_front', halfX * 2 + 0.56, 0.09, wallT + 0.12, 0, 0.42, halfZ, stoneMat);
  for (const sx of [-1, 1]) {
    addBox(`coping_cap_${sx < 0 ? 'l' : 'r'}`, 0.74, 0.12, 0.74, sx * halfX, wallH + 0.30, -halfZ, stoneMat);
  }

  // Subtle 1m placement grid overlay (excluded from 3D exports)
  const grid = new THREE.GridHelper(13, 13, 0xd99b43, 0x524c42);
  grid.name = 'placement_grid';
  grid.position.set(0, 0.008, 0);
  grid.scale.set(1, 1, 9 / 13);
  grid.userData.hbExportSkip = true;
  if (Array.isArray(grid.material)) {
    for (const m of grid.material) { m.opacity = 0.28; m.transparent = true; }
  } else if (grid.material) {
    grid.material.opacity = 0.28;
    grid.material.transparent = true;
  }
  slab.add(grid);

  return slab;
}

// Keep the normal view on wide displays. In portrait, fit the width of
// the deck in the field of view instead of cropping the outer props.
export function starterCameraDistance(width, height) {
  if (!(width > 0 && height > 0)) return 15.5;
  const halfWidth = (DECK_BOUNDS.maxX - DECK_BOUNDS.minX) / 2;
  const halfAngle = degToRad(40 / 2);
  return Math.max(15.5, halfWidth * 1.02 * height / (width * Math.tan(halfAngle)));
}

export function createRooftopPlayground({ container, propsList }) {
  const propsById = new Map();
  const catalogItems = (propsList || []).map((p) => {
    const size = parseSizeString(p.size_m ?? p.size);
    const entry = {
      id: p.id,
      title: p.title,
      tris: p.tris || 0,
      maker: p.maker || '',
      size,
      thumb: p.thumb,
    };
    propsById.set(entry.id, entry);
    return entry;
  });

  let mounted = false;
  let mounting = false;
  let THREE = null;
  let gltfLoader = null;
  let viewerHandle = null;
  let rootGroup = null;
  let slabGroup = null;
  let propsGroup = null;
  let selectionHelper = null;
  let nudgeTimer = null;

  const modelCache = new Map(); // propId -> { template, size }
  const placed = [];            // { instanceId, propId, title, size, x, y, z, rotDeg, group }
  let nextSeq = 1;
  let selectedId = null;
  let autoStack = true;
  let includeSlabInExport = true;
  let filterText = '';

  // UI refs
  let stageEl = null;
  let paletteListEl = null;
  let placedListEl = null;
  let selectedTitleEl = null;
  let selectedCoordsEl = null;
  let inspectorControlsEl = null;
  let emptyInspectorEl = null;
  let xRangeEl = null;
  let zRangeEl = null;
  let rotRangeEl = null;
  let xValEl = null;
  let zValEl = null;
  let yValEl = null;
  let rotValEl = null;
  let statusEl = null;
  let countBadgeEl = null;

  function setStatus(msg) {
    if (statusEl) statusEl.textContent = msg;
  }

  function requestSceneRedraw() {
    if (!viewerHandle) return;
    viewerHandle.requestFrames(true);
    if (nudgeTimer) clearTimeout(nudgeTimer);
    nudgeTimer = setTimeout(() => {
      nudgeTimer = null;
      viewerHandle?.requestFrames(false);
    }, 90);
  }

  function updateSelectionHelper() {
    if (!THREE || !rootGroup) return;
    if (selectionHelper) {
      rootGroup.remove(selectionHelper);
      selectionHelper.geometry?.dispose?.();
      selectionHelper.material?.dispose?.();
      selectionHelper = null;
    }
    const item = placed.find((p) => p.instanceId === selectedId);
    if (!item || !item.group) return;
    item.group.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(item.group);
    if (box.isEmpty()) return;
    const helper = new THREE.Box3Helper(box, 0xf5b942);
    helper.name = 'selection_outline';
    helper.userData.hbExportSkip = true;
    selectionHelper = helper;
    rootGroup.add(selectionHelper);
  }

  function applyItemTransform(item) {
    if (!item?.group) return;
    item.group.position.set(item.x, item.y, item.z);
    item.group.rotation.y = degToRad(item.rotDeg);
    item.group.updateMatrixWorld(true);
    if (item.instanceId === selectedId) {
      updateSelectionHelper();
    }
    requestSceneRedraw();
  }

  function selectItem(instanceId) {
    selectedId = instanceId;
    updateSelectionHelper();
    syncInspectorUI();
    syncPlacedListUI();
    requestSceneRedraw();
  }

  function syncInspectorUI() {
    if (countBadgeEl) {
      countBadgeEl.textContent = `${placed.length} prop${placed.length === 1 ? '' : 's'} on deck`;
    }
    const item = placed.find((p) => p.instanceId === selectedId);
    if (!item) {
      if (inspectorControlsEl) inspectorControlsEl.hidden = true;
      if (emptyInspectorEl) emptyInspectorEl.hidden = false;
      return;
    }
    if (inspectorControlsEl) inspectorControlsEl.hidden = false;
    if (emptyInspectorEl) emptyInspectorEl.hidden = true;
    if (selectedTitleEl) selectedTitleEl.textContent = `${item.propId.toUpperCase()} · ${item.title}`;
    if (selectedCoordsEl) {
      selectedCoordsEl.textContent = `X ${item.x.toFixed(2)}m · Y ${item.y.toFixed(2)}m · Z ${item.z.toFixed(2)}m · ${Math.round(item.rotDeg)}°`;
    }
    if (xRangeEl) xRangeEl.value = String(item.x);
    if (zRangeEl) zRangeEl.value = String(item.z);
    if (rotRangeEl) rotRangeEl.value = String(Math.round(item.rotDeg));
    if (xValEl) xValEl.textContent = `${item.x.toFixed(2)}m`;
    if (zValEl) zValEl.textContent = `${item.z.toFixed(2)}m`;
    if (yValEl) yValEl.textContent = `${item.y.toFixed(2)}m`;
    if (rotValEl) rotValEl.textContent = `${Math.round(item.rotDeg)}°`;
  }

  function syncPlacedListUI() {
    if (!placedListEl) return;
    const nodes = placed.map((item) => {
      const btn = el('button', item.instanceId === selectedId ? 'pg-chip active' : 'pg-chip');
      btn.type = 'button';
      btn.textContent = `${item.propId.toUpperCase()} (${item.x.toFixed(1)}, ${item.z.toFixed(1)}${item.y > 0.01 ? `, +${item.y.toFixed(1)}m` : ''})`;
      btn.addEventListener('click', () => selectItem(item.instanceId));
      return btn;
    });
    if (nodes.length === 0) {
      placedListEl.replaceChildren(el('span', 'pg-muted', 'No props placed yet. Click any prop on the left to spawn.'));
    } else {
      placedListEl.replaceChildren(...nodes);
    }
  }

  function moveSelected(nextX, nextZ, { keepY = false } = {}) {
    const item = placed.find((p) => p.instanceId === selectedId);
    if (!item) return;
    const clamped = clampToDeck(nextX, nextZ, item.size, item.rotDeg, DECK_BOUNDS);
    item.x = clamped.x;
    item.z = clamped.z;
    if (!keepY && autoStack) {
      item.y = computeStackedY(item, placed, item.instanceId);
    }
    applyItemTransform(item);
    syncInspectorUI();
    syncPlacedListUI();
  }

  function rotateSelected(nextDeg) {
    const item = placed.find((p) => p.instanceId === selectedId);
    if (!item) return;
    item.rotDeg = normalizeDeg(nextDeg);
    const clamped = clampToDeck(item.x, item.z, item.size, item.rotDeg, DECK_BOUNDS);
    item.x = clamped.x;
    item.z = clamped.z;
    if (autoStack) {
      item.y = computeStackedY(item, placed, item.instanceId);
    }
    applyItemTransform(item);
    syncInspectorUI();
    syncPlacedListUI();
  }

  function setSelectedY(nextY) {
    const item = placed.find((p) => p.instanceId === selectedId);
    if (!item) return;
    item.y = Math.max(0, Number(Number(nextY).toFixed(3)));
    applyItemTransform(item);
    syncInspectorUI();
    syncPlacedListUI();
  }

  function stackSelectedOnHighestOverlap() {
    const item = placed.find((p) => p.instanceId === selectedId);
    if (!item) return;
    const topY = computeStackedY(item, placed, item.instanceId);
    if (topY > 0) {
      item.y = topY;
      setStatus(`Stacked ${item.propId.toUpperCase()} at Y = ${topY.toFixed(2)}m.`);
    } else {
      const other = placed.find((p) => p.instanceId !== item.instanceId);
      if (other) {
        const stacked = stackOnTarget(item.size, other, item.rotDeg);
        item.x = stacked.x;
        item.y = stacked.y;
        item.z = stacked.z;
        setStatus(`Stacked ${item.propId.toUpperCase()} on top of ${other.propId.toUpperCase()} (Y = ${item.y.toFixed(2)}m).`);
      } else {
        setStatus('Add another prop first to stack on top of it.');
      }
    }
    applyItemTransform(item);
    syncInspectorUI();
    syncPlacedListUI();
  }

  async function loadPropTemplate(propId) {
    if (modelCache.has(propId)) return modelCache.get(propId);
    const isLocal = location.hostname === 'localhost' || location.hostname === '127.0.0.1';
    const primary = isLocal ? `./parts/${propId}/part.gltf` : `./parts/${propId}/part.glb`;
    const fallback = isLocal ? `./parts/${propId}/part.glb` : `./parts/${propId}/part.gltf`;

    const loadUrl = (url) => new Promise((resolve, reject) => {
      gltfLoader.load(url, (gltf) => resolve(gltf), undefined, reject);
    });

    let gltf;
    try {
      gltf = await loadUrl(primary);
    } catch {
      gltf = await loadUrl(fallback);
    }

    const template = gltf.scene || gltf.scenes?.[0];
    template.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(template);
    const sz = new THREE.Vector3();
    box.getSize(sz);
    const center = new THREE.Vector3();
    box.getCenter(center);

    // Wrap so local origin is centered on XZ and grounded flush at y = 0
    const normalized = new THREE.Group();
    normalized.name = `prop_${propId}`;
    template.position.set(-center.x, -box.min.y, -center.z);
    template.traverse((obj) => {
      if (obj.isMesh) {
        obj.castShadow = true;
        obj.receiveShadow = true;
      }
    });
    normalized.add(template);

    const measuredSize = [
      Math.max(0.1, Number(sz.x.toFixed(3))),
      Math.max(0.1, Number(sz.y.toFixed(3))),
      Math.max(0.1, Number(sz.z.toFixed(3))),
    ];
    const cached = { template: normalized, size: measuredSize };
    modelCache.set(propId, cached);
    return cached;
  }

  async function spawnProp(propId, opts = {}) {
    const meta = propsById.get(propId);
    if (!meta || !mounted) return null;
    setStatus(`Loading ${propId.toUpperCase()} — ${meta.title}…`);

    const instanceId = `inst-${nextSeq++}`;
    let cached;
    try {
      cached = await loadPropTemplate(propId);
    } catch {
      setStatus(`Could not load ${propId.toUpperCase()}.`);
      return null;
    }

    const size = cached.size || meta.size;
    let x;
    let y;
    let z;
    let rotDeg = normalizeDeg(opts.rotDeg || 0);

    if (opts.stackOnSelected && selectedId) {
      const target = placed.find((p) => p.instanceId === selectedId);
      const pos = stackOnTarget(size, target, rotDeg);
      x = pos.x;
      y = pos.y;
      z = pos.z;
    } else if (Number.isFinite(opts.x) && Number.isFinite(opts.z)) {
      const c = clampToDeck(opts.x, opts.z, size, rotDeg, DECK_BOUNDS);
      x = c.x;
      z = c.z;
      y = Number.isFinite(opts.y) ? Math.max(0, opts.y) : (autoStack ? computeStackedY({ x, z, size, rotDeg }, placed) : 0);
    } else {
      const spot = findOpenDeckSpot(size, placed, DECK_BOUNDS);
      x = spot.x;
      y = spot.y;
      z = spot.z;
    }

    const clone = cached.template.clone(true);
    clone.name = `${propId}_${instanceId}`;
    clone.userData.hbPick = instanceId;
    clone.traverse((node) => {
      node.userData.hbPick = instanceId;
    });

    const item = {
      instanceId,
      propId,
      title: meta.title,
      size,
      x,
      y,
      z,
      rotDeg,
      group: clone,
    };

    propsGroup.add(clone);
    placed.push(item);
    applyItemTransform(item);
    if (opts.select !== false) {
      selectItem(instanceId);
    } else {
      syncInspectorUI();
      syncPlacedListUI();
    }
    setStatus(`Placed ${propId.toUpperCase()} (${meta.title}) at X ${x.toFixed(1)}m, Y ${y.toFixed(2)}m, Z ${z.toFixed(1)}m.`);
    return item;
  }

  async function duplicateSelected() {
    const item = placed.find((p) => p.instanceId === selectedId);
    if (!item) return;
    const aabb = propAABB(item);
    const offsetX = item.x + Math.min(2.2, aabb.width + 0.4);
    await spawnProp(item.propId, {
      x: offsetX <= DECK_BOUNDS.maxX - aabb.width * 0.5 ? offsetX : item.x - Math.min(2.2, aabb.width + 0.4),
      z: item.z,
      rotDeg: item.rotDeg,
    });
  }

  function deleteSelected() {
    const idx = placed.findIndex((p) => p.instanceId === selectedId);
    if (idx < 0) return;
    const [removed] = placed.splice(idx, 1);
    if (removed.group && propsGroup) propsGroup.remove(removed.group);
    selectedId = placed.length > 0 ? placed[placed.length - 1].instanceId : null;
    updateSelectionHelper();
    syncInspectorUI();
    syncPlacedListUI();
    requestSceneRedraw();
    setStatus(`Removed ${removed.propId.toUpperCase()}.`);
  }

  function clearAll() {
    while (placed.length > 0) {
      const removed = placed.pop();
      if (removed.group && propsGroup) propsGroup.remove(removed.group);
    }
    selectedId = null;
    updateSelectionHelper();
    syncInspectorUI();
    syncPlacedListUI();
    requestSceneRedraw();
    setStatus('Cleared rooftop deck.');
  }

  async function loadStarterPreset() {
    clearAll();
    setStatus(`Loading starter rooftop (${STARTER_PRESET.length} props)…`);
    for (let i = 0; i < STARTER_PRESET.length; i++) {
      const p = STARTER_PRESET[i];
      await spawnProp(p.propId, {
        x: p.x,
        y: p.y,
        z: p.z,
        rotDeg: p.rotDeg,
        select: i === STARTER_PRESET.length - 2,
      });
    }
    setStatus('Starter rooftop preset ready — click any prop to move, rotate, stack, or export.');
  }

  async function runExport(format) {
    if (!rootGroup) return;
    if (placed.length === 0 && !includeSlabInExport) {
      setStatus('Add at least one prop (or include the rooftop slab) before exporting.');
      return;
    }

    const prevSlabVis = slabGroup ? slabGroup.visible : true;
    const prevHelperVis = selectionHelper ? selectionHelper.visible : true;
    if (slabGroup) slabGroup.visible = includeSlabInExport;
    if (selectionHelper) selectionHelper.visible = false;

    try {
      setStatus(`Building .${format} export…`);
      await new Promise((r) => setTimeout(r, 20));
      let bytes;
      let mime;
      if (format === 'glb') {
        const exporter = new GLTFExporter();
        const buf = await exporter.parseAsync(rootGroup, { binary: true });
        bytes = new Uint8Array(buf);
        mime = 'model/gltf-binary';
      } else if (format === 'usdz') {
        const exporter = new USDZExporter();
        bytes = await exporter.parseAsync(rootGroup);
        mime = 'model/vnd.usdz+zip';
      } else {
        const exporter = new STLExporter();
        const dv = exporter.parse(rootGroup, { binary: true });
        bytes = new Uint8Array(dv.buffer, dv.byteOffset, dv.byteLength);
        mime = 'model/stl';
      }
      const filename = `rooftop-kitbash.${format}`;
      triggerBinaryDownload(bytes, filename, mime);
      setStatus(`Exported ${filename} (${fmtBytes(bytes.byteLength)}, ${placed.length} prop${placed.length === 1 ? '' : 's'}).`);
    } catch (err) {
      setStatus(`Export failed: ${err?.message || 'unknown error'}`);
    } finally {
      if (slabGroup) slabGroup.visible = prevSlabVis;
      if (selectionHelper) selectionHelper.visible = prevHelperVis;
      requestSceneRedraw();
    }
  }

  function renderPalette() {
    if (!paletteListEl) return;
    const q = filterText.trim().toLowerCase();
    const matched = catalogItems.filter((item) => (
      !q || [item.id, item.title, item.maker].some((field) => field.toLowerCase().includes(q))
    ));
    const cards = matched.map((item) => {
      const card = el('div', 'pg-prop-item');
      const img = el('img', 'pg-prop-thumb');
      if (item.thumb) img.src = item.thumb;
      else img.hidden = true;
      img.alt = '';
      img.loading = 'lazy';
      img.width = 64;
      img.height = 48;

      const info = el('div', 'pg-prop-info');
      info.append(
        el('div', 'pg-prop-id', `${item.id.toUpperCase()} · ${item.size[0].toFixed(2)}×${item.size[2].toFixed(2)}×${item.size[1].toFixed(2)}m`),
        el('div', 'pg-prop-title', item.title),
        el('div', 'pg-maker', item.maker),
      );

      const btnWrap = el('div', 'pg-prop-btns');
      const addBtn = el('button', 'btn pg-mini-btn', '+ Spawn');
      addBtn.type = 'button';
      addBtn.dataset.spawnProp = item.id;
      addBtn.addEventListener('click', () => void spawnProp(item.id));

      const stackBtn = el('button', 'btn pg-mini-btn', 'Stack');
      stackBtn.type = 'button';
      stackBtn.title = 'Spawn stacked on top of the selected prop';
      stackBtn.addEventListener('click', () => void spawnProp(item.id, { stackOnSelected: true }));

      btnWrap.append(addBtn, stackBtn);
      card.append(img, info, btnWrap);
      return card;
    });
    paletteListEl.replaceChildren(...cards);
  }

  function buildUI() {
    container.replaceChildren();
    const shell = el('div', 'pg-shell');

    // Top toolbar
    const bar = el('div', 'pg-toolbar');
    const leftGroup = el('div', 'pg-tool-group');
    countBadgeEl = el('span', 'pg-badge', '0 props on deck');
    const starterBtn = el('button', 'btn btn-primary', 'Load Starter Rooftop');
    starterBtn.type = 'button';
    starterBtn.id = 'pg-starter-btn';
    starterBtn.addEventListener('click', () => void loadStarterPreset());

    const clearBtn = el('button', 'btn', 'Clear Deck');
    clearBtn.type = 'button';
    clearBtn.id = 'pg-clear-btn';
    clearBtn.addEventListener('click', clearAll);

    const slabLabel = el('label', 'pg-check');
    const slabCheck = el('input');
    slabCheck.type = 'checkbox';
    slabCheck.checked = includeSlabInExport;
    slabCheck.id = 'pg-include-slab';
    slabCheck.addEventListener('change', () => { includeSlabInExport = slabCheck.checked; });
    slabLabel.append(slabCheck, el('span', '', 'Include slab in export'));

    leftGroup.append(countBadgeEl, starterBtn, clearBtn, slabLabel);

    const exportGroup = el('div', 'pg-tool-group');
    const expGlb = el('button', 'btn btn-primary', 'Export .GLB ↓');
    expGlb.type = 'button';
    expGlb.id = 'pg-export-glb';
    expGlb.addEventListener('click', () => void runExport('glb'));

    const expUsdz = el('button', 'btn', 'Export .USDZ ↓');
    expUsdz.type = 'button';
    expUsdz.id = 'pg-export-usdz';
    expUsdz.addEventListener('click', () => void runExport('usdz'));

    const expStl = el('button', 'btn', 'Export .STL ↓');
    expStl.type = 'button';
    expStl.id = 'pg-export-stl';
    expStl.addEventListener('click', () => void runExport('stl'));

    exportGroup.append(expGlb, expUsdz, expStl);
    bar.append(leftGroup, exportGroup);

    // Main 3-column workspace: palette | 3D rooftop stage | inspector
    const workspace = el('div', 'pg-workspace');

    // Left palette drawer
    const palette = el('aside', 'pg-palette');
    palette.setAttribute('aria-label', 'Rooftop prop palette');
    const palHead = el('div', 'pg-panel-head');
    palHead.append(el('strong', '', `${catalogItems.length} Rooftop Props`), el('span', 'pg-muted', 'Click Spawn or Stack'));
    const search = el('input', 'pg-search');
    search.type = 'search';
    search.placeholder = 'Filter by ID, title or maker';
    search.setAttribute('aria-label', 'Filter rooftop props');
    search.addEventListener('input', () => {
      filterText = search.value;
      renderPalette();
    });
    paletteListEl = el('div', 'pg-palette-list');
    palette.append(palHead, search, paletteListEl);

    // Center 3D stage
    const stageWrap = el('div', 'pg-stage-wrap');
    stageEl = el('div', 'pg-stage');
    stageEl.id = 'rooftop-playground-stage';
    statusEl = el('div', 'pg-status', 'Opening 3D rooftop workbench…');
    statusEl.setAttribute('role', 'status');
    const hint = el('div', 'pg-hint', 'Drag to orbit · Scroll/pinch to zoom · Click any prop to select · Arrow keys nudge X/Z');
    stageWrap.append(stageEl, statusEl, hint);

    // Right inspector panel
    const inspector = el('aside', 'pg-inspector');
    inspector.setAttribute('aria-label', 'Selected prop transform controls');
    inspector.append(el('div', 'pg-panel-head', 'Selected Prop Controls'));

    emptyInspectorEl = el('p', 'pg-muted', 'Click any prop on the rooftop (or spawn one from the palette) to move, rotate, stack, duplicate, or delete it.');
    inspectorControlsEl = el('div', 'pg-inspector-body');
    inspectorControlsEl.hidden = true;

    selectedTitleEl = el('div', 'pg-sel-title', '');
    selectedCoordsEl = el('div', 'pg-sel-coords', '');

    // Auto-stack checkbox
    const stackToggleLabel = el('label', 'pg-check');
    const stackToggle = el('input');
    stackToggle.type = 'checkbox';
    stackToggle.checked = autoStack;
    stackToggle.id = 'pg-autostack';
    stackToggle.addEventListener('change', () => { autoStack = stackToggle.checked; });
    stackToggleLabel.append(stackToggle, el('span', '', 'Auto-stack Y on overlap'));

    // X control
    const xRow = el('div', 'pg-ctrl');
    const xLbl = el('div', 'pg-ctrl-lbl');
    xValEl = el('span', 'pg-mono', '0.00m');
    xLbl.append(el('span', '', 'Move X (Left / Right)'), xValEl);
    xRangeEl = el('input');
    xRangeEl.type = 'range';
    xRangeEl.min = String(DECK_BOUNDS.minX);
    xRangeEl.max = String(DECK_BOUNDS.maxX);
    xRangeEl.step = '0.1';
    xRangeEl.addEventListener('input', () => {
      const item = placed.find((p) => p.instanceId === selectedId);
      if (item) moveSelected(Number(xRangeEl.value), item.z);
    });
    const xBtns = el('div', 'pg-nudge-row');
    for (const dx of [-0.5, -0.1, 0.1, 0.5]) {
      const b = el('button', 'btn pg-mini-btn', `${dx > 0 ? '+' : ''}${dx}m`);
      b.type = 'button';
      b.addEventListener('click', () => {
        const item = placed.find((p) => p.instanceId === selectedId);
        if (item) moveSelected(item.x + dx, item.z);
      });
      xBtns.append(b);
    }
    xRow.append(xLbl, xRangeEl, xBtns);

    // Z control
    const zRow = el('div', 'pg-ctrl');
    const zLbl = el('div', 'pg-ctrl-lbl');
    zValEl = el('span', 'pg-mono', '0.00m');
    zLbl.append(el('span', '', 'Move Z (Back / Front)'), zValEl);
    zRangeEl = el('input');
    zRangeEl.type = 'range';
    zRangeEl.min = String(DECK_BOUNDS.minZ);
    zRangeEl.max = String(DECK_BOUNDS.maxZ);
    zRangeEl.step = '0.1';
    zRangeEl.addEventListener('input', () => {
      const item = placed.find((p) => p.instanceId === selectedId);
      if (item) moveSelected(item.x, Number(zRangeEl.value));
    });
    const zBtns = el('div', 'pg-nudge-row');
    for (const dz of [-0.5, -0.1, 0.1, 0.5]) {
      const b = el('button', 'btn pg-mini-btn', `${dz > 0 ? '+' : ''}${dz}m`);
      b.type = 'button';
      b.addEventListener('click', () => {
        const item = placed.find((p) => p.instanceId === selectedId);
        if (item) moveSelected(item.x, item.z + dz);
      });
      zBtns.append(b);
    }
    zRow.append(zLbl, zRangeEl, zBtns);

    // Rotation control
    const rRow = el('div', 'pg-ctrl');
    const rLbl = el('div', 'pg-ctrl-lbl');
    rotValEl = el('span', 'pg-mono', '0°');
    rLbl.append(el('span', '', 'Rotate Yaw'), rotValEl);
    rotRangeEl = el('input');
    rotRangeEl.type = 'range';
    rotRangeEl.min = '0';
    rotRangeEl.max = '345';
    rotRangeEl.step = '15';
    rotRangeEl.addEventListener('input', () => rotateSelected(Number(rotRangeEl.value)));
    const rBtns = el('div', 'pg-nudge-row');
    for (const dd of [-90, -15, 15, 90]) {
      const b = el('button', 'btn pg-mini-btn', `${dd > 0 ? '+' : ''}${dd}°`);
      b.type = 'button';
      b.addEventListener('click', () => {
        const item = placed.find((p) => p.instanceId === selectedId);
        if (item) rotateSelected(item.rotDeg + dd);
      });
      rBtns.append(b);
    }
    rRow.append(rLbl, rotRangeEl, rBtns);

    // Height / Stack control
    const yRow = el('div', 'pg-ctrl');
    const yLbl = el('div', 'pg-ctrl-lbl');
    yValEl = el('span', 'pg-mono', '0.00m');
    yLbl.append(el('span', '', 'Elevation / Stacking (Y)'), yValEl);
    const yBtns = el('div', 'pg-nudge-row');
    const stackNowBtn = el('button', 'btn pg-mini-btn', 'Stack Top');
    stackNowBtn.type = 'button';
    stackNowBtn.id = 'pg-stack-btn';
    stackNowBtn.addEventListener('click', stackSelectedOnHighestOverlap);
    const dropBtn = el('button', 'btn pg-mini-btn', 'Drop Y=0');
    dropBtn.type = 'button';
    dropBtn.addEventListener('click', () => setSelectedY(0));
    const upBtn = el('button', 'btn pg-mini-btn', '+0.25m');
    upBtn.type = 'button';
    upBtn.addEventListener('click', () => {
      const item = placed.find((p) => p.instanceId === selectedId);
      if (item) setSelectedY(item.y + 0.25);
    });
    const downBtn = el('button', 'btn pg-mini-btn', '-0.25m');
    downBtn.type = 'button';
    downBtn.addEventListener('click', () => {
      const item = placed.find((p) => p.instanceId === selectedId);
      if (item) setSelectedY(item.y - 0.25);
    });
    yBtns.append(stackNowBtn, dropBtn, upBtn, downBtn);
    yRow.append(yLbl, yBtns);

    // Duplicate & Delete
    const actionBtns = el('div', 'pg-nudge-row');
    const dupBtn = el('button', 'btn pg-mini-btn', 'Duplicate');
    dupBtn.type = 'button';
    dupBtn.id = 'pg-dup-btn';
    dupBtn.addEventListener('click', () => void duplicateSelected());
    const delBtn = el('button', 'btn pg-mini-btn pg-danger', 'Delete');
    delBtn.type = 'button';
    delBtn.id = 'pg-del-btn';
    delBtn.addEventListener('click', deleteSelected);
    actionBtns.append(dupBtn, delBtn);

    inspectorControlsEl.append(
      selectedTitleEl,
      selectedCoordsEl,
      stackToggleLabel,
      xRow,
      zRow,
      rRow,
      yRow,
      actionBtns,
    );

    const placedHead = el('div', 'pg-panel-head pg-placed-head', 'Placed Pieces');
    placedListEl = el('div', 'pg-placed-list');

    inspector.append(emptyInspectorEl, inspectorControlsEl, placedHead, placedListEl);

    workspace.append(palette, stageWrap, inspector);
    shell.append(bar, workspace);
    container.append(shell);
    renderPalette();
    syncPlacedListUI();
  }

  async function ensureMounted() {
    if (mounted || mounting) return;
    mounting = true;
    buildUI();
    try {
      const [viewerMod, loaderMod] = await Promise.all([
        import(VIEWER_URL),
        import(GLTF_LOADER_URL),
      ]);
      gltfLoader = new loaderMod.GLTFLoader();
      gltfLoader.setCrossOrigin('anonymous');

      const stageCatalog = {
        version: 1,
        project: { slug: 'kit-rooftop', title: 'Rooftop Kitbash Playground' },
        pieces: [{ item_id: '__stage__', title: 'Rooftop Deck', size_m: [14, 4.5, 10], files: {} }],
      };

      viewerHandle = await viewerMod.mount(stageEl, {
        catalog: stageCatalog,
        mode: 'scene',
        look: 'day',
        ground: { kind: 'slate' },
        placeholder: 'none',
        labels: false,
        animControl: false,
        camera: {
          azimuth: -24, elevation: 26, target: [0, 1.4, 0], fov: 40,
          distance: starterCameraDistance(stageEl.clientWidth, stageEl.clientHeight),
        },
        extras: (three) => {
          THREE = three;
          rootGroup = new THREE.Group();
          rootGroup.name = 'rooftop_kitbash_root';
          slabGroup = buildRooftopSlabGroup(THREE);
          propsGroup = new THREE.Group();
          propsGroup.name = 'placed_rooftop_props';
          rootGroup.add(slabGroup, propsGroup);
          return {
            object: rootGroup,
            onFrame: () => {},
            pick: true,
          };
        },
        onPick: (info) => {
          if (info?.extra && typeof info.extra === 'string' && info.extra.startsWith('inst-')) {
            selectItem(info.extra);
          }
        },
      });

      mounted = true;
      await loadStarterPreset();

      window.addEventListener('keydown', (e) => {
        if (container.closest('[hidden]')) return;
        const tag = e.target?.tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
        const item = placed.find((p) => p.instanceId === selectedId);
        if (!item) return;
        if (e.key === 'ArrowLeft') { e.preventDefault(); moveSelected(item.x - 0.25, item.z); }
        else if (e.key === 'ArrowRight') { e.preventDefault(); moveSelected(item.x + 0.25, item.z); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); moveSelected(item.x, item.z - 0.25); }
        else if (e.key === 'ArrowDown') { e.preventDefault(); moveSelected(item.x, item.z + 0.25); }
        else if (e.key === 'r' || e.key === 'R') { e.preventDefault(); rotateSelected(item.rotDeg + 15); }
        else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); deleteSelected(); }
      });
    } catch (err) {
      setStatus(`Playground could not initialize 3D view: ${err?.message || 'WebGL unavailable'}`);
    } finally {
      mounting = false;
    }
  }

  return {
    open: ensureMounted,
    spawnProp,
    loadStarterPreset,
    clearAll,
    exportFormat: runExport,
    getState: () => ({
      mounted,
      count: placed.length,
      selectedId,
      items: placed.map((p) => ({
        instanceId: p.instanceId,
        propId: p.propId,
        x: p.x,
        y: p.y,
        z: p.z,
        rotDeg: p.rotDeg,
      })),
    }),
  };
}
