(() => {
  if (window.__discordEvidence) return;
  const target = () => {
    const match = location.pathname.match(/^\/channels\/([^/]+)\/([^/]+)/);
    return match ? match[1] + '/' + match[2] : null;
  };
  const state = { status: 'idle', messages: new Map(), messageBytes: new Map(), byteEstimate: 0, errors: [], warnings: [], cutoff: null,
    timer: null, topTicks: 0, lastCount: 0, tabUrl: null, target: null, revision: 0 };
  const txt = node => node?.textContent?.trim() || '';
  const kstDay = iso => iso && !Number.isNaN(Date.parse(iso))
    ? new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(iso)) : null;
  const kst = iso => iso && !Number.isNaN(Date.parse(iso))
    ? new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul', dateStyle: 'short', timeStyle: 'medium' }).format(new Date(iso)) + ' KST' : null;
  function fail(message) { clearTimeout(state.timer); state.status = 'error'; if (!state.errors.includes(message)) state.errors.push(message); }
  function sameTarget() {
    if (state.target && target() !== state.target) { fail('수집 중 채널 또는 DM이 바뀌었습니다. 혼합을 막기 위해 중단했습니다.'); return false; }
    return true;
  }
  function scroller() {
    let node = document.querySelector(SELECTORS.scroller);
    while (node && node !== document.body) {
      if (node.scrollHeight > node.clientHeight + 8) return node;
      node = node.parentElement;
    }
    return document.querySelector(SELECTORS.scroller);
  }
  function canonical(raw) {
    try { const u = new URL(raw, location.href);
      if (!['cdn.discordapp.com', 'media.discordapp.net'].includes(u.hostname) || !u.pathname.startsWith('/attachments/')) return null;
      return 'https://cdn.discordapp.com' + u.pathname;
    } catch { return null; }
  }
  function attachments(node) {
    const found = new Map();
    // A direct link usually points to the original. An image preview is fallback only.
    for (const selector of [SELECTORS.attachment, SELECTORS.image]) {
      for (const el of node.querySelectorAll(selector)) {
        const raw = el.getAttribute('href') || el.getAttribute('src'), key = canonical(raw);
        if (!key || found.has(key)) continue;
        const source = new URL(raw, location.href);
        if (selector === SELECTORS.image) {
          source.hostname = 'cdn.discordapp.com';
          for (const param of ['width', 'height', 'quality', 'format']) source.searchParams.delete(param);
        }
        found.set(key, { url: source.href, canonical_url: key,
          filename: decodeURIComponent(source.pathname.split('/').pop() || 'attachment') });
      }
    }
    return [...found.values()];
  }
  function collect() {
    if (!sameTarget()) return;
    const expectedChannel = (state.target || target())?.split('/')[1];
    let lastAuthor = null;
    for (const node of document.querySelectorAll(SELECTORS.message)) {
      const match = node.id.match(/^chat-messages-(?:(\d+)-)?(\d+)$/);
      if (!match || (match[1] && match[1] !== expectedChannel)) continue;
      const id = match[2], time = node.querySelector(SELECTORS.time)?.getAttribute('datetime') || null;
      const authorEl = node.querySelector(SELECTORS.author), reply = node.querySelector(SELECTORS.reply);
      const author = authorEl ? { display_name: txt(authorEl) || null,
        id: node.getAttribute('data-author-id') || authorEl.getAttribute('data-user-id') || null } : lastAuthor;
      if (author) lastAuthor = author;
      const previous = state.messages.get(id);
      const item = { id, author: author || previous?.author || { display_name: null, id: null },
        datetime: time || previous?.datetime || null, datetime_kst: kst(time || previous?.datetime),
        content: txt(node.querySelector(SELECTORS.body)),
        reply_to: reply ? { message_id: reply.getAttribute('data-message-id') || null, text: txt(reply) } : null,
        edited: Boolean(node.querySelector(SELECTORS.edited)), attachments: attachments(node) };
      const size = new TextEncoder().encode(JSON.stringify(item)).length;
      const estimate = state.byteEstimate - (state.messageBytes.get(id) || 0) + size;
      if (estimate > 524288000) { fail('500MB를 넘습니다. 미리 알려 드립니다. 수집을 멈췄습니다.'); return; }
      state.messageBytes.set(id, size); state.byteEstimate = estimate; state.messages.set(id, item);
    }
  }
  function snapshot() {
    collect();
    const parts = (state.target || '').split('/');
    const messages = [...state.messages.values()].filter(m => !state.cutoff || (kstDay(m.datetime) && kstDay(m.datetime) >= state.cutoff)).sort((a, b) =>
      (a.datetime || '').localeCompare(b.datetime || '') || a.id.localeCompare(b.id));
    return { status: state.status, messages, errors: [...state.errors], warnings: [...state.warnings], bytes_collected: state.byteEstimate,
      page_url: state.tabUrl, guild: { id: parts[0] && parts[0] !== '@me' ? parts[0] : null, name: null },
      channel: { id: parts[1] || null, name: null }, cutoff: state.cutoff, selector_version: SELECTOR_VERSION };
  }
  function tick() {
    if (state.status !== 'running' || !sameTarget()) return;
    collect();
    if (state.status !== 'running') return;
    const el = scroller();
    if (!el) { fail('화면 구조를 못 읽음: 메시지 스크롤 영역이 없습니다.'); return; }
    if (state.cutoff) {
      const days = [...state.messages.values()].map(m => kstDay(m.datetime)).filter(Boolean);
      if (days.some(day => day < state.cutoff)) { state.status = 'complete'; state.warnings.push('선택한 날짜의 전날까지 확인했습니다.'); return; }
    }
    if (document.querySelector(SELECTORS.beginning)) {
      if (!state.messages.size) fail('화면 구조를 못 읽음: 메시지 0건입니다.');
      else state.status = 'complete';
      return;
    }
    const before = el.scrollTop;
    // Discord virtualizes older messages; small overlap prevents skipping rows as
    // the mounted DOM window is recycled between scroll events.
    el.scrollTop = Math.max(0, before - Math.max(48, Math.min(120, el.clientHeight * 0.25)));
    state.topTicks = el.scrollTop <= 1 && state.messages.size === state.lastCount ? state.topTicks + 1 : 0;
    state.lastCount = state.messages.size;
    if (state.topTicks >= 8) {
      if (!state.messages.size) fail('화면 구조를 못 읽음: 메시지 0건입니다.');
      else { state.status = 'paused'; state.warnings.push('화면 상단에서 더 읽지 못했습니다. 과거 메시지 로딩을 확인한 뒤 현재까지 업로드하거나 재개하세요.'); }
      return;
    }
    state.timer = setTimeout(tick, 1200);
  }
  chrome.runtime.onMessage.addListener((msg, sender, respond) => {
    if (msg.type === 'START') {
      clearTimeout(state.timer); state.messages.clear(); state.messageBytes.clear(); state.byteEstimate = 0; state.errors = []; state.warnings = []; state.topTicks = 0;
      state.cutoff = msg.cutoff || null; state.target = target(); state.tabUrl = location.origin + location.pathname;
      if (!state.target) fail('채널 또는 DM을 먼저 여세요.');
      else { state.status = 'running'; tick(); }
    } else if (msg.type === 'PAUSE' && state.status === 'running') {
      clearTimeout(state.timer); state.status = 'paused';
    } else if (msg.type === 'RESUME' && state.status === 'paused' && sameTarget()) {
      state.status = 'running'; state.topTicks = 0; tick();
    } else if (msg.type === 'FINISH' && ['running', 'paused'].includes(state.status)) {
      clearTimeout(state.timer); collect();
      if (!state.messages.size) fail('화면 구조를 못 읽음: 메시지 0건이라 업로드하지 않았습니다.');
      else state.status = 'complete';
    }
    respond(snapshot());
  });
  window.addEventListener('popstate', sameTarget);
  setInterval(() => { if (['running', 'paused', 'complete'].includes(state.status)) sameTarget(); }, 250);
  window.__discordEvidence = true;
})();
