// The Coverage page: one folder's stories ranked on one side; on the other, who covered the picked one and who didn't.
import { fav, feedTip, noData, seg, short } from "./common.js";
import { FD, S, copyOf, feedsIn, indep, live, rankCmp, scopeFolders, scopeOf, st, toneOf } from "../state.js";
import { I, esc, fmt, pct, plural } from "../util.js";

const ORDERS = [["outlets", "Most independent sources"], ["newest", "Newest coverage"], ["gaps", "Most coverage gaps"]];
const minimum = () => S.coverageMinSources || S.minSources;
export const coverageEligible = s => indep(s) >= minimum();
const unavailable = f => f.paused || noData(f);
const currentFolder = (folders = scopeFolders()) => folders.find(f => f.id === st.cgFolder) || folders[0];

export function comparedSources(folder) {
  const all = feedsIn(folder), ids = S.coverageSources[folder];
  const selected = Array.isArray(ids) ? all.filter(f => ids.includes(f.id)) : [];
  return selected.length ? selected : all;
}

const folderStories = (folder, stories) => stories.filter(s => s.folder === folder && coverageEligible(s));
export function coverageStories(folder, all = comparedSources(folder), stories = live()) {
  const list = folderStories(folder, stories);
  if (S.coverageSort === "newest") return list.sort((a, b) => b.last - a.last || rankCmp(a, b));
  if (S.coverageSort === "gaps") {
    const available = all.filter(f => !unavailable(f));
    const gaps = new Map(list.map(s => [s.id, available.filter(f => !s.feeds.has(f.id)).length]));
    return list.sort((a, b) => gaps.get(b.id) - gaps.get(a.id) || rankCmp(a, b));
  }
  return list.sort(rankCmp);
}

// Expand the temporary row limit when a selection moves down the sorted list.
function revealRank(rank) {
  if (st.cgN !== "all" && rank >= st.cgN) st.cgN = rank < 12 ? 12 : "all";
}

export function revealCoverageStory(s) {
  const rank = coverageStories(s.folder).indexOf(s);
  if (rank < 0) return false;
  revealRank(rank);
  return true;
}

export function setCoverageLimit(limit) {
  st.cgN = limit;
  const folder = currentFolder();
  if (folder && limit !== "all" && !coverageStories(folder.id).slice(0, limit).some(s => s.id === st.cgSel)) st.cgSel = null;
}

// each source's first article in the story, earliest first
const firsts = (s, all) => {
  const compared = new Set(all.map(f => f.id)), seen = new Set();
  return s.arts.filter(a => compared.has(a.f) && !seen.has(a.f) && seen.add(a.f));
};

function detail(s, all, picked) {
  const arts = firsts(s, all), cp = copyOf(s), missed = all.filter(f => !s.feeds.has(f.id));
  const silent = missed.filter(f => !unavailable(f)), unknown = missed.filter(unavailable);
  const types = [...new Set(all.map(f => f.type))].map(t => {
    const list = all.filter(f => f.type === t);
    return { t, n: list.length, on: list.filter(f => s.feeds.has(f.id)).length };
  });
  // type boxes fill every row: all in one up to six, else two rows; a narrow pane takes three a row, never leaving one alone
  const n = types.length, per = n <= 6 ? n : Math.ceil(n / 2), narrow = n === 4 ? 2 : n % 3 === 1 ? 4 : 3;
  const hl = id => id === picked ? " hl" : "";
  const covered = arts.map((a, i) => `<button class="cv-src${hl(a.f)}" data-act="article" data-s="${s.id}" data-o="${a.f}" data-tip="${feedTip(FD[a.f], s)}">${fav(a.f)}<span class="who"><b>${esc(short(FD[a.f].name))}</b><small>${fmt(a.time)}${i ? "" : ` · <em>first</em>`}${cp[a.f] ? ` · copy of ${esc(short(FD[cp[a.f]].name))}` : ""}</small></span></button>`).join("");
  const gap = (f, why) => `<span class="cv-src off${hl(f.id)}" data-tip="${feedTip(f, s)}">${fav(f.id)}<span class="who"><b>${esc(short(f.name))}</b><small>${esc(why)}</small></span></span>`;
  const group = (title, n, body) => n ? `<h5>${title} <span>${n}</span></h5><div class="cv-srcs">${body}</div>` : "";
  return `<div class="cv-detail">
    <button class="cv-title" data-act="story" data-id="${s.id}"><span>${esc(s.title)}</span><span class="open-label">Open story</span>${I("chevR")}</button>
    <div class="cv-types" style="--per:${per};--per-narrow:${narrow}">${types.map(r => `<div class="cv-type${r.on ? "" : " none"}"><span>${esc(r.t)}</span><b>${r.on}<small>/${r.n}</small></b><span class="meter"><i style="width:${pct(r.on, r.n)}%"></i></span></div>`).join("")}</div>
    ${group("No coverage in this window", silent.length, silent.map(f => gap(f, f.type)).join(""))}
    ${group("No data", unknown.length, unknown.map(f => gap(f, f.paused ? "Paused" : f.note || "Feed problem")).join(""))}
    ${group("Covered it, earliest first", arts.length, covered)}</div>`;
}

export function viewCoverage() {
  const { k, id } = scopeOf(), folders = scopeFolders(), picked = k === "feed" ? id : null;
  const fo = currentFolder(folders);
  if (!fo) return `<div class="empty">No sources yet.</div>`;
  const tone = toneOf(fo.id), all = comparedSources(fo.id), stories = live();
  let list = coverageStories(fo.id, all, stories);
  revealRank(list.findIndex(s => s.id === st.cgSel));
  if (st.cgN !== "all") list = list.slice(0, st.cgN);
  const tabs = folders.length > 1 ? seg("cgfolder", fo.id, folders.map(f => [f.id, `${esc(f.name)} <small>${folderStories(f.id, stories).length}</small>`]), "cg-folders") : "";
  const highlighting = all.some(f => f.id === picked) ? picked : null;
  const had = highlighting ? list.filter(s => s.feeds.has(highlighting)).length : 0;
  const select = (key, label, icon, choices) => `<label class="cv-option"><span class="cv-label">${label}</span>
    <span class="cv-select">${I(icon)}<select class="cv-control" data-coverage="${key}">${choices.map(([value, name]) => `<option value="${value}"${S[key] === value ? " selected" : ""}>${name}</option>`).join("")}</select>${I("chevD", "cv-chevron")}</span></label>`;
  const minimums = [[0, `App default (${S.minSources})`], ...Array.from({ length: 9 }, (_, i) => [i + 2, i + 2])];
  const bar = `<div class="toolbar cv-toolbar">${tabs}${seg("cgn", st.cgN, [[8, "Top 8"], [12, "Top 12"], ["all", "All matching"]])}
    <div class="cv-controls t-${tone}">
      ${select("coverageSort", "Sort by", "sort", ORDERS)}
      ${select("coverageMinSources", "Minimum independent sources", "filter", minimums)}
      ${all.length ? `<button type="button" class="cv-control cv-compare" data-act="cgsources" data-f="${esc(fo.id)}">${I("users")}<span>Compare sources</span><span class="cv-source-count"><span class="sr"> · </span>${all.length === feedsIn(fo.id).length ? "All" : all.length}</span></button>` : ""}
    </div>
    ${highlighting ? `<span class="tag">${esc(FD[highlighting].name)} · covered ${had} of ${plural(list.length, "story", "stories")}</span>` : ""}</div>`;
  if (!list.length) return `${bar}<section class="panel t-${tone}"><div class="empty">No stories meet the minimum of ${minimum()} independent sources.</div></section>`;

  const sel = list.find(s => s.id === st.cgSel) || list[0];
  const rows = list.map((s, i) => {
    const on = s === sel, open = s.id === st.cgSel, count = all.filter(f => s.feeds.has(f.id)).length;
    const mine = highlighting && s.feeds.has(highlighting);
    const label = mine ? "covered" : highlighting && unavailable(FD[highlighting]) ? "no data" : "missed";
    return `<li class="${on ? "on" : ""}${open ? " open" : ""}"><button class="cv-story" data-act="cgpick" data-id="${s.id}" aria-pressed="${on}"><span class="rank">${i + 1}</span><span class="h">${esc(s.title)}</span>
      <span class="reach"><span class="meter"><i style="width:${pct(count, all.length)}%"></i></span><span class="n"><b>${count}</b> of ${all.length}</span>${highlighting ? `<span class="mine${mine ? " yes" : ""}">${I(mine ? "check" : label === "no data" ? "info" : "x")}${label}</span>` : ""}</span></button>
      ${open ? `<div class="cv-inline">${detail(s, all, highlighting)}</div>` : ""}</li>`;
  }).join("");
  return `${bar}<div class="cv t-${tone}"><section class="panel cv-list"><header><h3>${I("folder")}${esc(fo.name)}</h3><span class="pmeta">${plural(list.length, "story", "stories")}</span></header><ol>${rows}</ol></section>
    <section class="panel cv-side">${detail(sel, all, highlighting)}</section></div>`;
}
