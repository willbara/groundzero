// Split mechanically from demo/app.js. Behaviour unchanged.
import { bmBtn, fav, ftag, linkClose, linkOpen, qBadge, seg, thumb } from "./common.js";
import { observePreviews, previewHTML } from "../previews.js";
import { FD, FOLDERS, SM, articles, indep, mutedBy, rankCmp, scopeOf, st, storyDataVersion, toneOf } from "../state.js";
import { $, I, esc, fmt, fmtTime, plural, span } from "../util.js";

/* ── headlines ── */
// The list is drawn this many articles at a time; moreHeadlines() adds the next lot near the bottom. Search and
// filters always cover every article.
// shortcut: the page still downloads every article in the window. Fetching them in pieces is in notes.md's backlog.
const PAGE = 100;
export function viewHeadlines() {
  const { k } = scopeOf();
  return `<div class="toolbar"><label class="search-box">${I("search")}<input type="search" id="hlSearch" placeholder="Filter headlines" value="${esc(st.hlQ)}" aria-label="Filter headlines"></label>
    ${k === "feed" ? `<button class="btn sm" data-act="feedcfg" data-f="${scopeOf().id}">${I("settings")}Feed settings</button>` : seg("hlgroup", st.hlGroup, [["story", "By story"], ["feed", "By feed"], ["hour", "By hour"]])}
    ${seg("hlqual", st.hlQual, [["all", "All"], ["F", "Full"], ["P", "Partial"], ["T", "Teaser"]])}
    ${seg("hlone", st.hlOne ? "one" : "any", [["any", "Any coverage"], ["one", "One source only"]])}</div><div id="hlResults">${headlineResults()}</div>`;
}
export function markText(text, q) {
  if (!q) return esc(text);
  const lo = text.toLowerCase(); let out = "", i = 0, j;
  while ((j = lo.indexOf(q, i)) !== -1) { out += esc(text.slice(i, j)) + `<mark>${esc(text.slice(j, j + q.length))}</mark>`; i = j + q.length; }
  return out + esc(text.slice(i));
}
// What is listed, in order, as [group key, article] pairs (one feed's cards have no groups)
let listVersion, lastList;
function listed() {
  const q = st.hlQ.trim().toLowerCase(), { k, id } = scopeOf();
  const view = [k, id, st.hlGroup, st.hlQual, st.hlOne, q].join("|");
  if (listVersion === storyDataVersion && lastList?.view === view) return lastList;
  lastList = buildList(q, k, id, view);
  listVersion = storyDataVersion;
  return lastList;
}

function buildList(q, k, id, view) {
  const arts = articles.filter(a => (k === "all" || (k === "folder" && FD[a.f].folder === id) || (k === "feed" && a.f === id)) && (st.hlQual === "all" || a.q === st.hlQual) && (!st.hlOne || indep(SM[a.story]) === 1) && (!q || a.h.toLowerCase().includes(q)));
  if (k === "feed") return { q, view, cards: true, rows: arts.sort((a, b) => b.time - a.time).map(a => [null, a]) };
  const groups = new Map(), keyOf = a => st.hlGroup === "story" ? a.story : st.hlGroup === "feed" ? a.f : Math.floor(a.time / 60);
  arts.forEach(a => { const kk = keyOf(a); if (!groups.has(kk)) groups.set(kk, []); groups.get(kk).push(a); });
  const entries = [...groups.entries()];
  if (st.hlGroup === "story") {
    const order = new Map(FOLDERS.map((f, i) => [f.id, i]));
    entries.sort((a, b) => (order.get(SM[a[0]].folder) ?? -1) - (order.get(SM[b[0]].folder) ?? -1) || rankCmp(SM[a[0]], SM[b[0]]));
  }
  else if (st.hlGroup === "feed") entries.sort((a, b) => FD[a[0]].idx - FD[b[0]].idx);
  else entries.sort((a, b) => b[0] - a[0]);
  return { q, view, size: new Map(entries.map(([kk, list]) => [kk, list.length])),
    rows: entries.flatMap(([kk, list]) => list.sort((a, b) => a.time - b.time).map(a => [kk, a])) };
}
function card(a, q) {
  const s = SM[a.story]; return `<div class="fcard t-${toneOf(s.folder)}">${thumb(a.img)}<div class="body">${linkOpen(a.link, "h")}${markText(a.h, q)}${linkClose(a.link)}${previewHTML(a)}<div class="ft"><span>${fmt(a.time)}</span>${qBadge(a.q, a.f)}${s.feeds.size > 1 ? `<button class="chip plain" data-act="story" data-id="${s.id}">In a ${s.feeds.size}-source story</button>` : "<span>only here</span>"}<span style="margin-left:auto">${bmBtn(a)}</span></div></div></div>`;
}
function groupHead(kk) {
  if (st.hlGroup === "story") { const s = SM[kk]; return [toneOf(s.folder), `${ftag(s.folder)}<button data-act="story" data-id="${s.id}"><h3>${esc(s.title)}</h3></button>`]; }
  if (st.hlGroup === "feed") return [toneOf(FD[kk].folder), `${fav(kk, "lg")}<h3>${esc(FD[kk].name)}</h3>${ftag(FD[kk].folder)}`];
  return ["slate", `<h3 style="font-family:var(--mono);font-size:13px">${fmt(kk * 60)}–${fmtTime(kk * 60 + 60)}</h3>`];
}
// Rows `from` to `to` of the list. A group cut at either end gets only those rows, under its full article count.
function drawn(l, from, to) {
  const rows = l.rows.slice(from, to);
  if (l.cards) return rows.map(([, a]) => card(a, l.q)).join("");
  const row = a => `<div class="hl-row${mutedBy(SM[a.story]) ? " muted" : ""}"><span class="t">${fmt(a.time)}</span>${fav(a.f)}${linkOpen(a.link, "h")}${markText(a.h, l.q)}<small><span class="at">${fmt(a.time)} · </span>${esc(FD[a.f].name)}</small>${linkClose(a.link)}<span class="end">${qBadge(a.q, a.f)}${bmBtn(a)}</span></div>`;
  const parts = [];
  rows.forEach(([kk, a]) => { if (parts.at(-1)?.[0] !== kk) parts.push([kk, []]); parts.at(-1)[1].push(a); });
  return parts.map(([kk, list]) => {
    const [tone, head] = groupHead(kk);
    return `<div class="hl-group t-${tone}" data-g="${esc(kk)}" style="--rows:${list.length}"><header>${head}<span class="n">${plural(l.size.get(kk), "article")}</span></header>${list.map(row).join("")}</div>`;
  }).join("");
}
export function headlineResults() {
  const l = listed();
  if (l.view !== st.hlView) { st.hlView = l.view; st.hlShown = PAGE; }  // a new list starts at the top
  if (!l.rows.length) return `<div class="empty">No headlines match.</div>`;
  const html = drawn(l, 0, st.hlShown);
  return l.cards ? `<div class="feed-cards">${html}</div>` : html;
}
// Add the next lot below what is there. Nothing already drawn moves, and the search box keeps its focus.
export function moreHeadlines() {
  const l = listed(), from = st.hlShown;
  if (l.view !== st.hlView || from >= l.rows.length) return;
  st.hlShown += PAGE;
  const box = $("#hlResults"), next = document.createElement("template");
  next.innerHTML = drawn(l, from, st.hlShown);
  if (l.cards) { box.firstElementChild.append(next.content); observePreviews(); return; }
  const last = box.lastElementChild, first = next.content.firstElementChild;
  if (last.dataset.g === first.dataset.g) {  // the group the last lot cut continues
    last.append(...first.querySelectorAll(".hl-row"));
    last.style.setProperty("--rows", last.querySelectorAll(".hl-row").length);
    first.remove();
  }
  box.append(next.content);
}
