const $ = id => document.getElementById(id);
let activeTab = null, polling = null, busy = false, ticketNo = null;
function show(section) { for (const id of ['consent', 'progress', 'done']) $(id).hidden = id !== section; }
function error(message) { $('error').textContent = message; $('error').hidden = false; }
function targetFromUrl(url) {
  const m = new URL(url).pathname.match(/^\/channels\/([^/]+)\/([^/]+)/);
  if (!m) throw new Error('채널 또는 DM을 먼저 여세요.');
  return m[1] === '@me' ? { target_type: 'dm', dm_id: m[2] }
    : { target_type: 'guild_channel', guild_id: m[1], channel_id: m[2] };
}
async function tab() {
  const [active] = await chrome.tabs.query({ active: true, currentWindow: true });
  const allowed = t => /^https:\/\/discord\.com\/channels\//.test(t?.url || '');
  const current = allowed(active) ? active : (await chrome.tabs.query({ url: 'https://discord.com/channels/*' }))[0];
  if (!current || !allowed(current)) throw new Error('discord.com에서 채널 또는 DM을 먼저 여세요.');
  activeTab = current.id; return current;
}
async function command(type, extra = {}) { if (activeTab == null) await tab(); return chrome.tabs.sendMessage(activeTab, { type, ...extra }); }
async function ensureScript() {
  await tab();
  try { return await command('STATUS'); }
  catch { await chrome.scripting.executeScript({ target: { tabId: activeTab }, files: ['selectors.js', 'content.js'] }); return command('STATUS'); }
}
function render(snapshot) {
  if (!snapshot || snapshot.status === 'idle') return;
  show('progress');
  $('count').textContent = snapshot.messages.length + '개 메시지';
  $('status').textContent = snapshot.status === 'paused' ? '일시 중지됨' : snapshot.status === 'complete' ? '수집 완료 · 서버 업로드 중' : '화면을 천천히 위로 이동하며 수집 중';
  $('warning').textContent = (snapshot.warnings || []).join('\n'); $('warning').hidden = !(snapshot.warnings || []).length;
  $('pause').hidden = snapshot.status !== 'running'; $('resume').hidden = snapshot.status !== 'paused';
  if (snapshot.status === 'error') { clearInterval(polling); error(snapshot.errors.join('\n')); }
  if (snapshot.status === 'complete' && !busy && snapshot.messages.length) upload(snapshot);
}
async function upload(snapshot) {
  busy = true; clearInterval(polling); $('retry').hidden = true; $('error').hidden = true;
  try {
    if (!ticketNo) { const entitlement = await License.client.checkEntitlement(Upload.target(snapshot)); ticketNo = entitlement.ticketNo; }
    const result = await Upload.client.run(snapshot, ticketNo);
    $('summary').textContent = result.messageCount + '개 메시지를 서버에 올렸습니다. 묶음 ID: ' + (result.bundle_id || '처리 중');
    $('skipped').textContent = result.skipped.length ? result.skipped.map(x => x.filename + ': ' + x.reason).join('\n') : '';
    show('done');
  } catch (e) { error(e.message); if (e.message.includes('다시 연결')) $('connection').textContent = '계정 재연결 필요'; $('retry').hidden = false; busy = false; }
}
$('connect').addEventListener('click', async () => {
  try { await License.client.connect(); $('connection').textContent = 'sociai 계정 연결됨'; $('error').hidden = true; }
  catch (e) { error(e.message); }
});
License.client.getBearer().then(() => { $('connection').textContent = 'sociai 계정 연결됨'; }).catch(() => {});
$('agree').addEventListener('change', () => { $('start').disabled = !$('agree').checked; });
$('start').addEventListener('click', async () => {
  try {
    $('start').disabled = true; const current = await tab();
    const initial = await ensureScript();
    if (!initial.messages.length) throw new Error('화면 구조를 못 읽음: 메시지 0건입니다. 채널 로딩과 선택자를 확인하세요.');
    const entitlement = await License.client.checkEntitlement(targetFromUrl(current.url)); ticketNo = entitlement.ticketNo;
    render(await command('START', { cutoff: $('cutoff').value }));
    polling = setInterval(async () => { try { render(await command('STATUS')); } catch (e) { clearInterval(polling); error(e.message); } }, 1000);
  } catch (e) { error(e.message); if (e.message.includes('다시 연결')) $('connection').textContent = '계정 재연결 필요'; $('start').disabled = false; }
});
$('pause').addEventListener('click', async () => render(await command('PAUSE')));
$('resume').addEventListener('click', async () => render(await command('RESUME')));
$('finish').addEventListener('click', async () => render(await command('FINISH')));
$('retry').addEventListener('click', async () => upload(await command('STATUS')));
tab().then(() => command('STATUS')).then(render).catch(() => {});
