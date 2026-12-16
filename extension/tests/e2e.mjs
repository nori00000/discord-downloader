import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile, mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
import { runInNewContext } from 'node:vm';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const strategy = runInNewContext((await readFile(path.join(root, 'uploader.js'), 'utf8')) + '\nUploader');
const presignedReceived = [];
const presigned = strategy.create({ mode: 'presigned',
  getPresignedPut: async ({ kind, id, sha256 }) => ({ url: 'https://r2.example.test/' + kind + '/' + id, expected_sha256: sha256 }),
  fetcher: async (url, options) => { assert.equal(options.headers.Authorization, undefined);
    assert.equal(options.headers['X-Content-SHA256'], sha(options.body));
    presignedReceived.push(url); return { ok: true, status: 200 }; } });
await presigned.put({ kind: 'chunk', id: 0, bytes: new TextEncoder().encode('[1]'), sha256: sha(Buffer.from('[1]')) });
await presigned.put({ kind: 'attachment', id: 'a1', bytes: new TextEncoder().encode('file'), sha256: sha(Buffer.from('file')) });
assert.equal(presignedReceived.length, 2);
const profile = await mkdtemp(path.join(tmpdir(), 'discord-evidence-'));
const output = path.join(root, 'test-output');
await rm(output, { recursive: true, force: true }); await mkdir(output, { recursive: true });
const server = { chunks: new Map(), attachments: new Map(), failedOnce: false, completed: null, locked: false };
const context = await chromium.launchPersistentContext(profile, { channel: 'chromium', headless: true,
  viewport: { width: 400, height: 550 }, args: ['--disable-extensions-except=' + root, '--load-extension=' + root] });
try {
  let worker = context.serviceWorkers()[0]; if (!worker) worker = await context.waitForEvent('serviceworker');
  const id = worker.url().split('/')[2];
  const fixture = await readFile(path.join(root, 'fixtures/channel.html'), 'utf8');
  await context.route('https://discord.com/channels/123/456', route => route.fulfill({ contentType: 'text/html', body: fixture }));
  await context.route('https://cdn.discordapp.com/attachments/**', route => route.fulfill({ contentType: 'text/plain', body: 'synthetic attachment\n' }));
  await context.route('https://sociai.org/api/ext/v1/**', async route => {
    const request = route.request(), url = new URL(request.url()), p = url.pathname;
    const body = request.postDataBuffer() || Buffer.alloc(0);
    const json = value => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(value) });
    assert.equal(request.headers().authorization, 'Bearer fake-test-only');
    if (p.endsWith('/tickets') && request.method() === 'GET') return json({ tickets: [{ ticket_no: 'T-1', remaining: 1, locked: false }] });
    if (p.endsWith('/lock')) { server.locked = true; return json({ ok: true }); }
    if (p.endsWith('/uploads') && request.method() === 'POST') { assert.ok(server.locked); return json({ upload_id: 'U-1' }); }
    if (p.endsWith('/uploads/U-1') && request.method() === 'GET') return json({
      chunks: [...server.chunks].map(([seq, hash]) => ({ seq, sha256: hash })),
      attachments: [...server.attachments].map(([attachment_id, hash]) => ({ attachment_id, sha256: hash })) });
    if (p.includes('/chunks/')) {
      if (!server.failedOnce) { server.failedOnce = true; return route.fulfill({ status: 503, body: 'temporary' }); }
      assert.equal(request.headers()['x-content-sha256'], sha(body));
      const seq = Number(p.split('/').at(-1)); server.chunks.set(seq, sha(body));
      const messages = JSON.parse(body.toString()); assert.equal(messages.length, 4);
      return json({ seq, sha256: sha(body) });
    }
    if (p.includes('/attachments/')) {
      assert.equal(request.headers()['x-content-sha256'], sha(body));
      assert.equal(body.toString(), 'synthetic attachment\n');
      const attachment_id = p.split('/').at(-1); server.attachments.set(attachment_id, sha(body));
      return json({ attachment_id, sha256: sha(body) });
    }
    if (p.endsWith('/complete')) {
      server.completed = JSON.parse(body.toString());
      return route.fulfill({ status: 202, contentType: 'application/json', body: JSON.stringify({ bundle_id: 'B-1', status: 'building' }) });
    }
    throw new Error('Unexpected fake-server path ' + p);
  });
  const channel = await context.newPage(); await channel.goto('https://discord.com/channels/123/456');
  const popup = await context.newPage(); await popup.goto('chrome-extension://' + id + '/popup.html');
  await popup.evaluate(async () => {
    await chrome.storage.session.set({ bearer: 'fake-test-only' });
    License.client = License.createClient({ enabled: true }); Upload.client = Upload.createClient({ enabled: true });
  });
  await popup.screenshot({ path: path.join(root, 'screenshots/01-consent.png') });
  assert.equal(await popup.locator('#start').isDisabled(), true);
  await popup.locator('#agree').check(); await popup.locator('#start').click();
  await popup.locator('#count').getByText('4개 메시지').waitFor();
  await popup.locator('#pause').click(); await popup.locator('#resume').click();
  await popup.locator('#finish').click();
  await popup.locator('#retry').waitFor({ state: 'visible' });
  assert.ok(server.failedOnce); assert.equal(server.chunks.size, 0);
  await popup.locator('#retry').click();
  await popup.locator('#done').waitFor({ state: 'visible' });
  await popup.screenshot({ path: path.join(root, 'screenshots/02-complete.png') });
  assert.equal(server.chunks.size, 1); assert.equal(server.attachments.size, 1);
  assert.equal(server.completed.message_count, 4); assert.equal(server.completed.channel_id, '456');
  assert.equal(server.completed.extension_version, '0.1.0');
  assert.match(await popup.locator('#summary').textContent(), /4개 메시지/);
  assert.equal((await popup.locator('#bundles').getAttribute('href')), 'https://sociai.org/discord/my/bundles');
  await writeFile(path.join(output, 'test-result.txt'), '4 messages; chunk and attachment SHA256 matched; resumed after 503; complete called\n');
  console.log('fixture passed; 4 messages; chunk and attachment hashes match; resumed after 503');
} finally { await context.close(); await rm(profile, { recursive: true, force: true }); }
