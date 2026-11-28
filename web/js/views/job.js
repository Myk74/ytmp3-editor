// Auftragsansicht: Fortschritt → Editor (Prüfung) → Ergebnis / Fehler.
import { api } from "../api.js";
import { go } from "../app.js";
import { basename, btn, confirmDialog, dirname, esc, fmtTime, h, icon, iconBtn, toast, toastError } from "../ui.js";
import { mountEditor, sourceLabel } from "./editor.js";

export const title = "Auftrag";

const STEP_ICONS = { probe: "search", download: "download", tracklist: "text", analyze: "wave", review: "eye", cut: "scissors", tag: "tag", save: "save" };
const STEP_LABELS = { probe: "URL prüfen", download: "Download", tracklist: "Trackliste", analyze: "Analyse", review: "Prüfung", cut: "Schneiden", tag: "Taggen", save: "Speichern" };
const FLOW = {
  auto: ["probe", "download", "tracklist", "analyze", "review", "cut", "tag", "save"],
  download: ["probe", "download", "cut", "tag", "save"],
  split: ["tracklist", "analyze", "review", "cut", "tag", "save"],
};

export function mount(root, ctx) {
  const id = ctx.param;
  let job = null;
  let sub = null; // { status, el, cleanup, update }
  let timer = null;
  let alive = true;

  async function refresh() {
    try {
      job = await api.get(`/api/jobs/${id}`);
    } catch (e) {
      if (e.status === 404) {
        root.innerHTML = "";
        root.appendChild(h("div.card", { html: `<div class="row">${icon("alert")}<b>Dieser Auftrag existiert nicht mehr.</b></div>` }));
        ctx.setHeader("Auftrag", "");
        return;
      }
      toastError(e);
    }
    if (!alive || !job) return;
    const group = groupOf(job.status);
    ctx.setHeader(job.title || "Auftrag", subtitleOf(job));
    if (!sub || sub.group !== group) switchTo(group);
    else sub.update?.(job);
    const active = job.status === "running" || job.status === "queued";
    clearTimeout(timer);
    timer = setTimeout(refresh, active ? 700 : 2500);
  }

  function groupOf(status) {
    if (status === "running" || status === "queued") return "progress";
    if (status === "review") return "editor";
    if (status === "done") return "done";
    return "failed";
  }

  function subtitleOf(j) {
    const parts = [];
    if (j.info?.channel) parts.push(j.info.channel);
    if (j.duration) parts.push(fmtTime(j.duration));
    if (j.kind === "split") parts.push("Lokale Datei");
    if (j.kind === "download") parts.push("Nur herunterladen");
    parts.push(j.mode === "step" ? "Einzelschritt" : "Automatisch");
    return parts.join(" · ");
  }

  function switchTo(group) {
    if (sub) {
      try { sub.cleanup?.(); } catch (e) { console.error(e); }
      const old = sub.el;
      old.style.animation = "viewOut .2s ease both";
      setTimeout(() => old.remove(), 200);
    }
    ctx.actions();
    const el = h("div");
    el.style.animation = "viewIn .38s var(--ease) both";
    root.appendChild(el);
    sub = { group, el };
    if (group === "progress") Object.assign(sub, renderProgress(el, job));
    else if (group === "editor") sub.cleanup = mountEditor(el, job, ctx, { onConfirmed: () => refresh() });
    else if (group === "done") Object.assign(sub, renderDone(el, job));
    else Object.assign(sub, renderFailed(el, job));
  }

  // -------------------------------------------------------------- Fortschritt
  function renderProgress(el, j) {
    const card = h("div.card");
    const flow = FLOW[j.kind] || FLOW.auto;
    const tl = h("div.timeline");
    const pr = h("div.big-progress");
    const bar = h("div.progress.lg.running.grow", {}, h("i", { style: { width: "0%" } }));
    const pct = h("span.pct", {}, "0%");
    pr.append(bar, pct);
    const msg = h("p.muted", { style: { marginTop: "10px", minHeight: "21px" } });
    const cancelBtn = btn("Abbrechen", { icon: "x", kind: "danger", tip: "Auftrag abbrechen – bereits geladene Daten bleiben für einen erneuten Versuch erhalten" });
    cancelBtn.addEventListener("click", async () => {
      try { await api.post(`/api/jobs/${id}/cancel`); toast("Abbruch angefordert", "info"); } catch (e) { toastError(e); }
    });
    ctx.actions(cancelBtn);
    card.append(tl, pr, msg);
    const logBox = h("details.collapse", { style: { marginTop: "16px" } });
    logBox.innerHTML = `<summary>${icon("chevronRight")}Protokoll</summary><div class="collapse-body"><div class="log"></div></div>`;
    const logEl = logBox.querySelector(".log");
    el.append(card, logBox);

    function update(jj) {
      const curIdx = flow.indexOf(jj.step);
      tl.innerHTML = flow
        .map((s, i) => {
          const cls = jj.status === "queued" ? "" : i < curIdx ? "done" : i === curIdx ? "cur" : "";
          return `<div class="tl-step ${cls}"><div class="tl-dot">${icon(i < curIdx ? "check" : STEP_ICONS[s])}</div><span>${STEP_LABELS[s]}</span></div>`;
        })
        .join("");
      const p = Math.round((jj.progress || 0) * 100);
      bar.firstChild.style.width = p + "%";
      pct.textContent = p + "%";
      msg.textContent = jj.status === "queued" ? "Wartet auf freien Platz in der Warteschlange …" : jj.message || "";
      const atBottom = logEl.scrollTop + logEl.clientHeight >= logEl.scrollHeight - 10;
      logEl.textContent = (jj.log || []).join("\n");
      if (atBottom) logEl.scrollTop = logEl.scrollHeight;
    }
    update(j);
    return { update };
  }

  // -------------------------------------------------------------- Ergebnis
  function renderDone(el, j) {
    const outs = j.outputs || [];
    const folder = outs.length ? dirname(outs[0].path) : "";
    const head = h("div.card");
    head.innerHTML = `<div class="row" style="gap:18px"><div class="success-badge">${icon("check")}</div>
      <div class="grow"><h2 style="font-size:20px">${outs.length} Datei${outs.length === 1 ? "" : "en"} gespeichert</h2>
      <p class="muted mono ellipsis" style="font-size:12.5px">${esc(folder)}</p></div><div class="row wrap actions"></div></div>`;
    const acts = head.querySelector(".actions");
    if (folder) acts.append(btn("Ordner öffnen", { icon: "folderOpen", kind: "primary", tip: "Zielordner im Explorer öffnen", onClick: () => openPath(folder) }));
    acts.append(
      btn("Im Tag-Editor", { icon: "tag", tip: "Die erzeugten Dateien im Tag-Editor öffnen", onClick: () => { sessionStorage.setItem("tags-load", JSON.stringify(outs.map((o) => o.path))); go("tags"); } }),
      btn("Rückgängig", {
        icon: "undo",
        kind: "ghost",
        tip: "Erzeugte Dateien löschen und Schnittpunkte erneut bearbeiten (Original bleibt erhalten)",
        onClick: async () => {
          if (!(await confirmDialog("Rückgängig machen?", `Die ${outs.length} erzeugten Dateien werden gelöscht. Danach kannst du die Schnittpunkte im Editor anpassen und neu speichern.`, { danger: true, okLabel: "Dateien löschen" }))) return;
          try {
            const r = await api.post(`/api/jobs/${id}/undo`);
            toast(`${r.removed} Datei(en) gelöscht`, "ok");
            refresh();
          } catch (e) { toastError(e); }
        },
      })
    );
    ctx.actions(btn("Neuer Auftrag", { icon: "plus", kind: "primary", tip: "Zur Startseite", onClick: () => go("start") }));

    const grid = h("div.grid.cols-2", { style: { marginTop: "16px", alignItems: "start" } });
    const files = h("div.card");
    files.innerHTML = `<div class="card-title">${icon("music")}<h3>Erzeugte Dateien</h3></div>`;
    const list = h("div.file-list.stagger");
    for (const o of [...outs, ...(j.extra_outputs || [])]) {
      const it = h("div.file-item");
      it.innerHTML = `<div class="fi-icon">${icon(o.title === "Playlist" ? "queue" : o.title === "Cue-Sheet" ? "file" : "music")}</div>
        <div class="grow" style="min-width:0"><div class="ellipsis" style="font-weight:600">${esc(basename(o.path))}</div>
        <div class="faint" style="font-size:12px">${o.duration ? fmtTime(o.duration) : esc(o.title || "")}</div></div>`;
      const fa = h("div.fi-actions");
      fa.append(iconBtn("folderOpen", "Im Explorer anzeigen", () => openPath(o.path, true), "sm"));
      it.appendChild(fa);
      list.appendChild(it);
    }
    if (!outs.length) list.appendChild(h("p.muted", {}, "Es wurden keine Dateien gespeichert (alle übersprungen?)."));
    files.appendChild(list);

    const side = h("div.col");
    const info = h("div.card");
    info.innerHTML = `<div class="card-title">${icon("info")}<h3>Details</h3></div>
      <div class="field-grid" style="font-size:13px">
        <span class="muted">Album</span><span>${esc(j.album?.album || "–")}</span>
        <span class="muted">Albumkünstler</span><span>${esc(j.album?.albumartist || "–")}</span>
        <span class="muted">Jahr</span><span>${esc(j.album?.year || "–")}</span>
        <span class="muted">Trackliste</span><span>${esc(sourceLabel(j.tracklist_source))}</span>
        ${j.metadata_match?.id ? `<span class="muted">Musikdatenbank</span><span class="ellipsis" data-tip="${esc(j.metadata_match.url)}">${esc(j.metadata_match.artist)} – ${esc(j.metadata_match.title)}</span>` : ""}
        ${j.url ? `<span class="muted">Quelle</span><span class="ellipsis"><a href="#" data-tip="${esc(j.url)}">${esc(j.url)}</a></span>` : ""}
      </div>`;
    info.querySelector("a")?.addEventListener("click", (e) => e.preventDefault());
    side.appendChild(info);
    if (j.warnings?.length) {
      const w = h("div.card");
      w.innerHTML = `<div class="card-title">${icon("alert")}<h3>Hinweise</h3></div><div class="warn-list">${j.warnings.map((x) => `<div class="warn-item">${icon("alert")}<span>${esc(x)}</span></div>`).join("")}</div>`;
      side.appendChild(w);
    }
    side.appendChild(logDetails(j));
    grid.append(files, side);
    el.append(head, grid);
    return {};
  }

  // -------------------------------------------------------------- Fehler / Abbruch
  function renderFailed(el, j) {
    const cancelled = j.status === "cancelled";
    const card = h("div.card");
    card.innerHTML = `<div class="row" style="gap:18px;align-items:flex-start"><div class="error-badge">${icon(cancelled ? "x" : "alert")}</div>
      <div class="grow"><h2 style="font-size:19px">${cancelled ? "Auftrag abgebrochen" : esc(j.error || "Fehler")}</h2>
      <p class="muted" style="margin-top:4px">${cancelled ? "Bereits geladene Daten bleiben erhalten – ein erneuter Versuch setzt dort fort." : "Was du tun kannst: URL prüfen, später erneut versuchen oder yt-dlp in den Einstellungen aktualisieren."}</p>
      <div class="row wrap actions" style="margin-top:14px"></div></div></div>`;
    const acts = card.querySelector(".actions");
    acts.append(
      btn("Erneut versuchen", { icon: "refresh", kind: "primary", tip: "Auftrag neu starten (ohne erneuten Download, falls die Datei schon geladen ist)", onClick: async () => { try { await api.post(`/api/jobs/${id}/retry`); refresh(); } catch (e) { toastError(e); } } }),
      btn("Entfernen", { icon: "trash", kind: "danger", tip: "Auftrag und temporäre Dateien entfernen", onClick: async () => { try { await api.del(`/api/jobs/${id}`); go("queue"); } catch (e) { toastError(e); } } })
    );
    el.appendChild(card);
    if (j.error_detail) {
      const d = h("details.collapse", { style: { marginTop: "14px" } });
      d.innerHTML = `<summary>${icon("chevronRight")}Technische Details</summary><div class="collapse-body"><div class="log">${esc(j.error_detail)}</div></div>`;
      el.appendChild(d);
    }
    el.appendChild(h("div", { style: { marginTop: "14px" } }, logDetails(j)));
    return {};
  }

  function logDetails(j) {
    const d = h("details.collapse");
    d.innerHTML = `<summary>${icon("chevronRight")}Protokoll</summary><div class="collapse-body"><div class="log">${esc((j.log || []).join("\n"))}</div></div>`;
    return d;
  }

  async function openPath(path, select = false) {
    try { await api.post("/api/system/open", { path, select }); } catch (e) { toastError(e); }
  }

  refresh();
  return () => {
    alive = false;
    clearTimeout(timer);
    sub?.cleanup?.();
  };
}
