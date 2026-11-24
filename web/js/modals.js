// Split mechanically from demo/app.js. Behaviour unchanged.
import { selectStory } from "./actions.js";
import { renderAll, setView } from "./render/chrome.js";
import { fav, outLink, qBadge, qLabel, seg, short } from "./render/common.js";
import { markText } from "./render/headlines.js";
import { TONES, field, input, select } from "./render/settings.js";
import { FD, FEEDS, FM, FOLDERS, PAYWALL_HINT, S, SAVED, SM, VIEWS, articles, cfgOf, factRows, feedsIn, hasSide, multi, overlap, paywalled, st, stories, toneOf, verify, words } from "./state.js";
import { tip, toast } from "./ui.js";
import { $, I, esc, fmt, hashStr, plural, span, srand } from "./util.js";

/* ── modals ── */
export const modal = $("#modal");
export function openModal(html, cls = "") { modal.className = "modal open " + cls; modal.innerHTML = html; if (!modal.open) modal.showModal(); }
export function openArticle(sid, fid) {
  const s = SM[sid], f = FD[fid], arts = s.arts.filter(a => a.f === fid);
  const quotes = s.facts ? factRows(s).filter(r => r.q.o === fid && verify(s, r.q)).map(r => r.q.t) : [];
  const drops = s.facts ? s.facts.dropped.filter(d => d.o === fid) : [];
  const markUp = txt => {
    const ranges = [], lo = txt.toLowerCase();
    const add = (q, cls) => { const i = lo.indexOf(q.toLowerCase()); if (i >= 0) ranges.push([i, i + q.length, cls]); };
    quotes.forEach(q => add(q, "ok")); drops.forEach(d => add(d.closest, "near"));
    ranges.sort((x, y) => x[0] - y[0]);
    let html = "", pos = 0;
    ranges.forEach(([b, e, cls]) => { if (b < pos) return; html += esc(txt.slice(pos, b)) + `<mark class="${cls}">${esc(txt.slice(b, e))}</mark>`; pos = e; });
    return html + esc(txt.slice(pos));
  };
  openModal(`<div class="m-head">${fav(fid, "lg")}<h3>${esc(f.name)}<div class="tag" style="margin-top:3px">stored text: the feed's own summary · ${plural(arts.length, "article")}</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><div class="a-legend"><span><i style="background:var(--ok)"></i>quote a kept fact came from</span>${drops.length ? '<span><i style="background:var(--err)"></i>closest passage to a quote that wasn\'t there</span>' : ""}</div>
      ${arts.map(a => `${a.img ? `<img class="a-hero" src="${esc(a.img)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}<h2 class="serif" style="font-size:21px;line-height:1.28;margin:0 0 6px">${markUp(a.h)}</h2><div class="tag" style="margin-bottom:12px">${fmt(a.time)} · ${qLabel[a.q]}</div><div class="article">${a.text ? a.text.split(/\n\n+/).map(p => `<p>${markUp(p)}</p>`).join("") : "<p><em>No summary in the feed.</em></p>"}</div>${outLink(a, `${I("ext")}Read the original`, "btn sm")}`).join('<hr style="border:0;border-top:1px solid var(--line);margin:18px 0">')}
      ${drops.map(d => `<div class="warnbox" style="color:var(--err);border-color:color-mix(in oklab,var(--err) 35%,transparent);background:color-mix(in oklab,var(--err) 7%,transparent)">${I("x")}<span>The model said this text contained “${esc(d.q.t)}”. It doesn't, so “${esc(d.t)}” was dropped.</span></div>`).join("")}</div>
    <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`);
}
/* ── per-feed settings: fetch profile, full-text method, paywall, tags ── */
export function openFeed(fid) {
  const f = FD[fid], c = cfgOf(fid), mine = articles.filter(a => a.f === fid), latest = [...mine].sort((a, b) => b.time - a.time)[0];
  const r = srand(fid + "net"), err = f.health === "err", stale = f.health === "warn";
  const n304 = Math.round(4 + r * 4), lat = (0.3 + r * 0.9).toFixed(1);
  const status = err ? `<span class="bad">${I("alert")}${esc(f.note)}</span><span>backing off · next try ${fmt(st.lastRun.at + 120)}</span>`
    : stale ? `<span class="warnt">${I("clock")}${esc(f.note)}</span>` : `<span class="ok">${I("check")}HTTP 200 · ${lat}s</span>${c.cond ? `<span>304 Not Modified on ${n304} of the last 8 fetches</span>` : "<span>full download every fetch</span>"}`;
  const seg2 = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="fcfg" data-f="${fid}" data-k="${k}" data-val="${v}" aria-pressed="${String(c[k]) === String(v)}">${l}</button>`).join("")}</div>`;
  const t = st.ftTest && st.ftTest.fid === fid ? st.ftTest : null;
  const pwAuto = PAYWALL_HINT.has(fid);
  const test = t ? `<div class="ftest t-${t.q === "F" ? "green" : t.paywall ? "violet" : "amber"}"><div class="ft-top"><span>${esc(latest ? latest.h : "No items today")}</span></div>
      <div class="ft-res">${latest ? qBadge(latest.q) : ""}<span>${latest ? latest.text.length : 0} chars in the feed</span>${I("chevR")}${t.paywall ? `<span class="badge-q t-violet">PAYWALL</span>` : qBadge(t.q)}<span>${t.chars.toLocaleString()} chars with ${esc(t.label)}</span></div>
      ${t.paywall ? `<p class="note" style="margin:6px 0 0">The page stops at a subscribe wall. Items stay teasers and are marked paywalled, not low quality.</p>` : latest ? `<p class="ft-prev">${esc(latest.text.slice(0, 240))}${latest.text.length > 240 ? " …" : ""}</p>` : ""}
      <p class="note" style="margin:6px 0 0">Demo: the extraction result is simulated and the preview is the feed's own summary.</p></div>` : "";
  openModal(`<div class="m-head">${fav(fid, "lg")}<h3>${esc(f.name)}<div class="tag" style="margin-top:3px">${f.video ? "YouTube channel · " : ""}${plural(mine.length, "item")} today</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body feedcfg t-${toneOf(f.folder)}">
      ${f.url ? `<div class="furl"><span class="tag">Feed URL</span><code>${esc(f.url)}</code><button class="ext" data-act="copyurl" data-u="${esc(f.url)}" aria-label="Copy feed URL" data-tip="${esc("<b>Copy</b>")}">${I("copy")}</button></div>` : ""}
      <div class="fstatus">${status}</div>
      <h4>Fetching</h4>
      ${field("User agent", seg2("ua", [["default", "Default"], ["reader", "Feed reader"], ["browser", "Browser"]]), fid.startsWith("guardian") ? "This site refuses browser user agents; the feed-reader profile works." : "Some sites only answer one kind of client.")}
      ${field("Conditional requests", `<button class="switch" role="switch" aria-checked="${c.cond}" data-act="fcfg" data-f="${fid}" data-k="cond" data-val="${!c.cond}"></button>`, "Sends ETag and If-Modified-Since, so unchanged feeds cost almost nothing.")}
      ${field("Interval", `<select data-fcfg="${fid}:interval"><option value="inherit">Folder default</option>${["Every 30 min", "Hourly", "Every 3 hours"].map(o => `<option ${c.interval === o ? "selected" : ""}>${o}</option>`).join("")}</select>`)}
      <h4>Full text</h4>
      ${field("Method", seg2("ft", [["feed", "Feed content"], ["reader", "Readability"], ["selector", "CSS selector"]]))}
      ${c.ft === "selector" ? field("Selector", `<input type="text" data-fcfg="${fid}:sel" value="${esc(c.sel)}" placeholder="article .story-body">`) : ""}
      ${field("", `<button class="btn" data-act="fttest" data-f="${fid}">${I("zap")}Test on the latest item</button>`)}
      ${test}
      <h4>Paywall</h4>
      ${field("Treat as paywalled", seg2("paywall", [["auto", "Auto"], ["yes", "Yes"], ["no", "No"]]), c.paywall === "auto" ? (pwAuto ? "Auto: a test fetch hit a subscribe wall (simulated)." : "Auto: no subscribe wall found.") : "")}
      <h4>Tags</h4>
      ${field("Folder", `<select data-fmeta="${fid}:folder">${FOLDERS.map(fo => `<option value="${fo.id}" ${fo.id === f.folder ? "selected" : ""}>${esc(fo.name)}</option>`).join("")}</select>`)}
      ${field("Type", `<input type="text" data-fmeta="${fid}:type" value="${esc(f.type)}">`)}
      ${field("Country", `<input type="text" data-fmeta="${fid}:country" value="${esc(f.country)}" maxlength="3">`)}
      ${field("Your tags", `<div class="mute-box">${c.tags.map(t => `<span class="chip plain">${esc(t)}<button data-act="untag" data-f="${fid}" data-w="${esc(t)}" aria-label="Remove ${esc(t)}">${I("x")}</button></span>`).join("")}<input data-tagin="${fid}" placeholder="Add a tag"></div>`)}
    </div>
    <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`, "wide");
}
export function testFeed(fid) {
  const c = cfgOf(fid), latest = articles.filter(a => a.f === fid).sort((a, b) => b.time - a.time)[0], r = srand(fid + c.ft + c.sel);
  if (c.ft === "feed" || !latest) st.ftTest = { fid, q: latest ? latest.q : "T", chars: latest ? latest.text.length : 0, label: "feed content", paywall: false };
  else if (paywalled(fid) || (c.paywall === "auto" && PAYWALL_HINT.has(fid))) st.ftTest = { fid, q: "T", chars: Math.round(280 + r * 240), label: c.ft === "reader" ? "Readability" : "the selector", paywall: true };
  else st.ftTest = { fid, q: "F", chars: Math.round(2400 + r * 4200), label: c.ft === "reader" ? "Readability" : "the selector", paywall: false };
  openFeed(fid);
}

/* ── compare two outlets: sentences aligned by word overlap (no LLM) ── */
export function openCompare(sid, fa, fb) {
  const s = SM[sid], fs = [...new Set(s.arts.map(a => a.f))];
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
      <div class="cmp-sum"><span class="t-green"><i></i>${both} shared</span><span class="t-violet"><i></i>${onlyA} only ${esc(short(FD[fa].name))}</span><span class="t-sky"><i></i>${onlyB} only ${esc(short(FD[fb].name))}</span><span class="tag">stored text · word overlap, no LLM</span></div>
      <div class="cmp">${rows.map(r => `<div class="cmp-row${r.a && r.b ? " both" : ""}"><div class="${r.a ? (r.b ? "t-green" : "t-violet") : "empty"}">${esc(r.a)}</div><div class="${r.b ? (r.a ? "t-green" : "t-sky") : "empty"}">${esc(r.b)}</div></div>`).join("")}</div></div>
    <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`, "wide");
}

/* ── data: OPML import and config export ── */
export function importOPML(text) {
  const doc = new DOMParser().parseFromString(text, "text/xml");
  if (doc.querySelector("parsererror")) { toast("rose", "alert", "That file isn't valid OPML"); return; }
  let added = 0, skipped = 0; const newFolders = new Set();
  doc.querySelectorAll("outline[xmlUrl]").forEach(o => {
    const parent = o.parentElement?.closest("outline:not([xmlUrl])");
    const fname = (parent?.getAttribute("title") || parent?.getAttribute("text") || "Imported").trim();
    let fo = FOLDERS.find(x => x.name.toLowerCase() === fname.toLowerCase());
    if (!fo) { fo = { id: "f" + hashStr(fname).toString(36).slice(0, 5), name: fname, tone: TONES[FOLDERS.length % TONES.length], open: true }; FOLDERS.push(fo); FM[fo.id] = fo; newFolders.add(fname); }
    const url = o.getAttribute("xmlUrl"), name = (o.getAttribute("title") || o.getAttribute("text") || url).trim();
    let domain = ""; try { domain = new URL(o.getAttribute("htmlUrl") || url).hostname.replace(/^www\./, ""); } catch { domain = url; }
    if (FEEDS.some(f => f.url === url || (f.domain === domain && f.name.toLowerCase() === name.toLowerCase()))) { skipped++; return; }
    const id = "u" + hashStr(url).toString(36).slice(0, 6);
    const f = { id, name, domain, url, folder: fo.id, type: "Other", country: "—", health: "ok", note: "", idx: FEEDS.length, paused: false };
    FEEDS.push(f); FD[id] = f; added++;
  });
  renderAll(true);
  toast("indigo", "upload", `Imported ${plural(added, "feed")}${newFolders.size ? ` · ${plural(newFolders.size, "new folder")}` : ""}${skipped ? ` · ${skipped} already here` : ""}`);
}
export function exportConfig() {
  const out = { app: "groundzero", version: 1, exported: new Date().toISOString(), settings: S,
    folders: FOLDERS.map(({ id, name, tone }) => ({ id, name, tone: toneOf(id) || tone })),
    feeds: FEEDS.map(f => ({ name: f.name, domain: f.domain, url: f.url, folder: f.folder, type: f.type, country: f.country, ...cfgOf(f.id) })),
    bookmarks: SAVED };
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: "application/json" }));
  a.download = "groundzero-config.json"; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  toast("indigo", "download", "Exported groundzero-config.json");
}

export function addFeedModal() {
  openModal(`<div class="m-head"><h3>Add a feed</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><form id="feedForm">
      ${field("Feed URL", `<input type="text" name="url" required placeholder="https://example.org/rss">`)}${field("Name", `<input type="text" name="name" required placeholder="As it appears in your reader">`)}
      ${field("Folder", `<select name="folder">${FOLDERS.map(f => `<option value="${f.id}">${esc(f.name)}</option>`).join("")}</select>`)}
      ${field("Type", `<input type="text" name="type" placeholder="e.g. Newspaper">`)}${field("Country", `<input type="text" name="country" placeholder="e.g. US" maxlength="3">`, "Tags are yours. They show wherever coverage is broken down.")}
    </form></div><div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button class="btn primary" data-act="savefeed">${I("plus")}Add feed</button></div>`);
  setTimeout(() => $('#feedForm input[name="url"]')?.focus(), 30);
}
export function saveFeed() {
  const form = $("#feedForm"); if (!form.reportValidity()) return;
  const d = Object.fromEntries(new FormData(form));
  const id = "u" + hashStr(d.url + Date.now()).toString(36).slice(0, 6);
  const domain = d.url.replace(/^https?:\/\//, "").split("/")[0];
  const f = { id, name: d.name, domain, folder: d.folder, type: d.type || "Other", country: (d.country || "—").toUpperCase(), health: "ok", note: "", idx: FEEDS.length, paused: false };
  FEEDS.push(f); FD[id] = f;
  modal.close(); renderAll(true);
  toast(toneOf(f.folder), "rss", `${d.name} added to ${FM[d.folder].name} · first fetch on the next run`);
}

/* ── command palette ── */
export let palSel = 0, palItems = [];
export function openPalette() {
  openModal(`<div class="pal-in">${I("search")}<input id="palIn" placeholder="Search stories, headlines, feeds, folders" autocomplete="off" aria-label="Search"></div><div class="pal-list" id="palList"></div><div class="pal-foot"><span>↑↓ move</span><span>Enter open</span><span>Esc close</span></div>`, "palette");
  palSel = 0; palette(""); $("#palIn").focus();
}
export function palette(q) {
  q = q.trim().toLowerCase();
  const hit = t => !q || t.toLowerCase().includes(q), items = [];
  [...VIEWS, { id: "settings", name: "Settings" }].forEach(v => { if (hit(v.name)) items.push({ k: "View", tone: "accent", h: v.name, s: "", act: () => setView(v.id) }); });
  FOLDERS.forEach(fo => { if (hit(fo.name)) items.push({ k: "Folder", tone: toneOf(fo.id), h: fo.name, s: plural(feedsIn(fo.id).length, "feed"), act: () => { if (!hasSide()) st.view = "digest"; st.scope = "folder:" + fo.id; renderAll(); } }); });
  multi().forEach(s => { if (hit(s.title) || hit(s.topic || "")) items.push({ k: "Story", tone: toneOf(s.folder), h: s.title, s: `${s.feeds.size} sources`, act: () => selectStory(s.id) }); });
  if (q) articles.forEach(a => { if (hit(a.h) && a.h !== SM[a.story].title) items.push({ k: "Headline", tone: toneOf(FD[a.f].folder), h: a.h, s: short(FD[a.f].name), act: () => selectStory(a.story) }); });
  if (q) SAVED.forEach(x => { if (hit(x.h) && FD[x.f]) items.push({ k: "Saved", tone: "amber", h: x.h, s: short(FD[x.f].name), act: () => window.open(x.link, "_blank", "noopener") }); });
  FEEDS.forEach(f => { if (q && hit(f.name)) items.push({ k: "Feed", tone: toneOf(f.folder), h: f.name, s: f.type, act: () => { st.view = "headlines"; st.scope = "feed:" + f.id; renderAll(); } }); });
  palItems = items.slice(0, 40);
  palSel = Math.min(palSel, Math.max(0, palItems.length - 1));
  $("#palList").innerHTML = palItems.length ? palItems.map((it, i) => `<button class="pal-item t-${it.tone}${i === palSel ? " sel" : ""}" data-act="pal" data-i="${i}"><span class="k">${it.k}</span><span class="h">${markText(it.h, q)}</span><span class="s">${esc(it.s)}</span></button>`).join("") : `<div class="empty">Nothing matches.</div>`;
  $("#palList .sel")?.scrollIntoView({ block: "nearest" });
}
export function palMove(d) { palSel = Math.max(0, Math.min(palItems.length - 1, palSel + d)); palette($("#palIn").value); }
export function palSearch(q) { palSel = 0; palette(q); }
export function palGo(i) { const it = palItems[i]; if (!it) return; modal.close(); it.act(); }
