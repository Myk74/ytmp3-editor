// Wellenform-Editor auf <canvas>: Übersicht + Zoomansicht, verschiebbare Schnittmarken.
import { fmtTime } from "./ui.js";

const MIN_GAP = 0.5;

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export class Waveform {
  /**
   * opts: onMove(i, t) während Ziehen, onCommit(i, t) nach Ziehen, onSeek(t), onAdd(t), onSelect(i)
   * Marken: [{t, kind: "start" | "end", conf, label}]
   */
  constructor(root, opts = {}) {
    this.root = root;
    this.opts = opts;
    this.threshold = opts.threshold ?? 80;
    root.classList.add("wf");
    root.innerHTML = `
      <div class="wf-overview"><canvas></canvas><div class="wf-viewport" data-tip="Ansichtsbereich – ziehen zum Verschieben"></div></div>
      <div class="wf-main"><canvas></canvas><div class="wf-hover"></div></div>`;
    this.ovEl = root.querySelector(".wf-overview");
    this.ovCanvas = this.ovEl.querySelector("canvas");
    this.vpEl = root.querySelector(".wf-viewport");
    this.mainEl = root.querySelector(".wf-main");
    this.canvas = this.mainEl.querySelector("canvas");
    this.hoverEl = root.querySelector(".wf-hover");
    this.duration = 1;
    this.levels = [];
    this.rate = 31.25;
    this.view = { start: 0, span: 60 };
    this.markers = [];
    this.selected = -1;
    this.playhead = 0;
    this.silences = [];
    this.hoverX = null;
    this._raf = 0;
    this._bind();
    this._ro = new ResizeObserver(() => this.resize());
    this._ro.observe(this.mainEl);
    this._ro.observe(this.ovEl);
  }

  destroy() {
    this._ro.disconnect();
    cancelAnimationFrame(this._raf);
    window.removeEventListener("pointermove", this._onWinMove);
    window.removeEventListener("pointerup", this._onWinUp);
    window.removeEventListener("pointercancel", this._onWinUp);
  }

  setData({ peaks, rate, duration, silences }) {
    const bin = atob(peaks);
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    this.rate = rate;
    this.duration = Math.max(duration, 0.1);
    this.silences = silences || [];
    // Mipmaps (Maximum je 2er-Gruppe) für schnelles Zeichnen in jeder Zoomstufe
    this.levels = [arr];
    let cur = arr;
    while (cur.length > 64) {
      const next = new Uint8Array(Math.ceil(cur.length / 2));
      for (let i = 0; i < next.length; i++) next[i] = Math.max(cur[2 * i], cur[2 * i + 1] || 0);
      this.levels.push(next);
      cur = next;
    }
    this.fit();
  }

  setMarkers(markers) {
    this.markers = markers;
    if (this.selected >= markers.length) this.selected = markers.length - 1;
    this.draw();
  }

  setPlayhead(t) {
    this.playhead = t;
    this.draw();
  }

  select(i, reveal = true) {
    this.selected = i;
    if (reveal && i >= 0 && this.markers[i]) this.ensureVisible(this.markers[i].t);
    this.draw();
  }

  // ---------------------------------------------------------------- Ansicht
  get width() { return this.mainEl.clientWidth || 1; }
  tToX(t) { return ((t - this.view.start) / this.view.span) * this.width; }
  xToT(x) { return this.view.start + (x / this.width) * this.view.span; }

  clampView() {
    const minSpan = 2;
    this.view.span = Math.min(Math.max(this.view.span, minSpan), this.duration);
    this.view.start = Math.min(Math.max(this.view.start, 0), Math.max(0, this.duration - this.view.span));
  }

  fit() {
    this.view = { start: 0, span: this.duration };
    this.draw();
  }

  zoom(factor, anchorT = null) {
    const a = anchorT ?? (this.selected >= 0 && this.markers[this.selected] ? this.markers[this.selected].t : this.view.start + this.view.span / 2);
    const rel = (a - this.view.start) / this.view.span;
    this.view.span = this.view.span / factor;
    this.clampView();
    this.view.start = a - rel * this.view.span;
    this.clampView();
    this.draw();
  }

  zoomTo(t, span) {
    this.view.span = span;
    this.view.start = t - span / 2;
    this.clampView();
    this.draw();
  }

  ensureVisible(t, follow = false) {
    const margin = this.view.span * 0.08;
    if (t < this.view.start + margin || t > this.view.start + this.view.span - margin) {
      this.view.start = follow ? t - this.view.span * 0.1 : t - this.view.span / 2;
      this.clampView();
    }
  }

  resize() {
    const dpr = window.devicePixelRatio || 1;
    for (const [c, el] of [[this.canvas, this.mainEl], [this.ovCanvas, this.ovEl]]) {
      c.width = Math.max(1, Math.floor(el.clientWidth * dpr));
      c.height = Math.max(1, Math.floor(el.clientHeight * dpr));
    }
    this.draw();
  }

  draw() {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => {
      this._raf = 0;
      this._drawMain();
      this._drawOverview();
    });
  }

  _peakAt(level, i0, i1) {
    const arr = this.levels[level];
    let m = 0;
    const a = Math.max(0, i0 | 0), b = Math.min(arr.length, Math.max(a + 1, Math.ceil(i1)));
    for (let i = a; i < b; i++) if (arr[i] > m) m = arr[i];
    return m / 255;
  }

  _drawWave(ctx, W, H, start, span, colors, playedT) {
    if (!this.levels.length) return;
    const samplesPerPx = (span * this.rate) / W;
    const level = Math.max(0, Math.min(this.levels.length - 1, Math.floor(Math.log2(Math.max(1, samplesPerPx)))));
    const scale = 2 ** level;
    const mid = H / 2;
    const playedX = playedT != null ? ((playedT - start) / span) * W : -1;
    const step = Math.max(1, Math.round((window.devicePixelRatio || 1)));
    for (const pass of [0, 1]) {
      ctx.fillStyle = pass === 0 ? colors.wave : colors.played;
      for (let x = 0; x < W; x += step) {
        const played = x < playedX;
        if ((pass === 1) !== played) continue;
        const t0 = start + (x / W) * span;
        const t1 = start + ((x + step) / W) * span;
        const a = this._peakAt(level, (t0 * this.rate) / scale, (t1 * this.rate) / scale);
        const amp = Math.max(1, Math.sqrt(a) * H * 0.46);
        ctx.fillRect(x, mid - amp, step, amp * 2);
      }
    }
  }

  _drawMain() {
    const c = this.canvas;
    const ctx = c.getContext("2d");
    const dpr = window.devicePixelRatio || 1;
    const W = c.width, H = c.height;
    const { start, span } = this.view;
    const X = (t) => ((t - start) / span) * W;
    ctx.clearRect(0, 0, W, H);

    const accent = css("--accent") || "#7c5cff";
    const colors = { wave: css("--wave") || "#4a5374", played: css("--wave-played") || "#8d77ff" };
    const starts = this.markers.filter((m) => m.kind === "start").map((m) => m.t);
    const endM = this.markers.find((m) => m.kind === "end");
    const endT = endM ? endM.t : this.duration;

    // Bereiche außerhalb (werden verworfen)
    ctx.fillStyle = "rgba(0,0,0,.28)";
    if (starts.length && starts[0] > start) ctx.fillRect(0, 0, Math.max(0, X(starts[0])), H);
    if (endT < start + span) ctx.fillRect(Math.max(0, X(endT)), 0, W, H);
    // Tracks abwechselnd einfärben
    for (let i = 0; i < starts.length; i++) {
      const a = X(starts[i]), b = X(i + 1 < starts.length ? starts[i + 1] : endT);
      if (b < 0 || a > W) continue;
      ctx.fillStyle = i % 2 ? "rgba(124,92,255,.07)" : "rgba(34,211,238,.045)";
      ctx.fillRect(a, 0, b - a, H);
    }
    // Stille
    ctx.fillStyle = "rgba(148,163,184,.13)";
    for (const s of this.silences) {
      const a = X(s.start), b = X(s.end);
      if (b < 0 || a > W) continue;
      ctx.fillRect(a, 0, Math.max(1, b - a), H);
    }
    // Zeitachse
    const tickTarget = 110 * dpr;
    const raw = (span / W) * tickTarget;
    const steps = [0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
    const stepT = steps.find((s) => s >= raw) || 3600;
    ctx.fillStyle = css("--text-faint") || "#6c7389";
    ctx.font = `${10.5 * dpr}px ${css("--mono") || "monospace"}`;
    ctx.textBaseline = "top";
    for (let t = Math.ceil(start / stepT) * stepT; t <= start + span; t += stepT) {
      const x = X(t);
      ctx.fillRect(x, H - 6 * dpr, 1, 6 * dpr);
      ctx.fillText(fmtTime(t, stepT < 1), x + 3 * dpr, H - 16 * dpr);
    }
    // Wellenform
    this._drawWave(ctx, W, H - 18 * dpr, start, span, colors, this.playhead);

    // Marken
    let trackNo = 0;
    this.markers.forEach((m, i) => {
      const x = X(m.t);
      if (m.kind === "start") trackNo++;
      if (x < -40 || x > W + 40) return;
      const sel = i === this.selected;
      let col = m.kind === "end" ? "#ef4444" : m.conf >= this.threshold ? "#22c55e" : m.conf >= this.threshold - 25 ? "#f59e0b" : "#ef4444";
      if (m.kind === "start" && m.reason === "start") col = accent;
      ctx.fillStyle = col;
      ctx.globalAlpha = sel ? 1 : 0.85;
      ctx.fillRect(Math.round(x - (sel ? 1.5 : 1) * dpr), 0, (sel ? 3 : 2) * dpr, H);
      // Fähnchen
      const label = m.kind === "end" ? "Ende" : String(trackNo);
      ctx.font = `600 ${11 * dpr}px ${css("--font") || "sans-serif"}`;
      const tw = ctx.measureText(label).width + 12 * dpr;
      const fh = 18 * dpr;
      const fx = m.kind === "end" ? x - tw : x;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(fx, 0, tw, fh, [0, 0, 6 * dpr, m.kind === "end" ? 6 * dpr : 0]);
      else ctx.rect(fx, 0, tw, fh);
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.fillStyle = "#fff";
      ctx.textBaseline = "middle";
      ctx.fillText(label, fx + 6 * dpr, fh / 2 + 0.5);
      if (sel) {
        ctx.strokeStyle = "#fff";
        ctx.lineWidth = 1.5 * dpr;
        ctx.strokeRect(fx + 0.5, 0.5, tw - 1, fh - 1);
        ctx.fillStyle = col;
        ctx.globalAlpha = 0.18;
        ctx.fillRect(x - 6 * dpr, 0, 12 * dpr, H);
        ctx.globalAlpha = 1;
      }
    });

    // Abspielposition
    const px = X(this.playhead);
    if (px >= 0 && px <= W) {
      ctx.fillStyle = css("--text") || "#fff";
      ctx.fillRect(Math.round(px), 0, 1.5 * dpr, H);
      ctx.beginPath();
      ctx.moveTo(px - 5 * dpr, H);
      ctx.lineTo(px + 5 * dpr, H);
      ctx.lineTo(px, H - 7 * dpr);
      ctx.fill();
    }
    // Hover-Linie
    if (this.hoverX != null) {
      ctx.fillStyle = "rgba(255,255,255,.35)";
      ctx.fillRect(Math.round(this.hoverX * dpr), 0, 1, H);
    }
  }

  _drawOverview() {
    const c = this.ovCanvas;
    const ctx = c.getContext("2d");
    const W = c.width, H = c.height;
    ctx.clearRect(0, 0, W, H);
    const colors = { wave: css("--wave") || "#4a5374", played: css("--wave-played") || "#8d77ff" };
    this._drawWave(ctx, W, H, 0, this.duration, colors, this.playhead);
    for (const m of this.markers) {
      const x = (m.t / this.duration) * W;
      ctx.fillStyle = m.kind === "end" ? "#ef4444" : m.conf >= this.threshold ? "#22c55e" : "#f59e0b";
      ctx.fillRect(x, 0, Math.max(1, (window.devicePixelRatio || 1)), H);
    }
    const w = this.ovEl.clientWidth;
    this.vpEl.style.left = (this.view.start / this.duration) * w + "px";
    this.vpEl.style.width = Math.max(6, (this.view.span / this.duration) * w) + "px";
  }

  // ---------------------------------------------------------------- Interaktion
  _hit(x, touch = false) {
    let best = -1, bestD = touch ? 18 : 7; // Finger sind ungenauer als der Mauszeiger
    this.markers.forEach((m, i) => {
      const d = Math.abs(this.tToX(m.t) - x);
      if (d <= bestD) { bestD = d; best = i; }
    });
    return best;
  }

  _snap(t, x) {
    // Beim Ziehen an Stille-Grenzen einrasten (Alt hält das Einrasten aus)
    for (const s of this.silences) {
      for (const edge of [s.end - Math.min(0.25, (s.end - s.start) / 2)]) {
        if (Math.abs(this.tToX(edge) - x) < 6) return edge;
      }
    }
    return t;
  }

  _limits(i) {
    const prev = i > 0 ? this.markers[i - 1].t + MIN_GAP : 0;
    const next = i < this.markers.length - 1 ? this.markers[i + 1].t - MIN_GAP : this.duration;
    return [prev, next];
  }

  _bind() {
    const main = this.mainEl;
    let drag = null;

    // Maus, Finger und Stift über Pointer-Events. Zwei Finger = Zoom (Pinch) und Verschieben.
    const touches = new Map();
    let pinch = null;
    let lastTap = { t: 0, x: 0 };

    const startPinch = () => {
      const [a, b] = [...touches.values()];
      const rect = main.getBoundingClientRect();
      const mid = (a.x + b.x) / 2 - rect.left;
      pinch = { d0: Math.max(20, Math.abs(a.x - b.x)), span0: this.view.span, tMid: this.xToT(mid), mid0: mid };
      if (drag?.type === "marker" && drag.moved) this.opts.onCommit?.(drag.i, this.markers[drag.i].t, drag.startT);
      drag = null;
    };

    main.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const touch = e.pointerType !== "mouse";
      if (touch) {
        touches.set(e.pointerId, { x: e.clientX });
        if (touches.size === 2) { startPinch(); e.preventDefault(); return; }
        if (touches.size > 2) return;
      }
      const rect = main.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const i = this._hit(x, touch);
      if (i >= 0) {
        drag = { type: "marker", i, startT: this.markers[i].t, moved: false };
        this.select(i, false);
        this.opts.onSelect?.(i);
      } else {
        drag = { type: "pan", x0: e.clientX, start0: this.view.start, moved: false, touch };
      }
      e.preventDefault();
    });

    this._onWinMove = (e) => {
      if (touches.has(e.pointerId)) touches.get(e.pointerId).x = e.clientX;
      if (pinch && touches.size >= 2) {
        const [a, b] = [...touches.values()];
        const rect = main.getBoundingClientRect();
        const d = Math.max(20, Math.abs(a.x - b.x));
        const mid = (a.x + b.x) / 2 - rect.left;
        const span = Math.max(2, Math.min(this.duration, pinch.span0 * (pinch.d0 / d)));
        this.view.span = span;
        this.view.start = pinch.tMid - (mid / this.width) * span;
        this.clampView();
        this.draw();
        return;
      }
      if (!drag) return;
      const rect = main.getBoundingClientRect();
      const x = e.clientX - rect.left;
      if (drag.type === "marker") {
        const [lo, hi] = this._limits(drag.i);
        let t = this.xToT(Math.max(0, Math.min(this.width, x)));
        if (!e.altKey) t = this._snap(t, x);
        t = Math.max(lo, Math.min(hi, t));
        if (Math.abs(t - this.markers[drag.i].t) > 1e-4) {
          drag.moved = true;
          this.markers[drag.i].t = t;
          this.opts.onMove?.(drag.i, t);
          // Am Rand automatisch mitscrollen
          if (x < 20) { this.view.start -= this.view.span * 0.01; this.clampView(); }
          if (x > this.width - 20) { this.view.start += this.view.span * 0.01; this.clampView(); }
          this.draw();
        }
      } else if (drag.type === "pan") {
        const dx = e.clientX - drag.x0;
        if (Math.abs(dx) > 3) {
          drag.moved = true;
          main.classList.add("grabbing");
          this.view.start = drag.start0 - (dx / this.width) * this.view.span;
          this.clampView();
          this.draw();
        }
      } else if (drag.type === "overview") {
        this._overviewTo(e.clientX);
      }
    };
    this._onWinUp = (e) => {
      const wasTouch = touches.delete(e.pointerId);
      if (pinch) {
        if (touches.size < 2) pinch = null;
        if (touches.size === 0) drag = null;
        return;
      }
      if (!drag) return;
      const rect = main.getBoundingClientRect();
      if (drag.type === "marker" && drag.moved) this.opts.onCommit?.(drag.i, this.markers[drag.i].t, drag.startT);
      if (drag.type === "pan" && !drag.moved && e.type !== "pointercancel") {
        const x = e.clientX - rect.left;
        const t = Math.max(0, Math.min(this.duration, this.xToT(x)));
        // Doppeltippen (Touch) = neue Marke, wie Doppelklick mit der Maus
        const now = performance.now();
        if (wasTouch && now - lastTap.t < 350 && Math.abs(x - lastTap.x) < 30) {
          lastTap = { t: 0, x: 0 };
          if (this._hit(x, true) < 0) this.opts.onAdd?.(t);
        } else {
          if (wasTouch) lastTap = { t: now, x };
          this.opts.onSeek?.(t);
        }
      }
      main.classList.remove("grabbing");
      drag = null;
    };
    window.addEventListener("pointermove", this._onWinMove);
    window.addEventListener("pointerup", this._onWinUp);
    window.addEventListener("pointercancel", this._onWinUp);

    main.addEventListener("dblclick", (e) => {
      const rect = main.getBoundingClientRect();
      const x = e.clientX - rect.left;
      if (this._hit(x) >= 0) return;
      this.opts.onAdd?.(this.xToT(x));
    });

    main.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse") return; // Zeitanzeige unter dem Zeiger nur mit Maus
      const rect = main.getBoundingClientRect();
      const x = e.clientX - rect.left;
      this.hoverX = x;
      main.classList.toggle("over-marker", this._hit(x) >= 0);
      this.hoverEl.style.left = x + "px";
      this.hoverEl.textContent = fmtTime(this.xToT(x), true);
      this.draw();
    });
    main.addEventListener("mouseleave", () => { this.hoverX = null; this.draw(); });

    main.addEventListener("wheel", (e) => {
      e.preventDefault();
      const rect = main.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) {
        const t = this.xToT(e.clientX - rect.left);
        this.zoom(e.deltaY < 0 ? 1.25 : 0.8, t);
      } else {
        const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
        this.view.start += (d / this.width) * this.view.span * 0.8;
        this.clampView();
        this.draw();
      }
    }, { passive: false });

    this.ovEl.addEventListener("pointerdown", (e) => {
      drag = { type: "overview" };
      this._overviewTo(e.clientX);
      e.preventDefault();
    });
  }

  _overviewTo(clientX) {
    const rect = this.ovEl.getBoundingClientRect();
    const t = ((clientX - rect.left) / rect.width) * this.duration;
    this.view.start = t - this.view.span / 2;
    this.clampView();
    this.draw();
  }
}
