// Settings view. Split from demo/app.js in phase 3; model fields reflect the llama.cpp servers.
import { api } from "../api.js";
import { grain } from "../grain.js";
import { refresh } from "../live.js";
import { sThumb, seg } from "./common.js";
import { SORTS } from "./digest.js";
import { OV_RANKS } from "./overview.js";
import { viewFolders } from "./folders.js";
import { boardHTML, loadServers } from "./servers.js";
import { modelsCard } from "./models.js";
import { alertOf, alerting } from "../alerts.js";
import { D, S, SM, cutoffOf, indep, isoMin, live, multi, nowMin, rankCmp, secPerArticle, st, wordIn } from "../state.js";
import { $, CLOCK, I, durStr, esc, fmt, plural, span } from "../util.js";

/* ── settings ── */
export const ACCENTS = [["Amber", 32, 92], ["Ember", 12, 85], ["Signal", 150, 62], ["Ice", 200, 80], ["Violet", 262, 70], ["Newsprint", 40, 10]];
export const TONES = ["sky", "pink", "green", "amber", "violet", "teal", "indigo", "orange", "rose", "slate"];
export function estimate() {
  const q = live().filter(s => indep(s) >= cutoffOf(s.folder)).sort(rankCmp), take = q.slice(0, S.cap);
  const arts = take.reduce((n, s) => n + Math.min(s.feeds.size, 6), 0), per = secPerArticle();
  return `At <b>${S.cutoff}+ sources</b>, <b>${q.length}</b> of the stories qualify. A run extracts at most <b>${take.length}</b> of them, about <b>${arts}</b> articles${per ? `, roughly <b>${durStr(arts * per)}</b> of CPU time at the measured ${per.toFixed(1)} s per article` : `. Time per article is measured after the first extraction (or by scripts/bench.py)`}. Stories already extracted are read again only when their articles change.`;
}
export const field = (label, ctl, hint = "") => {
  const id = `setting-${label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return `<div class="field"><span class="lab" id="${id}">${label}</span><div class="ctl" role="group" aria-labelledby="${id}"${hint ? ` aria-describedby="${id}-help"` : ""}>${ctl}</div>${hint ? `<div class="hint" id="${id}-help">${hint}</div>` : ""}</div>`;
};
export const select = (k, opts) => `<select data-set="${k}">${opts.map(o => `<option ${String(S[k]) === String(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
export const SHOW = { minSources: v => `${v}+`, trunc: v => `${v} tok`, cutoff: v => `${v}+`, cap: v => `${v}/run`, sim: v => (+v).toFixed(3), grain: v => Math.round(v * 100) + "%", glow: v => Math.round(v * 100) + "%" };
// --p is how far along the value is: the track is drawn from it (styles.css), not left to the browser
export const rangeFill = (v, min, max) => `${Math.round((v - min) / (max - min) * 1000) / 10}%`;
export const range = (k, min, max, step) => `<div class="range"><input type="range" data-set="${k}" min="${min}" max="${max}" step="${step}" value="${S[k]}" style="--p:${rangeFill(S[k], min, max)}"><output data-out="${k}">${SHOW[k](S[k])}</output></div>`;
export const toggle = k => `<button class="switch" role="switch" aria-checked="${!!S[k]}" data-act="toggle" data-k="${k}"></button>`;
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
        field("Model", segSet("provider", [["local", "On · local llama.cpp"], ["off", "Off"]]), "Off: stories are grouped and counted, and no facts are extracted.")
        + (d ? extractFrom(d) : "")
        + (d?.managed ? field("Chat server", segSet("chatServer", [["always", "Always on"], ["runs", "Only for runs"]]), "Only for runs: stopped between runs to free its memory, and started about 4 minutes before each run that extracts.") : "")
        + field("Input truncation", range("trunc", 500, 2000, 250), "How much of each article the model reads.")),
      card("Frozen with the prompt",
        `<p class="note frz-note">Set in <code>config/models.toml</code>. Changing one needs a new test first (docs/EXTRACTION.md).</p>
        <div class="frz-grid">${frozen("Chat", chat?.config)}${frozen("Embedding", embed?.config)}</div>`))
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
  card("Fact checking",
    field("Quote matching", select("gate", ["normalized", "strict"]), "normalized ignores quote style, case and spacing.")
    + field("Show dropped facts", toggle("showDropped"), "Lists the facts that failed the check.")));
const clusteringTab = () => cards(
  card("Stories",
    field("Minimum sources", range("minSources", 2, 10, 1), "Outlets needed to list a story. Copies count once.")
    + field("Rolling window", segSet("window", [[48, "48 h"], [72, "72 h"]]), "How far back articles are shown and grouped.")),
  card("Matching",
    field("Similarity threshold", range("sim", 0.85, 0.99, 0.002), "How alike an article must be to join a story. Higher groups fewer together.")
    + field("Entity / time check", toggle("sanity"), "An article joins a story only if it shares a name with it and falls within 36 hours of it.")
    + field("Embedder", `<span>${esc(D.llm?.embed_name || "")}</span>`)));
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
const appearanceTab = () => cards(
  card("Colour and effects",
    field("Theme", segSet("theme", [["dark", "Dark"], ["light", "Light"], ["system", "System"]]))
    + field("Brand accent", `<div class="swatches">${ACCENTS.map(([nm, h, s]) => `<button data-act="accent" data-h="${h}" data-s="${s}" aria-pressed="${S.hue === h && S.sat === s}" aria-label="${nm}" data-tip="${esc(`<b>${nm}</b>`)}" style="--c:hsl(${h} ${s}% 60%)"><i></i></button>`).join("")}</div>`)
    + field("Film grain", range("grain", 0, 0.3, 0.01)) + field("Glow", range("glow", 0, 1.6, 0.1))),
  card("Interface",
    field("Time format", segSet("clock", [["24h", "24-hour"], ["12h", "12-hour"]]))
    + field("Feeds sidebar", segSet("sideCollapsed", [[false, "Shown"], [true, "Hidden"]]), "Press [ to toggle the sidebar on pages that use it.")),
  card("Reader",
    field("Text size", segSet("readerSize", [["small", "Small"], ["standard", "Standard"], ["large", "Large"]]))
    + field("Summary style", segSet("summaryStyle", [["written", "Written"], ["lines", "Outlets' sentences"]]),
      "Written summaries show checked shortenings of source sentences. Select Outlets’ sentences to read the source wording every time.")),
  card("Overview and Daily digest",
    field("Overview ranking", segSet("ovRank", OV_RANKS.map(r => [r[0], r[1]])))
    + field("Stories per category", segSet("ovTop", [5, 10, 15, 20].map(n => [n, n])))
    + field("Digest sort", `<select data-set="digestSort" aria-label="Digest sort">${SORTS.map(([id, label]) => `<option value="${id}"${S.digestSort === id ? " selected" : ""}>${esc(label)}</option>`).join("")}</select>`)));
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
  card("Backup and restore",
    field("Settings and sources", download("export", "Export JSON"), "Settings, folders, sources and saved articles with their text.")
    + field("Restore", fileButton("restoreIn", ".json,application/json"), "Takes a JSON export. You see what would change before anything does.")
    + field("Database", download("dbcopy", "Download copy"), "Everything but pictures. To use it, stop the app and put it in the database's place (see the README).")),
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
  root.style.setProperty("--hue", S.hue); root.style.setProperty("--acc-s", S.sat + "%");
  root.style.setProperty("--grain", S.grain); root.style.setProperty("--glow", S.glow);
  $('meta[name="theme-color"]').content = theme === "light" ? "#f5f2ea" : "#000000";
  if (changed) grain.build();
}
