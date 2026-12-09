
export const $ = (s, r = document) => r.querySelector(s);
export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const pad2 = n => String(n).padStart(2, "0");
export const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
export const safeHref = u => /^https?:\/\//i.test(String(u ?? "").trim()) ? String(u).trim() : null;
// The only source icons the page loads: those shipped with the app, and its fetched copies.
export const ownIcon = u => /^(icons\/[^\/\\?#]+\.png|api\/icons\/[0-9a-f]{32}\.png)$/.test(String(u ?? "")) ? u : null;
// The only article pictures the page loads: the app's own copies.
export const ownImage = u => /^api\/images\/[0-9a-f]{32}\.jpg$/.test(String(u ?? "")) ? u : null;
export const pct = (a, b) => b ? Math.round(a / b * 100) : 0;

/* ── icons ── */
export const ICONS = {
  more: '<circle class="fill" cx="5.5" cy="12" r="1.6"/><circle class="fill" cx="12" cy="12" r="1.6"/><circle class="fill" cx="18.5" cy="12" r="1.6"/>',
  logo: '<path d="M5.5 2.5h9l4 4v15h-13z"/><path d="M14.5 2.5v4h4"/><ellipse cx="12" cy="13.6" rx="3.1" ry="4.4"/><path d="M13.3 11.2 10.7 16"/>',
  flame: '<path d="M12 3s4.5 4.2 4.5 9.2a4.5 4.5 0 0 1-9 0c0-2.2 1.2-3.6 2.4-4.7.1 1.6.8 2.7 1.9 3.1C11 8.4 11.4 5.6 12 3z"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7.5a4 4 0 0 1 8 0V11"/>',
  terminal: '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="m7 9.5 3 2.5-3 2.5"/><path d="M12.5 15h4.5"/>',
  bookmark: '<path d="M7 3.5h10a1 1 0 0 1 1 1V21l-6-4-6 4V4.5a1 1 0 0 1 1-1z"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  book: '<path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H11v16H5.5A1.5 1.5 0 0 1 4 18.5z"/><path d="M20 5.5A1.5 1.5 0 0 0 18.5 4H13v16h5.5a1.5 1.5 0 0 0 1.5-1.5z"/>',
  columns: '<rect x="3.5" y="4" width="7" height="16" rx="1.5"/><rect x="13.5" y="4" width="7" height="16" rx="1.5"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6A1.5 1.5 0 0 0 14 4.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
  mute: '<path d="M4 9.5h3.5L12 5.5v13L7.5 14.5H4z"/><path d="m16 9.5 5 5M21 9.5l-5 5"/>',
  download: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>',
  upload: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M5 19.5h14"/>',
  sidebar: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9.5 4.5v15"/>',
  home: '<path d="M4 11 12 4l8 7"/><path d="M6 9.5V20h12V9.5"/><path d="M10 20v-5h4v5"/>',
  digest: '<path d="M4 5h13v14H6a2 2 0 0 1-2-2z"/><path d="M17 9h3v8a2 2 0 0 1-2 2"/><path d="M7.5 9h6M7.5 12.5h6M7.5 16h4"/>',
  blind: '<path d="M3 3l18 18"/><path d="M10.6 5.1A10 10 0 0 1 12 5c5 0 9 5 9 7a9.6 9.6 0 0 1-2.3 3.3M6.6 6.6C4.3 8 3 10.4 3 12c0 2 4 7 9 7a9.5 9.5 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  grid: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
  grip: '<circle class="fill" cx="9" cy="6" r="1.4"/><circle class="fill" cx="15" cy="6" r="1.4"/><circle class="fill" cx="9" cy="12" r="1.4"/><circle class="fill" cx="15" cy="12" r="1.4"/><circle class="fill" cx="9" cy="18" r="1.4"/><circle class="fill" cx="15" cy="18" r="1.4"/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.7"/><path d="M20.5 15.5l-4.5-4.5-8.5 8.5"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11"/><circle class="fill" cx="4.8" cy="6" r="1.2"/><circle class="fill" cx="4.8" cy="12" r="1.2"/><circle class="fill" cx="4.8" cy="18" r="1.2"/>',
  rss: '<path d="M5 11a8 8 0 0 1 8 8M5 5a14 14 0 0 1 14 14"/><circle class="fill" cx="6" cy="18" r="1.4"/>',
  pipeline: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  settings: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  play: '<path d="M7 4.5v15l12-7.5z"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  filter: '<path d="M4 5h16l-6 7.5V19l-4-2v-4.5z"/>',
  follow: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/><path d="M12 8v5M9.5 10.5h5"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.5-4.5L4 8.5M4 4v4.5h4.5M4 13a8 8 0 0 0 14.5 4.5l1.5-2M20 20v-4.5h-4.5"/>',
  shuffle: '<path d="M3 6h3c4.5 0 6.5 12 11 12h4m-4-4 4 4-4 4M3 18h3c1.4 0 2.6-1.3 3.6-3m4.8-6c1-1.7 2.2-3 3.6-3h3m-4-4 4 4-4 4"/>',
  ext: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  trash: '<path d="M4.5 7h15M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2M6.5 7l1 12a1.5 1.5 0 0 0 1.5 1.4h6a1.5 1.5 0 0 0 1.5-1.4l1-12M10 11v5.5M14 11v5.5"/>',
  alert: '<path d="M12 3.5 2.5 20h19z"/><path d="M12 10v4.5M12 17.2h.01"/>',
  chevR: '<path d="m9 6 6 6-6 6"/>',
  chevD: '<path d="m6 9 6 6 6-6"/>',
  back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9.5 9.5h5v5h-5zM9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5"/>',
  sort: '<path d="M7 4v16M3.5 16.5 7 20l3.5-3.5M17 20V4m-3.5 3.5L17 4l3.5 3.5"/>',
  bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  neq: '<path d="M5 9h14M5 15h14M16 4.5 8 19.5"/>',
  user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c1-3.5 3.8-5.5 7-5.5s6 2 7 5.5"/>',
  users: '<circle cx="9" cy="8" r="3.2"/><path d="M3 19.5c.8-3 3.2-5 6-5s5.2 2 6 5"/><path d="M15.5 4.8a3.2 3.2 0 0 1 0 6.4M17.5 14.6c1.8.6 3 2.4 3.5 4.9"/>',
  msg: '<path d="M4 5h16v11H9l-5 4z"/>',
  type: '<path d="M5 6.5v-2h14v2M12 4.5v15M9 19.5h6"/>',
  trend: '<path d="m3 17 6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
  zap: '<path d="M13 2.5 4.5 13.5H12l-1 8 8.5-11H12z"/>',
  shield: '<path d="M12 3 5 6v5.5c0 4.5 3 7.8 7 9.5 4-1.7 7-5 7-9.5V6z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
  radio: '<circle cx="12" cy="12" r="2"/><path d="M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8"/>',
  hash: '<path d="M5 9h14M5 15h14M10 4 8 20M16 4l-2 16"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  eye: '<path d="M3 12c0-2 4-7 9-7s9 5 9 7-4 7-9 7-9-5-9-7z"/><circle cx="12" cy="12" r="3"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
  server: '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/><path d="M8 7.5h.01M8 16.5h.01"/>',
  monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  folder: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
  stack: '<rect x="4" y="4" width="16" height="5" rx="1.5"/><rect x="4" y="11" width="16" height="4" rx="1.5"/><rect x="4" y="17" width="16" height="3" rx="1.5"/>',
};
// DOM rectangles and pointer coordinates are in viewport pixels, not locally zoomed CSS pixels.
export const cssZoom = el => el.currentCSSZoom || parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
export const I = (n, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;
export const hashStr = s => { let h = 2166136261; for (const c of String(s)) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; };
export const srand = key => { let t = hashStr(key) + 0x6D2B79F5; t = Math.imul(t ^ t >>> 15, t | 1); t ^= t + Math.imul(t ^ t >>> 7, t | 61); return ((t ^ t >>> 14) >>> 0) / 4294967296; };

/* ── time (every displayed value is whole minutes) ── */
export const toMin = t => { const [h, m] = t.split(":").map(Number); return h * 60 + m; };
// state.js fills this in: m is minutes since `origin` (negative before it), shown in the server's time zone.
export const CLOCK = { origin: 0, tz: "UTC", now: () => 0, h12: () => false };
let dtf = null, dtfZone = "";
const wall = m => {
  if (dtfZone !== CLOCK.tz) { dtfZone = CLOCK.tz; dtf = new Intl.DateTimeFormat("en-US", { timeZone: dtfZone, hourCycle: "h23", weekday: "short", month: "short", year: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }); }
  const p = Object.fromEntries(dtf.formatToParts(new Date(CLOCK.origin + Math.floor(m) * 60000)).map(x => [x.type, x.value]));
  return { ...p, h: +p.hour, day0: Date.parse(`${p.month} ${p.day} ${p.year} UTC`) / 864e5 };
};
const hm = w => CLOCK.h12() ? `${w.h % 12 || 12}:${w.minute} ${w.h < 12 ? "AM" : "PM"}` : `${pad2(w.h)}:${w.minute}`;
export const fmtTime = m => hm(wall(m));
// A time that isn't today says which day: the weekday within a week, else the date.
export const fmt = m => {
  const w = wall(m), ago = Math.abs(wall(CLOCK.now()).day0 - w.day0);
  return ago === 0 ? hm(w) : `${ago < 7 ? w.weekday : `${w.month} ${w.day}`} ${hm(w)}`;
};
// Chart axis ticks: the day at midnight, the hour otherwise.
export const fmtTick = m => {
  const w = wall(m);
  if (w.h === 0 && w.minute === "00") return w.weekday;
  return CLOCK.h12() && w.minute === "00" ? `${w.h % 12 || 12} ${w.h < 12 ? "AM" : "PM"}` : hm(w);
};
export const span = m => { m = Math.max(0, Math.round(m)); return m >= 60 ? `${Math.floor(m / 60)}h ${pad2(m % 60)}m` : `${m}m`; };
export const durStr = sec => { sec = Math.round(sec); return sec >= 60 ? `${Math.floor(sec / 60)}m ${pad2(sec % 60)}s` : `${sec}s`; };
