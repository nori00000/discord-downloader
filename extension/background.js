chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message.type !== 'FETCH_ATTACHMENT') return;
  (async () => {
    try {
      const u = new URL(message.url);
      if (!['cdn.discordapp.com', 'media.discordapp.net'].includes(u.hostname) || !u.pathname.startsWith('/attachments/')) throw new Error('허용되지 않은 첨부 URL');
      const response = await fetch(u.href, { credentials: 'omit', redirect: 'error' });
      if (!response.ok) { respond({ ok: false, code: 'UNAVAILABLE', error: 'HTTP ' + response.status }); return; }
      const limit = 524_288_000;
      if (Number(response.headers.get('Content-Length')) > limit) {
        respond({ ok: false, code: 'TOO_LARGE', error: '첨부가 이용권 전체 용량 500MB를 초과합니다.' }); return;
      }
      const reader = response.body.getReader(), chunks = []; let size = 0;
      while (true) {
        const { done, value } = await reader.read(); if (done) break;
        size += value.length;
        if (size > limit) { await reader.cancel(); respond({ ok: false, code: 'TOO_LARGE', error: '첨부가 이용권 전체 용량 500MB를 초과합니다.' }); return; }
        chunks.push(value);
      }
      const bytes = new Uint8Array(size); let offset = 0;
      for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
      let binary = '';
      for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
      respond({ ok: true, data: btoa(binary) });
    } catch (error) { respond({ ok: false, error: String(error.message || error) }); }
  })();
  return true;
});
