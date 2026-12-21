// Settings view. Model fields reflect the llama.cpp servers.
import { api } from "../api.js";
import { refresh } from "../live.js";
import { articleText, ftag, kpi, sThumb, short } from "./common.js";
import { SORTS, cardHTML, readerTitle, summaryPanel } from "./digest.js";
import { OV_RANKS } from "./overview.js";
import { viewFolders } from "./folders.js";
import { boardHTML, loadServers } from "./servers.js";
import { loadModels, modelsCard } from "./models.js";
import { llamaCard, loadLlama } from "./builds.js";
import { alertOf, alerting } from "../alerts.js";
import { D, DEFAULTS, FD, FEEDS, FOLDERS, S, SM, cutoffOf, flushSettings, indep, isoMin, live, loadText, multi, nowMin, rankCmp, secPerArticle, showFacts, st, wordIn } from "../state.js";
import { $, CLOCK, I, durStr, esc, fmt, plural, span } from "../util.js";
import { modal, openModal } from "../modals.js";
import { renderView } from "./chrome.js";
import { toast } from "../ui.js";

/* ── settings ── */
export const ACCENTS = [["Amber", 32, 92], ["Ember", 12, 85], ["Signal", 150, 62], ["Ice", 200, 80], ["Violet", 262, 70], ["Newsprint", 40, 10]];
export const TONES = ["sky", "pink", "green", "amber", "violet", "teal", "indigo", "orange", "rose", "slate"];
export function estimate() {
  const q = live().filter(s => indep(s) >= cutoffOf(s.folder)).sort(rankCmp), take = q.slice(0, S.cap);
  const arts = take.reduce((n, s) => n + Math.min(s.feeds.size, 6), 0), per = secPerArticle();
  return `At <b>${S.cutoff}+ sources</b>, <b>${q.length}</b> of the stories qualify. A run extracts at most <b>${take.length}</b> of them, about <b>${arts}</b> articles${S.provider === "api_server" ? `, roughly <b>${(Math.round(arts * (S.trunc + 1500) / 1000) * 1000).toLocaleString("en-US")}</b> tokens before checks and summaries` : per ? `, roughly <b>${durStr(arts * per)}</b> of CPU time at the measured ${per.toFixed(1)} s per article` : `. Time per article is shown after the first extraction`}. Stories already extracted are read again only when their articles change.`;
}
// The model an API server runs: where article text goes, said before it is chosen and while it is in use
const API_GOES = {
  here: () => "It runs on this computer, so article text stays here.",
  network: a => `Article text is sent to <b>${esc(a.host)}</b> on your network.`,
  outside: a => `Article text is sent to <b>${esc(a.host)}</b> over the internet. That provider's terms decide what it keeps and what it charges.`,
};
const TOKEN_SAVED = "•••••••••••• saved";
// Remove and Undo beside a saved token; nothing changes until Save
export function toggleApiToken(btn) {
  const form = $("#apiForm"), input = form.elements.key, gone = !form.dataset.notoken;
  if (gone) form.dataset.notoken = "1"; else delete form.dataset.notoken;
  input.value = ""; input.placeholder = gone ? "Removed when you save" : TOKEN_SAVED;
  btn.textContent = gone ? "Undo" : "Remove";
}
export function editApi() {
  const a = st.servers?.api || {};
  openModal(`<div class="m-head"><h3>${a.ready ? "API server" : "Connect an API server"}</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><p style="margin:0 0 10px">Any server that works like OpenAI's: an online provider, or LM Studio, Ollama or similar on your own machine. Article text is sent to it.</p>
      <form id="apiForm">
        ${field("Address", `<input type="text" name="url" required maxlength="500" spellcheck="false" autocomplete="off" placeholder="http://127.0.0.1:1234/v1" value="${esc(a.url || "")}">`, "Usually ends in /v1, which is added if you leave it out.")}
        ${field("Model name", `<input type="text" name="model" required maxlength="200" spellcheck="false" autocomplete="off" value="${esc(a.model || "")}">`, "As the server lists it.")}
        ${field("Token", `<div class="api-token"><input type="password" name="key" maxlength="1000" autocomplete="new-password" aria-label="Token" placeholder="${a.token ? TOKEN_SAVED : "None"}">${a.token ? `<button type="button" class="btn ghost" data-act="apitoken">Remove</button>` : ""}</div>`)}
        <button type="submit" hidden></button></form><p class="api-err" id="apiErr" role="alert" hidden></p></div>
    <div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button class="btn primary" data-act="apisave">Save</button></div>`);
  setTimeout(() => $(a.ready ? '#apiForm [name="key"]' : '#apiForm [name="url"]')?.focus(), 30);
}
export async function saveApi() {
  const form = $("#apiForm"); if (!form?.reportValidity()) return;
  const f = new FormData(form), key = f.get("key") || (st.servers?.api?.token && !form.dataset.notoken ? null : "");
  const btn = $('[data-act="apisave"]'), err = $("#apiErr");
  btn.disabled = true; err.hidden = true;
  try {
    const a = await api.put("/api/chat-api", { url: f.get("url"), model: f.get("model"), key });
    st.servers = { ...st.servers, api: a };
    modal.close(); renderView(true);
    if (a.health.ok) toast("green", "check", `Connected to ${a.host}`);
    else toast("amber", "alert", `Saved, but the server isn't available: ${a.health.error}`);
    if (S.provider !== "api_server") $('[data-act="set"][data-k="provider"][data-val="api_server"]')?.click();
  } catch (e) { err.textContent = e.message.replace(/^PUT \S+: \d+ /, ""); err.hidden = false; btn.disabled = false; }
}
// Opens the form when no server is connected, or the question for one outside the network. False when neither.
export function confirmApi() {
  const a = st.servers?.api;
  if (!a?.ready) {
    editApi();
    return true;
  }
  if (a?.place !== "outside") return false;
  openModal(`<div class="m-head"><h3>Use ${esc(a.model)}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><p style="margin:0">${API_GOES.outside(a)} Grouping still happens on this computer.</p></div>
    <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-orange" data-act="setsure" data-k="provider" data-val="api_server">Send articles to ${esc(a.host)}</button></div>`);
  return true;
}
function providerField(d) {
  const a = d?.api, using = S.provider === "api_server", ready = !!a?.ready;
  const opts = [["local", "Built-in"], ["api_server", "API server"], ["off", "Off"]];
  const ctl = `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="set" data-k="provider" data-val="${v}" aria-pressed="${S.provider === v}"${v === "api_server" && !d ? " disabled" : ""}>${l}</button>`).join("")}</div>`;
  const hint = using ? "" : `When the model is off, articles are still grouped into stories.${d && !ready ? " An API server is any service that works like OpenAI's, online or on your own machine. Choose it to connect one." : ""}`;
  if (!using) return field("Model", ctl, hint);
  const h = a?.health, state = !h ? "Checking…" : h.ok ? "Connected" : `Not available${h.error ? `: ${h.error}` : ""}`;
  const used = st.lastRun?.stats, n = (used?.api_tokens_in || 0) + (used?.api_tokens_out || 0);
  return field("Model", ctl, a?.ready ? API_GOES[a.place](a) : "")
    + (ready ? field("API server", `<span><b>${esc(a.model)}</b> · <span class="${!h ? "" : h.ok ? "ok" : "err"}">${esc(state)}</span></span> <button type="button" class="btn sm ghost" data-act="apiedit">Edit</button>`, `${esc(a.host)} · ${a.token ? "with a token" : "no token"}`)
      : d ? field("API server", `<span class="err">Not connected</span> <button type="button" class="btn sm" data-act="apiedit">Connect</button>`, "Facts aren't extracted until one is connected.") : "")
    + field("Tokens per run", `<select data-set="apiTokens" aria-label="Tokens per run">${[100000, 250000, 500000, 1000000, 2000000, 0].map(v => `<option value="${v}"${S.apiTokens === v ? " selected" : ""}>${v ? v.toLocaleString("en-US") : "No limit"}</option>`).join("")}</select>`,
      `Past this, a run starts no more stories and leaves them for the next. The story being read is finished, so a run can go a little over.${n ? ` The last run used ${n.toLocaleString("en-US")}.` : ""}`);
}
const fieldId = label => `setting-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
export const field = (label, ctl, hint = "", labelTools = "") => {
  const id = fieldId(label);
  const lab = labelTools ? `<div class="lab"><span id="${id}">${label}</span>${labelTools}</div>` : `<span class="lab" id="${id}">${label}</span>`;
  return `<div class="field">${lab}<div class="ctl" role="group" aria-labelledby="${id}"${hint ? ` aria-describedby="${id}-help"` : ""}>${ctl}</div>${hint ? `<div class="hint" id="${id}-help">${hint}</div>` : ""}</div>`;
};
export const select = (k, opts) => `<select data-set="${k}">${opts.map(o => `<option ${String(S[k]) === String(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
export const SHOW = { minSources: v => `${v}+`, trunc: v => `${v} tok`, cutoff: v => `${v}+`, cap: v => `${v}/run`, sim: v => (+v).toFixed(3), glow: v => Math.round(v * 100) + "%", uiScale: v => `${v}%` };
// --p is how far along the value is: the track is drawn from it (styles.css), not left to the browser
export const rangeFill = (v, min, max) => `${Math.round((v - min) / (max - min) * 1000) / 10}%`;
export const range = (k, min, max, step, label) => `<div class="range"><input type="range" data-set="${k}"${label ? ` aria-labelledby="${fieldId(label)}" aria-describedby="${fieldId(label)}-help"` : ""} min="${min}" max="${max}" step="${step}" value="${S[k]}" style="--p:${rangeFill(S[k], min, max)}"><output data-out="${k}">${SHOW[k](S[k])}</output></div>`;
export const toggle = (k, label = "") => `<button class="switch" role="switch"${label ? ` aria-label="${esc(label)}"` : ""} aria-checked="${!!S[k]}" data-act="toggle" data-k="${k}"></button>`;
export const segSet = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="set" data-k="${k}" data-val="${v}" aria-pressed="${String(S[k]) === String(v)}">${l}</button>`).join("")}</div>`;
// A tab is a set of cards and a card is a set of rows (`field`), so a new setting is one more row or card.
export const card = (title, body, tools = "", cls = "") => `<section class="panel set-card ${cls}"><header><h3>${title}</h3>${tools}</header>${body}</section>`;
const nextFetch = () => D.nextRun ? fmt(isoMin(D.nextRun)) : "Manual runs";
const nextExtraction = () => {
  if (S.provider === "off") return "Model off";
  if (D.nextExtract) return fmt(isoMin(D.nextExtract));
  return S.extractEvery === "Every fetch" && D.nextRun ? "With the next fetch" : "Manual runs";
};
// A time in the server's zone (the one every time on the page is shown in), for a datetime-local input, and back
const zoneParts = ms => Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: CLOCK.tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date(ms)).map(p => [p.type, p.value]));
const asWall = ms => { const p = zoneParts(ms); return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`; };
export const toZoneInput = iso => asWall(Date.parse(iso));
export const fromZoneInput = v => { const t = Date.parse(`${v}:00Z`); return new Date(t - (Date.parse(`${asWall(t)}:00Z`) - t)).toISOString(); };
/* ── Appearance: the controls and the same reader components used in the digest ── */
const AP_OPTIONS = {
  theme: [["dark", "Dark"], ["light", "Light"], ["system", "System"]],
  readFont: [["sans", "Sans"], ["serif", "Serif"], ["mono", "Mono"]],
  uiFont: [["sans", "Inter"], ["system", "System"], ["mono", "Mono"]],
  headFont: [["serif", "Serif"], ["sans", "Sans"], ["mono", "Mono"]],
  readerSize: [["small", "Small"], ["standard", "Standard"], ["large", "Large"]],
  clock: [["24h", "24-hour"], ["12h", "12-hour"]],
  sideCollapsed: [[false, "Shown"], [true, "Hidden"]],
};
const apTabs = [["article", "Article"], ["summary", "Summary"], ["digest", "Digest"]];
const apTab = () => st.apTab || "article";
const sampleLabel = s => s ? "Sample: random story from your feed" : "Sample text, no stories loaded yet";
const sampleStory = () => SM[st.apStory]?.arts.length ? SM[st.apStory] : null;
function pickSample(list, skip) {
  const others = list.filter(s => s.id !== skip);
  // Prefer a story that can demonstrate both summary styles, when one is already loaded.
  const written = others.filter(s => showFacts(s) && s.facts.summary?.form === "written" && s.facts.summary.lines?.length);
  const pool = written.length ? written : others;
  st.apStory = pool[Math.floor(Math.random() * pool.length)]?.id ?? skip;
}
const sampleArticle = a => a.cut && !a.text ? `<div class="note" role="status">Loading article text…</div>` : articleText(a.text);
function sampleHTML(s) {
  if (!s) return `<p class="empty">${sampleLabel(s)}</p>`;
  const tab = apTab();
  if (tab === "digest") return `<div class="ap-sheet">${cardHTML(s, true)}</div>`;
  const a = s.lead.cut || s.lead.text ? s.lead : s.arts.find(x => x.cut || x.text) || s.lead;
  if (tab === "article" && a.cut) loadText([a]).then(ok => {
    const body = $("#ap-body");
    if (!body || sampleStory() !== s || apTab() !== "article") return;
    body.innerHTML = ok ? sampleArticle(a) : `<p class="note">Article text could not be loaded.</p>`;
  });
  return `<div class="ap-sheet ap-reading"><article class="reader">
    <div class="r-eyebrow">${ftag(s.folder)}</div>${readerTitle(tab === "article" ? a.h : s.title)}
    <div class="r-meta"><span>${esc(short(FD[a.f].name))}</span><span>${fmt(a.time)}</span></div>
    ${tab === "summary" ? summaryPanel(s, true) : `<div id="ap-body">${sampleArticle(a)}</div>`}
  </article></div>`;
}
function previewPanel() {
  const list = live();
  if (!sampleStory()) pickSample(list);
  const s = sampleStory(), cur = apTab();
  return `<section class="panel ap-preview"><header><h3>${I("eye")}Live preview</h3><button type="button" class="btn sm ghost" data-act="apshuffle"${list.length < 2 ? " disabled" : ""}>${I("shuffle")}Shuffle</button></header>
    <p class="note ap-sample-label"${s ? "" : " hidden"}>${sampleLabel(s)}</p>
    <div class="seg ap-tabs" role="tablist" aria-label="Live preview">${apTabs.map(([k, label]) => `<button type="button" role="tab" id="ap-tab-${k}" aria-controls="ap-stage" aria-selected="${k === cur}" tabindex="${k === cur ? 0 : -1}" data-act="aptab" data-val="${k}">${label}</button>`).join("")}</div>
    <div class="ap-stage" id="ap-stage" role="tabpanel" tabindex="0" aria-labelledby="ap-tab-${cur}">${sampleHTML(s)}</div></section>`;
}
export function updateSample(tab) {
  const stage = $("#ap-stage");
  if (!stage) return;
  if (tab === "shuffle") pickSample(live(), st.apStory);
  else if (tab) st.apTab = tab;
  if (tab && tab !== "shuffle") {
    document.querySelectorAll(".ap-tabs button").forEach(b => {
      const on = b.dataset.val === tab;
      b.setAttribute("aria-selected", on);
      b.tabIndex = on ? 0 : -1;
      if (on) b.focus({ preventScroll: true });
    });
    stage.setAttribute("aria-labelledby", `ap-tab-${tab}`);
  }
  const y = tab ? 0 : stage.scrollTop;
  stage.innerHTML = sampleHTML(sampleStory());
  stage.scrollTop = y;
}
// Brand accent is one control, even though it stores two values.
const apKeys = k => k === "accent" ? ["hue", "sat"] : [k];
const apChanged = k => apKeys(k).some(key => S[key] !== DEFAULTS[key]);
export function revertAppearance(k) {
  for (const key of apKeys(k)) S[key] = DEFAULTS[key];
}
export function updateAppearance(k) {
  const revert = $(`.ap-revert[data-k="${CSS.escape(k)}"]`);
  if (!revert) return;
  revert.hidden = !apChanged(k);
  const ctl = revert.closest(".field").querySelector(".ctl");
  const slider = ctl.querySelector('input[type="range"]');
  if (slider) {
    if (+slider.value !== S[k]) slider.value = S[k];
    slider.style.setProperty("--p", rangeFill(S[k], +slider.min, +slider.max));
    ctl.querySelector("output").textContent = SHOW[k](S[k]);
  } else {
    ctl.querySelectorAll("[aria-pressed]").forEach(b => b.setAttribute("aria-pressed", k === "accent"
      ? +b.dataset.h === S.hue && +b.dataset.s === S.sat : b.dataset.val === String(S[k])));
  }
  if (k === "clock" || (k === "summaryStyle" && apTab() === "summary")) updateSample();
}
const apField = (label, k, ctl, hint) => field(label, ctl, hint,
  `<button type="button" class="ap-revert" data-act="aprevert" data-k="${k}" title="Revert to default" aria-label="Revert ${label} to default"${apChanged(k) ? "" : " hidden"}>${I("refresh")}Revert</button>`);
const apRange = (label, k, min, max, step, hint) => apField(label, k, range(k, min, max, step, label), hint);
const apChoice = (label, k, hint, opts = AP_OPTIONS[k]) => apField(label, k, segSet(k, opts), hint);
/* ── Settings is one page: sections of rows, grouped by what you're trying to do. A search above them finds a row by
   its name or description. Rows for tuning the pipeline are marked Advanced and stay hidden until asked for. What you
   manage rather than set (folders, model servers, backups, lists of stories) opens as a page of its own. ── */
const adv = html => html.replace('<div class="field"', '<div class="field adv"');
const drill = (sub, label, hint, value = "", act = "setsub") => `<button type="button" class="field drill" data-act="${act}" ${act === "view" ? `data-v="${sub}"` : `data-val="${sub}"`}><span class="lab">${label}</span><span class="ctl"><span class="drill-v">${value}</span>${I("chevR")}</span>${hint ? `<span class="hint">${hint}</span>` : ""}</button>`;
const sec = (id, title, desc, body, extra = "", cls = "", lead = "") => `<section class="sp-sec" id="set-${id}" data-sec="${id}" aria-labelledby="set-${id}-h"><header class="sp-head"><h2 id="set-${id}-h">${title}</h2>${desc ? `<p>${desc}</p>` : ""}</header>${lead}<div class="panel sp-card ${cls}">${body}</div>${extra}</section>`;
// a panel shown in full under a section's settings, with an address of its own (#settings/servers)
const rich = (id, icon, title, body, meta = "", cls = "") => `<section class="panel sp-rich ${cls}" id="set-${id}"><header><h3>${I(icon)}${title}</h3>${meta}</header>${body}</section>`;
// Which articles runs send to the model: all of a story's at the cutoff, or (the trial limit) only those first seen
// from a time on
function extractFrom(d) {
  const on = !!d.extractSince;
  const ctl = `<div class="seg"><button type="button" data-act="trial" data-val="off" aria-pressed="${!on}">Every story</button><button type="button" data-act="trial" data-val="now" aria-pressed="${on}">New articles only</button></div>`
    + (on ? `<label class="trial-since"><span>Since</span><input type="datetime-local" id="trialSince" value="${toZoneInput(d.extractSince)}"></label>` : "");
  const hint = on ? `Runs read only articles first seen since <b>${fmt(isoMin(d.extractSince))}</b>${d.extractUntil ? ` and before <b>${fmt(isoMin(d.extractUntil))}</b>` : ""}. Older stories are still grouped and counted.`
    : "Runs extract facts from every story with enough sources, including ones already in your inbox.";
  return field("Extract from", ctl, hint);
}
const appearanceSec = () => sec("appearance", "Appearance", "",
  apChoice("Theme", "theme", "A dark or light background, or follow your system setting.")
  + apField("Brand accent", "accent", `<div class="swatches">${ACCENTS.map(([nm, h, s]) => `<button type="button" data-act="accent" data-h="${h}" data-s="${s}" aria-pressed="${S.hue === h && S.sat === s}" aria-label="${nm}" data-tip="${esc(`<b>${nm}</b>`)}" style="--c:hsl(${h} ${s}% 60%)"><i></i></button>`).join("")}</div>`, "The colour of the current page, buttons and focus.")
  + apRange("Glow", "glow", 0, 1.6, 0.1, "How brightly selected items, buttons and highlights glow.")
  + apChoice("Interface font", "uiFont", "Menus, buttons and labels.")
  + apChoice("Headline font", "headFont", "Story headlines and titles. Sans follows the interface font.")
  + apRange("Interface scale", "uiScale", 90, 120, 5, "Makes everything larger or smaller, without the browser's zoom.")
  + apChoice("Time format", "clock", "Times with AM and PM, or in 24-hour format.")
  + zoneField()
  + apChoice("List density", "listDensity", "Space around story and headline rows.", [["comfortable", "Comfortable"], ["compact", "Compact"]])
  + apChoice("Sidebar", "sideCollapsed", "Press [ to switch. A narrow window always shows icons only.", [[false, "Names"], [true, "Icons only"]]), "", "ap-controls");
const readingSec = () => sec("reading", "Reading", "",
  apChoice("Reading font", "readFont", "Inter, Source Serif 4 or JetBrains Mono, for article text and summaries.")
  + apChoice("Text size", "readerSize", "Reading text only; the rest of the app keeps its size.")
  + apChoice("Line spacing", "readLeading", "Space between lines of reading text.", [["tight", "Tight"], ["standard", "Standard"], ["airy", "Airy"]])
  + apChoice("Paragraph spacing", "paraGap", "Space between paragraphs and summary blocks.", [["compact", "Compact"], ["standard", "Standard"], ["roomy", "Roomy"]])
  + apChoice("Reader width", "readWidth", "The widest the reading column gets: 640, 940 or 1200 px.", [["narrow", "Narrow"], ["standard", "Standard"], ["wide", "Wide"]])
  + apChoice("Summary style", "summaryStyle", "Written: shortened and checked. Outlets' sentences: their own wording.", [["written", "Written"], ["lines", "Outlets' sentences"]]),
  `<div class="sp-extra">${previewPanel()}</div>`, "ap-controls");
const storiesSec = () => sec("stories", "Stories", "",
  field("Rolling window", segSet("window", [[48, "48 hours"], [72, "72 hours"]]), "How far back articles are shown and grouped.")
  + field("Minimum sources", range("minSources", 2, 10, 1, "Minimum sources"), "Outlets a story needs to be listed. Copies count once.")
  + field("Overview ranking", segSet("ovRank", OV_RANKS.map(r => [r[0], r[1]])), "How Overview orders the stories in each folder.")
  + field("Stories per folder", segSet("ovTop", [5, 10, 15, 20].map(n => [n, n])), "How many stories Overview shows for each folder.")
  + field("Digest order", `<select data-set="digestSort" aria-label="Digest order">${SORTS.map(([id, label]) => `<option value="${id}"${S.digestSort === id ? " selected" : ""}>${esc(label)}</option>`).join("")}</select>`, "How the Daily digest orders the stories in each folder.")
  + field("Story stale after", segSet("storyStaleAfter", [[24, "1 day"], [48, "2 days"], [72, "3 days"], [168, "1 week"]]), "A story with no new outlet for this long fades in Overview.")
  + adv(field("Similarity threshold", range("sim", 0.85, 0.99, 0.002, "Similarity threshold"), "How alike an article must be to join a story. Higher groups fewer together."))
  + adv(field("Name and time check", toggle("sanity", "Name and time check"), "Needs a shared name and 36 hours or less between articles."))
  + adv(drill("grouping", "Grouping reports", "Groups readers flagged as wrong, over the last 30 days.")));
const chips = (list, act, label) => list.map(w => `<span class="chip plain">${esc(w)}<small>${storiesWith(w)}</small><button data-act="${act}" data-w="${esc(w)}" aria-label="${label} ${esc(w)}">${I("x")}</button></span>`).join("");
const storiesWith = w => { const k = multi().filter(s => wordIn(w, s)).length; return k ? ` · ${k}` : ""; };
// a story in one of the lists: its picture, headline and coverage open it; the button beside it acts on it
const storyLine = (s, act, label, icon = "x") => `<li><button type="button" class="fl-story" data-act="story" data-id="${s.id}">${sThumb(s, "fl-thumb")}<span class="fl-txt"><b>${esc(s.title)}</b><small>${indep(s)} outlets · ${plural(s.arts.length, "article")} · updated ${span(nowMin() - s.last)} ago${alertOf(s) ? ` · <span class="fl-word">“${esc(alertOf(s))}”</span>` : ""}</small></span><span class="fl-go">${I("chevR")}</span></button><button type="button" class="icon-btn ghost sm" data-act="${act}" data-id="${s.id}" aria-label="${label}: ${esc(s.title)}" data-tip="${esc(`<b>${label}</b>`)}">${I(icon)}</button></li>`;
const mutedStories = () => S.muteStories.map(id => SM[id]).filter(s => s?.arts.length);
function alertsSec() {
  const perm = "Notification" in window ? Notification.permission : "unsupported", hits = alerting().length, muted = mutedStories().length;
  return sec("alerts", "Alerts & muting", "",
    field("Watch for", `<div class="mute-box">${chips(S.alerts, "unalert", "Stop watching")}<input id="alertIn" placeholder="${S.alerts.length ? "Add a word or phrase" : "Add a word or phrase, e.g. Fed"}" aria-label="Watch for a word or phrase"></div>`, "Whole words in a story's headlines. The number is how many listed stories match now.")
    + field("Outlets needed", segSet("alertMin", [2, 3, 5, 8].map(v => [v, `${v}+`])), "A matching story alerts once this many independent outlets carry it.")
    + field("Desktop notifications", `<button class="switch" role="switch" aria-checked="${!!S.alertDesktop}" data-act="alertdesk" aria-label="Desktop notifications"></button>${perm === "denied" ? `<span class="tag sp-bad">Blocked by the browser</span>` : ""}`, "While this page is open in the background. Alerts always go to the bell.")
    + drill("matches", "Stories matching your alerts", "", hits ? plural(hits, "story", "stories") : "None")
    + field("Muted words", `<div class="mute-box">${chips(S.mute, "unmute", "Unmute")}<input id="muteIn" placeholder="${S.mute.length ? "Add a word or phrase" : "Add a word or phrase, e.g. GTA"}" aria-label="Mute a word or phrase"></div>`, "Stories with it in a headline. The number is how many listed stories it mutes now.")
    + field("Muted stories show as", segSet("muteMode", [["fold", "One folded line"], ["hide", "Nothing"]]), "Folded: a line at the end of each list opens them. Muted stories still count everywhere.")
    + drill("muted", "Muted stories", "Mute one story from its page in the Digest.", muted ? plural(muted, "story", "stories") : "None")
    + drill("saved", "Followed stories", "Listed in Saved, with what changed since you followed each.", S.follow.length ? plural(S.follow.length, "story", "stories") : "None", "view"));
}
// A fetching limit: "Default" is whatever the server's config says, shown beside it.
const limit = (label, k, values, show = v => v, hint = "") => field(label, `<select data-set="${k}" aria-label="${label}">${[0, ...values].map(v => `<option value="${v}" ${S[k] === v ? "selected" : ""}>${v ? show(v) : `Default · ${show(D.fetchDefaults?.[k] ?? "–")}`}</option>`).join("")}</select>`, hint);
const seconds = v => `${v} s`;
const sourcesSec = () => sec("sources", "Sources & fetching", "",
  drill("folders", "Folders", "Names, colours, order, and which sources are in each.", `${plural(FOLDERS.length, "folder")} · ${plural(FEEDS.length, "source")}`)
  + field("Next fetch", `<span>${esc(nextFetch())}</span>`)
  + field("Fetch feeds", select("schedule", ["Every 30 min", "Hourly", "Every 3 hours"]), "A folder or a single source can have its own schedule.")
  + field("Mark a source stale after", segSet("staleAfter", [[24, "1 day"], [48, "2 days"], [168, "7 days"], [336, "14 days"]]), "No new articles for this long. Applies from each source's next fetch.")
  + field("Full text", segSet("fulltext", [["own", "Open article pages"], ["feed", "Feed only"]]), "Feed only uses what the feed sends and never opens article pages.")
  + field("Headline pictures", toggle("headlineImages", "Headline pictures"), "Off: no new pictures are fetched. Those already stored stay while their articles are shown.")
  + adv(limit("Request timeout", "fetchTimeout", [10, 20, 30, 60], seconds))
  + adv(limit("Feeds at once", "fetchTotal", [4, 8, 16]))
  + adv(limit("Feeds at once per site", "fetchPerHost", [1, 2, 4]))
  + adv(limit("Pause per site", "fetchGap", [1, 2, 5, 10], seconds, "The least time between two article or picture requests to one site."))
  + adv(limit("Article pages per run", "fetchPages", [100, 300, 600, 1200], undefined, "Any left over wait for the next run."))
  + adv(limit("Pictures per run", "fetchImages", [100, 300, 600, 1200]))
  + adv(field("Junk text check", segSet("furnitureDays", [[7, "7 days"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "Pages that open with a menu or headline list get the feed's summary instead. How far back to compare.")));
function modelSec() {
  if (!st.servers) loadServers();
  const d = st.servers, chat = d?.services.find(s => s.id === "chat");
  if (!st.models) loadModels();
  if (!st.llama) loadLlama();
  const cfg = id => d?.services.find(s => s.id === id)?.config;
  const frozen = (title, c) => `<div class="frz"><h4>${title}</h4><dl>${Object.entries(c || {}).map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(String(v))}</dd></div>`).join("")}</dl></div>`;
  const panels = `<div class="sp-extra sp-rich-list">
      ${rich("servers", "server", "Model servers", boardHTML(), "", "srv-card")}
      ${rich("models", "layers", "Model files", modelsCard(), "", "mf-card")}
      ${rich("llama", "stack", "llama.cpp build", llamaCard(), "", "mf-card")}
      ${S.developerTools ? rich("diagnostics", "terminal", "Started with", `<p class="note frz-note">Fixed in <code>config/models.toml</code> on the server. They can't be changed here.</p>
        <div class="frz-grid">${frozen("Chat", cfg("chat"))}${frozen("Embedding", cfg("embed"))}</div><p class="note">Embedding model: <code>${esc(D.llm?.embed_name || "–")}</code></p>`) : ""}</div>`;
  return sec("model", "Model & facts", "",
    providerField(d)
    + (d ? extractFrom(d) : "")
    + field("Next extraction", `<span>${esc(nextExtraction())}</span>`)
    + field("Extract facts", select("extractEvery", ["Every fetch", "Hourly", "Every 3 hours", "Every 6 hours", "Twice a day"]), "Run now fetches and extracts straight away.")
    + field("Importance cutoff", range("cutoff", 2, 8, 1, "Importance cutoff"), "Sources a story needs before its facts are extracted.")
    + field("Stories per run", range("cap", 1, 30, 1, "Stories per run"), "The most stories one run reads. The rest wait for the next.")
    + `<div class="est" id="est">${estimate()}</div>`
    + (d?.managed && S.provider !== "api_server" ? field("Chat server", segSet("chatServer", [["always", "Always on"], ["runs", "Only for runs"]]), "Stopped between runs to free memory; started about 4 minutes before an extracting run.") : "")
    + adv(field("Input truncation", range("trunc", 500, 2000, 250, "Input truncation"), "How much of each article the model reads."))
    + adv(field("Quote matching", select("gate", ["normalized", "strict"]), "Normalized ignores quote style, case and spacing."))
    + adv(field("Show dropped facts", toggle("showDropped", "Show dropped facts"), "Lists the facts that failed the check.")), panels);
}

// Grouping reports: over the last 30 days, how many matched groups on the pages readers flagged. A report changes
// nothing by itself; it is a count to look at before any change to the grouping.
export async function loadGroupHealth() {
  try { st.groupHealth = await api.get("/api/groups/health"); } catch (e) { st.groupHealth = { error: e.message }; }
  const el = $("#group-health"); if (el) el.innerHTML = groupHealthBody();
}
function groupHealthBody() {
  const h = st.groupHealth;
  if (!h) return `<p class="note">Loading…</p>`;
  if (h.error) return `<p class="note" role="alert">The figures could not be read. ${esc(h.error)}</p>`;
  const share = h.groups_shown ? ` (${Math.round(100 * h.groups_reported / h.groups_shown)}%)` : "";
  return `<p class="gh-figs"><b>${h.groups_reported}</b> of <b>${h.groups_shown}</b> matched groups on the pages were reported${share}, in the last ${h.days} days.</p>
    <ul class="gh-reasons" aria-label="Reports by reason">${h.reasons.map(r => `<li><span>${esc(r.label)}</span><b>${r.n}</b></li>`).join("")}</ul>
    <p class="note">${h.reports_total} report${h.reports_total === 1 ? "" : "s"} in total. Reports are kept; they change no grouping.</p>`;
}
/* ── time zone: every time on the page is shown in it. The page reloads once the choice is saved (CLOCK is set at load). ── */
const zoneNow = z => new Intl.DateTimeFormat("en-US", { timeZone: z || D.tzName, hour: "numeric", minute: "2-digit", hour12: S.clock === "12h", timeZoneName: "short" }).format(new Date());
export const zoneField = () => {
  const cur = S.displayTz || "";
  const all = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
  const names = [...new Set([...all, ...(cur ? [cur] : [])])].sort();
  return field("Time zone",
    `<select data-setting="displayTz" aria-label="Time zone">
       <option value=""${cur ? "" : " selected"}>Server setting (${esc(D.tzName)})</option>
       ${names.map(z => `<option value="${esc(z)}"${z === cur ? " selected" : ""}>${esc(z.replaceAll("_", " "))}</option>`).join("")}
     </select> <span class="note" data-zone-now>${esc(zoneNow(cur))}</span>`,
    "Every time in the app is shown in this zone.");
};
/* ── backups: copies of the database, on a schedule, into a folder you choose (gz/backups.py) ── */
const bkWhen = iso => new Intl.DateTimeFormat("en-GB", { timeZone: D.tzName, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: S.clock === "12h" ? "h12" : "h23" }).format(new Date(iso));
const SUM = { ok: "checksum OK", missing: "no checksum", bad: "checksum does not match" };
let backupsBusy = false;
export async function loadBackups() {
  if (backupsBusy) return;
  backupsBusy = true;
  try { st.backups = await api.get("/api/backups"); } catch (e) { st.backups = { fetchError: e.message }; }
  backupsBusy = false;
  const el = $("#backups-card"); if (el) el.innerHTML = backupsBody();
  const row = $("#bk-drill"); if (row) row.innerHTML = backupLine();
}
export async function backupNow() {
  const btn = $("#backup-now"); if (btn) btn.disabled = true;
  try {
    await flushSettings();
    const r = await api.post("/api/backups");
    if (r.ok) toast("slate", "check", `Copy made: ${r.file}, ${bytes(r.bytes)}.`);
    else toast("rose", "alert", `The copy failed. ${r.error}`);
  } catch (e) { toast("rose", "alert", `The copy failed. ${e.message}`); }
  await loadBackups();
}
function backupsBody() {
  const b = st.backups;
  if (!b) return `<p class="note">Checking the folder…</p>`;
  if (b.fetchError) return `<p class="bk-warn" role="alert">The backup status could not be read. ${esc(b.fetchError)}</p>`;
  const last = b.last;
  const lastLine = !last ? `<b>None yet</b>`
    : last.ok ? `<b>${esc(bkWhen(last.at))}</b><span class="bk-meta">${esc(last.file)} · ${bytes(last.bytes)}${last.scheduled ? "" : " · made by hand"}</span>`
    : `<b class="bk-err">Failed ${esc(bkWhen(last.at))}</b><span class="bk-meta bk-err">${esc(last.error)}</span>`;
  const nextLine = !b.next ? `<b>Off</b><span class="bk-meta">Copies are made by hand.</span>`
    : b.feeds === false ? `<b>Waiting</b><span class="bk-meta">Copies start once the database has feeds.</span>`
    : `<b>${esc(bkWhen(b.next))}</b>`;
  const checked = b.checkedCount ?? b.count ?? 0, keep = +S.backupKeep;
  const over = checked > keep ? checked + 1 - keep : 0;
  const warn = b.error ? `<p class="bk-warn" role="alert">This folder can't be written to: ${esc(b.error)}</p>` : "";
  const item = (label, hint, ctl, cls = "") => `<div class="bk-item${cls ? ` ${cls}` : ""}"><div class="bk-lab"><span>${label}</span><small>${hint}</small></div><div class="bk-ctl">${ctl}</div></div>`;
  const copies = !b.copies?.length ? `<p class="note">No copies in this folder yet.</p>`
    : `<ul class="bk-list" aria-label="Copies in this folder"><li class="bk-head"><span>When</span><span>Size</span><span>Check</span></li>${b.copies.slice(0, 8).map(c => `<li><span>${esc(bkWhen(c.at))}</span><span>${bytes(c.bytes)}</span><span class="bk-pill bk-${c.checksum}">${SUM[c.checksum] || c.checksum}</span></li>`).join("")}</ul>`
      + (b.copies.length > 8 ? `<p class="note">${b.copies.length - 8} older ${b.copies.length - 8 === 1 ? "copy" : "copies"} not shown.</p>` : "");
  return `<div class="bk">
    <div class="bk-summary" role="status">
      <div class="bk-stat"><span class="bk-kicker">Last copy</span>${lastLine}</div>
      <div class="bk-stat"><span class="bk-kicker">Next copy</span>${nextLine}</div>
      <button type="button" class="btn bk-now" id="backup-now" data-act="backupnow">${I("download")}Back up now</button>
    </div>
    ${warn}
    <div class="bk-grid">
      ${item("Schedule", "A copy missed while the app was off is made at start.", segSet("backupEvery", [["Off", "Off"], ["Daily", "Every day"], ["Weekly", "Mondays"]]))}
      ${item("Time", "Local time, in the time zone above.", `<input class="bk-input bk-time" type="time" data-setting="backupAt" value="${esc(S.backupAt)}" aria-label="Time of the copy">`)}
      ${item("Copies kept", `At the limit, a new backup replaces the oldest checked copy.${over > 0 ? ` <b class="bk-prune">The next backup deletes the ${over} oldest checked copies.</b>` : ""}`, segSet("backupKeep", [[7, "7"], [14, "14"], [30, "30"], [90, "90"]]) + `<input class="bk-input bk-keep" type="number" min="1" max="365" step="1" inputmode="numeric" data-setting="backupKeep" value="${[7, 14, 30, 90].includes(+S.backupKeep) ? "" : esc(S.backupKeep)}" placeholder="Other" aria-label="Number of copies to keep, if not one of these"${[7, 14, 30, 90].includes(+S.backupKeep) ? "" : ` aria-pressed="true"`}>`)}
      ${item("Folder", "Empty uses data/backups. A relative path starts from the app's folder.", `<input class="bk-input" type="text" data-setting="backupDir" value="${esc(S.backupDir)}" placeholder="${esc(b.default)}" spellcheck="false" aria-label="Folder for copies">`, "bk-wide")}
    </div>
    <h4 class="bk-sub">Copies in this folder</h4>
    ${b.copies?.length ? `<p class="note">Together they take ${bytes(b.totalBytes)}.</p>` : ""}
    ${copies}
    <p class="note">A copy holds the articles, settings and sources. Pictures and icons are not in it.</p>
  </div>`;
}
const fileButton = (id, accept) => `<label class="btn">${I("upload")}Choose file<input type="file" id="${id}" accept="${accept}" hidden></label>`;
const download = (act, label) => `<button class="btn" data-act="${act}">${I("download")}${label}</button>`;
/* ── storage: measured by the server each time the Data tab is opened ── */
const bytes = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(n < 1e7 ? 1 : 0)} MB` : `${Math.ceil(n / 1e3)} kB`;
const STORED = {
  db: v => bytes(v.db_bytes),
  pictures: v => bytes(v.picture_bytes),
  pictureCount: v => `${v.pictures.toLocaleString("en-US")} headline ${v.pictures === 1 ? "picture" : "pictures"}`,
  articles: v => v.articles.toLocaleString("en-US"),
  saved: v => `${v.saved.toLocaleString("en-US")} saved`,
  oldest: v => v.oldest ? new Date(v.oldest).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: D.tzName }) : "–",
};
const stored = k => !st.storage ? "…" : st.storage.error ? "unavailable" : STORED[k](st.storage);
let measuring = false;
async function loadStorage() {
  if (measuring) return;
  measuring = true;
  try { st.storage = await api.get("/api/storage"); } catch (e) { st.storage = { error: e.message }; }
  measuring = false;
  // filled in where they stand: a redraw would take the keyboard off whatever has it
  document.querySelectorAll("[data-store]").forEach(el => { el.textContent = stored(el.dataset.store); });
}
const dataSec = () => {
  if (!st.storage) loadStorage();
  if (!st.backups) loadBackups();
  // what's stored, as tiles; filled in when the server has measured it
  const v = k => `<span data-store="${k}">${esc(stored(k))}</span>`;
  const tiles = `<div class="kpis sp-tiles">${kpi("indigo", "server", "Database", v("db"), "everything but pictures")}${kpi("sky", "columns", "Pictures", v("pictures"), v("pictureCount"))}${kpi("green", "book", "Articles", v("articles"), v("saved"))}${kpi("amber", "clock", "Oldest article", v("oldest"), "kept until deleted below")}</div>`;
  const backups = `<div class="sp-extra sp-rich-list">${rich("backups", "shield", "Backups", `<div id="backups-card">${backupsBody()}</div>`, `<span class="pmeta" id="bk-drill">${backupLine()}</span>`)}</div>`;
  return sec("data", "Data & backups", "",
    field("Keep saved articles", toggle("keepSaved", "Keep saved articles"), "Off: bookmarks leave Saved once they're older than the rolling window.")
    + field("Delete old articles", segSet("deleteAfter", [[0, "Never"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "Deleted for good at the next fetch, with run history that old. Bookmarked stories, each source's latest article and the latest runs stay.")
    + field("Import sources", fileButton("opmlIn", ".opml,.xml,text/xml"), "An OPML file from another reader. Adds sources and folders and skips duplicates.")
    + field("Export sources", download("exportopml", "Export OPML"), "Sources in their folders, for another reader.")
    + field("Export settings", download("export", "Export JSON"), "Settings, folders, sources and bookmarks with their text.")
    + field("Restore", fileButton("restoreIn", ".json,application/json"), "Takes a JSON export. You see what would change before anything does.")
    + field("Database copy", download("dbcopy", "Download copy"), "Everything but pictures. The README says how to restore it.")
    + field("Developer tools", toggle("developerTools", "Developer tools"), "Model speed figures, server logs and extra checks.")
    + field("Reset settings", `<button class="btn" data-act="reset">${I("refresh")}Reset</button>`, "Puts every setting back to its default."), backups, "", tiles);
};
// the Backups row: when the last copy was made
const backupLine = () => { const b = st.backups; if (!b) return "…"; if (b.fetchError) return "Unavailable"; const l = b.last; return !l ? "No copies yet" : l.ok ? `Last copy ${esc(bkWhen(l.at))}` : `<span class="sp-bad">Last copy failed</span>`; };

/* sub-pages */
function listPage(rows, empty) { return rows.length ? `<ul class="fl-list panel sp-list">${rows.join("")}</ul>` : `<p class="sv-empty">${empty}</p>`; }
const matchesSub = () => listPage(alerting().map(s => storyLine(s, "mutestory", "Mute this story", "mute")),
  S.alerts.length ? `No listed story with ${S.alertMin}+ outlets matches yet.` : "Add a word or phrase under Watch for, and the stories that match it are listed here.");
const mutedSub = () => listPage(mutedStories().map(s => storyLine(s, "unmutestory", "Unmute")), "Mute one story from its page in the Digest.");
const groupingSub = () => { if (!st.groupHealth) loadGroupHealth(); return `<section class="panel"><header><h3>Over the last 30 days</h3><button type="button" class="btn sm ghost" data-act="grouphealth">Refresh</button></header><div id="group-health">${groupHealthBody()}</div></section>`; };

const SECTIONS = [["appearance", "Appearance", appearanceSec], ["reading", "Reading", readingSec], ["stories", "Stories", storiesSec], ["alerts", "Alerts & muting", alertsSec], ["sources", "Sources & fetching", sourcesSec], ["model", "Model & facts", modelSec], ["data", "Data & backups", dataSec]];
const SUBS = {
  folders: ["Folders", "sources", () => viewFolders()], muted: ["Muted stories", "alerts", mutedSub], matches: ["Stories matching your alerts", "alerts", matchesSub],
  grouping: ["Grouping reports", "stories", groupingSub],
};
// panels shown in full on the page, each with an address of its own, and the section they're in
const PANELS = { servers: ["Model servers", "model"], models: ["Model files", "model"], diagnostics: ["Started with", "model"], backups: ["Backups", "data"] };
// the old tabs' addresses land on the section that took their settings
const ALIAS = { extraction: "model", fetcher: "sources", clustering: "stories", filters: "alerts", mute: "alerts" };
export const settingPlace = id => ALIAS[id] || id;
export const SETTING_TABS = [...SECTIONS.map(([id, name]) => ({ id, name })), ...Object.entries({ ...SUBS, ...PANELS }).map(([id, [name]]) => ({ id, name }))];
export const isSettingSub = id => !!SUBS[id];
export function viewSettings() {
  const sub = SUBS[st.setTab];
  if (sub) return `<div class="sp-subpage"><nav class="sp-crumb"><button type="button" class="btn ghost sm" data-act="setsub" data-val="${sub[1]}">${I("back")}Settings</button><span>${esc(SECTIONS.find(x => x[0] === sub[1])[1])}</span></nav><h2 class="sp-title">${sub[0]}</h2>${sub[2]()}</div>`;
  if (st.setAdv === undefined) st.setAdv = localStorage.getItem("gz-set-adv") === "1";
  const cur = SECTIONS.some(x => x[0] === st.setTab) ? st.setTab : PANELS[st.setTab]?.[1] || "appearance";
  return `<div class="sp${st.setAdv ? " adv-on" : ""}"><div class="sp-main">
      <div class="sp-tools"><label class="search-box">${I("search")}<input type="search" id="setSearch" placeholder="Find a setting" value="${esc(st.setQ || "")}" aria-label="Find a setting" autocomplete="off"></label>
        <span class="sp-adv"><button class="switch" role="switch" id="setAdv" aria-checked="${!!st.setAdv}" data-act="setadv" aria-labelledby="setAdvL"></button><span id="setAdvL">Advanced</span></span></div>
      <p class="sv-empty sp-none" hidden>${I("search")}No setting matches.</p>
      ${SECTIONS.map(([, , body]) => body()).join("")}
    </div>
    <nav class="sp-toc" aria-label="On this page"><h4>On this page</h4>${SECTIONS.map(([id, name]) => `<a href="#settings/${id}" data-act="setjump" data-val="${id}"${id === cur ? ' aria-current="true"' : ""}>${name}</a>`).join("")}</nav></div>`;
}
// After drawing: the search's matches, the section asked for, and the "On this page" mark following the scroll
export function afterSettings() {
  if (isSettingSub(st.setTab)) return;
  filterSettings(st.setQ || "");
  if (st.setJump) { st.setJump = false; const s = $(`#set-${st.setTab}`); if (s && st.setTab !== "appearance") s.scrollIntoView({ block: "start" }); else $("#view").scrollTop = 0; }
}
export function filterSettings(q) {
  st.setQ = q;
  const sp = $(".sp"); if (!sp) return;
  q = q.trim().toLowerCase();
  sp.classList.toggle("searching", !!q);
  let any = false;
  sp.querySelectorAll(".sp-sec").forEach(sec => {
    const inTitle = q && sec.querySelector("h2").textContent.toLowerCase().includes(q);
    let n = 0;
    sec.querySelectorAll(".sp-card > .field, .sp-card > .est").forEach(f => {
      const text = `${f.querySelector(".lab")?.textContent || ""} ${f.querySelector(".hint")?.textContent || ""}`.toLowerCase();
      const hit = !q || inTitle || (!f.classList.contains("est") && text.includes(q));
      f.hidden = !hit;
      if (hit) n++;
    });
    sec.hidden = !!q && !n;
    if (!sec.hidden) any = true;
  });
  sp.querySelector(".sp-none").hidden = any;
}
// the section at the top of the page, marked in "On this page"
export function settingsScrolled() {
  const v = $("#view"), secs = [...document.querySelectorAll(".sp-sec:not([hidden])")];
  if (!secs.length) return null;
  const top = v.getBoundingClientRect().top + 90;
  let cur = secs[0];
  for (const s of secs) if (s.getBoundingClientRect().top <= top) cur = s;
  if (v.scrollTop + v.clientHeight >= v.scrollHeight - 4) cur = secs.at(-1);
  document.querySelectorAll(".sp-toc a").forEach(a => a.dataset.val === cur.dataset.sec ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current"));
  return cur.dataset.sec;
}
export function applySettings() {
  const root = document.documentElement;
  const theme = S.theme === "system" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : S.theme;
  root.dataset.theme = theme;
  root.dataset.readerSize = S.readerSize;
  root.dataset.readFont = S.readFont;
  root.dataset.readLeading = S.readLeading;
  root.dataset.readWidth = S.readWidth;
  root.dataset.paraGap = S.paraGap;
  root.dataset.listDensity = S.listDensity;
  root.dataset.uiFont = S.uiFont;
  root.dataset.headFont = S.headFont;
  root.style.setProperty("--ui-scale", S.uiScale / 100);
  root.style.setProperty("--hue", S.hue); root.style.setProperty("--acc-s", S.sat + "%");
  root.style.setProperty("--glow", S.glow);
  $('meta[name="theme-color"]').content = theme === "light" ? "#f5f2ea" : "#000000";
}
