// Startseite: URL eingeben, prüfen, Modus wählen, starten.
import { api, readClipboard } from "../api.js";
import { go, store } from "../app.js";
import { btn, esc, fmtDate, fmtTime, h, icon, segmented, setLoading, toast, toastError } from "../ui.js";

export const title = "Start";
export const subtitle = "Audio aus einer URL laden, in Tracks zerlegen, taggen und speichern";

const URL_RX = /^https?:\/\/\S+$/i;

export function mount(root, ctx) {
  let mode = store.settings?.general?.default_mode || "auto";
  let probe = null;
  let wholePlaylist = false;

  const hero = h("section.hero");
  hero.innerHTML = `
    <div class="hero-wave">${Array.from({ length: 9 }, (_, i) => `<i style="animation-delay:${(i * 0.13).toFixed(2)}s"></i>`).join("")}</div>
    <h2>Was möchtest du heute <span class="grad">zerlegen</span>?</h2>
    <p class="lead">Füge den Link zu einem Album, Mix oder Konzert ein – Trackliste, Schnitte und Tags erledigt die App.</p>`;

  const input = h("input.input", {
    type: "url",
    placeholder: "https://www.youtube.com/watch?v=…  (auch Playlists und andere Plattformen)",
    spellcheck: "false",
    autocomplete: "off",
  });
  const group = h("div.input-group", { html: icon("link") }, input);
  const pasteBtn = btn("Einfügen", { icon: "clipboard", tip: "URL aus der Zwischenablage einfügen und prüfen", kbd: "Strg+V" });
  const checkBtn = btn("Prüfen", { icon: "search", kind: "primary", tip: "URL prüfen: Plattform, Länge, Kapitel, Playlist", kbd: "Enter" });
  hero.appendChild(h("div.url-row", {}, group, pasteBtn, checkBtn));

  const modeSeg = segmented(
    [
      { value: "auto", label: "Automatisch", icon: "bolt", tip: "Alles läuft automatisch – angehalten wird nur bei unsicheren Schnittpunkten" },
      { value: "step", label: "Einzelschritt", icon: "steps", tip: "Vor dem Schneiden immer Trackliste, Schnittpunkte und Tags prüfen" },
    ],
    mode,
    (v) => { mode = v; }
  );
  const tlToggle = btn("Trackliste selbst angeben", { icon: "text", kind: "ghost", size: "sm", tip: "Optional: eigene Titelliste mit Zeitangaben einfügen" });
  const tlArea = h("textarea.textarea.hidden", {
    rows: 6,
    placeholder: "00:00 Künstler – Titel 1\n03:45 Künstler – Titel 2\n…   oder   1. Titel (4:12)",
  });
  tlToggle.addEventListener("click", () => {
    tlArea.classList.toggle("hidden");
    if (!tlArea.classList.contains("hidden")) tlArea.focus();
  });
  hero.appendChild(h("div.options", {}, modeSeg, tlToggle));
  hero.appendChild(h("div", { style: { marginTop: "12px" } }, tlArea));

  const probeHost = h("div", { style: { marginTop: "18px" } });

  // ---------------------------------------------------------------- Schnellzugriff
  const tools = h("div.grid.cols-4.stagger", { style: { marginTop: "22px" } });
  const toolDefs = [
    { icon: "scissors", t: "Lokale Datei schneiden", d: "Eigene Audiodatei mit Trackliste oder Cue-Sheet zerlegen", to: () => go("tools", "split") },
    { icon: "tag", t: "Tags bearbeiten", d: "Mehrere Dateien gleichzeitig taggen, Cover setzen", to: () => go("tags") },
    { icon: "text", t: "Trackliste holen", d: "Titelliste aus URL oder Text erkennen und kopieren", to: () => go("tools", "tracklist") },
    { icon: "rename", t: "Umbenennen", d: "Dateien nach Benennungsschema umbenennen/verschieben", to: () => go("tools", "rename") },
  ];
  for (const tdef of toolDefs) {
    const c = h("button.tool-card", { type: "button", "data-tip": tdef.d, onclick: tdef.to });
    c.innerHTML = `<div class="tc-icon">${icon(tdef.icon)}</div><span class="tc-arrow">${icon("arrowRight")}</span><h4>${esc(tdef.t)}</h4><p>${esc(tdef.d)}</p>`;
    tools.appendChild(c);
  }

  const recent = h("div", { style: { marginTop: "22px" } });
  root.append(hero, probeHost, tools, recent);

  // ---------------------------------------------------------------- Aktionen
  async function doProbe(playlist = false) {
    const url = input.value.trim();
    if (!url) {
      input.classList.add("invalid");
      input.focus();
      return;
    }
    if (!URL_RX.test(url)) {
      input.classList.add("invalid");
      toast("Das sieht nicht wie eine URL aus", "warn", { detail: "Bitte einen vollständigen Link mit https:// einfügen." });
      return;
    }
    input.classList.remove("invalid");
    setLoading(checkBtn, true);
    probeHost.innerHTML = "";
    probeHost.appendChild(skeleton());
    try {
      probe = await api.post("/api/probe", { url, playlist });
      wholePlaylist = playlist;
      renderProbe(url);
    } catch (e) {
      probeHost.innerHTML = "";
      probeHost.appendChild(errorCard(e));
    } finally {
      setLoading(checkBtn, false);
    }
  }

  function skeleton() {
    const c = h("div.card");
    c.innerHTML = `<div class="probe-card"><div class="skeleton" style="width:240px;aspect-ratio:16/9"></div>
      <div class="col"><div class="skeleton" style="height:22px;width:70%"></div><div class="skeleton" style="height:14px;width:40%"></div>
      <div class="skeleton" style="height:24px;width:55%;margin-top:10px"></div></div></div>`;
    return c;
  }

  function errorCard(e) {
    const c = h("div.card");
    c.style.animation = "rise .35s var(--ease)";
    c.innerHTML = `<div class="row" style="align-items:flex-start;gap:14px"><div class="error-badge" style="width:44px;height:44px">${icon("alert")}</div>
      <div class="grow"><h3 style="font-size:15px">${esc(e.message)}</h3>${e.detail ? `<p class="faint" style="font-size:12px;margin-top:4px;word-break:break-word">${esc(e.detail).slice(0, 400)}</p>` : ""}</div></div>`;
    return c;
  }

  function renderProbe(url) {
    probeHost.innerHTML = "";
    const card = h("div.card");
    card.style.animation = "rise .4s var(--ease)";
    const p = probe;
    const thumb = p.thumbnail ? `<img class="probe-thumb" src="${esc(p.thumbnail)}" alt="" referrerpolicy="no-referrer" onerror="this.style.visibility='hidden'">` : `<div class="probe-thumb" style="display:grid;place-items:center">${icon("music")}</div>`;
    const chips = [];
    if (p.extractor) chips.push(`<span class="chip">${icon("globe")}${esc(p.extractor)}</span>`);
    if (p.type === "playlist") chips.push(`<span class="chip accent">${icon("queue")}Playlist · ${p.count} Videos</span>`);
    if (p.duration) chips.push(`<span class="chip">${icon("clock")}${fmtTime(p.duration)}</span>`);
    if (p.type === "video") {
      chips.push(
        p.chapters
          ? `<span class="chip ok" data-tip="Kapitelmarken sind die zuverlässigste Quelle für die Trackliste">${icon("check")}${p.chapters} Kapitel</span>`
          : `<span class="chip" data-tip="Die Trackliste wird aus Beschreibung/Kommentaren oder der Audioanalyse ermittelt">${icon("info")}keine Kapitel</span>`
      );
    }
    card.innerHTML = `<div class="probe-card">${thumb}<div class="probe-meta">
      <h3>${esc(p.title || url)}</h3><p class="muted">${esc(p.channel || "")}</p>
      <div class="chips">${chips.join("")}</div><div class="probe-extra"></div><div class="row wrap probe-actions"></div></div></div>`;
    const extra = card.querySelector(".probe-extra");
    const actions = card.querySelector(".probe-actions");

    if (p.duplicate) {
      const w = h("div.warn-item", { style: { marginBottom: "12px" } });
      w.innerHTML = `${icon("alert")}<span>Diese URL wurde bereits am <b>${fmtDate(p.duplicate.date)}</b> verarbeitet (${p.duplicate.files} Dateien).</span>`;
      extra.appendChild(w);
    }
    if (p.type === "video" && p.playlist_available && !wholePlaylist) {
      const b = btn("Ganze Playlist laden", { icon: "queue", size: "sm", kind: "ghost", tip: "Die URL gehört zu einer Playlist – alle Videos als eigene Aufträge laden", onClick: () => doProbe(true) });
      extra.appendChild(h("div", { style: { marginBottom: "10px" } }, b));
    }

    let selected = null;
    if (p.type === "playlist") {
      selected = new Set(p.entries.map((_, i) => i));
      const list = h("div.playlist-list");
      p.entries.forEach((e, i) => {
        const cb = h("input.check", { type: "checkbox", checked: true });
        cb.addEventListener("change", () => { cb.checked ? selected.add(i) : selected.delete(i); startBtn.querySelector("span").textContent = `${selected.size} Aufträge starten`; });
        list.appendChild(h("label", {}, cb, h("span.grow.ellipsis", {}, e.title || e.url), h("span.faint.mono", {}, e.duration ? fmtTime(e.duration) : "")));
      });
      extra.appendChild(list);
    }

    const startBtn = btn(p.type === "playlist" ? `${p.count} Aufträge starten` : "Starten", {
      icon: "bolt",
      kind: "primary",
      tip: mode === "auto" ? "Herunterladen, Trackliste erkennen, schneiden, taggen und speichern" : "Herunterladen und analysieren – vor dem Speichern wird geprüft",
    });
    startBtn.addEventListener("click", () => start("auto", startBtn));
    const dlBtn = btn("Nur herunterladen", { icon: "download", tip: "Gesamte Audiodatei laden, umwandeln und taggen – ohne Schneiden" });
    dlBtn.addEventListener("click", () => start("download", dlBtn));
    actions.append(startBtn, dlBtn);
    if (p.type === "video") {
      const tlBtn = btn("Nur Trackliste", { icon: "text", kind: "ghost", tip: "Nur die Titelliste ermitteln (ohne Download)", onClick: () => go("tools", "tracklist:" + encodeURIComponent(url)) });
      actions.append(tlBtn);
    }

    async function start(kind, b) {
      let urls = [url];
      let titles = [p.title];
      if (p.type === "playlist") {
        const idx = [...selected].sort((a, z) => a - z);
        if (!idx.length) return toast("Keine Videos ausgewählt", "warn");
        urls = idx.map((i) => p.entries[i].url);
        titles = idx.map((i) => p.entries[i].title);
      }
      setLoading(b, true);
      try {
        const r = await api.post("/api/jobs", { kind, mode, urls, titles, tracklist_text: tlArea.value });
        toast(r.ids.length > 1 ? `${r.ids.length} Aufträge gestartet` : "Auftrag gestartet", "ok");
        if (r.ids.length === 1) go("job", r.ids[0]);
        else go("queue");
      } catch (e) {
        toastError(e);
      } finally {
        setLoading(b, false);
      }
    }
    probeHost.appendChild(card);
  }

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") doProbe();
  });
  input.addEventListener("input", () => input.classList.remove("invalid"));
  input.addEventListener("paste", () => setTimeout(() => URL_RX.test(input.value.trim()) && doProbe(), 30));
  checkBtn.addEventListener("click", () => doProbe());
  pasteBtn.addEventListener("click", async () => {
    try {
      const text = (await readClipboard()).trim();
      if (!text) return toast("Die Zwischenablage ist leer", "warn");
      input.value = text;
      doProbe();
    } catch (e) {
      toastError(e);
    }
  });

  // ---------------------------------------------------------------- Letzte Aufträge
  function renderRecent() {
    const jobs = store.jobs.slice(0, 3);
    recent.innerHTML = "";
    if (!jobs.length) return;
    const head = h("div.row.between", { style: { marginBottom: "10px" } }, h("h3", { style: { fontSize: "15px" } }, "Letzte Aufträge"), btn("Alle anzeigen", { size: "sm", kind: "ghost", icon: "arrowRight", tip: "Zur Warteschlange", onClick: () => go("queue") }));
    recent.appendChild(head);
    const list = h("div.job-list");
    for (const j of jobs) {
      const c = h("div.job-card", { onclick: () => go("job", j.id), "data-tip": "Auftrag öffnen" });
      c.innerHTML = `<div class="jc-icon">${icon(j.kind === "split" ? "scissors" : j.kind === "download" ? "download" : "music")}</div>
        <div class="grow"><div class="jc-title ellipsis">${esc(j.title)}</div><div class="jc-sub">${statusChip(j)}<span>${esc(j.message || "")}</span></div></div><div></div>`;
      list.appendChild(c);
    }
    recent.appendChild(list);
  }
  renderRecent();
  const off = store.on(() => ctx.isCurrent() && !recent.matches(":hover") && renderRecent());
  setTimeout(() => input.focus(), 80);
  return off;
}

export function statusChip(j) {
  const map = {
    queued: ["", "Wartet", "clock"],
    running: ["accent running", j.step_label || "Läuft", "refresh"],
    review: ["warn", "Prüfung nötig", "eye"],
    done: ["ok", "Fertig", "check"],
    error: ["err", "Fehler", "alert"],
    cancelled: ["", "Abgebrochen", "x"],
  };
  const [cls, label, ic] = map[j.status] || ["", j.status, "info"];
  return `<span class="chip ${cls}">${icon(ic)}${esc(label)}</span>`;
}
