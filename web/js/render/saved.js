// Split mechanically from demo/app.js. Behaviour unchanged.
import { ftag, linkClose, linkOpen, short, thumb } from "./common.js";
import { previewHTML } from "../previews.js";
import { FD, savedInScope, savedShown, toneOf } from "../state.js";
import { tip } from "../ui.js";
import { I, esc, fmt, span } from "../util.js";

/* ── saved ── */
export function viewSaved() {
  const list = savedInScope();
  if (!list.length) return `<div class="empty" style="padding-top:80px">${savedShown().length ? "Nothing saved in this folder." : "Nothing saved yet. Bookmark any article from the Overview, the Wire or Headlines."}</div>`;
  return `<div class="feed-cards">${list.map(x => {
    const f = FD[x.f];
    return `<div class="fcard t-${toneOf(f.folder)}">${thumb(x.img)}<div class="body"><div class="ft">${ftag(f.folder)}<span>${esc(short(f.name))}</span></div>${linkOpen(x.link, "h")}${esc(x.h)}${linkClose(x.link)}${previewHTML(x)}<div class="ft"><span>${fmt(x.time)}</span><span>saved ${fmt(x.savedAt)}</span><button class="bm-btn on" data-act="unsave" data-link="${esc(x.link)}" aria-label="Remove bookmark" data-tip="${esc("<b>Remove</b>")}" style="margin-left:auto">${I("bookmark")}</button></div></div></div>`;
  }).join("")}</div>`;
}
