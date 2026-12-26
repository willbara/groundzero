// The app's three servers (GET /api/servers, gz/servers.py) on Settings → Manage models: for each, whether it runs,
// with Start, Stop and Restart, and for a model server CPU or GPU (when this machine has the GPU build), reasoning and
// when it runs. Developer tools add its figures, startup values and systemd log. Refreshed every few seconds while
// Settings or that page is open.
import { api } from "../api.js";
import { modal, openModal } from "../modals.js";
import { renderView } from "./chrome.js";
import { D, S, isoMin, st } from "../state.js";
import { notify, pressDone, toast } from "../ui.js";
import { $, I, esc, fmt } from "../util.js";
import { paintRunning } from "./builds.js";
import { paintModel } from "./manage.js";
import { loadModels } from "./models.js";
import { field, segSet } from "./settings.js";

const TONE = { app: "accent", chat: "orange", embed: "indigo" };
// Settings' main page has the model tiles; Manage models has the servers themselves
const showing = () => !!$("#mdTiles, #mdPage");
let timer = null, loading = false, again = false;
// what the model rows say about an API server (settings.js): the page is drawn again when this changes
const apiShown = () => { const a = st.servers?.api, h = a?.health; return JSON.stringify([a?.ready, a?.url, a?.model, a?.token, h?.ok, h?.error]); };

export async function loadServers(fresh = false) {
  if (loading) { again = true; return; }  // asked during a check, so for something newer than that check may see
  loading = true;
  const first = !st.servers, api0 = apiShown();
  try { st.servers = await api.get(`/api/servers${fresh === true ? "?fresh=true" : ""}`); st.serversErr = null; st.appStopped = false; } catch (e) { st.serversErr = e.message.replace(/^GET \S+: /, ""); }
  await Promise.all(Object.keys(st.srvLogOpen || {}).map(readLog));
  await pressDone();
  loading = false;
  settleBusy();
  if (((first && st.servers) || api0 !== apiShown()) && showing()) {  // other rows on the page read it too
    const a = document.activeElement?.closest("#view :is(button, input, select)");  // whatever has the keyboard keeps it
    const key = a && (a.id ? `#${a.id}` : a.localName + Object.entries(a.dataset).map(([k, v]) => `[data-${k.replace(/[A-Z]/g, c => "-" + c.toLowerCase())}="${CSS.escape(v)}"]`).join(""));
    renderView(true);
    if (key) $(`#view ${key}`)?.focus({ preventScroll: true });
  }
  else { paintServers(); paintRunning(); paintModel(); }
  clearTimeout(timer);
  const soon = again; again = false;
  if (showing()) { timer = setTimeout(loadServers, soon ? 0 : Object.keys(st.srvBusy || {}).length ? 1500 : 6000); loadModels(); }
}
async function readLog(id) {
  try { st.srvLogs = { ...st.srvLogs, [id]: (await api.get(`/api/servers/${id}/log?lines=80`)).lines }; }
  catch (e) { st.srvLogs = { ...st.srvLogs, [id]: [`Couldn't read the log: ${e.message.replace(/^GET \S+: \d+ /, "")}`] }; }
}
// redrawn in place; the button that had the keyboard gets it back
export function paintServers() {
  if (!$("#mdPage")) return;
  const a = document.activeElement?.closest?.("#srvTop [data-act], .srv [data-act]");
  const key = a && ["act", "s", "a", "p", "on", "val"].filter(k => a.dataset[k] !== undefined).map(k => `[data-${k}="${a.dataset[k]}"]`).join("");
  // a log someone scrolled up in stays where they left it; one at its end follows new lines
  const kept = Object.fromEntries([...document.querySelectorAll(".srv-log")].map(p => [p.dataset.s, p.scrollTop + p.clientHeight >= p.scrollHeight - 4 ? -1 : p.scrollTop]));
  $("#srvTop").outerHTML = serversTop();
  for (const id of ["chat", "embed", "app"]) $(`#srv-${id}`).outerHTML = serverHTML(id);
  document.querySelectorAll(".srv-log").forEach(p => { const k = kept[p.dataset.s]; p.scrollTop = k == null || k < 0 ? p.scrollHeight : k; });
  if (key) $(`#mdPage ${key}`)?.focus({ preventScroll: true });
}

const bytes = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.round(n / 1e6)} MB`;
const upFor = s => s >= 86400 ? `${Math.floor(s / 86400)}d ${Math.floor(s % 86400 / 3600)}h` : s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m` : s >= 60 ? `${Math.floor(s / 60)}m` : `${Math.round(s)}s`;

// [dot, word]: what the page can say for sure, from the server's own answer first and systemd second
export function stateOf(s) {
  const h = s.health || {}, u = s.unit, busy = st.srvBusy?.[s.id];
  if (st.appStopped) return ["off", s.id === "app" ? "Stopped" : "Unknown"];  // what's here is from before it stopped
  if (busy) return ["run", h.state === "loading" ? "Loading model…" : busy.word];
  if (h.ok) return ["ok", "Running"];
  if (h.state === "loading") return ["warn", "Loading model"];
  if (u?.active === "activating") return ["warn", "Starting"];
  if (u?.active === "failed") return ["err", "Failed"];
  if (u && (!u.loaded || u.active === "inactive")) return ["off", "Stopped"];
  return ["err", "Not answering"];
}
// Which servers aren't running, and which of those a run needs, by name
export function attention() {
  const idle = st.servers.services.filter(s => !["ok", "run"].includes(stateOf(s)[0]));
  const waits = s => s.id === "chat" && (S.provider !== "local" || (S.chatServer === "runs" && stateOf(s)[0] === "off"));  // not needed now
  return { idle, down: idle.filter(s => !waits(s)).map(s => s.id === "app" ? "App" : TITLE[s.id]) };
}
// the app's own work: when it next fetches and extracts, and how the last run went
function schedule() {
  const r = D.lastRun, ok = r && r.status === "ok";
  return [
    ["Next fetch", D.nextRun ? fmt(isoMin(D.nextRun)) : "Manual runs"],
    ["Next extraction", S.provider === "off" ? "Model off" : D.nextExtract ? fmt(isoMin(D.nextExtract)) : D.nextRun ? "With the next fetch" : "Manual runs"],
    r ? ["Last run", `${S.developerTools ? `#${r.id} · ` : ""}${fmt(isoMin(r.finished_at || r.started_at))} · <span class="${ok ? "ok" : r.status === "warn" ? "warn" : "err"}">${ok ? "Finished" : r.status === "warn" ? "Finished with warnings" : "Failed"}</span>`] : null,
  ];
}
// why the last run says "with warnings": what it logged at warning level, a few lines of it
function warnings() {
  const w = D.lastRun?.status === "warn" ? D.lastRun.warnings || [] : [];
  if (!w.length) return "";
  return `<ul class="srv-warns" aria-label="Warnings from the last run">${w.slice(0, 4).map(x => `<li>${esc(x)}</li>`).join("")}${w.length > 4 ? `<li class="more">and ${w.length - 4} more, in the run log on the Pipeline page</li>` : ""}</ul>`;
}
// what it means for the app, said once under the server it concerns
function effect(s, dot) {
  if (st.appStopped || dot === "ok" || dot === "run") return "";
  const off = S.provider !== "local";
  if (s.id === "chat" && !off && dot === "off" && S.chatServer === "runs") return "Stopped between runs. It starts a few minutes before the next run that extracts.";
  if (s.id === "chat") return off ? `Not needed while ${S.provider === "off" ? "the model is Off" : "an API server is in use"}.` : "Runs skip fact extraction until it answers.";
  if (s.id === "embed") return "New articles can't be grouped into stories until it answers.";
  return "";
}
// a stopped app can't be started from its own page
const startHow = s => `To start it again, run <code>${esc(s.start)}</code> in a terminal${s.start.startsWith("scripts/") ? ", from the app's folder" : ""}.`;
const TITLE = { chat: "Chat model", embed: "Grouping model" };
const LABEL = { start: ["play", "Start"], restart: ["refresh", "Restart"], stop: ["stop", "Stop"] };
const pairs = (cls, title, rows, note = "") => rows.length ? `<div class="srv-block ${cls}">${title ? `<h4>${title}</h4>` : ""}<dl>${rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>${note ? `<p class="note">${note}</p>` : ""}</div>` : "";
// where it is, how it answers and what it uses, for developer tools
function figures(s, dot) {
  const u = s.unit, h = s.health || {}, mem = u?.memory ?? s.process?.memory, on = dot !== "off";
  return [
    ["Address", `<code>${esc(s.url.replace(/^https?:\/\//, ""))}</code>`],
    ["Latency", h.ok && h.latency_ms != null ? `${Math.round(h.latency_ms)} ms` : ""],
    ["Context", h.ok && h.n_ctx ? `${h.n_ctx.toLocaleString("en-US")} tokens${h.slots > 1 ? ` × ${h.slots}` : ""}` : ""],
    ["Up", on && u?.since_s != null ? upFor(u.since_s) : ""],
    ["RAM", on && mem ? bytes(mem) : ""],
    ["Model", s.model_bytes != null ? `${bytes(s.model_bytes)}${s.profile ? ` on ${s.profile.toUpperCase()}` : ""}` : ""],
    ["Restarts", u?.restarts ? `<span class="warn">${u.restarts}</span>` : ""],
  ].filter(([, v]) => v);
}
// one server as rows of settings; `id` is app, chat or embed
export function serverHTML(id) {
  const all = st.servers, s = all?.services.find(x => x.id === id);
  if (!s) return `<div class="panel sp-card srv" id="srv-${id}"><p class="note">${st.serversErr ? `Couldn't check the servers${S.developerTools ? ` · ${esc(st.serversErr)}` : ""}` : "Checking…"}</p></div>`;
  const [dot, word] = stateOf(s), u = s.unit, h = s.health || {}, dev = S.developerTools, gone = st.appStopped;
  const managed = all.managed && !gone, busy = !!st.srvBusy?.[id], off = busy ? " disabled" : "", name = TITLE[id] || "Groundzero";
  const row = (key, label, ctl, hint = "") => field(label, ctl, hint, "", `srv-${id}-${key}`);
  const why = id === "app" && gone ? startHow(s) : esc(effect(s, dot));
  const err = dev && !h.ok && h.error && dot !== "off" && dot !== "run" ? `<span class="err">${esc(h.error)}</span>` : "";
  const acts = (gone ? [] : s.actions).map(a => `<button type="button" class="btn sm${a === "start" ? ` tone t-${TONE[id]}` : ""}" data-act="srv" data-s="${id}" data-a="${a}"${off}>${I(LABEL[a][0])}${LABEL[a][1]}</button>`).join("");
  const pick = (label, act, opts) => `<div class="seg" role="group" aria-label="${esc(`${name} ${label}`)}">${opts.map(([attr, on, text]) => `<button type="button" data-act="${act}" data-s="${id}" ${attr} aria-pressed="${on}"${off}>${text}</button>`).join("")}</div>`;
  const logOpen = !!st.srvLogOpen?.[id], lines = st.srvLogs?.[id];
  return `<div class="panel sp-card srv is-${dot}" id="srv-${id}">
    ${row("status", id === "app" ? "Groundzero" : "Status", `<span class="srv-state ${dot}"${dev && u ? ` title="systemd unit ${esc(u.name)}"` : ""}><span class="dot ${dot}"></span>${word}</span>${acts ? `<span class="srv-acts">${acts}</span>` : ""}`, [why, err].filter(Boolean).join(" "))}
    ${id === "chat" && all.managed && S.provider !== "api_server" ? row("when", "When it runs", segSet("chatServer", [["always", "Always on"], ["runs", "Only for runs"]]), "Only for runs frees its memory in between.") : ""}
    ${dev && s.profile && managed && all.gpu ? row("on", "Runs on", pick("runs on", "srvprof", ["cpu", "gpu"].map(p => [`data-p="${p}"`, s.profile === p, p.toUpperCase()]))) : ""}
    ${dev && s.reasoning && managed ? row("think", "Reasoning", pick("reasoning", "srvthink", [[`data-on="false"`, !s.reasoning.on, "Off"], [`data-on="true"`, s.reasoning.on, "On"]]), "Slower. The model thinks before it answers.") : ""}
    ${dev && managed && u ? row("log", "Log", `<button type="button" class="btn sm" data-act="srvlog" data-s="${id}" aria-expanded="${logOpen}" aria-controls="srvLog-${id}">${I("terminal")}${logOpen ? "Hide" : "Show"}</button>`) : ""}
    ${logOpen && dev ? `<pre class="srv-log" id="srvLog-${id}" data-s="${id}" tabindex="0" aria-label="${esc(name)} log">${lines ? esc(lines.join("\n")) || "(nothing logged yet)" : "Reading the log…"}</pre>` : ""}
    ${id === "app" && !gone ? pairs("srv-sched", "", schedule().filter(Boolean)) + warnings() : ""}
    ${dev ? pairs("srv-facts", "Right now", figures(s, dot)) : ""}
    ${dev && s.config ? pairs("frz", "Startup values", Object.entries(s.config).map(([k, v]) => [esc(k), esc(String(v))]), "Set when the server starts. They can't be changed here.") : ""}</div>`;
}
// the page's first line: whether everything a run needs is there
export function serversTop() {
  const d = st.servers;
  let head = `<span class="srv-sum">${st.serversErr ? "Couldn't check the servers" : "Checking the servers…"}</span>`, meta = [];
  if (d) {
    const { idle, down } = attention();
    head = st.appStopped ? `<span class="srv-sum warn">${I("alert")}Groundzero is stopped</span>` : !down.length ? `<span class="srv-sum ok">${I("check")}${idle.length ? "Everything needed is running" : "All servers running"}</span>`
      : `<span class="srv-sum warn">${I("alert")}${esc(down.join(" and "))} ${down.length > 1 ? "need" : "needs"} attention</span>`;
    meta = [!d.managed ? "Start or stop these servers outside Groundzero." : "", d.runActive ? "A run is in progress. Stop and restart wait for it." : ""].filter(Boolean);
  }
  return `<div class="srv-top" id="srvTop">${head}${meta.length ? `<span class="srv-meta">${meta.join(" ")}</span>` : ""}
      <button type="button" class="btn sm" data-act="srvcheck">${I("refresh")}Check now</button></div>`;
}

/* ── actions ── */
const NAMES = { app: "the app", chat: "the chat model", embed: "the grouping model" };
function confirmText(s, action) {
  const d = st.servers;
  if (s.id === "app" && action === "stop") return ["Stop Groundzero?", `This page stops working and no feeds are fetched. The model servers keep running. ${startHow(s)}`];
  if (s.id === "app") return ["Restart the app?", "The page reconnects by itself in a few seconds."];
  if (action === "stop") return [`Stop ${NAMES[s.id]}?`, s.id === "chat" ? "Runs skip fact extraction until it's started again." : "New articles aren't grouped into stories until it's started again."];
  if (s.id === "chat" && action === "start" && S.provider === "local" && !d.extractSince)
    return ["Start the chat model?", "Runs have no article limit, so the next one would extract from stories already in the inbox. Choose what runs read from now on.",
      `<button class="btn" data-act="close">Cancel</button><button class="btn ghost" data-act="srvgo" data-s="chat" data-a="start">Catch up on the inbox</button><button class="btn tone t-orange" data-act="srvnew" autofocus>${I("play")}New articles only</button>`];
  return null;
}
export function serverAction(id, action, sure = false) {
  const s = st.servers?.services.find(x => x.id === id);
  if (!s) return;
  const ask = !sure && confirmText(s, action);
  if (ask) {
    openModal(`<div class="m-head"><h3>${ask[0]}</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><p style="margin:0">${ask[1]}</p></div>
      <div class="m-foot">${ask[2] || `<button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-${action === "stop" ? "rose" : TONE[id]}" data-act="srvgo" data-s="${id}" data-a="${action}">${I(LABEL[action][0])}${LABEL[action][1]}</button>`}</div>`);
    return;
  }
  if (modal.open) modal.close();
  run(s, action);
}
async function run(s, action) {
  st.srvBusy = { ...st.srvBusy, [s.id]: { word: { start: "Starting…", stop: "Stopping…", restart: "Restarting…" }[action], action, pid: s.process?.pid ?? s.unit?.pid, at: Date.now() } };
  paintServers();
  try {
    await api.post(`/api/servers/${s.id}/${action}`);
    if (st.srvBusy[s.id]) st.srvBusy[s.id].posted = true;  // systemd has done it; settleBusy waits for the server itself
  } catch (e) {
    delete st.srvBusy[s.id];
    toast("rose", "alert", e.message.replace(/^POST \S+: \d+ /, ""));
  }
  loadServers();
}
// An action is over when the server shows it, not when systemctl returns: a model server answers only once its model
// has loaded, and the app once a new process is up. Until then the tile says so and the board checks every 1.5 s.
const WAIT_S = { app: 90, chat: 180, embed: 90 };
function settleBusy() {
  for (const [id, b] of Object.entries(st.srvBusy || {})) {
    const s = st.servers?.services.find(x => x.id === id), name = s?.name || NAMES[id];
    let done = false;
    if (id === "app" && b.action === "stop") st.appStopped = done = !!(b.posted && st.serversErr);
    else if (id === "app") done = !st.serversErr && s && s.process?.pid !== b.pid;
    else if (b.posted && s) done = b.action === "stop" ? !s.health?.ok && s.health?.state === "down" : !!s.health?.ok;
    if (done) {
      delete st.srvBusy[id];
      notify({ kind: "server", tone: TONE[id], icon: LABEL[b.action][0], title: id === "app" ? `App ${b.action === "stop" ? "stopped" : "restarted"}` : `${name}: ${b.action === "stop" ? "stopped" : b.action === "start" ? "running" : "running again"}` });
    } else if (Date.now() - b.at > WAIT_S[id] * 1000) {
      delete st.srvBusy[id];
      toast("rose", "alert", `${id === "app" ? "The app" : name} hasn't ${b.action === "stop" ? "stopped" : "answered"} after ${WAIT_S[id]} s. Check \`journalctl --user -u ${s?.unit?.name || "…"}\` on the server.`);
    }
  }
}

// "New articles only" in the start dialog: the limit first, so the server never answers a run without it
export async function startNewOnly() {
  if (modal.open) modal.close();
  if (await setTrial("now")) run(st.servers.services.find(x => x.id === "chat"), "start");
}

/* ── which articles runs read: the trial limit (PUT /api/trial, gz/pipeline/trial.py) ── */
export async function setTrial(since) {
  try {
    const r = await api.put("/api/trial", { since });
    if (st.servers) Object.assign(st.servers, { extractSince: r.extractSince }, r.extractSince ? {} : { extractUntil: null });
    toast("sky", "clock", r.extractSince ? `Runs read only articles first seen since ${fmt(isoMin(r.extractSince))}` : "Runs read every story with enough outlets");
    if (showing()) renderView(true);
    return true;
  } catch (e) { toast("rose", "alert", e.message.replace(/^PUT \S+: \d+ /, "")); return false; }
}

/* ── CPU or GPU, and the log ── */
export function serverProfile(id, profile, sure = false) {
  const s = st.servers?.services.find(x => x.id === id);
  if (!s || s.profile === profile) return;
  const running = ["ok", "warn", "run"].includes(stateOf(s)[0]);
  if (running && !sure) {
    openModal(`<div class="m-head"><h3>Run ${NAMES[id]} on the ${profile.toUpperCase()}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><p style="margin:0">It restarts on the ${profile.toUpperCase()}${id === "chat" ? ", so runs skip fact extraction for the minute it takes to load" : ", and new articles wait to be grouped while it loads"}.</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-${TONE[id]}" data-act="srvprofgo" data-s="${id}" data-p="${profile}">${I("refresh")}Restart on the ${profile.toUpperCase()}</button></div>`);
    return;
  }
  if (modal.open) modal.close();
  setProfile(s, profile);
}
async function setProfile(s, profile) {
  try {
    const r = await api.put(`/api/servers/${s.id}/profile`, { profile });
    s.profile = profile;
    if (r.result === "restarting") st.srvBusy = { ...st.srvBusy, [s.id]: { word: "Restarting…", action: "restart", pid: s.unit?.pid, at: Date.now(), posted: true } };
    else toast(TONE[s.id], "cpu", `${s.name} starts on the ${profile.toUpperCase()} next time`);
  } catch (e) { toast("rose", "alert", e.message.replace(/^PUT \S+: \d+ /, "")); }
  loadServers();
}
export function serverReasoning(on, sure = false) {
  const s = st.servers?.services.find(x => x.id === "chat");
  if (!s?.reasoning || s.reasoning.on === on) return;
  const running = ["ok", "warn", "run"].includes(stateOf(s)[0]);
  if ((running || on) && !sure) {
    openModal(`<div class="m-head"><h3>Turn reasoning ${on ? "on" : "off"}?</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><p style="margin:0">${on ? "Slower, and the thinking uses the reply's token limit, so a long answer can be cut short. Group checks and summaries stay without it. " : ""}${running ? "The chat model restarts, so runs skip fact extraction for the minute it takes to load." : "It takes effect the next time the chat model starts."}</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-${TONE.chat}" data-act="srvthinkgo" data-on="${on}">${I("refresh")}${running ? "Restart with" : "Save,"} reasoning ${on ? "on" : "off"}</button></div>`);
    return;
  }
  if (modal.open) modal.close();
  setReasoning(s, on);
}
async function setReasoning(s, on) {
  try {
    const r = await api.put("/api/servers/chat/reasoning", { on });
    s.reasoning = { on };
    if (r.result === "restarting") st.srvBusy = { ...st.srvBusy, chat: { word: "Restarting…", action: "restart", pid: s.unit?.pid, at: Date.now(), posted: true } };
    else toast(TONE.chat, "cpu", `Reasoning will be ${on ? "on" : "off"} when the chat model next starts`);
  } catch (e) { toast("rose", "alert", e.message.replace(/^PUT \S+: \d+ /, "")); }
  loadServers();
}
export async function toggleLog(id) {
  const open = { ...st.srvLogOpen };
  if (open[id]) delete open[id]; else open[id] = true;
  st.srvLogOpen = open;
  paintServers();
  if (open[id]) { await readLog(id); paintServers(); }
}
