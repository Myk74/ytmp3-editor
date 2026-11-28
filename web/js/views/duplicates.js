// Duplikat-Finder: doppelte und ähnliche MP3-Dateien in einem Ordner finden und gezielt entfernen.
import { api, pickFolder, readClipboard } from "../api.js";
import { btn, confirmDialog, emptyState, esc, fmtDate, fmtTime, h, icon, setLoading, toast, toastError, toggle } from "../ui.js";

export const title = "Duplikate";
export const subtitle = "Doppelte und ähnliche MP3-Dateien finden – nach Inhalt, Klang, Tags und Dateiname";

const STORE_KEY = "ytmp3.dupes.options";
const DEFAULTS = { folder: "", recursive: true, mp3_only: true, content: true, sound: true, tags: true, names: true, sound_threshold: 60, name_threshold: 85 };
const KIND_CHIP = { content: "err", audio: "err", sound: "warn", tags: "accent", name: "info" };
const PAGE = 60;

function loadOpts() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(STORE_KEY) || "{}") }; } catch (e) { return { ...DEFAULTS }; }
}
function saveOpts(o) {
  try { localStorage.setItem(STORE_KEY, JSON.stringify(o)); } catch (e) { /* nur Komfort */ }
}

export function fmtSize(bytes) {
  if (bytes == null) return "–";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let v = bytes;
  let i = 0;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return (i === 0 ? v : v.toFixed(v < 10 ? 1 : 0)).toString().replace(".", ",") + " " + u[i];
}

export function mount(root, ctx) {
  const opts = loadOpts();
  let status = null;
  let selected = new Set();
  let filter = "all";
  let shown = PAGE;
  let pollTimer = null;
  let alive = true;
  const audio = new Audio();
  let playing = null;

  // ------------------------------------------------------------ Suche einrichten
  const setup = h("div.card");
  setup.innerHTML = `<div class="card-title">${icon("search")}<h3>Ordner prüfen</h3></div>
    <p class="muted" style="font-size:13px;margin-bottom:12px">Wähle den Ordner mit deinen MP3-Dateien. Gefundene Duplikate werden in Gruppen angezeigt – du entscheidest, welche Dateien entfernt werden. Ohne deine Auswahl wird nichts gelöscht.</p>`;
  const folderInp = h("input.input.mono", { placeholder: "z. B. F:\\Musik – oder „Ordner wählen“", value: opts.folder });
  const pick = btn("Ordner wählen", { icon: "folder", tip: "Ordner mit MP3-Dateien auswählen" });
  pick.addEventListener("click", async () => {
    try {
      const f = await pickFolder(folderInp.value.trim() || undefined);
      if (f) { folderInp.value = f; opts.folder = f; saveOpts(opts); }
    } catch (e) { toastError(e); }
  });
  const pasteBtn = btn("", { icon: "clipboard", tip: "Pfad aus der Zwischenablage einfügen – im Explorer: Rechtsklick auf den Ordner → „Als Pfad kopieren“" });
  pasteBtn.addEventListener("click", async () => {
    let t = "";
    try { t = (await readClipboard()).trim().replace(/^"|"$/g, ""); } catch (e) { /* nicht erlaubt */ }
    if (!t) return toast("Die Zwischenablage enthält keinen Pfad", "warn", { detail: "Im Explorer: Rechtsklick auf den Ordner → „Als Pfad kopieren“." });
    folderInp.value = t;
    opts.folder = t;
    saveOpts(opts);
  });
  const runBtn = btn("Duplikate suchen", { icon: "search", kind: "primary", tip: "Ordner durchsuchen und vergleichen" });
  runBtn.addEventListener("click", start);
  folderInp.addEventListener("keydown", (e) => e.key === "Enter" && start());

  const crit = [
    ["content", "Gleicher Inhalt", "Byte-gleiche Dateien und gleiche Audiodaten mit anderen Tags (Prüfsumme)"],
    ["sound", "Ähnlicher Klang", "Akustischer Fingerabdruck – findet dieselbe Aufnahme auch in anderer Bitrate oder anderem Format"],
    ["tags", "Gleiche Tags", "Gleicher Künstler und Titel bei ähnlicher Länge"],
    ["names", "Ähnlicher Dateiname", "z. B. „Titel (1).mp3“, „Titel - Kopie.mp3“, „01 - Titel.mp3“"],
  ];
  const critRow = h("div.dup-criteria");
  for (const [key, label, tip] of crit) {
    const t = toggle(!!opts[key], (v) => { opts[key] = v; saveOpts(opts); }, label);
    t.setAttribute("data-tip", tip);
    critRow.appendChild(t);
  }
  const scopeRow = h("div.row.wrap", { style: { gap: "18px" } });
  const tRec = toggle(!!opts.recursive, (v) => { opts.recursive = v; saveOpts(opts); }, "Unterordner einbeziehen");
  const tMp3 = toggle(!!opts.mp3_only, (v) => { opts.mp3_only = v; saveOpts(opts); }, "Nur MP3-Dateien");
  tMp3.setAttribute("data-tip", "Aus: auch M4A, Opus, FLAC, OGG, WAV … vergleichen");
  scopeRow.append(tRec, tMp3);

  function slider(key, label, min, max, tip) {
    const val = h("b.mono", {}, `${opts[key]} %`);
    const r = h("input", { type: "range", min, max, step: 1, value: opts[key] });
    r.addEventListener("input", () => { opts[key] = Number(r.value); val.textContent = `${r.value} %`; saveOpts(opts); });
    return h("div.field", { "data-tip": tip }, h("div.row.between", {}, h("label", {}, label), val), r);
  }
  const adv = h("details.dup-advanced");
  adv.append(
    h("summary", {}, "Feineinstellungen"),
    h("div.field-grid", {},
      slider("sound_threshold", "Mindest-Klangähnlichkeit", 40, 95, "Niedriger = mehr Treffer, aber auch mehr Fehlalarme. Gleiche Aufnahmen liegen meist über 70 %."),
      slider("name_threshold", "Mindest-Namensähnlichkeit", 70, 100, "100 % = nur bis auf „(1)“, „Kopie“, Tracknummer u. Ä. gleiche Namen"))
  );
  setup.append(
    h("div.row.wrap", {}, h("div.grow", {}, folderInp), pasteBtn, pick),
    h("div.faint", { style: { fontSize: "12px", marginTop: "6px" } }, "„Ordner wählen“ zum Durchklicken oder Suchen nach dem Ordnernamen – oder im Windows-Explorer Rechtsklick auf den Ordner → „Als Pfad kopieren“ und hier einfügen."),
    h("div.dup-section-label", {}, "Vergleichen nach"),
    critRow,
    h("div.row.wrap.between", { style: { marginTop: "14px", gap: "12px" } }, scopeRow, runBtn),
    adv
  );

  const progressCard = h("div.card.hidden");
  const results = h("div.dup-results");
  root.append(setup, progressCard, results);

  // ------------------------------------------------------------ Ablauf
  async function start() {
    const folder = folderInp.value.trim().replace(/^"|"$/g, "");
    if (!folder) return toast("Bitte zuerst einen Ordner wählen", "warn");
    opts.folder = folder;
    saveOpts(opts);
    setLoading(runBtn, true);
    try {
      status = await api.post("/api/duplicates/scan", { ...opts, folder });
      selected = new Set();
      filter = "all";
      shown = PAGE;
      render();
      poll();
    } catch (e) { toastError(e); } finally { setLoading(runBtn, false); }
  }

  async function poll() {
    clearTimeout(pollTimer);
    if (!alive) return;
    try {
      status = await api.get("/api/duplicates/status");
    } catch (e) { /* kurz nicht erreichbar */ }
    render();
    if (status?.running) pollTimer = setTimeout(poll, 400);
    else if (status?.error) toast("Suche fehlgeschlagen", "err", { detail: status.error });
  }

  function renderProgress() {
    const running = status?.running;
    progressCard.classList.toggle("hidden", !running);
    runBtn.disabled = !!running;
    if (!running) return;
    const pct = status.total ? Math.round((status.done / status.total) * 100) : 0;
    progressCard.innerHTML = "";
    const cancel = btn("Abbrechen", { icon: "x", kind: "ghost", tip: "Suche abbrechen", onClick: async () => { await api.post("/api/duplicates/cancel"); } });
    progressCard.append(
      h("div.row.between", {},
        h("div", {}, h("b", {}, status.phase_label || "Suche läuft …"),
          h("div.faint", { style: { fontSize: "12.5px" } }, status.total ? `${status.done} von ${status.total}` : "bitte warten …")),
        cancel),
      h(`div.progress.lg${status.total ? ".running" : ".indeterminate"}`, { style: { marginTop: "12px" } }, h("i", { style: { width: pct + "%" } }))
    );
  }

  // ------------------------------------------------------------ Ergebnis
  function render() {
    renderProgress();
    results.innerHTML = "";
    const res = status?.result;
    if (status?.running) return;
    if (!res) {
      results.appendChild(emptyState("layers", "Noch keine Suche", "Ordner wählen und „Duplikate suchen“ klicken. Je nach Anzahl der Dateien dauert die Klanganalyse einige Sekunden bis Minuten."));
      return;
    }
    if (!res.groups.length) {
      results.appendChild(emptyState("check", "Keine Duplikate gefunden", `${res.scanned} Datei(en) in „${res.folder_display || res.folder}“ geprüft – alles einzigartig.`));
      if (status.undo_available) results.appendChild(h("div.row", { style: { justifyContent: "center", marginTop: "-10px" } }, undoBtn()));
      return;
    }
    const sum = h("div.row.wrap", { style: { marginBottom: "12px" } });
    sum.innerHTML = `<span class="chip">${icon("music")}${res.scanned} Dateien geprüft</span>
      <span class="chip warn">${icon("layers")}${res.group_count} Gruppe(n) · ${res.file_count} Dateien</span>
      <span class="chip ok" data-tip="Speicherplatz, wenn jeweils nur die empfohlene Datei behalten wird">${icon("disc")}bis zu ${fmtSize(res.reclaimable)} frei</span>
      <span class="faint mono" style="font-size:12px">${esc(res.folder_display || res.folder)}</span>`;
    results.appendChild(sum);

    // Werkzeugleiste
    const kinds = new Map();
    for (const g of res.groups) for (const r of g.reasons) kinds.set(r.kind, r.label);
    const filterSel = h("select.select", { "data-tip": "Nur Gruppen mit dieser Übereinstimmung anzeigen", style: { width: "auto" } });
    filterSel.innerHTML = `<option value="all">Alle Gruppen</option>` + [...kinds].map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("");
    filterSel.value = kinds.has(filter) ? filter : "all";
    filterSel.addEventListener("change", () => { filter = filterSel.value; shown = PAGE; render(); });
    const markSuggest = btn("Vorschlag markieren", { icon: "wand", tip: "Sicher gleiche Dateien (gleicher Inhalt oder Klang) markieren – die empfohlene Datei mit der besten Qualität bleibt. Treffer nur nach Name oder Tags bitte selbst prüfen.", onClick: () => {
      let n = 0;
      for (const g of visibleGroups()) g.files.forEach((f, i) => { if (i !== g.keep && f.strong && !selected.has(f.path)) { selected.add(f.path); n++; } });
      render();
      toast(n ? `${n} Datei(en) markiert` : "Keine sicher gleichen Dateien zum Markieren", n ? "ok" : "info", { detail: "Gruppen, die nur nach Name oder Tags übereinstimmen, bitte anhören und selbst entscheiden." });
    } });
    const clearSel = btn("Markierung aufheben", { icon: "x", kind: "ghost", tip: "Keine Datei markieren", onClick: () => { selected.clear(); render(); } });
    const modeSel = h("select.select", { "data-tip": "Was mit den markierten Dateien passiert", style: { width: "auto" } });
    modeSel.innerHTML = status.delete_modes.map((m) => `<option value="${m.id}">${esc(m.label)}</option>`).join("");
    modeSel.value = loadMode(status.delete_modes);
    modeSel.addEventListener("change", () => { try { localStorage.setItem("ytmp3.dupes.mode", modeSel.value); } catch (e) { /* egal */ } });
    const del = btn(`Markierte entfernen (${selected.size})`, { icon: "trash", kind: "danger", tip: "Markierte Dateien entfernen", disabled: !selected.size });
    del.addEventListener("click", () => remove(modeSel.value, del));
    const bar = h("div.dup-toolbar", {}, filterSel, markSuggest, clearSel, h("span.grow"), modeSel, del);
    if (status.undo_available) bar.appendChild(undoBtn());
    results.appendChild(bar);

    const groups = visibleGroups();
    const list = h("div.dup-groups");
    for (const g of groups.slice(0, shown)) list.appendChild(groupCard(g));
    results.appendChild(list);
    if (groups.length > shown) {
      results.appendChild(h("div.row", { style: { justifyContent: "center", marginTop: "12px" } },
        btn(`Weitere ${Math.min(PAGE, groups.length - shown)} von ${groups.length - shown} Gruppen anzeigen`, { icon: "plus", onClick: () => { shown += PAGE; render(); } })));
    }
  }

  function visibleGroups() {
    const res = status?.result;
    if (!res) return [];
    return filter === "all" ? res.groups : res.groups.filter((g) => g.reasons.some((r) => r.kind === filter));
  }

  function loadMode(modes) {
    let m = "";
    try { m = localStorage.getItem("ytmp3.dupes.mode") || ""; } catch (e) { /* egal */ }
    return modes.some((x) => x.id === m) ? m : modes[0].id;
  }

  function groupCard(g) {
    const card = h("div.card.dup-group");
    const head = h("div.dup-group-head");
    const unsure = g.files.some((f, i) => i !== g.keep && !f.strong);
    head.innerHTML = `<b>Gruppe ${g.id}</b>` + g.reasons.map((r) => `<span class="chip ${KIND_CHIP[r.kind] || ""}" data-tip="${esc(r.tip)}">${esc(r.label)}${r.score < 100 ? ` · ${r.score} %` : ""}</span>`).join("")
      + (unsure ? `<span class="chip dup-unsure" data-tip="Mindestens eine Datei stimmt nur im Namen oder in den Tags überein – evtl. eine andere Aufnahme (Live, Remix …). Bitte anhören.">${icon("headphones")}bitte anhören</span>` : "");
    const allBut = btn("Alle außer Empfehlung", { size: "sm", kind: "ghost", icon: "check", tip: "Nur in dieser Gruppe: alles außer der empfohlenen Datei markieren", onClick: () => { g.files.forEach((f, i) => { if (i !== g.keep) selected.add(f.path); else selected.delete(f.path); }); render(); } });
    head.append(h("span.grow"), allBut);
    const wrap = h("div.table-wrap");
    const t = h("table.table.dup-table");
    t.innerHTML = `<thead><tr><th style="width:34px"></th><th style="width:40px"></th><th>Datei</th><th>Künstler – Titel</th><th class="num">Länge</th><th class="num">Bitrate</th><th class="num">Größe</th><th>Geändert</th></tr></thead>`;
    const tb = h("tbody");
    g.files.forEach((f, i) => {
      const tr = h("tr");
      tr.classList.toggle("dup-marked", selected.has(f.path));
      const cb = h("input.check", { type: "checkbox", checked: selected.has(f.path), "data-tip": "Zum Entfernen markieren" });
      cb.addEventListener("change", () => {
        if (cb.checked) {
          if (g.files.every((x) => x.path === f.path || selected.has(x.path))) {
            cb.checked = false;
            return toast("Mindestens eine Datei der Gruppe muss bleiben", "warn");
          }
          selected.add(f.path);
        } else selected.delete(f.path);
        render();
      });
      const play = h("button.icon-btn", { type: "button", "data-tip": "Anhören" });
      play.innerHTML = icon(playing === f.path && !audio.paused ? "pause" : "play");
      play.addEventListener("click", () => togglePlay(f.path));
      const tagText = [f.artist, f.title].filter(Boolean).join(" – ");
      const nameCell = h("td.dup-name");
      nameCell.innerHTML = `<div class="row" style="gap:6px;flex-wrap:nowrap"><b class="ellipsis" title="${esc(f.name)}">${esc(f.name)}</b>${i === g.keep ? `<span class="chip ok" data-tip="Beste Qualität bzw. vollständigste Tags in dieser Gruppe">${icon("check")}behalten</span>` : !f.strong ? `<span class="chip dup-unsure" data-tip="Nur Name oder Tags gleich – Klang nicht bestätigt">${icon("headphones")}</span>` : ""}${f.error ? `<span class="chip err" data-tip="${esc(f.error)}">${icon("alert")}</span>` : ""}</div>${f.folder ? `<div class="faint mono ellipsis" style="font-size:11.5px" title="${esc(f.folder)}">${icon("folder")} ${esc(f.folder)}</div>` : ""}`;
      tr.append(
        h("td", {}, cb),
        h("td", {}, play),
        nameCell,
        h("td.ellipsis", { title: [tagText, f.album].filter(Boolean).join(" · ") }, tagText ? tagText : h("span.faint", {}, "keine Tags")),
        h("td.num.mono", {}, f.duration ? fmtTime(f.duration) : "–"),
        h("td.num.mono", {}, f.bitrate ? `${f.bitrate} kbit/s` : "–"),
        h("td.num.mono", {}, fmtSize(f.size)),
        h("td.mono.faint", { style: { fontSize: "12px" } }, fmtDate(f.mtime))
      );
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    wrap.appendChild(t);
    card.append(head, wrap);
    return card;
  }

  function togglePlay(path) {
    if (playing === path && !audio.paused) {
      audio.pause();
    } else {
      if (playing !== path) {
        audio.src = api.url("/api/duplicates/audio?path=" + encodeURIComponent(path));
        playing = path;
      }
      audio.play().catch((e) => toast("Abspielen nicht möglich", "err", { detail: String(e) }));
    }
    setTimeout(render, 50);
  }
  audio.addEventListener("ended", () => render());

  function undoBtn() {
    return btn("Rückgängig", { icon: "undo", kind: "ghost", tip: "Zuletzt verschobene Dateien zurückholen", onClick: async () => {
      try {
        const r = await api.post("/api/duplicates/undo");
        toast(`${r.restored} Datei(en) wiederhergestellt`, "ok", { detail: "Für ein aktuelles Ergebnis bitte erneut suchen." });
        status = r.status;
        render();
      } catch (e) { toastError(e); }
    } });
  }

  async function remove(mode, button) {
    const paths = [...selected];
    if (!paths.length) return;
    const m = status.delete_modes.find((x) => x.id === mode);
    const what = mode === "delete" ? "<b>endgültig gelöscht</b> – das lässt sich nicht rückgängig machen" : mode === "trash" ? "in den Papierkorb verschoben" : `in den Unterordner <b>„_Duplikate“</b> verschoben (Rückgängig möglich)`;
    const list = paths.slice(0, 8).map((p) => `<li class="mono" style="font-size:12px">${esc(p.split(/[\\/]/).pop())}</li>`).join("") + (paths.length > 8 ? `<li class="faint">… und ${paths.length - 8} weitere</li>` : "");
    const ok = await confirmDialog(`${paths.length} Datei(en) entfernen?`, `Die markierten Dateien werden ${what}.<ul style="margin:10px 0 0 18px">${list}</ul>`, { danger: true, okLabel: m?.label || "Entfernen", icon: "trash" });
    if (!ok) return;
    setLoading(button, true);
    try {
      const r = await api.post("/api/duplicates/delete", { paths, mode });
      status = r.status;
      for (const p of paths) selected.delete(p);
      if (playing && paths.includes(playing)) { audio.pause(); playing = null; }
      toast(`${r.removed} Datei(en) entfernt`, r.errors.length ? "warn" : "ok", { detail: r.errors.length ? `${r.errors.length} Fehler: ${r.errors[0].error}` : "" });
      render();
    } catch (e) { toastError(e); } finally { setLoading(button, false); }
  }

  // ------------------------------------------------------------ Start
  api.get("/api/duplicates/status").then((s) => {
    status = s;
    if (s.folder && !folderInp.value) folderInp.value = s.folder_display || s.folder;
    render();
    if (s.running) poll();
  }).catch(toastError);

  return () => {
    alive = false;
    clearTimeout(pollTimer);
    audio.pause();
    audio.removeAttribute("src");
  };
}
