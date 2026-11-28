// Verlauf: bereits verarbeitete URLs (Duplikaterkennung).
import { api } from "../api.js";
import { go } from "../app.js";
import { btn, confirmDialog, emptyState, esc, fmtDate, h, icon, iconBtn, toast, toastError } from "../ui.js";

export const title = "Verlauf";
export const subtitle = "Bereits verarbeitete URLs – eine erneute Verarbeitung wird beim Start gemeldet";

export function mount(root, ctx) {
  const list = h("div.col.stagger");
  root.appendChild(list);
  ctx.actions(
    btn("Verlauf leeren", {
      icon: "trash",
      kind: "ghost",
      tip: "Alle Einträge löschen (erzeugte Dateien bleiben erhalten)",
      onClick: async () => {
        if (!(await confirmDialog("Verlauf leeren?", "Alle Einträge werden gelöscht. Die gespeicherten Dateien bleiben erhalten.", { danger: true, okLabel: "Leeren" }))) return;
        try { await api.del("/api/history"); load(); toast("Verlauf geleert", "ok"); } catch (e) { toastError(e); }
      },
    })
  );

  async function load() {
    list.innerHTML = "";
    let items = [];
    try { items = (await api.get("/api/history")).items; } catch (e) { toastError(e); }
    if (!items.length) {
      list.appendChild(emptyState("history", "Noch nichts verarbeitet", "Abgeschlossene Aufträge mit URL erscheinen hier."));
      return;
    }
    items.forEach((it, idx) => {
      const row = h("div.history-item");
      row.innerHTML = `<div style="min-width:0"><div class="ellipsis" style="font-weight:600">${esc(it.title || it.url)}</div>
        <div class="faint ellipsis" style="font-size:12px">${fmtDate(it.date)} · ${it.files} Datei(en) · <span class="mono">${esc(it.url)}</span></div></div>`;
      const acts = h("div.hi-actions");
      [
        iconBtn("refresh", "Erneut verarbeiten", async () => {
          try { const r = await api.post("/api/jobs", { kind: "auto", url: it.url }); go("job", r.ids[0]); } catch (e) { toastError(e); }
        }),
        it.folder ? iconBtn("folderOpen", "Zielordner öffnen", async () => { try { await api.post("/api/system/open", { path: it.folder }); } catch (e) { toastError(e); } }) : null,
        iconBtn("copy", "URL kopieren", async () => { await navigator.clipboard?.writeText(it.url).catch(() => {}); toast("URL kopiert", "ok"); }),
        iconBtn("trash", "Eintrag löschen", async () => { try { await api.del(`/api/history/${idx}`); load(); } catch (e) { toastError(e); } }, "danger"),
      ].filter(Boolean).forEach((b) => acts.appendChild(b));
      row.appendChild(acts);
      list.appendChild(row);
    });
  }
  load();
}
