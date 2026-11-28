// UI-Bausteine: Icons, DOM-Helfer, Tooltips, Ripple, Toasts, Dialoge, Zeitformat.

const P = {
  home: '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v10h13V10"/><path d="M10 20v-5h4v5"/>',
  link: '<path d="M10 14a5 5 0 0 0 7.07 0l3-3a5 5 0 0 0-7.07-7.07l-1 1"/><path d="M14 10a5 5 0 0 0-7.07 0l-3 3a5 5 0 0 0 7.07 7.07l1-1"/>',
  download: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/>',
  queue: '<path d="M9 6h12M9 12h12M9 18h12"/><circle cx="4" cy="6" r="1.2"/><circle cx="4" cy="12" r="1.2"/><circle cx="4" cy="18" r="1.2"/>',
  scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.12 15.88M14.47 14.48 20 20M8.12 8.12 12 12"/>',
  tag: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  tools: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
  settings: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  play: '<path d="M7 4.5v15l12.5-7.5z" fill="currentColor" stroke="none"/>',
  pause: '<rect x="6" y="4.5" width="4" height="15" rx="1" fill="currentColor" stroke="none"/><rect x="14" y="4.5" width="4" height="15" rx="1" fill="currentColor" stroke="none"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>',
  prev: '<path d="M19 20 9 12l10-8z"/><path d="M5 19V5"/>',
  next: '<path d="m5 4 10 8-10 8z"/><path d="M19 5v14"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  check: '<path d="m4.5 12.5 5 5 10-11"/>',
  trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  folderOpen: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v1"/><path d="M3 19 5.5 11h16L19 19z"/>',
  file: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
  music: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
  redo: '<path d="m15 14 5-5-5-5"/><path d="M20 9H9a5 5 0 0 0 0 10h3"/>',
  zoomIn: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3M11 8v6M8 11h6"/>',
  zoomOut: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3M8 11h6"/>',
  fit: '<path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4M9 20H5a1 1 0 0 1-1-1v-4"/>',
  chevronRight: '<path d="m9 6 6 6-6 6"/>',
  chevronLeft: '<path d="m15 6-6 6 6 6"/>',
  arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  arrowLeft: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  clipboard: '<rect x="8" y="3" width="8" height="4" rx="1"/><path d="M16 5h2a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.9-3.5L3 10"/><path d="M3 4v6h6"/><path d="M4 13a8 8 0 0 0 14.9 3.5L21 14"/><path d="M21 20v-6h-6"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-5M12 8h.01"/>',
  error: '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  save: '<path d="M5 3h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M7 3v5h8M7 21v-7h10v7"/>',
  wand: '<path d="M15 4V2M15 16v-2M8 9h2M20 9h2M17.8 11.8 19 13M17.8 6.2 19 5M12.2 6.2 11 5"/><path d="m3 21 9-9"/><path d="M12.2 11.8 11 13"/>',
  sparkles: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  external: '<path d="M14 4h6v6"/><path d="M20 4 10 14"/><path d="M19 13v6a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h6"/>',
  keyboard: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
  steps: '<path d="M4 7h4v4H4zM10 13h4v4h-4zM16 7h4v4h-4z"/><path d="M8 9h8M12 13v-4"/>',
  marker: '<path d="M12 3v18"/><path d="M12 3h6l-2 3 2 3h-6"/>',
  flag: '<path d="M4 22V4"/><path d="M4 4h12l-2 4 2 4H4"/>',
  wave: '<path d="M2 12h2M6 8v8M10 4v16M14 7v10M18 10v4M22 12h-2"/>',
  text: '<path d="M4 6h16M4 12h10M4 18h14"/>',
  layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
  disc: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  upload: '<path d="M12 21V9"/><path d="m7 14 5-5 5 5"/><path d="M5 3h14"/>',
  shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/>',
  split: '<path d="M16 3h5v5"/><path d="M8 3H3v5"/><path d="M12 22v-8.3a4 4 0 0 0-1.2-2.8L3 3"/><path d="m15 9 6-6"/>',
  rename: '<path d="M4 7V4h16v3M9 20h6M12 4v16"/>',
  more: '<circle cx="5" cy="12" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="19" cy="12" r="1.3"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  profile: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M7 9h10M7 13h6"/>',
  headphones: '<path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1v-6h3zM3 19a2 2 0 0 0 2 2h1v-6H3z"/>',
};

export function icon(name, cls = "") {
  return `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[name] || P.info}</svg>`;
}

export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// DOM-Builder: h("button.btn.primary", {onclick, "data-tip": "…"}, "Text")
export function h(sel, attrs = {}, ...children) {
  const [tag, ...classes] = sel.split(".");
  const el = document.createElement(tag || "div");
  if (classes.length) el.className = classes.join(" ");
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function frag(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

export function btn(label, opts = {}) {
  const { icon: ic, kind = "", tip, onClick, size = "", disabled, kbd } = opts;
  const b = h(`button.btn${kind ? "." + kind : ""}${size ? "." + size : ""}`, {
    type: "button",
    "data-tip": tip,
    "data-kbd": kbd,
    disabled,
    onclick: onClick,
  });
  b.innerHTML = (ic ? icon(ic) : "") + (label ? `<span>${esc(label)}</span>` : "");
  return b;
}

export function iconBtn(ic, tip, onClick, extra = "") {
  const b = h(`button.icon-btn${extra ? "." + extra.split(" ").join(".") : ""}`, { type: "button", "data-tip": tip, "aria-label": tip, onclick: onClick });
  b.innerHTML = icon(ic);
  return b;
}

export function setLoading(button, on) {
  if (!button) return;
  button.classList.toggle("loading", !!on);
  button.disabled = !!on;
}

// ------------------------------------------------------------------ Zeit
export function fmtTime(sec, precise = false) {
  if (sec === null || sec === undefined || isNaN(sec)) return "–";
  sec = Math.max(0, sec);
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  const ss = precise ? s.toFixed(1).padStart(4, "0") : String(Math.floor(s)).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${String(m).padStart(2, "0")}:${ss}`;
}

export function parseTime(text) {
  if (text === null || text === undefined) return null;
  const t = String(text).trim().replace(",", ".");
  if (!t) return null;
  if (/^\d+(\.\d+)?$/.test(t)) return parseFloat(t);
  const parts = t.split(":");
  if (parts.length < 2 || parts.length > 3 || parts.some((p) => p === "" || isNaN(p))) return null;
  let v = 0;
  for (const p of parts) v = v * 60 + parseFloat(p);
  return v;
}

export function fmtDate(ts) {
  const d = new Date(ts * 1000);
  return d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" }) + " " + d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
}

export function basename(p) {
  return String(p || "").split(/[\\/]/).pop();
}

export function dirname(p) {
  const parts = String(p || "").split(/[\\/]/);
  parts.pop();
  return parts.join("\\");
}

export function debounce(fn, ms = 300) {
  let t;
  return (...a) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...a), ms);
  };
}

export function confClass(conf, thr = 80) {
  if (conf >= thr) return "hi";
  if (conf >= thr - 25) return "mid";
  return "lo";
}

export function confBadge(conf, thr = 80) {
  const c = confClass(conf, thr);
  const label = c === "hi" ? "sicher" : c === "mid" ? "eher unsicher" : "unsicher";
  return `<span class="conf ${c}" data-tip="Konfidenz ${conf} % – ${label}"><span class="conf-bar"><i style="width:${conf}%"></i></span>${conf}%</span>`;
}

// ------------------------------------------------------------------ Tooltips
export function initTooltips() {
  const tip = document.getElementById("tooltip");
  let timer = null;
  let current = null;

  const hide = () => {
    clearTimeout(timer);
    tip.classList.remove("show");
    current = null;
  };

  const show = (el) => {
    const text = el.getAttribute("data-tip");
    if (!text) return;
    const kbd = el.getAttribute("data-kbd");
    tip.innerHTML = esc(text) + (kbd ? kbd.split("+").map((k) => `<kbd>${esc(k)}</kbd>`).join("") : "");
    tip.style.left = "0px";
    tip.style.top = "0px";
    tip.classList.add("show");
    const r = el.getBoundingClientRect();
    const t = tip.getBoundingClientRect();
    let top = r.top - t.height - 8;
    if (top < 6) top = r.bottom + 8;
    let left = r.left + r.width / 2 - t.width / 2;
    left = Math.max(6, Math.min(window.innerWidth - t.width - 6, left));
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  };

  // Maus: nach kurzem Verweilen anzeigen. Touch: kein Hover – Tooltip per langem Drücken (0,5 s),
  // er verschwindet nach dem Loslassen von selbst. So bleibt nach einem Tipp kein Tooltip „hängen“.
  document.addEventListener("pointerover", (e) => {
    if (e.pointerType !== "mouse") return;
    const el = e.target.closest?.("[data-tip]");
    if (el === current) return;
    hide();
    if (!el) return;
    current = el;
    timer = setTimeout(() => current === el && show(el), 380);
  });
  let pressTimer = null;
  let pressShown = false;
  document.addEventListener("pointerdown", (e) => {
    hide();
    if (e.pointerType === "mouse") return;
    const el = e.target.closest?.("[data-tip]");
    if (!el) return;
    pressShown = false;
    clearTimeout(pressTimer);
    pressTimer = setTimeout(() => { current = el; show(el); pressShown = true; }, 500);
  }, true);
  const endPress = () => {
    clearTimeout(pressTimer);
    if (pressShown) timer = setTimeout(hide, 1600);
  };
  document.addEventListener("pointerup", endPress, true);
  document.addEventListener("pointercancel", endPress, true);
  // Nach langem Drücken kein Klick auslösen (der Nutzer wollte nur die Erklärung sehen)
  document.addEventListener("click", (e) => {
    if (pressShown) { e.preventDefault(); e.stopPropagation(); pressShown = false; }
  }, true);
  // Kein Kontextmenü/Textauswahl beim langen Drücken auf Schaltflächen
  document.addEventListener("contextmenu", (e) => {
    if (e.pointerType !== "mouse" && e.target.closest?.("[data-tip]")) e.preventDefault();
  });
  document.addEventListener("wheel", hide, { passive: true, capture: true });
  document.addEventListener("scroll", hide, { passive: true, capture: true });
  document.addEventListener("keydown", hide, true);
}

// ------------------------------------------------------------------ Ripple
export function initRipple() {
  document.addEventListener("pointerdown", (e) => {
    const el = e.target.closest?.(".btn, .icon-btn, .nav-item, .chip-btn, .settings-nav button, .tab, .segmented button, .tool-card");
    if (!el || el.disabled) return;
    const r = el.getBoundingClientRect();
    const size = Math.max(r.width, r.height) * 2.2;
    const span = document.createElement("span");
    span.className = "ripple";
    span.style.width = span.style.height = size + "px";
    span.style.left = e.clientX - r.left - size / 2 + "px";
    span.style.top = e.clientY - r.top - size / 2 + "px";
    el.appendChild(span);
    setTimeout(() => span.remove(), 600);
  });
}

// ------------------------------------------------------------------ Toasts
const TOAST_ICONS = { ok: "check", err: "error", warn: "alert", info: "info" };

export function toast(title, type = "info", opts = {}) {
  const host = document.getElementById("toasts");
  const timeout = opts.timeout ?? (type === "err" ? 8000 : 4200);
  const el = h(`div.toast.${type}`);
  el.innerHTML = `<div class="t-icon">${icon(TOAST_ICONS[type] || "info")}</div>
    <div class="t-body"><div class="t-title">${esc(title)}</div>${opts.detail ? `<div class="t-detail">${esc(opts.detail)}</div>` : ""}<div class="t-actions"></div></div>`;
  const close = iconBtn("x", "Schließen", () => dismiss(), "sm t-close");
  el.appendChild(close);
  const actions = el.querySelector(".t-actions");
  for (const a of opts.actions || []) {
    actions.appendChild(btn(a.label, { size: "sm", kind: a.kind || "", icon: a.icon, onClick: () => { a.onClick(); dismiss(); } }));
  }
  if (!opts.actions?.length) actions.remove();
  if (timeout) {
    const bar = h("div.t-timer", { style: { animationDuration: timeout + "ms" } });
    el.appendChild(bar);
  }
  host.appendChild(el);
  let timer = timeout ? setTimeout(dismiss, timeout) : null;
  el.addEventListener("mouseenter", () => { clearTimeout(timer); el.querySelector(".t-timer")?.style.setProperty("animation-play-state", "paused"); });
  el.addEventListener("mouseleave", () => { if (timeout) { timer = setTimeout(dismiss, 1800); } });
  function dismiss() {
    clearTimeout(timer);
    el.classList.add("out");
    setTimeout(() => el.remove(), 260);
  }
  while (host.children.length > 5) host.firstElementChild.remove();
  return dismiss;
}

export function toastError(e, title) {
  toast(title || e.message || "Fehler", "err", { detail: title ? e.message : e.detail });
}

// ------------------------------------------------------------------ Dialoge
export function modal({ title, body, actions = [], wide = false, xwide = false, onClose, icon: ic }) {
  const root = document.getElementById("modal-root");
  const backdrop = h("div.modal-backdrop");
  const box = h(`div.modal${wide ? ".wide" : ""}${xwide ? ".xwide" : ""}`, { role: "dialog", "aria-modal": "true" });
  const head = h("div.modal-head");
  head.innerHTML = `${ic ? `<span class="chip accent" style="height:32px;width:32px;padding:0;justify-content:center">${icon(ic)}</span>` : ""}<h3>${esc(title)}</h3>`;
  head.appendChild(iconBtn("x", "Schließen (Esc)", () => close(null)));
  const content = h("div.modal-body");
  if (typeof body === "string") content.innerHTML = body;
  else if (body) content.appendChild(body);
  box.append(head, content);
  if (actions.length) {
    const foot = h("div.modal-foot");
    for (const a of actions) {
      const b = btn(a.label, { kind: a.kind, icon: a.icon, tip: a.tip });
      b.addEventListener("click", async () => {
        if (a.onClick) {
          try {
            setLoading(b, true);
            const r = await a.onClick(close, b);
            if (r === false) return;
          } catch (e) {
            toastError(e);
            return;
          } finally {
            setLoading(b, false);
          }
        }
        if (a.close !== false) close(a.value ?? true);
      });
      foot.appendChild(b);
    }
    box.appendChild(foot);
  }
  backdrop.appendChild(box);
  root.appendChild(backdrop);
  let resolve;
  const promise = new Promise((r) => (resolve = r));
  const onKey = (e) => {
    // Nur der oberste Dialog reagiert auf Esc (verschachtelte Dialoge)
    if (e.key === "Escape" && root.lastElementChild === backdrop) { e.stopPropagation(); close(null); }
  };
  document.addEventListener("keydown", onKey, true);
  backdrop.addEventListener("mousedown", (e) => { if (e.target === backdrop) close(null); });
  function close(value) {
    document.removeEventListener("keydown", onKey, true);
    backdrop.classList.add("out");
    setTimeout(() => backdrop.remove(), 200);
    onClose?.(value);
    resolve(value);
  }
  setTimeout(() => box.querySelector("input, textarea, select")?.focus(), 60);
  return { close, promise, el: box, body: content };
}

export function confirmDialog(title, text, { danger = false, okLabel = "OK", icon: ic = danger ? "alert" : "info" } = {}) {
  const m = modal({
    title,
    icon: ic,
    body: `<p class="muted">${text}</p>`,
    actions: [
      { label: "Abbrechen", kind: "ghost", value: false },
      { label: okLabel, kind: danger ? "danger" : "primary", value: true },
    ],
  });
  return m.promise.then((v) => v === true);
}

export function promptDialog(title, { label = "", value = "", placeholder = "", multiline = false, okLabel = "OK", hint = "" } = {}) {
  const input = multiline
    ? h("textarea.textarea", { placeholder, rows: 12 })
    : h("input.input", { placeholder, value });
  if (multiline) input.value = value;
  const body = h("div.field", {}, label ? h("label", {}, label) : null, input, hint ? h("div.hint", { html: hint }) : null);
  let result = null;
  if (!multiline) input.addEventListener("keydown", (e) => { if (e.key === "Enter") { result = input.value; m.close(input.value); } });
  const m = modal({
    title,
    body,
    wide: multiline,
    actions: [
      { label: "Abbrechen", kind: "ghost", value: null },
      { label: okLabel, kind: "primary", onClick: () => { result = input.value; } },
    ],
  });
  return m.promise.then((v) => (v === null ? null : result ?? v));
}

// Segmentierte Auswahl mit gleitendem Hintergrund
export function segmented(options, value, onChange) {
  const wrap = h("div.segmented");
  const thumb = h("span.seg-thumb");
  wrap.appendChild(thumb);
  const buttons = options.map((o) => {
    const b = h("button", { type: "button", "data-tip": o.tip });
    b.innerHTML = (o.icon ? icon(o.icon) : "") + `<span>${esc(o.label)}</span>`;
    b.addEventListener("click", () => select(o.value, true));
    wrap.appendChild(b);
    return b;
  });
  function place() {
    const i = options.findIndex((o) => o.value === value);
    const b = buttons[i];
    if (!b) return;
    thumb.style.width = b.offsetWidth + "px";
    thumb.style.transform = `translateX(${b.offsetLeft - 4}px)`;
  }
  function select(v, fire) {
    value = v;
    buttons.forEach((b, i) => b.classList.toggle("active", options[i].value === v));
    place();
    if (fire) onChange?.(v);
  }
  requestAnimationFrame(() => select(value, false));
  new ResizeObserver(place).observe(wrap);
  wrap.setValue = (v) => select(v, false);
  return wrap;
}

export function toggle(checked, onChange, label = "") {
  const lab = h("label.toggle");
  const inp = h("input", { type: "checkbox", checked });
  inp.addEventListener("change", () => onChange?.(inp.checked));
  lab.append(inp, h("span.track"));
  if (label) lab.append(h("span", {}, label));
  lab.input = inp;
  return lab;
}

// Tabs mit gleitender Unterstreichung
export function tabs(items, active, onChange) {
  const bar = h("div.tabs");
  const ink = h("span.tab-ink");
  const els = items.map((t) => {
    const b = h("button.tab", { type: "button", "data-tip": t.tip });
    b.innerHTML = (t.icon ? icon(t.icon) : "") + esc(t.label);
    b.addEventListener("click", () => set(t.id, true));
    bar.appendChild(b);
    return b;
  });
  bar.appendChild(ink);
  function set(id, fire) {
    active = id;
    els.forEach((b, i) => b.classList.toggle("active", items[i].id === id));
    const b = els[items.findIndex((t) => t.id === id)];
    if (b) {
      ink.style.width = b.offsetWidth + "px";
      ink.style.transform = `translateX(${b.offsetLeft}px)`;
    }
    if (fire) onChange?.(id);
  }
  requestAnimationFrame(() => set(active, false));
  bar.set = set;
  return bar;
}

export function emptyState(ic, title, text, action) {
  const el = h("div.empty");
  el.innerHTML = `<div class="empty-icon">${icon(ic)}</div><h3>${esc(title)}</h3><p>${esc(text)}</p>`;
  if (action) {
    const wrap = h("div", { style: { marginTop: "18px" } }, action);
    el.appendChild(wrap);
  }
  return el;
}
