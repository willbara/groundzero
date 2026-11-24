// Split mechanically from demo/app.js. Behaviour unchanged.
import { rerenderReader } from "./actions.js";
import { renderRail, renderSide, renderStrip, renderTop, renderView } from "./render/chrome.js";
import { short } from "./render/common.js";
import { listHTML } from "./render/digest.js";
import { field } from "./render/settings.js";
import { FD, SM, advanceClock, articles, copyOf, held, isoMin, nowMin, place, setTitle, st, syncDerived, toneOf } from "./state.js";
import { toast } from "./ui.js";
import { $, srand } from "./util.js";

/* ── the wire: real items published after the demo start time arrive one by one ── */
export async function applyEdit(e) {
  const a = articles.find(x => x.id === e.id); if (!a) return;
  const at = isoMin(e.seenIso);
  if (at > nowMin()) advanceClock(at - nowMin());
  const ed = { field: e.field, was: e.field === "title" ? a.h : a.text, now: e.now, at };
  (a.edits = a.edits || []).push(ed);
  if (e.field === "title") a.h = e.now; else a.text = e.now;
  const s = SM[a.story];
  await syncDerived().catch(err => console.warn(err));
  st.wire.unshift({ a, edit: ed, fresh: true }); st.freshArt = a.id;
  renderStrip(); renderSide(); renderTop();
  if (st.view === "digest") { const list = $("#dList"); if (list) { const y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y; } if (st.sel === s.id) rerenderReader(); }
  if (st.view === "overview") renderView(true);
  st.wire.forEach(w => { w.fresh = false; });
  toast("pink", "edit", `${short(FD[a.f].name)} changed a ${e.field === "title" ? "headline" : "summary"} after publishing`);
}
export async function nextWire() {
  const a = held.shift();
  if (!a) { if (st.view === "digest" && st.tab === "wire") $("#dList").innerHTML = listHTML(); return; }
  if (a.edit) { await applyEdit(a.edit); setTimeout(nextWire, 5000 + Math.random() * 3000); return; }
  if (FD[a.f].paused) { setTimeout(nextWire, 500); return; }
  if (a.time > nowMin()) advanceClock(a.time - nowMin());   // the demo clock catches up with the item
  const s = place(a);
  a.arrived = true; st.freshArt = a.id;
  if (s.feeds.size > 1) s.live++;
  setTitle(s);
  await syncDerived().catch(err => console.warn(err));
  st.wire.unshift({ a, sim: s.feeds.size > 1 ? 0.8 + srand(a.id) * 0.12 : 0, fresh: true });
  const before = { ...(s._srcPrev || {}) }, cpf = copyOf(s)[a.f];
  const newlyCopied = Object.keys(copyOf(s)).filter(f => f !== a.f && !before[f] && copyOf(s)[f] === a.f);
  s._srcPrev = { ...copyOf(s) };
  renderStrip(); renderRail(); renderSide(); renderTop();
  if (st.view === "digest") {
    const list = $("#dList"); if (list) { const y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y; }
    $(`.s-card[data-sid="${s.id}"]`)?.classList.add("pulse");
    if (st.sel === s.id && !st.extracting) rerenderReader();
  }
  if (st.view === "overview") renderView(true);
  st.wire.forEach(w => { w.fresh = false; });
  if (newlyCopied.length) toast("teal", "copy", `${short(FD[newlyCopied[0]].name)} ran ${short(FD[a.f].name)}'s copy · now counted once`);
  else if (s.feeds.size > 1) toast(toneOf(s.folder), cpf ? "copy" : "radio", cpf ? `${short(FD[a.f].name)} ran ${short(FD[cpf].name)}'s copy · counted once` : `${short(FD[a.f].name)} joined “${s.title.slice(0, 52)}${s.title.length > 52 ? "…" : ""}”`);
  setTimeout(nextWire, 5000 + Math.random() * 3000);
}
