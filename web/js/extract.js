// Split mechanically from demo/app.js. Behaviour unchanged.
import { rerenderReader } from "./actions.js";
import { api } from "./api.js";
import { renderStrip } from "./render/chrome.js";
import { drawList } from "./render/digest.js";
import { S, SM, applyDerived, factStats, minIso, nowMin, st } from "./state.js";
import { toast } from "./ui.js";
import { $, plural } from "./util.js";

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
export async function refreshStory(id) {
  const s = SM[id];
  if (!s || st.extracting) return;
  st.extracting = { id, refresh: true };
  if (st.view === "digest" && st.sel === id) rerenderReader();
  let out;
  try { out = await api.post(`/api/stories/${encodeURIComponent(id)}/refresh?asof=${encodeURIComponent(minIso(nowMin()))}`); applyDerived(out); }
  catch (e) { st.extracting = null; if (st.view === "digest" && st.sel === id) rerenderReader(); toast("rose", "alert", `Update check failed · ${e.message}`); return; }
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
  else if (bits.length) toast("amber", "refresh", `${bits.join(", ")} · the model is off, so the facts weren't read again${failed}`);
  else toast("slate", "check", `No changes · ${plural(r.tried || 0, "article")} downloaded again${failed}`);
}
