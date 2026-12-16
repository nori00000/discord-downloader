chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message.type !== 'FETCH_ATTACHMENT') return;
  (async () => {
    try {
      const u = new URL(message.url);
      if (!['cdn.discordapp.com', 'media.discordapp.net'].includes(u.hostname) || !u.pathname.startsWith('/attachments/')) throw new Error('허용되지 않은 첨부 URL');
      const response = await fetch(u.href, { credentials: 'omit', redirect: 'error' });
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const bytes = new Uint8Array(await response.arrayBuffer());
      if (bytes.length > 25 * 1024 * 1024) { respond({ ok: false, code: 'TOO_LARGE', error: '첨부 파일 25MB 초과' }); return; }
      let binary = '';
      for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
      respond({ ok: true, data: btoa(binary) });
    } catch (error) { respond({ ok: false, error: String(error.message || error) }); }
  })();
  return true;
});
