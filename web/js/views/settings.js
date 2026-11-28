// Einstellungen: werden sofort gespeichert (JSON im Benutzerprofil); Profile sichern/laden.
import { api, pickFolder } from "../api.js";
import { legalNotice, store } from "../app.js";
import { btn, confirmDialog, debounce, esc, h, icon, modal, promptDialog, setLoading, toast, toastError, toggle } from "../ui.js";
import { insertAt } from "./tools.js";

export const title = "Einstellungen";
export const subtitle = "Änderungen werden automatisch gespeichert";

const opt = (pairs) => pairs.map(([v, l]) => ({ value: v, label: l }));

const SECTIONS = [
  {
    id: "storage", label: "Speicherort", icon: "folder",
    fields: [
      { key: "storage.target_dir", label: "Zielordner", desc: "Hier werden die fertigen Dateien abgelegt", type: "folder" },
      { key: "storage.naming_scheme", label: "Benennungsschema", desc: "Unterordner und Dateiname – „/“ trennt Ordner", type: "scheme" },
      { key: "storage.download_scheme", label: "Schema für „Nur herunterladen“", desc: "Für ganze Dateien ohne Schnitt", type: "scheme" },
      { key: "storage.on_conflict", label: "Bei vorhandener Datei", desc: "Was passiert, wenn der Dateiname schon existiert", type: "select", options: opt([["rename", "Umbenennen – „Titel (2).mp3“"], ["overwrite", "Überschreiben"], ["skip", "Überspringen"]]) },
      { key: "storage.temp_dir", label: "Temporärer Ordner", desc: "Für Downloads und Zwischendateien (leer = Standard)", type: "folder", placeholder: "Standard (Benutzerprofil)" },
      { key: "storage.keep_original_days", label: "Original behalten (Tage)", desc: "So lange bleibt die geladene Datei für erneutes Schneiden erhalten (0 = sofort löschen)", type: "number", min: 0, max: 365 },
      { key: "storage.write_m3u", label: "M3U-Playlist erzeugen", desc: "Playlist-Datei (UTF-8) im Albumordner", type: "toggle" },
      { key: "storage.write_cue", label: "Cue-Sheet erzeugen", desc: "Cue-Sheet für das gesamte Album", type: "toggle" },
      { key: "storage.max_path_length", label: "Maximale Pfadlänge", desc: "Längere Pfade werden gekürzt (Windows: 260)", type: "number", min: 100, max: 1000 },
    ],
  },
  {
    id: "audio", label: "Audio", icon: "music",
    note: "Die Umwandlung nach MP3 ist immer verlustbehaftet – eine höhere Bitrate als die Quelle verbessert die Qualität nicht. Geschnitten wird direkt aus der Originalspur, damit nur einmal kodiert wird.",
    fields: [
      { key: "audio.format", label: "Format", type: "select", options: opt([["mp3", "MP3"], ["m4a", "M4A (AAC)"], ["opus", "Opus"], ["flac", "FLAC (verlustfrei verpackt)"]]) },
      { key: "audio.mp3_mode", label: "MP3-Modus", desc: "VBR V0 ≈ 245 kbit/s – meist die beste Wahl", type: "select", options: opt([["vbr", "VBR (variable Bitrate)"], ["cbr", "CBR (konstante Bitrate)"]]), show: (s) => s.audio.format === "mp3" },
      { key: "audio.mp3_vbr_quality", label: "VBR-Qualität", type: "select", number: true, options: opt([[0, "V0 – höchste"], [1, "V1"], [2, "V2"], [3, "V3"], [4, "V4"]]), show: (s) => s.audio.format === "mp3" && s.audio.mp3_mode === "vbr" },
      { key: "audio.mp3_cbr_bitrate", label: "CBR-Bitrate", type: "select", number: true, options: opt([[128, "128 kbit/s"], [192, "192 kbit/s"], [256, "256 kbit/s"], [320, "320 kbit/s"]]), show: (s) => s.audio.format === "mp3" && s.audio.mp3_mode === "cbr" },
      { key: "audio.m4a_bitrate", label: "AAC-Bitrate", type: "select", number: true, options: opt([[128, "128 kbit/s"], [192, "192 kbit/s"], [256, "256 kbit/s"], [320, "320 kbit/s"]]), show: (s) => s.audio.format === "m4a" },
      { key: "audio.opus_bitrate", label: "Opus-Bitrate", type: "select", number: true, options: opt([[96, "96 kbit/s"], [128, "128 kbit/s"], [160, "160 kbit/s"], [192, "192 kbit/s"], [256, "256 kbit/s"]]), show: (s) => s.audio.format === "opus" },
      { key: "audio.fade_in_ms", label: "Einblenden (ms)", desc: "Kurze Fades verhindern Knackgeräusche (5–50 ms)", type: "number", min: 0, max: 5000 },
      { key: "audio.fade_out_ms", label: "Ausblenden (ms)", type: "number", min: 0, max: 5000 },
      { key: "audio.trim_silence", label: "Stille am Anfang/Ende entfernen", type: "toggle" },
      { key: "audio.trim_threshold_db", label: "Schwelle für Trimmen (dB)", type: "range", min: -80, max: -20, step: 1, unit: "dB", show: (s) => s.audio.trim_silence },
      { key: "audio.replaygain", label: "ReplayGain berechnen", desc: "Lautheit über Tags angleichen – das Signal bleibt unverändert", type: "toggle" },
      { key: "audio.copy_when_possible", label: "Ohne Neukodierung schneiden, wenn möglich", desc: "Bei gleichem Format wie die Quelle (z. B. MP3 → MP3) verlustfrei kopieren – Fades entfallen dann", type: "toggle" },
    ],
  },
  {
    id: "detection", label: "Erkennung", icon: "wave",
    fields: [
      { key: "detection.silence_threshold_db", label: "Stille-Schwelle", desc: "Leiser als dieser Pegel gilt als Stille", type: "range", min: -70, max: -20, step: 1, unit: "dB" },
      { key: "detection.silence_min_duration", label: "Mindestdauer der Stille (s)", type: "number", min: 0.05, max: 10, step: 0.05 },
      { key: "detection.search_window", label: "Suchfenster um Zeitangaben (± s)", desc: "So weit wird ein Schnittpunkt aus der Trackliste höchstens verschoben", type: "number", min: 1, max: 60 },
      { key: "detection.confidence_threshold", label: "Konfidenzschwelle für Prüfung", desc: "Schnittpunkte darunter werden zur Prüfung markiert statt blind geschnitten", type: "range", min: 0, max: 100, step: 5, unit: "%" },
      { key: "detection.min_track_length", label: "Minimale Tracklänge (s)", desc: "Für die Erkennung ohne Trackliste", type: "number", min: 3, max: 600 },
      { key: "detection.use_comments", label: "Kommentare nach Titellisten durchsuchen", desc: "Wenn weder Kapitel noch Beschreibung eine Trackliste enthalten", type: "toggle" },
      { key: "detection.learn_from_corrections", label: "Aus Korrekturen lernen", desc: "Manuelle Verschiebungen speichern und eine systematische Abweichung künftig ausgleichen", type: "toggle" },
      { key: "detection.ai_enabled", label: "KI-Unterstützung", desc: "Globale Segmentierung (lokal) und – im Modus Cloud – Auswertung unstrukturierter Beschreibungen mit Claude", type: "toggle" },
      { key: "detection.ai_mode", label: "KI-Modus", desc: "Lokal: keine Daten verlassen den Rechner. Cloud: zusätzlich Textauswertung mit Claude – nur Text, nie Audio, nur nach Zustimmung", type: "aimode", show: (s) => s.detection.ai_enabled },
      { key: "detection.ai_segmentation", label: "Globale Segmentierung", desc: "Richtet Track-Längen (z. B. aus MusicBrainz) oder eine Titelliste ohne Zeiten gemeinsam auf die Aufnahme aus – auch bei Übergängen ohne Pause", type: "toggle", show: (s) => s.detection.ai_enabled },
      { key: "detection.ai_model", label: "Claude-Modell", desc: "Für die Textauswertung genügt meist ein günstigeres Modell", type: "aimodel", show: (s) => s.detection.ai_enabled && s.detection.ai_mode === "cloud" },
      { key: "detection.ai_send_comments", label: "Kommentare mitsenden", desc: "Bis zu 20 Kommentartexte (angepinnte zuerst) zusätzlich auswerten", type: "toggle", show: (s) => s.detection.ai_enabled && s.detection.ai_mode === "cloud" },
      { key: "ai.key", label: "API-Schlüssel (Claude)", desc: "Wird in der Windows-Anmeldeinformationsverwaltung gespeichert, nicht in der Einstellungsdatei", type: "aikey", show: (s) => s.detection.ai_enabled && s.detection.ai_mode === "cloud" },
    ],
  },
  {
    id: "tags", label: "Tags", icon: "tag",
    fields: [
      { key: "tags.id3_version", label: "ID3-Version (MP3)", desc: "ID3v2.3 hat die höchste Kompatibilität", type: "select", options: opt([["2.3", "ID3v2.3"], ["2.4", "ID3v2.4"]]) },
      { key: "tags.encoding", label: "Zeichensatz", desc: "UTF-8 nur mit ID3v2.4 – bei v2.3 wird automatisch UTF-16 verwendet", type: "select", options: opt([["utf16", "UTF-16"], ["utf8", "UTF-8"]]) },
      { key: "tags.fields", label: "Aktive Felder und Vorlagen", desc: "Feldinhalte aus Platzhaltern zusammensetzen, z. B. Kommentar = Quelle: {URL}", type: "tagfields" },
      { key: "tags.cleanup_rules", label: "Bereinigungsregeln", desc: "Eine Regel pro Zeile – Text wird entfernt (Groß/Klein egal). Mit „regex:“ beginnen für reguläre Ausdrücke.", type: "lines" },
      { key: "tags.case_mode", label: "Groß-/Kleinschreibung", type: "select", options: opt([["none", "Unverändert"], ["title", "Jedes Wort Groß"], ["sentence", "Satzanfang groß"], ["lower", "alles klein"], ["upper", "ALLES GROSS"]]) },
      { key: "tags.split_artist_title", label: "„Künstler – Titel“ aufteilen", desc: "Track-Titel mit Bindestrich in zwei Felder aufteilen", type: "toggle" },
      { key: "tags.cover_size", label: "Cover-Größe (px)", type: "number", min: 200, max: 3000, step: 50 },
      { key: "tags.cover_square", label: "Cover quadratisch zuschneiden", desc: "Thumbnails sind 16:9 – für Player ist ein quadratisches Cover üblich", type: "toggle" },
    ],
  },
  {
    id: "metadata", label: "Metadaten", icon: "disc",
    note: "MusicBrainz ist eine freie, öffentliche Musikdatenbank. Gesendet werden nur Album- und Künstlername; erlaubt ist höchstens eine Anfrage pro Sekunde.",
    fields: [
      { key: "metadata.musicbrainz", label: "Musikdatenbank-Abgleich (MusicBrainz)", desc: "Automatisch Jahr und Genre ergänzen; ohne Trackliste Titel und Längen übernehmen. Im Editor jederzeit manuell möglich.", type: "toggle" },
      { key: "metadata.musicbrainz_min_score", label: "Mindest-Trefferqualität", desc: "Automatisch übernommen wird nur, wenn Suchtreffer, Trackanzahl und Gesamtlänge passen", type: "range", min: 50, max: 100, step: 5, unit: "%", show: (s) => s.metadata.musicbrainz },
      { key: "metadata.musicbrainz_cover", label: "Cover aus dem Cover Art Archive", desc: "Bei einem Treffer das offizielle Cover statt des Video-Thumbnails verwenden", type: "toggle", show: (s) => s.metadata.musicbrainz },
      { key: "metadata.musicbrainz_contact", label: "Kontakt für MusicBrainz (optional)", desc: "MusicBrainz bittet Anwendungen um eine Kontaktangabe im User-Agent – leer lassen ist erlaubt", type: "text", placeholder: "leer = anonym", show: (s) => s.metadata.musicbrainz },
    ],
  },
  {
    id: "general", label: "Allgemein", icon: "settings",
    fields: [
      { key: "general.language", label: "Sprache", type: "select", options: opt([["de", "Deutsch"]]) },
      { key: "general.theme", label: "Design", type: "select", options: opt([["auto", "Automatisch (System)"], ["dark", "Dunkel"], ["light", "Hell"]]) },
      { key: "general.animations", label: "Animationen", desc: "Seitenübergänge und Hover-Animationen", type: "toggle" },
      { key: "general.default_mode", label: "Standardmodus", type: "select", options: opt([["auto", "Automatisch"], ["step", "Einzelschritt"]]) },
      { key: "general.always_review", label: "Vor dem Speichern immer prüfen", desc: "Auch bei sicheren Schnittpunkten den Editor öffnen", type: "toggle" },
      { key: "general.auto_update_ytdlp", label: "yt-dlp automatisch aktualisieren", desc: "Plattformen ändern ihre Schnittstellen häufig – einmal täglich beim Start prüfen", type: "toggle" },
      { key: "general.ffmpeg_path", label: "FFmpeg-Pfad", desc: "Leer = automatisch (PATH oder mitgeliefert)", type: "text", placeholder: "automatisch" },
    ],
    extra: "system",
  },
  { id: "profiles", label: "Profile", icon: "profile", extra: "profiles", fields: [] },
];

function getPath(obj, path) {
  return path.split(".").reduce((o, k) => (o ? o[k] : undefined), obj);
}
function partial(path, value) {
  const keys = path.split(".");
  const out = {};
  let o = out;
  keys.forEach((k, i) => { o[k] = i === keys.length - 1 ? value : {}; o = o[k]; });
  return out;
}

let aiStatus = null;

// Zustimmung zur Cloud-KI: zeigt genau, welche Daten gesendet werden
export function consentDialog() {
  const body = h("div.legal-text", {
    html: `<p>Im Modus <b>Cloud</b> werden für die Erkennung von Titellisten folgende Daten an <b>Anthropic (Claude API)</b> gesendet:</p>
    <ul>
      <li>Videotitel, Kanalname und Gesamtlänge</li>
      <li>der Beschreibungstext des Videos</li>
      <li>optional bis zu 20 Kommentartexte (abschaltbar)</li>
    </ul>
    <p><b>Es wird kein Audio gesendet.</b> Lokale Dateien ohne Beschreibung werden nicht übertragen.</p>
    <p>Die Anfragen laufen über deinen eigenen API-Schlüssel und werden darüber abgerechnet. Du kannst die Zustimmung jederzeit widerrufen, indem du den KI-Modus auf „Lokal“ stellst.</p>`,
  });
  return modal({
    title: "Zustimmung zur Cloud-KI",
    icon: "shield",
    body,
    actions: [
      { label: "Abbrechen", kind: "ghost", value: false },
      { label: "Zustimmen", kind: "primary", icon: "check", value: true },
    ],
  }).promise.then((v) => v === true);
}

export async function setConsent(accept) {
  try {
    const r = await api.post("/api/ai/consent", { accept });
    store.settings = r.settings;
    aiStatus = r.status;
    toast(accept ? "Cloud-KI aktiviert" : "Cloud-KI deaktiviert – keine Daten werden gesendet", accept ? "ok" : "info");
    return r.status;
  } catch (e) {
    toastError(e);
    return null;
  }
}

export function mount(root, ctx) {
  let active = sessionStorage.getItem("settings-tab") || "storage";
  const layout = h("div.settings-layout");
  const nav = h("nav.settings-nav");
  const content = h("div");
  layout.append(nav, content);
  root.appendChild(layout);
  const flash = h("span.saved-flash", {}, "✓ Gespeichert");
  ctx.actions(flash, btn("Zurücksetzen", {
    icon: "refresh", kind: "ghost", tip: "Alle Einstellungen auf Standard zurücksetzen (Zielordner bleibt)",
    onClick: async () => {
      if (!(await confirmDialog("Einstellungen zurücksetzen?", "Alle Einstellungen außer Zielordner und temporärem Ordner werden auf die Standardwerte gesetzt.", { danger: true, okLabel: "Zurücksetzen" }))) return;
      try { store.settings = await api.post("/api/settings/reset"); toast("Einstellungen zurückgesetzt", "ok"); render(); } catch (e) { toastError(e); }
    },
  }));

  let flashTimer;
  async function save(path, value) {
    try {
      await store.saveSettings(partial(path, value));
      flash.classList.add("show");
      clearTimeout(flashTimer);
      flashTimer = setTimeout(() => flash.classList.remove("show"), 1400);
      // Felder, von denen die Sichtbarkeit anderer Felder abhängt
      if (["audio.format", "audio.mp3_mode", "audio.trim_silence", "detection.ai_enabled", "metadata.musicbrainz"].includes(path)) renderSection(false);
    } catch (e) { toastError(e); }
  }

  for (const s of SECTIONS) {
    const b = h("button", { type: "button", "data-tip": s.label });
    b.innerHTML = `${icon(s.icon)}<span>${esc(s.label)}</span>`;
    b.addEventListener("click", () => { active = s.id; sessionStorage.setItem("settings-tab", active); render(); });
    nav.appendChild(b);
  }

  function render() {
    nav.querySelectorAll("button").forEach((b, i) => b.classList.toggle("active", SECTIONS[i].id === active));
    renderSection(true);
  }

  function renderSection(animate) {
    const sec = SECTIONS.find((s) => s.id === active) || SECTIONS[0];
    const scroll = root.scrollTop;
    content.innerHTML = "";
    const wrap = h(`div.settings-section${animate ? ".stagger" : ""}`);
    if (sec.note) wrap.appendChild(h("div.warn-item", { html: `${icon("info")}<span>${esc(sec.note)}</span>`, style: { background: "var(--accent-soft)", borderColor: "var(--accent-soft-2)" } }));
    for (const f of sec.fields) {
      if (f.show && !f.show(store.settings)) continue;
      wrap.appendChild(row(f));
    }
    if (sec.extra === "system") wrap.appendChild(systemBox());
    if (sec.extra === "profiles") wrap.appendChild(profilesBox());
    content.appendChild(wrap);
    if (!animate) root.scrollTop = scroll;
  }

  function row(f) {
    const value = getPath(store.settings, f.key);
    const stack = ["scheme", "tagfields", "lines"].includes(f.type);
    const r = h(`div.setting-row${stack ? ".stack" : ""}`);
    const labelBox = h("div", {}, h("div.s-label", {}, f.label), f.desc ? h("div.s-desc", {}, f.desc) : null);
    const ctl = h("div.s-control");
    r.append(labelBox, ctl);
    const saveDeb = debounce((v) => save(f.key, v), 450);

    switch (f.type) {
      case "toggle": {
        const t = toggle(!!value, (v) => save(f.key, v));
        if (f.disabled) { t.input.disabled = true; t.style.opacity = ".5"; t.setAttribute("data-tip", "Noch nicht verfügbar"); }
        ctl.appendChild(t);
        break;
      }
      case "select": {
        const s = h("select.select", { disabled: f.disabled });
        for (const o of f.options) {
          const op = h("option", { value: o.value }, o.label);
          if (String(o.value) === String(value)) op.selected = true;
          s.appendChild(op);
        }
        s.addEventListener("change", () => save(f.key, f.number ? Number(s.value) : s.value));
        ctl.appendChild(s);
        break;
      }
      case "number": {
        const inp = h("input.input", { type: "number", value, min: f.min, max: f.max, step: f.step || 1, style: { maxWidth: "160px" } });
        inp.addEventListener("input", () => {
          const v = Number(inp.value);
          const ok = inp.value !== "" && !isNaN(v) && (f.min === undefined || v >= f.min) && (f.max === undefined || v <= f.max);
          inp.classList.toggle("invalid", !ok);
          if (ok) saveDeb(v);
        });
        ctl.appendChild(inp);
        break;
      }
      case "range": {
        const out = h("span.chip.accent", { style: { minWidth: "64px", justifyContent: "center" } }, `${value} ${f.unit || ""}`);
        const inp = h("input", { type: "range", min: f.min, max: f.max, step: f.step, value, style: { maxWidth: "320px" } });
        inp.addEventListener("input", () => { out.textContent = `${inp.value} ${f.unit || ""}`; saveDeb(Number(inp.value)); });
        ctl.append(inp, out);
        break;
      }
      case "text": {
        const inp = h("input.input", { value: value || "", placeholder: f.placeholder || "" });
        inp.addEventListener("input", () => saveDeb(inp.value));
        ctl.appendChild(inp);
        break;
      }
      case "folder": {
        const inp = h("input.input.mono", { value: value || "", placeholder: f.placeholder || "" });
        inp.addEventListener("input", () => saveDeb(inp.value));
        const pick = btn("Wählen", { icon: "folder", tip: "Ordner auswählen", onClick: async () => { const p = await pickFolder(); if (p) { inp.value = p; save(f.key, p); } } });
        const open = btn("", { icon: "folderOpen", kind: "ghost", tip: "Im Explorer öffnen", onClick: async () => { try { await api.post("/api/system/open", { path: inp.value || store.info?.temp_dir }); } catch (e) { toastError(e); } } });
        ctl.append(inp, pick, open);
        break;
      }
      case "scheme": {
        const inp = h("input.input.mono", { value: value || "" });
        const example = h("div.example-path");
        const chips = h("div.placeholder-chips");
        for (const p of store.info?.placeholders || []) {
          const c = h("button.chip-btn", { type: "button", "data-tip": p.desc }, `{${p.name}}`);
          c.addEventListener("click", () => insertAt(inp, p.name === "Nr" ? "{Nr:02}" : `{${p.name}}`));
          chips.appendChild(c);
        }
        const validate = debounce(async () => {
          try {
            const r = await api.post("/api/settings/validate-template", { template: inp.value, path: true });
            inp.classList.toggle("invalid", r.unknown.length > 0);
            example.innerHTML = r.unknown.length
              ? `<span style="color:var(--err)">Unbekannte Platzhalter: ${r.unknown.map((u) => `{${esc(u)}}`).join(", ")}</span>`
              : `Beispiel: <b>${esc(r.example)}</b>`;
            if (!r.unknown.length) save(f.key, inp.value);
          } catch (e) { /* ignorieren */ }
        }, 300);
        inp.addEventListener("input", validate);
        ctl.append(h("div", { style: { width: "100%" } }, inp, example, chips));
        validate();
        break;
      }
      case "lines": {
        const ta = h("textarea.textarea", { rows: 8 });
        ta.value = (value || []).join("\n");
        ta.addEventListener("input", () => saveDeb(ta.value.split("\n").map((s) => s.trim()).filter(Boolean)));
        ctl.append(h("div", { style: { width: "100%" } }, ta));
        break;
      }
      case "aimode": {
        const s = h("select.select");
        for (const [v, l] of [["local", "Lokal – nur Segmentierung, keine Daten verlassen den Rechner"], ["cloud", "Cloud – zusätzlich Textauswertung mit Claude"]]) {
          const op = h("option", { value: v }, l);
          if (v === value) op.selected = true;
          s.appendChild(op);
        }
        const consent = store.settings.detection.ai_cloud_consent;
        const chip = h(`span.chip${consent ? ".ok" : ""}`, { html: consent ? `${icon("check")}Zugestimmt am ${esc((store.settings.detection.ai_consent_date || "").replace("T", " "))}` : `${icon("shield")}keine Cloud-Nutzung` });
        s.addEventListener("change", async () => {
          if (s.value === "cloud") {
            const ok = await consentDialog();
            if (!ok) { s.value = "local"; return; }
            await setConsent(true);
          } else {
            await setConsent(false);
          }
          renderSection(false);
        });
        ctl.append(s, chip);
        break;
      }
      case "aimodel": {
        const s = h("select.select");
        for (const m of aiStatus?.models || []) {
          const op = h("option", { value: m.id }, m.label);
          if (m.id === value) op.selected = true;
          s.appendChild(op);
        }
        s.addEventListener("change", () => save(f.key, s.value));
        ctl.appendChild(s);
        break;
      }
      case "aikey": {
        const st = aiStatus || {};
        const chip = h(`span.chip${st.has_key ? ".ok" : ".warn"}`, { html: st.has_key ? `${icon("check")}hinterlegt (${esc(st.key_source)})` : `${icon("alert")}kein Schlüssel` });
        const inp = h("input.input.mono", { type: "password", placeholder: st.has_key ? "neuen Schlüssel eingeben, um ihn zu ersetzen" : "sk-ant-…", autocomplete: "off", spellcheck: "false", style: { maxWidth: "340px" } });
        const saveKey = btn("Speichern", { icon: "save", kind: "primary", tip: "Schlüssel sicher in der Windows-Anmeldeinformationsverwaltung ablegen" });
        saveKey.addEventListener("click", async () => {
          setLoading(saveKey, true);
          try { aiStatus = await api.post("/api/ai/key", { key: inp.value }); inp.value = ""; toast("API-Schlüssel gespeichert", "ok"); renderSection(false); }
          catch (e) { toastError(e); } finally { setLoading(saveKey, false); }
        });
        inp.addEventListener("keydown", (e) => e.key === "Enter" && saveKey.click());
        const test = btn("Verbindung testen", { icon: "refresh", kind: "ghost", tip: "Prüft Schlüssel und Modell (kostenlos, ohne Textauswertung)" });
        test.addEventListener("click", async () => {
          setLoading(test, true);
          try { const r = await api.post("/api/ai/test"); toast("Verbindung in Ordnung", "ok", { detail: `Modell: ${r.name}` }); }
          catch (e) { toastError(e); } finally { setLoading(test, false); }
        });
        const del = btn("", { icon: "trash", kind: "ghost", tip: "Gespeicherten Schlüssel entfernen" });
        del.addEventListener("click", async () => {
          try { aiStatus = await api.del("/api/ai/key"); toast("Schlüssel entfernt", "ok"); renderSection(false); } catch (e) { toastError(e); }
        });
        ctl.append(chip, inp, saveKey, ...(st.has_key ? [test, del] : []));
        break;
      }
      case "tagfields": {
        const fields = store.settings.tags.fields;
        const templates = store.settings.tags.templates;
        const grid = h("div.field-grid", { style: { gridTemplateColumns: "auto 160px 1fr" } });
        for (const fdef of store.info?.tag_fields || []) {
          const k = fdef.key;
          const t = toggle(!!fields[k], (v) => save(`tags.fields.${k}`, v));
          const tplInp = k === "cover"
            ? h("span.faint", { style: { fontSize: "12px" } }, "aus Thumbnail, Datei oder eigenem Bild")
            : h("input.input.mono", { value: templates[k] ?? "", placeholder: "Vorlage, z. B. {Titel}" });
          if (k !== "cover") {
            const sv = debounce(() => save(`tags.templates.${k}`, tplInp.value), 450);
            tplInp.addEventListener("input", sv);
          }
          grid.append(t, h("span", { style: { fontWeight: 600 } }, fdef.label), tplInp);
        }
        ctl.append(h("div", { style: { width: "100%" } }, grid));
        break;
      }
    }
    return r;
  }

  function systemBox() {
    const info = store.info || {};
    const box = h("div.setting-row.stack");
    box.innerHTML = `<div><div class="s-label">System</div><div class="s-desc">Versionen und Speicherorte</div></div>`;
    const grid = h("div.field-grid", { style: { fontSize: "13px" } });
    grid.innerHTML = `
      <span class="muted">Programm</span><span>${esc(info.app || "")} ${esc(info.version || "")}</span>
      <span class="muted">yt-dlp</span><span class="ytv">${esc(info.ytdlp || "?")}</span>
      <span class="muted">FFmpeg</span><span class="ellipsis" data-tip="${esc(info.ffmpeg_path || "")}">${esc(info.ffmpeg || "?")}</span>
      <span class="muted">Python</span><span>${esc(info.python || "")}</span>
      <span class="muted">Daten</span><span class="mono" style="font-size:12px">${esc(info.data_dir || "")}</span>
      <span class="muted">Protokolle</span><span class="mono" style="font-size:12px">${esc(info.logs_dir || "")}</span>`;
    const upd = btn("yt-dlp jetzt aktualisieren", { icon: "refresh", tip: "Neueste Version installieren – danach Programm neu starten" });
    upd.addEventListener("click", async () => {
      setLoading(upd, true);
      try {
        await api.post("/api/system/update-ytdlp");
        for (let i = 0; i < 150; i++) {
          await new Promise((r) => setTimeout(r, 2000));
          const s = await api.get("/api/system/info");
          if (!s.update.running) {
            if (s.update.error) toast("Aktualisierung fehlgeschlagen", "err", { detail: s.update.error });
            else if (s.update.result) {
              const r = s.update.result;
              toast(r.before === r.after ? `yt-dlp ist aktuell (${r.after})` : `yt-dlp aktualisiert: ${r.before} → ${r.after}`, "ok", { detail: r.before !== r.after ? "Bitte das Programm neu starten." : "" });
            }
            break;
          }
        }
      } catch (e) { toastError(e); } finally { setLoading(upd, false); }
    });
    const actions = h("div.row.wrap", { style: { marginTop: "12px" } },
      upd,
      btn("Protokolle öffnen", { icon: "folderOpen", kind: "ghost", tip: "Ordner mit den Auftragsprotokollen öffnen", onClick: () => api.post("/api/system/open", { path: info.logs_dir }).catch(toastError) }),
      btn("Rechtlicher Hinweis", { icon: "shield", kind: "ghost", tip: "Hinweis zu Nutzungsbedingungen und Urheberrecht anzeigen", onClick: legalNotice }));
    box.append(grid, actions);
    return box;
  }

  function profilesBox() {
    const box = h("div.col");
    const head = h("div.setting-row.stack");
    head.innerHTML = `<div><div class="s-label">Profile</div><div class="s-desc">Ein Profil speichert alle Einstellungen außer Zielordner, temporärem Ordner und „Allgemein“ – z. B. für Album, DJ-Mix oder Hörbuch.</div></div>`;
    const list = h("div.profile-list");
    const saveBtn = btn("Aktuelle Einstellungen als Profil speichern", { icon: "save", kind: "primary" });
    saveBtn.addEventListener("click", async () => {
      const name = await promptDialog("Profil speichern", { label: "Name", placeholder: "z. B. Live-Konzert", okLabel: "Speichern" });
      if (!name) return;
      try { await api.post("/api/profiles", { name }); await store.reloadSettings(); toast(`Profil „${name}“ gespeichert`, "ok"); load(); } catch (e) { toastError(e); }
    });
    head.append(h("div", {}, saveBtn), list);
    box.appendChild(head);

    async function load() {
      list.innerHTML = "";
      try {
        const r = await api.get("/api/profiles");
        for (const p of r.profiles) {
          const card = h(`div.profile-card${p.name === r.active ? ".active" : ""}`);
          card.innerHTML = `<div class="row"><b class="grow ellipsis">${esc(p.name)}</b>${p.name === r.active ? `<span class="chip accent">aktiv</span>` : ""}${p.builtin ? `<span class="chip">Vorlage</span>` : ""}</div>`;
          const acts = h("div.row");
          acts.append(btn("Laden", { size: "sm", icon: "check", tip: `Profil „${p.name}“ anwenden`, onClick: async () => {
            try { store.settings = await api.post(`/api/profiles/${encodeURIComponent(p.name)}/load`); await store.reloadSettings(); toast(`Profil „${p.name}“ geladen`, "ok"); load(); } catch (e) { toastError(e); }
          } }));
          acts.append(btn("", { size: "sm", kind: "ghost", icon: "trash", tip: "Profil löschen", onClick: async () => {
            if (!(await confirmDialog("Profil löschen?", `„${esc(p.name)}“ wird gelöscht.`, { danger: true, okLabel: "Löschen" }))) return;
            try { await api.del(`/api/profiles/${encodeURIComponent(p.name)}`); load(); } catch (e) { toastError(e); }
          } }));
          card.appendChild(acts);
          list.appendChild(card);
        }
      } catch (e) { toastError(e); }
    }
    load();
    return box;
  }

  render();
  api.get("/api/ai/status").then((s) => { aiStatus = s; if (active === "detection") renderSection(false); }).catch(() => {});
}
