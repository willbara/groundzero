// Split mechanically from demo/app.js. Behaviour unchanged.
import { bmBtn, fav, ftag, linkClose, linkOpen, qBadge, seg, thumb } from "./common.js";
import { input } from "./settings.js";
import { FD, FM, FOLDERS, SM, articles, mutedBy, rankCmp, scopeOf, st, toneOf } from "../state.js";
import { I, esc, fmt, fmtTime, plural, span } from "../util.js";

/* ── headlines ── */
export function viewHeadlines() {
  const { k } = scopeOf();
  return `<div class="toolbar"><label class="search-box">${I("search")}<input type="search" id="hlSearch" placeholder="Filter headlines" value="${esc(st.hlQ)}" aria-label="Filter headlines"></label>
    ${k === "feed" ? `<button class="btn sm" data-act="feedcfg" data-f="${scopeOf().id}">${I("settings")}Feed settings</button>` : seg("hlgroup", st.hlGroup, [["story", "By story"], ["feed", "By feed"], ["hour", "By hour"]])}
    ${seg("hlqual", st.hlQual, [["all", "All"], ["F", "Full"], ["P", "Partial"], ["T", "Teaser"]])}</div><div id="hlResults">${headlineResults()}</div>`;
}
export function markText(text, q) {
  if (!q) return esc(text);
  const lo = text.toLowerCase(); let out = "", i = 0, j;
  while ((j = lo.indexOf(q, i)) !== -1) { out += esc(text.slice(i, j)) + `<mark>${esc(text.slice(j, j + q.length))}</mark>`; i = j + q.length; }
  return out + esc(text.slice(i));
}
export function headlineResults() {
  const q = st.hlQ.trim().toLowerCase(), { k, id } = scopeOf();
  const arts = articles.filter(a => (k === "all" || (k === "folder" && FD[a.f].folder === id) || (k === "feed" && a.f === id)) && (st.hlQual === "all" || a.q === st.hlQual) && (!q || a.h.toLowerCase().includes(q)));
  if (!arts.length) return `<div class="empty">No headlines match.</div>`;
  if (k === "feed") return `<div class="feed-cards">${[...arts].sort((a, b) => b.time - a.time).map(a => { const s = SM[a.story]; return `<div class="fcard t-${toneOf(s.folder)}">${thumb(a.img)}<div class="body">${linkOpen(a.link, "h")}${markText(a.h, q)}${linkClose(a.link)}${a.text ? `<div class="sn">${esc(a.text)}</div>` : ""}<div class="ft"><span>${fmt(a.time)}</span>${qBadge(a.q, a.f)}${s.feeds.size > 1 ? `<button class="chip plain" data-act="story" data-id="${s.id}">In a ${s.feeds.size}-source story</button>` : "<span>only here</span>"}<span style="margin-left:auto">${bmBtn(a)}</span></div></div></div>`; }).join("")}</div>`;
  const groups = new Map(), keyOf = a => st.hlGroup === "story" ? a.story : st.hlGroup === "feed" ? a.f : Math.floor(a.time / 60);
  arts.forEach(a => { const kk = keyOf(a); if (!groups.has(kk)) groups.set(kk, []); groups.get(kk).push(a); });
  let entries = [...groups.entries()];
  if (st.hlGroup === "story") entries.sort((a, b) => FOLDERS.indexOf(FM[SM[a[0]].folder]) - FOLDERS.indexOf(FM[SM[b[0]].folder]) || rankCmp(SM[a[0]], SM[b[0]]));
  else if (st.hlGroup === "feed") entries.sort((a, b) => FD[a[0]].idx - FD[b[0]].idx);
  else entries.sort((a, b) => b[0] - a[0]);
  const row = a => `<div class="hl-row${mutedBy(SM[a.story]) ? " muted" : ""}"><span class="t">${fmt(a.time)}</span>${fav(a.f)}${linkOpen(a.link, "h")}${markText(a.h, q)}<small>${esc(FD[a.f].name)}</small>${linkClose(a.link)}<span class="end">${qBadge(a.q, a.f)}${bmBtn(a)}</span></div>`;
  return entries.map(([kk, list]) => {
    list.sort((a, b) => a.time - b.time);
    let head, tone;
    if (st.hlGroup === "story") { const s = SM[kk]; tone = toneOf(s.folder); head = `${ftag(s.folder)}<button data-act="story" data-id="${s.id}"><h3>${esc(s.title)}</h3></button>`; }
    else if (st.hlGroup === "feed") { tone = toneOf(FD[kk].folder); head = `${fav(kk, "lg")}<h3>${esc(FD[kk].name)}</h3>${ftag(FD[kk].folder)}`; }
    else { tone = "slate"; head = `<h3 style="font-family:var(--mono);font-size:13px">${fmt(kk * 60)}–${fmtTime(kk * 60 + 60)}</h3>`; }
    return `<div class="hl-group t-${tone}" data-g="${esc(kk)}" style="--rows:${list.length}"><header>${head}<span class="n">${plural(list.length, "article")}</span></header>${list.map(row).join("")}</div>`;
  }).join("");
}
