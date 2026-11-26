// Digest: story list, wire and reader. Split from demo/app.js in phase 3.
import { extract } from "../extract.js";
import { artTip, bmBtn, changeOf, countPill, fav, ftag, kpi, markExact, names, noData, outLink, qBadge, sThumb, secHead, seg, short, squares, srcLine, thumb, wordDiff } from "./common.js";
import { D, FD, FM, S, SM, STOP, copyOf, cutoffOf, editsOf, factStats, feedsOf, folderNames, inScope, indep, isStory, isoMin, live, llmOn, loadText, mutedBy, nowMin, orderedFeedsOf, rankCmp, rankOf, scopeFolders, scopeOf, secPerArticle, showFacts, st, stories, toneOf, typesOf, words } from "../state.js";
import { tip } from "../ui.js";
import { $, I, durStr, esc, fmt, fmtTick, pad2, pct, plural, span } from "../util.js";

/* ── digest ── */
export const MATCH_NOTE = "Judged to be about the same fact. The accounts can differ.";
export const VOICE_NOTE = "Each line is from one outlet. Others may report the same thing.";
// how a one-outlet row names where its sentence is already shown; the two lower groups can sit side by side
const SHOWN_IN = { matched: "same sentence as in Matched, above", voices: "same sentence as in Individual voices" };
const SINGLE_NOTE = "Other outlets may cover this in a story not grouped with it.";
export const viewDigest = () => `<div class="d-col"><div id="dTools">${toolsHTML()}</div><div class="d-list" id="dList">${listHTML()}</div></div><div class="d-read" id="dRead">${readerHTML()}</div>`;
export function visibleStories() {
  let list = live().filter(s => isStory(s) && inScope(s)).sort(rankCmp);
  if (st.filter === "new") list = list.filter(changeOf);
  if (st.filter === "unread") list = list.filter(s => !st.read.has(s.id));
  return list;
}
const onShow = s => st.showMuted || !mutedBy(s);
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
  return `<div class="list-tools">${seg("tab", st.tab, [["stories", "Stories"], ["wire", `Wire ${n(st.wire.filter(w => inScope(SM[w.a.story])).length)}`]], "round")}${st.tab === "stories" ? seg("filter", st.filter, [["all", `All ${n(base.length)}`], ["new", `New ${n(base.filter(changeOf).length)}`], ["unread", `Unread ${n(base.filter(s => !st.read.has(s.id)).length)}`]]) : ""}</div>`;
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
      ${list.filter(onShow).map(cardHTML).join("") || (st.filter !== "all" ? `<div class="empty">No ${st.filter} stories in ${esc(fo.name)}.<br><button class="btn sm" style="margin-top:12px" data-act="filter" data-val="all">Show all</button></div>` : `<div class="empty">No stories with ${S.minSources} or more sources yet.</div>`)}
      ${mutedRow(list)}
      ${singles ? `<button class="more-card t-${tone}" data-act="gosingles" data-scope="${k === "feed" ? st.scope : "folder:" + fo.id}"><b>${singles}</b><span>single-source ${singles === 1 ? "story" : "stories"} in ${esc(fo.name)}</span>${I("chevR")}</button>` : ""}
    </div>`;
  }).join("");
}
export function mutedRow(list) {
  const m = list.filter(mutedBy);
  if (!m.length) return "";
  return `<button class="muted-row" data-act="showmuted">${I("mute")}<span>${plural(m.length, "muted story", "muted stories")} · ${esc([...new Set(m.map(mutedBy))].join(", "))}</span><span class="tag">${st.showMuted ? "hide" : "show"}</span></button>`;
}
export function cardHTML(s) {
  const c = changeOf(s), f = showFacts(s) ? s.facts : null, total = feedsOf(s).length;
  return `<button class="s-card t-${toneOf(s.folder)}${st.sel === s.id ? " active" : ""}${st.read.has(s.id) ? " read" : ""}" data-act="story" data-id="${s.id}" data-sid="${s.id}">
    <div class="s-top"><span class="rank">${pad2(rankOf(s))}</span><span>${esc(s.topic || FM[s.folder].name)}</span>${f ? "<span>· Facts</span>" : ""}${c ? `<span class="chg ${c.cls}">${esc(c.label)}</span>` : ""}</div>
    <h3>${esc(s.title)}</h3>${sThumb(s)}
    <div class="s-foot"><span class="meter"><i style="width:${pct(s.feeds.size, total)}%"></i></span><span>${srcLine(s, total, true)}</span>${s.arts.some(a => a.edits) ? `<span class="edtag">${I("edit")}edited</span>` : ""}<span>since ${fmt(s.first)}</span>${f && f.numbers.length ? `<span class="diff" data-tip="${esc("<b>Figures differ between outlets</b>")}">≠ ${f.numbers.length}</span>` : ""}</div>
  </button>`;
}
export function wireHTML() {
  const items = st.wire.filter(w => inScope(SM[w.a.story]));
  return `<div class="wire-live"><span class="dot"></span>${st.run.active ? "Ingesting · a run is in progress" : `Caught up · ${D.nextRun ? `next fetch ${fmt(isoMin(D.nextRun))}` : "next fetch on the next run"}`}</div>` + (items.map(w => {
    const a = w.a, s = SM[a.story], f = FD[a.f];
    if (w.edit) return `<div class="wire-item edit t-pink${w.fresh ? " fresh" : ""}"><div class="w-top">${fav(a.f, "sm")}<span class="o">${esc(f.name)}</span><span>${fmt(w.edit.at)}</span><span style="margin-left:auto">${bmBtn(a)}</span></div><h4 class="diff">${wordDiff(w.edit.was, w.edit.now, w.edit.field === "text")}</h4><div class="w-route">${I("edit")}<span>${w.edit.field === "title" ? "Headline" : "Summary"} changed</span></div></div>`;
    const route = indep(s) <= 1 && s.feeds.size <= 1
      ? `${qBadge(a.q, a.f)}${I("plus")}<span>New story</span>`
      : `${qBadge(a.q, a.f)}${I("chevR")}<button data-act="story" data-id="${s.id}">${esc(s.title)}</button>`;
    return `<div class="wire-item t-${toneOf(s.folder)}${w.fresh ? " fresh" : ""}"><div class="w-top">${fav(a.f, "sm")}<span class="o">${esc(f.name)}</span><span>${fmt(a.time)}</span><span style="margin-left:auto">${bmBtn(a)}</span></div><h4>${esc(a.h)}</h4>${thumb(a.img)}<div class="w-route">${route}</div></div>`;
  }).join("") || `<div class="empty">Nothing new here yet.</div>`);
}

/* reader */
export function readerHTML() {
  const s = SM[st.sel];
  if (!s) return `<div class="empty">Pick a story.</div>`;
  // a one-source story shows its article, and quoted sentences open in their paragraph: both need the whole text
  if ((indep(s) < 2 || showFacts(s)) && s.arts.some(a => a.cut)) loadText(s.arts).then(ok => {
    const rd = $("#dRead");
    if (ok && rd && st.view === "digest" && st.sel === s.id) { const y = rd.scrollTop; rd.innerHTML = readerHTML(); rd.scrollTop = y; }
  });
  const tone = toneOf(s.folder), n = s.feeds.size, ind = indep(s), total = feedsOf(s).length, first = s.arts[0];
  const eyebrow = `<div class="r-eyebrow">${ftag(s.folder)}${s.topic ? `<span>${esc(s.topic)}</span>` : ""}<span>${isStory(s) ? `Story #${rankOf(s)}` : ind >= 2 ? `Under ${S.minSources} sources` : "Single source"}</span></div>`;
  const head = `<button class="btn ghost r-back" data-act="back">${I("back")}Stories</button>${eyebrow}
    <div class="r-head"><div><h2 class="r-title">${esc(s.title)}</h2>
      <div class="r-meta"><span>${srcLine(s, total)}</span><span>First at <b>${fmt(s.first)}</b> by ${esc(short(FD[first.f].name))}</span><span><b>${s.arts.length}</b> article${s.arts.length > 1 ? "s" : ""}</span></div>
      <div class="r-actions">${outLink(s.lead, `${I("ext")}Original`, "btn sm")}<button class="btn sm ghost" data-act="unread" data-id="${s.id}" aria-label="Mark unread">${I("eye")}<span class="lbl">Mark unread</span></button></div></div>
      ${sThumb(s)}</div>`;
  if (ind < 2) return `<article class="reader t-${tone}">${head}${editsPanel(s)}${singleBody(s)}</article>`;

  const f = showFacts(s) ? s.facts : null;
  const glance = `<div class="glance">
    ${kpi("teal", "users", "Sources", `${n}<small>/${total}</small>`, n > 1 ? `${ind} independent` : "")}
    ${kpi("indigo", "clock", "Pickup", span(s.last - s.first), [s.first, s.last].map(t => fmt(t).replaceAll(" ", "\u00a0")).join(" → "))}
    ${f ? kpi("green", "users", "Matched", f.shared.length, "across outlets") + (f.numbers.length || !f.sourced ? kpi("amber", "neq", "Figures differ", f.numbers.length, f.numbers.length ? "see Facts" : "none found") : "") + kpi("violet", "user", "Individual voices", f.unique.length)
        : kpi("slate", "type", "Headlines", s.arts.length) + kpi("green", "layers", "Full text", pct(s.arts.filter(a => a.q === "F").length, s.arts.length) + "%")}
  </div>`;
  let factsPart;
  if (f) factsPart = factsPanel(s);
  else if (st.extracting?.id === s.id) factsPart = `<div class="callout t-orange r-sec">${I("zap")}<div><h4>Extracting facts…</h4></div></div>`;
  else if (!llmOn()) factsPart = `<div class="callout t-slate r-sec">${I("info")}<div><h4>Tally only</h4><p>The model is off.</p></div><button class="btn act" data-act="view" data-v="settings" data-tab="model">${I("settings")}Model settings</button></div>`;
  else {
    const why = [ind < cutoffOf(s.folder) ? `Below the ${esc(FM[s.folder].name)} cutoff of ${cutoffOf(s.folder)} sources.` : "", secPerArticle() ? `Extracting takes about ${durStr(Math.min(n, 6) * secPerArticle())}.` : ""].filter(Boolean).join(" ");
    factsPart = `<div class="callout t-orange r-sec">${I("zap")}<div><h4>Tally only</h4>${why ? `<p>${why}</p>` : ""}</div><button class="btn tone act" data-act="extract" data-id="${s.id}">${I("zap")}Extract facts</button></div>`;
  }

  return `<article class="reader t-${tone}">${head}${glance}${headlinesPanel(s)}${editsPanel(s)}${factsPart}${coveragePanel(s)}
    ${f?.model ? `<div class="run-foot"><span>${esc(f.model)}</span></div>` : ""}</article>`;
}
export function editsPanel(s) {
  const ed = editsOf(s);
  if (!ed.length) return "";
  // one block per article, most recently changed first; in a block the newest change leads (a headline before a summary of the same time)
  const by = new Map(); ed.forEach(x => { if (!by.has(x.a.id)) by.set(x.a.id, []); by.get(x.a.id).push(x); });
  const newest = (x, y) => y.e.at - x.e.at || (y.e.field === "title") - (x.e.field === "title");
  const blocks = [...by.values()].map(l => l.sort(newest)).sort((x, y) => y[0].e.at - x[0].e.at);
  const field = e => e.field === "title" ? "headline" : "summary";
  const diff = e => `<div class="diff${e.field === "text" ? " small" : ""}">${wordDiff(e.was, e.now, e.field === "text")}</div>`;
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
  return `<section class="panel t-violet r-sec"><header><h3>${I("user")}One source here: ${esc(FD[a.f].name)}</h3></header>
      <p class="note" style="margin:0 0 14px">${SINGLE_NOTE}</p>
      ${a.text ? `<p class="serif" style="font-size:17px;line-height:1.6;margin:0 0 14px">${esc(a.text)}${a.cut ? " …" : ""}</p>${a.cut ? `<p class="note" style="margin:0 0 14px">Loading the rest of the text…</p>` : ""}` : `<p class="note" style="margin:0 0 14px">The feed gave a headline only.</p>`}
      <div class="chips">${qBadge(a.q, a.f)}<span class="tag">${fmt(a.time)}</span>${outLink(a, `${I("ext")}Read at ${esc(short(FD[a.f].name))}`, "btn sm")}</div>
    </section>${coveragePanel(s)}`;
}

export function factsPanel(s) {
  const f = s.facts, rev = st.reveal === s.id, fs = factStats(s);
  let i = 0;
  const anim = () => rev ? ` style="animation-delay:${(i++) * 60}ms"` : "";
  const open = k => st.open.has(k);
  const row = (k, r, inner) => `<div class="fact${open(k) ? " open" : ""}${rev ? " reveal" : ""}"${anim()}><button class="f-row" data-act="fact" data-k="${k}" aria-expanded="${open(k)}">${inner}</button>${open(k) ? factDetail(s, r) : ""}</div>`;
  const group = (tone, icon, title, list, html, { tag = "", note = "", wide = false } = {}) => list.length ? `<div class="fgroup t-${tone}${wide ? " wide" : ""}"><h4>${I(icon)}${title}${tag ? `<span class="gtag">${tag}</span>` : ""}<span class="count">${list.length}</span></h4>${note ? `<p class="why">${note}</p>` : ""}${html}</div>` : "";
  // A pipeline result shows each outlet's own source text. The demo fixture has no per-outlet quotes, so it
  // keeps one sentence per row and says that it is demo data.
  const src = !!f.sourced, demoTag = src ? "" : "demo data";
  // a sentence shown above is folded to one line, and shown in full once opened
  const lineText = (k, l, value, where) => l.again && !open(k) ? `<span class="f-again">${I("chevR")}${where}</span>` : `<span class="quote f-src">${markExact(l.t, value)}</span>`;
  const lineRow = (k, l, value, { head = "", cls = "", attrs = "", where = "same sentence as above" } = {}) => `<div class="fact${open(k) ? " open" : ""}${cls}"${attrs}><button class="f-row f-line" data-act="fact" data-k="${k}" aria-expanded="${open(k)}">${head}${lineBy(l)}${lineText(k, l, value, where)}</button>${open(k) ? lineDetail(s, l) : ""}</div>`;
  const shared = f.shared.map((r, k) => src
    ? `<div class="match${rev ? " reveal" : ""}"${anim()}>${r.lines.map((l, j) => lineRow(`${s.id}s${k}l${j}`, l)).join("")}</div>`
    : row(`${s.id}s${k}`, r, `<span class="f-text">${esc(r.t)}</span>${countPill(r.o)}`)).join("");
  const ownRow = (k, r, head = "") => lineRow(k, r.lines[0], undefined, { head, cls: rev ? " reveal" : "", attrs: anim(), where: SHOWN_IN[r.lines[0].again] });
  const unique = f.unique.map((r, k) => src
    ? ownRow(`${s.id}u${k}`, r)
    : row(`${s.id}u${k}`, r, `<span class="f-text">${esc(r.t)}</span><span class="f-by">${esc(FD[r.o[0]].name)}</span>`)).join("");
  // a pipeline claim names a speaker only when its sentence shows them speaking; otherwise it just says it is attributed
  const claimHead = r => `<span class="f-who">${r.who ? `${esc(r.who)}<span class="k">${r.kind === "direct" ? "direct quote" : "attributed"}</span>` : "Attributed"}${r.moved ? `<span class="moved" data-tip="${esc("<b>Re-attributed by the support check</b><span class='m'>The model stated this as fact, but the source attributes it. Moved here so attribution is kept.</span>")}">moved</span>` : ""}</span>`;
  const claims = f.claims.map((r, k) => src
    ? ownRow(`${s.id}c${k}`, r, claimHead(r))
    : row(`${s.id}c${k}`, r, `${claimHead(r)}<span class="f-text${r.kind === "direct" ? " direct" : ""}">${esc(r.t)}</span>${countPill(r.o)}`)).join("");
  const figs = f.numbers.map((nm, k) => {
    if (src) return `<div class="fig${rev ? " reveal" : ""}"${anim()}>${nm.vals.map((v, j) => `<div class="fig-group">${v.lines.map((l, m) => lineRow(`${s.id}n${k}v${j}l${m}`, l, l.v)).join("")}</div>`).join("")}</div>`;
    const vals = nm.vals.map(v => ({ ...v, t: Math.min(...v.o.map(o => s.arts.find(a => a.f === o)?.time ?? 1e9)) })).sort((a, b) => a.t - b.t);
    const key = `${s.id}n${k}v`, openV = vals.findIndex((v, j) => open(key + j));
    return `<div class="fig${rev ? " reveal" : ""}"${anim()}><div class="fig-label">${esc(nm.label)}</div><div class="fig-vals">${vals.map((v, j) => `<button class="fig-val" data-act="fact" data-k="${key}${j}" aria-expanded="${open(key + j)}"><b>${esc(v.v)}</b><span>${esc(v.o.map(o => short(FD[o].name)).join(", "))}</span><em>first ${fmt(v.t)}</em></button>`).join("")}</div>${openV >= 0 ? `<div style="margin-top:8px">${factDetail(s, vals[openV])}</div>` : ""}</div>`;
  }).join("");
  const gate = `<button class="gate-pill" data-act="gate" aria-expanded="${st.gateOpen}" data-tip="${esc("<b>Support check</b><span class='m'>Every quote must exist in the stored text, carry the fact's numbers and keep its attribution. Click for details.</span>")}"><span class="ok">${I("check")}${fs.ok} verified</span>${fs.moved ? `<span class="mv-n">${I("msg")}${fs.moved} re-attributed</span>` : ""}${fs.bad ? `<span class="bad">${I("x")}${fs.bad} dropped</span>` : ""}</button>`;
  const why = d => d.why === "numbers" ? `<span class="bad">${I("x")}numbers don't match: fact says ${esc(d.miss.join(", "))}, quote says ${esc(d.have.join(", ") || "none")}</span>` : `<span class="bad">${I("x")}${d.joined ? "not one passage: the quote joins separate parts of the article" : "no exact copy of this quote in the article"}</span>${d.closest ? `<span>closest: “${esc(d.closest)}” · sim ${d.sim.toFixed(2)}</span>` : ""}`;
  const movedList = f.claims.filter(c => c.moved);
  const checks = st.gateOpen ? `<div class="checks">
      <div class="check-legend"><span class="ok">${I("check")}quote found</span><span class="ok">${I("check")}numbers match</span><span class="ok">${I("check")}attribution kept</span><span class="tag">rules, no model</span></div>
      ${movedList.map(c => `<div class="dropped t-sky"><div class="f-row" style="cursor:default"><span class="f-text">${esc(c.t)}</span><span class="f-by">${src ? "model's wording · " : ""}was in “${c.moved === "shared" ? "Matched across outlets" : "Individual voices"}”</span></div><div class="f-detail"><blockquote class="quote">${esc(c.sentence)}</blockquote><div class="q-meta"><span class="mv-n">${I("msg")}moved to Attributed claims${c.who ? `: ${esc(c.who)}` : ""}</span><button data-act="article" data-s="${s.id}" data-o="${c.q.o}">Show in article</button></div></div></div>`).join("")}
      ${S.showDropped ? f.dropped.map(d => `<div class="dropped t-rose"><div class="f-row" style="cursor:default"><span class="f-text">${esc(d.t)}</span><span class="f-by">model output for ${esc(FD[d.o].name)}</span></div>
      <div class="f-detail"><blockquote class="quote">“${esc(d.q.t)}”</blockquote><div class="q-meta">${why(d)}<button data-act="article" data-s="${s.id}" data-o="${d.o}">Show in article</button></div></div></div>`).join("") : ""}
      ${!movedList.length && !f.dropped.length ? `<p class="note">Every fact passed all three checks.</p>` : ""}</div>` : "";
  const dropped = checks;
  const empty = !f.shared.length && !f.unique.length && !f.claims.length && !f.numbers.length;
  return `<section class="panel t-green r-sec"><header><h3>${I("shield")}Facts</h3>${gate}</header>
    ${empty ? `<p class="note" style="margin:0">Nothing to extract: these feeds only carry headlines and a line of text. A full-text method for these feeds would help (Sources → feed settings).</p>` : ""}
    <div class="facts-grid">
      ${group("green", "users", "Matched across outlets", f.shared, shared, { tag: demoTag, note: MATCH_NOTE, wide: src })}
      ${group("amber", "neq", "Figures that differ", f.numbers, figs, { tag: demoTag, wide: src })}
      ${group("violet", "user", "Individual voices", f.unique, unique, { tag: demoTag, note: VOICE_NOTE })}
      ${group("sky", "msg", "Attributed claims", f.claims, claims, { tag: demoTag })}
    </div>${dropped}</section>`;
}
const lineBy = l => `<span class="f-by">${fav(l.o, "sm")}<b>${esc(FD[l.o].name)}</b>${l.f === "title" ? `<span class="tag">headline</span>` : ""}</span>`;
/* the paragraph around a source line, with the lead-in or list it belongs to, so a cut-out sentence can be read in place */
function context(a, l) {
  const text = l.f === "title" ? a.h : a.text, at = text.indexOf(l.t);
  if (at < 0) return "";
  const rows = text.split("\n"), rowOf = i => text.slice(0, i).split("\n").length - 1;
  const item = i => /^\s*[-•*] /.test(rows[i] || ""), prev = i => { let j = i - 1; while (j >= 0 && !rows[j].trim()) j--; return j; };
  let from = rowOf(at), to = rowOf(at + l.t.length);
  while (item(from) && prev(from) >= 0) from = prev(from);
  if (prev(from) >= 0 && /:\s*$/.test(rows[prev(from)])) from = prev(from);
  if (item(to) || /(:|\s[-–—])\s*$/.test(rows[to])) while (item(to + 1)) to++;
  const start = rows.slice(0, from).reduce((n, x) => n + x.length + 1, 0), block = rows.slice(from, to + 1).join("\n"), i = at - start;
  return esc(block.slice(0, i)) + `<mark>${esc(l.t)}</mark>` + esc(block.slice(i + l.t.length));
}
export function lineDetail(s, l) {
  const a = s.arts.find(x => x.id === l.a), near = a ? context(a, l) : "";
  return `<div class="f-detail">${near ? `<div class="para">${near}</div>` : ""}
    <div class="q-meta"><span class="src">${fav(l.o, "sm")}${esc(FD[l.o].name)}</span><span class="ok">${I("check")}found verbatim</span>
      <button data-act="article" data-s="${s.id}" data-o="${l.o}">Show in article</button>${a ? outLink(a, `Original ${I("ext")}`) : ""}</div></div>`;
}
export function factDetail(s, r) {
  if (r.lines?.length === 1) return lineDetail(s, r.lines[0]);
  const q = r.q, ok = !!r.ok, others = r.o.filter(o => o !== q.o), a = s.arts.find(x => x.f === q.o);
  return `<div class="f-detail"><blockquote class="quote">“${esc(q.t)}”</blockquote>
    <div class="q-meta"><span class="src">${fav(q.o, "sm")}${esc(FD[q.o].name)}</span>
      <span class="${ok ? "ok" : "bad"}">${I(ok ? "check" : "x")}${ok ? "found verbatim" : "not found"}</span>
      <button data-act="article" data-s="${s.id}" data-o="${q.o}">Show in article</button>${a ? outLink(a, `Original ${I("ext")}`) : ""}</div>
    ${others.length ? `<div class="q-also">Also reported by ${esc(names(others))}</div>` : ""}</div>`;
}

export function coveragePanel(s) {
  const tabs = [["sources", "Sources"], ["timeline", "Timeline"], ["missing", "Not covered"]];
  const all = feedsOf(s);
  let body;
  if (st.covTab === "timeline") body = timeline(s) + `<div class="legend"><span><i></i>first article from a source</span><span><i class="ring"></i>follow-up from the same source</span></div>`;
  else if (st.covTab === "missing") body = notCovered(s);
  else {
    const types = typesOf(s);
    const rows = types.map(t => { const list = all.filter(f => f.type === t); return { t, list, on: list.filter(f => s.feeds.has(f.id)).length }; }).sort((a, b) => b.on - a.on || b.list.length - a.list.length);
    body = `<p class="cov-total"><b>${all.filter(f => s.feeds.has(f.id)).length}</b> of ${plural(all.length, "source")}</p>
      <div class="cov-rows">${rows.map(r => `<div class="cov-row"><span class="k">${esc(r.t)}</span>${squares(s, r.list, `${r.t}: covered by ${r.on} of ${r.list.length} sources`)}<span class="n">${r.on}/${r.list.length}</span></div>`).join("")}</div>
      <div class="legend"><span><i></i>covered</span><span><i class="off"></i>not covered</span><span><i class="nd"></i>no data</span></div>`;
  }
  return `<section class="panel t-teal r-sec"><header><h3>${I("grid")}Coverage</h3><div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-act="covtab" data-val="${k}" aria-selected="${st.covTab === k}">${l}</button>`).join("")}</div></header>${body}
    ${isStory(s) ? `<button class="btn sm ghost show-more" data-act="gocoverage" data-id="${s.id}">Show on the Coverage page ${I("chevR")}</button>` : ""}</section>`;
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
  return `<svg class="tl" viewBox="0 0 ${W} ${H}" role="img" aria-label="When each source published">${g}</svg>`;
}
export function notCovered(s) {
  const miss = orderedFeedsOf(s).filter(f => !s.feeds.has(f.id));
  const quiet = miss.filter(f => !noData(f)), nd = miss.filter(noData);
  if (!miss.length) return `<div class="empty">Every source in ${esc(folderNames(s))} covered this.</div>`;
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
  return `<section class="panel t-orange r-sec"><header><h3>${I("type")}Headlines</h3><span class="pmeta">${plural(arts.length, "article")}</span>${new Set(s.arts.map(a => a.f)).size >= 2 ? `<button class="chip plain" data-act="compare" data-s="${s.id}">${I("columns")}Compare</button>` : ""}<button class="chip plain${st.distinct ? " on" : ""}" data-act="distinct" data-tip="${esc("<b>Highlight words used in only one headline</b><span class='m'>A plain word count, no LLM</span>")}">Distinct wording</button></header>
    <div class="heads">${shown.map(a => { const cp = copyOf(s)[a.f]; return `<div class="head-row">${fav(a.f)}<span class="h">${mark(a.h)}</span><span class="by">${esc(FD[a.f].name)} · ${fmt(a.time)}${cp ? ` · <span class="cptag">${I("copy")}copy of ${esc(short(FD[cp].name))}</span>` : ""}${a.edits ? ` · <span class="edtag">${I("edit")}edited</span>` : ""}</span><span class="ra"><button class="ext" data-act="article" data-s="${s.id}" data-o="${a.f}" aria-label="Reading mode" data-tip="${esc("<b>Reading mode</b>")}">${I("book")}</button>${outLink(a, I("ext"), "ext")}</span></div>`; }).join("")}</div>
    ${arts.length > 6 ? `<button class="btn sm ghost show-more" data-act="allheads">${st.allHeads ? "Show fewer" : `Show all ${arts.length}`}</button>` : ""}</section>`;
}
