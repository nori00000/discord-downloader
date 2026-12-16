import assert from 'node:assert/strict';
import { generateKeyPairSync, sign as edSign, webcrypto } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';

const { privateKey, publicKey } = generateKeyPairSync('ed25519');
const pem = publicKey.export({ type: 'spki', format: 'pem' });
const keyId = 'sociai-discord-2026-12-16';
const ticketNo = 'T-test';
const manifest = { files: [{ path: 'archive.zip', sha256: 'a'.repeat(64) }] };
const sha256sums = `${'a'.repeat(64)}  archive.zip\n`;
const collected_at = '2026-12-16T00:00:00Z';
const signedPayload = JSON.stringify({ ticket_no: ticketNo, collected_at, target: { type: 'dm', dm_id: '1' },
  manifest, sha256sums, signed_at: collected_at, key_id: keyId });
const original = { ticket_no: ticketNo, signed_at: collected_at, key_id: keyId, algorithm: 'Ed25519',
  signature: edSign(null, Buffer.from(signedPayload), privateKey).toString('base64'), signed_payload: signedPayload };
let signed = original, keys = { keys: [{ key_id: keyId, algorithm: 'Ed25519', public_key_pem: pem }] };
const calls = [];
const session = { get: async () => ({ bearer: 'fake-test-only', bearerExpiresAt: Date.now() + 3600000 }),
  set: async () => {}, remove: async () => {} };
const fetcher = async (url, options) => {
  calls.push(url);
  assert.equal(options.headers.Authorization, 'Bearer fake-test-only');
  if (url.endsWith('/tickets/T-test/sign')) {
    assert.equal(options.method, 'POST');
    assert.deepEqual(JSON.parse(options.body), { manifest, sha256sums, collected_at });
    return { status: 200, ok: true, json: async () => signed };
  }
  assert.equal(url, 'https://sociai.org/.well-known/sociai-signing-keys.json');
  return { status: 200, ok: true, json: async () => keys };
};
const script = await readFile(new URL('../license.js', import.meta.url), 'utf8');
const { License } = runInNewContext(script + '\n({ License })', {
  chrome: { storage: { session } }, crypto: webcrypto, URL, URLSearchParams, Uint8Array, atob,
  TextEncoder, Date, Number, fetch: fetcher
});
const client = License.createClient({ session, fetcher });
assert.equal((await client.sign(ticketNo, { manifest, sha256sums, collected_at })).signature, original.signature);
assert.deepEqual(calls, ['https://sociai.org/api/ext/v1/tickets/T-test/sign',
  'https://sociai.org/.well-known/sociai-signing-keys.json']);
signed = { ...original, signature: Buffer.alloc(64).toString('base64') };
await assert.rejects(() => client.sign(ticketNo, { manifest, sha256sums, collected_at }), /서명 검증/);
signed = { ...original, key_id: 'wrong-key' };
await assert.rejects(() => client.sign(ticketNo, { manifest, sha256sums, collected_at }), /서명 응답/);
signed = { ...original, signed_payload: signedPayload.replace('archive.zip', 'changed.zip') };
await assert.rejects(() => client.sign(ticketNo, { manifest, sha256sums, collected_at }), /서명 내용/);
signed = original;
keys = { keys: [{ key_id: 'wrong-key', algorithm: 'Ed25519', public_key_pem: pem }] };
await assert.rejects(() => client.sign(ticketNo, { manifest, sha256sums, collected_at }), /공개키/);
console.log('sign passed; Ed25519 verification, bearer headers, altered signature and payload rejection');
