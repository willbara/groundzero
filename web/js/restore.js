// Changes that are asked about first: restoring a JSON export (the server says what it would add and change), putting
// settings back to their defaults, and deleting old articles. Nothing happens until that is confirmed.
import { api } from "./api.js";
import { reloadHere } from "./live.js";
import { modal, openModal } from "./modals.js";
import { ACCENTS, SHOW } from "./render/settings.js";
import { DEFAULTS, S, flushSettings } from "./state.js";
import { toast } from "./ui.js";
import { $, I, esc, plural } from "./util.js";

// each setting under the name the Settings page gives it, in the page's order
const NAMES = {
  provider: "Model to use", apiTokens: "Token limit per run", trunc: "Article length read", cutoff: "Outlets needed", cap: "Stories per run",
  gate: "Quote matching", showDropped: "Show dropped facts", chatServer: "When the chat model runs", minSources: "Outlets for a story", window: "Show stories from the last",
  ovRank: "Overview ranking", storyStaleAfter: "Story stale after", ovTop: "Stories per folder", digestSort: "Digest order",
  sim: "Similarity threshold", sanity: "Name and time check", schedule: "Fetch feeds", extractEvery: "How often facts are extracted", staleAfter: "Mark a feed stale after",
  fetchTimeout: "Request timeout", fetchTotal: "Feeds at once", fetchPerHost: "Feeds at once per site",
  fetchGap: "Pause per site", fulltext: "Full text", fetchPages: "Article pages per run", furnitureDays: "Junk text check",
  headlineImages: "Headline pictures", fetchImages: "Pictures per run", folderTones: "Folder colors",
  folderRules: "Folder rules", folderOrder: "Folder order", mySources: "Feeds you read", mute: "Muted words", muteStories: "Muted stories", muteMode: "Muted stories show as",
  alerts: "Watch for", alertMin: "Outlets before an alert", alertDesktop: "Desktop notifications", follow: "Followed stories", theme: "Theme", hue: "Accent color",
  sat: "Accent color strength", glow: "Glow", readFont: "Reading font", readLeading: "Line spacing", paraGap: "Paragraph spacing",
  uiScale: "Interface scale", readWidth: "Reader width", listDensity: "List density", uiFont: "Interface font", headFont: "Headline font", readerSize: "Text size", summaryStyle: "Summary style",
  clock: "Time format", displayTz: "Time zone", backupEvery: "Backup schedule", backupAt: "Backup time", backupKeep: "Copies kept", backupDir: "Backup folder", sideCollapsed: "Sidebar", keepSaved: "Keep saved articles", deleteAfter: "Delete old articles",
  developerTools: "Developer tools", coverageSort: "Coverage sort", coverageMinSources: "Coverage minimum outlets", coverageSources: "Coverage feed selections",
};
const WORDS = {
  provider: { local: "Built-in", api_server: "API server", off: "Off" }, apiTokens: { 0: "No limit" }, fulltext: { own: "Own extractor", feed: "Feed only", reader: "Own extractor" },
  chatServer: { always: "Always on", runs: "Only for runs" }, backupEvery: { Daily: "Every day", Weekly: "Mondays" },
  ovRank: { trending: "Trending", covered: "Most covered", rising: "Rising", newest: "Newest" },
  coverageSort: { outlets: "Most outlets", newest: "Newest coverage", gaps: "Most coverage gaps" },
  coverageMinSources: { 0: "App default" },
  readFont: { sans: "Sans", serif: "Serif", mono: "Mono" },
  readLeading: { tight: "Tight", standard: "Standard", airy: "Airy" },
  readWidth: { narrow: "Narrow", standard: "Standard", wide: "Wide" },
  paraGap: { compact: "Compact", standard: "Standard", roomy: "Roomy" },
  listDensity: { comfortable: "Comfortable", compact: "Compact" },
  uiFont: { sans: "Inter", system: "System", mono: "Mono" },
  headFont: { serif: "Serif", sans: "Sans", mono: "Mono" },
  theme: { dark: "Dark", light: "Light", system: "System" }, clock: { "24h": "24-hour", "12h": "12-hour" }, readerSize: { small: "Small", standard: "Standard", large: "Large" }, summaryStyle: { written: "Written", lines: "Outlets' sentences" }, muteMode: { fold: "One folded line", hide: "Nothing" },
};
const UNITS = { window: " h", furnitureDays: " days", fetchTimeout: " s", fetchGap: " s" };
function shown(k, v) {
  if (k === "folderTones" || k === "folderRules" || k === "folderOrder") return null;  // too much for a line
  if (k === "mute" || k === "alerts") return v.length ? v.join(", ") : "none";
  if (k === "muteStories" || k === "follow") return plural(v.length, "story", "stories");
  if (k === "alertMin") return `${v}+ outlets`;
  if (k === "mySources") return plural(v.length, "feed");
  if (k === "sideCollapsed") return v ? "Icons only" : "Names";
  if (typeof v === "boolean") return v ? "On" : "Off";
  if (k === "deleteAfter") return v ? `${v} days` : "Never";
  if (k === "staleAfter" || k === "storyStaleAfter") return plural(v / 24, "day");
  if (k === "hue") return ACCENTS.find(a => a[1] === v)?.[0] ?? String(v);
  if (k === "displayTz") return v ? v.replaceAll("_", " ") : "Server setting";
  if (k === "backupDir") return v || "The app's own folder";
  if (k === "backupKeep") return plural(v, "copy", "copies");
  if (k.startsWith("fetch") && !v) return "Default";
  return WORDS[k]?.[v] ?? (SHOW[k] ? SHOW[k](v) : `${v}${UNITS[k] || ""}`);
}

const byPage = (a, b) => Object.keys(NAMES).indexOf(a.key) - Object.keys(NAMES).indexOf(b.key);
const changeLine = x => `<li><span>${esc(NAMES[x.key] || x.key)}</span><span>${shown(x.key, x.to) === null ? "differs" : `${esc(shown(x.key, x.from))} → <b>${esc(shown(x.key, x.to))}</b>`}</span></li>`;

/* ── back to the defaults ── */
// What the reader made rather than set stays: follows, mutes, alerts, and how folders look, sort and are ordered.
const KEPT = ["follow", "mute", "muteStories", "alerts", "folderTones", "folderRules", "folderOrder", "mySources", "coverageSources"];
// A model turned off stays off, so a reset never starts one.
const resetKeys = () => Object.keys(DEFAULTS).filter(k => !KEPT.includes(k) && !(k === "provider" && S.provider === "off"));
let reviewedReset;
export function confirmReset() {
  const changes = resetKeys().filter(k => NAMES[k] && JSON.stringify(S[k]) !== JSON.stringify(DEFAULTS[k]))
    .map(key => ({ key, from: S[key], to: DEFAULTS[key] })).sort(byPage);
  reviewedReset = Object.fromEntries(changes.map(x => [x.key, structuredClone(x.from)]));
  const fewer = S.backupKeep > DEFAULTS.backupKeep;
  openModal(`<div class="m-head"><h3>Reset settings?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body rs">${changes.length ? `<p style="margin:0">${plural(changes.length, "setting")} ${changes.length === 1 ? "goes" : "go"} back to ${changes.length === 1 ? "its default" : "their defaults"}:</p>
      <ul class="rs-changes">${changes.map(changeLine).join("")}</ul>` : `<p style="margin:0">Every setting is at its default already.</p>`}
      <p class="note">Your follows, muted words and stories, alert words and folders stay as they are.${S.provider === "off" ? " The model stays off." : ""}</p></div>
    ${fewer ? `<div class="warnbox rs-warn" role="alert">${I("alert")}<span>Only ${DEFAULTS.backupKeep} backup copies are kept after this. The next backup deletes the oldest ones past that.</span></div>` : ""}
    <div class="m-foot"><button class="btn" data-act="close" autofocus>${changes.length ? "Cancel" : "Close"}</button>${changes.length ? `<button class="btn tone t-rose" data-act="resetgo">${I("refresh")}Reset ${plural(changes.length, "setting")}</button>` : ""}</div>`, "wide");
}
export async function resetSettings() {
  const expected = reviewedReset;
  if (!expected) return;
  reviewedReset = null;
  if (!await flushSettings()) { modal.close(); return; }
  try {
    await api.post("/api/settings/reset", expected);
    reloadHere("Settings reset", "refresh");
  } catch (e) {
    if (e.message.startsWith("POST /api/settings/reset: 409 ")) {
      reloadHere("Settings changed. Review them before resetting.", "alert");
    } else {
      modal.close();
      toast("rose", "alert", e.message);
    }
  }
}

/* ── deleting old articles ── */
// Asks before a choice that deletes more than the one in force. False when it deletes no more, so it can just be set.
export function confirmDelete(days) {
  if (!days || (S.deleteAfter && days >= S.deleteAfter)) return false;
  const button = n => `${I("trash")}${n ? `Delete ${n.toLocaleString("en-US")} ${n === 1 ? "article" : "articles"}` : `Delete after ${days} days`}`;
  openModal(`<div class="m-head"><h3>Delete articles older than ${days} days?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><p style="margin:0" id="delCount" role="status">Counting the articles…</p>
      <p class="note">They go for good at the next fetch, with run history that old, and it repeats from then on. Bookmarked stories stay, and so does each feed's latest article.</p></div>
    <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-rose" id="delGo" disabled data-act="setsure" data-k="deleteAfter" data-val="${days}">${button(0)}</button></div>`);
  // A canceled preview may finish after a new dialog opens with the same element IDs.
  const count = $("#delCount"), confirm = $("#delGo");
  api.get(`/api/storage/old?days=${days}`).then(({ days: requested, articles: n }) => {
    if (requested !== days || !Number.isSafeInteger(n) || n < 0) throw new Error("Invalid article count");
    count.innerHTML = n ? `<b>${n.toLocaleString("en-US")} ${n === 1 ? "article" : "articles"}</b> would be deleted now.` : "Nothing is that old yet.";
    confirm.innerHTML = button(n);
    confirm.disabled = false;
  }).catch(() => { count.textContent = "Could not count the articles. Cancel and try again."; });
  return true;
}

/* ── restoring an export ── */
let picked = null;  // { text, report } of the file being looked at
const refusal = e => e.message.replace(/^POST \S+: /, "");
const send = (text, query = "") => api.postRaw(`/api/restore${query}`, text, "application/json");

export async function previewRestore(file) {
  if (file.size > 32 * 1024 * 1024) { toast("rose", "alert", "That file is too large"); return; }
  let text, report;
  try { text = await file.text(); report = await send(text); }
  catch (e) { toast("rose", "alert", refusal(e)); return; }
  picked = { text, report };
  openModal(dialog(file.name, report), "wide");
}

const additions = r => r.folders.add.length + r.feeds.add.length + r.saved.add;
function dialog(name, r) {
  const counts = (add, have, invalid, kept) => [`<b>${add}</b> to add`, have ? `${have} ${kept}` : "", invalid ? `<span class="rs-bad">${invalid} can't be restored</span>` : ""].filter(Boolean).join(" · ");
  const row = (label, text) => `<div class="rs-row"><span>${label}</span><span>${text}</span></div>`;
  const list = (title, items) => items.length ? `<details class="rs-more"><summary>${title}</summary><ul>${items.join("")}</ul></details>` : "";
  const changes = [...r.settings.changes].sort(byPage);
  const age = changes.find(x => x.key === "deleteAfter"), harsher = age && age.to && (!age.from || age.to < age.from);
  const when = r.exported && !Number.isNaN(Date.parse(r.exported)) ? ` · exported ${new Date(r.exported).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}` : "";
  return `<div class="m-head"><h3>Restore from this export?<div class="tag" style="margin-top:3px">${esc(name)}${when}</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body rs">
      ${row("Folders", counts(r.folders.add.length, r.folders.have, r.folders.invalid, "already here"))}
      ${list("New folders", r.folders.add.map(n => `<li><span>${esc(n)}</span></li>`))}
      ${row("Feeds", counts(r.feeds.add.length, r.feeds.have, r.feeds.invalid, "already here"))}
      ${list("New feeds, and the address each is fetched from", r.feeds.add.map(f => `<li><span>${esc(f.name)} <small>${esc(f.folder)}</small></span><code>${esc(f.url)}</code></li>`))}
      ${row("Saved articles", counts(r.saved.add, r.saved.have, r.saved.invalid, "already saved"))}
      <p class="note">Folders, feeds and saved articles you already have stay as they are.</p>
      <label class="rs-check"><input type="checkbox" id="rsSettings" ${changes.length ? "" : "disabled"}><span>${changes.length ? `Also replace my settings with the file's (${plural(changes.length, "change")})` : "The file's settings match yours."}</span></label>
      <div id="rsChanges" hidden>
        <ul class="rs-changes">${changes.map(changeLine).join("")}</ul>
      </div>
      ${r.settings.ignored.length ? `<p class="note">Left out because this version can't use them: ${esc(r.settings.ignored.join(", "))}.</p>` : ""}
    </div>
    ${harsher ? `<div class="warnbox rs-warn" id="rsWarn" role="alert" hidden>${I("alert")}<span>This deletes articles older than ${age.to} days, for good, at the next fetch. Saved articles are kept.</span></div>` : ""}
    <div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button class="btn primary" data-act="restoreapply" ${additions(r) ? "" : "disabled"}>${I("upload")}Restore</button></div>`;
}
export function paintRestore() {
  const on = $("#rsSettings").checked;
  $("#rsChanges").hidden = !on;
  if ($("#rsWarn")) $("#rsWarn").hidden = !on;
  $('[data-act="restoreapply"]').disabled = !(on || additions(picked.report));
}
export async function applyRestore(button) {
  const replace = !!$("#rsSettings")?.checked;
  button.disabled = true;
  if (!await flushSettings()) { button.disabled = false; return; }
  try {
    const r = await send(picked.text, `?apply=true&settings=${replace}`);
    modal.close();
    reloadHere(`Restored ${plural(r.feeds.add.length, "feed")}, ${plural(r.folders.add.length, "folder")} and ${plural(r.saved.add, "saved article")}${r.settings.replaced ? " · settings replaced" : ""}`, "upload");
  } catch (e) { button.disabled = false; toast("rose", "alert", refusal(e)); }
}
