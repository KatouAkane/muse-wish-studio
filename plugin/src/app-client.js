import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';
import { z } from 'zod';

const app = new App({ name: '音愿迷你调音台', version: '1.0.0' }, {});
const root = document.getElementById('app');

const QUICK_REFINE_PRESETS = [
  '把此段副歌做得更燃并加入爵士七九替代和弦',
  '修复此段歌词倒字与节奏重音冲突，保留情绪原意',
  '换用更具体日常的生活物件意象，彻底去除套话感',
  '精简歌词留白并拉大旋律动态起伏',
];

const LANG_LABELS = {
  zh: '中文 · 四声防倒字',
  ja: '日语 · Mora 对拍',
  en: '英语 · 重音对齐',
  zh_en: '中英双语混唱',
  ja_en: '日英双语混唱',
};

const state = {
  snapshot: null,
  loading: true,
  busyAction: '',
  error: null,
  toast: null,
  toastType: 'ok',
  hostCaps: {},
  selectedSectionId: null,
  refineInstruction: '',
  wishOpen: false,
  wishText: '',
  wishPack: '',
  wishLang: 'zh',
  wishMeter: '4/4',
  wishVocal: 'female',
  wishGameLoop: false,
  // Playback state
  playingMode: null, // null | 'synth' | 'wav'
  playingSectionId: null,
  activeBeat: 0,
  totalBeats: 1,
  activePlaySectionId: null,
  wavDataUri: null,
  wavProjectId: null,
  wavDurationSec: 0,
  wavTotalSec: 0,
};

let toastTimer = null;
let sawToolResult = false;
let wavAudioEl = null;

// =========================================================================
// Built-in CSP-safe WebAudio Poly-Synth (zero external assets)
// =========================================================================

function midiToFreq(midi) {
  return 440 * Math.pow(2, (Number(midi) - 69) / 12);
}

class MiniWishSynth {
  constructor() {
    this.ctx = null;
    this.master = null;
    this.noiseBuf = null;
    this.isPlaying = false;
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
      const AC = window.AudioContext || window.webkitAudioContext;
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

  triggerChord(midiList, durSec = 1.2, vel = 78, when = null) {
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

  triggerTone(pitch, durSec, vel, when, type = 'sine', cutoff = 2800, gainMul = 0.22) {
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

  triggerDrum(lane, vel, when) {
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

  play(blueprint, { sectionId = null, onTick = null, onEnded = null } = {}) {
    this.stop();
    const ctx = this.ensureCtx();
    const allSecs = Array.isArray(blueprint?.sections) ? blueprint.sections : [];
    const targetSecs = sectionId ? allSecs.filter((s) => s.id === sectionId) : allSecs;
    if (!targetSecs.length) return;

    this.blueprint = blueprint;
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
    this.currentStep16 = 0;
    this.nextStepTime = ctx.currentTime + 0.04;
    this.isPlaying = true;
    this.timerId = window.setInterval(() => this.scheduler(), 28);
  }

  updateLevels() {
    const tracks = this.blueprint?.tracks_mix || [];
    const solo = tracks.some(t => t.solo);
    for (const t of tracks) {
      const bus = this.channels?.get(t.name);
      if (bus) bus.level.gain.setTargetAtTime(t.mute || (solo && !t.solo) ? 0 : 10 ** (t.gain_db / 20), this.ctx.currentTime, 0.008);
    }
  }

  stop() {
    for (const {level, pan} of this.channels?.values() || []) {
      level.disconnect();
      pan.disconnect();
    }
    this.channels?.clear();
    this.isPlaying = false;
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
        this.stop();
        if (typeof this.onEnded === 'function') this.onEnded();
        return;
      }
      this.scheduleStep(this.currentStep16, this.nextStepTime, secPerBeat);
      this.nextStepTime += secPerStep16;
      this.currentStep16 += 1;
    }
  }

  scheduleStep(globalStep16, when, secPerBeat) {
    const entry = this.timeline.find((e) => globalStep16 >= e.startStep16 && globalStep16 < e.endStep16);
    if (!entry) return;
    const sec = entry.section;
    const localStep16 = globalStep16 - entry.startStep16;
    const localBeat = localStep16 * 0.25;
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
        const notes = bass ? sec.bass_notes : track.name === 'arp' ? sec.arp_notes
          : ['vocal', 'melody'].includes(track.name) ? sec.melody_notes : sec.track_notes?.[track.name];
        for (const n of notes || []) {
          if (Math.round(n.beat * 4) !== localStep16) continue;
          if (n.lane || track.role === 'perc' || track.role === 'drums') {
            this.triggerDrum(n.lane || 'rim', n.velocity || 84, when);
            continue;
          }
          this.triggerTone(n.pitch, (n.duration ?? 0.25) * secPerBeat, n.velocity || 82, when,
            bass ? 'sawtooth' : track.name === 'arp' ? 'sine' : 'triangle', bass ? 620 : 3300, 0.19);
        }
      }
    }
    this.channelTarget = null;

    const delayMs = Math.max(0, Math.round((when - this.ctx.currentTime) * 1000));
    window.setTimeout(() => {
      if (!this.isPlaying) return;
      if (typeof this.onTick === 'function') {
        this.onTick({
          beat: globalStep16 * 0.25,
          totalBeats: this.totalSteps16 * 0.25,
          sectionId: sec.id,
        });
      }
    }, delayMs);
  }
}

const synth = new MiniWishSynth();

// =========================================================================
// Helpers & State Updates
// =========================================================================

function el(tag, attrs = null, ...children) {
  const node = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'className') node.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(node.style, v);
      else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === 'checked') node.checked = Boolean(v);
      else if (k === 'value') node.value = String(v);
      else if (k === 'disabled') node.disabled = Boolean(v);
      else node.setAttribute(k, String(v));
    }
  }
  for (const ch of children.flat()) {
    if (ch === undefined || ch === null || ch === false) continue;
    node.appendChild(typeof ch === 'string' || typeof ch === 'number' ? document.createTextNode(String(ch)) : ch);
  }
  return node;
}

function showToast(msg, type = 'ok', ms = 3600) {
  state.toast = msg;
  state.toastType = type;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    state.toast = null;
    render();
  }, ms);
  render();
}

function stopAllPlayback() {
  synth.stop();
  if (wavAudioEl) {
    try {
      wavAudioEl.pause();
      wavAudioEl.currentTime = 0;
    } catch {}
  }
  state.playingMode = null;
  state.playingSectionId = null;
  state.activePlaySectionId = null;
  state.activeBeat = 0;
}

function scoreTone(score, passed = null) {
  if (passed === false) return 'bad';
  if (score === null || score === undefined) return 'warn';
  const n = Number(score);
  if (n >= 85) return 'ok';
  if (n >= 70) return 'warn';
  return 'bad';
}

function applySnapshot(snap) {
  if (!snap || typeof snap !== 'object') return;
  const prevPid = state.snapshot?.active_project_id;
  state.snapshot = snap;
  state.loading = false;
  state.error = null;

  const ap = snap.active_project;
  if (prevPid !== snap.active_project_id) {
    stopAllPlayback();
    state.wavDataUri = null;
    state.wavProjectId = null;
    state.selectedSectionId = null;
  }

  if (ap && Array.isArray(ap.blueprint?.sections)) {
    const stillExists = ap.blueprint.sections.some((s) => s.id === state.selectedSectionId);
    if (!stillExists) {
      const chorus = ap.blueprint.sections.find((s) => String(s.kind).toLowerCase() === 'chorus');
      state.selectedSectionId = chorus?.id || ap.blueprint.sections[0]?.id || null;
    }
  } else {
    state.selectedSectionId = null;
    if (!snap.projects?.length) state.wishOpen = true;
  }

  render();
}

async function callServer(name, args = {}, busyLabel = '') {
  if (busyLabel) {
    state.busyAction = busyLabel;
    render();
  }
  try {
    const res = await app.callServerTool({ name, arguments: args });
    if (res?.isError) {
      const msg = res.content?.map((c) => c.text).join(' ') || `工具 ${name} 调用失败`;
      throw new Error(msg);
    }
    return res?.structuredContent ?? null;
  } finally {
    if (busyLabel) {
      state.busyAction = '';
      render();
    }
  }
}

// =========================================================================
// Actions
// =========================================================================

async function handleRefresh(projectId = null) {
  try {
    const snap = await callServer(
      'musewish_list_projects',
      projectId ? { projectId } : {},
      '刷新工程...'
    );
    if (snap) applySnapshot(snap);
  } catch (err) {
    showToast(`刷新失败：${err.message}`, 'err');
  }
}

async function handleSelectProject(projectId) {
  if (!projectId) return;
  try {
    const snap = await callServer('musewish_get_project_detail', { projectId }, '载入工程...');
    if (snap) applySnapshot(snap);
  } catch (err) {
    showToast(`载入工程失败：${err.message}`, 'err');
  }
}

async function handleQuickWish() {
  const wishText = state.wishText.trim();
  if (wishText.length < 2) {
    showToast('请先输入一句音乐愿望（至少 2 个字）', 'err');
    return;
  }
  try {
    const payload = {
      wishText,
      lang: state.wishLang,
      vocal: state.wishVocal,
      gameLoop: state.wishGameLoop,
      timeSig: state.wishMeter,
      form: state.wishGameLoop ? 'game_loop_64b' : 'sketch_45s',
      render: true,
    };
    if (state.wishPack) payload.pack = state.wishPack;
    const snap = await callServer('musewish_quick_wish', payload, '正在许愿作曲与渲染...');
    if (snap) {
      state.wishText = '';
      state.wishOpen = false;
      applySnapshot(snap);
      showToast(`已生成《${snap.active_project?.blueprint?.title || snap.active_project_id}》`);
    }
  } catch (err) {
    showToast(`许愿失败：${err.message}`, 'err');
  }
}

async function handleRunQa() {
  const pid = state.snapshot?.active_project_id;
  if (!pid) return;
  try {
    const snap = await callServer('musewish_run_qa', { projectId: pid }, '运行四维 QA 门禁...');
    if (snap) {
      applySnapshot(snap);
      const passed = snap.active_project?.qa_report?.passed;
      const score = snap.active_project?.qa_report?.overall_score;
      showToast(passed ? `四维 QA 通过（${score}/100）` : `QA 检出待优化项（${score}/100）`, passed ? 'ok' : 'err');
    }
  } catch (err) {
    showToast(`QA 执行失败：${err.message}`, 'err');
  }
}

async function handleRerollTrack(track, sectionId = null) {
  const pid = state.snapshot?.active_project_id;
  if (!pid) return;
  try {
    const snap = await callServer(
      'musewish_reroll_track',
      { projectId: pid, track, ...(sectionId ? { sectionId } : {}), render: false },
      `重抽 ${track}...`
    );
    if (snap) {
      applySnapshot(snap);
      showToast(`已重抽 ${sectionId ? `${sectionId} 的 ` : ''}${track} 声部，点击试听即可对比`);
    }
  } catch (err) {
    showToast(`单轨重抽失败：${err.message}`, 'err');
  }
}

async function handleToggleLock(sectionId, currentLocked) {
  const pid = state.snapshot?.active_project_id;
  if (!pid) return;
  const expectedRevision = state.snapshot?.active_project?.revision;
  try {
    const args = { projectId: pid, sectionId, locked: !currentLocked };
    if (Number.isInteger(expectedRevision) && expectedRevision > 0) {
      args.expectedRevision = expectedRevision;
    }
    const snap = await callServer(
      'musewish_toggle_section_lock',
      args,
      '更新段落锁...'
    );
    if (snap) {
      applySnapshot(snap);
      showToast(`${sectionId} 已${!currentLocked ? '锁定保护 ' : '解锁 '}`);
    }
  } catch (err) {
    showToast(`切换锁定失败：${err.message}`, 'err');
  }
}

function handlePlaySynth(sectionId = null) {
  const ap = state.snapshot?.active_project;
  if (!ap?.blueprint) return;

  if (state.playingMode === 'synth' && state.playingSectionId === sectionId) {
    stopAllPlayback();
    render();
    return;
  }

  stopAllPlayback();
  state.playingMode = 'synth';
  state.playingSectionId = sectionId;
  state.activePlaySectionId = sectionId || ap.blueprint.sections?.[0]?.id || null;
  state.activeBeat = 0;

  try {
    synth.play(ap.blueprint, {
      sectionId,
      onTick: ({ beat, totalBeats, sectionId: curSec }) => {
        state.activeBeat = beat;
        state.totalBeats = Math.max(1, totalBeats);
        state.activePlaySectionId = curSec;
        const fill = document.getElementById('mw-synth-fill');
        const label = document.getElementById('mw-synth-time');
        if (fill) fill.style.width = `${Math.min(100, (beat / state.totalBeats) * 100)}%`;
        if (label) label.textContent = `${curSec} · ${beat.toFixed(1)} / ${state.totalBeats.toFixed(0)} 拍`;
      },
      onEnded: () => {
        state.playingMode = null;
        state.playingSectionId = null;
        state.activePlaySectionId = null;
        render();
      },
    });
    render();
  } catch (err) {
    stopAllPlayback();
    showToast(`合成试听失败：${err.message}`, 'err');
  }
}

async function handleLoadWavPreview() {
  const pid = state.snapshot?.active_project_id;
  if (!pid) return;
  stopAllPlayback();
  try {
    const res = await callServer(
      'musewish_get_audio_snippet',
      { projectId: pid, maxSeconds: 14 },
      '载入渲染 WAV...'
    );
    if (!res?.available || !res?.data_uri) {
      showToast('尚未渲染 master.wav，可先点击「运行 QA / 渲染」或直接用 WebAudio 试听', 'err');
      return;
    }
    state.wavDataUri = res.data_uri;
    state.wavProjectId = pid;
    state.wavDurationSec = res.duration_sec;
    state.wavTotalSec = res.total_duration_sec;
    state.playingMode = 'wav';
    render();
    window.setTimeout(() => {
      const audio = document.getElementById('mw-wav-audio');
      if (audio) {
        wavAudioEl = audio;
        audio.play().catch(() => {});
      }
    }, 30);
  } catch (err) {
    showToast(`载入 WAV 失败：${err.message}`, 'err');
  }
}

function buildSectionRefinePrompt(ap, sec, customInstruction) {
  const bp = ap.blueprint;
  const chordsStr = (sec.chords || []).map((c) => c.symbol).filter(Boolean).join(' → ') || '未指定';
  const lyricsStr = (sec.lyrics_lines || []).join(' / ') || '（纯器乐段）';
  const inst = customInstruction.trim() || '优化本段旋律张力、和声色彩与三语词曲咬合，消除任何倒字或套话';
  return [
    `请使用 muse-wish 制作人技能定向精修共享工程 \`${ap.project_id}\`（《${bp.title}》）的段落 \`${sec.id}\`（${sec.label}，${sec.bars} 小节，语种=${bp.language_mode}）：`,
    `- **精修目标**：${inst}`,
    `- **当前和弦**：${chordsStr}`,
    `- **当前歌词**：${lyricsStr}`,
    `- **当前防倒字状态**：本段冲突音节=${sec.prosody_conflict_count}，全曲咬合分=${ap.prosody_overview?.prosody_score ?? '未测'}`,
    sec.locked ? `- 注意：该段落当前处于 locked 锁定状态，请先提示或按我的明确要求解锁后再改写。` : `- 请仅针对 \`${sec.id}\` 执行 \`studio_cli.py rewish\`（必要时附带去 AI 匠气的新歌词）并重新渲染过 4-Gate QA，完成后调用 \`open_musewish_console\` 刷新侧栏供我试听。`,
  ].join('\n');
}

async function handleSendSectionRefine(sec) {
  const ap = state.snapshot?.active_project;
  if (!ap || !sec) return;
  const promptText = buildSectionRefinePrompt(ap, sec, state.refineInstruction);

  if (state.hostCaps?.message) {
    try {
      await app.sendMessage({
        role: 'user',
        content: [{ type: 'text', text: promptText }],
      });
      state.refineInstruction = '';
      showToast(`已将段落 ${sec.id} 定向精修指令发给制作人`);
      return;
    } catch (err) {
      showToast(`发送消息失败：${err.message}`, 'err');
      return;
    }
  }

  // Fallback when in global view without an owning conversation
  try {
    await navigator.clipboard.writeText(promptText);
    showToast('当前为全局视图（无关联对话），已复制精修指令到剪贴板');
  } catch {
    showToast('当前为全局视图，请在对话侧栏中使用定向精修发送功能', 'err');
  }
}

async function handleAttachSectionContext(sec) {
  const ap = state.snapshot?.active_project;
  if (!ap || !sec || !state.hostCaps?.updateModelContext) return;
  const text = buildSectionRefinePrompt(ap, sec, state.refineInstruction || '围绕此段落继续讨论或调整编曲细节');
  try {
    await app.updateModelContext({
      content: [{ type: 'text', text }],
    });
    showToast(`已将段落 ${sec.id} 上下文附加到你的下一条消息`);
  } catch (err) {
    showToast(`附加上下文失败：${err.message}`, 'err');
  }
}

async function handleLaunchFullscreenStudio() {
  const pid = state.snapshot?.active_project_id || null;
  try {
    const res = await callServer(
      'musewish_ensure_studio_server',
      { ...(pid ? { projectId: pid } : {}), autoStart: true },
      '连接 127.0.0.1:8765...'
    );
    const targetUrl = res?.url || state.snapshot?.studio?.url || 'http://127.0.0.1:8765';
    if (state.snapshot?.studio && res) {
      state.snapshot.studio.online = Boolean(res.online);
    }
    if (!res?.online) {
      showToast(res?.error || `127.0.0.1:8765 暂未响应，请手动运行 scripts/start_studio.bat`, 'err', 4500);
      render();
      return;
    }
    if (state.hostCaps?.openLinks) {
      await app.openLink({ url: targetUrl });
      showToast(res.started ? '已自动拉起并在浏览器打开全屏工作台' : '正在浏览器打开全屏工作台');
    } else {
      try {
        await navigator.clipboard.writeText(targetUrl);
        showToast(`全屏工作台已在线，已复制地址：${targetUrl}`);
      } catch {
        showToast(`全屏工作台已在线：${targetUrl}`);
      }
    }
    render();
  } catch (err) {
    showToast(`唤起全屏工作台失败：${err.message}`, 'err');
  }
}

async function handleOpenProjectJsonTab() {
  const uri = state.snapshot?.active_project?.project_file_uri;
  if (!uri) return;
  try {
    const res = await app.request(
      {
        method: 'com.google.antigravity/toggle-aux-pane',
        params: { tabType: 'fileView', uri },
      },
      z.object({ isError: z.boolean().optional() }).passthrough()
    );
    if (res?.isError) {
      showToast('当前视图不支持侧栏文件标签，可在工作区直接查看 project.json', 'err');
    }
  } catch {
    showToast('宿主未启用侧栏文件视图扩展', 'err');
  }
}

// =========================================================================
// Render
// =========================================================================

function renderLyricsWithHighlights(sec) {
  const lines = Array.isArray(sec.lyrics_lines) ? sec.lyrics_lines : [];
  const tokens = Array.isArray(sec.lyric_tokens) ? sec.lyric_tokens : [];
  const badSet = new Set(tokens.filter((t) => t && t.prosody_ok === false && t.text).map((t) => t.text));

  if (!lines.length) {
    return el('div', { className: 'mw-muted' }, '器乐段落（无歌词）');
  }

  return el(
    'div',
    { className: 'mw-lyrics-preview' },
    lines.slice(0, 4).map((line) => {
      if (!badSet.size) return el('div', null, line);
      const parts = [];
      let buf = '';
      for (const ch of line) {
        if (badSet.has(ch)) {
          if (buf) {
            parts.push(buf);
            buf = '';
          }
          parts.push(el('span', { className: 'mw-token-bad', title: '检测到防倒字/拍位冲突' }, ch));
        } else {
          buf += ch;
        }
      }
      if (buf) parts.push(buf);
      return el('div', null, ...parts);
    })
  );
}

function renderGateDashboard(ap) {
  const qa = ap.qa_report;
  const p = ap.prosody_overview || {};
  const gates = qa?.gates || {};
  const g1 = gates.G1_true_peak;
  const g2 = gates.G2_loudness_dynamics;
  const g3 = gates.G3_harmonic_alignment;
  const g4 = gates.G4_prosody_and_cliche;

  const overallTone = qa ? scoreTone(qa.overall_score, qa.passed) : 'warn';
  const prosodyTone = scoreTone(p.prosody_score, p.passed);
  const linterTone = p.banned_p0_count > 0 ? 'bad' : scoreTone(p.linter_score ?? 100);

  const gateEntries = [
    { key: 'G1 真峰值防削波', g: g1 },
    { key: 'G2 响度与动态', g: g2 },
    { key: 'G3 强拍和声贴合', g: g3 },
    { key: 'G4 三语咬合去套话', g: g4 },
    { key: 'G5 音准与清晰度', g: gates.G5_acoustic_clarity },
  ];

  const issueLines = [];
  for (const iss of (p.issues || []).slice(0, 3)) {
    issueLines.push(`禁词提示：${typeof iss === 'string' ? iss : iss.phrase || iss.message || JSON.stringify(iss)}`);
  }
  for (const c of (p.prosody_conflicts || []).slice(0, 3)) {
    issueLines.push(
      `咬合冲突：${c.section_label || c.section_id || ''} 「${c.text || c.syllable || ''}」 ${c.hint || c.reason || ''}`.trim()
    );
  }

  return el(
    'section',
    { className: 'mw-card' },
    el(
      'div',
      { className: 'mw-card-head' },
      el('span', { className: 'mw-card-title' }, '防倒字与 4-Gate QA 评分'),
      el(
        'button',
        {
          className: 'mw-btn mw-btn-sm mw-btn-accent',
          disabled: Boolean(state.busyAction),
          onClick: handleRunQa,
        },
        qa ? '复跑 QA 门禁' : '离线渲染并跑 QA'
      )
    ),
    el(
      'div',
      { className: 'mw-kpi-grid' },
      el(
        'div',
        { className: 'mw-kpi' },
        el('span', { className: 'mw-kpi-label' }, '三语防倒字分'),
        el('span', { className: `mw-kpi-val ${prosodyTone}` }, p.prosody_score !== null && p.prosody_score !== undefined ? `${p.prosody_score}` : '—'),
        el('span', { className: 'mw-kpi-sub' }, `冲突音节 ${p.conflict_count ?? 0} · ${LANG_LABELS[p.mode] || p.mode || 'zh'}`)
      ),
      el(
        'div',
        { className: 'mw-kpi' },
        el('span', { className: 'mw-kpi-label' }, '去 AI 匠气词检'),
        el('span', { className: `mw-kpi-val ${linterTone}` }, p.linter_score !== null && p.linter_score !== undefined ? `${p.linter_score}` : p.banned_p0_count === 0 ? '100' : '—'),
        el('span', { className: 'mw-kpi-sub' }, p.banned_p0_count > 0 ? `命中 ${p.banned_p0_count} 个 P0 禁词` : '零 P0 禁词命中 ✓')
      ),
      el(
        'div',
        { className: 'mw-kpi' },
        el('span', { className: 'mw-kpi-label' }, '4-Gate 综合分'),
        el('span', { className: `mw-kpi-val ${overallTone}` }, qa ? `${qa.overall_score}` : '待测'),
        el('span', { className: 'mw-kpi-sub' }, qa ? (qa.passed ? '全部门禁 PASS ✓' : '存在待优化门禁') : '点击右上角渲染审计')
      )
    ),
    qa &&
      el(
        'div',
        { className: 'mw-gate-bars' },
        gateEntries.map(({ key, g }) => {
          const sc = Number(g?.score ?? 0);
          const tone = scoreTone(sc, g?.passed);
          return el(
            'div',
            { className: 'mw-gate-row', title: g?.summary || '' },
            el('div', { className: 'mw-gate-top' }, el('span', null, key), el('span', null, `${sc.toFixed(0)}`)),
            el('div', { className: 'mw-bar-bg' }, el('div', { className: `mw-bar-val ${tone}`, style: { width: `${Math.min(100, Math.max(4, sc))}%` } }))
          );
        })
      ),
    issueLines.length > 0 &&
      el(
        'div',
        { className: 'mw-issues-box' },
        el('strong', null, '检出待精修项（点击下方对应段落可一键发给制作人修正）：'),
        issueLines.map((ln) => el('div', null, `• ${ln}`))
      )
  );
}

function renderSectionsCard(ap) {
  const sections = ap.blueprint?.sections || [];
  const selectedSec = sections.find((s) => s.id === state.selectedSectionId) || null;
  const canMessage = Boolean(state.hostCaps?.message);
  const canUpdateCtx = Boolean(state.hostCaps?.updateModelContext);

  return el(
    'section',
    { className: 'mw-card' },
    el(
      'div',
      { className: 'mw-card-head' },
      el('span', { className: 'mw-card-title' }, `曲式段落与点击精修（${sections.length} 段）`),
      el('span', { className: 'mw-muted' }, '点击和弦试听 · 点击段落定向精修')
    ),
    el(
      'div',
      { className: 'mw-sections' },
      sections.map((sec) => {
        const isSelected = sec.id === state.selectedSectionId;
        const isPlayingThis = state.playingMode === 'synth' && state.activePlaySectionId === sec.id;
        return el(
          'div',
          {
            className: `mw-section-card ${isSelected ? 'selected' : ''} ${isPlayingThis ? 'playing' : ''}`,
            onClick: () => {
              state.selectedSectionId = sec.id;
              render();
            },
          },
          el(
            'div',
            { className: 'mw-sec-head' },
            el(
              'div',
              { className: 'mw-sec-left' },
              el('span', { className: 'mw-sec-name' }, `${sec.label} (${sec.id})`),
              el('span', { className: 'mw-pill' }, `${sec.bars} 小节`),
              el(
                'span',
                { className: 'mw-energy-bar', title: `能量 ${(Number(sec.energy || 0) * 100).toFixed(0)}%` },
                el('span', { className: 'mw-energy-fill', style: { width: `${Math.round(Number(sec.energy || 0.5) * 100)}%` } })
              ),
              sec.prosody_conflict_count > 0 &&
                el('span', { className: 'mw-pill bad' }, `${sec.prosody_conflict_count} 处冲突`),
              sec.locked && el('span', { className: 'mw-pill warn' }, '已锁定')
            ),
            el(
              'div',
              { className: 'mw-sec-actions' },
              el(
                'button',
                {
                  className: 'mw-btn mw-btn-sm',
                  onClick: (e) => {
                    e.stopPropagation();
                    handlePlaySynth(sec.id);
                  },
                },
                state.playingMode === 'synth' && state.playingSectionId === sec.id ? '停止' : '听此段'
              ),
              el(
                'button',
                {
                  className: 'mw-btn mw-btn-sm',
                  disabled: Boolean(state.busyAction),
                  title: sec.locked ? '点击解锁以允许局部再许愿' : '点击锁定保护此段落',
                  onClick: (e) => {
                    e.stopPropagation();
                    handleToggleLock(sec.id, sec.locked);
                  },
                },
                sec.locked ? '解锁' : '锁定'
              )
            )
          ),
          sec.chords?.length > 0 &&
            el(
              'div',
              { className: 'mw-chords-row' },
              sec.chords.map((ch) =>
                el(
                  'button',
                  {
                    type: 'button',
                    className: 'mw-chord-chip',
                    title: '点击实时发声试听和弦',
                    onClick: (e) => {
                      e.stopPropagation();
                      try {
                        synth.triggerChord(ch.midi_voicing || [], 1.1, 86);
                      } catch {}
                    },
                  },
                  ch.symbol || 'Chord'
                )
              )
            ),
          renderLyricsWithHighlights(sec)
        );
      })
    ),
    selectedSec &&
      el(
        'div',
        { className: 'mw-refine-panel' },
        el(
          'div',
          { className: 'mw-card-head' },
          el('strong', null, `定向精修：${selectedSec.label} (${selectedSec.id})`),
          el('span', { className: `mw-pill ${canMessage ? 'cyan' : 'warn'}` }, canMessage ? '对话通道已连接' : '全局视图 · 复制模式')
        ),
        el(
          'div',
          { className: 'mw-chips' },
          QUICK_REFINE_PRESETS.map((preset) =>
            el(
              'button',
              {
                type: 'button',
                className: 'mw-chip-btn',
                onClick: () => {
                  state.refineInstruction = preset;
                  render();
                },
              },
              preset
            )
          )
        ),
        el('textarea', {
          className: 'mw-textarea',
          placeholder: `输入对 ${selectedSec.id} 的定向修改建议（例如：副歌升高二度、换用“便利店温汽水”画面重写第二句、修复倒字...）`,
          value: state.refineInstruction,
          onInput: (e) => {
            state.refineInstruction = e.target.value;
          },
        }),
        el(
          'div',
          { className: 'mw-toolbar' },
          el(
            'button',
            {
              className: 'mw-btn mw-btn-primary',
              onClick: () => handleSendSectionRefine(selectedSec),
            },
            canMessage ? '发给制作人定向精修' : '复制定向精修指令'
          ),
          canUpdateCtx &&
            el(
              'button',
              {
                className: 'mw-btn',
                onClick: () => handleAttachSectionContext(selectedSec),
              },
              '附加为对话上下文'
            )
        ),
        el(
          'div',
          { className: 'mw-toolbar' },
          el('span', { className: 'mw-muted' }, '0-Token 本地单轨重抽：'),
          ap.blueprint.tracks_mix.map(t => t.name).map((trk) =>
            el(
              'button',
              {
                className: 'mw-btn mw-btn-sm',
                disabled: Boolean(state.busyAction) || selectedSec.locked,
                title: selectedSec.locked ? '请先解锁该段落' : `重抽 ${selectedSec.id} 的 ${trk} 轨`,
                onClick: () => handleRerollTrack(trk, selectedSec.id),
              },
              `${trk}`
            )
          )
        )
      )
  );
}

function glyph(name) {
  const paths = {
    wave: 'M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4',
    chip: 'M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3M9 19v3m6-3v3',
    retry: 'M20 10a8 8 0 1 0 0 5M20 4v6h-6',
    play: 'M6 4v16l14-8Z',
    stop: 'M5 5h14v14H5Z',
  };
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const path = document.createElementNS(svg.namespaceURI, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', paths[name]);
  svg.appendChild(path);
  return svg;
}

function renderMixer(bp) {
  const tracks = bp.tracks_mix || [];
  return el('section', {className:'mw-card'},
    el('div', {className:'mw-card-head'},
      el('strong', null, '分轨试听 · ' + tracks.length + ' / 24'),
      el('span', {className:'mw-muted'}, 'M / S 与增益仅用于本次试听')),
    el('div', {className:'mw-tracks'}, tracks.map((track, index) => {
      const toggle = (key, label) => el('button', {
        className: 'mw-btn mw-btn-sm', 'aria-pressed': String(Boolean(track[key])),
        'aria-label': track.label + (key === 'solo' ? ' 独奏' : ' 静音'),
        onClick: e => {
          track[key] = !track[key];
          e.currentTarget.setAttribute('aria-pressed', String(track[key]));
          synth.updateLevels();
        },
      }, label);
      const gain = el('output', null, track.gain_db.toFixed(1));
      return el('div', {className:'mw-track'},
        el('span', {className:'mw-muted'}, String(index + 1).padStart(2, '0')),
        el('div', {className:'mw-track-label', title:track.label + ' / ' + track.instrument},
          el('b', null, track.label || track.name), el('small', null, track.instrument)),
        toggle('mute', 'M'), toggle('solo', 'S'),
        el('input', { type:'range', min:-36, max:6, step:0.1, value:track.gain_db,
          'aria-label': track.label + ' 增益 dB', onInput: e => {
            track.gain_db = Number(e.target.value);
            gain.textContent = track.gain_db.toFixed(1);
            synth.updateLevels();
          }}), gain,
        el('button', { className:'mw-btn mw-btn-sm', 'aria-label':'重抽 ' + track.label,
          title:'重抽 ' + track.label, disabled:Boolean(state.busyAction),
          onClick: () => handleRerollTrack(track.name) }, glyph('retry')));
    })));
}

function renderQuickWishCard(packs) {
  return el(
    'section',
    { className: 'mw-card' },
    el(
      'div',
      { className: 'mw-card-head' },
      el('span', { className: 'mw-card-title' }, '侧栏快速许愿 · 短曲草稿'),
      state.snapshot?.projects?.length > 0 &&
        el(
          'button',
          {
            className: 'mw-btn mw-btn-sm',
            onClick: () => {
              state.wishOpen = false;
              render();
            },
          },
          '收起'
        )
    ),
    el('textarea', {
      className: 'mw-textarea',
      placeholder: '例：夏夜海风昭和 City Pop，便利店门口半罐温汽水与末班电车扶手，温暖松弛女声...',
      value: state.wishText,
      onInput: (e) => {
        state.wishText = e.target.value;
      },
    }),
    el(
      'div',
      { className: 'mw-form-grid' },
      el(
        'select',
        {
          className: 'mw-select',
          value: state.wishPack,
          onChange: (e) => {
            state.wishPack = e.target.value;
          },
        },
        el('option', { value: '' }, '自动匹配曲风包'),
        (packs || []).map((pk) => el('option', { value: pk.id }, `${pk.name} (${pk.default_bpm} BPM)`))
      ),
      el(
        'select',
        {
          className: 'mw-select',
          value: state.wishLang,
          onChange: (e) => {
            state.wishLang = e.target.value;
          },
        },
        Object.entries(LANG_LABELS).map(([k, lbl]) => el('option', { value: k }, lbl))
      ),
      el(
        'select',
        {
          className: 'mw-select',
          value: state.wishVocal,
          onChange: (e) => {
            state.wishVocal = e.target.value;
          },
        },
        el('option', { value: 'female' }, '女声导唱'),
        el('option', { value: 'male' }, '男声导唱'),
        el('option', { value: 'instrumental' }, '纯器乐 / 配乐')
      )
    ),
    el(
      'div',
      { className: 'mw-toolbar', style: { justifyContent: 'space-between' } },
      el('select', {className:'mw-select', 'aria-label':'许愿拍号', onChange:e => {state.wishMeter = e.target.value;}},
        ['4/4', '3/4', '6/8'].map(sig => el('option', {value:sig, ...(sig === state.wishMeter ? {selected:'selected'} : {})}, sig))),
      el(
        'label',
        { style: { display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', cursor: 'pointer' } },
        el('input', {
          type: 'checkbox',
          checked: state.wishGameLoop,
          onChange: (e) => {
            state.wishGameLoop = e.target.checked;
          },
        }),
        '游戏无缝循环模式'
      ),
      el(
        'button',
        {
          className: 'mw-btn mw-btn-primary',
          disabled: Boolean(state.busyAction),
          onClick: handleQuickWish,
        },
        state.busyAction ? `${state.busyAction}` : '立即许愿成曲并质检'
      )
    )
  );
}

function render() {
  root.innerHTML = '';
  const snap = state.snapshot;
  const ap = snap?.active_project || null;
  const projects = snap?.projects || [];
  const packs = snap?.packs || [];
  const studioOnline = Boolean(snap?.studio?.online);

  const shell = el('div', { className: 'mw-shell' });

  // 1. Header
  shell.appendChild(
    el(
      'header',
      { className: 'mw-header' },
      el(
        'div',
        { className: 'mw-brand' },
        el('span', { className: 'mw-brand-dot' }, glyph('wave')),
        el(
          'div',
          null,
          el('div', { className: 'mw-brand-title' }, '音愿迷你调音台 · MuseWish'),
          el(
            'div',
            { className: 'mw-brand-sub' },
            state.busyAction || `共享工作区 · ${projects.length} 个工程 · ${packs.length} 套 MIT 曲风包`
          )
        )
      ),
      el(
        'div',
        { className: 'mw-header-actions' },
        el('button', {
          className: 'mw-btn mw-btn-sm', disabled: Boolean(state.busyAction),
          onClick: async () => {
            try {
              const result = await callServer('musewish_free_vram', {}, '正在释放 AI 模型显存…');
              showToast(result?.evicted_model ? '已卸载 ' + result.evicted_model : '当前没有驻留模型');
            } catch (err) { showToast(err.message, 'err'); }
          }
        }, glyph('chip'), '释放 AI 模型显存'),
        el(
          'button',
          {
            className: 'mw-btn mw-btn-sm',
            disabled: Boolean(state.busyAction),
            onClick: () => {
              state.wishOpen = !state.wishOpen;
              render();
            },
          },
          state.wishOpen ? '收起许愿' : '新建许愿'
        ),
        el(
          'button',
          {
            className: 'mw-btn mw-btn-sm mw-btn-primary',
            disabled: Boolean(state.busyAction),
            title: '自动检测/拉起 127.0.0.1:8765 并打开全屏 Web DAW',
            onClick: handleLaunchFullscreenStudio,
          },
          el('span', { className: `mw-status-dot ${studioOnline ? 'online' : ''}` }),
          '全屏工作台'
        )
      )
    )
  );

  if(ap) {
    const labels={symbolic_whitebox:'白盒真采样',cosyvoice_2:'CosyVoice 2',openvoice_v2:'OpenVoice V2',
      ace_step_1_5:'ACE-Step 1.5',remote_gpu:'远程 Colab GPU · ACE',remote_cosyvoice_2:'远程 Colab · CosyVoice',
      remote_openvoice_v2:'远程 Colab · OpenVoice'};
    shell?.appendChild(el('div',{className:'mw-toolbar'},
      el('span',{className:'mw-pill ok'},'AI 模型显存 · Tier '+(snap?.tier??0)),
      el('select',{className:'mw-select mw-select-project','aria-label':'渲染引擎',disabled:Boolean(state.busyAction),
        onChange:async e=>{
          try {
            const next=await callServer('musewish_set_engine',{projectId:ap.project_id,engine:e?.target?.value,
              expectedRevision:ap.revision},'切换引擎…');
            if(next) applySnapshot(next);
          } catch(err){showToast(err.message,'err');render();}
        }}, Object.entries(labels).map(([value,label])=>el('option',{value,selected:value===ap.engine_mode},label)))));
  }

  // 2. Project Switcher Toolbar
  shell.appendChild(
    el(
      'div',
      { className: 'mw-toolbar' },
      el(
        'select',
        {
          className: 'mw-select mw-select-project',
          disabled: Boolean(state.busyAction) || !projects.length,
          value: snap?.active_project_id || '',
          onChange: (e) => handleSelectProject(e.target.value),
        },
        projects.length
          ? projects.map((p) =>
              el(
                'option',
                { value: p.project_id },
                `《${p.title}》 · ${p.bpm}BPM · ${p.language_mode}${p.qa_score !== null ? ` · QA ${p.qa_score}` : ''}`
              )
            )
          : el('option', { value: '' }, '尚无共享工程 — 点击「新建许愿」开始')
      ),
      el(
        'button',
        {
          className: 'mw-btn mw-btn-sm',
          disabled: Boolean(state.busyAction),
          onClick: () => handleRefresh(snap?.active_project_id || null),
        },
        '↻ 刷新'
      ),
      ap &&
        el(
          'button',
          {
            className: 'mw-btn mw-btn-sm',
            title: '在侧栏文件标签中查看 project.json',
            onClick: handleOpenProjectJsonTab,
          },
          'JSON'
        )
    )
  );

  if (state.wishOpen || (!state.loading && !ap)) {
    shell.appendChild(renderQuickWishCard(packs));
  }

  if (state.loading) {
    shell.appendChild(el('div', { className: 'mw-card mw-empty' }, '正在连接音愿工坊共享工程目录...'));
  } else if (state.error) {
    shell.appendChild(el('div', { className: 'mw-card mw-empty' }, `加载失败：${state.error}`));
  } else if (ap) {
    const bp = ap.blueprint;
    const playingFullSynth = state.playingMode === 'synth' && !state.playingSectionId;

    // 3. Hero Song & Transport Deck
    shell.appendChild(
      el(
        'section',
        { className: 'mw-card' },
        el(
          'div',
          { className: 'mw-card-head' },
          el(
            'div',
            null,
            el('h2', { className: 'mw-song-title' }, bp.title),
            bp.wish_text && el('p', { className: 'mw-wish-quote' }, `“${bp.wish_text}”`)
          ),
          el('span', { className: 'mw-pill cyan' }, `变体 ${ap.active_variant}`)
        ),
        el(
          'div',
          { className: 'mw-meta-row' },
          el('span', { className: 'mw-pill' }, `${bp.genre_pack_id}`),
          el('span', { className: 'mw-pill' }, `${bp.bpm} BPM · ${bp.time_sig}`),
          el('span', { className: 'mw-pill' }, `${bp.key_root} ${bp.scale_mode}`),
          el('span', { className: 'mw-pill' }, `${bp.language_mode} / ${bp.vocal_gender}`),
          bp.game_loop_mode && el('span', { className: 'mw-pill ok' }, '无缝游戏循环'),
          ap.has_master_wav && el('span', { className: 'mw-pill ok' }, 'WAV 已渲染'),
          ap.has_bundle_zip && el('span', { className: 'mw-pill cyan' }, 'ZIP 可商用包就绪')
        ),
        el(
          'div',
          { className: 'mw-transport' },
          el(
            'button',
            {
              className: 'mw-btn mw-btn-primary',
              onClick: () => handlePlaySynth(null),
            },
            glyph(playingFullSynth ? 'stop' : 'play'), playingFullSynth ? '停止合成试听' : '实时合成试听'
          ),
          el(
            'button',
            {
              className: 'mw-btn mw-btn-accent',
              disabled: Boolean(state.busyAction) || !ap.has_master_wav,
              title: ap.has_master_wav ? '加载 master.wav 的 CSP 安全试听片段' : '请先点击下方「离线渲染并跑 QA」生成 master.wav',
              onClick: handleLoadWavPreview,
            },
            '试听渲染 WAV'
          ),
          el(
            'div',
            { className: 'mw-progress-wrap' },
            el(
              'div',
              { className: 'mw-progress-track' },
              el('div', {
                id: 'mw-synth-fill',
                className: 'mw-progress-fill',
                style: {
                  width:
                    state.playingMode === 'synth'
                      ? `${Math.min(100, (state.activeBeat / Math.max(1, state.totalBeats)) * 100)}%`
                      : '0%',
                },
              })
            ),
            el(
              'div',
              { className: 'mw-progress-meta' },
              el(
                'span',
                { id: 'mw-synth-time' },
                state.playingMode === 'synth'
                  ? `${state.activePlaySectionId || ''} · ${state.activeBeat.toFixed(1)} 拍`
                  : `全曲 ${bp.total_bars} 小节 · 约 ${bp.duration_seconds}s`
              ),
              el('span', null, `ID: ${ap.project_id}`)
            )
          )
        ),
        state.wavDataUri &&
          state.wavProjectId === ap.project_id &&
          el(
            'div',
            { style: { display: 'flex', flexDirection: 'column', gap: '4px' } },
            el('audio', {
              id: 'mw-wav-audio',
              className: 'mw-wav-player',
              controls: 'true',
              src: state.wavDataUri,
            }),
            el(
              'span',
              { className: 'mw-muted' },
              `正在试听离线母带前 ${state.wavDurationSec}s 预览（全长 ${state.wavTotalSec}s · 点击「全屏工作台」可试听完整无损分轨）`
            )
          )
      )
    );

    shell.appendChild(renderMixer(bp));

    // 4. QA & Prosody Dashboard
    shell.appendChild(renderGateDashboard(ap));

    // 5. Interactive Sections + Targeted Refine via sendMessage
    shell.appendChild(renderSectionsCard(ap));
  }

  if (state.toast) {
    shell.appendChild(
      el('div', { className: `mw-toast ${state.toastType === 'err' ? 'err' : ''}` }, state.toast)
    );
  }

  root.appendChild(shell);
}

// =========================================================================
// MCP App Handshake (register all handlers BEFORE app.connect())
// =========================================================================

app.ontoolinput = () => {
  state.loading = true;
  render();
};

app.ontoolresult = (result) => {
  sawToolResult = true;
  if (result?.structuredContent) {
    applySnapshot(result.structuredContent);
  } else {
    state.loading = false;
    render();
  }
};

app.ontoolcancelled = () => {
  state.loading = false;
  state.busyAction = '';
  render();
};

app.onhostcontextchanged = (ctx) => {
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
};

render();

await app.connect();
const hostCtx = app.getHostContext();
if (hostCtx?.theme) applyDocumentTheme(hostCtx.theme);
if (hostCtx?.styles?.variables) applyHostStyleVariables(hostCtx.styles.variables);
state.hostCaps = app.getHostCapabilities() || {};
render();

// Fallback bootstrap if view opened before receiving an initial toolresult
window.setTimeout(() => {
  if (!sawToolResult && !state.snapshot) {
    handleRefresh();
  }
}, 450);
