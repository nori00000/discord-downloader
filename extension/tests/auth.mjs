import assert from 'node:assert/strict';
import { createHash, webcrypto } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';

const manifest = JSON.parse(await readFile(new URL('../manifest.json', import.meta.url)));
const id = [...createHash('sha256').update(Buffer.from(manifest.key, 'base64')).digest().subarray(0, 16)]
  .map(n => 'abcdefghijklmnop'[n >> 4] + 'abcdefghijklmnop'[n & 15]).join('');
assert.equal(id, 'mbnpgmelnkiihaggcfokoecpgdfffiom');
assert.deepEqual(manifest.permissions.sort(), ['activeTab', 'identity', 'scripting', 'storage'].sort());
const redirect = `https://${id}.chromiumapp.org/connect`;
const values = new Map();
const session = {
  async get(keys) { return Object.fromEntries((Array.isArray(keys) ? keys : [keys]).map(k => [k, values.get(k)])); },
  async set(record) { for (const [key, value] of Object.entries(record)) values.set(key, value); },
  async remove(keys) { for (const key of Array.isArray(keys) ? keys : [keys]) values.delete(key); }
};
let responseUrl, started;
const identity = {
  getRedirectURL: path => { assert.equal(path, 'connect'); return redirect; },
  async launchWebAuthFlow(details) { started = details; return responseUrl(new URL(details.url)); }
};
const script = await readFile(new URL('../license.js', import.meta.url), 'utf8');
const { License } = runInNewContext(script + '\n({ License })', {
  chrome: { storage: { session }, identity }, crypto: webcrypto, URL, URLSearchParams, Uint8Array,
  fetch: () => { throw Error('unexpected network'); }, Date, Number, atob, TextEncoder
});
assert.equal(License.config.enabled, true);
assert.equal(License.config.signingKeysUrl, 'https://sociai.org/.well-known/sociai-signing-keys.json');
assert.equal(License.config.signingKeyId, 'sociai-discord-2026-12-16');
let currentTime = 1000, calls = 0;
const client = License.createClient({ enabled: true, identity, session, random: webcrypto, now: () => currentTime,
  fetcher: async (url, options) => {
    calls++;
    assert.equal(url, 'https://sociai.org/api/ext/v1/tickets');
    assert.equal(options.headers.Authorization, 'Bearer fake-test-only');
    return { status: 401 };
  } });
responseUrl = start => {
  assert.equal(start.origin, 'https://sociai.org');
  assert.equal(start.pathname, '/discord/ext/connect');
  assert.equal(start.searchParams.get('redirect_uri'), redirect);
  assert.match(start.searchParams.get('state'), /^[0-9a-f]{64}$/);
  return `${redirect}#access_token=fake-test-only&state=${start.searchParams.get('state')}`;
};
await client.connect();
assert.equal(started.interactive, true);
assert.equal(await client.getBearer(), 'fake-test-only');
assert.equal(values.get('bearerExpiresAt'), currentTime + 3600000);
await assert.rejects(() => client.checkEntitlement({ target_type: 'dm', dm_id: '1' }), /다시 연결/);
assert.equal(calls, 1);
assert.equal(values.has('bearer'), false);
await assert.rejects(() => client.getBearer(), /다시 연결/);
responseUrl = () => `${redirect}#access_token=evil&state=wrong`;
await assert.rejects(() => client.connect(), /응답을 확인/);
assert.equal(values.has('bearer'), false);
responseUrl = start => `https://evil.test/connect#access_token=evil&state=${start.searchParams.get('state')}`;
await assert.rejects(() => client.connect(), /응답을 확인/);
assert.equal(values.has('bearer'), false);
responseUrl = start => `${redirect}?access_token=evil&state=${start.searchParams.get('state')}`;
await assert.rejects(() => client.connect(), /응답을 확인/);
responseUrl = start => `${redirect}#token=evil&state=${start.searchParams.get('state')}`;
await assert.rejects(() => client.connect(), /토큰이 없습니다|응답을 확인/);
responseUrl = start => `${redirect}#access_token=fake-test-only&state=${start.searchParams.get('state')}`;
await client.connect();
assert.equal(await client.getBearer(), 'fake-test-only');
currentTime += 3600000;
await assert.rejects(() => client.getBearer(), /다시 연결/);
assert.equal(values.has('bearer'), false);
console.log('auth passed; fragment-only token, fixed ID, state mismatch, 401 reconnect, one-hour expiry');
