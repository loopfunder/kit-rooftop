#!/usr/bin/env node
// Local contributor check for Rooftop Prop Kit 3-file bundles (parts/rNNN).
// Usage: node tools/desk-check/local.mjs parts/r001 [--rebuild] [--json]
import { spawnSync } from 'node:child_process';
import { existsSync, lstatSync, readFileSync, realpathSync } from 'node:fs';
import { basename, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { checkPropBundle } from './prop-part.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const SLOT_DIR_RE = /^parts\/(r\d{3})$/;

function resolveSlotDir(targetArg) {
  const abs = resolve(targetArg);
  if (!existsSync(abs)) {
    throw new Error(`slot directory not found: ${targetArg}`);
  }
  const st = lstatSync(abs);
  if (st.isSymbolicLink() || !st.isDirectory()) {
    throw new Error(`slot path must be a regular directory: ${targetArg}`);
  }
  const rootReal = realpathSync(ROOT);
  const absReal = realpathSync(abs);
  const relDir = relative(rootReal, absReal).split(sep).join('/');
  const match = SLOT_DIR_RE.exec(relDir);
  if (!match) {
    throw new Error(`not a bundle slot path this project accepts (expected parts/rNNN): ${relDir}`);
  }
  const project = JSON.parse(readFileSync(join(rootReal, 'desk/project.json'), 'utf8'));
  const slotRule = project.slots?.[0];
  if (slotRule?.pattern) {
    const re = new RegExp(slotRule.pattern);
    if (!re.test(`${relDir}/part.gltf`)) {
      throw new Error(`slot path ${relDir} does not match desk/project.json slot pattern`);
    }
  }
  return { root: rootReal, dir: absReal, relDir, itemId: match[1] };
}

function main() {
  try {
    const { positionals, values } = parseArgs({
      allowPositionals: true,
      options: {
        rebuild: { type: 'boolean', default: false },
        json: { type: 'boolean', default: false },
      },
    });
    if (positionals.length !== 1) {
      console.error('Usage: node tools/desk-check/local.mjs <parts/rNNN> [--rebuild] [--json]');
      return 2;
    }

    const info = resolveSlotDir(positionals[0]);
    const verdict = checkPropBundle(info.dir, { slot: info.itemId });

    if (values.json) {
      console.log(JSON.stringify({ slot: info.relDir, item_id: info.itemId, ...verdict }, null, 2));
      return verdict.status === 'ACCEPTED' ? 0 : 1;
    }

    console.log(`Slot: ${info.relDir} | Pull request title must be exactly: ${info.itemId}`);

    if (verdict.status !== 'ACCEPTED') {
      console.error(`REJECTED: ${verdict.errors[0] || 'Bundle rejected'}`);
      for (const err of verdict.errors.slice(1)) {
        console.error(`  - ${err}`);
      }
      return 1;
    }

    if (values.rebuild) {
      const cmp = spawnSync('python3', [join(info.root, 'tools/desk-check/rebuild-compare.py'), info.dir], {
        encoding: 'utf8',
      });
      if (cmp.status !== 0) {
        console.error(`REJECTED: ${(cmp.stdout || cmp.stderr || 'Rebuild comparison failed').trim()}`);
        return 1;
      }
      if (cmp.stdout.trim()) console.log(cmp.stdout.trim());
    }

    const m = verdict.metrics || {};
    const sizeKib = typeof m.total_bundle_bytes === 'number' ? (m.total_bundle_bytes / 1024).toFixed(1) : '?';
    console.log(
      `ACCEPTED: ${info.itemId} (${m.triangles ?? '?'} tris, ${m.materials ?? '?'} mats, ${m.verified_textures ?? '?'} tex, ${sizeKib} KiB)`
    );
    return 0;
  } catch (err) {
    console.error(`REJECTED: ${err?.message || String(err)}`);
    return 1;
  }
}

if (
  import.meta.main ||
  (process.argv[1] &&
    existsSync(process.argv[1]) &&
    realpathSync(resolve(process.argv[1])) === realpathSync(fileURLToPath(import.meta.url)))
) {
  process.exitCode = main();
}
