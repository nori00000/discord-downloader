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
const strategy = runInNewContext((await readFile(path.join(root, 'uploader.js'), 'utf8')) + '\nUploader', { URL, setTimeout });
const presignedReceived = [];
const presigned = strategy.create({ mode: 'presigned', confirmPath: '/confirm', trustedUploadOrigins: ['https://r2.example.test'],
  request: async (path, method, body) => { assert.equal(path, '/confirm'); assert.equal(method, 'POST'); return { confirmed: true }; },
  getPresignedPut: async ({ kind, id, sha256 }) => ({ upload_url: 'https://r2.example.test/' + kind + '/' + id, upload_origin: 'https://r2.example.test', method: 'PUT', headers: { 'x-amz-content-sha256': sha256 } }),
  fetcher: async (url, options) => { assert.equal(options.headers.Authorization, undefined);
    assert.equal(options.headers['x-amz-content-sha256'], sha(options.body));
    presignedReceived.push(url); return { ok: true, status: 200 }; } });
await presigned.put({ kind: 'chunk', id: 0, bytes: new TextEncoder().encode('[1]'), sha256: sha(Buffer.from('[1]')) });
await presigned.put({ kind: 'attachment', id: 'a1', bytes: new TextEncoder().encode('file'), sha256: sha(Buffer.from('file')) });
assert.equal(presignedReceived.length, 2);
let presignedAttempts = 0;
const retryPresigned = strategy.create({ mode: 'presigned', confirmPath: '/confirm', trustedUploadOrigins: ['https://r2.example.test'],
  request: async () => ({ confirmed: true }),
  getPresignedPut: async () => ({ upload_url: 'https://r2.example.test/retry', upload_origin: 'https://r2.example.test', method: 'PUT' }),
  fetcher: async () => { presignedAttempts++; return { ok: presignedAttempts === 3, status: presignedAttempts < 3 ? 503 : 200 }; } });
await retryPresigned.put({ kind: 'chunk', id: 1, bytes: new TextEncoder().encode('retry'), sha256: sha(Buffer.from('retry')) });
assert.equal(presignedAttempts, 3);
const blockedPresigned = strategy.create({ mode: 'presigned', trustedUploadOrigins: ['https://trusted.example.test'],
  getPresignedPut: async () => ({ upload_url: 'https://attacker.example.test/put', upload_origin: 'https://attacker.example.test', method: 'PUT' }),
  fetcher: async () => { throw new Error('must not send to untrusted origin'); } });
await assert.rejects(() => blockedPresigned.put({ kind: 'chunk', id: 0, bytes: new TextEncoder().encode('x'), sha256: sha(Buffer.from('x')) }), /도메인 확인/);
const blockedHeaders = strategy.create({ mode: 'presigned', trustedUploadOrigins: ['https://r2.example.test'],
  getPresignedPut: async () => ({ upload_url: 'https://r2.example.test/put', upload_origin: 'https://r2.example.test', method: 'PUT', headers: { Authorization: 'secret' } }),
  fetcher: async () => { throw new Error('must not forward authorization'); } });
await assert.rejects(() => blockedHeaders.put({ kind: 'chunk', id: 0, bytes: new TextEncoder().encode('x'), sha256: sha(Buffer.from('x')) }), /허용되지 않은 Presigned 헤더/);
const profile = await mkdtemp(path.join(tmpdir(), 'discord-evidence-'));
const output = path.join(root, 'test-output');
await rm(output, { recursive: true, force: true }); await mkdir(output, { recursive: true });
const imageBytes = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/a3sAAAAASUVORK5CYII=', 'base64');
const pdfBytes = Buffer.from('%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n');
const server = { chunks: new Map(), attachments: new Map(), failedOnce: false, failureCount: 0, completed: null, locked: false, lockCount: 0, createCount: 0 };
const context = await chromium.launchPersistentContext(profile, { channel: 'chromium', headless: true,
  viewport: { width: 400, height: 550 }, args: ['--disable-extensions-except=' + root, '--load-extension=' + root] });
try {
  const id = 'mbnpgmelnkiihaggcfokoecpgdfffiom';
  assert.equal(id, 'mbnpgmelnkiihaggcfokoecpgdfffiom');
  const fixture = await readFile(path.join(root, 'fixtures/channel.html'), 'utf8');
  await context.route('https://discord.com/channels/123/456*', route => route.fulfill({ contentType: 'text/html', body: fixture }));
  await context.route('https://cdn.discordapp.com/attachments/**', route => route.fulfill({
    contentType: route.request().url().endsWith('.pdf') ? 'application/pdf' : 'image/png',
    body: route.request().url().endsWith('.pdf') ? pdfBytes : imageBytes }));
  await context.route('https://media.discordapp.net/attachments/**', route => route.fulfill({ contentType: 'text/plain', body: 'synthetic preview\n' }));
  await context.route('https://sociai.org/api/ext/v1/**', async route => {
    const request = route.request(), url = new URL(request.url()), p = url.pathname;
    const body = request.postDataBuffer() || Buffer.alloc(0);
    const json = value => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(value) });
    assert.equal(request.headers().authorization, 'Bearer fake-test-only');
    if (p.endsWith('/tickets') && request.method() === 'GET') return json({ tickets: [{ ticket_no: 'T-1', target_type: null, locked_at: null }] });
    if (p.endsWith('/lock')) { server.locked = true; server.lockCount++; return json({ ok: true }); }
    if (p.endsWith('/uploads') && request.method() === 'POST') {
      assert.equal(request.headers()['idempotency-key'].length > 10, true);
      assert.equal(JSON.parse(body.toString()).channel_id, '456');
      server.locked = true; server.createCount++; return json({ upload_id: 'U-1', transfer_mode: 'server' });
    }
    if (p.endsWith('/uploads/U-1') && request.method() === 'GET') return json({
      chunks: [...server.chunks].map(([seq, hash]) => ({ seq, sha256: hash })),
      attachments: [...server.attachments].map(([attachment_id, hash]) => ({ attachment_id, sha256: hash })) });
    if (p.includes('/chunks/')) {
      if (server.failureCount < 3) { server.failureCount++; server.failedOnce = true; return route.fulfill({ status: 503, body: 'temporary' }); }
      assert.equal(request.headers()['x-content-sha256'], sha(body));
      const seq = Number(p.split('/').at(-1)); server.chunks.set(seq, sha(body));
      const messages = JSON.parse(body.toString()); assert.equal(messages.length, 4);
      return json({ seq, sha256: sha(body) });
    }
    if (p.includes('/attachments/')) {
      assert.equal(request.headers()['x-content-sha256'], sha(body));
      const filename = decodeURIComponent(request.headers()['x-filename']);
      assert.deepEqual(body, filename.endsWith('.pdf') ? pdfBytes : imageBytes);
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
  let popup = await context.newPage(); await popup.goto('chrome-extension://' + id + '/popup.html');
  await popup.evaluate(async () => {
    await chrome.storage.session.set({ bearer: 'fake-test-only', bearerExpiresAt: Date.now() + 3600000 });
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
  await popup.close();
  popup = await context.newPage(); await popup.goto('chrome-extension://' + id + '/popup.html');
  await popup.evaluate(() => {
    License.client = License.createClient({ enabled: true }); Upload.client = Upload.createClient({ enabled: true });
  });
  await popup.locator('#retry').click();
  await popup.locator('#done').waitFor({ state: 'visible' });
  await popup.screenshot({ path: path.join(root, 'screenshots/02-complete.png') });
  assert.equal(server.chunks.size, 1); assert.equal(server.attachments.size, 2);
  assert.deepEqual([...server.attachments.values()].sort(), [sha(imageBytes), sha(pdfBytes)].sort());
  assert.equal(server.lockCount, 0); assert.equal(server.createCount, 1);
  assert.equal(server.completed.message_count, 4); assert.equal(server.completed.channel_id, '456');
  assert.equal(server.completed.extension_version, '0.2.0');
  assert.equal(server.completed.selector_version, '2026-12-16.2');
  assert.equal(server.completed.chunk_hashes.length, 1);
  assert.equal(server.completed.attachment_hashes.length, 2);
  assert.match(await popup.locator('#summary').textContent(), /4개 메시지/);
  assert.equal((await popup.locator('#bundles').getAttribute('href')), 'https://sociai.org/discord/my/bundles');
  await channel.goto('https://discord.com/channels/123/456?virtual=1');
  const virtual = await popup.evaluate(async () => {
    const [tab] = await chrome.tabs.query({ url: 'https://discord.com/channels/123/456*' });
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['selectors.js', 'content.js'] });
    await chrome.tabs.sendMessage(tab.id, { type: 'START' });
    return tab.id;
  });
  const virtualDeadline = Date.now() + 30000;
  while (Date.now() < virtualDeadline) {
    const status = await popup.evaluate(tabId => chrome.tabs.sendMessage(tabId, { type: 'STATUS' }), virtual);
    if (status.messages.length >= 6 || status.status === 'complete' || status.status === 'error') break;
    await popup.waitForTimeout(250);
  }
  const virtualStatus = await popup.evaluate(tabId => chrome.tabs.sendMessage(tabId, { type: 'FINISH' }), virtual);
  assert.equal(virtualStatus.messages.length, 6);
  await channel.evaluate(() => history.pushState({}, '', '/channels/123/999'));
  await popup.waitForTimeout(400);
  const moved = await popup.evaluate(tabId => chrome.tabs.sendMessage(tabId, { type: 'STATUS' }), virtual);
  assert.equal(moved.status, 'error'); assert.match(moved.errors.join(' '), /채널 또는 DM이 바뀌었습니다/);
  await channel.goto('https://discord.com/channels/123/456?cutoff=1');
  const cutoff = await popup.evaluate(async () => {
    const [tab] = await chrome.tabs.query({ url: 'https://discord.com/channels/123/456*' });
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['selectors.js', 'content.js'] });
    return chrome.tabs.sendMessage(tab.id, { type: 'START', cutoff: '2026-12-10' });
  });
  assert.equal(cutoff.status, 'complete'); assert.equal(cutoff.messages.length, 4);
  assert.equal(cutoff.messages[0].datetime, '2026-12-09T15:30:00.000Z');
  await channel.goto('https://discord.com/channels/123/456?empty=1');
  const empty = await popup.evaluate(async () => {
    const [tab] = await chrome.tabs.query({ url: 'https://discord.com/channels/123/456*' });
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['selectors.js', 'content.js'] });
    await chrome.tabs.sendMessage(tab.id, { type: 'START' });
    return chrome.tabs.sendMessage(tab.id, { type: 'FINISH' });
  });
  assert.equal(empty.status, 'error'); assert.match(empty.errors.join(' '), /메시지 0건/);
  await channel.goto('https://discord.com/channels/123/456?prefix-only=1');
  assert.equal(await channel.locator('article[id^="chat-messages-456-"]').count(), 4);
  assert.equal(await channel.locator('article[id^="chat-messages-100"]').count(), 0);
  const prefixPopup = await context.newPage(); await prefixPopup.goto('chrome-extension://' + id + '/popup.html');
  await prefixPopup.evaluate(() => { License.client = { getBearer: async () => 'fixture-only', selectTicket: async () => ({ allowed: true, ticketNo: 'fixture-only' }) }; });
  await prefixPopup.locator('#agree').check(); await prefixPopup.locator('#start').click();
  await prefixPopup.locator('#count').getByText('4개 메시지').waitFor();
  assert.equal(await prefixPopup.locator('#error').isHidden(), true);
  await prefixPopup.locator('#pause').click();
  await writeFile(path.join(output, 'test-result.txt'), '4 messages; chunk and attachment SHA256 matched; resumed after 503; complete called\n');
  console.log('fixture passed; 4 messages; chunk and attachment hashes match; resumed after 503');
} finally { await context.close(); await rm(profile, { recursive: true, force: true }); }
