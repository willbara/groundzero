// Split mechanically from demo/app.js. Behaviour unchanged.
import { fav, ftag, names, noData, qBadge, sThumb, secHead, short } from "./common.js";
import { VOICE_NOTE } from "./digest.js";
import { FD, FEEDS, inScope, indep, isStory, live, scopeFolders, showFacts, st, stories, toneOf } from "../state.js";
import { I, esc, fmt, plural, span } from "../util.js";

/* ── blindspots ── */
export function viewBlind() {
  const folders = scopeFolders(), all = live().filter(inScope);
  const singles = all.filter(s => indep(s) === 1);
  const exclusives = all.filter(showFacts).flatMap(s => s.facts.unique.map(u => ({ s, u })));
  const conc = all.filter(s => isStory(s) && new Set([...s.feeds].map(id => FD[id].type)).size === 1);
  const unknown = FEEDS.filter(f => noData(f) && folders.some(fo => fo.id === f.folder));
  const uniqItem = s => { const a = s.arts[0]; return `<button class="uniq" data-act="story" data-id="${s.id}"><span class="h">${esc(s.title)}</span>${sThumb(s)}<span class="ft"><span>${fmt(a.time)}</span>${qBadge(a.q, a.f)}</span></button>`; };
  const perFolder = folders.map(fo => {
    const tone = toneOf(fo.id), ss = singles.filter(s => s.folder === fo.id), by = {};
    ss.forEach(s => { const o = s.arts[0].f; (by[o] = by[o] || []).push(s); });
    const cards = Object.entries(by).sort((a, b) => b[1].length - a[1].length || FD[a[0]].idx - FD[b[0]].idx).map(([fid, list]) => {
      const f = FD[fid];
      return `<div class="card t-${tone}"><div class="card-top">${fav(fid, "lg")}<div class="meta"><div class="name">${esc(f.name)}</div><div class="desc">${plural(list.length, "single-source story", "single-source stories")}</div></div></div>${list.slice(0, 3).map(uniqItem).join("")}${list.length > 3 ? `<button class="btn sm ghost" data-act="scope-headlines" data-scope="feed:${fid}">+${list.length - 3} more</button>` : ""}</div>`;
    }).join("");
    return `<section class="bl-sec">${secHead(tone, "folder", esc(fo.name), `${plural(ss.length, "story", "stories")} from one source`)}<div class="cards">${cards || `<div class="empty">None.</div>`}</div></section>`;
  }).join("");
  // one row per story, closed until clicked, so a long run of lines never buries the other categories
  const byStory = [...exclusives.reduce((m, x) => m.set(x.s, [...(m.get(x.s) || []), x.u]), new Map())];
  const voiceStory = ([s, lines]) => {
    const key = `bv:${s.id}`, open = st.open.has(key);
    return `<div class="bv${open ? " open" : ""}"><button class="bv-head" data-act="blindvoice" data-k="${key}" aria-expanded="${open}">${I(open ? "chevD" : "chevR")}<span class="h">${esc(s.title)}</span>${ftag(s.folder)}<span class="count">${plural(lines.length, "line")}</span></button>${open
      ? `<div class="bv-body">${lines.map(u => `<div class="lrow"><button class="h" data-act="story" data-id="${s.id}">${esc(u.t)}</button><span class="chip">${fav(u.o[0], "sm")}${esc(short(FD[u.o[0]].name))}</span></div>`).join("")}</div>` : ""}</div>`;
  };
  const panel = (tone, body) => `<div class="panel t-${tone} list-panel">${body}</div>`;
  const none = `<div class="empty">None.</div>`;
  const tabs = [
    { id: "singles", tone: "violet", icon: "user", label: "Single-source", n: singles.length, sub: "stories", html: () => perFolder },
    { id: "voices", tone: "pink", icon: "shield", label: "Individual voices", n: exclusives.length, sub: "in stories with facts", html: () => `<section class="bl-sec">${secHead("pink", "shield", "Individual voices", `${plural(exclusives.length, "line")} in ${plural(byStory.length, "story", "stories")}`)}
      <p class="note" style="margin:0 0 10px">${VOICE_NOTE} <span class="tag">${exclusives.some(x => x.s.facts.sourced) ? "model's wording" : "demo data"}</span></p>
      ${byStory.length ? panel("pink", byStory.map(voiceStory).join("")) : none}</section>` },
    { id: "types", tone: "amber", icon: "layers", label: "One source type", n: conc.length, sub: "stories", html: () => `<section class="bl-sec">${secHead("amber", "layers", "Only one type of source", plural(conc.length, "story", "stories"))}${conc.length ? panel("amber", conc.map(s => `<div class="lrow"><button class="h" data-act="story" data-id="${s.id}">${esc(s.title)}</button><span class="count">${esc(FD[[...s.feeds][0]].type)}</span><div class="why">${esc(names([...s.feeds]))}</div></div>`).join("")) : none}</section>` },
    { id: "unknown", tone: "rose", icon: "alert", label: "Unknown feeds", n: unknown.length, sub: "failing or stale", html: () => `<section class="bl-sec">${secHead("rose", "alert", "Unknown, not silent", plural(unknown.length, "feed"))}${unknown.length ? panel("rose", unknown.map(f => `<div class="lrow"><span class="h" style="display:flex;align-items:center;gap:10px">${fav(f.id)}${esc(f.name)}</span>${ftag(f.folder)}<div class="why">${esc(f.note)}</div></div>`).join("")) : none}</section>` },
  ];
  // until one is picked: the first category that has something in it
  const cur = tabs.find(t => t.id === st.blindTab) || tabs.find(t => t.n) || tabs[0];
  return `
    <div class="kpis bl-tabs" role="tablist">${tabs.map(t => `<button class="kpi t-${t.tone}" role="tab" data-act="blindtab" data-val="${t.id}" aria-selected="${t === cur}"><span>${I(t.icon)}${t.label}</span><b>${t.n}</b><em>${t.sub}</em></button>`).join("")}</div>
    ${cur.html()}`;
}
