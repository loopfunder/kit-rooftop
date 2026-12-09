import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { checkPropBundle } from '../tools/desk-check/prop-part.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const SEED_SLOTS = ['r001', 'r002', 'r003', 'r004', 'r005'];

function makeTempBundle(slotId) {
  const base = mkdtempSync(join(tmpdir(), `kit-rooftop-test-${slotId}-`));
  const dest = join(base, slotId);
  cpSync(join(ROOT, 'parts', slotId), dest, { recursive: true });
  return { base, dest };
}

test('All 5 seed props pass deterministic sandbox gate (prop-part.mjs)', () => {
  for (const id of SEED_SLOTS) {
    const verdict = checkPropBundle(join(ROOT, 'parts', id));
    assert.equal(verdict.status, 'ACCEPTED', `${id} rejected: ${verdict.errors.join('; ')}`);
    assert.equal(verdict.metrics.files.length, 3);
    assert.ok(verdict.metrics.verified_textures >= 15, `${id} expected >= 15 verified kit textures`);
    assert.ok(verdict.metrics.build_py_bytes <= 65536, `${id} build.py exceeds 64 KiB`);
  }
});

test('Sandbox gate rejects non-CC0 licence and missing attested_original', () => {
  const { base, dest } = makeTempBundle('r004');
  try {
    const metaPath = join(dest, 'part.json');
    const meta = JSON.parse(readFileSync(metaPath, 'utf8'));

    // Wrong licence
    writeFileSync(metaPath, JSON.stringify({ ...meta, licence: 'CC-BY-4.0' }, null, 2));
    let v = checkPropBundle(dest);
    assert.equal(v.status, 'REJECTED');
    assert.ok(v.errors.some((e) => e.includes('Invalid licence')));

    // Missing attested_original
    writeFileSync(metaPath, JSON.stringify({ ...meta, attested_original: false }, null, 2));
    v = checkPropBundle(dest);
    assert.equal(v.status, 'REJECTED');
    assert.ok(v.errors.some((e) => e.includes('attested_original')));
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('Sandbox gate rejects extra 4th file in bundle (max_bundle_files = 3)', () => {
  const { base, dest } = makeTempBundle('r004');
  try {
    writeFileSync(join(dest, 'extra.txt'), 'not allowed');
    const v = checkPropBundle(dest);
    assert.equal(v.status, 'REJECTED');
    assert.ok(v.errors.some((e) => e.includes('max_bundle_files = 3')));
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('Sandbox gate AST check rejects forbidden imports, builtins, and dunder escapes', () => {
  const badSnippets = [
    ['import os\n', 'forbidden import'],
    ['import subprocess\n', 'forbidden import'],
    ['from pathlib import Path\n', 'forbidden from-import'],
    ['def evil():\n    return open("/etc/passwd")\n', 'forbidden builtin'],
    ['def evil():\n    return eval("1+1")\n', 'forbidden builtin'],
    ['def evil():\n    return ().__class__.__subclasses__()\n', 'forbidden dunder'],
    ['def evil():\n    return bpy.data.images.load("/tmp/x.jpg")\n', 'forbidden Blender I/O'],
  ];

  for (const [snippet, expected] of badSnippets) {
    const { base, dest } = makeTempBundle('r004');
    try {
      const pyPath = join(dest, 'build.py');
      const orig = readFileSync(pyPath, 'utf8');
      writeFileSync(pyPath, snippet + orig);
      const v = checkPropBundle(dest);
      assert.equal(v.status, 'REJECTED', `Expected rejection for snippet: ${snippet}`);
      assert.ok(
        v.errors.some((e) => e.includes(expected)),
        `Expected error containing '${expected}', got: ${v.errors.join('; ')}`,
      );
    } finally {
      rmSync(base, { recursive: true, force: true });
    }
  }
});

test('Sandbox gate rejects unknown/tampered embedded texture SHA-256', () => {
  const { base, dest } = makeTempBundle('r004');
  try {
    const gltfPath = join(dest, 'part.gltf');
    const doc = JSON.parse(readFileSync(gltfPath, 'utf8'));
    const origUri = doc.images[0].uri;
    const raw = Buffer.from(origUri.split(';base64,')[1], 'base64');
    // Flip a byte inside the JPEG payload so its SHA-256 no longer matches kit/materials/manifest.json
    raw[raw.length - 10] ^= 0xff;
    doc.images[0].uri = `data:image/jpeg;base64,${raw.toString('base64')}`;
    writeFileSync(gltfPath, JSON.stringify(doc));

    const v = checkPropBundle(dest);
    assert.equal(v.status, 'REJECTED');
    assert.ok(v.errors.some((e) => e.includes('NOT in kit/materials/manifest.json')));
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('Rebuild-and-compare accepts all 5 seed props with zero false rejects', () => {
  const script = join(ROOT, 'tools', 'desk-check', 'rebuild-compare.py');
  for (const id of SEED_SLOTS) {
    const out = execFileSync('python3', [script, join(ROOT, 'parts', id), '--json'], { encoding: 'utf8' });
    const res = JSON.parse(out);
    assert.equal(res.status, 'ACCEPTED', `${id} rebuild-compare failed: ${JSON.stringify(res.errors)}`);
    assert.equal(res.metrics.vertex_count_diff, 0);
    assert.equal(res.metrics.triangle_count_diff, 0);
    assert.ok(res.metrics.bbox_max_delta_m <= 0.0005);
    assert.ok(res.metrics.chamfer_m <= 0.001);
    assert.ok(res.metrics.hausdorff_m <= 0.0025);
    assert.equal(res.metrics.texture_hashes_match, true);
  }
});

test('Rebuild-and-compare catches tampered part.gltf geometry forgery', () => {
  const script = join(ROOT, 'tools', 'desk-check', 'rebuild-compare.py');
  const { base, dest } = makeTempBundle('r004');
  try {
    // Tamper with submitted part.gltf: shift one node by 2.5 cm in +Y (simulating a sneaky forged mesh)
    const gltfPath = join(dest, 'part.gltf');
    const doc = JSON.parse(readFileSync(gltfPath, 'utf8'));
    doc.nodes[0].translation = [0.0, 0.025, 0.0];
    writeFileSync(gltfPath, JSON.stringify(doc));

    let failed = false;
    let parsed = null;
    try {
      execFileSync('python3', [script, join(ROOT, 'parts', 'r004'), '--submitted', gltfPath, '--json'], {
        encoding: 'utf8',
        stdio: ['ignore', 'pipe', 'pipe'],
      });
    } catch (err) {
      failed = true;
      parsed = JSON.parse(err.stdout);
    }
    assert.equal(failed, true, 'Tampered part.gltf MUST be rejected by rebuild-compare.py');
    assert.equal(parsed.status, 'REJECTED');
    assert.ok(parsed.metrics.hausdorff_m >= 0.02, `Expected Hausdorff >= 2cm, got ${parsed.metrics.hausdorff_m}`);
    assert.ok(parsed.errors.some((e) => e.includes('Hausdorff') || e.includes('Bounding box')));
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
});

test('desk-check.yml snapshot() accepts a brand-new slot directory and rejects symlinks/top-level edits', () => {
  const wf = readFileSync(join(ROOT, '.github/workflows/desk-check.yml'), 'utf8');
  const m = wf.match(/python3 - <<'PY'\n([\s\S]*?)\n\s+PY/);
  assert.ok(m, 'Could not find embedded Python slot derivation script in desk-check.yml');
  const rawLines = m[1].split('\n');
  const indent = rawLines.find((l) => l.trim()).match(/^ */)[0].length;
  const pyScript = rawLines.map((l) => l.slice(indent)).join('\n');

  const tmp = mkdtempSync(join(tmpdir(), 'kit-rooftop-wf-snap-'));
  try {
    mkdirSync(join(tmp, 'base/parts/r001'), { recursive: true });
    writeFileSync(join(tmp, 'base/parts/r001/part.json'), '{}');
    cpSync(join(tmp, 'base/parts'), join(tmp, 'pr/parts'), { recursive: true });

    // Brand-new slot directory r021 must succeed
    mkdirSync(join(tmp, 'pr/parts/r021'), { recursive: true });
    writeFileSync(join(tmp, 'pr/parts/r021/build.py'), 'def build(): pass\n');
    writeFileSync(join(tmp, 'pr/parts/r021/part.gltf'), '{}');
    writeFileSync(join(tmp, 'pr/parts/r021/part.json'), '{}');
    const ok = spawnSync('python3', ['-c', pyScript], { cwd: tmp, encoding: 'utf8' });
    assert.equal(ok.status, 0, `Expected new slot r021 to pass, stderr=${ok.stderr}`);
    assert.equal(ok.stdout.trim(), 'r021');

    // Symlink slot directory must be rejected
    rmSync(join(tmp, 'pr/parts/r021'), { recursive: true, force: true });
    symlinkSync(join(tmp, 'base/parts/r001'), join(tmp, 'pr/parts/r021'));
    const badSym = spawnSync('python3', ['-c', pyScript], { cwd: tmp, encoding: 'utf8' });
    assert.notEqual(badSym.status, 0, 'Symlink slot directory must be rejected');

    // Top-level file edit under parts/ must be rejected
    rmSync(join(tmp, 'pr/parts/r021'), { force: true });
    writeFileSync(join(tmp, 'pr/parts/index.json'), '{}');
    const badTop = spawnSync('python3', ['-c', pyScript], { cwd: tmp, encoding: 'utf8' });
    assert.notEqual(badTop.status, 0, 'Top-level file under parts/ must be rejected');
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});
