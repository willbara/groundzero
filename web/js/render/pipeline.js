// Split mechanically from demo/app.js. Behaviour unchanged.
import { api } from "../api.js";
import { extract } from "../extract.js";
import { renderAll, renderStrip, renderTop } from "./chrome.js";
import { modelName } from "./common.js";
import { BENCH, FEEDS, FM, FOLDERS, S, articles, cfgOf, clusterId, cutoffOf, indep, live, llmOn, modelFor, multi, nowMin, paywalled, rankCmp, runs, st, stories, syncDerived, totals } from "../state.js";
import { tip, toast } from "../ui.js";
import { $, I, durStr, esc, fmt, plural, sleep, span, srand } from "../util.js";

/* ── pipeline ── */
export const STAGES = [
  { k: "ingest", name: "Ingest", icon: "rss", tone: "sky" }, { k: "quality", name: "Text quality", icon: "layers", tone: "amber" },
  { k: "embed", name: "Embed", icon: "cpu", tone: "indigo" }, { k: "cluster", name: "Cluster", icon: "grid", tone: "violet" },
  { k: "tally", name: "Tally", icon: "hash", tone: "teal" }, { k: "extract", name: "Extract", icon: "zap", tone: "orange", llm: true },
  { k: "verify", name: "Verify", icon: "shield", tone: "green" }, { k: "diff", name: "Diff", icon: "neq", tone: "pink" },
  { k: "render", name: "Render", icon: "digest", tone: "slate" },
];
export function stageValues() {
  const t = totals(), q = { F: 0, P: 0, T: 0 }; articles.forEach(a => { q[a.q]++; });
  return {
    ingest: [runs[0].newItems, `new · ${t.healthy} feeds ok`], quality: [`${q.F}·${q.P}·${q.T}`, "full · part · tease"],
    embed: [t.arts, esc(S.embedder)], cluster: [t.stories, `${t.copies} ${t.copies === 1 ? "copy" : "copies"} grouped`],
    tally: [multi().length, "2+ sources · no LLM"], extract: [llmOn() ? t.tierB : "off", llmOn() ? esc(modelName()) : "tally-only"],
    verify: [t.ok, `${t.moved} moved · ${t.bad} dropped`], diff: [t.differ, "figures differ"], render: [I("check"), `ntfy → ${esc(S.ntfy)}`],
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
export const logHTML = () => st.log.length ? st.log.map(l => `<div><span class="ts">${l.ts}</span>${l.html}</div>`).join("") : `<div><span class="ts">${fmt(st.lastRun.at)}</span>Run #${st.lastRun.n} finished. Press <span class="k">Run now</span> to watch one live.</div>`;
export function viewPipeline() {
  const metric = (tone, title, note, key, unit, digits = 0) => { const max = Math.max(...BENCH.map(b => b[key])); return `<div class="bench-metric t-${tone}"><h5><span>${title}</span><span>${note}</span></h5>${BENCH.map(b => `<div class="bench-row${b.model === S.model ? " cur" : ""}"><span>${esc(b.model)}</span><span class="bar"><i style="width:${(b[key] / max * 100).toFixed(1)}%"></i></span><span class="v">${b[key].toFixed(digits)}${unit}</span></div>`).join("")}</div>`; };
  return `<div class="stages" id="stages">${stagesHTML()}</div>
    <div class="p-grid">
      <section class="panel t-sky s7"><header><h3>${I("pipeline")}Run log</h3><span class="pmeta">${st.run.active ? "live · demo speed" : `run #${st.lastRun.n}`}</span></header><div class="log" id="log">${logHTML()}</div></section>
      <section class="panel t-indigo s5"><header><h3>${I("server")}Workers</h3><span class="pmeta">LLM job queue</span></header>
        <div class="worker t-green">${I("server")}<div class="meta"><div class="name">homelab-cpu</div><div class="desc">i5-8500T · 32 GB DDR4 · CPU only · ${esc(S.model)}</div></div><span class="dot ok"></span></div>
        <div class="worker t-violet">${I("monitor")}<div class="meta"><div class="name">desktop-gpu</div><div class="desc">${st.gpu ? "online · takes extraction jobs while idle" : "offline · last seen Sat 21:14"}</div></div><button class="switch" role="switch" aria-checked="${st.gpu}" aria-label="Desktop worker online" data-act="gpu"></button></div>
        <div class="bench-metric" style="margin-top:14px"><h5><span style="color:var(--muted)">Where the time goes, per article</span><span>${st.gpu ? "GPU" : "CPU"}</span></h5>
          <div class="split">${st.gpu ? '<i class="a" style="flex:38">prompt 38%</i><i class="b" style="flex:62">generate 62%</i>' : '<i class="a" style="flex:81">prompt processing 81%</i><i class="b" style="flex:19">gen 19%</i>'}</div>
          <p class="note" style="margin:0">${st.gpu ? "With a GPU, prompt processing stops being the bottleneck." : `Prompt processing is the bottleneck on CPU. Input is cut to ~${S.trunc} tokens and num_ctx is ${S.numCtx}.`}</p></div></section>
      <section class="panel t-teal s7"><header><h3>${I("clock")}Run history</h3></header>
        <div style="overflow:auto"><table class="tbl"><thead><tr><th>Run</th><th>At</th><th class="r">New</th><th class="r">Stories</th><th class="r">Tier B</th><th class="r">Quotes</th><th class="r">Dropped</th><th>Model</th><th>Prompt</th><th class="r">Took</th></tr></thead>
        <tbody>${runs.map((r, i) => `<tr class="${i === 0 && st.freshRun ? "fresh" : ""}"><td><span class="dot ${r.status}" style="display:inline-block;margin-right:8px;width:6px;height:6px" ${r.note ? `data-tip="${esc(`<b>${esc(r.note)}</b>`)}"` : ""}></span><b>#${r.n}</b></td><td>${r.at}</td><td class="r">${r.newItems}</td><td class="r">${r.stories}</td><td class="r">${r.tierB}</td><td class="r">${r.facts}</td><td class="r">${r.dropped}</td><td>${esc(r.model)}</td><td>${r.prompt}</td><td class="r">${r.dur}</td></tr>`).join("")}</tbody></table></div></section>
      <section class="panel t-orange s5"><header><h3>${I("cpu")}Model benchmark</h3><span class="pmeta">illustrative</span></header>
        <div class="bench">${metric("green", "Quotes that pass the gate", "higher is better", "verified", "%")}${metric("orange", "Seconds per article on CPU", "lower is better", "sec", "s")}${metric("violet", "Facts per article", "", "facts", "", 1)}${metric("indigo", "RAM", "", "ram", " GB", 1)}</div></section>
    </div>`;
}
export function paintRun() {
  renderStrip(); renderTop();
  if (st.view === "pipeline") { const s = $("#stages"); if (s) s.innerHTML = stagesHTML(); const l = $("#log"); if (l) { l.innerHTML = logHTML(); l.scrollTop = l.scrollHeight; } }
}
export const logLine = html => { st.log.push({ ts: fmt(nowMin()), html }); if (st.log.length > 200) st.log.shift(); };
export async function startRun() {
  if (st.run.active) return;
  const r = st.run = { active: true, stage: 0, prog: 0 };
  st.log = []; st.freshRun = false;
  const n = st.lastRun.n + 1, started = nowMin();
  const fresh = articles.filter(a => a.arrived);
  const q = { F: 0, P: 0, T: 0 }; fresh.forEach(a => { q[a.q]++; });
  const cands = live().filter(s => s.facts && indep(s) >= cutoffOf(s.folder)).sort(rankCmp).slice(0, S.cap);
  const per = S.provider === "api" ? 3 : st.gpu ? 7 : 21;
  let exSec = 0;
  logLine(`<span class="k">run #${n}</span> started · ${esc(modelName())} · prompt v7`);
  const plan = [
    [1300, [`fetch ${FEEDS.length} feeds via ${esc(S.reader)} · since ${fmt(st.lastRun.at)}`, ...FEEDS.filter(f => f.health === "err").map(f => `<span class="e">error</span> ${esc(f.name)}: ${esc(f.note)}`), ...FEEDS.filter(f => f.health === "warn").map(f => `<span class="w">stale</span> ${esc(f.name)}`), `<span class="ok">${plural(fresh.length, "new article")}</span>`]],
    [600, [`conditional GET: ${FEEDS.filter(f => f.health === "ok" && cfgOf(f.id).cond).length - Math.min(fresh.length, 9)} feeds answered 304 Not Modified`, `text_quality: ${q.F} full · ${q.P} partial · ${q.T} teaser · ${FEEDS.filter(f => paywalled(f.id)).length} feeds paywalled`]],
    [900, [`embed ${plural(fresh.length, "article")} · ${esc(S.embedder)} · CPU`]],
    [900, [`cluster ${S.perFolder ? "within each folder" : "across all folders"} · ${S.window}h window · threshold ${S.sim.toFixed(2)}`, ...FOLDERS.map(fo => `${esc(fo.name)}: ${plural(live().filter(s => s.folder === fo.id).length, "story", "stories")}, ${multi(fo.id).length} with 2+ sources`)]],
    [400, [`syndication: ${plural(totals().copies, "copy", "copies")} grouped, counted once`, `edits: ${plural(totals().edits, "changed item")} on known URLs`, `tally · coverage and “not covered by” for ${plural(multi().length, "story", "stories")}`]],
    [llmOn() ? (S.provider === "api" ? 2200 : st.gpu ? 2600 : 4000) : 300, llmOn() ? cands.map(s => {
      const k = Math.min(s.feeds.size, 6); exSec += k * per;
      return `extract ${clusterId(s)} [${esc(FM[s.folder].name)} · ${esc(modelFor(s.folder))}] “${esc(s.title.slice(0, 44))}${s.title.length > 44 ? "…" : ""}” · ${k} articles${st.gpu && srand(s.id + n) > .3 ? " → desktop-gpu" : ""}`;
    }) : ["LLM off · skipping extraction (tally-only mode)"]],
    [700, [`support check · quote found, numbers match, attribution kept · matching: ${S.gate}`]],
    [600, ["fact-level embed + diff: shared, unique, differing figures"]],
    [500, ["render static digest", `ntfy → ${esc(S.ntfy)} · “Digest ready”`]],
  ];
  paintRun();
  for (let i = 0; i < plan.length; i++) {
    r.stage = i; r.prog = 0; paintRun();
    const [ms, lines] = plan[i];
    for (let j = 0; j < lines.length; j++) {
      await sleep(ms / Math.max(1, lines.length));
      r.prog = (j + 1) / lines.length; logLine(lines[j]);
      if (i === 6 && j === lines.length - 1) { const t = totals(); logLine(`<span class="ok">${t.ok} quotes verified</span> · <span class="k">${t.moved} re-attributed</span> · <span class="e">${t.bad} dropped</span>`); }
      paintRun();
    }
  }
  await syncDerived().catch(e => console.warn(e));
  stories.forEach(s => { s.live = 0; });
  const t = totals(), took = 40 + fresh.length * 0.3 + exSec + 8;
  articles.forEach(a => { a.arrived = false; });
  runs.unshift({ n, at: fmt(started), status: "ok", note: "", newItems: fresh.length, stories: t.stories, tierB: t.tierB, facts: t.ok, dropped: t.bad, model: modelName(), prompt: "v7", dur: durStr(took) });
  if (runs.length > 10) runs.pop();
  st.lastRun = { n, at: Math.floor(nowMin()), maxArt: Math.max(...articles.map(a => a.id)) };
  logLine(`<span class="ok">run #${n} finished</span> · ${durStr(took)} of real time on this host`);
  st.run = { active: false, stage: -1, prog: 0 }; st.freshRun = true;
  renderAll(true);
  toast("green", "bell", `Digest ready · run #${n} · ntfy sent to ${S.ntfy}`);
}
