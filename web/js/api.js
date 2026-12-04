// Thin fetch wrapper for the Groundzero API.

async function call(method, url, body, { keepalive = false } = {}) {
  const r = await fetch(url, { method, keepalive, headers: body === undefined ? {} : { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!r.ok) { let msg = r.statusText; try { msg = (await r.json()).detail || msg; } catch { /* not json */ } throw new Error(`${method} ${url}: ${r.status} ${msg}`); }
  return r.status === 204 ? null : r.json();
}
export const api = {
  get: url => call("GET", url),
  put: (url, body, options) => call("PUT", url, body, options),
  post: (url, body) => call("POST", url, body),
  patch: (url, body) => call("PATCH", url, body),
  postRaw: (url, text, type) => fetch(url, { method: "POST", headers: { "Content-Type": type }, body: text }).then(async r => { const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.detail || r.statusText); return j; }),
  del: url => call("DELETE", url),
};
