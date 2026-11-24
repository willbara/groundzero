// Split mechanically from demo/app.js. Behaviour unchanged.
import { $ } from "./util.js";

/* ── film grain ── */
export const grain = (() => {
  const cv = $("#grain"), ctx = cv.getContext("2d"), CELLS = 128, FRAMES = 6;
  let frames = [], last = -1, timer = 0;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  function build() {
    cv.width = Math.max(1, innerWidth); cv.height = Math.max(1, innerHeight);
    const light = document.documentElement.dataset.theme === "light";
    frames = Array.from({ length: FRAMES }, () => {
      const t = document.createElement("canvas"); t.width = t.height = CELLS;
      const c = t.getContext("2d"), img = c.createImageData(CELLS, CELLS);
      for (let i = 0; i < img.data.length; i += 4) { const r = Math.random() ** 1.6 * 255, v = light ? 255 - r : r; img.data[i] = img.data[i + 1] = img.data[i + 2] = v; img.data[i + 3] = 255; }
      c.putImageData(img, 0, 0); return ctx.createPattern(t, "repeat");
    });
    draw();
  }
  function draw() {
    let i; do i = Math.floor(Math.random() * FRAMES); while (i === last);
    last = i;
    const ox = Math.floor(Math.random() * CELLS), oy = Math.floor(Math.random() * CELLS);
    ctx.setTransform(1, 0, 0, 1, -ox, -oy); ctx.fillStyle = frames[i]; ctx.fillRect(ox, oy, cv.width, cv.height);
  }
  function start() { clearInterval(timer); if (!reduce.matches) timer = setInterval(() => { if (!document.hidden) draw(); }, 100); }
  addEventListener("resize", () => { clearTimeout(build.t); build.t = setTimeout(build, 150); });
  return { build, start };
})();
