import assert from 'node:assert/strict';
import { createHash, webcrypto } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const scripts = (await Promise.all(['uploader.js', 'upload.js', 'license.js'].map(name => readFile(path.join(root, name), 'utf8')))).join('\n');
const values = new Map();
const session = {
  async get(key) { return Object.fromEntries((Array.isArray(key) ? key : [key]).map(k => [k, values.get(k)])); },
  async set(record) { for (const [key, value] of Object.entries(record)) values.set(key, value); },
  async remove(key) { for (const k of Array.isArray(key) ? key : [key]) values.delete(k); }
};
const chrome = { storage: { session }, runtime: { getManifest: () => ({ version: '0.1.0' }) } };
const { Upload, License } = runInNewContext(scripts + '\n({Upload, License})',
  { chrome, crypto: webcrypto, TextEncoder, URL, Uint8Array, atob, fetch: () => { throw Error('unexpected network'); } });
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const reply = (status, body) => ({ status, ok: status >= 200 && status < 300, json: async () => body });
const target = { target_type: 'guild_channel', guild_id: '123', channel_id: '456' };
const messages = Array.from({ length: 501 }, (_, i) => ({ id: String(i + 1), datetime: new Date(1000000 + i * 1000).toISOString(),
  content: '합성 ' + i, author: { display_name: 'A', id: 'u' }, attachments: i === 0 ? [{ filename: 'proof.txt', url: 'https://cdn.discordapp.com/attachments/1/2/proof.txt?ex=old' }] : [] }));
const snapshot = { guild: { id: '123' }, channel: { id: '456' }, page_url: 'https://discord.com/channels/123/456',
  selector_version: '2026-12-16.2', messages };
await assert.rejects(() => Upload.client.run(snapshot, 'T1'), /준비 중/);
const received = { chunks: new Map(), attachments: new Map(), puts: [], locks: 0, creates: 0, completed: null, failSecond: true };
const api = async (url, options) => {
  const p = new URL(url).pathname, body = options.body || new Uint8Array();
  if (p.endsWith('/tickets') && options.method === 'GET') return reply(200, { tickets: [{ ticket_no: 'T1', target_type: null, locked_at: null }, { ticket_no: 'T2', target_type: null, locked_at: null }] });
  if (p.endsWith('/lock')) { received.locks++; return reply(200, {}); }
  if (p.endsWith('/tickets/T1/uploads')) { received.creates++; return reply(200, { upload_id: 'U1' }); }
  if (p.endsWith('/uploads/U1') && options.method === 'GET') return reply(200, {
    chunks: [...received.chunks].map(([seq, sha256]) => ({ seq, sha256 })),
    attachments: [...received.attachments].map(([attachment_id, sha256]) => ({ attachment_id, sha256 })) });
  if (p.includes('/chunks/')) {
    const seq = Number(p.split('/').at(-1)); received.puts.push(seq);
    if (seq === 1 && received.failSecond) { received.failSecond = false; return reply(503, {}); }
    assert.equal(options.headers['X-Content-SHA256'], sha(body));
    received.chunks.set(seq, sha(body)); return reply(200, { seq, sha256: sha(body) });
  }
  if (p.includes('/attachments/')) {
    const id = p.split('/').at(-1); assert.equal(options.headers['X-Content-SHA256'], sha(body));
    received.attachments.set(id, sha(body)); return reply(200, { attachment_id: id, sha256: sha(body) });
  }
  if (p.endsWith('/complete')) { received.completed = JSON.parse(body); return reply(202, { bundle_id: 'B1' }); }
  throw Error('Unexpected path ' + p);
};
await session.set({ bearer: 'fake', bearerExpiresAt: Date.now() + 3600000 });
const license = License.createClient({ enabled: true, fetcher: api, session });
assert.equal((await license.checkEntitlement(target)).ticketNo, 'T1');
assert.equal((await license.checkEntitlement(target)).ticketNo, 'T1');
assert.equal(received.locks, 1);
const client = Upload.createClient({ enabled: true, fetcher: api, session, getBearer: () => Promise.resolve('fake'),
  attachmentFetcher: async () => ({ ok: true, data: btoa('synthetic file') }) });
await assert.rejects(() => client.run(snapshot, 'T1'), /HTTP 503/);
assert.deepEqual([...received.chunks.keys()], [0]);
await client.run(snapshot, 'T1');
assert.equal(received.creates, 1);
assert.deepEqual(received.puts, [0, 1, 1]);
assert.equal(received.attachments.size, 1);
assert.deepEqual(Array.from(received.completed.chunk_hashes, x => x.seq), [0, 1]);
assert.equal(received.completed.attachment_hashes.length, 1);
assert.equal(received.completed.selector_version, '2026-12-16.2');

// A server hash mismatch must stop before /complete, including presigned PUT.
const bad = { chunks: new Map(), complete: false };
const badApi = async (url, options) => {
  const p = new URL(url).pathname;
  if (p.endsWith('/tickets/T1/uploads')) return reply(200, { upload_id: 'U2' });
  if (p.endsWith('/uploads/U2') && options.method === 'GET') return reply(200, { chunks: [...bad.chunks].map(([seq, sha256]) => ({ seq, sha256 })), attachments: [] });
  if (p.endsWith('/complete')) { bad.complete = true; return reply(202, {}); }
  if (p.includes('/chunks/')) return reply(422, {});
  throw Error('Unexpected path ' + p);
};
await assert.rejects(() => Upload.createClient({ enabled: true, fetcher: badApi, session: {
  get: async key => ({ [key]: undefined }), set: async () => {}, remove: async () => {} },
  getBearer: async () => 'fake', attachmentFetcher: async () => ({ ok: true, data: '' }) }).run({ ...snapshot, messages: messages.slice(0, 1) }, 'T1'), /해시 대조/);
assert.equal(bad.complete, false);

// Missing originals are disclosed; they are never silently counted as uploaded.
const skippedServer = { chunks: new Map(), complete: null };
const skippedApi = async (url, options) => {
  const p = new URL(url).pathname, body = options.body || new Uint8Array();
  if (p.endsWith('/tickets/T1/uploads')) return reply(200, { upload_id: 'U4' });
  if (p.endsWith('/uploads/U4') && options.method === 'GET') return reply(200, {
    chunks: [...skippedServer.chunks].map(([seq, sha256]) => ({ seq, sha256 })), attachments: [] });
  if (p.includes('/chunks/')) { skippedServer.chunks.set(0, sha(body)); return reply(200, { seq: 0, sha256: sha(body) }); }
  if (p.endsWith('/complete')) { skippedServer.complete = JSON.parse(body); return reply(202, { bundle_id: 'B4' }); }
  throw Error('Unexpected path ' + p);
};
const freshSession = { get: async key => ({ [key]: undefined }), set: async () => {}, remove: async () => {} };
await Upload.createClient({ enabled: true, fetcher: skippedApi, session: freshSession, getBearer: async () => 'fake',
  attachmentFetcher: async () => ({ ok: false, code: 'UNAVAILABLE', error: 'HTTP 404' }) }).run({ ...snapshot, messages: messages.slice(0, 1) }, 'T1');
assert.equal(skippedServer.complete.attachment_hashes.length, 0);
assert.match(skippedServer.complete.skipped_attachments[0].reason, /원본 접근 실패/);

const presignedApi = async (url, options) => {
  const p = new URL(url).pathname;
  if (p.endsWith('/tickets/T1/uploads')) return reply(200, { upload_id: 'U3' });
  if (p.endsWith('/uploads/U3') && options.method === 'GET') return reply(200, { chunks: [...bad.chunks].map(([seq, sha256]) => ({ seq, sha256 })), attachments: [] });
  if (p.endsWith('/complete')) { bad.complete = true; return reply(202, {}); }
  if (p.startsWith('/r2/')) { bad.chunks.set(0, 'wrong-hash'); return reply(200, {}); }
  throw Error('Unexpected path ' + p);
};
await assert.rejects(() => Upload.createClient({ enabled: true, mode: 'presigned', fetcher: presignedApi,
  getPresignedPut: async ({ kind, id, sha256 }) => ({ url: 'https://sociai.org/r2/' + kind + '/' + id, expected_sha256: sha256 }),
  session: { get: async key => ({ [key]: undefined }), set: async () => {}, remove: async () => {} },
  getBearer: async () => 'fake' }).run({ ...snapshot, messages: messages.slice(1, 2) }, 'T1'), /서버 수신 목록·해시/);
assert.equal(bad.complete, false);
console.log('protocol passed; partial resume, ticket reuse, 422, presigned server hash mismatch');
