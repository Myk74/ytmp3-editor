// Warteschlange: alle Aufträge mit Status, Fortschritt und Aktionen.
import { api } from "../api.js";
import { go, store } from "../app.js";
import { btn, confirmDialog, emptyState, esc, h, icon, iconBtn, toast, toastError } from "../ui.js";
import { statusChip } from "./start.js";

export const title = "Warteschlange";
export const subtitle = "Aufträge laufen nacheinander – jeder mit eigenem Status und Protokoll";

const STEP_ORDER = ["probe", "download", "tracklist", "analyze", "review", "cut", "tag", "save"];

export function mount(root, ctx) {
  const list = h("div.job-list");
  root.appendChild(list);
  const cards = new Map();

  ctx.actions(
    btn("Neuer Auftrag", { icon: "plus", kind: "primary", tip: "Zur Startseite", onClick: () => go("start") }),
    btn("Erledigte entfernen", {
      icon: "trash",
      kind: "ghost",
      tip: "Fertige und abgebrochene Aufträge aus der Liste entfernen (temporäre Dateien werden gelöscht)",
      onClick: async () => {
        try {
          const r = await api.post("/api/jobs/clear-finished");
          toast(`${r.removed} Auftrag/Aufträge entfernt`, "ok");
        } catch (e) { toastError(e); }
      },
    })
  );

  function stepper(j) {
    const cur = STEP_ORDER.indexOf(j.step);
    const done = j.status === "done";
    return `<span class="stepper" data-tip="Schritt: ${esc(j.step_label || "")}">${STEP_ORDER.map((s, i) => `<i class="${done || i < cur ? "done" : i === cur && j.status === "running" ? "cur" : ""}"></i>`).join("")}</span>`;
  }

  function cardFor(j) {
    let c = cards.get(j.id);
    if (!c) {
      c = h("div.job-card", { onclick: (e) => { if (!e.target.closest("button")) go("job", j.id); } });
      c.style.animation = "rise .35s var(--ease) both";
      cards.set(j.id, c);
    }
    const kindIcon = j.kind === "split" ? "scissors" : j.kind === "download" ? "download" : "music";
    const thumb = j.has_cover ? `<img src="${api.url(`/api/jobs/${j.id}/cover`)}&v=${Math.round(j.updated)}" alt="">` : icon(kindIcon);
    const pct = Math.round((j.progress || 0) * 100);
    const running = j.status === "running";
    const sub = [statusChip(j)];
    if (j.channel) sub.push(`<span class="ellipsis">${esc(j.channel)}</span>`);
    if (j.track_count && j.status !== "running") sub.push(`<span>${j.track_count} Tracks</span>`);
    if (j.warning_count) sub.push(`<span class="chip warn" data-tip="Hinweise im Auftrag">${icon("alert")}${j.warning_count}</span>`);
    c.className = "job-card" + (running ? " running" : "");
    c.innerHTML = `<div class="jc-icon">${thumb}</div>
      <div class="grow" style="min-width:0">
        <div class="row"><div class="jc-title ellipsis grow">${esc(j.title || j.url)}</div>${stepper(j)}</div>
        <div class="jc-sub">${sub.join("")}<span class="ellipsis faint">${esc(j.status === "error" ? j.error : j.message || "")}</span></div>
        ${running || j.status === "queued" ? `<div class="progress ${running ? "running" : ""}"><i style="width:${pct}%"></i></div>` : ""}
      </div><div class="jc-actions"></div>`;
    const actions = c.querySelector(".jc-actions");
    if (j.status === "review") actions.append(btn("Prüfen", { size: "sm", kind: "primary", icon: "eye", tip: "Schnittpunkte im Editor prüfen", onClick: () => go("job", j.id) }));
    if (running || j.status === "queued")
      actions.append(iconBtn("x", "Abbrechen", async () => { try { await api.post(`/api/jobs/${j.id}/cancel`); } catch (e) { toastError(e); } }, "danger"));
    if (j.status === "error" || j.status === "cancelled")
      actions.append(iconBtn("refresh", "Wiederholen (ohne erneuten Download, falls möglich)", async () => { try { await api.post(`/api/jobs/${j.id}/retry`); } catch (e) { toastError(e); } }));
    if (j.status === "done") actions.append(iconBtn("folderOpen", "Zielordner öffnen", () => go("job", j.id)));
    actions.append(iconBtn("arrowRight", "Details öffnen", () => go("job", j.id)));
    if (!running)
      actions.append(
        iconBtn("trash", "Aus der Liste entfernen (temporäre Dateien werden gelöscht)", async () => {
          if (j.status === "review" && !(await confirmDialog("Auftrag entfernen?", "Die heruntergeladene Datei und die Schnittpunkte gehen verloren.", { danger: true, okLabel: "Entfernen" }))) return;
          try {
            await api.del(`/api/jobs/${j.id}`);
            c.style.transition = "all .3s var(--ease)";
            c.style.opacity = "0";
            c.style.transform = "translateX(30px)";
          } catch (e) { toastError(e); }
        }, "danger")
      );
    return c;
  }

  function render() {
    const jobs = store.jobs;
    if (!jobs.length) {
      list.innerHTML = "";
      cards.clear();
      list.appendChild(emptyState("queue", "Noch keine Aufträge", "Füge auf der Startseite eine URL ein oder schneide eine lokale Datei.", btn("Zur Startseite", { icon: "home", kind: "primary", onClick: () => go("start") })));
      return;
    }
    list.querySelector(".empty")?.remove();
    const ids = new Set(jobs.map((j) => j.id));
    for (const [id, el] of cards) if (!ids.has(id)) { el.remove(); cards.delete(id); }
    jobs.forEach((j, i) => {
      const hovered = cards.get(j.id)?.matches(":hover");
      const sig = JSON.stringify([j.status, j.step, Math.round(j.progress * 200), j.message, j.has_cover, j.warning_count, j.track_count, j.title]);
      let c = cards.get(j.id);
      if (!c || (c.dataset.sig !== sig && !(hovered && j.status === c.dataset.status))) {
        c = cardFor(j);
        c.dataset.sig = sig;
        c.dataset.status = j.status;
      }
      if (list.children[i] !== c) list.insertBefore(c, list.children[i] || null);
    });
  }
  render();
  return store.on(() => ctx.isCurrent() && render());
}
