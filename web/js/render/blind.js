// Blindspots: widely reported stories a source didn't have. Three views: what your sources missed, two sides
// compared, and how many of the listed stories each source ran. All of it counts which sources are in which
// story; nothing here uses a model.
import { fav, noData, outLink, sThumb, seg, short } from "./common.js";
import { coverageEligible } from "./coverage.js";
import { mutedRow } from "./digest.js";
import { FD, FM, S, articles, feedsIn, indep, live, multi, mutedBy, scopeFolders, scopeOf, st, toneOf, showMuted } from "../state.js";
import { I, esc, fmt, pct, plural, span } from "../util.js";

/* a source can be said to have missed a story only while the app is hearing from it */
export const hasData = id => !noData(FD[id]) && !FD[id].paused;
export const mySourcesIn = folder => S.mySources.filter(id => FD[id]?.folder === folder);
const nm = id => short(FD[id].name);
const firstOf = (s, fid) => s.arts.find(a => a.f === fid);
const ranBy = (s, ids) => ids.filter(id => s.feeds.has(id));
// a story only counts against a set of sources if one of them ran it, or at least one is being heard from
const sideHas = (s, ids) => ranBy(s, ids).length ? true : ids.some(hasData) ? false : null;

export function missedBy(folder, ids) {
  return ids.some(hasData) ? multi(folder).filter(s => !ranBy(s, ids).length) : [];
}
/* two sides of one folder into four groups; `unknown`: a side that didn't run it has no data */
export function compareSides(folder, a, b) {
  const out = { a: [], both: [], b: [], none: [], unknown: [] };
  multi(folder).forEach(s => {
    const x = sideHas(s, a), y = sideHas(s, b);
    out[x === null || y === null ? "unknown" : x && y ? "both" : x ? "a" : y ? "b" : "none"].push(s);
  });
  return out;
}
export function sidesOf(folder) {
  const all = feedsIn(folder).map(f => f.id), saved = st.blSides[folder] || {};
  const known = v => Array.isArray(v) ? v.filter(id => all.includes(id)) : [];
  // until you choose: your sources against everyone else, or else the two that ran the most
  const mine = mySourcesIn(folder), ran = id => multi(folder).filter(s => s.feeds.has(id)).length;
  const top = [...all].sort((x, y) => ran(y) - ran(x));
  let a = known(saved.a), b = saved.b === "rest" ? "rest" : known(saved.b);
  if (!a.length) a = mine.length ? mine : top.slice(0, 1);
  if (b !== "rest" && !b.some(id => !a.includes(id))) b = mine.length ? "rest" : top.filter(id => !a.includes(id)).slice(0, 1);
  const list = b === "rest" ? all.filter(id => !a.includes(id)) : b.filter(id => !a.includes(id));
  return { a, b: list, rest: b === "rest" };
}
const sameSet = (a, b) => a.length === b.length && a.every(x => b.includes(x));
const sideName = (folder, ids, rest, side) => rest ? "Everyone else" : ids.length === 1 ? nm(ids[0]) : !ids.length ? "No sources"
  : sameSet(ids, mySourcesIn(folder)) ? "My sources" : `Group ${side} (${ids.length})`;

/* ── a story's row ── */
const meta = s => `${s.feeds.size} of ${feedsIn(s.folder).length} sources ran it · first ${fmt(s.first)}`;
const readFrom = (s, ids) => {
  const list = [...new Map(s.arts.filter(a => !ids || ids.includes(a.f)).map(a => [a.f, a])).keys()];
  return list.slice(0, 5).map(f => `<button class="chip" data-act="article" data-s="${s.id}" data-o="${f}" title="${esc(nm(f))}">${fav(f, "sm")}<span class="cn">${esc(nm(f))}</span></button>`).join("")
    + (list.length > 5 ? `<button class="chip plain" data-act="gocoverage" data-id="${s.id}">+${list.length - 5} more</button>` : "");
};
export const closestKey = (sid, ids) => `${sid}|${ids.join(",")}`;
/* The nearest article a source has that isn't in the story. It may well be about something else, so it is shown
   only when asked for, says so, and changes no count. */
function closestBox(s, ids) {
  const got = st.closest.get(closestKey(s.id, ids));
  if (got === undefined) return "";
  if (got === "loading") return `<div class="bs-near"><p class="note">Looking…</p></div>`;
  if (got.error) return `<div class="bs-near"><p class="note">Couldn't look: ${esc(got.error)}</p></div>`;
  const rows = Object.entries(got).map(([f, x]) => ({ f, sim: x.sim, a: articles.find(a => a.id === x.id) }))
    .filter(r => r.a && FD[r.f]).sort((x, y) => y.sim - x.sim);
  const row = r => `<div class="bs-near-row"${S.developerTools ? ` data-tip="${esc(`<b>Similarity ${r.sim.toFixed(3)}</b><span class='m'>This score measures similarity of wording and topic.</span>`)}"` : ""}>${fav(r.f, "sm")}<span class="src">${esc(nm(r.f))}</span>${outLink(r.a, esc(r.a.h), "h")}<span class="t">${fmt(r.a.time)}</span></div>`;
  return `<div class="bs-near"><div class="bs-near-head">Closest headline${rows.length > 1 ? "s" : ""}, may be unrelated</div>${rows.length
    ? rows.slice(0, 3).map(row).join("") : `<p class="note">No headline to compare from ${ids.length > 1 ? "these sources" : "this source"}.</p>`}</div>`;
}
function storyRow(s, { from, near, nearLabel = "Closest headline", extra = "" } = {}) {
  const open = near && st.closest.has(closestKey(s.id, near));
  return `<article class="bs-row${mutedBy(s) ? " muted" : ""}" data-sid="${s.id}">
    ${sThumb(s)}
    <div class="bs-main">
      <button class="bs-title" data-act="story" data-id="${s.id}">${esc(s.title)}</button>
      <div class="bs-meta">${meta(s)}</div>
      ${extra}
      ${from === false ? "" : `<div class="bs-from"><span class="tag">Read it from</span>${readFrom(s, from)}</div>`}
    </div>
    <div class="bs-acts">${near?.length ? `<button class="btn sm" data-act="blclose" data-id="${s.id}" data-feeds="${near.join(",")}" aria-expanded="${open}">${I(open ? "chevD" : "chevR")}${nearLabel}</button>` : ""}${coverageEligible(s) ? `<button class="btn sm ghost" data-act="gocoverage" data-id="${s.id}">${I("grid")}Who covered it</button>` : ""}</div>
    ${near ? closestBox(s, near) : ""}
  </article>`;
}
function storyList(tone, list, opts, empty) {
  const shown = list.filter(s => showMuted() || !mutedBy(s));
  return `<div class="panel t-${tone} bs-list">${shown.map(s => storyRow(s, typeof opts === "function" ? opts(s) : opts)).join("") || (list.length ? "" : `<div class="empty">${empty}</div>`)}${mutedRow(list)}</div>`;
}
const noDataNote = ids => {
  const gone = ids.filter(id => !hasData(id));
  return gone.length ? `<p class="bs-warn">${I("alert")}<span>No data from ${esc(gone.map(nm).join(", "))} (paused, failing or stale), so ${gone.length > 1 ? "they aren't" : "it isn't"} counted as missing anything.</span></p>` : "";
};
const chips = ids => ids.slice(0, 8).map(id => `<span class="chip" title="${esc(nm(id))}">${fav(id, "sm")}<span class="cn">${esc(nm(id))}</span></span>`).join("") + (ids.length > 8 ? `<span class="chip plain">+${ids.length - 8}</span>` : "");

/* ── what your sources missed ── */
function viewMine(fo, feed) {
  const tone = toneOf(fo.id), ids = feed ? [feed] : mySourcesIn(fo.id), total = multi(fo.id).length;
  const pick = `<button class="btn${ids.length ? "" : " primary"}" data-act="blpick" data-for="mine">${I("check")}Choose my sources</button>`;
  const elsewhere = S.mySources.some(id => FD[id] && FD[id].folder !== fo.id);
  const clear = `<button class="btn ghost" data-act="blclear" data-f="${fo.id}">${I("x")}Clear ${elsewhere ? `${esc(fo.name)} sources` : "my sources"}</button>`;
  if (!ids.length) return `<div class="callout t-${tone}">${I("user")}<div><h4>Which ${esc(fo.name)} sources do you read?</h4><p>Pick them to see the widely reported stories none of them had.</p></div><span class="act">${pick}</span></div>`;
  if (!ids.some(hasData)) return `${noDataNote(ids)}<div class="empty">No data from ${feed ? esc(nm(feed)) : `your ${esc(fo.name)} sources`} right now, so nothing can be called missing.${feed ? "" : `<div class="bs-head-acts">${clear}${pick}</div>`}</div>`;
  const list = missedBy(fo.id, ids), n = list.length;
  const headline = !total ? `No ${esc(fo.name)} story has ${S.minSources} or more sources yet.`
    : feed ? `${esc(nm(feed))}: <b>${n}</b> of ${plural(total, `${esc(fo.name)} story`, `${esc(fo.name)} stories`)} not found`
    : `You'd have missed <b>${n}</b> of ${plural(total, `${esc(fo.name)} story`, `${esc(fo.name)} stories`)}`;
  return `<div class="bs-head t-${tone}"><div><h2>${headline}</h2>${feed ? "" : `<div class="chips">${chips(ids)}</div>`}</div>${feed ? "" : `<div class="bs-head-acts">${clear}${pick}</div>`}</div>
    ${noDataNote(ids)}
    ${total ? storyList(tone, list, { near: ids.filter(hasData) }, `Nothing missed: ${feed ? esc(nm(feed)) : "your sources"} had every one.`) : ""}`;
}

/* ── two sides compared ── */
const titleEdited = a => !!a?.edits?.some(e => e.field === "title");
function bothExtra(s, sd, names) {
  const first = ids => s.arts.find(a => ids.includes(a.f));   // arts are oldest first
  const A = first(sd.a), B = first(sd.b), gap = Math.round(Math.abs(A.time - B.time));
  const col = (a, tone) => `<div class="bs-col t-${tone}"><div class="who">${fav(a.f, "sm")}<span>${esc(nm(a.f))}</span><span class="t">${fmt(a.time)}</span></div>${outLink(a, esc(a.h), "h")}${titleEdited(a) ? `<button class="tag edited" data-act="story" data-id="${s.id}">${I("edit")}headline changed since first seen</button>` : ""}</div>`;
  const who = gap < 1 ? "Both published at the same time" : `${esc(names[A.time < B.time ? 0 : 1])} first, by ${span(gap)}`;
  return `<div class="bs-pair">${col(A, "violet")}${col(B, "sky")}</div><div class="bs-meta">${who}</div>`;
}
function viewCompare(fo) {
  const tone = toneOf(fo.id), sd = sidesOf(fo.id), names = [sideName(fo.id, sd.a, false, "A"), sideName(fo.id, sd.b, sd.rest, "B")];
  const side = (k, ids, label, t) => `<div class="bs-side t-${t}"><div class="bs-side-top"><span class="tag">Side ${k.toUpperCase()}</span><button class="btn sm" data-act="blpick" data-for="${k}">Change</button></div><h3>${esc(label)}</h3><div class="chips">${chips(ids)}</div></div>`;
  const g = compareSides(fo.id, sd.a, sd.b), total = multi(fo.id).length;
  const only = [{ id: "a", label: `Only ${names[0]}`, t: "violet" }, { id: "both", label: "Both", t: "green" }, { id: "b", label: `Only ${names[1]}`, t: "sky" }, { id: "none", label: "Neither", t: "slate" }];
  const cur = only.find(o => o.id === st.blBucket) || ["a", "b", "both", "none"].map(id => only.find(o => o.id === id)).find(o => g[o.id].length) || only[0];
  const opts = cur.id === "both" ? s => ({ from: false, extra: bothExtra(s, sd, names) })
    : cur.id === "none" ? {}
    : { near: (cur.id === "a" ? sd.b : sd.a).filter(hasData), nearLabel: `Closest from ${names[cur.id === "a" ? 1 : 0]}`, from: cur.id === "a" ? sd.a : sd.b };
  // stories nobody else ran stay out of the counts, so a source that publishes a lot doesn't swamp one that doesn't
  const alone = ids => ids.length === 1 ? live().filter(s => s.folder === fo.id && indep(s) === 1 && s.feeds.has(ids[0])).length : 0;
  const aloneLinks = [sd.a, sd.b].map(ids => { const n = alone(ids); return n ? `<button class="btn sm ghost" data-act="gosingles" data-scope="feed:${ids[0]}">${n} ${n === 1 ? "story" : "stories"} only ${esc(nm(ids[0]))} ran${I("chevR")}</button>` : ""; }).join("");
  return `<div class="bs-sides">${side("a", sd.a, names[0], "violet")}${side("b", sd.b, names[1], "sky")}</div>
    ${noDataNote([...sd.a, ...(sd.rest ? [] : sd.b)])}
    <div class="kpis bs-buckets" role="tablist">${only.map(o => `<button class="kpi t-${o.t}" role="tab" data-act="blbucket" data-val="${o.id}" aria-selected="${o === cur}"><span>${esc(o.label)}</span><b>${g[o.id].length}</b></button>`).join("")}</div>
    <p class="note bs-count">Of ${plural(total, `${esc(fo.name)} story`, `${esc(fo.name)} stories`)} with ${S.minSources} or more sources.${g.unknown.length ? ` ${g.unknown.length} left out: a side that didn't run ${g.unknown.length === 1 ? "it" : "them"} has no data.` : ""}</p>
    ${storyList(cur.id === "both" ? "green" : tone, g[cur.id], opts, "None.")}
    ${aloneLinks ? `<div class="bs-alone">${aloneLinks}</div>` : ""}`;
}

/* ── how many of the listed stories each source ran ── */
export const FEW_ARTICLES = 20;  // fewer than this in the window is too little to compare with the rest
function viewTable(fo) {
  const list = multi(fo.id), count = {};
  articles.forEach(a => { count[a.f] = (count[a.f] || 0) + 1; });
  const rows = feedsIn(fo.id).map(f => ({ f, arts: count[f.id] || 0, ran: list.filter(s => s.feeds.has(f.id)).length })).sort((a, b) => b.ran - a.ran || b.arts - a.arts);
  if (!list.length) return `<div class="empty">No ${esc(fo.name)} story has ${S.minSources} or more sources yet.</div>`;
  const row = r => `<button class="bs-tr" data-act="blsource" data-f="${r.f.id}" aria-label="${esc(`${r.f.name}: ran ${r.ran} of ${list.length} stories. See what it missed`)}">
    <span class="src">${fav(r.f.id)}<span><b>${esc(short(r.f.name))}</b><small>${esc(r.f.type)}</small></span></span>
    <span class="num">${r.arts}</span>
    <span class="ran"><span class="meter"><i style="width:${pct(r.ran, list.length)}%"></i></span><span class="num"><b>${r.ran}</b> of ${list.length}</span></span>${I("chevR")}</button>`;
  const group = (title, note, rs) => rs.length ? `<section class="panel t-${toneOf(fo.id)} bs-table"><header><h3>${title}</h3><span class="pmeta">${plural(rs.length, "source")}</span></header>${note ? `<p class="note">${note}</p>` : ""}
    <div class="bs-th"><span>Source</span><span class="num">Articles</span><span>Stories it ran</span></div>${rs.map(row).join("")}</section>` : "";
  const ok = rows.filter(r => hasData(r.f.id));
  return `<p class="note bs-count">A low number often reflects what a source covers: specialist outlets rarely run the day's widely reported stories. Pick a source to see what it didn't have.</p>
    ${group("Sources", "", ok.filter(r => r.arts >= FEW_ARTICLES))}
    ${group("Few articles", `Fewer than ${FEW_ARTICLES} articles in this period: too little to compare with the rest.`, ok.filter(r => r.arts < FEW_ARTICLES))}
    ${group("No data", "Paused, failing or stale.", rows.filter(r => !hasData(r.f.id)))}`;
}

/* the folder on show: the one picked, else the first with something to say */
export function blindFolder() {
  const folders = scopeFolders();
  return folders.find(f => f.id === st.blFolder) || folders.find(f => mySourcesIn(f.id).length) || folders[0];
}
export function viewBlind() {
  const fo = blindFolder();
  if (!fo) return `<div class="empty">No sources yet.</div>`;
  const { k, id } = scopeOf(), feed = k === "feed" ? id : null, folders = scopeFolders();
  const tabs = [["mine", feed ? `${esc(nm(feed))} blindspots` : "My blindspots"], ["compare", "Compare"], ["table", "Coverage table"]];
  const folderSeg = folders.length > 1 ? seg("blfolder", fo.id, folders.map(f => {
    const mine = mySourcesIn(f.id);
    return [f.id, `${esc(FM[f.id].name)}${st.blTab === "mine" && mine.some(hasData) ? ` <small>${missedBy(f.id, mine).length} missed</small>` : ""}`];
  }), "cg-folders") : "";
  return `<div class="bs">
    <div class="bs-what${st.blWhat ? " open" : ""}"><button class="bs-what-btn" data-act="blwhat" aria-expanded="${st.blWhat}">${I("info")}What counts as a blindspot?${I(st.blWhat ? "chevD" : "chevR")}</button><p><b>A blindspot</b> is a story that at least ${S.minSources} independent sources reported, but the source you're looking at didn't.</p>
      <p class="sub">Covers the last ${S.window} hours. “Not found” means none of that source's articles joined the story; it may still have covered it.</p></div>
    <div class="toolbar">${seg("bltab", st.blTab, tabs, "round")}${folderSeg}</div>
    ${st.blTab === "compare" ? viewCompare(fo) : st.blTab === "table" ? viewTable(fo) : viewMine(fo, feed)}</div>`;
}
