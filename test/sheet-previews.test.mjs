// The gallery shows small previews of the 4-view check sheets and loads them lazily; the full
// sheet (about 2.4 MB each) is fetched only when a visitor opens it.
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const SHEETS = readdirSync(join(ROOT, 'renders')).filter((f) => /^contact-r\d{3}\.png$/.test(f)).sort();
const PREVIEW_MAX_BYTES = 80 * 1024; // target is about 60 KB each
const PREVIEW_WIDTH = 640;

function jpegSize(buf) {
  assert.equal(buf[0], 0xff);
  assert.equal(buf[1], 0xd8, 'not a JPEG');
  let i = 2;
  while (i < buf.length) {
    if (buf[i] !== 0xff) { i += 1; continue; }
    const marker = buf[i + 1];
    if (marker >= 0xc0 && marker <= 0xc3) return { height: buf.readUInt16BE(i + 5), width: buf.readUInt16BE(i + 7) };
    i += 2 + buf.readUInt16BE(i + 2);
  }
  throw new Error('no SOF marker');
}

test('every check sheet has a small JPEG preview of about 60 KB', () => {
  assert.ok(SHEETS.length >= 20);
  for (const sheet of SHEETS) {
    const id = sheet.match(/r\d{3}/)[0];
    const file = join(ROOT, 'renders/previews', `contact-${id}.jpg`);
    const bytes = statSync(file).size;
    assert.ok(bytes <= PREVIEW_MAX_BYTES, `${file} is ${bytes} bytes`);
    assert.ok(bytes >= 20 * 1024, `${file} is suspiciously small (${bytes} bytes)`);
    const { width } = jpegSize(readFileSync(file));
    assert.equal(width, PREVIEW_WIDTH, `${file} width`);
  }
});

test('the page shows previews lazily and opens the full sheet only on request', () => {
  const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
  // No full-size sheet is ever an image source on load.
  assert.equal(/src="[^"]*contact-[^"]*\.png/.test(html), false, 'a full sheet is loaded as an img src');
  assert.equal(/src=\{?`?\.\/renders\/contact-/.test(html), false, 'a full sheet is loaded as an img src');
  assert.match(html, /\.\/renders\/previews\/contact-\$\{p\.id\}\.jpg/);
  assert.match(html, /loading = "lazy"|loading="lazy"/);
  assert.match(html, /data-full/);
  // The full sheet is opened through a link, so it also works without script.
  assert.match(html, /href = `\.\/renders\/contact-\$\{p\.id\}\.png`|href="\.\/renders\/contact-/);
});

test('the gallery builds its cards without innerHTML', () => {
  const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
  assert.equal(/\.innerHTML\b/.test(html), false);
});

test('page weight on first load stays small: hero and previews, no full sheets', () => {
  const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
  let total = statSync(join(ROOT, 'index.html')).size + statSync(join(ROOT, 'favicon.svg')).size;
  for (const m of html.matchAll(/<img[^>]*\ssrc="\.\/([^"]+)"/g)) total += statSync(join(ROOT, m[1])).size;
  for (const sheet of SHEETS) total += statSync(join(ROOT, 'renders/previews', sheet.replace('.png', '.jpg'))).size;
  assert.ok(total < 2.5 * 1024 * 1024, `first-load weight ${total} bytes`);
});
