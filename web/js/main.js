// Boot: load the snapshot from the server, render, then follow live events.
import { bindActions } from "./actions.js";
import { api } from "./api.js";
import { grain } from "./grain.js";
import { checkAlerts } from "./alerts.js";
import { connect, takeReload } from "./live.js";
import { applyAddress, bindAddress } from "./nav.js";
import { renderAll, renderStrip, renderTop } from "./render/chrome.js";
import { refreshLLM } from "./render/pipeline.js";
import { applySettings } from "./render/settings.js";
import { STATE_URL, init, recoverSettings, st } from "./state.js";
import { bindUI, toast } from "./ui.js";
import { $ } from "./util.js";

await recoverSettings();
init(await api.get(STATE_URL));
bindUI();
bindActions();
bindAddress();
setInterval(() => { if (!st.run.active) renderTop(); }, 15000);   // the header clock

applySettings();
grain.build(); grain.start();
applyAddress();   // where the address bar says the reader was: view, scope, Settings tab, story
const back = takeReload();
if (back) Object.assign(st, { view: back.view, setTab: back.tab || st.setTab, folderSel: back.folder });
renderAll();
if (back) { $("#view").scrollTop = back.y; if (back.note) toast("slate", back.icon || "trash", back.note); }
connect();
checkAlerts();   // stories that matched a watch word, or followed stories that moved on, since the last visit
refreshLLM().then(() => { renderTop(); renderStrip(); });   // the model the server reports, for the strip and header
