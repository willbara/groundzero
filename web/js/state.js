// Split mechanically from demo/app.js. Behaviour unchanged.
import { grain } from "./grain.js";
import { modelName } from "./render/common.js";
import { $, durStr, fmt, hashStr, srand, toMin } from "./util.js";

export let D;

/* ── settings ── */
export const DEFAULTS = {
  theme: "dark", hue: 32, sat: 92, grain: 0.08, glow: 1,
  provider: "local", ollamaUrl: "http://example.lan:11434", model: "qwen3:4b", numCtx: 2048, trunc: 1000,
  apiProvider: "Anthropic", apiBase: "https://api.anthropic.com", apiKey: "", apiModel: "claude-haiku-5-5",
  cutoff: 3, cap: 10, v: 2, gate: "normalized", showDropped: true,
  window: 72, sim: 0.78, embedder: "multilingual-e5-small", sanity: true, perFolder: true,
  reader: "Miniflux", readerUrl: "http://miniflux.lan:8080", fulltext: "reader", schedule: "Hourly", ntfy: "gz-digest",
  folderTones: {}, folderRules: {}, feedCfg: {}, mute: [],
  sideCollapsed: false, syncRead: true, syncStars: true, ntfyChanges: true,
};
export const S = structuredClone(DEFAULTS);
try { Object.assign(S, JSON.parse(localStorage.getItem("gz-settings") || "{}")); } catch { /* private mode */ }
["folderTones", "folderRules", "feedCfg"].forEach(k => { if (!S[k] || typeof S[k] !== "object" || Array.isArray(S[k])) S[k] = {}; });
if (!Array.isArray(S.mute)) S.mute = [];
if (S.v !== 2) { S.cutoff = 3; S.v = 2; }   // cutoff now counts independent sources
export const save = () => { try { localStorage.setItem("gz-settings", JSON.stringify(S)); } catch { /* ignore */ } };

export let T0, NOW0;
export let clockOff = 0;
export const advanceClock = m => { clockOff += m; };
export const nowMin = () => NOW0 + clockOff + (performance.now() - T0) / 60000;

/* ── model ── */
export let FOLDERS = [], FEEDS = [];
export const FM = {}, FD = {};
export const toneOf = folder => S.folderTones[folder] || FM[folder]?.tone || "sky";
export const feedsIn = folder => FEEDS.filter(f => f.folder === folder);
export const typesIn = folder => [...new Set(feedsIn(folder).map(f => f.type))];
export const orderedFeeds = folder => { const t = typesIn(folder); return feedsIn(folder).sort((a, b) => t.indexOf(a.type) - t.indexOf(b.type) || a.idx - b.idx); };

export const stories = [], SM = {}, articles = [], held = [];
export function mkStory(id, folder, topic, facts) {
  const s = { id, folder, topic, facts, arts: [], feeds: new Set(), first: 1e9, last: 0, extracted: false, live: 0, tier: "C" };
  stories.push(s); SM[id] = s; return s;
}
export function place(a) {
  let s = a.s && SM[a.s];
  if (!s) s = mkStory("x" + a.id, FD[a.f].folder, null, null);
  a.story = s.id;
  s.arts.push(a); articles.push(a); s.feeds.add(a.f);
  s.first = Math.min(s.first, a.time); s.last = Math.max(s.last, a.time);
  return s;
}

// Headline nearest the cluster centroid, approximated by word overlap with the other headlines.
export const STOP = new Set("the a an of in on at to for and or as is are was be by with from after before over into its it this that his her their says say said what how why who will has have not new more than just".split(" "));
export const words = h => new Set((h.toLowerCase().match(/[a-z0-9][a-z0-9'’]+/g) || []).map(w => w.replace(/['’]s$/, "")).filter(w => w.length > 2 && !STOP.has(w)));
export function setTitle(s) {
  if (!s.arts.length) return;
  const ws = s.arts.map(a => words(a.h));
  let best = 0, bestScore = -1;
  s.arts.forEach((a, i) => {
    let sc = 0; ws.forEach((w, j) => { if (j !== i) w.forEach(x => { if (ws[i].has(x)) sc++; }); });
    sc /= Math.sqrt(Math.max(1, ws[i].size));
    if (sc > bestScore) { best = i; bestScore = sc; }
  });
  s.lead = s.arts[best]; s.title = s.lead.h;
  s.img = s.lead.img || s.arts.find(a => a.img)?.img || null;
}
export const live = () => stories.filter(s => s.arts.length);

/* ── independent sources: a syndicated copy counts once (no LLM; word-trigram overlap) ── */
export const tri = t => { const w = String(t || "").toLowerCase().match(/[a-z0-9]+/g) || [], o = new Set(); for (let i = 0; i + 2 < w.length; i++) o.add(w[i] + " " + w[i + 1] + " " + w[i + 2]); return o; };
export const overlap = (A, B) => { if (!A.size || !B.size) return 0; let n = 0; A.forEach(x => { if (B.has(x)) n++; }); return n / Math.min(A.size, B.size); };
export const isCopy = (a, b) => { const h = overlap(tri(a.h), tri(b.h)), t = overlap(tri(a.h + " " + a.text), tri(b.h + " " + b.text)); return (h >= 0.9 && t >= 0.35) || t >= 0.6; };
export function sourcesOf(s) {
  const key = s.arts.length + ":" + s.arts.reduce((n, a) => n + a.h.length + a.text.length, 0);
  if (s._src && s._src.key === key) return s._src;
  const arts = [...s.arts].sort((a, b) => a.time - b.time || a.id - b.id), order = [...new Set(arts.map(a => a.f))], copyOf = {};
  order.forEach((f, i) => {
    const earlier = arts.filter(b => order.indexOf(b.f) < i && !copyOf[b.f]);
    let from = null;
    const all = arts.filter(a => a.f === f).every(a => { const b = earlier.find(b => b.time <= a.time && isCopy(a, b)); if (b) from = b.f; return !!b; });
    if (all && from) copyOf[f] = from;
  });
  order.filter(w => FD[w].type === "Wire").forEach(w => {
    delete copyOf[w];
    const wa = arts.filter(a => a.f === w);
    order.forEach(f => {
      if (f === w || FD[f].type === "Wire") return;
      if (arts.filter(a => a.f === f).every(a => wa.some(b => isCopy(a, b)))) copyOf[f] = w;
    });
    Object.keys(copyOf).forEach(f => { if (copyOf[copyOf[f]] === w) copyOf[f] = w; });
  });
  return (s._src = { key, copyOf, indep: order.length - Object.keys(copyOf).length });
}
export const indep = s => s.arts.length ? sourcesOf(s).indep : 0;
export const ruleOf = (folder, k) => S.folderRules[folder]?.[k];
export const cutoffOf = folder => +ruleOf(folder, "cutoff") || S.cutoff;
export const modelFor = folder => S.provider === "local" ? (ruleOf(folder, "model") || S.model) : modelName();

export const rankCmp = (a, b) => indep(b) - indep(a) || b.feeds.size - a.feeds.size || a.first - b.first;
export const multi = folder => live().filter(s => indep(s) >= 2 && (!folder || s.folder === folder)).sort(rankCmp);
export const rankOf = s => multi(s.folder).indexOf(s) + 1;
export const llmOn = () => S.provider !== "off";
export function assignTiers() {
  let used = 0;
  stories.forEach(s => { s.tier = indep(s) >= 2 ? "A" : "C"; });
  if (!llmOn()) return;
  live().filter(s => s.facts && indep(s) >= cutoffOf(s.folder)).sort(rankCmp).forEach(s => { if (used < S.cap) { s.tier = "B"; used++; } });
}
export const showFacts = s => !!s.facts && (s.tier === "B" || s.extracted);
export const clusterId = s => "c-" + hashStr(s.id).toString(16).slice(0, 4);

/* ── the verification gate ── */
export const norm = t => S.gate === "strict" ? t : t.replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/\s+/g, " ").toLowerCase();
export const storedText = (s, fid) => s.arts.filter(a => a.f === fid).map(a => a.h + "\n\n" + a.text).join("\n\n");
export const verify = (s, q) => { const t = storedText(s, q.o); return !!t && norm(t).includes(norm(q.t)); };
export const factRows = s => { const f = s.facts; return [...f.shared, ...f.unique, ...f.claims, ...f.numbers.flatMap(n => n.vals)]; };
/* ── support check: the quote must exist, carry the fact's numbers, and keep its attribution (no LLM) ── */
export const NUMW = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, twenty: 20, hundred: 100 };
export function numsIn(t, aIsOne) {
  t = String(t).toLowerCase().replace(/(\d),(\d)/g, "$1$2");
  const out = new Set(t.match(/\d+(?:\.\d+)?/g) || []);
  Object.entries(NUMW).forEach(([w, v]) => { if (new RegExp(`\\b${w}\\b`).test(t)) out.add(String(v)); });
  if (aIsOne && /\b(a|an)\b/.test(t)) out.add("1");
  return out;
}
export const CUE_NEAR = /\b(said|says|say|claim(?:ed|ing|s)?|told|alleg(?:ed|es))\b/i, CUE_SENT = /\baccording to\b/i;
export function around(s, q) {
  const T = storedText(s, q.o), i = T.toLowerCase().indexOf(q.t.toLowerCase());
  if (i < 0) return null;
  const j = i + q.t.length;
  let a = i; while (a > 0 && !/[.!?\n]/.test(T[a - 1])) a--;
  let b = j; while (b < T.length && !/[.!?\n]/.test(T[b])) b++;
  return { sentence: T.slice(a, b + 1).trim(), near: T.slice(Math.max(a, i - 60), Math.min(b, j + 40)) };
}
export function speaker(sent) {
  const m = sent.match(/according to ((?:[A-Z][\w.’'-]*\s?){1,5})/) || sent.match(/((?:[A-Z][\w.’'-]*\s){1,5})(?:said|says|told)\b/);
  return m ? m[1].trim().replace(/[.,]$/, "") : "Unnamed source";
}
export function supportCheck(s) {
  const f = s.facts; if (!f || f.checked) return;
  f.checked = true; f.moved = 0;
  f.dropped = f.dropped.map(d => ({ why: "missing", ...d }));
  const keep = (r, kind) => {
    const text = r.t || r.v, ctx = around(s, r.q);
    if (!ctx) { f.dropped.push({ t: text, o: r.q.o, q: r.q, why: "missing", closest: "", sim: 0 }); return false; }
    const have = numsIn(r.q.t, kind === "fig"), miss = [...numsIn(text, kind === "fig")].filter(n => !have.has(n));
    if (miss.length) { f.dropped.push({ t: text, o: r.q.o, q: r.q, why: "numbers", miss, have: [...have] }); return false; }
    if ((kind === "shared" || kind === "unique") && !CUE_NEAR.test(text) && !CUE_SENT.test(text) && (CUE_NEAR.test(ctx.near) || CUE_SENT.test(ctx.sentence))) {
      f.claims.push({ who: speaker(ctx.sentence), t: text, kind: "attributed", o: r.o, q: r.q, moved: kind, sentence: ctx.sentence });
      f.moved++; return false;
    }
    return true;
  };
  f.shared = f.shared.filter(r => keep(r, "shared"));
  f.unique = f.unique.filter(r => keep(r, "unique"));
  f.claims = f.claims.filter(r => r.moved || keep(r, "claim"));
  f.numbers.forEach(n => { n.vals = n.vals.filter(v => keep(v, "fig")); });
  f.numbers = f.numbers.filter(n => n.vals.length >= 2);
}
export function factStats(s) {
  if (!showFacts(s)) return { ok: 0, bad: 0, moved: 0, n: 0 };
  let ok = 0;
  factRows(s).forEach(r => { if (verify(s, r.q)) ok += r.o.length; });
  return { ok, bad: s.facts.dropped.length, moved: s.facts.moved || 0, n: factRows(s).length };
}
export function totals() {
  let ok = 0, bad = 0, moved = 0;
  stories.forEach(s => { const f = factStats(s); ok += f.ok; bad += f.bad; moved += f.moved; });
  return {
    arts: articles.length, stories: live().length, ok, bad, moved,
    copies: live().reduce((n, s) => n + Object.keys(sourcesOf(s).copyOf).length, 0),
    edits: articles.reduce((n, a) => n + (a.edits ? a.edits.length : 0), 0),
    healthy: FEEDS.filter(f => f.health === "ok").length,
    tierB: stories.filter(s => s.tier === "B").length,
    differ: stories.filter(showFacts).reduce((n, s) => n + s.facts.numbers.length, 0),
  };
}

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

/* ── bookmarks: individual RSS entries only, never grouped stories. Kept in this browser. ── */
export let SAVED = [];
export const removeSaved = link => { SAVED = SAVED.filter(x => x.link !== link); };
export const persistSaved = () => { try { localStorage.setItem("gz-saved", JSON.stringify(SAVED)); } catch { /* ignore */ } };
export const isSaved = a => SAVED.some(x => x.link === a.link);

export function toggleSave(id) {
  const a = articles.find(x => x.id === id);
  if (!a) return false;
  if (isSaved(a)) SAVED = SAVED.filter(x => x.link !== a.link);
  else SAVED.unshift({ link: a.link, h: a.h, img: a.img, f: a.f, t: a.t, q: a.q, text: a.text, savedAt: fmt(nowMin()) });
  persistSaved();
  return isSaved(a);
}
export const savedInScope = () => { const { k, id } = scopeOf(); return SAVED.filter(x => FD[x.f] && (k === "all" || (k === "folder" && FD[x.f].folder === id) || (k === "feed" && x.f === id))); };

export const editsOf = s => s.arts.filter(a => a.edits).flatMap(a => a.edits.map(e => ({ a, e })));

/* ── per-feed settings ── */
export const PAYWALL_HINT = new Set(["nyt", "wsj", "wapo", "atlantic"]);   // demo stand-in for a test fetch that hits a subscribe wall
export const FEED_DEFAULTS = { guardianworld: { ua: "reader" }, guardianprivacy: { ua: "reader" } };
export const cfgOf = fid => ({ ua: "default", cond: true, interval: "inherit", ft: "reader", sel: "", paywall: "auto", tags: [], ...(FEED_DEFAULTS[fid] || {}), ...(S.feedCfg[fid] || {}) });
export const setCfg = (fid, k, v) => { S.feedCfg[fid] = { ...(S.feedCfg[fid] || {}), [k]: v }; save(); };
export const paywalled = fid => { const c = cfgOf(fid); return c.paywall === "yes" || (c.paywall === "auto" && PAYWALL_HINT.has(fid)); };

/* ── mute words: muted stories still count everywhere, they're only collapsed in lists ── */
export const escRe = w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export const mutedBy = s => S.mute.find(w => s.arts.some(a => new RegExp(`\\b${escRe(w)}\\b`, "i").test(a.h)));

/* ── boot: the code the demo ran at load, in the same order ── */
export function init(data) {
  D = data;
  T0 = performance.now(); NOW0 = toMin(D.now);
  FOLDERS = D.folders; FOLDERS.forEach(f => { FM[f.id] = f; f.open = true; });
  FEEDS = D.feeds; FEEDS.forEach((f, i) => { f.idx = i; f.paused = false; FD[f.id] = f; });
  D.stories.forEach(r => mkStory(r.id, r.folder, r.topic, r.facts || null));
  D.articles.forEach(a => { a.time = toMin(a.t); });
  [...D.articles].sort((a, b) => a.time - b.time).forEach(a => { if (a.time > NOW0) held.push(a); else place(a); });
  (D.edits || []).forEach(e => held.push({ edit: e, time: toMin(e.seen) }));
  stories.forEach(setTitle);
  assignTiers();
  stories.forEach(s => { if (s.facts) supportCheck(s); });
  live().forEach(s => { s._srcPrev = { ...sourcesOf(s).copyOf }; });
  if (window.__probe) window.__GZ = { stories, SM, sourcesOf, indep };
  buildRuns();
  initSt();
  st.read.add(st.sel);
  [...articles].sort((a, b) => b.time - a.time).slice(0, 8).forEach(a => st.wire.push({ a, sim: 0.8 + srand(a.id) * 0.13 }));
  try { SAVED = JSON.parse(localStorage.getItem("gz-saved") || "[]"); } catch { /* private mode */ }
}
