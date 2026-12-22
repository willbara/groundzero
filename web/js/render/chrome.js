// Rail, sidebar, header and status strip.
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
import { savedBadge, viewSaved } from "./saved.js";
import { afterSettings, viewSettings } from "./settings.js";
import { viewSources } from "./sources.js";
import { D, FD, FEEDS, FM, S, SM, VIEWS, articles, hasSide, inScope, isoMin, live, multi, nowMin, ruleOf, savedInScope, savedShown, scopeOf, sideTree, st, toneOf, totals } from "../state.js";
import { hideTip, noteState, notes, saveNotes, tip, unread } from "../ui.js";
import { $, I, cssZoom, esc, fmt } from "../util.js";
import { closeMenus, keepMenus } from "./menu.js";

/* ── the sidebar: views by name in three groups, then the feeds, then Settings. Collapses to an icon rail ([ or a
   narrow window). Below 760px a bottom bar takes its place. ── */
const num = n => Number(n).toLocaleString("en-US");
function viewBadge(id) {
  if (id === "digest") { const n = multi().filter(s => !st.read.has(s.id)).length; return n ? { n, cls: "new" } : null; }
  if (id === "saved") { const n = savedBadge(); return n ? { n, cls: "" } : null; }
  return null;
}
const navBtn = v => {
  const b = viewBadge(v.id), cur = st.view === v.id || (v.id === "settings" && st.view === "settings");
  return `<button class="nav-btn" data-act="view" data-v="${v.id}" ${cur ? 'aria-current="page"' : ""} aria-label="${esc(v.name)}${b ? `, ${b.n}` : ""}" data-tip="${esc(`<b>${esc(v.name)}</b>`)}">${I(v.icon)}<span class="nm">${esc(v.name)}</span>${b ? `<span class="nav-n ${b.cls}">${b.n > 999 ? "999+" : b.n}</span>` : ""}</button>`;
};
const NARROW = matchMedia("(max-width: 1099px)");
NARROW.addEventListener("change", () => $(".app").classList.toggle("narrow", NARROW.matches));
export function renderRail() {
  $(".app").classList.toggle("narrow", NARROW.matches);
  const groups = [0, 1, 2].map(g => VIEWS.filter(v => v.group === g));
  $(".app").classList.toggle("collapsed", !!S.sideCollapsed);
  $("#rail").innerHTML = `
    <div class="brand"><span class="brand-mark">${I("logo")}</span><span class="brand-name">Groundzero</span>
      <button class="icon-btn ghost nav-collapse" data-act="sidetoggle" aria-label="${S.sideCollapsed ? "Expand" : "Collapse"} sidebar" aria-expanded="${!S.sideCollapsed}" data-tip="${esc(`<b>${S.sideCollapsed ? "Expand" : "Collapse"} sidebar</b><span class='m'>[</span>`)}">${I("sidebar")}</button></div>
    ${groups.map(l => `<div class="nav-group">${l.map(navBtn).join("")}</div>`).join("")}`;
  // Settings, with the theme beside it: one press between dark and light
  const light = document.documentElement.dataset.theme === "light", to = light ? "dark" : "light";
  $("#navFoot").innerHTML = navBtn({ id: "settings", name: "Settings", icon: "settings" })
    + `<button type="button" class="icon-btn theme-btn" data-act="theme" aria-label="Switch to ${to} theme" data-tip="${esc(`<b>Switch to ${to} theme</b>`)}">${I(light ? "moon" : "sun")}</button>`;
  renderMbar();
}
// phones: five labelled places; Compare is Coverage and Blindspots, More holds the rest
const COMPARE = ["coverage", "blind"], MORE = ["headlines", "sources", "pipeline", "settings"];
function renderMbar() {
  const item = (v, icon, name, cur, badge) => `<button class="mbar-btn" data-act="view" data-v="${v}" ${cur ? 'aria-current="page"' : ""}>${I(icon)}<span>${name}</span>${badge ? `<span class="nav-n ${badge.cls}">${badge.n > 99 ? "99+" : badge.n}</span>` : ""}</button>`;
  const lastCompare = COMPARE.includes(st.view) ? st.view : (st.lastCompare || "coverage");
  const more = MORE.map(id => VIEWS.find(v => v.id === id) || { id, name: "Settings", icon: "settings" });
  $("#mbar").innerHTML = item("overview", "home", "Overview", st.view === "overview")
    + item("digest", "digest", "Digest", st.view === "digest", viewBadge("digest"))
    + item(lastCompare, "grid", "Compare", COMPARE.includes(st.view))
    + item("saved", "bookmark", "Saved", st.view === "saved", viewBadge("saved"))
    + `<details class="menu mbar-more" data-menu="more"><summary class="mbar-btn" ${MORE.includes(st.view) ? 'aria-current="page"' : ""}>${I("list")}<span>More</span></summary>
        <div class="menu-pop up right">${more.map(v => `<button type="button" class="mc" data-act="view" data-v="${v.id}" aria-pressed="${st.view === v.id}"><span class="tick">${I(v.icon)}</span><span class="txt"><b>${esc(v.name)}</b></span></button>`).join("")}
        <button type="button" class="mc" data-act="theme"><span class="tick">${I(document.documentElement.dataset.theme === "light" ? "moon" : "sun")}</span><span class="txt"><b>${document.documentElement.dataset.theme === "light" ? "Dark" : "Light"} theme</b></span></button></div></details>`;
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
  $(".app").classList.toggle("no-feeds", !hasSide());
  const { count: cnt, folders } = sideTree(), chosen = chosenFn();
  // folders carry a count; a feed shows nothing on the right unless it has a problem, or its folder is sorted by count
  $("#side").innerHTML = `
    <div class="side-head"><h2>Feeds</h2><button class="icon-btn ghost sm" data-act="addfeed" aria-label="Add feed" data-tip="${esc("<b>Add feed</b>")}">${I("plus")}</button></div>
    <div class="tree">
      <button class="row all${chosen("all") ? " active" : ""}" data-act="scope" data-scope="all">${I("layers", "fold")}<span class="nm">All feeds</span><span class="ct">${num(articles.length)}</span></button>
      ${folders.map(({ fo, feeds: list }) => {
        const byCount = ["most", "least"].includes(ruleOf(fo.id, "sort"));
        return `<div class="t-${toneOf(fo.id)}">
          <div class="row folder${chosen("folder:" + fo.id) ? " active" : ""}" data-act="scope" data-scope="folder:${fo.id}" role="button" tabindex="0" aria-expanded="${fo.open}">
            <button data-act="fold" data-f="${fo.id}" aria-label="${fo.open ? "Collapse" : "Expand"} ${esc(fo.name)}">${I("chevD", "chev" + (fo.open ? "" : " shut"))}</button><span class="fdot" aria-hidden="true"></span><span class="nm">${esc(fo.name)}</span><span class="ct">${num(list.reduce((n, f) => n + cnt(f.id), 0))}</span></div>
          ${fo.open ? list.map(f => `<button class="row feed${chosen("feed:" + f.id) ? " active" : ""}${f.paused ? " paused" : ""}" data-act="scope" data-scope="feed:${f.id}" data-tip="${esc(`<b>${esc(f.name)}</b><span class='m'>${esc(f.domain)} · ${esc(f.type)}${f.paused ? " · paused" : ""}</span>`)}">${fav(f.id, "sm")}<span class="nm">${esc(f.name)}</span>${f.health !== "ok" ? `<span class="sdot ${f.health}" aria-label="${f.health === "err" ? "Failing" : "Stale"}"></span>` : byCount ? `<span class="ct">${num(cnt(f.id))}</span>` : ""}</button>`).join("") : ""}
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
const bellHTML = () => { const n = unread(); return `<button class="btn icon bell-pill${noteState.open ? " on" : ""}${n ? " has" : ""}" data-act="notes" aria-label="Notifications${n ? `, ${n} unread` : ""}" aria-expanded="${noteState.open}" aria-controls="notes">${I("bell")}${n ? `<span class="bell-n">${n > 9 ? "9+" : n}</span>` : ""}</button>`; };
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
const TITLES = { overview: "Overview", digest: "Daily digest", blind: "Blindspots", coverage: "Coverage", headlines: "Headlines", saved: "Saved", sources: "Feeds", pipeline: "Pipeline", settings: "Settings" };
// the scope as a menu beside the title: the folder's dot, then its name or "Folder › Feed"
function scopeChip() {
  const sc = scopeLabel(), { k, id } = scopeOf();
  const opts = `<option value="all">All feeds</option>${sideTree().folders.map(({ fo, feeds }) => `<optgroup label="${esc(fo.name)}"><option value="folder:${fo.id}" ${st.scope === "folder:" + fo.id ? "selected" : ""}>All of ${esc(fo.name)}</option>${feeds.map(f => `<option value="feed:${f.id}" ${st.scope === "feed:" + f.id ? "selected" : ""}>${esc(f.name)}</option>`).join("")}</optgroup>`).join("")}`;
  const label = k === "feed" ? `${esc(FM[FD[id].folder].name)} <span class="sep">›</span> ${esc(FD[id].name)}` : esc(sc.name);
  return `<label class="scope-chip t-${sc.tone}"><span class="fdot" aria-hidden="true"></span><span class="t">${label}</span>${I("chevD", "caret")}<select data-scope-select aria-label="Folder or feed">${opts}</select></label>`;
}
// Coverage and Blindspots share one place on a phone: this switch, under the title, moves between them
const compareSwitch = () => COMPARE.includes(st.view) ? `<div class="seg round m-compare" role="group" aria-label="Compare">${[["coverage", "Coverage"], ["blind", "Blindspots"]].map(([v, l]) => `<button type="button" data-act="view" data-v="${v}" aria-pressed="${st.view === v}">${l}</button>`).join("")}</div>` : "";
export function renderTop() {
  const side = hasSide();
  // buttons that act on this page only go beside its title; those on the right work everywhere
  const tools = { overview: overviewTools }[st.view]?.() || "";
  keepMenus($("#top"), () => {
    $("#top").innerHTML = `
    <div class="title-block"><h1>${TITLES[st.view]}</h1>${side ? scopeChip() : ""}${tools ? `<div class="page-tools">${tools}</div>` : ""}</div>
    ${compareSwitch()}
    <div class="top-right">
      <button class="btn search-btn" data-act="palette" aria-label="Search">${I("search")}<span class="t">Search</span><kbd>Ctrl K</kbd></button>
      <div class="status-wrap" id="status"></div>
      ${bellHTML()}
      ${(() => { const run = st.run.active && st.run.trigger !== "fetch"; // a scheduled fetch leaves Run now free: it queues
        return `<button class="btn primary run-btn ${run ? "running" : ""}" data-act="run" ${run ? "disabled" : ""} aria-label="${run ? "Running" : "Run now"}">${run ? runRing() : ""}${I(run ? "refresh" : "play")}<span class="t">${run ? "Running" : `Run<span class="t-more"> now</span>`}</span></button>`; })()}
    </div>`;
  });
  renderStrip();
}
/* ── The status item: what the app is doing in a few words. It opens to the figures the strip used to carry. ── */
function statusNow() {
  const r = st.run, details = S.developerTools || st.view === "pipeline";
  if (r.active) {
    if (r.trigger === "fetch") return { cls: "run", text: "Fetching feeds" };
    const wanted = r.wanted?.length ? r.wanted : STAGES.map(x => x.k), at = Math.max(0, wanted.indexOf(STAGES[r.stage]?.k));
    return { cls: "run", text: `Running · ${at + 1} of ${wanted.length}`, more: details ? STAGES[r.stage]?.now || STAGES[r.stage]?.name : "" };
  }
  if (st.offline) return { cls: "err", text: "Offline", more: "Live updates stopped. They resume when the server answers." };
  if (st.lastRun.stats?.error) return { cls: "err", text: "Last run failed", more: String(st.lastRun.stats.error).slice(0, 140) };
  if (st.lastRun.n) return { cls: "ok", text: `Updated ${fmt(st.lastRun.at)}` };
  return { cls: "off", text: "No runs yet" };
}
export function renderStrip() {
  const box = $("#status"); if (!box) return;
  const t = totals(), now = statusNow(), details = S.developerTools || st.view === "pipeline";
  const model = details ? modelName() : S.provider === "off" ? "Off" : st.llm?.chat?.ok === false ? "Unavailable" : "On";
  const row = (k, v, cls = "") => `<div class="st-row ${cls}"><dt>${k}</dt><dd>${v}</dd></div>`;
  const sched = D.nextRun ? `${fmt(isoMin(D.nextRun))}` : D.frozenClock ? "Runs are manual" : "Scheduler off";
  const bad = FEEDS.length - t.healthy;
  keepMenus(box, () => {
    box.innerHTML = `<details class="menu status ${now.cls}" data-menu="status"><summary class="btn status-btn" aria-label="Status: ${esc(now.text)}"><span class="dot ${now.cls}"></span><span class="t">${esc(now.text)}</span></summary>
      <div class="menu-pop right st-pop">
        <header><span class="dot ${now.cls}"></span><b>${esc(now.text)}</b>${now.more ? `<p>${esc(now.more)}</p>` : ""}</header>
        <dl>
          ${row("Articles", num(t.arts))}
          ${row("Stories", num(t.stories))}
          ${row("Feeds working", `${t.healthy} of ${FEEDS.length}${bad ? ` <span class="st-bad">${bad} with problems</span>` : ""}`)}
          ${row(details ? "Quotes verified" : "Lines checked", num(t.ok))}
          ${row("Model", esc(model), details ? "mono" : "")}
          ${row("Next fetch", sched)}
          ${D.nextExtract && S.provider !== "off" ? row("Next facts", fmt(isoMin(D.nextExtract))) : ""}
          ${row(D.frozenClock ? "Fixed clock" : "Clock", `${fmt(nowMin())} <span class="st-tz">${esc(D.tz)}</span>`)}
        </dl>
        <footer><button type="button" class="btn sm ghost" data-act="view" data-v="pipeline">${I("pipeline")}Open Pipeline</button>${bad ? `<button type="button" class="btn sm ghost" data-act="view" data-v="sources">${I("rss")}Check feeds</button>` : ""}</footer>
      </div></details>`;
  });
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
  v.className = "view" + (st.view === "digest" ? " digest" + (st.reading ? " reading" : "") : st.view === "coverage" ? " coverage" : "") + (keep ? "" : " fade-in");
  v.innerHTML = ({ saved: viewSaved, overview: viewOverview, digest: viewDigest, blind: viewBlind, coverage: viewCoverage, headlines: viewHeadlines, sources: viewSources, pipeline: viewPipeline, settings: viewSettings })[st.view]();
  observePreviews();
  v.scrollTop = y;
  if (held) hold(v, held);
  if (st.view === "digest") { $("#dList").scrollTop = ly; $("#dRead").scrollTop = ry; }
  if (st.view === "pipeline") { const l = $("#log"); if (l) l.scrollTop = l.scrollHeight; }
  if (st.view === "settings") { paintPick(); afterSettings(); }
  paintSideActive();
  syncAddress();
}
export function renderAll(keep = false) { renderRail(); renderSide(); renderTop(); renderView(keep); }
export function setView(id) { if (st.view === id) return; st.view = id; if (COMPARE.includes(id)) st.lastCompare = id; closeMenus(null); st.reading = false; hideTip(); renderAll(); }
export function setScope(scope) {
  st.scope = scope; st.reading = false;
  if (st.view === "digest" && !inScope(SM[st.sel] || { feeds: new Set() })) {
    const first = shownStories()[0] || visibleStories()[0];
    if (first) { st.sel = first.id; st.read.add(first.id); }
  }
  renderSide(); renderTop(); renderView();
}
