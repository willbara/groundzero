// Split mechanically from demo/app.js. Behaviour unchanged.
import { $, I, esc, span } from "./util.js";

/* ── tooltip and toast ── */
export const tip = $("#tip"); let tipEl = null;
export function hideTip() { tip.hidden = true; tipEl = null; }
export let toastT = 0;
// Every toast so far, newest first, for the bell beside Search (chrome.js draws it; onChange is its hook).
export const notes = [];
export const noteState = { unread: 0, open: false, onChange: () => {} };
const NOTES_MAX = 50;
export function toast(tone, icon, msg) {
  notes.unshift({ tone, icon, msg, at: new Date().toISOString() });
  if (notes.length > NOTES_MAX) notes.pop();
  if (!noteState.open) noteState.unread++;
  noteState.onChange();
  const t = $("#toast");
  t.className = `toast t-${tone}`; t.innerHTML = I(icon) + `<span>${esc(msg)}</span>`;
  t.hidden = false; t.style.animation = "none"; void t.offsetWidth; t.style.animation = "";
  clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, 3600);
}

export function bindUI() {
  document.addEventListener("pointermove", e => {
    if (e.pointerType === "touch") return;
    const el = e.target.closest?.("[data-tip]");
    if (!el) { if (tipEl) hideTip(); return; }
    if (el !== tipEl) { tipEl = el; tip.innerHTML = el.getAttribute("data-tip"); tip.hidden = false; }
    const r = tip.getBoundingClientRect();
    let x = e.clientX + 14, y = e.clientY + 16;
    if (x + r.width > innerWidth - 8) x = e.clientX - r.width - 12;
    if (y + r.height > innerHeight - 8) y = e.clientY - r.height - 12;
    tip.style.left = Math.max(8, x) + "px"; tip.style.top = Math.max(8, y) + "px";
  });
  document.addEventListener("pointerleave", hideTip);
  addEventListener("scroll", hideTip, true);
}
