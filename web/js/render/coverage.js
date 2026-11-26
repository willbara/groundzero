// The Coverage page: one folder's stories ranked on one side; on the other, who covered the picked one and who didn't.
import { fav, feedTip, noData, seg, short } from "./common.js";
import { FD, FM, S, copyOf, feedsIn, multi, scopeFolders, scopeOf, st, toneOf, typesIn } from "../state.js";
import { I, esc, fmt, pct, plural } from "../util.js";

// each source's first article in the story, earliest first
const firsts = s => { const seen = new Set(); return s.arts.filter(a => !seen.has(a.f) && seen.add(a.f)); };

function detail(s, all, picked) {
  const arts = firsts(s), cp = copyOf(s), missed = all.filter(f => !s.feeds.has(f.id));
  const silent = missed.filter(f => !noData(f)), unknown = missed.filter(noData);
  const types = typesIn(all[0].folder).map(t => { const list = all.filter(f => f.type === t); return { t, n: list.length, on: list.filter(f => s.feeds.has(f.id)).length }; });
  // type boxes fill every row: all in one up to six, else two rows; a narrow pane takes three a row, never leaving one alone
  const n = types.length, per = n <= 6 ? n : Math.ceil(n / 2), narrow = n === 4 ? 2 : n % 3 === 1 ? 4 : 3;
  const hl = id => id === picked ? " hl" : "";
  const covered = arts.map((a, i) => `<button class="cv-src${hl(a.f)}" data-act="article" data-s="${s.id}" data-o="${a.f}" data-tip="${feedTip(FD[a.f], s)}">${fav(a.f)}<span class="who"><b>${esc(short(FD[a.f].name))}</b><small>${fmt(a.time)}${i ? "" : ` · <em>first</em>`}${cp[a.f] ? ` · copy of ${esc(short(FD[cp[a.f]].name))}` : ""}</small></span></button>`).join("");
  const gap = (f, why) => `<span class="cv-src off${hl(f.id)}" data-tip="${feedTip(f, s)}">${fav(f.id)}<span class="who"><b>${esc(short(f.name))}</b><small>${esc(why)}</small></span></span>`;
  const group = (title, n, body) => n ? `<h5>${title} <span>${n}</span></h5><div class="cv-srcs">${body}</div>` : "";
  return `<div class="cv-detail">
    <button class="cv-title" data-act="story" data-id="${s.id}"><span>${esc(s.title)}</span><span class="open-label">Open story</span>${I("chevR")}</button>
    <div class="cv-types" style="--per:${per};--per-narrow:${narrow}">${types.map(r => `<div class="cv-type${r.on ? "" : " none"}"><span>${esc(r.t)}</span><b>${r.on}<small>/${r.n}</small></b><span class="meter"><i style="width:${pct(r.on, r.n)}%"></i></span></div>`).join("")}</div>
    ${group("Didn't cover it", silent.length, silent.map(f => gap(f, f.type)).join(""))}
    ${group("No data", unknown.length, unknown.map(f => gap(f, f.note || "feed problem")).join(""))}
    ${group("Covered it, earliest first", arts.length, covered)}</div>`;
}

export function viewCoverage() {
  const { k, id } = scopeOf(), folders = scopeFolders(), picked = k === "feed" ? id : null;
  const fo = folders.find(f => f.id === st.cgFolder) || folders[0];
  if (!fo) return `<div class="empty">No sources yet.</div>`;
  let list = multi(fo.id); if (st.cgN !== "all") list = list.slice(0, st.cgN);
  const tone = toneOf(fo.id), all = feedsIn(fo.id);
  const tabs = folders.length > 1 ? seg("cgfolder", fo.id, folders.map(f => [f.id, `${esc(FM[f.id].name)} <small>${multi(f.id).length}</small>`]), "cg-folders") : "";
  const had = picked ? list.filter(s => s.feeds.has(picked)).length : 0;
  const bar = `<div class="toolbar">${tabs}${seg("cgn", st.cgN, [[8, "Top 8"], [12, "Top 12"], ["all", `All ${S.minSources}+`]])}${picked ? `<span class="tag">${esc(FD[picked].name)}: covered ${had} of ${plural(list.length, "story", "stories")}</span>` : ""}</div>`;
  if (!list.length) return `${bar}<section class="panel t-${tone}"><div class="empty">No multi-source stories yet.</div></section>`;

  const sel = list.find(s => s.id === st.cgSel) || list[0];
  const rows = list.map((s, i) => {
    const on = s === sel, open = s.id === st.cgSel, mine = picked ? s.feeds.has(picked) : null;
    return `<li class="${on ? "on" : ""}${open ? " open" : ""}"><button class="cv-story" data-act="cgpick" data-id="${s.id}" aria-pressed="${on}"><span class="rank">${i + 1}</span><span class="h">${esc(s.title)}</span>
      <span class="reach"><span class="meter"><i style="width:${pct(s.feeds.size, all.length)}%"></i></span><span class="n"><b>${s.feeds.size}</b> of ${all.length}</span>${picked ? `<span class="mine${mine ? " yes" : ""}">${I(mine ? "check" : "x")}${mine ? "covered" : "missed"}</span>` : ""}</span></button>
      ${open ? `<div class="cv-inline">${detail(s, all, picked)}</div>` : ""}</li>`;
  }).join("");
  return `${bar}<div class="cv t-${tone}"><section class="panel cv-list"><header><h3>${I("folder")}${esc(fo.name)}</h3><span class="pmeta">${plural(list.length, "story", "stories")}</span></header><ol>${rows}</ol></section>
    <section class="panel cv-side">${detail(sel, all, picked)}</section></div>`;
}
