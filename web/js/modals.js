import { selectStory } from "./actions.js";
import { api } from "./api.js";
import { refresh, reloadHere } from "./live.js";
import { blindFolder, mySourcesIn, sidesOf } from "./render/blind.js";
import { renderAll, renderView, setView } from "./render/chrome.js";
import { articleText, fav, outLink, qBadge, qLabel, seg, short, thumb } from "./render/common.js";
import { comparedSources } from "./render/coverage.js";
import { markText } from "./render/headlines.js";
import { field, select } from "./render/settings.js";
import { FD, FEEDS, FM, FOLDERS, PAYWALL_HINT, S, SM, STATE_URL, VIEWS, addFeeds, articles, cfgOf, factRows, feedsIn, flushSettings, hasSide, indep, isStory, isoMin, loadText, multi, patchFeed, paywalled, save, savedShown, setSides, st, stories, toneOf, typesIn, words } from "./state.js";
import { tip, toast } from "./ui.js";
import { $, I, esc, fmt, plural, safeHref, span } from "./util.js";

/* ── modals ── */
export const modal = $("#modal");
export function openModal(html, cls = "") { modal.className = "modal open " + cls; modal.innerHTML = html; if (!modal.open) modal.showModal(); }
export function openArticle(sid, fid, aid) {
  const s = SM[sid], f = FD[fid], article = aid ? Number(aid) : null;
  const arts = s?.arts.filter(a => a.f === fid && (article === null || a.id === article));
  if (!arts?.length || !f) return;
  if (arts.some(a => a.cut)) { loadText(arts).then(ok => ok && openArticle(sid, fid, aid)); return; }
  // a pipeline row's source lines, or the quote itself
  const quotes = s.facts ? factRows(s).flatMap(r => r.lines?.length
    ? r.lines.filter(l => l.o === fid && (article === null || l.a === article)).map(l => l.t)
    : r.q.o === fid && r.ok && (article === null || r.q.a === article) ? [r.q.t] : []) : [];
  const drops = S.developerTools && S.showDropped && s.facts
    ? s.facts.dropped.filter(d => d.o === fid && (article === null || d.q.a == null || d.q.a === article)) : [];
  const markUp = txt => {
    const ranges = [], lo = txt.toLowerCase();
    const add = (q, cls) => { const i = lo.indexOf(q.toLowerCase()); if (i >= 0) ranges.push([i, i + q.length, cls]); };
    quotes.forEach(q => add(q, "ok")); drops.forEach(d => d.closest && add(d.closest, "near"));  // only some drops name a closest passage
    ranges.sort((x, y) => x[0] - y[0] || y[1] - x[1]);
    let html = "", pos = 0;
    ranges.forEach(([b, e, cls]) => { if (b < pos) return; html += esc(txt.slice(pos, b)) + `<mark class="${cls}">${esc(txt.slice(b, e))}</mark>`; pos = e; });
    return html + esc(txt.slice(pos));
  };
  openModal(`<div class="m-head">${fav(fid, "lg")}<h3>${esc(f.name)}<div class="tag" style="margin-top:3px">${plural(arts.length, "article")}</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><div class="a-legend"><span><i style="background:var(--ok)"></i>article text a kept fact came from</span>${drops.some(d => d.closest) ? '<span><i style="background:var(--err)"></i>closest passage to a quote that wasn\'t there</span>' : ""}</div>
      ${arts.map(a => `${thumb(a.img, "a-hero")}<h2 class="article-title" style="font-size:21px;line-height:1.28;margin:0 0 6px">${markUp(a.h)}</h2><div class="tag" style="margin-bottom:12px">${fmt(a.time)} · ${qLabel[a.q]}</div>${articleText(a.text, markUp)}${outLink(a, `${I("ext")}Read the original`, "btn sm")}`).join('<hr style="border:0;border-top:1px solid var(--line);margin:18px 0">')}
      ${drops.map(d => `<div class="warnbox" style="color:var(--err);border-color:color-mix(in oklab,var(--err) 35%,transparent);background:color-mix(in oklab,var(--err) 7%,transparent)">${I("x")}<span>${d.why === "numbers" ? `The quote “${esc(d.q.t)}” lacks a number the fact states` : d.joined ? `The model gave “${esc(d.q.t)}” as one quote. The article has those words in separate parts` : `The model gave “${esc(d.q.t)}” as a quote. The article has no exact copy of it`}, so “${esc(d.t)}” was dropped.</span></div>`).join("")}</div>
    <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`);
}
/* ── per-feed settings: fetch profile, full-text method, paywall, tags ── */
export function openFeed(fid) {
  const f = FD[fid], c = cfgOf(fid), mine = articles.filter(a => a.f === fid), latest = [...mine].sort((a, b) => b.time - a.time)[0];
  const err = f.health === "err", stale = f.health === "warn", fx = f.fetch || { n: 0 };
  const httpLine = fx.n ? `<span class="ok">${I("check")}HTTP ${fx.status ?? "–"} · ${((fx.ms || 0) / 1000).toFixed(1)}s</span>${c.cond ? `<span>304 Not Modified on ${fx.n304} of the last ${plural(fx.n, "fetch", "fetches")}</span>` : "<span>full download every fetch</span>"}`
    : `<span>${I("clock")}Not fetched by this server yet</span>`;
  const status = err ? `<span class="bad">${I("alert")}${esc(f.note)}</span>${f.next_try_at ? `<span>backing off · next try ${fmt(isoMin(f.next_try_at))}</span>` : ""}`
    : stale ? `<span class="warnt">${I("clock")}${esc(f.note)}</span>` : httpLine;
  const seg2 = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="fcfg" data-f="${fid}" data-k="${k}" data-val="${v}" aria-pressed="${String(c[k]) === String(v)}">${l}</button>`).join("")}</div>`;
  const t = st.ftTest && st.ftTest.fid === fid ? st.ftTest : null;
  const pwAuto = PAYWALL_HINT.has(fid);
  const draft = st.urlDraft?.fid === fid ? st.urlDraft.url : null;  // typed and not yet saved: outlasts a redraw
  const test = !t ? "" : t.pending ? `<div class="ftest t-slate"><div class="ft-top"><span>Fetching the feed and its latest item…</span></div></div>`
    : t.error ? `<div class="ftest t-rose"><div class="ft-top"><span>${I("alert")}Test fetch failed</span></div><p class="note" style="margin:6px 0 0">${esc(t.error)}</p></div>`
    : `<div class="ftest t-${t.q === "F" ? "green" : t.paywall ? "violet" : "amber"}"><div class="ft-top"><span>${esc(t.latest ? t.latest.title : "The feed has no items")}</span></div>
      <div class="ft-res">${t.latest ? qBadge(t.latest.quality) : ""}<span>${t.latest ? t.latest.chars : 0} chars in the feed</span>${I("chevR")}${t.paywall ? `<span class="badge-q t-violet">PAYWALL</span>` : qBadge(t.q)}<span>${t.chars.toLocaleString()} chars with ${esc(t.label)}</span></div>
      ${t.paywall ? `<p class="note" style="margin:6px 0 0">The page stops at a subscribe wall. Items stay teasers and are marked paywalled, not low quality.</p>` : t.preview ? `<p class="ft-prev">${esc(t.preview)}${t.preview.length >= 240 ? " …" : ""}</p>` : ""}
      <p class="note" style="margin:6px 0 0">Live test: HTTP ${esc(t.status ?? "–")} in ${t.ms} ms · ${plural(t.items, "item")} in the feed${t.note ? ` · ${esc(t.note)}` : ""}.</p></div>`;
  openModal(`<div class="m-head">${fav(fid, "lg")}<h3>${esc(f.name)}<div class="tag" style="margin-top:3px">${f.video ? "YouTube channel · " : ""}${plural(mine.length, "item")}</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body feedcfg t-${toneOf(f.folder)}">
      <form class="furl" id="furlForm" data-f="${fid}" novalidate><label class="tag" for="furlIn">Feed URL</label><input id="furlIn" type="text" inputmode="url" spellcheck="false" autocomplete="off" value="${esc(draft ?? f.url ?? "")}" data-was="${esc(f.url || "")}"><button class="btn sm primary" ${draft === null ? "hidden" : ""}>Save</button><button type="button" class="ext" data-act="copyurl" data-u="${esc(f.url || "")}" aria-label="Copy feed URL" data-tip="${esc("<b>Copy</b>")}">${I("copy")}</button></form>
      <div class="fstatus">${status}</div>
      <h4>Fetching</h4>
      ${field("User agent", seg2("ua", [["default", "Default"], ["reader", "Feed reader"], ["browser", "Browser"]]))}
      ${field("Conditional requests", `<button class="switch" role="switch" aria-checked="${c.cond}" data-act="fcfg" data-f="${fid}" data-k="cond" data-val="${!c.cond}"></button>`)}
      ${field("Interval", `<select data-fcfg="${fid}:interval"><option value="inherit">Folder default</option>${["Every 30 min", "Hourly", "Every 3 hours"].map(o => `<option ${c.interval === o ? "selected" : ""}>${o}</option>`).join("")}</select>`)}
      <h4>Full text</h4>
      ${field("Method", `<div class="ft-method">${seg2("ft", [["feed", "Feed content"], ["reader", "Readability"], ["selector", "CSS selector"]])}<button class="btn sm" data-act="fttest" data-f="${fid}">${I("zap")}Test</button></div>`)}
      ${c.ft === "selector" ? field("Selector", `<input type="text" data-fcfg="${fid}:sel" value="${esc(c.sel)}" placeholder="article .story-body">`) : ""}
      ${test}
      <h4>Paywall</h4>
      ${field("Treat as paywalled", seg2("paywall", [["auto", "Auto"], ["yes", "Yes"], ["no", "No"]]), c.paywall === "auto" ? (pwAuto ? "Auto: marked" : "Auto: not marked") : "")}
      <h4>Tags</h4>
      ${field("Folder", `<select data-fmeta="${fid}:folder">${FOLDERS.map(fo => `<option value="${fo.id}" ${fo.id === f.folder ? "selected" : ""}>${esc(fo.name)}</option>`).join("")}</select>`)}
      ${field("Type", `<input type="text" data-fmeta="${fid}:type" list="feedTypes" value="${esc(f.type)}">${typeList()}`)}
      ${field("Country", `<input type="text" data-fmeta="${fid}:country" value="${esc(f.country)}" maxlength="3">`)}
      ${field("Your tags", `<div class="mute-box">${c.tags.map(t => `<span class="chip plain">${esc(t)}<button data-act="untag" data-f="${fid}" data-w="${esc(t)}" aria-label="Remove ${esc(t)}">${I("x")}</button></span>`).join("")}<input data-tagin="${fid}" placeholder="Add a tag"></div>`)}
    </div>
    <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`, "wide");
}
export async function saveFeedURL(form) {
  const fid = form.dataset.f, url = form.querySelector("input").value.trim(), go = form.querySelector(".btn");
  if (url === (FD[fid].url || "")) { st.urlDraft = null; openFeed(fid); return; }
  if (go.disabled) return;
  go.disabled = true; go.textContent = "Checking…";
  try { await patchFeed(fid, { url }); }
  catch (e) { go.disabled = false; go.textContent = "Save"; toast("rose", "alert", e.message.replace(/^PATCH \S+: \d+ /, "")); return; }
  st.urlDraft = null; st.ftTest = null;  // the last test was of the old address
  if (modal.open && modal.querySelector(`#furlForm[data-f="${CSS.escape(fid)}"]`)) openFeed(fid);
  renderAll(true);
  toast(toneOf(FD[fid].folder), "rss", `${FD[fid].name} has a new address · fetched on the next run`);
}
export async function testFeed(fid) {
  st.ftTest = { fid, pending: true }; openFeed(fid);
  try {
    const r = await api.post(`/api/feeds/${encodeURIComponent(fid)}/test`);
    if (r.error || !r.latest) st.ftTest = { fid, error: r.error || "The feed has no items" };
    else { const ft = r.fulltext || {}; st.ftTest = { fid, q: ft.quality || r.latest.quality, chars: ft.chars ?? r.latest.chars, label: ft.method || "feed content", paywall: !!ft.paywall, latest: r.latest, preview: ft.preview || r.latest.preview, status: r.status, ms: r.ms, items: r.items, note: ft.note }; }
  } catch (e) { st.ftTest = { fid, error: e.message }; }
  if (modal.open && st.ftTest?.fid === fid) openFeed(fid);
}

/* ── choosing sources for Blindspots: yours (every folder), or one side of a comparison (one folder) ── */
let picking = null;  // { for: "mine" | "a" | "b", folder }
export function pickSources(what) {
  const fo = blindFolder(), mine = what === "mine", sd = mine ? null : sidesOf(fo.id);
  picking = { for: what, folder: fo.id };
  const chosen = new Set(mine ? S.mySources : sd[what]);
  const folders = mine ? [fo, ...FOLDERS.filter(f => f !== fo && feedsIn(f.id).length)] : [fo];
  const box = f => `<label><input type="checkbox" value="${f.id}" data-type="${esc(f.type)}" ${chosen.has(f.id) ? "checked" : ""}>${fav(f.id, "sm")}<span>${esc(short(f.name))}</span></label>`;
  const set = (type, label) => `<button class="btn sm" data-act="pickset" data-type="${esc(type)}">${label}</button>`;
  const quick = mine ? `<div class="pick-tools">${set(":none", "Untick all")}</div>` : `<div class="pick-tools">${mySourcesIn(fo.id).length ? set(":mine", "My feeds") : ""}${what === "b" ? set(":rest", "Everyone else") : ""}${typesIn(fo.id).filter(t => feedsIn(fo.id).filter(f => f.type === t).length > 1).map(t => set(t, `All ${esc(t)}`)).join("")}${[...new Set(feedsIn(fo.id).flatMap(f => cfgOf(f.id).tags))].sort().map(t => set(`:tag:${t}`, `Tagged: ${esc(t)}`)).join("")}${set(":none", "Clear")}</div>`;
  openModal(`<div class="m-head"><h3>${mine ? "Which feeds do you read?" : `Side ${what.toUpperCase()} · ${esc(fo.name)}`}</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body pick">${quick}${folders.map(f => `<h4>${esc(f.name)}</h4><div class="pick-grid">${[...feedsIn(f.id)].sort((a, b) => short(a.name).replace(/^The /, "").localeCompare(short(b.name).replace(/^The /, ""))).map(box).join("")}</div>`).join("")}</div>
    <div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button class="btn primary" data-act="picksave">${I("check")}Save</button></div>`, "wide");
}
// A quick choice replaces what is ticked. "Everyone else" is remembered as such, so it follows the other side.
export function pickSet(type) {
  const mine = mySourcesIn(picking.folder), other = picking.for === "mine" ? [] : sidesOf(picking.folder)[picking.for === "a" ? "b" : "a"];
  modal.querySelectorAll(".pick input").forEach(i => {
    i.checked = type === ":mine" ? mine.includes(i.value) : type === ":rest" ? !other.includes(i.value) : type.startsWith(":tag:") ? cfgOf(i.value).tags.includes(type.slice(5)) : type !== ":none" && i.dataset.type === type;
  });
  picking.rest = type === ":rest";
}
export function savePick() {
  const ids = [...modal.querySelectorAll(".pick input:checked")].map(i => i.value);
  st.blFolder = picking.folder;  // stay put, though other folders now have picks or none
  if (picking.for === "mine") { S.mySources = ids; save(); }
  else {
    const sd = sidesOf(picking.folder), cur = { a: sd.a, b: sd.rest ? "rest" : sd.b };
    if (!ids.length) { toast("slate", "info", "Pick at least one feed"); return; }
    const rest = picking.for === "b" && picking.rest && ids.length === feedsIn(picking.folder).length - sd.a.length;
    cur[picking.for] = rest ? "rest" : ids;
    // a source is on one side only: the side just chosen keeps it
    const other = picking.for === "a" ? "b" : "a";
    if (Array.isArray(cur[other])) cur[other] = cur[other].filter(id => !ids.includes(id));
    setSides(picking.folder, cur);
    st.blBucket = null;
  }
  modal.close(); renderView(true);
}

export function pickCoverageSources(folder) {
  const all = feedsIn(folder);
  if (!all.length) return;
  const chosen = new Set(comparedSources(folder).map(f => f.id));
  const boxes = [...all].sort((a, b) => short(a.name).localeCompare(short(b.name))).map(f =>
    `<label><input type="checkbox" name="coverage-source" value="${esc(f.id)}"${chosen.has(f.id) ? " checked" : ""}>${fav(f.id, "sm")}<span>${esc(short(f.name))}</span></label>`).join("");
  openModal(`<div class="m-head"><h3>Compare feeds · ${esc(FM[folder].name)}</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body pick"><div class="pick-tools"><button type="button" class="btn sm" data-act="cgsourceall">Select all</button><button type="button" class="btn sm" data-act="cgsourcenone">Clear</button></div>
    <div class="pick-grid">${boxes}</div><p class="note" id="cg-source-note" role="status"></p></div>
    <div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button type="button" class="btn primary" data-act="cgsourcesave" data-f="${esc(folder)}">${I("check")}Save</button></div>`, "wide");
}

export function saveCoverageSources(folder) {
  const checked = new Set([...modal.querySelectorAll('[name="coverage-source"]:checked')].map(i => i.value));
  const all = feedsIn(folder), ids = all.filter(f => checked.has(f.id)).map(f => f.id);
  if (!ids.length) {
    $("#cg-source-note").textContent = "Select at least one feed.";
    return false;
  }
  if (ids.length === all.length) delete S.coverageSources[folder];
  else S.coverageSources[folder] = ids;
  save();
  modal.close();
  return true;
}

/* ── compare two outlets: sentences aligned by word overlap (no LLM) ── */
export function openCompare(sid, fa, fb) {
  const s = SM[sid], fs = [...new Set(s.arts.map(a => a.f))];
  if (s.arts.some(a => a.cut)) { loadText(s.arts).then(ok => ok && openCompare(sid, fa, fb)); return; }
  fa = fa || fs[0]; fb = fb && fb !== fa ? fb : fs.find(f => f !== fa);
  const sents = fid => s.arts.filter(a => a.f === fid).flatMap(a => [a.h, ...a.text.split(/(?<=[.!?])\s+|\n+/)]).map(x => x.trim()).filter(x => x.length > 12 && !/^(continue reading|read more|read entire article)|latest updates$/i.test(x));
  const A = sents(fa), B = sents(fb), wa = A.map(words), wb = B.map(words), used = new Set(), rows = [];
  const jac = (x, y) => { let n = 0; x.forEach(w => { if (y.has(w)) n++; }); return n < 3 ? 0 : n / Math.max(1, Math.min(x.size, y.size)); };
  A.forEach((a, i) => {
    let best = -1, bs = 0;
    B.forEach((b, j) => { if (used.has(j)) return; const v = jac(wa[i], wb[j]); if (v > bs) { bs = v; best = j; } });
    if (bs >= 0.4) { used.add(best); rows.push({ a, b: B[best], sim: bs }); } else rows.push({ a, b: "" });
  });
  B.forEach((b, j) => { if (!used.has(j)) rows.push({ a: "", b }); });
  const both = rows.filter(r => r.a && r.b).length, onlyA = rows.filter(r => r.a && !r.b).length, onlyB = rows.filter(r => !r.a && r.b).length;
  const pick = (side, cur) => `<select data-cmp="${sid}:${side}">${fs.map(f => `<option value="${f}" ${f === cur ? "selected" : ""}>${esc(short(FD[f].name))}</option>`).join("")}</select>`;
  openModal(`<div class="m-head"><h3>Compare coverage<div class="tag" style="margin-top:3px">${esc(s.title)}</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><div class="cmp-head"><div>${fav(fa)}${pick("a", fa)}</div><div>${fav(fb)}${pick("b", fb)}</div></div>
      <div class="cmp-sum"><span class="t-green"><i></i>${both} shared</span><span class="t-violet"><i></i>${onlyA} only ${esc(short(FD[fa].name))}</span><span class="t-sky"><i></i>${onlyB} only ${esc(short(FD[fb].name))}</span></div>
      <div class="cmp">${rows.map(r => `<div class="cmp-row${r.a && r.b ? " both" : ""}"><div class="${r.a ? (r.b ? "t-green" : "t-violet") : "empty"}">${esc(r.a)}</div><div class="${r.b ? (r.a ? "t-green" : "t-sky") : "empty"}">${esc(r.b)}</div></div>`).join("")}</div></div>
    <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`, "wide");
}

/* ── data: OPML import and config export ── */
export async function importOPML(text) {
  try {
    const r = await api.postRaw("/api/opml", text, "text/xml");
    const st2 = await api.get(STATE_URL);
    addFeeds(st2.feeds.filter(f => r.feeds.includes(f.id)), st2.folders);
    renderAll(true);
    toast("indigo", "upload", `Imported ${plural(r.added, "feed")}${r.new_folders.length ? ` · ${plural(r.new_folders.length, "new folder")}` : ""}${r.skipped ? ` · ${r.skipped} already here` : ""}${r.invalid ? ` · ${r.invalid} invalid` : ""}`);
  } catch (e) { toast("rose", "alert", e.message.includes("OPML") ? "That file isn't valid OPML" : e.message); }
}
// The server names the file.
function download(href, said) {
  const a = document.createElement("a");
  a.href = href; a.download = ""; document.body.appendChild(a); a.click(); a.remove();
  toast("indigo", "download", said);
}
export async function exportConfig() {
  if (await flushSettings()) download("/api/export", "Exporting settings and feeds");
}
export const exportOPML = () => download("/api/export/opml", "Exporting feeds as OPML");
export async function copyDatabase() {
  if (await flushSettings()) download("/api/backup", "Preparing a copy of the database…");
}

// A feed's type groups the columns on Coverage and sets "typical" on Blindspots, so offer the types already in use
// and keep their spelling: "newspaper" joins "Newspaper" instead of starting a group of its own.
const allTypes = () => [...new Set(FEEDS.map(f => f.type).filter(Boolean))].sort();
export const typeList = () => `<datalist id="feedTypes">${allTypes().map(t => `<option value="${esc(t)}">`).join("")}</datalist>`;
export const sameType = v => { const t = v.trim(); return allTypes().find(x => x.toLowerCase() === t.toLowerCase()) || t; };

export function addFeedModal(folder) {
  openModal(`<div class="m-head"><h3>Add a feed</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><form id="feedForm">
      ${field("Feed URL", `<input type="text" name="url" required placeholder="https://example.org/rss">`)}${field("Name", `<input type="text" name="name" required placeholder="As it appears in your reader">`)}
      ${FOLDERS.length ? field("Folder", `<select name="folder">${FOLDERS.map(f => `<option value="${f.id}" ${f.id === folder ? "selected" : ""}>${esc(f.name)}</option>`).join("")}</select>`)
        : field("Folder", `<input type="text" name="folder_name" required value="News" maxlength="80">`, "Your first folder. Importing OPML makes more.")}
      ${field("Type", `<input type="text" name="type" list="feedTypes" placeholder="e.g. Newspaper">${typeList()}`, "Pick a type in use, or type a new one.")}${field("Country", `<input type="text" name="country" placeholder="e.g. US" maxlength="3">`)}
    </form></div><div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button class="btn primary" data-act="savefeed">${I("plus")}Add feed</button></div>`);
  $('#feedForm input[name="url"]')?.focus();
}
export async function saveFeed() {
  const form = $("#feedForm"); if (!form.reportValidity()) return;
  const d = Object.fromEntries(new FormData(form));
  if (d.type) d.type = sameType(d.type);
  try {
    const f = await api.post("/api/feeds", d);
    addFeeds([f], FM[f.folder] ? [] : (await api.get(STATE_URL)).folders);
    modal.close(); renderAll(true);
    toast(toneOf(f.folder), "rss", `${f.name} added to ${FM[f.folder].name} · first fetch on the next run`);
  } catch (e) { toast("rose", "alert", e.message.replace(/^POST \S+: /, "")); }
}

/* ── folders: create, rename, delete, and moving sources between them ── */
export function folderModal(id) {
  const fo = id ? FM[id] : null;
  openModal(`<div class="m-head"><h3>${fo ? "Rename folder" : "New folder"}</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><form id="folderForm" data-f="${fo ? fo.id : ""}">${field("Name", `<input type="text" name="name" required maxlength="80" value="${fo ? esc(fo.name) : ""}">`, fo ? "" : "It starts empty. Move feeds into it from Settings → Folders.")}</form></div>
    <div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button class="btn primary" data-act="savefolder">${fo ? "Rename" : "Create folder"}</button></div>`);
  const el = $("#folderForm input"); el?.focus(); el?.select();
}
const refusal = e => e.message.replace(/^(POST|PATCH|DELETE) \S+: /, "");
const patchFolder = async (id, name) => { const fo = await api.patch(`/api/folders/${encodeURIComponent(id)}`, { name }); FM[id].name = fo.name; return fo; };
export async function saveFolder() {
  const form = $("#folderForm"); if (!form?.reportValidity()) return;
  const id = form.dataset.f, name = new FormData(form).get("name");
  try {
    const fo = id ? await patchFolder(id, name) : await api.post("/api/folders", { name });
    if (!id) { addFeeds([], [fo]); st.folderSel = fo.id; }
    modal.close(); renderAll(true);
    if (!id) $(`section[data-folder="${fo.id}"]`)?.scrollIntoView({ block: "nearest" });
    toast(toneOf(fo.id), "folder", id ? `Folder renamed to ${fo.name}` : `Folder ${fo.name} created`);
  } catch (e) { toast("rose", "alert", refusal(e)); }
}
// The name box in Settings → Folders saves when left or on Enter; a refused name goes back to what it was.
export async function renameFolder(input) {
  const id = input.dataset.fname, name = input.value.trim();
  if (!name || name === FM[id].name) { input.value = FM[id].name; return; }
  const typing = document.activeElement === input;
  try {
    const fo = await patchFolder(id, name);
    renderAll(true);
    if (typing) $(`[data-fname="${id}"]`)?.focus({ preventScroll: true });
    toast(toneOf(id), "folder", `Folder renamed to ${fo.name}`);
  } catch (e) { input.value = FM[id].name; toast("rose", "alert", refusal(e)); }
}
// One request per source. Stops at the first refusal and says how far it got.
async function moveFeeds(ids, to) {
  let n = 0;
  try { for (const id of ids) { await patchFeed(id, { folder: to }); n++; } }
  catch (e) { toast("rose", "alert", `Moved ${n} of ${plural(ids.length, "feed")} · ${refusal(e)}`); }
  return n;
}
let moving = false;
export async function movePicked(button) {
  const to = st.srcTo, ids = [...st.srcPick];
  if (moving || !ids.length || !FM[to]) return;
  moving = true; button.disabled = true;
  const n = await moveFeeds(ids, to);
  moving = false;
  ids.slice(0, n).forEach(id => st.srcPick.delete(id));
  renderAll(true);
  if (n) await refresh();  // stories move with their sources
  if (n === ids.length) toast(toneOf(to), "folder", `Moved ${plural(n, "feed")} to ${FM[to].name}`);
}
export function confirmRemoveFolder(id) {
  const n = feedsIn(id).length;
  const what = n ? `<p style="margin:0 0 12px">Its ${plural(n, "feed")} and their articles are kept.</p>${field("Move to", `<select id="rfTo">${FOLDERS.filter(f => f.id !== id).map(f => `<option value="${f.id}">${esc(f.name)}</option>`).join("")}</select>`)}`
    : `<p style="margin:0">It has no feeds, so no articles are deleted.</p>`;
  openModal(`<div class="m-head"><h3>Delete the folder ${esc(FM[id].name)}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body">${what}</div>
    <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-rose" data-act="removefolder" data-f="${id}">${I("trash")}${n ? "Move feeds and delete" : "Delete folder"}</button></div>`);
}
export async function removeFolder(id, button) {
  const name = FM[id].name, to = $("#rfTo")?.value;
  button.disabled = true;
  if (to) {
    const ids = feedsIn(id).map(f => f.id);
    if (await moveFeeds(ids, to) < ids.length) { modal.close(); renderAll(true); return; }
  }
  try {
    await api.del(`/api/folders/${encodeURIComponent(id)}`);
    reloadHere(`Folder ${name} deleted`);
  } catch (e) { button.disabled = false; toast("rose", "alert", refusal(e)); }
}

export function confirmRemove(fid) {
  const f = FD[fid];
  openModal(`<div class="m-head">${fav(fid, "lg")}<h3>Remove ${esc(f.name)}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><p style="margin:0">This also deletes all of its articles, including any you saved. It can't be undone.</p><p class="note">To stop fetching and keep the articles, pause the feed instead.</p></div>
    <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-rose" data-act="removefeed" data-f="${fid}">${I("trash")}Remove feed</button></div>`);
}
export async function removeFeed(fid, button) {
  const name = FD[fid].name;
  button.disabled = true;
  try {
    const r = await api.del(`/api/feeds/${fid}`);
    reloadHere(`${name} removed · ${plural(r.articles, "article")} deleted`);
  } catch (e) { button.disabled = false; toast("rose", "alert", e.message.replace(/^DELETE \S+: /, "")); }
}

/* ── command palette ── */
export let palSel = 0, palItems = [];
export function openPalette() {
  openModal(`<div class="pal-in">${I("search")}<input id="palIn" placeholder="Search Groundzero…" autocomplete="off" aria-label="Search stories, headlines, feeds and folders"></div><div class="pal-list" id="palList"></div><div class="pal-foot"><span>↑↓ move</span><span>Enter open</span><span>Esc close</span></div>`, "palette");
  palSel = 0; palette(""); $("#palIn").focus();
}
export function palette(q) {
  q = q.trim().toLowerCase();
  const hit = t => !q || t.toLowerCase().includes(q), items = [];
  [...VIEWS, { id: "settings", name: "Settings" }].forEach(v => { if (hit(v.name)) items.push({ k: "View", tone: "accent", h: v.name, s: "", act: () => setView(v.id) }); });
  const light = document.documentElement.dataset.theme === "light", themeName = `Switch to ${light ? "dark" : "light"} theme`;
  if (q && hit(themeName)) items.push({ k: "Action", tone: "accent", h: themeName, s: "", act: () => $('[data-act="theme"]').click() });
  FOLDERS.forEach(fo => { if (hit(fo.name)) items.push({ k: "Folder", tone: toneOf(fo.id), h: fo.name, s: plural(feedsIn(fo.id).length, "feed"), act: () => { if (!hasSide()) st.view = "digest"; st.scope = "folder:" + fo.id; renderAll(); } }); });
  multi().forEach(s => { if (hit(s.title) || hit(s.topic || "")) items.push({ k: "Story", tone: toneOf(s.folder), h: s.title, s: plural(indep(s), "outlet"), act: () => selectStory(s.id) }); });
  // (a story's own headline is left out only where the story itself is listed above)
  if (q) articles.forEach(a => { if (hit(a.h) && !(isStory(SM[a.story]) && a.h === SM[a.story].title)) items.push({ k: "Headline", tone: toneOf(FD[a.f].folder), h: a.h, s: short(FD[a.f].name), act: () => selectStory(a.story) }); });
  if (q) savedShown().forEach(x => { if (hit(x.h) && FD[x.f]) items.push({ k: "Saved", tone: "amber", h: x.h, s: short(FD[x.f].name), act: () => { if (safeHref(x.link)) window.open(safeHref(x.link), "_blank", "noopener"); } }); });
  FEEDS.forEach(f => { if (q && hit(f.name)) items.push({ k: "Feed", tone: toneOf(f.folder), h: f.name, s: f.type, act: () => { st.view = "headlines"; st.scope = "feed:" + f.id; renderAll(); } }); });
  palItems = items.slice(0, 40);
  palSel = Math.min(palSel, Math.max(0, palItems.length - 1));
  $("#palList").innerHTML = palItems.length ? palItems.map((it, i) => `<button class="pal-item t-${it.tone}${i === palSel ? " sel" : ""}" data-act="pal" data-i="${i}"><span class="k">${it.k}</span><span class="h">${markText(it.h, q)}</span><span class="s">${esc(it.s)}</span></button>`).join("") : `<div class="empty">Nothing matches.</div>`;
  $("#palList .sel")?.scrollIntoView({ block: "nearest" });
}
export function palMove(d) { palSel = Math.max(0, Math.min(palItems.length - 1, palSel + d)); palette($("#palIn").value); }
export function palSearch(q) { palSel = 0; palette(q); }
export function palGo(i) { const it = palItems[i]; if (!it) return; modal.close(); it.act(); }
