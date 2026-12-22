// The Coverage page: a grid of one folder's stories (rows) by its sources (columns, grouped by kind of outlet). A lit
// cell is a source that ran the story. Picking a row opens how the story spread, under it.
import { fav, noData, sThumb, seg, short } from "./common.js";
import { menu, menuChoice, menuSection } from "./menu.js";
import { FD, FM, S, copyOf, feedsIn, indep, live, rankCmp, scopeFolders, scopeOf, st, toneOf } from "../state.js";
import { I, esc, fmt, fmtTick, plural } from "../util.js";

const ORDERS = [["outlets", "Most outlets", "The most outlets first"], ["newest", "Newest", "The latest coverage first"], ["gaps", "Biggest gaps", "The most feeds that didn't run it"], ["fast", "Fastest spread", "The most feeds within its first hour"]];
const PAGE = 25;
const minimum = () => S.coverageMinSources || S.minSources;
export const coverageEligible = s => indep(s) >= minimum();
const unavailable = f => f.paused || noData(f);
// "Fastest spread" isn't a value the server keeps, so this browser keeps it
const sortKey = () => { try { if (localStorage.getItem("gz-cov-sort") === "fast") return "fast"; } catch { /* private mode */ } return S.coverageSort; };
export function setCoverageSort(v) {
  try { v === "fast" ? localStorage.setItem("gz-cov-sort", "fast") : localStorage.removeItem("gz-cov-sort"); } catch { /* private mode */ }
  if (v !== "fast") S.coverageSort = v;
}
// the folder: the scope's own, or with All feeds the one picked here
export function coverageFolder() {
  const { k, id } = scopeOf();
  if (k === "folder") return FM[id];
  if (k === "feed") return FM[FD[id].folder];
  const folders = scopeFolders();
  return folders.find(f => f.id === st.cgFolder) || folders[0];
}

export function comparedSources(folder) {
  const all = feedsIn(folder), ids = S.coverageSources[folder];
  const selected = Array.isArray(ids) ? all.filter(f => ids.includes(f.id)) : [];
  return selected.length ? selected : all;
}
// each source's first article in the story, earliest first
const firsts = (s, ids) => { const seen = new Set(); return s.arts.filter(a => ids.has(a.f) && !seen.has(a.f) && seen.add(a.f)); };
const inFirstHour = (s, ids) => firsts(s, ids).filter(a => a.time - s.first <= 60).length;

const folderStories = (folder, stories) => stories.filter(s => s.folder === folder && coverageEligible(s));
export function coverageStories(folder, all = comparedSources(folder), stories = live()) {
  const list = folderStories(folder, stories), key = sortKey();
  if (key === "newest") return list.sort((a, b) => b.last - a.last || rankCmp(a, b));
  if (key === "gaps") {
    const available = all.filter(f => !unavailable(f));
    const gaps = new Map(list.map(s => [s.id, available.filter(f => !s.feeds.has(f.id)).length]));
    return list.sort((a, b) => gaps.get(b.id) - gaps.get(a.id) || rankCmp(a, b));
  }
  if (key === "fast") {
    const ids = new Set(all.map(f => f.id)), fast = new Map(list.map(s => [s.id, inFirstHour(s, ids)]));
    return list.sort((a, b) => fast.get(b.id) - fast.get(a.id) || rankCmp(a, b));
  }
  return list.sort(rankCmp);
}
// a story picked from elsewhere: enough rows drawn to hold it
export function revealCoverageStory(s) {
  const rank = coverageStories(s.folder).indexOf(s);
  if (rank < 0) return false;
  if (rank >= st.cgN) st.cgN = Math.ceil((rank + 1) / PAGE) * PAGE;
  return true;
}
export function setCoverageLimit(n) { st.cgN = n; }
// two ways to see it: the compact grid, or a feed of cards; this browser keeps the choice
// a phone has no room for the grid's column of names, so it always gets Feed, whose icons sit under their kind of outlet
const narrow = () => matchMedia("(max-width: 759px)").matches;
export const coverageView = () => { if (narrow()) return "feed"; try { return localStorage.getItem("gz-cov-view") === "feed" ? "feed" : "grid"; } catch { return "grid"; } };
export function setCoverageView(v) { try { localStorage.setItem("gz-cov-view", v); } catch { /* private mode */ } }

// the columns: sources by kind of outlet, each kind in the folder's own order
function columns(all) {
  const kinds = [...new Set(all.map(f => f.type || "Other"))];
  return kinds.map(t => [t, all.filter(f => (f.type || "Other") === t)]);
}
const COL = 18;  // a column: its outlet's icon at this size, and the 16px squares centred under it
const gridCols = groups => `28px minmax(0, 1fr) 52px ${groups.map(([, l]) => `repeat(${l.length}, ${COL}px)`).join(" 10px ")}`;
// every row is as wide as the widest it needs, so the columns line up and a narrow window scrolls the grid sideways
const gridWidth = groups => { const n = groups.reduce((k, [, l]) => k + l.length, 0), tracks = 3 + n + groups.length - 1; return 28 + 200 + 52 + n * COL + (groups.length - 1) * 10 + (tracks - 1) * 3; };
function cell(s, f, cp, c) {
  const a = s.arts.find(x => x.f === f.id);
  const cls = !a ? (unavailable(f) ? "nd" : "") : cp[f.id] ? "cp" : a.time - s.first <= 60 ? "a" : "b";
  return `<i class="${cls}" data-c="${c}"></i>`;
}
function spreadChart(s, ids) {
  const W = 640, H = 120, L = 30, R = 12, T = 10, B = 22, arts = firsts(s, ids), n = ids.size;
  if (!arts.length) return "";
  const t0 = s.first, t1 = Math.max(arts.at(-1).time, t0 + 60) + 10, x = t => L + (t - t0) / (t1 - t0) * (W - L - R), y = k => T + (1 - k / n) * (H - T - B);
  let d = `M${x(t0)},${y(0)}`;
  arts.forEach((a, i) => { d += ` H${x(a.time).toFixed(1)} V${y(i + 1).toFixed(1)}`; });
  d += ` H${x(t1)}`;
  const step = [30, 60, 120, 180, 360, 720].find(v => (t1 - t0) / v <= 6) || 1440;
  let g = `<line class="g" x1="${L}" x2="${W - R}" y1="${y(n)}" y2="${y(n)}"/><text class="yl" x="${L - 6}" y="${y(n) + 4}" text-anchor="end">${n}</text><text class="yl" x="${L - 6}" y="${y(0) + 4}" text-anchor="end">0</text>`;
  for (let m = Math.ceil(t0 / step) * step; m <= t1; m += step) g += `<line class="g" x1="${x(m)}" x2="${x(m)}" y1="${T}" y2="${H - B}" stroke-dasharray="2 4"/><text class="xl" x="${x(m)}" y="${H - 6}" text-anchor="middle">${fmtTick(m)}</text>`;
  const hour = x(Math.min(t1, t0 + 60));
  g += `<rect class="hr" x="${x(t0)}" y="${T}" width="${hour - x(t0)}" height="${H - T - B}"/>`;
  g += `<path class="ln" d="${d}"/>` + arts.map((a, i) => `<circle class="pt" cx="${x(a.time).toFixed(1)}" cy="${y(i + 1).toFixed(1)}" r="3"><title>${esc(FD[a.f].name)} · ${fmt(a.time)}</title></circle>`).join("");
  return `<svg class="cv-chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Feeds that had run the story, over time">${g}</svg>`;
}
function spread(s, all) {
  const ids = new Set(all.map(f => f.id)), arts = firsts(s, ids), cp = copyOf(s);
  const missed = all.filter(f => !s.feeds.has(f.id)), silent = missed.filter(f => !unavailable(f)), unknown = missed.filter(unavailable);
  const first = arts[0], hour = inFirstHour(s, ids);
  const who = list => list.map(f => esc(short(f.name))).join(", ");
  return `<div class="cv-spread" id="cv-spread">
    <header><h3>How it spread</h3><span class="cv-sum">${first ? `First by <b>${esc(short(FD[first.f].name))}</b> at ${fmt(first.time)} · <b>${hour}</b> within the hour · <b>${arts.length}</b> of ${all.length} by now` : "None of these feeds ran it"}</span>
      <span class="cv-acts"><button type="button" class="btn sm" data-act="story" data-id="${s.id}">Open story${I("chevR")}</button></span></header>
    ${spreadChart(s, ids)}
    <div class="cv-who">
      <div><h4>First five</h4><p class="chips">${arts.slice(0, 5).map(a => `<span class="chip">${fav(a.f, "sm")}${esc(short(FD[a.f].name))}${cp[a.f] ? ` <small>copy</small>` : ""}</span>`).join("")}</p></div>
      <div><h4>Didn't run it <span>${silent.length}</span>${unknown.length ? ` <span class="cv-nd">${unknown.length} no data</span>` : ""}</h4><p>${silent.length ? who(silent) : "Every feed with data ran it."}</p>${unknown.length ? `<p class="cv-ndl">No data: ${who(unknown)}</p>` : ""}</div>
    </div></div>`;
}

export function viewCoverage() {
  const fo = coverageFolder();
  if (!fo) return `<div class="empty">No feeds yet.</div>`;
  const { k, id } = scopeOf(), all = comparedSources(fo.id), groups = columns(all), cols = groups.flatMap(([, l]) => l);
  const list = coverageStories(fo.id, all), shown = list.slice(0, st.cgN || PAGE), key = sortKey();
  const minimums = [[0, `App default (${S.minSources})`], ...Array.from({ length: 9 }, (_, i) => [i + 2, `${i + 2} or more`])];
  const folderMenu = k === "all" && scopeFolders().length > 1 ? menu({ key: "cv-folder", label: `Folder: ${esc(fo.name)}`, icon: "folder", body: menuSection("", scopeFolders().map(f => menuChoice({ act: "cgfolder", val: f.id, on: f.id === fo.id, label: esc(f.name), n: folderStories(f.id, live()).length })).join("")) }) : "";
  const bar = `<div class="toolbar cv-toolbar">
      ${folderMenu}
      ${menu({ key: "cv-sort", label: `Sort: ${ORDERS.find(o => o[0] === key)[1]}`, icon: "sort", body: menuSection("", ORDERS.map(([v, l, sub]) => menuChoice({ act: "cvsort", val: v, on: key === v, label: l, sub })).join("")) })}
      ${menu({ key: "cv-min", label: S.coverageMinSources ? `At least ${S.coverageMinSources} outlets` : `At least ${S.minSources} outlets`, icon: "filter", on: !!S.coverageMinSources, body: menuSection("Outlets", minimums.map(([v, l]) => menuChoice({ act: "cvmin", val: v, on: S.coverageMinSources === v, label: l })).join("")) })}
      <button type="button" class="btn" data-act="cgsources" data-f="${esc(fo.id)}">${I("users")}Feeds: ${all.length === feedsIn(fo.id).length ? `All ${all.length}` : `${all.length} of ${feedsIn(fo.id).length}`}</button>
      ${seg("cvview", coverageView(), [["grid", `${I("grid")}Compact`], ["feed", `${I("image")}Feed`]], "round cv-view")}
      <span class="cv-legend" aria-hidden="true"><span class="k-a"><i class="a"></i>first hour</span><span class="k-b"><i class="b"></i>later</span><span class="k-cp"><i class="cp"></i>copy</span><span><i class="nd"></i>no data</span></span>
    </div>`;
  if (!shown.length) return `${bar}<p class="sv-empty">${I("grid")}No ${esc(fo.name)} story has ${minimum()} or more outlets yet.</p>`;
  const picked = k === "feed" ? id : null, sel = shown.find(s => s.id === st.cgSel);
  const more = list.length > shown.length ? `<button type="button" class="btn ghost cv-more" data-act="cgn" data-val="${shown.length + PAGE}">Show ${Math.min(PAGE, list.length - shown.length)} more</button>` : "";
  if (coverageView() === "feed") return `${bar}<ol class="cvf t-${toneOf(fo.id)}">${shown.map((s, i) => feedCard(s, i, groups, cols, all, s === sel, picked)).join("")}</ol>${more}`;
  const head = `<div class="cv-row cv-kinds" aria-hidden="true"><span></span><span class="cv-n-stories"><b>${list.length}</b>${list.length === 1 ? "story" : "stories"} in ${esc(fo.name)}</span><span></span>${groups.map(([t, l]) => `<span class="cv-kind" style="grid-column: span ${l.length}">${l.length > 1 ? esc(t) : ""}</span>`).join(`<span></span>`)}</div>
    <div class="cv-row cv-heads"><span></span><span></span><span></span>${groups.map(([t, l]) => l.map(f => `<button type="button" class="cv-col${f.id === picked ? " picked" : ""}" data-act="cvsrc" data-f="${f.id}" data-c="${cols.indexOf(f)}" aria-label="${esc(f.name)}: its blindspots" data-tip="${esc(`<b>${esc(f.name)}</b><span class='m'>${esc(t)}</span>`)}">${fav(f.id, "sm")}</button>`).join("")).join(`<span></span>`)}</div>`;
  const rows = shown.map((s, i) => {
    const cp = copyOf(s), n = cols.filter(f => s.feeds.has(f.id)).length, on = s === sel;
    const cells = groups.map(([, l]) => l.map(f => cell(s, f, cp, cols.indexOf(f))).join("")).join("<span></span>");
    return `<li class="${on ? "on" : ""}"><button type="button" class="cv-row cv-story" data-act="cgpick" data-id="${s.id}" aria-expanded="${on}"><span class="rank">${i + 1}</span><span class="h">${esc(s.title)}</span><span class="n"><b>${n}</b>/${cols.length}</span>${cells}</button>${on ? spread(s, all) : ""}</li>`;
  }).join("");
  return `${bar}<section class="panel cv t-${toneOf(fo.id)}" style="--cols:${gridCols(groups)};--minw:${gridWidth(groups)}px">${head}<ol class="cv-rows">${rows}</ol>
    ${more}</section>`;
}
// Feed: one card per story, its picture and headline large, and every source as its icon under its kind of outlet:
// lit if it ran the story (glowing in its first hour, outlined for a copy), faded if it didn't, struck if no data
function feedCard(s, i, groups, cols, all, on, picked) {
  const cp = copyOf(s), ids = new Set(cols.map(f => f.id)), arts = firsts(s, ids), first = arts[0], n = arts.length;
  const state = f => { const a = s.arts.find(x => x.f === f.id); return !a ? (unavailable(f) ? "nd" : "no") : cp[f.id] ? "cp" : a.time - s.first <= 60 ? "a" : "b"; };
  const word = { a: "ran it in the first hour", b: "ran it later", cp: "ran a copy", nd: "no data", no: "didn't run it" };
  const icon = f => { const k = state(f); return `<span class="cvf-src ${k}${f.id === picked ? " picked" : ""}" data-tip="${esc(`<b>${esc(f.name)}</b><span class='m'>${word[k]}</span>`)}">${fav(f.id, "sm")}</span>`; };
  return `<li class="${on ? "on" : ""}"><button type="button" class="cvf-card cv-story" data-act="cgpick" data-id="${s.id}" aria-expanded="${on}">
      ${sThumb(s, "cvf-thumb")}
      <span class="cvf-body">
        <span class="cvf-meta"><span class="cvf-rank">${i + 1}</span><b>${n}</b> of ${cols.length} feeds${first ? ` · first by ${esc(short(FD[first.f].name))} at ${fmt(first.time)} · ${inFirstHour(s, ids)} within the hour` : ""}</span>
        <span class="cvf-h">${esc(s.title)}</span>
        <span class="cvf-kinds">${groups.map(([t, l]) => `<span class="cvf-kind"><span class="lab">${esc(t)}</span><span class="cvf-srcs">${l.map(icon).join("")}</span></span>`).join("")}</span>
      </span></button>${on ? spread(s, all) : ""}</li>`;
}
