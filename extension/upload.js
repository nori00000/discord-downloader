// Upload API 1b client. sociai's feature gate decides whether upload creation is available.
var Upload = (() => {
  const config = Object.freeze({ enabled: true, baseUrl: 'https://sociai.org', chunkSize: 500,
    maxTotalBytes: 524_288_000,
    trustedUploadOrigins: Object.freeze([]),
    maxChunkBytes: 10 * 1024 * 1024 });
  const enc = new TextEncoder();
  const hex = bytes => [...bytes].map(b => b.toString(16).padStart(2, '0')).join('');
  async function digest(bytes) { return hex(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))); }
  function target(snapshot) {
    return snapshot.guild.id ? { target_type: 'guild_channel', guild_id: snapshot.guild.id, channel_id: snapshot.channel.id, dm_id: null }
      : { target_type: 'dm', guild_id: null, channel_id: null, dm_id: snapshot.channel.id };
  }
  function canonicalUrl(a) {
    const u = new URL(a.canonical_url || a.url);
    if (!['cdn.discordapp.com', 'media.discordapp.net'].includes(u.hostname) || !u.pathname.startsWith('/attachments/')) throw new Error('허용되지 않은 첨부 URL');
    return 'https://cdn.discordapp.com' + u.pathname;
  }
  function downloadUrl(a) {
    const u = new URL(a.url), canonical = new URL(canonicalUrl(a));
    if (u.protocol !== 'https:' || u.username || u.password || u.port ||
        !['cdn.discordapp.com', 'media.discordapp.net'].includes(u.hostname) || !u.pathname.startsWith('/attachments/') ||
        u.pathname !== canonical.pathname) throw new Error('허용되지 않은 첨부 URL');
    return u.href;
  }
  function createClient({ enabled = config.enabled, baseUrl = config.baseUrl, fetcher = fetch,
    mode = 'server', getPresignedPut,
    getBearer = () => License.client.getBearer(), session = chrome.storage?.session, uploadStore = chrome.storage?.local,
    maxTotalBytes = config.maxTotalBytes,
    trustedUploadOrigins = config.trustedUploadOrigins,
    attachmentFetcher = async (url, maxBytes) => {
      const response = await fetch(url, { credentials: 'omit', redirect: 'error' });
      if (!response.ok) return { ok: false, code: 'UNAVAILABLE', error: 'HTTP ' + response.status };
      const declared = Number(response.headers.get('Content-Length'));
      if (Number.isFinite(declared) && declared > maxBytes) return { ok: false, code: 'TOTAL_LIMIT' };
      if (!response.body) {
        const bytes = new Uint8Array(await response.arrayBuffer());
        return bytes.length > maxBytes ? { ok: false, code: 'TOTAL_LIMIT' } : { ok: true, bytes };
      }
      const reader = response.body.getReader(), parts = []; let size = 0;
      while (true) { const { done, value } = await reader.read(); if (done) break;
        size += value.length; if (size > maxBytes) { await reader.cancel(); return { ok: false, code: 'TOTAL_LIMIT' }; }
        parts.push(value);
      }
      const bytes = new Uint8Array(size); let offset = 0;
      for (const part of parts) { bytes.set(part, offset); offset += part.length; }
      return { ok: true, bytes };
    } } = {}) {
    async function request(path, method = 'GET', body, headers = {}) {
      if (!enabled) throw new Error('sociai 업로드 서버 연결은 아직 준비 중입니다.');
      let response, payload = null;
      for (let attempt = 0; attempt < 3; attempt++) {
        try { response = await fetcher(baseUrl + path, { method, body, credentials: 'omit', redirect: 'error',
          headers: { Authorization: 'Bearer ' + await getBearer(), ...headers } }); }
        catch (error) { error.retryable = true; throw error; }
        payload = null;
        if (response.status === 503) {
          payload = await response.json().catch(() => ({}));
          if (payload.error === 'uploads_unavailable') break;
        }
        if (response.ok || response.status < 500 || attempt === 2) break;
        await new Promise(resolve => setTimeout(resolve, 300 * 2 ** attempt));
      }
      if (!response.ok) {
        payload ||= await response.json().catch(() => ({}));
        const fail = (message, retryable = false) => { const error = new Error(message); error.status = response.status; error.retryable = retryable; return error; };
        if (response.status === 401) { await session.remove(['bearer', 'bearerExpiresAt']); throw fail('sociai 연결이 만료되었습니다. 다시 연결하세요.'); }
        if (response.status === 409) throw fail(payload.message || '다른 대상에 잠긴 이용권입니다. 추가 이용권을 확인하세요.');
        if (response.status === 413) throw fail(payload.message || '이용권 보관 용량을 초과했습니다. 미리 알려 드립니다. 관리자에게 추가 이용권을 문의해 주세요.');
        if (response.status === 422) throw fail(payload.message || '서버 해시 대조에 실패했습니다. 업로드를 완료하지 않았습니다.');
        if (response.status === 404) throw fail(payload.message || '업로드 세션을 찾을 수 없습니다. 다시 시작하세요.');
        if (response.status === 503 && payload.error === 'uploads_unavailable') throw fail(payload.message || 'sociai 서버가 시험 운영 전 상태입니다. 업로드를 시작하지 않아 이용권은 잠기지 않았습니다.');
        const error = new Error(payload.message || '업로드 실패: HTTP ' + response.status);
        error.status = response.status; error.retryable = response.status >= 500; throw error;
      }
      return response.json();
    }
    async function prepare(snapshot) {
      if (!snapshot.messages.length) throw new Error('화면 구조를 못 읽음: 메시지 0건이라 업로드하지 않았습니다.');
      const page = new URL(snapshot.page_url), parts = page.pathname.split('/');
      if (page.hostname !== 'discord.com' || parts[1] !== 'channels' || parts[2] !== (snapshot.guild.id || '@me') || parts[3] !== snapshot.channel.id) {
        throw new Error('수집 대상과 페이지 URL이 달라 업로드를 중단했습니다.');
      }
      let totalBytes = 0;
      const chunks = [];
      for (let seq = 0; seq * config.chunkSize < snapshot.messages.length; seq++) {
        const part = snapshot.messages.slice(seq * config.chunkSize, (seq + 1) * config.chunkSize);
        const clean = part.map(m => ({ ...m, attachments: m.attachments.map(a => ({ filename: a.filename, url: canonicalUrl(a) })) }));
        const bytes = enc.encode(JSON.stringify(clean));
        if (bytes.length > config.maxChunkBytes) throw new Error('메시지 조각이 10MB를 넘습니다.');
        totalBytes += bytes.length;
        if (totalBytes > maxTotalBytes) throw new Error('500MB를 넘습니다. 미리 알려 드립니다. 이용권은 잠그지 않았습니다.');
        chunks.push({ seq, bytes, sha256: await digest(bytes) });
      }
      const skipped = [], attachments = [], unique = new Map();
      for (const m of snapshot.messages) for (const a of m.attachments) {
        const canonical = canonicalUrl(a); if (!unique.has(canonical)) unique.set(canonical, a);
      }
      for (const [canonical, a] of unique) {
        const id = (await digest(enc.encode(canonical))).slice(0, 24), remaining = maxTotalBytes - totalBytes;
        const result = await attachmentFetcher(downloadUrl(a), remaining);
        if (!result.ok && result.code === 'TOTAL_LIMIT') throw new Error('500MB를 넘습니다. 미리 알려 드립니다. 용량 초과로 보존을 시작하지 않았으며 이용권은 잠그지 않았습니다.');
        if (!result.ok && ['TOO_LARGE', 'UNAVAILABLE'].includes(result.code)) {
          skipped.push({ attachment_id: id, filename: a.filename, reason: result.code === 'TOO_LARGE' ? '용량 초과로 미수집' : '원본 접근 실패로 미수집' }); continue;
        }
        if (!result.ok) throw new Error('첨부 저장 실패: ' + a.filename + ' — ' + result.error);
        const bytes = result.bytes instanceof Uint8Array ? result.bytes : Uint8Array.from(atob(result.data), c => c.charCodeAt(0));
        totalBytes += bytes.length;
        if (totalBytes > maxTotalBytes) throw new Error('500MB를 넘습니다. 미리 알려 드립니다. 용량 초과로 보존을 시작하지 않았으며 이용권은 잠그지 않았습니다.');
        attachments.push({ id, filename: a.filename, bytes, sha256: await digest(bytes) });
      }
      if (totalBytes > maxTotalBytes) throw new Error('500MB를 넘습니다. 미리 알려 드립니다. 이용권은 잠그지 않았습니다.');
      const fingerprint = await digest(enc.encode(JSON.stringify({ chunks: chunks.map(({ seq, sha256 }) => ({ seq, sha256 })),
        attachments: attachments.map(({ id, sha256 }) => ({ id, sha256 })), skipped: skipped.map(({ attachment_id, reason }) => ({ attachment_id, reason })) })));
      return { chunks, attachments, skipped, totalBytes, fingerprint };
    }
    async function run(snapshot, ticketNo, prepared = null, onProgress = () => {}) {
      if (!enabled) throw new Error('sociai 업로드 서버 연결은 아직 준비되지 않았습니다. 이용권을 잠그지 않았습니다.');
      const data = prepared || await prepare(snapshot);
      const t = target(snapshot), key = 'upload:' + ticketNo + ':' + JSON.stringify(t) + ':' + data.fingerprint;
      let { [key]: saved } = await uploadStore.get(key);
      if (typeof saved === 'string') saved = { uploadId: saved };
      let uploadId = saved?.uploadId;
      if (!uploadId) {
        const idempotencyKey = saved?.idempotencyKey || crypto.randomUUID();
        saved = { idempotencyKey }; await uploadStore.set({ [key]: saved });
        let created;
        try { created = await request('/api/ext/v1/tickets/' + encodeURIComponent(ticketNo) + '/uploads', 'POST', JSON.stringify({
          ...t, extension_version: chrome.runtime.getManifest().version, selector_version: snapshot.selector_version }),
        { 'Content-Type': 'application/json', 'Idempotency-Key': idempotencyKey }); }
        catch (error) { if ([404, 422].includes(error.status)) { await uploadStore.remove(key); error.retryable = true; } throw error; }
        uploadId = created.upload_id;
        if (!uploadId || !['server', 'presigned'].includes(created.transfer_mode)) throw new Error('서버 업로드 응답에 업로드 ID 또는 전송 방식이 없습니다.');
        saved = { uploadId, idempotencyKey, transferMode: created.transfer_mode };
        await uploadStore.set({ [key]: saved });
      }
      const mode = saved.transferMode || 'server';
      const base = '/api/ext/v1/uploads/' + encodeURIComponent(uploadId);
      const persistentRequest = async (...args) => {
        try { return await request(...args); }
        catch (error) { if ([404, 422].includes(error.status)) { await uploadStore.remove(key); error.retryable = true; } throw error; }
      };
      const transferGrant = async ({ kind, id, sha256, bytes }) => {
        const identity = kind === 'chunk' ? { kind, seq: id } : { kind, attachment_id: id };
        return persistentRequest(base + '/presigned-objects', 'POST', JSON.stringify({ ...identity, sha256, bytes,
          content_type: kind === 'chunk' ? 'application/json' : 'application/octet-stream' }), { 'Content-Type': 'application/json' });
      };
      const transport = Uploader.create({ mode, request: persistentRequest, fetcher, getPresignedPut: getPresignedPut || transferGrant,
        confirmPath: base + '/objects/confirm', trustedUploadOrigins });
      const status = await persistentRequest(base);
      const receivedChunks = new Map((status.chunks || []).map(x => [Number(x.seq), x.sha256]));
      const receivedAttachments = new Map((status.attachments || []).map(x => [String(x.attachment_id), x.sha256]));
      const chunkHashes = data.chunks.map(({ seq, sha256 }) => ({ seq, sha256 })), attachmentHashes = [];
      let sentBytes = 0;
      for (const { seq, bytes, sha256 } of data.chunks) {
        if (receivedChunks.get(seq) === sha256) { sentBytes += bytes.length; onProgress(sentBytes, data.totalBytes); continue; }
        const ack = await transport.put({ path: base + '/chunks/' + seq, kind: 'chunk', id: seq, bytes, sha256, headers: { 'Content-Type': 'application/json' } });
        if (mode === 'server' && (ack.sha256 !== sha256 || Number(ack.seq) !== seq)) throw new Error('메시지 조각 확인 값이 다릅니다.');
        sentBytes += bytes.length; onProgress(sentBytes, data.totalBytes);
      }
      for (const { id, filename, bytes, sha256 } of data.attachments) {
        attachmentHashes.push({ attachment_id: id, sha256 });
        if (receivedAttachments.get(id) === sha256) { sentBytes += bytes.length; onProgress(sentBytes, data.totalBytes); continue; }
        const ack = await transport.put({ path: base + '/attachments/' + id, kind: 'attachment', id, bytes, sha256,
          headers: { 'X-Filename': encodeURIComponent(filename), 'Content-Type': 'application/octet-stream' } });
        if (mode === 'server' && ack.sha256 !== sha256) throw new Error('첨부 확인 값이 다릅니다.');
        sentBytes += bytes.length; onProgress(sentBytes, data.totalBytes);
      }
      const final = await persistentRequest(base);
      const actualChunks = new Map((final.chunks || []).map(x => [Number(x.seq), x.sha256]));
      const actualAttachments = new Map((final.attachments || []).map(x => [String(x.attachment_id), x.sha256]));
      if (actualChunks.size !== chunkHashes.length || actualAttachments.size !== attachmentHashes.length ||
        chunkHashes.some(x => actualChunks.get(x.seq) !== x.sha256) ||
        attachmentHashes.some(x => actualAttachments.get(x.attachment_id) !== x.sha256)) {
        await uploadStore.remove(key);
        const error = new Error('서버 수신 목록·해시가 수집 결과와 다릅니다. 업로드를 완료하지 않았습니다.');
        error.retryable = true; throw error;
      }
      const times = snapshot.messages.map(m => m.datetime).filter(Boolean).sort((a, b) => Date.parse(a) - Date.parse(b));
      const completed = await persistentRequest(base + '/complete', 'POST', JSON.stringify({ message_count: snapshot.messages.length,
        first_message_at: times[0] || null, last_message_at: times.at(-1) || null,
        page_url: snapshot.page_url, ...t, extension_version: chrome.runtime.getManifest().version,
        selector_version: snapshot.selector_version, chunk_hashes: chunkHashes, attachment_hashes: attachmentHashes,
        skipped_attachments: data.skipped }), { 'Content-Type': 'application/json' });
      await uploadStore.remove(key);
      return { ...completed, skipped: data.skipped, messageCount: snapshot.messages.length };
    }
    return { enabled, prepare, run };
  }
  return { config, createClient, client: createClient(), target };
})();
