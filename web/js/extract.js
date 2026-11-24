// Split mechanically from demo/app.js. Behaviour unchanged.
import { rerenderReader } from "./actions.js";
import { api } from "./api.js";
import { renderStrip } from "./render/chrome.js";
import { listHTML } from "./render/digest.js";
import { D, S, SM, applyDerived, articles, factStats, minIso, nowMin, st, stories } from "./state.js";
import { toast } from "./ui.js";
import { $, esc, plural, sleep } from "./util.js";

/* ── on-demand extraction ── */
export async function extract(id) {
  const s = SM[id];
  if (!s || st.extracting) return;
  const k = Math.min(s.feeds.size, 6);
  const steps = [`Reading ${k} articles · about ${k * S.trunc} tokens`, `Prompt processing on ${S.provider === "api" ? S.apiProvider : esc(D.workers?.[0]?.name || "the model server")}`, "Generating facts, each with a source quote", "Checking every quote against the article text", "Fact-level embed: shared, unique, differing figures"];
  st.extracting = { id, p: 0, msg: steps[0] };
  if (st.view === "digest" && st.sel === id) rerenderReader();
  const req = api.post(`/api/stories/${encodeURIComponent(id)}/extract?asof=${encodeURIComponent(minIso(nowMin()))}`);
  for (let i = 1; i <= 25; i++) {
    await sleep(110);
    st.extracting.p = i / 25; st.extracting.msg = steps[Math.min(steps.length - 1, Math.floor(i / 5))];
    const bar = $("#exBar"), msg = $("#exMsg");
    if (bar) bar.style.width = Math.round(st.extracting.p * 100) + "%";
    if (msg) msg.textContent = st.extracting.msg;
  }
  try { applyDerived(await req); }
  catch (e) { st.extracting = null; if (st.view === "digest" && st.sel === id) rerenderReader(); toast("rose", "alert", `Extraction failed · ${e.message}`); return; }
  s.extracted = true; st.extracting = null; st.reveal = id;
  if (st.view === "digest" && st.sel === id) rerenderReader();
  renderStrip();
  const list = $("#dList"); if (list) { const y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y; }
  st.reveal = null;
  const f = factStats(s);
  toast("green", "shield", `${plural(f.n, "fact")} extracted · ${f.bad ? `${f.bad} dropped by the gate` : "every quote verified"}`);
}
