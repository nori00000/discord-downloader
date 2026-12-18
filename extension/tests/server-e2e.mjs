import assert from 'node:assert/strict';
import { createHash, randomBytes, verify } from 'node:crypto';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { mkdtemp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const execFileAsync = promisify(execFile);
const source = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const base = new URL(process.env.SOCIAI_BASE_URL || 'http://127.0.0.1:3000');
assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname), 'SOCIAI_BASE_URL must be loopback');
assert.equal(base.protocol, 'http:', 'local test server must use HTTP on loopback');
assert.ok(process.env.DISCORD_E2E_SIGNING_PUBLIC_KEY_PATH, 'set DISCORD_E2E_SIGNING_PUBLIC_KEY_PATH to the local test public key');

const adminEmail = process.env.SOCIAI_E2E_ADMIN_EMAIL || 'admin@sociai.ai';
const railsRoot = process.env.SOCIAI_RAILS_ROOT;
const databaseUrl = process.env.SOCIAI_DATABASE_URL;
assert.ok(railsRoot, 'set SOCIAI_RAILS_ROOT to the local sociai checkout');
assert.ok(databaseUrl, 'set SOCIAI_DATABASE_URL to the isolated test database');
const testKey = randomBytes(6).toString('hex');
const userEmail = `discord-e2e-${testKey}@local.test`;
const username = `discord_e2e_${testKey}`;
const password = `E2e-${randomBytes(12).toString('base64url')}`;
const runDir = await mkdtemp(path.join(tmpdir(), 'discord-preservation-server-e2e-'));
const extensionDir = path.join(runDir, 'extension');
const profileDir = path.join(runDir, 'chrome-profile');
const outputDir = path.resolve(process.env.DISCORD_E2E_OUTPUT_DIR || path.join(tmpdir(), `discord-preservation-server-e2e-output-${testKey}`));
const imageBytes = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/a3sAAAAASUVORK5CYII=', 'base64');
const pdfBytes = Buffer.from('%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n');
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
let extensionContext;

try {
  await mkdir(outputDir, { recursive: true });
  await mkdir(extensionDir, { recursive: true });
  const sourceManifest = JSON.parse(await readFile(path.join(source, 'manifest.json'), 'utf8'));
  assert.ok(!Object.hasOwn(sourceManifest, 'background'), 'production extension must not contain the E2E-only service worker');
  for (const name of ['manifest.json', 'content.js', 'selectors.js', 'license.js', 'upload.js', 'uploader.js', 'popup.css', 'popup.html', 'popup.js']) {
    await writeFile(path.join(extensionDir, name), await readFile(path.join(source, name)));
  }
  await writeFile(path.join(extensionDir, 'manifest.json'), JSON.stringify({
    ...JSON.parse(await readFile(path.join(extensionDir, 'manifest.json'), 'utf8')),
    background: { service_worker: 'e2e-storage-worker.js' },
    host_permissions: [...new Set([
      ...JSON.parse(await readFile(path.join(extensionDir, 'manifest.json'), 'utf8')).host_permissions,
      `${base.origin}/*`
    ])]
  }, null, 2));
  await writeFile(path.join(extensionDir, 'e2e-storage-worker.js'), '// Test-only worker to expose chrome.storage.session through Playwright.\n');
  const popupPath = path.join(extensionDir, 'popup.html');
  const popupHtml = await readFile(popupPath, 'utf8');
  await writeFile(popupPath, popupHtml.replace('https://sociai.org/discord/my/bundles', `${base.origin}/discord/my/bundles`));

  extensionContext = await chromium.launchPersistentContext(profileDir, {
    channel: process.env.DISCORD_E2E_CHANNEL || 'chromium', headless: process.env.DISCORD_E2E_HEADLESS !== '0',
    acceptDownloads: true,
    viewport: { width: 420, height: 760 },
    args: [`--disable-extensions-except=${extensionDir}`, `--load-extension=${extensionDir}`]
  });
  const fixture = await readFile(path.join(source, 'fixtures/channel.html'), 'utf8');
  await extensionContext.route('https://discord.com/channels/123/456*', route => route.fulfill({ contentType: 'text/html', body: fixture }));
  await extensionContext.route('https://cdn.discordapp.com/attachments/**', route => route.fulfill({
    contentType: route.request().url().endsWith('.pdf') ? 'application/pdf' : 'image/png',
    body: route.request().url().endsWith('.pdf') ? pdfBytes : imageBytes
  }));
  const signupPage = await extensionContext.newPage();
  await signupPage.goto(new URL('/users/sign_up', base).href);
  await signupPage.locator('#user_username').fill(username);
  await signupPage.locator('#user_display_name').fill(`Discord E2E ${testKey}`);
  await signupPage.locator('#user_email').fill(userEmail);
  await signupPage.locator('#user_phone').fill('010-0000-0099');
  await signupPage.locator('#user_password').fill(password);
  await signupPage.locator('#user_password_confirmation').fill(password);
  const signupForm = signupPage.locator('form').filter({ has: signupPage.locator('#user_username') });
  await signupForm.locator('input[name="commit"]').click();
  await assert.doesNotReject(() => signupPage.waitForURL(url => !url.pathname.endsWith('/users/sign_up'), { timeout: 10000 }));

  const issueTicket = `user = User.find_by!(email: ${JSON.stringify(userEmail)}); admin = User.find_by!(email: ${JSON.stringify(adminEmail)}); raise 'fixture operator is not admin' unless admin.role == 'admin'; DiscordServiceTicket.issue!(user: user, service: 'evidence', plan: 'basic', actor: admin.email)`;
  await execFileAsync('bin/rails', ['runner', issueTicket], {
    cwd: railsRoot,
    env: { ...process.env, RAILS_ENV: 'test', DATABASE_URL: databaseUrl,
      DISCORD_PRESERVATION_UPLOADS_ENABLED: 'true', DISCORD_STORAGE_BACKEND: 'local' },
    timeout: 30000
  });

  const channelPage = await extensionContext.newPage();
  await channelPage.goto('https://discord.com/channels/123/456');
  const manifest = JSON.parse(await readFile(path.join(extensionDir, 'manifest.json'), 'utf8'));
  const extensionId = 'mbnpgmelnkiihaggcfokoecpgdfffiom';
  assert.equal(manifest.key.startsWith('MIIB'), true);
  assert.equal(manifest.background.service_worker, 'e2e-storage-worker.js');
  const redirectUri = `https://${extensionId}.chromiumapp.org/connect`;
  const state = randomBytes(32).toString('hex');
  const authorizeUrl = new URL('/discord/ext/connect', base);
  authorizeUrl.searchParams.set('state', state);
  authorizeUrl.searchParams.set('redirect_uri', redirectUri);
  const authorizePage = await extensionContext.newPage();
  let capturedBearer = null;
  await authorizePage.route('**/discord/ext/connect*', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    const serverResponse = await route.fetch({ maxRedirects: 0 });
    assert.equal(serverResponse.status(), 302, 'sociai authorization must return a redirect');
    const location = serverResponse.headers().location;
    assert.ok(location, 'sociai authorization redirect must include Location');
    const callback = new URL(location);
    assert.ok(callback.origin === new URL(redirectUri).origin && callback.pathname === '/connect' && callback.search === '',
      'authorization callback must target the extension redirect URI');
    const fragment = new URLSearchParams(callback.hash.slice(1));
    assert.ok(fragment.get('state') === state, 'authorization state must match');
    const bearers = fragment.getAll('access_token');
    assert.ok(bearers.length === 1 && bearers[0], 'authorization callback must contain one bearer');
    capturedBearer = bearers[0];
    await route.fulfill({ status: 200, contentType: 'text/plain', body: 'E2E captured the authorization redirect.' });
  });
  await authorizePage.goto(authorizeUrl.href);
  await authorizePage.getByRole('button', { name: '연결 승인' }).click();
  await authorizePage.getByText('E2E captured the authorization redirect.').waitFor({ timeout: 15000 });
  assert.ok(capturedBearer, 'server authorization must provide a bearer');

  let [worker] = extensionContext.serviceWorkers();
  if (!worker) worker = await extensionContext.waitForEvent('serviceworker', { timeout: 15000 });
  await worker.evaluate(async bearer => {
    await chrome.storage.session.set({ bearer, bearerExpiresAt: Date.now() + 60 * 60 * 1000 });
    const stored = await chrome.storage.session.get(['bearer', 'bearerExpiresAt']);
    if (stored.bearer !== bearer || !Number.isFinite(stored.bearerExpiresAt)) throw new Error('session token storage failed');
  }, capturedBearer);
  capturedBearer = null;

  const popup = await extensionContext.newPage();
  await popup.goto(`chrome-extension://${extensionId}/popup.html`);
  const identity = await popup.evaluate(() => ({ id: chrome.runtime.id, redirect: chrome.identity.getRedirectURL('connect') }));
  assert.ok(identity.id === extensionId && identity.redirect === redirectUri, 'extension ID and callback URI must match');
  await popup.evaluate(baseUrl => {
    License.client = License.createClient({ enabled: true, baseUrl });
    Upload.client = Upload.createClient({ enabled: true, baseUrl });
  }, base.origin);
  await popup.getByText('sociai 계정 연결됨').waitFor({ timeout: 15000 });
  await popup.locator('#agree').check();
  await popup.locator('#start').click();
  await popup.locator('#count').getByText('4개 메시지').waitFor({ timeout: 15000 });
  await popup.locator('#finish').click();
  await popup.locator('#done').waitFor({ state: 'visible', timeout: 60000 });
  assert.match(await popup.locator('#summary').textContent(), /4개 메시지/);
  assert.equal(await popup.locator('#skipped').textContent(), '');

  const archivePage = await extensionContext.newPage();
  const archiveUrl = new URL('/discord/my/bundles', base).href;
  let archiveText = '';
  const readyDeadline = Date.now() + 60000;
  while (Date.now() < readyDeadline) {
    await archivePage.goto(archiveUrl);
    archiveText = await archivePage.locator('body').innerText();
    if (archiveText.includes('상태: ready')) break;
    await archivePage.waitForTimeout(500);
  }
  const bundleStatus = archiveText.match(/상태: (building|ready|failed)/)?.[1];
  assert.ok(bundleStatus === 'ready', `bundle did not become ready; observed status=${bundleStatus || 'missing'}`);
  const expectedZipSha = archiveText.match(/ZIP SHA-256:\s*([0-9a-f]{64})/)?.[1];
  assert.ok(expectedZipSha, 'archive page must show the ZIP SHA-256');
  const downloadPromise = archivePage.waitForEvent('download', { timeout: 15000 }).catch(() => null);
  const downloadResponsePromise = archivePage.waitForResponse(response => response.request().method() === 'POST' &&
    new URL(response.url()).pathname.endsWith('/download'), { timeout: 15000 });
  await archivePage.getByRole('button', { name: 'ZIP 내려받기' }).click();
  const downloadResponse = await downloadResponsePromise;
  const download = await downloadPromise;
  assert.ok(download, `archive download event missing; response=${downloadResponse.status()}; disposition=${downloadResponse.headers()['content-disposition'] || 'missing'}`);
  const zipPath = path.join(outputDir, 'sociai-discord-evidence.zip');
  await download.saveAs(zipPath);
  assert.equal(sha(await readFile(zipPath)), expectedZipSha, 'downloaded ZIP hash must match the archive page');
  const extracted = path.join(outputDir, 'extracted');
  await mkdir(extracted, { recursive: true });
  await execFileAsync('unzip', ['-q', '-o', zipPath, '-d', extracted]);
  const archiveEntries = await readdir(extracted, { withFileTypes: true });
  assert.ok(archiveEntries.length === 1 && archiveEntries[0].isDirectory() && !['.', '..'].includes(archiveEntries[0].name),
    'ZIP must contain one top-level archive directory');
  const archiveRoot = path.join(extracted, archiveEntries[0].name);

  for (const name of ['01_channel.html', '02_channel.pdf', '03_channel.json', 'MANIFEST.json', 'MANIFEST.txt', 'README_VERIFY.txt', 'SHA256SUMS.txt', 'SIGNATURE.json']) {
    await readFile(path.join(archiveRoot, name));
  }

  const sumsPath = path.join(archiveRoot, 'SHA256SUMS.txt');
  const sums = await readFile(sumsPath);
  const entries = sums.toString('utf8').trimEnd().split('\n').map(line => {
    const match = line.match(/^([0-9a-f]{64})  (.+)$/);
    assert.ok(match, `invalid checksum entry: ${line}`);
    return { hash: match[1], file: match[2] };
  });
  for (const { hash, file } of entries) {
    assert.ok(!path.isAbsolute(file) && !file.split('/').includes('..'), 'checksum paths must stay in archive');
    assert.equal(sha(await readFile(path.join(archiveRoot, file))), hash, `SHA-256 mismatch: ${file}`);
  }
  const signature = JSON.parse(await readFile(path.join(archiveRoot, 'SIGNATURE.json'), 'utf8'));
  const publicKey = await readFile(process.env.DISCORD_E2E_SIGNING_PUBLIC_KEY_PATH, 'utf8');
  assert.equal(signature.algorithm, 'Ed25519');
  assert.equal(signature.key_id, 'sociai-discord-2026-12-16');
  assert.equal(verify(null, sums, publicKey, Buffer.from(signature.signature, 'base64')), true, 'SHA256SUMS signature must verify');

  const manifestPath = path.join(archiveRoot, 'MANIFEST.json');
  const bundleManifest = JSON.parse(await readFile(manifestPath, 'utf8'));
  const attachmentEntries = bundleManifest.files.filter(file => file.path.startsWith('attachments/'));
  assert.equal(attachmentEntries.length, 2, 'bundle must contain the source image and PDF');
  assert.deepEqual(attachmentEntries.map(file => file.sha256).sort(), [sha(imageBytes), sha(pdfBytes)].sort(), 'attachment hashes must equal fetched originals');
  for (const file of attachmentEntries) assert.equal(sha(await readFile(path.join(archiveRoot, file.path))), file.sha256);
  const report = {
    user_email: userEmail, synthetic_fixture: 'fixtures/channel.html', message_count: 4,
    attachment_count: attachmentEntries.length, attachment_sha256: attachmentEntries.map(file => ({ path: file.path, sha256: file.sha256 })),
    zip_sha256: expectedZipSha, checksum_files_verified: entries.length,
    signature_valid: true, key_id: signature.key_id, zip_path: zipPath
  };
  await writeFile(path.join(outputDir, 'result.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report));
} finally {
  await extensionContext?.close();
  if (process.env.DISCORD_E2E_KEEP_PROFILE !== '1') await rm(runDir, { recursive: true, force: true });
}
