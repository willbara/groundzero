// Blindspots: widely reported stories a source didn't have, measured against outlets of its own kind; and a map of
// which sources cover the same news. All of it counts which sources are in which story; nothing here uses a model.
import { fav, noData, outLink, seg, short } from "./common.js";
import { menu, menuChoice, menuSection } from "./menu.js";
import { coverageEligible } from "./coverage.js";
import { mutedRow } from "./digest.js";
import { FD, FM, S, articles, feedsIn, indep, live, multi, mutedBy, scopeFolders, scopeOf, setSides, st, showMuted } from "../state.js";
import { I, esc, fmt, plural } from "../util.js";

/* a source can be said to have missed a story only while the app is hearing from it */
export const hasData = id => !noData(FD[id]) && !FD[id].paused;
export const mySourcesIn = folder => S.mySources.filter(id => FD[id]?.folder === folder);
const nm = id => short(FD[id].name);
const firstOf = (s, fid) => s.arts.find(a => a.f === fid);
const ranBy = (s, ids) => ids.filter(id => s.feeds.has(id));
// a story only counts against a set of sources if one of them ran it, or at least one is being heard from
const sideHas = (s, ids) => ranBy(s, ids).length ? true : ids.some(hasData) ? false : null;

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

/* ── a story's row: its headline, who ran it first, and a dot per source on the other side (lit: ran it). Opening it
   shows the closest headline the first side did run, and where to read it. ── */
const readFrom = (s, ids) => {
  const list = [...new Map(s.arts.filter(a => !ids || ids.includes(a.f)).map(a => [a.f, a])).keys()];
  return list.slice(0, 5).map(f => `<button class="chip" data-act="article" data-s="${s.id}" data-o="${f}">${fav(f, "sm")}<span class="cn">${esc(nm(f))}</span></button>`).join("")
    + (list.length > 5 ? `<span class="chip plain">+${list.length - 5}</span>` : "");
};
export const closestKey = (sid, ids) => `${sid}|${ids.join(",")}`;
/* The nearest article a source has that isn't in the story. It may well be about something else, so it is shown
   only when asked for, says so, and changes no count. */
function closestBox(s, ids, who) {
  const got = st.closest.get(closestKey(s.id, ids));
  if (got === undefined || got === "loading") return `<div class="bs-near"><h4>Closest ${esc(who)} headline</h4><p class="note">Looking…</p></div>`;
  if (got.error) return `<div class="bs-near"><h4>Closest ${esc(who)} headline</h4><p class="note">Couldn't look: ${esc(got.error)}</p></div>`;
  const rows = Object.entries(got).map(([f, x]) => ({ f, sim: x.sim, a: articles.find(a => a.id === x.id) }))
    .filter(r => r.a && FD[r.f]).sort((x, y) => y.sim - x.sim);
  const row = r => `<div class="bs-near-row">${fav(r.f, "sm")}${outLink(r.a, esc(r.a.h), "h")}<span class="t">${esc(nm(r.f))} · ${fmt(r.a.time)}</span></div>`;
  return `<div class="bs-near"><h4>Closest ${esc(who)} headline${rows.length > 1 ? "s" : ""} · may be about something else</h4>${rows.length
    ? rows.slice(0, 3).map(row).join("") : `<p class="note">No headline to compare.</p>`}</div>`;
}
const favs = ids => `<span class="favstack">${ids.slice(0, 4).map(f => fav(f, "sm")).join("")}</span>`;
function storyRow(s, { dots, near, nearWho, from }) {
  const open = st.blOpen === s.id, ran = dots.filter(id => s.feeds.has(id)).length;
  const first = [...new Map(s.arts.map(a => [a.f, a])).keys()].filter(f => !near || !near.includes(f));
  return `<li class="bs-row${mutedBy(s) ? " muted" : ""}${open ? " open" : ""}" data-sid="${s.id}">
    <button type="button" class="bs-head" data-act="blopen" data-id="${s.id}" aria-expanded="${open}">
      <span class="bs-main"><span class="bs-title">${esc(s.title)}</span><span class="bs-meta">${favs(first)}first ${fmt(s.first)}</span></span>
      <span class="bs-dots" aria-label="${ran} of ${dots.length} ran it">${dots.map(id => `<i class="${s.feeds.has(id) ? "on" : hasData(id) ? "" : "nd"}"></i>`).join("")}</span>
      <span class="bs-n"><b>${ran}</b> of ${dots.length}</span>${I(open ? "chevD" : "chevR", "bs-chev")}</button>
    ${open ? `<div class="bs-open">${near?.length ? closestBox(s, near, nearWho) : ""}
      <div class="bs-from"><h4>Read it from</h4><p class="chips">${readFrom(s, from)}</p></div>
      <div class="bs-acts"><button type="button" class="btn sm" data-act="story" data-id="${s.id}">Open story${I("chevR")}</button>${coverageEligible(s) ? `<button type="button" class="btn sm ghost" data-act="gocoverage" data-id="${s.id}">${I("grid")}See in Coverage</button>` : ""}</div></div>` : ""}
  </li>`;
}

/* ── the comparison, as a sentence: Compare [A] with [B] in [folder] ── */
const picker = (k, label, ids) => `<button type="button" class="btn bs-pick side-${k}" data-act="blpick" data-for="${k}">${ids.length === 1 ? fav(ids[0], "sm") : `<span class="bs-sw"></span>`}<span class="t">${esc(label)}</span>${I("chevD", "caret")}</button>`;
function folderPicker(fo) {
  const folders = scopeFolders();
  if (folders.length < 2 || scopeOf().k !== "all") return `<b class="bs-in">${esc(fo.name)}</b>`;
  return menu({ key: "bl-folder", label: esc(fo.name), body: menuSection("", folders.map(f => menuChoice({ act: "blfolder", val: f.id, on: f.id === fo.id, label: esc(f.name) })).join("")) });
}
const modeSwitch = () => seg("bltab", st.blTab === "map" ? "map" : "compare", [["compare", "Blindspots"], ["map", "Source map"]], "round bs-mode");
// share of the stories a set of sources ran; null when none of them is being heard from
const rateOf = (ids, list) => { const on = ids.filter(hasData); return on.length && list.length ? list.filter(s => ranBy(s, on).length).length / list.length : null; };
const avgRate = (ids, list) => { const r = ids.map(id => rateOf([id], list)).filter(x => x !== null); return r.length ? r.reduce((a, b) => a + b, 0) / r.length : null; };
const P = x => `${Math.round(x * 100)}%`;
const plain = t => t ? t.toLowerCase().replace(/y$/, "ie") + "s" : "outlets";
function summary(fo, sd, names, list) {
  const a = rateOf(sd.a, list), bAvg = avgRate(sd.b, list);
  if (a === null) return `<p class="bs-say">No data from ${esc(names[0])} right now, so it isn't counted as missing anything.</p>`;
  const one = sd.a.length === 1 ? FD[sd.a[0]] : null, peers = one ? feedsIn(fo.id).filter(f => f.type === one.type && f.id !== one.id && hasData(f.id)).map(f => f.id) : [];
  const peer = peers.length ? avgRate(peers, list) : null, ran = list.filter(s => ranBy(s, sd.a).length).length;
  const vs = peer !== null ? `, ${Math.abs(a - peer) < .03 ? "about the same as" : a < peer ? "below" : "above"} the ${P(peer)} typical of ${esc(plain(one.type))}` : "";
  // three tiles: side A, outlets of its kind, side B; each glows in its side's colour
  const stat = (k, label, v, sub) => v === null ? "" : `<div class="bs-stat k-${k}"><span class="lab">${label}</span><b>${P(v)}</b><span class="meter"><i style="width:${P(v)}"></i></span><small>${sub}</small></div>`;
  const nB = sd.b.filter(hasData).length;
  return `<p class="bs-say"><b>${esc(names[0])}</b> ran ${ran} of the ${list.length} ${esc(fo.name)} stories that ${S.minSources} or more sources reported${vs}.</p>
    <div class="bs-stats">${stat("a", esc(names[0]), a, `ran ${ran} of ${list.length}`)}${peer !== null ? stat("peer", `Typical ${esc(one.type.toLowerCase())}`, peer, `average of ${plural(peers.length, esc(one.type.toLowerCase()))}`) : ""}${stat("b", sd.rest ? "Everyone else" : esc(names[1]), bAvg, `average of ${plural(nB, "source")}`)}</div>`;
}
// the stories, split four ways: a bar whose parts are sized by count, and a chip for each part with its count
function split(g, names, cur) {
  const parts = [["both", "Both ran it"], ["b", `Only ${names[1]}`], ["a", `Only ${names[0]}`], ["none", "Neither"]].filter(([k]) => g[k].length);
  return `<div class="bs-split" role="group" aria-label="The stories, split">${parts.map(([k, l]) => `<button type="button" class="bs-seg k-${k}" data-act="blbucket" data-val="${k}" aria-pressed="${cur === k}" style="flex:${g[k].length}" aria-label="${esc(l)}: ${g[k].length}" data-tip="${esc(`<b>${esc(l)}</b><span class='m'>${plural(g[k].length, "story", "stories")}</span>`)}"></button>`).join("")}</div>
    <div class="bs-key">${parts.map(([k, l]) => `<button type="button" class="k-${k}" data-act="blbucket" data-val="${k}" aria-pressed="${cur === k}"><i></i><span>${esc(l)}</span><b>${g[k].length}</b></button>`).join("")}</div>`;
}
// beside the list: who else skipped these stories, and who ran them
function sidePanels(fo, sd, names, list) {
  if (!list.length) return `<section class="panel bs-aside"><h3>Skip the same stories</h3><p class="note">${esc(names[0])} ran every story ${esc(names[1])} ran, so there's nothing to compare here.</p></section>`;
  // sources with too few articles to compare would top "skip" by publishing little
  const count = {}; articles.forEach(a => { count[a.f] = (count[a.f] || 0) + 1; });
  const others = feedsIn(fo.id).map(f => f.id).filter(id => !sd.a.includes(id) && hasData(id) && (count[id] || 0) >= FEW_ARTICLES);
  const share = id => list.filter(s => s.feeds.has(id)).length / list.length;
  const ranked = others.map(id => [id, share(id)]);
  const row = ([id, v], skip) => `<button type="button" class="bs-peer" data-act="blsource" data-f="${id}">${fav(id, "sm")}<span class="nm">${esc(nm(id))}</span><span class="meter"><i style="width:${P(skip ? 1 - v : v)}"></i></span><b>${P(skip ? 1 - v : v)}</b></button>`;
  return `<section class="panel bs-aside"><h3>Skip the same stories</h3><p class="note">Of the ${list.length} ${esc(names[0])} didn't run, the share each of these didn't run either.</p>${[...ranked].sort((x, y) => x[1] - y[1]).slice(0, 5).map(r => row(r, true)).join("")}</section>
    <section class="panel bs-aside"><h3>Cover what ${esc(names[0])} skips</h3><p class="note">The share of those ${list.length} each of these ran.</p>${[...ranked].sort((x, y) => y[1] - x[1]).slice(0, 5).map(r => row(r, false)).join("")}</section>`;
}
const BL_SORTS = [["reach", "Most reported"], ["newest", "Newest"]];
function viewCompare(fo) {
  const sd = sidesOf(fo.id), names = [sideName(fo.id, sd.a, false, "A"), sideName(fo.id, sd.b, sd.rest, "B")];
  const g = compareSides(fo.id, sd.a, sd.b), known = [...g.a, ...g.b, ...g.both, ...g.none];
  const cur = ["a", "b", "both", "none"].includes(st.blBucket) && g[st.blBucket].length ? st.blBucket : g.b.length ? "b" : ["a", "both", "none"].find(k => g[k].length) || "b";
  const sortBy = st.blSort === "newest" ? (x, y) => y.first - x.first : (x, y) => indep(y) - indep(x) || y.feeds.size - x.feeds.size;
  const list = [...g[cur]].sort(sortBy), shown = list.filter(s => showMuted() || !mutedBy(s));
  const opts = cur === "b" ? { dots: sd.b, near: sd.a.filter(hasData), nearWho: names[0], from: sd.b }
    : cur === "a" ? { dots: sd.a, near: sd.b.filter(hasData), nearWho: names[1], from: sd.a }
    : { dots: [...sd.a, ...sd.b], from: undefined };
  const title = cur === "b" ? `${plural(list.length, "story", "stories")} ${esc(names[0])} didn't run` : cur === "a" ? `${plural(list.length, "story", "stories")} only ${esc(names[0])} ran` : cur === "both" ? `${plural(list.length, "story", "stories")} both ran` : `${plural(list.length, "story", "stories")} neither ran`;
  // stories nobody else ran stay out of the counts, so a source that publishes a lot doesn't swamp one that doesn't
  const alone = sd.a.length === 1 ? live().filter(s => s.folder === fo.id && indep(s) === 1 && s.feeds.has(sd.a[0])).length : 0;
  const gone = [...sd.a, ...(sd.rest ? [] : sd.b)].filter(id => !hasData(id));
  return `<div class="bs-grid"><div class="bs-col-main">
      <section class="panel bs-sum">${summary(fo, sd, names, known)}
        <h4 class="bs-sub">The ${known.length} stories, split <span>· pick a part to list its stories</span></h4>${split(g, names, cur)}
        ${gone.length || g.unknown.length ? `<p class="note">${gone.length ? `Left out: ${esc(gone.map(nm).join(", "))} (no data). ` : ""}${g.unknown.length ? `${plural(g.unknown.length, "story", "stories")} left out where a side has no data.` : ""}</p>` : ""}</section>
      <section class="panel bs-listp"><header><h3>${title}</h3>${menu({ key: "bl-sort", label: `Sort: ${BL_SORTS.find(x => x[0] === (st.blSort || "reach"))[1]}`, icon: "sort", align: "right", cls: "bs-sort", body: menuSection("", BL_SORTS.map(([v, l]) => menuChoice({ act: "blsort", val: v, on: (st.blSort || "reach") === v, label: l })).join("")) })}</header>
        ${shown.length ? `<ol class="bs-rows">${shown.slice(0, st.blShown || 40).map(s => storyRow(s, opts)).join("")}</ol>` : `<p class="note">None.</p>`}
        ${shown.length > (st.blShown || 40) ? `<button type="button" class="btn ghost sm bs-more" data-act="blmore">Show ${Math.min(40, shown.length - (st.blShown || 40))} more</button>` : ""}
        ${mutedRow(list)}
        ${alone ? `<p class="bs-alone"><button type="button" class="btn sm ghost" data-act="gosingles" data-scope="feed:${sd.a[0]}">${alone} ${alone === 1 ? "story" : "stories"} only ${esc(nm(sd.a[0]))} ran${I("chevR")}</button></p>` : ""}</section>
    </div><div class="bs-col-side">${sidePanels(fo, sd, names, [...g.b])}</div></div>`;
}

/* ── Source map: which outlets cover the same news, and each against outlets of its own kind ── */
export const FEW_ARTICLES = 20;  // fewer than this in the window is too little to compare with the rest
function viewMap(fo) {
  const list = multi(fo.id);
  if (!list.length) return `<p class="sv-empty">No ${esc(fo.name)} story has ${S.minSources} or more sources yet.</p>`;
  const count = {}; articles.forEach(a => { count[a.f] = (count[a.f] || 0) + 1; });
  const feeds = feedsIn(fo.id).filter(f => hasData(f.id) && (count[f.id] || 0) >= FEW_ARTICLES);
  const kinds = [...new Set(feeds.map(f => f.type))], ids = kinds.flatMap(t => feeds.filter(f => f.type === t).map(f => f.id));
  const sets = Object.fromEntries(ids.map(id => [id, new Set(list.filter(s => s.feeds.has(id)).map(s => s.id))]));
  const overlap = (x, y) => { if (x === y) return 1; let n = 0; sets[x].forEach(v => { if (sets[y].has(v)) n++; }); const u = sets[x].size + sets[y].size - n; return u ? n / u : 0; };
  // brightness is scaled to the closest pair, so the blocks show even where no two sources share most stories
  let top = 0; ids.forEach(x => ids.forEach(y => { if (x !== y) top = Math.max(top, overlap(x, y)); }));
  const heat = `<div class="bs-heat" style="--n:${ids.length}"><span></span>${ids.map(id => `<span class="hc">${fav(id, "sm")}</span>`).join("")}
    ${ids.map(x => `<span class="hr">${fav(x, "sm")}<span>${esc(nm(x))}</span></span>${ids.map(y => { const v = overlap(x, y); return x === y ? `<i class="self"></i>` : `<button type="button" data-act="blpair" data-a="${x}" data-b="${y}" style="--v:${(top ? v / top : 0).toFixed(3)}" aria-label="${esc(`${nm(x)} and ${nm(y)}: ${P(v)} in common`)}" data-tip="${esc(`<b>${esc(nm(x))} × ${esc(nm(y))}</b><span class='m'>${P(v)} of their stories in common</span>`)}"></button>`; }).join("")}`).join("")}</div>`;
  const miss = id => 1 - rateOf([id], list), typeAvg = t => { const l = feeds.filter(f => f.type === t).map(f => miss(f.id)); return l.reduce((a, b) => a + b, 0) / l.length; };
  const rows = feeds.map(f => ({ f, v: miss(f.id), p: typeAvg(f.type) })).sort((a, b) => a.v - b.v);
  const peerRow = ({ f, v, p }) => { const d = Math.round((v - p) * 100); return `<button type="button" class="bs-pr" data-act="blsource" data-f="${f.id}">${fav(f.id, "sm")}<span class="nm"><b>${esc(nm(f.id))}</b><small>${esc(f.type)}</small></span><span class="bs-track"><i style="width:${P(v)}"></i><em style="left:${P(p)}" aria-hidden="true"></em></span><b class="v">${P(v)}</b><span class="d${d > 8 ? " hi" : ""}">${d > 0 ? "+" : ""}${d} vs its kind</span></button>`; };
  const left = feedsIn(fo.id).filter(f => !ids.includes(f.id));
  return `<div class="bs-map">
    <section class="panel"><header><h3>Overlap</h3><span class="pmeta">share of stories two sources have in common · brighter is more</span></header>${heat}
      <p class="note">Pick a square to compare those two sources.</p></section>
    <section class="panel"><header><h3>Compared with outlets like it</h3></header><p class="note">The share of widely reported stories each source didn't run. The tick is the average for its kind of outlet.</p>${rows.map(peerRow).join("")}
      ${left.length ? `<p class="note">Not shown: ${esc(left.map(f => nm(f.id)).join(", "))} (no data, or fewer than ${FEW_ARTICLES} articles in this period).</p>` : ""}</section></div>`;
}

// an opened row asks for the closest headline from the side that didn't run it
export function blindNear() {
  const fo = blindFolder(); if (!fo) return [];
  const sd = sidesOf(fo.id), cur = st.blBucket;
  return (cur === "a" ? sd.b : cur === "b" || !cur ? sd.a : []).filter(hasData);
}
/* the outlets on Side A of the folder on show: the ones the sidebar marks while Blindspots is open */
export const blindSideA = () => { const fo = blindFolder(); return fo ? sidesOf(fo.id).a : []; };
/* a source clicked in the sidebar becomes Side A of its folder's comparison; Side B keeps what it was, minus that source */
export function pickSideA(feed) {
  const folder = FD[feed].folder, cur = sidesOf(folder);
  const b = cur.rest ? [] : cur.b.filter(id => id !== feed);
  st.blFolder = folder;
  setSides(folder, { a: [feed], b: cur.rest || !b.length ? "rest" : b });
}

/* the folder on show: the one picked, else the first with something to say */
export function blindFolder() {
  const { k, id } = scopeOf();
  if (k === "folder") return FM[id];
  if (k === "feed") return FM[FD[id].folder];
  const folders = scopeFolders();
  return folders.find(f => f.id === st.blFolder) || folders.find(f => mySourcesIn(f.id).length) || folders[0];
}
export function viewBlind() {
  const fo = blindFolder();
  if (!fo) return `<div class="empty">No sources yet.</div>`;
  const sd = sidesOf(fo.id), names = [sideName(fo.id, sd.a, false, "A"), sideName(fo.id, sd.b, sd.rest, "B")];
  const head = st.blTab === "map"
    ? `<div class="bs-sentence"><span>All sources in</span>${folderPicker(fo)}<span>· stories that ${S.minSources} or more sources reported</span></div>`
    : `<div class="bs-sentence"><span>Compare</span>${picker("a", names[0], sd.a)}<span>with</span>${picker("b", names[1], sd.b)}<span>in</span>${folderPicker(fo)}</div>`;
  return `<div class="bs"><div class="bs-top">${head}${modeSwitch()}</div>${st.blTab === "map" ? viewMap(fo) : viewCompare(fo)}</div>`;
}
