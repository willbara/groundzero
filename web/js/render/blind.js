// Split mechanically from demo/app.js. Behaviour unchanged.
import { fav, ftag, kpi, names, noData, qBadge, secHead, short, thumb } from "./common.js";
import { VOICE_NOTE } from "./digest.js";
import { FD, FEEDS, inScope, indep, live, scopeFolders, showFacts, stories, toneOf } from "../state.js";
import { esc, fmt, plural, span } from "../util.js";

/* ── blindspots ── */
export function viewBlind() {
  const folders = scopeFolders(), all = live().filter(inScope);
  const singles = all.filter(s => indep(s) === 1);
  const exclusives = all.filter(showFacts).flatMap(s => s.facts.unique.map(u => ({ s, u })));
  const conc = all.filter(s => indep(s) >= 2 && new Set([...s.feeds].map(id => FD[id].type)).size === 1);
  const unknown = FEEDS.filter(f => noData(f) && folders.some(fo => fo.id === f.folder));
  const uniqItem = s => { const a = s.arts[0]; return `<button class="uniq" data-act="story" data-id="${s.id}"><span class="h">${esc(s.title)}</span>${thumb(a.img)}<span class="ft"><span>${fmt(a.time)}</span>${qBadge(a.q, a.f)}</span></button>`; };
  const perFolder = folders.map(fo => {
    const tone = toneOf(fo.id), ss = singles.filter(s => s.folder === fo.id), by = {};
    ss.forEach(s => { const o = s.arts[0].f; (by[o] = by[o] || []).push(s); });
    const cards = Object.entries(by).sort((a, b) => b[1].length - a[1].length || FD[a[0]].idx - FD[b[0]].idx).map(([fid, list]) => {
      const f = FD[fid];
      return `<div class="card t-${tone}"><div class="card-top">${fav(fid, "lg")}<div class="meta"><div class="name">${esc(f.name)}</div><div class="desc">${plural(list.length, "single-source story", "single-source stories")}</div></div></div>${list.slice(0, 3).map(uniqItem).join("")}${list.length > 3 ? `<button class="btn sm ghost" data-act="scope-headlines" data-scope="feed:${fid}">+${list.length - 3} more</button>` : ""}</div>`;
    }).join("");
    return `<section class="bl-sec">${secHead(tone, "folder", esc(fo.name), `${plural(ss.length, "story", "stories")} from one source`)}<div class="cards">${cards || `<div class="empty">None.</div>`}</div></section>`;
  }).join("");
  return `
    <div class="kpis">${kpi("violet", "user", "Single-source", singles.length, "stories")}${kpi("pink", "shield", "Individual voices", exclusives.length, "in stories with facts")}${kpi("amber", "layers", "One source type", conc.length, "stories")}${kpi("rose", "alert", "Unknown feeds", unknown.length, "failing or stale")}</div>
    ${exclusives.length ? `<section class="bl-sec">${secHead("pink", "shield", "Individual voices", plural(exclusives.length, "line"))}
      <p class="note" style="margin:0 0 10px">${VOICE_NOTE} <span class="tag">${exclusives.some(x => x.s.facts.sourced) ? "model's wording" : "demo data"}</span></p>
      <div class="panel t-pink list-panel">${exclusives.map(({ s, u }) => `<div class="lrow"><button class="h" data-act="story" data-id="${s.id}">${esc(u.t)}</button><span class="chip">${fav(u.o[0], "sm")}${esc(short(FD[u.o[0]].name))}</span><div class="why">${ftag(s.folder)} ${esc(s.title)}</div></div>`).join("")}</div></section>` : ""}
    ${perFolder}
    ${conc.length ? `<section class="bl-sec">${secHead("amber", "layers", "Only one type of source", plural(conc.length, "story", "stories"))}<div class="panel t-amber list-panel">${conc.map(s => `<div class="lrow"><button class="h" data-act="story" data-id="${s.id}">${esc(s.title)}</button><span class="count">${esc(FD[[...s.feeds][0]].type)}</span><div class="why">${esc(names([...s.feeds]))}</div></div>`).join("")}</div></section>` : ""}
    ${unknown.length ? `<section class="bl-sec">${secHead("rose", "alert", "Unknown, not silent", plural(unknown.length, "feed"))}<div class="panel t-rose list-panel">${unknown.map(f => `<div class="lrow"><span class="h" style="display:flex;align-items:center;gap:10px">${fav(f.id)}${esc(f.name)}</span>${ftag(f.folder)}<div class="why">${esc(f.note)}</div></div>`).join("")}</div></section>` : ""}`;
}
