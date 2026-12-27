// Digest: story list, wire and reader.
import { alertOf } from "../alerts.js";
import { extract } from "../extract.js";
import { coverageEligible } from "./coverage.js";
import { articleText, artTip, bmBtn, changeOf, countPill, excerptParts, fav, ftag, kpi, names, noData, outLink, qBadge, sThumb, secHead, seg, short, sourceExcerpt, squares, srcLine, thumb, wordDiff } from "./common.js";
import { D, FD, FM, S, SM, STOP, copyOf, cutoffOf, editsOf, factStats, feedsOf, folderNames, inScope, indep, isStory, isoMin, live, llmOn, loadText, mutedBy, nowMin, orderedFeedsOf, rankCmp, rankOf, scopeFolders, scopeOf, secPerArticle, showFacts, st, stories, toneOf, typesOf, words, muteHides, showMuted } from "../state.js";
import { tip } from "../ui.js";
import { menuChoice, menuSection } from "./menu.js";
import { $, I, durStr, esc, fmt, fmtTick, pad2, pct, plural, safeHref, span } from "../util.js";

/* ── digest ── */
export const MATCH_NOTE = "Judged to be about the same fact. The accounts can differ.";
export const VOICE_NOTE = "Each line is from one outlet. Others may report the same thing.";
// how a one-outlet row names where its sentence is already shown; the two lower groups can sit side by side
const SHOWN_IN = { matched: "same sentence as in Matched", voices: "same sentence as in Individual voices" };
const SINGLE_NOTE = "Other outlets may cover this in a story not grouped with it.";
export const viewDigest = () => `<div class="d-col"><div id="dTools">${toolsHTML()}</div><div class="d-list" id="dList">${listHTML()}</div></div><div class="d-read" id="dRead">${readerHTML()}</div>`;
// How each folder's stories are ordered (Settings key digestSort; the menu beside All / New / Unread). The number on a
// card stays its rank by outlets.
export const SORTS = [
  ["outlets", "Most outlets", "Most independent outlets first.", "users", rankCmp],
  ["fewest", "Fewest outlets", "Smallest stories first.", "users", (a, b) => indep(a) - indep(b) || a.feeds.size - b.feeds.size || b.last - a.last],
  ["newest", "Newest", "Most recently started first.", "clock", (a, b) => b.first - a.first],
  ["oldest", "Oldest", "Longest running first.", "clock", (a, b) => a.first - b.first],
  ["updated", "Latest article", "Stories with the newest article first.", "trend", (a, b) => b.last - a.last || rankCmp(a, b)],
];
const sortOf = () => SORTS.find(x => x[0] === S.digestSort) || SORTS[0];
const sortMenu = () => `<details class="menu d-sort" data-menu="d-sort"><summary class="btn icon sm${S.digestSort !== "outlets" ? " on" : ""}" aria-label="Sort stories: ${sortOf()[1]}" data-tip="${esc(`<b>Sort · ${sortOf()[1]}</b>`)}">${I("sort")}</summary>
  <div class="menu-pop right">${menuSection("Sort by", SORTS.map(([v, name, what]) => menuChoice({ act: "dsort", val: v, on: S.digestSort === v, label: name, sub: what })).join(""))}</div></details>`;
export function visibleStories() {
  let list = live().filter(s => isStory(s) && inScope(s)).sort(sortOf()[4]);
  if (st.filter === "new") list = list.filter(changeOf);
  if (st.filter === "unread") list = list.filter(s => !st.read.has(s.id));
  return list;
}
const onShow = s => showMuted() || !mutedBy(s);
// the stories whose cards are on show, in the order listed: folder by folder, then rank
export const shownStories = () => {
  const vis = visibleStories();
  return scopeFolders().filter(fo => !st.digestShut.has(fo.id)).flatMap(fo => vis.filter(s => s.folder === fo.id && onShow(s)));
};
// a section heading that collapses its folder, like the arrow in the feeds column
const foldHead = (folder, shut, tone, title, meta) => `<h2 class="fold-h"><button class="sec-head sec-fold t-${tone}" data-act="dfold" data-f="${folder}" aria-expanded="${!shut}">${I("chevD", "chev" + (shut ? " shut" : ""))}<span class="sec-ico">${I("folder")}</span><span class="sec-name">${title}</span><span class="sec-meta">${meta}</span></button></h2>`;
// the buttons stay above the list, which scrolls by itself
function toolsHTML() {
  const base = live().filter(s => isStory(s) && inScope(s));
  const n = x => `<span class="n">${x}</span>`;
  return `<div class="list-tools">${seg("tab", st.tab, [["stories", "Stories"], ["wire", `Live ${n(st.wire.filter(w => inScope(SM[w.a.story])).length)}`]], "round")}${st.tab === "stories" ? seg("filter", st.filter, [["all", `All ${n(base.length)}`], ["new", `New ${n(base.filter(changeOf).length)}`], ["unread", `Unread ${n(base.filter(s => !st.read.has(s.id)).length)}`]]) + sortMenu() : ""}</div>`;
}
export function drawList(top = false) {
  const list = $("#dList"), y = top ? 0 : list.scrollTop;
  $("#dTools").innerHTML = toolsHTML();
  list.innerHTML = listHTML(); list.scrollTop = y;
}
export function listHTML() {
  if (st.tab === "wire") return wireHTML();
  const vis = visibleStories(), { k, id } = scopeOf();
  return scopeFolders().map(fo => {
    const list = vis.filter(s => s.folder === fo.id), tone = toneOf(fo.id);
    const singles = live().filter(s => s.folder === fo.id && indep(s) === 1 && inScope(s)).length;
    const shut = st.digestShut.has(fo.id);
    const head = foldHead(fo.id, shut, tone, k === "feed" ? `${esc(fo.name)} · ${esc(short(FD[id].name))}` : esc(fo.name), plural(list.length, "story", "stories"));
    if (shut) return `<div class="list-sec shut">${head}</div>`;
    return `<div class="list-sec">${head}
      ${list.filter(onShow).map(s => cardHTML(s)).join("") || (st.filter !== "all" ? `<div class="empty">No ${st.filter} stories in ${esc(fo.name)}.<br><button class="btn sm" style="margin-top:12px" data-act="filter" data-val="all">Show all</button></div>` : `<div class="empty">No stories with ${S.minSources} or more outlets yet.</div>`)}
      ${mutedRow(list)}
      ${singles ? `<button class="more-card t-${tone}" data-act="gosingles" data-scope="${k === "feed" ? st.scope : "folder:" + fo.id}"><b>${singles}</b><span>${singles === 1 ? "story" : "stories"} from one outlet in ${esc(fo.name)}</span>${I("chevR")}</button>` : ""}
    </div>`;
  }).join("");
}
export function mutedRow(list) {
  const m = list.filter(mutedBy);
  if (!m.length || muteHides()) return "";
  return `<button class="muted-row" data-act="showmuted">${I("mute")}<span>${plural(m.length, "muted story", "muted stories")} · ${esc([...new Set(m.map(mutedBy))].join(", "))}</span><span class="tag">${st.showMuted ? "hide" : "show"}</span></button>`;
}
export function cardHTML(s, sample = false) {
  const c = changeOf(s), f = showFacts(s) ? s.facts : null, total = feedsOf(s).length;
  const tag = sample ? "div" : "button", attrs = sample ? "" : ` data-act="story" data-id="${s.id}" data-sid="${s.id}"`;
  return `<${tag} class="s-card t-${toneOf(s.folder)}${sample || st.sel === s.id ? " active" : ""}${st.read.has(s.id) ? " read" : ""}"${attrs}>
    <div class="s-top"><span class="rank">${pad2(rankOf(s))}</span><span>${esc(s.topic || FM[s.folder].name)}</span>${f ? "<span>· Facts</span>" : ""}${c ? `<span class="chg ${c.cls}">${esc(c.label)}</span>` : ""}${alertOf(s) ? `<span class="al-tag" title="Alert: ${esc(alertOf(s))}">${I("bell")}${esc(alertOf(s))}</span>` : ""}${S.follow.includes(s.id) ? `<span class="al-tag fol" title="Following">${I("follow")}</span>` : ""}</div>
    <h3>${esc(s.title)}</h3>${sThumb(s)}
    <div class="s-foot"><span class="meter"><i style="width:${pct(s.feeds.size, total)}%"></i></span><span>${srcLine(s, total, true)}</span><span>since ${fmt(s.first)}</span></div>
  </${tag}>`;
}
export function wireHTML() {
  const items = st.wire.filter(w => inScope(SM[w.a.story]));
  return `<div class="wire-live"><span class="dot"></span>${st.run.active ? (st.run.trigger === "fetch" ? "Fetching feeds" : "Ingesting · a run is in progress") : `Caught up · ${D.nextRun ? `next fetch ${fmt(isoMin(D.nextRun))}` : "next fetch on the next run"}`}</div>` + (items.map(w => {
    const a = w.a, s = SM[a.story], f = FD[a.f];
    if (w.edit) return `<div class="wire-item edit t-pink${w.fresh ? " fresh" : ""}"><div class="w-top">${fav(a.f, "sm")}<span class="o">${esc(f.name)}</span><span>${fmt(w.edit.at)}</span><span style="margin-left:auto">${bmBtn(a)}</span></div><h4 class="diff">${wordDiff(w.edit.was, w.edit.now, w.edit.field === "text")}</h4><div class="w-route">${I("edit")}<span>${w.edit.field === "title" ? "Headline" : "Summary"} changed</span></div></div>`;
    const route = indep(s) <= 1 && s.feeds.size <= 1
      ? `${qBadge(a.q, a.f)}${I("plus")}<span>New story</span>`
      : `${qBadge(a.q, a.f)}${I("chevR")}<button data-act="story" data-id="${s.id}">${esc(s.title)}</button>`;
    return `<div class="wire-item t-${toneOf(s.folder)}${w.fresh ? " fresh" : ""}"><div class="w-top">${fav(a.f, "sm")}<span class="o">${esc(f.name)}</span><span>${fmt(a.time)}</span><span style="margin-left:auto">${bmBtn(a)}</span></div><h4>${esc(a.h)}</h4>${thumb(a.img)}<div class="w-route">${route}</div></div>`;
  }).join("") || `<div class="empty">Nothing new here yet.</div>`);
}

/* reader */
export const readerTitle = title => `<h2 class="r-title">${esc(title)}</h2>`;
export function readerHTML() {
  const s = SM[st.sel];
  if (!s) return `<div class="empty">Pick a story.</div>`;
  // a one-source story shows its article, and quoted sentences open in their paragraph: both need the whole text
  if ((indep(s) < 2 || showFacts(s)) && s.arts.some(a => a.cut)) loadText(s.arts).then(ok => {
    const rd = $("#dRead");
    if (!rd || st.view !== "digest" || st.sel !== s.id) return;
    if (ok) {
      const active = document.activeElement?.dataset.k, y = rd.scrollTop;
      rd.innerHTML = readerHTML(); rd.scrollTop = y;
      if (active) rd.querySelector(`[data-act="fact"][data-k="${CSS.escape(active)}"]`)?.focus({ preventScroll: true });
    } else {
      const status = rd.querySelector(".r-body-status");
      if (status) status.textContent = "Article text could not be loaded.";
    }
  });
  const tone = toneOf(s.folder), n = s.feeds.size, ind = indep(s), total = feedsOf(s).length, first = s.arts[0];
  const eyebrow = `<div class="r-eyebrow">${ftag(s.folder)}${s.topic ? `<span>${esc(s.topic)}</span>` : ""}<span>${isStory(s) ? `Story #${rankOf(s)}` : ind >= 2 ? `Under ${S.minSources} outlets` : "One outlet"}</span></div>`;
  const head = `<button class="btn ghost r-back" data-act="back">${I("back")}Stories</button>${eyebrow}
    <div class="r-head"><div>${readerTitle(s.title)}
      <div class="r-meta"><span>${srcLine(s, total)}</span><span>First at <b>${fmt(s.first)}</b> by ${esc(short(FD[first.f].name))}</span>${s.updated != null ? `<span data-tip="${esc("<b>Last updated</b><span class='m'>The latest of: an article joining or arriving in a fetch, an edit seen, the facts being read, or Refresh.</span>")}">Updated <b>${fmt(s.updated)}</b></span>` : ""}</div>
      <div class="r-actions">${storyTools(s)}${refreshButton(s)}${moreMenu(s)}</div></div>
      ${sThumb(s)}</div>`;
  if (ind < 2) return `<article class="reader t-${tone}">${head}${editsPanel(s)}${singleBody(s)}</article>`;

  const f = showFacts(s) ? s.facts : null;
  const glance = `<div class="glance">
    ${kpi("teal", "users", "Outlets", ind, `from ${n} of ${total} feeds`)}
    ${kpi("indigo", "clock", "Reported over", span(s.last - s.first), [s.first, s.last].map(t => fmt(t).replaceAll(" ", "\u00a0")).join(" → "))}
    ${f ? kpi("green", "users", "Matched", f.shared.length, "across outlets") + kpi("violet", "user", "Individual voices", f.unique.length)
        : kpi("slate", "type", "Headlines", s.arts.length) + kpi("green", "layers", "Full text", pct(s.arts.filter(a => a.q === "F").length, s.arts.length) + "%")}
  </div>`;
  // the extraction state (tally only, extract now, its progress, Refresh's progress) sits where the Summary goes,
  // above Headlines; the Facts card stays below them
  let factsPart = "", modelPart = "";
  if (f) { factsPart = factsPanel(s); if (st.extracting?.id === s.id && st.extracting.refresh) modelPart = extractingHTML(); }
  else if (st.extracting?.id === s.id) modelPart = extractingHTML();
  else if (!llmOn()) modelPart = `<p class="r-tally">${I("info")}<span>Tally only: the model is off, so this story has counts but no facts.</span><button type="button" class="link" data-act="view" data-v="settings" data-tab="model">Model settings</button></p>`;
  else {
    const why = [ind < cutoffOf(s.folder) ? `Below the ${esc(FM[s.folder].name)} cutoff of ${cutoffOf(s.folder)} outlets.` : "", secPerArticle() ? `Extracting takes about ${durStr(Math.min(n, 6) * secPerArticle())}.` : ""].filter(Boolean).join(" ");
    modelPart = `<div class="callout t-orange r-sec">${I("zap")}<div><h4>Tally only</h4>${why ? `<p>${why}</p>` : ""}</div><button class="btn tone act" data-act="extract" data-id="${s.id}">${I("zap")}Extract facts</button></div>`;
  }

  return `<article class="reader t-${tone}">${head}${glance}${modelPart}${f ? summaryPanel(s) : ""}${headlinesPanel(s)}${editsPanel(s)}${factsPart}${coveragePanel(s)}</article>`;
}
// Follow (alerts.js: told when it gets new articles or edits, and listed in Saved), for a listed story
function storyTools(s) {
  if (!isStory(s)) return "";
  const f = S.follow.includes(s.id);
  return `<button type="button" class="btn sm${f ? " on" : ""}" data-act="follow" data-id="${s.id}" aria-pressed="${f}" aria-label="${f ? "Following" : "Follow"}">${I("follow")}<span class="lbl">${f ? "Following" : "Follow"}</span></button>`;
}
// The rest of a story's actions: the original article, Mute (folded or hidden in lists), Mark unread
function moreMenu(s) {
  const m = S.muteStories.includes(s.id), href = safeHref(s.lead.link);
  return `<details class="menu r-more" data-menu="r-more"><summary class="btn sm icon" aria-label="More actions" data-tip="<b>More</b>">${I("more")}</summary><div class="menu-pop">
    ${href ? `<a class="mc" href="${esc(href)}" target="_blank" rel="noopener noreferrer"><span class="tick on">${I("ext")}</span><span class="txt"><b>Open the original</b><small>${esc(short(FD[s.lead.f].name))}</small></span></a>` : ""}
    ${isStory(s) ? `<button type="button" class="mc" data-act="mutestory" data-id="${s.id}" aria-pressed="false"><span class="tick on">${I("mute")}</span><span class="txt"><b>${m ? "Unmute this story" : "Mute this story"}</b></span></button>` : ""}
    <button type="button" class="mc" data-act="unread" data-id="${s.id}" aria-pressed="false"><span class="tick on">${I("eye")}</span><span class="txt"><b>Mark unread</b></span></button></div></details>`;
}
// "Has it moved?", beside Original on a story with facts: download the articles again; read the story afresh, from
// its newest development, if anything changed (extract.js refreshStory)
const REFRESH_LIMIT = 30;
const REFRESH_TIP = `<b>Check for updates</b><span class='m'>Looks through the ${REFRESH_LIMIT} newest articles for new ones on this story. If something has changed, the facts and summary are updated.</span>`;
function refreshButton(s) {
  if (!showFacts(s) || !s.facts?.checked) return "";
  const busy = Boolean(st.extracting?.id === s.id && st.extracting.refresh);
  return `<button type="button" class="btn sm refresh-btn${busy ? " busy" : ""}" data-act="refresh" data-id="${s.id}" ${st.extracting ? "disabled" : ""} aria-busy="${busy}" aria-label="${busy ? "Checking for updates" : "Check for updates"}" data-tip="${esc(REFRESH_TIP)}">${I("refresh")}<span class="lbl">${busy ? "Checking…" : "Refresh"}</span></button>`
    + (S.fulltext !== "feed" && s.arts.length > REFRESH_LIMIT ? `<button type="button" class="btn sm ghost" data-act="refresh-all" data-id="${s.id}" ${st.extracting ? "disabled" : ""} aria-label="Refresh all articles" data-tip="Refresh all articles">${I("stack")}<span class="lbl">Refresh all</span></button>` : "");
}
// "Extracting facts…" with its progress (extract.progress events, painted in place by extract.js)
export function extractingHTML() {
  const x = st.extracting || {};
  return `<div class="callout t-orange r-sec x-prog" role="status">${I(x.refresh ? "refresh" : "zap")}<div><h4>${x.refresh ? "Checking for updates…" : "Extracting facts…"}</h4><p class="x-step">${esc(x.step || "Starting")}</p><div class="progress" aria-hidden="true"><i style="width:${Math.round((x.prog || 0) * 100)}%"></i></div></div></div>`;
}
// Settings → Extraction → Summary: "written" shows the model's checked sentences, "lines" the outlets' own sentences
// they shorten. A written card that failed its check (form "picked") shows the lines either way, and says why.
export function summaryPanel(s, sample = false) {
  const sm = !sample || showFacts(s) ? s.facts?.summary : null;
  const heading = `<h3>${I("list")}Summary</h3>`;
  if (!sm?.lines?.length) return (sample || s.facts?.sourced && st.extracting?.id !== s.id)
    ? `<section class="panel t-sky r-sec summary"><header>${heading}</header><p class="note">No checked summary is available for this story.</p></section>`
    : "";
  const open = k => !sample && st.open.has(k);
  if (sm.form !== "written" || S.summaryStyle === "lines") {
    const lines = sm.form === "written" ? sm.sentences.map(x => sm.lines[x.from]) : sm.lines;
    const note = sm.form === "written" || S.summaryStyle === "lines" ? "Sentences from the articles"
      : "The written summary didn't pass its check against the articles, so these are the outlets' own sentences.";
    const rows = lines.map((l, k) => {
      const key = `${s.id}m${k}`, tag = sample ? "div" : "button";
      const attrs = sample ? "" : ` data-act="fact" data-k="${key}" aria-expanded="${open(key)}"`;
      return `<div class="fact${open(key) ? " open" : ""}"><${tag} class="f-row f-line"${attrs}><span class="f-side">${lineBy(l)}</span><span class="quote f-src">${esc(sourceExcerpt(l.t))}</span></${tag}>${open(key) ? lineDetail(s, l) : ""}</div>`;
    });
    return `<section class="panel t-sky r-sec summary"><header>${heading}</header>
      <div class="fact-list t-sky"><p class="why">${note}</p>${rows.join("")}</div></section>`;
  }
  const sentences = sm.sentences.map((x, k) => {
    const l = sm.lines[x.from], key = `${s.id}m${k}`, target = `summary-source-${key}`, shown = open(key);
    const tag = sample ? "span" : "button";
    const attrs = sample ? "" : ` type="button" data-act="fact" data-k="${key}" aria-expanded="${shown}" aria-controls="${target}"`;
    return `<li class="sum-line">
      <p class="sum-text">${esc(x.text)}</p>
      <${tag} class="sum-src"${attrs}>
        <span class="favs" aria-hidden="true">${(l.m || [l.o]).map(o => fav(o, "sm")).join("")}</span><span>${esc(names(l.m || [l.o]))}</span>${sample ? "" : I(shown ? "chevD" : "chevR")}
      </${tag}>
      ${sample ? "" : `<div id="${target}"${shown ? "" : " hidden"}>${shown ? lineDetail(s, l) : ""}</div>`}
    </li>`;
  });
  return `<section class="panel t-sky r-sec summary"><header>${heading}<span class="pmeta">${sm.api ? "Written by API model" : "Written by the local model"}</span></header>
    <ul class="sum-lines">${sentences.join("")}</ul></section>`;
}
export function editsPanel(s) {
  const ed = editsOf(s);
  if (!ed.length) return "";
  // one block per article, most recently changed first; in a block the newest change leads (a headline before a summary of the same time)
  const by = new Map(); ed.forEach(x => { if (!by.has(x.a.id)) by.set(x.a.id, []); by.get(x.a.id).push(x); });
  const newest = (x, y) => y.e.at - x.e.at || (y.e.field === "title") - (x.e.field === "title");
  const blocks = [...by.values()].map(l => l.sort(newest)).sort((x, y) => y[0].e.at - x[0].e.at);
  const field = e => e.field === "title" ? "headline" : "summary";
  const diff = e => `<div class="diff">${wordDiff(e.was, e.now, e.field === "text")}</div>`;
  const block = ([{ a, e }, ...rest]) => {
    const open = st.openEdits.has(a.id);
    return `<div class="edit-row"><div class="by">${fav(a.f, "sm")}<b>${esc(FD[a.f].name)}</b><span>${field(e)} · first seen ${fmt(a.time)} · changed by ${fmt(e.at)}</span>${outLink(a, I("ext"), "ext")}</div>${diff(e)}
      ${rest.length ? `<button class="edit-more" data-act="editmore" data-a="${a.id}" aria-expanded="${open}">${I(open ? "chevD" : "chevR")}${plural(rest.length, "more change")}</button>` : ""}
      ${open && rest.length ? `<div class="edit-older">${rest.map(x => `<div class="edit-old"><span>${field(x.e)} · changed by ${fmt(x.e.at)}</span>${diff(x.e)}</div>`).join("")}</div>` : ""}</div>`;
  };
  const more = blocks.length - 3;
  return `<section class="panel t-pink r-sec"><header><h3>${I("edit")}Edited after publishing</h3><span class="pmeta">${plural(ed.length, "change")} · ${plural(blocks.length, "article")}</span></header>
    ${(st.allEdits ? blocks : blocks.slice(0, 3)).map(block).join("")}
    ${more > 0 ? `<button class="btn sm ghost show-more" data-act="alledits">${st.allEdits ? "Show fewer" : `Show ${plural(more, "more article")}`}</button>` : ""}</section>`;
}
export function singleBody(s) {
  const a = s.arts[0];
  return `<section class="panel t-violet r-sec"><header><h3>${I("user")}Only ${esc(FD[a.f].name)} has this</h3></header>
      <p class="note" style="margin:0 0 14px">${SINGLE_NOTE}</p>
      ${a.text ? articleText(a.cut ? `${a.text} …` : a.text, esc, "r-body-text") : ""}
      ${a.cut ? `<p class="note r-body-status" role="status">Loading article text…</p>` : !a.text ? `<p class="note r-body-status">The feed gave a headline only.</p>` : ""}
      <div class="chips">${qBadge(a.q, a.f)}<span class="tag">${fmt(a.time)}</span>${outLink(a, `${I("ext")}Read at ${esc(short(FD[a.f].name))}`, "btn sm")}</div>
    </section>${coveragePanel(s)}`;
}

// A reader can say a matched group is wrong. The report is kept for the grouping health figures and changes nothing
// else. Developer tools also show the join record behind the group. Open and reported states last for this view only.
export const GROUP_REASONS = [["different_story", "Different story"], ["partly_same", "Only partly the same fact"], ["other", "Something else"]];
const groupFoot = (s, r, k) => {
  if (!r.lines?.length) return "";
  const gk = `${s.id}s${k}`, sid = esc(s.id);
  const report = st.grpDone.has(gk) ? `<span class="grp-done">${I("check")}Reported. Thanks.</span>`
    : st.grpAsk === gk ? `<div class="grp-ask" role="group" aria-label="What is wrong with this group?">${GROUP_REASONS.map(([v, l]) => `<button type="button" class="chip" data-act="grpreason" data-s="${sid}" data-k="${k}" data-reason="${v}">${esc(l)}</button>`).join("")}<button type="button" class="btn sm ghost" data-act="grpwrong" data-s="${sid}" data-k="${k}" aria-expanded="true">Cancel</button></div>`
    : `<button type="button" class="btn sm ghost" data-act="grpwrong" data-s="${sid}" data-k="${k}" aria-expanded="false">${I("x")}This group is wrong</button>`;
  const why = S.developerTools && st.grpWhy === gk;
  const dev = S.developerTools ? `<button type="button" class="btn sm ghost" data-act="grpwhy" data-s="${sid}" data-k="${k}" aria-expanded="${why}">${I("info")}Why is this grouped?</button>` : "";
  return `<div class="grp-foot">${dev}${report}</div>${why ? whyPanel(s, r) : ""}`;
};
// Developer tools: each line of the group beside its article's join score, and the rule the story joins by.
// The score says how alike the wording and topic are; it does not say whether a claim is true.
const whyPanel = (s, r) => {
  const g = st.grouping.get(s.id);
  if (!g || g === "loading") return `<div class="grp-why"><p class="gw-foot">Looking up the joins…</p></div>`;
  if (g.error) return `<div class="grp-why"><p class="gw-foot" role="alert">The joins could not be read. ${esc(g.error)}</p></div>`;
  const by = new Map(g.articles.map(a => [a.article_id, a]));
  const pill = a => {
    if (!a) return `<span class="gw-pill gw-none">not in this story now</span>`;
    if (a.first) return `<span class="gw-pill gw-first">starts the story</span>`;
    if (a.rule?.method === "merge") return `<span class="gw-pill gw-none">Story merge · ${a.rule.score.toFixed(3)}</span>`;
    if (a.rule?.method === "split") return `<span class="gw-pill gw-none">Moved with its feed</span>`;
    if (a.sim == null) return `<span class="gw-pill gw-none">Rule not recorded</span>`;
    const method = a.rule?.method === "pairs" ? "Grouping model" : "Similarity";
    const label = a.rule ? `${method} · minimum ${a.rule.join_score.toFixed(3)}` : "Rule not recorded";
    return `<span class="gw-pill ${a.rule ? "gw-above" : "gw-none"}"><b>${a.sim.toFixed(3)}</b>${label}</span>`;
  };
  const rows = r.lines.map(l => {
    const a = by.get(l.a), rule = a?.rule;
    let detail = "";
    if (rule?.window_h != null) {
      const checks = rule.method === "pairs" ? "Pair scores from nearby articles"
        : rule.sanity ? `Shared name within ${rule.max_gap_h} h · headline name required below ${rule.sure_score}`
        : "Name and time check off";
      detail = `<p class="gw-foot">${esc(checks)} · ${esc(rule.window_h)} h window</p>`;
    }
    return `<li class="gw-line"><div class="gw-head"><span class="gw-outlet">${fav(l.o, "sm")}${esc(FD[l.o]?.name || l.o)}</span>${pill(a)}</div>${detail}<p class="gw-text">${esc(sourceExcerpt(l.t))}</p></li>`;
  }).join("");
  const folder = FM[g.folder] ? FM[g.folder].name : g.folder;
  const refused = g.refused.length ? `${g.refused.length} refused join${g.refused.length > 1 ? "s" : ""} recorded` : "No refused joins recorded";
  return `<div class="grp-why">
    <p class="gw-title">${I("info")}How these lines were grouped</p>
    <dl class="gw-rule"><dt>Folder</dt><dd>${esc(folder)}</dd></dl>
    <ul class="gw-lines" aria-label="Lines in this group">${rows}</ul>
    <p class="gw-foot">${refused}. Scores from different methods use different scales.</p>
  </div>`;
};

export function factsPanel(s) {
  const f = s.facts, rev = st.reveal === s.id, fs = factStats(s);
  let i = 0;
  const anim = () => rev ? ` style="animation-delay:${(i++) * 60}ms"` : "";
  const open = k => st.open.has(k);
  const row = (k, r, inner) => `<div class="fact${open(k) ? " open" : ""}${rev ? " reveal" : ""}"${anim()}><button class="f-row" data-act="fact" data-k="${k}" aria-expanded="${open(k)}">${inner}</button>${open(k) ? factDetail(s, r) : ""}</div>`;
  // A pipeline result shows each outlet's own source text.
  const src = !!f.sourced;
  // a sentence shown above is folded to one line, and shown in full once opened
  const lineText = (k, l, where) => l.again && !open(k) ? `<span class="f-again">${I("chevR")}${where}</span>` : `<span class="quote f-src">${esc(sourceExcerpt(l.t))}</span>`;
  const lineRow = (k, l, { head = "", cls = "", attrs = "", where = "same sentence as above" } = {}) => `<div class="fact${open(k) ? " open" : ""}${cls}"${attrs}><button class="f-row f-line" data-act="fact" data-k="${k}" aria-expanded="${open(k)}"><span class="f-side">${lineBy(l)}${head}</span>${lineText(k, l, where)}</button>${open(k) ? lineDetail(s, l) : ""}</div>`;
  const shared = f.shared.map((r, k) => src
    ? `<div class="match${rev ? " reveal" : ""}"${anim()}>${r.lines.map((l, j) => lineRow(`${s.id}s${k}l${j}`, l)).join("")}${groupFoot(s, r, k)}</div>`
    : row(`${s.id}s${k}`, r, `<span class="f-text">${esc(r.t)}</span>${countPill(r.o)}`)).join("");
  const ownRow = (k, r, head = "") => lineRow(k, r.lines[0], { head, cls: rev ? " reveal" : "", attrs: anim(), where: SHOWN_IN[r.lines[0].again] });
  // individual voices read by outlet, A to Z; one outlet's lines keep their order in its articles
  const at = r => r.lines?.[0] || {};
  const byOutlet = [...f.unique].sort((x, y) => FD[x.o[0]].name.localeCompare(FD[y.o[0]].name)
    || at(x).a - at(y).a || (at(x).f !== "title") - (at(y).f !== "title") || at(x).s - at(y).s);
  const unique = byOutlet.map((r, k) => src
    ? ownRow(`${s.id}u${k}`, r)
    : row(`${s.id}u${k}`, r, `<span class="f-text">${esc(r.t)}</span><span class="f-by">${esc(FD[r.o[0]].name)}</span>`)).join("");
  // a pipeline claim names a speaker only when its sentence shows them speaking; without a name it says it is attributed,
  // or nothing when nobody speaks in it
  const claimHead = r => `<span class="f-who">${r.who ? `${esc(r.who)}<span class="k">${r.kind === "direct" ? "direct quote" : "attributed"}</span>` : r.speaks === false ? "" : "Attributed"}${S.developerTools && r.moved ? `<span class="moved" data-tip="${esc("<b>Re-attributed by the support check</b><span class='m'>The article presents this as a claim. Its attribution is kept here.</span>")}">moved</span>` : ""}</span>`;
  const claims = f.claims.map((r, k) => src
    ? ownRow(`${s.id}c${k}`, r, claimHead(r))
    : row(`${s.id}c${k}`, r, `${claimHead(r)}<span class="f-text${r.kind === "direct" ? " direct" : ""}">${esc(r.t)}</span>${countPill(r.o)}`)).join("");
  const gate = S.developerTools
    ? `<button class="gate-pill" data-act="gate" aria-expanded="${st.gateOpen}" data-tip="${esc("<b>Support check</b><span class='m'>Every quote must exist in the stored text, carry the fact's numbers and keep its attribution. Click for details.</span>")}"><span class="ok">${I("check")}${fs.ok} verified</span>${fs.moved ? `<span class="mv-n">${I("msg")}${fs.moved} re-attributed</span>` : ""}${fs.bad ? `<span class="bad">${I("x")}${fs.bad} dropped</span>` : ""}</button>`
    : `<span class="tag" title="Checked against the stored article text">${I("check")}Checked against the article</span>`;
  const why = d => d.why === "numbers" ? `${d.miss.length > 1 ? "Numbers" : "Number"} not in the quote: ${esc(d.miss.join(", "))}`
    : d.left_out != null ? (/\w/.test(d.left_out) ? `Quote leaves out ${d.left_out.split(/\s+/).length > 1 ? "words" : "a word"}: “${esc(d.left_out)}”` : `Quote leaves out “${esc(d.left_out)}”`)
    : d.joined ? "Quote joins separate passages" : "Quote not found in the article";
  const movedList = f.claims.filter(c => c.moved), droppedList = S.showDropped ? f.dropped : [];
  const part = (label, body) => `<div class="sc-label">${label}</div>${body}`;
  const checked = (o, tag, body) => `<div class="sc-item"><div class="sc-top"><span class="f-by">${fav(o, "sm")}<b>${esc(FD[o].name)}</b></span>${tag}</div>${body}</div>`;
  const opens = (q, text) => `<div class="quote">${text}</div><div class="sc-action">${articleButton(s, q.o, q.a)}</div>`;
  const movedItem = c => checked(c.q.o, `<span class="f-who">${c.who ? esc(c.who) : "Attributed"}<span class="k">was in ${c.moved === "shared" ? "Matched across outlets" : "Individual voices"}</span></span>`,
    part("Article says", opens(c.q, esc(sourceExcerpt(c.sentence)))) +
    (src ? `<details class="sc-more"><summary>Model's wording</summary><div class="sc-plain">${esc(c.t)}</div></details>` : ""));
  // "Quote it gave", not "Article says": a dropped row's quote may not be in the article at all
  const droppedItem = d => checked(d.o, `<span class="sc-why">${why(d)}</span>`,
    part("Model wrote", `<div class="sc-plain sc-wrote">${esc(d.t)}</div>`) + part("Quote it gave", opens(d.q, `“${esc(d.q.t)}”`)) +
    (d.closest ? part("Closest in the article", `<div class="sc-plain">${esc(d.closest)}</div>`) : ""));
  const checkGroups = [
    { k: "moved", tone: "sky", icon: "msg", title: "Re-attributed", list: movedList, item: movedItem },
    { k: "dropped", tone: "rose", icon: "x", title: "Dropped", list: droppedList, item: droppedItem },
  ].filter(g => g.list.length);
  const checkCur = checkGroups.find(g => g.k === st.checkTab[s.id]) || checkGroups[0];
  const checks = S.developerTools && st.gateOpen ? `<section class="panel t-green r-sec checks"><header><h3>${I("shield")}Support Check</h3></header>
    ${checkCur ? tabBar(s, "checktab", checkGroups, checkCur) + `<div class="fact-list t-${checkCur.tone}" data-group="${checkCur.k}">${checkCur.list.map(checkCur.item).join("")}</div>` : ""}
    ${!movedList.length && !f.dropped.length ? `<p class="note">Every fact passed all three checks.</p>` : ""}</section>` : "";
  const empty = !f.shared.length && !f.unique.length && !f.claims.length;
  // one group at a time, behind tabs; each story keeps its own pick and starts on its first group with lines.
  // Matched stays when it has none, and says so
  const groups = [
    { k: "shared", tone: "green", icon: "users", title: "Matched across outlets", list: f.shared, html: shared, note: MATCH_NOTE },
    { k: "unique", tone: "violet", icon: "user", title: "Individual voices", list: f.unique, html: unique, note: VOICE_NOTE },
    { k: "claims", tone: "sky", icon: "msg", title: "Attributed claims", list: f.claims, html: claims, note: "" },
  ].filter(g => g.list.length || (!empty && g.k === "shared"));
  const cur = groups.find(g => g.k === st.factTab[s.id]) || groups.find(g => g.list.length);
  const body = cur && !cur.list.length ? `<p class="why">No matching lines found in this story.</p>`
    : cur && `${cur.note ? `<p class="why">${cur.note}</p>` : ""}${cur.html}`;
  const tabs = cur ? tabBar(s, "facttab", groups, cur) : "";
  const shown = cur ? `<div class="fact-list t-${cur.tone}" data-group="${cur.k}">${body}</div>` : "";
  return `<section class="panel t-green r-sec"><header><h3>${I("shield")}Facts</h3>${gate}</header>
    ${empty ? `<p class="note" style="margin:0">Nothing to extract: these feeds only carry headlines and a line of text. A full-text method for these feeds would help (Feeds → feed settings).</p>` : ""}
    ${tabs}${shown}</section>${checks}`;
}
const tabBar = (s, act, groups, cur) => `<div class="seg fact-tabs" role="group">${groups.map(g => `<button type="button" class="t-${g.tone}" data-act="${act}" data-id="${s.id}" data-val="${g.k}" aria-pressed="${g === cur}">${I(g.icon)}${g.title}<span class="n">${g.list.length}</span></button>`).join("")}</div>`;
const lineBy = l => `<span class="f-by">${fav(l.o, "sm")}<b>${esc(FD[l.o].name)}</b>${l.f === "title" ? `<span class="tag">headline</span>` : ""}</span>`;
const articleButton = (s, outlet, article) => `<button type="button" class="btn sm quote-open" data-act="article" data-s="${s.id}" data-o="${outlet}"${article == null ? "" : ` data-a="${article}"`}>Show in article ${I("chevR")}</button>`;
/* the paragraph around a source line, with the lead-in or list it belongs to, so a cut-out sentence can be read in place */
function context(a, l) {
  const text = l.f === "title" ? a.h : a.text ?? "", at = text.indexOf(l.t);
  if (at < 0) return "";
  const rows = text.split("\n"), rowOf = i => text.slice(0, i).split("\n").length - 1;
  const item = i => /^\s*[-•*] /.test(rows[i] || ""), prev = i => { let j = i - 1; while (j >= 0 && !rows[j].trim()) j--; return j; };
  let from = rowOf(at), to = rowOf(at + l.t.length);
  while (item(from) && prev(from) >= 0) from = prev(from);
  if (prev(from) >= 0 && /:\s*$/.test(rows[prev(from)])) from = prev(from);
  if (item(to) || /(:|\s[-–—])\s*$/.test(rows[to])) while (item(to + 1)) to++;
  const start = rows.slice(0, from).reduce((n, x) => n + x.length + 1, 0), block = rows.slice(from, to + 1).join("\n"), i = at - start;
  const [before, hit, after] = excerptParts(block.slice(0, i), l.t, block.slice(i + l.t.length));
  return esc(before) + `<mark>${esc(hit)}</mark>` + esc(after);
}
export function lineDetail(s, l) {
  const a = s.arts.find(x => x.id === l.a), near = a ? context(a, l) : "";
  return `<div class="f-detail"><div class="para">${near || `<mark>${esc(sourceExcerpt(l.t))}</mark>`}</div>
    <div class="q-meta"><span class="src">${fav(l.o, "sm")}${esc(FD[l.o].name)}</span><span class="ok">${I("check")}found verbatim</span>
      <span class="q-actions">${articleButton(s, l.o, l.a)}${a ? outLink(a, `Original ${I("ext")}`, "btn sm ghost") : ""}</span></div></div>`;
}
export function factDetail(s, r) {
  if (r.lines?.length === 1) return lineDetail(s, r.lines[0]);
  const q = r.q, ok = !!r.ok, others = r.o.filter(o => o !== q.o), a = s.arts.find(x => x.f === q.o && (q.a == null || x.id === q.a));
  return `<div class="f-detail"><blockquote class="quote">“${esc(q.t)}”</blockquote>
    <div class="q-meta"><span class="src">${fav(q.o, "sm")}${esc(FD[q.o].name)}</span>
      <span class="${ok ? "ok" : "bad"}">${I(ok ? "check" : "x")}${ok ? "found verbatim" : "not found"}</span>
      <span class="q-actions">${articleButton(s, q.o, q.a)}${a ? outLink(a, `Original ${I("ext")}`, "btn sm ghost") : ""}</span></div>
    ${others.length ? `<div class="q-also">Also reported by ${esc(names(others))}</div>` : ""}</div>`;
}

export function coveragePanel(s) {
  const tabs = [["sources", "Feeds"], ["timeline", "Timeline"], ["missing", "Not covered"]];
  const all = feedsOf(s);
  let body;
  if (st.covTab === "timeline") body = timeline(s) + `<div class="legend"><span><i></i>first article from a feed</span><span><i class="ring"></i>follow-up from the same feed</span></div>`;
  else if (st.covTab === "missing") body = notCovered(s);
  else {
    const types = typesOf(s);
    const rows = types.map(t => { const list = all.filter(f => f.type === t); return { t, list, on: list.filter(f => s.feeds.has(f.id)).length }; }).sort((a, b) => b.on - a.on || b.list.length - a.list.length);
    body = `<p class="cov-total"><b>${all.filter(f => s.feeds.has(f.id)).length}</b> of ${plural(all.length, "feed")}</p>
      <div class="cov-rows">${rows.map(r => `<div class="cov-row"><span class="k">${esc(r.t)}</span>${squares(s, r.list, `${r.t}: covered by ${r.on} of ${r.list.length} feeds`)}<span class="n">${r.on}/${r.list.length}</span></div>`).join("")}</div>
      <div class="legend"><span><i></i>covered</span><span><i class="off"></i>not covered</span><span><i class="nd"></i>no data</span></div>`;
  }
  return `<section class="panel t-teal r-sec"><header><h3>${I("grid")}Coverage</h3><div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-act="covtab" data-val="${k}" aria-selected="${st.covTab === k}">${l}</button>`).join("")}</div></header>${body}
    ${coverageEligible(s) ? `<button class="btn sm ghost show-more" data-act="gocoverage" data-id="${s.id}">Show on the Coverage page ${I("chevR")}</button>` : ""}</section>`;
}
export function timeline(s) {
  const W = 760, L = 108, R = 16, laneH = 24, top = 12, types = typesOf(s);
  const H = top + types.length * laneH + 26, now = nowMin();
  const t0 = Math.floor((s.first - 20) / 60) * 60, t1 = Math.max(now, s.last) + 12;
  const x = t => L + (t - t0) / (t1 - t0) * (W - L - R);
  // at most 11 ticks, so a story spanning days stays readable; every step lands on midnight
  const step = [60, 120, 180, 360, 720].find(v => (t1 - t0) / v <= 11) || 1440;
  let g = "";
  types.forEach((t, i) => { const y = top + i * laneH + laneH / 2; g += `<line class="g" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text class="lane" x="0" y="${y + 3}">${esc(t)}</text>`; });
  for (let m = Math.ceil(t0 / step) * step; m <= t1; m += step) g += `<line class="g" x1="${x(m)}" x2="${x(m)}" y1="${top}" y2="${H - 22}" stroke-dasharray="2 4"/><text class="xl" x="${x(m)}" y="${H - 6}" text-anchor="middle">${fmtTick(m)}</text>`;
  g += `<line class="now" x1="${x(now)}" x2="${x(now)}" y1="${top - 6}" y2="${H - 22}"/><text class="nowl" x="${x(now) - 5}" y="${top + 1}" text-anchor="end">now</text>`;
  const seen = new Set(), placed = [];
  s.arts.forEach(a => {
    const lane = types.indexOf(FD[a.f].type), cx = x(a.time);
    let cy = top + lane * laneH + laneH / 2;
    const near = placed.filter(p => p.lane === lane && Math.abs(p.cx - cx) < 10).length;
    if (near) cy += near % 2 ? -6 : 6;
    placed.push({ lane, cx });
    const follow = seen.has(a.f); seen.add(a.f);
    g += `<g class="dp" data-tip="${artTip(a)}"><circle class="hit" cx="${cx.toFixed(1)}" cy="${cy}" r="10"/><circle class="pt${follow ? " op" : ""}" cx="${cx.toFixed(1)}" cy="${cy}" r="5"/></g>`;
  });
  return `<svg class="tl" viewBox="0 0 ${W} ${H}" role="img" aria-label="When each feed published">${g}</svg>`;
}
export function notCovered(s) {
  const miss = orderedFeedsOf(s).filter(f => !s.feeds.has(f.id));
  const quiet = miss.filter(f => !noData(f)), nd = miss.filter(noData);
  if (!miss.length) return `<div class="empty">Every feed in ${esc(folderNames(s))} covered this.</div>`;
  const by = {}; quiet.forEach(f => { (by[f.type] = by[f.type] || []).push(f); });
  return Object.entries(by).map(([t, list]) => `<div class="nc-row"><span class="tag">${esc(t)}</span><div class="chips">${list.map(f => `<span class="chip">${fav(f.id, "sm")}${esc(f.name)}</span>`).join("")}</div></div>`).join("")
    + (nd.length ? `<div class="nc-row"><span class="tag">Unknown</span><div class="chips">${nd.map(f => `<span class="chip nodata" data-tip="${esc(`<b>${esc(f.name)}</b><span class='m'>${esc(f.note)}. Counted as unknown, not as silence.</span>`)}">${fav(f.id, "sm")}${esc(f.name)}</span>`).join("")}</div></div>` : "");
}
export function headlinesPanel(s) {
  const arts = [...s.arts].sort((a, b) => a.time - b.time), shown = st.allHeads ? arts : arts.slice(0, 6);
  let mark = h => esc(h);
  if (st.distinct) {
    const cnt = {}; arts.forEach(a => words(a.h).forEach(w => { cnt[w] = (cnt[w] || 0) + 1; }));
    mark = h => h.split(/(\s+)/).map(p => { const w = p.toLowerCase().replace(/^[^a-z0-9]+|[^a-z0-9]+$/g, "").replace(/['’]s$/, ""); return w.length > 2 && !STOP.has(w) && cnt[w] === 1 ? `<mark>${esc(p)}</mark>` : esc(p); }).join("");
  }
  return `<section class="panel t-orange r-sec"><header><h3>${I("type")}Headlines</h3><span class="pmeta">${plural(arts.length, "article")}</span>${new Set(s.arts.map(a => a.f)).size >= 2 ? `<button class="chip plain" data-act="compare" data-s="${s.id}">${I("columns")}Side by side</button>` : ""}<button class="chip plain${st.distinct ? " on" : ""}" data-act="distinct" data-tip="${esc("<b>Highlight words used in only one headline</b><span class='m'>A plain word count, no LLM</span>")}">Highlight unique words</button></header>
    <div class="heads">${shown.map(a => { const cp = copyOf(s)[a.f]; return `<div class="head-row">${fav(a.f)}<span class="h">${mark(a.h)}</span><span class="by">${esc(FD[a.f].name)} · ${fmt(a.time)}${cp ? ` · <span class="cptag">${I("copy")}copy of ${esc(short(FD[cp].name))}</span>` : ""}${a.edits ? ` · <span class="edtag">${I("edit")}edited</span>` : ""}</span><span class="ra"><button class="ext" data-act="article" data-s="${s.id}" data-o="${a.f}" aria-label="Reading mode" data-tip="${esc("<b>Reading mode</b>")}">${I("book")}</button>${outLink(a, I("ext"), "ext")}</span></div>`; }).join("")}</div>
    ${arts.length > 6 ? `<button class="btn sm ghost show-more" data-act="allheads">${st.allHeads ? "Show fewer" : `Show all ${arts.length}`}</button>` : ""}</section>`;
}
