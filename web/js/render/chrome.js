// Rail, sidebar, header and status strip. Split from demo/app.js in phase 3.
import { refresh } from "../live.js";
import { syncAddress } from "../nav.js";
import { palette } from "../modals.js";
import { observePreviews } from "../previews.js";
import { blindSideA, viewBlind } from "./blind.js";
import { fav, modelName, sThumb } from "./common.js";
import { viewCoverage } from "./coverage.js";
import { shownStories, viewDigest, visibleStories } from "./digest.js";
import { paintPick } from "./folders.js";
import { viewHeadlines } from "./headlines.js";
import { overviewTools, viewOverview } from "./overview.js";
import { STAGES, viewPipeline } from "./pipeline.js";
import { viewSaved } from "./saved.js";
import { select, viewSettings } from "./settings.js";
import { viewSources } from "./sources.js";
import { D, FD, FEEDS, FM, S, SM, VIEWS, articles, hasSide, inScope, isoMin, live, multi, nowMin, savedInScope, savedShown, scopeOf, sideTree, st, toneOf, totals } from "../state.js";
import { hideTip, noteState, notes, saveNotes, tip, unread } from "../ui.js";
import { $, I, cssZoom, esc, fmt, plural, span } from "../util.js";

/* ── rail, sidebar, header, strip ── */
export function renderRail() {
  const unread = multi().filter(s => !st.read.has(s.id)).length;
  $("#rail").innerHTML = `
    <div class="brand-mark" data-tip="${esc("<b>Groundzero</b>")}">${I("logo")}</div>
    ${hasSide() && S.sideCollapsed ? `<button class="rail-btn desk-only side-open" data-act="sidetoggle" aria-label="Show feeds" data-tip="${esc("<b>Show feeds</b><span class='m'>[</span>")}">${I("sidebar")}</button>` : ""}
    ${VIEWS.map(v => `<button class="rail-btn" data-act="view" data-v="${v.id}" aria-label="${v.name}" ${st.view === v.id ? 'aria-current="page"' : ""} data-tip="${esc(`<b>${v.name}</b>`)}">${I(v.icon)}${v.id === "digest" && unread ? `<span class="badge">${unread}</span>` : v.id === "saved" && savedShown().length ? `<span class="badge">${savedShown().length}</span>` : ""}</button>`).join("")}
    <div class="grow"></div>
    <button class="rail-btn desk-only" data-act="theme" aria-label="Toggle theme" data-tip="${esc("<b>Toggle theme</b>")}">${I(document.documentElement.dataset.theme === "light" ? "moon" : "sun")}</button>
    <button class="rail-btn" data-act="view" data-v="settings" aria-label="Settings" ${st.view === "settings" ? 'aria-current="page"' : ""} data-tip="${esc("<b>Settings</b>")}">${I("settings")}</button>`;
}
// the sidebar row that shows as chosen: on Blindspots, the outlets on Side A; elsewhere, the page's scope
const chosenFn = () => {
  const a = st.view === "blind" ? blindSideA() : null;
  return sc => a ? sc.startsWith("feed:") && a.includes(sc.slice(5)) : sc === st.scope;
};
// repaints only the highlight, so the sidebar keeps its scroll position
export function paintSideActive() {
  const chosen = chosenFn();
  document.querySelectorAll("#side .tree [data-act='scope']").forEach(el => el.classList.toggle("active", chosen(el.dataset.scope)));
}
export function renderSide() {
  $(".app").classList.toggle("no-side", !hasSide() || S.sideCollapsed);
  const { count: cnt, folders } = sideTree(), chosen = chosenFn();
  $("#side").innerHTML = `
    <div class="side-head"><h2>Feeds</h2><button class="icon-btn" data-act="sidetoggle" aria-label="Hide feeds" data-tip="${esc("<b>Hide feeds</b><span class='m'>[</span>")}">${I("sidebar")}</button><button class="icon-btn" data-act="addfeed" aria-label="Add feed" data-tip="${esc("<b>Add feed</b>")}">${I("plus")}</button></div>
    <div class="tree">
      <button class="row all${chosen("all") ? " active" : ""}" data-act="scope" data-scope="all">${I("stack", "fold")}<span class="nm">All feeds</span><span class="ct">${articles.length}</span></button>
      ${folders.map(({ fo, feeds: list }) => {
        return `<div class="t-${toneOf(fo.id)}">
          <div class="row folder${chosen("folder:" + fo.id) ? " active" : ""}" data-act="scope" data-scope="folder:${fo.id}" role="button" tabindex="0" aria-expanded="${fo.open}">
            <button data-act="fold" data-f="${fo.id}" aria-label="${fo.open ? "Collapse" : "Expand"} ${esc(fo.name)}">${I("chevD", "chev" + (fo.open ? "" : " shut"))}</button>${I("folder", "fold")}<span class="nm">${esc(fo.name)}</span><span class="ct">${list.reduce((n, f) => n + cnt(f.id), 0)}</span></div>
          ${fo.open ? list.map(f => `<button class="row${chosen("feed:" + f.id) ? " active" : ""}" style="--d:1${f.paused ? ";opacity:.5" : ""}" data-act="scope" data-scope="feed:${f.id}" data-tip="${esc(`<b>${esc(f.name)}</b><span class='m'>${esc(f.domain)} · ${esc(f.type)}${f.note ? " · " + esc(f.note) : ""}</span>`)}">${fav(f.id, "sm")}<span class="nm">${esc(f.name)}</span>${f.health !== "ok" ? `<span class="sdot ${f.health}"></span>` : `<span class="ct">${cnt(f.id)}</span>`}</button>`).join("") : ""}
        </div>`;
      }).join("")}
    </div>`;
}
export function scopeLabel() {
  const { k, id } = scopeOf();
  return k === "all" ? { name: "All feeds", tone: "accent" } : k === "folder" ? { name: FM[id].name, tone: toneOf(id) } : { name: FD[id].name, tone: toneOf(FD[id].folder) };
}
/* ── The bell beside Search: a panel of what happened (ui.js notify), newest first, grouped by day. Unread ones are
   marked until the panel closes. A note about a story opens it. Kept in this browser until cleared. ── */
const bellHTML = () => { const n = unread(); return `<button class="pill bell-pill${noteState.open ? " on" : ""}${n ? " has" : ""}" data-act="notes" aria-label="Notifications${n ? `, ${n} unread` : ""}" aria-expanded="${noteState.open}" aria-controls="notes">${I("bell")}${n ? `<span class="bell-n">${n > 9 ? "9+" : n}</span>` : ""}</button>`; };
const dayKey = d => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
function dayName(d) {
  const today = new Date(), y = new Date(today); y.setDate(today.getDate() - 1);
  return dayKey(d) === dayKey(today) ? "Today" : dayKey(d) === dayKey(y) ? "Yesterday" : d.toLocaleDateString("en-US", { weekday: "long", month: "short", day: "numeric" });
}
// under an hour: how long ago; otherwise the time (the day is the group's heading)
const when = iso => { const m = (Date.now() - new Date(iso)) / 60000; return m < 1 ? "just now" : m < 60 ? `${Math.floor(m)}m ago` : fmt(isoMin(iso)).replace(/^\S+ (?=\d)/, ""); };
function noteHTML(n) {
  const s = n.story && SM[n.story], open = s && s.arts.length;
  const inner = `<span class="ntf-ico">${I(n.icon)}</span><span class="ntf-txt"><b>${esc(n.title)}</b>${n.body ? `<span class="ntf-body">${esc(n.body)}</span>` : ""}<time datetime="${n.at}">${when(n.at)}</time></span>${open ? sThumb(s, "ntf-thumb") : ""}`;
  const cls = `ntf-item t-${n.tone}${n.read ? "" : " unread"}`;
  return open ? `<li><button type="button" class="${cls}" data-act="notestory" data-id="${s.id}">${inner}</button></li>` : `<li><div class="${cls}">${inner}</div></li>`;
}
function panelHTML() {
  const n = unread(), days = [];
  for (const x of notes) { const d = dayName(new Date(x.at)); if (!days.length || days.at(-1)[0] !== d) days.push([d, []]); days.at(-1)[1].push(x); }
  return `<header class="ntf-head"><h2>Notifications</h2>${n ? `<span class="ntf-new">${n} new</span>` : ""}
      <span class="ntf-tools">${n ? `<button type="button" class="btn sm ghost" data-act="notesread">${I("check")}Mark all read</button>` : ""}${notes.length ? `<button type="button" class="icon-btn sm" data-act="notesclear" aria-label="Clear all notifications" data-tip="<b>Clear all</b>">${I("trash")}</button>` : ""}</span></header>
    ${notes.length ? `<div class="ntf-list">${days.map(([d, l]) => `<section><h3>${d}</h3><ul>${l.map(noteHTML).join("")}</ul></section>`).join("")}</div>`
      : `<div class="ntf-empty"><span class="ntf-ico">${I("bell")}</span><b>You're all caught up</b><p>Alerts, followed stories, finished runs and anything that goes wrong show up here.</p></div>`}
    <footer class="ntf-foot"><button type="button" class="btn sm ghost" data-act="notesset">${I("filter")}Alerts and followed stories</button></footer>`;
}
function paintNotes() {
  let box = $("#notes");
  if (!noteState.open) { if (box) box.remove(); return; }
  const fresh = !box;
  if (fresh) { box = document.createElement("section"); box.id = "notes"; box.className = "ntf"; box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "Notifications"); document.body.appendChild(box); }
  const y = box.querySelector(".ntf-list")?.scrollTop || 0;
  box.innerHTML = panelHTML();
  const list = box.querySelector(".ntf-list"); if (list) list.scrollTop = y;
  // under the bell, its right edge in line with the bell's, kept 12px inside the window
  const r = $(".bell-pill")?.getBoundingClientRect();
  if (r) {
    const z = cssZoom(box), w = innerWidth / z;
    box.style.top = `${r.bottom / z + 10}px`;
    const right = Math.max(12, Math.min(w - r.right / z - 4, w - 12 - box.offsetWidth));  // 12px inside the window either side
    box.style.right = `${right}px`;
    box.style.setProperty("--arrow-r", `${Math.max(14, w - right - (r.left + r.width / 2) / z - 6)}px`);  // the notch points at the bell
  }
  if (fresh) box.querySelector(".ntf-item, button")?.focus({ preventScroll: true });
}
function paintBell() { const b = $(".bell-pill"); if (b) b.outerHTML = bellHTML(); }
// closing marks what was shown as read
export function toggleNotes() { noteState.open ? closeNotes() : (noteState.open = true, paintBell(), paintNotes()); }
export function closeNotes(focusBell = false) {
  if (!noteState.open) return;
  noteState.open = false; notes.forEach(n => { n.read = true; }); saveNotes();
  paintBell(); paintNotes();
  if (focusBell) $(".bell-pill")?.focus();
}
export function notesAction(act, el) {
  if (act === "notesread") { notes.forEach(n => { n.read = true; }); saveNotes(); }
  else if (act === "notesclear") notes.length = 0, saveNotes();
  paintBell(); paintNotes();
  return el;
}
noteState.onChange = () => { paintBell(); if (noteState.open) paintNotes(); };
addEventListener("resize", () => closeNotes());

// The run's share done, as an outline around Run now: each stage an equal part, filled by its own progress.
function runRing() {
  const r = st.run, wanted = r.wanted?.length ? r.wanted : STAGES.map(s => s.k);
  const at = Math.max(0, wanted.indexOf(STAGES[r.stage]?.k)), done = Math.max(0, Math.min(1, (at + (r.prog || 0)) / wanted.length));
  return `<svg class="run-ring" aria-hidden="true"><rect class="track" pathLength="100"/><rect class="fill" pathLength="100" style="stroke-dasharray:${(done * 100).toFixed(1)} 100"/></svg>`;
}
export function renderTop() {
  const sc = scopeLabel(), side = hasSide();
  const [title, sub] = {
    overview: ["Overview"],
    digest: ["Daily digest"],
    blind: ["Blindspots"],
    coverage: ["Coverage"],
    headlines: ["Headlines"],
    saved: ["Saved", `${plural(savedInScope().length, "article")} bookmarked`],
    sources: ["Sources"],
    pipeline: ["Pipeline"],
    settings: ["Settings"],
  }[st.view];
  const now = nowMin();
  const scopeSel = side ? `<select class="scope-select" data-scope-select aria-label="Folder or feed"><option value="all">All feeds</option>${sideTree().folders.map(({ fo, feeds }) => `<option value="folder:${fo.id}" ${st.scope === "folder:" + fo.id ? "selected" : ""}>${esc(fo.name)}</option>${feeds.map(f => `<option value="feed:${f.id}" ${st.scope === "feed:" + f.id ? "selected" : ""}>· ${esc(f.name)}</option>`).join("")}`).join("")}</select>` : "";
  // buttons that act on this page only go beside its title; those on the right work everywhere
  const tools = { overview: overviewTools }[st.view]?.() || "";
  const menuOpen = !!$("#top .page-tools details[open]"), hadFocus = !!document.activeElement?.closest?.("#top .page-tools summary");
  $("#top").innerHTML = `
    <div class="title-block t-${side ? sc.tone : "accent"}"><div class="eyebrow">${side ? esc(sc.name) : "Groundzero"}</div><div class="title-row"><h1>${title}</h1>${tools ? `<div class="page-tools">${tools}</div>` : ""}</div>${sub ? `<p>${esc(sub)}</p>` : ""}</div>
    <div class="top-right">
      ${scopeSel}
      ${D.demoClock ? `<span class="demo-chip" data-tip="${esc("<b>Demo data</b><span class='m'>Archived feed items with the clock set to 5:15 PM Central on Nov 23.</span>")}">DEMO</span>` : ""}
      ${bellHTML()}
      <button class="pill search-pill" data-act="palette" aria-label="Search">${I("search")}<span class="t">Search</span><kbd>Ctrl K</kbd></button>
      <div class="pill clock-pill" data-tip="${esc(`<b>${D.demoClock ? "Demo clock" : "Server clock"} · ${esc(D.tz)}</b><span class='m'>${D.nextRun ? `Feeds fetched ${esc(S.schedule.toLowerCase())}. ${S.provider === "off" ? "The model is off." : D.nextExtract ? `Facts extracted ${esc(S.extractEvery.toLowerCase())}, next ${fmt(isoMin(D.nextExtract))}.` : "Facts extracted with every fetch."}` : D.demoClock ? "Demo runs are manual" : "Scheduler off"}</span>`)}"><span class="val">${fmt(now)}</span><span class="lbl">${D.nextRun ? `next fetch ${fmt(isoMin(D.nextRun))}` : "manual runs"}</span></div>
      ${(() => { const run = st.run.active && st.run.trigger !== "fetch"; // a scheduled fetch leaves Run now free: it queues
        return `<button class="btn primary lg run-btn ${run ? "running" : ""}" data-act="run" ${run ? "disabled" : ""}>${run ? runRing() : ""}${I(run ? "refresh" : "play")}<span class="t">${run ? "Running" : "Run now"}</span></button>`; })()}
    </div>`;
  const menu = $("#top .page-tools details");
  if (menu && menuOpen) menu.open = true;
  if (hadFocus) menu?.querySelector("summary").focus({ preventScroll: true });
}
let lastArtCount = null;
export function renderStrip() {
  const t = totals(), r = st.run, details = S.developerTools || st.view === "pipeline";
  const model = details ? modelName() : S.provider === "off" ? "Off" : st.llm?.chat?.ok === false ? "Unavailable" : "On";
  const running = r.trigger === "fetch" ? "Fetching feeds" : details ? `Running #${r.id ?? st.lastRun.n + 1}` : "Updating the digest";
  const bump = lastArtCount !== null && t.arts !== lastArtCount; lastArtCount = t.arts;
  $("#strip").innerHTML = `<div class="stats">
    <span>Articles<b class="${bump ? "bump" : ""}">${t.arts}</b></span>
    <span>Stories<b>${t.stories}</b></span>
    <span>Feeds ok<b>${t.healthy}/${FEEDS.length}</b></span>
    <span class="opt">${details ? "Quotes verified" : "Source lines checked"}<b>${t.ok}</b></span>
    <span class="opt">Model<b>${esc(model)}</b></span>
    ${details ? '<span class="opt">Fetcher<b>Built-in</b></span>' : ""}</div>
    ${r.active ? `<span class="state run"><span class="dot run"></span>${running}${details ? ` · ${STAGES[r.stage]?.now || STAGES[r.stage]?.name || ""}` : ""}</span>` : st.offline ? `<span class="state"><span class="dot err"></span>Live updates offline</span>` : st.lastRun.n ? `<span class="state"><span class="dot ${st.lastRun.stats?.error ? "err" : "ok"}"></span>Digest ready · ${fmt(st.lastRun.at)}</span>` : `<span class="state"><span class="dot off"></span>No runs yet</span>`}`;
  if (bump) setTimeout(() => $("#strip b.bump")?.classList.remove("bump"), 1200);
}

/* ── views ── */
// Headline groups off screen have estimated heights (see .hl-group), so a scroll offset doesn't name a place in
// that list. When redrawing it, hold the group at the top of the screen where it is.
const fromTop = (v, g) => (g.getBoundingClientRect().top - v.getBoundingClientRect().top) / cssZoom(v);
function topGroup(v) {
  const g = v.scrollTop > 0 && [...v.querySelectorAll(".hl-group")].find(x => x.getBoundingClientRect().bottom > v.getBoundingClientRect().top + 1);
  return g ? { key: g.dataset.g, at: fromTop(v, g) } : null;
}
// Again over the next frames: that is when the groups near the screen get their real heights.
function hold(v, held, frames = 3) {
  const same = v.querySelector(`.hl-group[data-g="${CSS.escape(held.key)}"]`);
  if (!same) return;
  v.scrollTop += fromTop(v, same) - held.at;
  if (frames) requestAnimationFrame(() => hold(v, held, frames - 1));
}
export function renderView(keep = false) {
  const v = $("#view");
  if (!keep) st.hlView = null;  // Headlines opened afresh starts again with its first articles
  const held = keep && st.view === "headlines" ? topGroup(v) : null;
  const y = keep ? v.scrollTop : 0, ly = keep ? $("#dList")?.scrollTop || 0 : 0, ry = keep ? $("#dRead")?.scrollTop || 0 : 0;
  const panes = [".cv-list ol", ".cv-side"], at = panes.map(q => keep ? $(q)?.scrollTop || 0 : 0);  // Coverage's two scrolling panes
  v.className = "view" + (st.view === "digest" ? " digest" + (st.reading ? " reading" : "") : st.view === "coverage" ? " coverage" : "") + (keep ? "" : " fade-in");
  v.innerHTML = ({ saved: viewSaved, overview: viewOverview, digest: viewDigest, blind: viewBlind, coverage: viewCoverage, headlines: viewHeadlines, sources: viewSources, pipeline: viewPipeline, settings: viewSettings })[st.view]();
  observePreviews();
  v.scrollTop = y;
  if (held) hold(v, held);
  if (st.view === "digest") { $("#dList").scrollTop = ly; $("#dRead").scrollTop = ry; }
  if (st.view === "coverage") panes.forEach((q, i) => { const el = $(q); if (el) el.scrollTop = at[i]; });
  if (st.view === "pipeline") { const l = $("#log"); if (l) l.scrollTop = l.scrollHeight; }
  if (st.view === "settings") paintPick();
  paintSideActive();
  syncAddress();
}
export function renderAll(keep = false) { renderRail(); renderSide(); renderTop(); renderStrip(); renderView(keep); }
export function setView(id) { if (st.view === id) return; st.view = id; st.reading = false; hideTip(); renderAll(); }
export function setScope(scope) {
  st.scope = scope; st.reading = false;
  if (st.view === "digest" && !inScope(SM[st.sel] || { feeds: new Set() })) {
    const first = shownStories()[0] || visibleStories()[0];
    if (first) { st.sel = first.id; st.read.add(first.id); }
  }
  renderSide(); renderTop(); renderView();
}
