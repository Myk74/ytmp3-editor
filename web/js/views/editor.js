// Editor: Wellenform mit Schnittmarken + verknüpfte Trackliste + Albumdaten.
import { api, pickFiles } from "../api.js";
import { showShortcuts, store } from "../app.js";
import {
  btn, confBadge, confirmDialog, debounce, esc, fmtTime, h, icon, iconBtn, modal, parseTime,
  setLoading, toast, toastError, toggle,
} from "../ui.js";
import { Waveform } from "../waveform.js";

const MIN_GAP = 0.5;

export function mountEditor(root, job, ctx, { onConfirmed }) {
  const id = job.id;
  const thr = store.settings?.detection?.confidence_threshold ?? 80;
  let tracks = job.tracks.map((t) => ({ ...t }));
  let end = job.end ?? job.duration;
  let album = { ...job.album };
  let coverEnabled = job.cover_enabled;
  let duration = job.duration || end || 1;
  let selected = -1;
  let dirty = false;
  const undo = [];
  const redo = [];
  let committed = snap();

  function snap() {
    return JSON.stringify({ tracks, end });
  }
  function restore(s) {
    const o = JSON.parse(s);
    tracks = o.tracks;
    end = o.end;
  }
  function commit() {
    const now = snap();
    if (now === committed) return;
    undo.push(committed);
    if (undo.length > 150) undo.shift();
    redo.length = 0;
    committed = now;
    changed();
  }
  function changed() {
    dirty = true;
    refreshAll();
    autosave();
  }

  // ---------------------------------------------------------------- Aufbau
  const wrap = h("div.editor");
  root.appendChild(wrap);

  const head = h("div.editor-head");
  const coverImg = job.has_cover ? `<img class="cover" src="${api.url(`/api/jobs/${id}/cover`)}&v=${Date.now()}" alt="">` : `<div class="cover" style="display:grid;place-items:center">${icon("music")}</div>`;
  head.innerHTML = `${coverImg}<div class="grow" style="min-width:0"><h2 class="ellipsis">${esc(job.title)}</h2>
    <p class="muted" style="font-size:12.5px">${esc(job.info?.channel || "")} · ${fmtTime(duration)} · Trackliste: ${esc(sourceLabel(job.tracklist_source))}</p></div>`;
  const saveState = h("span.chip", { "data-tip": "Änderungen werden automatisch zwischengespeichert" });
  head.appendChild(saveState);
  wrap.appendChild(head);

  if (job.review_reasons?.length) {
    const b = h("div.review-banner");
    b.innerHTML = `${icon("eye")}<div><b>Bitte prüfen:</b> ${job.review_reasons.map(esc).join(" · ")}. Unsichere Schnittpunkte sind <span style="color:var(--warn);font-weight:600">gelb/rot</span> markiert – ziehe sie an die richtige Stelle und bestätige.</div>`;
    wrap.appendChild(b);
  }

  // Wellenform
  const waveCard = h("div.card.wave-card");
  const toolbar = h("div.wave-toolbar");
  const playBtn = iconBtn("play", "Abspielen / Pause", togglePlay, "play");
  playBtn.setAttribute("data-kbd", "Space");
  const timeEl = h("span.time-display");
  const tb = (ic, tip, fn, kbd) => {
    const b = iconBtn(ic, tip, fn);
    if (kbd) b.setAttribute("data-kbd", kbd);
    return b;
  };
  toolbar.append(
    playBtn,
    timeEl,
    h("span.sep"),
    tb("prev", "Vorherige Marke", () => stepMarker(-1), "←"),
    tb("next", "Nächste Marke", () => stepMarker(1), "→"),
    tb("plus", "Marke an Abspielposition setzen (neuer Track)", () => addMarker(audio.currentTime), "M"),
    tb("trash", "Ausgewählte Marke löschen (Tracks zusammenführen)", () => deleteMarker(selected), "Entf"),
    tb("headphones", "Schnitt anhören: 3 s vor bis 3 s nach der Marke", () => previewCut(), "P"),
    h("span.sep"),
    tb("zoomOut", "Herauszoomen", () => wf.zoom(0.66), "−"),
    tb("zoomIn", "Hineinzoomen", () => wf.zoom(1.5), "+"),
    tb("fit", "Ganze Aufnahme anzeigen", () => wf.fit(), "0"),
    h("span.sep"),
  );
  const undoBtn = tb("undo", "Rückgängig", doUndo, "Strg+Z");
  const redoBtn = tb("redo", "Wiederholen", doRedo, "Strg+Y");
  toolbar.append(undoBtn, redoBtn, h("span.grow"), tb("keyboard", "Tastenkürzel", showShortcuts, "?"));
  const wfHost = h("div");
  const howTo = matchMedia("(hover: none)").matches
    ? "Tippen = Springen · Marke ziehen = Verschieben · Wischen = Verschieben der Ansicht · Doppeltippen = Marke setzen · Zwei Finger = Zoom"
    : "Klicken = Springen · Ziehen = Verschieben · Doppelklick = Marke setzen · Strg + Mausrad = Zoom · Alt beim Ziehen = ohne Einrasten";
  const legend = h("div.wf-legend", {
    html: `<span><i style="background:#22c55e"></i>sicher (≥ ${thr} %)</span><span><i style="background:#f59e0b"></i>unsicher</span><span><i style="background:#ef4444"></i>sehr unsicher / Ende</span>
    <span><i style="background:rgba(148,163,184,.5)"></i>Stille</span><span class="faint">${howTo}</span>`,
  });
  waveCard.append(toolbar, wfHost, legend);
  wrap.appendChild(waveCard);

  // Tabelle + Albumdaten
  const grid = h("div.editor-grid");
  const tableCard = h("div.card", { style: { padding: "14px" } });
  const tableTitle = h("div.card-title");
  tableTitle.innerHTML = `${icon("queue")}<h3>Trackliste</h3><span class="chip" id="trackcount"></span><div class="actions"></div>`;
  const tableActions = tableTitle.querySelector(".actions");
  tableActions.append(
    btn("Aufteilen", { size: "sm", kind: "ghost", icon: "split", tip: "„Künstler – Titel“ in zwei Felder aufteilen (alle Zeilen)", onClick: splitAll }),
    btn("Bereinigen", { size: "sm", kind: "ghost", icon: "wand", tip: "Bereinigungsregeln auf alle Titel anwenden (z. B. „(Official Video)“ entfernen)", onClick: cleanupAll }),
  );
  const tableWrap = h("div.table-wrap.track-table-wrap");
  const table = h("table.table");
  table.innerHTML = `<thead><tr><th>#</th><th>Start</th><th>Dauer</th><th>Künstler</th><th>Titel</th><th>Konfidenz</th><th></th></tr></thead><tbody></tbody>`;
  const tbody = table.querySelector("tbody");
  tableWrap.appendChild(table);
  tableCard.append(tableTitle, tableWrap);

  const albumCard = h("div.card.album-panel", { style: { padding: "16px" } });
  albumCard.innerHTML = `<div class="card-title">${icon("disc")}<h3>Album</h3></div>`;
  const coverBox = h("div.cover-box");
  albumCard.appendChild(coverBox);
  const fields = [
    ["album", "Album", "Albumname"],
    ["albumartist", "Albumkünstler", "Interpret des Albums – Standard für alle Tracks ohne eigenen Künstler"],
    ["year", "Jahr", "Erscheinungsjahr"],
    ["genre", "Genre", "z. B. Rock, Jazz, Hörbuch"],
    ["disc", "Disc", "Disc-Nummer, z. B. 1/2"],
    ["composer", "Komponist", "Komponist (optional)"],
  ];
  const albumInputs = {};
  for (const [key, label, tip] of fields) {
    const inp = h("input.input", { value: album[key] || "", "data-tip": tip });
    inp.addEventListener("input", () => { album[key] = inp.value; dirty = true; autosave(); });
    albumInputs[key] = inp;
    albumCard.appendChild(h("div.field", {}, h("label", {}, label), inp));
  }
  const matchBox = h("div", { style: { marginTop: "10px" } });
  albumCard.appendChild(matchBox);
  function renderMatch() {
    const m = job.metadata_match;
    matchBox.innerHTML = m?.id
      ? `<span class="chip ok" data-tip="Mit MusicBrainz abgeglichen: ${esc(m.artist)} – ${esc(m.title)}">${icon("disc")}MusicBrainz</span>`
      : "";
  }
  renderMatch();
  const warnBox = h("div");
  albumCard.appendChild(warnBox);
  grid.append(tableCard, albumCard);
  wrap.appendChild(grid);

  // Untere Aktionsleiste
  const bottom = h("div.editor-actions");
  const summary = h("div.summary");
  const confirmBtn = btn("Schneiden & Speichern", { kind: "primary", icon: "scissors", tip: "Tracks schneiden, taggen und im Zielordner speichern", kbd: "Strg+S" });
  confirmBtn.classList.add("lg");
  confirmBtn.addEventListener("click", () => confirmAll(confirmBtn));
  bottom.append(summary, btn("Vorschau", { icon: "eye", tip: "Geplante Dateinamen und Tags ansehen, bevor etwas geschrieben wird", onClick: showPreview }), confirmBtn);
  wrap.appendChild(bottom);

  ctx.actions(
    job.url || job.description ? btn("KI-Trackliste", { icon: "sparkles", kind: "ghost", tip: "Trackliste aus Beschreibung und Kommentaren mit Claude ermitteln (nur Text, nie Audio)", onClick: (e) => aiTracklist(e.currentTarget) }) : null,
    btn("Musikdatenbank", { icon: "disc", kind: "ghost", tip: "Mit MusicBrainz abgleichen: Titel, Längen, Jahr, Genre, Cover", onClick: musicbrainzDialog }),
    btn("Trackliste einfügen", { icon: "text", kind: "ghost", tip: "Eigene Titelliste mit Zeitangaben einfügen – Schnittpunkte werden neu berechnet", onClick: pasteTracklist }),
    btn("Neu analysieren", { icon: "refresh", kind: "ghost", tip: "Stille-Erkennung mit anderen Werten wiederholen oder Tracks nur aus dem Audio ermitteln", onClick: reanalyze }),
  );

  // ---------------------------------------------------------------- Audio
  const audio = new Audio();
  audio.preload = "auto";
  audio.src = api.url(`/api/jobs/${id}/audio`);
  let stopAt = null;
  let raf = 0;
  audio.addEventListener("play", () => { playBtn.innerHTML = icon("pause"); loop(); });
  audio.addEventListener("pause", () => { playBtn.innerHTML = icon("play"); cancelAnimationFrame(raf); updateTime(); });
  audio.addEventListener("error", () => toast("Audio kann nicht abgespielt werden", "warn", { detail: "Die Schnittpunkte lassen sich trotzdem bearbeiten." }));
  function loop() {
    updateTime();
    if (stopAt !== null && audio.currentTime >= stopAt) { audio.pause(); stopAt = null; }
    wf.ensureVisible(audio.currentTime, true);
    if (!audio.paused) raf = requestAnimationFrame(loop);
  }
  function updateTime() {
    wf.setPlayhead(audio.currentTime);
    timeEl.innerHTML = `${fmtTime(audio.currentTime, true)} <small>/ ${fmtTime(duration)}</small>`;
  }
  function togglePlay() {
    stopAt = null;
    if (audio.paused) audio.play().catch(() => {});
    else audio.pause();
  }
  function seek(t, play = false) {
    audio.currentTime = Math.max(0, Math.min(duration, t));
    updateTime();
    if (play) audio.play().catch(() => {});
  }
  function previewCut() {
    const m = markers()[selected];
    if (!m) return toast("Bitte zuerst eine Marke auswählen", "info");
    seek(Math.max(0, m.t - 3), true);
    stopAt = m.t + 3;
  }

  // ---------------------------------------------------------------- Wellenform
  const wf = new Waveform(wfHost, {
    threshold: thr,
    onSelect: (i) => selectMarker(i, false),
    onSeek: (t) => seek(t),
    onAdd: (t) => addMarker(t),
    onMove: (i, t) => {
      setMarkerTime(i, t);
      liveUpdateRow(i);
    },
    onCommit: () => commit(),
  });

  function markers() {
    return [
      ...tracks.map((t) => ({ t: t.start, kind: "start", conf: t.conf, reason: t.reason })),
      { t: end, kind: "end", conf: 100 },
    ];
  }
  function setMarkerTime(i, t) {
    if (i < tracks.length) {
      tracks[i].start = Math.round(t * 1000) / 1000;
      tracks[i].conf = 100;
      tracks[i].reason = "manual";
    } else {
      end = Math.round(t * 1000) / 1000;
    }
  }

  async function loadPeaks() {
    try {
      const p = await api.get(`/api/jobs/${id}/peaks`);
      duration = p.duration || duration;
      wf.setData(p);
      wf.setMarkers(markers());
      updateTime();
    } catch (e) {
      wfHost.innerHTML = `<div class="warn-item">${icon("alert")}<span>Wellenform nicht verfügbar: ${esc(e.message)}</span></div>`;
    }
  }

  // ---------------------------------------------------------------- Tabelle
  function rowEnd(i) {
    return i + 1 < tracks.length ? tracks[i + 1].start : end;
  }

  function renderTable() {
    tbody.innerHTML = "";
    tracks.forEach((t, i) => tbody.appendChild(makeRow(t, i)));
    const endRow = h("tr");
    endRow.innerHTML = `<td class="num">${icon("flag")}</td>`;
    const endInp = h("input.cell-input.time", { value: fmtTime(end, true), "data-tip": "Ende des letzten Tracks (danach wird verworfen)" });
    endInp.addEventListener("change", () => {
      const v = parseTime(endInp.value);
      const lo = tracks[tracks.length - 1].start + MIN_GAP;
      if (v === null || v < lo || v > duration) {
        toast("Ungültige Endzeit", "warn", { detail: `Erlaubt: ${fmtTime(lo, true)} – ${fmtTime(duration, true)}` });
        endInp.value = fmtTime(end, true);
        return;
      }
      end = v;
      commit();
    });
    endInp.addEventListener("focus", () => selectMarker(tracks.length, true));
    const td = h("td", {}, endInp);
    endRow.appendChild(td);
    endRow.appendChild(h("td", { colspan: 5, class: "faint", style: { fontSize: "12px" } }, "Ende der Aufnahme"));
    if (selected === tracks.length) endRow.classList.add("selected");
    tbody.appendChild(endRow);
    document.getElementById("trackcount") && (tableTitle.querySelector("#trackcount").textContent = `${tracks.length} Tracks`);
  }

  function makeRow(t, i) {
    const tr = h("tr");
    tr.dataset.i = i;
    if (t.conf < thr) tr.classList.add("flagged");
    if (i === selected) tr.classList.add("selected");
    const startInp = h("input.cell-input.time", { value: fmtTime(t.start, true), "data-tip": "Startzeit (mm:ss.s) – Enter übernimmt" });
    startInp.addEventListener("change", () => {
      const v = parseTime(startInp.value);
      const lo = i > 0 ? tracks[i - 1].start + MIN_GAP : 0;
      const hi = (i + 1 < tracks.length ? tracks[i + 1].start : end) - MIN_GAP;
      if (v === null || v < lo || v > hi) {
        toast("Ungültige Startzeit", "warn", { detail: `Erlaubt: ${fmtTime(lo, true)} – ${fmtTime(hi, true)}` });
        startInp.value = fmtTime(t.start, true);
        return;
      }
      setMarkerTime(i, v);
      commit();
      seek(v);
    });
    const artistInp = h("input.cell-input", { value: t.artist || "", placeholder: album.albumartist || "Künstler", "data-tip": "Leer = Albumkünstler" });
    artistInp.addEventListener("change", () => { t.artist = artistInp.value.trim() || null; commit(); });
    const titleInp = h("input.cell-input", { value: t.title || "", placeholder: `Track ${i + 1}` });
    titleInp.addEventListener("change", () => { t.title = titleInp.value; commit(); });
    for (const inp of [startInp, artistInp, titleInp]) inp.addEventListener("focus", () => selectMarker(i, true, false));
    const actions = h("div.row-actions");
    actions.append(
      iconBtn("play", "Ab hier abspielen", () => { selectMarker(i, true); seek(t.start, true); }, "sm"),
      iconBtn("headphones", "Schnitt anhören (±3 s)", () => { selectMarker(i, true); previewCut(); }, "sm"),
      iconBtn("trash", i === 0 ? "Ersten Startpunkt auf 0:00 setzen" : "Schnittpunkt löschen (mit vorherigem Track zusammenführen)", () => deleteMarker(i), "sm danger"),
    );
    const reasonTip = { silence: "an Stille ausgerichtet", transition: "an Klangwechsel ausgerichtet", aligned: "an Tracklängen ausgerichtet", source: "Zeitangabe übernommen", manual: "manuell gesetzt", start: "Beginn" }[t.reason] || "";
    tr.innerHTML = `<td class="num">${i + 1}</td>`;
    tr.append(
      h("td", {}, startInp),
      h("td.mono.faint.dur", {}, fmtTime(rowEnd(i) - t.start)),
      h("td", {}, artistInp),
      h("td", { style: { minWidth: "200px" } }, titleInp),
      h("td", { html: confBadge(t.conf, thr) + (reasonTip ? `<div class="faint" style="font-size:11px">${esc(reasonTip)}</div>` : "") }),
      h("td", {}, actions),
    );
    tr.addEventListener("click", (e) => { if (!e.target.closest("input, button")) selectMarker(i, true); });
    return tr;
  }

  function liveUpdateRow(i) {
    const rows = tbody.querySelectorAll("tr");
    const upd = (k) => {
      const r = rows[k];
      if (!r) return;
      if (k < tracks.length) {
        const inp = r.querySelector("input.time");
        if (inp && document.activeElement !== inp) inp.value = fmtTime(tracks[k].start, true);
        const dur = r.querySelector(".dur");
        if (dur) dur.textContent = fmtTime(rowEnd(k) - tracks[k].start);
      } else {
        const inp = r.querySelector("input.time");
        if (inp) inp.value = fmtTime(end, true);
      }
    };
    upd(i);
    upd(i - 1);
  }

  function selectMarker(i, seekTo = true, focusRow = true) {
    selected = i;
    wf.select(i);
    tbody.querySelectorAll("tr").forEach((r, k) => r.classList.toggle("selected", k === i));
    const row = tbody.querySelectorAll("tr")[i];
    if (row && focusRow) row.scrollIntoView({ block: "nearest", behavior: "smooth" });
    const m = markers()[i];
    if (seekTo && m && audio.paused) seek(m.kind === "end" ? Math.max(0, m.t - 3) : m.t);
  }

  function stepMarker(d) {
    const n = markers().length;
    let i = selected < 0 ? (d > 0 ? 0 : n - 1) : selected + d;
    i = Math.max(0, Math.min(n - 1, i));
    selectMarker(i, true);
  }

  function addMarker(t) {
    if (t >= end - MIN_GAP) return toast("Hinter dem Ende kann keine Marke gesetzt werden", "warn");
    let k = -1;
    for (let i = 0; i < tracks.length; i++) if (tracks[i].start <= t) k = i;
    const prev = k >= 0 ? tracks[k].start : -Infinity;
    const next = k + 1 < tracks.length ? tracks[k + 1].start : end;
    if (t - prev < MIN_GAP || next - t < MIN_GAP) return toast("Zu nah an einer vorhandenen Marke", "warn");
    const nt = { title: "Neuer Track", artist: null, start: Math.round(t * 1000) / 1000, conf: 100, reason: "manual" };
    tracks.splice(k + 1, 0, nt);
    selected = k + 1;
    commit();
    tbody.querySelectorAll("tr")[k + 1]?.classList.add("row-new");
    setTimeout(() => tbody.querySelectorAll("tr")[k + 1]?.querySelector("input:not(.time)")?.focus(), 50);
  }

  async function deleteMarker(i) {
    if (i < 0) return toast("Bitte zuerst eine Marke auswählen", "info");
    if (i === tracks.length) {
      end = duration;
    } else if (i === 0) {
      if (tracks[0].start === 0) return toast("Der erste Track beginnt bereits bei 0:00", "info");
      tracks[0].start = 0;
    } else {
      tracks.splice(i, 1);
      selected = i - 1;
    }
    commit();
  }

  function refreshAll() {
    wf.setMarkers(markers());
    wf.select(selected, false);
    renderTable();
    undoBtn.disabled = !undo.length;
    redoBtn.disabled = !redo.length;
    const low = tracks.filter((t) => t.conf < thr).length;
    summary.innerHTML = `<span class="chip accent">${icon("music")}${tracks.length} Tracks</span>` +
      (low ? `<span class="chip warn" data-tip="Unsichere Schnittpunkte – bitte anhören (P) und ggf. verschieben">${icon("alert")}${low} unsicher</span>` : `<span class="chip ok">${icon("check")}alle sicher</span>`) +
      `<span class="chip">${icon("clock")}${fmtTime(end - (tracks[0]?.start || 0))}</span>`;
  }

  function doUndo() {
    if (!undo.length) return;
    redo.push(committed);
    committed = undo.pop();
    restore(committed);
    changed();
  }
  function doRedo() {
    if (!redo.length) return;
    undo.push(committed);
    committed = redo.pop();
    restore(committed);
    changed();
  }

  // ---------------------------------------------------------------- Cover
  function renderCover() {
    coverBox.innerHTML = "";
    if (coverEnabled && (job.has_cover || coverBox.dataset.custom)) {
      coverBox.appendChild(h("img", { src: api.url(`/api/jobs/${id}/cover`) + "&v=" + Date.now(), alt: "Cover" }));
    } else {
      coverBox.innerHTML = icon("image");
    }
    const acts = h("div.cover-actions");
    acts.append(btn("Ändern", { size: "sm", icon: "image", tip: "Cover aus einer Bilddatei setzen (wird quadratisch zugeschnitten)", onClick: changeCover }));
    if (coverEnabled && job.has_cover) {
      acts.append(btn("Entfernen", { size: "sm", icon: "trash", tip: "Kein Cover in die Dateien schreiben", onClick: () => setCover(null) }));
    } else if (job.has_cover) {
      acts.append(btn("Wiederherstellen", { size: "sm", icon: "undo", tip: "Cover wieder verwenden", onClick: () => { coverEnabled = true; dirty = true; autosave(); renderCover(); } }));
    }
    coverBox.appendChild(acts);
  }
  async function changeCover() {
    const files = await pickFiles("image", false);
    if (!files.length) return;
    await setCover(files[0]);
  }
  async function setCover(path) {
    try {
      await api.post(`/api/jobs/${id}/cover`, path ? { path } : { remove: true });
      coverEnabled = !!path;
      if (path) { job.has_cover = true; coverBox.dataset.custom = "1"; }
      renderCover();
      toast(path ? "Cover gesetzt" : "Cover entfernt", "ok");
    } catch (e) { toastError(e); }
  }

  // ---------------------------------------------------------------- Speichern
  function payload() {
    return { tracks, end, album, cover_enabled: coverEnabled };
  }
  const autosave = debounce(async () => {
    if (!dirty) return;
    saveState.className = "chip";
    saveState.innerHTML = `<span class="spinner" style="width:12px;height:12px"></span>speichert …`;
    try {
      await api.put(`/api/jobs/${id}/edit`, payload());
      dirty = false;
      saveState.className = "chip ok";
      saveState.innerHTML = `${icon("check")}gespeichert`;
    } catch (e) {
      saveState.className = "chip err";
      saveState.innerHTML = `${icon("alert")}nicht gespeichert`;
      saveState.setAttribute("data-tip", e.message);
    }
  }, 1200);
  saveState.className = "chip";
  saveState.innerHTML = `${icon("check")}aktuell`;

  async function confirmAll(b) {
    const low = tracks.filter((t) => t.conf < thr).length;
    if (low && !(await confirmDialog("Unsichere Schnittpunkte", `${low} Schnittpunkt(e) liegen unter der Konfidenzschwelle und wurden nicht angepasst. Trotzdem schneiden?`, { okLabel: "Trotzdem schneiden", icon: "alert" }))) return;
    setLoading(b, true);
    try {
      audio.pause();
      await api.post(`/api/jobs/${id}/confirm`, payload());
      dirty = false;
      toast("Schnitte bestätigt – Dateien werden erstellt", "ok");
      onConfirmed?.();
    } catch (e) {
      toastError(e);
    } finally {
      setLoading(b, false);
    }
  }

  async function showPreview() {
    let data;
    try {
      data = await api.post(`/api/jobs/${id}/preview`, payload());
    } catch (e) { return toastError(e); }
    const body = h("div.col");
    body.appendChild(h("div.row.wrap", { html: `<span class="chip">${icon("folder")}${esc(data.target_dir)}</span><span class="chip accent">${icon("music")}${esc(data.format.toUpperCase())}</span><span class="chip ${data.cover ? "ok" : ""}">${icon("image")}${data.cover ? "mit Cover" : "ohne Cover"}</span>` }));
    const tw = h("div.table-wrap", { style: { maxHeight: "60vh" } });
    const t = h("table.table");
    t.innerHTML = `<thead><tr><th>#</th><th>Datei</th><th>Aktion</th><th>Titel</th><th>Interpret</th><th>Album</th><th>Jahr</th><th>Nr.</th></tr></thead>`;
    const tb2 = h("tbody");
    for (const it of data.items) {
      const tr = h("tr");
      const act = it.exists ? `<span class="chip warn" data-tip="Datei existiert bereits">${esc(it.action)}</span>` : `<span class="chip ok">neu</span>`;
      tr.innerHTML = `<td class="num">${it.index}</td><td class="mono" style="font-size:12px;max-width:380px;white-space:normal;word-break:break-all">${esc(it.relative)}</td><td>${act}</td>
        <td>${esc(it.tags.title || "")}</td><td>${esc(it.tags.artist || "")}</td><td>${esc(it.tags.album || "")}</td><td>${esc(it.tags.year || "")}</td><td>${esc(it.tags.track || "")}</td>`;
      tb2.appendChild(tr);
    }
    t.appendChild(tb2);
    tw.appendChild(t);
    body.appendChild(tw);
    body.appendChild(h("p.faint", { style: { fontSize: "12px" } }, "Benennungsschema, Tag-Vorlagen und Verhalten bei vorhandenen Dateien lassen sich in den Einstellungen ändern."));
    modal({
      title: "Vorschau vor dem Speichern",
      icon: "eye",
      body,
      xwide: true,
      actions: [
        { label: "Zurück zum Editor", kind: "ghost" },
        { label: "Schneiden & Speichern", kind: "primary", icon: "scissors", onClick: () => confirmAll(confirmBtn) },
      ],
    });
  }

  // ---------------------------------------------------------------- Neu analysieren / Trackliste
  async function reanalyze() {
    const det = store.settings.detection;
    const body = h("div.col");
    const mk = (label, value, tip, attrs = {}) => {
      const inp = h("input.input", { type: "number", value, ...attrs });
      body.appendChild(h("div.field", { "data-tip": tip }, h("label", {}, label), inp));
      return inp;
    };
    const thrInp = mk("Stille-Schwelle (dB)", det.silence_threshold_db, "Leiser als dieser Wert gilt als Stille (z. B. −40 dB; DJ-Mixe eher −50 dB)", { step: 1, min: -90, max: -10 });
    const durInp = mk("Mindestdauer der Stille (s)", det.silence_min_duration, "Wie lange es mindestens still sein muss", { step: 0.1, min: 0.05, max: 10 });
    const winInp = mk("Suchfenster um Zeitangaben (± s)", det.search_window, "So weit darf ein Schnittpunkt aus der Trackliste verschoben werden", { step: 1, min: 1, max: 60 });
    const expInp = mk("Erwartete Anzahl Tracks (optional)", job.expected_tracks || "", "Hilft bei Aufnahmen ohne Pausen (Live, DJ-Mix)", { step: 1, min: 1, max: 500 });
    let ignore = !job.candidates?.starts?.length;
    const tg = toggle(ignore, (v) => (ignore = v), "Trackliste ignorieren – Tracks nur aus dem Audio ermitteln");
    body.appendChild(tg);
    let seg = !!(det.ai_enabled && det.ai_segmentation);
    const tgSeg = toggle(seg, (v) => (seg = v), "Globale Segmentierung (KI, lokal) – nutzt Anzahl bzw. Längen der Tracks als Randbedingung");
    tgSeg.setAttribute("data-tip", "Wählt alle Schnittpunkte gemeinsam; hilfreich bei Live-Alben und DJ-Mixen ohne Pausen");
    body.appendChild(tgSeg);
    body.appendChild(h("p.faint", { style: { fontSize: "12px" } }, "Titel bleiben erhalten, wenn die Anzahl der Tracks gleich bleibt. Die Änderung kann rückgängig gemacht werden."));
    modal({
      title: "Neu analysieren",
      icon: "refresh",
      body,
      actions: [
        { label: "Abbrechen", kind: "ghost" },
        {
          label: "Analysieren",
          kind: "primary",
          icon: "wave",
          onClick: async () => {
            const r = await api.post(`/api/jobs/${id}/reanalyze`, {
              silence_threshold_db: parseFloat(thrInp.value),
              silence_min_duration: parseFloat(durInp.value),
              search_window: parseFloat(winInp.value),
              expected_tracks: expInp.value ? parseInt(expInp.value, 10) : null,
              ignore_tracklist: ignore,
              ai_segmentation: seg,
            });
            applyServerTracks(r);
            toast(`${r.tracks.length} Tracks erkannt`, "ok");
          },
        },
      ],
    });
  }

  async function pasteTracklist() {
    const current = tracks.map((t) => `${fmtTime(t.start)} ${t.artist ? t.artist + " - " : ""}${t.title}`).join("\n");
    const ta = h("textarea.textarea", { rows: 14 });
    ta.value = job.tracklist_text || current;
    const body = h("div.col", {}, h("p.muted", { style: { fontSize: "13px" } }, "Eine Zeile pro Track: Startzeit + Titel (z. B. „03:45 Künstler – Titel“) oder Titel + Dauer (z. B. „1. Titel (4:12)“). Auch Cue-Sheets werden erkannt."), ta);
    modal({
      title: "Trackliste einfügen",
      icon: "text",
      wide: true,
      body,
      actions: [
        { label: "Abbrechen", kind: "ghost" },
        {
          label: "Übernehmen",
          kind: "primary",
          icon: "check",
          onClick: async () => {
            const r = await api.post(`/api/jobs/${id}/tracklist`, { text: ta.value });
            applyServerTracks(r);
            toast(`${r.tracks.length} Tracks übernommen und an Übergänge angepasst`, "ok");
          },
        },
      ],
    });
  }

  function applyServerTracks(r, overwriteAlbum = false) {
    tracks = r.tracks.map((t) => ({ ...t }));
    end = r.end ?? end;
    job.candidates = r.candidates;
    job.silences = r.silences;
    job.metadata_match = r.metadata_match;
    wf.silences = r.silences || [];
    commit();
    for (const [k] of fields) {
      if (r.album?.[k] && (overwriteAlbum || !album[k])) {
        album[k] = r.album[k];
        albumInputs[k].value = r.album[k];
      }
    }
    if (r.has_cover && !job.has_cover) job.has_cover = true;
    renderMatch();
  }

  // ---------------------------------------------------------------- Stufe 3: KI und Musikdatenbank
  async function aiTracklist(button) {
    let status;
    try { status = await api.get("/api/ai/status"); } catch (e) { return toastError(e); }
    if (!status.cloud_ready) {
      const m = modal({
        title: "KI-Textauswertung nicht aktiv",
        icon: "sparkles",
        body: `<p class="muted">${esc(status.reason)}</p><p class="muted" style="margin-top:8px">Die Textauswertung mit Claude wird unter <b>Einstellungen → Erkennung</b> aktiviert (Modus „Cloud“, Zustimmung und API-Schlüssel). Die lokale Segmentierung funktioniert auch ohne.</p>`,
        actions: [
          { label: "Schließen", kind: "ghost" },
          { label: "Zu den Einstellungen", kind: "primary", icon: "settings", onClick: () => { sessionStorage.setItem("settings-tab", "detection"); location.hash = "#/settings"; } },
        ],
      });
      return m;
    }
    setLoading(button, true);
    const hide = toast("Claude wertet Beschreibung und Kommentare aus …", "info", { timeout: 0 });
    try {
      const r = await api.post(`/api/jobs/${id}/ai-tracklist`);
      applyServerTracks(r);
      toast(`KI-Trackliste: ${r.tracks.length} Tracks übernommen`, "ok", { detail: "Schnittpunkte wurden an die Aufnahme angepasst – bitte kurz prüfen." });
    } catch (e) {
      toastError(e);
    } finally {
      hide();
      setLoading(button, false);
    }
  }

  function musicbrainzDialog() {
    const body = h("div.col");
    const albumInp = h("input.input", { value: album.album || "", placeholder: "Album" });
    const artistInp = h("input.input", { value: album.albumartist || "", placeholder: "Künstler (optional)" });
    const searchBtn = btn("Suchen", { icon: "search", kind: "primary", tip: "In MusicBrainz suchen (nur Album- und Künstlername werden gesendet)" });
    const results = h("div.col", { style: { gap: "8px", maxHeight: "48vh", overflowY: "auto" } });
    body.append(h("div.row", {}, h("div.grow", {}, albumInp), h("div.grow", {}, artistInp), searchBtn), results);
    const run = async () => {
      setLoading(searchBtn, true);
      results.innerHTML = `<div class="skeleton" style="height:58px"></div><div class="skeleton" style="height:58px"></div>`;
      try {
        const r = await api.post("/api/musicbrainz/search", { album: albumInp.value, artist: artistInp.value });
        results.innerHTML = "";
        if (!r.results.length) results.appendChild(h("p.muted", {}, "Keine Treffer – Schreibweise prüfen oder nur den Albumnamen verwenden."));
        r.results.sort((a, b) => (b.track_count === tracks.length) - (a.track_count === tracks.length) || b.score - a.score);
        for (const it of r.results) results.appendChild(resultCard(it));
      } catch (e) {
        results.innerHTML = "";
        toastError(e);
      } finally { setLoading(searchBtn, false); }
    };
    searchBtn.addEventListener("click", run);
    for (const i of [albumInp, artistInp]) i.addEventListener("keydown", (e) => e.key === "Enter" && run());

    function resultCard(it) {
      const fits = it.track_count === tracks.length;
      const c = h("button.tool-card", { type: "button", style: { padding: "12px 14px", flexDirection: "row", alignItems: "center", gap: "12px" } });
      c.innerHTML = `<div class="tc-icon">${icon("disc")}</div><div class="grow" style="min-width:0"><h4 class="ellipsis">${esc(it.title)} <span class="muted" style="font-weight:500">– ${esc(it.artist)}</span></h4>
        <p>${[it.year, it.country, it.format, it.type].filter(Boolean).map(esc).join(" · ")}</p></div>
        <span class="chip ${fits ? "ok" : ""}" data-tip="${fits ? "Gleiche Anzahl wie im Editor" : "Anzahl weicht ab"}">${it.track_count} Tracks</span><span class="chip">${it.score}%</span>`;
      c.addEventListener("click", () => showRelease(it.id));
      return c;
    }

    async function showRelease(mbid) {
      let rel;
      try { rel = await api.get(`/api/musicbrainz/release/${mbid}`); } catch (e) { return toastError(e); }
      const fits = rel.tracks.length === tracks.length;
      const diff = rel.total ? rel.total - duration : null;
      const opts = { use_titles: fits, use_lengths: !fits || !job.candidates?.starts?.length, use_meta: true, use_cover: rel.has_cover };
      const b2 = h("div.col");
      b2.appendChild(h("div.row.wrap", {
        html: `<span class="chip accent">${icon("disc")}${esc(rel.artist)} – ${esc(rel.title)}</span><span class="chip">${esc(rel.year || "–")}</span>${rel.genre ? `<span class="chip">${esc(rel.genre)}</span>` : ""}
          <span class="chip ${fits ? "ok" : "warn"}">${rel.tracks.length} Tracks (Editor: ${tracks.length})</span>
          ${diff !== null ? `<span class="chip ${Math.abs(diff) < Math.max(30, duration * 0.05) ? "ok" : "warn"}" data-tip="Summe der Track-Längen im Vergleich zur Aufnahme">${icon("clock")}${fmtTime(rel.total)} (${diff >= 0 ? "+" : "−"}${fmtTime(Math.abs(diff))})</span>` : ""}`,
      }));
      const tw = h("div.table-wrap", { style: { maxHeight: "34vh" } });
      tw.innerHTML = `<table class="table"><thead><tr><th>#</th><th>Titel</th><th>Künstler</th><th>Länge</th></tr></thead><tbody>${rel.tracks.map((t, i) => `<tr><td class="num">${i + 1}</td><td>${esc(t.title)}</td><td>${esc(t.artist)}</td><td class="mono">${t.length ? fmtTime(t.length) : "–"}</td></tr>`).join("")}</tbody></table>`;
      b2.appendChild(tw);
      const toggles = h("div.col", { style: { gap: "8px" } });
      const addT = (key, label, tip, disabled) => {
        const t = toggle(opts[key], (v) => (opts[key] = v), label);
        t.setAttribute("data-tip", tip);
        if (disabled) { t.input.disabled = true; t.style.opacity = ".5"; }
        toggles.appendChild(t);
      };
      addT("use_lengths", "Längen als Schnittpunkte verwenden (Tracks neu aufteilen)", "Die Track-Längen werden global auf die Aufnahme ausgerichtet", rel.tracks.some((t) => !t.length));
      addT("use_titles", "Titel übernehmen", "Titel und Interpreten aus MusicBrainz", false);
      addT("use_meta", "Albumdaten übernehmen (Album, Künstler, Jahr, Genre)", "Überschreibt die Felder im Albumbereich", false);
      addT("use_cover", "Cover aus dem Cover Art Archive", rel.has_cover ? "Offizielles Cover laden" : "Für diese Veröffentlichung gibt es kein Cover", !rel.has_cover);
      b2.appendChild(toggles);
      modal({
        title: "MusicBrainz übernehmen",
        icon: "disc",
        wide: true,
        body: b2,
        actions: [
          { label: "Zurück", kind: "ghost" },
          {
            label: "Übernehmen",
            kind: "primary",
            icon: "check",
            onClick: async () => {
              const r = await api.post(`/api/jobs/${id}/musicbrainz`, { id: rel.id, ...opts });
              applyServerTracks(r, opts.use_meta);
              if (opts.use_cover && rel.has_cover) { coverEnabled = true; job.has_cover = true; renderCover(); }
              toast("MusicBrainz-Daten übernommen", "ok");
              outer.close();
            },
          },
        ],
      });
    }
    const outer = modal({ title: "Musikdatenbank (MusicBrainz)", icon: "disc", wide: true, body });
    if (albumInp.value) run();
  }

  // ---------------------------------------------------------------- Aufräumen-Aktionen
  async function splitAll() {
    try {
      const r = await api.post("/api/text/transform", { op: "split", texts: tracks.map((t) => t.title) });
      let n = 0;
      r.results.forEach(([artist, title], i) => {
        if (artist && !tracks[i].artist) { tracks[i].artist = artist; tracks[i].title = title; n++; }
      });
      if (!n) return toast("Keine Titel im Format „Künstler – Titel“ gefunden", "info");
      commit();
      toast(`${n} Titel aufgeteilt`, "ok");
    } catch (e) { toastError(e); }
  }
  async function cleanupAll() {
    try {
      const r = await api.post("/api/text/transform", { op: "cleanup", texts: tracks.map((t) => t.title) });
      let n = 0;
      r.results.forEach((title, i) => { if (title && title !== tracks[i].title) { tracks[i].title = title; n++; } });
      if (!n) return toast("Nichts zu bereinigen", "info");
      commit();
      toast(`${n} Titel bereinigt`, "ok");
    } catch (e) { toastError(e); }
  }

  // ---------------------------------------------------------------- Tastatur
  function onKey(e) {
    if (document.querySelector(".modal-backdrop")) return;
    const typing = e.target.closest?.("input, textarea, select, [contenteditable]");
    const ctrl = e.ctrlKey || e.metaKey;
    if (ctrl && e.key.toLowerCase() === "s") { e.preventDefault(); confirmAll(confirmBtn); return; }
    if (typing) {
      if (e.key === "Escape") e.target.blur();
      return;
    }
    if (ctrl && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? doRedo() : doUndo(); return; }
    if (ctrl && e.key.toLowerCase() === "y") { e.preventDefault(); doRedo(); return; }
    if (ctrl) return;
    const nudge = (d) => {
      if (selected < 0) return;
      const ms = markers();
      const lo = selected > 0 ? ms[selected - 1].t + MIN_GAP : 0;
      const hi = selected < ms.length - 1 ? ms[selected + 1].t - MIN_GAP : duration;
      setMarkerTime(selected, Math.max(lo, Math.min(hi, ms[selected].t + d)));
      commit();
      seek(markers()[selected].t);
    };
    switch (e.key) {
      case " ": e.preventDefault(); togglePlay(); break;
      case "Enter": if (selected >= 0) { e.preventDefault(); seek(markers()[selected].t, true); } break;
      case "ArrowLeft": e.preventDefault(); e.shiftKey ? nudge(-0.1) : e.altKey ? nudge(-1) : stepMarker(-1); break;
      case "ArrowRight": e.preventDefault(); e.shiftKey ? nudge(0.1) : e.altKey ? nudge(1) : stepMarker(1); break;
      case "m": case "M": addMarker(audio.currentTime); break;
      case "Delete": case "Backspace": deleteMarker(selected); break;
      case "p": case "P": previewCut(); break;
      case "+": case "=": wf.zoom(1.5); break;
      case "-": case "_": wf.zoom(0.66); break;
      case "0": wf.fit(); break;
    }
  }
  document.addEventListener("keydown", onKey);

  // ---------------------------------------------------------------- Start
  renderTable();
  renderCover();
  refreshAll();
  if (job.warnings?.length) {
    const d = h("details.collapse", { style: { marginTop: "14px" } });
    d.innerHTML = `<summary>${icon("chevronRight")}Hinweise (${job.warnings.length})</summary><div class="collapse-body warn-list">${job.warnings.map((w) => `<div class="warn-item">${icon("alert")}<span>${esc(w)}</span></div>`).join("")}</div>`;
    warnBox.appendChild(d);
  }
  loadPeaks();
  const firstLow = tracks.findIndex((t) => t.conf < thr);
  if (firstLow >= 0) setTimeout(() => { selectMarker(firstLow, true); wf.zoomTo(tracks[firstLow].start, 40); }, 400);

  return () => {
    document.removeEventListener("keydown", onKey);
    audio.pause();
    audio.src = "";
    wf.destroy();
    if (dirty) api.put(`/api/jobs/${id}/edit`, payload()).catch(() => {});
  };
}

export function sourceLabel(s) {
  return { chapters: "Kapitelmarken", description: "Beschreibung", comment: "Kommentar", text: "eingefügter Text", cue: "Cue-Sheet", ai: "KI-Auswertung (Claude)", musicbrainz: "MusicBrainz", none: "keine (nur Audioanalyse)", "": "–" }[s] ?? s;
}
