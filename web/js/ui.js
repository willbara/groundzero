import { $, I, cssZoom, esc, span } from "./util.js";

/* ── redraws wait for a press to end: replacing a button between mouse down and up loses the click ── */
let pressed = false;
const waiting = [];
export const pressDone = () => pressed ? new Promise(go => waiting.push(go)) : Promise.resolve();
function bindPress() {
  const { port1, port2 } = new MessageChannel();
  port1.onmessage = () => { if (!pressed) waiting.splice(0).forEach(go => go()); };
  document.addEventListener("pointerdown", () => { pressed = true; }, true);
  // let go of in a task of its own, so after the click
  for (const ev of ["pointerup", "pointercancel", "dragend"]) document.addEventListener(ev, () => { pressed = false; port2.postMessage(0); }, true);
}

/* ── tooltip and toast ── */
export const tip = $("#tip"); let tipEl = null;
export function hideTip() { tip.hidden = true; tipEl = null; }
export let toastT = 0;
/* Two kinds of message. A toast answers something you just did ("Saved for later") and is gone in a few seconds. A
   notification is something that happened: an alert, a followed story moving on, a fetch or run finishing, an outlet
   joining a story, a server event, an error. It is shown as a toast too, and kept in the bell (chrome.js draws it),
   in this browser, until cleared. */
const KEY = "gz-notes", NOTES_MAX = 100;
const load = () => { try { const l = JSON.parse(localStorage.getItem(KEY)); return Array.isArray(l) ? l.filter(n => n && n.title && n.at) : []; } catch { return []; } };
// newest first: { id, kind, tone, icon, title, body, story, at, read, group, parts }
export const notes = load();
export const noteState = { open: false, onChange: () => {} };
export const unread = () => notes.filter(n => !n.read).length;
export function saveNotes() { try { localStorage.setItem(KEY, JSON.stringify(notes.slice(0, NOTES_MAX))); } catch { /* private mode */ } }
function showToast(tone, icon, msg) {
  const t = $("#toast");
  t.className = `toast t-${tone}`; t.innerHTML = I(icon) + `<span>${esc(msg)}</span>`;
  t.hidden = false; t.style.animation = "none"; void t.offsetWidth; t.style.animation = "";
  clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, 3600);
}
// An error is always kept: it may need doing something about after the toast has gone.
export function toast(tone, icon, msg) {
  showToast(tone, icon, msg);
  if (tone === "rose") notify({ kind: "error", tone, icon, title: msg, quiet: true });
}
// title may be a function of `parts`: a note with the same `group` that is still unread and under 30 minutes old is
// updated in place (its parts joined), so one story gaining three outlets is one entry, not three.
export function notify({ kind, tone, icon, title, body = "", story = null, group = null, parts = [], quiet = false }) {
  const now = new Date(), prev = group && notes.find(n => n.group === group);
  const merge = prev && !prev.read && now - new Date(prev.at) < 30 * 60000;
  const all = merge ? [...new Set([...(prev.parts || []), ...parts])] : parts;
  const n = { id: `${now.getTime().toString(36)}${Math.random().toString(36).slice(2, 6)}`, kind, tone, icon,
    title: typeof title === "function" ? title(all) : title, body, story, at: now.toISOString(), read: noteState.open, group, parts: all };
  if (merge) notes.splice(notes.indexOf(prev), 1);
  notes.unshift(n);
  if (notes.length > NOTES_MAX) notes.length = NOTES_MAX;
  saveNotes();
  noteState.onChange(n);
  if (!quiet) showToast(tone, icon, body ? `${n.title} · ${body}` : n.title);
}

export function bindUI() {
  bindPress();
  document.addEventListener("pointermove", e => {
    if (e.pointerType === "touch") return;
    const el = e.target.closest?.("[data-tip]");
    if (!el) { if (tipEl) hideTip(); return; }
    if (el !== tipEl) { tipEl = el; tip.innerHTML = el.getAttribute("data-tip"); tip.hidden = false; }
    const r = tip.getBoundingClientRect(), z = cssZoom(tip);
    let x = e.clientX + 14 * z, y = e.clientY + 16 * z;
    if (x + r.width > innerWidth - 8 * z) x = e.clientX - r.width - 12 * z;
    if (y + r.height > innerHeight - 8 * z) y = e.clientY - r.height - 12 * z;
    tip.style.left = Math.max(8, x / z) + "px"; tip.style.top = Math.max(8, y / z) + "px";
  });
  document.addEventListener("pointerleave", hideTip);
  addEventListener("scroll", hideTip, true);
}
