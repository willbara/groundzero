// Thin fetch wrapper for the Groundzero API.
import { $ } from "./util.js";

async function call(method, url, body) {
  const r = await fetch(url, { method, headers: body === undefined ? {} : { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!r.ok) { let msg = r.statusText; try { msg = (await r.json()).detail || msg; } catch { /* not json */ } throw new Error(`${method} ${url}: ${r.status} ${msg}`); }
  return r.status === 204 ? null : r.json();
}
export const api = {
  get: url => call("GET", url),
  put: (url, body) => call("PUT", url, body),
  post: (url, body) => call("POST", url, body),
  del: url => call("DELETE", url),
};
