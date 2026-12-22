import { fav, linkClose, linkOpen, sThumb, short, thumb } from "./common.js";
import { followRows } from "../follow.js";
import { FD, S, inScope, nowMin, savedInScope, savedShown, scopeOf, toneOf } from "../state.js";
import { I, esc, fmt, plural } from "../util.js";

/* ── Saved: what you're keeping track of. Followed stories first, because they change; then bookmarks. ── */
const ago = m => { const d = Math.max(0, nowMin() - m); return d < 1 ? "just now" : d < 60 ? `${Math.floor(d)}m ago` : d < 1440 ? `${Math.floor(d / 60)}h ago` : `${Math.floor(d / 1440)}d ago`; };
const windowName = () => S.window % 24 === 0 ? plural(S.window / 24, "day") : plural(S.window, "hour");

// stories that left the window with no title kept: one line for all of them, not a row each
function goneRow(rows) {
  return `<li class="sv-row sv-follow gone"><div class="sv-main"><h3>${rows.length === 1 ? "1 older story" : `${rows.length} older stories`}</h3><p>Older than your ${windowName()} window, so there's nothing left to show</p></div>
    <button type="button" class="btn sm ghost" data-act="unfollowgone" data-ids="${esc(rows.map(r => r.id).join(","))}">${rows.length === 1 ? "Remove" : "Remove all"}</button></li>`;
}
function followRow(r) {
  if (r.gone) return `<li class="sv-row sv-follow gone"><div class="sv-main"><h3>${esc(r.title)}</h3><p>Older than your ${windowName()} window${r.feeds ? ` · last seen in ${plural(r.feeds, "feed")}` : ""}</p></div>
    <button type="button" class="btn sm ghost" data-act="unfollow" data-id="${esc(r.id)}">Remove</button></li>`;
  const s = r.s, what = r.since.length ? `Since you followed: ${r.since.join(" · ")}` : `No change since you followed · ${plural(s.feeds.size, "feed")}`;
  return `<li class="sv-row sv-follow t-${toneOf(s.folder)}${r.changed ? " changed" : ""}">    <button type="button" class="sv-open" data-act="fstory" data-id="${esc(s.id)}">${sThumb(s, "sv-thumb")}<span class="sv-main"><h3>${esc(s.title)}</h3><p>${r.changed ? `<span class="sv-new">Changed</span>` : ""}${esc(what)}</p></span></button>
    <span class="sv-end"><span class="sv-when">updated ${ago(s.last)}</span><button type="button" class="icon-btn ghost sm row-act" data-act="unfollow" data-id="${esc(s.id)}" aria-label="Stop following" data-tip="<b>Stop following</b>">${I("x")}</button></span></li>`;
}
function bookmarkRow(x) {
  const f = FD[x.f];
  return `<li class="sv-row sv-bm t-${toneOf(f.folder)}">${thumb(x.img, "sv-thumb")}<div class="sv-main"><p class="sv-src">${fav(x.f, "sm")}${esc(short(f.name))} · ${fmt(x.time)}</p>${linkOpen(x.link, "h")}${esc(x.h)}${linkClose(x.link)}</div>
    <span class="sv-end"><span class="sv-when">saved ${ago(x.savedAt)}</span><button type="button" class="icon-btn ghost sm row-act" data-act="unsave" data-link="${esc(x.link)}" aria-label="Remove bookmark" data-tip="<b>Remove bookmark</b>">${I("trash")}</button></span></li>`;
}
export function viewSaved() {
  const all = scopeOf().k === "all";
  const follows = followRows().filter(r => r.gone ? all : inScope(r.s)), marks = savedInScope();
  const changed = follows.filter(r => r.changed).length, untitled = follows.filter(r => r.gone && !r.title);
  const following = `<section class="sv-sec"><header class="sv-head"><h2>Following</h2><span class="sv-meta">${follows.length ? `${plural(follows.length, "story", "stories")}${changed ? ` · <b>${changed} changed</b>` : ""}` : ""}</span></header>
    ${follows.length ? `<ul class="sv-list panel">${follows.filter(r => !r.gone || r.title).map(followRow).join("")}${untitled.length ? goneRow(untitled) : ""}</ul>` : `<p class="sv-empty">${I("follow")}Follow a story from its page in the Digest to be told when it changes.</p>`}</section>`;
  const bookmarks = `<section class="sv-sec"><header class="sv-head"><h2>Bookmarks</h2><span class="sv-meta">${marks.length ? plural(marks.length, "article") : ""}</span></header>
    ${marks.length ? `<ul class="sv-list panel">${marks.map(bookmarkRow).join("")}</ul>` : `<p class="sv-empty">${I("bookmark")}${savedShown().length ? "No bookmarks in this folder." : "Bookmark any headline to read it later."}</p>`}</section>`;
  return `<div class="sv">${following}${bookmarks}</div>`;
}
// the sidebar's count: bookmarks, and followed stories with changes not yet looked at
export const savedBadge = () => savedShown().length + followRows().filter(r => r.changed).length;
