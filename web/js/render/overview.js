// Split mechanically from demo/app.js. Behaviour unchanged.
import { bmBtn, fav, linkClose, linkOpen, names, qBadge, sThumb, secHead, seg, short, srcLine } from "./common.js";
import { range } from "./settings.js";
import { FD, S, SM, articles, copyOf, editsOf, feedsOf, inScope, indep, isStory, live, mutedBy, nowMin, scopeFolders, scopeOf, st, stories, storyDataVersion, toneOf, muteHides, showMuted } from "../state.js";
import { tip } from "../ui.js";
import { I, esc, fmt, pad2, plural, span } from "../util.js";

// The ways Overview can order a category: [setting value, name, what it does, icon]. The first is the default.
export const OV_RANKS = [
  ["trending", "Trending", "Big or surging, with heat. Fades after the stale limit.", "zap"],
  ["covered", "Most covered", "Most independent outlets, any age.", "users"],
  ["rising", "Rising", "Most outlets gained in 2 hours.", "trend"],
  ["newest", "Newest", "Most recently started stories first.", "clock"],
];
// Overview's own buttons, shown beside the page title
const rankChoice = ([v, name, what, icon]) => `<button type="button" class="ov-rank" data-act="ovrank" data-val="${v}" aria-pressed="${S.ovRank === v}"><span class="ico">${I(icon)}</span><span class="txt"><b>${name}</b><small>${what}</small></span>${I("check", "tick")}</button>`;
export const overviewTools = () => `<details class="ov-cfg"><summary class="icon-btn sm" aria-label="Overview settings">${I("settings")}</summary>
  <div class="ov-pop"><section role="group" aria-label="Rank by"><h4>Rank by</h4>${OV_RANKS.map(rankChoice).join("")}</section>
  <section><h4>Stories per category</h4>${seg("ovtop", S.ovTop, [5, 10, 15, 20].map(n => [n, n]), "ov-count")}</section></div></details>`;

/* ── overview: the landing page. Every story, ranked by a live importance score ── */
// Trending, the default: independent outlets plus heat. Heat counts the outlets that joined in the last SURGE_MIN minutes
// beyond the usual pace for that long, so a story breaking or coming back can pass a bigger, steady one. An outlet
// counts when it first joins, so follow-ups add nothing. A young story (first article under NEW_MIN minutes old) may
// list at NEW_OUTLETS outlets; past that it needs S.minSources. Nothing fades until the story has been quiet for
// S.storyStaleAfter hours, then the score halves every day. The other choices (S.ovRank) order the same stories
// differently; where two tie, Most covered puts the one updated later first and Rising the one trending higher.
const SURGE_MIN = 120, SURGE_WEIGHT = 2, NEW_MIN = 120, NEW_OUTLETS = 2, HALF_LIFE_MIN = 24 * 60;
// Trending's own weights: heat counts for more, and a recency term (up to RECENCY points, gone after RECENCY_MIN quiet
// minutes) moves stories on every fetch without fading any of them.
const HEAT_WEIGHT = 3, RECENCY = 2, RECENCY_MIN = 6 * 60;
// What a story looks like at time t: its independent outlets, how many joined in the last SURGE_MIN minutes, and the
// usual number for that long. `seen` limits it to the articles the app had by then, so a past ranking isn't changed by
// what was fetched later. Null when no outlet counts.
export function measureAt(s, t, seen = Infinity) {
  const arts = s.arts.filter(a => a.time <= t && !(a.seenMin > seen)), cp = copyOf(s), joined = new Map();
  arts.forEach(a => { if (!cp[a.f]) joined.set(a.f, Math.min(a.time, joined.get(a.f) ?? Infinity)); });
  if (!joined.size) return null;
  const first = Math.min(...arts.map(a => a.time)), last = Math.max(...arts.map(a => a.time)), from = t - SURGE_MIN;
  const before = [...joined.values()].filter(at => at <= from).length;
  const usual = before / Math.max(1, (from - first) / SURGE_MIN);
  return { outlets: joined.size, first, last, before, usual, recent: joined.size - before, surge: Math.max(0, joined.size - before - usual) };
}
// The outlets a story needs to be listed under the current choice
const listedAt = (m, t) => S.ovRank === "trending" && t - m.first < NEW_MIN ? Math.min(NEW_OUTLETS, S.minSources) : S.minSources;
export function hotAt(s, t, seen = Infinity) {
  const m = measureAt(s, t, seen);
  if (!m || m.outlets < listedAt(m, t)) return null;
  if (S.ovRank === "covered") return m.outlets + m.last / 1e7;  // minutes / 1e7 stays well under one outlet
  if (S.ovRank === "newest") return m.first;
  const trend = (m.outlets + SURGE_WEIGHT * m.surge) / Math.pow(1 + (t - m.last) / 240, 1.3);
  if (S.ovRank === "rising") return m.outlets - m.before + trend / (1 + trend);
  const quiet = t - m.last, stale = S.storyStaleAfter * 60;
  const fade = quiet <= stale ? 1 : Math.pow(0.5, (quiet - stale) / HALF_LIFE_MIN);
  return (m.outlets + HEAT_WEIGHT * m.surge) * fade + RECENCY * Math.max(0, 1 - quiet / RECENCY_MIN);
}
const rankedRuns = new Map();
let rankInputs;
function hotRanks(t, seen) {
  if (seen !== undefined && rankedRuns.has(t)) return rankedRuns.get(t);
  const folders = new Map();
  for (const s of stories) {
    if (!s.arts.length || s.feeds.size < (S.ovRank === "trending" ? Math.min(NEW_OUTLETS, S.minSources) : S.minSources)) continue;
    const h = hotAt(s, t, seen);
    if (h == null) continue;
    if (!folders.has(s.folder)) folders.set(s.folder, []);
    folders.get(s.folder).push({ s, h });
  }
  for (const [folder, scored] of folders) {
    folders.set(folder, scored.sort((a, b) => b.h - a.h).map(x => x.s));
  }
  // Before the first run the ranking follows the clock, so only reuse rankings pinned to a run.
  if (seen !== undefined) rankedRuns.set(t, folders);
  return folders;
}
export function growth(s, w = 100, h = 26) {
  const now = nowMin(), t0 = Math.floor(s.first / 60) * 60, range = Math.max(30, now - t0);
  const seen = new Set(), steps = [];
  s.arts.forEach(a => { if (!seen.has(a.f)) { seen.add(a.f); steps.push([a.time, seen.size]); } });
  const max = Math.max(seen.size, 4), X = t => ((t - t0) / range * w).toFixed(1), Y = n => (h - 2 - n / max * (h - 4)).toFixed(1);
  let d = `M0 ${Y(0)}`;
  steps.forEach(([t, n]) => { d += ` H${X(t)} V${Y(n)}`; });
  d += ` H${w}`;
  const tip = esc(`<b>Sources over time</b><span class='m'>1 at ${fmt(s.first)} → ${seen.size} by ${fmt(s.last)}</span>`);
  return `<span class="gwrap" data-tip="${tip}"><svg class="gspark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><path class="a" d="${d} V${h} H0 Z"/><path class="l" d="${d}"/></svg></span>`;
}
export function favStack(s, max) {
  const ids = [...new Set(s.arts.map(a => a.f))];
  return `<span class="favstack" data-tip="${esc(`<b>${plural(ids.length, "source")}, in order</b><span class='m'>${esc(names(ids))}</span>`)}">${ids.slice(0, max).map(id => fav(id)).join("")}${ids.length > max ? `<span class="more">+${ids.length - max}</span>` : ""}</span>`;
}
export function moveTag(s, i, base) {
  if (!base) return "";  // nothing to compare with until two runs have fetched
  const j = base.indexOf(s);
  if (j < 0) return `<span class="mv new" data-tip="${esc("<b>New in the ranking in the last run</b>")}">NEW</span>`;
  const d = j - i, tip = `data-tip="${esc(`<b>Rank change in the ${fmt(st.rankAt[0])} run</b>`)}"`;
  return d > 0 ? `<span class="mv up" ${tip}>▲${d}</span>` : d < 0 ? `<span class="mv down" ${tip}>▼${-d}</span>` : `<span class="mv same" ${tip}>–</span>`;
}
export function viewOverview() {
  const now = nowMin(), { k, id } = scopeOf();
  const [at, prev] = st.rankAt;
  const inputs = JSON.stringify([storyDataVersion, S.ovRank, S.minSources, at, prev]);
  if (inputs !== rankInputs) { rankedRuns.clear(); rankInputs = inputs; }
  const ranks = hotRanks(at ?? now, at), previous = prev == null ? null : hotRanks(prev, prev);
  const recentN = s => new Set(s.arts.filter(a => a.time > now - 60).map(a => a.f)).size;
  // judged by when articles were first seen, so one published earlier but fetched just now counts as new
  const seenOf = a => a.seenMin ?? a.time, firstSeen = s => Math.min(...s.arts.map(seenOf));
  const byUpdate = st.rankAt[1] != null && !(st.markedSeen >= st.rankAt[1]), sinceWord = byUpdate ? "in the last update" : "since you looked";
  const sinceN = s => { const seen = new Set(s.arts.filter(a => seenOf(a) <= st.seenAt).map(a => a.f)); return new Set(s.arts.filter(a => seenOf(a) > st.seenAt && !seen.has(a.f)).map(a => a.f)).size; };
  const sinceTag = s => { const n = sinceN(s), ed = editsOf(s).filter(x => x.e.at > st.seenAt).length; return (firstSeen(s) > st.seenAt ? `<span class="since">new ${sinceWord}</span>` : n ? `<span class="since">+${n} ${sinceWord}</span>` : "") + (ed ? `<span class="edtag">${I("edit")}edited</span>` : ""); };
  const entries = s => `<div class="ov-exp">${[...s.arts].sort((a, b) => a.time - b.time).map(a => `<div class="ov-entry"><span class="t">${fmt(a.time)}</span>${fav(a.f, "sm")}${linkOpen(a.link, "h")}${esc(a.h)}<small><span class="at">${fmt(a.time)} · </span>${esc(FD[a.f].name)}</small>${linkClose(a.link)}${qBadge(a.q, a.f)}${bmBtn(a)}</div>`).join("")}
  </div>`;
  // Heat, Trending only: outlets joining faster than usual right now. Warm from one above usual, hot from two.
  const heat = s => {
    const m = S.ovRank === "trending" && measureAt(s, at ?? now, at);
    if (!m || m.surge < 1) return "";
    const lvl = m.surge >= 2 ? "hot" : "warm", word = m.recent === 1 ? "outlet" : "outlets";
    return `<span class="heat ${lvl}" data-tip="${esc(`<b>${lvl === "hot" ? "Hot" : "Warm"}: ${m.recent} ${word} in the last 2 h</b><span class='m'>usually about ${Math.round(m.usual)} in that time</span>`)}">${I("flame")}</span>`;
  };
  const chev = s => I("chevD", "chev" + (st.ovOpen.has(s.id) ? " open" : ""));
  // A story's title side opens it in the digest; its other side lists who is reporting, in place.
  const who = s => `data-act="ovexp" data-id="${s.id}" aria-expanded="${st.ovOpen.has(s.id)}"`;
  const main = scopeFolders().map(fo => {
    // The order and each story's movement are fixed as of the last run; both change when the next one finishes.
    const tone = toneOf(fo.id), ranked = ranks.get(fo.id) || [];
    const base = previous ? previous.get(fo.id) || [] : null;
    const move = s => moveTag(s, ranked.indexOf(s), base);  // by its place in the whole folder, whatever is filtered out
    let list = ranked, muted = list.filter(mutedBy);
    if (!showMuted()) list = list.filter(s => !mutedBy(s));
    if (k === "feed") list = list.filter(s => s.feeds.has(id));
    list = list.slice(0, S.ovTop);
    const head = secHead(tone, "folder", esc(fo.name));
    if (!list.length) return `<section class="ov-sec">${head}<div class="empty">No stories with ${S.minSources} or more sources yet.</div></section>`;
    const [lead, ...rest] = list, ln = recentN(lead);
    return `<section class="ov-sec t-${tone}">${head}
      <div class="ov-leadwrap${st.ovOpen.has(lead.id) ? " open" : ""}"><div class="ov-lead t-${tone}" data-act="story" data-id="${lead.id}">${sThumb(lead)}
        <div class="body"><span class="ov-top"><span class="rk">#1</span>${move(lead)}${heat(lead)}<span>${esc(lead.topic || fo.name)}</span></span>
          <button type="button" class="h">${esc(lead.title)}</button>
          <button type="button" class="btn sm who" ${who(lead)}>${favStack(lead, 6)}<span class="lbl">Who's reporting</span>${chev(lead)}</button>
          <span class="ov-meta"><span>${srcLine(lead, feedsOf(lead).length)}</span>${sinceTag(lead)}${ln ? `<span><b>+${ln}</b> this hour</span>` : ""}<span>updated ${span(now - lead.last)} ago</span></span>${growth(lead, 200, 34)}</div></div>
        ${st.ovOpen.has(lead.id) ? entries(lead) : ""}</div>
      ${rest.length ? `<div class="ov-list">${rest.map((s, i) => `<div class="ov-item${st.ovOpen.has(s.id) ? " open" : ""}"><div class="ov-row t-${tone}"><button type="button" class="ov-open" data-act="story" data-id="${s.id}"><span class="rkcol"><span class="rk">${pad2(i + 2)}</span>${move(s)}${heat(s)}</span><span class="h">${esc(s.title)}<small>${s.topic ? `${esc(s.topic)} · ` : ""}updated ${span(now - s.last)} ago ${sinceTag(s)}</small></span></button><button type="button" class="ov-more" ${who(s)} aria-label="Who's reporting: ${esc(s.title)}">${favStack(s, 5)}<span class="count" data-tip="${esc(`<b>${indep(s)} independent of ${s.feeds.size} outlets</b>`)}">${I("users")}${indep(s)}</span>${growth(s)}${chev(s)}</button></div>${st.ovOpen.has(s.id) ? entries(s) : ""}</div>`).join("")}</div>` : ""}
      ${muted.length && !muteHides() ? `<button class="muted-row" data-act="showmuted">${I("mute")}<span>${plural(muted.length, "muted story", "muted stories")}</span><span class="tag">${st.showMuted ? "hide" : "show"}</span></button>` : ""}
    </section>`;
  }).join("");
  const editEvs = articles.filter(a => a.edits && inScope(SM[a.story])).flatMap(a => a.edits.map(e => ({ t: e.at, html: `<button class="ev t-pink${a.id === st.freshArt ? " fresh" : ""}" data-act="story" data-id="${a.story}"><span class="t">${fmt(e.at)}</span>${fav(a.f, "sm")}<span class="what"><b>${esc(short(FD[a.f].name))}</b> changed a ${e.field === "title" ? "headline" : "summary"}</span><span class="h">${esc(e.field === "title" ? e.now : a.h)}</span></button>` })));
  const artEvs = articles.filter(a => inScope(SM[a.story])).sort((a, b) => b.time - a.time || b.id - a.id).slice(0, 40).map(a => {
    const s = SM[a.story], before = s.arts.filter(x => x.time < a.time || (x.time === a.time && x.id < a.id));
    const n = new Set([...before.map(x => x.f), a.f]).size;
    const verb = !before.length ? (isStory(s) ? "started a story" : "new story") : before.some(x => x.f === a.f) ? "follow-up" : `joined · <span class="k">${n} sources</span>`;
    return { t: a.time, html: `<button class="ev t-${toneOf(s.folder)}${a.id === st.freshArt && !a.edits ? " fresh" : ""}" data-act="story" data-id="${s.id}"><span class="t">${fmt(a.time)}</span>${fav(a.f, "sm")}<span class="what"><b>${esc(short(FD[a.f].name))}</b> ${verb}</span><span class="h">${esc(before.length ? s.title : a.h)}</span></button>` };
  });
  const evs = [...editEvs, ...artEvs].sort((a, b) => b.t - a.t).slice(0, 40).map(x => x.html).join("");
  const all = live().filter(s => inScope(s) && isStory(s));
  const sNew = all.filter(s => firstSeen(s) > st.seenAt).length, sGrew = all.filter(s => firstSeen(s) <= st.seenAt && sinceN(s)).length;
  const sEd = articles.filter(a => a.edits && inScope(SM[a.story])).reduce((n, a) => n + a.edits.filter(e => e.at > st.seenAt).length, 0);
  const since = !(sNew || sGrew || sEd) ? "" : `<div class="since-bar">${I("eye")}<span>${byUpdate ? `Last update, since <b>${fmt(st.seenAt)}</b>` : `Since <b>${fmt(st.seenAt)}</b>`}: <b>${sNew}</b> new · <b>${sGrew}</b> grew · <b>${sEd}</b> ${sEd === 1 ? "edit" : "edits"}</span><button class="btn sm ghost" data-act="markseen">Mark all seen</button></div>`;
  return `${since}<div class="ov"><div class="ov-main">${main}</div><aside class="ov-side">${secHead("slate", "radio", "Live log", st.run.active ? "live" : "")}<div class="panel t-slate ov-log"><div class="events">${evs}</div></div></aside></div>`;
}
