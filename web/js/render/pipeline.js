// Pipeline view: the last run at a glance, one tile per stage, and under them what the chosen tile counts: where its
// number comes from (the last run, or the articles now in the window) and the rows it counts, so the number can be
// checked. Then the live log, the run history, and the model servers with their speed.
// Everything here is measured by the server; nothing is simulated.
import { api } from "../api.js";
import { renderStrip, renderTop } from "./chrome.js";
import { modelName, fav, sourceExcerpt } from "./common.js";
import { D, FD, S, articles, factStats, flushSettings, indep, isoMin, live, llmOn, multi, showFacts, st, totals } from "../state.js";
import { toast } from "../ui.js";
import { $, I, durStr, esc, fmt, plural } from "../util.js";

export const STAGES = [
  { k: "ingest", name: "New articles", now: "Fetching", icon: "rss", tone: "sky" },{ k: "quality", name: "Article text", icon: "layers", tone: "amber" },
  { k: "embed", name: "Read to group", icon: "cpu", tone: "indigo" }, { k: "cluster", name: "Stories", icon: "grid", tone: "violet" },
  { k: "tally", name: "Listed", icon: "hash", tone: "teal" }, { k: "extract", name: "Facts", icon: "zap", tone: "orange", llm: true },
  { k: "verify", name: "Quotes checked", icon: "shield", tone: "green" }, { k: "diff", name: "Matched", icon: "neq", tone: "pink" },
];
const dash = v => v ?? "–";
const n = v => typeof v === "number" ? v.toLocaleString("en-US") : v;
const past = () => S.window % 24 === 0 ? `the past ${plural(S.window / 24, "day")}` : `the past ${S.window} hours`;
const lastRunOf = () => D.lastRun ? { id: D.lastRun.id, from: isoMin(D.lastRun.started_at), to: D.lastRun.finished_at ? isoMin(D.lastRun.finished_at) : null } : null;

/* ── what each tile counts. src: "run" = the last run's own record; "window" = the articles the page holds now. Each
   window tile's number is the length (or sum) of the rows it opens, so the two always agree. ── */
const COUNT = {
  ingest() {
    const rs = st.lastRun.stats || {}, r = lastRunOf();
    const rows = r ? articles.filter(a => a.seenMin >= r.from && (r.to == null || a.seenMin <= r.to)).sort((a, b) => b.time - a.time) : [];
    return { v: dash(rs.new), sub: rs.fetched != null ? `${rs.fetched - (rs.not_modified ?? 0)} of ${rs.fetched} feeds had news` : `${totals().healthy} feeds working`, src: "run",
      what: "Articles first seen in the last run. A feed with nothing new since the fetch before counts as unchanged.",
      note: rs.new != null && rows.length !== rs.new ? `${rows.length} of the ${rs.new} were published in ${past()}; the rest are older.` : "",
      rows: rows.map(a => ({ fid: a.f, t: a.h, m: `${FD[a.f].name} · published ${fmt(a.time)}`, sid: a.story })) };
  },
  quality() {
    const q = { F: 0, P: 0, T: 0 }, by = {};
    articles.forEach(a => { q[a.q]++; (by[a.f] ||= { F: 0, P: 0, T: 0 })[a.q]++; });
    const rows = Object.entries(by).map(([f, c]) => ({ fid: f, t: FD[f].name, m: `${c.F} full · ${c.P} partial · ${c.T} teaser`, n: c.F + c.P + c.T, k: c.P + c.T }))
      .sort((a, b) => b.k - a.k || b.n - a.n);
    const all = q.F + q.P + q.T || 1;
    return { v: `${Math.round(q.F / all * 100)}%`, sub: `full text · ${n(q.P)} partial · ${n(q.T)} teaser`, src: "window",
      what: `Every article from ${past()} by how much of its text the app has: the full text, part of it, or only the feed's teaser. Feeds with the most partial or teaser first.`,
      rows };
  },
  embed() {
    const rs = st.lastRun.stats || {};
    const lines = [["Read", dash(rs.embedded)], ["Requests", dash(rs.embed_calls)], ["Per article", rs.embedded ? `${Math.round(rs.embed_ms / rs.embedded)} ms` : "–"], ["Model", esc(D.llm?.embed_name || "–")]];
    return { v: dash(rs.embedded), sub: "articles ready to group", src: "run",
      what: "Articles the grouping model read in the last run, so similar ones can be put in one story. Each article is read once; later runs reuse it.",
      stats: lines, rows: [] };
  },
  cluster() {
    const all = live(), t = totals(), min = S.minSources;
    const band = [["One outlet", s => indep(s) < 2], [`2 to ${min - 1} outlets`, s => indep(s) >= 2 && indep(s) < min], [`${min}+ outlets`, s => indep(s) >= min]];
    return { v: n(all.length), sub: `${n(t.copies)} ${t.copies === 1 ? "copy" : "copies"} counted once`, src: "window",
      what: `Stories from ${past()}: articles grouped by meaning and the names they share. A story of one article counts too. Copies are near-identical articles, counted once.`,
      rows: band.map(([label, f]) => { const k = all.filter(f).length; return { t: label, m: `${(k / (all.length || 1) * 100).toFixed(0)}% of stories`, n: k }; }) };
  },
  tally() {
    const list = multi();
    return { v: n(list.length), sub: `stories with ${S.minSources}+ outlets`, src: "window",
      what: `Stories with ${S.minSources} or more independent outlets: the ones the page lists, in the page's order. Counting needs no model.`,
      rows: list.map(s => ({ t: s.title, m: `${indep(s)} outlets · ${plural(s.arts.length, "article")}`, sid: s.id })) };
  },
  extract() {
    const list = live().filter(s => s.tier === "B");
    return { v: llmOn() ? n(list.length) : "Off", sub: llmOn() ? esc(modelName()) : "the model is off", src: "window",
      what: `Stories with ${S.cutoff} or more outlets, which the model reads for facts. A run reads at most ${S.cap}: new ones, or ones whose articles changed.`,
      rows: list.map(s => ({ t: s.title, m: `${indep(s)} outlets · ${showFacts(s) ? plural(factStats(s).n, "fact") + " shown" : "waiting for a run"}`, sid: s.id })) };
  },
  verify() {
    const rows = live().map(s => ({ s, f: factStats(s) })).filter(x => x.f.ok + x.f.bad + x.f.moved)
      .map(({ s, f }) => ({ t: s.title, m: `${f.ok} found · ${f.moved} credited elsewhere · ${f.bad} dropped`, n: f.ok, moved: f.moved, bad: f.bad, sid: s.id }));
    const sum = k => rows.reduce((a, r) => a + r[k], 0);
    return { v: n(sum("n")), sub: `${sum("moved")} credited elsewhere · ${sum("bad")} dropped`, src: "window",
      what: "Quotes found word for word in the article they're credited to. Credited elsewhere: found in another outlet's article, and credited to it. Dropped: found nowhere, so not shown.",
      rows };
  },
  diff() {
    const rows = live().filter(s => showFacts(s) && s.facts.shared?.length)
      .map(s => ({ t: s.title, m: `“${sourceExcerpt(s.facts.shared[0].lines?.[0]?.t || s.facts.shared[0].t || "")}”${s.facts.shared.length > 1 ? ` and ${s.facts.shared.length - 1} more` : ""}`, n: s.facts.shared.length, sid: s.id }));
    return { v: n(rows.reduce((a, r) => a + r.n, 0)), sub: "facts stated by 2+ outlets", src: "window",
      what: "Sentences from two or more outlets that state the same fact, as a story's Matched across outlets shows them.",
      rows: rows.sort((a, b) => b.n - a.n) };
  },
};
const srcTag = src => src === "run" ? (st.lastRun.n ? "Last run" : "No run yet") : `Past ${S.window % 24 === 0 ? plural(S.window / 24, "day") : `${S.window} hours`}`;

export function stagesHTML() {
  const r = st.run, sel = st.pStage || "ingest";
  return STAGES.map((s, i) => {
    const c = COUNT[s.k](), cls = r.active ? (i === r.stage ? " active" : i > r.stage ? " wait" : "") : "";
    const val = r.active && i >= r.stage ? (i === r.stage ? Math.round(r.prog * 100) + "%" : "–") : c.v;
    return `<button type="button" class="stage t-${s.tone}${cls}${s.k === sel ? " sel" : ""}" data-act="pstage" data-val="${s.k}" aria-pressed="${s.k === sel}">
      <span class="st-top">${I(s.icon)}<span class="st-name">${s.name}</span>${s.llm ? '<span class="llm">Model</span>' : ""}</span>
      <span class="st-v">${val}</span><span class="st-s">${c.sub}</span><span class="st-src ${c.src}">${srcTag(c.src)}</span>
      ${r.active && i === r.stage ? `<span class="progress"><i style="width:${Math.round(r.prog * 100)}%"></i></span>` : ""}</button>`;
  }).join("");
}
const LIMIT = 200;
function detailHTML() {
  const s = STAGES.find(x => x.k === (st.pStage || "ingest")), c = COUNT[s.k]();
  const row = r => {
    const body = `${r.fid ? fav(r.fid, "sm") : ""}<span class="pr-t"><b>${esc(r.t)}</b>${r.m ? `<small>${esc(r.m)}</small>` : ""}</span>${r.n != null ? `<span class="pr-n">${n(r.n)}</span>` : ""}`;
    return r.sid ? `<button type="button" class="p-row" data-act="story" data-id="${r.sid}">${body}${I("chevR")}</button>` : `<div class="p-row">${body}</div>`;
  };
  const rows = c.rows.slice(0, LIMIT);
  return `<section class="panel t-${s.tone} s7 p-detail" id="pDetail" aria-live="polite">
    <header><h3>${I(s.icon)}${s.name}</h3><span class="pmeta">${c.rows.length ? plural(c.rows.length, "row") : ""}</span></header>
    <p class="p-what"><b class="p-v">${c.v}</b> ${esc(c.what)}</p>
    ${c.note ? `<p class="note p-note">${esc(c.note)}</p>` : ""}
    ${c.stats ? `<dl class="p-stats">${c.stats.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>` : ""}
    ${rows.length ? `<div class="p-rows">${rows.map(row).join("")}</div>${c.rows.length > LIMIT ? `<p class="note">Showing the first ${LIMIT} of ${n(c.rows.length)}.</p>` : ""}`
      : c.stats ? "" : `<p class="note">Nothing to list.</p>`}
  </section>`;
}
export function paintDetail() { const el = $("#pDetail"); if (el) el.outerHTML = detailHTML(); const s = $("#stages"); if (s) s.innerHTML = stagesHTML(); }

export const logHTML = () => st.log.length ? st.log.map(l => `<div><span class="ts">${fmt(l.at)}</span>${l.html}</div>`).join("")
  : `<div><span class="ts">${fmt(st.lastRun.at ?? 0)}</span>${st.lastRun.n ? `Run #${st.lastRun.n} finished.` : "No runs yet."} Press <span class="k">Run now</span> to start one.</div>`;


// Run history rows from GET /api/runs (stats are written by the runner).
export const historyRows = () => (D.runs || []).map(r => {
  const s = r.stats || {};
  return { n: r.id, at: fmt(isoMin(r.started_at)), status: r.status === "running" ? "run" : r.status, note: s.error || "", trigger: r.trigger,
    newItems: dash(s.new), stories: dash(s.stories), extracted: dash(s.extracted), facts: dash(s.verified), dropped: dash(s.dropped),
    model: r.model || "–", prompt: r.prompt_version || "–", dur: s.took_s != null ? durStr(s.took_s) : "–" };
});
function historyPanel() {
  const hist = historyRows();
  return `<section class="panel t-teal s7"><header><h3>${I("clock")}Run history</h3><span class="pmeta">${plural(hist.length, "run")}</span></header>
    ${hist.length ? `<div class="tbl-wrap"><table class="tbl dense"><thead><tr><th>Run</th><th>At</th><th class="r">New</th><th class="r">Stories</th><th class="r">Read</th><th class="r">Quotes</th><th class="r">Dropped</th><th>Model</th>${S.developerTools ? "<th>Prompt</th>" : ""}<th class="r">Took</th></tr></thead>
    <tbody>${hist.map((r, i) => `<tr class="${i === 0 && st.freshRun ? "fresh" : ""}"><td><span class="dot ${r.status}" ${r.note ? `data-tip="${esc(`<b>${esc(r.note)}</b>`)}"` : ""}></span><b>#${r.n}</b></td><td>${r.at}</td><td class="r">${r.newItems}</td><td class="r">${r.stories}</td><td class="r">${r.extracted}</td><td class="r">${r.facts}</td><td class="r">${r.dropped}</td><td class="mdl" title="${esc(r.model)}">${esc(r.model.replace(/-Q\d.*$/, ""))}</td>${S.developerTools ? `<td>${esc(r.prompt)}</td>` : ""}<td class="r">${r.dur}</td></tr>`).join("")}</tbody></table></div>`
      : `<p class="note" style="margin:0">No runs yet.</p>`}</section>`;
}

function timingHTML() {
  const t = D.timing || { n: 0 };
  if (!t.n) return `<p class="note" style="margin:0">No extractions yet.</p>`;
  const tot = t.prompt_ms + t.gen_ms || 1, p = Math.round(t.prompt_ms / tot * 100), secs = ms => (ms / t.n / 1000).toFixed(1);
  return `<div class="model-avg"><b>${(t.avg_ms / 1000).toFixed(1)} s</b><span>per article · last ${plural(t.n, "call")}</span></div>${t.gen_ms ? `
    <div class="split"><i class="a" style="flex:${p}"></i><i class="b" style="flex:${100 - p}"></i></div>
    <div class="split-key"><span><i class="a"></i>Reading ${secs(t.prompt_ms)} s</span><span><i class="b"></i>Writing ${secs(t.gen_ms)} s</span></div>` : ""}`;
}
// The model servers as they answer now; Settings → Manage models starts and restarts them
const named = m => m ? ` · ${esc(m)}` : "";
function modelsPanel() {
  const row = (srv, name, role, off) => {
    const state = off ? "off" : srv ? srv.state : "unknown";
    const [dot, word] = { ok: ["ok", "Running"], loading: ["warn", "Loading"], off: ["off", "Off"], unknown: ["off", "Checking…"] }[state] || ["err", "Not answering"];
    return `<div class="pm-row"><span class="dot ${dot}"></span><span class="pm-name"><b>${esc(name)}</b><small>${role}</small></span><span class="model-state ${dot}">${word}</span></div>`;
  };
  const chat = st.llm?.chat, ctx = chat?.ok && chat.n_ctx ? ` · ${chat.n_ctx.toLocaleString()} ctx` : S.provider === "api_server" ? " · API server" : "";
  return `<section class="panel t-orange s5 models"><header><h3>${I("server")}Models</h3><button type="button" class="btn sm ghost" data-act="view" data-v="settings" data-tab="models">${I("settings")}Servers</button></header>
    ${row(chat, "Chat model", `Extracts facts${named((chat?.ok && chat.model) || D.llm?.chat_name)}${ctx}`, !llmOn())}
    ${row(st.llm?.embed, "Grouping model", `Groups articles into stories${named((D.llm?.embed_name || "").replace(/-spm$/, ""))}`)}
    <div class="model-speed">${timingHTML()}</div></section>`;
}
export function viewPipeline() {
  if (!st.llmChecked) { st.llmChecked = true; refreshLLM(); }
  return `<div class="stages" id="stages" role="group" aria-label="Stages: choose one to see what it counts">${stagesHTML()}</div>
    <div class="p-grid">
      ${detailHTML()}
      <section class="panel t-sky s5 p-log"><header><h3>${I("pipeline")}Run log</h3><span class="pmeta">${st.run.active ? "live" : st.lastRun.n ? `run #${st.lastRun.n}` : "no runs yet"}</span></header><div class="log" id="log">${logHTML()}</div></section>
      ${historyPanel()}
      ${modelsPanel()}
    </div>`;
}
export function paintRun() {
  renderStrip(); renderTop();
  if (st.view === "pipeline") { const s = $("#stages"); if (s) s.innerHTML = stagesHTML(); const l = $("#log"); if (l) { l.innerHTML = logHTML(); l.scrollTop = l.scrollHeight; } }
}
let paintFrame = null;
export function scheduleRunPaint() {
  if (paintFrame !== null) return;
  paintFrame = requestAnimationFrame(() => {
    paintFrame = null;
    paintRun();
  });
}
// Live status of the model servers (GET /api/llm/status) for the Models panel and "Test connection".
export async function refreshLLM() {
  try { st.llm = await api.get("/api/llm/status"); } catch (e) { st.llm = { chat: { ok: false, state: "down", error: e.message } }; }
  if (st.view === "pipeline") { const v = $("#view"); if (v) { const y = v.scrollTop; v.innerHTML = viewPipeline(); v.scrollTop = y; } }
  return st.llm;
}
// "Run now": the server runs the real pipeline; progress arrives over SSE (live.js).
export async function startRun() {
  if (st.run.active && st.run.trigger !== "fetch") return;
  if (!await flushSettings()) return;
  try {
    const r = await api.post("/api/runs", {});
    if (r.queued) { toast("sky", "clock", "The run starts when the fetch in progress ends"); return; }
    st.run = { active: true, stage: 0, prog: 0, id: r.id, trigger: "manual" }; st.log = []; paintRun();
  }
  catch (e) { toast("rose", "alert", e.message.includes("409") ? "A run is already in progress" : e.message); }
}
