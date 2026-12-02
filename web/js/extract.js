// Split mechanically from demo/app.js. Behaviour unchanged.
import { rerenderReader } from "./actions.js";
import { api } from "./api.js";
import { renderStrip } from "./render/chrome.js";
import { drawList } from "./render/digest.js";
import { SM, applyDerived, factStats, minIso, nowMin, st } from "./state.js";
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
  toast("green", "shield", `${plural(f.n, "fact")} extracted · ${f.bad ? `${f.bad} dropped by the gate` : "every quote verified"}`);
}
