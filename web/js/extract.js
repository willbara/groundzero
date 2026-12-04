// Split mechanically from demo/app.js. Behaviour unchanged.
import { rerenderReader } from "./actions.js";
import { api } from "./api.js";
import { modal, openModal } from "./modals.js";
import { renderStrip } from "./render/chrome.js";
import { drawList } from "./render/digest.js";
import { S, SM, applyDerived, factStats, llmOn, minIso, nowMin, st } from "./state.js";
import { toast } from "./ui.js";
import { $, I, esc, plural } from "./util.js";

/* ── on-demand extraction ── */
// extract.progress from the server (live.js): move the open story's bar without redrawing the reader
export function extractProgress(d) {
  if (st.extracting?.id !== d.id) return;
  st.extracting.prog = d.progress; st.extracting.step = d.step;
  const box = $(".x-prog");
  if (!box) return;
  box.querySelector(".progress i").style.width = `${Math.round(d.progress * 100)}%`;
  box.querySelector(".x-step").textContent = d.step;
}
export async function extract(id) {
  const s = SM[id];
  if (!s || st.extracting) return;
  st.extracting = { id };
  if (st.view === "digest" && st.sel === id) rerenderReader();
  try { applyDerived(await api.post(`/api/stories/${encodeURIComponent(id)}/extract?asof=${encodeURIComponent(minIso(nowMin()))}`)); }
  catch (e) { st.extracting = null; if (st.view === "digest" && st.sel === id) rerenderReader(); toast("rose", "alert", `Extraction failed · ${e.message}`); return; }
  s.extracted = true; st.extracting = null; st.reveal = id;
  if (st.view === "digest" && st.sel === id) rerenderReader();
  renderStrip();
  if ($("#dList")) drawList();
  st.reveal = null;
  const f = factStats(s);
  const check = S.developerTools && f.bad ? `${f.bad} dropped by the support check` : "source lines checked";
  toast("green", "shield", `${plural(f.n, "fact")} extracted · ${check}`);
}

/* ── "has it moved?": download the story's articles again and read it afresh if anything changed ── */
const refreshURL = (id, asof) => `/api/stories/${encodeURIComponent(id)}/refresh?asof=${encodeURIComponent(asof)}`;

export async function confirmRefreshAll(id) {
  if (!SM[id] || st.extracting) return;
  const asof = minIso(nowMin());
  openModal(`<div class="m-head"><h3>Refresh all articles</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
    <div class="m-body"><p id="refresh-all-count" role="status">Counting available pages…</p></div>
    <div class="m-foot"><button type="button" class="btn" data-act="close" autofocus>Cancel</button><button type="button" class="btn primary" data-act="refresh-all-go" data-id="${esc(id)}" data-asof="${asof}" disabled>${I("refresh")}Refresh all articles</button></div>`);
  const count = $("#refresh-all-count"), go = modal.querySelector('[data-act="refresh-all-go"]');
  try {
    const { pages } = await api.get(refreshURL(id, asof));
    if (!modal.open || !count.isConnected) return;
    count.textContent = pages ? `Download ${plural(pages, "article page")} in the current window again. Large stories can take longer.`
      : "There are no article pages to download in this story’s current window.";
    go.dataset.pages = pages;
    go.disabled = !pages;
  } catch {
    if (modal.open && count.isConnected) count.textContent = "Couldn’t count the article pages. Close this dialog and try again.";
  }
}

export async function refreshStory(id, asof = minIso(nowMin()), pages = null) {
  const s = SM[id];
  if (!s || st.extracting) return;
  st.extracting = { id, refresh: true };
  if (st.view === "digest" && st.sel === id) rerenderReader();
  let out;
  const url = refreshURL(id, asof) + (pages === null ? "" : `&all_articles=true&expected_pages=${pages}`);
  try { out = await api.post(url); applyDerived(out); }
  catch (e) {
    st.extracting = null;
    if (st.view === "digest" && st.sel === id) rerenderReader();
    const message = S.developerTools ? e.message : e.message.replace(/^POST \S+: \d+ /, "");
    toast("rose", "alert", `Update check failed · ${message}`);
    return;
  }
  st.extracting = null; st.reveal = out.refresh?.read ? id : null;
  if (st.view === "digest" && st.sel === id) rerenderReader();
  renderStrip();
  if ($("#dList")) drawList();
  st.reveal = null;
  const r = out.refresh || {}, bits = [];
  if (r.joined) bits.push(plural(r.joined, "new article"));
  if (r.changed) bits.push(`${plural(r.changed, "article")} changed`);
  const failed = r.failed ? ` · ${plural(r.failed, "page")} didn't load` : "";
  if (r.read) toast("green", "refresh", `Story updated · ${bits.join(", ") || "articles re-read"} · facts and summary read again${r.moved ? " from its newest development" : ""}${failed}`);
  else if (bits.length && !llmOn()) toast("amber", "refresh", `${bits.join(", ")} · the model is off, so the facts weren't read again${failed}`);
  else if (bits.length) toast("slate", "check", `${bits.join(", ")} · facts unchanged: the articles they come from are the same${failed}`);
  else toast("slate", "check", `No changes · ${plural(r.tried || 0, "article")} downloaded again${failed}`);
}
