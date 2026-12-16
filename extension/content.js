(() => {
  if (window.__discordEvidence) return;
  const state = { status: 'idle', messages: new Map(), errors: [], cutoff: null, timer: null, stuck: 0, lastTop: null, tabUrl: location.href };
  const txt = node => node?.textContent?.trim() || '';
  const kst = iso => iso && !Number.isNaN(Date.parse(iso)) ? new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul', dateStyle: 'short', timeStyle: 'medium' }).format(new Date(iso)) + ' KST' : null;
  function scroller() {
    let node = document.querySelector(SELECTORS.scroller);
    while (node && node !== document.body) {
      if (node.scrollHeight > node.clientHeight + 8) return node;
      node = node.parentElement;
    }
    return document.querySelector(SELECTORS.scroller);
  }
  function attachments(node) {
    const found = new Map();
    for (const el of node.querySelectorAll(SELECTORS.attachment + ', ' + SELECTORS.image)) {
      const raw = el.getAttribute('href') || el.getAttribute('src');
      try {
        const u = new URL(raw, location.href);
        if (!['cdn.discordapp.com', 'media.discordapp.net'].includes(u.hostname) || !u.pathname.startsWith('/attachments/')) continue;
        found.set(u.href, { url: u.href, filename: decodeURIComponent(u.pathname.split('/').pop() || 'attachment') });
      } catch { /* malformed URL */ }
    }
    return [...found.values()];
  }
  function collect() {
    for (const node of document.querySelectorAll(SELECTORS.message)) {
      const id = node.id.match(/^chat-messages-(\d+)$/)?.[1];
      if (!id) continue;
      const time = node.querySelector(SELECTORS.time)?.getAttribute('datetime') || null;
      const authorEl = node.querySelector(SELECTORS.author);
      const reply = node.querySelector(SELECTORS.reply);
      state.messages.set(id, { id, author: { display_name: txt(authorEl) || null,
        id: node.getAttribute('data-author-id') || authorEl?.getAttribute('data-user-id') || null },
        datetime: time, datetime_kst: kst(time), content: txt(node.querySelector(SELECTORS.body)),
        reply_to: reply ? { message_id: reply.getAttribute('data-message-id') || null, text: txt(reply) } : null,
        edited: Boolean(node.querySelector(SELECTORS.edited)), attachments: attachments(node) });
    }
  }
  function snapshot() {
    collect();
    const parts = location.pathname.split('/').filter(Boolean);
    return { status: state.status, messages: [...state.messages.values()].sort((a, b) =>
      (a.datetime || '').localeCompare(b.datetime || '') || a.id.localeCompare(b.id)),
      errors: state.errors, page_url: state.tabUrl,
      guild: { id: parts[0] === 'channels' && parts[1] !== '@me' ? parts[1] : null, name: null },
      channel: { id: parts[0] === 'channels' ? parts[2] || null : null, name: null }, cutoff: state.cutoff };
  }
  function tick() {
    if (state.status !== 'running') return;
    collect();
    const el = scroller();
    if (!el) { state.status = 'error'; state.errors.push('메시지 스크롤 영역을 찾지 못했습니다.'); return; }
    if (state.cutoff && [...state.messages.values()].some(m => m.datetime && m.datetime.slice(0, 10) <= state.cutoff)) {
      state.status = 'complete'; return;
    }
    const before = el.scrollTop;
    el.scrollTop = Math.max(0, before - Math.max(120, Math.min(360, el.clientHeight * 0.55)));
    state.stuck = (el.scrollTop === before || el.scrollTop === state.lastTop) ? state.stuck + 1 : 0;
    state.lastTop = el.scrollTop;
    if (state.stuck >= 4 && el.scrollTop <= 1) { state.status = 'complete'; return; }
    state.timer = setTimeout(tick, 1200);
  }
  chrome.runtime.onMessage.addListener((msg, sender, respond) => {
    if (msg.type === 'START') {
      clearTimeout(state.timer); state.messages.clear(); state.errors = []; state.stuck = 0;
      state.cutoff = msg.cutoff || null; state.tabUrl = location.href; state.status = 'running'; tick();
    } else if (msg.type === 'PAUSE' && state.status === 'running') {
      clearTimeout(state.timer); state.status = 'paused';
    } else if (msg.type === 'RESUME' && state.status === 'paused') {
      state.status = 'running'; tick();
    } else if (msg.type === 'FINISH' && ['running', 'paused'].includes(state.status)) {
      clearTimeout(state.timer); state.status = 'complete';
    }
    respond(snapshot());
  });
  window.__discordEvidence = true;
})();
