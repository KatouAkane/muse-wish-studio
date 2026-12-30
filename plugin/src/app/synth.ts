import type { SidebarBlueprint, SidebarSection } from './contracts.js';

// =========================================================================
// Built-in CSP-safe WebAudio Poly-Synth (zero external assets)
// Supports full-song playback, section jump, and seamless single-section loop.
// =========================================================================

function midiToFreq(midi: number) {
  return 440 * Math.pow(2, (Number(midi) - 69) / 12);
}

export interface SynthTick {
  beat: number;
  totalBeats: number;
  sectionId: string;
  elapsedSec: number;
  totalSec: number;
}

export interface PlayOptions {
  sectionId?: string | null;
  startSectionId?: string | null;
  loop?: boolean;
  onTick?: ((tick: SynthTick) => void) | null;
  onEnded?: (() => void) | null;
}

interface Channel {
  level: GainNode;
  pan: StereoPannerNode;
}

class MiniWishSynth {
  declare ctx: AudioContext | null;
  declare master: GainNode | null;
  declare noiseBuf: AudioBuffer | null;
  declare isPlaying: boolean;
  declare loopMode: boolean;
  declare timerId: number | null;
  declare timeline: { section: SidebarSection; startStep16: number; endStep16: number }[];
  declare totalSteps16: number;
  declare currentStep16: number;
  declare nextStepTime: number;
  declare blueprint: SidebarBlueprint | null;
  declare onTick: PlayOptions['onTick'];
  declare onEnded: PlayOptions['onEnded'];
  declare channels: Map<string, Channel> | undefined;
  declare channelTarget: GainNode | null | undefined;
  declare stepsPerBar: number;

  constructor() {
    this.ctx = null;
    this.master = null;
    this.noiseBuf = null;
    this.isPlaying = false;
    this.loopMode = false;
    this.timerId = null;
    this.timeline = [];
    this.totalSteps16 = 0;
    this.currentStep16 = 0;
    this.nextStepTime = 0;
    this.blueprint = null;
    this.onTick = null;
    this.onEnded = null;
  }

  ensureCtx() {
    if (!this.ctx) {
      const AC = window.AudioContext || (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AC) throw new Error('当前视图不支持 WebAudio');
      this.ctx = new AC();
      this.master = this.ctx.createGain();
      this.master.gain.value = 0.72;
      const comp = this.ctx.createDynamicsCompressor();
      comp.threshold.value = -4;
      comp.ratio.value = 8;
      this.master.connect(comp);
      comp.connect(this.ctx.destination);

      const len = Math.floor(this.ctx.sampleRate * 0.4);
      this.noiseBuf = this.ctx.createBuffer(1, len, this.ctx.sampleRate);
      const ch = this.noiseBuf.getChannelData(0);
      for (let i = 0; i < len; i += 1) ch[i] = Math.random() * 2 - 1;
    }
    if (this.ctx.state === 'suspended') {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  triggerChord(midiList: number[], durSec = 1.2, vel = 78, when: number | null = null) {
    if (!Array.isArray(midiList) || !midiList.length) return;
    const ctx = this.ensureCtx();
    const t0 = when ?? ctx.currentTime + 0.005;
    const gainScale = (Math.min(1, Math.max(0.15, vel / 127)) * 0.22) / Math.sqrt(midiList.length);
    for (const m of midiList.slice(0, 6)) {
      const osc = ctx.createOscillator();
      const filt = ctx.createBiquadFilter();
      const env = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(midiToFreq(m), t0);
      filt.type = 'lowpass';
      filt.frequency.setValueAtTime(2200, t0);
      filt.frequency.exponentialRampToValueAtTime(780, t0 + Math.max(0.25, durSec));
      env.gain.setValueAtTime(0.0001, t0);
      env.gain.linearRampToValueAtTime(gainScale, t0 + 0.015);
      env.gain.exponentialRampToValueAtTime(0.0001, t0 + Math.max(0.22, durSec));
      osc.connect(filt);
      filt.connect(env);
      env.connect(this.channelTarget || this.master);
      osc.start(t0);
      osc.stop(t0 + Math.max(0.25, durSec) + 0.04);
    }
  }

  triggerTone(pitch: number, durSec: number, vel: number, when: number, type: OscillatorType = 'sine', cutoff = 2800, gainMul = 0.22) {
    const ctx = this.ensureCtx();
    const t0 = when ?? ctx.currentTime + 0.005;
    const osc = ctx.createOscillator();
    const filt = ctx.createBiquadFilter();
    const env = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(midiToFreq(pitch), t0);
    filt.type = 'lowpass';
    filt.frequency.setValueAtTime(cutoff, t0);
    const peak = Math.min(1, Math.max(0.15, vel / 127)) * gainMul;
    const d = Math.max(0.08, durSec);
    env.gain.setValueAtTime(0.0001, t0);
    env.gain.linearRampToValueAtTime(peak, t0 + 0.008);
    env.gain.exponentialRampToValueAtTime(0.0001, t0 + d + 0.05);
    osc.connect(filt);
    filt.connect(env);
    env.connect(this.channelTarget || this.master);
    osc.start(t0);
    osc.stop(t0 + d + 0.08);
  }

  triggerDrum(lane: string, vel: number, when: number) {
    const ctx = this.ensureCtx();
    const t0 = when ?? ctx.currentTime + 0.005;
    const v = Math.min(1, Math.max(0.18, vel / 127));
    if (lane === 'tom' || lane === 'rim') {
      const tom = lane === 'tom';
      this.triggerTone(tom ? 45 : 85, tom ? 0.13 : 0.03, vel, when, tom ? 'sine' : 'triangle', tom ? 520 : 4500, 0.24);
    } else if (lane === 'kick') {
      const osc = ctx.createOscillator();
      const env = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(145, t0);
      osc.frequency.exponentialRampToValueAtTime(45, t0 + 0.09);
      env.gain.setValueAtTime(0.0001, t0);
      env.gain.linearRampToValueAtTime(0.42 * v, t0 + 0.003);
      env.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.22);
      osc.connect(env);
      env.connect(this.channelTarget || this.master);
      osc.start(t0);
      osc.stop(t0 + 0.24);
    } else if (lane === 'snare' || lane === 'clap') {
      const src = ctx.createBufferSource();
      src.buffer = this.noiseBuf;
      const hp = ctx.createBiquadFilter();
      hp.type = 'highpass';
      hp.frequency.value = lane === 'clap' ? 1400 : 1000;
      const env = ctx.createGain();
      env.gain.setValueAtTime(0.22 * v, t0);
      env.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.13);
      src.connect(hp);
      hp.connect(env);
      env.connect(this.channelTarget || this.master);
      src.start(t0);
      src.stop(t0 + 0.15);
    } else if (lane === 'chh' || lane === 'ohh' || lane === 'crash') {
      const src = ctx.createBufferSource();
      src.buffer = this.noiseBuf;
      const hp = ctx.createBiquadFilter();
      hp.type = 'highpass';
      hp.frequency.value = 6200;
      const env = ctx.createGain();
      const decay = lane === 'crash' ? 0.39 : lane === 'ohh' ? 0.18 : 0.05;
      env.gain.setValueAtTime(0.11 * v, t0);
      env.gain.exponentialRampToValueAtTime(0.0001, t0 + decay);
      src.connect(hp);
      hp.connect(env);
      env.connect(this.channelTarget || this.master);
      src.start(t0);
      src.stop(t0 + decay + 0.02);
    }
  }

  play(
    blueprint: SidebarBlueprint,
    { sectionId = null, startSectionId = null, loop = false, onTick = null, onEnded = null }: PlayOptions = {}
  ) {
    this.stop();
    const ctx = this.ensureCtx();
    const allSecs = Array.isArray(blueprint?.sections) ? blueprint.sections : [];
    const targetSecs = sectionId ? allSecs.filter((s) => s.id === sectionId) : allSecs;
    if (!targetSecs.length) return;

    this.blueprint = blueprint;
    this.loopMode = Boolean(loop);
    this.stepsPerBar = blueprint.time_sig === '6/8' || blueprint.time_sig === '3/4' ? 12 : 16;
    this.channels = new Map();
    for (const t of blueprint.tracks_mix || []) {
      const level = ctx.createGain();
      const pan = ctx.createStereoPanner();
      pan.pan.value = Math.max(-1, Math.min(1, Number(t.pan || 0)));
      level.connect(pan);
      pan.connect(this.master);
      this.channels.set(t.name, { level, pan });
    }
    this.updateLevels();
    this.onTick = onTick;
    this.onEnded = onEnded;
    this.timeline = [];
    let cursor = 0;
    for (const sec of targetSecs) {
      const steps = Math.max(1, Number(sec.bars || 4)) * this.stepsPerBar;
      this.timeline.push({ section: sec, startStep16: cursor, endStep16: cursor + steps });
      cursor += steps;
    }
    this.totalSteps16 = cursor;
    let initialStep = 0;
    if (!sectionId && startSectionId) {
      const found = this.timeline.find((e) => e.section.id === startSectionId);
      if (found) initialStep = found.startStep16;
    }
    this.currentStep16 = initialStep;
    this.nextStepTime = ctx.currentTime + 0.04;
    this.isPlaying = true;
    this.timerId = window.setInterval(() => this.scheduler(), 28);
  }

  updateLevels() {
    if (!this.ctx) return;
    const tracks = this.blueprint?.tracks_mix || [];
    const solo = tracks.some((t) => t.solo);
    for (const t of tracks) {
      const bus = this.channels?.get(t.name);
      if (bus) {
        const linear = t.mute || (solo && !t.solo) ? 0 : 10 ** (t.gain_db / 20);
        bus.level.gain.setTargetAtTime(linear, this.ctx.currentTime, 0.008);
      }
    }
  }

  stop() {
    for (const { level, pan } of this.channels?.values() || []) {
      level.disconnect();
      pan.disconnect();
    }
    this.channels?.clear();
    this.isPlaying = false;
    this.loopMode = false;
    if (this.timerId !== null) {
      window.clearInterval(this.timerId);
      this.timerId = null;
    }
  }

  scheduler() {
    if (!this.isPlaying || !this.ctx || !this.blueprint) return;
    const bpm = Math.max(48, Math.min(220, Number(this.blueprint.bpm || 108)));
    const secPerBeat = 60 / bpm;
    const secPerStep16 = secPerBeat / 4;

    while (this.nextStepTime < this.ctx.currentTime + 0.12) {
      if (this.currentStep16 >= this.totalSteps16) {
        if (this.loopMode && this.totalSteps16 > 0) {
          this.currentStep16 = 0;
        } else {
          this.stop();
          if (typeof this.onEnded === 'function') this.onEnded();
          return;
        }
      }
      this.scheduleStep(this.currentStep16, this.nextStepTime, secPerBeat);
      this.nextStepTime += secPerStep16;
      this.currentStep16 += 1;
    }
  }

  scheduleStep(globalStep16: number, when: number, secPerBeat: number) {
    const entry = this.timeline.find((e) => globalStep16 >= e.startStep16 && globalStep16 < e.endStep16);
    if (!entry) return;
    const sec = entry.section;
    const localStep16 = globalStep16 - entry.startStep16;
    const stepInBar = localStep16 % this.stepsPerBar;
    const lastBar = localStep16 >= (sec.bars - 1) * this.stepsPerBar;
    const beats = this.stepsPerBar / 4;
    for (const track of this.blueprint.tracks_mix || []) {
      if (track.active_sections?.length && !track.active_sections.includes(sec.id) && !track.active_sections.includes(sec.kind)) continue;
      this.channelTarget = this.channels.get(track.name)?.level;
      if (track.name === 'drums') {
        const useFill = lastBar && sec.has_drum_fill && Object.keys(sec.drum_fill_grid || {}).length;
        const grid = (useFill ? sec.drum_fill_grid : sec.drum_grid) || {};
        for (const lane of ['kick', 'snare', 'chh', 'ohh', 'clap', 'tom', 'rim', 'crash']) {
          if (grid[lane]?.[stepInBar]) this.triggerDrum(lane, stepInBar % (this.blueprint.time_sig === '6/8' ? 6 : 4) === 0 ? 108 : 82, when);
        }
      } else if (track.name === 'chords') {
        for (const ch of sec.chords || []) {
          const beat = Number(ch.beat ?? ch.bar * beats);
          if (Math.round(beat * 4) === localStep16) this.triggerChord(ch.midi_voicing, (ch.duration ?? beats) * secPerBeat * 0.92, 78, when);
        }
      } else {
        const bass = track.name === 'bass';
        const notes = bass
          ? sec.bass_notes
          : track.name === 'arp'
            ? sec.arp_notes
            : ['vocal', 'melody'].includes(track.name)
              ? sec.melody_notes
              : sec.track_notes?.[track.name];
        for (const n of notes || []) {
          if (Math.round(n.beat * 4) !== localStep16) continue;
          if (n.lane || track.role === 'perc' || track.role === 'drums') {
            this.triggerDrum(n.lane || 'rim', n.velocity || 84, when);
            continue;
          }
          this.triggerTone(
            n.pitch,
            (n.duration ?? 0.25) * secPerBeat,
            n.velocity || 82,
            when,
            bass ? 'sawtooth' : track.name === 'arp' ? 'sine' : 'triangle',
            bass ? 620 : 3300,
            0.19
          );
        }
      }
    }
    this.channelTarget = null;

    const beat = globalStep16 * 0.25;
    const totalBeats = this.totalSteps16 * 0.25;
    const elapsedSec = beat * secPerBeat;
    const totalSec = totalBeats * secPerBeat;

    const delayMs = Math.max(0, Math.round((when - this.ctx.currentTime) * 1000));
    window.setTimeout(() => {
      if (!this.isPlaying) return;
      if (typeof this.onTick === 'function') {
        this.onTick({
          beat,
          totalBeats,
          sectionId: sec.id,
          elapsedSec,
          totalSec,
        });
      }
    }, delayMs);
  }
}

export const synth = new MiniWishSynth();
