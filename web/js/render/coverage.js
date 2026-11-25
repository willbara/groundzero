// Split mechanically from demo/app.js. Behaviour unchanged.
import { fav, feedTip, noData, seg, short } from "./common.js";
import { FD, S, feedsIn, multi, scopeFolders, scopeOf, st, stories, toneOf, typesIn } from "../state.js";
import { tip } from "../ui.js";
import { I, esc, fmt, span } from "../util.js";

/* ── coverage grid ── */
export function viewCoverage() {
  const { k, id } = scopeOf();
  return `<div class="toolbar">${seg("cgn", st.cgN, [[8, "Top 8"], [12, "Top 12"], ["all", `All ${S.minSources}+`]])}${k === "feed" ? `<span class="tag">Highlighting ${esc(FD[id].name)}</span>` : ""}</div>`
    + scopeFolders().map(fo => {
      let cols = multi(fo.id); if (st.cgN !== "all") cols = cols.slice(0, st.cgN);
      const tone = toneOf(fo.id);
      const rows = typesIn(fo.id).map(t => `<tr><td colspan="${cols.length + 2}" class="tag" style="padding:14px 0 3px;color:var(--tone-ink)">${esc(t)}</td></tr>` + feedsIn(fo.id).filter(f => f.type === t).map(f => {
        const n = cols.filter(s => s.feeds.has(f.id)).length, hl = k === "feed" && id === f.id;
        return `<tr><th class="rowh" scope="row" data-tip="${esc(`<b>${esc(f.name)}</b>`)}"><div style="${hl ? "color:var(--tone-ink);font-weight:600" : ""}">${fav(f.id, "sm")}<span>${esc(short(f.name))}</span>${noData(f) ? `<span class="dot ${f.health}" style="width:6px;height:6px"></span>` : ""}</div></th>${cols.map(s => {
          const on = s.feeds.has(f.id);
          return `<td class="c${on ? " on" : noData(f) ? " nd" : ""}${on && s.arts[0].f === f.id ? " first" : ""}" data-tip="${feedTip(f, s)}"></td>`;
        }).join("")}<td class="tot">${n}/${cols.length}</td></tr>`;
      }).join("")).join("");
      return `<section class="panel t-${tone}" style="margin-bottom:16px"><header><h3>${I("folder")}${esc(fo.name)}</h3><span class="pmeta" style="margin-left:0">${feedsIn(fo.id).length} sources × ${cols.length} stories</span>
          <div class="legend" style="margin:0 0 0 auto"><span><i class="ring"></i>first to report</span><span><i></i>covered</span><span><i class="off"></i>not covered</span><span><i class="nd"></i>no data</span></div></header>
        ${cols.length ? `<div class="cg-wrap"><table class="cg" style="min-width:calc(var(--rh) + 56px + ${cols.length} * 104px)"><colgroup><col class="rh">${cols.map(() => "<col>").join("")}<col class="tt"></colgroup>
          <thead><tr><th></th>${cols.map((s, i) => `<th class="colh" scope="col"><button data-act="story" data-id="${s.id}" data-tip="${esc(`<b>${esc(s.title)}</b><span class='m'>${s.feeds.size} sources · first ${fmt(s.first)}</span>`)}"><b>#${i + 1} · ${s.feeds.size}</b>${esc(s.title)}</button></th>`).join("")}<th></th></tr></thead><tbody>${rows}</tbody></table></div>` : `<div class="empty">No multi-source stories yet.</div>`}
      </section>`;
    }).join("");
}
