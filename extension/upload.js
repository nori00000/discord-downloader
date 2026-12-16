// Draft upload protocol. Live endpoint is disabled until sociai confirms its contract.
var Upload = (() => {
  const config = Object.freeze({ enabled: false, baseUrl: 'https://sociai.org', chunkSize: 500,
    maxChunkBytes: 10 * 1024 * 1024, maxAttachmentBytes: 25 * 1024 * 1024 });
  const enc = new TextEncoder();
  const hex = bytes => [...bytes].map(b => b.toString(16).padStart(2, '0')).join('');
  async function digest(bytes) { return hex(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))); }
  function target(snapshot) {
    return snapshot.guild.id ? { target_type: 'guild_channel', guild_id: snapshot.guild.id, channel_id: snapshot.channel.id }
      : { target_type: 'dm', dm_id: snapshot.channel.id };
  }
  function canonicalUrl(a) {
    const u = new URL(a.canonical_url || a.url);
    if (!['cdn.discordapp.com', 'media.discordapp.net'].includes(u.hostname) || !u.pathname.startsWith('/attachments/')) throw new Error('허용되지 않은 첨부 URL');
    return 'https://cdn.discordapp.com' + u.pathname;
  }
  function createClient({ enabled = config.enabled, baseUrl = config.baseUrl, fetcher = fetch,
    mode = 'direct', getPresignedPut,
    getBearer = () => License.client.getBearer(), session = chrome.storage?.session,
    attachmentFetcher = url => chrome.runtime.sendMessage({ type: 'FETCH_ATTACHMENT', url }) } = {}) {
    async function request(path, method = 'GET', body, headers = {}) {
      if (!enabled) throw new Error('sociai 업로드 서버 연결은 아직 준비 중입니다.');
      const response = await fetcher(baseUrl + path, { method, body, credentials: 'omit', redirect: 'error',
        headers: { Authorization: 'Bearer ' + await getBearer(), ...headers } });
      if (response.status === 401) { await session.remove(['bearer', 'bearerExpiresAt']); throw new Error('sociai 연결이 만료되었습니다. 다시 연결하세요.'); }
      if (response.status === 409) throw new Error('다른 대상에 잠긴 이용권입니다. 추가 이용권을 확인하세요.');
      if (response.status === 413) throw new Error('이용권 용량을 초과했습니다. 추가 이용권을 확인하세요.');
      if (response.status === 422) throw new Error('서버 해시 대조에 실패했습니다.');
      if (!response.ok) throw new Error('업로드 실패: HTTP ' + response.status);
      return response.json();
    }
    async function run(snapshot, ticketNo) {
      if (!snapshot.messages.length) throw new Error('화면 구조를 못 읽음: 메시지 0건이라 업로드하지 않았습니다.');
      const page = new URL(snapshot.page_url), parts = page.pathname.split('/');
      if (page.hostname !== 'discord.com' || parts[1] !== 'channels' || parts[2] !== (snapshot.guild.id || '@me') || parts[3] !== snapshot.channel.id) {
        throw new Error('수집 대상과 페이지 URL이 달라 업로드를 중단했습니다.');
      }
      const transport = Uploader.create({ mode, request, fetcher, getPresignedPut });
      const t = target(snapshot), key = 'upload:' + ticketNo + ':' + JSON.stringify(t);
      let { [key]: uploadId } = await session.get(key);
      if (!uploadId) {
        const created = await request('/api/ext/v1/tickets/' + encodeURIComponent(ticketNo) + '/uploads', 'POST', '{}', { 'Content-Type': 'application/json' });
        uploadId = created.upload_id;
        if (!uploadId) throw new Error('업로드 ID가 없습니다.');
        await session.set({ [key]: uploadId });
      }
      const base = '/api/ext/v1/uploads/' + encodeURIComponent(uploadId);
      const status = await request(base);
      const receivedChunks = new Map((status.chunks || []).map(x => [Number(x.seq), x.sha256]));
      const receivedAttachments = new Map((status.attachments || []).map(x => [String(x.attachment_id), x.sha256]));
      const chunkHashes = [], attachmentHashes = [];
      for (let seq = 0; seq * config.chunkSize < snapshot.messages.length; seq++) {
        const part = snapshot.messages.slice(seq * config.chunkSize, (seq + 1) * config.chunkSize);
        // The CDN fetch URL is needed for attachment download but is not sent with message JSON.
        const clean = part.map(m => ({ ...m, attachments: m.attachments.map(a => ({ filename: a.filename,
          url: canonicalUrl(a) })) }));
        const bytes = enc.encode(JSON.stringify(clean)), sha = await digest(bytes);
        chunkHashes.push({ seq, sha256: sha });
        if (bytes.length > config.maxChunkBytes) throw new Error('메시지 조각이 10MB를 넘습니다.');
        if (receivedChunks.get(seq) === sha) continue;
        const ack = await transport.put({ path: base + '/chunks/' + seq, kind: 'chunk', id: seq, bytes, sha256: sha, headers: { 'Content-Type': 'application/json' } });
        if (mode === 'direct' && (ack.sha256 !== sha || Number(ack.seq) !== seq)) throw new Error('메시지 조각 확인 값이 다릅니다.');
      }
      const skipped = [], unique = new Map();
      for (const m of snapshot.messages) for (const a of m.attachments) {
        const key = canonicalUrl(a);
        if (!unique.has(key)) unique.set(key, a);
      }
      for (const [canonical, a] of unique) {
        const id = (await digest(enc.encode(canonical))).slice(0, 24);
        const result = await attachmentFetcher(a.url);
        if (!result.ok && ['TOO_LARGE', 'UNAVAILABLE'].includes(result.code)) {
          skipped.push({ attachment_id: id, filename: a.filename, reason: result.code === 'TOO_LARGE' ? '용량 초과로 미수집' : '원본 접근 실패로 미수집' }); continue;
        }
        if (!result.ok) throw new Error('첨부 저장 실패: ' + a.filename + ' — ' + result.error);
        const bytes = Uint8Array.from(atob(result.data), c => c.charCodeAt(0));
        if (bytes.length > config.maxAttachmentBytes) { skipped.push({ attachment_id: id, filename: a.filename, reason: '용량 초과로 미수집' }); continue; }
        const sha = await digest(bytes);
        attachmentHashes.push({ attachment_id: id, sha256: sha });
        if (receivedAttachments.get(id) === sha) continue;
        const ack = await transport.put({ path: base + '/attachments/' + id, kind: 'attachment', id, bytes, sha256: sha,
          headers: { 'X-Filename': encodeURIComponent(a.filename), 'Content-Type': 'application/octet-stream' } });
        if (mode === 'direct' && ack.sha256 !== sha) throw new Error('첨부 확인 값이 다릅니다.');
      }
      const final = await request(base);
      const actualChunks = new Map((final.chunks || []).map(x => [Number(x.seq), x.sha256]));
      const actualAttachments = new Map((final.attachments || []).map(x => [String(x.attachment_id), x.sha256]));
      if (actualChunks.size !== chunkHashes.length || actualAttachments.size !== attachmentHashes.length ||
        chunkHashes.some(x => actualChunks.get(x.seq) !== x.sha256) ||
        attachmentHashes.some(x => actualAttachments.get(x.attachment_id) !== x.sha256)) {
        if (actualChunks.size > chunkHashes.length || actualAttachments.size > attachmentHashes.length) await session.remove(key);
        throw new Error('서버 수신 목록·해시가 수집 결과와 다릅니다. 업로드를 완료하지 않았습니다.');
      }
      const times = snapshot.messages.map(m => m.datetime).filter(Boolean).sort((a, b) => Date.parse(a) - Date.parse(b));
      const completed = await request(base + '/complete', 'POST', JSON.stringify({ message_count: snapshot.messages.length,
        first_message_at: times[0] || null, last_message_at: times.at(-1) || null,
        page_url: snapshot.page_url, ...t, extension_version: chrome.runtime.getManifest().version,
        selector_version: snapshot.selector_version, chunk_hashes: chunkHashes, attachment_hashes: attachmentHashes,
        skipped_attachments: skipped }), { 'Content-Type': 'application/json' });
      await session.remove(key);
      return { ...completed, skipped, messageCount: snapshot.messages.length };
    }
    return { run };
  }
  return { createClient, client: createClient(), target };
})();
