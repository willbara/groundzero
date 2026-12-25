import { api } from "./api.js";
import { confirmRefreshAll, extract, refreshStory } from "./extract.js";
import { checkAlerts, setDesktop, toggleFollow, toggleMuteStory, unfollowMany } from "./alerts.js";
import { markSeen } from "./follow.js";
import { refresh, reloadHere } from "./live.js";
import { addFeedModal, confirmRemove, confirmRemoveFolder, copyDatabase, exportConfig, exportOPML, folderModal, importOPML, modal, movePicked, openArticle, openCompare, openFeed, openPalette, palGo, palMove, palSearch, palSel, palette, pickCoverageSources, pickSet, pickSources, removeFeed, removeFolder, renameFolder, sameType, saveCoverageSources, saveFeed, saveFeedURL, saveFolder, savePick, testFeed } from "./modals.js";
import { observePreviews } from "./previews.js";
import { blindNear, closestKey, pickSideA } from "./render/blind.js";
import { closeNotes, notesAction, renderAll, renderRail, renderSide, renderStrip, renderTop, renderView, setScope, setView, toggleNotes } from "./render/chrome.js";
import { closeMenus, keepMenus } from "./render/menu.js";
import { coverageEligible, revealCoverageStory, setCoverageSort, setCoverageView } from "./render/coverage.js";
import { drawList, readerHTML, shownStories } from "./render/digest.js";
import { dragFolder, nudgeFolder, paintPick } from "./render/folders.js";
import { headlineResults, headlinesOneSource, moreHeadlines, openHeadlineGroup, saveHeadlinePrefs } from "./render/headlines.js";
import { paintDetail, refreshLLM, startRun } from "./render/pipeline.js";
import { cancelDownload, closeRepo, deleteFile, download, listRepo, useModel } from "./render/models.js";
import { cancelInstall, chooseSide, install, lookForBuilds, removeBuild, useBuild } from "./render/builds.js";
import { loadServers, serverAction, serverProfile, serverReasoning, setTrial, startNewOnly, toggleLog } from "./render/servers.js";
import { paintModel } from "./render/manage.js";
import { SHOW, filterSettings, isSettingSub, markSection, settingsScrolled, applySettings, toggleApiToken, backupNow, confirmApi, editApi, fromZoneInput, loadBackups, loadGroupHealth, range, rangeFill, revertAppearance, saveApi, select, toggle, updateAppearance, updateSample, zoneField } from "./render/settings.js";
import { flushSettings } from "./state.js";
import { replaceAddress } from "./nav.js";
import { applyRestore, confirmDelete, confirmReset, paintRestore, previewRestore, resetSettings } from "./restore.js";
import { D, DEFAULTS, FD, FM, FOLDERS, S, SM, cfgOf, hasSide, inScope, isStory, markRead, minIso, nowMin, patchFeed, removeSaved, save, scopeFolders, setCfg, setDigestShut, setSides, setSourcesShut, st, stories, syncDerived, toggleSave, toneOf } from "./state.js";
import { hideTip, toast } from "./ui.js";
import { $ } from "./util.js";

/* ── actions ── */
export function selectStory(id) {
  const s = SM[id];
  st.sel = id; if (!st.read.has(id)) markRead(id); st.read.add(id); st.reading = true; st.allHeads = false; st.allEdits = false; st.openEdits.clear(); st.gateOpen = false;
  if (!inScope(s)) st.scope = "folder:" + s.folder;
  if (isStory(s) && st.digestShut.has(s.folder)) setDigestShut(s.folder, false);  // opened from elsewhere: show its card
  if (st.view !== "digest") {
    st.view = "digest"; renderAll();
    // opened from another page: bring its card into the list's view, so the chosen story is the one on show
    const card = $(`.s-card[data-sid="${CSS.escape(id)}"]`), list = $("#dList");
    if (card && list) list.scrollTop += card.getBoundingClientRect().top - list.getBoundingClientRect().top - (list.clientHeight - card.offsetHeight) / 2;
    return;
  }
  renderRail(); renderSide(); renderTop();
  $(".view").classList.add("reading");
  drawList();
  $("#dRead").innerHTML = readerHTML(); $("#dRead").scrollTop = 0;
}
export function rerenderReader() { const rd = $("#dRead"); if (!rd) return; const y = rd.scrollTop; rd.innerHTML = readerHTML(); rd.scrollTop = y; }

// Blindspots' "closest headline": asked for when opened, then kept until the page reloads.
async function toggleClosest(sid, feeds) {
  const key = closestKey(sid, feeds), again = () => { if (st.view === "blind") { renderView(true); $(`[data-act="blopen"][data-id="${CSS.escape(sid)}"]`)?.focus({ preventScroll: true }); } };
  if (st.closest.has(key)) { st.closest.delete(key); again(); return; }
  st.closest.set(key, "loading"); again();
  const asof = D.frozenClock ? `&asof=${encodeURIComponent(minIso(nowMin()))}` : "";
  let got;
  try { got = await api.get(`/api/stories/${encodeURIComponent(sid)}/closest?feeds=${encodeURIComponent(feeds.slice(0, 200).join(","))}${asof}`); }
  catch (e) { got = { error: e.message }; }
  if (st.closest.get(key) !== "loading") return;  // closed while it was looking
  st.closest.set(key, got); again();
}

// A reader's "This group is wrong": saved for the grouping health figures. The grouping itself does not change.
async function reportGroup(sid, k, reason) {
  const gk = `${sid}s${k}`, group = SM[sid]?.facts?.shared?.[k];
  if (!group?.lines?.length) { st.grpAsk = null; rerenderReader(); toast("rose", "alert", "That group is no longer on the page."); return; }
  try {
    await api.post("/api/groups/report", { story: sid, lines: group.lines.map(x => ({ o: x.o, t: x.t })), reason });
    st.grpDone.add(gk); st.grpAsk = null;
    toast("slate", "check", "Thanks. The report is saved.");
  } catch (e) { toast("rose", "alert", `The report was not saved. ${e.message}`); }
  rerenderReader();
}

// Developer tools: a story's join record, asked for when a group's "Why" is opened and kept until the page reloads.
async function toggleWhy(sid, k) {
  const gk = `${sid}s${k}`;
  if (st.grpWhy === gk) { st.grpWhy = null; rerenderReader(); return; }
  st.grpWhy = gk;
  if (!st.grouping.has(sid) || st.grouping.get(sid)?.error) {  // an earlier failure is asked again
    st.grouping.set(sid, "loading"); rerenderReader();
    let got;
    try { got = await api.get(`/api/stories/${encodeURIComponent(sid)}/grouping`); } catch (e) { got = { error: e.message }; }
    st.grouping.set(sid, got);
  }
  rerenderReader();
}

// A story's own spot on the Coverage page: its folder, a list long enough to hold it, picked and in view.
function showInCoverage(id) {
  const s = SM[id];
  if (!s || !revealCoverageStory(s)) return;
  if (!scopeFolders().some(f => f.id === s.folder)) st.scope = "all";
  st.cgFolder = s.folder; st.cgSel = id;
  if (st.view === "coverage") renderAll(true); else setView("coverage");
  const row = $(`.cv-story[data-id="${CSS.escape(id)}"]`);
  // beside the detail pane the row sits mid-list; on narrow screens it goes to the top, its details below
  row?.scrollIntoView({ block: "center" });
  row?.focus({ preventScroll: true });
}

function redrawCoverage(focus) {
  const s = SM[st.cgSel];
  if (s && !coverageEligible(s)) st.cgSel = null;
  renderView(true);
  if (st.cgSel) $(`.cv-story[data-id="${CSS.escape(st.cgSel)}"]`)?.scrollIntoView({ block: "nearest" });
  $(focus)?.focus({ preventScroll: true });
}

function commitAppearance(k) {
  applySettings(); updateAppearance(k); save();
  if (k === "theme") renderRail();
  if (k === "clock") { renderTop(); renderStrip(); }
  if (k === "sideCollapsed") renderRail();
}
// to a section of Settings, from "On this page" or the picker. A search is cleared: it may be hiding the section.
function jumpTo(id) {
  st.setTab = id;
  if (st.setQ) { $("#setSearch").value = ""; filterSettings(""); }
  $(`#set-${id}`).scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  replaceAddress(); markSection(id);
}
function focusSetting(field) {
  const ctl = field?.querySelector(".ctl");
  (ctl?.querySelector('[aria-pressed="true"]') || ctl?.querySelector("button, input"))?.focus({ preventScroll: true });
}

// a Headlines choice: kept, and the page drawn again with its menu still open
function hlRedraw() { saveHeadlinePrefs(); keepMenus($("#view"), () => renderView(true)); }

export function bindActions() {
  $("#view").addEventListener("scroll", e => {
    const v = e.currentTarget;
    if (st.view === "headlines" && v.scrollHeight - v.scrollTop - v.clientHeight < 1200) moreHeadlines();
    if (st.view === "settings" && !isSettingSub(st.setTab)) { const cur = settingsScrolled(); if (cur && cur !== st.setTab) { st.setTab = cur; replaceAddress(); } }
  }, { passive: true });
  document.addEventListener("keydown", e => { if (e.key === "Escape") { closeMenus(null); closeNotes(!!e.target.closest?.("#notes")); } });
  // Coverage: the row and the column under the pointer light up
  let hc = null;
  document.addEventListener("pointerover", e => {
    const c = e.target.closest?.(".cv [data-c]")?.dataset.c ?? null;
    if (c === hc) return;
    hc = c;
    let tag = $("#cv-hc"); if (!tag) { tag = document.createElement("style"); tag.id = "cv-hc"; document.head.append(tag); }
    tag.textContent = c === null ? "" : `.cv [data-c="${c}"] { --col-hl: 1; }`;
  });
  document.addEventListener("pointerdown", e => { const grip = e.target.closest?.("[data-grip]"); if (grip) dragFolder(e, grip); });
  document.addEventListener("keydown", e => {
    if (!e.target.matches?.("[data-grip]") || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault(); nudgeFolder(e.target, e.key === "ArrowUp");
  });
  document.addEventListener("click", e => {
    closeMenus(e.target);
    if (!e.target.closest("#notes, .bell-pill")) closeNotes();  // the bell's panel closes on any other click
    if (e.target === modal) { modal.close(); return; }
    const el = e.target.closest("[data-act]");
    if (!el) return;
    const act = el.dataset.act, val = el.dataset.val;
    switch (act) {
      case "view": if (el.dataset.tab) { st.setTab = el.dataset.tab; st.setJump = true; } setView(el.dataset.v); break;
      case "setjump": e.preventDefault(); jumpTo(val); break;
      case "setoff": st.showOff = true; renderView(true); $('[data-act="trial"]')?.focus({ preventScroll: true }); break;
      case "setsub": st.setTab = val; st.setAt = el.dataset.at || null; st.setJump = !isSettingSub(val); if (val === "data") st.storage = null; hideTip(); renderView(); $(".sp-crumb button, #setSearch")?.focus({ preventScroll: true }); break;
      case "setadv": {
        st.setAdv = !st.setAdv;
        try { localStorage.setItem("gz-set-adv", st.setAdv ? "1" : "0"); } catch { /* private mode */ }
        $(".sp")?.classList.toggle("adv-on", st.setAdv); el.setAttribute("aria-checked", st.setAdv);
        break;
      }
      case "aptab": updateSample(val); break;
      case "apshuffle": updateSample("shuffle"); break;
      case "aprevert": {
        const k = el.dataset.k;
        revertAppearance(k);
        commitAppearance(k);
        focusSetting(el.closest(".field"));
        break;
      }
      case "fsel": st.folderSel = el.dataset.f; st.srcPick.clear(); renderView(true); $(`[data-act="fsel"][data-f="${st.folderSel}"]`).focus({ preventScroll: true }); break;
      case "srcmove": movePicked(el); break;
      case "scope": {
        // on Blindspots an outlet picks Side A instead of filtering the page
        const feed = el.dataset.scope.startsWith("feed:") ? el.dataset.scope.slice(5) : null;
        if (feed && st.view === "blind" && FD[feed]) { pickSideA(feed); renderView(true); break; }
        setScope(el.dataset.scope); break;
      }
      case "fold": { e.stopPropagation(); const fo = FM[el.dataset.f]; fo.open = !fo.open; renderSide(); break; }
      case "dfold": {
        const f = el.dataset.f;
        setDigestShut(f, !st.digestShut.has(f));
        drawList();
        $(`.sec-fold[data-f="${f}"]`).focus({ preventScroll: true });  // redrawing dropped it
        break;
      }
      case "srcfold": {
        const f = el.dataset.f, at = `.sf[data-folder="${CSS.escape(f)}"]`;
        setSourcesShut([f], !st.sourcesShut.has(f));
        hideTip(); renderView(true);
        $(at).scrollIntoView({ block: "nearest" });  // folded from far down its list: stay at its heading
        $(`${at} .sf-fold`).focus({ preventScroll: true });  // redrawing dropped it
        break;
      }
      case "srcshow": st.srcShow = val === st.srcShow ? "all" : val; renderView(true); $(`[data-act="srcshow"][data-val="${CSS.escape(st.srcShow)}"]`)?.focus({ preventScroll: true }); break;
      case "srcfoldall": setSourcesShut(FOLDERS.map(f => f.id), val === "shut"); renderView(true); $('[data-act="srcfoldall"]').focus({ preventScroll: true }); break;
      case "gosingles": headlinesOneSource(); st.view = "headlines"; st.scope = el.dataset.scope; renderAll(); break;
      case "bltab": st.blTab = val; renderView(true); break;
      case "blopen": {
        const id = el.dataset.id; st.blOpen = st.blOpen === id ? null : id;
        const near = el.closest(".bs-rows") && st.blOpen ? blindNear() : null;
        if (near?.length && !st.closest.has(closestKey(id, near))) { toggleClosest(id, near); break; }  // draws the page itself
        renderView(true); $(`[data-act="blopen"][data-id="${CSS.escape(id)}"]`)?.focus({ preventScroll: true }); break;
      }
      case "blsort": st.blSort = val; keepMenus($("#view"), () => renderView(true)); break;
      case "blmore": st.blShown = (st.blShown || 40) + 40; renderView(true); break;
      case "blpair": { const fo = FD[el.dataset.a].folder; st.blTab = "compare"; st.blFolder = fo; st.blBucket = null; setSides(fo, { a: [el.dataset.a], b: [el.dataset.b] }); renderView(); break; }
      case "blfolder": st.blFolder = val; st.blBucket = null; st.blOpen = null; renderView(true); break;
      case "blbucket": st.blBucket = val; st.blOpen = null; st.blShown = 40; renderView(true); break;
      case "blclose": toggleClosest(el.dataset.id, el.dataset.feeds.split(",")); break;
      case "blsource": {  // a source's misses: Compare, that source against every other one, showing the stories only the others ran
        const fo = FD[el.dataset.f].folder;
        st.blTab = "compare"; st.blFolder = fo; st.blBucket = "b"; st.blOpen = null;
        setSides(fo, { a: [el.dataset.f], b: "rest" }); renderView(); break;
      }
      case "blpick": pickSources(el.dataset.for); break;
      case "blclear": st.blFolder = el.dataset.f; S.mySources = S.mySources.filter(id => FD[id] && FD[id].folder !== el.dataset.f); save(); renderView(true); toast("slate", "x", `Cleared your ${FM[el.dataset.f].name} feeds`); break;
      case "pickset": pickSet(el.dataset.type); break;
      case "picksave": savePick(); break;
      case "scope-headlines": st.view = "headlines"; st.scope = el.dataset.scope; renderAll(); break;
      case "story": selectStory(el.dataset.id); break;
      case "gocoverage": showInCoverage(el.dataset.id); break;
      case "ovtop": S.ovTop = +val; save(); renderTop(); renderView(true); break;  // the menu stays open (renderTop keeps it)
      case "ovrank": S.ovRank = val; save(); renderTop(); renderView(true); break;
      case "markseen": st.seenAt = st.markedSeen = Math.floor(nowMin()); renderView(true); toast("accent", "eye", "Marked all seen"); break;
      case "showmuted": st.showMuted = !st.showMuted; renderView(true); break;
      case "unmute": S.mute = S.mute.filter(w => w !== el.dataset.w); save(); renderView(true); break;
      case "compare": openCompare(el.dataset.s); break;
      case "feedcfg": st.ftTest = null; st.urlDraft = null; openFeed(el.dataset.f); break;
      case "fcfg": { const v = el.dataset.val; setCfg(el.dataset.f, el.dataset.k, v === "true" ? true : v === "false" ? false : v); if (el.dataset.k !== "cond") st.ftTest = null; openFeed(el.dataset.f); if (st.view === "sources") renderView(true); break; }
      case "fttest": testFeed(el.dataset.f); break;
      case "untag": { const c = cfgOf(el.dataset.f); setCfg(el.dataset.f, "tags", c.tags.filter(t => t !== el.dataset.w)); openFeed(el.dataset.f); break; }
      case "choosefile": $(`#${el.dataset.for}`).click(); break;
      case "export": exportConfig(); break;
      case "exportopml": exportOPML(); break;
      case "dbcopy": copyDatabase(); break;
      case "backupnow": backupNow(); break;
      case "grouphealth": loadGroupHealth(); break;
      case "grpwrong": { const gk = `${el.dataset.s}s${el.dataset.k}`; st.grpAsk = st.grpAsk === gk ? null : gk; rerenderReader(); break; }
      case "grpreason": reportGroup(el.dataset.s, +el.dataset.k, el.dataset.reason); break;
      case "grpwhy": toggleWhy(el.dataset.s, +el.dataset.k); break;
      case "restoreapply": applyRestore(el); break;
      case "sidetoggle": S.sideCollapsed = !S.sideCollapsed; save(); hideTip(); renderRail(); renderSide(); break;
      case "copyurl": navigator.clipboard?.writeText(el.dataset.u).catch(() => {}); toast("slate", "copy", "Feed URL copied"); break;
      case "ovexp": { const id = el.dataset.id; st.ovOpen.has(id) ? st.ovOpen.delete(id) : st.ovOpen.add(id); renderView(true); break; }
      case "bookmark": {
        const on = toggleSave(+el.dataset.a);
        document.querySelectorAll(`.bm-btn[data-a="${el.dataset.a}"]`).forEach(b => { b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
        renderRail(); hideTip();
        toast(on ? "amber" : "slate", "bookmark", on ? "Saved for later" : "Bookmark removed");
        break;
      }
      case "unsave": removeSaved(el.dataset.link); renderRail(); renderTop(); renderView(true); hideTip(); toast("slate", "bookmark", "Bookmark removed"); break;
      case "back": st.reading = false; $(".view").classList.remove("reading"); break;
      case "tab": st.tab = val; drawList(true); break;
      case "filter": st.filter = val; drawList(); break;
      case "fact": {
        const k = el.dataset.k;
        if (st.open.has(k)) st.open.delete(k);
        else { const fig = k.match(/^(.*n\d+v)\d+$/); if (fig) [...st.open].filter(x => x.startsWith(fig[1])).forEach(x => st.open.delete(x)); st.open.add(k); }
        rerenderReader(); break;
      }
      case "facttab": st.factTab[el.dataset.id] = el.dataset.val; rerenderReader(); break;
      case "checktab": st.checkTab[el.dataset.id] = el.dataset.val; rerenderReader(); break;
      case "gate": st.gateOpen = !st.gateOpen; rerenderReader(); break;
      case "covtab": st.covTab = val; rerenderReader(); break;
      case "distinct": st.distinct = !st.distinct; rerenderReader(); break;
      case "allheads": st.allHeads = !st.allHeads; rerenderReader(); break;
      case "alledits": st.allEdits = !st.allEdits; rerenderReader(); break;
      case "editmore": { const id = Number(el.dataset.a); st.openEdits.delete(id) || st.openEdits.add(id); rerenderReader(); break; }
      case "extract": extract(el.dataset.id); break;
      case "refresh": refreshStory(el.dataset.id); break;
      case "refresh-all": confirmRefreshAll(el.dataset.id); break;
      case "refresh-all-go": modal.close(); refreshStory(el.dataset.id, el.dataset.asof, +el.dataset.pages); break;
      case "article": openArticle(el.dataset.s, el.dataset.o, el.dataset.a); break;
      case "unread": st.read.delete(el.dataset.id); markRead(el.dataset.id, false); renderRail(); drawList(); toast("slate", "eye", "Marked unread"); break;
      case "run": startRun(); break;
      case "theme": S.theme = document.documentElement.dataset.theme === "light" ? "dark" : "light"; commitAppearance("theme"); break;
      case "palette": openPalette(); break;
      case "dsort": S.digestSort = val; save(); drawList(true); break;
      case "notes": toggleNotes(); break;
      case "notesread": case "notesclear": notesAction(act); break;
      case "notestory": closeNotes(); selectStory(el.dataset.id); break;
      case "notesset": closeNotes(); st.setTab = "alerts"; st.setJump = true; if (st.view === "settings") renderView(true); else setView("settings"); break;
      case "pal": palGo(+el.dataset.i); break;
      case "close": modal.close(); break;
      case "cgn": st.cgN = +val; renderView(true); break;
      case "cgfolder": st.cgFolder = val; st.cgSel = null; renderView(); break;
      case "cvview": setCoverageView(val); renderView(true); $(`[data-act="cvview"][data-val="${val}"]`)?.focus({ preventScroll: true }); break;
      case "cvsort": setCoverageSort(val); save(); keepMenus($("#view"), () => renderView(true)); break;
      case "cvmin": S.coverageMinSources = +val; save(); redrawCoverage(); break;
      case "cvsrc": pickSideA(el.dataset.f); setView("blind"); break;
      case "cgsources": pickCoverageSources(el.dataset.f); break;
      case "cgsourceall": case "cgsourcenone":
        modal.querySelectorAll('[name="coverage-source"]').forEach(i => { i.checked = act === "cgsourceall"; });
        $("#cg-source-note").textContent = "";
        break;
      case "cgsourcesave":
        if (saveCoverageSources(el.dataset.f)) redrawCoverage('[data-act="cgsources"]');
        break;
      case "cgpick": {
        const id = el.dataset.id; st.cgSel = st.cgSel === id ? null : id; renderView(true);
        const b = $(`.cv-story[data-id="${CSS.escape(id)}"]`); b?.focus({ preventScroll: true });
        (st.cgSel ? $("#cv-spread") : b)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
        break;
      }
      case "hlgroup": st.hlGroup = val; st.hlOpen.clear(); hlRedraw(); break;
      case "hltext": st.hlText.has(val) ? st.hlText.delete(val) : st.hlText.add(val); hlRedraw(); break;
      case "hlcov": st.hlCov = val; hlRedraw(); break;
      case "hlkind": st.hlKind = val; hlRedraw(); break;
      case "hlorder": st.hlOrder = val; hlRedraw(); break;
      case "hllook": st.hlLook = val; hlRedraw(); $(`[data-act="hllook"][data-val="${val}"]`)?.focus({ preventScroll: true }); break;
      case "hlreset": st.hlText.clear(); st.hlCov = "any"; st.hlKind = ""; hlRedraw(); break;
      case "hlopen": openHeadlineGroup(el.dataset.g); break;
      case "pause": { const f = FD[el.dataset.o]; f.paused = !f.paused; patchFeed(f.id, { paused: f.paused }).catch(err => toast("rose", "alert", err.message)); renderView(true); renderSide(); toast(toneOf(f.folder), "rss", `${f.name} ${f.paused ? "paused" : "resumed"}`); break; }
      case "addfolder": folderModal(); break;
      case "editfolder": hideTip(); folderModal(el.dataset.f); break;
      case "savefolder": saveFolder(); break;
      case "askremovefolder": hideTip(); confirmRemoveFolder(el.dataset.f); break;
      case "removefolder": removeFolder(el.dataset.f, el); break;
      case "addfeed": addFeedModal(el.dataset.f); break;
      case "savefeed": saveFeed(); break;
      case "askremove": hideTip(); confirmRemove(el.dataset.f); break;
      case "removefeed": removeFeed(el.dataset.f, el); break;
      case "set": case "setsure": {
        const k = el.dataset.k;
        if (k === "provider" && val === "api_server" && S.provider !== val && act !== "setsure" && confirmApi()) break;
        if (k === "deleteAfter" && act !== "setsure" && confirmDelete(+val)) break;
        if (act === "setsure") modal.close();
        S[k] = typeof DEFAULTS[k] === "number" ? +val : typeof DEFAULTS[k] === "boolean" ? val === "true" : val;
        if (el.closest(".ap-controls")) { commitAppearance(k); break; }
        applySettings(); save();
        if (k.startsWith("backup")) flushSettings().then(loadBackups);
        if (k === "alertMin") checkAlerts(true);
        if (k === "provider") { st.conn = null; flushSettings().then(() => { loadServers(); refreshLLM(); }); syncDerived().then(() => renderAll(true)); }
        renderAll(true); break;
      }
      case "toggle": {
        const k = el.dataset.k;
        S[k] = !S[k]; save();
        if (k === "developerTools") {
          renderAll(true);
          $('[data-k="developerTools"]').focus({ preventScroll: true });
        } else {
          el.setAttribute("aria-checked", S[k]); renderRail();
        }
        break;
      }
      case "accent": S.hue = +el.dataset.h; S.sat = +el.dataset.s; commitAppearance("accent"); break;
      case "ftone": S.folderTones[el.dataset.f] = el.dataset.t; save(); renderAll(true); break;
      case "unalert": S.alerts = S.alerts.filter(w => w !== el.dataset.w); save(); renderAll(true); break;
      case "alertdesk": setDesktop(!S.alertDesktop).then(() => renderView(true)); break;
      case "follow": toggleFollow(el.dataset.id); rerenderReader(); if (st.view === "settings") renderView(true); break;
      case "skip": $("#view").focus(); break;
      case "unfollowgone": unfollowMany(el.dataset.ids.split(",")); renderRail(); renderView(true); break;
      case "unfollow": toggleFollow(el.dataset.id); renderRail(); renderView(true); hideTip(); break;
      case "fstory": markSeen(el.dataset.id); selectStory(el.dataset.id); break;
      case "mutestory": case "unmutestory": toggleMuteStory(el.dataset.id); renderAll(true); break;
      case "pstage": st.pStage = val; paintDetail(); $(`[data-act="pstage"][data-val="${val}"]`)?.focus({ preventScroll: true }); break;
      case "srv": serverAction(el.dataset.s, el.dataset.a); break;
      case "srvgo": serverAction(el.dataset.s, el.dataset.a, true); break;
      case "srvcheck": loadServers(true); break;
      case "apiedit": editApi(); break;
      case "apisave": saveApi(); break;
      case "apitoken": toggleApiToken(el); break;
      case "srvnew": startNewOnly(); break;
      case "srvprof": serverProfile(el.dataset.s, el.dataset.p); break;
      case "srvprofgo": serverProfile(el.dataset.s, el.dataset.p, true); break;
      case "srvthink": serverReasoning(el.dataset.on === "true"); break;
      case "srvthinkgo": serverReasoning(el.dataset.on === "true", true); break;
      case "srvlog": toggleLog(el.dataset.s); break;
      case "trial": setTrial(val === "now" ? "now" : null); break;
      case "mfuse": useModel(el.dataset.r, el.dataset.n); break;
      case "mfusego": useModel(el.dataset.r, el.dataset.n, true); break;
      case "mfdel": deleteFile(el.dataset.r, el.dataset.n); break;
      case "mfdelgo": deleteFile(el.dataset.r, el.dataset.n, true); break;
      case "hfclose": closeRepo(el.dataset.r); break;
      case "hfget": download(el.dataset.r, el.dataset.n); break;
      case "dlcancel": cancelDownload(el.dataset.r, el.dataset.n); break;
      case "llaside": chooseSide(el.dataset.p); break;
      case "llalook": lookForBuilds(); break;
      case "llaget": install(el.dataset.p, el.dataset.b); break;
      case "llacancel": cancelInstall(el.dataset.b); break;
      case "llause": useBuild(el.dataset.p, el.dataset.b); break;
      case "llausego": useBuild(el.dataset.p, el.dataset.b, true); break;
      case "lladel": removeBuild(el.dataset.p, el.dataset.b); break;
      case "lladelgo": removeBuild(el.dataset.p, el.dataset.b, true); break;
      case "testconn": st.conn = "…"; renderView(true); refreshLLM().then(l => { const c = l.chat || {}, e = l.embed || {}; st.conn = c.ok ? `OK · ${c.model || "model"} loaded · n_ctx ${c.n_ctx ?? "?"} · ${Math.round(c.latency_ms ?? 0)} ms${e.ok ? ` · embed ${e.model || "ok"}` : ` · embed server ${e.state || "down"}`}` : `Chat server ${c.state || "down"}${c.error ? ` · ${c.error}` : ""}`; st.connOk = !!c.ok; if (st.view === "settings") renderView(true); }); break;
      case "reset": confirmReset(); break;
      case "resetgo": {
        modal.close();
        const zone = S.displayTz;
        resetSettings(); applySettings(); renderAll(true);
        syncDerived().then(saved => {
          if (!saved) return;
          if (S.displayTz !== zone) { reloadHere("Settings reset", "refresh"); return; }  // every time on the page changes
          loadServers(); loadBackups(); renderAll(true); toast("slate", "refresh", "Settings reset");
        });
        break;
      }
    }
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Enter" && e.target.matches?.(".row.folder")) { e.target.click(); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); modal.open ? modal.close() : openPalette(); return; }
    if (modal.open && modal.classList.contains("palette")) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); palMove(e.key === "ArrowDown" ? 1 : -1); }
      else if (e.key === "Enter") { e.preventDefault(); palGo(palSel); }
      return;
    }
    if (e.target.matches?.('.set-tabs [role="tab"], .ap-tabs [role="tab"]') && ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(e.key)) {
      e.preventDefault();
      const tabs = [...e.target.parentNode.children], i = tabs.indexOf(e.target);
      tabs[e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (i + (e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1) + tabs.length) % tabs.length].click();
      return;
    }
    if (modal.open || /input|textarea|select/i.test(e.target.tagName)) return;
    if (e.key === "/") { e.preventDefault(); openPalette(); }
    if (e.key === "[") { S.sideCollapsed = !S.sideCollapsed; save(); renderRail(); renderSide(); }
    if (st.view === "digest" && (e.key === "j" || e.key === "k")) {
      const list = shownStories(), i = list.findIndex(s => s.id === st.sel);
      const nx = list[Math.max(0, Math.min(list.length - 1, i + (e.key === "j" ? 1 : -1)))];
      if (nx) { selectStory(nx.id); $(`.s-card[data-sid="${nx.id}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    }
  });
  document.addEventListener("input", e => {
    const el = e.target;
    if (el.id === "setSearch") { filterSettings(el.value); return; }
    if (el.id === "hlSearch") { st.hlQ = el.value; $("#hlResults").innerHTML = headlineResults(); observePreviews(); return; }
    if (el.id === "palIn") { palSearch(el.value); return; }
    if (el.id.startsWith("hfRepo-")) { st.hfRepo = { ...st.hfRepo, [el.id.slice(7)]: el.value }; return; }
    if (el.id === "furlIn") {
      const changed = el.value.trim() !== el.dataset.was;
      st.urlDraft = changed ? { fid: el.form.dataset.f, url: el.value } : null;
      el.form.querySelector(".btn").hidden = !changed;
      return;
    }
    const k = el.dataset?.set; if (!k) return;
    S[k] = el.type === "range" || typeof DEFAULTS[k] === "number" ? +el.value : el.value;
    if (el.closest(".ap-controls")) { commitAppearance(k); return; }
    if (el.type === "range") el.style.setProperty("--p", rangeFill(+el.value, +el.min, +el.max));
    applySettings();
    const out = $(`[data-out="${k}"]`); if (out && SHOW[k]) out.textContent = SHOW[k](S[k]);
    save();
    paintModel();
    if (["cap", "model"].includes(k)) renderStrip();
    if (k === "minSources") renderRail();  // its unread count
  });
  document.addEventListener("change", e => {
    const el = e.target;
    if (el.matches?.("[data-scope-select]")) setScope(el.value);
    else if (el.id === "setJump") jumpTo(el.value);
    else if (el.dataset?.setting) {
      const key = el.dataset.setting;
      // a time the copy schedule cannot use is put back, not sent (the server would refuse the whole save)
      if (key === "backupAt" && !/^([01]\d|2[0-3]):[0-5]\d$/.test(el.value)) { el.value = S[key]; toast("amber", "alert", "Enter a time as HH:MM, 24 hours."); return; }
      if (key === "backupKeep") {   // any whole number of copies, 1 to 365
        const n = Number(el.value);
        if (!Number.isInteger(n) || n < 1 || n > 365) { el.value = [7, 14, 30, 90].includes(+S[key]) ? "" : S[key]; toast("amber", "alert", "Keep a whole number of copies from 1 to 365."); return; }
        S[key] = n;
      } else S[key] = el.value;
      save();
      flushSettings().then(ok => { if (ok && key === "displayTz") location.reload(); else if (ok) loadBackups(); });
    }
    else if (el.dataset?.coverage) {
      const key = el.dataset.coverage;
      S[key] = key === "coverageMinSources" ? +el.value : el.value;
      save(); redrawCoverage(`[data-coverage="${key}"]`);
    }
    else if (el.name === "coverage-source") $("#cg-source-note").textContent = "";
    else if (el.dataset?.fname) renameFolder(el);
    else if (el.dataset?.srcpick) { el.checked ? st.srcPick.add(el.dataset.srcpick) : st.srcPick.delete(el.dataset.srcpick); paintPick(); }
    else if (el.id === "srcAll") { document.querySelectorAll("[data-srcpick]").forEach(i => { i.checked = el.checked; el.checked ? st.srcPick.add(i.dataset.srcpick) : st.srcPick.delete(i.dataset.srcpick); }); paintPick(); }
    else if (el.id === "srcTo") { st.srcTo = el.value; paintPick(); }
    else if (el.dataset?.frule) { const [fid, k] = el.dataset.frule.split(":"); S.folderRules[fid] = { ...(S.folderRules[fid] || {}), [k]: el.value }; if (!el.value) delete S.folderRules[fid][k]; save(); syncDerived().then(renderStrip); }
    else if (el.dataset?.fcfg) { const [fid, k] = el.dataset.fcfg.split(":"); setCfg(fid, k, el.value); }
    else if (el.dataset?.fmeta) { const [fid, k] = el.dataset.fmeta.split(":"); FD[fid][k] = k === "country" ? el.value.toUpperCase() : k === "type" ? sameType(el.value) : el.value; el.value = FD[fid][k]; patchFeed(fid, { [k]: FD[fid][k] }).then(() => { if (k === "folder") return refresh(); renderSide(); if (st.view === "sources" || st.view === "settings") renderView(true); }).catch(err => toast("rose", "alert", err.message)); renderSide(); if (st.view === "sources" || st.view === "settings") renderView(true); }
    else if (el.dataset?.cmp) { const [sid, side] = el.dataset.cmp.split(":"), other = $(`[data-cmp="${sid}:${side === "a" ? "b" : "a"}"]`).value; side === "a" ? openCompare(sid, el.value, other === el.value ? null : other) : openCompare(sid, other, el.value); }
    else if (el.id === "opmlIn" && el.files[0]) { el.files[0].text().then(importOPML); el.value = ""; }
    else if (el.id === "restoreIn" && el.files[0]) { previewRestore(el.files[0]); el.value = ""; }
    else if (el.id === "rsSettings") paintRestore();
    else if (el.id === "trialSince" && el.value) setTrial(fromZoneInput(el.value));
  });
  document.addEventListener("keydown", e => {
    const el = e.target;
    if (e.key !== "Enter" || !el.matches?.("#muteIn, #alertIn, [data-tagin]")) return;
    const w = el.value.trim(); if (!w) return;
    e.preventDefault();
    if (el.id === "alertIn") { if (!S.alerts.includes(w)) S.alerts.push(w); save(); checkAlerts(true); renderAll(true); setTimeout(() => $("#alertIn")?.focus(), 0); toast("amber", "bell", `Watching for “${w}”`); }
    else if (el.id === "muteIn") { if (!S.mute.includes(w)) S.mute.push(w); save(); renderView(true); setTimeout(() => $("#muteIn")?.focus(), 0); toast("slate", "mute", `Muted “${w}” · stories collapse, counts don't change`); }
    else { const fid = el.dataset.tagin, c = cfgOf(fid); if (!c.tags.includes(w)) setCfg(fid, "tags", [...c.tags, w]); openFeed(fid); setTimeout(() => $(`[data-tagin="${fid}"]`)?.focus(), 0); }
  }, true);
  // Enter in the one-field folder form would otherwise load a new page
  document.addEventListener("submit", e => {
    if (e.target.id === "folderForm") { e.preventDefault(); saveFolder(); }
    else if (e.target.id === "apiForm") { e.preventDefault(); saveApi(); }
    else if (e.target.id === "furlForm") { e.preventDefault(); saveFeedURL(e.target); }
    else if (e.target.id.startsWith("hfForm-")) { e.preventDefault(); listRepo(e.target.dataset.r); }
  });
  modal.addEventListener("close", () => { if (!modal.open) modal.className = "modal"; });   // a modal reopened before this event fires keeps its classes
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => { if (S.theme === "system") { applySettings(); renderRail(); } });
}
