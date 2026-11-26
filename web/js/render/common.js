// Split mechanically from demo/app.js. Behaviour unchanged.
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
export const qLabel = { F: "full text", P: "partial", T: "teaser" };
export const qTone = { F: "green", P: "amber", T: "slate" };
export const qBadge = (q, fid) => fid && q !== "F" && paywalled(fid) ? `<span class="badge-q t-violet" data-tip="${esc("<b>Paywalled</b><span class='m'>Only a teaser is reachable. Not counted as low-quality text.</span>")}">PAYWALL</span>` : `<span class="badge-q t-${qTone[q]}" data-tip="${esc(`<b>${q === "F" ? "Full text" : q === "P" ? "Partial text" : "Teaser only"}</b>`)}">${q === "F" ? "FULL" : q === "P" ? "PART" : "TEASE"}</span>`;
/* mark a figure's value only where the source text has exactly it, never inside a longer word or number */
export function markExact(text, value) {
  if (!value) return esc(text);
  const rx = new RegExp(`(?<![\\p{L}\\p{N}]|\\p{N}[.,])${value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\p{L}\\p{N}]|[.,]\\p{N})`, "u");
  const m = rx.exec(text);
  return m ? esc(text.slice(0, m.index)) + `<mark class="val">${esc(m[0])}</mark>` + esc(text.slice(m.index + m[0].length)) : esc(text);
}
export const countPill = ids => `<span class="count" data-tip="${esc(`<b>${plural(ids.length, "source")}</b><span class='m'>${esc(names(ids))}</span>`)}">${I("users")}${ids.length}</span>`;
export const kpi = (tone, icon, label, v, sub = "") => `<div class="kpi t-${tone}"><span>${I(icon)}${label}</span><b>${v}</b>${sub ? `<em>${sub}</em>` : ""}</div>`;
export const secHead = (tone, icon, title, meta = "", tools = "") => `<div class="sec-head t-${tone}"><span class="sec-ico">${I(icon)}</span><h2>${title}</h2>${meta ? `<span class="sec-meta">${meta}</span>` : ""}${tools}</div>`;
export const seg = (act, cur, opts, cls = "") => `<div class="seg ${cls}" role="group">${opts.map(([v, l]) => `<button type="button" data-act="${act}" data-val="${v}" aria-pressed="${String(cur) === String(v)}">${l}</button>`).join("")}</div>`;
export const modelName = () => S.provider === "local" ? ((st.llm?.chat?.ok && st.llm.chat.model) || st.lastRun?.model || D.llm?.chat_name || "no model loaded") : "LLM off";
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
// One square per source; covered ones come first.
export function squares(s, list, label) {
  const cp = copyOf(s), rank = f => s.feeds.has(f.id) ? 0 : noData(f) ? 2 : 1;
  return `<div class="squares" role="img" aria-label="${esc(label)}">${[...list].sort((a, b) => rank(a) - rank(b)).map(f => `<i class="${s.feeds.has(f.id) ? (cp[f.id] ? "on cp" : "on") : noData(f) ? "nd" : ""}" data-tip="${feedTip(f, s)}"></i>`).join("")}</div>`;
}
// The full line always says how many are independent, so no story's header looks to be missing it; the compact
// one on a card only when some outlet ran a copy.
export const srcLine = (s, total, compact) => {
  const n = s.feeds.size, i = indep(s), c = n - i;
  const why = c ? `${c} ${c === 1 ? "outlet ran" : "outlets ran"} a copy of another source's story` : "No copies of another source's story found";
  return `<b>${n}</b>/${total}${compact ? "" : " sources"}${c || (!compact && n > 1) ? ` · <span class="ind" data-tip="${esc(`<b>${i} independent</b><span class='m'>${why}</span>`)}">${i} ${compact ? "indep." : "independent"}</span>` : compact ? " sources" : ""}`;
};
export const newSince = () => st.lastRun.at - 180;
export const changeOf = s => s.live > 0 ? { cls: "live", label: `+${s.live} live` } : s.first >= newSince() ? { cls: "", label: "New" } : null;
