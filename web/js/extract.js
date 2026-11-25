// Split mechanically from demo/app.js. Behaviour unchanged.
import { rerenderReader } from "./actions.js";
import { api } from "./api.js";
import { renderStrip } from "./render/chrome.js";
import { listHTML } from "./render/digest.js";
import { SM, applyDerived, factStats, minIso, nowMin, st } from "./state.js";
import { toast } from "./ui.js";
import { $, plural } from "./util.js";

/* ── on-demand extraction ── */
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
  const list = $("#dList"); if (list) { const y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y; }
  st.reveal = null;
  const f = factStats(s);
  toast("green", "shield", `${plural(f.n, "fact")} extracted · ${f.bad ? `${f.bad} dropped by the gate` : "every quote verified"}`);
}
