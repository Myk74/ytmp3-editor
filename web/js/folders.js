// Ordnerauswahl in der Oberfläche – für den Docker-Container und überall dort, wo kein nativer Dialog verfügbar ist.
// Durchklicken wie im Explorer oder per Suche nach dem Ordnernamen (wie die Windows-Suche).
import { api, readClipboard } from "./api.js";
import { btn, esc, h, icon, modal, setLoading, toastError } from "./ui.js";

export function browseFolder(initial) {
  let current = null;
  let searching = false;
  const pathInp = h("input.input.mono", { placeholder: "Dieser PC – Laufwerk wählen oder Pfad eingeben (Enter)" });
  const up = btn("", { icon: "arrowLeft", size: "sm", kind: "ghost", tip: "Übergeordneter Ordner" });
  up.addEventListener("click", () => current && current.parent != null && load(current.parent));
  pathInp.addEventListener("keydown", (e) => e.key === "Enter" && load(pathInp.value.trim()));
  const paste = btn("", { icon: "clipboard", size: "sm", kind: "ghost", tip: "Pfad aus der Zwischenablage einfügen (z. B. im Explorer: Rechtsklick → „Als Pfad kopieren“)" });
  paste.addEventListener("click", async () => {
    let t = "";
    try { t = (await readClipboard()).trim().replace(/^"|"$/g, ""); } catch (e) { /* nicht erlaubt */ }
    if (!t) return toastError(new Error("Die Zwischenablage enthält keinen Pfad."));
    load(t);
  });

  const searchInp = h("input.input", { placeholder: "Ordner suchen, z. B. „Audio“ oder „Deep House“" });
  const searchBtn = btn("Suchen", { icon: "search", size: "sm", tip: "Ordner mit diesem Namen suchen (im aktuellen Ordner und darunter)" });
  const scope = h("span.faint", { style: { fontSize: "12px" } });
  searchInp.addEventListener("keydown", (e) => e.key === "Enter" && search());
  searchBtn.addEventListener("click", search);

  const roots = h("div.row.wrap", { style: { gap: "6px", marginTop: "10px" } });
  const info = h("div.faint", { style: { fontSize: "12.5px", margin: "10px 0 6px" } });
  const list = h("div.folder-list");
  const body = h("div", {},
    h("div.row", { style: { flexWrap: "nowrap" } }, up, h("div.grow", {}, pathInp), paste),
    h("div.row", { style: { flexWrap: "nowrap", marginTop: "10px" } }, h("div.grow", { html: "" }, searchInp), searchBtn),
    h("div", { style: { marginTop: "4px" } }, scope),
    roots, info, list);

  function label() { return current ? (current.path || "Dieser PC") : "Dieser PC"; }

  async function load(path) {
    try {
      current = await api.get("/api/fs/list?path=" + encodeURIComponent(path || ""));
    } catch (e) {
      toastError(e);
      if (!current) info.innerHTML = `<span style="color:var(--err)">${esc(e.message)}</span>`;
      return;
    }
    pathInp.value = current.path;
    up.disabled = current.parent === null || current.parent === undefined;
    scope.textContent = `Suche in: ${label()}`;
    roots.innerHTML = "";
    for (const r of current.roots) {
      const c = h("button.chip-btn", { type: "button" }, r.name);
      c.addEventListener("click", () => load(r.path));
      roots.appendChild(c);
    }
    info.innerHTML = `${current.dirs.length} Unterordner · <b>${current.audio_files}</b> Audiodatei(en) direkt in diesem Ordner`;
    list.innerHTML = "";
    if (!current.dirs.length) list.appendChild(h("div.faint", { style: { padding: "14px" } }, "Keine Unterordner."));
    for (const d of current.dirs) {
      const row = h("button.folder-item", { type: "button" });
      row.innerHTML = `${icon("folder")}<span>${esc(d.name)}</span>`;
      row.addEventListener("click", () => load(d.path));
      list.appendChild(row);
    }
  }

  async function search() {
    const q = searchInp.value.trim();
    if (!q || searching) return;
    searching = true;
    setLoading(searchBtn, true);
    info.textContent = `Suche „${q}“ in ${label()} …`;
    list.innerHTML = "";
    try {
      const r = await api.get(`/api/fs/search?q=${encodeURIComponent(q)}&path=${encodeURIComponent(current?.path || "")}`);
      info.innerHTML = r.results.length
        ? `<b>${r.results.length}</b> Ordner gefunden${r.truncated ? " (nur die ersten)" : ""}${r.timed_out ? " – Suche nach 8 s beendet; für mehr Treffer zuerst ein Laufwerk öffnen" : ""} · zum Öffnen anklicken`
        : `Kein Ordner „${esc(q)}“ gefunden${r.timed_out ? " (Suche nach 8 s beendet – zuerst ein Laufwerk öffnen und erneut suchen)" : ""}.`;
      for (const d of r.results) {
        const row = h("button.folder-item", { type: "button" });
        row.innerHTML = `${icon("folder")}<span><b>${esc(d.name)}</b><span class="faint mono" style="font-size:11.5px;margin-left:8px">${esc(d.parent || "")}</span></span>`;
        row.addEventListener("click", () => load(d.path));
        list.appendChild(row);
      }
    } catch (e) {
      toastError(e);
      info.textContent = "";
    } finally {
      searching = false;
      setLoading(searchBtn, false);
    }
  }

  const m = modal({
    title: "Ordner wählen",
    icon: "folderOpen",
    wide: true,
    body,
    actions: [
      { label: "Abbrechen", kind: "ghost", value: null },
      { label: "Diesen Ordner wählen", kind: "primary", icon: "check", close: false, onClick: (close) => { if (!current?.path) { toastError(new Error("Bitte zuerst ein Laufwerk bzw. einen Ordner öffnen.")); return false; } close(current.path); } },
    ],
  });
  load(initial || "");
  return m.promise.then((v) => (typeof v === "string" ? v : null));
}
