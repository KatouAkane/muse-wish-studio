// Migrated from 273b6ec frontend/studio.js:413–765.
import type {Project,WireRecord} from './types.js';
  const NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
  const NOTE_TO_PC = {
    C: 0, "C#": 1, Db: 1, D: 2, "D#": 3, Eb: 3, E: 4, F: 5,
    "F#": 6, Gb: 6, G: 7, "G#": 8, Ab: 8, A: 9, "A#": 10, Bb: 10, B: 11,
  };
  const SCALE_SEMITONES = {
    major: [0, 2, 4, 5, 7, 9, 11],
    minor: [0, 2, 3, 5, 7, 8, 10],
    dorian: [0, 2, 3, 5, 7, 9, 10],
    pentatonic_major: [0, 2, 4, 7, 9],
    pentatonic_minor: [0, 3, 5, 7, 10],
  };

export function midiToNoteName(midi:number) {
    const m = Math.round(Number(midi || 60));
    const pc = ((m % 12) + 12) % 12;
    const oct = Math.floor(m / 12) - 1;
    return `${NOTE_NAMES[pc]}${oct}`;
  }

export function isBlackKey(midi:number) {
    return [1, 3, 6, 8, 10].includes(((midi % 12) + 12) % 12);
  }

export function getScalePitchClasses(keyRoot:string,scaleMode:string) {
    const rootPc = NOTE_TO_PC[keyRoot] ?? 0;
    const ivs = SCALE_SEMITONES[scaleMode] || SCALE_SEMITONES.major;
    return new Set(ivs.map((iv) => (rootPc + iv) % 12));
  }

export function escapeHtml(str:unknown) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

export function formatDuration(sec:number) {
    const s = Math.max(0, Math.round(Number(sec || 0)));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${m}:${String(rem).padStart(2, "0")}`;
  }

export function formatTimecode(globalBeat:number) {
    const b = Math.max(0, Number(globalBeat || 0));
    const bar = Math.floor(b / barLength()) + 1;
    const compound = getBlueprint()?.time_sig === "6/8";
    const beatInBar = Math.floor((b % barLength()) * (compound ? 2 : 1)) + 1;
    const step = Math.floor((b * 4) % (compound ? 2 : 4)) + 1;
    return `${String(bar).padStart(2, "0")}:${beatInBar}:${step}`;
  }

export function toneBadgeText(tok:WireRecord) {
    if (tok.lang === "zh") {
      const map = { 0: "轻", 1: "1ˉ", 2: "2ˊ", 3: "3ˇ", 4: "4ˋ" };
      return map[tok.tone_or_stress] || "·";
    }
    if (tok.lang === "ja") {
      return `${Number(tok.duration_beats || 0.5).toFixed(2)}b`;
    }
    const enMap = { 2: "S1", 1: "S2", 0: "w" };
    return enMap[tok.tone_or_stress] || "w";
  }

  // ====================================================================
  // 3. Instant-Audition Sandbox Blueprint (Zero Empty Screen on First Boot)
  // ====================================================================

export function buildSandboxProject():Project {
    const baseSections = [
      {
        id: "intro_1",
        kind: "Intro",
        label: "前奏 Intro",
        bars: 4,
        energy: 0.42,
        locked: false,
        chords: [
          { bar: 0, beat: 0, duration: 4, symbol: "Fmaj7", midi_voicing: [60, 64, 65, 69] },
          { bar: 1, beat: 4, duration: 4, symbol: "E7", midi_voicing: [59, 62, 64, 68] },
          { bar: 2, beat: 8, duration: 4, symbol: "Am7", midi_voicing: [60, 64, 67, 69] },
          { bar: 3, beat: 12, duration: 4, symbol: "Gm7", midi_voicing: [58, 62, 65, 67] },
        ],
        melody_notes: [
          { beat: 0, duration: 1.0, pitch: 69, velocity: 86 },
          { beat: 1, duration: 0.5, pitch: 72, velocity: 88 },
          { beat: 1.5, duration: 1.0, pitch: 74, velocity: 90 },
          { beat: 2.5, duration: 1.0, pitch: 72, velocity: 84 },
          { beat: 8, duration: 1.0, pitch: 69, velocity: 88 },
          { beat: 9, duration: 0.5, pitch: 67, velocity: 84 },
          { beat: 9.5, duration: 1.5, pitch: 65, velocity: 86 },
        ],
        bass_notes: [
          { beat: 0, duration: 1.2, pitch: 41, velocity: 92 },
          { beat: 2, duration: 0.9, pitch: 48, velocity: 88 },
          { beat: 4, duration: 1.2, pitch: 40, velocity: 92 },
          { beat: 6, duration: 0.9, pitch: 47, velocity: 88 },
          { beat: 8, duration: 1.2, pitch: 45, velocity: 92 },
          { beat: 10, duration: 0.9, pitch: 52, velocity: 88 },
          { beat: 12, duration: 1.2, pitch: 43, velocity: 92 },
          { beat: 14, duration: 0.9, pitch: 50, velocity: 88 },
        ],
        arp_notes: [
          { beat: 0, duration: 0.4, pitch: 72, velocity: 64 },
          { beat: 0.5, duration: 0.4, pitch: 76, velocity: 66 },
          { beat: 1, duration: 0.4, pitch: 77, velocity: 68 },
          { beat: 1.5, duration: 0.4, pitch: 81, velocity: 70 },
          { beat: 4, duration: 0.4, pitch: 71, velocity: 64 },
          { beat: 4.5, duration: 0.4, pitch: 74, velocity: 66 },
          { beat: 8, duration: 0.4, pitch: 72, velocity: 66 },
          { beat: 12, duration: 0.4, pitch: 70, velocity: 64 },
        ],
        drum_grid: {
          kick:  [1, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0],
          snare: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
          chh:   [1, 0, 1, 1, 1, 0, 1, 0, 1, 0, 1, 1, 1, 0, 1, 0],
          ohh:   [0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1],
          clap:  [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        },
        lyrics_lines: [],
        lyric_tokens: [],
        pattern_dsl: "3 5_ 6 5 | 0 | 3 2_ 1 | 0",
      },
      {
        id: "verse_1",
        kind: "Verse",
        label: "主歌 Verse",
        bars: 4,
        energy: 0.58,
        locked: false,
        chords: [
          { bar: 0, beat: 0, duration: 4, symbol: "Fmaj7", midi_voicing: [60, 64, 65, 69] },
          { bar: 1, beat: 4, duration: 4, symbol: "E7", midi_voicing: [59, 62, 64, 68] },
          { bar: 2, beat: 8, duration: 4, symbol: "Am7", midi_voicing: [60, 64, 67, 69] },
          { bar: 3, beat: 12, duration: 4, symbol: "Gm7", midi_voicing: [58, 62, 65, 67] },
        ],
        melody_notes: [
          { beat: 0, duration: 0.5, pitch: 69, velocity: 94 },
          { beat: 0.5, duration: 0.5, pitch: 70, velocity: 92 },
          { beat: 1.0, duration: 0.5, pitch: 72, velocity: 96 },
          { beat: 1.5, duration: 0.5, pitch: 72, velocity: 92 },
          { beat: 2.0, duration: 0.5, pitch: 74, velocity: 96 },
          { beat: 2.5, duration: 1.0, pitch: 72, velocity: 94 },
          { beat: 4.0, duration: 0.5, pitch: 71, velocity: 94 },
          { beat: 4.5, duration: 0.5, pitch: 69, velocity: 92 },
          { beat: 5.0, duration: 0.5, pitch: 67, velocity: 94 },
          { beat: 5.5, duration: 0.5, pitch: 69, velocity: 92 },
          { beat: 6.0, duration: 1.2, pitch: 67, velocity: 90 },
          { beat: 8.0, duration: 0.5, pitch: 69, velocity: 95 },
          { beat: 8.5, duration: 0.5, pitch: 72, velocity: 96 },
          { beat: 9.0, duration: 0.5, pitch: 74, velocity: 98 },
          { beat: 9.5, duration: 0.5, pitch: 72, velocity: 94 },
          { beat: 10.0, duration: 1.0, pitch: 69, velocity: 92 },
          { beat: 12.0, duration: 0.5, pitch: 67, velocity: 92 },
          { beat: 12.5, duration: 0.5, pitch: 69, velocity: 94 },
          { beat: 13.0, duration: 1.5, pitch: 65, velocity: 92 },
        ],
        bass_notes: [
          { beat: 0, duration: 1.0, pitch: 41, velocity: 98 },
          { beat: 1.5, duration: 0.45, pitch: 48, velocity: 92 },
          { beat: 2.0, duration: 1.0, pitch: 41, velocity: 96 },
          { beat: 4.0, duration: 1.0, pitch: 40, velocity: 98 },
          { beat: 5.5, duration: 0.45, pitch: 47, velocity: 92 },
          { beat: 6.0, duration: 1.0, pitch: 40, velocity: 96 },
          { beat: 8.0, duration: 1.0, pitch: 45, velocity: 98 },
          { beat: 9.5, duration: 0.45, pitch: 52, velocity: 92 },
          { beat: 10.0, duration: 1.0, pitch: 45, velocity: 96 },
          { beat: 12.0, duration: 1.0, pitch: 43, velocity: 98 },
          { beat: 14.0, duration: 1.0, pitch: 48, velocity: 94 },
        ],
        arp_notes: [
          { beat: 0, duration: 0.4, pitch: 72, velocity: 68 },
          { beat: 1, duration: 0.4, pitch: 76, velocity: 68 },
          { beat: 2, duration: 0.4, pitch: 77, velocity: 70 },
          { beat: 3, duration: 0.4, pitch: 81, velocity: 72 },
          { beat: 4, duration: 0.4, pitch: 71, velocity: 68 },
          { beat: 5, duration: 0.4, pitch: 74, velocity: 68 },
          { beat: 6, duration: 0.4, pitch: 76, velocity: 70 },
          { beat: 8, duration: 0.4, pitch: 72, velocity: 68 },
          { beat: 10, duration: 0.4, pitch: 76, velocity: 70 },
          { beat: 12, duration: 0.4, pitch: 70, velocity: 68 },
          { beat: 14, duration: 0.4, pitch: 74, velocity: 70 },
        ],
        drum_grid: {
          kick:  [1, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0],
          snare: [0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0],
          chh:   [1, 0, 1, 1, 1, 0, 1, 0, 1, 0, 1, 1, 1, 0, 1, 0],
          ohh:   [0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1],
          clap:  [0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0],
        },
        lyrics_lines: ["便利店冰块撞响塑料杯沿", "末班电车正拐过旧海岸线"],
        lyric_tokens: [
          { text: "便", lang: "zh", phonetic: "bian4", tone_or_stress: 4, beat_start: 0.0, duration_beats: 0.5, midi_pitch: 69, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "利", lang: "zh", phonetic: "li4", tone_or_stress: 4, beat_start: 0.5, duration_beats: 0.5, midi_pitch: 70, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "店", lang: "zh", phonetic: "dian4", tone_or_stress: 4, beat_start: 1.0, duration_beats: 0.5, midi_pitch: 72, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "冰", lang: "zh", phonetic: "bing1", tone_or_stress: 1, beat_start: 1.5, duration_beats: 0.5, midi_pitch: 72, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "块", lang: "zh", phonetic: "kuai4", tone_or_stress: 4, beat_start: 2.0, duration_beats: 0.5, midi_pitch: 74, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "撞", lang: "zh", phonetic: "zhuang4", tone_or_stress: 4, beat_start: 2.5, duration_beats: 1.0, midi_pitch: 72, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "末", lang: "zh", phonetic: "mo4", tone_or_stress: 4, beat_start: 8.0, duration_beats: 0.5, midi_pitch: 69, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "班", lang: "zh", phonetic: "ban1", tone_or_stress: 1, beat_start: 8.5, duration_beats: 0.5, midi_pitch: 72, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "电", lang: "zh", phonetic: "dian4", tone_or_stress: 4, beat_start: 9.0, duration_beats: 0.5, midi_pitch: 74, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "车", lang: "zh", phonetic: "che1", tone_or_stress: 1, beat_start: 9.5, duration_beats: 0.5, midi_pitch: 72, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "拐", lang: "zh", phonetic: "guai3", tone_or_stress: 3, beat_start: 12.0, duration_beats: 0.5, midi_pitch: 67, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "岸", lang: "zh", phonetic: "an4", tone_or_stress: 4, beat_start: 12.5, duration_beats: 0.5, midi_pitch: 69, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "线", lang: "zh", phonetic: "xian4", tone_or_stress: 4, beat_start: 13.0, duration_beats: 1.5, midi_pitch: 65, prosody_ok: true, issue_hint: "", candidates: [] },
        ],
        pattern_dsl: "3_ 4_ 5_ 5_ 6_ 5 | 4#_ 3_ 2_ 3_ 2 | 3_ 5_ 6_ 5_ 3 | 2_ 3_ 1",
      },
      {
        id: "chorus_1",
        kind: "Chorus",
        label: "副歌 Chorus",
        bars: 4,
        energy: 0.86,
        locked: false,
        chords: [
          { bar: 0, beat: 0, duration: 4, symbol: "Bbmaj7", midi_voicing: [62, 65, 69, 70] },
          { bar: 1, beat: 4, duration: 4, symbol: "C9", midi_voicing: [62, 64, 67, 70] },
          { bar: 2, beat: 8, duration: 4, symbol: "Am7", midi_voicing: [64, 67, 69, 72] },
          { bar: 3, beat: 12, duration: 4, symbol: "Dm9", midi_voicing: [64, 65, 69, 72] },
        ],
        melody_notes: [
          { beat: 0, duration: 0.5, pitch: 74, velocity: 106 },
          { beat: 0.5, duration: 0.5, pitch: 76, velocity: 104 },
          { beat: 1.0, duration: 0.5, pitch: 77, velocity: 108 },
          { beat: 1.5, duration: 0.5, pitch: 74, velocity: 102 },
          { beat: 2.0, duration: 1.0, pitch: 72, velocity: 104 },
          { beat: 4.0, duration: 0.5, pitch: 74, velocity: 106 },
          { beat: 4.5, duration: 0.5, pitch: 76, velocity: 104 },
          { beat: 5.0, duration: 1.0, pitch: 79, velocity: 110 },
          { beat: 6.0, duration: 1.0, pitch: 76, velocity: 102 },
          { beat: 8.0, duration: 0.5, pitch: 76, velocity: 106 },
          { beat: 8.5, duration: 0.5, pitch: 77, velocity: 108 },
          { beat: 9.0, duration: 1.0, pitch: 76, velocity: 104 },
          { beat: 10.0, duration: 1.0, pitch: 72, velocity: 100 },
          { beat: 12.0, duration: 0.5, pitch: 74, velocity: 104 },
          { beat: 12.5, duration: 0.5, pitch: 72, velocity: 100 },
          { beat: 13.0, duration: 1.5, pitch: 69, velocity: 102 },
        ],
        bass_notes: [
          { beat: 0, duration: 0.7, pitch: 46, velocity: 108 },
          { beat: 0.75, duration: 0.4, pitch: 58, velocity: 100 },
          { beat: 1.5, duration: 0.5, pitch: 46, velocity: 104 },
          { beat: 2.0, duration: 0.7, pitch: 53, velocity: 102 },
          { beat: 4.0, duration: 0.7, pitch: 48, velocity: 108 },
          { beat: 4.75, duration: 0.4, pitch: 60, velocity: 100 },
          { beat: 6.0, duration: 0.7, pitch: 55, velocity: 102 },
          { beat: 8.0, duration: 0.7, pitch: 45, velocity: 108 },
          { beat: 9.5, duration: 0.5, pitch: 52, velocity: 102 },
          { beat: 12.0, duration: 0.7, pitch: 50, velocity: 108 },
          { beat: 14.0, duration: 0.9, pitch: 45, velocity: 102 },
        ],
        arp_notes: [
          { beat: 0, duration: 0.22, pitch: 74, velocity: 74 },
          { beat: 0.5, duration: 0.22, pitch: 77, velocity: 76 },
          { beat: 1.0, duration: 0.22, pitch: 81, velocity: 78 },
          { beat: 1.5, duration: 0.22, pitch: 82, velocity: 80 },
          { beat: 4.0, duration: 0.22, pitch: 74, velocity: 74 },
          { beat: 4.5, duration: 0.22, pitch: 76, velocity: 76 },
          { beat: 5.0, duration: 0.22, pitch: 79, velocity: 78 },
          { beat: 8.0, duration: 0.22, pitch: 76, velocity: 74 },
          { beat: 8.5, duration: 0.22, pitch: 79, velocity: 76 },
          { beat: 12.0, duration: 0.22, pitch: 74, velocity: 74 },
          { beat: 12.5, duration: 0.22, pitch: 77, velocity: 76 },
        ],
        drum_grid: {
          kick:  [1, 0, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0, 0, 0, 1, 0],
          snare: [0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0],
          chh:   [1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1, 1, 0],
          ohh:   [0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1],
          clap:  [0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0],
        },
        lyrics_lines: ["海风吹乱你衬衫第三颗扣", "收音机唱着八四年的前奏"],
        lyric_tokens: [
          { text: "海", lang: "zh", phonetic: "hai3", tone_or_stress: 3, beat_start: 0.0, duration_beats: 0.5, midi_pitch: 74, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "风", lang: "zh", phonetic: "feng1", tone_or_stress: 1, beat_start: 0.5, duration_beats: 0.5, midi_pitch: 76, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "吹", lang: "zh", phonetic: "chui1", tone_or_stress: 1, beat_start: 1.0, duration_beats: 0.5, midi_pitch: 77, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "乱", lang: "zh", phonetic: "luan4", tone_or_stress: 4, beat_start: 1.5, duration_beats: 0.5, midi_pitch: 74, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "扣", lang: "zh", phonetic: "kou4", tone_or_stress: 4, beat_start: 2.0, duration_beats: 1.0, midi_pitch: 72, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "收", lang: "zh", phonetic: "shou1", tone_or_stress: 1, beat_start: 8.0, duration_beats: 0.5, midi_pitch: 76, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "音", lang: "zh", phonetic: "yin1", tone_or_stress: 1, beat_start: 8.5, duration_beats: 0.5, midi_pitch: 77, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "机", lang: "zh", phonetic: "ji1", tone_or_stress: 1, beat_start: 9.0, duration_beats: 1.0, midi_pitch: 76, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "前", lang: "zh", phonetic: "qian2", tone_or_stress: 2, beat_start: 12.0, duration_beats: 0.5, midi_pitch: 74, prosody_ok: true, issue_hint: "", candidates: [] },
          { text: "奏", lang: "zh", phonetic: "zou4", tone_or_stress: 4, beat_start: 13.0, duration_beats: 1.5, midi_pitch: 69, prosody_ok: true, issue_hint: "", candidates: [] },
        ],
        pattern_dsl: "6_ 7_ 1+_ 6_ 5 | 6_ 7_ 2+ 7 | 7_ 1+_ 7 5 | 6_ 5_ 3",
      },
    ];

    const baseBlueprint = {
      title: "昭和海风 · 即点试听蓝图",
      wish_text: "夏夜末班电车昭和 City Pop，便利店冰块撞响塑料杯沿",
      genre_pack_id: "citypop_1984",
      language_mode: "zh",
      vocal_gender: "female",
      key_root: "F",
      scale_mode: "major",
      bpm: 108,
      time_sig: "4/4",
      mood_x: 0.62,
      mood_y: 0.58,
      game_loop_mode: false,
      ambience_texture: "vinyl_breeze",
      style_dna_id: "",
      form_preset: "standard_3m15s",
      cover_strength: 0.68,
      total_bars: 12,
      duration_seconds: 26.67,
      sections: baseSections,
      tracks_mix: [
        { name: "vocal", role: "vocal", label: "主唱 / 主旋律 (Lead)", instrument: "airy_pop", gain_db: 1.2, pan: 0.0, mute: false, solo: false, eq_low_db: 0.0, eq_mid_db: 0.0, eq_high_db: 1.5, reverb_send: 0.26, sidechain_duck: 0.0 },
        { name: "harmony", role: "harmony", label: "副歌和声叠唱 (Harmony)", instrument: "ethereal_choir", gain_db: -4.2, pan: 0.16, mute: false, solo: false, eq_low_db: -1.5, eq_mid_db: 0.0, eq_high_db: 2.0, reverb_send: 0.36, sidechain_duck: 0.12 },
        { name: "lead_solo", role: "lead_solo", label: "华彩独奏 / 萨克斯 (Solo)", instrument: "alto_sax_lead", gain_db: -1.5, pan: -0.14, mute: false, solo: false, eq_low_db: 0.0, eq_mid_db: 1.2, eq_high_db: 1.2, reverb_send: 0.32, sidechain_duck: 0.08 },
        { name: "chords", role: "chords", label: "和声铺底 (Rhodes EP)", instrument: "rhodes_ep", gain_db: -2.0, pan: -0.18, mute: false, solo: false, eq_low_db: 0.0, eq_mid_db: 0.5, eq_high_db: 0.0, reverb_send: 0.3, sidechain_duck: 0.28 },
        { name: "rhythm", role: "rhythm", label: "律动清音吉他 (Clean Guitar)", instrument: "clean_jazz_guitar", gain_db: -3.2, pan: 0.24, mute: false, solo: false, eq_low_db: -1.0, eq_mid_db: 1.0, eq_high_db: 1.2, reverb_send: 0.22, sidechain_duck: 0.22 },
        { name: "strings_pad", role: "pad", label: "辉煌铜管与弦乐铺底 (Brass/Strings)", instrument: "synth_brass_80s", gain_db: -4.6, pan: -0.22, mute: false, solo: false, eq_low_db: 0.0, eq_mid_db: 0.4, eq_high_db: 1.4, reverb_send: 0.4, sidechain_duck: 0.3 },
        { name: "bass", role: "bass", label: "击勾电贝斯 (Slap Bass)", instrument: "funky_bass", gain_db: -1.0, pan: 0.0, mute: false, solo: false, eq_low_db: 2.0, eq_mid_db: 0.0, eq_high_db: 0.0, reverb_send: 0.05, sidechain_duck: 0.35 },
        { name: "drums", role: "drums", label: "昭和复古鼓机 (Drums)", instrument: "retro_linn", gain_db: 0.0, pan: 0.0, mute: false, solo: false, eq_low_db: 1.2, eq_mid_db: 0.0, eq_high_db: 1.0, reverb_send: 0.12, sidechain_duck: 0.0 },
        { name: "perc_fx", role: "perc", label: "色彩打击与过门 (Perc & Fill)", instrument: "gated_80s_drums", gain_db: -4.8, pan: 0.12, mute: false, solo: false, eq_low_db: -1.0, eq_mid_db: 0.0, eq_high_db: 1.8, reverb_send: 0.24, sidechain_duck: 0.0 },
        { name: "arp", role: "arp", label: "铜管铃音琶音 (Arp & Air)", instrument: "brass_bell_arp", gain_db: -4.5, pan: 0.26, mute: false, solo: false, eq_low_db: 0.0, eq_mid_db: 0.0, eq_high_db: 2.0, reverb_send: 0.38, sidechain_duck: 0.22 },
      ],
      prompt_tags_export: "1980s Japanese City Pop, Rhodes electric piano, slap bass groove, maj7 and dom7 chords, warm analog tape, seaside evening breeze, 108 BPM, F major",
      provenance: { sandbox_preview: true },
    };

    const varB = JSON.parse(JSON.stringify(baseBlueprint));
    varB.bpm = 114;
    varB.sections[1].chords[0].symbol = "Bbmaj7";
    varB.sections[1].chords[0].midi_voicing = [62, 65, 69, 70];
    varB.sections[1].chords[1].symbol = "C7sus4";
    varB.sections[1].chords[1].midi_voicing = [60, 65, 67, 70];

    const varC = JSON.parse(JSON.stringify(baseBlueprint));
    varC.bpm = 102;
    varC.sections[1].chords[0].symbol = "Gm9";
    varC.sections[1].chords[0].midi_voicing = [62, 65, 67, 69];
    varC.sections[1].chords[1].symbol = "C9";
    varC.sections[1].chords[1].midi_voicing = [62, 64, 67, 70];

    return {
      project_id: "__sandbox__",
      isSandbox: true,
      active_variant: "A",
      engine_mode: "symbolic_whitebox",
      blueprint: baseBlueprint,
      variants: { A: baseBlueprint, B: varB, C: varC },
      artifacts: {},
      qa_report: {},
    };
  }
