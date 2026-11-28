// Tag-Editor: mehrere Dateien, Mehrfachbearbeitung, Cover, Rückgängig.
import { api, pickFiles, pickFolder } from "../api.js";
import { store } from "../app.js";
import { btn, emptyState, esc, h, icon, iconBtn, setLoading, toast, toastError } from "../ui.js";

export const title = "Tag-Editor";
export const subtitle = "Tags mehrerer Dateien gleichzeitig bearbeiten – markierte Zeilen erhalten denselben Wert";

const COLS = [
  ["title", "Titel"],
  ["artist", "Interpret"],
  ["album", "Album"],
  ["track", "Nr."],
  ["year", "Jahr"],
  ["genre", "Genre"],
];
const FIELDS = [
  ["title", "Titel"], ["artist", "Interpret"], ["album", "Album"], ["albumartist", "Albuminterpret"],
  ["track", "Tracknummer"], ["disc", "Disc"], ["year", "Jahr"], ["genre", "Genre"],
  ["composer", "Komponist"], ["bpm", "BPM"], ["comment", "Kommentar"], ["url", "Quell-URL"],
];

let items = []; // bleibt beim Seitenwechsel erhalten
let selection = new Set();

export function mount(root, ctx) {
  let last = -1;
  const saveBtn = btn("Speichern", { icon: "save", kind: "primary", tip: "Geänderte Tags in die Dateien schreiben", kbd: "Strg+S" });
  const undoBtn = btn("Rückgängig", { icon: "undo", kind: "ghost", tip: "Letzte gespeicherte Tag-Änderung zurücknehmen" });
  ctx.actions(
    btn("Dateien", { icon: "plus", tip: "Audiodateien hinzufügen (MP3, M4A, Opus, FLAC)", onClick: addFiles }),
    btn("Ordner", { icon: "folder", tip: "Alle Audiodateien eines Ordners hinzufügen", onClick: addFolder }),
    undoBtn,
    saveBtn,
  );
  saveBtn.addEventListener("click", save);
  undoBtn.addEventListener("click", undo);

  const layout = h("div.tags-layout");
  const left = h("div");
  const panel = h("div.card", { style: { position: "sticky", top: "0" } });
  layout.append(left, panel);
  root.appendChild(layout);

  async function load(paths, replace = false) {
    paths = paths.filter((p) => replace || !items.some((it) => it.path === p));
    if (!paths.length) return;
    try {
      const r = await api.post("/api/tags/read", { paths });
      const fresh = r.items.map((it) => ({ ...it, orig: { ...(it.tags || {}) }, tags: { ...(it.tags || {}) }, cover: "keep", dirty: false }));
      if (replace) items = fresh;
      else items.push(...fresh);
      const bad = fresh.filter((f) => !f.ok);
      if (bad.length) toast(`${bad.length} Datei(en) nicht lesbar`, "warn", { detail: bad[0].error });
      undoBtn.disabled = !r.undo_available;
      render();
    } catch (e) { toastError(e); }
  }

  async function addFiles() {
    const paths = await pickFiles("tag", true);
    if (paths.length) load(paths);
  }
  async function addFolder() {
    const folder = await pickFolder();
    if (!folder) return;
    try {
      const r = await api.post("/api/files/scan", { folder, recursive: true });
      if (!r.paths.length) return toast("Keine Audiodateien im Ordner gefunden", "warn");
      load(r.paths);
    } catch (e) { toastError(e); }
  }

  function render() {
    renderTable();
    renderPanel();
    const dirty = items.filter((i) => i.dirty).length;
    saveBtn.disabled = !dirty;
    saveBtn.querySelector("span").textContent = dirty ? `Speichern (${dirty})` : "Speichern";
  }

  function renderTable() {
    left.innerHTML = "";
    if (!items.length) {
      const dz = h("div.dropzone");
      dz.appendChild(emptyState("tag", "Keine Dateien geladen", "Füge Audiodateien oder einen ganzen Ordner hinzu.", h("div.row", { style: { justifyContent: "center" } },
        btn("Dateien wählen", { icon: "plus", kind: "primary", onClick: addFiles }),
        btn("Ordner wählen", { icon: "folder", onClick: addFolder }))));
      left.appendChild(dz);
      return;
    }
    const head = h("div.row.between", { style: { marginBottom: "10px" } });
    head.innerHTML = `<span class="chip accent">${icon("music")}${items.length} Dateien · ${selection.size} markiert</span>`;
    head.appendChild(h("div.row", {},
      btn("Alle", { size: "sm", kind: "ghost", icon: "check", tip: "Alle markieren (Strg+A)", onClick: () => { selection = new Set(items.map((_, i) => i)); render(); } }),
      btn("Liste leeren", { size: "sm", kind: "ghost", icon: "x", tip: "Liste leeren (Dateien bleiben unverändert)", onClick: () => { items = []; selection.clear(); render(); } })));
    left.appendChild(head);
    const wrap = h("div.table-wrap.tags-table-wrap");
    const t = h("table.table");
    t.innerHTML = `<thead><tr><th></th><th>Datei</th>${COLS.map(([, l]) => `<th>${l}</th>`).join("")}<th></th></tr></thead>`;
    const tb = h("tbody");
    items.forEach((it, i) => {
      const tr = h("tr");
      if (selection.has(i)) tr.classList.add("selected");
      if (it.dirty) tr.classList.add("dirty");
      const cb = h("input.check", { type: "checkbox", checked: selection.has(i) });
      cb.addEventListener("click", (e) => { e.stopPropagation(); toggleSel(i, { ctrlKey: true, shiftKey: e.shiftKey }); });
      tr.appendChild(h("td", {}, cb));
      tr.appendChild(h("td", { "data-tip": it.path }, it.ok ? it.name : `⚠ ${it.name}`));
      for (const [k] of COLS) tr.appendChild(h("td", {}, it.tags?.[k] || ""));
      tr.appendChild(h("td", {}, iconBtn("x", "Aus der Liste entfernen", (e) => { e.stopPropagation(); items.splice(i, 1); selection = new Set(); render(); }, "sm")));
      tr.addEventListener("click", (e) => toggleSel(i, e));
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    wrap.appendChild(t);
    left.appendChild(wrap);
  }

  function toggleSel(i, e) {
    if (e.shiftKey && last >= 0) {
      const [a, b] = [Math.min(last, i), Math.max(last, i)];
      if (!e.ctrlKey) selection.clear();
      for (let k = a; k <= b; k++) selection.add(k);
    } else if (e.ctrlKey || e.metaKey) {
      selection.has(i) ? selection.delete(i) : selection.add(i);
      last = i;
    } else {
      selection = new Set([i]);
      last = i;
    }
    render();
  }

  function selected() {
    return [...selection].sort((a, b) => a - b).map((i) => items[i]).filter((it) => it && it.ok);
  }

  function renderPanel() {
    panel.innerHTML = "";
    const sel = selected();
    panel.appendChild(h("div.card-title", { html: `${icon("edit")}<h3>${sel.length ? `${sel.length} Datei${sel.length > 1 ? "en" : ""} bearbeiten` : "Keine Auswahl"}</h3>` }));
    if (!sel.length) {
      panel.appendChild(h("p.muted", { style: { fontSize: "13px" } }, "Markiere eine oder mehrere Zeilen (Strg/Shift + Klick). Ein eingegebener Wert gilt für alle markierten Dateien."));
      return;
    }
    // Cover
    const coverBox = h("div", { style: { display: "flex", gap: "12px", alignItems: "center", marginBottom: "14px" } });
    const first = sel[0];
    const img = h("div", { style: { width: "84px", height: "84px", borderRadius: "12px", overflow: "hidden", background: "var(--surface-3)", display: "grid", placeItems: "center", flex: "none" } });
    if (first.cover && typeof first.cover === "object") img.innerHTML = `<span class="chip accent">${icon("image")}neu</span>`;
    else if (first.cover === "remove" || !first.has_cover) img.innerHTML = icon("image");
    else img.appendChild(h("img", { src: api.url(`/api/tags/cover?path=${encodeURIComponent(first.path)}`) + "&v=" + Date.now(), style: { width: "100%", height: "100%", objectFit: "cover" } }));
    coverBox.append(img, h("div.col", { style: { gap: "6px" } },
      btn("Cover setzen", { size: "sm", icon: "image", tip: "Bild für alle markierten Dateien setzen (wird quadratisch zugeschnitten)", onClick: async () => {
        const f = await pickFiles("image", false);
        if (!f.length) return;
        sel.forEach((it) => { it.cover = { file: f[0] }; it.dirty = true; });
        render();
      } }),
      btn("Cover entfernen", { size: "sm", icon: "trash", kind: "ghost", tip: "Cover aus allen markierten Dateien entfernen", onClick: () => { sel.forEach((it) => { it.cover = "remove"; it.dirty = true; }); render(); } })));
    panel.appendChild(coverBox);

    for (const [key, label] of FIELDS) {
      const vals = new Set(sel.map((it) => it.tags?.[key] || ""));
      const mixed = vals.size > 1;
      const value = mixed ? "" : [...vals][0];
      const changed = sel.some((it) => (it.tags?.[key] || "") !== (it.orig?.[key] || ""));
      const cleared = changed && !mixed && !value;
      const inp = h(`input.input${mixed ? ".mixed" : ""}${changed ? ".changed" : ""}`, {
        value,
        placeholder: cleared ? "‹wird gelöscht›" : mixed ? "‹verschiedene Werte›" : "",
        "data-tip": changed ? "Geändert – wird beim Speichern geschrieben" : undefined,
      });
      inp.addEventListener("change", () => {
        apply(sel, key, inp.value);
        inp.classList.add("changed");
        inp.classList.toggle("mixed", false);
        renderTable();
        updateSave();
      });
      const hasValue = sel.some((it) => it.tags?.[key]);
      const clear = iconBtn("x", sel.length > 1 ? `${label} bei allen ${sel.length} markierten Dateien leeren` : `${label} leeren`, () => {
        apply(sel, key, "");
        render();
      }, "sm");
      clear.disabled = !hasValue;
      const revert = changed ? iconBtn("undo", "Ursprüngliche Werte wiederherstellen", () => {
        sel.forEach((it) => { it.tags[key] = it.orig?.[key] || ""; markDirty(it); });
        render();
      }, "sm") : null;
      panel.appendChild(h("div.field", { style: { marginBottom: "8px" } },
        h("label", {}, label),
        h("div.row", { style: { flexWrap: "nowrap", gap: "4px" } }, h("div.grow", {}, inp), revert, clear)));
    }

    const tools = h("div.row.wrap", { style: { marginTop: "12px", gap: "6px" } });
    tools.append(
      btn("Bereinigen", { size: "sm", icon: "wand", tip: "Bereinigungsregeln auf Titel, Interpret und Album anwenden", onClick: () => transform("cleanup") }),
      btn("Aufteilen", { size: "sm", icon: "split", tip: "„Künstler – Titel“ aus dem Titel in zwei Felder aufteilen", onClick: () => transform("split") }),
      btn("Title Case", { size: "sm", icon: "text", tip: "Groß-/Kleinschreibung: Jedes Wort groß", onClick: () => transform("case", "title") }),
      btn("Nummerieren", { size: "sm", icon: "queue", tip: "Tracknummern 1/n … n/n in Reihenfolge der Markierung vergeben", onClick: numberTracks }),
    );
    panel.appendChild(tools);
  }

  function markDirty(it) {
    it.dirty = JSON.stringify(it.tags) !== JSON.stringify(it.orig) || it.cover !== "keep";
  }

  function apply(sel, key, value) {
    sel.forEach((it) => { it.tags[key] = value; markDirty(it); });
  }

  function updateSave() {
    const dirty = items.filter((i) => i.dirty).length;
    saveBtn.disabled = !dirty;
    saveBtn.querySelector("span").textContent = dirty ? `Speichern (${dirty})` : "Speichern";
  }

  async function transform(op, caseMode) {
    const sel = selected();
    try {
      if (op === "split") {
        const r = await api.post("/api/text/transform", { op, texts: sel.map((it) => it.tags.title || "") });
        r.results.forEach(([artist, t], i) => { if (artist) { sel[i].tags.artist = artist; sel[i].tags.title = t; sel[i].dirty = true; } });
      } else {
        for (const key of ["title", "artist", "album"]) {
          const r = await api.post("/api/text/transform", { op, texts: sel.map((it) => it.tags[key] || ""), case_mode: caseMode });
          r.results.forEach((v, i) => { if (v !== (sel[i].tags[key] || "")) { sel[i].tags[key] = v; sel[i].dirty = true; } });
        }
      }
      render();
    } catch (e) { toastError(e); }
  }

  function numberTracks() {
    const sel = selected();
    sel.forEach((it, i) => { it.tags.track = `${i + 1}/${sel.length}`; it.dirty = true; });
    render();
  }

  async function save() {
    const dirty = items.filter((i) => i.dirty && i.ok);
    if (!dirty.length) return;
    setLoading(saveBtn, true);
    try {
      const payload = dirty.map((it) => {
        const changed = {};
        for (const [k] of FIELDS) if ((it.tags[k] || "") !== (it.orig[k] || "")) changed[k] = it.tags[k] || "";
        return { path: it.path, tags: changed, cover: it.cover };
      });
      const r = await api.post("/api/tags/write", { items: payload });
      if (r.errors.length) toast(`${r.errors.length} Datei(en) nicht gespeichert`, "err", { detail: r.errors[0].error });
      toast(`${r.written} Datei(en) gespeichert`, "ok", { actions: [{ label: "Rückgängig", icon: "undo", onClick: undo }] });
      await reload(dirty.map((d) => d.path));
    } catch (e) {
      toastError(e);
    } finally {
      setLoading(saveBtn, false);
      render();
    }
  }

  async function reload(paths) {
    const r = await api.post("/api/tags/read", { paths });
    for (const fresh of r.items) {
      const it = items.find((x) => x.path === fresh.path);
      if (it) Object.assign(it, fresh, { orig: { ...(fresh.tags || {}) }, tags: { ...(fresh.tags || {}) }, cover: "keep", dirty: false });
    }
    undoBtn.disabled = !r.undo_available;
  }

  async function undo() {
    try {
      const r = await api.post("/api/tags/undo");
      toast(`${r.restored} Datei(en) wiederhergestellt`, "ok");
      await reload(items.map((i) => i.path));
      render();
    } catch (e) { toastError(e); }
  }

  function onKey(e) {
    if (document.querySelector(".modal-backdrop")) return;
    const typing = e.target.closest?.("input, textarea, select");
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
    else if (!typing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") { e.preventDefault(); selection = new Set(items.map((_, i) => i)); render(); }
  }
  document.addEventListener("keydown", onKey);

  undoBtn.disabled = true;
  const pending = sessionStorage.getItem("tags-load");
  if (pending) {
    sessionStorage.removeItem("tags-load");
    selection = new Set();
    load(JSON.parse(pending), true).then(() => { selection = new Set(items.map((_, i) => i)); render(); });
  } else {
    render();
  }
  return () => document.removeEventListener("keydown", onKey);
}
