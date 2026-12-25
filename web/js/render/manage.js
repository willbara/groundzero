// Settings → Model & facts: its four tiles, the row that opens Manage models, and that page itself. The page has a
// section for each model (is it running, what it runs on, its files) and one for the app and llama.cpp.
import { attention, loadServers, serverHTML, serversTop, stateOf } from "./servers.js";
import { diskHTML, filesPanel, loadModels } from "./models.js";
import { llamaCard, loadLlama } from "./builds.js";
import { kpi } from "./common.js";
import { D, S, cutoffOf, indep, isoMin, live, rankCmp, secPerArticle, st } from "../state.js";
import { $, I, durStr, esc, fmt, plural } from "../util.js";

const count = n => n.toLocaleString("en-US");
const size = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1e6))} MB`;
const service = id => st.servers?.services.find(s => s.id === id);
const inUse = role => (st.models?.roles[role].files.find(f => f.active)?.name || "").replace(/\.gguf$/i, "");
const chatName = () => S.provider === "api_server" ? st.servers?.api?.model || "" : inUse("chat");

// What the next run would read at the settings as they are: the stories with enough outlets, up to the limit
function plan() {
  const ready = live().filter(s => indep(s) >= cutoffOf(s.folder)).sort(rankCmp), take = ready.slice(0, S.cap);
  const articles = take.reduce((n, s) => n + Math.min(s.feeds.size, 6), 0), per = secPerArticle();
  return { ready: ready.length, stories: take.length, articles, seconds: per ? articles * per : null, tokens: Math.round(articles * (S.trunc + 1500) / 1000) * 1000 };
}
export const readyLine = () => { const n = plan().ready; return `${plural(n, "story", "stories")} ${n === 1 ? "has" : "have"} enough now.`; };

// [state, what is under it]; a state that needs looking at has its dot
function chatNow() {
  const s = service("chat"), a = st.servers?.api;
  if (S.provider === "off") return ["Off", s && stateOf(s)[0] === "ok" ? "its server is still running" : chatName()];
  if (!st.servers) return [st.serversErr ? "Unknown" : "…", ""];
  if (S.provider === "api_server") {
    if (!a?.ready) return ["Not connected", "facts aren't extracted", "err"];
    return !a.health ? ["Checking…", a.model] : a.health.ok ? ["Connected", a.model] : ["Not available", a.model, "err"];
  }
  const [dot, word] = stateOf(s);
  if (dot === "off" && S.chatServer === "runs") return [word, "starts before the next run"];
  return [word, chatName(), dot];
}
function groupingNow() {
  if (!st.servers) return [st.serversErr ? "Unknown" : "…", ""];
  const [dot, word] = stateOf(service("embed"));
  return [word, inUse("embed"), dot];
}
const nextFacts = () => D.nextExtract ? `next at ${fmt(isoMin(D.nextExtract))}` : D.nextRun && S.extractEvery === "Every fetch" ? `next at ${fmt(isoMin(D.nextRun))}` : "when you press Run now";
export function modelTiles() {
  const p = plan(), off = S.provider === "off", api = S.provider === "api_server";
  const tile = (tone, icon, label, [value, sub, dot]) => kpi(tone, icon, label, `${["err", "warn"].includes(dot) ? `<i class="dot ${dot}"></i>` : ""}${esc(value)}`, esc(sub));
  const reads = off ? ["Nothing", "the model is off"] : [plural(p.stories, "story", "stories"), st.servers?.extractSince ? "at most, new articles only" : `up to ${plural(p.articles, "article")}`];
  const cost = off ? ["None", "the model is off"] : api ? [count(p.tokens), nextFacts()] : [p.seconds == null ? "–" : durStr(p.seconds), p.seconds == null ? "not timed yet" : nextFacts()];
  return `<div class="kpis sp-tiles" id="mdTiles">${tile("orange", "zap", "Chat model", chatNow())}${tile("indigo", "grid", "Grouping model", groupingNow())}${tile("sky", "book", "Next run reads", reads)}${tile("violet", api ? "hash" : "clock", api ? "Tokens per run" : "Time per run", cost)}</div>`;
}
// the row's value: the chat model in use, or what is wrong
export function manageLine() {
  const { down } = st.servers ? attention() : { down: [] }, m = st.models;
  if (down.length) return `<span class="sp-bad">${esc(down.join(" and "))} ${down.length > 1 ? "need" : "needs"} attention</span>`;
  if (!m) return st.modelsErr ? "" : "…";
  const n = m.roles.chat.files.length + m.roles.embed.files.length;
  return n ? `${plural(n, "file")}, ${size(m.used)}` : "No model files yet";
}
// Settings' main page, in place: a redraw would take the keyboard off whatever has it
export function paintModel() {
  const tiles = $("#mdTiles");
  if (!tiles) return;
  tiles.outerHTML = modelTiles();
  if ($("#mdManage")) $("#mdManage").innerHTML = manageLine();
  if ($("#mdReady")) $("#mdReady").textContent = readyLine();
}

const part = (id, tone, icon, title, desc, body) => `<section class="sp-sec" id="set-${id}" data-sec="${id}" aria-labelledby="set-${id}-h">
    <header class="sp-head md-head"><span class="srv-ico t-${tone}">${I(icon)}</span><div><h3 id="set-${id}-h">${title}</h3><p>${desc}</p></div></header>${body}</section>`;
export function viewModels() {
  if (!st.servers) loadServers();
  if (!st.models) loadModels();
  if (!st.llama) loadLlama();
  return `<div class="md-page" id="mdPage">${serversTop()}
    ${part("chat", "orange", "zap", "Chat model", "Extracts facts and checks matched groups.", serverHTML("chat") + filesPanel("chat"))}
    ${part("embed", "indigo", "grid", "Grouping model", "Groups articles into stories.", serverHTML("embed") + filesPanel("embed"))}
    ${part("engine", "slate", "server", "App and engine", "Groundzero itself, and the llama.cpp build that runs the models.", serverHTML("app") + `<div class="panel mf-card">${llamaCard()}</div>`)}
    ${diskHTML()}</div>`;
}
