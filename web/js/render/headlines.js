import { bmBtn, fav, linkClose, linkOpen, qNote, seg, short, thumb } from "./common.js";
import { menu, menuChoice, menuSection } from "./menu.js";
import { observePreviews, previewHTML } from "../previews.js";
import { FD, FOLDERS, SM, articles, indep, mutedBy, paywalled, rankCmp, scopeOf, st, storyDataVersion, toneOf } from "../state.js";
import { $, I, esc, fmt, fmtTime, plural } from "../util.js";

/* ── All headlines: every article in the window. A search box, a Group menu and a Filters menu; filters that are set
   show as chips under the toolbar. The choices are kept in this browser. ── */
const KEY = "gz-headlines";
const GROUPS = [["story", "Story", "The story it belongs to, biggest first"], ["feed", "Source", "Each outlet's articles together"], ["hour", "Hour", "The hour it was published"], ["none", "None", "One list, newest first"]];
const TEXT = [["F", "Full text"], ["P", "Partial"], ["T", "Teaser"], ["W", "Paywalled"]];
const COV = [["any", "Any"], ["one", "Only one source"], ["three", "3 or more sources"]];
const ORDER = [["old", "Oldest first"], ["new", "Newest first"]];
const SHOW = 6;      // a story or source group shows this many articles until opened
const PAGE = 40;     // groups drawn at a time; moreHeadlines() adds the next lot near the bottom

function loadPrefs() {
  if (st.hlLoaded) return;
  st.hlLoaded = true;
  let p = {}; try { p = JSON.parse(localStorage.getItem(KEY)) || {}; } catch { /* none kept */ }
  st.hlGroup = GROUPS.some(g => g[0] === p.group) ? p.group : st.hlGroup || "story";
  st.hlText = new Set((p.text || []).filter(t => TEXT.some(x => x[0] === t)));
  st.hlCov = st.hlOne ? "one" : COV.some(c => c[0] === p.cov) ? p.cov : "any";
  st.hlKind = typeof p.kind === "string" ? p.kind : "";
  st.hlOrder = p.order === "new" ? "new" : "old";
  st.hlLook = p.look === "feed" ? "feed" : "list";
  st.hlOpen = new Set();
}
export function saveHeadlinePrefs() {
  st.hlOne = st.hlCov === "one";
  try { localStorage.setItem(KEY, JSON.stringify({ group: st.hlGroup, text: [...st.hlText], cov: st.hlCov, kind: st.hlKind, order: st.hlOrder, look: st.hlLook })); } catch { /* private mode */ }
}
// the "only one source" link on other pages lands here with that filter set
export function headlinesOneSource() { loadPrefs(); st.hlCov = "one"; saveHeadlinePrefs(); }

const pw = a => a.q !== "F" && paywalled(a.f);
const textOf = a => pw(a) ? "W" : a.q;
const covOk = (a, cov) => cov === "any" || (cov === "one" ? indep(SM[a.story]) === 1 : indep(SM[a.story]) >= 3);
function inScopeArts() {
  const { k, id } = scopeOf();
  return articles.filter(a => k === "all" || (k === "folder" && FD[a.f].folder === id) || (k === "feed" && a.f === id));
}
// each filter but `skip`: the counts beside a filter's options say what choosing it would show
function passes(a, q, skip = "") {
  return (skip === "text" || !st.hlText.size || st.hlText.has(textOf(a)))
    && (skip === "cov" || covOk(a, st.hlCov))
    && (skip === "kind" || !st.hlKind || FD[a.f].type === st.hlKind)
    && (!q || a.h.toLowerCase().includes(q));
}
const filterCount = () => st.hlText.size + (st.hlCov !== "any") + !!st.hlKind;

/* toolbar */
const num = n => Number(n).toLocaleString("en-US");
function groupMenu() {
  const cur = GROUPS.find(g => g[0] === st.hlGroup);
  return menu({ key: "hl-group", label: `Group: ${cur[1]}`, icon: "layers", cls: "hl-group-menu", body: menuSection("", GROUPS.map(([v, l, sub]) => menuChoice({ act: "hlgroup", val: v, on: st.hlGroup === v, label: l, sub })).join("")) });
}
function filterSections(base, q) {
  const count = (skip, ok) => num(base.filter(a => passes(a, q, skip) && ok(a)).length);
  const kinds = [...new Set(base.map(a => FD[a.f].type).filter(Boolean))].sort();
  return menuSection("Text", TEXT.map(([v, l]) => menuChoice({ act: "hltext", val: v, on: st.hlText.has(v), label: l, n: count("text", a => textOf(a) === v), attrs: 'role="menuitemcheckbox"' })).join(""))
    + menuSection("Coverage", COV.map(([v, l]) => menuChoice({ act: "hlcov", val: v, on: st.hlCov === v, label: l, n: count("cov", a => covOk(a, v)) })).join(""))
    + (kinds.length > 1 ? menuSection("Kind of outlet", [["", "All kinds"], ...kinds.map(k => [k, k])].map(([v, l]) => menuChoice({ act: "hlkind", val: v, on: st.hlKind === v, label: esc(l), n: count("kind", a => !v || FD[a.f].type === v) })).join("")) : "")
    + (st.hlGroup !== "none" ? menuSection("Within a group", ORDER.map(([v, l]) => menuChoice({ act: "hlorder", val: v, on: st.hlOrder === v, label: l })).join("")) : "")
    + `<div class="menu-foot"><button type="button" class="btn sm ghost" data-act="hlreset" ${filterCount() ? "" : "disabled"}>Reset</button></div>`;
}
function chips() {
  const c = [];
  st.hlText.forEach(v => c.push([`hltext`, v, TEXT.find(t => t[0] === v)[1]]));
  if (st.hlCov !== "any") c.push(["hlcov", "any", COV.find(x => x[0] === st.hlCov)[1]]);
  if (st.hlKind) c.push(["hlkind", "", st.hlKind]);
  return c.length ? `<div class="chips hl-chips">${c.map(([act, val, l]) => `<button type="button" class="chip on" data-act="${act}" data-val="${esc(val)}" aria-label="Remove filter: ${esc(l)}">${esc(l)}${I("x")}</button>`).join("")}<button type="button" class="btn sm ghost" data-act="hlreset">Clear</button></div>` : "";
}
export function viewHeadlines() {
  loadPrefs();
  const { k, id } = scopeOf(), base = inScopeArts(), q = st.hlQ.trim().toLowerCase();
  const n = filterCount(), filters = filterSections(base, q);
  return `<div class="toolbar hl-toolbar">
      <label class="search-box">${I("search")}<input type="search" id="hlSearch" placeholder="Filter ${num(base.length)} headlines" value="${esc(st.hlQ)}" aria-label="Filter headlines"></label>
      ${k === "feed" ? "" : `<span class="wide-only">${groupMenu()}</span>`}
      <span class="wide-only">${menu({ key: "hl-filters", label: "Filters", icon: "filter", count: n, on: !!n, body: filters, cls: "hl-filters" })}</span>
      <span class="narrow-only">${menu({ key: "hl-view", label: "View", icon: "filter", count: n, on: !!n, align: "right", body: (k === "feed" ? "" : menuSection("Group by", GROUPS.map(([v, l]) => menuChoice({ act: "hlgroup", val: v, on: st.hlGroup === v, label: l })).join(""))) + filters })}</span>
      ${k === "feed" ? "" : seg("hllook", st.hlLook, [["list", `${I("list")}Compact`], ["feed", `${I("image")}Feed`]], "round hl-look")}
      <span class="hl-count" id="hlCount"></span>
      ${k === "feed" ? `<button class="btn ghost sm" data-act="feedcfg" data-f="${id}">${I("settings")}Feed settings</button>` : ""}
    </div>${chips()}<div id="hlResults">${headlineResults()}</div>`;
}
export function markText(text, q) {
  if (!q) return esc(text);
  const lo = text.toLowerCase(); let out = "", i = 0, j;
  while ((j = lo.indexOf(q, i)) !== -1) { out += esc(text.slice(i, j)) + `<mark>${esc(text.slice(j, j + q.length))}</mark>`; i = j + q.length; }
  return out + esc(text.slice(i));
}

// What is listed: groups of articles, in order (one feed's cards are one group)
let listVersion, lastList;
function listed() {
  loadPrefs();
  const q = st.hlQ.trim().toLowerCase(), { k, id } = scopeOf();
  const view = [k, id, st.hlGroup, [...st.hlText].join(""), st.hlCov, st.hlKind, st.hlOrder, q].join("|");
  if (listVersion === storyDataVersion && lastList?.view === view) return lastList;
  lastList = buildList(q, k, view);
  listVersion = storyDataVersion;
  return lastList;
}
function buildList(q, k, view) {
  const arts = inScopeArts().filter(a => passes(a, q));
  const newest = (a, b) => b.time - a.time, within = st.hlOrder === "new" ? newest : (a, b) => a.time - b.time;
  if (k === "feed") return { q, view, cards: true, total: arts.length, groups: [["all", arts.sort(newest)]] };
  if (st.hlGroup === "none") {
    arts.sort(newest);
    const groups = [];
    for (let i = 0; i < arts.length; i += 100) groups.push([`n${i}`, arts.slice(i, i + 100)]);
    return { q, view, total: arts.length, groups };
  }
  const groups = new Map(), keyOf = a => st.hlGroup === "story" ? a.story : st.hlGroup === "feed" ? a.f : Math.floor(a.time / 60);
  arts.forEach(a => { const kk = keyOf(a); if (!groups.has(kk)) groups.set(kk, []); groups.get(kk).push(a); });
  const entries = [...groups.entries()];
  if (st.hlGroup === "story") {
    const order = new Map(FOLDERS.map((f, i) => [f.id, i]));
    entries.sort((a, b) => (order.get(SM[a[0]].folder) ?? -1) - (order.get(SM[b[0]].folder) ?? -1) || rankCmp(SM[a[0]], SM[b[0]]));
  }
  else if (st.hlGroup === "feed") entries.sort((a, b) => FD[a[0]].idx - FD[b[0]].idx);
  else entries.sort((a, b) => b[0] - a[0]);
  entries.forEach(([, list]) => list.sort(within));
  return { q, view, total: arts.length, groups: entries };
}

function card(a, q) {
  const s = SM[a.story];
  return `<div class="fcard t-${toneOf(s.folder)}">${thumb(a.img)}<div class="body">${linkOpen(a.link, "h")}${markText(a.h, q)}${linkClose(a.link)}${previewHTML(a)}<div class="ft"><span>${fmt(a.time)}</span>${label(a)}${s.feeds.size > 1 ? `<button class="chip plain" data-act="story" data-id="${s.id}">In a ${s.feeds.size}-source story</button>` : "<span>only here</span>"}<span class="ft-end">${bmBtn(a)}</span></div></div></div>`;
}
// only the exceptions are named, in a pill: full text is the normal case
const label = a => qNote(a.q, a.f);
function row(a, q) {
  const bySource = st.hlGroup === "feed";
  if (st.hlLook === "feed") return feedRow(a, q, bySource);
  return `<div class="hl-row${mutedBy(SM[a.story]) ? " muted" : ""}${bySource ? " no-src" : ""}">${bySource ? "" : `${fav(a.f)}<span class="src">${esc(short(FD[a.f].name))}</span>`}${linkOpen(a.link, "h")}${markText(a.h, q)}${linkClose(a.link)}${label(a)}<time>${fmt(a.time)}</time>${bmBtn(a)}</div>`;
}
// Feed: a picture filling the row's height, the source and time over a larger headline, and the opening lines
function feedRow(a, q, bySource) {
  return `<div class="hlf-row${mutedBy(SM[a.story]) ? " muted" : ""}">${thumb(a.img, "hlf-thumb")}<div class="hlf-body">
    <div class="hlf-meta">${bySource ? "" : `${fav(a.f, "sm")}<span class="src">${esc(short(FD[a.f].name))}</span><span aria-hidden="true">·</span>`}<time>${fmt(a.time)}</time>${label(a)}</div>
    ${linkOpen(a.link, "h")}${markText(a.h, q)}${linkClose(a.link)}${previewHTML(a)}</div>${bmBtn(a)}</div>`;
}
function groupHead(kk, n) {
  if (st.hlGroup === "story") { const s = SM[kk]; return `<header class="hl-head t-${toneOf(s.folder)}"><span class="fdot"></span><button data-act="story" data-id="${s.id}"><h3>${esc(s.title)}</h3></button><span class="n">${plural(s.feeds.size, "source")} · ${plural(n, "article")}</span></header>`; }
  if (st.hlGroup === "feed") return `<header class="hl-head t-${toneOf(FD[kk].folder)}">${fav(kk)}<h3 class="sans">${esc(FD[kk].name)}</h3><span class="n">${esc(FD[kk].type || "")}${FD[kk].type ? " · " : ""}${plural(n, "article")}</span></header>`;
  if (st.hlGroup === "hour") return `<header class="hl-head hour"><h3 class="sans">${fmt(kk * 60)} – ${fmtTime(kk * 60 + 60)}</h3><span class="n">${plural(n, "article")}</span></header>`;
  return "";
}
function groupHTML([kk, list], q) {
  const capped = (st.hlGroup === "story" || st.hlGroup === "feed") && !st.hlOpen.has(String(kk)) && list.length > SHOW + 1;
  const rows = capped ? list.slice(0, SHOW) : list;
  return `<div class="hl-group${st.hlLook === "feed" ? " feed" : ""}" data-g="${esc(kk)}" style="--rows:${rows.length}">${groupHead(kk, list.length)}${rows.map(a => row(a, q)).join("")}${capped ? `<button type="button" class="hl-more" data-act="hlopen" data-g="${esc(kk)}">+${list.length - SHOW} more ${st.hlGroup === "story" ? "from this story" : "from " + esc(short(FD[kk].name))}</button>` : ""}</div>`;
}
export function headlineResults() {
  const l = listed();
  if (l.view !== st.hlView) { st.hlView = l.view; st.hlShown = PAGE; }  // a new list starts at the top
  queueMicrotask(() => { const c = $("#hlCount"); if (c) c.textContent = l.total === articles.length ? "" : `${num(l.total)} ${l.total === 1 ? "headline" : "headlines"}`; });
  if (!l.total) return `<div class="empty">No headlines match${filterCount() ? ` these filters. <button type="button" class="btn sm" data-act="hlreset">Clear filters</button>` : "."}</div>`;
  if (l.cards) return `<div class="feed-cards">${l.groups[0][1].slice(0, st.hlShown * 3).map(a => card(a, l.q)).join("")}</div>`;
  return l.groups.slice(0, st.hlShown).map(g => groupHTML(g, l.q)).join("");
}
// Add the next lot below what is there. Nothing already drawn moves, and the search box keeps its focus.
export function moreHeadlines() {
  const l = listed(), from = st.hlShown;
  if (l.view !== st.hlView) return;
  if (l.cards) {
    const all = l.groups[0][1]; if (from * 3 >= all.length) return;
    st.hlShown += PAGE;
    const t = document.createElement("template"); t.innerHTML = all.slice(from * 3, st.hlShown * 3).map(a => card(a, l.q)).join("");
    $("#hlResults .feed-cards")?.append(t.content); observePreviews(); return;
  }
  if (from >= l.groups.length) return;
  st.hlShown += PAGE;
  const t = document.createElement("template");
  t.innerHTML = l.groups.slice(from, st.hlShown).map(g => groupHTML(g, l.q)).join("");
  $("#hlResults").append(t.content);
  observePreviews();
}
// "+N more": that group alone is drawn again, open
export function openHeadlineGroup(kk) {
  st.hlOpen.add(String(kk));
  const l = listed(), g = l.groups.find(x => String(x[0]) === String(kk)), el = $(`.hl-group[data-g="${CSS.escape(String(kk))}"]`);
  if (g && el) { el.outerHTML = groupHTML(g, l.q); observePreviews(); }
}
