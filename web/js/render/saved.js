// Split mechanically from demo/app.js. Behaviour unchanged.
import { ftag, short, thumb } from "./common.js";
import { FD, SAVED, savedInScope, toneOf } from "../state.js";
import { tip } from "../ui.js";
import { $, I, esc, span } from "../util.js";

/* ── saved ── */
export function viewSaved() {
  const list = savedInScope();
  if (!list.length) return `<div class="empty" style="padding-top:80px">${SAVED.length ? "Nothing saved in this folder." : "Nothing saved yet. Bookmark any article from the Overview, the Wire or Headlines."}</div>`;
  return `<div class="feed-cards">${list.map(x => {
    const f = FD[x.f];
    return `<div class="fcard t-${toneOf(f.folder)}">${thumb(x.img)}<div class="body"><div class="ft">${ftag(f.folder)}<span>${esc(short(f.name))}</span></div><a class="h" href="${esc(x.link)}" target="_blank" rel="noopener noreferrer">${esc(x.h)}</a>${x.text ? `<div class="sn">${esc(x.text)}</div>` : ""}<div class="ft"><span>${esc(x.t)}</span><span>saved ${esc(x.savedAt)}</span><button class="bm-btn on" data-act="unsave" data-link="${esc(x.link)}" aria-label="Remove bookmark" data-tip="${esc("<b>Remove</b>")}" style="margin-left:auto">${I("bookmark")}</button></div></div></div>`;
  }).join("")}</div>`;
}
