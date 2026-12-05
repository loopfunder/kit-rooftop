import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import {
  cpSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  renameSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { ALLOWED_EXTENSIONS, checkPropBundle } from '../tools/desk-check/prop-part.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');

function makeTempBundle(slotId = 'r004') {
  const base = mkdtempSync(join(tmpdir(), `kit-rooftop-hardening-${slotId}-`));
  const dest = join(base, slotId);
  cpSync(join(ROOT, 'parts', slotId), dest, { recursive: true });
  return { base, dest };
}

function mutateGltfAndCheck(slotId, mutate, options = {}) {
  const { base, dest } = makeTempBundle(slotId);
  try {
    const gltfPath = join(dest, 'part.gltf');
    const doc = JSON.parse(readFileSync(gltfPath, 'utf8'));
    mutate(doc, dest);
    writeFileSync(gltfPath, JSON.stringify(doc));
    return checkPropBundle(dest, options);
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
}

function makeFakeJpeg(width, height) {
  // Minimal JPEG with SOI + SOF0 (0xFFC0) containing width & height + EOI
  const buf = Buffer.alloc(2 + 2 + 11 + 2);
  let o = 0;
  buf[o++] = 0xff; buf[o++] = 0xd8; // SOI
  buf[o++] = 0xff; buf[o++] = 0xc0; // SOF0
  buf.writeUInt16BE(11, o); o += 2; // segment length
  buf[o++] = 8;                     // precision
  buf.writeUInt16BE(height, o); o += 2;
  buf.writeUInt16BE(width, o); o += 2;
  buf[o++] = 1;                     // components
  buf[o++] = 1; buf[o++] = 0x11; buf[o++] = 0;
  buf[o++] = 0xff; buf[o++] = 0xd9; // EOI
  return buf;
}

function runAstCheckOnSource(src) {
  const dir = mkdtempSync(join(tmpdir(), 'kit-ast-test-'));
  try {
    const p = join(dir, 'build.py');
    writeFileSync(p, src, 'utf8');
    try {
      const out = execFileSync('python3', [join(ROOT, 'tools/desk-check/ast-check.py'), p], {
        encoding: 'utf8',
        stdio: ['ignore', 'pipe', 'pipe'],
      });
      return JSON.parse(out);
    } catch (err) {
      return JSON.parse(err.stdout);
    }
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// ---------- Spec A: Tier 1 gate (prop-part.mjs) ----------

test('A.1 rejects .DS_Store, symlinks, and non-regular entries in bundle', () => {
  // .DS_Store as 4th file
  {
    const { base, dest } = makeTempBundle('r004');
    try {
      writeFileSync(join(dest, '.DS_Store'), 'arbitrary contributor bytes');
      const v = checkPropBundle(dest);
      assert.equal(v.status, 'REJECTED');
    } finally {
      rmSync(base, { recursive: true, force: true });
    }
  }

  // Symlinked part.json
  {
    const { base, dest } = makeTempBundle('r004');
    try {
      const real = join(base, 'outside.json');
      renameSync(join(dest, 'part.json'), real);
      symlinkSync(real, join(dest, 'part.json'));
      const v = checkPropBundle(dest);
      assert.equal(v.status, 'REJECTED');
      assert.ok(v.errors.some((e) => /symlink|regular/i.test(e)), `Got: ${v.errors.join('; ')}`);
    } finally {
      rmSync(base, { recursive: true, force: true });
    }
  }

  // Subdirectory replacing part.json
  {
    const { base, dest } = makeTempBundle('r004');
    try {
      rmSync(join(dest, 'part.json'));
      mkdirSync(join(dest, 'part.json'));
      const v = checkPropBundle(dest);
      assert.equal(v.status, 'REJECTED');
    } finally {
      rmSync(base, { recursive: true, force: true });
    }
  }
});

test('A.2 rejects path-traversal and invalid slot ids without crashing', () => {
  const { base, dest } = makeTempBundle('r004');
  try {
    const v1 = checkPropBundle(dest, { slot: '../../package' });
    assert.equal(v1.status, 'REJECTED');
    assert.ok(v1.errors.some((e) => /slot/i.test(e)));

    const v2 = checkPropBundle(dest, { slot: '../project' });
    assert.equal(v2.status, 'REJECTED');

    const v3 = checkPropBundle(dest, { slot: 'r004/../../package' });
    assert.equal(v3.status, 'REJECTED');
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('A.4 rejects multi-scene, bad doc.scene, cameras/animations/skins/extras/lights, >256 nodes, cycles, DAGs, orphans', () => {
  // Second scene with far-away node
  let v = mutateGltfAndCheck('r004', (d) => {
    d.nodes.push({ name: 'r004_x', mesh: 0, translation: [500, 0, 0] });
    d.scenes.push({ nodes: [d.nodes.length - 1] });
  });
  assert.equal(v.status, 'REJECTED');

  // doc.scene != 0
  v = mutateGltfAndCheck('r004', (d) => { d.scene = 1; });
  assert.equal(v.status, 'REJECTED');

  // cameras, animations, skins, top-level extras, KHR_lights_punctual
  for (const [label, fn] of [
    ['cameras', (d) => { d.cameras = [{ type: 'perspective', perspective: { yfov: 1, znear: 0.1 } }]; }],
    ['animations', (d) => { d.animations = [{ channels: [], samplers: [] }]; }],
    ['skins', (d) => { d.skins = [{ joints: [0] }]; }],
    ['extras', (d) => { d.extras = { note: 'x'.repeat(100) }; }],
    ['KHR_lights_punctual', (d) => { d.extensions = { KHR_lights_punctual: { lights: [] } }; }],
  ]) {
    v = mutateGltfAndCheck('r004', fn);
    assert.equal(v.status, 'REJECTED', `Expected REJECTED for ${label}`);
  }

  // >256 nodes
  v = mutateGltfAndCheck('r004', (d) => {
    const start = d.nodes.length;
    for (let i = start; i <= 260; i++) {
      d.nodes.push({ name: `r004_n${i}` });
      d.scenes[0].nodes.push(i);
    }
  });
  assert.equal(v.status, 'REJECTED');

  // Child cycle
  v = mutateGltfAndCheck('r004', (d) => { d.nodes[0].children = [0]; });
  assert.equal(v.status, 'REJECTED');

  // Diamond DAG (shared child visited twice)
  v = mutateGltfAndCheck('r004', (d) => {
    const base = d.nodes.length;
    for (let i = 0; i < 14; i++) {
      d.nodes.push({ name: `r004_d${i}`, children: [base + i + 1, base + i + 1] });
    }
    d.nodes.push({ name: 'r004_leaf', mesh: 1 });
    d.scenes[0].nodes.push(base);
  });
  assert.equal(v.status, 'REJECTED');

  // Orphan node outside scene
  v = mutateGltfAndCheck('r004', (d) => {
    d.nodes.push({ name: 'Cube', mesh: 0, translation: [500, 500, 500] });
  });
  assert.equal(v.status, 'REJECTED');
});

test('A.5 rejects non-finite transforms, wrong TRS/matrix lengths, and non-finite positions', () => {
  // scale with null (JSON representation of 1e999)
  let v = mutateGltfAndCheck('r004', (d) => { d.nodes[0].scale = [1e999, 1e999, 1e999]; });
  assert.equal(v.status, 'REJECTED');

  // scale overflowing to Infinity when multiplying
  v = mutateGltfAndCheck('r004', (d) => { d.nodes[0].scale = [1e308, 1e308, 1e308]; });
  assert.equal(v.status, 'REJECTED');

  // Wrong matrix length
  v = mutateGltfAndCheck('r004', (d) => { d.nodes[0].matrix = [1, 0, 0]; });
  assert.equal(v.status, 'REJECTED');

  // Wrong translation length
  v = mutateGltfAndCheck('r004', (d) => { d.nodes[0].translation = [0, 0]; });
  assert.equal(v.status, 'REJECTED');

  // NaN float inside POSITION buffer
  v = mutateGltfAndCheck('r004', (d) => {
    const acc = d.accessors[d.meshes[0].primitives[0].attributes.POSITION];
    const bv = d.bufferViews[acc.bufferView];
    const uri = d.buffers[bv.buffer].uri;
    const raw = Buffer.from(uri.split(';base64,')[1], 'base64');
    const off = (bv.byteOffset || 0) + (acc.byteOffset || 0);
    raw.writeFloatLE(Number.NaN, off);
    d.buffers[bv.buffer].uri = `data:application/octet-stream;base64,${raw.toString('base64')}`;
  });
  assert.equal(v.status, 'REJECTED');
});

test('A.6 rejects sparse accessors, bad POSITION type, and out-of-bounds accessor/bufferView', () => {
  // Sparse accessor on POSITION
  let v = mutateGltfAndCheck('r004', (d) => {
    const a = d.accessors[d.meshes[0].primitives[0].attributes.POSITION];
    a.sparse = { count: 1, indices: { bufferView: 0, componentType: 5125 }, values: { bufferView: 0 } };
  });
  assert.equal(v.status, 'REJECTED');

  // Accessor count beyond buffer (must not crash/OOM)
  v = mutateGltfAndCheck('r004', (d) => {
    d.accessors[d.meshes[0].primitives[0].attributes.POSITION].count = 5_000_000;
  });
  assert.equal(v.status, 'REJECTED');

  // Non-FLOAT POSITION
  v = mutateGltfAndCheck('r004', (d) => {
    d.accessors[d.meshes[0].primitives[0].attributes.POSITION].componentType = 5123;
  });
  assert.equal(v.status, 'REJECTED');

  // Missing bufferView on POSITION
  v = mutateGltfAndCheck('r004', (d) => {
    delete d.accessors[d.meshes[0].primitives[0].attributes.POSITION].bufferView;
  });
  assert.equal(v.status, 'REJECTED');
});

test('A.7 rejects non-TRIANGLES primitive mode and missing/invalid primitive material', () => {
  let v = mutateGltfAndCheck('r004', (d) => {
    d.meshes.forEach((m) => m.primitives.forEach((p) => { p.mode = 1; }));
  });
  assert.equal(v.status, 'REJECTED');

  v = mutateGltfAndCheck('r004', (d) => {
    d.meshes.forEach((m) => m.primitives.forEach((p) => { delete p.material; }));
  });
  assert.equal(v.status, 'REJECTED');

  v = mutateGltfAndCheck('r004', (d) => {
    d.meshes[0].primitives[0].material = 999;
  });
  assert.equal(v.status, 'REJECTED');
});

test('A.8 enforces material-to-texture binding, roles, same kit material, and no unused materials/images', () => {
  // Texture indices pointing nowhere
  let v = mutateGltfAndCheck('r004', (d) => {
    d.materials.forEach((m) => {
      m.pbrMetallicRoughness.baseColorTexture.index = 999;
      m.normalTexture.index = 999;
    });
  });
  assert.equal(v.status, 'REJECTED');

  // Roles swapped (albedo <-> normal)
  v = mutateGltfAndCheck('r004', (d) => {
    const m = d.materials[0];
    const p = m.pbrMetallicRoughness;
    [p.baseColorTexture, m.normalTexture] = [m.normalTexture, p.baseColorTexture];
  });
  assert.equal(v.status, 'REJECTED');

  // Mixed kit materials on one material (borrow material[1]'s albedo onto material[0])
  v = mutateGltfAndCheck('r004', (d) => {
    d.materials[0].pbrMetallicRoughness.baseColorTexture = {
      ...d.materials[1].pbrMetallicRoughness.baseColorTexture,
    };
  });
  assert.equal(v.status, 'REJECTED');

  // Unreferenced extra material
  v = mutateGltfAndCheck('r004', (d) => {
    d.materials.push(JSON.parse(JSON.stringify(d.materials[0])));
  });
  assert.equal(v.status, 'REJECTED');

  // Unused extra image (valid manifest image not referenced by any material)
  v = mutateGltfAndCheck('r004', (d) => {
    d.images.push(JSON.parse(JSON.stringify(d.images[0])));
  });
  assert.equal(v.status, 'REJECTED');
});

test('A.9 enforces material scalars, manifest-backed extensions, and removes KHR_texture_transform', () => {
  assert.equal(ALLOWED_EXTENSIONS.has('KHR_texture_transform'), false);

  // Forged baseColorFactor
  let v = mutateGltfAndCheck('r004', (d) => {
    d.materials[0].pbrMetallicRoughness.baseColorFactor = [1, 0, 1, 1];
  });
  assert.equal(v.status, 'REJECTED');

  // Forged metallicFactor / roughnessFactor
  v = mutateGltfAndCheck('r004', (d) => {
    d.materials[0].pbrMetallicRoughness.roughnessFactor = 0.2;
  });
  assert.equal(v.status, 'REJECTED');

  // Forged emissiveFactor on non-emissive material
  v = mutateGltfAndCheck('r004', (d) => {
    d.materials[0].emissiveFactor = [1, 1, 1];
  });
  assert.equal(v.status, 'REJECTED');

  // Forged emissiveStrength on warm_lantern_glow (manifest says 3.2)
  v = mutateGltfAndCheck('r004', (d) => {
    const lantern = d.materials.find((m) => m.name === 'warm_lantern_glow');
    lantern.extensions.KHR_materials_emissive_strength.emissiveStrength = 50.0;
  });
  assert.equal(v.status, 'REJECTED');

  // Forged clearcoat on non-clearcoat material
  v = mutateGltfAndCheck('r005', (d) => {
    const brick = d.materials.find((m) => m.name === 'aged_red_brick');
    brick.extensions = { KHR_materials_clearcoat: { clearcoatFactor: 1, clearcoatRoughnessFactor: 0.08 } };
  });
  assert.equal(v.status, 'REJECTED');

  // KHR_texture_transform rejected
  v = mutateGltfAndCheck('r004', (d) => {
    d.extensionsUsed = ['KHR_texture_transform'];
  });
  assert.equal(v.status, 'REJECTED');
});

test('A.10 decodes JPEG SOF dimensions and enforces limits.max_texture_dim', () => {
  const bigJpg = makeFakeJpeg(2048, 2048);
  const v = mutateGltfAndCheck('r004', (d) => {
    d.images[0].uri = `data:image/jpeg;base64,${bigJpg.toString('base64')}`;
  });
  assert.equal(v.status, 'REJECTED');
  assert.ok(
    v.errors.some((e) => /max_texture_dim|2048x2048/i.test(e)),
    `Expected max_texture_dim error, got: ${v.errors.join('; ')}`,
  );
});

// ---------- Spec D: AST linter (ast-check.py) ----------

test('D. AST lint flags bpy alias/from-import, restricts kit.lib.materials imports, requires top-level def build', () => {
  // import bpy as b
  let r = runAstCheckOnSource('import bpy as b\ndef build():\n    pass\n');
  assert.equal(r.ok, false);

  // from bpy import data
  r = runAstCheckOnSource('from bpy import data\ndef build():\n    pass\n');
  assert.equal(r.ok, false);

  // from kit.lib.materials import Path, json
  r = runAstCheckOnSource('from kit.lib.materials import Path, json\ndef build():\n    pass\n');
  assert.equal(r.ok, false);

  // from kit.lib.materials import *
  r = runAstCheckOnSource('from kit.lib.materials import *\ndef build():\n    pass\n');
  assert.equal(r.ok, false);

  // Allowed kit.lib.materials symbols
  r = runAstCheckOnSource(
    'from kit.lib.materials import load_material, apply_box_uv, VALID_MATERIALS\ndef build():\n    pass\n',
  );
  assert.equal(r.ok, true, `Unexpected errors: ${r.errors}`);

  // Nested def build only
  r = runAstCheckOnSource('class A:\n    def build(self):\n        pass\n');
  assert.equal(r.ok, false);

  // Docstring clarifies it is a lint, not a security boundary
  const astSource = readFileSync(join(ROOT, 'tools/desk-check/ast-check.py'), 'utf8');
  assert.match(astSource, /not a security boundary/i);
});

// ---------- Spec C: build_part.py & kit/lib/materials.py ----------

test('C.1 & C.2 build_part.py inline_gltf blocks path traversal, verifies data: images, and documents untrusted process', () => {
  const buildPartSrc = readFileSync(join(ROOT, 'tools/build_part.py'), 'utf8');
  assert.match(buildPartSrc, /untrusted/i);

  const pyScript = `
import base64, hashlib, importlib.util, json, sys, tempfile, types
from pathlib import Path

sys.modules["bpy"] = types.ModuleType("bpy")
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("bp", root / "tools/build_part.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

manifest = json.loads((root / "kit/materials/manifest.json").read_text())
allowed = manifest["allowed_sha256"]

with tempfile.TemporaryDirectory() as td:
    work = Path(td)
    exp = work / "export"
    exp.mkdir()
    (work / "outside.bin").write_bytes(b"secret outside bytes")
    (work / "outside.jpg").write_bytes((root / "kit/materials/weathered_cedar_albedo.jpg").read_bytes())

    # 1. Buffer URI escaping base_dir must raise
    g1 = exp / "t1.gltf"
    g1.write_text(json.dumps({"buffers": [{"uri": "../outside.bin"}], "images": []}))
    try:
        bp.inline_gltf(g1, work / "out1.gltf", allowed)
        raise AssertionError("Expected traversal error for ../outside.bin")
    except (ValueError, RuntimeError):
        pass

    # 2. Image URI escaping base_dir must raise
    g2 = exp / "t2.gltf"
    g2.write_text(json.dumps({"buffers": [], "images": [{"uri": "../outside.jpg"}]}))
    try:
        bp.inline_gltf(g2, work / "out2.gltf", allowed)
        raise AssertionError("Expected traversal error for ../outside.jpg")
    except (ValueError, RuntimeError):
        pass

    # 3. Pre-embedded data: URI with unknown SHA-256 must raise
    g3 = exp / "t3.gltf"
    g3.write_text(json.dumps({"buffers": [], "images": [{"uri": "data:image/jpeg;base64,AAAA"}]}))
    try:
        bp.inline_gltf(g3, work / "out3.gltf", allowed)
        raise AssertionError("Expected error for unknown data: image")
    except (ValueError, RuntimeError):
        pass

    # 4. Pre-embedded data: URI with valid manifest SHA-256 must succeed
    valid_bytes = (root / "kit/materials/weathered_cedar_albedo.jpg").read_bytes()
    valid_uri = "data:image/jpeg;base64," + base64.b64encode(valid_bytes).decode("ascii")
    g4 = exp / "t4.gltf"
    g4.write_text(json.dumps({"buffers": [], "images": [{"uri": valid_uri}]}))
    bp.inline_gltf(g4, work / "out4.gltf", allowed)
    assert (work / "out4.gltf").is_file()

print("OK")
`;
  const out = execFileSync('python3', ['-c', pyScript, ROOT], { encoding: 'utf8' });
  assert.equal(out.trim(), 'OK');
});

test('C.3 kit/lib/materials.py load_material rejects pre-existing foreign bpy.data.materials', () => {
  const pyScript = `
import importlib.util, sys, types
from pathlib import Path

# Minimal stub bpy sufficient for load_material()
class _FakeInput:
    def __init__(self): self.default_value = None
class _FakeNode:
    def __init__(self, kind):
        self.kind = kind
        self.location = (0, 0)
        self.image = None
        self.inputs = {k: _FakeInput() for k in ("Surface", "Base Color", "Color", "Roughness", "Metallic", "Normal", "Strength", "Coat Weight", "Coat Roughness", "Emission Color", "Emission Strength")}
        self.outputs = {k: object() for k in ("BSDF", "Color", "Green", "Blue", "Normal")}
class _FakeNodes(list):
    def clear(self): super().clear()
    def new(self, kind):
        n = _FakeNode(kind); self.append(n); return n
class _FakeLinks:
    def new(self, a, b): pass
class _FakeNodeTree:
    def __init__(self): self.nodes = _FakeNodes(); self.links = _FakeLinks()
class _FakeMat:
    def __init__(self, name): self.name = name; self.node_tree = _FakeNodeTree()
class _FakeImage:
    def __init__(self, name):
        self.name = name
        self.colorspace_settings = types.SimpleNamespace(name="sRGB")
class _FakeStore(dict):
    def new(self, name):
        obj = _FakeMat(name); self[name] = obj; return obj
class _FakeImageStore(dict):
    def load(self, path, check_existing=True):
        img = _FakeImage(Path(path).name); self[img.name] = img; return img

fake_bpy = types.ModuleType("bpy")
fake_bpy.types = types.SimpleNamespace(Image=_FakeImage, Material=_FakeMat, Mesh=object)
fake_bpy.data = types.SimpleNamespace(materials=_FakeStore(), images=_FakeImageStore())
sys.modules["bpy"] = fake_bpy

root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("kit_materials", root / "kit/lib/materials.py")
km = importlib.util.module_from_spec(spec)
spec.loader.exec_module(km)

# 1. Pre-existing material not created by load_material MUST raise
fake_bpy.data.materials["weathered_cedar"] = _FakeMat("weathered_cedar")
try:
    km.load_material("weathered_cedar")
    raise AssertionError("Expected load_material to reject pre-existing foreign material")
except (RuntimeError, ValueError):
    pass

# 2. Fresh material created by load_material succeeds, and second call returns same material
m1 = km.load_material("cast_iron_dark")
m2 = km.load_material("cast_iron_dark")
assert m1 is m2
print("OK")
`;
  const out = execFileSync('python3', ['-c', pyScript, ROOT], { encoding: 'utf8' });
  assert.equal(out.trim(), 'OK');
});

// ---------- Spec B: rebuild-compare.py ----------

function runRebuildCompare(args) {
  const script = join(ROOT, 'tools/desk-check/rebuild-compare.py');
  try {
    const out = execFileSync('python3', [script, ...args], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    return { code: 0, json: JSON.parse(out) };
  } catch (err) {
    assert.ok(err.stdout && err.stdout.trim().length > 0, `Expected JSON stdout on failure, stderr=${err.stderr}`);
    return { code: err.status, json: JSON.parse(err.stdout) };
  }
}

test('B.2 rebuild-compare.py supports --rebuilt without launching Blender and documents Tier 2 isolation', () => {
  const src = readFileSync(join(ROOT, 'tools/desk-check/rebuild-compare.py'), 'utf8');
  assert.match(src, /Tier 2/i);
  assert.match(src, /--disable-autoexec/);

  const partDir = join(ROOT, 'parts/r004');
  const gltfPath = join(partDir, 'part.gltf');
  const res = runRebuildCompare([partDir, '--rebuilt', gltfPath, '--json']);
  assert.equal(res.code, 0, `Unexpected failure: ${JSON.stringify(res.json)}`);
  assert.equal(res.json.status, 'ACCEPTED');
});

test('B.3 & B.5 rebuild-compare.py rejects malformed/hostile glTF graphs and non-finite inputs as JSON REJECTED', () => {
  const partDir = join(ROOT, 'parts/r004');
  const rebPath = join(partDir, 'part.gltf');
  const orig = JSON.parse(readFileSync(rebPath, 'utf8'));

  const runMutated = (label, mutator, rawText = null) => {
    const tmp = mkdtempSync(join(tmpdir(), 'kit-rc-test-'));
    try {
      const subPath = join(tmp, 'sub.gltf');
      if (rawText !== null) {
        writeFileSync(subPath, rawText, 'utf8');
      } else {
        const doc = structuredClone(orig);
        mutator(doc);
        writeFileSync(subPath, JSON.stringify(doc), 'utf8');
      }
      const res = runRebuildCompare([partDir, '--submitted', subPath, '--rebuilt', rebPath, '--json']);
      assert.equal(res.code, 1, `${label}: expected exit code 1`);
      assert.equal(res.json.status, 'REJECTED', `${label}: expected REJECTED`);
      assert.ok(Array.isArray(res.json.errors) && res.json.errors.length > 0, `${label}: expected non-empty errors`);
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
  };

  // Child cycle
  runMutated('child cycle', (d) => { d.nodes[0].children = [0]; });

  // Diamond DAG / shared child
  runMutated('shared child', (d) => {
    d.nodes.push({ name: 'r004_leaf' });
    const leaf = d.nodes.length - 1;
    d.nodes[0].children = [leaf, leaf];
  });

  // >256 nodes
  runMutated('>256 nodes', (d) => {
    for (let i = d.nodes.length; i <= 260; i++) {
      d.nodes.push({ name: `r004_extra_${i}` });
      d.scenes[0].nodes.push(i);
    }
  });

  // Extra geometry in a second scene
  runMutated('second scene', (d) => {
    d.nodes.push({ name: 'r004_second', mesh: 0, translation: [500, 0, 0] });
    d.scenes.push({ nodes: [d.nodes.length - 1] });
  });

  // Orphan node unreachable from scene
  runMutated('orphan node', (d) => {
    d.nodes.push({ name: 'r004_orphan', mesh: 0 });
  });

  // Sparse accessor
  runMutated('sparse accessor', (d) => {
    const a = d.accessors[d.meshes[0].primitives[0].attributes.POSITION];
    a.sparse = { count: 1, indices: { bufferView: 0, componentType: 5125 }, values: { bufferView: 0 } };
  });

  // Primitive mode != 4
  runMutated('mode LINES', (d) => { d.meshes[0].primitives[0].mode = 1; });

  // Accessor out of bounds
  runMutated('accessor OOB', (d) => { d.accessors[d.meshes[0].primitives[0].attributes.POSITION].count = 5_000_000; });

  // Raw JSON 1e999 overflow float
  const rawOverflow = JSON.stringify(orig).replace(
    `"name":"${orig.nodes[0].name}"`,
    `"name":"${orig.nodes[0].name}","scale":[1e999,1e999,1e999]`,
  );
  runMutated('1e999 overflow scale', null, rawOverflow);

  // Raw JSON NaN constant
  const rawNaN = JSON.stringify(orig).replace(
    `"name":"${orig.nodes[0].name}"`,
    `"name":"${orig.nodes[0].name}","translation":[NaN,0,0]`,
  );
  runMutated('JSON NaN translation', null, rawNaN);

  // Invalid JSON file (B.5)
  runMutated('corrupt JSON', null, '{not valid json');

  // Missing --rebuilt file (B.5)
  const missing = runRebuildCompare([partDir, '--rebuilt', join(ROOT, 'does-not-exist.gltf'), '--json']);
  assert.equal(missing.code, 1);
  assert.equal(missing.json.status, 'REJECTED');
});

test('B.4 rebuild-compare.py compares node names, material names, normals, UVs, material properties, extensions, and rejects extras/cameras', () => {
  const partDir = join(ROOT, 'parts/r004');
  const rebPath = join(partDir, 'part.gltf');
  const orig = JSON.parse(readFileSync(rebPath, 'utf8'));

  const expectRejected = (label, mutator) => {
    const tmp = mkdtempSync(join(tmpdir(), 'kit-rc-b4-'));
    try {
      const doc = structuredClone(orig);
      mutator(doc);
      const subPath = join(tmp, 'sub.gltf');
      writeFileSync(subPath, JSON.stringify(doc), 'utf8');
      const res = runRebuildCompare([partDir, '--submitted', subPath, '--rebuilt', rebPath, '--json']);
      assert.equal(res.code, 1, `${label}: expected exit code 1`);
      assert.equal(res.json.status, 'REJECTED', `${label}: expected REJECTED`);
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
  };

  // Node renamed
  expectRejected('renamed node', (d) => { d.nodes[0].name = 'r004_renamed'; });

  // Primitive material stripped
  expectRejected('stripped material', (d) => { delete d.meshes[0].primitives[0].material; });

  // Primitive material swapped to another existing material
  expectRejected('swapped primitive material', (d) => {
    d.meshes[0].primitives[0].material = (d.meshes[0].primitives[0].material + 1) % d.materials.length;
  });

  // TEXCOORD_0 tampered (shift U by +0.25 in buffer)
  expectRejected('tampered TEXCOORD_0', (d) => {
    const acc = d.accessors[d.meshes[0].primitives[0].attributes.TEXCOORD_0];
    const bv = d.bufferViews[acc.bufferView];
    const raw = Buffer.from(d.buffers[bv.buffer].uri.split(';base64,')[1], 'base64');
    const off = (bv.byteOffset || 0) + (acc.byteOffset || 0);
    raw.writeFloatLE(raw.readFloatLE(off) + 0.25, off);
    d.buffers[bv.buffer].uri = `data:application/octet-stream;base64,${raw.toString('base64')}`;
  });

  // NORMAL tampered (negate first normal vector)
  expectRejected('tampered NORMAL', (d) => {
    const acc = d.accessors[d.meshes[0].primitives[0].attributes.NORMAL];
    const bv = d.bufferViews[acc.bufferView];
    const raw = Buffer.from(d.buffers[bv.buffer].uri.split(';base64,')[1], 'base64');
    const off = (bv.byteOffset || 0) + (acc.byteOffset || 0);
    raw.writeFloatLE(-raw.readFloatLE(off), off);
    raw.writeFloatLE(-raw.readFloatLE(off + 4), off + 4);
    raw.writeFloatLE(-raw.readFloatLE(off + 8), off + 8);
    d.buffers[bv.buffer].uri = `data:application/octet-stream;base64,${raw.toString('base64')}`;
  });

  // Material texture slot swapped (same global image hash set, wrong slot binding)
  expectRejected('swapped material texture slots', (d) => {
    const m = d.materials[0];
    [m.pbrMetallicRoughness.baseColorTexture, m.normalTexture] = [
      m.normalTexture,
      m.pbrMetallicRoughness.baseColorTexture,
    ];
  });

  // Forged baseColorFactor
  expectRejected('forged baseColorFactor', (d) => {
    d.materials[0].pbrMetallicRoughness.baseColorFactor = [1, 0, 1, 1];
  });

  // Changed doubleSided
  expectRejected('changed doubleSided', (d) => {
    d.materials[0].doubleSided = false;
  });

  // Changed alphaMode
  expectRejected('changed alphaMode', (d) => {
    d.materials[0].alphaMode = 'BLEND';
  });

  // Forged material extension value
  expectRejected('forged emissiveStrength', (d) => {
    const lantern = d.materials.find((m) => m.name === 'warm_lantern_glow');
    lantern.extensions.KHR_materials_emissive_strength.emissiveStrength = 9.9;
  });

  // Mismatched extensionsUsed
  expectRejected('mismatched extensionsUsed', (d) => {
    d.extensionsUsed = [...(d.extensionsUsed || []), 'KHR_materials_clearcoat'];
  });

  // Disallowed top-level extras / cameras / animations / skins
  expectRejected('submitted extras', (d) => { d.extras = { payload: 'x' }; });
  expectRejected('submitted cameras', (d) => { d.cameras = [{ type: 'perspective', perspective: { yfov: 1, znear: 0.1 } }]; });
  expectRejected('submitted animations', (d) => { d.animations = [{ channels: [], samplers: [] }]; });
  expectRejected('submitted skins', (d) => { d.skins = [{ joints: [0] }]; });
});

// ---------- Cross-platform rebuilds: vertex order and float noise must not matter ----------

// Rewrites every primitive's vertex data in place. `order(n)` gives the new position of each old vertex;
// `noise(i, c)` is added to component c of vertex i; `tamper` may edit the typed arrays afterwards.
function rewriteVertices(doc, { order, noise = () => 0, tamper = null }) {
  const buf = Buffer.from(doc.buffers[0].uri.split(';base64,')[1], 'base64');
  const view = (accIdx) => {
    const acc = doc.accessors[accIdx];
    const bv = doc.bufferViews[acc.bufferView];
    const off = buf.byteOffset + (bv.byteOffset || 0) + (acc.byteOffset || 0);
    const comps = { SCALAR: 1, VEC2: 2, VEC3: 3 }[acc.type];
    const Typed = { 5126: Float32Array, 5123: Uint16Array, 5125: Uint32Array }[acc.componentType];
    assert.equal(off % Typed.BYTES_PER_ELEMENT, 0, 'seed buffers are aligned');
    return { arr: new Typed(buf.buffer, off, acc.count * comps), comps, acc };
  };
  const seen = new Set();
  doc.meshes.forEach((mesh, m) => mesh.primitives.forEach((prim, p) => {
    const key = prim.attributes.POSITION;
    if (seen.has(key)) return;
    seen.add(key);
    const n = doc.accessors[key].count;
    const map = order(n);
    for (const name of ['POSITION', 'NORMAL', 'TEXCOORD_0']) {
      const { arr, comps, acc } = view(prim.attributes[name]);
      const src = Float32Array.from(arr);
      for (let i = 0; i < n; i++) for (let c = 0; c < comps; c++) arr[map[i] * comps + c] = src[i * comps + c] + noise(i, c);
      delete acc.min;
      delete acc.max;
      if (name === 'POSITION') {
        const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
        for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) { min[c] = Math.min(min[c], arr[i * 3 + c]); max[c] = Math.max(max[c], arr[i * 3 + c]); }
        acc.min = min; acc.max = max;
      }
      if (tamper && m === 0 && p === 0) tamper(name, arr, comps);
    }
    const idx = view(prim.indices).arr;
    for (let i = 0; i < idx.length; i++) idx[i] = map[idx[i]];
  }));
  doc.buffers[0].uri = `data:application/octet-stream;base64,${buf.toString('base64')}`;
}

const reversed = (n) => Array.from({ length: n }, (_, i) => n - 1 - i);
// Deterministic sub-micron jitter, the size of float differences between a macOS and a Linux Blender build.
const jitter = (i, c) => (((i * 7 + c * 3) % 5) - 2) * 4e-7;

function compareAgainstSeed(slot, mutate) {
  const partDir = join(ROOT, 'parts', slot);
  const rebPath = join(partDir, 'part.gltf');
  const tmp = mkdtempSync(join(tmpdir(), 'kit-rc-perm-'));
  try {
    const doc = JSON.parse(readFileSync(rebPath, 'utf8'));
    mutate(doc);
    const subPath = join(tmp, 'sub.gltf');
    writeFileSync(subPath, JSON.stringify(doc), 'utf8');
    return runRebuildCompare([partDir, '--submitted', subPath, '--rebuilt', rebPath, '--json']);
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
}

test('rebuild-compare accepts permuted vertex order with cross-platform float noise', () => {
  for (const slot of ['r001', 'r004']) {
    const res = compareAgainstSeed(slot, (doc) => rewriteVertices(doc, { order: reversed, noise: jitter }));
    assert.equal(res.json.status, 'ACCEPTED', `${slot}: ${JSON.stringify(res.json.errors)}`);
  }
});

test('rebuild-compare still rejects a tampered normal or UV under permuted vertex order', () => {
  const flipNormal = (name, arr) => { if (name === 'NORMAL') { arr[0] = -arr[0]; arr[1] = -arr[1]; arr[2] = -arr[2]; } };
  const shiftUv = (name, arr) => { if (name === 'TEXCOORD_0') { arr[0] += 0.01; } };
  for (const [label, tamper] of [['normal', flipNormal], ['uv', shiftUv]]) {
    const res = compareAgainstSeed('r001', (doc) => rewriteVertices(doc, { order: reversed, noise: jitter, tamper }));
    assert.equal(res.json.status, 'REJECTED', `${label}: expected REJECTED`);
    assert.ok(res.json.errors.some((e) => e.includes('NORMAL') || e.includes('TEXCOORD_0')), `${label}: ${JSON.stringify(res.json.errors)}`);
  }
});

// ---------- Box UV projection axis must not flip on near-45-degree faces across CPUs ----------

test('apply_box_uv picks the same projection axis for normals within float noise of 45 degrees', () => {
  const pyScript = `
import json, math, sys, types
bpy = types.ModuleType("bpy")
bpy.types = types.SimpleNamespace(Image=object, Material=object, Mesh=object)
bpy.data = types.SimpleNamespace()
sys.modules["bpy"] = bpy
sys.path.insert(0, sys.argv[1])
from kit.lib.materials import box_uv_axis

h = math.sqrt(0.5)
out = {"clear": [box_uv_axis(0.0, 0.0, 1.0), box_uv_axis(-1.0, 0.0, 0.0), box_uv_axis(0.0, -1.0, 0.0)], "pairs": []}
planes = {"zx": lambda a, b: (b, 0.0, a), "zy": lambda a, b: (0.0, b, a), "xy": lambda a, b: (a, b, 0.0)}
for name, make in planes.items():
    for d in (1e-7, 1e-6, 2e-5):
        for sign in (1.0, -1.0):
            lo = box_uv_axis(*[sign * c for c in make(h - d, h + d)])
            eq = box_uv_axis(*[sign * c for c in make(h, h)])
            hi = box_uv_axis(*[sign * c for c in make(h + d, h - d)])
            out["pairs"].append([name, d, lo, eq, hi])
# Three-way corner: all components equal within noise.
t = 1.0 / math.sqrt(3.0)
out["corner"] = sorted({box_uv_axis(t + a, t + b, t + c) for a in (-1e-7, 0, 1e-7) for b in (-1e-7, 0, 1e-7) for c in (-1e-7, 0, 1e-7)})
print(json.dumps(out))
`;
  const out = JSON.parse(execFileSync('python3', ['-c', pyScript, ROOT], { encoding: 'utf8' }));
  assert.deepEqual(out.clear, ['z', 'x', 'y']);
  for (const [plane, d, lo, eq, hi] of out.pairs) {
    assert.ok(lo === eq && eq === hi, `plane ${plane} +/-${d}: axis flipped (${lo}, ${eq}, ${hi})`);
  }
  assert.equal(out.corner.length, 1, `corner normal flipped between ${out.corner.join(', ')}`);
});
