// Draft sociai adapter. Live requests stay disabled until the server contract is final.
var License = (() => {
  const config = Object.freeze({ enabled: false, baseUrl: 'https://sociai.org' });
  function createClient({ enabled = config.enabled, baseUrl = config.baseUrl, fetcher = fetch,
    session = chrome.storage?.session } = {}) {
    const ticketKey = target => 'ticket:' + JSON.stringify(target);
    async function request(path, method = 'GET', body = null) {
      if (!enabled) throw new Error('sociai 서버 연결은 아직 준비 중입니다.');
      const { bearer } = await session.get('bearer');
      if (!bearer) throw new Error('sociai 계정을 연결해야 합니다.');
      const response = await fetcher(baseUrl + path, { method, credentials: 'omit', redirect: 'error',
        headers: { Authorization: 'Bearer ' + bearer, ...(body ? { 'Content-Type': 'application/json' } : {}) },
        ...(body ? { body: JSON.stringify(body) } : {}) });
      if (response.status === 401) { await session.remove('bearer'); throw new Error('연결이 만료되었습니다. 다시 연결하세요.'); }
      if (response.status === 409) throw new Error('다른 대상에 잠긴 이용권입니다. 추가 이용권을 확인하세요.');
      if (!response.ok) throw new Error('이용권 확인 실패: HTTP ' + response.status);
      return response.json();
    }
    return {
      async checkEntitlement(target) {
        const key = ticketKey(target);
        const cached = await session.get(key);
        if (cached[key]) return { allowed: true, ticketNo: cached[key], reused: true };
        const list = await request('/api/ext/v1/tickets');
        const ticket = (list.tickets || []).find(t => t.target_type === target.target_type && t.channel_id === target.channel_id && t.guild_id === target.guild_id && t.dm_id === target.dm_id) ||
          (list.tickets || []).find(t => t.remaining > 0 && !t.locked);
        if (!ticket) throw new Error('사용할 수 있는 이용권이 없습니다.');
        await request('/api/ext/v1/tickets/' + encodeURIComponent(ticket.ticket_no) + '/lock', 'POST', target);
        await session.set({ [key]: ticket.ticket_no });
        return { allowed: true, ticketNo: ticket.ticket_no };
      },
      async getBearer() { const { bearer } = await session.get('bearer'); if (!bearer) throw new Error('sociai 계정을 연결해야 합니다.'); return bearer; },
      // Callback transport is not finalized. A future connect flow writes only to storage.session.
      async storeBearer(bearer) { await session.set({ bearer }); }
    };
  }
  return { createClient, client: createClient() };
})();
