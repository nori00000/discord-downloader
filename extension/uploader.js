// PUT transfer strategies. Presigned URL acquisition is injected once the server API is final.
var Uploader = (() => {
  function create({ mode = 'direct', request, fetcher = fetch, getPresignedPut } = {}) {
    return {
      async put({ path, kind, id, bytes, sha256, headers = {} }) {
        if (mode === 'direct') return request(path, 'PUT', bytes, { 'X-Content-SHA256': sha256, ...headers });
        if (mode !== 'presigned') throw new Error('알 수 없는 전송 방식');
        if (!getPresignedPut) throw new Error('Presigned URL 발급 규격이 준비되지 않았습니다.');
        const grant = await getPresignedPut({ kind, id, sha256, bytes: bytes.length });
        if (!grant?.url || grant.expected_sha256 !== sha256) throw new Error('Presigned URL 해시가 일치하지 않습니다.');
        const response = await fetcher(grant.url, { method: 'PUT', body: bytes, credentials: 'omit', redirect: 'error',
          headers: grant.headers || {} });
        if (!response.ok) throw new Error('Presigned PUT 실패: HTTP ' + response.status);
        // R2's 2xx acknowledges bytes, not the server-side hash. Upload.run verifies GET status.
        return { pending_server_hash: true };
      }
    };
  }
  return { create };
})();
