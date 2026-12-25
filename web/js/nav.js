// Where the reader is, kept in the address bar: #digest, #settings/folders?scope=folder:news&story=abc.
// A refresh brings that view, scope and story back, and Back and Forward step through the views visited in the app.
// The hash never reaches the server.
import { renderAll } from "./render/chrome.js";
import { SETTING_TABS, settingPlace } from "./render/settings.js";
import { FD, FM, SM, VIEWS, inScope, st } from "./state.js";
import { modal } from "./modals.js";

function validScope(scope) {
  if (scope === "all") return true;
  const [kind, id] = scope.split(":");
  return (kind === "folder" && !!FM[id]) || (kind === "feed" && !!FD[id]);
}

// The address for the page as it is now.
export function addressOf() {
  const q = new URLSearchParams();
  if (st.scope !== "all") q.set("scope", st.scope);
  if (st.view === "digest" && st.sel) q.set("story", st.sel);
  const query = q.toString();
  return `#${st.view}${st.view === "settings" ? `/${st.setTab}` : ""}${query ? `?${query}` : ""}`;
}

// Put the current page in the address bar. A change of view, or of Settings tab, adds an entry so Back returns to
// the page before it; anything smaller (scope, story) replaces the current entry.
let lastPage = null, travelling = false;
export function syncAddress() {
  const page = st.view === "settings" ? `settings/${st.setTab}` : st.view;
  const first = lastPage === null, changed = page !== lastPage;
  lastPage = page;
  if (travelling) return;  // Back or Forward has already put the entry in place
  const address = addressOf();
  if (location.hash === address) return;
  try {
    if (changed && !first) history.pushState(null, "", address);
    else history.replaceState(null, "", address);
  } catch { /* a sandboxed frame: the address stays as it is */ }
}

// Settings: the section scrolled to becomes the address without adding a Back step
export function replaceAddress() {
  lastPage = st.view === "settings" ? `settings/${st.setTab}` : st.view;
  try { history.replaceState(null, "", addressOf()); } catch { /* a sandboxed frame */ }
}

// Read the address and set the page from it. Anything not recognised is left as the page already has it.
// Returns false when the address names no view at all.
export function applyAddress() {
  const m = /^#([a-z]+)(?:\/([a-z]+))?(?:\?(.*))?$/.exec(location.hash);
  if (!m || ![...VIEWS.map(v => v.id), "settings"].includes(m[1])) return false;
  const q = new URLSearchParams(m[3] || "");
  st.view = m[1];
  st.reading = false;
  const [place, at] = m[2] ? settingPlace(m[2]) : [];  // the old tabs' names, in saved links, land on their sections
  if (place && SETTING_TABS.some(t => t.id === place)) { st.setTab = place; st.setJump = true; st.setAt = at || null; }
  const scope = q.get("scope") || "all";
  if (validScope(scope)) st.scope = scope;
  const story = q.get("story");
  if (st.view === "digest" && story && SM[story] && inScope(SM[story])) { st.sel = story; st.read.add(story); }
  return true;
}

// Back and Forward: set the page from the entry reached, closing a dialog that was open over it.
export function bindAddress() {
  addEventListener("popstate", () => {
    if (modal.open) modal.close();
    if (!applyAddress()) return;
    travelling = true;
    try { renderAll(); } finally { travelling = false; }
  });
}
