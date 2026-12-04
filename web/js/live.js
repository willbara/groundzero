// Live updates: server-sent events from /api/events, and merging a fresh /api/state into the page.
// Replaces the demo's simulated wire, held queue and client-side run.
import { api } from "./api.js";
import { extractProgress } from "./extract.js";
import { forgetPreviews } from "./previews.js";
import { renderAll } from "./render/chrome.js";
import { short } from "./render/common.js";
import { checkAlerts } from "./alerts.js";
import { STAGES, scheduleRunPaint } from "./render/pipeline.js";
import { FD, FEEDS, FOLDERS, S, SM, STATE_URL, addFeeds, applyDerived, articles, copyOf, isStory, isoMin, mkStory, place, setOps, st, toneOf } from "./state.js";
import { notify } from "./ui.js";
import { $, plural } from "./util.js";

let refreshT = 0, refreshing = null;
export const scheduleRefresh = (ms = 1500) => { clearTimeout(refreshT); refreshT = setTimeout(refresh, ms); };

export function connect() {
  if (!window.EventSource) return;
  const es = new EventSource("/api/events");
  const on = (ev, fn) => es.addEventListener(ev, e => { try { fn(JSON.parse(e.data)); } catch (err) { console.warn(ev, err); } });
  on("extract.progress", extractProgress);
  on("run.stage", d => { st.run = { active: true, stage: d.index, prog: d.progress, id: d.run_id, trigger: d.trigger, wanted: d.wanted }; scheduleRunPaint(); });
  on("run.log", d => {
    if (!st.run.active || st.run.id !== d.run_id) { st.run = { active: true, stage: Math.max(0, STAGES.findIndex(s => s.k === d.stage)), prog: 0, id: d.run_id }; st.log = []; }
    st.log.push({ at: isoMin(d.ts), html: d.html }); if (st.log.length > 300) st.log.shift();
    scheduleRunPaint();
  });
  on("run.done", async d => {
    st.run = { active: false, stage: -1, prog: 0 }; st.freshRun = true; st.storage = null;
    await refresh();
    const tone = d.status === "ok" ? "green" : d.status === "warn" ? "amber" : "rose";
    // a scheduled fetch speaks up only when it brought something or went wrong; a run always does
    const icon = d.status === "ok" ? "check" : "alert", added = d.stats?.new != null ? plural(d.stats.new, "new article") : "";
    const result = d.status === "ok" ? "finished" : d.status === "warn" ? "finished with warnings" : "failed";
    if (d.trigger === "fetch") { if (d.status !== "ok" || d.stats?.new) notify({ kind: "run", tone, icon: d.status === "ok" ? "rss" : "alert", title: d.status === "ok" ? "Feeds fetched" : `Fetch ${result}`, body: added }); }
    else notify({ kind: "run", tone, icon, title: `${S.developerTools ? `Run #${d.run_id}` : "Digest update"} ${result}`, body: added });
  });
  ["article.new", "article.edited", "story.updated"].forEach(ev => on(ev, () => { if (!st.run.active) scheduleRefresh(); }));
  ["feed.removed", "folders.changed"].forEach(ev => on(ev, () => scheduleRefresh(100)));
  es.onerror = () => { st.offline = true; };
  es.onopen = () => { if (st.offline) { st.offline = false; scheduleRefresh(100); } };
}

const RELOAD = "gz-reload";
// Start over from the server, keeping the view and scroll position. `note` is shown after the reload.
export function reloadHere(note, icon) {
  try {
    const was = JSON.parse(sessionStorage.getItem(RELOAD) || "null");
    sessionStorage.setItem(RELOAD, JSON.stringify({ view: st.view, tab: st.setTab, folder: st.folderSel, y: $("#view").scrollTop, note: note || was?.note, icon: icon || was?.icon }));
  } catch { /* private mode: the page opens on Overview */ }
  location.reload();
}
export function takeReload() {
  try {
    const v = JSON.parse(sessionStorage.getItem(RELOAD) || "null");
    sessionStorage.removeItem(RELOAD);
    return v;
  } catch { return null; }
}

// Merge a fresh snapshot: new articles join the wire, changed ones become edits, derived values are replaced.
export async function refresh() {
  if (refreshing) return refreshing;
  refreshing = (async () => {
    const N = await api.get(STATE_URL);
    // A removed source takes its articles with it. The page only ever adds, so start over from the server.
    const here = new Set(N.feeds.map(f => f.id));
    if (FEEDS.some(f => !here.has(f.id))) { reloadHere(); return; }
    // likewise a deleted folder
    const names = new Map(N.folders.map(f => [f.id, f.name]));
    if (FOLDERS.some(f => !names.has(f.id))) { reloadHere(); return; }
    addFeeds(N.feeds.filter(f => !FD[f.id]), N.folders);
    FOLDERS.forEach(f => { f.name = names.get(f.id); });
    N.feeds.forEach(f => { if (FD[f.id]) Object.assign(FD[f.id], { health: f.health, note: f.note, fetch: f.fetch, next_try_at: f.next_try_at, paused: !!f.paused, icon: f.icon }); });
    // a story moves folder when its sources do
    N.stories.forEach(r => { if (SM[r.id]) SM[r.id].folder = r.folder; else mkStory(r.id, r.folder, r.topic, null); });
    const known = new Map(articles.map(a => [a.id, a])), fresh = [], edited = [], stale = [];
    N.articles.forEach(a => {
      const old = known.get(a.id);
      if (old) old.img = a.img;  // the app may have fetched its copy since
      a.time = isoMin(a.at); a.seenMin = isoMin(a.seen);
      const eds = (a.ed || []).map(e => ({ field: e.field, was: e.was, now: e.now, at: isoMin(e.seen) }));
      if (!old) { a.edits = eds.length ? eds : undefined; place(a); a.arrived = true; fresh.push(a); return; }
      if (old.q !== a.q || Boolean(old.cut || old.text) !== Boolean(a.cut || a.text)) {
        Object.assign(old, { q: a.q, text: a.text, cut: a.cut });
        stale.push(a.id);
      }
      if (eds.length > (old.edits?.length || 0)) {
        const added = eds.slice(old.edits?.length || 0);
        old.edits = eds; old.h = a.h; old.text = a.text; old.cut = a.cut;
        stale.push(a.id);
        added.forEach(e => edited.push({ a: old, e }));
      }
    });
    applyDerived(N.derived);
    setOps(N);
    fresh.sort((x, y) => x.time - y.time).forEach(a => {
      const s = SM[a.story];
      if (s.feeds.size > 1) s.live++;
      st.wire.unshift({ a, sim: a.sim ?? 0, fresh: true });
    });
    edited.forEach(({ a, e }) => st.wire.unshift({ a, edit: e, fresh: true }));
    if (st.wire.length > 80) st.wire.length = 80;
    forgetPreviews(stale);
    renderAll(true);
    checkAlerts();
    st.wire.forEach(w => { w.fresh = false; });
    if (fresh.length === 1 && !edited.length) {
      const a = fresh[0], s = SM[a.story], cpf = copyOf(s)[a.f];
      if (isStory(s)) notify(cpf ? { kind: "story", tone: toneOf(s.folder), icon: "copy", title: `${short(FD[a.f].name)} ran ${short(FD[cpf].name)}'s copy · counted once`, body: s.title, story: s.id }
        : { kind: "story", tone: toneOf(s.folder), icon: "radio", title: names => names.length > 1 ? `${names.length} outlets joined: ${names.join(", ")}` : `${names[0]} joined`, body: s.title, story: s.id, group: `join:${s.id}`, parts: [short(FD[a.f].name)] });
    } else if (fresh.length || edited.length) {
      notify({ kind: "story", tone: "teal", icon: "radio", title: [fresh.length && plural(fresh.length, "new article"), edited.length && plural(edited.length, "edit")].filter(Boolean).join(" · ") });
    }
  })().finally(() => { refreshing = null; });
  return refreshing;
}
