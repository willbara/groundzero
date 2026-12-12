// Settings → Model: the model files, one panel for chat models (models/chat/) and one for embedding models
// (models/embedding/), each in its own colour (GET /api/models, gz/modelfiles.py). Each file with its size, quant,
// whether the final test covered it and how it has performed on this machine's own runs (gz/perf.py); switching the
// model a server loads, deleting files nothing uses, and downloading from Hugging Face with progress and a checksum
// check. A new embedding model embeds the articles in the window again on the next run.
import { api } from "../api.js";
import { modal, openModal } from "../modals.js";
import { loadServers } from "./servers.js";
import { S, st } from "../state.js";
import { notify, toast } from "../ui.js";
import { $, I, esc } from "../util.js";

// on Settings' main page, where the Model section shows the files (not on one of its sub-pages)
const showing = () => st.view === "settings" && !["folders", "muted", "matches", "grouping"].includes(st.setTab);
const RUNNING = ["starting", "downloading", "verifying"];
const why = e => e.message.replace(/^\w+ \S+: \d+ /, "");
// what tells the two kinds of model apart: a colour, an icon and the job they do (the servers board uses the same)
const ROLES = {
  chat: { title: "Chat models", icon: "zap", tone: "orange", job: "Extract facts and check matched groups", use: "Use for chat", inUse: "In use for chat", noun: "chat model" },
  embed: { title: "Embedding models", icon: "grid", tone: "indigo", job: "Group similar articles and facts", use: "Use for grouping", inUse: "In use for grouping", noun: "embedding model" },
};
const ORDER = ["chat", "embed"];
let timer = null, loading = false;

export async function loadModels() {
  if (loading) return;
  loading = true;
  try { st.models = await api.get("/api/models"); st.modelsErr = null; } catch (e) { st.modelsErr = why(e); }
  loading = false;
  settleDownloads();
  paintModels();
  clearTimeout(timer);
  // the servers board reloads this every few seconds; a download in progress wants its bar moving faster
  if (showing() && st.models?.downloads.some(d => RUNNING.includes(d.state))) timer = setTimeout(loadModels, 1000);
}
// a download that has just finished or failed is told once, in the notifications
function settleDownloads() {
  const seen = st.dlSeen || (st.dlSeen = {});
  for (const d of st.models?.downloads || []) {
    const key = `${d.role}/${d.name}`;
    if (seen[key] && RUNNING.includes(seen[key]) && d.state === "done")
      notify({ kind: "model", tone: "green", icon: "download", title: `Downloaded ${d.name}`, body: `${size(d.total || d.done)}, checksum checked. It's in ${st.models.roles[d.role].folder}/; choose it under Model files.` });
    else if (seen[key] && RUNNING.includes(seen[key]) && d.state === "failed")
      notify({ kind: "model", tone: "rose", icon: "alert", title: `Download failed: ${d.name}`, body: d.error });
    seen[key] = d.state;
  }
}
export function paintModels() {
  if (!showing()) return;
  const parts = [["mdlDisk", diskHTML]];
  for (const r of ORDER) parts.push([`mdlFiles-${r}`, () => filesHTML(r)], [`mdlGet-${r}`, () => getHTML(r)]);
  for (const [id, html] of parts) {
    const el = $(`#${id}`);
    if (!el) continue;
    const a = document.activeElement?.closest?.(`#${id} [data-act]`), key = a && `[data-act="${a.dataset.act}"][data-r="${a.dataset.r ?? ""}"][data-n="${a.dataset.n ?? ""}"]`;
    el.outerHTML = html();
    if (key) $(`#${id} ${key}`)?.focus({ preventScroll: true });
  }
}

const size = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1e6))} MB`;
// What each file has measured on this machine's own runs, one column per measure; the best among a panel's files is
// marked, so the trade-off between accuracy, speed and memory reads across a row. Only what the page has seen is
// shown: a file that has not run yet has dashes (gz/perf.py).
const mem = v => v >= 1024 ? `${(v / 1024).toFixed(1)} GB` : `${v} MB`;
// [key, heading, what it is, best is, how it reads, what the cell says on hover]
const COLS = {
  chat: [
    ["verified_pct", "Verified", "Facts whose quote was found word for word in the article", "max", v => `${Math.round(v)}%`,
      b => `${b.articles} articles; the model's facts whose quote was found word for word`],
    ["sec_per_article", "Time", "Seconds per article (the middle one)", "min", v => `${v.toFixed(1)} s`,
      b => `Half the articles took less. The slowest tenth took ${b.sec_slowest?.toFixed(1)} s or more${b.prompt_tok_per_s ? `. It reads ${Math.round(b.prompt_tok_per_s)} tokens a second` : ""}`],
    ["facts_per_article", "Facts", "Facts kept per article", "max", v => v.toFixed(1), () => "Facts whose quote was found, per article"],
    ["tok_per_s", "Speed", "Tokens written per second", "max", v => `${Math.round(v)} /s`, () => "How fast it writes its answer"],
    ["peak_mb", "Memory", "The model server's peak memory", "min", mem,
      b => `Peak since the server started${b.anon_mb ? `; ${mem(b.anon_mb)} of the memory in use is not the model file` : ""}`],
  ],
  embed: [
    ["articles_per_s", "Speed", "Articles embedded per second", "max", v => `${v.toFixed(1)} /s`, () => "Articles turned into vectors per second"],
    ["articles", "Embedded", "Articles embedded so far (the newest calls)", "max", v => v.toLocaleString("en-US"), () => "Over the newest calls of this file"],
    ["peak_mb", "Memory", "The model server's peak memory", "min", mem,
      b => `Peak since the server started${b.anon_mb ? `; ${mem(b.anon_mb)} of the memory in use is not the model file` : ""}`],
  ],
};
function bests(role, files) {
  const out = {};
  for (const [k, , , dir] of COLS[role]) {
    const vals = files.map(f => f.perf?.[k]).filter(v => v != null);
    if (vals.length > 1) out[k] = dir === "max" ? Math.max(...vals) : Math.min(...vals);
  }
  return out;
}
// "CPU", "GPU · reasoning on": how the numbers were taken
const setup = p => p ? [p.profile && p.profile.toUpperCase(), p.reasoning && "reasoning on"].filter(Boolean).join(" · ") : "";
function row(role, f, d) {
  const R = ROLES[role];
  // two icons in every row, so they line up: what the file is for (or the button to use it), then delete. Each says
  // what it is on hover (the app's tooltip) and to a screen reader (aria-label)
  const hint = (title, meta = "") => `aria-label="${title}" data-tip="${esc(`<b>${title}</b>${meta ? `<span class='m'>${meta}</span>` : ""}`)}"`;
  const state = title => `<span class="mf-state t-${R.tone} on" role="img" ${hint(title)}>${I(R.icon)}</span>`;
  const del = `<button type="button" class="icon-btn sm mf-del" data-act="mfdel" data-r="${role}" data-n="${esc(f.name)}" ${hint("Delete", `Frees ${size(f.size)}`)}>${I("trash")}</button>`;
  const meta = role === "chat" ? "" : "Its articles are embedded again on the next run";
  const [what, end] = f.active ? [state(R.inUse), ""]
    : [`<button type="button" class="icon-btn sm mf-use" data-act="mfuse" data-r="${role}" data-n="${esc(f.name)}"${d.runActive ? " disabled" : ""} ${hint(R.use, d.runActive ? "Wait for the run to finish" : meta)}>${I(R.icon)}</button>`, del];
  const acts = `<span class="mf-slot">${what}</span><span class="mf-slot">${end}</span>`;
  const b = f.perf, cols = COLS[role];
  const how = [f.quant, setup(b), b?.ctx && `${b.ctx.toLocaleString("en-US")} context`, b?.failed_pct > 0 && `${Math.round(b.failed_pct)}% of calls failed`].filter(Boolean).join(" · ");
  // on a narrow card the columns fold into one line under the name
  const line = d.measured && b ? cols.filter(([k]) => b[k] != null).map(([k, name, , , show]) => `${show(b[k])} ${name.toLowerCase()}`).join(" · ") : "";
  const cells = d.measured ? cols.map(([k, , , , show, tip]) => {
    const v = b?.[k];
    return `<td class="mf-num${v != null && v === d.best[k] ? " best" : ""}"${v == null ? "" : ` title="${esc(tip(b))}"`}>${v == null ? `<span class="mf-none">–</span>` : show(v)}</td>`;
  }).join("") : "";
  return `<tr class="mf-file${f.active ? " is-active" : ""}">
    <th scope="row" class="mf-who"><div class="mf-head"><b class="mf-name">${esc(f.name)}</b></div>
      <small class="mf-sub">${size(f.size)}${how ? ` · ${esc(how)}` : ""}${line ? `<span class="mf-line"> · ${line}</span>` : ""}</small></th>
    ${cells}<td class="mf-acts-cell"><div class="mf-acts">${acts}</div></td></tr>`;
}
function table(role, files, runActive) {
  const measured = S.developerTools, best = measured ? bests(role, files) : {};
  const cols = COLS[role];
  const head = `<thead><tr><th scope="col">Model</th>${measured ? cols.map(([, name, help]) => `<th scope="col" class="mf-num" title="${help}">${name}</th>`).join("") : ""}<th scope="col"><span class="sr">Actions</span></th></tr></thead>`;
  const note = !measured ? "" : files.some(f => f.perf)
    ? `<p class="note mf-bench-note">Measured on this computer's own runs, over each file's newest calls, in the setup it last ran in. A dash means it hasn't run yet.${role === "chat" ? " <b>Verified</b>: facts whose quote was found word for word in the article. <b>Time</b>: seconds for the middle article. <b>Memory</b>: the model server's peak. Hover a number for more." : ""}</p>`
    : `<p class="note mf-bench-note">Nothing measured yet. Each run adds to these numbers.</p>`;
  return `<div class="mf-scroll"><table class="mf-table">${head}<tbody>${files.map(f => row(role, f, { runActive, measured, best })).join("")}</tbody></table></div>${note}`;
}
function diskHTML() {
  const d = st.models;
  if (!d) return `<div id="mdlDisk"></div>`;
  const used = d.disk.total - d.disk.free, pct = Math.round(used / d.disk.total * 100);
  const n = ORDER.reduce((k, r) => k + d.roles[r].files.length, 0);
  return `<div id="mdlDisk" class="mf-disk"><span>${I("stack")}<b>${size(d.used)}</b> in ${n} file${n === 1 ? "" : "s"}</span><span class="mf-disk-free">${size(d.disk.free)} free of ${size(d.disk.total)}</span>
      <div class="meter t-${pct > 90 ? "rose" : pct > 75 ? "amber" : "slate"}" role="img" aria-label="Disk ${pct}% used"><i style="width:${pct}%"></i></div></div>`;
}
// one panel's files: its header says which kind of model this is, what it does and which one is in use
export function filesHTML(role) {
  const d = st.models, R = ROLES[role];
  if (!d) return `<div id="mdlFiles-${role}"><p class="note" style="margin:0 0 12px">${st.modelsErr ? `Couldn't read model files${S.developerTools ? ` · ${esc(st.modelsErr)}` : ""}` : "Reading model files…"}</p></div>`;
  const r = d.roles[role], runActive = !!st.servers?.runActive;
  const lock = role === "embed" ? `<p class="note mf-lock">${I("lock")}${S.developerTools ? `Grouping was tuned on ${esc(r.tested)}. Another model needs the similarity setting tuned again, and embeds the articles in the window again on the next run.` : "Another model groups articles differently until its settings are tuned."}</p>` : "";
  return `<div id="mdlFiles-${role}">
    <div class="mf-role-head"><span class="mf-role-ico">${I(R.icon)}</span><div><h4>${R.title}</h4><small>${R.job}</small></div>
      <span class="mf-role-meta"><code>${esc(r.folder)}/</code> · ${r.files.length} file${r.files.length === 1 ? "" : "s"}, ${size(r.used)}</span></div>
    ${r.files.length ? table(role, r.files, runActive) : `<p class="note" style="margin:0 0 12px">No ${R.noun} files yet. Download one below.</p>`}
    ${lock}
  </div>`;
}

/* ── Hugging Face ── */
function getHTML(role) {
  const h = st.hf?.[role], dl = (st.models?.downloads || []).filter(d => d.role === role), going = new Map(dl.map(d => [d.name, d]));
  const have = st.models?.roles[role].files || [];
  const shut = !h ? "" : `<div class="mf-hf-head"><small>${esc(h.repo)}</small><button type="button" class="icon-btn ghost sm" data-act="hfclose" data-r="${role}" aria-label="Close the file list">${I("x")}</button></div>`;
  const list = !h ? "" : shut + (h.loading ? `<p class="note">Reading ${esc(h.repo)}…</p>`
    : h.err ? `<p class="note mf-err">${esc(h.err)}</p>`
    : !h.files.length ? `<p class="note">No GGUF files in ${esc(h.repo)}.</p>`
    : `<ul class="mf-list mf-hf-list">${h.files.map(f => {
      const d = going.get(f.name), here = f.have || have.some(x => x.name === f.name);
      const act = here ? `<span class="mf-inuse">In ${esc(st.models.roles[role].folder)}/</span>` : d && RUNNING.includes(d.state) ? `<span class="mf-inuse">Downloading</span>`
        : `<button type="button" class="btn sm ghost" data-act="hfget" data-r="${role}" data-n="${esc(f.path)}">${I("download")}Download</button>`;
      return `<li class="mf-row"><div class="mf-main"><div class="mf-head"><b class="mf-name">${esc(f.path)}</b></div><small class="mf-sub">${size(f.size)}</small></div><div class="mf-acts">${act}</div></li>`;
    }).join("")}</ul>`);
  const bars = dl.map(d => {
    const pct = d.total ? Math.floor(d.done / d.total * 100) : 0, live = RUNNING.includes(d.state);
    const say = d.state === "done" ? "Done, checksum checked" : d.state === "failed" ? `Failed: ${esc(d.error)}` : d.state === "verifying" ? "Checking the checksum…"
      : d.total ? `${size(d.done)} of ${size(d.total)} · ${pct}%` : "Starting…";
    return `<li class="mf-dl is-${d.state}"><div class="mf-head"><b class="mf-name">${esc(d.name)}</b><small>${esc(d.repo)}</small>
        <button type="button" class="btn sm ghost" data-act="dlcancel" data-r="${role}" data-n="${esc(d.name)}">${live ? "Cancel" : "Dismiss"}</button></div>
      <div class="meter t-${d.state === "failed" ? "rose" : d.state === "done" ? "green" : "sky"}" role="progressbar" aria-label="${esc(d.name)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${d.state === "done" ? 100 : pct}"><i style="width:${d.state === "done" ? 100 : pct}%"></i></div>
      <small class="mf-sub">${say}</small></li>`;
  }).join("");
  return `<div id="mdlGet-${role}">${bars ? `<ul class="mf-dls">${bars}</ul>` : ""}${list}</div>`;
}
export function hfFormHTML(role) {
  const R = ROLES[role], folder = st.models?.roles[role].folder || `models/${role === "embed" ? "embedding" : "chat"}`;
  const eg = role === "embed" ? "e.g. unsloth/embeddinggemma-300m-GGUF" : "e.g. unsloth/Qwen3.5-4B-GGUF";
  return `<form id="hfForm-${role}" class="mf-hf" data-r="${role}"><label for="hfRepo-${role}">Download ${role === "embed" ? "an embedding" : "a chat"} model from Hugging Face</label>
    <div class="mf-hf-row"><input id="hfRepo-${role}" type="text" placeholder="owner/name, ${eg}" value="${esc(st.hfRepo?.[role] || "")}" spellcheck="false" autocomplete="off" autocapitalize="off">
    <button class="btn sm" type="submit">${I("search")}List files</button></div>
    <p class="note">Only public repos. Each file is checked against Hugging Face's checksum before it lands in ${esc(folder)}/.</p></form>`;
}
const rolePanel = role => `<section class="mf-role t-${ROLES[role].tone}" aria-label="${ROLES[role].title}">${filesHTML(role)}${hfFormHTML(role)}${getHTML(role)}</section>`;

export const modelsCard = () => `${diskHTML()}${ORDER.map(rolePanel).join("")}`;

export async function listRepo(role) {
  const repo = ($(`#hfRepo-${role}`)?.value || "").trim().replace(/^https?:\/\/huggingface\.co\//, "").replace(/\/(tree|blob|resolve)\/.*$/, "").replace(/\/$/, "");
  if (!repo) return;
  st.hfRepo = { ...st.hfRepo, [role]: repo };
  st.hf = { ...st.hf, [role]: { repo, loading: true } };
  paintModels();
  const shown = () => st.hf?.[role]?.loading && st.hf[role].repo === repo;   // closed, or listed again, while it was loading
  try {
    const files = (await api.get(`/api/models/hf?repo=${encodeURIComponent(repo)}&role=${role}`)).files;
    if (shown()) st.hf = { ...st.hf, [role]: { repo, files } };
  } catch (e) { if (shown()) st.hf = { ...st.hf, [role]: { repo, err: why(e) } }; }
  paintModels();
}
export function closeRepo(role) {
  st.hf = { ...st.hf, [role]: undefined };
  paintModels();
}
export async function download(role, path) {
  try { await api.post("/api/models/download", { repo: st.hf[role].repo, path, role }); }
  catch (e) { toast("rose", "alert", why(e)); }
  loadModels();
}
export async function cancelDownload(role, name) {
  try { await api.del(`/api/models/download/${role}/${encodeURIComponent(name)}`); }
  catch (e) { toast("rose", "alert", why(e)); }
  loadModels();
}

/* ── switching and deleting ── */
const fileOf = (role, name) => st.models?.roles[role].files.find(f => f.name === name);
export function useModel(role, name, sure = false) {
  const f = fileOf(role, name), d = st.models, R = ROLES[role];
  if (!f) return;
  const svc = st.servers?.services.find(s => s.id === role), running = !!svc?.health?.ok || svc?.health?.state === "loading";
  if (!sure) {
    const tested = f.tested;
    const effect = role === "chat"
      ? `${running ? "The chat server starts again on it: runs skip fact extraction for the minute it takes to load." : "The chat server loads it the next time it starts."}`
      : `${running ? "The embedding server starts again on it, and new articles wait to be grouped while it loads. " : "The embedding server loads it the next time it starts. "}Articles in the window are embedded again on the next run, and Grouping was tuned on ${esc(d.roles.embed.tested)}: another model can group worse until the similarity setting is tuned for it.`;
    openModal(`<div class="m-head"><h3>${R.use} with ${esc(name)}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body">
        <p style="margin:0">${effect} ${esc(d.roles[role].active || "The current file")} stays in ${esc(d.roles[role].folder)}/.</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-${tested ? R.tone : "amber"}" data-act="mfusego" data-r="${role}" data-n="${esc(name)}">${R.use}</button></div>`);
    return;
  }
  if (modal.open) modal.close();
  activate(role, name);
}
async function activate(role, name) {
  const R = ROLES[role];
  try {
    const r = await api.post("/api/models/activate", { role, name });
    if (r.restarted) st.srvBusy = { ...st.srvBusy, [role]: { word: "Loading model…", action: "restart", at: Date.now(), posted: true } };
    toast(R.tone, R.icon, `${role === "chat" ? "Chat" : "Embedding"} model: ${name}`);
  } catch (e) { toast("rose", "alert", why(e)); }
  loadModels();
  loadServers();
}
export function deleteFile(role, name, sure = false) {
  const f = fileOf(role, name);
  if (!f) return;
  if (!sure) {
    openModal(`<div class="m-head"><h3>Delete ${esc(name)}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><p style="margin:0">Frees ${size(f.size)}. Nothing uses it now; to have it back, download it again.</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-rose" data-act="mfdelgo" data-r="${role}" data-n="${esc(name)}">${I("trash")}Delete</button></div>`);
    return;
  }
  if (modal.open) modal.close();
  api.del(`/api/models/${role}/${encodeURIComponent(name)}`).then(() => toast("slate", "trash", `Deleted ${name}`), e => toast("rose", "alert", why(e))).then(loadModels);
}
