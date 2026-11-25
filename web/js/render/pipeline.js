// Pipeline view: live stage cards and run log (SSE), run history, workers, timing and the benchmark.
// Everything here is measured by the server; nothing is simulated.
import { api } from "../api.js";
import { extract } from "../extract.js";
import { renderStrip, renderTop } from "./chrome.js";
import { modelName } from "./common.js";
import { D, S, articles, isoMin, live, llmOn, multi, st, totals } from "../state.js";
import { tip, toast } from "../ui.js";
import { $, I, durStr, esc, fmt, plural, span } from "../util.js";

export const STAGES = [
  { k: "ingest", name: "Ingest", icon: "rss", tone: "sky" }, { k: "quality", name: "Text quality", icon: "layers", tone: "amber" },
  { k: "embed", name: "Embed", icon: "cpu", tone: "indigo" }, { k: "cluster", name: "Cluster", icon: "grid", tone: "violet" },
  { k: "tally", name: "Tally", icon: "hash", tone: "teal" }, { k: "extract", name: "Extract", icon: "zap", tone: "orange", llm: true },
  { k: "verify", name: "Verify", icon: "shield", tone: "green" }, { k: "diff", name: "Diff", icon: "neq", tone: "pink" },
  { k: "render", name: "Render", icon: "digest", tone: "slate" },
];
const dash = v => v ?? "–";
export function stageValues() {
  const t = totals(), q = { F: 0, P: 0, T: 0 }, rs = st.lastRun.stats || {};
  articles.forEach(a => { q[a.q]++; });
  return {
    ingest: [dash(rs.new), rs.fetched != null ? `new · ${rs.not_modified ?? 0} of ${rs.fetched} unchanged (304)` : `new · ${t.healthy} feeds ok`],
    quality: [`${q.F}·${q.P}·${q.T}`, "full · part · tease"],
    embed: [dash(rs.embedded), esc(D.llm?.embed_name || "")], cluster: [t.stories, `${t.copies} ${t.copies === 1 ? "copy" : "copies"} grouped`],
    tally: [multi().length, `${S.minSources}+ sources · no LLM`], extract: [llmOn() ? t.tierB : "off", llmOn() ? esc(modelName()) : "tally-only"],
    verify: [t.ok, `${t.moved} moved · ${t.bad} dropped`], diff: [t.differ, "figures differ"], render: [I("check"), `ntfy → ${esc(S.ntfy || "off")}`],
  };
}
export function stagesHTML() {
  const v = stageValues(), r = st.run;
  return STAGES.map((s, i) => {
    const cls = r.active ? (i === r.stage ? "active" : i > r.stage ? "wait" : "") : "";
    const val = r.active && i >= r.stage ? (i === r.stage ? Math.round(r.prog * 100) + "%" : "–") : v[s.k][0];
    return `<div class="stage t-${s.tone} ${cls}"><div class="st-top">${I(s.icon)}${s.llm ? '<span class="llm">LLM</span>' : ""}</div><div class="st-name">${s.name}</div><div class="st-v">${val}</div><div class="st-s">${v[s.k][1]}</div>${r.active && i === r.stage ? `<div class="progress"><i style="width:${Math.round(r.prog * 100)}%"></i></div>` : ""}</div>`;
  }).join("");
}
export const logHTML = () => st.log.length ? st.log.map(l => `<div><span class="ts">${fmt(l.at)}</span>${l.html}</div>`).join("")
  : `<div><span class="ts">${fmt(st.lastRun.at ?? 0)}</span>${st.lastRun.n ? `Run #${st.lastRun.n} finished.` : "No runs yet."} Press <span class="k">Run now</span> to start one.</div>`;

// Run history rows from GET /api/runs (stats are written by the runner).
export const historyRows = () => (D.runs || []).map(r => {
  const s = r.stats || {};
  return { n: r.id, at: fmt(isoMin(r.started_at)), status: r.status === "running" ? "run" : r.status, note: s.error || "",
    newItems: dash(s.new), stories: dash(s.stories), tierB: dash(s.tier_b), facts: dash(s.verified), dropped: dash(s.dropped),
    model: r.model || "–", prompt: r.prompt_version || "–", dur: s.took_s != null ? durStr(s.took_s) : "–" };
});

function timingPanel() {
  const t = D.timing || { n: 0 };
  if (!t.n) return `<div class="bench-metric" style="margin-top:14px"><h5><span style="color:var(--muted)">Where the time goes, per article</span><span>${esc(D.llm?.profile?.toUpperCase() || "CPU")}</span></h5><p class="note" style="margin:0">No extraction calls yet. Prompt processing vs generation is measured from llama-server's own timings once a run extracts facts.</p></div>`;
  const tot = t.prompt_ms + t.gen_ms || 1, p = Math.round(t.prompt_ms / tot * 100);
  return `<div class="bench-metric" style="margin-top:14px"><h5><span style="color:var(--muted)">Where the time goes, per article</span><span>${esc(D.llm?.profile?.toUpperCase() || "CPU")}</span></h5>
    <div class="split"><i class="a" style="flex:${p}">prompt processing ${p}%</i><i class="b" style="flex:${100 - p}">gen ${100 - p}%</i></div>
    <p class="note" style="margin:0">Measured over the last ${plural(t.n, "extraction call")}: ${(t.avg_ms / 1000).toFixed(1)} s per article. Input is cut to ${S.trunc} tokens.</p></div>`;
}

function workersPanel() {
  const chat = st.llm?.chat;
  const rows = (D.workers || []).map(w => {
    const state = chat ? chat.state : "unknown", dot = state === "ok" ? "ok" : state === "loading" ? "warn" : state === "unknown" ? "off" : "err";
    const what = chat?.ok ? `${esc(chat.model || "model")} · n_ctx ${chat.n_ctx ?? "?"} · ${plural(chat.slots ?? 1, "slot")}` : state === "unknown" ? "checking…" : `chat server ${esc(state)}${chat?.error ? ` · ${esc(chat.error)}` : ""}`;
    return `<div class="worker t-green">${I(w.kind === "gpu" ? "monitor" : "server")}<div class="meta"><div class="name">${esc(w.name)}</div><div class="desc">${esc(w.info?.desc || w.url)} · ${what}</div></div><span class="dot ${dot}"></span></div>`;
  }).join("");
  return rows + `<p class="note" style="margin:10px 0 0">One worker in v1. Handing jobs to a second machine (desktop-gpu) comes in phase 8.</p>`;
}

function benchPanel() {
  const b = D.bench || { rows: [] }, rows = (b.rows || []).filter(r => r.profile === "cpu");
  if (!rows.length) return `<section class="panel t-orange s5"><header><h3>${I("cpu")}Model benchmark</h3><span class="pmeta">none yet</span></header>
    <p class="note" style="margin:0">No benchmark has been run. <code>scripts/bench.py</code> runs each candidate in <code>config/models.toml</code> on the CPU profile under the target limits and writes the gate pass rate, facts per article, seconds per article and peak RAM here.</p></section>`;
  const cur = modelName();
  const metric = (tone, title, note, key, unit, digits = 0) => { const max = Math.max(...rows.map(r => r[key] || 0)) || 1; return `<div class="bench-metric t-${tone}"><h5><span>${title}</span><span>${note}</span></h5>${rows.map(r => `<div class="bench-row${r.model === cur ? " cur" : ""}"><span>${esc(r.model)}</span><span class="bar"><i style="width:${((r[key] || 0) / max * 100).toFixed(1)}%"></i></span><span class="v">${(r[key] ?? 0).toFixed(digits)}${unit}</span></div>`).join("")}</div>`; };
  return `<section class="panel t-orange s5"><header><h3>${I("cpu")}Model benchmark</h3><span class="pmeta">scripts/bench.py · ${esc(b.when || "")} · prompt ${esc(b.prompt_version || "")}</span></header>
    <div class="bench">${metric("green", "Quotes that pass the gate", "higher is better", "verified_pct", "%")}${metric("orange", "Seconds per article on CPU", "lower is better", "sec_per_article", "s", 1)}${metric("violet", "Facts per article", "", "facts_per_article", "", 1)}${metric("indigo", "Peak RAM", "model server", "peak_rss_gb", " GB", 1)}</div></section>`;
}

export function viewPipeline() {
  if (!st.llmChecked) { st.llmChecked = true; refreshLLM(); }
  const hist = historyRows();
  return `<div class="stages" id="stages">${stagesHTML()}</div>
    <div class="p-grid">
      <section class="panel t-sky s7"><header><h3>${I("pipeline")}Run log</h3><span class="pmeta">${st.run.active ? "live" : st.lastRun.n ? `run #${st.lastRun.n}` : "no runs yet"}</span></header><div class="log" id="log">${logHTML()}</div></section>
      <section class="panel t-indigo s5"><header><h3>${I("server")}Workers</h3><span class="pmeta">LLM job queue</span></header>${workersPanel()}${timingPanel()}</section>
      <section class="panel t-teal s7"><header><h3>${I("clock")}Run history</h3></header>
        ${hist.length ? `<div style="overflow:auto"><table class="tbl"><thead><tr><th>Run</th><th>At</th><th class="r">New</th><th class="r">Stories</th><th class="r">Tier B</th><th class="r">Quotes</th><th class="r">Dropped</th><th>Model</th><th>Prompt</th><th class="r">Took</th></tr></thead>
        <tbody>${hist.map((r, i) => `<tr class="${i === 0 && st.freshRun ? "fresh" : ""}"><td><span class="dot ${r.status}" style="display:inline-block;margin-right:8px;width:6px;height:6px" ${r.note ? `data-tip="${esc(`<b>${esc(r.note)}</b>`)}"` : ""}></span><b>#${r.n}</b></td><td>${r.at}</td><td class="r">${r.newItems}</td><td class="r">${r.stories}</td><td class="r">${r.tierB}</td><td class="r">${r.facts}</td><td class="r">${r.dropped}</td><td>${esc(r.model)}</td><td>${esc(r.prompt)}</td><td class="r">${r.dur}</td></tr>`).join("")}</tbody></table></div>` : `<p class="note" style="margin:0">No runs yet.</p>`}</section>
      ${benchPanel()}
    </div>`;
}
export function paintRun() {
  renderStrip(); renderTop();
  if (st.view === "pipeline") { const s = $("#stages"); if (s) s.innerHTML = stagesHTML(); const l = $("#log"); if (l) { l.innerHTML = logHTML(); l.scrollTop = l.scrollHeight; } }
}
// Live status of the model servers (GET /api/llm/status) for the Workers panel and "Test connection".
export async function refreshLLM() {
  try { st.llm = await api.get("/api/llm/status"); } catch (e) { st.llm = { chat: { ok: false, state: "down", error: e.message } }; }
  if (st.view === "pipeline") { const v = $("#view"); if (v) { const y = v.scrollTop; v.innerHTML = viewPipeline(); v.scrollTop = y; } }
  return st.llm;
}
// "Run now": the server runs the real pipeline; progress arrives over SSE (live.js).
export async function startRun() {
  if (st.run.active) return;
  try { const r = await api.post("/api/runs", {}); st.run = { active: true, stage: 0, prog: 0, id: r.id }; st.log = []; paintRun(); }
  catch (e) { toast("rose", "alert", e.message.includes("409") ? "A run is already in progress" : e.message); }
}
