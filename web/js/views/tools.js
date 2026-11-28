// Einzelfunktionen: Nur herunterladen, Trackliste holen, Lokale Datei schneiden, Umbenennen/Verschieben.
import { api, pickFiles, pickFolder, writeClipboard } from "../api.js";
import { go, store } from "../app.js";
import { basename, btn, esc, fmtTime, h, icon, segmented, setLoading, tabs, toast, toastError, toggle } from "../ui.js";

export const title = "Werkzeuge";
export const subtitle = "Jeder Teilschritt einzeln – mit URL oder lokaler Datei";

const TABS = [
  { id: "download", label: "Nur herunterladen", icon: "download", tip: "Gesamte Audiodatei laden, umwandeln und taggen" },
  { id: "tracklist", label: "Trackliste holen", icon: "text", tip: "Titelliste aus URL oder Text ermitteln" },
  { id: "split", label: "Lokale Datei schneiden", icon: "scissors", tip: "Eigene Datei (optional mit Trackliste/Cue) in Tracks zerlegen" },
  { id: "rename", label: "Umbenennen / Verschieben", icon: "rename", tip: "Getaggte Dateien nach Benennungsschema ablegen" },
];

export function mount(root, ctx) {
  let initial = ctx.param || "download";
  let preset = null;
  if (initial.startsWith("tracklist:")) {
    preset = initial.slice("tracklist:".length);
    initial = "tracklist";
  }
  if (!TABS.some((t) => t.id === initial)) initial = "download";
  const panel = h("div");
  const bar = tabs(TABS, initial, (id) => show(id));
  root.append(bar, panel);

  function show(id) {
    panel.innerHTML = "";
    const el = h("div.tab-panel");
    panel.appendChild(el);
    ({ download, tracklist, split, rename })[id](el);
    history.replaceState(null, "", `#/tools/${id}`);
  }

  // ------------------------------------------------------------ Nur herunterladen
  function download(el) {
    const card = h("div.card");
    card.innerHTML = `<div class="card-title">${icon("download")}<h3>Nur herunterladen</h3></div>
      <p class="muted" style="margin-bottom:12px;font-size:13px">Lädt die beste Audiospur, wandelt sie in das eingestellte Format (${esc((store.settings?.audio?.format || "mp3").toUpperCase())}) um, setzt Tags und Cover und speichert nach dem Schema „${esc(store.settings?.storage?.download_scheme || "")}“. Mehrere URLs: eine pro Zeile.</p>`;
    const ta = h("textarea.textarea", { rows: 6, placeholder: "https://www.youtube.com/watch?v=…\nhttps://…" });
    const go1 = btn("Herunterladen", { icon: "download", kind: "primary", tip: "Aufträge in die Warteschlange stellen" });
    go1.addEventListener("click", async () => {
      const urls = ta.value.split(/\s+/).map((s) => s.trim()).filter(Boolean);
      if (!urls.length) return toast("Bitte mindestens eine URL eingeben", "warn");
      setLoading(go1, true);
      try {
        const r = await api.post("/api/jobs", { kind: "download", urls });
        toast(`${r.ids.length} Download(s) gestartet`, "ok");
        go(r.ids.length === 1 ? "job" : "queue", r.ids.length === 1 ? r.ids[0] : undefined);
      } catch (e) { toastError(e); } finally { setLoading(go1, false); }
    });
    card.append(ta, h("div.row", { style: { marginTop: "12px", justifyContent: "flex-end" } }, go1));
    el.appendChild(card);
  }

  // ------------------------------------------------------------ Trackliste holen
  function tracklist(el) {
    let source = preset ? "url" : "url";
    const card = h("div.card");
    card.innerHTML = `<div class="card-title">${icon("text")}<h3>Trackliste holen</h3></div>`;
    const seg = segmented(
      [
        { value: "url", label: "Aus URL", icon: "link", tip: "Kapitel, Beschreibung und Kommentare auswerten (ohne Download)" },
        { value: "text", label: "Aus Text", icon: "text", tip: "Eingefügten Text auswerten (Zeitangaben oder Dauern, Cue-Sheet)" },
      ],
      source,
      (v) => { source = v; urlRow.classList.toggle("hidden", v !== "url"); textArea.classList.toggle("hidden", v !== "text"); }
    );
    const urlInp = h("input.input", { placeholder: "https://…", value: preset || "" });
    const urlRow = h("div.input-group", { html: icon("link"), style: { marginTop: "12px" } }, urlInp);
    const textArea = h("textarea.textarea.hidden", { rows: 10, placeholder: "00:00 Intro\n03:12 Künstler – Titel\n…", style: { marginTop: "12px" } });
    const run = btn("Ermitteln", { icon: "search", kind: "primary", tip: "Trackliste ermitteln" });
    const result = h("div", { style: { marginTop: "16px" } });
    let useAi = false;
    const aiToggle = toggle(false, (v) => (useAi = v), "KI verwenden, falls die Regeln keine Liste finden");
    aiToggle.setAttribute("data-tip", "Wertet Beschreibung/Kommentare bzw. den Text mit Claude aus (nur Text, nie Audio)");
    aiToggle.classList.add("hidden");
    api.get("/api/ai/status").then((s) => { if (s.cloud_ready) { aiToggle.classList.remove("hidden"); useAi = true; aiToggle.input.checked = true; } }).catch(() => {});
    card.append(seg, urlRow, textArea, h("div.row", { style: { marginTop: "12px", justifyContent: "flex-end" } }, aiToggle, h("span.grow"), run), result);
    el.appendChild(card);

    run.addEventListener("click", async () => {
      setLoading(run, true);
      result.innerHTML = "";
      try {
        const r = source === "url"
          ? await api.post("/api/tracklist/from-url", { url: urlInp.value.trim(), ai: useAi })
          : await api.post("/api/tracklist/parse", { text: textArea.value, ai: useAi });
        showResult(r);
      } catch (e) { toastError(e); } finally { setLoading(run, false); }
    });
    urlInp.addEventListener("keydown", (e) => e.key === "Enter" && run.click());

    function showResult(r) {
      result.innerHTML = "";
      if (!r.tracks.length) {
        result.appendChild(h("div.warn-item", { html: `${icon("alert")}<span>Keine Trackliste gefunden. Beim Schneiden werden die Schnittpunkte dann nur aus der Audioanalyse bestimmt.</span>` }));
        return;
      }
      const chips = h("div.row.wrap", { style: { marginBottom: "10px" } });
      chips.innerHTML = `<span class="chip ok">${icon("check")}${r.tracks.length} Tracks</span><span class="chip">${icon("info")}Quelle: ${esc(r.source_label)}</span><span class="chip">${r.kind === "durations" ? "aus Dauern berechnet" : "Startzeiten"}</span>`;
      result.appendChild(chips);
      for (const w of r.warnings || []) result.appendChild(h("div.warn-item", { style: { marginBottom: "8px" }, html: `${icon("alert")}<span>${esc(w)}</span>` }));
      const wrap = h("div.table-wrap", { style: { maxHeight: "380px" } });
      const t = h("table.table");
      t.innerHTML = `<thead><tr><th>#</th><th>Start</th><th>Künstler</th><th>Titel</th></tr></thead><tbody>${r.tracks
        .map((tr, i) => `<tr class="row-new" style="animation-delay:${Math.min(i, 20) * 20}ms"><td class="num">${i + 1}</td><td class="mono">${fmtTime(tr.start)}</td><td>${esc(tr.artist || "")}</td><td>${esc(tr.title)}</td></tr>`)
        .join("")}</tbody>`;
      wrap.appendChild(t);
      result.appendChild(wrap);
      const copyText = btn("Als Text kopieren", { icon: "copy", tip: "Trackliste als „mm:ss Titel“ in die Zwischenablage" });
      copyText.addEventListener("click", async () => {
        const res = await api.post("/api/tracklist/to-text", { tracks: r.tracks });
        (await writeClipboard(res.text)) ? toast("Trackliste kopiert", "ok") : toast("Kopieren nicht möglich", "err");
      });
      const copyCue = btn("Als Cue-Sheet kopieren", { icon: "file", tip: "Trackliste als Cue-Sheet in die Zwischenablage" });
      copyCue.addEventListener("click", async () => {
        const res = await api.post("/api/tracklist/to-text", { tracks: r.tracks, format: "cue", album: { album: r.title || "" } });
        (await writeClipboard(res.text)) ? toast("Cue-Sheet kopiert", "ok") : toast("Kopieren nicht möglich", "err");
      });
      const actions = h("div.row.wrap", { style: { marginTop: "12px" } }, copyText, copyCue);
      if (source === "url") {
        actions.appendChild(btn("Mit dieser Trackliste starten", {
          icon: "bolt", kind: "primary", tip: "Herunterladen und mit dieser Trackliste schneiden",
          onClick: async () => {
            try {
              const r2 = await api.post("/api/jobs", { kind: "auto", url: urlInp.value.trim(), mode: "step" });
              go("job", r2.ids[0]);
            } catch (e) { toastError(e); }
          },
        }));
      }
      result.appendChild(actions);
    }
    if (preset) run.click();
    preset = null;
  }

  // ------------------------------------------------------------ Lokale Datei schneiden
  function split(el) {
    let files = [];
    let mode = "step";
    const card = h("div.card");
    card.innerHTML = `<div class="card-title">${icon("scissors")}<h3>Lokale Datei schneiden</h3></div>
      <p class="muted" style="font-size:13px;margin-bottom:12px">Wähle eine Audiodatei. Optional: Trackliste einfügen oder Cue-Sheet laden – sonst werden Pausen automatisch erkannt.</p>`;
    const fileList = h("div.file-list");
    const pick = btn("Audiodatei wählen", { icon: "file", kind: "primary", tip: "MP3, M4A, Opus, FLAC, WAV, WebM …" });
    pick.addEventListener("click", async () => {
      const f = await pickFiles("audio", true);
      if (!f.length) return;
      files = f;
      renderFiles();
    });
    const pathInp = h("input.input.mono", { placeholder: "…oder Pfad einfügen, z. B. D:\\Musik\\Mix.mp3" });
    pathInp.addEventListener("change", () => { if (pathInp.value.trim()) { files = [pathInp.value.trim().replace(/^"|"$/g, "")]; renderFiles(); } });
    function renderFiles() {
      fileList.innerHTML = "";
      for (const f of files) fileList.appendChild(h("div.file-item", { html: `<div class="fi-icon">${icon("music")}</div><div class="grow"><b>${esc(basename(f))}</b><div class="faint mono" style="font-size:11.5px">${esc(f)}</div></div>` }));
    }
    const ta = h("textarea.textarea", { rows: 8, placeholder: "Optional – z. B.\n00:00 Titel 1\n04:12 Titel 2\n…\noder ein Cue-Sheet" });
    const loadCue = btn("Cue/Text laden", { icon: "upload", size: "sm", kind: "ghost", tip: "Trackliste aus .cue- oder .txt-Datei laden" });
    loadCue.addEventListener("click", async () => {
      const f = await pickFiles("text", false);
      if (!f.length) return;
      try { ta.value = (await api.post("/api/files/read-text", { path: f[0] })).text; } catch (e) { toastError(e); }
    });
    const expected = h("input.input", { type: "number", min: 1, max: 500, placeholder: "z. B. 12", style: { width: "120px" } });
    const seg = segmented(
      [
        { value: "step", label: "Vor dem Speichern prüfen", icon: "eye", tip: "Editor öffnet sich nach der Analyse" },
        { value: "auto", label: "Automatisch", icon: "bolt", tip: "Nur bei unsicheren Schnittpunkten anhalten" },
      ],
      mode,
      (v) => (mode = v)
    );
    const start = btn("Analysieren & schneiden", { icon: "scissors", kind: "primary", tip: "Auftrag starten" });
    start.addEventListener("click", async () => {
      if (!files.length) return toast("Bitte zuerst eine Datei auswählen", "warn");
      setLoading(start, true);
      try {
        const r = await api.post("/api/jobs", { kind: "split", paths: files, mode, tracklist_text: ta.value, expected_tracks: expected.value || null });
        go(r.ids.length === 1 ? "job" : "queue", r.ids.length === 1 ? r.ids[0] : undefined);
      } catch (e) { toastError(e); } finally { setLoading(start, false); }
    });
    card.append(
      h("div.row.wrap", {}, pick, h("div.grow", {}, pathInp)),
      fileList,
      h("div.field", { style: { marginTop: "14px" } }, h("div.row.between", {}, h("label", {}, "Trackliste / Cue-Sheet (optional)"), loadCue), ta),
      h("div.row.wrap", { style: { marginTop: "14px", justifyContent: "space-between" } },
        h("div.row", {}, h("span.label", { "data-tip": "Hilft bei Aufnahmen ohne Pausen" }, "Erwartete Anzahl Tracks"), expected),
        h("div.row.wrap", {}, seg, start))
    );
    el.appendChild(card);
  }

  // ------------------------------------------------------------ Umbenennen
  function rename(el) {
    let files = [];
    let targetDir = "";
    const card = h("div.card");
    card.innerHTML = `<div class="card-title">${icon("rename")}<h3>Umbenennen / Verschieben</h3></div>
      <p class="muted" style="font-size:13px;margin-bottom:12px">Benennt getaggte Dateien nach einem Schema um. Ohne Zielordner bleiben sie im jeweiligen Ordner.</p>`;
    const scheme = h("input.input.mono", { value: store.settings?.storage?.naming_scheme || "{Nr:02} - {Titel}" });
    const chips = h("div.placeholder-chips");
    for (const p of store.info?.placeholders || []) {
      const c = h("button.chip-btn", { type: "button", "data-tip": p.desc }, `{${p.name}}`);
      c.addEventListener("click", () => { insertAt(scheme, `{${p.name}}`); preview(); });
      chips.appendChild(c);
    }
    const tdLabel = h("span.mono.faint", {}, "gleicher Ordner wie die Datei");
    const pickTarget = btn("Zielordner", { size: "sm", icon: "folder", tip: "Optional: Dateien in diesen Ordner verschieben", onClick: async () => { const f = await pickFolder(); if (f) { targetDir = f; tdLabel.textContent = f; preview(); } } });
    const useDefault = btn("Standard-Zielordner", { size: "sm", kind: "ghost", tip: "Zielordner aus den Einstellungen verwenden", onClick: () => { targetDir = store.settings.storage.target_dir; tdLabel.textContent = targetDir; preview(); } });
    const addF = btn("Dateien", { icon: "plus", tip: "Dateien hinzufügen", onClick: async () => { const f = await pickFiles("tag", true); if (f.length) { files = [...new Set([...files, ...f])]; preview(); } } });
    const addD = btn("Ordner", { icon: "folder", tip: "Alle Audiodateien eines Ordners", onClick: async () => { const d = await pickFolder(); if (!d) return; try { const r = await api.post("/api/files/scan", { folder: d }); files = [...new Set([...files, ...r.paths])]; preview(); } catch (e) { toastError(e); } } });
    const apply = btn("Umbenennen", { icon: "check", kind: "primary", tip: "Dateien jetzt umbenennen/verschieben" });
    const undo = btn("Rückgängig", { icon: "undo", kind: "ghost", tip: "Letzte Umbenennung zurücknehmen" });
    const table = h("div", { style: { marginTop: "14px" } });
    card.append(
      h("div.field", {}, h("label", {}, "Schema"), scheme, chips),
      h("div.row.wrap", { style: { marginTop: "12px" } }, pickTarget, useDefault, tdLabel),
      h("div.row.wrap", { style: { marginTop: "12px" } }, addF, addD, h("span.grow"), undo, apply),
      table
    );
    el.appendChild(card);
    scheme.addEventListener("input", debounced(preview, 350));

    async function preview() {
      table.innerHTML = "";
      if (!files.length) { table.appendChild(h("p.faint", {}, "Noch keine Dateien ausgewählt.")); return; }
      try {
        const r = await api.post("/api/rename/preview", { paths: files, scheme: scheme.value, target_dir: targetDir || null });
        const wrap = h("div.table-wrap", { style: { maxHeight: "420px" } });
        const t = h("table.table");
        t.innerHTML = `<thead><tr><th>Vorher</th><th></th><th>Nachher</th></tr></thead><tbody>${r.plan.map((p) => `<tr>
          <td class="mono" style="font-size:12px">${esc(basename(p.src))}</td><td>${icon("arrowRight")}</td>
          <td class="mono" style="font-size:12px;white-space:normal;word-break:break-all">${p.error ? `<span class="chip err">${esc(p.error)}</span>` : p.skipped ? `<span class="chip warn">wird übersprungen</span>` : p.unchanged ? `<span class="faint">unverändert</span>` : esc(p.dst)}${p.conflict ? ` <span class="chip warn">existiert</span>` : ""}</td></tr>`).join("")}</tbody>`;
        t.querySelectorAll("svg").forEach((s) => (s.style.width = "14px"));
        wrap.appendChild(t);
        table.appendChild(wrap);
      } catch (e) { toastError(e); }
    }
    apply.addEventListener("click", async () => {
      if (!files.length) return toast("Keine Dateien ausgewählt", "warn");
      setLoading(apply, true);
      try {
        const r = await api.post("/api/rename/apply", { paths: files, scheme: scheme.value, target_dir: targetDir || null });
        toast(`${r.moved} Datei(en) umbenannt`, "ok", { detail: r.errors.length ? `${r.errors.length} Fehler` : "" });
        files = r.plan.map((p) => (p.dst && !p.skipped && !p.error ? p.dst : p.src));
        preview();
      } catch (e) { toastError(e); } finally { setLoading(apply, false); }
    });
    undo.addEventListener("click", async () => {
      try { const r = await api.post("/api/rename/undo"); toast(`${r.restored} Datei(en) zurückbenannt`, "ok"); files = []; preview(); } catch (e) { toastError(e); }
    });
    preview();
  }

  show(initial);
}

function insertAt(input, text) {
  const s = input.selectionStart ?? input.value.length;
  const e = input.selectionEnd ?? input.value.length;
  input.value = input.value.slice(0, s) + text + input.value.slice(e);
  input.focus();
  input.setSelectionRange(s + text.length, s + text.length);
  input.dispatchEvent(new Event("input"));
}

function debounced(fn, ms) {
  let t;
  return () => { clearTimeout(t); t = setTimeout(fn, ms); };
}

export { insertAt };
