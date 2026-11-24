// Split mechanically from demo/app.js. Behaviour unchanged.
import { palette } from "../modals.js";
import { viewBlind } from "./blind.js";
import { fav, modelName } from "./common.js";
import { viewCoverage } from "./coverage.js";
import { viewDigest, visibleStories } from "./digest.js";
import { viewHeadlines } from "./headlines.js";
import { viewOverview } from "./overview.js";
import { STAGES, viewPipeline } from "./pipeline.js";
import { viewSaved } from "./saved.js";
import { select, viewSettings } from "./settings.js";
import { viewSources } from "./sources.js";
import { D, FD, FEEDS, FM, FOLDERS, S, SAVED, SM, VIEWS, articles, feedsIn, hasSide, inScope, indep, live, multi, nowMin, runs, savedInScope, scopeOf, st, stories, toneOf, totals } from "../state.js";
import { hideTip, tip } from "../ui.js";
import { $, I, esc, fmt, plural, span } from "../util.js";

/* ── rail, sidebar, header, strip ── */
export function renderRail() {
  const unread = multi().filter(s => !st.read.has(s.id)).length;
  $("#rail").innerHTML = `
    <div class="brand-mark" data-tip="${esc("<b>Groundzero</b><span class='m'>Facts, not framing</span>")}">${I("logo")}</div>
    ${hasSide() && S.sideCollapsed ? `<button class="rail-btn desk-only side-open" data-act="sidetoggle" aria-label="Show feeds" data-tip="${esc("<b>Show feeds</b><span class='m'>[</span>")}">${I("sidebar")}</button>` : ""}
    ${VIEWS.map(v => `<button class="rail-btn" data-act="view" data-v="${v.id}" aria-label="${v.name}" ${st.view === v.id ? 'aria-current="page"' : ""} data-tip="${esc(`<b>${v.name}</b>`)}">${I(v.icon)}${v.id === "digest" && unread ? `<span class="badge">${unread}</span>` : v.id === "saved" && SAVED.length ? `<span class="badge">${SAVED.length}</span>` : ""}</button>`).join("")}
    <div class="grow"></div>
    <button class="rail-btn desk-only" data-act="theme" aria-label="Toggle theme" data-tip="${esc("<b>Toggle theme</b>")}">${I(document.documentElement.dataset.theme === "light" ? "moon" : "sun")}</button>
    <button class="rail-btn" data-act="view" data-v="settings" aria-label="Settings" ${st.view === "settings" ? 'aria-current="page"' : ""} data-tip="${esc("<b>Settings</b>")}">${I("settings")}</button>`;
}
export function renderSide() {
  $(".app").classList.toggle("no-side", !hasSide() || S.sideCollapsed);
  const cnt = fid => articles.filter(a => a.f === fid).length;
  const failing = FEEDS.filter(f => f.health === "err").length, stale = FEEDS.filter(f => f.health === "warn").length;
  $("#side").innerHTML = `
    <div class="side-head"><h2>Feeds</h2><button class="icon-btn" data-act="sidetoggle" aria-label="Hide feeds" data-tip="${esc("<b>Hide feeds</b><span class='m'>[</span>")}">${I("sidebar")}</button><button class="icon-btn" data-act="addfeed" aria-label="Add feed" data-tip="${esc("<b>Add feed</b>")}">${I("plus")}</button></div>
    <div class="tree">
      <button class="row all${st.scope === "all" ? " active" : ""}" data-act="scope" data-scope="all">${I("stack", "fold")}<span class="nm">All feeds</span><span class="ct">${articles.length}</span></button>
      ${FOLDERS.map(fo => {
        const list = feedsIn(fo.id);
        return `<div class="t-${toneOf(fo.id)}">
          <div class="row folder${st.scope === "folder:" + fo.id ? " active" : ""}" data-act="scope" data-scope="folder:${fo.id}" role="button" tabindex="0" aria-expanded="${fo.open}">
            <button data-act="fold" data-f="${fo.id}" aria-label="${fo.open ? "Collapse" : "Expand"} ${esc(fo.name)}">${I("chevD", "chev" + (fo.open ? "" : " shut"))}</button>${I("folder", "fold")}<span class="nm">${esc(fo.name)}</span><span class="ct">${list.reduce((n, f) => n + cnt(f.id), 0)}</span></div>
          ${fo.open ? list.map(f => `<button class="row${st.scope === "feed:" + f.id ? " active" : ""}" style="--d:1${f.paused ? ";opacity:.5" : ""}" data-act="scope" data-scope="feed:${f.id}" data-tip="${esc(`<b>${esc(f.name)}</b><span class='m'>${esc(f.domain)} · ${esc(f.type)}${f.note ? " · " + esc(f.note) : ""}</span>`)}">${fav(f.id, "sm")}<span class="nm">${esc(f.name)}</span>${f.health !== "ok" ? `<span class="sdot ${f.health}"></span>` : `<span class="ct">${cnt(f.id)}</span>`}</button>`).join("") : ""}
        </div>`;
      }).join("")}
    </div>
    <div class="side-foot"><span>${esc(S.reader)} · synced <b>${fmt(st.lastRun.at)}</b></span><span><b>${failing}</b> failing · <b>${stale}</b> stale · <b>${FEEDS.length}</b> feeds</span></div>`;
}
export function scopeLabel() {
  const { k, id } = scopeOf();
  return k === "all" ? { name: "All feeds", tone: "accent" } : k === "folder" ? { name: FM[id].name, tone: toneOf(id) } : { name: FD[id].name, tone: toneOf(FD[id].folder) };
}
export function renderTop() {
  const sc = scopeLabel(), side = hasSide();
  const sStories = live().filter(inScope), multiN = sStories.filter(s => indep(s) >= 2).length;
  const sArts = articles.filter(a => inScope(SM[a.story])).length;
  const [title, sub] = {
    overview: ["Overview", `${plural(multiN, "story", "stories")} with two or more sources, ranked live`],
    digest: ["Daily digest", `${D.date.replace(/ \d{4}$/, "")} · ${plural(sArts, "article")}`],
    blind: ["Blindspots", "What only one outlet carried"],
    coverage: ["Coverage", "Which sources covered which stories"],
    headlines: ["Headlines", "Every article, verbatim"],
    saved: ["Saved", `${plural(savedInScope().length, "article")} bookmarked`],
    sources: ["Sources", "Your feeds and tags"],
    pipeline: ["Pipeline", `Last run #${st.lastRun.n} at ${fmt(st.lastRun.at)} · ${modelName()}`],
    settings: ["Settings", "Model, folders and appearance"],
  }[st.view];
  const now = nowMin(), next = Math.ceil((now + 0.01) / 60) * 60;
  const scopeSel = side ? `<select class="scope-select" data-scope-select aria-label="Folder or feed"><option value="all">All feeds</option>${FOLDERS.map(fo => `<option value="folder:${fo.id}" ${st.scope === "folder:" + fo.id ? "selected" : ""}>${esc(fo.name)}</option>${feedsIn(fo.id).map(f => `<option value="feed:${f.id}" ${st.scope === "feed:" + f.id ? "selected" : ""}>· ${esc(f.name)}</option>`).join("")}`).join("")}</select>` : "";
  $("#top").innerHTML = `
    <div class="title-block t-${side ? sc.tone : "accent"}"><div class="eyebrow">${side ? esc(sc.name) : "Groundzero"}</div><h1>${title}</h1><p>${esc(sub)}</p></div>
    <div class="top-right">
      ${scopeSel}
      <span class="demo-chip" data-tip="${esc("<b>Demo</b><span class='m'>Real RSS items from 23 Nov. The clock, runs and benchmarks are simulated.</span>")}">DEMO</span>
      <button class="pill search-pill" data-act="palette" aria-label="Search">${I("search")}<span class="t">Search</span><kbd>Ctrl K</kbd></button>
      <div class="pill clock-pill" data-tip="${esc(`<b>Demo clock · ${esc(D.tz)}</b><span class='m'>Runs ${esc(S.schedule.toLowerCase())}</span>`)}"><span class="val">${fmt(now)}</span><span class="lbl">next run ${fmt(next)}</span></div>
      <button class="btn primary lg run-btn ${st.run.active ? "running" : ""}" data-act="run" ${st.run.active ? "disabled" : ""}>${I(st.run.active ? "refresh" : "play")}<span class="t">${st.run.active ? "Running" : "Run now"}</span></button>
    </div>`;
}
let lastArtCount = null;
export function renderStrip() {
  const t = totals(), r = st.run;
  const bump = lastArtCount !== null && t.arts !== lastArtCount; lastArtCount = t.arts;
  $("#strip").innerHTML = `
    <span>Articles<b class="${bump ? "bump" : ""}">${t.arts}</b></span>
    <span>Stories<b>${t.stories}</b></span>
    <span>Feeds ok<b>${t.healthy}/${FEEDS.length}</b></span>
    <span class="opt">Tier B<b>${t.tierB}/${S.cap}</b></span>
    <span class="opt">Quotes verified<b>${t.ok}</b></span>
    <span class="opt">Model<b>${esc(modelName())}</b></span>
    ${r.active ? `<span class="state run"><span class="dot run"></span>Running #${st.lastRun.n + 1} · ${STAGES[r.stage]?.name || ""}</span>` : `<span class="state"><span class="dot ok"></span>Digest ready · ${fmt(st.lastRun.at)}</span>`}`;
  if (bump) setTimeout(() => $("#strip b.bump")?.classList.remove("bump"), 1200);
}

/* ── views ── */
export function renderView(keep = false) {
  const v = $("#view");
  const y = keep ? v.scrollTop : 0, ly = keep ? $("#dList")?.scrollTop || 0 : 0, ry = keep ? $("#dRead")?.scrollTop || 0 : 0;
  v.className = "view" + (st.view === "digest" ? " digest" + (st.reading ? " reading" : "") : "") + (keep ? "" : " fade-in");
  v.innerHTML = ({ saved: viewSaved, overview: viewOverview, digest: viewDigest, blind: viewBlind, coverage: viewCoverage, headlines: viewHeadlines, sources: viewSources, pipeline: viewPipeline, settings: viewSettings })[st.view]();
  v.scrollTop = y;
  if (st.view === "digest") { $("#dList").scrollTop = ly; $("#dRead").scrollTop = ry; }
  if (st.view === "pipeline") { const l = $("#log"); if (l) l.scrollTop = l.scrollHeight; }
}
export function renderAll(keep = false) { renderRail(); renderSide(); renderTop(); renderStrip(); renderView(keep); }
export function setView(id) { if (st.view === id) return; st.view = id; st.reading = false; hideTip(); renderAll(); }
export function setScope(scope) {
  st.scope = scope; st.reading = false;
  if (st.view === "digest" && !inScope(SM[st.sel] || { feeds: new Set() })) {
    const first = visibleStories()[0];
    if (first) { st.sel = first.id; st.read.add(first.id); }
  }
  renderSide(); renderTop(); renderView();
}
