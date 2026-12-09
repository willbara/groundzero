// Sources view.
import { fav } from "./common.js";
import { FEEDS, FOLDERS, articles, cfgOf, feedsIn, isStory, live, paywalled, st, toneOf } from "../state.js";
import { tip } from "../ui.js";
import { I, esc, fmt, pct, plural, span } from "../util.js";

/* ── sources ── */
// One panel per folder, which folds away; one row per source, its figures in columns.
// A line over them counts feeds by health; each count shows only those feeds (st.srcShow).
const SHOWS = [["all", "All feeds", () => true], ["ok", "working", f => f.health === "ok" && !f.paused], ["err", "failing", f => f.health === "err"], ["warn", "stale", f => f.health === "warn"], ["paused", "paused", f => f.paused]];
export function viewSources() {
  const show = SHOWS.find(x => x[0] === st.srcShow) || SHOWS[0], keep = show[2];
  const q = { F: 0, P: 0, T: 0 }, by = {};
  articles.forEach(a => { q[a.q]++; (by[a.f] ||= []).push(a); });
  const stories = live().filter(isStory);
  const row = f => {
    const mine = by[f.id] || [], mq = { F: 0, P: 0, T: 0 }; mine.forEach(a => { mq[a.q]++; });
    const latest = mine.reduce((m, a) => Math.max(m, a.time), -Infinity);
    const inStories = stories.filter(s => s.feeds.has(f.id)).length;
    const tags = cfgOf(f.id).tags;
    const sub = [f.video ? "YouTube channel" : f.domain, paywalled(f.id) ? "paywalled" : "", tags.join(", ")].filter(Boolean).join(" · ");
    const bad = f.health === "err" || f.health === "warn";
    const status = bad ? `<span class="sr-status ${f.health}" data-tip="${esc(`<b>${esc(f.note)}</b>`)}">${I(f.health === "err" ? "alert" : "clock")}<span>${esc(f.note)}</span></span>` : `<span class="sr-status"><span>${mine.length ? fmt(latest) : "no items"}</span></span>`;
    const num = (cls, n, unit) => `<span class="sr-num ${cls}${n ? "" : " zero"}">${n}<span class="u"> ${unit}</span></span>`;
    const full = mine.length ? `${pct(mq.F, mine.length)}%` : "–";
    const mix = mine.length ? `<b>${full} full text</b><span class='m'>${mq.F} full · ${mq.P} part · ${mq.T} teaser</span>` : "<b>No articles yet</b>";
    return `<li class="src-row${f.paused ? " paused" : ""}">
      <span class="sr-who">${fav(f.id)}<span class="sr-id"><b title="${esc(f.name)}">${esc(f.name)}</b><small title="${esc(sub)}">${esc(sub)}</small></span></span>
      <span class="sr-kind"><span>${esc(f.type)}</span><small>${esc(f.country)}</small></span>
      ${num("sr-arts", mine.length, mine.length === 1 ? "article" : "articles")}
      ${num("sr-stories", inStories, "in stories")}
      <span class="sr-text" data-tip="${esc(mix)}"><span class="qbar">${["F", "P", "T"].filter(k => mq[k]).map(k => `<i class="${k}" style="flex:${mq[k]}"></i>`).join("")}</span><span class="sr-pct u">${full} full text</span></span>
      ${status}
      <span class="sr-acts"><button class="switch" role="switch" aria-checked="${!f.paused}" aria-label="Fetch ${esc(f.name)}" data-act="pause" data-o="${f.id}"></button><button class="icon-btn sm" data-act="feedcfg" data-f="${f.id}" aria-label="Feed settings for ${esc(f.name)}" data-tip="${esc("<b>Feed settings</b>")}">${I("settings")}</button><button class="icon-btn sm" data-act="askremove" data-f="${f.id}" aria-label="Remove ${esc(f.name)}" data-tip="${esc("<b>Remove source</b>")}">${I("trash")}</button></span>
    </li>`;
  };
  const columns = `<div class="src-cols" aria-hidden="true"><span>Source</span><span class="sr-kind">Type</span><span class="sr-num">Articles</span><span class="sr-num">In stories</span><span>Full text</span><span>Latest</span><span></span></div>`;
  // a folder can be renamed any time, and deleted once it has no sources
  const tool = (act, fo, icon, label) => `<button class="icon-btn sm" data-act="${act}" data-f="${fo.id}" aria-label="${label} ${esc(fo.name)}" data-tip="${esc(`<b>${label} folder</b>`)}">${I(icon)}</button>`;
  const section = fo => {
    const all = feedsIn(fo.id), list = all.filter(keep), open = !st.sourcesShut.has(fo.id);
    if (show[0] !== "all" && !list.length) return "";
    const tools = tool("editfolder", fo, "edit", "Rename") + (all.length ? "" : tool("askremovefolder", fo, "trash", "Delete"));
    // problems are counted on the heading, so a folded folder doesn't hide them
    const count = (h, cls, label) => { const n = list.filter(f => f.health === h).length; return n ? `<span class="sf-flag ${cls}">${n} ${label}</span>` : ""; };
    const paused = list.filter(f => f.paused).length;
    const meta = `${count("err", "err", "failing")}${count("warn", "warn", "stale")}${paused ? `<span class="sf-flag">${paused} paused</span>` : ""}<span>${plural(list.length, "feed")}</span><span class="sf-arts">${plural(list.reduce((n, f) => n + (by[f.id]?.length || 0), 0), "article")}</span>`;
    const body = !open ? "" : list.length ? `${columns}<ul>${list.map(row).join("")}</ul>` : `<div class="empty">Empty. Move a source here from its Feed settings.</div>`;
    return `<section class="sf t-${toneOf(fo.id)}${open ? "" : " shut"}" data-folder="${fo.id}">
      <header class="sf-head" data-act="srcfold" data-f="${fo.id}"><h2 class="fold-h"><button type="button" class="sf-fold" aria-expanded="${open}">${I("chevD", "chev" + (open ? "" : " shut"))}<span class="sec-ico">${I("folder")}</span><span class="sf-name">${esc(fo.name)}</span></button></h2><span class="sf-meta">${meta}</span><span class="sf-tools">${tools}</span></header>
      ${body}
    </section>`;
  };
  const allShut = FOLDERS.length && FOLDERS.every(f => st.sourcesShut.has(f.id));
  const foldAll = FOLDERS.length > 1 ? `<button class="btn" data-act="srcfoldall" data-val="${allShut ? "open" : "shut"}">${I(allShut ? "chevD" : "chevR")}${allShut ? "Expand all" : "Collapse all"}</button>` : "";
  const counts = SHOWS.map(([v, label, f]) => {
    const n = FEEDS.filter(f).length;
    if (!n && v !== "all" && v !== st.srcShow) return "";
    const tone = v === "err" ? " err" : v === "warn" ? " warn" : v === "ok" ? " ok" : "";
    return `<button type="button" class="src-count${tone}" data-act="srcshow" data-val="${v}" aria-pressed="${show[0] === v}">${v === "all" ? `${label} <b>${n}</b>` : `<b>${n}</b> ${label}`}</button>`;
  }).filter(Boolean);
  const status = `<div class="src-status"><span class="src-counts">${counts.join("")}</span><span class="src-arts">${plural(articles.length, "article")} · ${pct(q.F, articles.length || 1)}% full text</span></div>`;
  const none = show[0] !== "all" && !FEEDS.some(keep) ? `<div class="empty">No ${show[1]} feeds.</div>` : "";
  return `${status}
    <div class="toolbar"><span class="qlegend"><span><i style="background:var(--c-green)"></i>full text</span><span><i style="background:var(--c-amber)"></i>partial</span><span><i style="background:var(--c-slate)"></i>teaser</span></span><span style="flex:1"></span>${foldAll}<button class="btn" data-act="addfolder">${I("folder")}New folder</button><button class="btn primary" data-act="addfeed">${I("plus")}Add feed</button></div>
    ${FOLDERS.map(section).join("")}${none}`;
}
