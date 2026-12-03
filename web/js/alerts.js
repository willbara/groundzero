// Settings → Filters & alerts: words to watch for, and stories followed. Checked each time the page's data changes
// (when it opens, and after each fetch or run). A story is announced once: in the bell, and as a desktop notification
// when that's on and the page is in the background. What has been announced is kept in this browser.
import { S, SM, indep, isStory, live, mutedBy, save, st, wordIn } from "./state.js";
import { toast } from "./ui.js";

const SEEN = "gz-alerted", FOLLOWED = "gz-followed";
const read = (k, empty) => { try { return JSON.parse(localStorage.getItem(k)) ?? empty; } catch { return empty; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } };

// the watch word a story matches, once it has enough outlets
// (a muted story never alerts)
export const alertOf = s => S.alerts.length && isStory(s) && indep(s) >= S.alertMin && !mutedBy(s) ? S.alerts.find(w => wordIn(w, s)) : undefined;
export const alerting = () => live().filter(alertOf).sort((a, b) => b.last - a.last);
const size = s => s.arts.length + s.arts.reduce((n, a) => n + (a.edits?.length || 0), 0);

function announce(tone, icon, text, title) {
  toast(tone, icon, text);
  if (S.alertDesktop && document.hidden && "Notification" in window && Notification.permission === "granted") {
    try { new Notification(title, { body: text, tag: text }); } catch { /* some browsers allow it only from a service worker */ }
  }
}

// quiet: remember what matches now without saying so (the first visit, or a word just added: the tab lists them)
export function checkAlerts(quiet = false) {
  const seen = read(SEEN, null), first = seen === null, known = new Set(seen || []);
  for (const s of alerting()) {
    if (known.has(s.id)) continue;
    known.add(s.id);
    if (!quiet && !first) announce("amber", "bell", `Alert · “${alertOf(s)}”: ${s.title.slice(0, 80)}${s.title.length > 80 ? "…" : ""} (${indep(s)} outlets)`, "Groundzero alert");
  }
  write(SEEN, [...known].slice(-500));
  const was = read(FOLLOWED, {}), now = {};
  for (const id of S.follow) {
    const s = SM[id];
    if (!s || !s.arts.length) continue;
    now[id] = size(s);
    const grew = now[id] - (was[id] ?? now[id]);
    if (grew > 0 && !quiet) announce("sky", "follow", `Followed story moved on: ${s.title.slice(0, 70)}${s.title.length > 70 ? "…" : ""} · ${grew} new ${grew === 1 ? "article or edit" : "articles or edits"}`, "Groundzero: followed story");
  }
  write(FOLLOWED, now);
}

export function toggleFollow(id) {
  const on = !S.follow.includes(id);
  S.follow = on ? [...S.follow, id] : S.follow.filter(x => x !== id);
  save(); checkAlerts(true);
  toast("sky", "follow", on ? "Following: you're told when it gets new articles or edits" : "No longer following");
  return on;
}
export function toggleMuteStory(id) {
  const on = !S.muteStories.includes(id);
  S.muteStories = on ? [...S.muteStories, id] : S.muteStories.filter(x => x !== id);
  save();
  toast("slate", "mute", on ? `Story muted${S.muteMode === "hide" ? ": hidden from lists" : ": folded in lists"}` : "Story unmuted");
  return on;
}
// Settings: desktop notifications need the browser's permission first
export async function setDesktop(on) {
  if (on && "Notification" in window && Notification.permission === "default") await Notification.requestPermission();
  S.alertDesktop = on && "Notification" in window && Notification.permission === "granted";
  save();
  if (on && !S.alertDesktop) toast("rose", "alert", "The browser blocked notifications for this site. Allow them in its site settings first.");
  st.alertPerm = "Notification" in window ? Notification.permission : "unsupported";
}
