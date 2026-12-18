// PUT transfer strategies. Presigned URL acquisition is injected once the server API is final.
var Uploader = (() => {
  function create({ mode = 'server', request, fetcher = fetch, getPresignedPut, confirmPath } = {}) {
    return {
      async put({ path, kind, id, bytes, sha256, headers = {} }) {
        if (mode === 'server') return request(path, 'PUT', bytes, { 'X-Content-SHA256': sha256, ...headers });
        if (mode !== 'presigned') throw new Error('알 수 없는 전송 방식');
        if (!getPresignedPut) throw new Error('Presigned URL 발급 규격이 준비되지 않았습니다.');
        const grant = await getPresignedPut({ kind, id, sha256, bytes: bytes.length, path, headers });
        if (!grant?.upload_url || grant.method !== 'PUT') throw new Error('Presigned URL 발급 응답을 확인할 수 없습니다.');
        const uploadUrl = new URL(grant.upload_url);
        if (uploadUrl.protocol !== 'https:' || uploadUrl.username || uploadUrl.password || !grant.upload_origin || uploadUrl.origin !== grant.upload_origin) {
          throw new Error('Presigned 업로드 도메인 확인에 실패했습니다.');
        }
        let response;
        try { response = await fetcher(uploadUrl.href, { method: grant.method, body: bytes, credentials: 'omit', redirect: 'error',
          headers: grant.headers || {} }); }
        catch (error) { error.retryable = true; throw error; }
        if (!response.ok) throw new Error('Presigned PUT 실패: HTTP ' + response.status);
        const identity = kind === 'chunk' ? { kind, seq: id } : { kind, attachment_id: id };
        return request(confirmPath, 'POST', JSON.stringify({ ...identity, sha256, bytes: bytes.length }),
          { 'Content-Type': 'application/json' });
      }
    };
  }
  return { create };
})();
