var EvidenceBundle = (() => {
  const enc = new TextEncoder();
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const hex = bytes => [...bytes].map(b => b.toString(16).padStart(2, '0')).join('');
  async function sha(bytes) { return hex(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))); }
  function pair(iso) { if (!iso || Number.isNaN(Date.parse(iso))) return null; const d = new Date(iso); return { utc: d.toISOString(), kst: new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul', dateStyle: 'short', timeStyle: 'medium' }).format(d) + ' KST' }; }
  function html(messages, media) {
    const rows = messages.map(m => {
      const links = (media.get(m.id) || []).map(a => '<li><a href="' + escape(a.path) + '">' + escape(a.name) + '</a></li>').join('');
      return '<article class="msg" id="m-' + escape(m.id) + '"><div class="meta"><time>' + escape(m.datetime_kst || m.datetime || '시각 없음') + '</time> <b>' + escape(m.author.display_name || '작성자 미상') + '</b> <small>ID ' + escape(m.id) + '</small></div>' +
        (m.reply_to ? '<p class="reply">↳ ' + escape(m.reply_to.text) + '</p>' : '') + '<p>' + escape(m.content) + '</p>' +
        (m.edited ? '<small>수정됨</small>' : '') + (links ? '<ul>' + links + '</ul>' : '') + '</article>';
    }).join('\n');
    return '<!doctype html><html lang="ko"><meta charset="utf-8"><title>Discord 대화 보존</title><style>body{font:15px/1.6 system-ui;max-width:850px;margin:32px auto;color:#222}.msg{padding:15px;border-bottom:1px solid #ddd}.meta{display:flex;gap:12px;align-items:baseline}.meta small,.reply{color:#666}p{white-space:pre-wrap;overflow-wrap:anywhere}a{color:#245cb8}@media print{body{margin:12mm}}</style><h1>Discord 대화 보존</h1><p>본인 계정 화면에서 수집 · ' + messages.length + '개 메시지</p>' + rows + '</html>';
  }
  function safeName(name) { return name.replace(/[^\p{L}\p{N}._-]/gu, '_').slice(0, 120) || 'attachment'; }
  async function build(snapshot, fetchAttachment) {
    const messages = structuredClone(snapshot.messages), files = new Map(), media = new Map();
    const urls = new Map();
    for (const m of messages) for (const a of m.attachments) urls.set(a.url, a);
    for (const [url, a] of urls) {
      const result = await fetchAttachment(url);
      if (!result.ok) throw new Error('첨부 저장 실패: ' + a.filename + ' — ' + result.error);
      const binary = atob(result.data), bytes = Uint8Array.from(binary, c => c.charCodeAt(0));
      const path = 'attachments/' + (await sha(enc.encode(url))).slice(0, 12) + '-' + safeName(a.filename);
      files.set(path, bytes);
      for (const m of messages) for (const item of m.attachments) if (item.url === url) {
        item.path = path; item.url = new URL(url).origin + new URL(url).pathname;
        if (!media.has(m.id)) media.set(m.id, []);
        media.get(m.id).push({ path, name: a.filename });
      }
    }
    const collected = new Date().toISOString();
    const data = { guild: snapshot.guild, channel: snapshot.channel, page_url: snapshot.page_url, exportedAt: collected, messages };
    files.set('01_channel.html', enc.encode(html(messages, media)));
    files.set('03_channel.json', enc.encode(JSON.stringify(data, null, 2) + '\n'));
    const sorted = [...messages].filter(m => m.datetime).sort((a, b) => a.datetime.localeCompare(b.datetime));
    const manifest = { collected_at: pair(collected), tool: { name: chrome.runtime.getManifest().name, version: chrome.runtime.getManifest().version },
      collection_method: '피해자 본인 계정 화면에서 수집', page_url: snapshot.page_url,
      signature: { status: 'skipped', reason: '서명 서버 미연결' },
      guild: snapshot.guild, channel: snapshot.channel, message_count: messages.length, html_message_count: messages.length,
      first_message_at: sorted.length ? pair(sorted[0].datetime) : null, last_message_at: sorted.length ? pair(sorted.at(-1).datetime) : null,
      files: [], hash_scope: 'files[]는 MANIFEST.json·MANIFEST.txt·SHA256SUMS.txt를 제외한 전 파일. SHA256SUMS.txt는 MANIFEST 포함 전 파일.' };
    for (const [path, bytes] of [...files].sort((a, b) => a[0].localeCompare(b[0]))) manifest.files.push({ path, bytes: bytes.length, sha256: await sha(bytes) });
    files.set('MANIFEST.json', enc.encode(JSON.stringify(manifest, null, 2) + '\n'));
    files.set('MANIFEST.txt', enc.encode('디스코드 대화 증거 보존 — MANIFEST\n수집 시각: ' + manifest.collected_at.utc + ' UTC / ' + manifest.collected_at.kst + '\n수집 방식: ' + manifest.collection_method + '\n메시지 수: ' + messages.length + '\n\n' + manifest.files.map(f => f.sha256 + '  ' + f.bytes + '  ' + f.path).join('\n') + '\n'));
    const readme = '해시 검증 방법\n================\n압축을 푼 폴더에서 shasum -a 256 -c SHA256SUMS.txt 를 실행합니다. 모든 파일이 OK여야 합니다.\nZIP 자체 해시는 확장 완료 화면에 표시됩니다. 별도로 기록해 비교하세요.\nPDF는 01_channel.html을 브라우저로 열어 인쇄 → PDF로 저장을 선택하세요.\n첨부 링크는 압축을 푼 폴더에서 열립니다.\n';
    files.set('README_VERIFY.txt', enc.encode(readme));
    const sums = [];
    for (const [path, bytes] of [...files].sort((a, b) => a[0].localeCompare(b[0]))) sums.push(await sha(bytes) + '  ' + path);
    files.set('SHA256SUMS.txt', enc.encode(sums.join('\n') + '\n'));
    const name = 'discord-evidence-' + collected.slice(0, 10).replace(/-/g, '') + '-' + Date.now();
    const zip = ZipWriter.make([...files].map(([path, bytes]) => [name + '/' + path, bytes]));
    return { name: name + '.zip', bytes: zip, hash: await sha(zip), manifest,
      manifestSha256: await sha(files.get('MANIFEST.json')), sumsSha256: await sha(files.get('SHA256SUMS.txt')) };
  }
  return { build };
})();
