import { api } from "./api.js";
import { toast } from "./ui.js";
import { $, esc } from "./util.js";

const view = $("#view");
const BATCH = 100;
let previews = new Map(), pending = new Set();

export function previewHTML(a) {
  const text = a.text ?? previews.get(String(a.id));
  if (text === undefined) return `<div class="sn" data-preview="${a.id}" aria-busy="true"></div>`;
  return text ? `<div class="sn">${esc(text)}</div>` : "";
}

function paintPreviews() {
  for (const el of view.querySelectorAll("[data-preview]")) {
    const text = previews.get(el.dataset.preview);
    if (text === undefined) continue;
    observer.unobserve(el);
    if (!text) { el.remove(); continue; }
    el.textContent = text;
    el.removeAttribute("data-preview");
    el.removeAttribute("aria-busy");
  }
}

async function load(ids, cache, inFlight) {
  try {
    const texts = await api.get(`/api/articles/text?preview=true&ids=${ids.join(",")}`);
    if (cache !== previews) return; // a newer snapshot replaced these articles
    ids.forEach(id => cache.set(id, texts[id] ?? ""));
    paintPreviews();
  } catch (err) {
    // Leave failed cards observed; re-entering the viewport or redrawing the view retries them.
    if (cache === previews) toast("rose", "alert", `Couldn't load article previews: ${err.message}`);
  } finally {
    ids.forEach(id => inFlight.delete(id));
  }
}

const observer = new IntersectionObserver(entries => {
  const ids = new Set();
  for (const { isIntersecting, target } of entries) {
    const id = target.dataset.preview;
    if (isIntersecting && target.isConnected && id && !previews.has(id) && !pending.has(id)) ids.add(id);
  }
  const wanted = [...ids];
  wanted.forEach(id => pending.add(id));
  for (let i = 0; i < wanted.length; i += BATCH) load(wanted.slice(i, i + BATCH), previews, pending);
}, { root: view, rootMargin: "300px" });

export function observePreviews() {
  observer.disconnect();
  view.querySelectorAll("[data-preview]").forEach(el => observer.observe(el));
}

// Drop the previews of articles whose text changed; the rest are reused across redraws.
export function forgetPreviews(ids) {
  if (!ids.length) return;
  previews = new Map(previews); // a new map, so an answer still on its way can't bring the old text back
  ids.forEach(id => previews.delete(String(id)));
  pending = new Set();
}
