// Settings view. Split from demo/app.js in phase 3; model fields reflect the llama.cpp servers.
import { api } from "../api.js";
import { grain } from "../grain.js";
import { refresh } from "../live.js";
import { seg } from "./common.js";
import { timeline } from "./digest.js";
import { D, FOLDERS, S, SECRET, articles, cutoffOf, feedsIn, indep, live, rankCmp, secPerArticle, st, stories, toneOf, words } from "../state.js";
import { tip } from "../ui.js";
import { $, I, durStr, esc, plural, span } from "../util.js";

/* ── settings ── */
export const ACCENTS = [["Amber", 32, 92], ["Ember", 12, 85], ["Signal", 150, 62], ["Ice", 200, 80], ["Violet", 262, 70], ["Newsprint", 40, 10]];
export const TONES = ["sky", "pink", "green", "amber", "violet", "teal", "indigo", "orange", "rose", "slate"];
export function estimate() {
  const q = live().filter(s => indep(s) >= cutoffOf(s.folder)).sort(rankCmp), take = q.slice(0, S.cap);
  const arts = take.reduce((n, s) => n + Math.min(s.feeds.size, 6), 0), per = secPerArticle();
  return `At <b>${S.cutoff}+ sources</b>, <b>${q.length}</b> of today's stories qualify and the cap takes <b>${take.length}</b>. That's about <b>${arts}</b> articles${per ? `, roughly <b>${durStr(arts * per)}</b> of ${S.provider === "api" ? "API" : "CPU"} time per day at the measured ${per.toFixed(1)} s per article` : `. Time per article is measured after the first extraction (or by scripts/bench.py)`}.`;
}
export const field = (label, ctl, hint = "") => `<div class="field"><span class="lab">${label}</span><div>${ctl}</div>${hint ? `<div class="hint">${hint}</div>` : ""}</div>`;
export const input = (k, type = "text", attrs = "") => `<input type="${type}" data-set="${k}" value="${esc(S[k])}" ${attrs}>`;
export const select = (k, opts) => `<select data-set="${k}">${opts.map(o => `<option ${String(S[k]) === String(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
export const SHOW = { trunc: v => `${v} tok`, cutoff: v => `${v}+`, cap: v => `${v}/day`, sim: v => (+v).toFixed(3), grain: v => Math.round(v * 100) + "%", glow: v => Math.round(v * 100) + "%" };
export const range = (k, min, max, step) => `<div class="range"><input type="range" data-set="${k}" min="${min}" max="${max}" step="${step}" value="${S[k]}"><output data-out="${k}">${SHOW[k](S[k])}</output></div>`;
export const toggle = k => `<button class="switch" role="switch" aria-checked="${!!S[k]}" data-act="toggle" data-k="${k}"></button>`;
export const segSet = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="set" data-k="${k}" data-val="${v}" aria-pressed="${String(S[k]) === String(v)}">${l}</button>`).join("")}</div>`;
export function viewSettings() {
  const conn = st.conn ? `<span class="tag" style="margin-left:10px;color:${st.conn === "…" ? "var(--faint)" : st.connOk ? "var(--ok)" : "var(--err)"}">${esc(st.conn)}</span>` : "";
  const chat = st.llm?.chat;
  const model = S.provider === "local"
    ? field("Chat server", `<code>${esc(D.llm?.chat_url || "")}</code>`, "llama.cpp llama-server, started by scripts/llama.sh from config/models.toml.") + field("Model", `<span>${esc(chat?.ok ? chat.model : chat ? `not loaded · chat server ${chat.state}` : "press Test connection")}</span>`, "One model per server process. To change it, edit config/models.toml and restart scripts/llama.sh.") + field("Context", `<span>${chat?.ok ? `n_ctx ${chat.n_ctx ?? "?"} · ${plural(chat.slots ?? 1, "slot")}` : "unknown until the server answers"}</span>`, "Fixed when the server starts (-c, split across -np slots).") + field("Input truncation", range("trunc", 500, 2000, 250), "Most facts live in the opening paragraphs. Cut by tokens with the server's tokenizer.") + field("", `<button class="btn" data-act="testconn">${I("zap")}Test connection</button>${conn}`)
    : S.provider === "api"
      ? field("Provider", select("apiProvider", ["Anthropic", "OpenAI-compatible"])) + field("Base URL", input("apiBase")) + field("API key", `<input type="password" data-secret="apiKey" value="" placeholder="${SECRET.apiKeySet ? "Set · paste a new key to replace" : "Not set · paste a key"}" autocomplete="off">${SECRET.apiKeySet ? `<button class="btn sm ghost" data-act="clearkey" style="margin-top:8px">${I("x")}Remove key</button>` : ""}`, `${SECRET.apiKeySet ? "<b>Set.</b> " : ""}Kept on the server; never sent back to the browser.`) + field("Model", input("apiModel", "text", 'placeholder="claude-haiku-5-5"')) + `<div class="warnbox">${I("alert")}<span>With an API, the first ~${S.trunc} tokens of each Tier B article leave your network. Coverage, blindspots and headlines never need a model.</span></div>` + field("", `<button class="btn" data-act="testconn">${I("zap")}Test connection</button>${conn}`)
      : `<div class="callout t-slate" style="margin-top:6px">${I("info")}<div><h4>Tally-only mode</h4><p>Digest, coverage, timeline, blindspots and headlines all work without a model. Fact extraction is skipped.</p></div></div>`;
  return `<div class="set-grid">
    <div class="set-col">
    <section class="panel t-orange"><header><h3>${I("cpu")}Model</h3><span class="pmeta">local model or your own API key</span></header>${field("Provider", segSet("provider", [["local", "Local · llama.cpp"], ["api", "API key"], ["off", "Off"]]))}${model}</section>
    <section class="panel t-green"><header><h3>${I("zap")}Extraction</h3><span class="pmeta">Tier B</span></header>
      ${field("Importance cutoff", range("cutoff", 2, 8, 1), "Independent sources needed before facts are extracted. Folders can override.")}${field("Daily cap", range("cap", 1, 30, 1), "Hard limit on clusters sent to the model each day.")}
      ${field("Quote matching", select("gate", ["normalized", "strict"]), "normalized ignores curly quotes, case and whitespace.")}${field("Show dropped facts", toggle("showDropped"), "Every fact also has to carry its quote's numbers and keep its attribution. Rules only, no model.")}
      <div class="est" id="est">${estimate()}</div></section>
    <section class="panel t-sky"><header><h3>${I("folder")}Folders</h3><span class="pmeta">cutoff and schedule per folder</span></header>
      ${FOLDERS.map(fo => { const r = S.folderRules[fo.id] || {}, sel = (k, opts) => `<select data-frule="${fo.id}:${k}" aria-label="${k}">${opts.map(([v, l]) => `<option value="${v}" ${String(r[k] || "") === String(v) ? "selected" : ""}>${l}</option>`).join("")}</select>`;
        return `<div class="folder-row t-${toneOf(fo.id)}"><span class="nm">${I("folder")}${esc(fo.name)}<span class="tag">${plural(feedsIn(fo.id).length, "feed")}</span></span><div class="swatches">${TONES.map(t => `<button data-act="ftone" data-f="${fo.id}" data-t="${t}" aria-pressed="${toneOf(fo.id) === t}" aria-label="${t}" style="--c:var(--c-${t})"><i></i></button>`).join("")}</div>
          <div class="rules"><label><span>Cutoff</span>${sel("cutoff", [["", `Default · ${S.cutoff}+`], ...[2, 3, 4, 5, 6, 8].map(n => [n, n + "+"])])}</label><label><span>Schedule</span>${sel("schedule", [["", "Default"], ["Every 30 min", "30 min"], ["Hourly", "Hourly"], ["Every 3 hours", "3 hours"]])}</label></div></div>`; }).join("")}
      ${field("Cluster within folders", toggle("perFolder"), "Off: one story can gather articles from every folder.")}</section>
    <section class="panel t-slate"><header><h3>${I("mute")}Mute</h3><span class="pmeta">collapsed, still counted</span></header>
      <div class="mute-box">${S.mute.map(w => `<span class="chip plain">${esc(w)}<button data-act="unmute" data-w="${esc(w)}" aria-label="Unmute ${esc(w)}">${I("x")}</button></span>`).join("")}<input id="muteIn" placeholder="${S.mute.length ? "Add a word" : "Add a word, e.g. GTA"}" aria-label="Mute a word"></div>
      <p class="note">Stories whose headlines contain a muted word fold into one line in each list. Coverage numbers ignore mutes.</p></section>
    </div>
    <div class="set-col">
    <section class="panel t-violet"><header><h3>${I("grid")}Clustering</h3><span class="pmeta">no LLM</span></header>
      ${field("Rolling window", segSet("window", [[48, "48 h"], [72, "72 h"]]))}${field("Keep saved articles", toggle("keepSaved"), "Saved articles stay in Saved after they leave the window. Off: Saved lists only those inside it.")}${field("Similarity threshold", range("sim", 0.85, 0.99, 0.002), "How alike an article and a story must be to join: meaning, plus shared uncommon words.")}
      ${field("Embedder", `<span>${esc(D.llm?.embed_name || "")}</span>`, `Embed server <code>${esc(D.llm?.embed_url || "")}</code>. Changing the model re-embeds every article.`)}${field("Entity / time check", toggle("sanity"), "Refuse merges that share no named entity or are over 36 h apart.")}</section>
    <section class="panel t-teal"><header><h3>${I("rss")}Ingest &amp; notify</h3></header>
      ${field("Reader", `<span>Built-in fetcher</span>`, "Fetches the feeds itself, with conditional requests. Miniflux / FreshRSS sync (read state, stars) comes in phase 8.")}
      ${field("Full text", segSet("fulltext", [["own", "Own extractor"], ["feed", "Feed only"]]), "Per-feed method in Sources → feed settings.")}${field("Junk text check", segSet("furnitureDays", [[7, "7 days"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "A site can give a block of other headlines in place of the article, caught when two of its pages open the same way. How far back to compare; pages just fetched are always included.")}${field("Schedule", select("schedule", ["Every 30 min", "Hourly", "Every 3 hours"]), "Folders can override. Off on fixture data.")}
      ${field("ntfy topic", input("ntfy", "text", 'placeholder="Off"'), `Posted to <code>${esc(D.ntfyBase || "")}</code> when a run finishes. Empty: nothing is sent. On a public server, anyone who knows the topic can read it.`)}${field("Only changes", toggle("ntfyChanges"), "Ping only for stories that grew or were edited since the last digest.")}${field("", `<button class="btn" data-act="ntfytest">${I("bell")}Send test ping</button>`)}</section>
    <section class="panel t-accent"><header><h3>${I("sun")}Appearance</h3></header>
      ${field("Theme", segSet("theme", [["dark", "Dark"], ["light", "Light"], ["system", "System"]]))}
      ${field("Time format", segSet("clock", [["24h", "24-hour"], ["12h", "12-hour"]]))}
      ${field("Brand accent", `<div class="swatches">${ACCENTS.map(([nm, h, s]) => `<button data-act="accent" data-h="${h}" data-s="${s}" aria-pressed="${S.hue === h && S.sat === s}" aria-label="${nm}" data-tip="${esc(`<b>${nm}</b>`)}" style="--c:hsl(${h} ${s}% 60%)"><i></i></button>`).join("")}</div>`, "Navigation and buttons. Modules keep their own colours.")}
      ${field("Film grain", range("grain", 0, 0.3, 0.01))}${field("Glow", range("glow", 0, 1.6, 0.1))}
      ${field("", `<button class="btn" data-act="reset">${I("refresh")}Reset settings</button>`)}</section>
    <section class="panel t-indigo"><header><h3>${I("download")}Data</h3></header>
      ${field("Delete old articles", segSet("deleteAfter", [[0, "Never"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "Older articles are deleted for good at the next fetch, and so is run and fetch history that old. Kept: saved articles with the rest of their story, each source's latest article, and the latest run records.")}
      ${field("Import OPML", `<label class="btn">${I("upload")}Choose file<input type="file" id="opmlIn" accept=".opml,.xml,text/xml" hidden></label>`, "Adds feeds and folders from your reader's export. Duplicates are skipped.")}
      ${field("Export", `<button class="btn" data-act="export">${I("download")}Config and bookmarks</button>`, "One JSON file: settings, folders, feeds with your tags, and saved articles.")}</section>
    </div>
  </div>`;
}
export function applySettings() {
  const root = document.documentElement;
  const theme = S.theme === "system" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : S.theme;
  const changed = root.dataset.theme !== theme;
  root.dataset.theme = theme;
  root.style.setProperty("--hue", S.hue); root.style.setProperty("--acc-s", S.sat + "%");
  root.style.setProperty("--grain", S.grain); root.style.setProperty("--glow", S.glow);
  $('meta[name="theme-color"]').content = theme === "light" ? "#f5f2ea" : "#000000";
  if (changed) grain.build();
}
