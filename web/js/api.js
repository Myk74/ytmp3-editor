// Kleine Hülle um fetch – alle Aufrufe tragen das Sitzungs-Token.
const TOKEN = window.APP_TOKEN;

export class ApiError extends Error {
  constructor(message, detail = "", status = 0) {
    super(message);
    this.detail = detail;
    this.status = status;
  }
}

async function request(method, path, body) {
  const opts = { method, headers: { "X-App-Token": TOKEN } };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    throw new ApiError("Keine Verbindung zum Programmkern.", String(e));
  }
  const type = res.headers.get("content-type") || "";
  const data = type.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    if (res.status === 401) {
      throw new ApiError("Die Sitzung ist abgelaufen – bitte die Seite neu laden (F5).", "Das Programm wurde neu gestartet.", 401);
    }
    if (typeof data === "object" && data) {
      throw new ApiError(data.error || data.detail || "Unbekannter Fehler", data.detail && data.error ? data.detail : "", res.status);
    }
    throw new ApiError(String(data || res.statusText), "", res.status);
  }
  return data;
}

export const api = {
  get: (p) => request("GET", p),
  post: (p, b = {}) => request("POST", p, b),
  put: (p, b = {}) => request("PUT", p, b),
  del: (p) => request("DELETE", p),
  url: (p) => p + (p.includes("?") ? "&" : "?") + "t=" + encodeURIComponent(TOKEN),
};

// Native Dialoge: pywebview (Desktop-Fenster) oder Rückfall über den Python-Dienst
export async function pickFiles(kind = "audio", multiple = true) {
  if (window.pywebview?.api?.pick) {
    try {
      return (await window.pywebview.api.pick(kind, multiple)) || [];
    } catch (e) { /* Rückfall */ }
  }
  const r = await api.post("/api/dialog/open", { kind, multiple });
  return r.paths || [];
}

export async function pickFolder(initial) {
  // Im Docker-Container (und ohne nativen Dialog) wählt man den Ordner in der Oberfläche.
  if (window.APP_CONTAINER) return (await import("./folders.js")).browseFolder(initial);
  try {
    const r = await pickFiles("folder", false);
    return r[0] || null;
  } catch (e) {
    return (await import("./folders.js")).browseFolder(initial);
  }
}

export async function readClipboard() {
  try {
    if (navigator.clipboard?.readText) {
      const t = await navigator.clipboard.readText();
      if (t) return t;
    }
  } catch (e) { /* Rückfall */ }
  const r = await api.get("/api/clipboard");
  return r.text || "";
}

export async function writeClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (e) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    ta.remove();
    return ok;
  }
}
