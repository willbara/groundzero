// Boot: load the snapshot from the server, then run what the demo ran at load, in the same order.
import { bindActions } from "./actions.js";
import { api } from "./api.js";
import { grain } from "./grain.js";
import { renderAll, renderTop } from "./render/chrome.js";
import { startRun } from "./render/pipeline.js";
import { applySettings } from "./render/settings.js";
import { init, nowMin, st } from "./state.js";
import { bindUI } from "./ui.js";
import { nextWire } from "./wire.js";

init(await api.get("/api/state"));
bindUI();
bindActions();

let lastHour = Math.floor(nowMin() / 60);
setInterval(() => {
  const h = Math.floor(nowMin() / 60);
  if (h !== lastHour) { lastHour = h; startRun(); } else if (!st.run.active) renderTop();
}, 15000);

applySettings();
grain.build(); grain.start();
renderAll();
setTimeout(nextWire, 5000);
