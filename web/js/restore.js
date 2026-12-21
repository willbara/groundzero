// Restoring a JSON export. The server first says what it would add and change; nothing happens until that is confirmed.
import { api } from "./api.js";
import { reloadHere } from "./live.js";
import { modal, openModal } from "./modals.js";
import { SHOW } from "./render/settings.js";
import { flushSettings } from "./state.js";
import { toast } from "./ui.js";
import { $, I, esc, plural } from "./util.js";

// each setting under the name the Settings page gives it, in the page's order
const NAMES = {
  provider: "Model provider", apiTokens: "Token limit per run", trunc: "Input truncation", cutoff: "Importance cutoff", cap: "Stories per run",
  gate: "Quote matching", showDropped: "Show dropped facts", minSources: "Minimum sources", window: "Rolling window",
  ovRank: "Overview ranking", storyStaleAfter: "Story stale after", ovTop: "Stories per category", digestSort: "Digest sort",
  sim: "Similarity threshold", sanity: "Entity / time check", schedule: "Default schedule", extractEvery: "Extract facts", staleAfter: "Mark a source stale after",
  fetchTimeout: "Request timeout", fetchTotal: "Feeds at once", fetchPerHost: "Feeds at once per site",
  fetchGap: "Pause per site", fulltext: "Full text", fetchPages: "Article pages per run", furnitureDays: "Junk text check",
  headlineImages: "Headline pictures", fetchImages: "Pictures per run", folderTones: "Folder colours",
  folderRules: "Folder rules", folderOrder: "Folder order", mySources: "Sources you read", mute: "Muted words", muteStories: "Muted stories", muteMode: "Muted stories show as",
  alerts: "Watch for", alertMin: "Outlets needed", alertDesktop: "Desktop notifications", follow: "Followed stories", theme: "Theme", hue: "Brand accent",
  sat: "Brand accent strength", glow: "Glow", readFont: "Reading font", readLeading: "Line spacing", paraGap: "Paragraph spacing",
  uiScale: "Interface scale", readWidth: "Reader width", listDensity: "List density", uiFont: "Interface font", headFont: "Headline font", readerSize: "Text size", summaryStyle: "Summary style",
  clock: "Time format", displayTz: "Time zone", backupEvery: "Backup schedule", backupKeep: "Copies kept", sideCollapsed: "Feeds sidebar", keepSaved: "Keep saved articles", deleteAfter: "Delete old articles",
  developerTools: "Developer tools", coverageSort: "Coverage sort", coverageMinSources: "Coverage minimum sources", coverageSources: "Coverage source selections",
};
const WORDS = {
  provider: { local: "Built-in", api_server: "API server", off: "Off" }, apiTokens: { 0: "No limit" }, fulltext: { own: "Own extractor", feed: "Feed only", reader: "Own extractor" },
  ovRank: { trending: "Trending", covered: "Most covered", rising: "Rising", newest: "Newest" },
  coverageSort: { outlets: "Most independent sources", newest: "Newest coverage", gaps: "Most coverage gaps" },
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
  if (k === "mySources") return plural(v.length, "source");
  if (k === "sideCollapsed") return v ? "Hidden" : "Shown";
  if (typeof v === "boolean") return v ? "On" : "Off";
  if (k === "deleteAfter") return v ? `${v} days` : "Never";
  if (k === "staleAfter") return plural(v / 24, "day");
  if (k.startsWith("fetch") && !v) return "Default";
  return WORDS[k]?.[v] ?? (SHOW[k] ? SHOW[k](v) : `${v}${UNITS[k] || ""}`);
}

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
  const changes = [...r.settings.changes].sort((a, b) => Object.keys(NAMES).indexOf(a.key) - Object.keys(NAMES).indexOf(b.key));
  const change = x => `<li><span>${esc(NAMES[x.key] || x.key)}</span><span>${shown(x.key, x.to) === null ? "differs" : `${esc(shown(x.key, x.from))} → <b>${esc(shown(x.key, x.to))}</b>`}</span></li>`;
  const age = changes.find(x => x.key === "deleteAfter"), harsher = age && age.to && (!age.from || age.to < age.from);
  const when = r.exported && !Number.isNaN(Date.parse(r.exported)) ? ` · exported ${new Date(r.exported).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}` : "";
  return `<div class="m-head"><h3>Restore from this export?<div class="tag" style="margin-top:3px">${esc(name)}${when}</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body rs">
      ${row("Folders", counts(r.folders.add.length, r.folders.have, r.folders.invalid, "already here"))}
      ${list("New folders", r.folders.add.map(n => `<li><span>${esc(n)}</span></li>`))}
      ${row("Sources", counts(r.feeds.add.length, r.feeds.have, r.feeds.invalid, "already here"))}
      ${list("New sources, and the address each is fetched from", r.feeds.add.map(f => `<li><span>${esc(f.name)} <small>${esc(f.folder)}</small></span><code>${esc(f.url)}</code></li>`))}
      ${row("Saved articles", counts(r.saved.add, r.saved.have, r.saved.invalid, "already saved"))}
      <p class="note">Folders, sources and saved articles you already have stay as they are.</p>
      <label class="rs-check"><input type="checkbox" id="rsSettings" ${changes.length ? "" : "disabled"}><span>${changes.length ? `Also replace my settings with the file's (${plural(changes.length, "change")})` : "The file's settings match yours."}</span></label>
      <div id="rsChanges" hidden>
        <ul class="rs-changes">${changes.map(change).join("")}</ul>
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
    reloadHere(`Restored ${plural(r.feeds.add.length, "source")}, ${plural(r.folders.add.length, "folder")} and ${plural(r.saved.add, "saved article")}${r.settings.replaced ? " · settings replaced" : ""}`, "upload");
  } catch (e) { button.disabled = false; toast("rose", "alert", refusal(e)); }
}
