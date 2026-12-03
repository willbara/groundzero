// Settings → Model: the app's three servers as one board (GET /api/servers, gz/servers.py), with Start, Stop and
// Restart. The app in the middle of the page's world, linked to the two model servers it calls; a link is solid while
// that server answers and broken while it doesn't. Refreshed every few seconds while the tab is open.
import { api } from "../api.js";
import { modal, openModal } from "../modals.js";
import { renderView } from "./chrome.js";
import { D, S, isoMin, st } from "../state.js";
import { notify, toast } from "../ui.js";
import { $, I, esc, fmt } from "../util.js";

const TONE = { app: "accent", chat: "orange", embed: "indigo" };
const ICON = { app: "server", chat: "zap", embed: "grid" };
const showing = () => st.view === "settings" && st.setTab === "model";
let timer = null, loading = false;

export async function loadServers() {
  if (loading) return;
  loading = true;
  const first = !st.servers;
  try { st.servers = await api.get("/api/servers"); st.serversErr = null; } catch (e) { st.serversErr = e.message.replace(/^GET \S+: /, ""); }
  loading = false;
  settleBusy();
  if (first && st.servers && showing()) renderView(true);  // the tab's other cards read it too
  else paintServers();
  clearTimeout(timer);
  if (showing()) timer = setTimeout(loadServers, Object.keys(st.srvBusy || {}).length ? 1500 : 6000);
  else st.srvTimerOn = false;  // the tab loads again when it's opened
}
// redrawn in place; the button that had the keyboard gets it back
export function paintServers() {
  const el = $("#srvBoard");
  if (!el || !showing()) return;
  const a = document.activeElement?.closest?.("#srvBoard [data-act]"), key = a && `[data-act="${a.dataset.act}"][data-s="${a.dataset.s ?? ""}"]`;
  el.outerHTML = boardHTML();
  if (key) $(`#srvBoard ${key}`)?.focus({ preventScroll: true });
}

const bytes = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.round(n / 1e6)} MB`;
const upFor = s => s >= 86400 ? `${Math.floor(s / 86400)}d ${Math.floor(s % 86400 / 3600)}h` : s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m` : s >= 60 ? `${Math.floor(s / 60)}m` : `${Math.round(s)}s`;
const port = url => { try { return new URL(url).port || "80"; } catch { return ""; } };

// [dot, word]: what the page can say for sure, from the server's own answer first and systemd second
function stateOf(s) {
  const h = s.health || {}, u = s.unit, busy = st.srvBusy?.[s.id];
  if (busy) return ["run", h.state === "loading" ? "Loading model…" : busy.word];
  if (h.ok) return ["ok", "Running"];
  if (h.state === "loading") return ["warn", "Loading model"];
  if (u?.active === "activating") return ["warn", "Starting"];
  if (u?.active === "failed") return ["err", "Failed"];
  if (u && (!u.loaded || u.active === "inactive")) return ["off", "Stopped"];
  return ["err", "Not answering"];
}
// the app's own work: when it next fetches and extracts, and how the last run went
function schedule() {
  const r = D.lastRun, ok = r && r.status === "ok";
  return [
    ["Next fetch", D.nextRun ? fmt(isoMin(D.nextRun)) : "Manual runs"],
    ["Next extraction", S.provider === "off" ? "Model off" : D.nextExtract ? fmt(isoMin(D.nextExtract)) : D.nextRun ? "With the next fetch" : "Manual runs"],
    r ? ["Last run", `#${r.id} · ${fmt(isoMin(r.finished_at || r.started_at))} · <span class="${ok ? "ok" : r.status === "warn" ? "warn" : "err"}">${esc(r.status)}</span>`] : null,
  ];
}
// what it means for the app, said once under the server it concerns
function effect(s, dot) {
  if (dot === "ok" || dot === "run") return "";
  const off = S.provider === "off";
  if (s.id === "chat") return off ? "Not needed while the model is Off." : "Runs skip fact extraction until it answers.";
  if (s.id === "embed") return "New articles can't be grouped into stories until it answers.";
  return "";
}
const LABEL = { start: ["play", "Start"], restart: ["refresh", "Restart"], stop: ["stop", "Stop"] };
function tile(s) {
  const [dot, word] = stateOf(s), u = s.unit, h = s.health || {}, mem = u?.memory ?? s.process?.memory, on = dot !== "off";
  // one line of what matters: where it is, how it answers, how long it has run; the unit is in the pill's tooltip
  const meta = [
    `<code>${esc(s.url.replace(/^https?:\/\//, ""))}</code>`,
    s.id !== "app" && h.ok && h.latency_ms != null ? `${Math.round(h.latency_ms)} ms` : "",
    h.ok && h.n_ctx ? `${h.n_ctx.toLocaleString("en-US")} tokens${h.slots > 1 ? ` × ${h.slots}` : ""}` : "",
    on && u?.since_s != null ? `up ${upFor(u.since_s)}` : "",
    on && mem ? bytes(mem) : "",
    u?.restarts ? `<span class="warn">${u.restarts} restart${u.restarts > 1 ? "s" : ""}</span>` : "",
  ].filter(Boolean);
  const why = effect(s, dot), err = !h.ok && h.error && dot !== "off" && dot !== "run" ? h.error : "";
  const busy = !!st.srvBusy?.[s.id];
  const acts = s.actions.map(a => `<button type="button" class="btn sm${a === "start" ? " tone" : " ghost"}" data-act="srv" data-s="${s.id}" data-a="${a}"${busy ? " disabled" : ""}>${I(LABEL[a][0])}${LABEL[a][1]}</button>`).join("");
  return `<article class="srv srv-${s.id} t-${TONE[s.id]} is-${dot}" aria-label="${esc(s.name)}: ${word}">
    <header><span class="srv-ico">${I(ICON[s.id])}</span><div class="srv-name"><b>${esc(s.name)}</b><small>${esc(s.role)}</small></div>
      <span class="srv-state ${dot}"${u ? ` title="systemd unit ${esc(u.name)}"` : ""}><span class="dot ${dot}"></span>${word}</span></header>
    <p class="srv-meta-line">${meta.join('<span class="sep">·</span>')}</p>
    ${s.id === "app" ? `<dl class="srv-sched">${schedule().filter(Boolean).map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>` : ""}
    ${why || err || acts ? `<footer>${why || err ? `<p class="srv-why">${esc(why)}${err ? ` <span class="err">${esc(err)}</span>` : ""}</p>` : ""}${acts ? `<div class="srv-acts">${acts}</div>` : ""}</footer>` : ""}
  </article>`;
}
// the line from the app to a model server: solid while that server answers, broken while it doesn't. The two lines
// meet in one stub from the app; a line is labelled only when something is wrong
function link(s) {
  const [dot] = stateOf(s), h = s.health || {};
  const say = dot === "ok" ? "" : `:${port(s.url)} · ${dot === "run" ? "…" : dot === "warn" || h.state === "loading" ? "loading" : dot === "off" ? "stopped" : "no answer"}`;
  return `<div class="srv-link link-${s.id} is-${dot}" aria-hidden="true"${dot === "ok" ? ` title=":${port(s.url)} · ${Math.round(h.latency_ms ?? 0)} ms"` : ""}><i></i>${s.id === "chat" ? "<em></em>" : ""}${say ? `<span>${say}</span>` : ""}</div>`;
}
export function boardHTML() {
  const d = st.servers;
  if (!d) return `<div id="srvBoard" class="srv-board-wrap"><p class="note" style="margin:0">${st.serversErr ? `Couldn't read the servers: ${esc(st.serversErr)}` : "Checking the servers…"}</p></div>`;
  const by = Object.fromEntries(d.services.map(s => [s.id, s])), down = d.services.filter(s => !["ok", "run"].includes(stateOf(s)[0]));
  const head = !down.length ? `<span class="srv-sum ok">${I("check")}All servers running</span>`
    : `<span class="srv-sum warn">${I("alert")}${down.map(s => esc(s.id === "app" ? "App" : s.id === "chat" ? "Chat model" : "Embedding model")).join(" and ")} ${down.length > 1 ? "need" : "needs"} attention</span>`;
  return `<div id="srvBoard" class="srv-board-wrap">
    <div class="srv-top">${head}${!d.managed || d.runActive ? `<span class="srv-meta">${[!d.managed ? "Not run by systemd here: shown, not controlled" : "", d.runActive ? "A run is in progress: stop and restart wait for it" : ""].filter(Boolean).join(" · ")}</span>` : ""}
      <button type="button" class="btn sm ghost" data-act="srvcheck">${I("refresh")}Check now</button></div>
    <div class="srv-board">${tile(by.app)}${link(by.chat)}${link(by.embed)}${tile(by.chat)}${tile(by.embed)}</div>
  </div>`;
}

/* ── actions ── */
const NAMES = { app: "the app", chat: "the chat model", embed: "the embedding model" };
function confirmText(s, action) {
  const d = st.servers;
  if (s.id === "app") return ["Restart the app?", "The page loses its connection for a few seconds and comes back by itself. Runs on a schedule carry on afterwards."];
  if (action === "stop") return [`Stop ${NAMES[s.id]}?`, s.id === "chat" ? "Runs skip fact extraction until it's started again." : "New articles aren't grouped into stories until it's started again."];
  if (s.id === "chat" && action === "start" && S.provider !== "off" && !d.extractSince)
    return ["Start the chat model?", "The model is On and no trial limit is set, so the next run extracts facts from stories already in the inbox, not only new ones. Set the model Off first to start the server without that."];
  return null;
}
export function serverAction(id, action, sure = false) {
  const s = st.servers?.services.find(x => x.id === id);
  if (!s) return;
  const ask = !sure && confirmText(s, action);
  if (ask) {
    openModal(`<div class="m-head"><h3>${ask[0]}</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><p style="margin:0">${ask[1]}</p></div>
      <div class="m-foot"><button class="btn" data-act="close" autofocus>Cancel</button><button class="btn tone t-${action === "stop" ? "rose" : TONE[id]}" data-act="srvgo" data-s="${id}" data-a="${action}">${I(LABEL[action][0])}${LABEL[action][1]}</button></div>`);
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
    if (id === "app") done = !st.serversErr && s && s.process?.pid !== b.pid;
    else if (b.posted && s) done = b.action === "stop" ? !s.health?.ok && s.health?.state === "down" : !!s.health?.ok;
    if (done) {
      delete st.srvBusy[id];
      notify({ kind: "server", tone: TONE[id], icon: LABEL[b.action][0], title: id === "app" ? "App restarted" : `${name}: ${b.action === "stop" ? "stopped" : b.action === "start" ? "running" : "running again"}` });
    } else if (Date.now() - b.at > WAIT_S[id] * 1000) {
      delete st.srvBusy[id];
      toast("rose", "alert", `${id === "app" ? "The app" : name} hasn't ${b.action === "stop" ? "stopped" : "answered"} after ${WAIT_S[id]} s. Check \`journalctl --user -u ${s?.unit?.name || "…"}\` on the server.`);
    }
  }
}
