// Split mechanically from demo/app.js. Behaviour unchanged.
import { rerenderReader } from "./actions.js";
import { renderStrip } from "./render/chrome.js";
import { listHTML } from "./render/digest.js";
import { S, SM, articles, factStats, sourcesOf, st, supportCheck, words } from "./state.js";
import { toast } from "./ui.js";
import { $, plural, sleep } from "./util.js";

/* ── on-demand extraction ── */
export function extractive(s) {
  const cp = sourcesOf(s).copyOf, feeds = [...new Set(s.arts.map(a => a.f))].filter(f => !cp[f]);
  const sents = feeds.flatMap(f => s.arts.filter(a => a.f === f).flatMap(a => a.text.split(/(?<=[.!?])\s+|\n+/))
    .map(t => t.trim()).filter(t => t.length >= 40 && t.length <= 260 && !/\?$|^(continue reading|read more)/i.test(t)).map(t => ({ f, t, w: words(t) })));
  const ov = (x, y) => { let n = 0; x.forEach(w => { if (y.has(w)) n++; }); return n / Math.max(1, Math.min(x.size, y.size)); };
  const used = new Set(), shared = [], unique = [];
  sents.forEach((a, i) => {
    if (used.has(i)) return;
    const grp = sents.map((b, j) => ({ b, j })).filter(({ b, j }) => j !== i && !used.has(j) && b.f !== a.f && ov(a.w, b.w) >= 0.5);
    if (grp.length) { used.add(i); grp.forEach(({ j }) => used.add(j)); shared.push({ t: a.t, o: [a.f, ...new Set(grp.map(g => g.b.f))], q: { o: a.f, t: a.t } }); }
  });
  feeds.forEach(f => { const x = sents.findIndex((a, i) => a.f === f && !used.has(i)); if (x >= 0) { used.add(x); unique.push({ t: sents[x].t, o: [f], q: { o: f, t: sents[x].t } }); } });
  return { shared, numbers: [], unique: unique.slice(0, 5), claims: [], dropped: [], demo: true };
}
export async function extract(id) {
  const s = SM[id];
  if (!s || st.extracting) return;
  const k = Math.min(s.feeds.size, 6);
  const steps = [`Reading ${k} articles · about ${k * S.trunc} tokens`, `Prompt processing on ${S.provider === "api" ? S.apiProvider : st.gpu ? "desktop-gpu" : "homelab-cpu"}`, "Generating facts, each with a source quote", "Checking every quote against the article text", "Fact-level embed: shared, unique, differing figures"];
  st.extracting = { id, p: 0, msg: steps[0] };
  if (st.view === "digest" && st.sel === id) rerenderReader();
  for (let i = 1; i <= 25; i++) {
    await sleep(110);
    st.extracting.p = i / 25; st.extracting.msg = steps[Math.min(steps.length - 1, Math.floor(i / 5))];
    const bar = $("#exBar"), msg = $("#exMsg");
    if (bar) bar.style.width = Math.round(st.extracting.p * 100) + "%";
    if (msg) msg.textContent = st.extracting.msg;
  }
  if (!s.facts) { s.facts = extractive(s); supportCheck(s); }
  s.extracted = true; st.extracting = null; st.reveal = id;
  if (st.view === "digest" && st.sel === id) rerenderReader();
  renderStrip();
  const list = $("#dList"); if (list) { const y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y; }
  st.reveal = null;
  const f = factStats(s);
  toast("green", "shield", `${plural(f.n, "fact")} extracted · ${f.bad ? `${f.bad} dropped by the gate` : "every quote verified"}`);
}
