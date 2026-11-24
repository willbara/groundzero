/*
 * Groundzero interface demo. No build step and no dependencies; open index.html.
 *
 * Data: real RSS items from the 26 feeds in your reader (23 Nov 2026), see data.js.
 * The demo clock starts at 17:15 CST. Items published after that are held back and
 * arrive on the wire one by one, clustering into stories inside their own folder.
 * "Run now" plays a pipeline run at demo speed.
 */
(() => {
  "use strict";
  const D = window.GZ_DATA;
  const $ = (s, r = document) => r.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const pad2 = n => String(n).padStart(2, "0");
  const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
  const pct = (a, b) => b ? Math.round(a / b * 100) : 0;

  /* ── icons ── */
  const ICONS = {
    logo: '<path d="M5.5 2.5h9l4 4v15h-13z"/><path d="M14.5 2.5v4h4"/><ellipse cx="12" cy="13.6" rx="3.1" ry="4.4"/><path d="M13.3 11.2 10.7 16"/>',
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
    list: '<path d="M9 6h11M9 12h11M9 18h11"/><circle class="fill" cx="4.8" cy="6" r="1.2"/><circle class="fill" cx="4.8" cy="12" r="1.2"/><circle class="fill" cx="4.8" cy="18" r="1.2"/>',
    rss: '<path d="M5 11a8 8 0 0 1 8 8M5 5a14 14 0 0 1 14 14"/><circle class="fill" cx="6" cy="18" r="1.4"/>',
    pipeline: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    settings: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    play: '<path d="M7 4.5v15l12-7.5z"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.5-4.5L4 8.5M4 4v4.5h4.5M4 13a8 8 0 0 0 14.5 4.5l1.5-2M20 20v-4.5h-4.5"/>',
    ext: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    alert: '<path d="M12 3.5 2.5 20h19z"/><path d="M12 10v4.5M12 17.2h.01"/>',
    chevR: '<path d="m9 6 6 6-6 6"/>',
    chevD: '<path d="m6 9 6 6 6-6"/>',
    back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9.5 9.5h5v5h-5zM9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5"/>',
    bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
    neq: '<path d="M5 9h14M5 15h14M16 4.5 8 19.5"/>',
    user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c1-3.5 3.8-5.5 7-5.5s6 2 7 5.5"/>',
    users: '<circle cx="9" cy="8" r="3.2"/><path d="M3 19.5c.8-3 3.2-5 6-5s5.2 2 6 5"/><path d="M15.5 4.8a3.2 3.2 0 0 1 0 6.4M17.5 14.6c1.8.6 3 2.4 3.5 4.9"/>',
    msg: '<path d="M4 5h16v11H9l-5 4z"/>',
    type: '<path d="M5 6.5v-2h14v2M12 4.5v15M9 19.5h6"/>',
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
  const I = (n, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ""}</svg>`;
  const hashStr = s => { let h = 2166136261; for (const c of String(s)) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; };
  const srand = key => { let t = hashStr(key) + 0x6D2B79F5; t = Math.imul(t ^ t >>> 15, t | 1); t ^= t + Math.imul(t ^ t >>> 7, t | 61); return ((t ^ t >>> 14) >>> 0) / 4294967296; };

  /* ── settings ── */
  const DEFAULTS = {
    theme: "dark", hue: 32, sat: 92, grain: 0.08, glow: 1,
    provider: "local", ollamaUrl: "http://example.lan:11434", model: "qwen3:4b", numCtx: 2048, trunc: 1000,
    apiProvider: "Anthropic", apiBase: "https://api.anthropic.com", apiKey: "", apiModel: "claude-haiku-5-5",
    cutoff: 3, cap: 10, v: 2, gate: "normalized", showDropped: true,
    window: 72, sim: 0.78, embedder: "multilingual-e5-small", sanity: true, perFolder: true,
    reader: "Miniflux", readerUrl: "http://miniflux.lan:8080", fulltext: "reader", schedule: "Hourly", ntfy: "gz-digest",
    folderTones: {}, folderRules: {}, feedCfg: {}, mute: [],
    sideCollapsed: false, syncRead: true, syncStars: true, ntfyChanges: true,
  };
  const S = structuredClone(DEFAULTS);
  try { Object.assign(S, JSON.parse(localStorage.getItem("gz-settings") || "{}")); } catch { /* private mode */ }
  ["folderTones", "folderRules", "feedCfg"].forEach(k => { if (!S[k] || typeof S[k] !== "object" || Array.isArray(S[k])) S[k] = {}; });
  if (!Array.isArray(S.mute)) S.mute = [];
  if (S.v !== 2) { S.cutoff = 3; S.v = 2; }   // cutoff now counts independent sources
  const save = () => { try { localStorage.setItem("gz-settings", JSON.stringify(S)); } catch { /* ignore */ } };

  /* ── time (every displayed value is whole minutes) ── */
  const toMin = t => { const [h, m] = t.split(":").map(Number); return h * 60 + m; };
  const fmt = m => { m = Math.floor(m); return `${pad2(Math.floor(m / 60) % 24)}:${pad2(m % 60)}`; };
  const span = m => { m = Math.max(0, Math.round(m)); return m >= 60 ? `${Math.floor(m / 60)}h ${pad2(m % 60)}m` : `${m}m`; };
  const durStr = sec => { sec = Math.round(sec); return sec >= 60 ? `${Math.floor(sec / 60)}m ${pad2(sec % 60)}s` : `${sec}s`; };
  const T0 = performance.now(), NOW0 = toMin(D.now);
  let clockOff = 0;
  const nowMin = () => NOW0 + clockOff + (performance.now() - T0) / 60000;

  /* ── model ── */
  const FOLDERS = D.folders, FM = {};
  FOLDERS.forEach(f => { FM[f.id] = f; f.open = true; });
  const FEEDS = D.feeds, FD = {};
  FEEDS.forEach((f, i) => { f.idx = i; f.paused = false; FD[f.id] = f; });
  const toneOf = folder => S.folderTones[folder] || FM[folder]?.tone || "sky";
  const feedsIn = folder => FEEDS.filter(f => f.folder === folder);
  const typesIn = folder => [...new Set(feedsIn(folder).map(f => f.type))];
  const orderedFeeds = folder => { const t = typesIn(folder); return feedsIn(folder).sort((a, b) => t.indexOf(a.type) - t.indexOf(b.type) || a.idx - b.idx); };

  const stories = [], SM = {}, articles = [], held = [];
  function mkStory(id, folder, topic, facts) {
    const s = { id, folder, topic, facts, arts: [], feeds: new Set(), first: 1e9, last: 0, extracted: false, live: 0, tier: "C" };
    stories.push(s); SM[id] = s; return s;
  }
  function place(a) {
    let s = a.s && SM[a.s];
    if (!s) s = mkStory("x" + a.id, FD[a.f].folder, null, null);
    a.story = s.id;
    s.arts.push(a); articles.push(a); s.feeds.add(a.f);
    s.first = Math.min(s.first, a.time); s.last = Math.max(s.last, a.time);
    return s;
  }
  D.stories.forEach(r => mkStory(r.id, r.folder, r.topic, r.facts || null));
  D.articles.forEach(a => { a.time = toMin(a.t); });
  [...D.articles].sort((a, b) => a.time - b.time).forEach(a => { if (a.time > NOW0) held.push(a); else place(a); });
  (D.edits || []).forEach(e => held.push({ edit: e, time: toMin(e.seen) }));

  // Headline nearest the cluster centroid, approximated by word overlap with the other headlines.
  const STOP = new Set("the a an of in on at to for and or as is are was be by with from after before over into its it this that his her their says say said what how why who will has have not new more than just".split(" "));
  const words = h => new Set((h.toLowerCase().match(/[a-z0-9][a-z0-9'’]+/g) || []).map(w => w.replace(/['’]s$/, "")).filter(w => w.length > 2 && !STOP.has(w)));
  function setTitle(s) {
    if (!s.arts.length) return;
    const ws = s.arts.map(a => words(a.h));
    let best = 0, bestScore = -1;
    s.arts.forEach((a, i) => {
      let sc = 0; ws.forEach((w, j) => { if (j !== i) w.forEach(x => { if (ws[i].has(x)) sc++; }); });
      sc /= Math.sqrt(Math.max(1, ws[i].size));
      if (sc > bestScore) { best = i; bestScore = sc; }
    });
    s.lead = s.arts[best]; s.title = s.lead.h;
    s.img = s.lead.img || s.arts.find(a => a.img)?.img || null;
  }
  stories.forEach(setTitle);
  const live = () => stories.filter(s => s.arts.length);

  /* ── independent sources: a syndicated copy counts once (no LLM; word-trigram overlap) ── */
  const tri = t => { const w = String(t || "").toLowerCase().match(/[a-z0-9]+/g) || [], o = new Set(); for (let i = 0; i + 2 < w.length; i++) o.add(w[i] + " " + w[i + 1] + " " + w[i + 2]); return o; };
  const overlap = (A, B) => { if (!A.size || !B.size) return 0; let n = 0; A.forEach(x => { if (B.has(x)) n++; }); return n / Math.min(A.size, B.size); };
  const isCopy = (a, b) => { const h = overlap(tri(a.h), tri(b.h)), t = overlap(tri(a.h + " " + a.text), tri(b.h + " " + b.text)); return (h >= 0.9 && t >= 0.35) || t >= 0.6; };
  function sourcesOf(s) {
    const key = s.arts.length + ":" + s.arts.reduce((n, a) => n + a.h.length + a.text.length, 0);
    if (s._src && s._src.key === key) return s._src;
    const arts = [...s.arts].sort((a, b) => a.time - b.time || a.id - b.id), order = [...new Set(arts.map(a => a.f))], copyOf = {};
    order.forEach((f, i) => {
      const earlier = arts.filter(b => order.indexOf(b.f) < i && !copyOf[b.f]);
      let from = null;
      const all = arts.filter(a => a.f === f).every(a => { const b = earlier.find(b => b.time <= a.time && isCopy(a, b)); if (b) from = b.f; return !!b; });
      if (all && from) copyOf[f] = from;
    });
    order.filter(w => FD[w].type === "Wire").forEach(w => {
      delete copyOf[w];
      const wa = arts.filter(a => a.f === w);
      order.forEach(f => {
        if (f === w || FD[f].type === "Wire") return;
        if (arts.filter(a => a.f === f).every(a => wa.some(b => isCopy(a, b)))) copyOf[f] = w;
      });
      Object.keys(copyOf).forEach(f => { if (copyOf[copyOf[f]] === w) copyOf[f] = w; });
    });
    return (s._src = { key, copyOf, indep: order.length - Object.keys(copyOf).length });
  }
  const indep = s => s.arts.length ? sourcesOf(s).indep : 0;
  const ruleOf = (folder, k) => S.folderRules[folder]?.[k];
  const cutoffOf = folder => +ruleOf(folder, "cutoff") || S.cutoff;
  const modelFor = folder => S.provider === "local" ? (ruleOf(folder, "model") || S.model) : modelName();

  const rankCmp = (a, b) => indep(b) - indep(a) || b.feeds.size - a.feeds.size || a.first - b.first;
  const multi = folder => live().filter(s => indep(s) >= 2 && (!folder || s.folder === folder)).sort(rankCmp);
  const rankOf = s => multi(s.folder).indexOf(s) + 1;
  const llmOn = () => S.provider !== "off";
  function assignTiers() {
    let used = 0;
    stories.forEach(s => { s.tier = indep(s) >= 2 ? "A" : "C"; });
    if (!llmOn()) return;
    live().filter(s => s.facts && indep(s) >= cutoffOf(s.folder)).sort(rankCmp).forEach(s => { if (used < S.cap) { s.tier = "B"; used++; } });
  }
  assignTiers();
  const showFacts = s => !!s.facts && (s.tier === "B" || s.extracted);
  const clusterId = s => "c-" + hashStr(s.id).toString(16).slice(0, 4);

  /* ── the verification gate ── */
  const norm = t => S.gate === "strict" ? t : t.replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/\s+/g, " ").toLowerCase();
  const storedText = (s, fid) => s.arts.filter(a => a.f === fid).map(a => a.h + "\n\n" + a.text).join("\n\n");
  const verify = (s, q) => { const t = storedText(s, q.o); return !!t && norm(t).includes(norm(q.t)); };
  const factRows = s => { const f = s.facts; return [...f.shared, ...f.unique, ...f.claims, ...f.numbers.flatMap(n => n.vals)]; };
  /* ── support check: the quote must exist, carry the fact's numbers, and keep its attribution (no LLM) ── */
  const NUMW = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, twenty: 20, hundred: 100 };
  function numsIn(t, aIsOne) {
    t = String(t).toLowerCase().replace(/(\d),(\d)/g, "$1$2");
    const out = new Set(t.match(/\d+(?:\.\d+)?/g) || []);
    Object.entries(NUMW).forEach(([w, v]) => { if (new RegExp(`\\b${w}\\b`).test(t)) out.add(String(v)); });
    if (aIsOne && /\b(a|an)\b/.test(t)) out.add("1");
    return out;
  }
  const CUE_NEAR = /\b(said|says|say|claim(?:ed|ing|s)?|told|alleg(?:ed|es))\b/i, CUE_SENT = /\baccording to\b/i;
  function around(s, q) {
    const T = storedText(s, q.o), i = T.toLowerCase().indexOf(q.t.toLowerCase());
    if (i < 0) return null;
    const j = i + q.t.length;
    let a = i; while (a > 0 && !/[.!?\n]/.test(T[a - 1])) a--;
    let b = j; while (b < T.length && !/[.!?\n]/.test(T[b])) b++;
    return { sentence: T.slice(a, b + 1).trim(), near: T.slice(Math.max(a, i - 60), Math.min(b, j + 40)) };
  }
  function speaker(sent) {
    const m = sent.match(/according to ((?:[A-Z][\w.’'-]*\s?){1,5})/) || sent.match(/((?:[A-Z][\w.’'-]*\s){1,5})(?:said|says|told)\b/);
    return m ? m[1].trim().replace(/[.,]$/, "") : "Unnamed source";
  }
  function supportCheck(s) {
    const f = s.facts; if (!f || f.checked) return;
    f.checked = true; f.moved = 0;
    f.dropped = f.dropped.map(d => ({ why: "missing", ...d }));
    const keep = (r, kind) => {
      const text = r.t || r.v, ctx = around(s, r.q);
      if (!ctx) { f.dropped.push({ t: text, o: r.q.o, q: r.q, why: "missing", closest: "", sim: 0 }); return false; }
      const have = numsIn(r.q.t, kind === "fig"), miss = [...numsIn(text, kind === "fig")].filter(n => !have.has(n));
      if (miss.length) { f.dropped.push({ t: text, o: r.q.o, q: r.q, why: "numbers", miss, have: [...have] }); return false; }
      if ((kind === "shared" || kind === "unique") && !CUE_NEAR.test(text) && !CUE_SENT.test(text) && (CUE_NEAR.test(ctx.near) || CUE_SENT.test(ctx.sentence))) {
        f.claims.push({ who: speaker(ctx.sentence), t: text, kind: "attributed", o: r.o, q: r.q, moved: kind, sentence: ctx.sentence });
        f.moved++; return false;
      }
      return true;
    };
    f.shared = f.shared.filter(r => keep(r, "shared"));
    f.unique = f.unique.filter(r => keep(r, "unique"));
    f.claims = f.claims.filter(r => r.moved || keep(r, "claim"));
    f.numbers.forEach(n => { n.vals = n.vals.filter(v => keep(v, "fig")); });
    f.numbers = f.numbers.filter(n => n.vals.length >= 2);
  }
  stories.forEach(s => { if (s.facts) supportCheck(s); });
  live().forEach(s => { s._srcPrev = { ...sourcesOf(s).copyOf }; });
  if (window.__probe) window.__GZ = { stories, SM, sourcesOf, indep };
  function factStats(s) {
    if (!showFacts(s)) return { ok: 0, bad: 0, moved: 0, n: 0 };
    let ok = 0;
    factRows(s).forEach(r => { if (verify(s, r.q)) ok += r.o.length; });
    return { ok, bad: s.facts.dropped.length, moved: s.facts.moved || 0, n: factRows(s).length };
  }
  function totals() {
    let ok = 0, bad = 0, moved = 0;
    stories.forEach(s => { const f = factStats(s); ok += f.ok; bad += f.bad; moved += f.moved; });
    return {
      arts: articles.length, stories: live().length, ok, bad, moved,
      copies: live().reduce((n, s) => n + Object.keys(sourcesOf(s).copyOf).length, 0),
      edits: articles.reduce((n, a) => n + (a.edits ? a.edits.length : 0), 0),
      healthy: FEEDS.filter(f => f.health === "ok").length,
      tierB: stories.filter(s => s.tier === "B").length,
      differ: stories.filter(showFacts).reduce((n, s) => n + s.facts.numbers.length, 0),
    };
  }

  /* ── run history (derived from today's data) and benchmark (illustrative) ── */
  const runs = [];
  {
    const t = totals();
    ["17:00", "16:00", "15:00", "14:00", "13:00", "12:00", "11:00", "10:00"].forEach((at, i) => {
      const k = 1 - i * 0.11;
      runs.push({ n: 318 - i, at, status: at === "11:00" ? "warn" : "ok", note: at === "11:00" ? "Ollama timeout on 1 cluster, retried" : "",
        newItems: articles.filter(a => a.time <= toMin(at) && a.time > toMin(at) - 60).length,
        stories: Math.max(1, Math.round(t.stories * k)), tierB: Math.max(1, Math.min(t.tierB, Math.round(t.tierB * k + .4))),
        facts: Math.round(t.ok * k), dropped: i ? Math.round(srand(at) * 2) : t.bad, model: i > 6 ? "gemma3:4b" : "qwen3:4b", prompt: i > 6 ? "v6" : "v7",
        dur: durStr(380 + srand(at + "d") * 400 + (6 - i) * 40) });
    });
  }
  const BENCH = [
    { model: "qwen3:4b", verified: 91, facts: 4.2, sec: 21, ram: 4.1 },
    { model: "gemma3:4b", verified: 87, facts: 3.6, sec: 24, ram: 4.6 },
    { model: "phi4-mini", verified: 84, facts: 4.8, sec: 19, ram: 3.9 },
    { model: "llama3.2:3b", verified: 79, facts: 3.1, sec: 16, ram: 3.2 },
    { model: "qwen3:30b-a3b", verified: 95, facts: 4.6, sec: 34, ram: 19.5 },
  ];

  /* ── ui state ── */
  const st = {
    view: "overview", scope: "all", sel: multi()[0]?.id, tab: "stories", filter: "all", reading: false,
    read: new Set(), open: new Set(), covTab: "sources", gateOpen: false, allHeads: false, distinct: false,
    cgN: 8, ovOpen: new Set(), seenAt: NOW0 - 135, showMuted: false, ftTest: null, hlGroup: "story", hlQ: "", hlQual: "all",
    wire: [], extracting: null, reveal: null, gpu: false,
    run: { active: false, stage: -1, prog: 0 }, log: [],
    lastRun: { n: runs[0].n, at: toMin(runs[0].at), maxArt: Math.max(...articles.map(a => a.id)) }, freshRun: false, conn: null,
  };
  st.read.add(st.sel);
  [...articles].sort((a, b) => b.time - a.time).slice(0, 8).forEach(a => st.wire.push({ a, sim: 0.8 + srand(a.id) * 0.13 }));

  const VIEWS = [
    { id: "overview", name: "Overview", icon: "home", side: true },
    { id: "digest", name: "Daily digest", icon: "digest", side: true },
    { id: "blind", name: "Blindspots", icon: "blind", side: true },
    { id: "coverage", name: "Coverage grid", icon: "grid", side: true },
    { id: "headlines", name: "All headlines", icon: "list", side: true },
    { id: "saved", name: "Saved", icon: "bookmark", side: true },
    { id: "sources", name: "Sources", icon: "rss" },
    { id: "pipeline", name: "Pipeline", icon: "pipeline" },
  ];
  const hasSide = () => !!VIEWS.find(v => v.id === st.view)?.side;

  /* scope from the folder sidebar */
  const scopeOf = () => { const [k, id] = st.scope.split(":"); return { k, id }; };
  function inScope(s) {
    const { k, id } = scopeOf();
    return k === "all" || (k === "folder" && s.folder === id) || (k === "feed" && s.feeds.has(id));
  }
  const scopeFolders = () => { const { k, id } = scopeOf(); return k === "all" ? FOLDERS : k === "folder" ? [FM[id]] : [FM[FD[id].folder]]; };

  /* ── bookmarks: individual RSS entries only, never grouped stories. Kept in this browser. ── */
  let SAVED = [];
  try { SAVED = JSON.parse(localStorage.getItem("gz-saved") || "[]"); } catch { /* private mode */ }
  const persistSaved = () => { try { localStorage.setItem("gz-saved", JSON.stringify(SAVED)); } catch { /* ignore */ } };
  const isSaved = a => SAVED.some(x => x.link === a.link);
  const bmBtn = a => { const on = isSaved(a); return `<button class="bm-btn${on ? " on" : ""}" data-act="bookmark" data-a="${a.id}" aria-pressed="${on}" aria-label="${on ? "Remove bookmark" : "Bookmark"}" data-tip="${esc(`<b>${on ? "Saved" : "Save for later"}</b>`)}">${I("bookmark")}</button>`; };
  function toggleSave(id) {
    const a = articles.find(x => x.id === id);
    if (!a) return false;
    if (isSaved(a)) SAVED = SAVED.filter(x => x.link !== a.link);
    else SAVED.unshift({ link: a.link, h: a.h, img: a.img, f: a.f, t: a.t, q: a.q, text: a.text, savedAt: fmt(nowMin()) });
    persistSaved();
    return isSaved(a);
  }
  const savedInScope = () => { const { k, id } = scopeOf(); return SAVED.filter(x => FD[x.f] && (k === "all" || (k === "folder" && FD[x.f].folder === id) || (k === "feed" && x.f === id))); };

  /* ── word diff for edits (LCS over words, no LLM) ── */
  function wordDiff(a, b, compact) {
    const A = String(a).split(/\s+/), B = String(b).split(/\s+/), n = A.length, m = B.length;
    const L = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    const out = []; let i = 0, j = 0;
    const push = (k, w) => { const last = out[out.length - 1]; if (last && last.k === k) last.w.push(w); else out.push({ k, w: [w] }); };
    while (i < n && j < m) { if (A[i] === B[j]) { push("=", A[i]); i++; j++; } else if (L[i + 1][j] >= L[i][j + 1]) push("-", A[i++]); else push("+", B[j++]); }
    while (i < n) push("-", A[i++]); while (j < m) push("+", B[j++]);
    if (compact) out.forEach((x, k) => { if (x.k === "=" && x.w.length > 10) x.w = [...(k ? x.w.slice(0, 4) : []), "…", ...(k < out.length - 1 ? x.w.slice(-4) : [])]; });
    return out.map(x => x.k === "=" ? esc(x.w.join(" ")) : x.k === "-" ? `<del>${esc(x.w.join(" "))}</del>` : `<ins>${esc(x.w.join(" "))}</ins>`).join(" ");
  }
  const editsOf = s => s.arts.filter(a => a.edits).flatMap(a => a.edits.map(e => ({ a, e })));

  /* ── per-feed settings ── */
  const PAYWALL_HINT = new Set(["nyt", "wsj", "wapo", "atlantic"]);   // demo stand-in for a test fetch that hits a subscribe wall
  const FEED_DEFAULTS = { guardianworld: { ua: "reader" }, guardianprivacy: { ua: "reader" } };
  const cfgOf = fid => ({ ua: "default", cond: true, interval: "inherit", ft: "reader", sel: "", paywall: "auto", tags: [], ...(FEED_DEFAULTS[fid] || {}), ...(S.feedCfg[fid] || {}) });
  const setCfg = (fid, k, v) => { S.feedCfg[fid] = { ...(S.feedCfg[fid] || {}), [k]: v }; save(); };
  const paywalled = fid => { const c = cfgOf(fid); return c.paywall === "yes" || (c.paywall === "auto" && PAYWALL_HINT.has(fid)); };

  /* ── mute words: muted stories still count everywhere, they're only collapsed in lists ── */
  const escRe = w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const mutedBy = s => S.mute.find(w => s.arts.some(a => new RegExp(`\\b${escRe(w)}\\b`, "i").test(a.h)));

  /* ── small renderers ── */
  const initials = n => (n.replace(/^The /, "").match(/[A-Za-z]+/g) || ["?"]).slice(0, 2).map(w => w[0]).join("").toUpperCase();
  // Favicons are cached next to the app (icons/<domain>.png), like the dashboard caches icons on disk.
  // A feed added at runtime falls back to the favicon service, then to its initials.
  const CACHED = new Set(D.feeds.map(f => f.domain));
  const favSrc = f => CACHED.has(f.domain) ? `icons/${f.domain}.png` : `https://www.google.com/s2/favicons?domain=${encodeURIComponent(f.domain)}&amp;sz=64`;
  const fav = (fid, cls = "") => { const f = FD[fid]; return `<span class="fav ${cls}" data-mono="${initials(f.name)}"><img src="${favSrc(f)}" alt="" referrerpolicy="no-referrer" onerror="this.parentNode.textContent=this.parentNode.dataset.mono"></span>`; };
  const BADIMG = new Set();
  window.__gzImg = img => {
    BADIMG.add(img.getAttribute("src"));
    const alts = (img.dataset.alts || "").split("|").filter(u => u && !BADIMG.has(u));
    if (alts.length) { img.dataset.alts = alts.slice(1).join("|"); img.src = alts[0]; }
    else img.closest(".thumb")?.remove();
  };
  const thumb = (src, cls = "", alts = []) => {
    const list = [src, ...alts].filter(u => u && !BADIMG.has(u));
    return list.length ? `<span class="thumb ${cls}"><img src="${esc(list[0])}" data-alts="${esc(list.slice(1).join("|"))}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="__gzImg(this)"></span>` : "";
  };
  const storyImgs = s => [...new Set([s.lead?.img, ...s.arts.map(a => a.img)].filter(Boolean))];
  const sThumb = (s, cls = "") => { const l = storyImgs(s); return thumb(l[0], cls, l.slice(1)); };
  const names = ids => ids.map(id => FD[id]?.name || id).join(", ");
  // Short display names; feed titles like "World news | The Guardian" name the section first.
  const SHORT = { atlantic: "The Atlantic", guardianworld: "The Guardian", guardianprivacy: "The Guardian", epoch: "Epoch Times", wapo: "Washington Post", wsj: "WSJ", pbs: "PBS NewsHour", propublica: "ProPublica", groundnews: "Ground News", verge: "The Verge", register: "The Register", nro: "National Review", nyt: "NYT", tac: "American Conservative", bleeping: "BleepingComputer", cnet: "CNET", malwarebytes: "Malwarebytes" };
  const short = n => { const f = FEEDS.find(x => x.name === n); return (f && SHORT[f.id]) || n; };
  const outLink = (a, label, cls = "") => `<a class="${cls}" href="${esc(a.link)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
  const qLabel = { F: "full text", P: "partial", T: "teaser" };
  const qTone = { F: "green", P: "amber", T: "slate" };
  const qBadge = (q, fid) => fid && q !== "F" && paywalled(fid) ? `<span class="badge-q t-violet" data-tip="${esc("<b>Paywalled</b><span class='m'>Only a teaser is reachable. Not counted as low-quality text.</span>")}">PAYWALL</span>` : `<span class="badge-q t-${qTone[q]}" data-tip="${esc(`<b>text_quality: ${qLabel[q]}</b><span class='m'>${q === "F" ? "Enough article text to extract facts" : q === "P" ? "A summary paragraph from the feed" : "Headline and a line or two only"}</span>`)}">${q === "F" ? "FULL" : q === "P" ? "PART" : "TEASE"}</span>`;
  const countPill = ids => `<span class="count" data-tip="${esc(`<b>${plural(ids.length, "source")}</b><span class='m'>${esc(names(ids))}</span>`)}">${I("users")}${ids.length}</span>`;
  const kpi = (tone, icon, label, v, sub = "") => `<div class="kpi t-${tone}"><span>${I(icon)}${label}</span><b>${v}</b>${sub ? `<em>${sub}</em>` : ""}</div>`;
  const secHead = (tone, icon, title, meta = "") => `<div class="sec-head t-${tone}"><span class="sec-ico">${I(icon)}</span><h2>${title}</h2>${meta ? `<span class="sec-meta">${meta}</span>` : ""}</div>`;
  const seg = (act, cur, opts, cls = "") => `<div class="seg ${cls}" role="group">${opts.map(([v, l]) => `<button type="button" data-act="${act}" data-val="${v}" aria-pressed="${String(cur) === String(v)}">${l}</button>`).join("")}</div>`;
  const modelName = () => S.provider === "local" ? S.model : S.provider === "api" ? (S.apiModel || "API model") : "LLM off";
  const ftag = folder => `<span class="ftag t-${toneOf(folder)}">${esc(FM[folder].name)}</span>`;
  const noData = f => f.health !== "ok";
  function artTip(a) {
    const f = FD[a.f];
    return esc(`<b>${esc(f.name)}</b><span class="m">${fmt(a.time)} · ${esc(f.type)} · ${qLabel[a.q]}</span><span class="hq">${esc(a.h)}</span>`);
  }
  function feedTip(f, s) {
    const a = s.arts.find(x => x.f === f.id);
    const cpf = s.arts.length ? sourcesOf(s).copyOf[f.id] : null;
    const state = a ? `Covered at ${fmt(a.time)}${cpf ? ` · same copy as ${esc(short(FD[cpf].name))}` : ""}` : f.health === "err" ? "No data: feed error" : f.health === "warn" ? "No data: feed is stale" : "Not covered";
    return esc(`<b>${esc(f.name)}</b><span class="m">${esc(f.type)} · ${esc(f.country)} · ${state}</span>${a ? `<span class="hq">${esc(a.h)}</span>` : ""}`);
  }
  function barcode(s) {
    const list = orderedFeeds(s.folder);
    const cp = sourcesOf(s).copyOf;
    return `<div class="barcode lg" role="img" aria-label="Covered by ${s.feeds.size} of ${list.length} sources">${list.map(f => `<i class="${s.feeds.has(f.id) ? (cp[f.id] ? "on cp" : "on") : noData(f) ? "nd" : ""}" data-tip="${feedTip(f, s)}"></i>`).join("")}</div>`;
  }
  const srcLine = (s, total, compact) => { const n = s.feeds.size, i = indep(s); return `<b>${n}</b>/${total}${compact ? "" : " sources"}${i < n ? ` · <span class="ind" data-tip="${esc(`<b>${i} independent</b><span class='m'>${n - i} ${n - i === 1 ? "outlet ran" : "outlets ran"} a copy of another source's story</span>`)}">${i} ${compact ? "indep." : "independent"}</span>` : compact ? " sources" : ""}`; };
  const newSince = () => st.lastRun.at - 180;
  const changeOf = s => s.live > 0 ? { cls: "live", label: `+${s.live} live` } : s.first >= newSince() ? { cls: "", label: "New" } : null;

  /* ── rail, sidebar, header, strip ── */
  function renderRail() {
    const unread = multi().filter(s => !st.read.has(s.id)).length;
    $("#rail").innerHTML = `
      <div class="brand-mark" data-tip="${esc("<b>Groundzero</b><span class='m'>Facts, not framing</span>")}">${I("logo")}</div>
      ${hasSide() && S.sideCollapsed ? `<button class="rail-btn desk-only side-open" data-act="sidetoggle" aria-label="Show feeds" data-tip="${esc("<b>Show feeds</b><span class='m'>[</span>")}">${I("sidebar")}</button>` : ""}
      ${VIEWS.map(v => `<button class="rail-btn" data-act="view" data-v="${v.id}" aria-label="${v.name}" ${st.view === v.id ? 'aria-current="page"' : ""} data-tip="${esc(`<b>${v.name}</b>`)}">${I(v.icon)}${v.id === "digest" && unread ? `<span class="badge">${unread}</span>` : v.id === "saved" && SAVED.length ? `<span class="badge">${SAVED.length}</span>` : ""}</button>`).join("")}
      <div class="grow"></div>
      <button class="rail-btn desk-only" data-act="theme" aria-label="Toggle theme" data-tip="${esc("<b>Toggle theme</b>")}">${I(document.documentElement.dataset.theme === "light" ? "moon" : "sun")}</button>
      <button class="rail-btn" data-act="view" data-v="settings" aria-label="Settings" ${st.view === "settings" ? 'aria-current="page"' : ""} data-tip="${esc("<b>Settings</b>")}">${I("settings")}</button>`;
  }
  function renderSide() {
    $(".app").classList.toggle("no-side", !hasSide() || S.sideCollapsed);
    const cnt = fid => articles.filter(a => a.f === fid).length;
    const failing = FEEDS.filter(f => f.health === "err").length, stale = FEEDS.filter(f => f.health === "warn").length;
    $("#side").innerHTML = `
      <div class="side-head"><h2>Feeds</h2><button class="icon-btn" data-act="sidetoggle" aria-label="Hide feeds" data-tip="${esc("<b>Hide feeds</b><span class='m'>[</span>")}">${I("sidebar")}</button><button class="icon-btn" data-act="addfeed" aria-label="Add feed" data-tip="${esc("<b>Add feed</b>")}">${I("plus")}</button></div>
      <div class="tree">
        <button class="row all${st.scope === "all" ? " active" : ""}" data-act="scope" data-scope="all">${I("stack", "fold")}<span class="nm">All feeds</span><span class="ct">${articles.length}</span></button>
        ${FOLDERS.map(fo => {
          const list = feedsIn(fo.id);
          return `<div class="t-${toneOf(fo.id)}">
            <div class="row folder${st.scope === "folder:" + fo.id ? " active" : ""}" data-act="scope" data-scope="folder:${fo.id}" role="button" tabindex="0" aria-expanded="${fo.open}">
              <button data-act="fold" data-f="${fo.id}" aria-label="${fo.open ? "Collapse" : "Expand"} ${esc(fo.name)}">${I("chevD", "chev" + (fo.open ? "" : " shut"))}</button>${I("folder", "fold")}<span class="nm">${esc(fo.name)}</span><span class="ct">${list.reduce((n, f) => n + cnt(f.id), 0)}</span></div>
            ${fo.open ? list.map(f => `<button class="row${st.scope === "feed:" + f.id ? " active" : ""}" style="--d:1${f.paused ? ";opacity:.5" : ""}" data-act="scope" data-scope="feed:${f.id}" data-tip="${esc(`<b>${esc(f.name)}</b><span class='m'>${esc(f.domain)} · ${esc(f.type)}${f.note ? " · " + esc(f.note) : ""}</span>`)}">${fav(f.id, "sm")}<span class="nm">${esc(f.name)}</span>${f.health !== "ok" ? `<span class="sdot ${f.health}"></span>` : `<span class="ct">${cnt(f.id)}</span>`}</button>`).join("") : ""}
          </div>`;
        }).join("")}
      </div>
      <div class="side-foot"><span>${esc(S.reader)} · synced <b>${fmt(st.lastRun.at)}</b></span><span><b>${failing}</b> failing · <b>${stale}</b> stale · <b>${FEEDS.length}</b> feeds</span></div>`;
  }
  function scopeLabel() {
    const { k, id } = scopeOf();
    return k === "all" ? { name: "All feeds", tone: "accent" } : k === "folder" ? { name: FM[id].name, tone: toneOf(id) } : { name: FD[id].name, tone: toneOf(FD[id].folder) };
  }
  function renderTop() {
    const sc = scopeLabel(), side = hasSide();
    const sStories = live().filter(inScope), multiN = sStories.filter(s => indep(s) >= 2).length;
    const sArts = articles.filter(a => inScope(SM[a.story])).length;
    const [title, sub] = {
      overview: ["Overview", `${plural(multiN, "story", "stories")} with two or more sources, ranked live`],
      digest: ["Daily digest", `${D.date.replace(/ \d{4}$/, "")} · ${plural(sArts, "article")}`],
      blind: ["Blindspots", "What only one outlet carried"],
      coverage: ["Coverage", "Which sources covered which stories"],
      headlines: ["Headlines", "Every article, verbatim"],
      saved: ["Saved", `${plural(savedInScope().length, "article")} bookmarked`],
      sources: ["Sources", "Your feeds and tags"],
      pipeline: ["Pipeline", `Last run #${st.lastRun.n} at ${fmt(st.lastRun.at)} · ${modelName()}`],
      settings: ["Settings", "Model, folders and appearance"],
    }[st.view];
    const now = nowMin(), next = Math.ceil((now + 0.01) / 60) * 60;
    const scopeSel = side ? `<select class="scope-select" data-scope-select aria-label="Folder or feed"><option value="all">All feeds</option>${FOLDERS.map(fo => `<option value="folder:${fo.id}" ${st.scope === "folder:" + fo.id ? "selected" : ""}>${esc(fo.name)}</option>${feedsIn(fo.id).map(f => `<option value="feed:${f.id}" ${st.scope === "feed:" + f.id ? "selected" : ""}>· ${esc(f.name)}</option>`).join("")}`).join("")}</select>` : "";
    $("#top").innerHTML = `
      <div class="title-block t-${side ? sc.tone : "accent"}"><div class="eyebrow">${side ? esc(sc.name) : "Groundzero"}</div><h1>${title}</h1><p>${esc(sub)}</p></div>
      <div class="top-right">
        ${scopeSel}
        <span class="demo-chip" data-tip="${esc("<b>Demo</b><span class='m'>Real RSS items from 23 Nov. The clock, runs and benchmarks are simulated.</span>")}">DEMO</span>
        <button class="pill search-pill" data-act="palette" aria-label="Search">${I("search")}<span class="t">Search</span><kbd>Ctrl K</kbd></button>
        <div class="pill clock-pill" data-tip="${esc(`<b>Demo clock · ${esc(D.tz)}</b><span class='m'>Runs ${esc(S.schedule.toLowerCase())}</span>`)}"><span class="val">${fmt(now)}</span><span class="lbl">next run ${fmt(next)}</span></div>
        <button class="btn primary lg run-btn ${st.run.active ? "running" : ""}" data-act="run" ${st.run.active ? "disabled" : ""}>${I(st.run.active ? "refresh" : "play")}<span class="t">${st.run.active ? "Running" : "Run now"}</span></button>
      </div>`;
  }
  let lastArtCount = articles.length;
  function renderStrip() {
    const t = totals(), r = st.run;
    const bump = t.arts !== lastArtCount; lastArtCount = t.arts;
    $("#strip").innerHTML = `
      <span>Articles<b class="${bump ? "bump" : ""}">${t.arts}</b></span>
      <span>Stories<b>${t.stories}</b></span>
      <span>Feeds ok<b>${t.healthy}/${FEEDS.length}</b></span>
      <span class="opt">Tier B<b>${t.tierB}/${S.cap}</b></span>
      <span class="opt">Quotes verified<b>${t.ok}</b></span>
      <span class="opt">Model<b>${esc(modelName())}</b></span>
      ${r.active ? `<span class="state run"><span class="dot run"></span>Running #${st.lastRun.n + 1} · ${STAGES[r.stage]?.name || ""}</span>` : `<span class="state"><span class="dot ok"></span>Digest ready · ${fmt(st.lastRun.at)}</span>`}`;
    if (bump) setTimeout(() => $("#strip b.bump")?.classList.remove("bump"), 1200);
  }

  /* ── views ── */
  function renderView(keep = false) {
    const v = $("#view");
    const y = keep ? v.scrollTop : 0, ly = keep ? $("#dList")?.scrollTop || 0 : 0, ry = keep ? $("#dRead")?.scrollTop || 0 : 0;
    v.className = "view" + (st.view === "digest" ? " digest" + (st.reading ? " reading" : "") : "") + (keep ? "" : " fade-in");
    v.innerHTML = ({ saved: viewSaved, overview: viewOverview, digest: viewDigest, blind: viewBlind, coverage: viewCoverage, headlines: viewHeadlines, sources: viewSources, pipeline: viewPipeline, settings: viewSettings })[st.view]();
    v.scrollTop = y;
    if (st.view === "digest") { $("#dList").scrollTop = ly; $("#dRead").scrollTop = ry; }
    if (st.view === "pipeline") { const l = $("#log"); if (l) l.scrollTop = l.scrollHeight; }
  }
  function renderAll(keep = false) { renderRail(); renderSide(); renderTop(); renderStrip(); renderView(keep); }
  function setView(id) { if (st.view === id) return; st.view = id; st.reading = false; hideTip(); renderAll(); }
  function setScope(scope) {
    st.scope = scope; st.reading = false;
    if (st.view === "digest" && !inScope(SM[st.sel] || { feeds: new Set() })) {
      const first = visibleStories()[0];
      if (first) { st.sel = first.id; st.read.add(first.id); }
    }
    renderSide(); renderTop(); renderView();
  }

  /* ── digest ── */
  const viewDigest = () => `<div class="d-list" id="dList">${listHTML()}</div><div class="d-read" id="dRead">${readerHTML()}</div>`;
  function visibleStories() {
    let list = live().filter(s => indep(s) >= 2 && inScope(s)).sort(rankCmp);
    if (st.filter === "new") list = list.filter(changeOf);
    if (st.filter === "unread") list = list.filter(s => !st.read.has(s.id));
    return list;
  }
  function listHTML() {
    const base = live().filter(s => indep(s) >= 2 && inScope(s));
    const n = x => `<span class="n">${x}</span>`;
    const tools = `<div class="list-tools">${seg("tab", st.tab, [["stories", "Stories"], ["wire", `Wire ${n(st.wire.filter(w => inScope(SM[w.a.story])).length)}`]], "round")}${st.tab === "stories" ? seg("filter", st.filter, [["all", `All ${n(base.length)}`], ["new", `New ${n(base.filter(changeOf).length)}`], ["unread", `Unread ${n(base.filter(s => !st.read.has(s.id)).length)}`]]) : ""}</div>`;
    if (st.tab === "wire") return tools + wireHTML();
    const vis = visibleStories(), { k, id } = scopeOf();
    return tools + scopeFolders().map(fo => {
      const list = vis.filter(s => s.folder === fo.id), tone = toneOf(fo.id);
      const singles = live().filter(s => s.folder === fo.id && indep(s) === 1 && inScope(s)).length;
      return `<div class="list-sec">${secHead(tone, "folder", k === "feed" ? `${esc(fo.name)} · ${esc(short(FD[id].name))}` : esc(fo.name), plural(list.length, "story", "stories"))}
        ${list.filter(s => st.showMuted || !mutedBy(s)).map(cardHTML).join("") || (st.filter !== "all" ? `<div class="empty">No ${st.filter} stories in ${esc(fo.name)}.<br><button class="btn sm" style="margin-top:12px" data-act="filter" data-val="all">Show all</button></div>` : `<div class="empty">No stories with two or more sources yet.</div>`)}
        ${mutedRow(list)}
        ${singles ? `<button class="more-card t-${tone}" data-act="goblind" data-scope="${k === "feed" ? st.scope : "folder:" + fo.id}"><b>${singles}</b><span>single-source ${singles === 1 ? "story" : "stories"} in ${esc(fo.name)}</span>${I("chevR")}</button>` : ""}
      </div>`;
    }).join("");
  }
  function mutedRow(list) {
    const m = list.filter(mutedBy);
    if (!m.length) return "";
    return `<button class="muted-row" data-act="showmuted">${I("mute")}<span>${plural(m.length, "muted story", "muted stories")} · ${esc([...new Set(m.map(mutedBy))].join(", "))}</span><span class="tag">${st.showMuted ? "hide" : "show"}</span></button>`;
  }
  function cardHTML(s) {
    const c = changeOf(s), f = showFacts(s) ? s.facts : null, total = feedsIn(s.folder).length;
    return `<button class="s-card t-${toneOf(s.folder)}${st.sel === s.id ? " active" : ""}${st.read.has(s.id) ? " read" : ""}" data-act="story" data-id="${s.id}" data-sid="${s.id}">
      <div class="s-top"><span class="rank">${pad2(rankOf(s))}</span><span>${esc(s.topic || FM[s.folder].name)}</span>${f ? "<span>· Facts</span>" : ""}${c ? `<span class="chg ${c.cls}">${esc(c.label)}</span>` : ""}</div>
      <h3>${esc(s.title)}</h3>${sThumb(s)}
      <div class="s-foot"><span class="meter"><i style="width:${pct(s.feeds.size, total)}%"></i></span><span>${srcLine(s, total, true)}</span>${s.arts.some(a => a.edits) ? `<span class="edtag">${I("edit")}edited</span>` : ""}<span>since ${fmt(s.first)}</span>${f && f.numbers.length ? `<span class="diff" data-tip="${esc("<b>Figures differ between outlets</b>")}">≠ ${f.numbers.length}</span>` : ""}</div>
    </button>`;
  }
  function wireHTML() {
    const items = st.wire.filter(w => inScope(SM[w.a.story]));
    const next = fmt(Math.ceil((nowMin() + .01) / 60) * 60);
    return `<div class="wire-live"><span class="dot"></span>${held.length ? `Ingesting · ${plural(held.length, "item")} waiting at the reader` : `Caught up · next fetch ${next}`}</div>` + (items.map(w => {
      const a = w.a, s = SM[a.story], f = FD[a.f];
      if (w.edit) return `<div class="wire-item edit t-pink${w.fresh ? " fresh" : ""}"><div class="w-top">${fav(a.f, "sm")}<span class="o">${esc(f.name)}</span><span>${fmt(w.edit.at)}</span><span style="margin-left:auto">${bmBtn(a)}</span></div><h4 class="diff">${wordDiff(w.edit.was, w.edit.now, w.edit.field === "text")}</h4><div class="w-route">${I("edit")}<span>${w.edit.field === "title" ? "Headline" : "Summary"} changed · same URL, seen in the ${fmt(w.edit.at)} fetch</span></div></div>`;
      const route = indep(s) <= 1 && s.feeds.size <= 1
        ? `${qBadge(a.q, a.f)}${I("plus")}<span>New story · no ${esc(FM[s.folder].name)} cluster above ${S.sim.toFixed(2)}</span>`
        : `${qBadge(a.q, a.f)}${I("chevR")}<button data-act="story" data-id="${s.id}">${esc(s.title)}</button><span>· sim ${w.sim.toFixed(2)}</span>`;
      return `<div class="wire-item t-${toneOf(s.folder)}${w.fresh ? " fresh" : ""}"><div class="w-top">${fav(a.f, "sm")}<span class="o">${esc(f.name)}</span><span>${fmt(a.time)}</span><span style="margin-left:auto">${bmBtn(a)}</span></div><h4>${esc(a.h)}</h4>${thumb(a.img)}<div class="w-route">${route}</div></div>`;
    }).join("") || `<div class="empty">Nothing new here yet.</div>`);
  }

  /* reader */
  function readerHTML() {
    const s = SM[st.sel];
    if (!s) return `<div class="empty">Pick a story.</div>`;
    const tone = toneOf(s.folder), n = s.feeds.size, ind = indep(s), total = feedsIn(s.folder).length, first = s.arts[0];
    const eyebrow = `<div class="r-eyebrow">${ftag(s.folder)}${s.topic ? `<span>${esc(s.topic)}</span>` : ""}<span>${ind >= 2 ? `Story #${rankOf(s)}` : "Single source"}</span><span>Tier ${s.extracted && s.tier !== "B" ? "B · expanded" : s.tier}</span><span>${clusterId(s)}</span></div>`;
    const head = `<button class="btn ghost r-back" data-act="back">${I("back")}Stories</button>${eyebrow}
      <div class="r-head"><div><h2 class="r-title">${esc(s.title)}</h2>
        <div class="r-meta"><span>${srcLine(s, total)}</span><span>First at <b>${fmt(s.first)}</b> by ${esc(short(FD[first.f].name))}</span><span><b>${s.arts.length}</b> article${s.arts.length > 1 ? "s" : ""}</span></div></div>
        ${sThumb(s)}</div>
      <div class="r-actions">${outLink(s.lead, `${I("ext")}Open headline article`, "btn sm")}<button class="btn sm ghost" data-act="unread" data-id="${s.id}" aria-label="Mark unread">${I("eye")}<span class="lbl">Mark unread</span></button><button class="btn sm ghost" data-act="copylink" data-id="${s.id}" aria-label="Copy link">${I("link")}<span class="lbl">Copy link</span></button></div>`;
    if (ind < 2) return `<article class="reader t-${tone}">${head}${editsPanel(s)}${singleBody(s)}</article>`;

    const f = showFacts(s) ? s.facts : null;
    const glance = `<div class="glance">
      ${kpi("teal", "users", "Sources", `${n}<small>/${total}</small>`, ind < n ? `${ind} independent` : `${pct(n, total)}% of ${esc(FM[s.folder].name)}`)}
      ${kpi("indigo", "clock", "Pickup", span(s.last - s.first), `${fmt(s.first)} → ${fmt(s.last)}`)}
      ${f ? kpi("green", "users", "Shared facts", f.shared.length, "reported by 2+") + kpi("amber", "neq", "Figures differ", f.numbers.length, f.numbers.length ? "see Facts" : "none found") + kpi("violet", "user", "Only in one", f.unique.length, "single-outlet facts")
          : kpi("slate", "type", "Headlines", s.arts.length, "verbatim below") + kpi("green", "layers", "Full text", pct(s.arts.filter(a => a.q === "F").length, s.arts.length) + "%", "of these articles")}
    </div>`;
    let factsPart;
    if (f) factsPart = factsPanel(s);
    else if (st.extracting?.id === s.id) factsPart = `<div class="callout t-orange r-sec">${I("zap")}<div style="flex:1"><h4>Extracting facts from ${Math.min(n, 6)} articles…</h4><p id="exMsg">${esc(st.extracting.msg)}</p><div class="progress"><i id="exBar" style="width:${Math.round(st.extracting.p * 100)}%"></i></div></div></div>`;
    else if (!llmOn()) factsPart = `<div class="callout t-slate r-sec">${I("info")}<div><h4>Tally only</h4><p>The LLM is switched off. Coverage and headlines below need no model.</p></div><button class="btn act" data-act="view" data-v="settings">${I("settings")}Model settings</button></div>`;
    else factsPart = `<div class="callout t-orange r-sec">${I("zap")}<div><h4>Tally only</h4><p>${ind} independent ${ind === 1 ? "source" : "sources"}, below the ${esc(FM[s.folder].name)} cutoff of ${cutoffOf(s.folder)}. Extracting takes about ${durStr(Math.min(n, 6) * (S.provider === "api" ? 3 : st.gpu ? 7 : 21))} on ${S.provider === "api" ? "the API" : st.gpu ? "desktop-gpu" : "homelab-cpu"} and doesn't count toward the daily cap.</p></div><button class="btn tone act" data-act="extract" data-id="${s.id}">${I("zap")}Extract facts</button></div>`;

    return `<article class="reader t-${tone}">${head}${glance}${editsPanel(s)}${factsPart}${coveragePanel(s)}${headlinesPanel(s)}
      <div class="run-foot"><span>run #${st.lastRun.n}</span><span>${esc(f ? modelFor(s.folder) : "no model")}</span><span>prompt v7</span><span>${esc(S.embedder)}</span><span>clustered within ${esc(FM[s.folder].name)}</span></div></article>`;
  }
  function editsPanel(s) {
    const ed = editsOf(s);
    if (!ed.length) return "";
    return `<section class="panel t-pink r-sec"><header><h3>${I("edit")}Edited after publishing</h3><span class="pmeta">${plural(ed.length, "change")} · same URL</span></header>
      ${ed.map(({ a, e }) => `<div class="edit-row"><div class="by">${fav(a.f, "sm")}<b>${esc(FD[a.f].name)}</b><span>${e.field === "title" ? "headline" : "summary"} · first seen ${fmt(a.time)} · changed by ${fmt(e.at)}</span>${outLink(a, I("ext"), "ext")}</div><div class="diff${e.field === "text" ? " small" : ""}">${wordDiff(e.was, e.now, e.field === "text")}</div></div>`).join("")}</section>`;
  }
  function singleBody(s) {
    const a = s.arts[0];
    return `<section class="panel t-violet r-sec"><header><h3>${I("user")}Only covered by ${esc(FD[a.f].name)}</h3><span class="pmeta">Tier C · no model needed</span></header>
        ${a.text ? `<p class="serif" style="font-size:17px;line-height:1.6;margin:0 0 10px">${esc(a.text)}</p><p class="note" style="margin:0 0 14px">The feed's own summary, as published.</p>` : `<p class="note" style="margin:0 0 14px">The feed gave a headline only.</p>`}
        <div class="chips">${qBadge(a.q, a.f)}<span class="tag">${fmt(a.time)}</span>${outLink(a, `${I("ext")}Read at ${esc(short(FD[a.f].name))}`, "btn sm")}</div>
      </section>${coveragePanel(s)}`;
  }

  function factsPanel(s) {
    const f = s.facts, rev = st.reveal === s.id, fs = factStats(s);
    let i = 0;
    const anim = () => rev ? ` style="animation-delay:${(i++) * 60}ms"` : "";
    const open = k => st.open.has(k);
    const row = (k, r, inner) => `<div class="fact${open(k) ? " open" : ""}${rev ? " reveal" : ""}"${anim()}><button class="f-row" data-act="fact" data-k="${k}" aria-expanded="${open(k)}">${inner}</button>${open(k) ? factDetail(s, r) : ""}</div>`;
    const group = (tone, icon, title, why, list, html) => list.length ? `<div class="fgroup t-${tone}"><h4 data-tip="${esc(`<b>${title}</b><span class='m'>${why}</span>`)}">${I(icon)}${title}<span class="count">${list.length}</span></h4>${html}</div>` : "";
    const shared = f.shared.map((r, k) => row(`${s.id}s${k}`, r, `<span class="f-text">${esc(r.t)}</span>${countPill(r.o)}`)).join("");
    const unique = f.unique.map((r, k) => row(`${s.id}u${k}`, r, `<span class="f-text">${esc(r.t)}</span><span class="f-by">${esc(FD[r.o[0]].name)}</span>`)).join("");
    const claims = f.claims.map((r, k) => row(`${s.id}c${k}`, r, `<span class="f-who">${esc(r.who)}<span class="k">${r.kind === "direct" ? "direct quote" : "attributed"}</span>${r.moved ? `<span class="moved" data-tip="${esc("<b>Re-attributed by the support check</b><span class='m'>The model stated this as fact, but the source attributes it. Moved here so attribution is kept.</span>")}">moved</span>` : ""}</span><span class="f-text${r.kind === "direct" ? " direct" : ""}">${esc(r.t)}</span>${countPill(r.o)}`)).join("");
    const figs = f.numbers.map((nm, k) => {
      const vals = nm.vals.map(v => ({ ...v, t: Math.min(...v.o.map(o => s.arts.find(a => a.f === o)?.time ?? 1e9)) })).sort((a, b) => a.t - b.t);
      const key = `${s.id}n${k}v`, openV = vals.findIndex((v, j) => open(key + j));
      return `<div class="fig${rev ? " reveal" : ""}"${anim()}><div class="fig-label">${esc(nm.label)}</div><div class="fig-vals">${vals.map((v, j) => `<button class="fig-val" data-act="fact" data-k="${key}${j}" aria-expanded="${open(key + j)}"><b>${esc(v.v)}</b><span>${esc(v.o.map(o => short(FD[o].name)).join(", "))}</span><em>first ${fmt(v.t)}</em></button>`).join("")}</div>${openV >= 0 ? `<div style="margin-top:8px">${factDetail(s, vals[openV])}</div>` : ""}</div>`;
    }).join("");
    const gate = `<button class="gate-pill" data-act="gate" aria-expanded="${st.gateOpen}" data-tip="${esc("<b>Support check</b><span class='m'>Every quote must exist in the stored text, carry the fact's numbers and keep its attribution. Click for details.</span>")}"><span class="ok">${I("check")}${fs.ok} verified</span>${fs.moved ? `<span class="mv-n">${I("msg")}${fs.moved} re-attributed</span>` : ""}${fs.bad ? `<span class="bad">${I("x")}${fs.bad} dropped</span>` : ""}</button>`;
    const why = d => d.why === "numbers" ? `<span class="bad">${I("x")}numbers don't match: fact says ${esc(d.miss.join(", "))}, quote says ${esc(d.have.join(", ") || "none")}</span>` : `<span class="bad">${I("x")}quote not in the stored text</span>${d.closest ? `<span>closest: “${esc(d.closest)}” · sim ${d.sim.toFixed(2)}</span>` : ""}`;
    const movedList = f.claims.filter(c => c.moved);
    const checks = st.gateOpen ? `<div class="checks">
        <div class="check-legend"><span class="ok">${I("check")}quote found</span><span class="ok">${I("check")}numbers match</span><span class="ok">${I("check")}attribution kept</span><span class="tag">rules, no model</span></div>
        ${movedList.map(c => `<div class="dropped t-sky"><div class="f-row" style="cursor:default"><span class="f-text">${esc(c.t)}</span><span class="f-by">was in “${c.moved === "shared" ? "Shared" : "Only in one outlet"}”</span></div><div class="f-detail"><blockquote class="quote">${esc(c.sentence)}</blockquote><div class="q-meta"><span class="mv-n">${I("msg")}moved to Attributed claims: ${esc(c.who)}</span><button data-act="article" data-s="${s.id}" data-o="${c.q.o}">Show in article</button></div></div></div>`).join("")}
        ${S.showDropped ? f.dropped.map(d => `<div class="dropped t-rose"><div class="f-row" style="cursor:default"><span class="f-text">${esc(d.t)}</span><span class="f-by">model output for ${esc(FD[d.o].name)}</span></div>
        <div class="f-detail"><blockquote class="quote">“${esc(d.q.t)}”</blockquote><div class="q-meta">${why(d)}<button data-act="article" data-s="${s.id}" data-o="${d.o}">Show in article</button></div></div></div>`).join("") : ""}
        ${!movedList.length && !f.dropped.length ? `<p class="note">Every fact passed all three checks.</p>` : ""}</div>` : "";
    const dropped = checks;
    const empty = !f.shared.length && !f.unique.length && !f.claims.length && !f.numbers.length;
    return `<section class="panel t-green r-sec"><header><h3>${I("shield")}Facts</h3>${f.demo ? `<span class="pmeta" style="margin-left:0" data-tip="${esc("<b>Demo stand-in</b><span class='m'>No model runs in this demo, so stories without prepared facts get sentences lifted verbatim from the feed summaries. The real service sends these articles to your model.</span>")}">demo · lifted from summaries</span>` : ""}${gate}</header>
      ${empty ? `<p class="note" style="margin:0">Nothing to extract: these feeds only carry headlines and a line of text. A full-text method for these feeds would help (Sources → feed settings).</p>` : ""}
      <div class="facts-grid">
        ${group("green", "users", "Shared", "Reported by two or more outlets", f.shared, shared)}
        ${group("amber", "neq", "Figures that differ", "Each figure, who reported it and when. No winner is picked.", f.numbers, figs)}
        ${group("violet", "user", "Only in one outlet", "Reported by a single outlet", f.unique, unique)}
        ${group("sky", "msg", "Attributed claims", "Attribution kept: “X said Y” never becomes “Y”", f.claims, claims)}
      </div>${dropped}</section>`;
  }
  function factDetail(s, r) {
    const q = r.q, ok = verify(s, q), others = r.o.filter(o => o !== q.o), a = s.arts.find(x => x.f === q.o);
    return `<div class="f-detail"><blockquote class="quote">“${esc(q.t)}”</blockquote>
      <div class="q-meta"><span class="src">${fav(q.o, "sm")}${esc(FD[q.o].name)}</span>
        <span class="${ok ? "ok" : "bad"}">${I(ok ? "check" : "x")}${ok ? "found verbatim" : "not found"}</span>
        <button data-act="article" data-s="${s.id}" data-o="${q.o}">Show in article</button>${a ? outLink(a, `Original ${I("ext")}`) : ""}</div>
      ${others.length ? `<div class="q-also">Also reported by ${esc(names(others))}</div>` : ""}</div>`;
  }

  function coveragePanel(s) {
    const tabs = [["sources", "Sources"], ["timeline", "Timeline"], ["missing", "Not covered"]];
    const all = feedsIn(s.folder);
    let body;
    if (st.covTab === "timeline") body = timeline(s) + `<div class="legend"><span><i></i>first article from a source</span><span><i class="ring"></i>follow-up from the same source</span></div>`;
    else if (st.covTab === "missing") body = notCovered(s);
    else {
      const types = typesIn(s.folder);
      const groups = types.map(t => { const c = all.filter(f => f.type === t).length; return `<span style="flex:${c} 1 ${(c - 1) * 4}px">${esc(t)}</span>`; }).join("");
      const rows = types.map(t => { const list = all.filter(f => f.type === t); return { t, list, on: list.filter(f => s.feeds.has(f.id)).length }; }).sort((a, b) => b.on - a.on || b.list.length - a.list.length);
      body = `<div class="cov-split"><div>${barcode(s)}<div class="cov-groups">${groups}</div>
          <div class="legend"><span><i></i>covered</span><span><i class="off"></i>not covered</span><span><i class="nd"></i>no data</span></div></div>
        <div class="tagrows">${rows.map(r => `<div class="tagrow"><span class="k">${esc(r.t)}</span><span class="meter"><i style="width:${pct(r.on, r.list.length)}%"></i></span><span class="n">${r.on}/${r.list.length}</span></div>`).join("")}</div></div>`;
    }
    return `<section class="panel t-teal r-sec"><header><h3>${I("grid")}Coverage</h3><div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-act="covtab" data-val="${k}" aria-selected="${st.covTab === k}">${l}</button>`).join("")}</div></header>${body}</section>`;
  }
  function timeline(s) {
    const W = 760, L = 108, R = 16, laneH = 24, top = 12, types = typesIn(s.folder);
    const H = top + types.length * laneH + 26, now = nowMin();
    const t0 = Math.floor((s.first - 20) / 60) * 60, t1 = Math.max(now, s.last) + 12;
    const x = t => L + (t - t0) / (t1 - t0) * (W - L - R);
    const step = (t1 - t0) / 60 > 10 ? 120 : 60;
    let g = "";
    types.forEach((t, i) => { const y = top + i * laneH + laneH / 2; g += `<line class="g" x1="${L}" x2="${W - R}" y1="${y}" y2="${y}"/><text class="lane" x="0" y="${y + 3}">${esc(t)}</text>`; });
    for (let m = Math.ceil(t0 / step) * step; m <= t1; m += step) g += `<line class="g" x1="${x(m)}" x2="${x(m)}" y1="${top}" y2="${H - 22}" stroke-dasharray="2 4"/><text class="xl" x="${x(m)}" y="${H - 6}" text-anchor="middle">${fmt(m)}</text>`;
    g += `<line class="now" x1="${x(now)}" x2="${x(now)}" y1="${top - 6}" y2="${H - 22}"/><text class="nowl" x="${x(now) - 5}" y="${top + 1}" text-anchor="end">now</text>`;
    const seen = new Set(), placed = [];
    s.arts.forEach(a => {
      const lane = types.indexOf(FD[a.f].type), cx = x(a.time);
      let cy = top + lane * laneH + laneH / 2;
      const near = placed.filter(p => p.lane === lane && Math.abs(p.cx - cx) < 10).length;
      if (near) cy += near % 2 ? -6 : 6;
      placed.push({ lane, cx });
      const follow = seen.has(a.f); seen.add(a.f);
      g += `<g class="dp" data-tip="${artTip(a)}"><circle class="hit" cx="${cx.toFixed(1)}" cy="${cy}" r="10"/><circle class="pt${follow ? " op" : ""}" cx="${cx.toFixed(1)}" cy="${cy}" r="5"/></g>`;
    });
    return `<svg class="tl" viewBox="0 0 ${W} ${H}" role="img" aria-label="When each source published">${g}</svg>`;
  }
  function notCovered(s) {
    const miss = orderedFeeds(s.folder).filter(f => !s.feeds.has(f.id));
    const quiet = miss.filter(f => !noData(f)), nd = miss.filter(noData);
    if (!miss.length) return `<div class="empty">Every source in ${esc(FM[s.folder].name)} covered this.</div>`;
    const by = {}; quiet.forEach(f => { (by[f.type] = by[f.type] || []).push(f); });
    return Object.entries(by).map(([t, list]) => `<div class="nc-row"><span class="tag">${esc(t)}</span><div class="chips">${list.map(f => `<span class="chip">${fav(f.id, "sm")}${esc(f.name)}</span>`).join("")}</div></div>`).join("")
      + (nd.length ? `<div class="nc-row"><span class="tag">Unknown</span><div class="chips">${nd.map(f => `<span class="chip nodata" data-tip="${esc(`<b>${esc(f.name)}</b><span class='m'>${esc(f.note)}. Counted as unknown, not as silence.</span>`)}">${fav(f.id, "sm")}${esc(f.name)}</span>`).join("")}</div></div>` : "");
  }
  function headlinesPanel(s) {
    const arts = [...s.arts].sort((a, b) => a.time - b.time), shown = st.allHeads ? arts : arts.slice(0, 6);
    let mark = h => esc(h);
    if (st.distinct) {
      const cnt = {}; arts.forEach(a => words(a.h).forEach(w => { cnt[w] = (cnt[w] || 0) + 1; }));
      mark = h => h.split(/(\s+)/).map(p => { const w = p.toLowerCase().replace(/^[^a-z0-9]+|[^a-z0-9]+$/g, "").replace(/['’]s$/, ""); return w.length > 2 && !STOP.has(w) && cnt[w] === 1 ? `<mark>${esc(p)}</mark>` : esc(p); }).join("");
    }
    return `<section class="panel t-orange r-sec"><header><h3>${I("type")}Headlines</h3><span class="pmeta">${plural(arts.length, "article")}</span>${new Set(s.arts.map(a => a.f)).size >= 2 ? `<button class="chip plain" data-act="compare" data-s="${s.id}">${I("columns")}Compare</button>` : ""}<button class="chip plain${st.distinct ? " on" : ""}" data-act="distinct" data-tip="${esc("<b>Highlight words used in only one headline</b><span class='m'>A plain word count, no LLM</span>")}">Distinct wording</button></header>
      <div class="heads">${shown.map(a => { const cp = sourcesOf(s).copyOf[a.f]; return `<div class="head-row">${fav(a.f)}<span class="h">${mark(a.h)}</span><span class="by">${esc(FD[a.f].name)} · ${fmt(a.time)}${cp ? ` · <span class="cptag">${I("copy")}copy of ${esc(short(FD[cp].name))}</span>` : ""}${a.edits ? ` · <span class="edtag">${I("edit")}edited</span>` : ""}</span><span class="ra"><button class="ext" data-act="article" data-s="${s.id}" data-o="${a.f}" aria-label="Reading mode" data-tip="${esc("<b>Reading mode</b>")}">${I("book")}</button>${outLink(a, I("ext"), "ext")}</span></div>`; }).join("")}</div>
      ${arts.length > 6 ? `<button class="btn sm ghost show-more" data-act="allheads">${st.allHeads ? "Show fewer" : `Show all ${arts.length}`}</button>` : ""}</section>`;
  }

  /* ── blindspots ── */
  function viewBlind() {
    const folders = scopeFolders(), all = live().filter(inScope);
    const singles = all.filter(s => indep(s) === 1);
    const exclusives = all.filter(showFacts).flatMap(s => s.facts.unique.map(u => ({ s, u })));
    const conc = all.filter(s => indep(s) >= 2 && new Set([...s.feeds].map(id => FD[id].type)).size === 1);
    const unknown = FEEDS.filter(f => noData(f) && folders.some(fo => fo.id === f.folder));
    const uniqItem = s => { const a = s.arts[0]; return `<button class="uniq" data-act="story" data-id="${s.id}"><span class="h">${esc(s.title)}</span>${thumb(a.img)}<span class="ft"><span>${fmt(a.time)}</span>${qBadge(a.q, a.f)}</span></button>`; };
    const perFolder = folders.map(fo => {
      const tone = toneOf(fo.id), ss = singles.filter(s => s.folder === fo.id), by = {};
      ss.forEach(s => { const o = s.arts[0].f; (by[o] = by[o] || []).push(s); });
      const cards = Object.entries(by).sort((a, b) => b[1].length - a[1].length || FD[a[0]].idx - FD[b[0]].idx).map(([fid, list]) => {
        const f = FD[fid];
        return `<div class="card t-${tone}"><div class="card-top">${fav(fid, "lg")}<div class="meta"><div class="name">${esc(f.name)}</div><div class="desc">${plural(list.length, "exclusive")}</div></div></div>${list.slice(0, 3).map(uniqItem).join("")}${list.length > 3 ? `<button class="btn sm ghost" data-act="scope-headlines" data-scope="feed:${fid}">+${list.length - 3} more</button>` : ""}</div>`;
      }).join("");
      return `<section class="bl-sec">${secHead(tone, "folder", esc(fo.name), `${plural(ss.length, "story", "stories")} from one source`)}<div class="cards">${cards || `<div class="empty">None.</div>`}</div></section>`;
    }).join("");
    return `
      <div class="kpis">${kpi("violet", "user", "Single-source", singles.length, "stories")}${kpi("pink", "shield", "Exclusive facts", exclusives.length, "in shared stories")}${kpi("amber", "layers", "One source type", conc.length, "stories")}${kpi("rose", "alert", "Unknown feeds", unknown.length, "failing or stale")}</div>
      ${exclusives.length ? `<section class="bl-sec">${secHead("pink", "shield", "Facts only one outlet reported", plural(exclusives.length, "fact"))}
        <div class="panel t-pink list-panel">${exclusives.map(({ s, u }) => `<div class="lrow"><button class="h" data-act="story" data-id="${s.id}">${esc(u.t)}</button><span class="chip">${fav(u.o[0], "sm")}${esc(short(FD[u.o[0]].name))}</span><div class="why">${ftag(s.folder)} ${esc(s.title)}</div></div>`).join("")}</div></section>` : ""}
      ${perFolder}
      ${conc.length ? `<section class="bl-sec">${secHead("amber", "layers", "Only one type of source", plural(conc.length, "story", "stories"))}<div class="panel t-amber list-panel">${conc.map(s => `<div class="lrow"><button class="h" data-act="story" data-id="${s.id}">${esc(s.title)}</button><span class="count">${esc(FD[[...s.feeds][0]].type)}</span><div class="why">${esc(names([...s.feeds]))}</div></div>`).join("")}</div></section>` : ""}
      ${unknown.length ? `<section class="bl-sec">${secHead("rose", "alert", "Unknown, not silent", plural(unknown.length, "feed"))}<div class="panel t-rose list-panel">${unknown.map(f => `<div class="lrow"><span class="h" style="display:flex;align-items:center;gap:10px">${fav(f.id)}${esc(f.name)}</span>${ftag(f.folder)}<div class="why">${esc(f.note)}</div></div>`).join("")}</div></section>` : ""}`;
  }

  /* ── overview: the landing page. Every story with 2+ sources, ranked by a live importance score ── */
  // Score rises with sources (and more with sources added in the last two hours), and decays as a story goes quiet.
  function hotAt(s, t) {
    const arts = s.arts.filter(a => a.time <= t);
    const cp = sourcesOf(s).copyOf, feeds = new Set(arts.filter(a => !cp[a.f]).map(a => a.f)).size;
    if (feeds < 2) return null;
    const recent = new Set(arts.filter(a => a.time > t - 120).map(a => a.f)).size;
    const last = Math.max(...arts.map(a => a.time));
    return (feeds + 1.5 * recent) / Math.pow(1 + (t - last) / 240, 1.3);
  }
  const hotRank = (folder, t) => live().filter(s => s.folder === folder).map(s => ({ s, h: hotAt(s, t) })).filter(x => x.h != null).sort((a, b) => b.h - a.h).map(x => x.s);
  function growth(s, w = 100, h = 26) {
    const now = nowMin(), t0 = Math.floor(s.first / 60) * 60, range = Math.max(30, now - t0);
    const seen = new Set(), steps = [];
    s.arts.forEach(a => { if (!seen.has(a.f)) { seen.add(a.f); steps.push([a.time, seen.size]); } });
    const max = Math.max(seen.size, 4), X = t => ((t - t0) / range * w).toFixed(1), Y = n => (h - 2 - n / max * (h - 4)).toFixed(1);
    let d = `M0 ${Y(0)}`;
    steps.forEach(([t, n]) => { d += ` H${X(t)} V${Y(n)}`; });
    d += ` H${w}`;
    const tip = esc(`<b>Sources over time</b><span class='m'>1 at ${fmt(s.first)} → ${seen.size} by ${fmt(s.last)}</span>`);
    return `<span class="gwrap" data-tip="${tip}"><svg class="gspark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><path class="a" d="${d} V${h} H0 Z"/><path class="l" d="${d}"/></svg></span>`;
  }
  function favStack(s, max) {
    const ids = [...new Set(s.arts.map(a => a.f))];
    return `<span class="favstack" data-tip="${esc(`<b>${plural(ids.length, "source")}, in order</b><span class='m'>${esc(names(ids))}</span>`)}">${ids.slice(0, max).map(id => fav(id)).join("")}${ids.length > max ? `<span class="more">+${ids.length - max}</span>` : ""}</span>`;
  }
  function moveTag(s, i, base) {
    const j = base.indexOf(s);
    if (j < 0) return `<span class="mv new" data-tip="${esc("<b>New in the ranking since the last run</b>")}">NEW</span>`;
    const d = j - i, tip = `data-tip="${esc(`<b>Rank since the ${fmt(st.lastRun.at)} run</b>`)}"`;
    return d > 0 ? `<span class="mv up" ${tip}>▲${d}</span>` : d < 0 ? `<span class="mv down" ${tip}>▼${-d}</span>` : `<span class="mv same" ${tip}>–</span>`;
  }
  function viewOverview() {
    const now = nowMin(), { k, id } = scopeOf();
    const recentN = s => new Set(s.arts.filter(a => a.time > now - 60).map(a => a.f)).size;
    const sinceN = s => { const seen = new Set(s.arts.filter(a => a.time <= st.seenAt).map(a => a.f)); return new Set(s.arts.filter(a => a.time > st.seenAt && !seen.has(a.f)).map(a => a.f)).size; };
    const sinceTag = s => { const n = sinceN(s), ed = editsOf(s).filter(x => x.e.at > st.seenAt).length; return (s.first > st.seenAt ? `<span class="since">new since you looked</span>` : n ? `<span class="since">+${n} since you looked</span>` : "") + (ed ? `<span class="edtag">${I("edit")}edited</span>` : ""); };
    const entries = s => `<div class="ov-exp">${[...s.arts].sort((a, b) => a.time - b.time).map(a => `<div class="ov-entry"><span class="t">${fmt(a.time)}</span>${fav(a.f, "sm")}<a class="h" href="${esc(a.link)}" target="_blank" rel="noopener noreferrer">${esc(a.h)}<small>${esc(FD[a.f].name)}</small></a>${qBadge(a.q, a.f)}${bmBtn(a)}</div>`).join("")}
      <div class="ov-exp-foot"><button class="btn sm tone" data-act="story" data-id="${s.id}">${I("digest")}Open in digest</button></div></div>`;
    const chev = s => I("chevD", "chev" + (st.ovOpen.has(s.id) ? " open" : ""));
    const main = scopeFolders().map(fo => {
      const tone = toneOf(fo.id), base = hotRank(fo.id, st.lastRun.at);
      let list = hotRank(fo.id, now), muted = list.filter(mutedBy);
      if (!st.showMuted) list = list.filter(s => !mutedBy(s));
      if (k === "feed") list = list.filter(s => s.feeds.has(id));
      const head = secHead(tone, "folder", esc(fo.name), `${plural(list.length, "story", "stories")} · ${S.window} h`);
      if (!list.length) return `<section class="ov-sec">${head}<div class="empty">No stories with two or more sources yet.</div></section>`;
      const [lead, ...rest] = list, ln = recentN(lead);
      return `<section class="ov-sec t-${tone}">${head}
        <div class="ov-leadwrap${st.ovOpen.has(lead.id) ? " open" : ""}"><button class="ov-lead t-${tone}" data-act="ovexp" data-id="${lead.id}" aria-expanded="${st.ovOpen.has(lead.id)}">${sThumb(lead)}
          <span class="body"><span class="ov-top"><span class="rk">#1</span>${moveTag(lead, 0, base)}<span>${esc(lead.topic || fo.name)}</span></span>
            <span class="h">${esc(lead.title)}</span>${favStack(lead, 10)}
            <span class="ov-meta"><span>${srcLine(lead, feedsIn(fo.id).length)}</span>${sinceTag(lead)}${ln ? `<span><b>+${ln}</b> this hour</span>` : ""}<span>updated ${span(now - lead.last)} ago</span><span class="who">Who's reporting ${chev(lead)}</span></span>${growth(lead, 200, 34)}</span></button>
          ${st.ovOpen.has(lead.id) ? entries(lead) : ""}</div>
        ${rest.length ? `<div class="ov-list">${rest.map((s, i) => `<div class="ov-item${st.ovOpen.has(s.id) ? " open" : ""}"><button class="ov-row t-${tone}" data-act="ovexp" data-id="${s.id}" aria-expanded="${st.ovOpen.has(s.id)}"><span class="rkcol"><span class="rk">${pad2(i + 2)}</span>${moveTag(s, i + 1, base)}</span><span class="h">${esc(s.title)}<small>${esc(s.topic || fo.name)} · updated ${span(now - s.last)} ago ${sinceTag(s)}</small></span>${favStack(s, 5)}<span class="count" data-tip="${esc(`<b>${indep(s)} independent of ${s.feeds.size} outlets</b>`)}">${I("users")}${indep(s)}</span>${growth(s)}${chev(s)}</button>${st.ovOpen.has(s.id) ? entries(s) : ""}</div>`).join("")}</div>` : ""}
        ${muted.length ? `<button class="muted-row" data-act="showmuted">${I("mute")}<span>${plural(muted.length, "muted story", "muted stories")}</span><span class="tag">${st.showMuted ? "hide" : "show"}</span></button>` : ""}
      </section>`;
    }).join("");
    const editEvs = articles.filter(a => a.edits && inScope(SM[a.story])).flatMap(a => a.edits.map(e => ({ t: e.at, html: `<button class="ev t-pink${a.id === st.freshArt ? " fresh" : ""}" data-act="story" data-id="${a.story}"><span class="t">${fmt(e.at)}</span>${fav(a.f, "sm")}<span class="what"><b>${esc(short(FD[a.f].name))}</b> changed a ${e.field === "title" ? "headline" : "summary"}</span><span class="h">${esc(e.field === "title" ? e.now : a.h)}</span></button>` })));
    const artEvs = articles.filter(a => inScope(SM[a.story])).sort((a, b) => b.time - a.time || b.id - a.id).slice(0, 40).map(a => {
      const s = SM[a.story], before = s.arts.filter(x => x.time < a.time || (x.time === a.time && x.id < a.id));
      const n = new Set([...before.map(x => x.f), a.f]).size;
      const verb = !before.length ? (s.feeds.size > 1 ? "started a story" : "new story") : before.some(x => x.f === a.f) ? "follow-up" : `joined · <span class="k">${n} sources</span>`;
      return { t: a.time, html: `<button class="ev t-${toneOf(s.folder)}${a.id === st.freshArt && !a.edits ? " fresh" : ""}" data-act="story" data-id="${s.id}"><span class="t">${fmt(a.time)}</span>${fav(a.f, "sm")}<span class="what"><b>${esc(short(FD[a.f].name))}</b> ${verb}</span><span class="h">${esc(before.length ? s.title : a.h)}</span></button>` };
    });
    const evs = [...editEvs, ...artEvs].sort((a, b) => b.t - a.t).slice(0, 40).map(x => x.html).join("");
    const all = live().filter(s => inScope(s) && indep(s) >= 2);
    const sNew = all.filter(s => s.first > st.seenAt).length, sGrew = all.filter(s => s.first <= st.seenAt && sinceN(s)).length;
    const sEd = articles.filter(a => a.edits && inScope(SM[a.story])).reduce((n, a) => n + a.edits.filter(e => e.at > st.seenAt).length, 0);
    const since = !(sNew || sGrew || sEd) ? "" : `<div class="since-bar">${I("eye")}<span>Since you last looked at <b>${fmt(st.seenAt)}</b>: <b>${sNew}</b> new · <b>${sGrew}</b> grew · <b>${sEd}</b> ${sEd === 1 ? "edit" : "edits"}</span><button class="btn sm ghost" data-act="markseen">Mark all seen</button></div>`;
    return `${since}<div class="ov"><div class="ov-main">${main}</div><aside class="ov-side">${secHead("slate", "radio", "Live log", held.length ? "live" : "caught up")}<div class="panel t-slate ov-log"><div class="events">${evs}</div></div></aside></div>`;
  }

  /* ── saved ── */
  function viewSaved() {
    const list = savedInScope();
    if (!list.length) return `<div class="empty" style="padding-top:80px">${SAVED.length ? "Nothing saved in this folder." : "Nothing saved yet. Bookmark any article from the Overview, the Wire or Headlines."}</div>`;
    return `<div class="feed-cards">${list.map(x => {
      const f = FD[x.f];
      return `<div class="fcard t-${toneOf(f.folder)}">${thumb(x.img)}<div class="body"><div class="ft">${ftag(f.folder)}<span>${esc(short(f.name))}</span></div><a class="h" href="${esc(x.link)}" target="_blank" rel="noopener noreferrer">${esc(x.h)}</a>${x.text ? `<div class="sn">${esc(x.text)}</div>` : ""}<div class="ft"><span>${esc(x.t)}</span><span>saved ${esc(x.savedAt)}</span><button class="bm-btn on" data-act="unsave" data-link="${esc(x.link)}" aria-label="Remove bookmark" data-tip="${esc("<b>Remove</b>")}" style="margin-left:auto">${I("bookmark")}</button></div></div></div>`;
    }).join("")}</div>`;
  }

  /* ── coverage grid ── */
  function viewCoverage() {
    const { k, id } = scopeOf();
    return `<div class="toolbar">${seg("cgn", st.cgN, [[8, "Top 8"], [12, "Top 12"], ["all", "All 2+"]])}${k === "feed" ? `<span class="tag">Highlighting ${esc(FD[id].name)}</span>` : ""}</div>`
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

  /* ── headlines ── */
  function viewHeadlines() {
    const { k } = scopeOf();
    return `<div class="toolbar"><label class="search-box">${I("search")}<input type="search" id="hlSearch" placeholder="Filter headlines" value="${esc(st.hlQ)}" aria-label="Filter headlines"></label>
      ${k === "feed" ? `<button class="btn sm" data-act="feedcfg" data-f="${scopeOf().id}">${I("settings")}Feed settings</button>` : seg("hlgroup", st.hlGroup, [["story", "By story"], ["feed", "By feed"], ["hour", "By hour"]])}
      ${seg("hlqual", st.hlQual, [["all", "All"], ["F", "Full"], ["P", "Partial"], ["T", "Teaser"]])}</div><div id="hlResults">${headlineResults()}</div>`;
  }
  function markText(text, q) {
    if (!q) return esc(text);
    const lo = text.toLowerCase(); let out = "", i = 0, j;
    while ((j = lo.indexOf(q, i)) !== -1) { out += esc(text.slice(i, j)) + `<mark>${esc(text.slice(j, j + q.length))}</mark>`; i = j + q.length; }
    return out + esc(text.slice(i));
  }
  function headlineResults() {
    const q = st.hlQ.trim().toLowerCase(), { k, id } = scopeOf();
    const arts = articles.filter(a => (k === "all" || (k === "folder" && FD[a.f].folder === id) || (k === "feed" && a.f === id)) && (st.hlQual === "all" || a.q === st.hlQual) && (!q || a.h.toLowerCase().includes(q)));
    if (!arts.length) return `<div class="empty">No headlines match.</div>`;
    if (k === "feed") return `<div class="feed-cards">${[...arts].sort((a, b) => b.time - a.time).map(a => { const s = SM[a.story]; return `<div class="fcard t-${toneOf(s.folder)}">${thumb(a.img)}<div class="body"><a class="h" href="${esc(a.link)}" target="_blank" rel="noopener noreferrer">${markText(a.h, q)}</a>${a.text ? `<div class="sn">${esc(a.text)}</div>` : ""}<div class="ft"><span>${fmt(a.time)}</span>${qBadge(a.q, a.f)}${s.feeds.size > 1 ? `<button class="chip plain" data-act="story" data-id="${s.id}">In a ${s.feeds.size}-source story</button>` : "<span>only here</span>"}<span style="margin-left:auto">${bmBtn(a)}</span></div></div></div>`; }).join("")}</div>`;
    const groups = new Map(), keyOf = a => st.hlGroup === "story" ? a.story : st.hlGroup === "feed" ? a.f : Math.floor(a.time / 60);
    arts.forEach(a => { const kk = keyOf(a); if (!groups.has(kk)) groups.set(kk, []); groups.get(kk).push(a); });
    let entries = [...groups.entries()];
    if (st.hlGroup === "story") entries.sort((a, b) => FOLDERS.indexOf(FM[SM[a[0]].folder]) - FOLDERS.indexOf(FM[SM[b[0]].folder]) || rankCmp(SM[a[0]], SM[b[0]]));
    else if (st.hlGroup === "feed") entries.sort((a, b) => FD[a[0]].idx - FD[b[0]].idx);
    else entries.sort((a, b) => b[0] - a[0]);
    const row = a => `<div class="hl-row${mutedBy(SM[a.story]) ? " muted" : ""}"><span class="t">${fmt(a.time)}</span>${fav(a.f)}<a class="h" href="${esc(a.link)}" target="_blank" rel="noopener noreferrer">${markText(a.h, q)}<small>${esc(FD[a.f].name)}</small></a><span class="end">${qBadge(a.q, a.f)}${bmBtn(a)}</span></div>`;
    return entries.map(([kk, list]) => {
      list.sort((a, b) => a.time - b.time);
      let head, tone;
      if (st.hlGroup === "story") { const s = SM[kk]; tone = toneOf(s.folder); head = `${ftag(s.folder)}<button data-act="story" data-id="${s.id}"><h3>${esc(s.title)}</h3></button>`; }
      else if (st.hlGroup === "feed") { tone = toneOf(FD[kk].folder); head = `${fav(kk, "lg")}<h3>${esc(FD[kk].name)}</h3>${ftag(FD[kk].folder)}`; }
      else { tone = "slate"; head = `<h3 style="font-family:var(--mono);font-size:13px">${fmt(kk * 60)}–${fmt(kk * 60 + 60)}</h3>`; }
      return `<div class="hl-group t-${tone}"><header>${head}<span class="n">${plural(list.length, "article")}</span></header>${list.map(row).join("")}</div>`;
    }).join("");
  }

  /* ── sources ── */
  function viewSources() {
    const q = { F: 0, P: 0, T: 0 }; articles.forEach(a => { q[a.q]++; });
    const card = f => {
      const mine = articles.filter(a => a.f === f.id), mq = { F: 0, P: 0, T: 0 }; mine.forEach(a => { mq[a.q]++; });
      const latest = mine.reduce((m, a) => Math.max(m, a.time), 0);
      const inStories = live().filter(s => indep(s) >= 2 && s.feeds.has(f.id)).length;
      const status = f.health === "err" ? `<span class="err">${I("alert")}<span>${esc(f.note)}</span></span>` : f.health === "warn" ? `<span class="warn">${I("clock")}<span>${esc(f.note)}</span></span>` : `<span style="flex:1">latest item ${latest ? fmt(latest) : "none today"} · fetched ${fmt(st.lastRun.at)}</span>`;
      return `<div class="card t-${toneOf(f.folder)}" style="${f.paused ? "opacity:.55" : ""}">
        <div class="card-top">${fav(f.id, "lg")}<div class="meta"><div class="name">${esc(f.name)}</div><div class="desc">${f.video ? "YouTube channel" : esc(f.domain)}${paywalled(f.id) ? " · paywalled" : ""}${cfgOf(f.id).tags.length ? " · " + esc(cfgOf(f.id).tags.join(", ")) : ""}</div></div><span class="dot ${f.paused ? "off" : f.health}"></span><button class="icon-btn sm" data-act="feedcfg" data-f="${f.id}" aria-label="Feed settings" data-tip="${esc("<b>Feed settings</b>")}">${I("settings")}</button></div>
        <div class="src-tags"><span class="chip plain"><small>folder</small>${esc(FM[f.folder].name)}</span><span class="chip plain"><small>type</small>${esc(f.type)}</span><span class="chip plain"><small>country</small>${esc(f.country)}</span></div>
        <div class="src-stats"><div class="stat t-sky"><div class="v">${mine.length}</div><div class="l">today</div></div><div class="stat t-green"><div class="v">${pct(mq.F, mine.length)}<small>%</small></div><div class="l">full text</div></div><div class="stat t-teal"><div class="v">${inStories}</div><div class="l">in stories</div></div></div>
        <div class="qbar">${["F", "P", "T"].filter(k => mq[k]).map(k => `<i class="${k}" style="flex:${mq[k]}"></i>`).join("")}</div>
        <div class="src-status">${status}<button class="switch" role="switch" aria-checked="${!f.paused}" aria-label="Fetch ${esc(f.name)}" data-act="pause" data-o="${f.id}"></button></div>
      </div>`;
    };
    return `<div class="kpis">${kpi("sky", "rss", "Feeds", FEEDS.length, `${FOLDERS.length} folders`)}${kpi("green", "check", "Healthy", FEEDS.filter(f => f.health === "ok").length, "fetched this hour")}${kpi("rose", "alert", "Failing", FEEDS.filter(f => f.health === "err").length, "HTTP errors")}${kpi("amber", "clock", "Stale", FEEDS.filter(f => f.health === "warn").length, "no new items")}${kpi("indigo", "layers", "Articles today", articles.length, `${q.F} full · ${q.P} part · ${q.T} teaser`)}${kpi("orange", "server", "Reader", esc(S.reader), esc(S.readerUrl.replace(/^https?:\/\//, "")))}</div>
      <div class="toolbar"><span class="qlegend"><span><i style="background:var(--c-green)"></i>full text</span><span><i style="background:var(--c-amber)"></i>partial</span><span><i style="background:var(--c-slate)"></i>teaser</span></span><span style="flex:1"></span><button class="btn primary" data-act="addfeed">${I("plus")}Add feed</button></div>
      ${FOLDERS.map(fo => `<section style="margin-bottom:28px">${secHead(toneOf(fo.id), "folder", esc(fo.name), plural(feedsIn(fo.id).length, "feed"))}<div class="cards">${feedsIn(fo.id).map(card).join("")}</div></section>`).join("")}`;
  }

  /* ── pipeline ── */
  const STAGES = [
    { k: "ingest", name: "Ingest", icon: "rss", tone: "sky" }, { k: "quality", name: "Text quality", icon: "layers", tone: "amber" },
    { k: "embed", name: "Embed", icon: "cpu", tone: "indigo" }, { k: "cluster", name: "Cluster", icon: "grid", tone: "violet" },
    { k: "tally", name: "Tally", icon: "hash", tone: "teal" }, { k: "extract", name: "Extract", icon: "zap", tone: "orange", llm: true },
    { k: "verify", name: "Verify", icon: "shield", tone: "green" }, { k: "diff", name: "Diff", icon: "neq", tone: "pink" },
    { k: "render", name: "Render", icon: "digest", tone: "slate" },
  ];
  function stageValues() {
    const t = totals(), q = { F: 0, P: 0, T: 0 }; articles.forEach(a => { q[a.q]++; });
    return {
      ingest: [runs[0].newItems, `new · ${t.healthy} feeds ok`], quality: [`${q.F}·${q.P}·${q.T}`, "full · part · tease"],
      embed: [t.arts, esc(S.embedder)], cluster: [t.stories, `${t.copies} ${t.copies === 1 ? "copy" : "copies"} grouped`],
      tally: [multi().length, "2+ sources · no LLM"], extract: [llmOn() ? t.tierB : "off", llmOn() ? esc(modelName()) : "tally-only"],
      verify: [t.ok, `${t.moved} moved · ${t.bad} dropped`], diff: [t.differ, "figures differ"], render: [I("check"), `ntfy → ${esc(S.ntfy)}`],
    };
  }
  function stagesHTML() {
    const v = stageValues(), r = st.run;
    return STAGES.map((s, i) => {
      const cls = r.active ? (i === r.stage ? "active" : i > r.stage ? "wait" : "") : "";
      const val = r.active && i >= r.stage ? (i === r.stage ? Math.round(r.prog * 100) + "%" : "–") : v[s.k][0];
      return `<div class="stage t-${s.tone} ${cls}"><div class="st-top">${I(s.icon)}${s.llm ? '<span class="llm">LLM</span>' : ""}</div><div class="st-name">${s.name}</div><div class="st-v">${val}</div><div class="st-s">${v[s.k][1]}</div>${r.active && i === r.stage ? `<div class="progress"><i style="width:${Math.round(r.prog * 100)}%"></i></div>` : ""}</div>`;
    }).join("");
  }
  const logHTML = () => st.log.length ? st.log.map(l => `<div><span class="ts">${l.ts}</span>${l.html}</div>`).join("") : `<div><span class="ts">${fmt(st.lastRun.at)}</span>Run #${st.lastRun.n} finished. Press <span class="k">Run now</span> to watch one live.</div>`;
  function viewPipeline() {
    const metric = (tone, title, note, key, unit, digits = 0) => { const max = Math.max(...BENCH.map(b => b[key])); return `<div class="bench-metric t-${tone}"><h5><span>${title}</span><span>${note}</span></h5>${BENCH.map(b => `<div class="bench-row${b.model === S.model ? " cur" : ""}"><span>${esc(b.model)}</span><span class="bar"><i style="width:${(b[key] / max * 100).toFixed(1)}%"></i></span><span class="v">${b[key].toFixed(digits)}${unit}</span></div>`).join("")}</div>`; };
    return `<div class="stages" id="stages">${stagesHTML()}</div>
      <div class="p-grid">
        <section class="panel t-sky s7"><header><h3>${I("pipeline")}Run log</h3><span class="pmeta">${st.run.active ? "live · demo speed" : `run #${st.lastRun.n}`}</span></header><div class="log" id="log">${logHTML()}</div></section>
        <section class="panel t-indigo s5"><header><h3>${I("server")}Workers</h3><span class="pmeta">LLM job queue</span></header>
          <div class="worker t-green">${I("server")}<div class="meta"><div class="name">homelab-cpu</div><div class="desc">i5-8500T · 32 GB DDR4 · CPU only · ${esc(S.model)}</div></div><span class="dot ok"></span></div>
          <div class="worker t-violet">${I("monitor")}<div class="meta"><div class="name">desktop-gpu</div><div class="desc">${st.gpu ? "online · takes extraction jobs while idle" : "offline · last seen Sat 21:14"}</div></div><button class="switch" role="switch" aria-checked="${st.gpu}" aria-label="Desktop worker online" data-act="gpu"></button></div>
          <div class="bench-metric" style="margin-top:14px"><h5><span style="color:var(--muted)">Where the time goes, per article</span><span>${st.gpu ? "GPU" : "CPU"}</span></h5>
            <div class="split">${st.gpu ? '<i class="a" style="flex:38">prompt 38%</i><i class="b" style="flex:62">generate 62%</i>' : '<i class="a" style="flex:81">prompt processing 81%</i><i class="b" style="flex:19">gen 19%</i>'}</div>
            <p class="note" style="margin:0">${st.gpu ? "With a GPU, prompt processing stops being the bottleneck." : `Prompt processing is the bottleneck on CPU. Input is cut to ~${S.trunc} tokens and num_ctx is ${S.numCtx}.`}</p></div></section>
        <section class="panel t-teal s7"><header><h3>${I("clock")}Run history</h3></header>
          <div style="overflow:auto"><table class="tbl"><thead><tr><th>Run</th><th>At</th><th class="r">New</th><th class="r">Stories</th><th class="r">Tier B</th><th class="r">Quotes</th><th class="r">Dropped</th><th>Model</th><th>Prompt</th><th class="r">Took</th></tr></thead>
          <tbody>${runs.map((r, i) => `<tr class="${i === 0 && st.freshRun ? "fresh" : ""}"><td><span class="dot ${r.status}" style="display:inline-block;margin-right:8px;width:6px;height:6px" ${r.note ? `data-tip="${esc(`<b>${esc(r.note)}</b>`)}"` : ""}></span><b>#${r.n}</b></td><td>${r.at}</td><td class="r">${r.newItems}</td><td class="r">${r.stories}</td><td class="r">${r.tierB}</td><td class="r">${r.facts}</td><td class="r">${r.dropped}</td><td>${esc(r.model)}</td><td>${r.prompt}</td><td class="r">${r.dur}</td></tr>`).join("")}</tbody></table></div></section>
        <section class="panel t-orange s5"><header><h3>${I("cpu")}Model benchmark</h3><span class="pmeta">illustrative</span></header>
          <div class="bench">${metric("green", "Quotes that pass the gate", "higher is better", "verified", "%")}${metric("orange", "Seconds per article on CPU", "lower is better", "sec", "s")}${metric("violet", "Facts per article", "", "facts", "", 1)}${metric("indigo", "RAM", "", "ram", " GB", 1)}</div></section>
      </div>`;
  }
  function paintRun() {
    renderStrip(); renderTop();
    if (st.view === "pipeline") { const s = $("#stages"); if (s) s.innerHTML = stagesHTML(); const l = $("#log"); if (l) { l.innerHTML = logHTML(); l.scrollTop = l.scrollHeight; } }
  }
  const logLine = html => { st.log.push({ ts: fmt(nowMin()), html }); if (st.log.length > 200) st.log.shift(); };
  async function startRun() {
    if (st.run.active) return;
    const r = st.run = { active: true, stage: 0, prog: 0 };
    st.log = []; st.freshRun = false;
    const n = st.lastRun.n + 1, started = nowMin();
    const fresh = articles.filter(a => a.arrived);
    const q = { F: 0, P: 0, T: 0 }; fresh.forEach(a => { q[a.q]++; });
    const cands = live().filter(s => s.facts && indep(s) >= cutoffOf(s.folder)).sort(rankCmp).slice(0, S.cap);
    const per = S.provider === "api" ? 3 : st.gpu ? 7 : 21;
    let exSec = 0;
    logLine(`<span class="k">run #${n}</span> started · ${esc(modelName())} · prompt v7`);
    const plan = [
      [1300, [`fetch ${FEEDS.length} feeds via ${esc(S.reader)} · since ${fmt(st.lastRun.at)}`, ...FEEDS.filter(f => f.health === "err").map(f => `<span class="e">error</span> ${esc(f.name)}: ${esc(f.note)}`), ...FEEDS.filter(f => f.health === "warn").map(f => `<span class="w">stale</span> ${esc(f.name)}`), `<span class="ok">${plural(fresh.length, "new article")}</span>`]],
      [600, [`conditional GET: ${FEEDS.filter(f => f.health === "ok" && cfgOf(f.id).cond).length - Math.min(fresh.length, 9)} feeds answered 304 Not Modified`, `text_quality: ${q.F} full · ${q.P} partial · ${q.T} teaser · ${FEEDS.filter(f => paywalled(f.id)).length} feeds paywalled`]],
      [900, [`embed ${plural(fresh.length, "article")} · ${esc(S.embedder)} · CPU`]],
      [900, [`cluster ${S.perFolder ? "within each folder" : "across all folders"} · ${S.window}h window · threshold ${S.sim.toFixed(2)}`, ...FOLDERS.map(fo => `${esc(fo.name)}: ${plural(live().filter(s => s.folder === fo.id).length, "story", "stories")}, ${multi(fo.id).length} with 2+ sources`)]],
      [400, [`syndication: ${plural(totals().copies, "copy", "copies")} grouped, counted once`, `edits: ${plural(totals().edits, "changed item")} on known URLs`, `tally · coverage and “not covered by” for ${plural(multi().length, "story", "stories")}`]],
      [llmOn() ? (S.provider === "api" ? 2200 : st.gpu ? 2600 : 4000) : 300, llmOn() ? cands.map(s => {
        const k = Math.min(s.feeds.size, 6); exSec += k * per;
        return `extract ${clusterId(s)} [${esc(FM[s.folder].name)} · ${esc(modelFor(s.folder))}] “${esc(s.title.slice(0, 44))}${s.title.length > 44 ? "…" : ""}” · ${k} articles${st.gpu && srand(s.id + n) > .3 ? " → desktop-gpu" : ""}`;
      }) : ["LLM off · skipping extraction (tally-only mode)"]],
      [700, [`support check · quote found, numbers match, attribution kept · matching: ${S.gate}`]],
      [600, ["fact-level embed + diff: shared, unique, differing figures"]],
      [500, ["render static digest", `ntfy → ${esc(S.ntfy)} · “Digest ready”`]],
    ];
    paintRun();
    for (let i = 0; i < plan.length; i++) {
      r.stage = i; r.prog = 0; paintRun();
      const [ms, lines] = plan[i];
      for (let j = 0; j < lines.length; j++) {
        await sleep(ms / Math.max(1, lines.length));
        r.prog = (j + 1) / lines.length; logLine(lines[j]);
        if (i === 6 && j === lines.length - 1) { const t = totals(); logLine(`<span class="ok">${t.ok} quotes verified</span> · <span class="k">${t.moved} re-attributed</span> · <span class="e">${t.bad} dropped</span>`); }
        paintRun();
      }
    }
    assignTiers();
    stories.forEach(s => { setTitle(s); s.live = 0; });
    const t = totals(), took = 40 + fresh.length * 0.3 + exSec + 8;
    articles.forEach(a => { a.arrived = false; });
    runs.unshift({ n, at: fmt(started), status: "ok", note: "", newItems: fresh.length, stories: t.stories, tierB: t.tierB, facts: t.ok, dropped: t.bad, model: modelName(), prompt: "v7", dur: durStr(took) });
    if (runs.length > 10) runs.pop();
    st.lastRun = { n, at: Math.floor(nowMin()), maxArt: Math.max(...articles.map(a => a.id)) };
    logLine(`<span class="ok">run #${n} finished</span> · ${durStr(took)} of real time on this host`);
    st.run = { active: false, stage: -1, prog: 0 }; st.freshRun = true;
    renderAll(true);
    toast("green", "bell", `Digest ready · run #${n} · ntfy sent to ${S.ntfy}`);
  }

  /* ── settings ── */
  const ACCENTS = [["Amber", 32, 92], ["Ember", 12, 85], ["Signal", 150, 62], ["Ice", 200, 80], ["Violet", 262, 70], ["Newsprint", 40, 10]];
  const TONES = ["sky", "pink", "green", "amber", "violet", "teal", "indigo", "orange", "rose", "slate"];
  function estimate() {
    const q = live().filter(s => indep(s) >= cutoffOf(s.folder)).sort(rankCmp), take = q.slice(0, S.cap);
    const arts = take.reduce((n, s) => n + Math.min(s.feeds.size, 6), 0), sec = arts * (S.provider === "api" ? 3 : 21);
    return `At <b>${S.cutoff}+ sources</b>, <b>${q.length}</b> of today's stories qualify and the cap takes <b>${take.length}</b>. That's about <b>${arts}</b> articles, roughly <b>${durStr(sec)}</b> of ${S.provider === "api" ? "API" : "CPU"} time per day.`;
  }
  const field = (label, ctl, hint = "") => `<div class="field"><span class="lab">${label}</span><div>${ctl}</div>${hint ? `<div class="hint">${hint}</div>` : ""}</div>`;
  const input = (k, type = "text", attrs = "") => `<input type="${type}" data-set="${k}" value="${esc(S[k])}" ${attrs}>`;
  const select = (k, opts) => `<select data-set="${k}">${opts.map(o => `<option ${String(S[k]) === String(o) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  const SHOW = { trunc: v => `${v} tok`, cutoff: v => `${v}+`, cap: v => `${v}/day`, sim: v => (+v).toFixed(2), grain: v => Math.round(v * 100) + "%", glow: v => Math.round(v * 100) + "%" };
  const range = (k, min, max, step) => `<div class="range"><input type="range" data-set="${k}" min="${min}" max="${max}" step="${step}" value="${S[k]}"><output data-out="${k}">${SHOW[k](S[k])}</output></div>`;
  const toggle = k => `<button class="switch" role="switch" aria-checked="${!!S[k]}" data-act="toggle" data-k="${k}"></button>`;
  const segSet = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="set" data-k="${k}" data-val="${v}" aria-pressed="${String(S[k]) === String(v)}">${l}</button>`).join("")}</div>`;
  function viewSettings() {
    const conn = st.conn ? `<span class="tag" style="margin-left:10px;color:${st.conn === "…" ? "var(--faint)" : "var(--ok)"}">${esc(st.conn)}</span>` : "";
    const model = S.provider === "local"
      ? field("Ollama endpoint", input("ollamaUrl"), "num_ctx is set explicitly on every request.") + field("Model", select("model", BENCH.map(b => b.model)), "Benchmarked on 20 hand-picked clusters; see Pipeline.") + field("num_ctx", select("numCtx", [2048, 4096, 8192])) + field("Input truncation", range("trunc", 500, 2000, 250), "Most facts live in the opening paragraphs.") + field("", `<button class="btn" data-act="testconn">${I("zap")}Test connection</button>${conn}`)
      : S.provider === "api"
        ? field("Provider", select("apiProvider", ["Anthropic", "OpenAI-compatible"])) + field("Base URL", input("apiBase")) + field("API key", input("apiKey", "password", 'placeholder="Paste a key" autocomplete="off"'), "Kept on the server; never sent back to the browser.") + field("Model", input("apiModel", "text", 'placeholder="claude-haiku-5-5"')) + `<div class="warnbox">${I("alert")}<span>With an API, the first ~${S.trunc} tokens of each Tier B article leave your network. Coverage, blindspots and headlines never need a model.</span></div>` + field("", `<button class="btn" data-act="testconn">${I("zap")}Test connection</button>${conn}`)
        : `<div class="callout t-slate" style="margin-top:6px">${I("info")}<div><h4>Tally-only mode</h4><p>Digest, coverage, timeline, blindspots and headlines all work without a model. Fact extraction is skipped.</p></div></div>`;
    return `<div class="set-grid">
      <div class="set-col">
      <section class="panel t-orange"><header><h3>${I("cpu")}Model</h3><span class="pmeta">local model or your own API key</span></header>${field("Provider", segSet("provider", [["local", "Local · Ollama"], ["api", "API key"], ["off", "Off"]]))}${model}</section>
      <section class="panel t-green"><header><h3>${I("zap")}Extraction</h3><span class="pmeta">Tier B</span></header>
        ${field("Importance cutoff", range("cutoff", 2, 8, 1), "Independent sources needed before facts are extracted. Folders can override.")}${field("Daily cap", range("cap", 1, 30, 1), "Hard limit on clusters sent to the model each day.")}
        ${field("Quote matching", select("gate", ["normalized", "strict"]), "normalized ignores curly quotes, case and whitespace.")}${field("Show dropped facts", toggle("showDropped"), "Every fact also has to carry its quote's numbers and keep its attribution. Rules only, no model.")}
        <div class="est" id="est">${estimate()}</div></section>
      <section class="panel t-sky"><header><h3>${I("folder")}Folders</h3><span class="pmeta">synced from ${esc(S.reader)}</span></header>
        ${FOLDERS.map(fo => { const r = S.folderRules[fo.id] || {}, sel = (k, opts) => `<select data-frule="${fo.id}:${k}" aria-label="${k}">${opts.map(([v, l]) => `<option value="${v}" ${String(r[k] || "") === String(v) ? "selected" : ""}>${l}</option>`).join("")}</select>`;
          return `<div class="folder-row t-${toneOf(fo.id)}"><span class="nm">${I("folder")}${esc(fo.name)}<span class="tag">${plural(feedsIn(fo.id).length, "feed")}</span></span><div class="swatches">${TONES.map(t => `<button data-act="ftone" data-f="${fo.id}" data-t="${t}" aria-pressed="${toneOf(fo.id) === t}" aria-label="${t}" style="--c:var(--c-${t})"><i></i></button>`).join("")}</div>
            <div class="rules"><label><span>Cutoff</span>${sel("cutoff", [["", `Default · ${S.cutoff}+`], ...[2, 3, 4, 5, 6, 8].map(n => [n, n + "+"])])}</label><label><span>Schedule</span>${sel("schedule", [["", "Default"], ["Every 30 min", "30 min"], ["Hourly", "Hourly"], ["Every 3 hours", "3 hours"]])}</label><label><span>Model</span>${sel("model", [["", "Default"], ...BENCH.map(b => [b.model, b.model])])}</label></div></div>`; }).join("")}
        ${field("Cluster within folders", toggle("perFolder"), "Stories only form inside one folder.")}</section>
      <section class="panel t-slate"><header><h3>${I("mute")}Mute</h3><span class="pmeta">collapsed, still counted</span></header>
        <div class="mute-box">${S.mute.map(w => `<span class="chip plain">${esc(w)}<button data-act="unmute" data-w="${esc(w)}" aria-label="Unmute ${esc(w)}">${I("x")}</button></span>`).join("")}<input id="muteIn" placeholder="${S.mute.length ? "Add a word" : "Add a word, e.g. GTA"}" aria-label="Mute a word"></div>
        <p class="note">Stories whose headlines contain a muted word fold into one line in each list. Coverage numbers ignore mutes.</p></section>
      </div>
      <div class="set-col">
      <section class="panel t-violet"><header><h3>${I("grid")}Clustering</h3><span class="pmeta">no LLM</span></header>
        ${field("Rolling window", segSet("window", [[48, "48 h"], [72, "72 h"]]))}${field("Similarity threshold", range("sim", 0.7, 0.9, 0.01), "Cosine similarity needed to join a story.")}
        ${field("Embedder", select("embedder", ["multilingual-e5-small", "bge-m3", "nomic-embed-text"]))}${field("Entity / time check", toggle("sanity"), "Refuse merges that share no named entity or are over 36 h apart.")}</section>
      <section class="panel t-teal"><header><h3>${I("rss")}Ingest &amp; notify</h3></header>
        ${field("Reader", select("reader", ["Miniflux", "FreshRSS", "Built-in"]))}${field("Reader URL", input("readerUrl"))}
        ${field("Full text", segSet("fulltext", [["reader", "Reader scraper"], ["own", "Own extractor"], ["feed", "Feed only"]]))}${field("Schedule", select("schedule", ["Every 30 min", "Hourly", "Every 3 hours"]))}
        ${field("Sync read state", toggle("syncRead"), `Opening a story marks its articles read in ${esc(S.reader)}.`)}${field("Bookmarks as stars", toggle("syncStars"), `Saved articles are starred in ${esc(S.reader)}, both ways.`)}
        ${field("ntfy topic", input("ntfy"))}${field("Only changes", toggle("ntfyChanges"), "Ping only for stories that grew or were edited since the last digest.")}${field("", `<button class="btn" data-act="ntfytest">${I("bell")}Send test ping</button>`)}</section>
      <section class="panel t-accent"><header><h3>${I("sun")}Appearance</h3></header>
        ${field("Theme", segSet("theme", [["dark", "Dark"], ["light", "Light"], ["system", "System"]]))}
        ${field("Brand accent", `<div class="swatches">${ACCENTS.map(([nm, h, s]) => `<button data-act="accent" data-h="${h}" data-s="${s}" aria-pressed="${S.hue === h && S.sat === s}" aria-label="${nm}" data-tip="${esc(`<b>${nm}</b>`)}" style="--c:hsl(${h} ${s}% 60%)"><i></i></button>`).join("")}</div>`, "Navigation and buttons. Modules keep their own colours.")}
        ${field("Film grain", range("grain", 0, 0.3, 0.01))}${field("Glow", range("glow", 0, 1.6, 0.1))}
        ${field("", `<button class="btn" data-act="reset">${I("refresh")}Reset settings</button>`)}</section>
      <section class="panel t-indigo"><header><h3>${I("download")}Data</h3></header>
        ${field("Import OPML", `<label class="btn">${I("upload")}Choose file<input type="file" id="opmlIn" accept=".opml,.xml,text/xml" hidden></label>`, "Adds feeds and folders from your reader's export. Duplicates are skipped.")}
        ${field("Export", `<button class="btn" data-act="export">${I("download")}Config and bookmarks</button>`, "One JSON file: settings, folders, feeds with your tags, and saved articles.")}</section>
      </div>
    </div>`;
  }
  function applySettings() {
    const root = document.documentElement;
    const theme = S.theme === "system" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : S.theme;
    const changed = root.dataset.theme !== theme;
    root.dataset.theme = theme;
    root.style.setProperty("--hue", S.hue); root.style.setProperty("--acc-s", S.sat + "%");
    root.style.setProperty("--grain", S.grain); root.style.setProperty("--glow", S.glow);
    $('meta[name="theme-color"]').content = theme === "light" ? "#f5f2ea" : "#000000";
    if (changed) grain.build();
  }

  /* ── film grain ── */
  const grain = (() => {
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

  /* ── the wire: real items published after the demo start time arrive one by one ── */
  function applyEdit(e) {
    const a = articles.find(x => x.id === e.id); if (!a) return;
    const at = toMin(e.seen);
    if (at > nowMin()) clockOff += at - nowMin();
    const ed = { field: e.field, was: e.field === "title" ? a.h : a.text, now: e.now, at };
    (a.edits = a.edits || []).push(ed);
    if (e.field === "title") a.h = e.now; else a.text = e.now;
    const s = SM[a.story]; setTitle(s);
    st.wire.unshift({ a, edit: ed, fresh: true }); st.freshArt = a.id;
    renderStrip(); renderSide(); renderTop();
    if (st.view === "digest") { const list = $("#dList"); if (list) { const y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y; } if (st.sel === s.id) rerenderReader(); }
    if (st.view === "overview") renderView(true);
    st.wire.forEach(w => { w.fresh = false; });
    toast("pink", "edit", `${short(FD[a.f].name)} changed a ${e.field === "title" ? "headline" : "summary"} after publishing`);
  }
  function nextWire() {
    const a = held.shift();
    if (!a) { if (st.view === "digest" && st.tab === "wire") $("#dList").innerHTML = listHTML(); return; }
    if (a.edit) { applyEdit(a.edit); setTimeout(nextWire, 5000 + Math.random() * 3000); return; }
    if (FD[a.f].paused) { setTimeout(nextWire, 500); return; }
    if (a.time > nowMin()) clockOff += a.time - nowMin();   // the demo clock catches up with the item
    const s = place(a);
    a.arrived = true; st.freshArt = a.id;
    if (s.feeds.size > 1) s.live++;
    setTitle(s);
    st.wire.unshift({ a, sim: s.feeds.size > 1 ? 0.8 + srand(a.id) * 0.12 : 0, fresh: true });
    const before = { ...(s._srcPrev || {}) }, cpf = sourcesOf(s).copyOf[a.f];
    const newlyCopied = Object.keys(sourcesOf(s).copyOf).filter(f => f !== a.f && !before[f] && sourcesOf(s).copyOf[f] === a.f);
    s._srcPrev = { ...sourcesOf(s).copyOf };
    renderStrip(); renderRail(); renderSide(); renderTop();
    if (st.view === "digest") {
      const list = $("#dList"); if (list) { const y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y; }
      $(`.s-card[data-sid="${s.id}"]`)?.classList.add("pulse");
      if (st.sel === s.id && !st.extracting) rerenderReader();
    }
    if (st.view === "overview") renderView(true);
    st.wire.forEach(w => { w.fresh = false; });
    if (newlyCopied.length) toast("teal", "copy", `${short(FD[newlyCopied[0]].name)} ran ${short(FD[a.f].name)}'s copy · now counted once`);
    else if (s.feeds.size > 1) toast(toneOf(s.folder), cpf ? "copy" : "radio", cpf ? `${short(FD[a.f].name)} ran ${short(FD[cpf].name)}'s copy · counted once` : `${short(FD[a.f].name)} joined “${s.title.slice(0, 52)}${s.title.length > 52 ? "…" : ""}”`);
    setTimeout(nextWire, 5000 + Math.random() * 3000);
  }

  /* ── on-demand extraction ── */
  function extractive(s) {
    const cp = sourcesOf(s).copyOf, feeds = [...new Set(s.arts.map(a => a.f))].filter(f => !cp[f]);
    const sents = feeds.flatMap(f => s.arts.filter(a => a.f === f).flatMap(a => a.text.split(/(?<=[.!?])\s+|\n+/))
      .map(t => t.trim()).filter(t => t.length >= 40 && t.length <= 260 && !/\?$|^(continue reading|read more)/i.test(t)).map(t => ({ f, t, w: words(t) })));
    const ov = (x, y) => { let n = 0; x.forEach(w => { if (y.has(w)) n++; }); return n / Math.max(1, Math.min(x.size, y.size)); };
    const used = new Set(), shared = [], unique = [];
    sents.forEach((a, i) => {
      if (used.has(i)) return;
      const grp = sents.map((b, j) => ({ b, j })).filter(({ b, j }) => j !== i && !used.has(j) && b.f !== a.f && ov(a.w, b.w) >= 0.5);
      if (grp.length) { used.add(i); grp.forEach(({ j }) => used.add(j)); shared.push({ t: a.t, o: [a.f, ...new Set(grp.map(g => g.b.f))], q: { o: a.f, t: a.t } }); }
    });
    feeds.forEach(f => { const x = sents.findIndex((a, i) => a.f === f && !used.has(i)); if (x >= 0) { used.add(x); unique.push({ t: sents[x].t, o: [f], q: { o: f, t: sents[x].t } }); } });
    return { shared, numbers: [], unique: unique.slice(0, 5), claims: [], dropped: [], demo: true };
  }
  async function extract(id) {
    const s = SM[id];
    if (!s || st.extracting) return;
    const k = Math.min(s.feeds.size, 6);
    const steps = [`Reading ${k} articles · about ${k * S.trunc} tokens`, `Prompt processing on ${S.provider === "api" ? S.apiProvider : st.gpu ? "desktop-gpu" : "homelab-cpu"}`, "Generating facts, each with a source quote", "Checking every quote against the article text", "Fact-level embed: shared, unique, differing figures"];
    st.extracting = { id, p: 0, msg: steps[0] };
    if (st.view === "digest" && st.sel === id) rerenderReader();
    for (let i = 1; i <= 25; i++) {
      await sleep(110);
      st.extracting.p = i / 25; st.extracting.msg = steps[Math.min(steps.length - 1, Math.floor(i / 5))];
      const bar = $("#exBar"), msg = $("#exMsg");
      if (bar) bar.style.width = Math.round(st.extracting.p * 100) + "%";
      if (msg) msg.textContent = st.extracting.msg;
    }
    if (!s.facts) { s.facts = extractive(s); supportCheck(s); }
    s.extracted = true; st.extracting = null; st.reveal = id;
    if (st.view === "digest" && st.sel === id) rerenderReader();
    renderStrip();
    const list = $("#dList"); if (list) { const y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y; }
    st.reveal = null;
    const f = factStats(s);
    toast("green", "shield", `${plural(f.n, "fact")} extracted · ${f.bad ? `${f.bad} dropped by the gate` : "every quote verified"}`);
  }

  /* ── modals ── */
  const modal = $("#modal");
  function openModal(html, cls = "") { modal.className = "modal open " + cls; modal.innerHTML = html; if (!modal.open) modal.showModal(); }
  function openArticle(sid, fid) {
    const s = SM[sid], f = FD[fid], arts = s.arts.filter(a => a.f === fid);
    const quotes = s.facts ? factRows(s).filter(r => r.q.o === fid && verify(s, r.q)).map(r => r.q.t) : [];
    const drops = s.facts ? s.facts.dropped.filter(d => d.o === fid) : [];
    const markUp = txt => {
      const ranges = [], lo = txt.toLowerCase();
      const add = (q, cls) => { const i = lo.indexOf(q.toLowerCase()); if (i >= 0) ranges.push([i, i + q.length, cls]); };
      quotes.forEach(q => add(q, "ok")); drops.forEach(d => add(d.closest, "near"));
      ranges.sort((x, y) => x[0] - y[0]);
      let html = "", pos = 0;
      ranges.forEach(([b, e, cls]) => { if (b < pos) return; html += esc(txt.slice(pos, b)) + `<mark class="${cls}">${esc(txt.slice(b, e))}</mark>`; pos = e; });
      return html + esc(txt.slice(pos));
    };
    openModal(`<div class="m-head">${fav(fid, "lg")}<h3>${esc(f.name)}<div class="tag" style="margin-top:3px">stored text: the feed's own summary · ${plural(arts.length, "article")}</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><div class="a-legend"><span><i style="background:var(--ok)"></i>quote a kept fact came from</span>${drops.length ? '<span><i style="background:var(--err)"></i>closest passage to a quote that wasn\'t there</span>' : ""}</div>
        ${arts.map(a => `${a.img ? `<img class="a-hero" src="${esc(a.img)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}<h2 class="serif" style="font-size:21px;line-height:1.28;margin:0 0 6px">${markUp(a.h)}</h2><div class="tag" style="margin-bottom:12px">${fmt(a.time)} · ${qLabel[a.q]}</div><div class="article">${a.text ? a.text.split(/\n\n+/).map(p => `<p>${markUp(p)}</p>`).join("") : "<p><em>No summary in the feed.</em></p>"}</div>${outLink(a, `${I("ext")}Read the original`, "btn sm")}`).join('<hr style="border:0;border-top:1px solid var(--line);margin:18px 0">')}
        ${drops.map(d => `<div class="warnbox" style="color:var(--err);border-color:color-mix(in oklab,var(--err) 35%,transparent);background:color-mix(in oklab,var(--err) 7%,transparent)">${I("x")}<span>The model said this text contained “${esc(d.q.t)}”. It doesn't, so “${esc(d.t)}” was dropped.</span></div>`).join("")}</div>
      <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`);
  }
  /* ── per-feed settings: fetch profile, full-text method, paywall, tags ── */
  function openFeed(fid) {
    const f = FD[fid], c = cfgOf(fid), mine = articles.filter(a => a.f === fid), latest = [...mine].sort((a, b) => b.time - a.time)[0];
    const r = srand(fid + "net"), err = f.health === "err", stale = f.health === "warn";
    const n304 = Math.round(4 + r * 4), lat = (0.3 + r * 0.9).toFixed(1);
    const status = err ? `<span class="bad">${I("alert")}${esc(f.note)}</span><span>backing off · next try ${fmt(st.lastRun.at + 120)}</span>`
      : stale ? `<span class="warnt">${I("clock")}${esc(f.note)}</span>` : `<span class="ok">${I("check")}HTTP 200 · ${lat}s</span>${c.cond ? `<span>304 Not Modified on ${n304} of the last 8 fetches</span>` : "<span>full download every fetch</span>"}`;
    const seg2 = (k, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" data-act="fcfg" data-f="${fid}" data-k="${k}" data-val="${v}" aria-pressed="${String(c[k]) === String(v)}">${l}</button>`).join("")}</div>`;
    const t = st.ftTest && st.ftTest.fid === fid ? st.ftTest : null;
    const pwAuto = PAYWALL_HINT.has(fid);
    const test = t ? `<div class="ftest t-${t.q === "F" ? "green" : t.paywall ? "violet" : "amber"}"><div class="ft-top"><span>${esc(latest ? latest.h : "No items today")}</span></div>
        <div class="ft-res">${latest ? qBadge(latest.q) : ""}<span>${latest ? latest.text.length : 0} chars in the feed</span>${I("chevR")}${t.paywall ? `<span class="badge-q t-violet">PAYWALL</span>` : qBadge(t.q)}<span>${t.chars.toLocaleString()} chars with ${esc(t.label)}</span></div>
        ${t.paywall ? `<p class="note" style="margin:6px 0 0">The page stops at a subscribe wall. Items stay teasers and are marked paywalled, not low quality.</p>` : latest ? `<p class="ft-prev">${esc(latest.text.slice(0, 240))}${latest.text.length > 240 ? " …" : ""}</p>` : ""}
        <p class="note" style="margin:6px 0 0">Demo: the extraction result is simulated and the preview is the feed's own summary.</p></div>` : "";
    openModal(`<div class="m-head">${fav(fid, "lg")}<h3>${esc(f.name)}<div class="tag" style="margin-top:3px">${f.video ? "YouTube channel · " : ""}${plural(mine.length, "item")} today</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body feedcfg t-${toneOf(f.folder)}">
        ${f.url ? `<div class="furl"><span class="tag">Feed URL</span><code>${esc(f.url)}</code><button class="ext" data-act="copyurl" data-u="${esc(f.url)}" aria-label="Copy feed URL" data-tip="${esc("<b>Copy</b>")}">${I("copy")}</button></div>` : ""}
        <div class="fstatus">${status}</div>
        <h4>Fetching</h4>
        ${field("User agent", seg2("ua", [["default", "Default"], ["reader", "Feed reader"], ["browser", "Browser"]]), fid.startsWith("guardian") ? "This site refuses browser user agents; the feed-reader profile works." : "Some sites only answer one kind of client.")}
        ${field("Conditional requests", `<button class="switch" role="switch" aria-checked="${c.cond}" data-act="fcfg" data-f="${fid}" data-k="cond" data-val="${!c.cond}"></button>`, "Sends ETag and If-Modified-Since, so unchanged feeds cost almost nothing.")}
        ${field("Interval", `<select data-fcfg="${fid}:interval"><option value="inherit">Folder default</option>${["Every 30 min", "Hourly", "Every 3 hours"].map(o => `<option ${c.interval === o ? "selected" : ""}>${o}</option>`).join("")}</select>`)}
        <h4>Full text</h4>
        ${field("Method", seg2("ft", [["feed", "Feed content"], ["reader", "Readability"], ["selector", "CSS selector"]]))}
        ${c.ft === "selector" ? field("Selector", `<input type="text" data-fcfg="${fid}:sel" value="${esc(c.sel)}" placeholder="article .story-body">`) : ""}
        ${field("", `<button class="btn" data-act="fttest" data-f="${fid}">${I("zap")}Test on the latest item</button>`)}
        ${test}
        <h4>Paywall</h4>
        ${field("Treat as paywalled", seg2("paywall", [["auto", "Auto"], ["yes", "Yes"], ["no", "No"]]), c.paywall === "auto" ? (pwAuto ? "Auto: a test fetch hit a subscribe wall (simulated)." : "Auto: no subscribe wall found.") : "")}
        <h4>Tags</h4>
        ${field("Folder", `<select data-fmeta="${fid}:folder">${FOLDERS.map(fo => `<option value="${fo.id}" ${fo.id === f.folder ? "selected" : ""}>${esc(fo.name)}</option>`).join("")}</select>`)}
        ${field("Type", `<input type="text" data-fmeta="${fid}:type" value="${esc(f.type)}">`)}
        ${field("Country", `<input type="text" data-fmeta="${fid}:country" value="${esc(f.country)}" maxlength="3">`)}
        ${field("Your tags", `<div class="mute-box">${c.tags.map(t => `<span class="chip plain">${esc(t)}<button data-act="untag" data-f="${fid}" data-w="${esc(t)}" aria-label="Remove ${esc(t)}">${I("x")}</button></span>`).join("")}<input data-tagin="${fid}" placeholder="Add a tag"></div>`)}
      </div>
      <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`, "wide");
  }
  function testFeed(fid) {
    const c = cfgOf(fid), latest = articles.filter(a => a.f === fid).sort((a, b) => b.time - a.time)[0], r = srand(fid + c.ft + c.sel);
    if (c.ft === "feed" || !latest) st.ftTest = { fid, q: latest ? latest.q : "T", chars: latest ? latest.text.length : 0, label: "feed content", paywall: false };
    else if (paywalled(fid) || (c.paywall === "auto" && PAYWALL_HINT.has(fid))) st.ftTest = { fid, q: "T", chars: Math.round(280 + r * 240), label: c.ft === "reader" ? "Readability" : "the selector", paywall: true };
    else st.ftTest = { fid, q: "F", chars: Math.round(2400 + r * 4200), label: c.ft === "reader" ? "Readability" : "the selector", paywall: false };
    openFeed(fid);
  }

  /* ── compare two outlets: sentences aligned by word overlap (no LLM) ── */
  function openCompare(sid, fa, fb) {
    const s = SM[sid], fs = [...new Set(s.arts.map(a => a.f))];
    fa = fa || fs[0]; fb = fb && fb !== fa ? fb : fs.find(f => f !== fa);
    const sents = fid => s.arts.filter(a => a.f === fid).flatMap(a => [a.h, ...a.text.split(/(?<=[.!?])\s+|\n+/)]).map(x => x.trim()).filter(x => x.length > 12 && !/^(continue reading|read more|read entire article)|latest updates$/i.test(x));
    const A = sents(fa), B = sents(fb), wa = A.map(words), wb = B.map(words), used = new Set(), rows = [];
    const jac = (x, y) => { let n = 0; x.forEach(w => { if (y.has(w)) n++; }); return n < 3 ? 0 : n / Math.max(1, Math.min(x.size, y.size)); };
    A.forEach((a, i) => {
      let best = -1, bs = 0;
      B.forEach((b, j) => { if (used.has(j)) return; const v = jac(wa[i], wb[j]); if (v > bs) { bs = v; best = j; } });
      if (bs >= 0.4) { used.add(best); rows.push({ a, b: B[best], sim: bs }); } else rows.push({ a, b: "" });
    });
    B.forEach((b, j) => { if (!used.has(j)) rows.push({ a: "", b }); });
    const both = rows.filter(r => r.a && r.b).length, onlyA = rows.filter(r => r.a && !r.b).length, onlyB = rows.filter(r => !r.a && r.b).length;
    const pick = (side, cur) => `<select data-cmp="${sid}:${side}">${fs.map(f => `<option value="${f}" ${f === cur ? "selected" : ""}>${esc(short(FD[f].name))}</option>`).join("")}</select>`;
    openModal(`<div class="m-head"><h3>Compare coverage<div class="tag" style="margin-top:3px">${esc(s.title)}</div></h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><div class="cmp-head"><div>${fav(fa)}${pick("a", fa)}</div><div>${fav(fb)}${pick("b", fb)}</div></div>
        <div class="cmp-sum"><span class="t-green"><i></i>${both} shared</span><span class="t-violet"><i></i>${onlyA} only ${esc(short(FD[fa].name))}</span><span class="t-sky"><i></i>${onlyB} only ${esc(short(FD[fb].name))}</span><span class="tag">stored text · word overlap, no LLM</span></div>
        <div class="cmp">${rows.map(r => `<div class="cmp-row${r.a && r.b ? " both" : ""}"><div class="${r.a ? (r.b ? "t-green" : "t-violet") : "empty"}">${esc(r.a)}</div><div class="${r.b ? (r.a ? "t-green" : "t-sky") : "empty"}">${esc(r.b)}</div></div>`).join("")}</div></div>
      <div class="m-foot"><button class="btn primary" data-act="close">Done</button></div>`, "wide");
  }

  /* ── data: OPML import and config export ── */
  function importOPML(text) {
    const doc = new DOMParser().parseFromString(text, "text/xml");
    if (doc.querySelector("parsererror")) { toast("rose", "alert", "That file isn't valid OPML"); return; }
    let added = 0, skipped = 0; const newFolders = new Set();
    doc.querySelectorAll("outline[xmlUrl]").forEach(o => {
      const parent = o.parentElement?.closest("outline:not([xmlUrl])");
      const fname = (parent?.getAttribute("title") || parent?.getAttribute("text") || "Imported").trim();
      let fo = FOLDERS.find(x => x.name.toLowerCase() === fname.toLowerCase());
      if (!fo) { fo = { id: "f" + hashStr(fname).toString(36).slice(0, 5), name: fname, tone: TONES[FOLDERS.length % TONES.length], open: true }; FOLDERS.push(fo); FM[fo.id] = fo; newFolders.add(fname); }
      const url = o.getAttribute("xmlUrl"), name = (o.getAttribute("title") || o.getAttribute("text") || url).trim();
      let domain = ""; try { domain = new URL(o.getAttribute("htmlUrl") || url).hostname.replace(/^www\./, ""); } catch { domain = url; }
      if (FEEDS.some(f => f.url === url || (f.domain === domain && f.name.toLowerCase() === name.toLowerCase()))) { skipped++; return; }
      const id = "u" + hashStr(url).toString(36).slice(0, 6);
      const f = { id, name, domain, url, folder: fo.id, type: "Other", country: "—", health: "ok", note: "", idx: FEEDS.length, paused: false };
      FEEDS.push(f); FD[id] = f; added++;
    });
    renderAll(true);
    toast("indigo", "upload", `Imported ${plural(added, "feed")}${newFolders.size ? ` · ${plural(newFolders.size, "new folder")}` : ""}${skipped ? ` · ${skipped} already here` : ""}`);
  }
  function exportConfig() {
    const out = { app: "groundzero", version: 1, exported: new Date().toISOString(), settings: S,
      folders: FOLDERS.map(({ id, name, tone }) => ({ id, name, tone: toneOf(id) || tone })),
      feeds: FEEDS.map(f => ({ name: f.name, domain: f.domain, url: f.url, folder: f.folder, type: f.type, country: f.country, ...cfgOf(f.id) })),
      bookmarks: SAVED };
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: "application/json" }));
    a.download = "groundzero-config.json"; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    toast("indigo", "download", "Exported groundzero-config.json");
  }

  function addFeedModal() {
    openModal(`<div class="m-head"><h3>Add a feed</h3><button class="icon-btn" data-act="close" aria-label="Close">${I("x")}</button></div>
      <div class="m-body"><form id="feedForm">
        ${field("Feed URL", `<input type="text" name="url" required placeholder="https://example.org/rss">`)}${field("Name", `<input type="text" name="name" required placeholder="As it appears in your reader">`)}
        ${field("Folder", `<select name="folder">${FOLDERS.map(f => `<option value="${f.id}">${esc(f.name)}</option>`).join("")}</select>`)}
        ${field("Type", `<input type="text" name="type" placeholder="e.g. Newspaper">`)}${field("Country", `<input type="text" name="country" placeholder="e.g. US" maxlength="3">`, "Tags are yours. They show wherever coverage is broken down.")}
      </form></div><div class="m-foot"><button class="btn ghost" data-act="close">Cancel</button><button class="btn primary" data-act="savefeed">${I("plus")}Add feed</button></div>`);
    setTimeout(() => $('#feedForm input[name="url"]')?.focus(), 30);
  }
  function saveFeed() {
    const form = $("#feedForm"); if (!form.reportValidity()) return;
    const d = Object.fromEntries(new FormData(form));
    const id = "u" + hashStr(d.url + Date.now()).toString(36).slice(0, 6);
    const domain = d.url.replace(/^https?:\/\//, "").split("/")[0];
    const f = { id, name: d.name, domain, folder: d.folder, type: d.type || "Other", country: (d.country || "—").toUpperCase(), health: "ok", note: "", idx: FEEDS.length, paused: false };
    FEEDS.push(f); FD[id] = f;
    modal.close(); renderAll(true);
    toast(toneOf(f.folder), "rss", `${d.name} added to ${FM[d.folder].name} · first fetch on the next run`);
  }

  /* ── command palette ── */
  let palSel = 0, palItems = [];
  function openPalette() {
    openModal(`<div class="pal-in">${I("search")}<input id="palIn" placeholder="Search stories, headlines, feeds, folders" autocomplete="off" aria-label="Search"></div><div class="pal-list" id="palList"></div><div class="pal-foot"><span>↑↓ move</span><span>Enter open</span><span>Esc close</span></div>`, "palette");
    palSel = 0; palette(""); $("#palIn").focus();
  }
  function palette(q) {
    q = q.trim().toLowerCase();
    const hit = t => !q || t.toLowerCase().includes(q), items = [];
    [...VIEWS, { id: "settings", name: "Settings" }].forEach(v => { if (hit(v.name)) items.push({ k: "View", tone: "accent", h: v.name, s: "", act: () => setView(v.id) }); });
    FOLDERS.forEach(fo => { if (hit(fo.name)) items.push({ k: "Folder", tone: toneOf(fo.id), h: fo.name, s: plural(feedsIn(fo.id).length, "feed"), act: () => { if (!hasSide()) st.view = "digest"; st.scope = "folder:" + fo.id; renderAll(); } }); });
    multi().forEach(s => { if (hit(s.title) || hit(s.topic || "")) items.push({ k: "Story", tone: toneOf(s.folder), h: s.title, s: `${s.feeds.size} sources`, act: () => selectStory(s.id) }); });
    if (q) articles.forEach(a => { if (hit(a.h) && a.h !== SM[a.story].title) items.push({ k: "Headline", tone: toneOf(FD[a.f].folder), h: a.h, s: short(FD[a.f].name), act: () => selectStory(a.story) }); });
    if (q) SAVED.forEach(x => { if (hit(x.h) && FD[x.f]) items.push({ k: "Saved", tone: "amber", h: x.h, s: short(FD[x.f].name), act: () => window.open(x.link, "_blank", "noopener") }); });
    FEEDS.forEach(f => { if (q && hit(f.name)) items.push({ k: "Feed", tone: toneOf(f.folder), h: f.name, s: f.type, act: () => { st.view = "headlines"; st.scope = "feed:" + f.id; renderAll(); } }); });
    palItems = items.slice(0, 40);
    palSel = Math.min(palSel, Math.max(0, palItems.length - 1));
    $("#palList").innerHTML = palItems.length ? palItems.map((it, i) => `<button class="pal-item t-${it.tone}${i === palSel ? " sel" : ""}" data-act="pal" data-i="${i}"><span class="k">${it.k}</span><span class="h">${markText(it.h, q)}</span><span class="s">${esc(it.s)}</span></button>`).join("") : `<div class="empty">Nothing matches.</div>`;
    $("#palList .sel")?.scrollIntoView({ block: "nearest" });
  }
  function palGo(i) { const it = palItems[i]; if (!it) return; modal.close(); it.act(); }

  /* ── tooltip and toast ── */
  const tip = $("#tip"); let tipEl = null;
  function hideTip() { tip.hidden = true; tipEl = null; }
  document.addEventListener("pointermove", e => {
    if (e.pointerType === "touch") return;
    const el = e.target.closest?.("[data-tip]");
    if (!el) { if (tipEl) hideTip(); return; }
    if (el !== tipEl) { tipEl = el; tip.innerHTML = el.getAttribute("data-tip"); tip.hidden = false; }
    const r = tip.getBoundingClientRect();
    let x = e.clientX + 14, y = e.clientY + 16;
    if (x + r.width > innerWidth - 8) x = e.clientX - r.width - 12;
    if (y + r.height > innerHeight - 8) y = e.clientY - r.height - 12;
    tip.style.left = Math.max(8, x) + "px"; tip.style.top = Math.max(8, y) + "px";
  });
  document.addEventListener("pointerleave", hideTip);
  addEventListener("scroll", hideTip, true);
  let toastT = 0;
  function toast(tone, icon, msg) {
    const t = $("#toast");
    t.className = `toast t-${tone}`; t.innerHTML = I(icon) + `<span>${esc(msg)}</span>`;
    t.hidden = false; t.style.animation = "none"; void t.offsetWidth; t.style.animation = "";
    clearTimeout(toastT); toastT = setTimeout(() => { t.hidden = true; }, 3600);
  }

  /* ── actions ── */
  function selectStory(id) {
    const s = SM[id];
    st.sel = id; st.read.add(id); st.reading = true; st.allHeads = false; st.gateOpen = false;
    if (!inScope(s)) st.scope = "folder:" + s.folder;
    if (st.view !== "digest") { st.view = "digest"; renderAll(); return; }
    renderRail(); renderSide(); renderTop();
    $(".view").classList.add("reading");
    const list = $("#dList"), y = list.scrollTop; list.innerHTML = listHTML(); list.scrollTop = y;
    $("#dRead").innerHTML = readerHTML(); $("#dRead").scrollTop = 0;
  }
  function rerenderReader() { const rd = $("#dRead"); if (!rd) return; const y = rd.scrollTop; rd.innerHTML = readerHTML(); rd.scrollTop = y; }

  document.addEventListener("click", e => {
    if (e.target === modal) { modal.close(); return; }
    const el = e.target.closest("[data-act]");
    if (!el) return;
    const act = el.dataset.act, val = el.dataset.val;
    switch (act) {
      case "view": setView(el.dataset.v); break;
      case "scope": setScope(el.dataset.scope); break;
      case "fold": { e.stopPropagation(); const fo = FM[el.dataset.f]; fo.open = !fo.open; renderSide(); break; }
      case "goblind": st.view = "blind"; st.scope = el.dataset.scope; renderAll(); break;
      case "scope-headlines": st.view = "headlines"; st.scope = el.dataset.scope; renderAll(); break;
      case "story": selectStory(el.dataset.id); break;
      case "markseen": st.seenAt = Math.floor(nowMin()); renderView(true); toast("accent", "eye", "Marked all seen"); break;
      case "showmuted": st.showMuted = !st.showMuted; renderView(true); break;
      case "unmute": S.mute = S.mute.filter(w => w !== el.dataset.w); save(); renderView(true); break;
      case "compare": openCompare(el.dataset.s); break;
      case "feedcfg": st.ftTest = null; openFeed(el.dataset.f); break;
      case "fcfg": { const v = el.dataset.val; setCfg(el.dataset.f, el.dataset.k, v === "true" ? true : v === "false" ? false : v); if (el.dataset.k !== "cond") st.ftTest = null; openFeed(el.dataset.f); if (st.view === "sources") renderView(true); break; }
      case "fttest": testFeed(el.dataset.f); break;
      case "untag": { const c = cfgOf(el.dataset.f); setCfg(el.dataset.f, "tags", c.tags.filter(t => t !== el.dataset.w)); openFeed(el.dataset.f); break; }
      case "export": exportConfig(); break;
      case "sidetoggle": S.sideCollapsed = !S.sideCollapsed; save(); hideTip(); renderRail(); renderSide(); break;
      case "copyurl": navigator.clipboard?.writeText(el.dataset.u).catch(() => {}); toast("slate", "copy", "Feed URL copied"); break;
      case "ovexp": { const id = el.dataset.id; st.ovOpen.has(id) ? st.ovOpen.delete(id) : st.ovOpen.add(id); renderView(true); break; }
      case "bookmark": {
        const on = toggleSave(+el.dataset.a);
        document.querySelectorAll(`.bm-btn[data-a="${el.dataset.a}"]`).forEach(b => { b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
        renderRail(); hideTip();
        toast(on ? "amber" : "slate", "bookmark", on ? (S.syncStars ? `Saved · starred in ${S.reader}` : "Saved for later") : "Bookmark removed");
        break;
      }
      case "unsave": SAVED = SAVED.filter(x => x.link !== el.dataset.link); persistSaved(); renderRail(); renderTop(); renderView(true); hideTip(); toast("slate", "bookmark", "Bookmark removed"); break;
      case "back": st.reading = false; $(".view").classList.remove("reading"); break;
      case "tab": st.tab = val; $("#dList").innerHTML = listHTML(); $("#dList").scrollTop = 0; break;
      case "filter": st.filter = val; $("#dList").innerHTML = listHTML(); break;
      case "fact": {
        const k = el.dataset.k;
        if (st.open.has(k)) st.open.delete(k);
        else { const fig = k.match(/^(.*n\d+v)\d+$/); if (fig) [...st.open].filter(x => x.startsWith(fig[1])).forEach(x => st.open.delete(x)); st.open.add(k); }
        rerenderReader(); break;
      }
      case "gate": st.gateOpen = !st.gateOpen; rerenderReader(); break;
      case "covtab": st.covTab = val; rerenderReader(); break;
      case "distinct": st.distinct = !st.distinct; rerenderReader(); break;
      case "allheads": st.allHeads = !st.allHeads; rerenderReader(); break;
      case "extract": extract(el.dataset.id); break;
      case "article": openArticle(el.dataset.s, el.dataset.o); break;
      case "unread": st.read.delete(el.dataset.id); renderRail(); $("#dList").innerHTML = listHTML(); toast("slate", "eye", "Marked unread"); break;
      case "copylink": { const url = `http://groundzero.lan/story/${clusterId(SM[el.dataset.id])}`; navigator.clipboard?.writeText(url).catch(() => {}); toast("slate", "link", `Copied ${url}`); break; }
      case "run": startRun(); break;
      case "theme": S.theme = document.documentElement.dataset.theme === "light" ? "dark" : "light"; save(); applySettings(); renderRail(); if (st.view === "settings") renderView(true); break;
      case "palette": openPalette(); break;
      case "pal": palGo(+el.dataset.i); break;
      case "close": modal.close(); break;
      case "cgn": st.cgN = val === "all" ? "all" : +val; renderView(true); break;
      case "hlgroup": st.hlGroup = val; renderView(true); break;
      case "hlqual": st.hlQual = val; renderView(true); break;
      case "pause": { const f = FD[el.dataset.o]; f.paused = !f.paused; renderView(true); renderSide(); toast(toneOf(f.folder), "rss", `${f.name} ${f.paused ? "paused" : "resumed"}`); break; }
      case "addfeed": addFeedModal(); break;
      case "savefeed": saveFeed(); break;
      case "gpu": st.gpu = !st.gpu; renderView(true); toast("violet", "monitor", st.gpu ? "desktop-gpu online · it will take extraction jobs" : "desktop-gpu offline"); break;
      case "set": { const k = el.dataset.k; S[k] = typeof DEFAULTS[k] === "number" ? +val : val; save(); applySettings(); if (k === "provider") { st.conn = null; assignTiers(); } renderAll(true); break; }
      case "toggle": { const k = el.dataset.k; S[k] = !S[k]; save(); el.setAttribute("aria-checked", S[k]); break; }
      case "accent": S.hue = +el.dataset.h; S.sat = +el.dataset.s; save(); applySettings(); renderView(true); break;
      case "ftone": S.folderTones[el.dataset.f] = el.dataset.t; save(); renderAll(true); break;
      case "testconn": st.conn = "…"; renderView(true); setTimeout(() => { st.conn = S.provider === "local" ? `OK · ${S.model} loaded · 412 ms` : `OK · ${S.apiModel || "model"} reachable · 286 ms`; if (st.view === "settings") renderView(true); }, 900); break;
      case "ntfytest": toast("teal", "bell", `Test ping sent to ntfy topic “${S.ntfy}”`); break;
      case "reset": Object.keys(S).forEach(k => delete S[k]); Object.assign(S, structuredClone(DEFAULTS)); save(); applySettings(); assignTiers(); renderAll(true); toast("slate", "refresh", "Settings reset"); break;
    }
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Enter" && e.target.matches?.(".row.folder")) { e.target.click(); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); modal.open ? modal.close() : openPalette(); return; }
    if (modal.open && modal.classList.contains("palette")) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); palSel = Math.max(0, Math.min(palItems.length - 1, palSel + (e.key === "ArrowDown" ? 1 : -1))); palette($("#palIn").value); }
      else if (e.key === "Enter") { e.preventDefault(); palGo(palSel); }
      return;
    }
    if (modal.open || /input|textarea|select/i.test(e.target.tagName)) return;
    if (e.key === "/") { e.preventDefault(); openPalette(); }
    if (e.key === "[" && hasSide()) { S.sideCollapsed = !S.sideCollapsed; save(); renderRail(); renderSide(); }
    if (st.view === "digest" && (e.key === "j" || e.key === "k")) {
      const list = visibleStories(), i = list.findIndex(s => s.id === st.sel);
      const nx = list[Math.max(0, Math.min(list.length - 1, i + (e.key === "j" ? 1 : -1)))];
      if (nx) { selectStory(nx.id); $(`.s-card[data-sid="${nx.id}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    }
  });
  document.addEventListener("input", e => {
    const el = e.target;
    if (el.id === "hlSearch") { st.hlQ = el.value; $("#hlResults").innerHTML = headlineResults(); return; }
    if (el.id === "palIn") { palSel = 0; palette(el.value); return; }
    const k = el.dataset?.set; if (!k) return;
    S[k] = el.type === "range" || typeof DEFAULTS[k] === "number" ? +el.value : el.value;
    save(); applySettings();
    const out = $(`[data-out="${k}"]`); if (out && SHOW[k]) out.textContent = SHOW[k](S[k]);
    const est = $("#est"); if (est) est.innerHTML = estimate();
    if (["cap", "model", "apiModel"].includes(k)) renderStrip();
  });
  document.addEventListener("change", e => {
    const el = e.target;
    if (el.matches?.("[data-scope-select]")) setScope(el.value);
    else if (el.dataset?.frule) { const [fid, k] = el.dataset.frule.split(":"); S.folderRules[fid] = { ...(S.folderRules[fid] || {}), [k]: el.value }; if (!el.value) delete S.folderRules[fid][k]; save(); assignTiers(); renderStrip(); const est = $("#est"); if (est) est.innerHTML = estimate(); }
    else if (el.dataset?.fcfg) { const [fid, k] = el.dataset.fcfg.split(":"); setCfg(fid, k, el.value); }
    else if (el.dataset?.fmeta) { const [fid, k] = el.dataset.fmeta.split(":"); FD[fid][k] = k === "country" ? el.value.toUpperCase() : el.value; renderSide(); if (st.view === "sources") renderView(true); }
    else if (el.dataset?.cmp) { const [sid, side] = el.dataset.cmp.split(":"), other = $(`[data-cmp="${sid}:${side === "a" ? "b" : "a"}"]`).value; side === "a" ? openCompare(sid, el.value, other === el.value ? null : other) : openCompare(sid, other, el.value); }
    else if (el.id === "opmlIn" && el.files[0]) { el.files[0].text().then(importOPML); el.value = ""; }
  });
  document.addEventListener("keydown", e => {
    const el = e.target;
    if (e.key !== "Enter" || !el.matches?.("#muteIn, [data-tagin]")) return;
    const w = el.value.trim(); if (!w) return;
    e.preventDefault();
    if (el.id === "muteIn") { if (!S.mute.includes(w)) S.mute.push(w); save(); renderView(true); setTimeout(() => $("#muteIn")?.focus(), 0); toast("slate", "mute", `Muted “${w}” · stories collapse, counts don't change`); }
    else { const fid = el.dataset.tagin, c = cfgOf(fid); if (!c.tags.includes(w)) setCfg(fid, "tags", [...c.tags, w]); openFeed(fid); setTimeout(() => $(`[data-tagin="${fid}"]`)?.focus(), 0); }
  }, true);
  modal.addEventListener("close", () => { modal.className = "modal"; });
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => { if (S.theme === "system") { applySettings(); renderRail(); } });

  let lastHour = Math.floor(nowMin() / 60);
  setInterval(() => {
    const h = Math.floor(nowMin() / 60);
    if (h !== lastHour) { lastHour = h; startRun(); } else if (!st.run.active) renderTop();
  }, 15000);

  applySettings();
  grain.build(); grain.start();
  renderAll();
  setTimeout(nextWire, 5000);
})();
