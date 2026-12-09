// Menu buttons: a <details> whose button names its current value ("Group: Story"), with a popover under it.
// Sort, group and filter choices live in these, so a page has at most one row of segmented buttons.
import { I, esc } from "../util.js";

// key names the menu across redraws (see keepMenus); align "right" opens it leftwards from its right edge
export const menu = ({ key, label, icon = "", body, cls = "", align = "", on = false, count = 0, aria = "" }) =>
  `<details class="menu ${cls}" data-menu="${key}"><summary class="btn menu-btn${on ? " on" : ""}"${aria ? ` aria-label="${esc(aria)}"` : ""}>${icon ? I(icon) : ""}<span class="t">${label}</span>${count ? `<span class="menu-n">${count}</span>` : ""}${I("chevD", "caret")}</summary><div class="menu-pop${align ? " " + align : ""}">${body}</div></details>`;

export const menuSection = (title, inner, cls = "") => `<section class="${cls}" role="group" aria-label="${esc(title)}">${title ? `<h4>${esc(title)}</h4>` : ""}${inner}</section>`;

// one choice: a tick when chosen, the label, an optional line under it, and an optional count on the right
export const menuChoice = ({ act, val, on, label, sub = "", n = "", attrs = "" }) =>
  `<button type="button" class="mc" data-act="${act}" data-val="${esc(val)}" aria-pressed="${!!on}" ${attrs}><span class="tick">${I("check")}</span><span class="txt"><b>${label}</b>${sub ? `<small>${sub}</small>` : ""}</span>${n !== "" ? `<span class="n">${n}</span>` : ""}</button>`;

// a redraw replaces the menus: reopen the ones that were open, and put focus back on the choice that had it
export function keepMenus(root, draw) {
  const open = [...root.querySelectorAll("details[data-menu][open]")].map(d => d.dataset.menu);
  const a = document.activeElement, inMenu = a?.closest?.("details[data-menu]");
  const focus = inMenu && root.contains(inMenu) ? { menu: inMenu.dataset.menu, act: a.dataset?.act, val: a.dataset?.val, summary: a.tagName === "SUMMARY" } : null;
  draw();
  for (const k of open) { const d = root.querySelector(`details[data-menu="${CSS.escape(k)}"]`); if (d) d.open = true; }
  if (focus) {
    const d = root.querySelector(`details[data-menu="${CSS.escape(focus.menu)}"]`);
    const el = focus.summary ? d?.querySelector("summary") : d?.querySelector(`[data-act="${CSS.escape(focus.act || "")}"][data-val="${CSS.escape(focus.val || "")}"]`);
    el?.focus({ preventScroll: true });
  }
}
// every open menu but the one holding `keep`
export const closeMenus = keep => document.querySelectorAll("details.menu[open]").forEach(d => { if (!d.contains(keep)) d.open = false; });
