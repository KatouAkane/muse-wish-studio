/**
 * MuseWish Studio — Millisecond-Latency WebAudio Synthesizer, 5-Bus Mixer & PCM Hum Recorder
 * 100% Original MIT Clean-Room · Zero External Dependencies
 */
(function (global) {
  "use strict";

  const TRACK_NAMES = ["vocal", "chords", "bass", "drums", "arp"];

  function midiToFreq(midi) {
    return 440 * Math.pow(2, (Number(midi) - 69) / 12);
  }

  function dbToGain(db) {
    return Math.pow(10, Number(db || 0) / 20);
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function createNoiseBuffer(ctx, durationSec) {
    const len = Math.max(1, Math.floor(ctx.sampleRate * durationSec));
    const buf = ctx.createBuffer(1, len, ctx.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < len; i += 1) {
      data[i] = Math.random() * 2 - 1;
    }
    return buf;
  }

  function createReverbImpulse(ctx, seconds, decay) {
    const rate = ctx.sampleRate;
    const length = Math.floor(rate * seconds);
    const impulse = ctx.createBuffer(2, length, rate);
    for (let ch = 0; ch < 2; ch += 1) {
      const channel = impulse.getChannelData(ch);
      for (let i = 0; i < length; i += 1) {
        const t = i / length;
        const env = Math.pow(1 - t, decay);
        const early = i < rate * 0.03 ? 0.45 : 1.0;
        channel[i] = (Math.random() * 2 - 1) * env * early;
      }
    }
    return impulse;
  }

  class MuseWebSynth {
    constructor() {
      this.ctx = null;
      this.masterBus = null;
      this.masterLimiter = null;
      this.analyser = null;
      this.reverbConvolver = null;
      this.reverbReturn = null;
      this.noiseBuffer = null;
      this.buses = {};
      this.trackSpecs = {};
      this.trackMeters = { vocal: 0, chords: 0, bass: 0, drums: 0, arp: 0 };

      // Attached <audio> element routing for FFT visualization of server-rendered WAVs
      this._mediaElement = null;
      this._mediaSource = null;

      // Sequencer state
      this.blueprint = null;
      this.isPlaying = false;
      this.loop = true;
      this.sectionOnlyId = null;
      this.lookaheadMs = 25;
      this.scheduleAheadSec = 0.12;
      this._timerId = null;
      this._nextStepTime = 0;
      this._currentStep16 = 0;
      this._totalSteps16 = 64;
      this._timeline = [];
      this._playheadBeat = 0;
      this._onTick = null;
      this._onEnded = null;
      this._rafId = null;
      this._startTimeAnchor = 0;
      this._lastScheduledBeat = 0;

      // Subtle procedural ambience bed while playing
      this._ambienceNode = null;
      this._ambienceGain = null;
    }

    ensureContext() {
      if (!this.ctx) {
        const AudioCtx = global.AudioContext || global.webkitAudioContext;
        if (!AudioCtx) {
          throw new Error("WebAudio API is not available in this browser.");
        }
        this.ctx = new AudioCtx();
        this.noiseBuffer = createNoiseBuffer(this.ctx, 1.5);

        this.masterBus = this.ctx.createGain();
        this.masterBus.gain.value = 0.86;

        this.masterLimiter = this.ctx.createDynamicsCompressor();
        this.masterLimiter.threshold.value = -2.5;
        this.masterLimiter.knee.value = 6.0;
        this.masterLimiter.ratio.value = 12.0;
        this.masterLimiter.attack.value = 0.003;
        this.masterLimiter.release.value = 0.12;

        this.analyser = this.ctx.createAnalyser();
        this.analyser.fftSize = 256;
        this.analyser.smoothingTimeConstant = 0.78;

        this.reverbConvolver = this.ctx.createConvolver();
        this.reverbConvolver.buffer = createReverbImpulse(this.ctx, 1.65, 2.7);
        this.reverbReturn = this.ctx.createGain();
        this.reverbReturn.gain.value = 0.34;

        this.reverbConvolver.connect(this.reverbReturn);
        this.reverbReturn.connect(this.masterBus);

        this.masterBus.connect(this.masterLimiter);
        this.masterLimiter.connect(this.analyser);
        this.analyser.connect(this.ctx.destination);

        for (const name of TRACK_NAMES) {
          this.buses[name] = this._createChannelStrip(name);
        }
        this.applyTracksMix(Object.values(this.trackSpecs));
      }

      if (this.ctx.state === "suspended") {
        this.ctx.resume().catch(() => {});
      }
      return this.ctx;
    }

    _createChannelStrip(name) {
      const ctx = this.ctx;
      const input = ctx.createGain();
      const eqLow = ctx.createBiquadFilter();
      eqLow.type = "lowshelf";
      eqLow.frequency.value = 160;

      const eqMid = ctx.createBiquadFilter();
      eqMid.type = "peaking";
      eqMid.frequency.value = 1100;
      eqMid.Q.value = 1.1;

      const eqHigh = ctx.createBiquadFilter();
      eqHigh.type = "highshelf";
      eqHigh.frequency.value = 5200;

      const duckGain = ctx.createGain();
      duckGain.gain.value = 1.0;

      const faderGain = ctx.createGain();
      faderGain.gain.value = 0.85;

      const panner =
        typeof ctx.createStereoPanner === "function" ? ctx.createStereoPanner() : ctx.createGain();
      const reverbSend = ctx.createGain();
      reverbSend.gain.value = 0.2;

      input.connect(eqLow);
      eqLow.connect(eqMid);
      eqMid.connect(eqHigh);
      eqHigh.connect(duckGain);
      duckGain.connect(faderGain);
      faderGain.connect(panner);
      panner.connect(this.masterBus);
      faderGain.connect(reverbSend);
      reverbSend.connect(this.reverbConvolver);

      return {
        name,
        input,
        eqLow,
        eqMid,
        eqHigh,
        duckGain,
        faderGain,
        panner,
        reverbSend,
        instrument: "default",
        sidechainDuck: 0.0,
        effectivelyMuted: false,
      };
    }

    attachMediaElement(audioEl) {
      if (!audioEl) return;
      try {
        const ctx = this.ensureContext();
        if (this._mediaElement === audioEl && this._mediaSource) return;
        this._mediaElement = audioEl;
        this._mediaSource = ctx.createMediaElementSource(audioEl);
        this._mediaSource.connect(this.analyser);
      } catch (_err) {
        // Already attached or unsupported cross-origin audio
      }
    }

    applyTracksMix(tracksMix) {
      if (!Array.isArray(tracksMix) || !tracksMix.length) return;
      const anySolo = tracksMix.some((t) => Boolean(t.solo));
      const now = this.ctx ? this.ctx.currentTime : 0;

      for (const spec of tracksMix) {
        const name = spec.name;
        this.trackSpecs[name] = { ...spec };
        const bus = this.buses[name];
        if (!bus || !this.ctx) continue;

        const muted = Boolean(spec.mute) || (anySolo && !spec.solo);
        bus.effectivelyMuted = muted;
        bus.instrument = spec.instrument || "default";
        bus.sidechainDuck = clamp(Number(spec.sidechain_duck ?? 0), 0, 0.95);

        const targetGain = muted ? 0.0001 : clamp(dbToGain(spec.gain_db ?? 0), 0.0001, 2.2);
        bus.faderGain.gain.setTargetAtTime(targetGain, now, 0.015);
        bus.eqLow.gain.setTargetAtTime(clamp(Number(spec.eq_low_db ?? 0), -15, 15), now, 0.02);
        bus.eqMid.gain.setTargetAtTime(clamp(Number(spec.eq_mid_db ?? 0), -15, 15), now, 0.02);
        bus.eqHigh.gain.setTargetAtTime(clamp(Number(spec.eq_high_db ?? 0), -15, 15), now, 0.02);
        bus.reverbSend.gain.setTargetAtTime(
          muted ? 0 : clamp(Number(spec.reverb_send ?? 0.2), 0, 1.0) * 0.65,
          now,
          0.02
        );
        if (bus.panner && bus.panner.pan) {
          bus.panner.pan.setTargetAtTime(clamp(Number(spec.pan ?? 0), -1, 1), now, 0.02);
        }
      }
    }

    _pulseMeter(trackName, strength) {
      if (this.trackMeters[trackName] !== undefined) {
        this.trackMeters[trackName] = Math.max(this.trackMeters[trackName], clamp(strength, 0, 1));
      }
    }

    decayMeters(factor = 0.88) {
      for (const k of TRACK_NAMES) {
        this.trackMeters[k] *= factor;
        if (this.trackMeters[k] < 0.01) this.trackMeters[k] = 0;
      }
      return this.trackMeters;
    }

    getFrequencyData(outArray) {
      if (!this.analyser) {
        outArray.fill(0);
        return false;
      }
      this.analyser.getByteFrequencyData(outArray);
      return true;
    }

    _triggerSidechain(when) {
      if (!this.ctx) return;
      for (const name of ["chords", "bass", "arp"]) {
        const bus = this.buses[name];
        if (!bus || bus.sidechainDuck <= 0.02 || bus.effectivelyMuted) continue;
        const depth = clamp(1.0 - bus.sidechainDuck * 0.72, 0.22, 1.0);
        const param = bus.duckGain.gain;
        param.cancelScheduledValues(when);
        param.setValueAtTime(1.0, when);
        param.linearRampToValueAtTime(depth, when + 0.014);
        param.exponentialRampToValueAtTime(1.0, when + 0.21);
      }
    }

    // ------------------------------------------------------------------
    // Musical Voices (Millisecond-Latency Audition & Sequencer Voices)
    // ------------------------------------------------------------------

    triggerChord(voicing, durationSec = 1.1, velocity = 82, when = null, instrumentName = null) {
      const ctx = this.ensureContext();
      const t0 = when ?? ctx.currentTime + 0.002;
      const bus = this.buses.chords;
      if (!bus || !Array.isArray(voicing) || !voicing.length) return;
      const inst = instrumentName || bus.instrument || "rhodes_ep";
      const vel = clamp(velocity / 127, 0.12, 1.0);
      const gainPerVoice = (0.28 * vel) / Math.sqrt(voicing.length);

      const isPad = inst.includes("pad") || inst.includes("strings");
      const isPluck = inst.includes("guitar");
      const isRhodes = inst.includes("rhodes") || inst.includes("piano");
      const attack = isPad ? 0.12 : isPluck ? 0.006 : 0.012;
      const strumGap = isPluck ? 0.018 : isRhodes ? 0.011 : 0.007;

      voicing.forEach((midi, idx) => {
        const start = t0 + idx * strumGap;
        const freq = midiToFreq(midi);
        const env = ctx.createGain();
        const filt = ctx.createBiquadFilter();
        filt.type = "lowpass";
        filt.frequency.setValueAtTime(isPad ? 1650 : isRhodes ? 2900 : 3400, start);
        filt.frequency.exponentialRampToValueAtTime(isPad ? 1100 : 880, start + durationSec + 0.2);

        const osc1 = ctx.createOscillator();
        const osc2 = ctx.createOscillator();
        if (isPad) {
          osc1.type = "sawtooth";
          osc2.type = "triangle";
          osc1.detune.value = -6;
          osc2.detune.value = 7;
        } else if (isPluck) {
          osc1.type = "triangle";
          osc2.type = "sawtooth";
          osc2.detune.value = 3;
        } else {
          osc1.type = "sine";
          osc2.type = "triangle";
          osc2.frequency.setValueAtTime(freq * 2, start);
        }
        osc1.frequency.setValueAtTime(freq, start);
        if (isPad || isPluck) {
          osc2.frequency.setValueAtTime(freq, start);
        }

        const osc2Gain = ctx.createGain();
        osc2Gain.gain.setValueAtTime(isRhodes ? 0.22 : 0.35, start);
        if (isRhodes) {
          osc2Gain.gain.exponentialRampToValueAtTime(0.02, start + Math.min(0.45, durationSec));
        }

        env.gain.setValueAtTime(0.0001, start);
        env.gain.linearRampToValueAtTime(gainPerVoice, start + attack);
        env.gain.exponentialRampToValueAtTime(
          Math.max(0.0001, gainPerVoice * (isPad ? 0.72 : 0.32)),
          start + Math.max(attack + 0.08, durationSec * 0.85)
        );
        env.gain.exponentialRampToValueAtTime(0.0001, start + durationSec + 0.24);

        osc1.connect(filt);
        osc2.connect(osc2Gain);
        osc2Gain.connect(filt);
        filt.connect(env);
        env.connect(bus.input);

        osc1.start(start);
        osc2.start(start);
        const stopAt = start + durationSec + 0.28;
        osc1.stop(stopAt);
        osc2.stop(stopAt);
      });

      this._pulseMeter("chords", vel * 0.92);
    }

    triggerMelodyNote(pitch, durationSec = 0.48, velocity = 96, when = null, instrumentName = null) {
      const ctx = this.ensureContext();
      const t0 = when ?? ctx.currentTime + 0.002;
      const bus = this.buses.vocal;
      if (!bus) return;
      const inst = instrumentName || bus.instrument || "airy_pop";
      const vel = clamp(velocity / 127, 0.15, 1.0);
      const freq = midiToFreq(pitch);
      const dur = Math.max(0.11, durationSec);

      const osc = ctx.createOscillator();
      const sub = ctx.createOscillator();
      osc.type = inst.includes("choir") || inst.includes("dreamy") ? "triangle" : "sawtooth";
      sub.type = "sine";
      osc.frequency.setValueAtTime(freq, t0);
      sub.frequency.setValueAtTime(freq, t0);

      // Gentle expressive vibrato
      const lfo = ctx.createOscillator();
      const lfoGain = ctx.createGain();
      lfo.frequency.value = 5.4;
      lfoGain.gain.setValueAtTime(0.0, t0);
      lfoGain.gain.linearRampToValueAtTime(freq * 0.0045, t0 + Math.min(0.24, dur * 0.6));
      lfo.connect(lfoGain);
      lfoGain.connect(osc.frequency);
      lfoGain.connect(sub.frequency);

      // Warm vocal formant shaping
      const formant1 = ctx.createBiquadFilter();
      formant1.type = "bandpass";
      formant1.frequency.setValueAtTime(inst.includes("choir") ? 720 : 940, t0);
      formant1.Q.value = 1.9;

      const lowpass = ctx.createBiquadFilter();
      lowpass.type = "lowpass";
      lowpass.frequency.setValueAtTime(inst.includes("folk") ? 2400 : 3200, t0);

      const env = ctx.createGain();
      const peak = 0.26 * vel;
      env.gain.setValueAtTime(0.0001, t0);
      env.gain.linearRampToValueAtTime(peak, t0 + 0.024);
      env.gain.setValueAtTime(peak * 0.85, t0 + Math.max(0.03, dur * 0.78));
      env.gain.exponentialRampToValueAtTime(0.0001, t0 + dur + 0.12);

      const formantMix = ctx.createGain();
      formantMix.gain.value = 0.55;
      const bodyMix = ctx.createGain();
      bodyMix.gain.value = 0.52;

      osc.connect(formant1);
      formant1.connect(formantMix);
      formantMix.connect(env);

      sub.connect(lowpass);
      osc.connect(lowpass);
      lowpass.connect(bodyMix);
      bodyMix.connect(env);

      env.connect(bus.input);

      osc.start(t0);
      sub.start(t0);
      lfo.start(t0);
      const stopAt = t0 + dur + 0.16;
      osc.stop(stopAt);
      sub.stop(stopAt);
      lfo.stop(stopAt);

      this._pulseMeter("vocal", vel * 0.95);
    }

    triggerBassNote(pitch, durationSec = 0.36, velocity = 95, when = null, instrumentName = null) {
      const ctx = this.ensureContext();
      const t0 = when ?? ctx.currentTime + 0.002;
      const bus = this.buses.bass;
      if (!bus) return;
      const inst = instrumentName || bus.instrument || "funky_bass";
      const vel = clamp(velocity / 127, 0.15, 1.0);
      const freq = midiToFreq(pitch);
      const dur = Math.max(0.1, durationSec);

      const sub = ctx.createOscillator();
      const harm = ctx.createOscillator();
      sub.type = "sine";
      harm.type = inst.includes("sub") || inst.includes("upright") ? "triangle" : "sawtooth";
      sub.frequency.setValueAtTime(freq, t0);
      harm.frequency.setValueAtTime(freq, t0);

      const filt = ctx.createBiquadFilter();
      filt.type = "lowpass";
      const startCut = inst.includes("funky") || inst.includes("pick") || inst.includes("synth") ? 1350 : 620;
      filt.frequency.setValueAtTime(startCut, t0);
      filt.frequency.exponentialRampToValueAtTime(240, t0 + Math.min(0.28, dur));
      filt.Q.value = inst.includes("funky") ? 3.2 : 1.4;

      const env = ctx.createGain();
      const peak = 0.36 * vel;
      env.gain.setValueAtTime(0.0001, t0);
      env.gain.linearRampToValueAtTime(peak, t0 + 0.008);
      env.gain.exponentialRampToValueAtTime(Math.max(0.0001, peak * 0.45), t0 + dur * 0.85);
      env.gain.exponentialRampToValueAtTime(0.0001, t0 + dur + 0.08);

      const harmGain = ctx.createGain();
      harmGain.gain.value = inst.includes("sub") ? 0.25 : 0.5;

      sub.connect(env);
      harm.connect(harmGain);
      harmGain.connect(filt);
      filt.connect(env);
      env.connect(bus.input);

      sub.start(t0);
      harm.start(t0);
      const stopAt = t0 + dur + 0.11;
      sub.stop(stopAt);
      harm.stop(stopAt);

      this._pulseMeter("bass", vel * 0.9);
    }

    triggerArpNote(pitch, durationSec = 0.24, velocity = 72, when = null, instrumentName = null) {
      const ctx = this.ensureContext();
      const t0 = when ?? ctx.currentTime + 0.002;
      const bus = this.buses.arp;
      if (!bus) return;
      const inst = instrumentName || bus.instrument || "brass_bell_arp";
      const vel = clamp(velocity / 127, 0.12, 1.0);
      const freq = midiToFreq(pitch);
      const dur = Math.max(0.09, durationSec);

      const osc = ctx.createOscillator();
      const over = ctx.createOscillator();
      const isPulse = inst.includes("cyber") || inst.includes("pulse");
      const isPluck = inst.includes("pluck") || inst.includes("harp");
      osc.type = isPulse ? "square" : "triangle";
      over.type = "sine";
      osc.frequency.setValueAtTime(freq, t0);
      over.frequency.setValueAtTime(freq * (isPluck ? 3.0 : 2.0), t0);

      const filt = ctx.createBiquadFilter();
      filt.type = "lowpass";
      filt.frequency.setValueAtTime(isPulse ? 3600 : 4800, t0);
      filt.frequency.exponentialRampToValueAtTime(920, t0 + dur + 0.08);

      const overGain = ctx.createGain();
      overGain.gain.setValueAtTime(0.26, t0);
      overGain.gain.exponentialRampToValueAtTime(0.01, t0 + Math.min(0.14, dur));

      const env = ctx.createGain();
      const peak = 0.2 * vel;
      env.gain.setValueAtTime(0.0001, t0);
      env.gain.linearRampToValueAtTime(peak, t0 + 0.004);
      env.gain.exponentialRampToValueAtTime(0.0001, t0 + dur + 0.14);

      osc.connect(filt);
      over.connect(overGain);
      overGain.connect(filt);
      filt.connect(env);
      env.connect(bus.input);

      osc.start(t0);
      over.start(t0);
      const stopAt = t0 + dur + 0.18;
      osc.stop(stopAt);
      over.stop(stopAt);

      this._pulseMeter("arp", vel * 0.85);
    }

    triggerDrum(lane, velocity = 104, when = null, instrumentName = null) {
      const ctx = this.ensureContext();
      const t0 = when ?? ctx.currentTime + 0.002;
      const bus = this.buses.drums;
      if (!bus) return;
      const inst = instrumentName || bus.instrument || "retro_linn";
      const vel = clamp(velocity / 127, 0.18, 1.0);

      if (lane === "kick") {
        const osc = ctx.createOscillator();
        const env = ctx.createGain();
        osc.type = "sine";
        const startHz = inst.includes("toms") ? 128 : 152;
        const endHz = inst.includes("toms") ? 56 : 44;
        osc.frequency.setValueAtTime(startHz, t0);
        osc.frequency.exponentialRampToValueAtTime(endHz, t0 + 0.095);

        env.gain.setValueAtTime(0.0001, t0);
        env.gain.linearRampToValueAtTime(0.62 * vel, t0 + 0.003);
        env.gain.exponentialRampToValueAtTime(0.0001, t0 + (inst.includes("toms") ? 0.34 : 0.24));

        osc.connect(env);
        env.connect(bus.input);
        osc.start(t0);
        osc.stop(t0 + 0.36);

        // Kick drives live sidechain ducking on harmonic/bass buses
        this._triggerSidechain(t0);
      } else if (lane === "snare") {
        // Noise snap
        const src = ctx.createBufferSource();
        src.buffer = this.noiseBuffer;
        const hp = ctx.createBiquadFilter();
        hp.type = "highpass";
        hp.frequency.value = inst.includes("brush") ? 2600 : 1200;
        const nEnv = ctx.createGain();
        const decay = inst.includes("gated") ? 0.24 : inst.includes("brush") ? 0.18 : 0.14;
        nEnv.gain.setValueAtTime(0.32 * vel, t0);
        nEnv.gain.exponentialRampToValueAtTime(0.0001, t0 + decay);
        src.connect(hp);
        hp.connect(nEnv);
        nEnv.connect(bus.input);
        src.start(t0);
        src.stop(t0 + decay + 0.02);

        // Pitched drum shell body
        const body = ctx.createOscillator();
        body.type = "triangle";
        body.frequency.setValueAtTime(205, t0);
        body.frequency.exponentialRampToValueAtTime(118, t0 + 0.07);
        const bEnv = ctx.createGain();
        bEnv.gain.setValueAtTime(0.28 * vel, t0);
        bEnv.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.09);
        body.connect(bEnv);
        bEnv.connect(bus.input);
        body.start(t0);
        body.stop(t0 + 0.11);
      } else if (lane === "chh" || lane === "ohh") {
        const src = ctx.createBufferSource();
        src.buffer = this.noiseBuffer;
        const hp = ctx.createBiquadFilter();
        hp.type = "highpass";
        hp.frequency.value = lane === "chh" ? 7400 : 6200;
        const env = ctx.createGain();
        const dur = lane === "chh" ? 0.052 : 0.24;
        env.gain.setValueAtTime((lane === "chh" ? 0.16 : 0.2) * vel, t0);
        env.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
        src.connect(hp);
        hp.connect(env);
        env.connect(bus.input);
        src.start(t0);
        src.stop(t0 + dur + 0.02);
      } else if (lane === "clap") {
        const offsets = [0, 0.011, 0.022];
        offsets.forEach((off, idx) => {
          const src = ctx.createBufferSource();
          src.buffer = this.noiseBuffer;
          const bp = ctx.createBiquadFilter();
          bp.type = "bandpass";
          bp.frequency.value = 1650;
          bp.Q.value = 1.6;
          const env = ctx.createGain();
          const tail = idx === offsets.length - 1 ? 0.15 : 0.032;
          env.gain.setValueAtTime(0.24 * vel, t0 + off);
          env.gain.exponentialRampToValueAtTime(0.0001, t0 + off + tail);
          src.connect(bp);
          bp.connect(env);
          env.connect(bus.input);
          src.start(t0 + off);
          src.stop(t0 + off + tail + 0.02);
        });
      }

      this._pulseMeter("drums", vel * 0.96);
    }

    // Direct 0ms Interactive Audition Helpers
    previewChord(voicing, _symbol) {
      if (!Array.isArray(voicing) || !voicing.length) return;
      this.triggerChord(voicing, 1.15, 92, null);
    }

    previewNote(pitch, trackName = "vocal") {
      if (trackName === "bass") {
        this.triggerBassNote(pitch, 0.42, 102, null);
      } else if (trackName === "arp") {
        this.triggerArpNote(pitch, 0.34, 88, null);
      } else {
        this.triggerMelodyNote(pitch, 0.45, 98, null);
      }
    }

    previewDrum(lane) {
      this.triggerDrum(lane, 108, null);
    }

    // ------------------------------------------------------------------
    // Lookahead Full-Blueprint / Single-Section Sequencer
    // ------------------------------------------------------------------

    setBlueprint(blueprint) {
      this.blueprint = blueprint;
      if (blueprint && Array.isArray(blueprint.tracks_mix)) {
        this.applyTracksMix(blueprint.tracks_mix);
      }
      this._rebuildTimeline();
    }

    _rebuildTimeline() {
      this._timeline = [];
      if (!this.blueprint || !Array.isArray(this.blueprint.sections)) {
        this._totalSteps16 = 16;
        return;
      }
      const sections = this.sectionOnlyId
        ? this.blueprint.sections.filter((s) => s.id === this.sectionOnlyId)
        : this.blueprint.sections;
      const list = sections.length ? sections : this.blueprint.sections;

      let cursorBeats = 0;
      for (const sec of list) {
        const bars = Math.max(1, Number(sec.bars || 4));
        const durBeats = bars * 4;
        this._timeline.push({
          section: sec,
          startBeat: cursorBeats,
          endBeat: cursorBeats + durBeats,
          startStep16: Math.round(cursorBeats * 4),
          endStep16: Math.round((cursorBeats + durBeats) * 4),
        });
        cursorBeats += durBeats;
      }
      this._totalSteps16 = Math.max(16, Math.round(cursorBeats * 4));
    }

    _startAmbience() {
      this._stopAmbience();
      if (!this.ctx || !this.blueprint) return;
      const tex = this.blueprint.ambience_texture || "none";
      if (tex === "none") return;

      const src = this.ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      src.loop = true;

      const filt = this.ctx.createBiquadFilter();
      const gain = this.ctx.createGain();

      if (tex === "night_rain") {
        filt.type = "bandpass";
        filt.frequency.value = 1850;
        filt.Q.value = 0.7;
        gain.gain.value = 0.018;
      } else if (tex === "ocean_wave") {
        filt.type = "lowpass";
        filt.frequency.value = 540;
        gain.gain.value = 0.025;
      } else {
        // vinyl_breeze
        filt.type = "bandpass";
        filt.frequency.value = 3400;
        filt.Q.value = 1.2;
        gain.gain.value = 0.009;
      }

      src.connect(filt);
      filt.connect(gain);
      gain.connect(this.masterBus);
      src.start();
      this._ambienceNode = src;
      this._ambienceGain = gain;
    }

    _stopAmbience() {
      if (this._ambienceNode) {
        try {
          this._ambienceNode.stop();
        } catch (_e) {}
        this._ambienceNode.disconnect();
        this._ambienceNode = null;
      }
      if (this._ambienceGain) {
        this._ambienceGain.disconnect();
        this._ambienceGain = null;
      }
    }

    play(blueprint, options = {}) {
      const ctx = this.ensureContext();
      this.stop();
      if (blueprint) {
        this.blueprint = blueprint;
      }
      if (!this.blueprint || !Array.isArray(this.blueprint.sections) || !this.blueprint.sections.length) {
        return;
      }
      this.sectionOnlyId = options.sectionId || null;
      if (typeof options.loop === "boolean") {
        this.loop = options.loop;
      }
      this._onTick = options.onTick || this._onTick;
      this._onEnded = options.onEnded || this._onEnded;

      this.applyTracksMix(this.blueprint.tracks_mix || []);
      this._rebuildTimeline();

      this.isPlaying = true;
      this._currentStep16 = 0;
      this._playheadBeat = 0;
      this._nextStepTime = ctx.currentTime + 0.04;
      this._startAmbience();

      this._timerId = global.setInterval(() => this._scheduler(), this.lookaheadMs);
    }

    stop() {
      this.isPlaying = false;
      if (this._timerId !== null) {
        global.clearInterval(this._timerId);
        this._timerId = null;
      }
      this._stopAmbience();
      this._currentStep16 = 0;
      this._playheadBeat = 0;
    }

    _scheduler() {
      if (!this.isPlaying || !this.ctx || !this.blueprint) return;
      const bpm = clamp(Number(this.blueprint.bpm || 108), 48, 220);
      const secPerBeat = 60.0 / bpm;
      const secPerStep16 = secPerBeat / 4.0;

      while (this._nextStepTime < this.ctx.currentTime + this.scheduleAheadSec) {
        if (this._currentStep16 >= this._totalSteps16) {
          if (this.loop || this.blueprint.game_loop_mode) {
            this._currentStep16 = 0;
          } else {
            this.stop();
            if (typeof this._onEnded === "function") this._onEnded();
            return;
          }
        }
        this._scheduleStep(this._currentStep16, this._nextStepTime, secPerBeat);
        this._nextStepTime += secPerStep16;
        this._currentStep16 += 1;
      }
    }

    _scheduleStep(globalStep16, when, secPerBeat) {
      const entry = this._timeline.find(
        (item) => globalStep16 >= item.startStep16 && globalStep16 < item.endStep16
      );
      if (!entry) return;

      const sec = entry.section;
      const localStep16 = globalStep16 - entry.startStep16;
      const localBeat = localStep16 * 0.25;
      const stepInBar = localStep16 % 16;
      const globalBeat = globalStep16 * 0.25;

      // 1. Drums (16-step per bar repeating across section bars)
      const grid = sec.drum_grid || {};
      for (const lane of ["kick", "snare", "chh", "ohh", "clap"]) {
        const arr = grid[lane];
        if (Array.isArray(arr) && arr[stepInBar]) {
          const accent = stepInBar % 4 === 0 ? 112 : 88;
          this.triggerDrum(lane, accent, when);
        }
      }

      // 2. Chords
      const chords = sec.chords || [];
      let activeChordSymbol = "";
      for (const ch of chords) {
        const chBeat = Number(ch.beat ?? Number(ch.bar || 0) * 4);
        const chDur = Number(ch.duration ?? 4.0);
        if (localBeat >= chBeat - 0.001 && localBeat < chBeat + chDur - 0.001) {
          activeChordSymbol = ch.symbol || "";
        }
        if (Math.abs(chBeat - localBeat) < 0.06) {
          this.triggerChord(
            ch.midi_voicing || [],
            Math.max(0.4, chDur * secPerBeat * 0.94),
            Math.round(74 + Number(sec.energy || 0.6) * 28),
            when
          );
        }
      }

      // 3. Bass Notes
      for (const bn of sec.bass_notes || []) {
        if (Math.abs(Number(bn.beat || 0) - localBeat) < 0.06) {
          this.triggerBassNote(
            Number(bn.pitch || 40),
            Math.max(0.12, Number(bn.duration || 0.4) * secPerBeat),
            Number(bn.velocity || 96),
            when
          );
        }
      }

      // 4. Melody / Vocal Guide Notes
      for (const mn of sec.melody_notes || []) {
        if (Math.abs(Number(mn.beat || 0) - localBeat) < 0.06) {
          this.triggerMelodyNote(
            Number(mn.pitch || 64),
            Math.max(0.12, Number(mn.duration || 0.5) * secPerBeat),
            Number(mn.velocity || 96),
            when
          );
        }
      }

      // 5. Arp Notes
      for (const an of sec.arp_notes || []) {
        if (Math.abs(Number(an.beat || 0) - localBeat) < 0.06) {
          this.triggerArpNote(
            Number(an.pitch || 72),
            Math.max(0.1, Number(an.duration || 0.25) * secPerBeat),
            Number(an.velocity || 70),
            when
          );
        }
      }

      // Schedule UI tick aligned closely with audible time
      const delayMs = Math.max(0, Math.round((when - this.ctx.currentTime) * 1000));
      global.setTimeout(() => {
        if (!this.isPlaying) return;
        this._playheadBeat = globalBeat;
        if (typeof this._onTick === "function") {
          this._onTick({
            globalBeat,
            totalBeats: this._totalSteps16 * 0.25,
            sectionId: sec.id,
            sectionBeat: localBeat,
            stepInBar,
            barInSection: Math.floor(localBeat / 4),
            chordSymbol: activeChordSymbol,
          });
        }
      }, delayMs);
    }
  }

  // --------------------------------------------------------------------
  // Zero-Dependency Microphone PCM -> 16-bit WAV Recorder (Hum-to-Song)
  // --------------------------------------------------------------------

  function encodeMonoWav16(samplesFloat32, sampleRate) {
    const numSamples = samplesFloat32.length;
    const buffer = new ArrayBuffer(44 + numSamples * 2);
    const view = new DataView(buffer);

    function writeString(offset, str) {
      for (let i = 0; i < str.length; i += 1) {
        view.setUint8(offset + i, str.charCodeAt(i));
      }
    }

    writeString(0, "RIFF");
    view.setUint32(4, 36 + numSamples * 2, true);
    writeString(8, "WAVE");
    writeString(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM
    view.setUint16(22, 1, true); // Mono
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(36, "data");
    view.setUint32(40, numSamples * 2, true);

    let offset = 44;
    for (let i = 0; i < numSamples; i += 1) {
      const s = clamp(samplesFloat32[i], -1, 1);
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      offset += 2;
    }
    return new Blob([buffer], { type: "audio/wav" });
  }

  class MuseHumRecorder {
    constructor() {
      this.stream = null;
      this.ctx = null;
      this.source = null;
      this.processor = null;
      this.chunks = [];
      this.sampleRate = 44100;
      this.isRecording = false;
      this.level = 0;
    }

    async start(onLevel) {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error("Microphone capture is unavailable in this browser context.");
      }
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: true,
        },
      });
      const AudioCtx = global.AudioContext || global.webkitAudioContext;
      this.ctx = new AudioCtx();
      this.sampleRate = this.ctx.sampleRate || 44100;
      this.source = this.ctx.createMediaStreamSource(this.stream);
      this.processor = this.ctx.createScriptProcessor(2048, 1, 1);
      this.chunks = [];
      this.isRecording = true;

      this.processor.onaudioprocess = (ev) => {
        if (!this.isRecording) return;
        const input = ev.inputBuffer.getChannelData(0);
        const copy = new Float32Array(input.length);
        let sumSq = 0;
        for (let i = 0; i < input.length; i += 1) {
          copy[i] = input[i];
          sumSq += input[i] * input[i];
        }
        this.chunks.push(copy);
        this.level = Math.min(1, Math.sqrt(sumSq / input.length) * 4.5);
        if (typeof onLevel === "function") onLevel(this.level);
      };

      this.source.connect(this.processor);
      this.processor.connect(this.ctx.destination);
    }

    async stop() {
      this.isRecording = false;
      if (this.processor) {
        this.processor.disconnect();
        this.processor = null;
      }
      if (this.source) {
        this.source.disconnect();
        this.source = null;
      }
      if (this.stream) {
        this.stream.getTracks().forEach((t) => t.stop());
        this.stream = null;
      }
      const sr = this.sampleRate;
      if (this.ctx) {
        try {
          await this.ctx.close();
        } catch (_e) {}
        this.ctx = null;
      }

      const totalLen = this.chunks.reduce((acc, c) => acc + c.length, 0);
      const merged = new Float32Array(totalLen);
      let pos = 0;
      for (const c of this.chunks) {
        merged.set(c, pos);
        pos += c.length;
      }
      this.chunks = [];
      this.level = 0;
      return encodeMonoWav16(merged, sr);
    }
  }

  global.MuseWebSynth = MuseWebSynth;
  global.MuseHumRecorder = MuseHumRecorder;
})(window);
