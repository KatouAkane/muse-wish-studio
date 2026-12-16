import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts } from './ports.js';

export function installVisual(scope: StudioRuntime): Pick<InteractionPorts, "startVisualAnimationLoop" | "drawXyPad" | "setupXyPadEvents"> {
  const { global, state, synth } = scope;
  const {byId} = scope;
  const emitChange = (...args: Parameters<StudioRuntime["emitChange"]>) => scope.emitChange(...args);
  const t = (...args: Parameters<StudioRuntime["t"]>) => scope.t(...args);
  const getBlueprint = (...args: Parameters<StudioRuntime["getBlueprint"]>) => scope.getBlueprint(...args);
  const scheduleBlueprintSave = (...args: Parameters<StudioRuntime["scheduleBlueprintSave"]>) => scope.scheduleBlueprintSave(...args);
  const tickWav = (...args: Parameters<StudioRuntime["tickWav"]>) => scope.tickWav(...args);

  // ====================================================================
  // 8. Canvas Engines: FFT Spectrum, XY Mood Pad & Draggable Piano Roll
  // ====================================================================

  const fftData = new Uint8Array(128);
  const fftPeaks = new Float32Array(32);

  function startVisualAnimationLoop() {
    function frame() {
      if (state.transport.playing && state.transport.playSource === "wav") tickWav();
      drawFftSpectrum();
      updateMixerVuMeters();
      global.requestAnimationFrame(frame);
    }
    global.requestAnimationFrame(frame);
  }

  function drawFftSpectrum() {
    const canvas = byId("fft-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    // Subtle floor guide
    ctx.fillStyle = "rgba(148, 180, 228, 0.1)";
    ctx.fillRect(0, h - 2, w, 1);

    const hasAudio = synth.getFrequencyData(fftData);
    const bars = 28;
    const gap = 2;
    const barW = (w - (bars - 1) * gap) / bars;

    for (let i = 0; i < bars; i += 1) {
      const binIdx = Math.min(fftData.length - 1, Math.floor(Math.pow(i / bars, 1.35) * 64) + 1);
      const raw = hasAudio ? fftData[binIdx] / 255 : 0;
      const val = state.transport.playing ? Math.max(0.06, raw) : raw;
      fftPeaks[i] = Math.max(val, fftPeaks[i] * 0.94);

      const barH = Math.max(2, val * (h - 4));
      const x = i * (barW + gap);
      const y = h - barH;

      const grad = ctx.createLinearGradient(0, h, 0, 0);
      grad.addColorStop(0, "#72d1cd");
      grad.addColorStop(0.58, "#57999e");
      grad.addColorStop(1, "#efbb75");
      ctx.fillStyle = grad;
      ctx.fillRect(x, y, barW, barH);

      if (fftPeaks[i] > 0.08) {
        const peakY = h - Math.max(3, fftPeaks[i] * (h - 4)) - 1.5;
        ctx.fillStyle = "#e2fdfb";
        ctx.fillRect(x, peakY, barW, 1.5);
      }
    }
  }

  function updateMixerVuMeters() {
    synth.peakMeters?.forEach((meter,i) => {
      byId(i ? "peak-right" : "peak-left")?.style?.setProperty?.("--level", (100*synth.readPeak(meter))+"%");
    });
    const meters = synth.decayMeters(0.86);
    for (const [track, val] of Object.entries(meters as Record<string, number>)) {
      const slug = String(track || "").replace(/[^a-zA-Z0-9_-]/g, "_");
      const el = byId(`vu-${slug}`);
      if (el) {
        el.style?.setProperty?.("--level", Math.round(val*100)+"%");
      }
    }
  }

  // --- XY Mood Pad ---
  function drawXyPad() {
    const canvas = byId("xy-pad-canvas");
    if (!canvas) return;
    const dpr = global.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      const targetW = Math.round(rect.width * dpr);
      const targetH = Math.round(rect.height * dpr);
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }
    }
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.save();
    ctx.scale(dpr, dpr);
    const cssW = w / dpr;
    const cssH = h / dpr;

    // Obsidian Aurora 2D field
    const bg = ctx.createLinearGradient(0, cssH, cssW, 0);
    bg.addColorStop(0, "#0b1124");
    bg.addColorStop(0.45, "#111b36");
    bg.addColorStop(1, "#162e42");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, cssW, cssH);

    // Subtle aurora corners
    const glowTR = ctx.createRadialGradient(cssW, 0, 6, cssW, 0, cssW * 0.72);
    glowTR.addColorStop(0, "rgba(46, 230, 214, 0.28)");
    glowTR.addColorStop(1, "transparent");
    ctx.fillStyle = glowTR;
    ctx.fillRect(0, 0, cssW, cssH);

    const glowTL = ctx.createRadialGradient(0, 0, 6, 0, 0, cssW * 0.65);
    glowTL.addColorStop(0, "rgba(255, 93, 143, 0.22)");
    glowTL.addColorStop(1, "transparent");
    ctx.fillStyle = glowTL;
    ctx.fillRect(0, 0, cssW, cssH);

    // Grid lines
    ctx.strokeStyle = "rgba(148, 180, 228, 0.14)";
    ctx.lineWidth = 1;
    for (let i = 1; i < 4; i += 1) {
      ctx.beginPath();
      ctx.moveTo((cssW / 4) * i, 0);
      ctx.lineTo((cssW / 4) * i, cssH);
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(0, (cssH / 4) * i);
      ctx.lineTo(cssW, (cssH / 4) * i);
      ctx.stroke();
    }

    // Quadrant Labels
    const ql = t("xyLabels") as unknown as Record<"tl" | "tr" | "bl" | "br", string>;
    ctx.font = "600 10px Inter, sans-serif";
    ctx.fillStyle = "rgba(216, 230, 250, 0.72)";
    ctx.textAlign = "left";
    ctx.fillText(ql.tl, 8, 15);
    ctx.fillText(ql.bl, 8, cssH - 7);
    ctx.textAlign = "right";
    ctx.fillText(ql.tr, cssW - 8, 15);
    ctx.fillText(ql.br, cssW - 8, cssH - 7);

    // Puck position
    const px = 10 + state.wishForm.mood_x * (cssW - 20);
    const py = 10 + (1 - state.wishForm.mood_y) * (cssH - 20);

    // Crosshairs
    ctx.strokeStyle = "rgba(46, 230, 214, 0.35)";
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(px, 0);
    ctx.lineTo(px, cssH);
    ctx.moveTo(0, py);
    ctx.lineTo(cssW, py);
    ctx.stroke();
    ctx.setLineDash([]);

    // Glow puck
    const puckGlow = ctx.createRadialGradient(px, py, 2, px, py, 20);
    puckGlow.addColorStop(0, "rgba(46, 230, 214, 0.75)");
    puckGlow.addColorStop(1, "transparent");
    ctx.fillStyle = puckGlow;
    ctx.beginPath();
    ctx.arc(px, py, 20, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = "#72d1cd";
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(px, py, 6.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    ctx.restore();

    const ro = byId("xy-readout");
    if (ro) {
      ro.textContent = `X ${state.wishForm.mood_x.toFixed(2)} · Y ${state.wishForm.mood_y.toFixed(2)}`;
    }
  }

  function setupXyPadEvents() {
    const canvas = byId("xy-pad-canvas");
    if (!canvas) return;
    let dragging = false;

    function updateFromPointer(ev) {
      const rect = canvas.getBoundingClientRect();
      const x = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
      const y = Math.max(0, Math.min(1, 1 - (ev.clientY - rect.top) / Math.max(1, rect.height)));
      state.wishForm.mood_x = Number(x.toFixed(2));
      state.wishForm.mood_y = Number(y.toFixed(2));
      const bp = getBlueprint();
      if (bp) {
        bp.mood_x = state.wishForm.mood_x;
        bp.mood_y = state.wishForm.mood_y;
      }
      drawXyPad();
    }

    canvas.addEventListener("pointerdown", (ev) => {
      dragging = true;
      canvas.setPointerCapture(ev.pointerId);
      updateFromPointer(ev);
    });
    canvas.addEventListener("pointermove", (ev) => {
      if (!dragging) return;
      updateFromPointer(ev);
    });
    canvas.addEventListener("pointerup", (ev) => {
      if (!dragging) return;
      dragging = false;
      try {
        canvas.releasePointerCapture(ev.pointerId);
      } catch (_e) {}
      scheduleBlueprintSave({ mood_x: state.wishForm.mood_x, mood_y: state.wishForm.mood_y });
      emitChange("mood");
    });
  }

  // --- Draggable High-DPI Canvas Piano Roll ---

  return { startVisualAnimationLoop, drawXyPad, setupXyPadEvents };
}
