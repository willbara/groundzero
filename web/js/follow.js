// What Saved says about each followed story. Settings keep only the story ids, so this browser keeps, per story: its
// title (to name it once it leaves the window), how it stood when followed, and how it stood when last looked at.
import { S, SM } from "./state.js";

const KEY = "gz-follow-meta";
let meta = (() => { try { const m = JSON.parse(localStorage.getItem(KEY)); return m && typeof m === "object" ? m : {}; } catch { return {}; } })();
const write = () => { try { localStorage.setItem(KEY, JSON.stringify(meta)); } catch { /* private mode */ } };

const snap = s => ({ t: s.title, feeds: s.feeds.size, arts: s.arts.length, edits: s.arts.reduce((n, a) => n + (a.edits?.length || 0), 0) });
const alive = id => { const s = SM[id]; return s && s.arts.length ? s : null; };

// every followed story has a record; one followed in another browser starts from how it stands now
export function syncFollow() {
  let changed = false;
  for (const id of S.follow) {
    const s = alive(id);
    if (!meta[id] && s) { meta[id] = { at: Date.now(), base: snap(s), seen: snap(s), last: snap(s) }; changed = true; }
    else if (meta[id] && s) {
      const now = snap(s), m = meta[id];
      if (JSON.stringify(m.last) !== JSON.stringify(now)) { m.last = now; changed = true; }
    }
  }
  if (changed) write();
}
export function followed(id) { syncFollow(); }
export function unfollowed(id) { delete meta[id]; write(); }
export function markSeen(id) { const s = alive(id); if (s && meta[id]) { meta[id].seen = snap(s); write(); } }

// What changed between two moments, as short phrases
function diff(a, b) {
  const out = [], df = b.feeds - a.feeds, da = b.arts - a.arts, de = (b.edits || 0) - (a.edits || 0);
  if (df > 0) out.push(`+${df} ${df === 1 ? "source" : "sources"}`);
  if (b.t !== a.t) out.push("headline changed");
  const extra = da - Math.max(0, df);
  if (extra > 0) out.push(`${extra} new ${extra === 1 ? "article" : "articles"}`);
  if (de > 0) out.push(`${de} ${de === 1 ? "edit" : "edits"}`);
  return out;
}
// Saved's rows: newest change first; stories that have left the window last
export function followRows() {
  syncFollow();
  return S.follow.map(id => {
    const s = alive(id), m = meta[id];
    if (!s) return { id, gone: true, title: m?.last?.t || m?.base?.t || "A story no longer in the window", feeds: m?.last?.feeds || 0 };
    const now = snap(s);
    return { id, s, since: m ? diff(m.base, now) : [], changed: m ? diff(m.seen, now).length > 0 : false };
  }).sort((a, b) => (a.gone - b.gone) || (b.changed - a.changed) || ((b.s?.last || 0) - (a.s?.last || 0)));
}
export const followChanged = () => followRows().filter(r => r.changed).length;
