// Draft sociai adapter. Live requests stay disabled until the server contract is final.
var License = (() => {
  const config = Object.freeze({ enabled: false, baseUrl: 'https://sociai.org',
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
      if (callback.origin !== expected.origin || callback.pathname !== expected.pathname ||
          callback.searchParams.get('state') !== state) throw new Error('sociai 연결 응답을 확인할 수 없습니다.');
      const fragment = new URLSearchParams(callback.hash.slice(1));
      const bearer = fragment.get('bearer') || fragment.get('token') ||
        callback.searchParams.get('bearer') || callback.searchParams.get('token');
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
        const ticket = (list.tickets || []).find(t => t.target_type === target.target_type && t.channel_id === target.channel_id && t.guild_id === target.guild_id && t.dm_id === target.dm_id) ||
          (list.tickets || []).find(t => t.remaining > 0 && !t.locked);
        if (!ticket) throw new Error('사용할 수 있는 이용권이 없습니다.');
        await request('/api/ext/v1/tickets/' + encodeURIComponent(ticket.ticket_no) + '/lock', 'POST', target);
        await session.set({ [key]: { ticketNo: ticket.ticket_no, bearer: await getBearer() } });
        return { allowed: true, ticketNo: ticket.ticket_no };
      }
    };
  }
  return { config, createClient, client: createClient() };
})();
