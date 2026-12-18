const $ = id => document.getElementById(id);
let activeTab = null, polling = null, busy = false, failedUpload = false, ticketNo = null;
function show(section) { for (const id of ['consent', 'progress', 'done']) $(id).hidden = id !== section; }
const formatSize = bytes => (bytes / 1_000_000).toFixed(1) + ' MB';
function error(message, retryable = false) { $('error').textContent = message; $('error').hidden = false; $('retry').hidden = !retryable; }
async function connectSociai() {
  try {
    await License.client.connect(); $('connection').textContent = 'sociai 계정 연결됨'; $('error').hidden = true; $('reconnect').hidden = true;
    if (failedUpload) { failedUpload = false; await upload(await command('STATUS')); }
  } catch (e) { error(e.message); }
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
  $('count').textContent = snapshot.messages.length + '개 메시지 · ' + formatSize(snapshot.bytes_collected || 0);
  $('status').textContent = snapshot.status === 'paused' ? '일시 중지됨' : snapshot.status === 'complete' ? '메시지·첨부 용량 확인 중' : '화면을 천천히 위로 이동하며 수집 중';
  $('warning').textContent = (snapshot.warnings || []).join('\n'); $('warning').hidden = !(snapshot.warnings || []).length;
  $('pause').hidden = snapshot.status !== 'running'; $('resume').hidden = snapshot.status !== 'paused';
  if (snapshot.status === 'error') { clearInterval(polling); error(snapshot.errors.join('\n')); }
  if (snapshot.status === 'complete' && !busy && !failedUpload && snapshot.messages.length) upload(snapshot);
}
async function upload(snapshot) {
  busy = true; clearInterval(polling); $('retry').hidden = true; $('error').hidden = true;
  try {
    if (!Upload.client.enabled) throw new Error('sociai 업로드가 준비되지 않아 이용권을 잠그지 않았습니다.');
    await License.client.getBearer();
    if (!ticketNo) { const entitlement = await License.client.selectTicket(Upload.target(snapshot)); ticketNo = entitlement.ticketNo; }
    const prepared = await Upload.client.prepare(snapshot);
    const onProgress = (sent, total) => {
      $('uploadProgress').value = total ? sent / total * 100 : 100;
      $('uploadProgressLabel').textContent = formatSize(sent) + ' / ' + formatSize(total) + ' 업로드';
    };
    $('uploadProgress').value = 0; $('uploadProgressLabel').textContent = '업로드 준비 중';
    const result = await Upload.client.run(snapshot, ticketNo, prepared, onProgress);
    $('summary').textContent = result.messageCount + '개 메시지를 서버에 올렸습니다. 묶음 ID: ' + (result.bundle_id || '처리 중');
    $('skipped').textContent = result.skipped.length ? result.skipped.map(x => x.filename + ': ' + x.reason).join('\n') : '';
    show('done');
  } catch (e) { failedUpload = true; error(e.message, Boolean(e.retryable)); if (e.message.includes('다시 연결')) { $('connection').textContent = '계정 재연결 필요'; $('reconnect').hidden = false; } busy = false; }
}
$('connect').addEventListener('click', connectSociai);
$('reconnect').addEventListener('click', connectSociai);
License.client.getBearer().then(() => { $('connection').textContent = 'sociai 계정 연결됨'; }).catch(() => {});
License.client.checkEd25519Support().then(supported => {
  if (!supported) { $('compatibility').textContent = '이 Chrome은 Ed25519 서명 확인을 지원하지 않습니다. 서명된 보관 파일을 확인하려면 Chrome을 최신 버전으로 업데이트하세요.'; $('compatibility').hidden = false; }
});
$('agree').addEventListener('change', () => { $('start').disabled = !$('agree').checked; });
$('start').addEventListener('click', async () => {
  try {
    $('start').disabled = true; await tab();
    const initial = await ensureScript();
    if (!initial.messages.length) throw new Error('화면 구조를 못 읽음: 메시지 0건입니다. 채널 로딩과 선택자를 확인하세요.');
    await License.client.getBearer();
    const entitlement = await License.client.selectTicket(Upload.target(initial)); ticketNo = entitlement.ticketNo;
    render(await command('START', { cutoff: $('cutoff').value }));
    polling = setInterval(async () => { try { render(await command('STATUS')); } catch (e) { clearInterval(polling); error(e.message); } }, 1000);
  } catch (e) { error(e.message); if (e.message.includes('다시 연결')) $('connection').textContent = '계정 재연결 필요'; $('start').disabled = false; }
});
$('pause').addEventListener('click', async () => render(await command('PAUSE')));
$('resume').addEventListener('click', async () => render(await command('RESUME')));
$('finish').addEventListener('click', async () => render(await command('FINISH')));
$('retry').addEventListener('click', async () => { failedUpload = false; await upload(await command('STATUS')); });
tab().then(() => command('STATUS')).then(snapshot => {
  if (snapshot?.status === 'complete' && snapshot.messages.length) {
    failedUpload = true; render(snapshot); $('status').textContent = '이전 보존 작업이 있습니다. 계속하려면 업로드를 눌러 주세요.'; $('retry').textContent = '업로드 계속하기'; $('retry').hidden = false;
  } else render(snapshot);
}).catch(() => {});
