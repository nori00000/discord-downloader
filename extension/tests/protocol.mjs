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
const chrome = { storage: { session, local: session }, runtime: { getManifest: () => ({ version: '0.2.0' }) } };
const { Upload, License } = runInNewContext(scripts + '\n({Upload, License})',
  { chrome, crypto: webcrypto, TextEncoder, URL, Uint8Array, atob, setTimeout, fetch: () => { throw Error('unexpected network'); } });
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const reply = (status, body) => ({ status, ok: status >= 200 && status < 300, json: async () => body });
const target = { target_type: 'guild_channel', guild_id: '123', channel_id: '456' };
const messages = Array.from({ length: 501 }, (_, i) => ({ id: String(i + 1), datetime: new Date(1000000 + i * 1000).toISOString(),
  content: '합성 ' + i, author: { display_name: 'A', id: 'u' }, attachments: i === 0 ? [{ filename: 'proof.txt', url: 'https://cdn.discordapp.com/attachments/1/2/proof.txt?ex=old' }] : [] }));
const snapshot = { guild: { id: '123' }, channel: { id: '456' }, page_url: 'https://discord.com/channels/123/456',
  selector_version: '2026-12-16.2', messages };
await assert.rejects(() => Upload.createClient({ enabled: false, session, uploadStore: session }).run(snapshot, 'T1'), /준비되지 않았습니다.*이용권을 잠그지 않았습니다/);
let unavailableCalls = 0;
const unavailableSession = { get: async key => ({ [key]: undefined }), set: async () => {}, remove: async () => {} };
const unavailableClient = Upload.createClient({ enabled: true, fetcher: async () => {
  unavailableCalls++; return reply(503, { error: 'uploads_unavailable', message: 'sociai 서버가 시험 운영 전 상태입니다.' });
}, session: unavailableSession, uploadStore: unavailableSession, getBearer: async () => 'fake', attachmentFetcher: async () => ({ ok: true, data: '' }) });
let unavailableError;
try { await unavailableClient.run({ ...snapshot, messages: messages.slice(1, 2) }, 'T1'); } catch (error) { unavailableError = error; }
assert.equal(unavailableCalls, 1);
assert.equal(unavailableError.message, 'sociai 서버가 시험 운영 전 상태입니다.');
assert.equal(unavailableError.retryable, false);
let capRequests = 0;
const oversized = Upload.createClient({ enabled: true, maxTotalBytes: 10, fetcher: async () => { capRequests++; throw Error('must not contact server'); },
  session, getBearer: async () => 'fake', attachmentFetcher: async () => ({ ok: true, data: btoa('synthetic file') }) });
await assert.rejects(() => oversized.prepare({ ...snapshot, messages: messages.slice(0, 1) }), /500MB를 넘습니다.*이용권은 잠그지 않았습니다/);
assert.equal(capRequests, 0);
const received = { chunks: new Map(), attachments: new Map(), puts: [], locks: 0, creates: 0, completed: null, failSecond: 0 };
const api = async (url, options) => {
  const p = new URL(url).pathname, body = options.body || new Uint8Array();
  if (p.endsWith('/tickets') && options.method === 'GET') return reply(200, { tickets: [{ ticket_no: 'T1', target_type: null, locked_at: null }, { ticket_no: 'T2', target_type: null, locked_at: null }] });
  if (p.endsWith('/lock')) { received.locks++; return reply(200, {}); }
  if (p.endsWith('/tickets/T1/uploads')) { received.creates++; assert.ok(options.headers['Idempotency-Key']); return reply(201, { upload_id: 'U1', transfer_mode: 'server' }); }
  if (p.endsWith('/uploads/U1') && options.method === 'GET') return reply(200, {
    chunks: [...received.chunks].map(([seq, sha256]) => ({ seq, sha256 })),
    attachments: [...received.attachments].map(([attachment_id, sha256]) => ({ attachment_id, sha256 })) });
  if (p.includes('/chunks/')) {
    const seq = Number(p.split('/').at(-1)); received.puts.push(seq);
    if (seq === 1 && received.failSecond < 3) { received.failSecond++; return reply(503, {}); }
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
assert.equal((await license.selectTicket(target)).ticketNo, 'T1');
assert.equal((await license.selectTicket(target)).ticketNo, 'T1');
assert.equal(received.locks, 0);
const client = Upload.createClient({ enabled: true, fetcher: api, session, getBearer: () => Promise.resolve('fake'),
  uploadStore: session,
  attachmentFetcher: async () => ({ ok: true, data: btoa('synthetic file') }) });
await assert.rejects(() => client.run(snapshot, 'T1'), /HTTP 503/);
assert.deepEqual([...received.chunks.keys()], [0]);
const restartedSession = { get: async () => ({ bearer: 'fake', bearerExpiresAt: Date.now() + 3600000 }),
  set: async () => {}, remove: async () => {} };
let progressSent = 0, progressTotal = 0;
await Upload.createClient({ enabled: true, fetcher: api, session: restartedSession, uploadStore: session,
  getBearer: () => Promise.resolve('fake'), attachmentFetcher: async () => ({ ok: true, data: btoa('synthetic file') }) })
  .run(snapshot, 'T1', null, (sent, total) => { progressSent = sent; progressTotal = total; });
assert.ok(progressSent > 0); assert.equal(progressSent, progressTotal);
assert.equal(received.creates, 1);
assert.deepEqual(received.puts, [0, 1, 1, 1, 1]);
assert.equal(received.attachments.size, 1);
assert.deepEqual(Array.from(received.completed.chunk_hashes, x => x.seq), [0, 1]);
assert.equal(received.completed.attachment_hashes.length, 1);
assert.equal(received.completed.selector_version, '2026-12-16.2');

const createSession = { values: new Map(), async get(key) { return { [key]: this.values.get(key) }; },
  async set(entries) { for (const [key, value] of Object.entries(entries)) this.values.set(key, value); },
  async remove(key) { this.values.delete(key); } };
const createKeys = [], sessionsByKey = new Map(), createdChunks = new Map(); let createRequests = 0;
const flakyCreateApi = async (url, options) => {
  const p = new URL(url).pathname, body = options.body || new Uint8Array();
  if (p.endsWith('/tickets/T1/uploads')) {
    createRequests++; const key = options.headers['Idempotency-Key']; createKeys.push(key);
    if (!sessionsByKey.has(key)) { if (createRequests === 1) throw new TypeError('network interrupted'); sessionsByKey.set(key, 'U' + sessionsByKey.size + 5); }
    return reply(201, { upload_id: sessionsByKey.get(key), transfer_mode: 'server' });
  }
  const uploadId = p.match(/\/uploads\/(U\d+)\b/)?.[1];
  if (uploadId && options.method === 'GET') return reply(200, {
    chunks: [...(createdChunks.get(uploadId) || new Map())].map(([seq, sha256]) => ({ seq, sha256 })), attachments: [] });
  if (p.includes('/chunks/')) {
    const seq = Number(p.split('/').at(-1)), current = createdChunks.get(uploadId) || new Map();
    current.set(seq, sha(body)); createdChunks.set(uploadId, current); return reply(200, { seq, sha256: sha(body) });
  }
  if (p.endsWith('/complete')) return reply(202, { bundle_id: 'B5' });
  throw Error('Unexpected path ' + p);
};
const createClient = Upload.createClient({ enabled: true, fetcher: flakyCreateApi, session: createSession,
  uploadStore: createSession, getBearer: async () => 'fake', attachmentFetcher: async () => ({ ok: true, data: '' }) });
await assert.rejects(() => createClient.run({ ...snapshot, messages: messages.slice(1, 2) }, 'T1'), /network interrupted/);
await createClient.run({ ...snapshot, messages: messages.slice(1, 2) }, 'T1');
assert.equal(createRequests, 2);
assert.equal(createKeys[0], createKeys[1]);
assert.equal(sessionsByKey.size, 1);
await createClient.run({ ...snapshot, messages: messages.slice(2, 3) }, 'T1');
assert.equal(createRequests, 3);
assert.notEqual(createKeys[1], createKeys[2]);
assert.equal(sessionsByKey.size, 2);

// A server hash mismatch must stop before /complete, including presigned PUT.
const bad = { chunks: new Map(), complete: false };
const badApi = async (url, options) => {
  const p = new URL(url).pathname;
  if (p.endsWith('/tickets/T1/uploads')) return reply(201, { upload_id: 'U2', transfer_mode: 'server' });
  if (p.endsWith('/uploads/U2') && options.method === 'GET') return reply(200, { chunks: [...bad.chunks].map(([seq, sha256]) => ({ seq, sha256 })), attachments: [] });
  if (p.endsWith('/complete')) { bad.complete = true; return reply(202, {}); }
  if (p.includes('/chunks/')) return reply(422, {});
  throw Error('Unexpected path ' + p);
};
const badSession = {
  get: async key => ({ [key]: undefined }), set: async () => {}, remove: async () => {} };
await assert.rejects(() => Upload.createClient({ enabled: true, fetcher: badApi, session: badSession, uploadStore: badSession,
  getBearer: async () => 'fake', attachmentFetcher: async () => ({ ok: true, data: '' }) }).run({ ...snapshot, messages: messages.slice(0, 1) }, 'T1'), /해시 대조/);
assert.equal(bad.complete, false);

const storageLimitMessage = '이용권 보관 용량을 초과했습니다. 미리 알려 드립니다. 관리자에게 추가 이용권을 문의해 주세요.';
const limitedSession = { get: async key => ({ [key]: undefined }), set: async () => {}, remove: async () => {} };
const limited = Upload.createClient({ enabled: true, fetcher: async () => reply(413, { error: 'storage_limit_exceeded', message: storageLimitMessage }),
  session: limitedSession, uploadStore: limitedSession, getBearer: async () => 'fake',
  attachmentFetcher: async () => ({ ok: true, data: btoa('file') }) });
let limitError;
try { await limited.run({ ...snapshot, messages: messages.slice(1, 2) }, 'T1'); } catch (error) { limitError = error; }
assert.equal(limitError.message, storageLimitMessage);
assert.equal(limitError.retryable, false);

// Missing originals are disclosed; they are never silently counted as uploaded.
const skippedServer = { chunks: new Map(), complete: null };
const skippedApi = async (url, options) => {
  const p = new URL(url).pathname, body = options.body || new Uint8Array();
  if (p.endsWith('/tickets/T1/uploads')) return reply(201, { upload_id: 'U4', transfer_mode: 'server' });
  if (p.endsWith('/uploads/U4') && options.method === 'GET') return reply(200, {
    chunks: [...skippedServer.chunks].map(([seq, sha256]) => ({ seq, sha256 })), attachments: [] });
  if (p.includes('/chunks/')) { skippedServer.chunks.set(0, sha(body)); return reply(200, { seq: 0, sha256: sha(body) }); }
  if (p.endsWith('/complete')) { skippedServer.complete = JSON.parse(body); return reply(202, { bundle_id: 'B4' }); }
  throw Error('Unexpected path ' + p);
};
const freshSession = { get: async key => ({ [key]: undefined }), set: async () => {}, remove: async () => {} };
await Upload.createClient({ enabled: true, fetcher: skippedApi, session: freshSession, uploadStore: freshSession, getBearer: async () => 'fake',
  attachmentFetcher: async () => ({ ok: false, code: 'UNAVAILABLE', error: 'HTTP 404' }) }).run({ ...snapshot, messages: messages.slice(0, 1) }, 'T1');
assert.equal(skippedServer.complete.attachment_hashes.length, 0);
assert.match(skippedServer.complete.skipped_attachments[0].reason, /원본 접근 실패/);

const presignedApi = async (url, options) => {
  const p = new URL(url).pathname;
  if (p.endsWith('/tickets/T1/uploads')) return reply(201, { upload_id: 'U3', transfer_mode: 'presigned' });
  if (p.endsWith('/uploads/U3') && options.method === 'GET') return reply(200, { chunks: [...bad.chunks].map(([seq, sha256]) => ({ seq, sha256 })), attachments: [] });
  if (p.endsWith('/uploads/U3/objects/confirm')) { bad.chunks.set(0, 'wrong-hash'); return reply(200, {}); }
  if (p.endsWith('/complete')) { bad.complete = true; return reply(202, {}); }
  if (p.startsWith('/r2/')) { bad.chunks.set(0, 'wrong-hash'); return reply(200, {}); }
  throw Error('Unexpected path ' + p);
};
await assert.rejects(() => Upload.createClient({ enabled: true, mode: 'presigned', fetcher: presignedApi,
  getPresignedPut: async ({ kind, id }) => ({ upload_url: 'https://sociai.org/r2/' + kind + '/' + id, upload_origin: 'https://sociai.org', method: 'PUT' }),
  trustedUploadOrigins: ['https://sociai.org'],
  session: badSession, uploadStore: badSession,
  getBearer: async () => 'fake' }).run({ ...snapshot, messages: messages.slice(1, 2) }, 'T1'), /서버 수신 목록·해시/);
assert.equal(bad.complete, false);
console.log('protocol passed; partial resume, ticket reuse, 422, presigned server hash mismatch');
