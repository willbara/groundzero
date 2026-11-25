// Split mechanically from demo/app.js. Behaviour unchanged.
import { bmBtn, fav, linkClose, linkOpen, names, qBadge, sThumb, secHead, seg, short, srcLine } from "./common.js";
import { range } from "./settings.js";
import { FD, S, SM, articles, copyOf, editsOf, feedsOf, inScope, indep, isStory, live, mutedBy, nowMin, scopeFolders, scopeOf, st, stories, toneOf } from "../state.js";
import { tip } from "../ui.js";
import { I, esc, fmt, pad2, plural, span } from "../util.js";

/* ── overview: the landing page. Every story, ranked by a live importance score ── */
// Score rises with sources, and more when a story is picking up outlets faster than it did before: those that joined
// in the last SURGE_MIN minutes beyond its usual number for that long. So a story breaking or coming back can pass a
// bigger, steady one. An outlet counts when it first joins, so follow-ups add nothing. It decays as a story goes quiet.
const SURGE_MIN = 120, SURGE_WEIGHT = 2;
export function hotAt(s, t) {
  const arts = s.arts.filter(a => a.time <= t), cp = copyOf(s), joined = new Map();
  arts.forEach(a => { if (!cp[a.f]) joined.set(a.f, Math.min(a.time, joined.get(a.f) ?? Infinity)); });
  if (joined.size < S.minSources) return null;
  const first = Math.min(...arts.map(a => a.time)), last = Math.max(...arts.map(a => a.time)), from = t - SURGE_MIN;
  const before = [...joined.values()].filter(at => at <= from).length;
  const usual = before / Math.max(1, (from - first) / SURGE_MIN);
  const surge = Math.max(0, joined.size - before - usual);
  return (joined.size + SURGE_WEIGHT * surge) / Math.pow(1 + (t - last) / 240, 1.3);
}
export const hotRank = (folder, t) => live().filter(s => s.folder === folder).map(s => ({ s, h: hotAt(s, t) })).filter(x => x.h != null).sort((a, b) => b.h - a.h).map(x => x.s);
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
  const j = base.indexOf(s);
  if (j < 0) return `<span class="mv new" data-tip="${esc("<b>New in the ranking since the last run</b>")}">NEW</span>`;
  const d = j - i, tip = `data-tip="${esc(`<b>Rank since the ${fmt(st.lastRun.at)} run</b>`)}"`;
  return d > 0 ? `<span class="mv up" ${tip}>▲${d}</span>` : d < 0 ? `<span class="mv down" ${tip}>▼${-d}</span>` : `<span class="mv same" ${tip}>–</span>`;
}
export function viewOverview() {
  const now = nowMin(), { k, id } = scopeOf();
  const recentN = s => new Set(s.arts.filter(a => a.time > now - 60).map(a => a.f)).size;
  const sinceN = s => { const seen = new Set(s.arts.filter(a => a.time <= st.seenAt).map(a => a.f)); return new Set(s.arts.filter(a => a.time > st.seenAt && !seen.has(a.f)).map(a => a.f)).size; };
  const sinceTag = s => { const n = sinceN(s), ed = editsOf(s).filter(x => x.e.at > st.seenAt).length; return (s.first > st.seenAt ? `<span class="since">new since you looked</span>` : n ? `<span class="since">+${n} since you looked</span>` : "") + (ed ? `<span class="edtag">${I("edit")}edited</span>` : ""); };
  const entries = s => `<div class="ov-exp">${[...s.arts].sort((a, b) => a.time - b.time).map(a => `<div class="ov-entry"><span class="t">${fmt(a.time)}</span>${fav(a.f, "sm")}${linkOpen(a.link, "h")}${esc(a.h)}<small>${esc(FD[a.f].name)}</small>${linkClose(a.link)}${qBadge(a.q, a.f)}${bmBtn(a)}</div>`).join("")}
  </div>`;
  const chev = s => I("chevD", "chev" + (st.ovOpen.has(s.id) ? " open" : ""));
  // A story's title side opens it in the digest; its other side lists who is reporting, in place.
  const who = s => `data-act="ovexp" data-id="${s.id}" aria-expanded="${st.ovOpen.has(s.id)}"`;
  const main = scopeFolders().map(fo => {
    const tone = toneOf(fo.id), base = hotRank(fo.id, st.lastRun.at);
    let list = hotRank(fo.id, now), muted = list.filter(mutedBy);
    if (!st.showMuted) list = list.filter(s => !mutedBy(s));
    if (k === "feed") list = list.filter(s => s.feeds.has(id));
    const total = list.length;
    list = list.slice(0, S.ovTop);
    const head = secHead(tone, "folder", esc(fo.name), `${total > list.length ? `top ${list.length} of ${total} stories` : plural(total, "story", "stories")} · ${S.window} h`);
    if (!list.length) return `<section class="ov-sec">${head}<div class="empty">No stories with ${S.minSources} or more sources yet.</div></section>`;
    const [lead, ...rest] = list, ln = recentN(lead);
    return `<section class="ov-sec t-${tone}">${head}
      <div class="ov-leadwrap${st.ovOpen.has(lead.id) ? " open" : ""}"><div class="ov-lead t-${tone}" data-act="story" data-id="${lead.id}">${sThumb(lead)}
        <div class="body"><span class="ov-top"><span class="rk">#1</span>${moveTag(lead, 0, base)}<span>${esc(lead.topic || fo.name)}</span></span>
          <button type="button" class="h">${esc(lead.title)}</button>
          <button type="button" class="btn sm who" ${who(lead)}>${favStack(lead, 6)}<span class="lbl">Who's reporting</span>${chev(lead)}</button>
          <span class="ov-meta"><span>${srcLine(lead, feedsOf(lead).length)}</span>${sinceTag(lead)}${ln ? `<span><b>+${ln}</b> this hour</span>` : ""}<span>updated ${span(now - lead.last)} ago</span></span>${growth(lead, 200, 34)}</div></div>
        ${st.ovOpen.has(lead.id) ? entries(lead) : ""}</div>
      ${rest.length ? `<div class="ov-list">${rest.map((s, i) => `<div class="ov-item${st.ovOpen.has(s.id) ? " open" : ""}"><div class="ov-row t-${tone}"><button type="button" class="ov-open" data-act="story" data-id="${s.id}"><span class="rkcol"><span class="rk">${pad2(i + 2)}</span>${moveTag(s, i + 1, base)}</span><span class="h">${esc(s.title)}<small>${esc(s.topic || fo.name)} · updated ${span(now - s.last)} ago ${sinceTag(s)}</small></span></button><button type="button" class="ov-more" ${who(s)} aria-label="Who's reporting: ${esc(s.title)}">${favStack(s, 5)}<span class="count" data-tip="${esc(`<b>${indep(s)} independent of ${s.feeds.size} outlets</b>`)}">${I("users")}${indep(s)}</span>${growth(s)}${chev(s)}</button></div>${st.ovOpen.has(s.id) ? entries(s) : ""}</div>`).join("")}</div>` : ""}
      ${muted.length ? `<button class="muted-row" data-act="showmuted">${I("mute")}<span>${plural(muted.length, "muted story", "muted stories")}</span><span class="tag">${st.showMuted ? "hide" : "show"}</span></button>` : ""}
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
  const sNew = all.filter(s => s.first > st.seenAt).length, sGrew = all.filter(s => s.first <= st.seenAt && sinceN(s)).length;
  const sEd = articles.filter(a => a.edits && inScope(SM[a.story])).reduce((n, a) => n + a.edits.filter(e => e.at > st.seenAt).length, 0);
  const since = !(sNew || sGrew || sEd) ? "" : `<div class="since-bar">${I("eye")}<span>Since you last looked at <b>${fmt(st.seenAt)}</b>: <b>${sNew}</b> new · <b>${sGrew}</b> grew · <b>${sEd}</b> ${sEd === 1 ? "edit" : "edits"}</span><button class="btn sm ghost" data-act="markseen">Mark all seen</button></div>`;
  const cfg = `<div class="ov-tools"><details class="ov-cfg"><summary class="icon-btn" aria-label="Overview settings">${I("settings")}</summary>
    <div class="ov-pop"><span>Stories per category</span>${seg("ovtop", S.ovTop, [5, 10, 15, 20].map(n => [n, n]))}</div></details></div>`;
  return `${since}${cfg}<div class="ov"><div class="ov-main">${main}</div><aside class="ov-side">${secHead("slate", "radio", "Live log", st.run.active ? "live" : "caught up")}<div class="panel t-slate ov-log"><div class="events">${evs}</div></div></aside></div>`;
}
