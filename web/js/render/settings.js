// Settings view. Model fields reflect the llama.cpp servers.
import { api } from "../api.js";
import { grain } from "../grain.js";
import { refresh } from "../live.js";
import { articleText, ftag, sThumb, short } from "./common.js";
import { SORTS, cardHTML, readerTitle, summaryPanel } from "./digest.js";
import { OV_RANKS } from "./overview.js";
import { viewFolders } from "./folders.js";
import { boardHTML, loadServers } from "./servers.js";
import { modelsCard } from "./models.js";
import { alertOf, alerting } from "../alerts.js";
import { D, DEFAULTS, FD, S, SM, cutoffOf, flushSettings, indep, isoMin, live, loadText, multi, nowMin, rankCmp, secPerArticle, showFacts, st, wordIn } from "../state.js";
import { $, CLOCK, I, durStr, esc, fmt, plural, span } from "../util.js";
import { toast } from "../ui.js";

/* ── settings ── */
export const ACCENTS = [["Amber", 32, 92], ["Ember", 12, 85], ["Signal", 150, 62], ["Ice", 200, 80], ["Violet", 262, 70], ["Newsprint", 40, 10]];
export const TONES = ["sky", "pink", "green", "amber", "violet", "teal", "indigo", "orange", "rose", "slate"];
export function estimate() {
  const q = live().filter(s => indep(s) >= cutoffOf(s.folder)).sort(rankCmp), take = q.slice(0, S.cap);
  const arts = take.reduce((n, s) => n + Math.min(s.feeds.size, 6), 0), per = secPerArticle();
  return `At <b>${S.cutoff}+ sources</b>, <b>${q.length}</b> of the stories qualify. A run extracts at most <b>${take.length}</b> of them, about <b>${arts}</b> articles${per ? `, roughly <b>${durStr(arts * per)}</b> of CPU time at the measured ${per.toFixed(1)} s per article` : `. Time per article is shown after the first extraction`}. Stories already extracted are read again only when their articles change.`;
}
const fieldId = label => `setting-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
export const field = (label, ctl, hint = "", labelTools = "") => {
  const id = fieldId(label);
  const lab = labelTools ? `<div class="lab"><span id="${id}">${label}</span>${labelTools}</div>` : `<span class="lab" id="${id}">${label}</span>`;
  return `<div class="field">${lab}<div class="ctl" role="group" aria-labelledby="${id}"${hint ? ` aria-describedby="${id}-help"` : ""}>${ctl}</div>${hint ? `<div class="hint" id="${id}-help">${hint}</div>` : ""}</div>`;
};
export const select = (k, opts) => `<select data-set="${k}">${opts.map(o => `<option ${String(S[k]) === String(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
export const SHOW = { minSources: v => `${v}+`, trunc: v => `${v} tok`, cutoff: v => `${v}+`, cap: v => `${v}/run`, sim: v => (+v).toFixed(3), grain: v => Math.round(v * 100) + "%", glow: v => Math.round(v * 100) + "%", uiScale: v => `${v}%` };
// --p is how far along the value is: the track is drawn from it (styles.css), not left to the browser
export const rangeFill = (v, min, max) => `${Math.round((v - min) / (max - min) * 1000) / 10}%`;
export const range = (k, min, max, step, label) => `<div class="range"><input type="range" data-set="${k}"${label ? ` aria-labelledby="${fieldId(label)}" aria-describedby="${fieldId(label)}-help"` : ""} min="${min}" max="${max}" step="${step}" value="${S[k]}" style="--p:${rangeFill(S[k], min, max)}"><output data-out="${k}">${SHOW[k](S[k])}</output></div>`;
export const toggle = (k, label = "") => `<button class="switch" role="switch"${label ? ` aria-label="${esc(label)}"` : ""} aria-checked="${!!S[k]}" data-act="toggle" data-k="${k}"></button>`;
export const segSet = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="set" data-k="${k}" data-val="${v}" aria-pressed="${String(S[k]) === String(v)}">${l}</button>`).join("")}</div>`;
// A tab is a set of cards and a card is a set of rows (`field`), so a new setting is one more row or card.
export const card = (title, body, tools = "", cls = "") => `<section class="panel set-card ${cls}"><header><h3>${title}</h3>${tools}</header>${body}</section>`;
const cards = (...list) => `<div class="set-cards">${list.join("")}</div>`;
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
// Model: what the app asks of the chat model and the settings frozen with the prompt (read here, changed only with a
// new test), then the servers (what runs, and starting or restarting it), then the model files
function modelTab() {
  if (!st.servers || !st.srvTimerOn) { st.srvTimerOn = true; loadServers(); }
  const d = st.servers, chat = d?.services.find(s => s.id === "chat"), embed = d?.services.find(s => s.id === "embed");
  const frozen = (title, cfgs) => `<div class="frz"><h4>${title}</h4><dl>${Object.entries(cfgs || {}).map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(String(v))}</dd></div>`).join("")}</dl></div>`;
  return cards(
      card("Chat model",
        field("Model", segSet("provider", [["local", S.developerTools ? "On · local llama.cpp" : "On · local"], ["off", "Off"]]), "When the model is off, articles are still grouped into stories.")
        + (d ? extractFrom(d) : "")
        + (d?.managed ? field("Chat server", segSet("chatServer", [["always", "Always on"], ["runs", "Only for runs"]]), "Only for runs: stopped between runs to free its memory, and started about 4 minutes before each run that extracts.") : "")
        + (S.developerTools ? field("Input truncation", range("trunc", 500, 2000, 250), "How much of each article the model reads.") : "")),
      S.developerTools ? card("Frozen with the prompt",
        `<p class="note frz-note">Set in <code>config/models.toml</code>. Changing one needs a new test first (docs/EXTRACTION.md).</p>
        <div class="frz-grid">${frozen("Chat", chat?.config)}${frozen("Embedding", embed?.config)}</div>`) : "")
    + `<div class="set-cards one">${card(`${I("server")}Servers`, boardHTML(), "", "srv-card")}</div>`
    + `<div class="set-cards one">${card(`${I("layers")}Model files`, modelsCard(), "", "mf-card")}</div>`;
}
const extractionTab = () => cards(
  card("Which stories",
    field("Next extraction", `<span>${esc(nextExtraction())}</span>`)
    + field("Extract facts", select("extractEvery", ["Every fetch", "Hourly", "Every 3 hours", "Every 6 hours", "Twice a day"]), "Model runs follow this schedule. Use Run now to fetch and extract immediately.")
    + field("Importance cutoff", range("cutoff", 2, 8, 1), "Sources needed before facts are extracted.")
    + field("Stories per run", range("cap", 1, 30, 1), "The most stories one run extracts facts from: new stories, or ones whose articles changed. The rest wait for the next run.")
    + `<div class="est" id="est">${estimate()}</div>`),
  S.developerTools ? card("Fact checking",
    field("Quote matching", select("gate", ["normalized", "strict"]), "normalized ignores quote style, case and spacing.")
    + field("Show dropped facts", toggle("showDropped"), "Lists the facts that failed the check.")) : "");
// Grouping health: over the last 30 days, how many matched groups on the pages readers flagged. A report changes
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
const groupHealthCard = () => {
  if (!st.groupHealth) loadGroupHealth();
  return card("Grouping health", `<div id="group-health">${groupHealthBody()}</div>`, `<button type="button" class="btn sm ghost" data-act="grouphealth">Refresh</button>`);
};
const clusteringTab = () => cards(
  card("Stories",
    field("Minimum sources", range("minSources", 2, 10, 1), "Outlets needed to list a story. Copies count once.")
    + field("Rolling window", segSet("window", [[48, "48 h"], [72, "72 h"]]), "How far back articles are shown and grouped.")
    + field("Overview ranking", segSet("ovRank", OV_RANKS.map(r => [r[0], r[1]])), "How Overview orders stories in each category.")
    + field("Story stale after", segSet("storyStaleAfter", [[24, "1 day"], [48, "2 days"], [72, "3 days"], [168, "1 week"]]), "Trending keeps a story at full size until it has had no new outlet for this long, then fades it.")
    + field("Stories per category", segSet("ovTop", [5, 10, 15, 20].map(n => [n, n])), "How many stories Overview shows in each category.")
    + field("Digest sort", `<select data-set="digestSort" aria-label="Digest sort">${SORTS.map(([id, label]) => `<option value="${id}"${S.digestSort === id ? " selected" : ""}>${esc(label)}</option>`).join("")}</select>`, "How the Daily digest orders stories in each folder.")),
  S.developerTools ? card("Matching",
    field("Similarity threshold", range("sim", 0.85, 0.99, 0.002), "How alike an article must be to join a story. Higher groups fewer together.")
    + field("Entity / time check", toggle("sanity"), "An article joins a story only if it shares a name with it and falls within 36 hours of it.")
    + field("Embedder", `<span>${esc(D.llm?.embed_name || "")}</span>`)) : "", groupHealthCard());
// A fetching limit: "Default" is whatever the server's config says, shown beside it.
const limit = (label, k, values, show = v => v, hint = "") => field(label, `<select data-set="${k}" aria-label="${label}">${[0, ...values].map(v => `<option value="${v}" ${S[k] === v ? "selected" : ""}>${v ? show(v) : `Default · ${show(D.fetchDefaults?.[k] ?? "–")}`}</option>`).join("")}</select>`, hint);
const seconds = v => `${v} s`;
const fetcherTab = () => cards(
  card("Fetching",
    field("Next fetch", `<span>${esc(nextFetch())}</span>`)
    + field("Default schedule", select("schedule", ["Every 30 min", "Hourly", "Every 3 hours"]), "Change a folder’s schedule under Folders or an individual feed’s schedule under Sources.")
    + field("Mark a source stale after", segSet("staleAfter", [[24, "1 day"], [48, "2 days"], [168, "7 days"], [336, "14 days"]]), "With nothing new for this long. Applies from each source's next fetch.")),
  card("Connections",
    limit("Request timeout", "fetchTimeout", [10, 20, 30, 60], seconds)
    + limit("Feeds at once", "fetchTotal", [4, 8, 16])
    + limit("Feeds at once per site", "fetchPerHost", [1, 2, 4])
    + limit("Pause per site", "fetchGap", [1, 2, 5, 10], seconds, "The least time between two article or picture requests to one site.")),
  card("Article text",
    field("Full text", segSet("fulltext", [["own", "Own extractor"], ["feed", "Feed only"]]), "Feed only uses what the feed sends and doesn't open article pages.")
    + limit("Article pages per run", "fetchPages", [100, 300, 600, 1200], undefined, "Any left over wait for the next run.")
    + field("Junk text check", segSet("furnitureDays", [[7, "7 days"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "Some pages give a menu or a list of headlines instead of the article. When pages from one source open with the same text, the feed's summary is kept instead. This sets how far back to compare.")),
  card("Pictures",
    field("Headline pictures", toggle("headlineImages"), "Off: no new pictures are fetched. Those already stored stay while their articles are shown.")
    + limit("Pictures per run", "fetchImages", [100, 300, 600, 1200])));
/* ── Filters & alerts: what to be told about, and what to keep out of the way (alerts.js) ── */
const chips = (list, act, label) => list.map(w => `<span class="chip plain">${esc(w)}<small>${storiesWith(w)}</small><button data-act="${act}" data-w="${esc(w)}" aria-label="${label} ${esc(w)}">${I("x")}</button></span>`).join("");
const storiesWith = w => { const k = multi().filter(s => wordIn(w, s)).length; return k ? ` · ${k}` : ""; };
// a story in one of the tab's lists: its picture, headline and coverage open it; the button beside it acts on it
const storyLine = (s, act, label, icon = "x") => `<li><button type="button" class="fl-story" data-act="story" data-id="${s.id}">${sThumb(s, "fl-thumb")}<span class="fl-txt"><b>${esc(s.title)}</b><small>${indep(s)} outlets · ${plural(s.arts.length, "article")} · updated ${span(nowMin() - s.last)} ago${alertOf(s) ? ` · <span class="fl-word">“${esc(alertOf(s))}”</span>` : ""}</small></span><span class="fl-go">${I("chevR")}</span></button><button type="button" class="icon-btn sm" data-act="${act}" data-id="${s.id}" aria-label="${label}: ${esc(s.title)}" data-tip="${esc(`<b>${label}</b>`)}">${I(icon)}</button></li>`;
// a list box on the right: a count in its header, and a list that scrolls inside the box
const listCard = (title, tone, rows, empty, foot = "") => card(`${title}<span class="fl-n">${rows.length}</span>`,
  (rows.length ? `<ul class="fl-list">${rows.join("")}</ul>` : `<p class="note fl-empty">${empty}</p>`) + foot, "", `fl-card fl-box t-${tone}`);
// Left: what to watch for and what to mute. Right: the stories those settings and the Follow button pick, each list
// in a box of its own that scrolls.
function filtersTab() {
  const hits = alerting(), followed = S.follow.map(id => SM[id]).filter(s => s?.arts.length), muted = S.muteStories.map(id => SM[id]).filter(s => s?.arts.length);
  const gone = S.follow.length - followed.length, perm = "Notification" in window ? Notification.permission : "unsupported";
  const left = card(`${I("bell")}Alerts`,
      field("Watch for", `<div class="mute-box">${chips(S.alerts, "unalert", "Stop watching")}<input id="alertIn" placeholder="${S.alerts.length ? "Add a word or phrase" : "Add a word or phrase, e.g. Fed"}" aria-label="Watch for a word or phrase"></div>`, "Whole words, in a story's headlines. The number is how many listed stories match now.")
      + field("Outlets needed", segSet("alertMin", [2, 3, 5, 8].map(v => [v, `${v}+`])), "A matching story alerts once this many independent outlets carry it.")
      + field("Desktop notifications", `<button class="switch" role="switch" aria-checked="${!!S.alertDesktop}" data-act="alertdesk" aria-label="Desktop notifications"></button>${perm === "denied" ? `<span class="tag" style="color:var(--err)">blocked by the browser</span>` : ""}`, "While this page is open in the background. Alerts always go to the bell."),
      "", "fl-card t-amber")
    + card(`${I("mute")}Muted`,
      field("Words and phrases", `<div class="mute-box">${chips(S.mute, "unmute", "Unmute")}<input id="muteIn" placeholder="${S.mute.length ? "Add a word or phrase" : "Add a word or phrase, e.g. GTA"}" aria-label="Mute a word or phrase"></div>`, "Stories with it in a headline. The number is how many listed stories it mutes now.")
      + field("Muted stories show as", segSet("muteMode", [["fold", "One folded line"], ["hide", "Nothing"]]), "Folded: a line at the end of each list opens them. Muted stories still count everywhere.")
      + `<div class="fl-head">Stories you muted<span>${muted.length}</span></div>${muted.length ? `<ul class="fl-list fl-scroll">${muted.map(s => storyLine(s, "unmutestory", "Unmute")).join("")}</ul>` : `<p class="note fl-empty">Mute one story with the button beside Refresh on its page.</p>`}`,
      "", "fl-card t-slate");
  const right = listCard(`${I("bell")}Matching your alerts`, "amber", hits.map(s => storyLine(s, "mutestory", "Mute this story", "mute")),
      S.alerts.length ? `No listed story with ${S.alertMin}+ outlets matches yet.` : "Add a word or phrase under Watch for, and the stories that match it are listed here.")
    + listCard(`${I("follow")}Followed stories`, "sky", followed.map(s => storyLine(s, "unfollow", "Stop following")),
      "Follow a story with the bell beside Refresh on its page. You're told when it gets new articles or edits.",
      gone ? `<p class="note fl-more">${plural(gone, "followed story has", "followed stories have")} left the window or joined another story.</p>` : "");
  return `<div class="set-cards fl-cols"><div class="set-col">${left}</div><div class="set-col fl-right">${right}</div></div>`;
}
/* ── Appearance: the controls and the same reader components used in the digest ── */
const AP_OPTIONS = {
  theme: [["dark", "Dark"], ["light", "Light"], ["system", "System"]],
  readFont: [["sans", "Sans"], ["serif", "Serif"], ["mono", "Mono"]],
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
const appearanceTab = () => `<div class="ap-layout">${previewPanel()}<div class="set-col ap-controls">
  ${card("Colour and effects",
    apChoice("Theme", "theme", "Use a dark or light background, or follow your system setting.")
    + apField("Brand accent", "accent", `<div class="swatches">${ACCENTS.map(([nm, h, s]) => `<button type="button" data-act="accent" data-h="${h}" data-s="${s}" aria-pressed="${S.hue === h && S.sat === s}" aria-label="${nm}" data-tip="${esc(`<b>${nm}</b>`)}" style="--c:hsl(${h} ${s}% 60%)"><i></i></button>`).join("")}</div>`, "Changes the colour of active controls, focus rings and highlights.")
    + apRange("Film grain", "grain", 0, 0.3, 0.01, "Changes the strength of the background texture.")
    + apRange("Glow", "glow", 0, 1.6, 0.1, "Changes how brightly accents and highlights glow."))}
  ${card("Type",
    apChoice("Reading font", "readFont", "Sets the font for reader text and summaries: Inter, Source Serif 4 or JetBrains Mono.")
    + apChoice("Line spacing", "readLeading", "Changes the space between lines of reading text.", [["tight", "Tight"], ["standard", "Standard"], ["airy", "Airy"]])
    + apChoice("Paragraph spacing", "paraGap", "Changes the space between article paragraphs and summary blocks.", [["compact", "Compact"], ["standard", "Standard"], ["roomy", "Roomy"]]))}
  ${card("Layout",
    apRange("Interface scale", "uiScale", 90, 120, 5, "Scales the whole app without changing browser zoom.")
    + apChoice("Reader width", "readWidth", "Limits the reading column to 640, 940 or 1200 px when there’s room.", [["narrow", "Narrow"], ["standard", "Standard"], ["wide", "Wide"]])
    + apChoice("List density", "listDensity", "Changes the vertical padding of story and headline rows.", [["comfortable", "Comfortable"], ["compact", "Compact"]]))}
  ${card("Reading",
    apChoice("Text size", "readerSize", "Changes reading text size without resizing the interface.")
    + apChoice("Summary style", "summaryStyle", "Written summaries show checked shortenings of source sentences. Select Outlets’ sentences to read the source wording every time.",
      [["written", "Written"], ["lines", "Outlets' sentences"]]))}
  ${card("Interface behaviour",
    apChoice("Time format", "clock", "Shows times in 24-hour format or with AM and PM.")
    + zoneField()
    + apChoice("Feeds sidebar", "sideCollapsed", "Shows or hides the feeds list. Press [ to toggle the sidebar on pages that use it."))}
  </div></div>`;
/* ── time zone: every time on the page is shown in it. The page reloads once the choice is saved (CLOCK is set at load). ── */
const zoneNow = z => new Intl.DateTimeFormat("en-GB", { timeZone: z || D.tzName, hour: "2-digit", minute: "2-digit", timeZoneName: "short" }).format(new Date());
export const zoneField = () => {
  const cur = S.displayTz || "";
  const all = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
  const names = [...new Set([...all, ...(cur ? [cur] : [])])].sort();
  return field("Time zone",
    `<select data-setting="displayTz" aria-label="Time zone">
       <option value=""${cur ? "" : " selected"}>Server setting (${esc(D.tzName)})</option>
       ${names.map(z => `<option value="${esc(z)}"${z === cur ? " selected" : ""}>${esc(z.replaceAll("_", " "))}</option>`).join("")}
     </select> <span class="note" data-zone-now>${esc(zoneNow(cur))}</span>`,
    "Every time on the page is shown in this zone. The server setting comes from config/gz.toml.");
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
      ${item("Schedule", "Copies are checked before they are kept. A copy missed while the app was off is made when it starts.", segSet("backupEvery", [["Off", "Off"], ["Daily", "Every day"], ["Weekly", "Mondays"]]))}
      ${item("Time", "Local time, in the time zone above.", `<input class="bk-input bk-time" type="time" data-setting="backupAt" value="${esc(S.backupAt)}" aria-label="Time of the copy">`)}
      ${item("Copies kept", "The oldest copy is deleted when a new one is made.", segSet("backupKeep", [[7, "7"], [14, "14"], [30, "30"], [90, "90"]]))}
      ${item("Folder", "Empty uses data/backups in the app's folder. A relative path starts from the app's folder. The folder is made if it is missing.", `<input class="bk-input" type="text" data-setting="backupDir" value="${esc(S.backupDir)}" placeholder="${esc(b.default)}" spellcheck="false" aria-label="Folder for copies">`, "bk-wide")}
    </div>
    <h4 class="bk-sub">Copies in this folder</h4>
    ${copies}
    <p class="note">A copy holds the articles, settings and sources. Pictures and icons are not in it.</p>
  </div>`;
}
const backupsCard = () => {
  if (!st.backups) loadBackups();
  return card("Backups", `<div id="backups-card">${backupsBody()}</div>`);
};
const fileButton = (id, accept) => `<label class="btn">${I("upload")}Choose file<input type="file" id="${id}" accept="${accept}" hidden></label>`;
const download = (act, label) => `<button class="btn" data-act="${act}">${I("download")}${label}</button>`;
/* ── storage: measured by the server each time the Data tab is opened ── */
const bytes = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(n < 1e7 ? 1 : 0)} MB` : `${Math.ceil(n / 1e3)} kB`;
const STORED = {
  db: v => bytes(v.db_bytes),
  pictures: v => `${bytes(v.picture_bytes)} · ${v.pictures.toLocaleString("en-US")} headline ${v.pictures === 1 ? "picture" : "pictures"}`,
  articles: v => `${v.articles.toLocaleString("en-US")} · ${v.saved} saved`,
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
function storageCard() {
  if (!st.storage) loadStorage();
  const row = (k, label, hint) => field(label, `<span data-store="${k}">${esc(stored(k))}</span>`, hint);
  return card("Storage", row("db", "Database") + row("pictures", "Pictures", "Includes source icons.") + row("articles", "Articles") + row("oldest", "Oldest article"));
}
const dataTab = () => cards(
  storageCard(),
  card("Retention",
    field("Keep saved articles", toggle("keepSaved"), "Off: saved articles leave Saved once they're older than the rolling window.")
    + field("Delete old articles", segSet("deleteAfter", [[0, "Never"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "Older articles are deleted for good at the next fetch, and so is run and fetch history that old. Kept: saved articles with the rest of their story, each source's latest article, and the latest run records.")),
  card("Source lists (OPML)",
    field("Import", fileButton("opmlIn", ".opml,.xml,text/xml"), "Adds sources and folders. Skips duplicates.")
    + field("Export", download("exportopml", "Export OPML"), "Sources in their folders, for another reader.")),
  backupsCard(),
  card("Backup and restore",
    field("Settings and sources", download("export", "Export JSON"), "Settings, folders, sources and saved articles with their text.")
    + field("Restore", fileButton("restoreIn", ".json,application/json"), "Takes a JSON export. You see what would change before anything does.")
    + field("Database", download("dbcopy", "Download copy"), "Everything but pictures. To use it, stop the app and put it in the database's place (see the README).")),
  card("Diagnostics", field("Developer tools", toggle("developerTools", "Developer tools"), "Show model benchmarks, server logs and advanced checks.")),
  card("Reset", field("All settings", `<button class="btn" data-act="reset">${I("refresh")}Reset settings</button>`, "Puts every setting back to its default.")));

export const SETTING_TABS = [
  { id: "appearance", name: "Appearance", icon: "sun", tone: "accent", body: appearanceTab },
  { id: "folders", name: "Folders", icon: "folder", tone: "sky", body: () => viewFolders() },
  { id: "extraction", name: "Extraction", icon: "zap", tone: "green", body: extractionTab },
  { id: "fetcher", name: "Fetcher", icon: "rss", tone: "teal", body: fetcherTab },
  { id: "clustering", name: "Clustering", icon: "grid", tone: "violet", body: clusteringTab },
  { id: "filters", name: "Filters & alerts", icon: "filter", tone: "amber", body: filtersTab },
  { id: "model", name: "Model", icon: "cpu", tone: "orange", body: modelTab },
  { id: "data", name: "Data", icon: "download", tone: "indigo", body: dataTab },
];
export function viewSettings() {
  const cur = SETTING_TABS.find(t => t.id === st.setTab) || SETTING_TABS[0];
  return `<div class="set-page">
    <div class="set-tabs" role="tablist" aria-label="Settings" aria-orientation="${matchMedia("(min-width: 1061px)").matches ? "vertical" : "horizontal"}">${SETTING_TABS.map(t => `<button type="button" role="tab" id="settab-${t.id}" class="t-${t.tone}" data-act="settab" data-val="${t.id}" aria-selected="${t === cur}" aria-controls="setpanel" tabindex="${t === cur ? 0 : -1}">${I(t.icon)}<span>${t.name}</span></button>`).join("")}</div>
    <div class="t-${cur.tone}" id="setpanel" role="tabpanel" aria-labelledby="settab-${cur.id}">${cur.body()}</div>
  </div>`;
}
export function applySettings() {
  const root = document.documentElement;
  const theme = S.theme === "system" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : S.theme;
  const changed = root.dataset.theme !== theme;
  root.dataset.theme = theme;
  root.dataset.readerSize = S.readerSize;
  root.dataset.readFont = S.readFont;
  root.dataset.readLeading = S.readLeading;
  root.dataset.readWidth = S.readWidth;
  root.dataset.paraGap = S.paraGap;
  root.dataset.listDensity = S.listDensity;
  root.style.setProperty("--ui-scale", S.uiScale / 100);
  root.style.setProperty("--hue", S.hue); root.style.setProperty("--acc-s", S.sat + "%");
  root.style.setProperty("--grain", S.grain); root.style.setProperty("--glow", S.glow);
  $('meta[name="theme-color"]').content = theme === "light" ? "#f5f2ea" : "#000000";
  if (changed) grain.build();
}
