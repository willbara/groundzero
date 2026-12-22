import { api } from "../api.js";
import { D, FD, FEEDS, FM, S, copyOf, indep, isSaved, live, orderedFeedsOf, paywalled, st, toneOf, words } from "../state.js";
import { tip } from "../ui.js";
import { I, esc, fmt, ownIcon, ownImage, plural, safeHref, span } from "../util.js";

export const bmBtn = a => { const on = isSaved(a); return `<button class="bm-btn${on ? " on" : ""}" data-act="bookmark" data-a="${a.id}" aria-pressed="${on}" aria-label="${on ? "Remove bookmark" : "Bookmark"}" data-tip="${esc(`<b>${on ? "Saved" : "Save for later"}</b>`)}">${I("bookmark")}</button>`; };

/* ── word diff for edits (LCS over words, no LLM) ── */
export function wordDiff(a, b, compact) {
  const A = String(a).split(/\s+/), B = String(b).split(/\s+/), n = A.length, m = B.length;
  const L = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = []; let i = 0, j = 0;
  const push = (k, w) => { const last = out[out.length - 1]; if (last && last.k === k) last.w.push(w); else out.push({ k, w: [w] }); };
  while (i < n && j < m) { if (A[i] === B[j]) { push("=", A[i]); i++; j++; } else if (L[i + 1][j] >= L[i][j + 1]) push("-", A[i++]); else push("+", B[j++]); }
  while (i < n) push("-", A[i++]); while (j < m) push("+", B[j++]);
  if (compact) out.forEach((x, k) => { if (x.k === "=" && x.w.length > 10) x.w = [...(k ? x.w.slice(0, 4) : []), "…", ...(k < out.length - 1 ? x.w.slice(-4) : [])]; });
  return out.map(x => x.k === "=" ? esc(x.w.join(" ")) : x.k === "-" ? `<del>${esc(x.w.join(" "))}</del>` : `<ins>${esc(x.w.join(" "))}</ins>`).join(" ");
}

/* ── small renderers ── */
export const initials = n => (n.replace(/^The /, "").match(/[A-Za-z]+/g) || ["?"]).slice(0, 2).map(w => w[0]).join("").toUpperCase();
// Icons are files next to the app (icons/<domain>.png), never fetched from another host.
// A source without one shows its initials.
export const fav = (fid, cls = "") => { const f = FD[fid]; return `<span class="fav ${cls}" data-mono="${initials(f.name)}">${ownIcon(f.icon) ? `<img src="${esc(f.icon)}" alt="" onerror="this.parentNode.textContent=this.parentNode.dataset.mono">` : initials(f.name)}</span>`; };
export const BADIMG = new Set();
window.__gzImg = img => {
  BADIMG.add(img.getAttribute("src"));
  const alts = (img.dataset.alts || "").split("|").filter(u => u && !BADIMG.has(u));
  if (alts.length) { img.dataset.alts = alts.slice(1).join("|"); img.src = alts[0]; return; }
  img.closest(".thumb")?.classList.add("ph");
  img.remove();
};
// Always the same box: the app's copy of the headline image, or a gradient where there is none.
export const thumb = (src, cls = "", alts = []) => {
  const list = [src, ...alts].filter(u => ownImage(u) && !BADIMG.has(u));
  return list.length ? `<span class="thumb ${cls}"><img src="${esc(list[0])}" data-alts="${esc(list.slice(1).join("|"))}" alt="" loading="lazy" onerror="__gzImg(this)"></span>` : `<span class="thumb ph ${cls}" aria-hidden="true"></span>`;
};
// A story's picture: the server lists its pictured articles in the order that picks the title.
export const storyImgs = s => [...new Set((s.pics || []).map(id => s.arts.find(a => a.id === id)?.img).filter(Boolean))];
export const sThumb = (s, cls = "") => { const l = storyImgs(s); return thumb(l[0], cls, l.slice(1)); };
export const names = ids => ids.map(id => FD[id]?.name || id).join(", ");
// Short display names; feed titles like "World news | The Guardian" name the section first.
export const SHORT = { atlantic: "The Atlantic", guardianworld: "The Guardian", guardianprivacy: "The Guardian", epoch: "Epoch Times", wapo: "Washington Post", wsj: "WSJ", pbs: "PBS NewsHour", propublica: "ProPublica", groundnews: "Ground News", verge: "The Verge", register: "The Register", nro: "National Review", nyt: "NYT", tac: "American Conservative", bleeping: "BleepingComputer", cnet: "CNET", malwarebytes: "Malwarebytes" };
export const short = n => { const f = FEEDS.find(x => x.name === n); return (f && SHORT[f.id]) || n; };
export const linkOpen = (url, cls = "") => safeHref(url) ? `<a class="${cls}" href="${esc(safeHref(url))}" target="_blank" rel="noopener noreferrer">` : `<span class="${cls}">`;
export const linkClose = url => safeHref(url) ? "</a>" : "</span>";
export const outLink = (a, label, cls = "") => `${linkOpen(a.link, cls)}${label}${linkClose(a.link)}`;
// A verified excerpt can stop at a paragraph break inside speech. Hide only orphaned
// double quotes, pairing across the highlight without changing the stored line or offsets.
// Pairs: “…”, "…", „…“ (German), „…” (Polish), ”…” (Swedish), and a curly mark closed by a straight one or the reverse.
export function excerptParts(...parts) {
  const text = parts.join(""), open = [], hide = new Set();
  // close the nearest open mark of these kinds; marks opened after it were never closed
  const close = kinds => {
    const k = open.findLastIndex(o => kinds.includes(o.mark));
    if (k >= 0) for (const o of open.splice(k).slice(1)) hide.add(o.i);
    return k >= 0;
  };
  for (const { 0: mark, index: i } of text.matchAll(/[“”„"]/g)) {
    const before = text[i - 1] ?? " ", after = text[i + 1] ?? " ";
    const starts = /[\s([{—–/]/.test(before) && /\S/.test(after);
    if (mark === "„") open.push({ mark, i });
    else if (mark === "“") { if (!close("„")) open.push({ mark, i }); }
    else if (mark === "”") {
      if (close("“„”") || close('"')) continue;
      if (starts) open.push({ mark, i }); else hide.add(i);
    } else if (starts || (/[,:]/.test(before) && /\S/.test(after))) open.push({ mark, i });
    else if (close('"') || /\d/.test(before)) continue; // an inch mark, as in 6" pipe, stays
    else if (!close("“„")) hide.add(i);
  }
  for (const o of open) hide.add(o.i);
  if (!hide.size) return parts;
  let offset = 0;
  return parts.map(part => {
    const shown = part.replace(/[“”„"]/g, (mark, i) => hide.has(offset + i) ? "" : mark);
    offset += part.length;
    return shown;
  });
}
export const sourceExcerpt = text => excerptParts(text ?? "")[0];

// Article text mostly holds one paragraph per line, but some pages also break a line mid-sentence (around a link,
// say), so such a line runs on into the next. A long paragraph is broken after a few sentences, so a page that came
// without paragraphs isn't a wall: only at a full stop, outside a quotation, and not after a title, initial or
// abbreviation ("Mr.", "U.S.", "Nov.").
const MAX_SENTENCES = 4;
const SENTENCE_GAP = /(?<=\.["”’')\]]*)(?<!\.\.\.)(?<!\b(?:[A-Z]|[A-Za-z]\.[A-Za-z]|Mr|Mrs|Ms|Dr|Prof|Sen|Sens|Rep|Reps|Gov|Lt|Col|Sgt|Capt|Maj|Gen|Adm|Rev|Mt|Ft|St|vs|No|Inc|Corp|Co|Ltd|Jr|Sr|Ave|Calif|Fla|Mass|Mich|Ariz|Colo|Conn|Tenn|Jan|Feb|Mar|Apr|Aug|Sept?|Oct|Nov|Dec|approx)\.)\s+(?=["“‘'(]?[A-Z0-9])/;
const ENDED = /[.!?…:]["”’')\]]*$/, LEFT_OPEN = /(?:[,;]|\b(?:a|an|the|of|to|and|or|in|on|at|by|for|from|with|as|that|its|their))$/;
const CARRIES_ON = /^(?:[a-z](?![A-Z])|[,.;)](?:\s|$))/;  // a small letter (not "iPhone") or loose punctuation
const runsOn = (line, next) => !ENDED.test(line) && !/^[-•*] /.test(next) && (LEFT_OPEN.test(line) || CARRIES_ON.test(next));
const paragraphs = text => text.split(/\n+/).map(l => l.trim()).filter(Boolean).reduce((out, l) => {
  const last = out.at(-1);
  if (last && runsOn(last, l)) out[out.length - 1] += (/^[,.;)]/.test(l) ? "" : " ") + l;
  else out.push(l);
  return out;
}, []).flatMap(line => {
  const out = [];
  let held = [], quoted = 0;
  for (const s of line.split(SENTENCE_GAP)) {
    held.push(s);
    quoted += s.split("“").length - s.split("”").length;
    if (held.length >= MAX_SENTENCES && quoted <= 0) { out.push(held.join(" ")); held = []; }
  }
  return held.length ? [...out, held.join(" ")] : out;
});
export const articleText = (text, markup = esc, cls = "article") => `<div class="${cls}">${text ? paragraphs(text).map(p => `<p>${markup(p)}</p>`).join("") : "<p><em>No summary in the feed.</em></p>"}</div>`;
export const qLabel = { F: "full text", P: "partial", T: "teaser" };
export const qTone = { F: "green", P: "amber", T: "slate" };
export const qBadge = (q, fid, cls = "") => fid && q !== "F" && paywalled(fid) ? `<span class="badge-q t-violet ${cls}" data-tip="${esc("<b>Paywalled</b><span class='m'>Only a teaser is reachable. Not counted as low-quality text.</span>")}">Paywalled</span>` : `<span class="badge-q t-${qTone[q]} ${cls}" data-tip="${esc(`<b>${q === "F" ? "Full text" : q === "P" ? "Partial text" : "Teaser only"}</b>`)}">${q === "F" ? "Full text" : q === "P" ? "Partial" : "Teaser"}</span>`;
// in a list of headlines, only what isn't full text is marked, in a pill of one width so a column of them lines up
export const qNote = (q, fid) => q === "F" ? "" : qBadge(q, fid, "q-pill");
export const countPill = ids => `<span class="count" data-tip="${esc(`<b>${plural(ids.length, "feed")}</b><span class='m'>${esc(names(ids))}</span>`)}">${I("users")}${ids.length}</span>`;
export const kpi = (tone, icon, label, v, sub = "") => `<div class="kpi t-${tone}"><span>${I(icon)}${label}</span><b>${v}</b>${sub ? `<em>${sub}</em>` : ""}</div>`;
export const secHead = (tone, icon, title, meta = "", tools = "") => `<div class="sec-head t-${tone}"><span class="sec-ico">${I(icon)}</span><h2>${title}</h2>${meta ? `<span class="sec-meta">${meta}</span>` : ""}${tools}</div>`;
export const seg = (act, cur, opts, cls = "") => `<div class="seg ${cls}" role="group">${opts.map(([v, l]) => `<button type="button" data-act="${act}" data-val="${v}" aria-pressed="${String(cur) === String(v)}">${l}</button>`).join("")}</div>`;
export const modelName = () => S.provider !== "off" ? ((st.llm?.chat?.ok && st.llm.chat.model) || st.lastRun?.model || D.llm?.chat_name || "no model loaded") : "LLM off";
export const ftag = folder => `<span class="ftag t-${toneOf(folder)}">${esc(FM[folder].name)}</span>`;
export const noData = f => f.health !== "ok";
export function artTip(a) {
  const f = FD[a.f];
  return esc(`<b>${esc(f.name)}</b><span class="m">${fmt(a.time)} · ${esc(f.type)} · ${qLabel[a.q]}</span><span class="hq">${esc(a.h)}</span>`);
}
export function feedTip(f, s) {
  const a = s.arts.find(x => x.f === f.id);
  const cpf = s.arts.length ? copyOf(s)[f.id] : null;
  const state = a ? `Covered at ${fmt(a.time)}${cpf ? ` · same copy as ${esc(short(FD[cpf].name))}` : ""}` : f.health === "err" ? "No data: feed error" : f.health === "warn" ? "No data: feed is stale" : "Not covered";
  return esc(`<b>${esc(f.name)}</b><span class="m">${esc(f.type)} · ${esc(f.country)} · ${state}</span>${a ? `<span class="hq">${esc(a.h)}</span>` : ""}`);
}
// One square per feed; covered ones come first.
export function squares(s, list, label) {
  const cp = copyOf(s), rank = f => s.feeds.has(f.id) ? 0 : noData(f) ? 2 : 1;
  return `<div class="squares" role="img" aria-label="${esc(label)}">${[...list].sort((a, b) => rank(a) - rank(b)).map(f => `<i class="${s.feeds.has(f.id) ? (cp[f.id] ? "on cp" : "on") : noData(f) ? "nd" : ""}" data-tip="${feedTip(f, s)}"></i>`).join("")}</div>`;
}
// A story's count: outlets, each counted once, which is what ranks it. The full line also says how many feeds that
// came from when copies or a shared publisher make the two differ; the tip always explains it.
export const srcLine = (s, total, compact) => {
  const n = s.feeds.size, i = indep(s), copies = Object.keys(copyOf(s)).length, samePublisher = n - i - copies;
  const why = [copies ? `${copies} ${copies === 1 ? "feed ran" : "feeds ran"} a copy of another outlet's story` : "",
    samePublisher > 0 ? "Feeds from the same publisher count once" : ""].filter(Boolean).join(" · ") || "Each feed is a different outlet";
  const tip = `<b>${plural(i, "outlet")}</b><span class='m'>From ${n} of the ${total} feeds here · ${why}</span>`;
  return `<span class="ind" data-tip="${esc(tip)}"><b>${i}</b> ${i === 1 ? "outlet" : "outlets"}</span>${!compact && n !== i ? `<span> · from ${n} feeds</span>` : ""}`;
};
export const newSince = () => st.lastRun.at - 180;
export const changeOf = s => s.live > 0 ? { cls: "live", label: `+${s.live} live` } : s.first >= newSince() ? { cls: "", label: "New" } : null;
