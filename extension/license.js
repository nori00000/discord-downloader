// sociai stage-one adapter. Uploads remain disabled in upload.js.
var License = (() => {
  const config = Object.freeze({ enabled: true, baseUrl: 'https://sociai.org',
    signingKeysUrl: 'https://sociai.org/.well-known/sociai-signing-keys.json',
    signingKeyId: 'sociai-discord-2026-12-16' });
  const lifetimeMs = 60 * 60 * 1000;
  function createClient({ enabled = config.enabled, baseUrl = config.baseUrl, fetcher = fetch,
    session = chrome.storage?.session, identity = chrome.identity, random = crypto,
    now = Date.now } = {}) {
    const ticketKey = target => 'ticket:' + JSON.stringify(target);
    async function clearBearer() { await session.remove(['bearer', 'bearerExpiresAt']); }
    async function getBearer() {
      const { bearer, bearerExpiresAt } = await session.get(['bearer', 'bearerExpiresAt']);
      if (!bearer || !Number.isFinite(bearerExpiresAt) || bearerExpiresAt <= now()) {
        await clearBearer(); throw new Error('sociai 계정을 다시 연결하세요.');
      }
      return bearer;
    }
    async function connect() {
      if (!enabled) throw new Error('sociai 서버 연결은 아직 준비 중입니다.');
      const state = [...random.getRandomValues(new Uint8Array(32))].map(b => b.toString(16).padStart(2, '0')).join('');
      const redirect = identity.getRedirectURL('connect');
      const start = new URL('/discord/ext/connect', baseUrl);
      start.searchParams.set('state', state);
      start.searchParams.set('redirect_uri', redirect);
      const returned = await identity.launchWebAuthFlow({ url: start.href, interactive: true });
      if (!returned) throw new Error('sociai 연결이 완료되지 않았습니다.');
      const callback = new URL(returned), expected = new URL(redirect);
      if (callback.origin !== expected.origin || callback.pathname !== expected.pathname || callback.search ||
          callback.hash.length < 2) throw new Error('sociai 연결 응답을 확인할 수 없습니다.');
      const fragment = new URLSearchParams(callback.hash.slice(1));
      if (fragment.getAll('state').length !== 1 || fragment.get('state') !== state ||
          fragment.getAll('access_token').length !== 1) throw new Error('sociai 연결 응답을 확인할 수 없습니다.');
      const bearer = fragment.get('access_token');
      if (!bearer) throw new Error('sociai 연결 응답에 토큰이 없습니다.');
      await session.set({ bearer, bearerExpiresAt: now() + lifetimeMs });
    }
    async function request(path, method = 'GET', body = null) {
      if (!enabled) throw new Error('sociai 서버 연결은 아직 준비 중입니다.');
      const bearer = await getBearer();
      const response = await fetcher(baseUrl + path, { method, credentials: 'omit', redirect: 'error',
        headers: { Authorization: 'Bearer ' + bearer, ...(body ? { 'Content-Type': 'application/json' } : {}) },
        ...(body ? { body: JSON.stringify(body) } : {}) });
      if (response.status === 401) { await clearBearer(); throw new Error('연결이 만료되었습니다. 다시 연결하세요.'); }
      if (response.status === 409) throw new Error('다른 대상에 잠긴 이용권입니다. 추가 이용권을 확인하세요.');
      if (!response.ok) throw new Error('이용권 확인 실패: HTTP ' + response.status);
      return response.json();
    }
    return {
      connect, getBearer,
      async checkEntitlement(target) {
        await getBearer();
        const key = ticketKey(target);
        const cached = await session.get(key);
        if (cached[key]?.bearer === await getBearer()) return { allowed: true, ticketNo: cached[key].ticketNo, reused: true };
        const list = await request('/api/ext/v1/tickets');
        const tickets = list.tickets || [];
        const ticket = tickets.find(t => t.locked_at && Number.isFinite(Date.parse(t.locked_at)) &&
          Date.parse(t.locked_at) + t.recollect_window_days * 86400000 >= now() &&
          t.target_type === target.target_type &&
          (t.channel_id || null) === (target.channel_id || null) &&
          (t.guild_id || null) === (target.guild_id || null) && (t.dm_id || null) === (target.dm_id || null)) ||
          tickets.find(t => !t.locked_at && !t.target_type);
        if (!ticket) throw new Error('사용할 수 있는 이용권이 없습니다.');
        await request('/api/ext/v1/tickets/' + encodeURIComponent(ticket.ticket_no) + '/lock', 'POST', target);
        await session.set({ [key]: { ticketNo: ticket.ticket_no, bearer: await getBearer() } });
        return { allowed: true, ticketNo: ticket.ticket_no };
      },
      async sign(ticketNo, { manifest, sha256sums, collected_at }) {
        const signed = await request('/api/ext/v1/tickets/' + encodeURIComponent(ticketNo) + '/sign', 'POST',
          { manifest, sha256sums, collected_at });
        if (signed.ticket_no !== ticketNo || signed.key_id !== config.signingKeyId ||
            signed.algorithm !== 'Ed25519' || typeof signed.signed_payload !== 'string' ||
            typeof signed.signature !== 'string') throw new Error('sociai 서명 응답을 확인할 수 없습니다.');
        let payload;
        try { payload = JSON.parse(signed.signed_payload); }
        catch { throw new Error('sociai 서명 응답을 확인할 수 없습니다.'); }
        if (payload.ticket_no !== ticketNo || payload.key_id !== signed.key_id ||
            payload.signed_at !== signed.signed_at || JSON.stringify(payload.manifest) !== JSON.stringify(manifest) ||
            payload.sha256sums !== sha256sums || !Number.isFinite(Date.parse(payload.collected_at)) ||
            Date.parse(payload.collected_at) !== Date.parse(collected_at)) {
          throw new Error('sociai 서명 내용이 요청과 다릅니다.');
        }
        const keysResponse = await fetcher(config.signingKeysUrl, { method: 'GET', credentials: 'omit', redirect: 'error',
          headers: { Authorization: 'Bearer ' + await getBearer() } });
        if (keysResponse.status === 401) { await clearBearer(); throw new Error('연결이 만료되었습니다. 다시 연결하세요.'); }
        if (!keysResponse.ok) throw new Error('sociai 공개키 조회 실패: HTTP ' + keysResponse.status);
        const keys = await keysResponse.json();
        const entry = (keys.keys || []).find(key => key.key_id === signed.key_id && key.algorithm === 'Ed25519');
        if (!entry || typeof entry.public_key_pem !== 'string') throw new Error('sociai 공개키를 확인할 수 없습니다.');
        try {
          const encoded = entry.public_key_pem.match(/^-----BEGIN PUBLIC KEY-----\s+([A-Za-z0-9+/=\s]+)\s+-----END PUBLIC KEY-----\s*$/)?.[1];
          if (!encoded) throw new Error('invalid key');
          const der = Uint8Array.from(atob(encoded.replace(/\s/g, '')), c => c.charCodeAt(0));
          const key = await crypto.subtle.importKey('spki', der, 'Ed25519', false, ['verify']);
          const signature = Uint8Array.from(atob(signed.signature), c => c.charCodeAt(0));
          if (!await crypto.subtle.verify('Ed25519', key, signature, new TextEncoder().encode(signed.signed_payload))) {
            throw new Error('invalid signature');
          }
        } catch { throw new Error('sociai 서명 검증에 실패했습니다.'); }
        return signed;
      }
    };
  }
  return { config, createClient, client: createClient() };
})();
