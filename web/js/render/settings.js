// Settings view. Model fields reflect the llama.cpp servers.
import { api } from "../api.js";
import { backTo } from "../live.js";
import { articleText, ftag, kpi, sThumb, short } from "./common.js";
import { SORTS, cardHTML, readerTitle, summaryPanel } from "./digest.js";
import { OV_RANKS } from "./overview.js";
import { viewFolders } from "./folders.js";
import { manageLine, modelTiles, readyLine, viewModels } from "./manage.js";
import { loadModels } from "./models.js";
import { loadServers } from "./servers.js";
import { alertOf, alerting } from "../alerts.js";
import { D, DEFAULTS, FD, FEEDS, FOLDERS, S, SM, flushSettings, indep, isoMin, live, loadText, multi, nowMin, showFacts, st, wordIn } from "../state.js";
import { $, CLOCK, I, esc, fmt, plural, span } from "../util.js";
import { modal, openModal } from "../modals.js";
import { renderView } from "./chrome.js";
import { toast } from "../ui.js";

/* ── settings ── */
export const ACCENTS = [["Amber", 32, 92], ["Ember", 12, 85], ["Signal", 150, 62], ["Ice", 200, 80], ["Violet", 262, 70], ["Newsprint", 40, 10]];
export const TONES = ["sky", "pink", "green", "amber", "violet", "teal", "indigo", "orange", "rose", "slate"];
// The model an API server runs: where article text goes, said before it is chosen and while it is in use
const API_GOES = {
  here: () => "",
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
        ${field("Address", `<input type="text" name="url" required${a.ready ? "" : " autofocus"} maxlength="500" spellcheck="false" autocomplete="off" placeholder="http://127.0.0.1:1234/v1" value="${esc(a.url || "")}">`, "Usually ends in /v1, which is added if you leave it out.")}
        ${field("Model name", `<input type="text" name="model" required maxlength="200" spellcheck="false" autocomplete="off" value="${esc(a.model || "")}">`, "As the server lists it.")}
        ${field("Token", `<div class="api-token"><input type="password" name="key"${a.ready ? " autofocus" : ""} maxlength="1000" autocomplete="new-password" aria-label="Token" placeholder="${a.token ? TOKEN_SAVED : "None"}">${a.token ? `<button type="button" class="btn ghost" data-act="apitoken">Remove</button>` : ""}</div>`)}
        <button type="submit" hidden></button></form><p class="api-err" id="apiErr" role="alert" hidden></p></div>
    <div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button class="btn primary" data-act="apisave">Save</button></div>`);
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
  if (!using) return field("Model to use", ctl, S.provider === "off" ? "Articles are still grouped into stories." : "");
  const h = a?.health, state = !h ? "Checking…" : h.ok ? "Connected" : `Not available${h.error ? `: ${h.error}` : ""}`;
  const used = st.lastRun?.stats, n = (used?.api_tokens_in || 0) + (used?.api_tokens_out || 0);
  return field("Model to use", ctl, a?.ready ? API_GOES[a.place](a) : "")
    + (ready ? field("API server", `<span title="${esc(a.host)}, ${a.token ? "with a token" : "no token"}"><b>${esc(a.model)}</b> · <span class="${!h ? "" : h.ok ? "ok" : "err"}">${esc(state)}</span></span> <button type="button" class="btn sm ghost" data-act="apiedit">Edit</button>`)
      : d ? field("API server", `<span class="err">Not connected</span> <button type="button" class="btn sm" data-act="apiedit">Connect</button>`, "Facts aren't extracted until one is connected.") : "")
    + field("Token limit per run", `<select data-set="apiTokens" aria-label="Token limit per run">${[100000, 250000, 500000, 1000000, 2000000, 0].map(v => `<option value="${v}"${S.apiTokens === v ? " selected" : ""}>${v ? v.toLocaleString("en-US") : "No limit"}</option>`).join("")}</select>`,
      n ? `The last run used ${n.toLocaleString("en-US")}.` : "");
}
const fieldId = label => `setting-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
export const field = (label, ctl, hint = "", labelTools = "", id = fieldId(label)) => {
  const lab = labelTools ? `<div class="lab"><span id="${id}">${label}</span>${labelTools}</div>` : `<span class="lab" id="${id}">${label}</span>`;
  return `<div class="field">${lab}<div class="ctl" role="group" aria-labelledby="${id}"${hint ? ` aria-describedby="${id}-help"` : ""}>${ctl}</div>${hint ? `<div class="hint" id="${id}-help">${hint}</div>` : ""}</div>`;
};
export const select = (k, opts) => `<select data-set="${k}">${opts.map(o => `<option ${String(S[k]) === String(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
export const SHOW = { minSources: v => `${v}+`, trunc: v => `${v} tok`, cutoff: v => `${v}+ outlets`, cap: v => `${v}/run`, sim: v => (+v).toFixed(3), glow: v => Math.round(v * 100) + "%", uiScale: v => `${v}%` };
// --p is how far along the value is: the track is drawn from it (styles.css), not left to the browser
export const rangeFill = (v, min, max) => `${Math.round((v - min) / (max - min) * 1000) / 10}%`;
export const range = (k, min, max, step, label, hint = true) => `<div class="range"><input type="range" data-set="${k}"${label ? ` aria-labelledby="${fieldId(label)}"${hint ? ` aria-describedby="${fieldId(label)}-help"` : ""}` : ""} min="${min}" max="${max}" step="${step}" value="${S[k]}" style="--p:${rangeFill(S[k], min, max)}"><output data-out="${k}">${SHOW[k](S[k])}</output></div>`;
export const toggle = (k, label = "") => `<button class="switch" role="switch"${label ? ` aria-label="${esc(label)}"` : ""} aria-checked="${!!S[k]}" data-act="toggle" data-k="${k}"></button>`;
export const segSet = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="set" data-k="${k}" data-val="${v}" aria-pressed="${String(S[k]) === String(v)}">${l}</button>`).join("")}</div>`;
// A tab is a set of cards and a card is a set of rows (`field`), so a new setting is one more row or card.
export const card = (title, body, tools = "", cls = "") => `<section class="panel set-card ${cls}"><header><h3>${title}</h3>${tools}</header>${body}</section>`;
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
// Accent color is one control, even though it stores two values.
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
const apRange = (label, k, min, max, step, hint) => apField(label, k, range(k, min, max, step, label, !!hint), hint);
const apChoice = (label, k, hint, opts = AP_OPTIONS[k]) => apField(label, k, segSet(k, opts), hint);
/* ── Settings is one page: sections of rows, grouped by what you're trying to do. A search above them finds a row by
   its name, choices or description. Rows for tuning the pipeline are marked Advanced and stay hidden until asked for. What you
   manage rather than set (folders, model servers, backups, lists of stories) opens as a page of its own. ── */
const adv = html => html.replace(/class="field\b/, 'class="field adv');  // the first .field is the row itself: a div, or a drill button
const drill = (sub, label, hint, value = "", act = "setsub", at = "") => `<button type="button" class="field drill" data-act="${act}" ${act === "view" ? `data-v="${sub}"` : `data-val="${sub}"`}${at ? ` data-at="${at}"` : ""}><span class="lab">${label}</span><span class="ctl"><span class="drill-v">${value}</span>${I("chevR")}</span>${hint ? `<span class="hint">${hint}</span>` : ""}</button>`;
const sec = (id, title, body, { lead = "", side = "", cls = "" } = {}) => `<section class="sp-sec${side ? " has-side" : ""}" id="set-${id}" data-sec="${id}" aria-labelledby="set-${id}-h"><header class="sp-head"><h2 id="set-${id}-h">${title}</h2></header>${lead}<div class="panel sp-card ${cls}">${body}</div>${side}</section>`;
const advHead = `<h3 class="adv-head">Advanced</h3>`;
// Which articles runs send to the model: all of a story's at the cutoff, or (the trial limit) only those first seen
// from a time on
function extractFrom(d) {
  const on = !!d?.extractSince, wait = d ? "" : " disabled";
  const ctl = `<div class="seg"><button type="button" data-act="trial" data-val="off" aria-pressed="${!!d && !on}"${wait}>Every story</button><button type="button" data-act="trial" data-val="now" aria-pressed="${on}"${wait}>New articles only</button></div>`
    + (on ? `<label class="trial-since"><span>Since</span><input type="datetime-local" id="trialSince" value="${toZoneInput(d.extractSince)}"></label>` : "");
  return field("Stories to read", ctl, on && d.extractUntil ? `Until <b>${fmt(isoMin(d.extractUntil))}</b>.` : "");
}
const appearanceSec = () => sec("appearance", "Appearance",
  apChoice("Theme", "theme")
  + apField("Accent color", "accent", `<div class="swatches">${ACCENTS.map(([nm, h, s]) => `<button type="button" data-act="accent" data-h="${h}" data-s="${s}" aria-pressed="${S.hue === h && S.sat === s}" aria-label="${nm}" data-tip="${esc(`<b>${nm}</b>`)}" style="--c:hsl(${h} ${s}% 60%)"><i></i></button>`).join("")}</div>`)
  + apRange("Glow", "glow", 0, 1.6, 0.1)
  + apChoice("Interface font", "uiFont")
  + apChoice("Headline font", "headFont")
  + apRange("Interface scale", "uiScale", 90, 120, 5)
  + apChoice("Time format", "clock")
  + zoneField()
  + apChoice("List density", "listDensity", "", [["comfortable", "Comfortable"], ["compact", "Compact"]])
  + apChoice("Sidebar", "sideCollapsed", "Press [ to switch.", [[false, "Names"], [true, "Icons only"]]), { cls: "ap-controls" });
const readingSec = () => sec("reading", "Reading",
  apChoice("Reading font", "readFont")
  + apChoice("Text size", "readerSize")
  + apChoice("Line spacing", "readLeading", "", [["tight", "Tight"], ["standard", "Standard"], ["airy", "Airy"]])
  + apChoice("Paragraph spacing", "paraGap", "", [["compact", "Compact"], ["standard", "Standard"], ["roomy", "Roomy"]])
  + apChoice("Reader width", "readWidth", "", [["narrow", "Narrow"], ["standard", "Standard"], ["wide", "Wide"]])
  + apChoice("Summary style", "summaryStyle", "Written ones are shortened and checked.", [["written", "Written"], ["lines", "Outlets' sentences"]]),
  { side: previewPanel(), cls: "ap-controls" });
const storiesSec = () => sec("stories", "Stories",
  field("Show stories from the last", segSet("window", [[48, "48 hours"], [72, "72 hours"]]))
  + field("Outlets for a story", range("minSources", 2, 10, 1, "Outlets for a story"), "Copies, and feeds from one publisher, count once.")
  + field("Overview ranking", segSet("ovRank", OV_RANKS.map(r => [r[0], r[1]])))
  + field("Stories per folder", segSet("ovTop", [5, 10, 15, 20].map(n => [n, n])))
  + field("Digest order", `<select data-set="digestSort" aria-label="Digest order">${SORTS.map(([id, label]) => `<option value="${id}"${S.digestSort === id ? " selected" : ""}>${esc(label)}</option>`).join("")}</select>`)
  + field("Story stale after", segSet("storyStaleAfter", [[24, "1 day"], [48, "2 days"], [72, "3 days"], [168, "1 week"]]), "Stale stories fade in Overview.")
  + advHead
  + adv(field("Similarity threshold", range("sim", 0.85, 0.99, 0.002, "Similarity threshold"), D.groupingModel ? "Only used if the grouping model is unavailable." : "Higher groups fewer articles together."))
  + adv(field("Name and time check", toggle("sanity", "Name and time check"), D.groupingModel ? "Only used if the grouping model is unavailable." : "Needs a shared name and 36 hours or less between articles."))
  + adv(drill("grouping", "Grouping reports", "Groups flagged as wrong.")));
const chips = (list, act, label) => list.map(w => `<span class="chip plain">${esc(w)}<small title="Listed stories that match now">${storiesWith(w)}</small><button data-act="${act}" data-w="${esc(w)}" aria-label="${label} ${esc(w)}">${I("x")}</button></span>`).join("");
const storiesWith = w => { const k = multi().filter(s => wordIn(w, s)).length; return k ? ` · ${k}` : ""; };
// a story in one of the lists: its picture, headline and coverage open it; the button beside it acts on it
const storyLine = (s, act, label, icon = "x") => `<li><button type="button" class="fl-story" data-act="story" data-id="${s.id}">${sThumb(s, "fl-thumb")}<span class="fl-txt"><b>${esc(s.title)}</b><small>${indep(s)} outlets · ${plural(s.arts.length, "article")} · updated ${span(nowMin() - s.last)} ago${alertOf(s) ? ` · <span class="fl-word">“${esc(alertOf(s))}”</span>` : ""}</small></span><span class="fl-go">${I("chevR")}</span></button><button type="button" class="icon-btn ghost sm" data-act="${act}" data-id="${s.id}" aria-label="${label}: ${esc(s.title)}" data-tip="${esc(`<b>${label}</b>`)}">${I(icon)}</button></li>`;
const mutedStories = () => S.muteStories.map(id => SM[id]).filter(s => s?.arts.length);
function alertsSec() {
  const perm = "Notification" in window ? Notification.permission : "unsupported", hits = alerting().length, muted = mutedStories().length;
  return sec("alerts", "Alerts & muting",
    field("Watch for", `<div class="mute-box">${chips(S.alerts, "unalert", "Stop watching")}<input id="alertIn" placeholder="${S.alerts.length ? "Add a word or phrase" : "Add a word or phrase, e.g. Fed"}" aria-label="Watch for a word or phrase"></div>`, "Matches whole words in headlines.")
    + field("Outlets before an alert", segSet("alertMin", [2, 3, 5, 8].map(v => [v, `${v}+`])), "How many outlets must carry a matching story.")
    + field("Desktop notifications", `<button class="switch" role="switch" aria-checked="${!!S.alertDesktop}" data-act="alertdesk" aria-label="Desktop notifications"></button>${perm === "denied" ? `<span class="tag sp-bad">Blocked by the browser</span>` : ""}`, "Only while this page is open in the background.")
    + drill("matches", "Stories matching your alerts", "", hits ? plural(hits, "story", "stories") : "None")
    + field("Muted words", `<div class="mute-box">${chips(S.mute, "unmute", "Unmute")}<input id="muteIn" placeholder="${S.mute.length ? "Add a word or phrase" : "Add a word or phrase, e.g. GTA"}" aria-label="Mute a word or phrase"></div>`)
    + field("Muted stories show as", segSet("muteMode", [["fold", "One folded line"], ["hide", "Nothing"]]))
    + drill("muted", "Muted stories", "", muted ? plural(muted, "story", "stories") : "None")
    + drill("saved", "Followed stories", "", S.follow.length ? plural(S.follow.length, "story", "stories") : "None", "view"));
}
// A fetching limit: "Default" is whatever the server's config says, shown beside it.
const limit = (label, k, values, show = v => v) => field(label, `<select data-set="${k}" aria-label="${label}">${[0, ...values].map(v => `<option value="${v}" ${S[k] === v ? "selected" : ""}>${v ? show(v) : `Default · ${show(D.fetchDefaults?.[k] ?? "–")}`}</option>`).join("")}</select>`);
const seconds = v => `${v} s`;
// how fetching is going: what is fetched, when, what the last one brought, and the feeds that need a look
function feedTiles() {
  const r = D.lastRun, at = r && fmt(isoMin(r.finished_at || r.started_at)), ran = r && ["ok", "warn"].includes(r.status);
  const bad = FEEDS.filter(f => !f.paused && f.health !== "ok"), failing = bad.filter(f => f.health === "err").length, stale = bad.length - failing;
  const paused = FEEDS.filter(f => f.paused).length;
  return `<div class="kpis sp-tiles">${kpi("sky", "rss", "Feeds", FEEDS.length, `in ${plural(FOLDERS.length, "folder")}${paused ? `, ${paused} paused` : ""}`)}${
    kpi("indigo", "clock", "Next fetch", D.nextRun ? esc(fmt(isoMin(D.nextRun))) : "Manual", D.nextRun ? esc(S.schedule.toLowerCase()) : "when you press Run now")}${
    kpi("violet", "download", "Last fetch", !r ? "None yet" : ran ? `${(r.stats?.new ?? 0).toLocaleString("en-US")} new` : "Failed", r ? esc(at) : "nothing fetched so far")}${
    kpi(failing ? "rose" : stale ? "amber" : "green", bad.length ? "alert" : "check", "Need attention", bad.length || "None", bad.length ? [failing && `${failing} failing`, stale && `${stale} stale`].filter(Boolean).join(", ") : "every feed is up to date")}</div>`;
}
const sourcesSec = () => sec("sources", "Feeds & fetching",
  drill("folders", "Folders", "", `${plural(FOLDERS.length, "folder")}, ${plural(FEEDS.length, "feed")}`)
  + (D.scheduler === false
    ? field("Fetch feeds", `<span class="ctl-say">Only when you press Run now</span>`, "Automatic fetching is turned off in the server's settings.")
    : field("Fetch feeds", select("schedule", ["Every 30 min", "Hourly", "Every 3 hours"])))
  + field("Mark a feed stale after", segSet("staleAfter", [[24, "1 day"], [48, "2 days"], [168, "7 days"], [336, "14 days"]]))
  + field("Full text", segSet("fulltext", [["own", "Open article pages"], ["feed", "Feed only"]]))
  + field("Headline pictures", toggle("headlineImages", "Headline pictures"))
  + advHead
  + adv(limit("Request timeout", "fetchTimeout", [10, 20, 30, 60], seconds))
  + adv(limit("Feeds at once", "fetchTotal", [4, 8, 16]))
  + adv(limit("Feeds at once per site", "fetchPerHost", [1, 2, 4]))
  + adv(limit("Pause per site", "fetchGap", [1, 2, 5, 10], seconds))
  + adv(limit("Article pages per run", "fetchPages", [100, 300, 600, 1200]))
  + adv(limit("Pictures per run", "fetchImages", [100, 300, 600, 1200]))
  + adv(field("Junk text check", segSet("furnitureDays", [[7, "7 days"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "How far back to compare, to spot pages that open with a menu instead of the article.")), { lead: feedTiles() });
// With the model off, what extraction would read folds into one line; a search still finds each setting
const whileOff = html => html.replaceAll('class="field', 'class="when-on field').replaceAll('class="adv-head', 'class="when-on adv-head');
function modelSec() {
  if (!st.servers) loadServers();
  if (!st.models) loadModels();
  const d = st.servers, fold = S.provider === "off" && !st.showOff;
  const extraction = extractFrom(d)
    + field("How often", select("extractEvery", ["Every fetch", "Hourly", "Every 3 hours", "Every 6 hours", "Twice a day"]), "When facts are extracted.")
    + field("Outlets needed", range("cutoff", 2, 8, 1, "Outlets needed"), `Stories with fewer get counts only, no facts. <span id="mdReady">${readyLine()}</span>`)
    + field("Stories per run", range("cap", 1, 30, 1, "Stories per run", false));
  const advanced = advHead
    + adv(field("Article length read", range("trunc", 500, 2000, 250, "Article length read"), "How much of each article the model reads."))
    + adv(field("Quote matching", select("gate", ["normalized", "strict"]), "Normalized ignores quote style, case and spacing."))
    + adv(field("Show dropped facts", toggle("showDropped", "Show dropped facts")));
  return sec("model", "Model & facts",
    providerField(d)
    + (fold ? `<button type="button" class="field drill sp-fold" data-act="setoff"><span class="lab">Extraction settings</span><span class="ctl"><span class="drill-v">Show</span>${I("chevD")}</span><span class="hint">Hidden while the model is off.</span></button>${whileOff(extraction)}` : extraction)
    + drill("models", "Manage models", "Start or stop them, and switch or download files.", `<span id="mdManage">${manageLine()}</span>`)
    + field("Developer tools", toggle("developerTools", "Developer tools"), "Adds model speeds, logs, startup values, CPU or GPU, and reasoning.")
    + (fold ? whileOff(advanced) : advanced), { lead: modelTiles() });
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
     </select> <span class="note" data-zone-now>${esc(zoneNow(cur))}</span>`);
};
/* ── backups: copies of the database, on a schedule, into a folder you choose (gz/backups.py) ── */
const bkWhen = iso => new Intl.DateTimeFormat("en-US", { timeZone: CLOCK.tz, month: "short", day: "numeric", hour: S.clock === "12h" ? "numeric" : "2-digit", minute: "2-digit", hourCycle: S.clock === "12h" ? "h12" : "h23" }).format(new Date(iso));
const SUM = { ok: "Checksum OK", missing: "No checksum", bad: "Checksum does not match" };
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
  if (!b) return `<div class="panel sp-card"><p class="note">Checking the folder…</p></div>`;
  if (b.fetchError) return `<div class="panel sp-card"><p class="bk-warn" role="alert">The backup status could not be read. ${esc(b.fetchError)}</p></div>`;
  const last = b.last, common = [7, 14, 30, 90].includes(+S.backupKeep);
  const [lastSay, lastHint] = !last ? ["None yet", ""]
    : last.ok ? [esc(bkWhen(last.at)), `${esc(last.file)}, ${bytes(last.bytes)}${last.scheduled ? "" : ", made by hand"}`]
    : [`<span class="err">Failed ${esc(bkWhen(last.at))}</span>`, `<span class="bk-err">${esc(last.error)}</span>`];
  const [nextSay, nextHint] = !b.next ? ["Off", "Copies are made by hand."] : b.feeds === false ? ["Waiting", "Copies start once the database has feeds."] : [esc(bkWhen(b.next)), ""];
  const checked = b.checkedCount ?? b.count ?? 0, keep = +S.backupKeep;
  const over = checked > keep ? checked + 1 - keep : 0;
  const warn = b.error ? `<p class="bk-warn" role="alert">This folder can't be written to: ${esc(b.error)}</p>` : "";
  const copies = !b.copies?.length ? `<p class="note">No copies in this folder yet.</p>`
    : `<ul class="bk-list" aria-label="Copies in this folder"><li class="bk-head"><span>When</span><span>Size</span><span>Check</span></li>${b.copies.slice(0, 8).map(c => `<li><span>${esc(bkWhen(c.at))}</span><span>${bytes(c.bytes)}</span><span class="bk-pill bk-${c.checksum}">${SUM[c.checksum] || c.checksum}</span></li>`).join("")}</ul>`
      + (b.copies.length > 8 ? `<p class="note">${b.copies.length - 8} older ${b.copies.length - 8 === 1 ? "copy" : "copies"} not shown.</p>` : "");
  return `<div class="panel sp-card">
      ${field("Last copy", `<span class="ctl-say">${lastSay}</span><button type="button" class="btn sm bk-now" id="backup-now" data-act="backupnow">${I("download")}Back up now</button>`, lastHint)}
      ${field("Next copy", `<span class="ctl-say">${nextSay}</span>`, nextHint)}
      ${field("Schedule", segSet("backupEvery", [["Off", "Off"], ["Daily", "Every day"], ["Weekly", "Mondays"]]), "A missed copy is made when the app starts.")}
      ${field("Time", `<input class="bk-input bk-time" type="time" data-setting="backupAt" value="${esc(S.backupAt)}" aria-label="Time of the copy">`)}
      ${field("Copies kept", segSet("backupKeep", [[7, "7"], [14, "14"], [30, "30"], [90, "90"]]) + `<input class="bk-input bk-keep${common ? "" : " on"}" type="number" min="1" max="365" step="1" inputmode="numeric" data-setting="backupKeep" value="${common ? "" : esc(S.backupKeep)}" placeholder="Other" aria-label="Number of copies to keep, if not one of these">`, `Past this, the oldest checked copy is deleted.${over > 0 ? ` <b class="bk-prune">The next backup deletes the ${over} oldest checked copies.</b>` : ""}`)}
      ${field("Folder", `<input type="text" data-setting="backupDir" value="${esc(S.backupDir)}" placeholder="${esc(b.default)}" spellcheck="false" aria-label="Folder for copies">`, "Relative paths start from the app's folder.")}
      ${warn}</div>
    <section class="sp-sec" aria-labelledby="bk-copies-h"><header class="sp-head"><h3 id="bk-copies-h">Copies in this folder</h3>${b.copies?.length ? `<p>${plural(b.count ?? b.copies.length, "copy", "copies")}, ${bytes(b.totalBytes)}. Pictures and icons are not included.</p>` : ""}</header>
      <div class="panel sp-card">${copies}</div></section>`;
}
const backupsSub = () => { if (!st.backups) loadBackups(); return `<div class="md-page" id="backups-card">${backupsBody()}</div>`; };
// the file input lives outside the page, so a redraw while the file window is open doesn't lose the choice
const fileButton = (id, accept) => {
  if (!$(`#${id}`)) document.body.append(Object.assign(document.createElement("input"), { type: "file", id, accept, hidden: true }));
  return `<button class="btn" data-act="choosefile" data-for="${id}">${I("upload")}Choose file</button>`;
};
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
  return sec("data", "Data & backups",
    drill("backups", "Backups", "Schedule, folder and the copies made.", `<span id="bk-drill">${backupLine()}</span>`)
    + field("Keep saved articles", toggle("keepSaved", "Keep saved articles"), `Off: bookmarks leave Saved after ${S.window} hours.`)
    + field("Delete old articles", segSet("deleteAfter", [[0, "Never"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "Deleted for good at the next fetch, with run history that old. Bookmarked stories stay.")
    + field("Import feeds", fileButton("opmlIn", ".opml,.xml,text/xml"), "An OPML file. Duplicates are skipped.")
    + field("Export feeds", download("exportopml", "Export OPML"))
    + field("Export settings", download("export", "Export JSON"), "Includes folders, feeds and bookmarks.")
    + field("Restore", fileButton("restoreIn", ".json,application/json"), "From a JSON export. You see the changes first.")
    + field("Database copy", download("dbcopy", "Download copy"), "Everything but pictures.")
    + field("Reset settings", `<button class="btn" data-act="reset">${I("refresh")}Reset</button>`, "Back to the defaults. You see the changes first."), { lead: tiles });
};
// the Backups row: when the last copy was made
const backupLine = () => { const b = st.backups; if (!b) return "…"; if (b.fetchError) return "Unavailable"; const l = b.last; return !l ? "No copies yet" : l.ok ? `Last copy ${esc(bkWhen(l.at))}` : `<span class="sp-bad">Last copy failed</span>`; };

/* sub-pages */
function listPage(rows, empty) { return rows.length ? `<ul class="fl-list panel sp-list">${rows.join("")}</ul>` : `<p class="sv-empty">${empty}</p>`; }
const matchesSub = () => listPage(alerting().map(s => storyLine(s, "mutestory", "Mute this story", "mute")),
  S.alerts.length ? `No listed story with ${S.alertMin}+ outlets matches yet.` : "Add a word or phrase under Watch for, and the stories that match it are listed here.");
const mutedSub = () => listPage(mutedStories().map(s => storyLine(s, "unmutestory", "Unmute")), "Mute one story from its page in the Digest.");
const groupingSub = () => { if (!st.groupHealth) loadGroupHealth(); return `<section class="panel"><header><h3>Over the last 30 days</h3><button type="button" class="btn sm ghost" data-act="grouphealth">Refresh</button></header><div id="group-health">${groupHealthBody()}</div></section>`; };

const SECTIONS = [["appearance", "Appearance", appearanceSec], ["reading", "Reading", readingSec], ["stories", "Stories", storiesSec], ["alerts", "Alerts & muting", alertsSec], ["sources", "Feeds & fetching", sourcesSec], ["model", "Model & facts", modelSec], ["data", "Data & backups", dataSec]];
const SUBS = {
  folders: ["Folders", "sources", () => viewFolders()], muted: ["Muted stories", "alerts", mutedSub], matches: ["Stories matching your alerts", "alerts", matchesSub],
  grouping: ["Grouping reports", "stories", groupingSub], models: ["Manage models", "model", viewModels], backups: ["Backups", "data", backupsSub],
};
// earlier addresses land where their settings went: a section, a page, or a section of a page
const ALIAS = { extraction: "model", fetcher: "sources", clustering: "stories", filters: "alerts", mute: "alerts", servers: "models", diagnostics: "models", llama: "models/engine" };
// [the section or page an address names, the section of that page to open at]
export const settingPlace = id => (ALIAS[id] || id).split("/");
export const SETTING_TABS = [...SECTIONS.map(([id, name]) => ({ id, name })), ...Object.entries(SUBS).map(([id, [name]]) => ({ id, name }))];
export const isSettingSub = id => !!SUBS[id];
/* What the pages of their own hold, for the search: [name, words that find it too, page, its section, developer tools
   only]. The Developer tools row names what it adds, so those are found while it is off. */
const ELSEWHERE = [
  ["Start or stop the chat model", "server restart running status", "models", "chat"],
  ["When the chat model runs", "always on only for runs memory server", "models", "chat"],
  ["Chat model files", "gguf download hugging face switch delete disk", "models", "chat"],
  ["CPU or GPU", "processor graphics card runs on", "models", "chat", true],
  ["Reasoning", "thinking", "models", "chat", true],
  ["Startup values", "context temperature threads seed prompt config", "models", "chat", true],
  ["Server logs", "journal errors", "models", "chat", true],
  ["Start or stop the grouping model", "embedding server restart running status", "models", "embed"],
  ["Grouping model files", "embedding gguf download hugging face switch delete disk", "models", "embed"],
  ["Restart or stop Groundzero", "app server status", "models", "engine"],
  ["llama.cpp build", "engine version update release github", "models", "engine"],
  ["Back up now", "last copy backup", "backups"],
  ["Backup schedule", "daily every day weekly mondays automatic copy", "backups"],
  ["Backup time", "copy hour", "backups"],
  ["Copies kept", "backup how many old", "backups"],
  ["Backup folder", "directory path disk drive copies", "backups"],
  ["Copies and their checksums", "backup list size check", "backups"],
];
export function viewSettings() {
  const sub = SUBS[st.setTab];
  if (sub) return `<div class="sp-subpage"><nav class="sp-crumb"><button type="button" class="btn ghost sm" data-act="setsub" data-val="${sub[1]}">${I("back")}Settings</button><span>${esc(SECTIONS.find(x => x[0] === sub[1])[1])}</span></nav><h2 class="sp-title">${sub[0]}</h2>${sub[2]()}</div>`;
  if (st.setAdv === undefined) st.setAdv = localStorage.getItem("gz-set-adv") === "1";
  const cur = SECTIONS.some(x => x[0] === st.setTab) ? st.setTab : "appearance";
  return `<div class="sp${st.setAdv ? " adv-on" : ""}"><div class="sp-main">
      <div class="sp-tools"><label class="search-box">${I("search")}<input type="search" id="setSearch" placeholder="Find a setting" value="${esc(st.setQ || "")}" aria-label="Find a setting" autocomplete="off"></label>
        <select id="setJump" class="sp-jump" aria-label="Go to a section">${SECTIONS.map(([id, name]) => `<option value="${id}"${id === cur ? " selected" : ""}>${name}</option>`).join("")}</select>
        <span class="sp-adv"><button class="switch" role="switch" id="setAdv" aria-checked="${!!st.setAdv}" data-act="setadv" aria-labelledby="setAdvL"></button><span id="setAdvL">Advanced</span></span></div>
      <p class="sv-empty sp-none" hidden>${I("search")}No setting matches.</p>
      ${SECTIONS.map(([, , body]) => body()).join("")}
      <section class="sp-found" id="setFound" aria-labelledby="setFoundH" hidden><header class="sp-head"><h2 id="setFoundH">On other pages</h2></header><div class="panel sp-card"></div></section>
    </div>
    <nav class="sp-toc" aria-label="On this page"><h4>On this page</h4>${SECTIONS.map(([id, name]) => `<a href="#settings/${id}" data-act="setjump" data-val="${id}"${id === cur ? ' aria-current="true"' : ""}>${name}</a>`).join("")}</nav></div>`;
}
// After drawing: the search's matches, the section asked for, and the "On this page" mark following the scroll
export function afterSettings() {
  if (isSettingSub(st.setTab)) {
    // a section of the page was asked for: hold it at the top while what is above it fills in
    if (st.setAt && $(`#set-${st.setAt}`)) backTo({ sec: st.setAt, off: 20 });
    st.setAt = null;
    return;
  }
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
    const rows = [...sec.querySelectorAll(".sp-card > .field:not(.sp-fold)")];
    let hits = rows.filter(f => !q || [".lab", ".hint", ".ctl"].some(c => f.querySelector(c)?.textContent.toLowerCase().includes(q)));
    // a section's own name shows all of it, unless some of its rows are what was asked for
    if (!hits.length && sec.querySelector("h2").textContent.toLowerCase().includes(q)) hits = rows;
    rows.forEach(f => { f.hidden = !hits.includes(f); });
    sec.hidden = !hits.length;
    if (!sec.hidden) any = true;
  });
  const words = q.split(/\s+/), found = !q ? [] : ELSEWHERE.filter(([name, also, , , dev]) => (!dev || S.developerTools) && words.every(w => `${name} ${also}`.toLowerCase().includes(w)));
  const box = sp.querySelector(".sp-found");
  box.hidden = !found.length;
  box.querySelector(".sp-card").innerHTML = found.map(([name, , page, at]) => drill(page, name, "", SUBS[page][0], "setsub", at)).join("");
  sp.querySelector(".sp-none").hidden = any || !!found.length;
}
// mark a section in "On this page", or in the picker that stands in for it on smaller screens
export function markSection(id) {
  document.querySelectorAll(".sp-toc a").forEach(a => a.dataset.val === id ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current"));
  const pick = $("#setJump"); if (pick) pick.value = id;
}
// the section at the top of the page, marked as you scroll
export function settingsScrolled() {
  const v = $("#view"), secs = [...document.querySelectorAll(".sp-sec:not([hidden])")];
  if (!secs.length) return null;
  const top = v.getBoundingClientRect().top + 140;  // under the search, which stays in view
  let cur = secs[0];
  for (const s of secs) if (s.getBoundingClientRect().top <= top) cur = s;
  if (v.scrollTop + v.clientHeight >= v.scrollHeight - 4) cur = secs.at(-1);
  markSection(cur.dataset.sec);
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
