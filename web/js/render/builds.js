// Settings → Manage models: the llama.cpp build each side (CPU, GPU) runs (GET /api/llama, gz/llamabuilds.py). The build
// config/models.toml names is the default one; this card lists it with the builds installed from GitHub, finds newer releases, installs one (checked against GitHub's checksum) and switches a side to
// another build. A switch starts the servers on that side again; if one won't start, the old build comes back.
import { api } from "../api.js";
import { modal, openModal } from "../modals.js";
import { loadServers } from "./servers.js";
import { S, isoMin, st } from "../state.js";
import { notify, toast } from "../ui.js";
import { $, CLOCK, I, esc, fmtTime } from "../util.js";

const showing = () => !!$("#mdPage");  // Manage models
const RUNNING = ["starting", "downloading", "verifying", "unpacking"];
const why = e => e.message.replace(/^\w+ \S+: \d+ /, "");
const size = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1e6))} MB`;
const SIDE = { cpu: "CPU", gpu: "GPU" };
const gpuName = id => id?.endsWith("-vulkan") ? "Vulkan" : "CUDA";
const buildLabel = b => esc(b.tag || label(b)) + (b.id && b.profile === "gpu" ? ` · ${gpuName(b.id)}` : "");
let timer = null, loading = false;

// the side the chat server runs on, until the reader picks one
const side = () => st.servers?.services.find(s => s.id === "chat")?.profile || "cpu";
const label = v => v?.build ? `b${v.build}` : "unknown";
// llama.cpp puts out several releases a day, so a date alone doesn't tell them apart
const when = iso => {
  if (!iso) return "";
  const date = ms => new Date(ms).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: CLOCK.tz });
  const d = date(Date.parse(iso));
  return `${d === date(CLOCK.origin + CLOCK.now() * 60000) ? "Today" : d}, ${fmtTime(isoMin(iso))}`;
};
const NAME = { chat: "chat model", embed: "grouping model" };
const onSide = (p, up) => (st.servers?.services || []).filter(s => NAME[s.id] && s.profile === p && up(s.health || {})).map(s => NAME[s.id]);

export async function loadLlama() {
  if (loading) return;
  loading = true;
  try { st.llama = await api.get("/api/llama"); st.llamaErr = null; } catch (e) { st.llamaErr = why(e); }
  loading = false;
  settle();
  paintLlama();
  clearTimeout(timer);
  if (showing() && st.llama?.downloads.some(d => RUNNING.includes(d.state))) timer = setTimeout(loadLlama, 1000);
}
// an install that has just finished or failed is told once, in the notifications
function settle() {
  const seen = st.llamaSeen || (st.llamaSeen = {});
  for (const d of st.llama?.downloads || []) {
    if (seen[d.id] && RUNNING.includes(seen[d.id]) && d.state === "done")
      notify({ kind: "model", tone: "green", icon: "download", title: `Installed llama.cpp ${d.tag}`, body: `For the ${SIDE[d.profile]}, checksum checked. Choose it under Settings, Manage models.` });
    else if (seen[d.id] && RUNNING.includes(seen[d.id]) && d.state === "failed")
      notify({ kind: "model", tone: "rose", icon: "alert", title: `Install failed: llama.cpp ${d.tag}`, body: d.error });
    seen[d.id] = d.state;
  }
}
export function paintLlama() {
  const el = $("#llamaCard");
  if (!el || !showing()) return;
  const a = document.activeElement?.closest?.("#llamaCard [data-act]"), key = a && `[data-act="${a.dataset.act}"][data-b="${a.dataset.b ?? ""}"][data-p="${a.dataset.p ?? ""}"]`;
  const typed = $("#llamaTag")?.value, at = $("#llamaCard .llb-rel")?.scrollTop;
  el.outerHTML = cardHTML();
  if (at && $("#llamaCard .llb-rel")) $("#llamaCard .llb-rel").scrollTop = at;
  if (typed && $("#llamaTag")) $("#llamaTag").value = typed;
  if (key) $(`#llamaCard ${key}`)?.focus({ preventScroll: true });
}

// which model servers run on this side now; servers.js calls paintRunning each time it has asked them
const runningHTML = p => {
  const on = st.appStopped ? [] : onSide(p, h => h.ok);
  return `<small id="llamaRun" data-p="${p}">${on.length ? `<span class="dot ok"></span>Running now: ${on.join(" and ")}` : ""}</small>`;
};
export function paintRunning() {
  const el = $("#llamaRun");
  if (el) el.outerHTML = runningHTML(el.dataset.p);
}

const hint = (title, meta = "") => `aria-label="${title}" data-tip="${esc(`<b>${title}</b>${meta ? `<span class='m'>${meta}</span>` : ""}`)}"`;
function row(p, b, d) {
  // one build: the config's own (id null) or an installed one
  const id = b.id ?? null, active = id === d.selected, runActive = !!st.servers?.runActive;
  const name = buildLabel(id ? b : { ...b, profile: p, id: d.defaultId });
  const sub = [id ? "Installed from GitHub" : "Default", b.size && size(b.size)].filter(Boolean).join(" · ");
  const state = active ? `<span class="mf-state on" role="img" ${hint("In use")}>${I("check")}</span>`
    : `<button type="button" class="btn sm ghost" data-act="llause" data-p="${p}" data-b="${esc(id ?? "")}"${runActive ? " disabled" : ""} ${hint("Use this build", runActive ? "Wait for the run to finish" : `Starts the ${SIDE[p]} servers again`)}>Use</button>`;
  const del = id && !active ? `<button type="button" class="icon-btn sm mf-del" data-act="lladel" data-p="${p}" data-b="${esc(id)}" ${hint("Remove", `Frees ${size(b.size)}`)}>${I("trash")}</button>` : "";
  return `<li class="mf-row${active ? " is-active" : ""}"><div class="mf-main"><div class="mf-head"><b class="mf-name">${name}</b></div>
    <small class="mf-sub">${sub}</small></div><div class="mf-acts">${state}${del}</div></li>`;
}
function releasesHTML(p) {
  const r = st.llamaRel, vulkan = p === "gpu" && !!st.llamaVulkan;
  const variant = vulkan ? "gpu-vulkan" : p;
  const matches = b => b.profile === p && vulkan === b.id.endsWith("-vulkan");
  const have = new Set((st.llama?.installed || []).filter(matches).map(b => b.tag));
  const going = new Set((st.llama?.downloads || []).filter(d => matches(d) && RUNNING.includes(d.state)).map(d => d.tag));
  const pr = st.llama.profiles[p];
  const base = vulkan === !!pr.defaultId?.endsWith("-vulkan") && pr.default;
  const backend = p === "gpu" ? `<div class="seg" role="group" aria-label="GPU download">
    <button type="button" data-act="llabackend" data-p="cuda" aria-pressed="${!vulkan}">CUDA</button>
    <button type="button" data-act="llabackend" data-p="vulkan" aria-pressed="${vulkan}">Vulkan</button></div>` : "";
  const tagBox = `<div class="llb-tag"><label for="llamaTag">Install by build number</label><div class="mf-hf-row"><input id="llamaTag" type="text" placeholder="e.g. b13559" spellcheck="false" autocomplete="off" autocapitalize="off">
      <button type="button" class="btn sm" data-act="llaget" data-p="${p}" data-b="">${I("download")}Install</button></div></div>`;
  let list = "";
  if (r?.loading) list = `<p class="note">Asking GitHub…</p>`;
  else if (r?.err) list = `<p class="note mf-err">${esc(r.err)}</p>`;
  else if (r?.releases) {
    const rows = r.releases.filter(x => x.size[variant]).slice(0, 10);
    list = rows.length ? `<ul class="mf-list llb-rel" tabindex="0" aria-label="${SIDE[p]} builds on GitHub">${rows.map((x, i) => {
      const act = base?.present && x.tag === label(base) ? `<span class="mf-inuse">Default</span>` : have.has(x.tag) ? `<span class="mf-inuse">Installed</span>` : going.has(x.tag) ? `<span class="mf-inuse">Installing</span>`
        : `<button type="button" class="btn sm ghost" data-act="llaget" data-p="${p}" data-b="${esc(x.tag)}" aria-label="Install ${esc(x.tag)}">${I("download")}Install</button>`;
      return `<li class="mf-row"><div class="mf-main"><div class="mf-head"><b class="mf-name">${esc(x.tag)}</b>${i ? "" : `<span class="llb-new">Newest</span>`}</div><small class="mf-sub">${when(x.published)}</small></div><span class="llb-size" title="Download size">${size(x.size[variant])}</span><div class="mf-acts">${act}</div></li>`;
    }).join("")}</ul>` : `<p class="note">No recent release has a ${SIDE[p]} build.</p>`;
  }
  const bars = barsHTML();
  return `<div class="llb-find"><div class="llb-head"><div><h5>Builds on GitHub</h5><p>Newer builds haven't been tested with your models. You can switch back at any time.</p></div>
      <button type="button" class="btn sm" data-act="llalook" data-p="${p}">${I("refresh")}${r?.releases ? "Look again" : "Look for newer builds"}</button></div>${backend}${bars ? `<ul class="mf-dls">${bars}</ul>` : ""}${list}${tagBox}</div>`;
}
function barsHTML() {
  return (st.llama?.downloads || []).map(d => {
    const pct = d.total ? Math.floor(d.done / d.total * 100) : 0, live = RUNNING.includes(d.state);
    const say = d.state === "done" ? "Installed, checksum checked" : d.state === "failed" ? `Failed: ${esc(d.error)}` : d.state === "verifying" ? "Checking the checksum…"
      : d.state === "unpacking" ? "Unpacking…" : d.total ? `${size(d.done)} of ${size(d.total)} · ${pct}%` : "Starting…";
    return `<li class="mf-dl is-${d.state}"><div class="mf-head"><b class="mf-name">${esc(d.tag)}</b><small>${d.profile === "gpu" ? gpuName(d.id) : "CPU"}</small>
        <button type="button" class="btn sm ghost" data-act="llacancel" data-b="${esc(d.id)}">${live ? "Cancel" : "Dismiss"}</button></div>
      <div class="meter t-${d.state === "failed" ? "rose" : d.state === "done" ? "green" : "sky"}" role="progressbar" aria-label="${esc(d.tag)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${d.state === "done" ? 100 : pct}"><i style="width:${d.state === "done" ? 100 : pct}%"></i></div>
      <small class="mf-sub">${say}</small></li>`;
  }).join("");
}
function cardHTML() {
  const d = st.llama;
  if (!d) return `<div id="llamaCard"><p class="note" style="margin:0 0 12px">${st.llamaErr ? `Couldn't read the llama.cpp builds${S.developerTools ? ` · ${esc(st.llamaErr)}` : ""}` : "Reading the llama.cpp builds…"}</p></div>`;
  const both = ["cpu", "gpu"];
  const hasGpu = d.profiles.gpu.default.present || d.installed.some(b => b.profile === "gpu");
  const p = st.llamaSide || (hasGpu ? side() : "cpu"), pr = d.profiles[p];
  const seg = `<div class="seg" role="group" aria-label="CPU or GPU">${both.map(x => `<button type="button" data-act="llaside" data-p="${x}" aria-pressed="${x === p}">${SIDE[x]}</button>`).join("")}</div>`;
  const mine = d.installed.filter(b => b.profile === p);
  const rows = (pr.default.present ? row(p, { ...pr.default, id: null }, pr) : "") + mine.map(b => row(p, b, pr)).join("");
  return `<div id="llamaCard" class="llb">
    <div class="mf-role-head"><div><h4>llama.cpp build</h4><p>${rows ? `The ${SIDE[p]} uses ${buildLabel({ ...pr.using, profile: p, id: pr.selected || pr.defaultId })}.` : `No ${SIDE[p]} build here yet.`}</p>${runningHTML(p)}</div><span class="mf-role-meta">${seg}</span></div>
      ${rows ? `<ul class="mf-list">${rows}</ul>` : ""}
    ${releasesHTML(p)}
  </div>`;
}
export const llamaCard = () => cardHTML();

export function chooseSide(p) {
  st.llamaSide = p;
  paintLlama();
}
export async function lookForBuilds(refresh = true) {
  st.llamaRel = { loading: true };
  paintLlama();
  try { st.llamaRel = await api.get(`/api/llama/releases${refresh ? "?refresh=true" : ""}`); }
  catch (e) { st.llamaRel = { err: why(e) }; }
  paintLlama();
}
export async function install(p, tag) {
  tag = (tag || $("#llamaTag")?.value || "").trim().toLowerCase();
  if (!/^b\d{1,7}$/.test(tag)) return toast("rose", "alert", "A build number looks like b13559");
  try { await api.post("/api/llama/install", { tag, profile: p, vulkan: p === "gpu" && !!st.llamaVulkan }); }
  catch (e) { toast("rose", "alert", why(e)); }
  if ($("#llamaTag")) $("#llamaTag").value = "";
  loadLlama();
}
export async function cancelInstall(id) {
  try { await api.del(`/api/llama/install/${encodeURIComponent(id)}`); }
  catch (e) { toast("rose", "alert", why(e)); }
  loadLlama();
}

/* ── switching and removing ── */
export function useBuild(p, id, sure = false) {
  const d = st.llama, pr = d?.profiles[p];
  if (!pr) return;
  const b = id ? d.installed.find(x => x.id === id) : { ...pr.default, profile: p, id: pr.defaultId };
  if (!b) return;
  if (!sure) {
    const running = onSide(p, h => h.ok || h.state === "loading");
    const effect = running.length ? `The ${running.join(" and ")} start${running.length > 1 ? "" : "s"} again on it: runs skip that work for the minute it takes to load. If one won't start, the build you have now comes back.`
      : `The ${SIDE[p]} servers use it the next time they start.`;
    openModal(`<div class="m-head"><h3>Use ${buildLabel(b)} on the ${SIDE[p]}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><p style="margin:0 0 8px">${effect}</p>
        <p style="margin:0">The numbers in Model files won't compare with the ones from before until you run your models again.</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-sky" data-act="llausego" data-p="${p}" data-b="${esc(id ?? "")}">Use this build</button></div>`);
    return;
  }
  if (modal.open) modal.close();
  switchTo(p, id || null);
}
async function switchTo(p, id) {
  try {
    const r = await api.put(`/api/llama/${p}`, { build: id });
    if (r.restarted.length) for (const role of r.restarted) st.srvBusy = { ...st.srvBusy, [role]: { word: "Loading model…", action: "restart", at: Date.now(), posted: true } };
    toast("sky", "stack", `${SIDE[p]} uses ${id ? id.split("-")[0] : label(st.llama?.profiles[p].default)}`);
  } catch (e) { toast("rose", "alert", why(e)); }
  loadLlama();
  loadServers();
}
export function removeBuild(p, id, sure = false) {
  const b = st.llama?.installed.find(x => x.id === id);
  if (!b) return;
  if (!sure) {
    openModal(`<div class="m-head"><h3>Remove ${buildLabel(b)}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><p style="margin:0">Frees ${size(b.size)}. Nothing uses it now; to have it back, install it again.</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-rose" data-act="lladelgo" data-p="${p}" data-b="${esc(id)}">${I("trash")}Remove</button></div>`);
    return;
  }
  if (modal.open) modal.close();
  api.del(`/api/llama/builds/${encodeURIComponent(id)}`).then(() => toast("slate", "trash", `Removed ${b.tag}`), e => toast("rose", "alert", why(e))).then(loadLlama);
}
