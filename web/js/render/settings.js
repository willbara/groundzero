// Settings view. Split from demo/app.js in phase 3; model fields reflect the llama.cpp servers.
import { api } from "../api.js";
import { grain } from "../grain.js";
import { refresh } from "../live.js";
import { seg } from "./common.js";
import { timeline } from "./digest.js";
import { D, FOLDERS, S, articles, cutoffOf, feedsIn, indep, live, rankCmp, secPerArticle, st, stories, toneOf } from "../state.js";
import { tip } from "../ui.js";
import { $, I, durStr, esc, plural, span } from "../util.js";

/* ── settings ── */
export const ACCENTS = [["Amber", 32, 92], ["Ember", 12, 85], ["Signal", 150, 62], ["Ice", 200, 80], ["Violet", 262, 70], ["Newsprint", 40, 10]];
export const TONES = ["sky", "pink", "green", "amber", "violet", "teal", "indigo", "orange", "rose", "slate"];
export function estimate() {
  const q = live().filter(s => indep(s) >= cutoffOf(s.folder)).sort(rankCmp), take = q.slice(0, S.cap);
  const arts = take.reduce((n, s) => n + Math.min(s.feeds.size, 6), 0), per = secPerArticle();
  return `At <b>${S.cutoff}+ sources</b>, <b>${q.length}</b> of the stories qualify and the cap takes <b>${take.length}</b>. That's about <b>${arts}</b> articles${per ? `, roughly <b>${durStr(arts * per)}</b> of CPU time at the measured ${per.toFixed(1)} s per article` : `. Time per article is measured after the first extraction (or by scripts/bench.py)`}.`;
}
export const field = (label, ctl, hint = "") => `<div class="field"><span class="lab">${label}</span><div>${ctl}</div>${hint ? `<div class="hint">${hint}</div>` : ""}</div>`;
export const input = (k, type = "text", attrs = "") => `<input type="${type}" data-set="${k}" value="${esc(S[k])}" ${attrs}>`;
export const select = (k, opts) => `<select data-set="${k}">${opts.map(o => `<option ${String(S[k]) === String(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
export const SHOW = { minSources: v => `${v}+`, trunc: v => `${v} tok`, cutoff: v => `${v}+`, cap: v => `${v}/day`, sim: v => (+v).toFixed(3), grain: v => Math.round(v * 100) + "%", glow: v => Math.round(v * 100) + "%" };
export const range = (k, min, max, step) => `<div class="range"><input type="range" data-set="${k}" min="${min}" max="${max}" step="${step}" value="${S[k]}"><output data-out="${k}">${SHOW[k](S[k])}</output></div>`;
export const toggle = k => `<button class="switch" role="switch" aria-checked="${!!S[k]}" data-act="toggle" data-k="${k}"></button>`;
export const segSet = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="set" data-k="${k}" data-val="${v}" aria-pressed="${String(S[k]) === String(v)}">${l}</button>`).join("")}</div>`;
export function viewSettings() {
  const conn = st.conn ? `<span class="tag" style="margin-left:10px;color:${st.conn === "…" ? "var(--faint)" : st.connOk ? "var(--ok)" : "var(--err)"}">${esc(st.conn)}</span>` : "";
  const chat = st.llm?.chat;
  const model = S.provider === "local"
    ? field("Chat server", `<code>${esc(D.llm?.chat_url || "")}</code>`) + field("Model", `<span>${esc(chat?.ok ? chat.model : chat ? `not loaded · chat server ${chat.state}` : "press Test connection")}</span>`) + field("Context", `<span>${chat?.ok ? `n_ctx ${chat.n_ctx ?? "?"} · ${plural(chat.slots ?? 1, "slot")}` : "unknown until the server answers"}</span>`) + field("Input truncation", range("trunc", 500, 2000, 250)) + field("", `<button class="btn" data-act="testconn">${I("zap")}Test connection</button>${conn}`)
    : `<div class="callout t-slate" style="margin-top:6px">${I("info")}<div><h4>Tally-only mode</h4><p>Digest, coverage, timeline, blindspots and headlines all work without a model. Fact extraction is skipped.</p></div></div>`;
  return `<div class="set-grid">
    <div class="set-col">
    <section class="panel t-orange"><header><h3>${I("cpu")}Model</h3></header>${field("Provider", segSet("provider", [["local", "Local · llama.cpp"], ["off", "Off"]]))}${model}</section>
    <section class="panel t-green"><header><h3>${I("zap")}Extraction</h3></header>
      ${field("Importance cutoff", range("cutoff", 2, 8, 1), "Sources needed before facts are extracted.")}${field("Daily cap", range("cap", 1, 30, 1))}
      ${field("Quote matching", select("gate", ["normalized", "strict"]), "normalized ignores quote style, case and spacing.")}${field("Show dropped facts", toggle("showDropped"), "Lists the facts that failed the check.")}
      <div class="est" id="est">${estimate()}</div></section>
    <section class="panel t-sky"><header><h3>${I("folder")}Folders</h3></header>
      ${FOLDERS.map(fo => { const r = S.folderRules[fo.id] || {}, sel = (k, opts) => `<select data-frule="${fo.id}:${k}" aria-label="${k}">${opts.map(([v, l]) => `<option value="${v}" ${String(r[k] || "") === String(v) ? "selected" : ""}>${l}</option>`).join("")}</select>`;
        return `<div class="folder-row t-${toneOf(fo.id)}"><span class="nm">${I("folder")}${esc(fo.name)}<span class="tag">${plural(feedsIn(fo.id).length, "feed")}</span></span><div class="swatches">${TONES.map(t => `<button data-act="ftone" data-f="${fo.id}" data-t="${t}" aria-pressed="${toneOf(fo.id) === t}" aria-label="${t}" style="--c:var(--c-${t})"><i></i></button>`).join("")}</div>
          <div class="rules"><label><span>Cutoff</span>${sel("cutoff", [["", `Default · ${S.cutoff}+`], ...[2, 3, 4, 5, 6, 8].map(n => [n, n + "+"])])}</label><label><span>Schedule</span>${sel("schedule", [["", "Default"], ["Every 30 min", "30 min"], ["Hourly", "Hourly"], ["Every 3 hours", "3 hours"]])}</label></div></div>`; }).join("")}</section>
    <section class="panel t-slate"><header><h3>${I("mute")}Mute</h3></header>
      <div class="mute-box">${S.mute.map(w => `<span class="chip plain">${esc(w)}<button data-act="unmute" data-w="${esc(w)}" aria-label="Unmute ${esc(w)}">${I("x")}</button></span>`).join("")}<input id="muteIn" placeholder="${S.mute.length ? "Add a word" : "Add a word, e.g. GTA"}" aria-label="Mute a word"></div>
      <p class="note">Muted stories fold into one line.</p></section>
    </div>
    <div class="set-col">
    <section class="panel t-violet"><header><h3>${I("grid")}Clustering</h3></header>
      ${field("Minimum sources", range("minSources", 2, 10, 1), "Outlets needed to list a story. Copies count once.")}
      ${field("Rolling window", segSet("window", [[48, "48 h"], [72, "72 h"]]))}${field("Keep saved articles", toggle("keepSaved"), "Off: saved articles leave Saved with the window.")}${field("Similarity threshold", range("sim", 0.85, 0.99, 0.002))}
      ${field("Embedder", `<span>${esc(D.llm?.embed_name || "")}</span>`)}${field("Entity / time check", toggle("sanity"))}</section>
    <section class="panel t-teal"><header><h3>${I("rss")}Ingest &amp; notify</h3></header>
      ${field("Reader", `<span>Built-in fetcher</span>`)}
      ${field("Full text", segSet("fulltext", [["own", "Own extractor"], ["feed", "Feed only"]]))}${field("Junk text check", segSet("furnitureDays", [[7, "7 days"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "How far back to look for a repeated junk opening.")}${field("Schedule", select("schedule", ["Every 30 min", "Hourly", "Every 3 hours"]))}
      ${field("ntfy topic", input("ntfy", "text", 'placeholder="Off"'), `Posts to <code>${esc(D.ntfyBase || "")}</code>. On a public server, anyone who knows the topic can read it.`)}${field("Only changes", toggle("ntfyChanges"), "Only stories that grew or were edited.")}${field("", `<button class="btn" data-act="ntfytest">${I("bell")}Send test ping</button>`)}</section>
    <section class="panel t-accent"><header><h3>${I("sun")}Appearance</h3></header>
      ${field("Theme", segSet("theme", [["dark", "Dark"], ["light", "Light"], ["system", "System"]]))}
      ${field("Time format", segSet("clock", [["24h", "24-hour"], ["12h", "12-hour"]]))}
      ${field("Brand accent", `<div class="swatches">${ACCENTS.map(([nm, h, s]) => `<button data-act="accent" data-h="${h}" data-s="${s}" aria-pressed="${S.hue === h && S.sat === s}" aria-label="${nm}" data-tip="${esc(`<b>${nm}</b>`)}" style="--c:hsl(${h} ${s}% 60%)"><i></i></button>`).join("")}</div>`)}
      ${field("Film grain", range("grain", 0, 0.3, 0.01))}${field("Glow", range("glow", 0, 1.6, 0.1))}
      ${field("", `<button class="btn" data-act="reset">${I("refresh")}Reset settings</button>`)}</section>
    <section class="panel t-indigo"><header><h3>${I("download")}Data</h3></header>
      ${field("Delete old articles", segSet("deleteAfter", [[0, "Never"], [14, "14 days"], [30, "30 days"], [90, "90 days"]]), "Older articles are deleted for good at the next fetch, and so is run and fetch history that old. Kept: saved articles with the rest of their story, each source's latest article, and the latest run records.")}
      ${field("Import OPML", `<label class="btn">${I("upload")}Choose file<input type="file" id="opmlIn" accept=".opml,.xml,text/xml" hidden></label>`, "Adds feeds and folders. Skips duplicates.")}
      ${field("Export", `<button class="btn" data-act="export">${I("download")}Export</button>`, "Settings, folders, feeds and saved articles, as JSON.")}</section>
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
