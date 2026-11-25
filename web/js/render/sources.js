// Sources view. Split from demo/app.js in phase 3.
import { fav, kpi, secHead } from "./common.js";
import { FEEDS, FM, FOLDERS, articles, cfgOf, feedsIn, indep, live, paywalled, st, stories, toneOf } from "../state.js";
import { tip } from "../ui.js";
import { I, esc, fmt, pct, plural, span } from "../util.js";

/* ── sources ── */
export function viewSources() {
  const q = { F: 0, P: 0, T: 0 }; articles.forEach(a => { q[a.q]++; });
  const card = f => {
    const mine = articles.filter(a => a.f === f.id), mq = { F: 0, P: 0, T: 0 }; mine.forEach(a => { mq[a.q]++; });
    const latest = mine.reduce((m, a) => Math.max(m, a.time), -Infinity);
    const inStories = live().filter(s => indep(s) >= 2 && s.feeds.has(f.id)).length;
    const status = f.health === "err" ? `<span class="err">${I("alert")}<span>${esc(f.note)}</span></span>` : f.health === "warn" ? `<span class="warn">${I("clock")}<span>${esc(f.note)}</span></span>` : `<span style="flex:1">latest item ${mine.length ? fmt(latest) : "none"} · fetched ${fmt(st.lastRun.at)}</span>`;
    return `<div class="card t-${toneOf(f.folder)}" style="${f.paused ? "opacity:.55" : ""}">
      <div class="card-top">${fav(f.id, "lg")}<div class="meta"><div class="name">${esc(f.name)}</div><div class="desc">${f.video ? "YouTube channel" : esc(f.domain)}${paywalled(f.id) ? " · paywalled" : ""}${cfgOf(f.id).tags.length ? " · " + esc(cfgOf(f.id).tags.join(", ")) : ""}</div></div><span class="dot ${f.paused ? "off" : f.health}"></span><button class="icon-btn sm" data-act="feedcfg" data-f="${f.id}" aria-label="Feed settings" data-tip="${esc("<b>Feed settings</b>")}">${I("settings")}</button><button class="icon-btn sm" data-act="askremove" data-f="${f.id}" aria-label="Remove ${esc(f.name)}" data-tip="${esc("<b>Remove source</b>")}">${I("trash")}</button></div>
      <div class="src-tags"><span class="chip plain"><small>folder</small>${esc(FM[f.folder].name)}</span><span class="chip plain"><small>type</small>${esc(f.type)}</span><span class="chip plain"><small>country</small>${esc(f.country)}</span></div>
      <div class="src-stats"><div class="stat t-sky"><div class="v">${mine.length}</div><div class="l">today</div></div><div class="stat t-green"><div class="v">${pct(mq.F, mine.length)}<small>%</small></div><div class="l">full text</div></div><div class="stat t-teal"><div class="v">${inStories}</div><div class="l">in stories</div></div></div>
      <div class="qbar">${["F", "P", "T"].filter(k => mq[k]).map(k => `<i class="${k}" style="flex:${mq[k]}"></i>`).join("")}</div>
      <div class="src-status">${status}<button class="switch" role="switch" aria-checked="${!f.paused}" aria-label="Fetch ${esc(f.name)}" data-act="pause" data-o="${f.id}"></button></div>
    </div>`;
  };
  // a folder can be renamed any time, and deleted once it has no sources
  const tool = (act, fo, icon, label) => `<button class="icon-btn sm" data-act="${act}" data-f="${fo.id}" aria-label="${label} ${esc(fo.name)}" data-tip="${esc(`<b>${label} folder</b>`)}">${I(icon)}</button>`;
  const section = fo => {
    const list = feedsIn(fo.id);
    const tools = tool("editfolder", fo, "edit", "Rename") + (list.length ? "" : tool("askremovefolder", fo, "trash", "Delete"));
    return `<section style="margin-bottom:28px" data-folder="${fo.id}">${secHead(toneOf(fo.id), "folder", esc(fo.name), plural(list.length, "feed"), tools)}${list.length ? `<div class="cards">${list.map(card).join("")}</div>` : `<div class="empty">Empty. Move a source here from its Feed settings.</div>`}</section>`;
  };
  return `<div class="kpis">${kpi("sky", "rss", "Feeds", FEEDS.length, plural(FOLDERS.length, "folder"))}${kpi("green", "check", "Healthy", FEEDS.filter(f => f.health === "ok").length, "fetched this hour")}${kpi("rose", "alert", "Failing", FEEDS.filter(f => f.health === "err").length, "HTTP errors")}${kpi("amber", "clock", "Stale", FEEDS.filter(f => f.health === "warn").length, "no new items")}${kpi("indigo", "layers", "Articles today", articles.length, `${q.F} full · ${q.P} part · ${q.T} teaser`)}${kpi("orange", "server", "Fetcher", "Built-in", st.lastRun.n ? `run #${st.lastRun.n} · ${fmt(st.lastRun.at)}` : "no runs yet")}</div>
    <div class="toolbar"><span class="qlegend"><span><i style="background:var(--c-green)"></i>full text</span><span><i style="background:var(--c-amber)"></i>partial</span><span><i style="background:var(--c-slate)"></i>teaser</span></span><span style="flex:1"></span><button class="btn" data-act="addfolder">${I("folder")}New folder</button><button class="btn primary" data-act="addfeed">${I("plus")}Add feed</button></div>
    ${FOLDERS.map(section).join("")}`;
}
