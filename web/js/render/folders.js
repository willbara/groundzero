// Settings → Folders: every folder, and for the one picked, its settings and sources.
import { card, field, TONES } from "./settings.js";
import { fav } from "./common.js";
import { renderView } from "./chrome.js";
import { FOLDERS, S, SOURCE_SORTS, feedsIn, save, sideTree, st, toneOf } from "../state.js";
import { tip } from "../ui.js";
import { $, I, esc, plural } from "../util.js";

export const pickedFolder = () => FOLDERS.find(f => f.id === st.folderSel) || sideTree().folders[0]?.fo;

function folderList(cur) {
  const grip = fo => FOLDERS.length > 1 ? `<button type="button" class="grip" data-grip aria-label="Move ${esc(fo.name)}: drag, or press the up and down arrow keys">${I("grip")}</button>` : "";
  const row = fo => `<li class="t-${toneOf(fo.id)}" data-fid="${fo.id}">${grip(fo)}<button type="button" data-act="fsel" data-f="${fo.id}" ${fo === cur ? 'aria-current="true"' : ""}>${I("folder")}<span class="nm">${esc(fo.name)}</span><span class="ct">${plural(feedsIn(fo.id).length, "feed")}</span></button></li>`;
  return card("Folders", `${cur ? `<ul>${sideTree().folders.map(x => row(x.fo)).join("")}</ul>` : `<p class="note">No folders yet.</p>`}<button class="btn" data-act="addfolder">${I("plus")}New folder</button>`, "", "fm-list");
}

/* ── reordering the folders ── */
const idsIn = list => [...list.children].map(li => li.dataset.fid);
function keepOrder(list) {
  st.folderSel = $('.fm-list [aria-current="true"]')?.closest("li").dataset.fid ?? st.folderSel;  // the one on show stays picked
  S.folderOrder = idsIn(list);
  save();
}
// The held row stays in the document and its neighbours move around it. The order is saved when it is let go.
export function dragFolder(e, grip) {
  if (e.button) return;
  e.preventDefault();
  const li = grip.closest("li"), list = li.parentNode, was = idsIn(list).join();
  const stop = new AbortController(), on = (type, fn) => document.addEventListener(type, ev => { if (ev.pointerId === e.pointerId) fn(ev); }, { signal: stop.signal });
  const middle = el => { const r = el.getBoundingClientRect(); return r.top + r.height / 2; };
  li.classList.add("dragging");
  on("pointermove", ev => {
    let n;
    while ((n = li.previousElementSibling) && ev.clientY < middle(n)) li.after(n);
    while ((n = li.nextElementSibling) && ev.clientY > middle(n)) li.before(n);
  });
  on("pointerup", () => { stop.abort(); li.classList.remove("dragging"); if (idsIn(list).join() !== was) keepOrder(list); });
  on("pointercancel", () => { stop.abort(); renderView(true); });  // interrupted: back to the saved order
}
export function nudgeFolder(grip, up) {
  const li = grip.closest("li"), other = up ? li.previousElementSibling : li.nextElementSibling;
  if (!other) return;
  up ? other.before(li) : other.after(li);
  keepOrder(li.parentNode);
  grip.focus();  // moving the row dropped it
}

function settingsCard(fo) {
  const r = S.folderRules[fo.id] || {}, n = feedsIn(fo.id).length;
  const rule = (k, label, opts) => field(label, `<select data-frule="${fo.id}:${k}" aria-label="${label}">${opts.map(([v, l]) => `<option value="${v}" ${String(r[k] || "") === String(v) ? "selected" : ""}>${l}</option>`).join("")}</select>`);
  const stuck = n && FOLDERS.length < 2;  // its sources would have nowhere to go
  return `<div class="set-cards">${card(esc(fo.name),
    field("Name", `<input type="text" data-fname="${fo.id}" value="${esc(fo.name)}" maxlength="80" aria-label="Folder name">`)
    + field("Colour", `<div class="swatches fill">${TONES.map(t => `<button data-act="ftone" data-f="${fo.id}" data-t="${t}" aria-pressed="${toneOf(fo.id) === t}" aria-label="${t}" style="--c:var(--c-${t})"><i></i></button>`).join("")}</div>`)
    + field("Delete", `<button class="btn" data-act="askremovefolder" data-f="${fo.id}" ${stuck ? "disabled" : ""}>${I("trash")}Delete folder</button>`,
      stuck ? "To delete it, first make another folder for its sources." : n ? "You choose where its sources go." : ""))}${card("Rules",
    rule("sort", "Source order", SOURCE_SORTS)
    + rule("cutoff", "Importance cutoff", [["", `Default · ${S.cutoff}+`], ...[2, 3, 4, 5, 6, 8].map(v => [v, v + "+"])])
    + rule("schedule", "Schedule", [["", "Default"], ["Every 30 min", "30 min"], ["Hourly", "Hourly"], ["Every 3 hours", "3 hours"]]))}</div>`;
}

function sourcesCard(fo) {
  const list = [...feedsIn(fo.id)].sort((a, b) => a.name.localeCompare(b.name)), others = FOLDERS.filter(f => f !== fo);
  // ticks and the destination outlast a redraw, but not a source or folder that has since gone
  st.srcPick = new Set(list.filter(f => st.srcPick.has(f.id)).map(f => f.id));
  if (!others.some(f => f.id === st.srcTo)) st.srcTo = "";
  const n = st.srcPick.size;
  const item = f => `<li><label>
      <input type="checkbox" data-srcpick="${f.id}" ${st.srcPick.has(f.id) ? "checked" : ""}>${fav(f.id)}<span class="nm"><b>${esc(f.name)}</b><small>${esc(f.video ? "YouTube channel" : f.domain)}${f.paused ? " · paused" : ""}</small></span></label>
      ${f.health !== "ok" ? `<span class="dot ${f.health}" data-tip="${esc(`<b>${esc(f.note)}</b>`)}"></span>` : ""}<button class="icon-btn sm" data-act="feedcfg" data-f="${f.id}" aria-label="Feed settings for ${esc(f.name)}" data-tip="${esc("<b>Feed settings</b>")}">${I("settings")}</button></li>`;
  const move = others.length ? `<span class="src-move"><select id="srcTo" aria-label="Move to folder"><option value="">Move to…</option>${others.map(f => `<option value="${f.id}" ${st.srcTo === f.id ? "selected" : ""}>${esc(f.name)}</option>`).join("")}</select><button class="btn tone" data-act="srcmove" ${n && st.srcTo ? "" : "disabled"}>Move</button></span>` : "";
  const body = list.length
    ? `<div class="src-bar"><label><input type="checkbox" id="srcAll" ${n === list.length ? "checked" : ""}><span id="srcCount">${pickLabel(n)}</span></label>${move}</div><ul class="src-list">${list.map(item).join("")}</ul>`
    : `<p class="empty">No sources. Add a feed, or select some in another folder and move them here.</p>`;
  return card("Sources", body, `<span class="pmeta">${plural(list.length, "feed")}</span><button class="btn sm" data-act="addfeed" data-f="${fo.id}">${I("plus")}Add feed</button>`);
}

const pickLabel = n => n ? `${n} selected` : "Select all";
// Brings the bar above the sources up to date after a tick, without redrawing the list.
export function paintPick() {
  const all = $("#srcAll");
  if (!all) return;
  const n = st.srcPick.size, total = document.querySelectorAll("[data-srcpick]").length;
  all.checked = n === total; all.indeterminate = n > 0 && n < total;
  $("#srcCount").textContent = pickLabel(n);
  const go = $('[data-act="srcmove"]'); if (go) go.disabled = !(n && st.srcTo);
}

export function viewFolders() {
  const fo = pickedFolder();
  return `<div class="fm">${folderList(fo)}${fo ? `<div class="fm-detail t-${toneOf(fo.id)}">${settingsCard(fo)}${sourcesCard(fo)}</div>` : ""}</div>`;
}
