// Split mechanically from demo/app.js. Behaviour unchanged.
import { api } from "./api.js";
import { grain } from "./grain.js";
import { modelName } from "./render/common.js";
import { field } from "./render/settings.js";
import { toast } from "./ui.js";
import { $, durStr, fmt, hashStr, srand, toMin } from "./util.js";

export let D;

/* ── settings: stored on the server (GET/PUT /api/settings). Only the theme is cached locally, for no-flash paint. ── */
export const DEFAULTS = {
  theme: "dark", hue: 32, sat: 92, grain: 0.08, glow: 1,
  provider: "local", ollamaUrl: "http://example.lan:11434", model: "qwen3:4b", numCtx: 2048, trunc: 1000,
  apiProvider: "Anthropic", apiBase: "https://api.anthropic.com", apiModel: "claude-haiku-5-5",
  cutoff: 3, cap: 10, v: 2, gate: "normalized", showDropped: true,
  window: 72, sim: 0.78, embedder: "multilingual-e5-small", sanity: true, perFolder: true,
  reader: "Miniflux", readerUrl: "http://miniflux.lan:8080", fulltext: "reader", schedule: "Hourly", ntfy: "gz-digest",
  folderTones: {}, folderRules: {}, mute: [],
  sideCollapsed: false, syncRead: true, syncStars: true, ntfyChanges: true,
};
export const S = structuredClone(DEFAULTS);
export const SECRET = { apiKeySet: false };   // the key itself never reaches the browser
let saveT = 0, saving = null;
const settingsBody = () => Object.fromEntries(Object.keys(DEFAULTS).map(k => [k, S[k]]));
export const flushSettings = () => { clearTimeout(saveT); saving = api.put("/api/settings", settingsBody()).then(r => { SECRET.apiKeySet = !!r.api_key_set; }).catch(e => console.warn(e)); return saving; };
export const save = () => {
  try { localStorage.setItem("gz-theme", S.theme); } catch { /* private mode */ }
  clearTimeout(saveT); saveT = setTimeout(flushSettings, 300);
};
export const setApiKey = key => api.put("/api/settings", { apiKey: key }).then(r => { SECRET.apiKeySet = !!r.api_key_set; });

export let T0, NOW0;
export let clockOff = 0;
export const advanceClock = m => { clockOff += m; };
export const nowMin = () => NOW0 + clockOff + (performance.now() - T0) / 60000;
// The client keeps the demo's minute scale: minutes since local midnight of the digest day (D.day0, UTC).
export const isoMin = iso => (Date.parse(iso) - Date.parse(D.day0)) / 60000;
export const minIso = m => new Date(Date.parse(D.day0) + m * 60000).toISOString();

/* ── model ── */
export let FOLDERS = [], FEEDS = [];
export const FM = {}, FD = {};
export const toneOf = folder => S.folderTones[folder] || FM[folder]?.tone || "sky";
export const feedsIn = folder => FEEDS.filter(f => f.folder === folder);
export const typesIn = folder => [...new Set(feedsIn(folder).map(f => f.type))];
export const orderedFeeds = folder => { const t = typesIn(folder); return feedsIn(folder).sort((a, b) => t.indexOf(a.type) - t.indexOf(b.type) || a.idx - b.idx); };

export const stories = [], SM = {}, articles = [], held = [];
export function mkStory(id, folder, topic, facts) {
  const s = { id, folder, topic, facts, arts: [], feeds: new Set(), first: 1e9, last: 0, extracted: false, live: 0, tier: "C", indep: 0, copyOf: {}, leadId: null };
  stories.push(s); SM[id] = s; return s;
}
export function place(a) {
  let s = a.s && SM[a.s];
  if (!s) s = mkStory(a.s || "x" + a.id, FD[a.f].folder, null, null);
  a.story = s.id;
  s.arts.push(a); articles.push(a); s.feeds.add(a.f);
  s.first = Math.min(s.first, a.time); s.last = Math.max(s.last, a.time);
  return s;
}

// Word helpers stay client-side for presentation only ("distinct wording", compare view).
export const STOP = new Set("the a an of in on at to for and or as is are was be by with from after before over into its it this that his her their says say said what how why who will has have not new more than just".split(" "));
export const words = h => new Set((h.toLowerCase().match(/[a-z0-9][a-z0-9'’]+/g) || []).map(w => w.replace(/['’]s$/, "")).filter(w => w.length > 2 && !STOP.has(w)));
// The lead headline is chosen by the server (nearest the cluster centroid).
export function setTitle(s) {
  if (!s.arts.length) return;
  s.lead = s.arts.find(a => a.id === s.leadId) || s.arts[0]; s.title = s.lead.h;
  s.img = s.lead.img || s.arts.find(a => a.img)?.img || null;
}
export const live = () => stories.filter(s => s.arts.length);

/* ── server-owned values: independent sources, copies, tiers, post-gate facts, totals ── */
export const indep = s => s.arts.length ? s.indep : 0;
export const copyOf = s => s.copyOf || {};
export const ruleOf = (folder, k) => S.folderRules[folder]?.[k];
export const cutoffOf = folder => +ruleOf(folder, "cutoff") || S.cutoff;
export const modelFor = folder => S.provider === "local" ? (ruleOf(folder, "model") || S.model) : modelName();

export const rankCmp = (a, b) => indep(b) - indep(a) || b.feeds.size - a.feeds.size || a.first - b.first;
export const multi = folder => live().filter(s => indep(s) >= 2 && (!folder || s.folder === folder)).sort(rankCmp);
export const rankOf = s => multi(s.folder).indexOf(s) + 1;
export const llmOn = () => S.provider !== "off";
export function applyDerived(d) {
  stories.forEach(s => {
    const x = d.stories[s.id];
    if (x) Object.assign(s, { indep: x.indep, copyOf: x.copyOf, tier: x.tier, leadId: x.lead, facts: x.facts, extracted: x.extracted });
    else Object.assign(s, { indep: 0, copyOf: {}, tier: "C" });
    setTitle(s);
  });
  D.totals = d.totals;
}
// Re-read derived values as of the (demo) clock, e.g. after new articles or a settings change.
export async function syncDerived() {
  if (saving || saveT) await flushSettings();
  applyDerived(await api.get("/api/derived?asof=" + encodeURIComponent(minIso(nowMin()))));
}
export const showFacts = s => !!s.facts && (s.tier === "B" || s.extracted);
export const clusterId = s => "c-" + hashStr(s.id).toString(16).slice(0, 4);

/* ── facts arrive already checked by the server's support check; each row carries ok (quote found verbatim) ── */
export const factRows = s => { const f = s.facts; return [...f.shared, ...f.unique, ...f.claims, ...f.numbers.flatMap(n => n.vals)]; };
export function factStats(s) {
  if (!showFacts(s)) return { ok: 0, bad: 0, moved: 0, n: 0 };
  let ok = 0;
  factRows(s).forEach(r => { if (r.ok) ok += r.o.length; });
  return { ok, bad: s.facts.dropped.length, moved: s.facts.moved || 0, n: factRows(s).length };
}
export const totals = () => ({ ...D.totals });

/* ── run history (derived from today's data) and benchmark (illustrative) ── */
export const runs = [];
function buildRuns() {
  const t = totals();
  ["17:00", "16:00", "15:00", "14:00", "13:00", "12:00", "11:00", "10:00"].forEach((at, i) => {
    const k = 1 - i * 0.11;
    runs.push({ n: 318 - i, at, status: at === "11:00" ? "warn" : "ok", note: at === "11:00" ? "Ollama timeout on 1 cluster, retried" : "",
      newItems: articles.filter(a => a.time <= toMin(at) && a.time > toMin(at) - 60).length,
      stories: Math.max(1, Math.round(t.stories * k)), tierB: Math.max(1, Math.min(t.tierB, Math.round(t.tierB * k + .4))),
      facts: Math.round(t.ok * k), dropped: i ? Math.round(srand(at) * 2) : t.bad, model: i > 6 ? "gemma3:4b" : "qwen3:4b", prompt: i > 6 ? "v6" : "v7",
      dur: durStr(380 + srand(at + "d") * 400 + (6 - i) * 40) });
  });
}
export const BENCH = [
  { model: "qwen3:4b", verified: 91, facts: 4.2, sec: 21, ram: 4.1 },
  { model: "gemma3:4b", verified: 87, facts: 3.6, sec: 24, ram: 4.6 },
  { model: "phi4-mini", verified: 84, facts: 4.8, sec: 19, ram: 3.9 },
  { model: "llama3.2:3b", verified: 79, facts: 3.1, sec: 16, ram: 3.2 },
  { model: "qwen3:30b-a3b", verified: 95, facts: 4.6, sec: 34, ram: 19.5 },
];

/* ── ui state ── */
export const st = {};
const initSt = () => Object.assign(st, {
  view: "overview", scope: "all", sel: multi()[0]?.id, tab: "stories", filter: "all", reading: false,
  read: new Set(), open: new Set(), covTab: "sources", gateOpen: false, allHeads: false, distinct: false,
  cgN: 8, ovOpen: new Set(), seenAt: NOW0 - 135, showMuted: false, ftTest: null, hlGroup: "story", hlQ: "", hlQual: "all",
  wire: [], extracting: null, reveal: null, gpu: false,
  run: { active: false, stage: -1, prog: 0 }, log: [],
  lastRun: { n: runs[0].n, at: toMin(runs[0].at), maxArt: Math.max(...articles.map(a => a.id)) }, freshRun: false, conn: null,
});

export const VIEWS = [
  { id: "overview", name: "Overview", icon: "home", side: true },
  { id: "digest", name: "Daily digest", icon: "digest", side: true },
  { id: "blind", name: "Blindspots", icon: "blind", side: true },
  { id: "coverage", name: "Coverage grid", icon: "grid", side: true },
  { id: "headlines", name: "All headlines", icon: "list", side: true },
  { id: "saved", name: "Saved", icon: "bookmark", side: true },
  { id: "sources", name: "Sources", icon: "rss" },
  { id: "pipeline", name: "Pipeline", icon: "pipeline" },
];
export const hasSide = () => !!VIEWS.find(v => v.id === st.view)?.side;

/* scope from the folder sidebar */
export const scopeOf = () => { const [k, id] = st.scope.split(":"); return { k, id }; };
export function inScope(s) {
  const { k, id } = scopeOf();
  return k === "all" || (k === "folder" && s.folder === id) || (k === "feed" && s.feeds.has(id));
}
export const scopeFolders = () => { const { k, id } = scopeOf(); return k === "all" ? FOLDERS : k === "folder" ? [FM[id]] : [FM[FD[id].folder]]; };

/* ── bookmarks: individual RSS entries only, never grouped stories. Stored on the server. ── */
export let SAVED = [];
const savedItem = (a, savedAtMin) => ({ id: a.id, link: a.link, h: a.h, img: a.img, f: a.f, t: a.t, q: a.q, text: a.text, savedAt: fmt(savedAtMin) });
export const removeSaved = link => {
  const x = SAVED.find(y => y.link === link);
  SAVED = SAVED.filter(y => y.link !== link);
  if (x) api.del(`/api/bookmarks/${x.id}`).catch(e => console.warn(e));
};
export const isSaved = a => SAVED.some(x => x.link === a.link);

export function toggleSave(id) {
  const a = articles.find(x => x.id === id);
  if (!a) return false;
  if (isSaved(a)) removeSaved(a.link);
  else { SAVED.unshift(savedItem(a, nowMin())); api.put(`/api/bookmarks/${a.id}`).catch(e => console.warn(e)); }
  return isSaved(a);
}
export const markRead = (id, on = true) => (on ? api.post : api.del)(`/api/read/${encodeURIComponent(id)}`).catch(e => console.warn(e));
export const savedInScope = () => { const { k, id } = scopeOf(); return SAVED.filter(x => FD[x.f] && (k === "all" || (k === "folder" && FD[x.f].folder === id) || (k === "feed" && x.f === id))); };

export const editsOf = s => s.arts.filter(a => a.edits).flatMap(a => a.edits.map(e => ({ a, e })));

/* ── per-feed settings ── */
export const PAYWALL_HINT = new Set();   // demo stand-in for a test fetch that hits a subscribe wall (from the server)
// Per-feed fetch profile, stored on the feed (PATCH /api/feeds/{id}).
export const cfgOf = fid => ({ ua: "default", cond: true, interval: "inherit", ft: "reader", sel: "", paywall: "auto", tags: [], ...(FD[fid]?.cfg || {}) });
export const patchFeed = (fid, body) => api.patch(`/api/feeds/${encodeURIComponent(fid)}`, body).then(f => { Object.assign(FD[fid], { ...f, idx: FD[fid].idx }); return FD[fid]; });
export const setCfg = (fid, k, v) => { FD[fid].cfg = { ...cfgOf(fid), [k]: v }; return patchFeed(fid, { cfg: { [k]: v } }).catch(e => toast("rose", "alert", e.message)); };
// Feeds added or imported on the server join the client's lists.
export function addFeeds(list, folders = []) {
  folders.forEach(fo => { if (!FM[fo.id]) { fo.open = true; FOLDERS.push(fo); FM[fo.id] = fo; } });
  list.forEach(f => { if (!FD[f.id]) { f.idx = FEEDS.length; f.paused = !!f.paused; FEEDS.push(f); FD[f.id] = f; } });
}
export const paywalled = fid => { const c = cfgOf(fid); return c.paywall === "yes" || (c.paywall === "auto" && PAYWALL_HINT.has(fid)); };

/* ── mute words: muted stories still count everywhere, they're only collapsed in lists ── */
export const escRe = w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export const mutedBy = s => S.mute.find(w => s.arts.some(a => new RegExp(`\\b${escRe(w)}\\b`, "i").test(a.h)));

/* ── boot: the code the demo ran at load, in the same order ── */
export function init(data) {
  D = data;
  Object.assign(S, D.settings || {});
  ["folderTones", "folderRules"].forEach(k => { if (!S[k] || typeof S[k] !== "object" || Array.isArray(S[k])) S[k] = {}; });
  if (!Array.isArray(S.mute)) S.mute = [];
  SECRET.apiKeySet = !!D.api_key_set;
  (D.paywallHint || []).forEach(f => PAYWALL_HINT.add(f));
  T0 = performance.now(); NOW0 = isoMin(D.nowIso);
  FOLDERS = D.folders; FOLDERS.forEach(f => { FM[f.id] = f; f.open = true; });
  FEEDS = D.feeds; FEEDS.forEach((f, i) => { f.idx = i; f.paused = !!f.paused; FD[f.id] = f; });
  D.stories.forEach(r => mkStory(r.id, r.folder, r.topic, null));
  D.articles.forEach(a => {
    a.time = isoMin(a.at);
    if (a.ed) a.edits = a.ed.map(e => ({ field: e.field, was: e.was, now: e.now, at: isoMin(e.seen) }));
  });
  [...D.articles].sort((a, b) => a.time - b.time).forEach(a => { if (a.time > NOW0) held.push(a); else place(a); });
  (D.edits || []).forEach(e => held.push({ edit: e, time: isoMin(e.seenIso) }));
  applyDerived(D.derived);
  live().forEach(s => { s._srcPrev = { ...copyOf(s) }; });
  if (window.__probe) window.__GZ = { stories, SM, copyOf, indep };
  buildRuns();
  initSt();
  (D.read || []).forEach(id => st.read.add(id));
  st.read.add(st.sel);
  [...articles].sort((a, b) => b.time - a.time).slice(0, 8).forEach(a => st.wire.push({ a, sim: 0.8 + srand(a.id) * 0.13 }));
  const byId = Object.fromEntries(D.articles.map(a => [a.id, a]));
  SAVED = (D.bookmarks || []).filter(b => byId[b.id]).map(b => savedItem(byId[b.id], isoMin(b.savedAt)));
}
