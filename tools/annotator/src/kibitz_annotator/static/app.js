// @ts-check
// Kibitz annotator UI: one canvas over the photo, one card per tile in the sidebar.
// All coordinates are stored as fractions (0-1) of the photo, origin top-left.

/** @typedef {{x: number, y: number, w: number, h: number}} Box */
/** @typedef {{imdb_id: string, title: string, year: number|null, type: string, rating: number, votes: number, similarity: number, confident: boolean, source_text: string, imdb_url: string, box?: Box|null}} Suggestion */
/** @typedef {{id: number, box: Box|null, imdb_id: string|null, title: string|null, meta: any, ocr: {lines: string[], suggestions: Suggestion[]}|null, ocrLoading: boolean, results: Suggestion[], query?: string, partial?: boolean, note?: string}} Item */

const $ = (/** @type {string} */ sel) => /** @type {HTMLElement} */ (document.querySelector(sel));
const canvas = /** @type {HTMLCanvasElement} */ ($("#canvas"));
const ctx = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
const HANDLE = 7; // px
const MIN_BOX = 0.008; // fraction

const state = {
  /** @type {{name: string, labelled: boolean, titles: number, unidentified: number, screen: boolean}[]} */
  images: [],
  index: -1,
  /** @type {HTMLImageElement|null} */ img: null,
  /** @type {Item[]} */ items: [],
  /** @type {[number, number][]|null} */ screen: null,
  screenSuggested: false, // pre-filled from another photo; saved only once accepted
  screenSource: "",
  /** @type {number|null} */ selected: null,
  mode: "select",
  dirty: false,
  /** @type {any} */ drag: null,
  // cw, ch: canvas size; w, h: the photo fitted at zoom 1; ox, oy: where the photo's top-left is.
  view: { cw: 0, ch: 0, w: 0, h: 0, zoom: 1, ox: 0, oy: 0 },
  zoomToScreen: false, // after Z, each photo opens zoomed to its screen (photos share the spot)
  spaceDown: false,
  nextId: 1,
  /** @type {string[]} */ services: [],
};

// ------------------------------------------------------------------ API

/** @param {string} path @param {RequestInit} [opts] */
async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ? JSON.stringify(body.detail) : `${res.status} ${res.statusText}`);
  }
  return res.json();
}

/** @param {string} text @param {"ok"|"dirty"|"error"} [kind] */
function status(text, kind = "ok") {
  const el = $("#status");
  el.textContent = text;
  el.className = `status ${kind === "ok" ? "" : kind}`;
}

const current = () => state.images[state.index]?.name;
const enc = encodeURIComponent;

// ------------------------------------------------------------------ geometry

/** @param {number} v */
const clamp = (v) => Math.min(1, Math.max(0, v));

/** @param {Box} b */
function normBox(b) {
  const x1 = clamp(Math.min(b.x, b.x + b.w));
  const y1 = clamp(Math.min(b.y, b.y + b.h));
  const x2 = clamp(Math.max(b.x, b.x + b.w));
  const y2 = clamp(Math.max(b.y, b.y + b.h));
  return { x: round(x1), y: round(y1), w: round(x2 - x1), h: round(y2 - y1) };
}
/** @param {number} v */
const round = (v) => Math.round(v * 10000) / 10000;

/** @param {MouseEvent} e */
function toFrac(e) {
  const r = canvas.getBoundingClientRect();
  const v = state.view;
  return {
    x: clamp((e.clientX - r.left - v.ox) / (v.w * v.zoom)),
    y: clamp((e.clientY - r.top - v.oy) / (v.h * v.zoom)),
  };
}

/** Order 4 points as top-left, top-right, bottom-right, bottom-left. @param {[number, number][]} pts */
function orderCorners(pts) {
  const byY = [...pts].sort((a, b) => a[1] - b[1]);
  const [tl, tr] = byY.slice(0, 2).sort((a, b) => a[0] - b[0]);
  const [bl, br] = byY.slice(2).sort((a, b) => a[0] - b[0]);
  return [tl, tr, br, bl];
}

/** @param {{x: number, y: number}} p @param {Box} b */
const inside = (p, b) => p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h;

/** Distance in screen pixels between two fractional points. */
function pxDist(/** @type {number} */ ax, /** @type {number} */ ay, /** @type {number} */ bx, /** @type {number} */ by) {
  const v = state.view;
  return Math.hypot((ax - bx) * v.w * v.zoom, (ay - by) * v.h * v.zoom);
}

/** @param {Box} b @returns {[number, number][]} */
const corners = (b) => [[b.x, b.y], [b.x + b.w, b.y], [b.x + b.w, b.y + b.h], [b.x, b.y + b.h]];

// ------------------------------------------------------------------ drawing

function layout() {
  if (!state.img) return;
  const stage = $("#stage");
  const cw = stage.clientWidth - 20;
  const ch = stage.clientHeight - 20;
  const scale = Math.min(cw / state.img.naturalWidth, ch / state.img.naturalHeight);
  const dpr = window.devicePixelRatio || 1;
  canvas.style.width = `${cw}px`;
  canvas.style.height = `${ch}px`;
  canvas.width = Math.floor(cw * dpr);
  canvas.height = Math.floor(ch * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const w = state.img.naturalWidth * scale;
  const h = state.img.naturalHeight * scale;
  state.view = { cw, ch, w, h, zoom: 1, ox: (cw - w) / 2, oy: (ch - h) / 2 };
  showZoom();
  if (!(state.zoomToScreen && zoomToScreen())) draw();
}

// ------------------------------------------------------------------ zoom and pan

const MAX_ZOOM = 24;

/** Keep the photo on the canvas: centred when smaller, edges never pulled inside when larger. */
function clampView() {
  const v = state.view;
  const w = v.w * v.zoom;
  const h = v.h * v.zoom;
  v.ox = w <= v.cw ? (v.cw - w) / 2 : Math.min(0, Math.max(v.cw - w, v.ox));
  v.oy = h <= v.ch ? (v.ch - h) / 2 : Math.min(0, Math.max(v.ch - h, v.oy));
}

/** Zoom by `factor`, keeping the canvas point (cx, cy) fixed. */
function zoomAt(/** @type {number} */ factor, /** @type {number} */ cx, /** @type {number} */ cy) {
  const v = state.view;
  const zoom = Math.min(MAX_ZOOM, Math.max(1, v.zoom * factor));
  const k = zoom / v.zoom;
  v.ox = cx - (cx - v.ox) * k;
  v.oy = cy - (cy - v.oy) * k;
  v.zoom = zoom;
  clampView();
  showZoom();
  draw();
}

/** Fill the canvas with the screen (plus a margin). False if there's no screen yet. */
function zoomToScreen() {
  if (!state.img || state.screen?.length !== 4) return false;
  const v = state.view;
  const xs = state.screen.map(([x]) => x);
  const ys = state.screen.map(([, y]) => y);
  const pad = 0.06;
  const bw = (Math.max(...xs) - Math.min(...xs)) * (1 + 2 * pad);
  const bh = (Math.max(...ys) - Math.min(...ys)) * (1 + 2 * pad);
  const cx = (Math.max(...xs) + Math.min(...xs)) / 2;
  const cy = (Math.max(...ys) + Math.min(...ys)) / 2;
  v.zoom = Math.min(MAX_ZOOM, Math.max(1, Math.min(v.cw / (bw * v.w), v.ch / (bh * v.h))));
  v.ox = v.cw / 2 - cx * v.w * v.zoom;
  v.oy = v.ch / 2 - cy * v.h * v.zoom;
  clampView();
  showZoom();
  draw();
  return true;
}

function fitPhoto() {
  state.zoomToScreen = false;
  const v = state.view;
  v.zoom = 1;
  clampView();
  showZoom();
  draw();
}

function showZoom() {
  $("#zoom").textContent = state.img ? `${Math.round(state.view.zoom * 100)}%` : "";
}

canvas.addEventListener(
  "wheel",
  (e) => {
    if (!state.img) return;
    e.preventDefault();
    const r = canvas.getBoundingClientRect();
    // The wheel zooms around the cursor (a trackpad pinch arrives as ctrl+wheel in Chrome and
    // Firefox). deltaMode: 0 pixels, 1 lines, 2 pages.
    const dy = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1);
    const speed = e.ctrlKey ? 0.01 : 0.002; // pinch deltas are small, wheel deltas large
    zoomAt(Math.exp(-Math.max(-300, Math.min(300, dy)) * speed), e.clientX - r.left, e.clientY - r.top);
  },
  { passive: false },
);

// Safari reports a trackpad pinch as gesture events, not ctrl+wheel; without these the whole
// page zooms instead of the photo.
let gestureScale = 1;
canvas.addEventListener("gesturestart", (e) => {
  e.preventDefault();
  gestureScale = 1;
});
canvas.addEventListener("gesturechange", (e) => {
  e.preventDefault();
  const g = /** @type {any} */ (e);
  const r = canvas.getBoundingClientRect();
  zoomAt(g.scale / gestureScale, g.clientX - r.left, g.clientY - r.top);
  gestureScale = g.scale;
});
canvas.addEventListener("gestureend", (e) => e.preventDefault());

function draw() {
  const v = state.view;
  ctx.clearRect(0, 0, v.cw, v.ch);
  if (!state.img) return;
  ctx.save();
  ctx.translate(v.ox, v.oy);
  // Everything below draws in photo space at the current zoom; text and handles keep their size.
  const w = v.w * v.zoom;
  const h = v.h * v.zoom;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(state.img, 0, 0, w, h);

  if (state.screen?.length) {
    ctx.strokeStyle = "#6b9fe0";
    ctx.fillStyle = state.screenSuggested ? "rgba(107, 159, 224, 0.04)" : "rgba(107, 159, 224, 0.10)";
    ctx.lineWidth = 2;
    ctx.setLineDash(state.screenSuggested ? [10, 6] : []);
    ctx.beginPath();
    state.screen.forEach(([x, y], i) => (i ? ctx.lineTo(x * w, y * h) : ctx.moveTo(x * w, y * h)));
    if (state.screen.length === 4) ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.setLineDash([]);
    for (const [x, y] of state.screen) dot(x * w, y * h, "#6b9fe0");
  }

  state.items.forEach((item, i) => {
    if (!item.box) return;
    const b = item.box;
    const selected = item.id === state.selected;
    ctx.lineWidth = selected ? 3 : 2;
    const colour = item.imdb_id ? "#4cc27a" : item.partial ? "#a99be0" : "#e3a64a";
    ctx.strokeStyle = colour;
    ctx.setLineDash(item.imdb_id ? [] : [6, 4]);
    ctx.strokeRect(b.x * w, b.y * h, b.w * w, b.h * h);
    ctx.setLineDash([]);
    const text = `${i + 1}${item.partial ? " ◐" : ""}${item.title ? ` ${item.title}` : ""}`;
    ctx.font = "600 12px system-ui, sans-serif";
    const tw = ctx.measureText(text).width + 8;
    ctx.fillStyle = colour;
    ctx.fillRect(b.x * w, Math.max(0, b.y * h - 18), tw, 18);
    ctx.fillStyle = "#0b1d1e";
    ctx.fillText(text, b.x * w + 4, Math.max(13, b.y * h - 5));
    if (selected) for (const [x, y] of corners(b)) dot(x * w, y * h, "#4fb8bd");
  });

  const d = state.drag;
  if (d?.kind === "new") {
    const b = normBox({ x: d.start.x, y: d.start.y, w: d.cur.x - d.start.x, h: d.cur.y - d.start.y });
    ctx.strokeStyle = "#4fb8bd";
    ctx.setLineDash([4, 3]);
    ctx.strokeRect(b.x * w, b.y * h, b.w * w, b.h * h);
    ctx.setLineDash([]);
  }
  ctx.restore();
}

/** @param {number} x @param {number} y @param {string} color */
function dot(x, y, color) {
  ctx.fillStyle = color;
  ctx.fillRect(x - HANDLE / 2, y - HANDLE / 2, HANDLE, HANDLE);
}

// ------------------------------------------------------------------ editing

function markDirty() {
  state.dirty = true;
  status("Unsaved changes", "dirty");
  record();
  scheduleSave();
}

// Autosave: a second after the last edit, so a refresh or a server restart loses nothing. While
// the server is unreachable (restarting), keep retrying until the save goes through.
const AUTOSAVE_MS = 1000;
const RETRY_MS = 3000;
let autosaveTimer = 0;

function scheduleSave(delay = AUTOSAVE_MS) {
  clearTimeout(autosaveTimer);
  autosaveTimer = window.setTimeout(() => {
    if (state.dirty) save();
  }, delay);
}

// ------------------------------------------------------------------ undo / redo

// Every edit calls markDirty() once it's done, so the history is a list of snapshots of the
// photo's label, one per edit; `at` is the one on screen. Reset when another photo opens.
const undoLog = { /** @type {string[]} */ snaps: [], at: -1, lastNotesEdit: 0 };

function snapshot() {
  return JSON.stringify({
    items: state.items.map((it) => ({
      id: it.id, box: it.box, imdb_id: it.imdb_id, title: it.title, meta: it.meta,
      ocr: it.ocr, partial: !!it.partial, note: it.note ?? "",
    })),
    screen: state.screen,
    screenSuggested: state.screenSuggested,
    screenSource: state.screenSource,
    service: /** @type {HTMLSelectElement} */ ($("#service")).value,
    notes: /** @type {HTMLInputElement} */ ($("#notes")).value,
  });
}

function resetHistory() {
  undoLog.snaps = [snapshot()];
  undoLog.at = 0;
  showHistory();
}

/** A change that isn't an edit (a suggested screen arriving): fold it into the current step. */
function rebase() {
  undoLog.snaps[undoLog.at] = snapshot();
}

function record() {
  const snap = snapshot();
  if (snap === undoLog.snaps[undoLog.at]) return;
  // Typing in Notes is one step, not one per keystroke.
  const typingNotes = document.activeElement === $("#notes");
  const now = Date.now();
  if (typingNotes && undoLog.at > 0 && now - undoLog.lastNotesEdit < 1500) undoLog.snaps[undoLog.at] = snap;
  else {
    undoLog.snaps = undoLog.snaps.slice(0, undoLog.at + 1);
    undoLog.snaps.push(snap);
    if (undoLog.snaps.length > 200) undoLog.snaps.shift();
    undoLog.at = undoLog.snaps.length - 1;
  }
  undoLog.lastNotesEdit = typingNotes ? now : 0;
  showHistory();
}

/** @param {number} step -1 to undo, +1 to redo */
function travel(step) {
  const at = undoLog.at + step;
  if (at < 0 || at >= undoLog.snaps.length) {
    status(step < 0 ? "Nothing to undo" : "Nothing to redo");
    return;
  }
  undoLog.at = at;
  const s = JSON.parse(undoLog.snaps[at]);
  state.items = s.items.map((/** @type {any} */ it) => ({ ...it, ocrLoading: false, results: [] }));
  state.nextId = Math.max(state.nextId, ...state.items.map((it) => it.id + 1));
  if (!state.items.some((it) => it.id === state.selected)) state.selected = null;
  state.screen = s.screen;
  state.screenSuggested = s.screenSuggested;
  state.screenSource = s.screenSource;
  /** @type {HTMLSelectElement} */ ($("#service")).value = s.service;
  /** @type {HTMLInputElement} */ ($("#notes")).value = s.notes;
  state.dirty = true;
  scheduleSave();
  status(step < 0 ? "Undone" : "Redone", "dirty");
  showHistory();
  renderMeta();
  renderItems();
  draw();
}

function showHistory() {
  /** @type {HTMLButtonElement} */ ($("#undo")).disabled = undoLog.at <= 0;
  /** @type {HTMLButtonElement} */ ($("#redo")).disabled = undoLog.at >= undoLog.snaps.length - 1;
}

/** @param {string} mode */
function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll("[data-mode]").forEach((b) =>
    b.setAttribute("aria-pressed", String(/** @type {HTMLElement} */ (b).dataset.mode === mode)),
  );
  canvas.classList.toggle("draw", mode !== "select");
  if (mode === "screen") status("Click the 4 corners of the TV screen");
}

/** @param {Box|null} box @param {Partial<Item>} [extra] */
function addItem(box, extra = {}) {
  /** @type {Item} */
  const item = { id: state.nextId++, box, imdb_id: null, title: null, meta: null, ocr: null, ocrLoading: false, results: [], ...extra };
  state.items.push(item);
  return item;
}

/** @param {number|null} id */
function select(id) {
  if (state.selected === id) return; // already selected: redrawing would only steal focus
  state.selected = id;
  draw();
  renderItems();
}

/** @param {Item} item @param {Suggestion} s */
function assign(item, s) {
  item.imdb_id = s.imdb_id;
  item.title = s.title;
  item.meta = { year: s.year, type: s.type, rating: s.rating, votes: s.votes, imdb_url: s.imdb_url };
  item.results = [];
  markDirty();
  draw();
  renderItems();
}

/** @param {Item} item */
function unassign(item) {
  item.imdb_id = null;
  item.title = null;
  item.meta = null;
  markDirty();
  draw();
  renderItems();
}

/** @param {Item} item */
async function runOcr(item) {
  if (!item.box) return;
  item.ocrLoading = true;
  renderItems();
  try {
    item.ocr = await api(`/api/images/${enc(current())}/ocr`, { method: "POST", body: JSON.stringify({ box: item.box }) });
    const top = item.ocr?.suggestions[0];
    if (!item.imdb_id && top?.confident) assign(item, top);
  } catch (err) {
    status(`OCR failed: ${err}`, "error");
  } finally {
    item.ocrLoading = false;
    renderItems();
  }
}

// ------------------------------------------------------------------ mouse

canvas.addEventListener("mousedown", (e) => {
  if (!state.img) return;
  if (state.spaceDown || e.button === 1) {
    e.preventDefault();
    state.drag = { kind: "pan", x: e.clientX, y: e.clientY, ox: state.view.ox, oy: state.view.oy };
    canvas.classList.add("panning");
    return;
  }
  const p = toFrac(e);
  if (state.mode === "tile") {
    state.drag = { kind: "new", start: p, cur: p };
    return;
  }
  if (state.mode === "screen") {
    if (!state.screen || state.screen.length === 4) state.screen = [];
    state.screen.push([round(p.x), round(p.y)]);
    if (state.screen.length === 4) {
      state.screen = orderCorners(state.screen);
      state.screenSuggested = false;
      setMode("select");
      status("Screen corners set");
      afterScreenSet();
    }
    markDirty();
    renderMeta();
    draw();
    return;
  }
  // select mode: screen corner, selected box corner, box body, or nothing
  const sc = state.screen?.length === 4 ? state.screen.findIndex(([x, y]) => pxDist(x, y, p.x, p.y) < 10) : -1;
  if (sc >= 0) {
    state.drag = { kind: "screen-corner", i: sc };
    return;
  }
  const sel = state.items.find((it) => it.id === state.selected);
  if (sel?.box) {
    const ci = corners(sel.box).findIndex(([x, y]) => pxDist(x, y, p.x, p.y) < 10);
    if (ci >= 0) {
      const opposite = corners(sel.box)[(ci + 2) % 4];
      state.drag = { kind: "resize", id: sel.id, anchor: opposite };
      return;
    }
  }
  const hit = [...state.items].reverse().find((it) => it.box && inside(p, it.box));
  if (hit?.box) {
    select(hit.id);
    state.drag = { kind: "move", id: hit.id, start: p, orig: { ...hit.box } };
    return;
  }
  select(null);
  // Dragging empty space moves the photo around (when zoomed in).
  state.drag = { kind: "pan", x: e.clientX, y: e.clientY, ox: state.view.ox, oy: state.view.oy };
  canvas.classList.add("panning");
});

window.addEventListener("mousemove", (e) => {
  const d = state.drag;
  if (!d) return;
  if (d.kind === "pan") {
    state.view.ox = d.ox + e.clientX - d.x;
    state.view.oy = d.oy + e.clientY - d.y;
    clampView();
    draw();
    return;
  }
  const p = toFrac(e);
  if (d.kind === "new") d.cur = p;
  else if (d.kind === "screen-corner" && state.screen) state.screen[d.i] = [round(p.x), round(p.y)];
  else {
    const item = state.items.find((it) => it.id === d.id);
    if (!item?.box) return;
    if (d.kind === "move") {
      const dx = p.x - d.start.x;
      const dy = p.y - d.start.y;
      item.box = {
        ...d.orig,
        x: round(clamp(Math.min(d.orig.x + dx, 1 - d.orig.w))),
        y: round(clamp(Math.min(d.orig.y + dy, 1 - d.orig.h))),
      };
    } else if (d.kind === "resize") {
      item.box = normBox({ x: d.anchor[0], y: d.anchor[1], w: p.x - d.anchor[0], h: p.y - d.anchor[1] });
    }
    d.moved = true;
  }
  draw();
});

window.addEventListener("mouseup", () => {
  const d = state.drag;
  state.drag = null;
  if (!d) return;
  if (d.kind === "pan") {
    canvas.classList.remove("panning");
    return;
  }
  if (d.kind === "new") {
    const box = normBox({ x: d.start.x, y: d.start.y, w: d.cur.x - d.start.x, h: d.cur.y - d.start.y });
    if (box.w > MIN_BOX && box.h > MIN_BOX) {
      const item = addItem(box);
      markDirty();
      select(item.id);
      if (/** @type {HTMLInputElement} */ ($("#auto-ocr")).checked) runOcr(item);
    } else draw();
  } else if (d.kind === "screen-corner") {
    state.screen = state.screen && orderCorners(state.screen);
    const wasSuggested = state.screenSuggested;
    state.screenSuggested = false;
    markDirty();
    renderMeta();
    draw();
    if (wasSuggested) afterScreenSet();
  } else if (d.moved) {
    markDirty();
    renderItems();
  }
});

// ------------------------------------------------------------------ detection

/** IoU of two boxes. @param {Box} a @param {Box} b */
function boxIou(a, b) {
  const ix = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  const iy = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  const inter = ix * iy;
  return inter / (a.w * a.h + b.w * b.h - inter);
}

/** Pre-fill the screen from the nearest photo that has one, refined by detection. @param {string} name */
async function suggestScreen(name) {
  const prior = await api(`/api/images/${enc(name)}/prior-screen`);
  if (current() !== name) return; // the user moved on
  if (!prior.corners) {
    const guess = await api(`/api/images/${enc(name)}/detect-screen`, { method: "POST", body: JSON.stringify({ prior: null }) });
    if (current() !== name || !guess.corners || state.screen) return;
    state.screen = guess.corners;
    state.screenSource = "detection";
  } else {
    const body = { prior: { corners: prior.corners }, prior_image: prior.from };
    const guess = await api(`/api/images/${enc(name)}/detect-screen`, { method: "POST", body: JSON.stringify(body) });
    if (current() !== name || state.screen) return;
    state.screen = guess.corners ?? prior.corners;
    const how = { tracked: " (tracked)", outline: " (snapped to outline)" }[guess.method] ?? " (copied)";
    state.screenSource = `${prior.from}${how}`;
  }
  state.screenSuggested = true;
  rebase();
  renderMeta();
  if (!(state.zoomToScreen && zoomToScreen())) draw();
  status(`Screen suggested from ${state.screenSource}: Enter to accept, or drag a corner`);
}

function acceptScreen() {
  if (!state.screenSuggested) return;
  state.screenSuggested = false;
  markDirty();
  renderMeta();
  draw();
  afterScreenSet();
}

async function detectScreen() {
  const name = current();
  if (!name) return;
  status("Detecting the screen…");
  const prior = state.screen?.length === 4 ? { corners: state.screen } : null;
  const guess = await api(`/api/images/${enc(name)}/detect-screen`, { method: "POST", body: JSON.stringify({ prior }) });
  if (current() !== name) return;
  if (!guess.corners) {
    status("No screen outline found: click its corners with Q", "error");
    return;
  }
  state.screen = guess.corners;
  state.screenSuggested = true;
  state.screenSource = "detection";
  record(); // asked for with D, so undoable (it isn't saved until accepted)
  renderMeta();
  draw();
  status("Screen detected: Enter to accept, or drag a corner");
}

function afterScreenSet() {
  if (state.zoomToScreen) zoomToScreen();
  if (/** @type {HTMLInputElement} */ ($("#auto-tiles")).checked) findTiles();
}

async function findTiles() {
  const name = current();
  if (!name || state.screen?.length !== 4) {
    status("Set the screen first (Q or D)", "error");
    return;
  }
  status("Finding tiles…");
  const { tiles } = await api(`/api/images/${enc(name)}/detect-tiles`, { method: "POST", body: JSON.stringify({ screen: { corners: state.screen } }) });
  if (current() !== name) return;
  /** @type {Item[]} */
  const added = [];
  for (const t of tiles) {
    if (state.items.some((it) => it.box && boxIou(it.box, t.box) >= 0.5)) continue;
    added.push(addItem(t.box, { partial: !!t.partial }));
  }
  if (added.length) markDirty();
  draw();
  renderItems();
  status(`Found ${tiles.length} tile(s), added ${added.length} new`);
  if (/** @type {HTMLInputElement} */ ($("#auto-ocr")).checked) {
    for (const [i, item] of added.entries()) {
      if (current() !== name) return;
      status(`Reading tile ${i + 1}/${added.length}…`);
      await runOcr(item);
    }
    status(`Found ${tiles.length} tile(s), added ${added.length}; OCR done`);
  }
}

function togglePartial() {
  const item = state.items.find((it) => it.id === state.selected);
  if (!item) return;
  item.partial = !item.partial;
  markDirty();
  draw();
  renderItems();
}

// ------------------------------------------------------------------ sidebar

/** @param {string} tag @param {Record<string, any>} [props] @param {(Node|string)[]} [children] */
function el(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  for (const c of children) node.append(c);
  return node;
}

function renderMeta() {
  const svc = /** @type {HTMLSelectElement} */ ($("#service"));
  const info = $("#screen-info");
  if (state.screen?.length === 4 && state.screenSuggested) {
    const accept = el("button", { textContent: "Accept", title: "Keep these corners (Enter)" });
    accept.addEventListener("click", acceptScreen);
    info.replaceChildren(`Screen: suggested from ${state.screenSource} `, accept);
  } else {
    info.textContent = state.screen?.length === 4 ? "Screen: 4 corners set" : "Screen: not set (Q to click corners, D to detect)";
  }
  svc.disabled = !state.img;
}

/** One search result row; shows the alias when that's what matched. @param {Item} item @param {Suggestion} s */
function resultRow(item, s) {
  const alias = s.matched_name && s.matched_name !== s.title.toLowerCase() ? ` · as "${s.matched_name}"` : "";
  const li = el("li", { textContent: `${s.title} (${s.year ?? "?"}) · ${s.type} · IMDb ${s.rating}${alias}` });
  li.addEventListener("click", () => assign(item, s));
  return li;
}

/** @param {Item} item @param {number} i */
function renderItem(item, i) {
  const fmtVotes = (/** @type {number} */ v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(v));
  const info = item.meta
    ? `${item.meta.year ?? "?"} · ${item.meta.type} · IMDb ${item.meta.rating} (${fmtVotes(item.meta.votes)})`
    : item.box ? "Unidentified tile" : "No box (draw one with B)";
  const head = el("div", { className: "head" }, [
    el("span", { className: "num", textContent: `#${i + 1}` }),
    el("span", { className: "name", textContent: item.title ?? "Unidentified" }),
  ]);
  if (item.meta?.imdb_url) head.append(el("a", { href: item.meta.imdb_url, target: "_blank", rel: "noopener", textContent: "IMDb ↗" }));

  const ocrBtn = el("button", { textContent: item.ocrLoading ? "Reading…" : "Run OCR", disabled: item.ocrLoading || !item.box });
  ocrBtn.addEventListener("click", (e) => { e.stopPropagation(); runOcr(item); });
  const del = el("button", { textContent: "Delete", title: "Delete box (Delete key)" });
  del.addEventListener("click", (e) => { e.stopPropagation(); removeItem(item.id); });
  const clear = el("button", { textContent: "Clear title", hidden: !item.imdb_id });
  clear.addEventListener("click", (e) => { e.stopPropagation(); unassign(item); });

  const partialInput = /** @type {HTMLInputElement} */ (el("input", { type: "checkbox", checked: !!item.partial }));
  partialInput.addEventListener("click", (e) => e.stopPropagation());
  partialInput.addEventListener("change", () => {
    item.partial = partialInput.checked;
    markDirty();
    draw();
  });
  const partialBox = el("label", { className: "check", title: "Cut off by the screen's edge (P)" }, [partialInput, " Partly visible"]);
  partialBox.addEventListener("click", (e) => e.stopPropagation());

  const search = /** @type {HTMLInputElement} */ (el("input", { placeholder: "Search IMDb titles…", value: item.query ?? "" }));
  search.dataset.item = String(item.id);
  const results = el("ul", { className: "results", hidden: !item.results.length });
  item.results.forEach((s) => {
    results.append(resultRow(item, s));
  });
  let timer = 0;
  search.addEventListener("input", () => {
    item.query = search.value; // kept across redraws
    clearTimeout(timer);
    timer = window.setTimeout(async () => {
      const q = search.value.trim();
      const found = q ? await api(`/api/search?q=${enc(q)}`) : [];
      if ((item.query ?? "").trim() !== q) return; // typed on since: a newer search is coming
      item.results = found;
      renderItems(); // this card may have been redrawn meanwhile; focus and caret are kept
    }, 200);
  });
  search.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && item.results[0]) assign(item, item.results[0]);
    e.stopPropagation();
  });

  const card = el("li", { className: `item${item.imdb_id ? " identified" : ""}${item.id === state.selected ? " selected" : ""}` }, [
    head,
    el("div", { className: "info", textContent: info }),
    el("div", { className: "row" }, [ocrBtn, clear, el("span", { className: "grow" }), partialBox, del]),
    el("div", { className: "row" }, [search]),
    results,
  ]);
  if (item.ocr) {
    if (item.ocr.lines.length) card.append(el("div", { className: "lines", textContent: `read: ${item.ocr.lines.join(" / ")}` }));
    const chips = el("div", { className: "chips" });
    for (const s of item.ocr.suggestions) {
      const alias = s.matched_name && s.matched_name !== s.title.toLowerCase() ? ` as "${s.matched_name}"` : "";
      const chip = el("button", {
        className: `chip${s.confident ? " confident" : ""}`,
        textContent: `${s.title} (${s.year ?? "?"})${alias} ${Math.round(s.similarity)}%`,
        title: `${s.type} · IMDb ${s.rating} (${s.votes} votes) · read "${s.source_text}"`,
      });
      chip.addEventListener("click", (e) => { e.stopPropagation(); assign(item, s); });
      chips.append(chip);
    }
    if (!item.ocr.suggestions.length) chips.append(el("span", { className: "muted", textContent: "No OCR match: search instead" }));
    card.append(chips);
  }
  card.addEventListener("click", () => select(item.id));
  return card;
}

function renderItems() {
  const list = $("#items");
  // Redraws happen while you type (OCR finishing on other tiles, selecting this one): keep the
  // search box you're typing in focused, with its cursor where it was.
  const active = document.activeElement;
  const typing = active instanceof HTMLInputElement && list.contains(active) ? active : null;
  const focusedItem = typing?.dataset.item;
  const caret = [typing?.selectionStart ?? null, typing?.selectionEnd ?? null];
  list.replaceChildren(...state.items.map(renderItem));
  if (!state.items.length && state.img) list.append(el("li", { className: "muted", textContent: "No tiles yet: press B and drag around a title tile." }));
  if (focusedItem) {
    const again = /** @type {HTMLInputElement|null} */ (list.querySelector(`input[data-item="${focusedItem}"]`));
    if (again) {
      again.focus({ preventScroll: true });
      if (caret[0] != null && caret[1] != null) again.setSelectionRange(caret[0], caret[1]);
    }
  }
}

/** @param {number} id */
function removeItem(id) {
  state.items = state.items.filter((it) => it.id !== id);
  if (state.selected === id) state.selected = null;
  markDirty();
  draw();
  renderItems();
}

// ------------------------------------------------------------------ load / save

function toLabel() {
  return {
    schema_version: 2,
    service: /** @type {HTMLSelectElement} */ ($("#service")).value,
    notes: /** @type {HTMLInputElement} */ ($("#notes")).value,
    screen: state.screen?.length === 4 && !state.screenSuggested ? { corners: state.screen } : null,
    titles: state.items.filter((it) => it.imdb_id).map((it) => ({ imdb_id: it.imdb_id, title: it.title, box: it.box, partial: !!it.partial })),
    unidentified: state.items.filter((it) => !it.imdb_id && it.box).map((it) => ({ box: it.box, note: it.note ?? "", partial: !!it.partial })),
  };
}

// One save at a time: the save on changing photo and Cmd+S used to race on the server.
let saving = Promise.resolve();

function save() {
  const run = saving.then(saveNow);
  saving = run.catch(() => {});
  return run;
}

async function saveNow() {
  const name = current();
  if (!name) return;
  try {
    const sent = JSON.stringify(toLabel());
    await api(`/api/images/${enc(name)}/label`, { method: "PUT", body: sent });
    // Edits made while the request was in flight are still unsaved.
    state.dirty = current() === name && JSON.stringify(toLabel()) !== sent;
    const entry = state.images[state.index];
    entry.labelled = true;
    entry.titles = state.items.filter((it) => it.imdb_id).length;
    entry.unidentified = state.items.filter((it) => !it.imdb_id && it.box).length;
    entry.screen = state.screen?.length === 4;
    renderImageList();
    status(`Saved ${name}`);
  } catch (err) {
    const why = err instanceof TypeError ? "server unreachable, restarting?" : String(err);
    status(`Not saved yet (${why}): retrying…`, "error");
    if (current() === name) scheduleSave(RETRY_MS);
  }
}

/** @param {number} i */
async function openImage(i) {
  if (i < 0 || i >= state.images.length) return;
  clearTimeout(autosaveTimer); // saved right here instead
  if (state.dirty) await save();
  state.index = i;
  const name = current();
  const label = await api(`/api/images/${enc(name)}/label`);
  state.items = [];
  state.selected = null;
  state.screen = label.screen?.corners ?? null;
  state.screenSuggested = false;
  state.screenSource = "";
  for (const t of label.titles) addItem(t.box ?? null, { imdb_id: t.imdb_id, title: t.title, partial: !!t.partial });
  for (const u of label.unidentified) addItem(u.box, { note: u.note ?? "", partial: !!u.partial });
  /** @type {HTMLSelectElement} */ ($("#service")).value = state.services.includes(label.service) ? label.service : "other";
  /** @type {HTMLInputElement} */ ($("#notes")).value = label.notes ?? "";
  state.dirty = false;
  resetHistory();

  // A refresh or a fresh tab reopens this photo, not the first unlabelled one.
  history.replaceState(null, "", `?image=${enc(name)}`);
  localStorage.setItem(LAST_PHOTO_KEY, name);

  const img = new Image();
  img.src = `/api/images/${enc(name)}/file`;
  await img.decode();
  state.img = img;
  $("#empty").hidden = true;
  renderImageList();
  renderMeta();
  layout();
  renderItems();
  status(`${name}${label.updated_at ? ` · saved ${label.updated_at.slice(0, 16).replace("T", " ")}` : " · new"}`);
  if (!state.screen) suggestScreen(name);
  // Fill in IMDb details for already-labelled titles.
  for (const item of state.items.filter((it) => it.imdb_id && !it.meta)) {
    api(`/api/titles/${enc(/** @type {string} */ (item.imdb_id))}`).then((t) => {
      item.meta = { year: t.year, type: t.type, rating: t.rating, votes: t.votes, imdb_url: t.imdb_url };
      renderItems();
    }).catch(() => {});
  }
}

function renderImageList() {
  const sel = /** @type {HTMLSelectElement} */ ($("#image-select"));
  /** @type {Map<string, HTMLElement[]>} */
  const groups = new Map();
  state.images.forEach((im, i) => {
    const mark = im.labelled ? `✓ ${im.titles}${im.unidentified ? `+${im.unidentified}?` : ""}` : "·";
    const short = im.folder ? im.name.slice(im.folder.length + 1) : im.name;
    const option = el("option", { value: String(i), textContent: `${mark}  ${short}`, selected: i === state.index });
    groups.set(im.folder, [...(groups.get(im.folder) ?? []), option]);
  });
  // One group per folder (screens/netflix/ → "netflix"); photos at the top level need none.
  sel.replaceChildren(...[...groups].flatMap(([folder, options]) => {
    if (!folder) return options;
    const done = state.images.filter((im) => im.folder === folder && im.labelled).length;
    const group = el("optgroup", { label: `${folder} (${done}/${options.length} labelled)` });
    group.append(...options);
    return [group];
  }));
  $("#position").textContent = state.images.length ? `${state.index + 1} / ${state.images.length}` : "";
}

const LAST_PHOTO_KEY = "kibitz-annotator:last-photo";

async function loadImages(preferName = "") {
  state.images = await api("/api/images");
  if (!state.images.length) {
    $("#empty").hidden = false;
    renderImageList();
    renderMeta();
    return;
  }
  const wanted = preferName || localStorage.getItem(LAST_PHOTO_KEY) || "";
  const preferred = state.images.findIndex((im) => im.name === wanted);
  const firstUnlabelled = state.images.findIndex((im) => !im.labelled);
  await openImage(preferred >= 0 ? preferred : Math.max(0, firstUnlabelled));
}

// ------------------------------------------------------------------ wiring

async function init() {
  const info = await api("/api/status");
  state.services = info.services;
  /** @type {HTMLSelectElement} */ ($("#service")).replaceChildren(...info.services.map((s) => el("option", { value: s, textContent: s })));
  if (!info.index_titles) status("No title index: run `just build-index` for search and OCR", "error");

  $("#undo").addEventListener("click", () => travel(-1));
  $("#redo").addEventListener("click", () => travel(1));
  $("#service").addEventListener("change", markDirty);
  $("#notes").addEventListener("input", markDirty);
  $("#notes").addEventListener("keydown", (e) => e.stopPropagation());
  $("#save").addEventListener("click", save);
  $("#prev").addEventListener("click", () => openImage(state.index - 1));
  $("#next").addEventListener("click", () => openImage(state.index + 1));
  $("#image-select").addEventListener("change", (e) => openImage(Number(/** @type {HTMLSelectElement} */ (e.target).value)));
  document.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => setMode(/** @type {string} */ (/** @type {HTMLElement} */ (b).dataset.mode))));
  $("#import").addEventListener("click", async () => {
    const r = await api("/api/import", { method: "POST" });
    status(`Imported ${r.imported.length} photo(s)${r.skipped.length ? `, skipped ${r.skipped.length}` : ""}`);
    await loadImages(r.imported[0] ?? current() ?? "");
  });
  $("#detect-screen").addEventListener("click", detectScreen);
  $("#find-tiles").addEventListener("click", findTiles);
  $("#suggest").addEventListener("click", async () => {
    if (!current()) return;
    status("Reading the whole photo…");
    const { suggestions } = await api(`/api/images/${enc(current())}/ocr-photo`, { method: "POST" });
    const have = new Set(state.items.map((it) => it.imdb_id));
    let added = 0;
    for (const s of /** @type {Suggestion[]} */ (suggestions)) {
      if (have.has(s.imdb_id) || !s.box) continue;
      const item = addItem(s.box);
      assign(item, s);
      added++;
    }
    status(`Added ${added} title(s) from OCR: adjust each box to its tile`);
    draw();
    renderItems();
  });

  window.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      save();
      return;
    }
    // Shortcuts pause only while typing: in a text box or a drop-down, not on a checkbox.
    const t = e.target;
    const typing =
      (t instanceof HTMLInputElement && !["checkbox", "radio", "button"].includes(t.type)) ||
      t instanceof HTMLSelectElement ||
      t instanceof HTMLTextAreaElement;
    if (typing) return;
    if ((e.metaKey || e.ctrlKey) && (e.key.toLowerCase() === "z" || e.key.toLowerCase() === "y")) {
      e.preventDefault();
      travel(e.key.toLowerCase() === "y" || e.shiftKey ? 1 : -1);
      return;
    }
    if (e.metaKey || e.ctrlKey) return; // leave other browser shortcuts alone
    if (e.key === " ") {
      e.preventDefault(); // hold Space and drag to pan
      state.spaceDown = true;
      canvas.classList.add("pan");
      return;
    }
    const key = e.key.toLowerCase();
    const v = state.view;
    if (key === "z") {
      state.zoomToScreen = true; // also for the next photos, until 0
      if (!zoomToScreen()) status("Will zoom to the screen once it's set (Q, D, or the suggestion)");
      return;
    }
    if (key === "0") return fitPhoto();
    if (key === "=" || key === "+") return zoomAt(1.4, v.cw / 2, v.ch / 2);
    if (key === "-") return zoomAt(1 / 1.4, v.cw / 2, v.ch / 2);
    if (key === "v" || key === "escape") setMode("select");
    else if (key === "b") setMode("tile");
    else if (key === "q") setMode("screen");
    else if (key === "d") detectScreen();
    else if (key === "f") findTiles();
    else if (key === "enter") acceptScreen();
    else if (key === "p") togglePartial();
    else if ((key === "delete" || key === "backspace") && state.selected != null) removeItem(state.selected);
    else if (key === "arrowleft") openImage(state.index - 1);
    else if (key === "arrowright") openImage(state.index + 1);
  });
  window.addEventListener("keyup", (e) => {
    if (e.key === " ") {
      state.spaceDown = false;
      canvas.classList.remove("pan");
    }
  });
  window.addEventListener("resize", layout);
  window.addEventListener("beforeunload", (e) => {
    if (state.dirty) e.preventDefault();
  });

  setMode("select");
  // Deep link: /?image=2026-12-12-001.jpg opens that photo.
  await loadImages(new URLSearchParams(location.search).get("image") ?? "");
}

init().catch((err) => status(`Failed to start: ${err}`, "error"));
