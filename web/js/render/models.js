// Settings → Model: the model files in models/ (GET /api/models, gz/modelfiles.py). Each file with its size, quant,
// what uses it, whether the final test covered it and its benchmark; switching the chat model to another file,
// deleting files nothing uses, and downloading from Hugging Face with progress and a checksum check. The embedding
// model is shown but not switched: every stored article would need embedding again.
import { api } from "../api.js";
import { modal, openModal } from "../modals.js";
import { loadServers } from "./servers.js";
import { st } from "../state.js";
import { notify, toast } from "../ui.js";
import { $, I, esc } from "../util.js";

const showing = () => st.view === "settings" && st.setTab === "model";
const RUNNING = ["starting", "downloading", "verifying"];
const why = e => e.message.replace(/^\w+ \S+: \d+ /, "");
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
    if (seen[d.name] && RUNNING.includes(seen[d.name]) && d.state === "done")
      notify({ kind: "model", tone: "green", icon: "download", title: `Downloaded ${d.name}`, body: `${size(d.total || d.done)}, checksum checked. It's in models/; choose it under Model files.` });
    else if (seen[d.name] && RUNNING.includes(seen[d.name]) && d.state === "failed")
      notify({ kind: "model", tone: "rose", icon: "alert", title: `Download failed: ${d.name}`, body: d.error });
    seen[d.name] = d.state;
  }
}
export function paintModels() {
  if (!showing()) return;
  for (const [id, html] of [["mdlFiles", filesHTML], ["mdlGet", getHTML]]) {
    const el = $(`#${id}`);
    if (!el) continue;
    const a = document.activeElement?.closest?.(`#${id} [data-act]`), key = a && `[data-act="${a.dataset.act}"][data-n="${a.dataset.n ?? ""}"]`;
    el.outerHTML = html();
    if (key) $(`#${id} ${key}`)?.focus({ preventScroll: true });
  }
}

const size = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1e6))} MB`;
const tag = (text, cls = "") => `<span class="mf-tag ${cls}">${text}</span>`;
// what the benchmark measured for a file: on the target's CPU emulation, or (said plainly) on this machine's GPU
function benchLine(b) {
  if (!b) return "Not benchmarked";
  const parts = [b.sec_per_article != null && `${b.sec_per_article.toFixed(1)} s/article`, b.verified_pct != null && `${b.verified_pct}% verified`, b.peak_rss_gb != null && `${b.peak_rss_gb} GB peak`].filter(Boolean);
  return `${parts.join(" · ")}${b.profile === "gpu" ? " · on the GPU, not the target" : ""}`;
}
function row(f, d) {
  const chat = f.roles.includes("chat"), embed = f.roles.includes("embed");
  const tags = [f.arch && tag(esc(f.arch), "mf-arch"), f.quant && tag(esc(f.quant)), chat && tag("Chat", "t-orange role"), embed && tag("Embedding", "t-indigo role"),
    f.tested.length ? tag(`${I("check")}Tested`, "t-green") : ""].filter(Boolean).join("");
  const acts = embed ? `<span class="mf-locked" title="The embedding model isn't switched here">${I("lock")}</span>`
    : chat ? `<span class="mf-inuse">In use</span>`
    : f.embedder ? `<span class="mf-inuse" title="An embedding model can't answer as the chat model">Embedding model</span>
       <button type="button" class="icon-btn sm" data-act="mfdel" data-n="${esc(f.name)}" aria-label="Delete ${esc(f.name)}" title="Delete">${I("trash")}</button>`
    : `<button type="button" class="btn sm ghost" data-act="mfuse" data-n="${esc(f.name)}"${d.runActive ? " disabled" : ""}>Use for chat</button>
       <button type="button" class="icon-btn sm" data-act="mfdel" data-n="${esc(f.name)}" aria-label="Delete ${esc(f.name)}" title="Delete">${I("trash")}</button>`;
  return `<li class="mf-row${chat || embed ? " is-active" : ""}">
    <div class="mf-main"><div class="mf-head"><b class="mf-name">${esc(f.name)}</b>${tags}</div>
      <small class="mf-sub">${size(f.size)} · ${benchLine(f.bench)}</small></div>
    <div class="mf-acts">${acts}</div></li>`;
}
export function filesHTML() {
  const d = st.models;
  if (!d) return `<div id="mdlFiles"><p class="note" style="margin:0 0 12px">${st.modelsErr ? `Couldn't read models/: ${esc(st.modelsErr)}` : "Reading models/…"}</p></div>`;
  const runActive = !!st.servers?.runActive, have = new Set(d.files.map(f => f.name));
  const off = d.active.chat && d.active.chat !== d.tested.chat;
  const back = off && have.has(d.tested.chat)
    ? `<div class="callout t-amber mf-off">${I("alert")}<div><p>The chat model is <b>${esc(d.active.chat)}</b>, which the final test didn't cover: facts from it haven't been checked against the prompt.</p></div>
       <button type="button" class="btn sm tone t-amber act" data-act="mfuse" data-n="${esc(d.tested.chat)}">Back to ${esc(d.tested.chat.replace(/\.gguf$/, ""))}</button></div>` : "";
  const used = d.disk.total - d.disk.free, pct = Math.round(used / d.disk.total * 100);
  return `<div id="mdlFiles">
    ${back}
    <div class="mf-disk"><span>${I("stack")}<b>${size(d.used)}</b> in ${d.files.length} file${d.files.length === 1 ? "" : "s"}</span><span class="mf-disk-free">${size(d.disk.free)} free of ${size(d.disk.total)}</span>
      <div class="meter t-${pct > 90 ? "rose" : pct > 75 ? "amber" : "slate"}" role="img" aria-label="Disk ${pct}% used"><i style="width:${pct}%"></i></div></div>
    ${d.files.length ? `<ul class="mf-list">${d.files.map(f => row(f, { runActive })).join("")}</ul>` : `<p class="note" style="margin:0 0 12px">No model files in models/ yet. Download one below.</p>`}
    <p class="note mf-lock">${I("lock")}The embedding model isn't switched here: every stored article would need embedding again, and the similarity threshold tuning again.</p>
  </div>`;
}

/* ── Hugging Face ── */
function getHTML() {
  const h = st.hf, dl = st.models?.downloads || [], going = new Map(dl.map(d => [d.name, d]));
  const list = !h ? "" : h.loading ? `<p class="note">Reading ${esc(h.repo)}…</p>`
    : h.err ? `<p class="note mf-err">${esc(h.err)}</p>`
    : !h.files.length ? `<p class="note">No GGUF files in ${esc(h.repo)}.</p>`
    : `<ul class="mf-list mf-hf-list">${h.files.map(f => {
      const d = going.get(f.name), here = f.have || st.models?.files.some(x => x.name === f.name);
      const act = here ? `<span class="mf-inuse">In models/</span>` : d && RUNNING.includes(d.state) ? `<span class="mf-inuse">Downloading</span>`
        : `<button type="button" class="btn sm ghost" data-act="hfget" data-n="${esc(f.path)}">${I("download")}Download</button>`;
      return `<li class="mf-row"><div class="mf-main"><div class="mf-head"><b class="mf-name">${esc(f.path)}</b>${f.quant ? tag(esc(f.quant)) : ""}</div><small class="mf-sub">${size(f.size)}</small></div><div class="mf-acts">${act}</div></li>`;
    }).join("")}</ul>`;
  const bars = dl.map(d => {
    const pct = d.total ? Math.floor(d.done / d.total * 100) : 0, live = RUNNING.includes(d.state);
    const say = d.state === "done" ? "Done, checksum checked" : d.state === "failed" ? `Failed: ${esc(d.error)}` : d.state === "verifying" ? "Checking the checksum…"
      : d.total ? `${size(d.done)} of ${size(d.total)} · ${pct}%` : "Starting…";
    return `<li class="mf-dl is-${d.state}"><div class="mf-head"><b class="mf-name">${esc(d.name)}</b><small>${esc(d.repo)}</small>
        <button type="button" class="btn sm ghost" data-act="dlcancel" data-n="${esc(d.name)}">${live ? "Cancel" : "Dismiss"}</button></div>
      <div class="meter t-${d.state === "failed" ? "rose" : d.state === "done" ? "green" : "sky"}" role="progressbar" aria-label="${esc(d.name)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${d.state === "done" ? 100 : pct}"><i style="width:${d.state === "done" ? 100 : pct}%"></i></div>
      <small class="mf-sub">${say}</small></li>`;
  }).join("");
  return `<div id="mdlGet">${bars ? `<ul class="mf-dls">${bars}</ul>` : ""}${list}</div>`;
}
export function hfFormHTML() {
  return `<form id="hfForm" class="mf-hf"><label for="hfRepo">Download from Hugging Face</label>
    <div class="mf-hf-row"><input id="hfRepo" type="text" placeholder="owner/name, e.g. unsloth/Qwen3.5-4B-GGUF" value="${esc(st.hfRepo || "")}" spellcheck="false" autocomplete="off" autocapitalize="off">
    <button class="btn sm" type="submit">${I("search")}List files</button></div>
    <p class="note">Only public repos. Each file is checked against Hugging Face's checksum before it lands in models/.</p></form>`;
}
export const modelsCard = () => `${filesHTML()}${hfFormHTML()}${getHTML()}`;

export async function listRepo() {
  const repo = ($("#hfRepo")?.value || "").trim().replace(/^https?:\/\/huggingface\.co\//, "").replace(/\/(tree|blob|resolve)\/.*$/, "").replace(/\/$/, "");
  if (!repo) return;
  st.hfRepo = repo;
  st.hf = { repo, loading: true };
  paintModels();
  try { st.hf = { repo, files: (await api.get(`/api/models/hf?repo=${encodeURIComponent(repo)}`)).files }; }
  catch (e) { st.hf = { repo, err: why(e) }; }
  paintModels();
}
export async function download(path) {
  try { await api.post("/api/models/download", { repo: st.hf.repo, path }); }
  catch (e) { toast("rose", "alert", why(e)); }
  loadModels();
}
export async function cancelDownload(name) {
  try { await api.del(`/api/models/download/${encodeURIComponent(name)}`); }
  catch (e) { toast("rose", "alert", why(e)); }
  loadModels();
}

/* ── switching and deleting ── */
const fileOf = name => st.models?.files.find(f => f.name === name);
export function useForChat(name, sure = false) {
  const f = fileOf(name), d = st.models;
  if (!f) return;
  const chat = st.servers?.services.find(s => s.id === "chat"), running = !!chat?.health?.ok || chat?.health?.state === "loading";
  if (!sure) {
    const tested = f.tested.includes("chat");
    openModal(`<div class="m-head"><h3>Use ${esc(name)} for chat?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body">
        ${tested ? "" : `<div class="callout t-amber" style="margin-bottom:12px">${I("alert")}<div><p><b>Untested.</b> The prompt and the final test were measured with ${esc(d.tested.chat)}. Facts from another model haven't been checked, and the Pipeline's numbers may not hold.</p></div></div>`}
        <p style="margin:0">${running ? "The chat server starts again on it: runs skip fact extraction for the minute it takes to load." : "The chat server loads it the next time it starts."} ${esc(d.active.chat || "The current file")} stays in models/, so switching back is one click.</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-${tested ? "orange" : "amber"}" data-act="mfusego" data-n="${esc(name)}">Use for chat</button></div>`);
    return;
  }
  if (modal.open) modal.close();
  activate(name);
}
async function activate(name) {
  try {
    const r = await api.post("/api/models/activate", { role: "chat", name });
    if (r.restarted) st.srvBusy = { ...st.srvBusy, chat: { word: "Loading model…", action: "restart", at: Date.now(), posted: true } };
    toast("orange", "zap", `Chat model: ${name}`);
  } catch (e) { toast("rose", "alert", why(e)); }
  loadModels();
  loadServers();
}
export function deleteFile(name, sure = false) {
  const f = fileOf(name);
  if (!f) return;
  if (!sure) {
    openModal(`<div class="m-head"><h3>Delete ${esc(name)}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><p style="margin:0">Frees ${size(f.size)}. Nothing uses it now; to have it back, download it again.</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-rose" data-act="mfdelgo" data-n="${esc(name)}">${I("trash")}Delete</button></div>`);
    return;
  }
  if (modal.open) modal.close();
  api.del(`/api/models/${encodeURIComponent(name)}`).then(() => toast("slate", "trash", `Deleted ${name}`), e => toast("rose", "alert", why(e))).then(loadModels);
}
