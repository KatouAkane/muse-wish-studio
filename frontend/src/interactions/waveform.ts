import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts, RollNote } from './ports.js';
import type { WireRecord } from '../types.js';

export function installWaveform(scope: StudioRuntime): Pick<InteractionPorts, "barLength" | "accentSteps" | "contour" | "drawWaveform" | "paintSeek" | "tickWav" | "seek"> {
  const { state } = scope;
  const {byId} = scope;
  const formatDuration = (...args: Parameters<StudioRuntime["formatDuration"]>) => scope.formatDuration(...args);
  const getBlueprint = (...args: Parameters<StudioRuntime["getBlueprint"]>) => scope.getBlueprint(...args);
  const handleSequencerTick = (...args: Parameters<StudioRuntime["handleSequencerTick"]>) => scope.handleSequencerTick(...args);
  const startPlayback = (...args: Parameters<StudioRuntime["startPlayback"]>) => scope.startPlayback(...args);

  function songBeats(bp: WireRecord | null) {
    return (bp?.sections || []).reduce((sum, sec) => sum + Number(sec.bars) * barLength(bp), 0);
  }
  function barLength(bp: WireRecord | null = getBlueprint()) { return ["6/8","3/4"].includes(bp?.time_sig) ? 3 : 4; }
  function accentSteps() { return getBlueprint()?.time_sig === "6/8" ? 6 : 4; }
  function contour(sec: WireRecord) {
    const events = sec.melody_notes?.length ? sec.melody_notes : sec.arp_notes?.length ? sec.arp_notes : sec.bass_notes || [];
    const pitches = events.map(n => Number(n.pitch));
    const min = Math.min(...pitches), span = Math.max(5, Math.max(...pitches) - min);
    const dx = 400 / Math.max(1, sec.bars * barLength());
    const path = events.map(n => `M${(n.beat*dx).toFixed(1)} ${(24-21*(n.pitch-min)/span).toFixed(1)}h${Math.max(1,n.duration*dx-1).toFixed(1)}`).join("");
    return `<div class="melody-contour"><svg viewBox="0 0 400 28" preserveAspectRatio="none" aria-hidden="true"><path d="${path}" stroke="currentColor" stroke-width="2.4"/></svg></div>`;
  }

  function drawWaveform(bp: WireRecord | null) {
    const canvas = byId("song-wave");
    const ctx = canvas?.getContext?.("2d");
    if (!ctx || !bp) return;
    const w = canvas.width, h = canvas.height;
    const bins = new Float32Array(132);
    const scale = bins.length / Math.max(1,songBeats(bp));
    let beat = 0;
    for (const sec of bp.sections) {
      for (const notes of [sec.melody_notes, sec.arp_notes, sec.bass_notes, ...Object.values((sec.track_notes || {}) as Record<string, RollNote[]>)]) {
        for (const n of notes || []) {
          const start = (beat + Number(n.beat || 0)) * scale;
          const end = Math.min(bins.length, Math.ceil(start + Number(n.duration || .25)*scale));
          for (let i = Math.floor(start); i < end; i++) bins[i] += (Number(n.velocity || 80)/127) * (i < start + .5 ? 1 : .55);
        }
      }
      beat += sec.bars * barLength(bp);
    }
    const peak = Math.max(...bins, 1);
    ctx.clearRect(0,0,w,h);
    ctx.fillStyle = "#8fbabb";
    bins.forEach((v,i) => {
      const amp = 1 + (h-3) * v / peak;
      ctx.fillRect(i*w/bins.length,(h-amp)/2,3,amp);
    });
  }

  function paintSeek(seconds: number) {
    const range = byId("transport-seek");
    if (!range) return;
    const bp = getBlueprint();
    const media = byId("rendered-audio");
    const duration = state.transport.playSource === "wav" && Number.isFinite(media?.duration)
      ? media.duration : songBeats(bp)*60 / (bp?.bpm || 108);
    range.max = String(duration);
    if (!state.scrubbing) range.value = String(seconds);
    range.parentElement?.style?.setProperty?.("--position", (100 * Number(range.value) / (duration || 1)) + "%");
    const label = formatDuration(Number(range.value)) + " / " + formatDuration(duration);
    range.setAttribute("aria-valuetext", label);
    const clock = byId("seek-clock");
    if (clock) clock.textContent = label;
  }
  function tickWav() {
    const bp = getBlueprint();
    const seconds = byId("rendered-audio")?.currentTime || 0;
    const beat = seconds * (bp?.bpm || 108) / 60;
    let offset = 0;
    for (const sec of bp?.sections || []) {
      const length = sec.bars * barLength(bp);
      if (beat < offset + length) {
        const local = beat - offset, bar = Math.floor(local/barLength(bp));
        handleSequencerTick({globalBeat: beat, totalBeats: songBeats(bp), sectionId: sec.id,
          sectionBeat: local, barInSection: bar, stepInBar: Math.floor(local*4) % (4*barLength(bp)),
          chordSymbol: sec.chords?.[bar]?.symbol});
        break;
      }
      offset += length;
    }
  }
  function seek(seconds: string | number) {
    const bp = getBlueprint();
    if (!bp) return;
    const offset = Math.max(0, Math.min(Number(seconds) || 0, songBeats(bp)*60/bp.bpm));
    startPlayback(null, offset);
    paintSeek(offset);
  }

  return { barLength, accentSteps, contour, drawWaveform, paintSeek, tickWav, seek };
}
