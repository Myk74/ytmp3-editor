// Einstiegspunkt: Navigation mit Seitenübergängen, globaler Zustand, Benachrichtigungen.
import { api } from "./api.js";
import { esc, h, icon, initRipple, initTooltips, modal, toast } from "./ui.js";
import * as startView from "./views/start.js";
import * as queueView from "./views/queue.js";
import * as jobView from "./views/job.js";
import * as tagsView from "./views/tags.js";
import * as toolsView from "./views/tools.js";
import * as dupesView from "./views/duplicates.js";
import * as historyView from "./views/history.js";
import * as settingsView from "./views/settings.js";

const ROUTES = {
  start: { mod: startView, nav: "start" },
  queue: { mod: queueView, nav: "queue" },
  job: { mod: jobView, nav: "queue" },
  tags: { mod: tagsView, nav: "tags" },
  tools: { mod: toolsView, nav: "tools" },
  dupes: { mod: dupesView, nav: "dupes" },
  history: { mod: historyView, nav: "history" },
  settings: { mod: settingsView, nav: "settings" },
};

const NAV = [
  { id: "start", label: "Start", icon: "home", tip: "URL eingeben und loslegen" },
  { id: "queue", label: "Warteschlange", icon: "queue", tip: "Alle Aufträge mit Status" },
  { id: "tags", label: "Tag-Editor", icon: "tag", tip: "Tags mehrerer Dateien bearbeiten" },
  { id: "tools", label: "Werkzeuge", icon: "tools", tip: "Einzelfunktionen: Download, Trackliste, Schneiden, Umbenennen" },
  { id: "dupes", label: "Duplikate", icon: "layers", tip: "Doppelte und ähnliche MP3-Dateien in einem Ordner finden" },
  { sep: true },
  { id: "history", label: "Verlauf", icon: "history", tip: "Bereits verarbeitete URLs" },
  { id: "settings", label: "Einstellungen", icon: "settings", tip: "Speicherort, Audio, Erkennung, Tags, Profile" },
];

// ------------------------------------------------------------------ Globaler Zustand
export const store = {
  settings: null,
  info: null,
  jobs: [],
  _listeners: new Set(),
  on(fn) {
    this._listeners.add(fn);
    return () => this._listeners.delete(fn);
  },
  emit() {
    for (const fn of this._listeners) {
      try { fn(this); } catch (e) { console.error(e); }
    }
  },
  async reloadSettings() {
    this.settings = await api.get("/api/settings");
    applyTheme();
    return this.settings;
  },
  async saveSettings(partial) {
    this.settings = await api.put("/api/settings", partial);
    applyTheme();
    return this.settings;
  },
};
window.__store = store;

// ------------------------------------------------------------------ Theme
function applyTheme() {
  const g = store.settings?.general || {};
  let theme = g.theme || "auto";
  if (theme === "auto") theme = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  document.documentElement.classList.toggle("no-anim", g.animations === false);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0d0f15" : "#f4f5fa");
  const tb = document.getElementById("theme-toggle");
  if (tb) tb.innerHTML = icon(theme === "dark" ? "sun" : "moon");
}

// ------------------------------------------------------------------ Navigation
const navEls = {};
function buildNav() {
  const nav = document.getElementById("nav");
  for (const item of NAV) {
    if (item.sep) { nav.appendChild(h("div.nav-sep")); continue; }
    const el = h("button.nav-item", { type: "button", "data-tip": item.tip, onclick: () => { closeDrawer(); go(item.id); } });
    el.innerHTML = `${icon(item.icon)}<span>${esc(item.label)}</span>`;
    nav.appendChild(el);
    navEls[item.id] = el;
  }
}

// Mobil/Tablet: Navigation als ausklappbares Menü (Seitenleiste wird zur Schublade)
function openDrawer() {
  document.body.classList.add("drawer-open");
  document.getElementById("menu-btn").setAttribute("aria-expanded", "true");
  setTimeout(() => setActiveNav(ROUTES[parseHash().route].nav), 30);
}
function closeDrawer() {
  document.body.classList.remove("drawer-open");
  document.getElementById("menu-btn")?.setAttribute("aria-expanded", "false");
}
function initDrawer() {
  const btn = document.getElementById("menu-btn");
  btn.innerHTML = icon("menu");
  btn.addEventListener("click", () => (document.body.classList.contains("drawer-open") ? closeDrawer() : openDrawer()));
  document.getElementById("drawer-backdrop").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && document.body.classList.contains("drawer-open")) closeDrawer(); });
  // Wischen nach links schließt das Menü
  const side = document.querySelector(".sidebar");
  let x0 = null;
  side.addEventListener("touchstart", (e) => { x0 = e.touches[0].clientX; }, { passive: true });
  side.addEventListener("touchend", (e) => {
    if (x0 !== null && e.changedTouches[0].clientX - x0 < -60) closeDrawer();
    x0 = null;
  }, { passive: true });
  matchMedia("(min-width: 901px)").addEventListener("change", (e) => e.matches && closeDrawer());
}

function setActiveNav(id) {
  const ind = document.getElementById("nav-indicator");
  Object.entries(navEls).forEach(([k, el]) => el.classList.toggle("active", k === id));
  const el = navEls[id];
  if (el) {
    ind.style.opacity = "1";
    ind.style.transform = `translateY(${el.offsetTop}px)`;
  }
}

function updateBadges() {
  const active = store.jobs.filter((j) => j.status === "running" || j.status === "queued").length;
  const review = store.jobs.filter((j) => j.status === "review").length;
  const el = navEls.queue;
  if (!el) return;
  el.querySelector(".nav-badge")?.remove();
  if (active || review) {
    const b = h(`span.nav-badge${review && !active ? ".warn" : ""}`, {}, String(active + review));
    el.appendChild(b);
  }
}

export function go(route, param) {
  const hash = "#/" + route + (param ? "/" + param : "");
  if (location.hash === hash) render();
  else location.hash = hash;
}

let current = null; // { el, cleanup, route }
let navCounter = 0;

function parseHash() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const route = ROUTES[parts[0]] ? parts[0] : "start";
  return { route, param: parts[1] ? decodeURIComponent(parts[1]) : null };
}

function setHeader(title, sub = "") {
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-sub").textContent = sub;
}

function render() {
  const { route, param } = parseHash();
  const def = ROUTES[route];
  const host = document.getElementById("view-host");
  const actions = document.getElementById("topbar-actions");
  const myNav = ++navCounter;

  if (current) {
    try { current.cleanup?.(); } catch (e) { console.error(e); }
    const old = current.el;
    old.classList.remove("entering");
    old.classList.add("leaving");
    setTimeout(() => old.remove(), 220);
  }
  actions.innerHTML = "";
  setActiveNav(def.nav);
  const el = h("div.view.entering");
  const back = current && route === "start";
  if (back) el.classList.add("back");
  host.appendChild(el);
  const ctx = {
    param,
    setHeader,
    actions: (...nodes) => { actions.innerHTML = ""; actions.append(...nodes.filter(Boolean)); },
    isCurrent: () => myNav === navCounter,
  };
  setHeader(def.mod.title || "", def.mod.subtitle || "");
  let cleanup = null;
  try {
    cleanup = def.mod.mount(el, ctx);
  } catch (e) {
    console.error(e);
    el.innerHTML = `<div class="card"><b>Fehler beim Anzeigen:</b> ${esc(e.message)}</div>`;
  }
  current = { el, cleanup: typeof cleanup === "function" ? cleanup : null, route };
  el.addEventListener("animationend", () => el.classList.remove("entering", "back"), { once: true });
}

// ------------------------------------------------------------------ Job-Polling & Benachrichtigungen
let lastStatus = null;
async function pollJobs() {
  try {
    const r = await api.get("/api/jobs");
    const jobs = r.jobs || [];
    if (lastStatus) {
      for (const j of jobs) {
        const prev = lastStatus.get(j.id);
        if (prev && prev !== j.status) notify(j);
      }
    }
    lastStatus = new Map(jobs.map((j) => [j.id, j.status]));
    store.jobs = jobs;
    updateBadges();
    store.emit();
  } catch (e) {
    /* Dienst evtl. kurz nicht erreichbar */
  } finally {
    setTimeout(pollJobs, document.hidden ? 3000 : 1000);
  }
}

function notify(j) {
  const viewing = location.hash === `#/job/${j.id}`;
  const open = { label: "Öffnen", icon: "arrowRight", onClick: () => go("job", j.id) };
  if (j.status === "done") {
    toast("Fertig: " + (j.title || "Auftrag"), "ok", { detail: j.message, actions: viewing ? [] : [open] });
  } else if (j.status === "review" && !viewing) {
    toast("Bitte prüfen: " + (j.title || "Auftrag"), "warn", { detail: "Schnittpunkte und Trackliste vor dem Speichern prüfen.", actions: [{ ...open, label: "Zum Editor" }], timeout: 9000 });
  } else if (j.status === "error") {
    toast("Fehlgeschlagen: " + (j.title || "Auftrag"), "err", { detail: j.error, actions: viewing ? [] : [open] });
  }
}

// ------------------------------------------------------------------ Tastenkürzel-Übersicht
export function showShortcuts() {
  const rows = [
    ["Space", "Abspielen / Pause"],
    ["Enter", "Ab ausgewählter Marke abspielen"],
    ["P", "Schnitt anhören (±3 s um die Marke)"],
    ["M", "Marke an Abspielposition setzen"],
    ["Entf", "Ausgewählte Marke löschen"],
    ["← / →", "Vorherige / nächste Marke"],
    ["Shift + ← / →", "Marke um 0,1 s verschieben"],
    ["Alt + ← / →", "Marke um 1 s verschieben"],
    ["+ / −", "Hinein- / herauszoomen"],
    ["0", "Ganze Aufnahme anzeigen"],
    ["Strg + Z / Strg + Y", "Rückgängig / Wiederholen"],
    ["Strg + S", "Schneiden & Speichern"],
    ["?", "Diese Übersicht"],
  ];
  const body = h("div.shortcut-list");
  for (const [k, d] of rows) {
    const keys = h("div.keys");
    keys.innerHTML = k.split(" ").map((p) => (p === "+" || p === "/" ? `<span class="faint">${p}</span>` : `<kbd>${esc(p)}</kbd>`)).join(" ");
    body.append(keys, h("div", {}, d));
  }
  modal({ title: "Tastenkürzel im Editor", icon: "keyboard", body });
}

// ------------------------------------------------------------------ Rechtlicher Hinweis
function legalNotice() {
  const body = h("div.legal-text", {
    html: `<p>Bitte beachte vor der Nutzung:</p>
    <ul>
      <li>Die Nutzungsbedingungen von YouTube und ähnlichen Plattformen erlauben das Herunterladen meist nur dort, wo die Plattform es selbst anbietet.</li>
      <li>Lade nur eigene, gemeinfreie oder frei lizenzierte Inhalte (z. B. Creative Commons) herunter – oder nutze, wo erlaubt, die Privatkopie. Kopierschutz darf nicht umgangen werden; diese Anwendung enthält dafür keine Funktionen.</li>
      <li>Vor einer Veröffentlichung oder kommerziellen Nutzung ist eine juristische Prüfung nötig. Dies ist keine Rechtsberatung.</li>
    </ul>
    <p>Audio wird ausschließlich lokal verarbeitet.</p>`,
  });
  const m = modal({
    title: "Rechtlicher Hinweis",
    icon: "shield",
    body,
    actions: [{ label: "Verstanden", kind: "primary", icon: "check", onClick: () => store.saveSettings({ general: { legal_accepted: true } }) }],
  });
  return m.promise;
}
export { legalNotice };

// ------------------------------------------------------------------ Start
async function boot() {
  initTooltips();
  initRipple();
  buildNav();
  initDrawer();
  if (matchMedia("(hover: none)").matches) document.documentElement.classList.add("touch");
  document.getElementById("version").textContent = "v" + (window.APP_VERSION || "");
  document.getElementById("shortcuts-btn").innerHTML = icon("keyboard");
  document.getElementById("shortcuts-btn").addEventListener("click", showShortcuts);
  document.getElementById("theme-toggle").addEventListener("click", async () => {
    const now = document.documentElement.dataset.theme;
    await store.saveSettings({ general: { theme: now === "dark" ? "light" : "dark" } });
  });
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", applyTheme);
  try {
    await store.reloadSettings();
    store.info = await api.get("/api/system/info");
  } catch (e) {
    toast("Der Programmkern antwortet nicht", "err", { detail: e.message, timeout: 0 });
  }
  window.addEventListener("hashchange", render);
  window.addEventListener("resize", () => setActiveNav(ROUTES[parseHash().route].nav));
  render();
  pollJobs();
  if (store.settings && !store.settings.general.legal_accepted) legalNotice();
  document.addEventListener("keydown", (e) => {
    if (e.key === "?" && !e.target.closest("input, textarea, select, [contenteditable]")) showShortcuts();
  });
}

boot();
