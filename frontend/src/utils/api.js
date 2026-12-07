export async function apiRequest(path, data, tokenRef, { raw = false, extraHeaders = {}, fetchOptions = {} } = {}) {
  const send = () =>
    fetch(path, {
      method: 'POST',
      headers: {
        'X-Local-Token': tokenRef.current || '',
        'Content-Type': raw ? 'application/octet-stream' : 'application/json',
        ...extraHeaders,
      },
      body: raw ? data : JSON.stringify(data),
      ...fetchOptions,
    });

  let response = await send();
  if (response.status === 403) {
    const refreshed = await fetch('/api/schema');
    if (refreshed.ok) {
      const nextSchema = await refreshed.json();
      tokenRef.current = nextSchema.token;
      response = await send();
    }
  }
  if (!response.ok) {
    let detail;
    try {
      detail = await response.json();
    } catch {
      detail = { error: '本地服务暂时无法处理请求' };
    }
    const error = new Error(detail.error || '处理失败');
    Object.assign(error, detail, { status: response.status });
    throw error;
  }
  return response;
}
