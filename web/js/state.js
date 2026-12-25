// Client state. Derived values, runs and settings now come from the server.
import { api } from "./api.js";
import { modelName } from "./render/common.js";
import { toast } from "./ui.js";
import { $, CLOCK, span } from "./util.js";

export let D;
export const STATE_URL = "/api/state?defer_previews=true";

/* ── settings: SQLite is the source of truth. The tab holds changes until the server acknowledges them. ── */
export const DEFAULTS = {
  theme: "dark", clock: "24h", displayTz: "", hue: 32, sat: 92, glow: 1,
  readerSize: "standard", uiScale: 100, readFont: "serif", readLeading: "standard",
  readWidth: "standard", paraGap: "standard", listDensity: "comfortable", uiFont: "sans", headFont: "serif",
  provider: "local", trunc: 1500, apiTokens: 500000,
  minSources: 5, ovTop: 10, ovRank: "trending", storyStaleAfter: 72, digestSort: "outlets", cutoff: 5, cap: 10, v: 2, gate: "normalized", showDropped: true,
  coverageSort: "outlets", coverageMinSources: 0, coverageSources: {},
  developerTools: false,
  summaryStyle: "written",
  mySources: [],
  window: 72, keepSaved: true, deleteAfter: 0, furnitureDays: 14, sim: 0.922, embedder: "multilingual-e5-small", sanity: true,
  reader: "Built-in", readerUrl: "", fulltext: "own", schedule: "Hourly", extractEvery: "Every 3 hours",
  fetchTimeout: 0, fetchTotal: 0, fetchPerHost: 0, fetchGap: 0, fetchPages: 0, fetchImages: 0,
  headlineImages: true, staleAfter: 48,
  folderTones: {}, folderRules: {}, mute: [],
  muteStories: [], muteMode: "fold", alerts: [], alertMin: 3, alertDesktop: false, follow: [], chatServer: "always", backupEvery: "Daily", backupAt: "03:30", backupKeep: 7, backupDir: "",
  folderOrder: [],
  sideCollapsed: false, syncRead: true, syncStars: true,
};
export const S = structuredClone(DEFAULTS);
const SETTINGS_URL = "/api/settings", PENDING_KEY = "gz-pending-settings";
const settingKeys = Object.keys(DEFAULTS);
const settingsSnapshot = () => Object.fromEntries(settingKeys.map(key => [key, JSON.stringify(S[key])]));
const pendingSettings = {};
let lastSettings = settingsSnapshot(), saveT = 0, saving = null;

function cacheTheme() {
  try { localStorage.setItem("gz-theme", S.theme); } catch { /* private mode */ }
}
function cachePendingSettings() {
  try {
    if (Object.keys(pendingSettings).length) sessionStorage.setItem(PENDING_KEY, JSON.stringify(pendingSettings));
    else sessionStorage.removeItem(PENDING_KEY);
  } catch { /* storage unavailable */ }
}
export function save({ also = [] } = {}) {
  const current = settingsSnapshot();
  // Send only local edits, since another tab may have saved different settings. A reset also sends what it put back.
  for (const key of settingKeys) {
    if (also.includes(key) || current[key] !== lastSettings[key]) pendingSettings[key] = structuredClone(S[key]);
  }
  lastSettings = current;
  cacheTheme();
  cachePendingSettings();
  clearTimeout(saveT);
  saveT = setTimeout(flushSettings, 300);
}
export function flushSettings({ keepalive = false } = {}) {
  clearTimeout(saveT);
  if (saving) return saving;
  if (!Object.keys(pendingSettings).length) return Promise.resolve(true);
  saving = (async () => {
    try {
      while (Object.keys(pendingSettings).length) {
        const patch = { ...pendingSettings };
        await api.put(SETTINGS_URL, patch, { keepalive });
        // A control may have changed again while the write was in flight.
        for (const key of Object.keys(patch)) {
          if (Object.is(pendingSettings[key], patch[key])) delete pendingSettings[key];
        }
        cachePendingSettings();
      }
      return true;
    } catch (e) {
      // A value the server refuses would stay pending and block every later save: drop those keys, one at a time.
      const refused = [];
      if (/: 422 /.test(e.message)) {
        for (const key of Object.keys(pendingSettings)) {
          const value = pendingSettings[key];
          try { await api.put(SETTINGS_URL, { [key]: value }); }
          catch (err) { if (/: 422 /.test(err.message)) refused.push(key); else break; }
          // a control may have changed again while this was in flight: keep the newer value pending
          if (Object.is(pendingSettings[key], value)) delete pendingSettings[key];
        }
        cachePendingSettings();
      }
      toast("rose", "alert", refused.length ? `Not saved: ${refused.join(", ")}. ${e.message}` : `Could not save settings. ${e.message}`);
      return false;
    } finally { saving = null; }
  })();
  return saving;
}
export async function recoverSettings() {
  try {
    const pending = JSON.parse(sessionStorage.getItem(PENDING_KEY)) ?? {};
    for (const key of settingKeys) {
      if (Object.hasOwn(pending, key)) pendingSettings[key] = pending[key];
    }
  } catch { /* storage unavailable */ }
  await flushSettings();
  document.addEventListener("visibilitychange", () => {
    flushSettings({ keepalive: document.hidden });
  });
  window.addEventListener("online", () => flushSettings());
}

export let T0, NOW0;
// Server time (D.nowIso) plus time elapsed in this page. A fixture DB has a frozen clock.
export const nowMin = () => NOW0 + (performance.now() - T0) / 60000;
// The client keeps a minute scale: minutes since local midnight of the digest day (D.day0, UTC).
export const isoMin = iso => (Date.parse(iso) - Date.parse(D.day0)) / 60000;
export const minIso = m => new Date(Date.parse(D.day0) + m * 60000).toISOString();

/* ── model ── */
export let FOLDERS = [], FEEDS = [];
export const FM = {}, FD = {};
export const toneOf = folder => S.folderTones[folder] || FM[folder]?.tone || "sky";
export const feedsIn = folder => FEEDS.filter(f => f.folder === folder);
/* The Feeds sidebar lists folders in the order they were dragged into (Settings → Folders), any not yet placed
   following A to Z, and each folder's sources in the order its own rule gives, A to Z unless set. "Active" is how many articles are in the window, the number the sidebar shows. */
export const SOURCE_SORTS = [["", "Name, A to Z"], ["za", "Name, Z to A"], ["most", "Most active first"], ["least", "Least active first"]];
const articleCounts = new Map();
const articleCount = id => articleCounts.get(id) || 0;
export function sideTree() {
  const byName = (a, b) => a.name.localeCompare(b.name);
  const orders = {
    za: (a, b) => byName(b, a),
    most: (a, b) => articleCount(b.id) - articleCount(a.id) || byName(a, b),
    least: (a, b) => articleCount(a.id) - articleCount(b.id) || byName(a, b),
  };
  const place = fo => { const i = S.folderOrder.indexOf(fo.id); return i < 0 ? S.folderOrder.length : i; };
  return { count: articleCount, folders: [...FOLDERS].sort((a, b) => place(a) - place(b) || byName(a, b)).map(fo => ({ fo, feeds: feedsIn(fo.id).sort(orders[ruleOf(fo.id, "sort")] || byName) })) };
}
export const typesIn = folder => [...new Set(feedsIn(folder).map(f => f.type))];
export const orderedFeeds = folder => { const t = typesIn(folder); return feedsIn(folder).sort((a, b) => t.indexOf(a.type) - t.indexOf(b.type) || a.idx - b.idx); };
/* a story can span folders, so "n of m sources" and "not covered" count every folder it reaches (its own first) */
export const foldersOf = s => [...new Set([s.folder, ...[...s.feeds].map(id => FD[id].folder)])];
export const feedsOf = s => foldersOf(s).flatMap(feedsIn);
export const typesOf = s => [...new Set(feedsOf(s).map(f => f.type))];
export const orderedFeedsOf = s => { const t = typesOf(s); return feedsOf(s).sort((a, b) => t.indexOf(a.type) - t.indexOf(b.type) || a.idx - b.idx); };
export const folderNames = s => foldersOf(s).map(f => FM[f].name).join(" + ");

export const stories = [], SM = {}, articles = [];
// Rankings and headline lists reuse their results until article or story data changes.
export let storyDataVersion = 0;
export function mkStory(id, folder, topic, facts) {
  const s = { id, folder, topic, facts, arts: [], feeds: new Set(), first: 1e9, last: -1e9, extracted: false, live: 0, tier: "C", indep: 0, copyOf: {}, leadId: null, pics: [] };
  stories.push(s); SM[id] = s; return s;
}
function attachArticle(a) {
  let s = a.s && SM[a.s];
  if (!s) s = mkStory(a.s || "x" + a.id, FD[a.f].folder, null, null);
  a.story = s.id;
  // oldest first, even when an older article arrives later: arts[0] is "first reported by"
  const i = s.arts.findIndex(x => x.time > a.time);
  s.arts.splice(i < 0 ? s.arts.length : i, 0, a); s.feeds.add(a.f);
  storyDataVersion++;
  s.first = Math.min(s.first, a.time); s.last = Math.max(s.last, a.time);
  return s;
}

export function place(a) {
  articles.push(a);
  articleCounts.set(a.f, articleCount(a.f) + 1);
  return attachArticle(a);
}

export function moveArticle(a, story) {
  if (a.s === story) return;
  const before = SM[a.story];
  before.arts.splice(before.arts.indexOf(a), 1);
  before.feeds = new Set(before.arts.map(x => x.f));
  before.first = before.arts[0]?.time ?? 1e9;
  before.last = before.arts.at(-1)?.time ?? -1e9;
  a.s = story;
  const next = attachArticle(a);
  if (st.sel === before.id && !before.arts.length) st.sel = next.id;
}

// Word helpers stay client-side for presentation only ("distinct wording", compare view).
export const STOP = new Set("the a an of in on at to for and or as is are was be by with from after before over into its it this that his her their says say said what how why who will has have not new more than just".split(" "));
export const words = h => new Set((h.toLowerCase().match(/[a-z0-9][a-z0-9'’]+/g) || []).map(w => w.replace(/['’]s$/, "")).filter(w => w.length > 2 && !STOP.has(w)));
// The lead headline is chosen by the server (nearest the cluster centroid).
export function setTitle(s) {
  if (!s.arts.length) return;
  s.lead = s.arts.find(a => a.id === s.leadId) || s.arts[0]; s.title = s.lead.h;
}
export const live = () => stories.filter(s => s.arts.length);

/* ── server-owned values: independent sources, copies, tiers, post-gate facts, totals ── */
export const indep = s => s.arts.length ? s.indep : 0;
export const copyOf = s => s.copyOf || {};
export const ruleOf = (folder, k) => S.folderRules[folder]?.[k];
export const cutoffOf = folder => +ruleOf(folder, "cutoff") || S.cutoff;
// One model per llama-server process in v1: the per-folder model rule is stored but not used (phase 8).
export const modelFor = () => modelName();

export const rankCmp = (a, b) => indep(b) - indep(a) || b.feeds.size - a.feeds.size || a.first - b.first;
// A group of articles is listed as a story once enough independent outlets report it (a setting).
export const isStory = s => indep(s) >= S.minSources;
export const multi = folder => live().filter(s => isStory(s) && (!folder || s.folder === folder)).sort(rankCmp);
export const rankOf = s => multi(s.folder).indexOf(s) + 1;
export const llmOn = () => S.provider !== "off";
export function applyDerived(d) {
  stories.forEach(s => {
    const x = d.stories[s.id];
    if (x) Object.assign(s, { indep: x.indep, copyOf: x.copyOf, tier: x.tier, leadId: x.lead, facts: x.facts, extracted: x.extracted, pics: x.pics, updated: x.updated ? isoMin(x.updated) : null });
    else Object.assign(s, { indep: 0, copyOf: {}, tier: "C", pics: [] });
    setTitle(s);
  });
  D.totals = d.totals;
  storyDataVersion++;
}
// Re-read derived values as of the clock, e.g. after new articles or a settings change.
export async function syncDerived() {
  if (!await flushSettings()) return false;
  applyDerived(await api.get("/api/derived?asof=" + encodeURIComponent(minIso(nowMin()))));
  return true;
}
export const secPerArticle = () => {
  if (D.timing?.n) return D.timing.avg_ms / 1000;
  const b = (D.bench?.rows || []).find(r => r.profile === "cpu" && r.model === st.lastRun?.model) || (D.bench?.rows || [])[0];
  return b ? b.sec_per_article : null;
};
export const showFacts = s => !!s.facts && (s.tier === "B" || s.extracted);

/* ── facts arrive already checked by the server's support check; each row carries ok (quote found verbatim) ── */
export const factRows = s => { const f = s.facts; return [...f.shared, ...f.unique, ...f.claims]; };
export function factStats(s) {
  if (!showFacts(s)) return { ok: 0, bad: 0, moved: 0, n: 0 };
  let ok = 0;
  factRows(s).forEach(r => { if (r.ok) ok += r.o.length; });
  return { ok, bad: s.facts.dropped.length, moved: s.facts.moved || 0, n: factRows(s).length };
}
export const totals = () => ({ ...D.totals });

/* ── run history, last run, workers, benchmark: all from the server (setOps) ── */
export function setOps(N) {
  Object.assign(D, { runs: N.runs || [], lastRun: N.lastRun || null, llm: N.llm || {}, bench: N.bench || { rows: [] },
    timing: N.timing || { n: 0 }, nextRun: N.nextRun || null, nextExtract: N.nextExtract || null, activeRun: N.activeRun ?? null, activeTrigger: N.activeTrigger ?? null, nowIso: N.nowIso, frozenClock: N.frozenClock });
  st.rankAt = (N.rankRuns || []).map(isoMin);
  // Overview's "Since" bar: what the latest fetch or run brought (changes since the one before it ended), moving on
  // with each; "Mark all seen" holds it at that moment until the next update passes it
  st.seenAt = Math.max(st.markedSeen ?? -Infinity, st.rankAt[1] ?? NOW0 - 135);
  const r = D.lastRun;
  st.lastRun = r ? { n: r.id, at: isoMin(r.finished_at || r.started_at), stats: r.stats || {}, model: r.model } : { n: 0, at: NOW0, stats: {} };
  if (!st.run?.active) st.log = r ? r.log.map(l => ({ at: isoMin(l.ts), html: l.html })) : [];
}

/* ── ui state ── */
export const st = {};
/* Folders collapsed in the digest's story list. Kept in this browser only, apart from the feeds column's. */
const SHUT_KEY = "gz-digest-shut", SOURCES_KEY = "gz-sources-shut";
const readShut = key => {
  try { const ids = JSON.parse(localStorage.getItem(key)); return new Set(Array.isArray(ids) ? ids : []); }
  catch { return new Set(); }  // private mode, or a damaged value
};
export const setDigestShut = (folder, shut) => {
  shut ? st.digestShut.add(folder) : st.digestShut.delete(folder);
  try { localStorage.setItem(SHUT_KEY, JSON.stringify([...st.digestShut])); } catch { /* private mode */ }
};
/* Folders collapsed on the Sources page, also this browser's own. */
export const setSourcesShut = (folders, shut) => {
  folders.forEach(id => { shut ? st.sourcesShut.add(id) : st.sourcesShut.delete(id); });
  try { localStorage.setItem(SOURCES_KEY, JSON.stringify([...st.sourcesShut])); } catch { /* private mode */ }
};
/* The two sides compared on Blindspots, per folder: lists of feed ids, or "rest" (every other source in the
   folder). Kept in this browser only. */
const SIDES_KEY = "gz-compare";
function readSides() {
  try { const v = JSON.parse(localStorage.getItem(SIDES_KEY)); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; }
  catch { return {}; }  // private mode, or a damaged value
}
export const setSides = (folder, sides) => {
  st.blSides[folder] = sides;
  try { localStorage.setItem(SIDES_KEY, JSON.stringify(st.blSides)); } catch { /* private mode */ }
};
const initSt = () => Object.assign(st, {
  view: "overview", scope: "all", tab: "stories", filter: "all", reading: false, digestShut: readShut(SHUT_KEY), sourcesShut: readShut(SOURCES_KEY), srcShow: "all",
  read: new Set(), open: new Set(), covTab: "sources", blTab: "compare", blFolder: null, blBucket: null, blSides: readSides(), closest: new Map(), gateOpen: false, allHeads: false, allEdits: false, openEdits: new Set(), distinct: false,
  cgN: 25, cgFolder: null, cgSel: null, ovOpen: new Set(), seenAt: NOW0 - 135, showMuted: false, ftTest: null, urlDraft: null, hlGroup: "story", hlQ: "", hlQual: "all", hlOne: false,
  wire: [], extracting: null, reveal: null, factTab: {}, checkTab: {}, grpAsk: null, grpWhy: null, grpDone: new Set(), grouping: new Map(), groupHealth: null, llm: null, llmChecked: false, offline: false,
  run: { active: false, stage: -1, prog: 0 }, log: [], lastRun: { n: 0, at: NOW0, stats: {} }, freshRun: false, conn: null, setTab: "appearance", storage: null, folderSel: null, srcPick: new Set(), srcTo: "",
});

export const VIEWS = [
  { id: "overview", name: "Overview", icon: "home", side: true, group: 0 },
  { id: "digest", name: "Digest", icon: "digest", side: true, group: 0 },
  { id: "headlines", name: "Headlines", icon: "list", side: true, group: 0 },
  { id: "saved", name: "Saved", icon: "bookmark", side: true, group: 0 },
  { id: "coverage", name: "Coverage", icon: "grid", side: true, group: 1 },
  { id: "blind", name: "Blindspots", icon: "blind", side: true, group: 1 },
  { id: "sources", name: "Feeds", icon: "rss", group: 2 },
  { id: "pipeline", name: "Pipeline", icon: "pipeline", group: 2 },
];
export const hasSide = () => !!VIEWS.find(v => v.id === st.view)?.side;

/* scope from the folder sidebar */
export const scopeOf = () => { const [k, id] = st.scope.split(":"); return { k, id }; };
export function inScope(s) {
  const { k, id } = scopeOf();
  return k === "all" || (k === "folder" && s.folder === id) || (k === "feed" && s.feeds.has(id));
}
export const scopeFolders = () => {
  const { k, id } = scopeOf();
  if (k !== "all") return k === "folder" ? [FM[id]] : [FM[FD[id].folder]];
  // a folder with nothing in it yet gets no section in the story views
  const used = FOLDERS.filter(f => feedsIn(f.id).length || stories.some(s => s.folder === f.id));
  return used.length ? used : FOLDERS;
};

/* ── article text: `cut` means the whole text has to be fetched ── */
const loading = new Map();
// Fetch the whole text of those still cut. Resolves false, and says why, if the server can't be reached.
export function loadText(arts) {
  const need = arts.filter(a => a.cut);
  if (!need.length) return Promise.resolve(true);
  const key = need.map(a => a.id).join(",");
  if (!loading.has(key)) loading.set(key, (async () => {
    for (let i = 0; i < need.length; i += 500) {
      const some = need.slice(i, i + 500), full = await api.get(`/api/articles/text?ids=${some.map(a => a.id).join(",")}`);
      some.forEach(a => { a.text = full[a.id] ?? ""; delete a.cut; });
    }
    return true;
  })().catch(e => { toast("rose", "alert", `Couldn't load the article text: ${e.message}`); return false; }).finally(() => loading.delete(key)));
  return loading.get(key);
}

/* ── bookmarks: individual RSS entries only, never grouped stories. Stored on the server. ── */
export let SAVED = [];
const savedItem = (a, savedAtMin) => ({ id: a.id, link: a.link, h: a.h, img: a.img, f: a.f, time: a.time, q: a.q, text: a.text, savedAt: savedAtMin });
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
// What the Saved view, its badge and search list. With the setting off, saved articles age out like the rest.
export const savedShown = () => S.keepSaved ? SAVED : SAVED.filter(x => x.time >= nowMin() - S.window * 60);
export const savedInScope = () => { const { k, id } = scopeOf(); return savedShown().filter(x => FD[x.f] && (k === "all" || (k === "folder" && FD[x.f].folder === id) || (k === "feed" && x.f === id))); };

export const editsOf = s => s.arts.filter(a => a.edits).flatMap(a => a.edits.map(e => ({ a, e })));

/* ── per-feed settings ── */
export const PAYWALL_HINT = new Set();   // sources whose recent pages mostly hit a subscribe wall (from the server)
// Per-feed fetch profile, stored on the feed (PATCH /api/feeds/{id}).
export const cfgOf = fid => ({ ua: "default", cond: true, interval: "inherit", ft: "reader", sel: "", paywall: "auto", tags: [], ...(FD[fid]?.cfg || {}) });
export function patchFeed(fid, body) {
  if (body.folder !== undefined) storyDataVersion++; // the caller may already have moved the feed locally
  return api.patch(`/api/feeds/${encodeURIComponent(fid)}`, body).then(f => {
    const feed = FD[fid];
    if (feed.folder !== f.folder) storyDataVersion++;
    Object.assign(feed, { video: false, ...f, idx: feed.idx });
    return feed;
  });
}
export const setCfg = (fid, k, v) => { FD[fid].cfg = { ...cfgOf(fid), [k]: v }; return patchFeed(fid, { cfg: { [k]: v } }).catch(e => toast("rose", "alert", e.message)); };
// Feeds added or imported on the server join the client's lists.
export function addFeeds(list, folders = []) {
  folders.forEach(fo => { if (!FM[fo.id]) { fo.open = true; FOLDERS.push(fo); FM[fo.id] = fo; } });
  list.forEach(f => { if (!FD[f.id]) { f.idx = FEEDS.length; f.paused = !!f.paused; FEEDS.push(f); FD[f.id] = f; } });
}
export const paywalled = fid => { const c = cfgOf(fid); return c.paywall === "yes" || (c.paywall === "auto" && PAYWALL_HINT.has(fid)); };

/* ── mute words: muted stories still count everywhere, they're only collapsed in lists ── */
export const escRe = w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export const wordIn = (w, s) => { const re = new RegExp(`\\b${escRe(w)}\\b`, "i"); return re.test(s.title || "") || s.arts.some(a => re.test(a.h)); };
// a story muted by itself (Mute in its reader) or by a muted word in a headline; "hide" leaves no folded line either
export const mutedBy = s => S.muteStories.includes(s.id) ? "stories you muted" : S.mute.find(w => wordIn(w, s));
export const muteHides = () => S.muteMode === "hide";
export const showMuted = () => st.showMuted && !muteHides();

/* ── boot: load order ── */
export function init(data) {
  D = data;
  Object.assign(S, D.settings, structuredClone(pendingSettings));
  ["folderTones", "folderRules"].forEach(k => { if (!S[k] || typeof S[k] !== "object" || Array.isArray(S[k])) S[k] = {}; });
  ["mute", "muteStories", "alerts", "follow"].forEach(k => { if (!Array.isArray(S[k])) S[k] = []; });
  if (!Array.isArray(S.folderOrder)) S.folderOrder = [];
  if (!Array.isArray(S.mySources)) S.mySources = [];
  lastSettings = settingsSnapshot();
  cacheTheme();
  (D.paywallHint || []).forEach(f => PAYWALL_HINT.add(f));
  T0 = performance.now(); NOW0 = isoMin(D.nowIso);
  Object.assign(CLOCK, { origin: Date.parse(D.day0), tz: D.tzName, now: nowMin, h12: () => S.clock === "12h" });
  FOLDERS = D.folders; FOLDERS.forEach(f => { FM[f.id] = f; f.open = true; });
  FEEDS = D.feeds; FEEDS.forEach((f, i) => { f.idx = i; f.paused = !!f.paused; FD[f.id] = f; });
  D.stories.forEach(r => mkStory(r.id, r.folder, r.topic, null));
  D.articles.forEach(a => {
    a.time = isoMin(a.at); a.seenMin = isoMin(a.seen);
    if (a.ed) a.edits = a.ed.map(e => ({ field: e.field, was: e.was, now: e.now, at: isoMin(e.seen) }));
  });
  // A live DB only sends the rolling window. A fixture DB is a frozen snapshot: items after its clock stay unplaced.
  [...D.articles].sort((a, b) => a.time - b.time || a.id - b.id).forEach(a => { if (a.time <= NOW0 + 0.5) place(a); });
  applyDerived(D.derived);
  if (window.__probe) window.__GZ = { stories, SM, copyOf, indep };
  initSt();
  st.sel = (multi().find(s => !st.digestShut.has(s.folder)) || multi()[0])?.id;  // one whose card is on show, if any
  setOps(D);
  if (D.activeRun) st.run = { active: true, stage: 0, prog: 0, id: D.activeRun, trigger: D.activeTrigger };
  (D.read || []).forEach(id => st.read.add(id));
  st.read.add(st.sel);
  [...articles].sort((a, b) => b.time - a.time).slice(0, 8).forEach(a => st.wire.push({ a, sim: a.sim ?? 0 }));
  const byId = Object.fromEntries(D.articles.map(a => [a.id, a]));
  SAVED = (D.bookmarks || []).map(b => {
    const a = byId[b.id] || (b.article && { ...b.article, time: isoMin(b.article.at) });  // older than the window
    return a && savedItem(a, isoMin(b.savedAt));
  }).filter(Boolean);
}
