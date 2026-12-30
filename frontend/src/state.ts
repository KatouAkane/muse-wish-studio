// Migrated from 273b6ec frontend/studio.js:771–1096.
import {I18N,type StudioTextKey} from './localization.js';
import {buildSandboxProject} from './music.js';
import type {StudioGlobal,StudioRuntime} from './runtime.js';
import type {Instrument,InstrumentCatalog,Listener,StudioHttpError,StudioRequest,StudioState,WireRecord} from './types.js';
export function createInitialState(global:StudioGlobal) {
  const synth = new global.MuseWebSynth();
  const humRecorder = new global.MuseHumRecorder();

  const state:StudioState = {
    uiLang: "zh",
    busy: false,
    packs: [],
    projects: [],
    personas: [],
    enginesStatus: null,
    currentProject: buildSandboxProject(),
    artifactUrls: {},
    activeSectionId: "verse_1",
    activeTab: "structure",
    rollLayer: "melody_notes",
    preferEdgeTts: false,
    autoAudition: true,
    dockCollapsed: false,
    undoDepth: 0,
    lastCopilotSummary: "",
    instrumentCatalog: null,
    lyricLint: { passed: true, score: 100, p0_count: 0, p1_count: 0, issues: [] },
    lastStyleDna: null,
    lastHumMotif: null,
    lastExportResult: null,
    rewishTargetSectionId: null,
    wishForm: {
      wish_text: "",
      genre_pack_id: "",
      language_mode: "zh",
      vocal_gender: "female",
      ambience_texture: "vinyl_breeze",
      form_preset: "standard_3m15s",
      target_duration_seconds: null,
      mood_x: 0.62,
      mood_y: 0.58,
      style_dna_id: "",
      auto_render: false,
    },
    transport: {
      playing: false,
      loop: true,
      playSource: "synth", // "synth" | "wav"
      globalBeat: 0,
      totalBeats: 48,
      playingSectionId: null,
      sectionBeat: 0,
      stepInBar: -1,
      activeChordSymbol: "",
    },
  };
  return {synth,humRecorder,state};
}
export const BUILTIN_INSTRUMENT_CATALOG:InstrumentCatalog = {
    vocal: [
      { id: "airy_pop", label_zh: "空气流行导唱 (Airy Pop)", label_ja: "エアリーポップ (Airy Pop)", label_en: "Airy Pop Vocal" },
      { id: "warm_rnb", label_zh: "丝滑 R&B 灵魂导唱 (Warm R&B)", label_ja: "ウォーム R&B (Warm R&B)", label_en: "Warm R&B Soul Vocal" },
      { id: "clear_energetic", label_zh: "青春摇滚高燃主音 (Energetic Lead)", label_ja: "疾走ロックリード (Energetic Lead)", label_en: "Energetic Rock Lead" },
      { id: "dreamy_synthpop", label_zh: "迷幻合成流行主音 (Dreamy Synth)", label_ja: "ドリーミーシンス (Dreamy Synth)", label_en: "Dreamy Synthpop Lead" },
      { id: "intimate_folk", label_zh: "温暖木笛 / 民谣导唱 (Folk Flute)", label_ja: "フォーク木管フルート (Folk Flute)", label_en: "Intimate Folk & Wooden Flute" },
      { id: "ethereal_choir", label_zh: "空灵圣咏合唱 (Ethereal Choir)", label_ja: "幻想クワイア合唱 (Ethereal Choir)", label_en: "Ethereal Choir Ensemble" },
      { id: "alto_sax_lead", label_zh: "午夜萨克斯独奏 (Alto Sax)", label_ja: "ミッドナイト・アルトサックス (Alto Sax)", label_en: "Midnight Alto Saxophone" },
      { id: "violin_solo", label_zh: "独奏小提琴 (Solo Violin)", label_ja: "ソロ・ヴァイオリン (Solo Violin)", label_en: "Expressive Solo Violin" },
      { id: "erhu_lead", label_zh: "江南二胡独奏 (Chinese Erhu)", label_ja: "二胡ソロ (Erhu)", label_en: "Traditional Erhu Solo" },
      { id: "dizi_bamboo_flute", label_zh: "东方竹笛 / 尺八 (Bamboo Dizi)", label_ja: "竹笛・尺八 (Bamboo Flute)", label_en: "Oriental Bamboo Dizi Flute" },
      { id: "muted_trumpet_lead", label_zh: "爵士弱音小号 (Muted Trumpet)", label_ja: "ミュート・トランペット (Muted Trumpet)", label_en: "Jazz Harmon Muted Trumpet" },
    ],
    chords: [
      { id: "rhodes_ep", label_zh: "昭和 Rhodes 电钢琴 (Rhodes EP)", label_ja: "昭和 Rhodes エレピ (Rhodes EP)", label_en: "1984 Rhodes Electric Piano" },
      { id: "electric_piano", label_zh: "晶莹 FM 电钢琴 (DX7 Glassy EP)", label_ja: "FM クリスタルエレピ (DX7 EP)", label_en: "FM DX7 Crystalline EP" },
      { id: "warm_piano", label_zh: "温暖三角钢琴 (Warm Grand Piano)", label_ja: "ウォーム・グランドピアノ (Grand Piano)", label_en: "Warm Acoustic Grand Piano" },
      { id: "bright_piano_guitar", label_zh: "摇滚亮钢琴叠清音吉他 (Piano + Guitar)", label_ja: "ブライトピアノ＆ギター (Piano + Guitar)", label_en: "Bright Rock Piano & Rhythm Guitar" },
      { id: "acoustic_guitar_pad", label_zh: "民谣钢弦木吉他扫弦 (Steel Guitar)", label_ja: "アコースティックギター (Steel Guitar)", label_en: "Strummed Steel Acoustic Guitar" },
      { id: "clean_jazz_guitar", label_zh: "爵士空心清音电吉他 (Clean Jazz Guitar)", label_ja: "クリーン・ジャズギター (Clean Jazz Guitar)", label_en: "Clean Hollow-Body Jazz Guitar" },
      { id: "overdrive_rock_guitar", label_zh: "青春过载摇滚电吉他 (Overdrive Guitar)", label_ja: "オーバードライブ・ロックギター (OD Guitar)", label_en: "Crunchy Overdriven Rock Guitar" },
      { id: "silk_strings", label_zh: "交响丝绒弦乐群 (Symphonic Strings)", label_ja: "シンフォニック・ストリングス (Strings)", label_en: "Lush Symphonic Strings" },
      { id: "analog_saw_pad", label_zh: "复古模拟锯齿垫音 (Analog Saw Pad)", label_ja: "アナログ・ソーパッド (Analog Saw Pad)", label_en: "Vintage Analog Polysynth Pad" },
      { id: "hammond_jazz_organ", label_zh: "灵魂拉杆旋转风琴 (Hammond B3 Organ)", label_ja: "ハモンド B3 オルガン (Hammond B3)", label_en: "Hammond B3 Rotary Organ" },
      { id: "synth_brass_80s", label_zh: "80s 辉煌合成铜管 (80s Synth Brass)", label_ja: "80s シンセブラス (Synth Brass)", label_en: "1980s Analog Synth Brass" },
      { id: "accordion_musette", label_zh: "法式街角手风琴 (Musette Accordion)", label_ja: "ミュゼット・アコーディオン (Accordion)", label_en: "French Musette Accordion" },
    ],
    bass: [
      { id: "funky_bass", label_zh: "律动击勾电贝斯 (Funky Slap Bass)", label_ja: "ファンキー・スラップベース (Slap Bass)", label_en: "Funky Slap Electric Bass" },
      { id: "driving_pick_bass", label_zh: "摇滚拨片电贝斯 (Driving Pick Bass)", label_ja: "ドライビング・ピックベース (Pick Bass)", label_en: "Driving Picked Rock Bass" },
      { id: "fretless_mwah_bass", label_zh: "无品歌唱电贝斯 (Fretless Bass)", label_ja: "フレットレス・ベース (Fretless Bass)", label_en: "Expressive Fretless Bass" },
      { id: "warm_upright_bass", label_zh: "原声爵士木贝斯 (Acoustic Upright)", label_ja: "ウッドベース (Acoustic Upright)", label_en: "Warm Plucked Upright Bass" },
      { id: "deep_cello_pulse", label_zh: "影视大提琴低音部 (Bowed Cello Bass)", label_ja: "チェロ低音パルス (Bowed Cello)", label_en: "Deep Bowed Cello Pulse" },
      { id: "rolling_synth_bass", label_zh: "复古滚动合成贝斯 (Analog Synth Bass)", label_ja: "アナログ・シンセベース (Synth Bass)", label_en: "Rolling Analog Synth Bass" },
      { id: "smooth_sub_bass", label_zh: "丝滑 R&B 超低音 (Smooth Sub Bass)", label_ja: "スムース・サブベース (Sub Bass)", label_en: "Smooth R&B Sine Sub Bass" },
      { id: "glide_808_bass", label_zh: "现代 808 冲击低音 (808 Punch Sub)", label_ja: "808 グライドサブベース (808 Sub)", label_en: "Punchy 808 Glide Bass" },
      { id: "reese_neuro_bass", label_zh: "暗涌宽声场合成低音 (Reese Bass)", label_ja: "リース・ベース (Reese Bass)", label_en: "Wide Detuned Reese Bass" },
      { id: "acid_303_bass", label_zh: "迷幻酸性共振贝斯 (Acid 303 Bass)", label_ja: "アシッド 303 ベース (Acid 303)", label_en: "Squelchy Acid 303 Bass" },
    ],
    drums: [
      { id: "retro_linn", label_zh: "昭和 1984 复古鼓机 (Retro LinnDrum)", label_ja: "昭和 1984 リンドラム (Retro LinnDrum)", label_en: "1984 Retro LinnDrum Kit" },
      { id: "gated_80s_drums", label_zh: "合成波门限混响大鼓 (80s Gated Kit)", label_ja: "80s ゲートリバーブドラム (Gated Kit)", label_en: "80s Gated Reverb Drum Kit" },
      { id: "rnb_pocket", label_zh: "丝滑 R&B 口袋律动鼓 (Neo-Soul Pocket)", label_ja: "ネオソウル R&B ドラム (R&B Pocket)", label_en: "Neo-Soul R&B Pocket Kit" },
      { id: "tight_rock_kit", label_zh: "疾走青春原声摇滚鼓 (Tight J-Rock Kit)", label_ja: "タイト・ロックドラム (J-Rock Kit)", label_en: "Tight Acoustic J-Rock Kit" },
      { id: "soft_brush_kit", label_zh: "温暖民谣爵士刷子鼓 (Soft Brush Kit)", label_ja: "ソフト・ブラシドラム (Brush Kit)", label_en: "Warm Acoustic Brush Drum Kit" },
      { id: "cinematic_toms", label_zh: "史诗影视战鼓与嗵鼓群 (Cinematic Toms)", label_ja: "シネマティック大太鼓＆タム (Cinematic Toms)", label_en: "Cinematic Taiko & Orchestral Toms" },
      { id: "tr808_trap_kit", label_zh: "现代 TR-808 电子鼓组 (Modern TR-808)", label_ja: "モダン TR-808 キット (Modern 808)", label_en: "Modern TR-808 Electronic Kit" },
      { id: "chiptune_arcade_kit", label_zh: "红白机 8-Bit 街机噪声鼓 (8-Bit Arcade)", label_ja: "8-Bit アーケードドラム (Chiptune Kit)", label_en: "8-Bit Chiptune Arcade Kit" },
    ],
    arp: [
      { id: "brass_bell_arp", label_zh: "昭和铜管铃音琶音 (FM Brass Bell)", label_ja: "FM ブラスベル (FM Brass Bell)", label_en: "FM Brass-Bell Arpeggio" },
      { id: "celesta_harp_arp", label_zh: "星辉钢片琴与竖琴 (Celesta & Harp)", label_ja: "チェレスタ＆ハープ (Celesta & Harp)", label_en: "Celesta & Concert Harp" },
      { id: "sparkle_bell_arp", label_zh: "晶莹爵士颤音琴 (Vibraphone)", label_ja: "ヴィブラフォン (Vibraphone)", label_en: "Sparkling Jazz Vibraphone" },
      { id: "cyber_pulse_arp", label_zh: "赛博脉冲方波琶音 (Cyber Pulse)", label_ja: "サイバーパルス (Cyber Pulse)", label_en: "Cyberpunk PWM Pulse Arp" },
      { id: "supersaw_trance_arp", label_zh: "宽声场青春超锯齿琶音 (Supersaw Pluck)", label_ja: "スーパーソー・プラック (Supersaw)", label_en: "Wide Stereo Supersaw Pluck" },
      { id: "fingerstyle_pluck", label_zh: "温暖尼龙弦指弹吉他 (Nylon Fingerstyle)", label_ja: "ナイロン弦指弾きギター (Nylon Pluck)", label_en: "Nylon Fingerstyle Guitar" },
      { id: "silk_pluck", label_zh: "东方古筝清越泛音 (Chinese Guzheng)", label_ja: "中国古箏プラック (Guzheng)", label_en: "Chinese Guzheng Plucked Zither" },
      { id: "pipa_jade_pluck", label_zh: "珠落玉盘琵琶点拨 (Chinese Pipa)", label_ja: "琵琶プラック (Chinese Pipa)", label_en: "Chinese Pipa Plucked Lute" },
      { id: "koto_sakura_pluck", label_zh: "和风十三弦筝 (Japanese Koto)", label_ja: "十三絃箏 (Japanese Koto)", label_en: "Japanese 13-String Koto" },
      { id: "kalimba_thumb_arp", label_zh: "治愈拇指琴 / 八音盒 (Kalimba & Music Box)", label_ja: "カリンバ＆オルゴール (Kalimba)", label_en: "Kalimba Thumb Piano & Music Box" },
      { id: "marimba_wood_arp", label_zh: "玫瑰木马林巴木琴 (Rosewood Marimba)", label_ja: "ローズウッド・マリンバ (Marimba)", label_en: "Warm Rosewood Marimba" },
      { id: "pizzicato_strings_arp", label_zh: "室内乐俏皮弦乐拨奏 (Pizzicato Strings)", label_ja: "ピッツィカート弦楽 (Pizzicato)", label_en: "Chamber Pizzicato Strings" },
      { id: "chiptune_8bit_arp", label_zh: "复古红白机 8-Bit 芯片琶音 (8-Bit Chiptune)", label_ja: "8-Bit チップチューン (8-Bit Arp)", label_en: "Retro 8-Bit Chiptune Pulse" },
    ],
  };

export function installState(scope:StudioRuntime):Pick<StudioRuntime,'CANONICAL_CORE_TRACKS'|'MAX_MIXER_TRACKS'|'inferTrackRoleJs'|'getAllCatalogInstrumentsFormatted'|'getTrackInstrumentOptions'|'auditionTrackInstrument'|'listeners'|'emitChange'|'t'|'getBlueprint'|'getActiveSection'|'setBusy'|'showToast'|'apiRequest'|'ensurePersistedProject'> {
  const {global, synth, state} = scope;
  const byId = ((id:string)=>scope.byId(id)) as StudioRuntime['byId'];
  const submitWish:StudioRuntime['submitWish']=(...args)=>scope.submitWish(...args);
  const updateHistoryControls:StudioRuntime['updateHistoryControls']=(...args)=>scope.updateHistoryControls(...args);
  const CANONICAL_CORE_TRACKS = new Set(["vocal", "chords", "bass", "drums", "arp"]);
  const MAX_MIXER_TRACKS = 24;

  function inferTrackRoleJs(trackName:string,explicitRole = "") {
    const validRoles = new Set(["vocal", "harmony", "lead_solo", "chords", "rhythm", "pad", "bass", "drums", "perc", "arp", "custom"]);
    if (explicitRole && validRoles.has(explicitRole)) return explicitRole;
    const low = String(trackName || "").toLowerCase();
    if (low === "vocal" || low.includes("vocal")) return "vocal";
    if (low.includes("harm") || low.includes("choir")) return "harmony";
    if (low.includes("solo") || low.includes("lead") || low.includes("sax") || low.includes("erhu") || low.includes("violin") || low.includes("dizi") || low.includes("trumpet")) return "lead_solo";
    if (low === "chords" || low.includes("chord") || low.includes("piano") || low.includes("rhodes") || low.includes("organ")) return "chords";
    if (low.includes("rhythm") || low.includes("guitar")) return "rhythm";
    if (low.includes("pad") || low.includes("string") || low.includes("brass")) return "pad";
    if (low === "bass" || low.includes("bass") || low.includes("sub") || low.includes("cello")) return "bass";
    if (low === "drums" || low.includes("drum") || low.includes("kit")) return "drums";
    if (low.includes("perc") || low.includes("fx") || low.includes("tom")) return "perc";
    if (low === "arp" || low.includes("arp") || low.includes("pluck") || low.includes("bell") || low.includes("koto") || low.includes("pipa")) return "arp";
    return "custom";
  }

  function _getCatalogPool(groupKey:string):Instrument[] {
    const serverTracks = state.instrumentCatalog?.tracks || state.enginesStatus?.instrument_catalog?.tracks || null;
    if (serverTracks && Array.isArray(serverTracks[groupKey]) && serverTracks[groupKey].length) {
      return serverTracks[groupKey];
    }
    return BUILTIN_INSTRUMENT_CATALOG[groupKey] || [];
  }

  function getAllCatalogInstrumentsFormatted() {
    const langKey = state.uiLang === "ja" ? "label_ja" : state.uiLang === "en" ? "label_en" : "label_zh";
    const seen = new Set();
    const out = [];
    for (const groupKey of ["vocal", "chords", "arp", "bass", "drums"]) {
      for (const item of _getCatalogPool(groupKey)) {
        if (!item?.id || seen.has(item.id)) continue;
        seen.add(item.id);
        out.push({
          id: item.id,
          label: item[langKey] || item.label_zh || item.label_en || item.id,
        });
      }
    }
    return out;
  }

  function getTrackInstrumentOptions(trackName:string,currentId:string,trackRole = "") {
    const role = inferTrackRoleJs(trackName, trackRole);
    const poolGroupsByRole = {
      vocal: ["vocal"],
      harmony: ["vocal", "chords"],
      lead_solo: ["vocal", "arp", "chords"],
      chords: ["chords", "arp"],
      rhythm: ["chords", "arp"],
      pad: ["chords", "vocal"],
      bass: ["bass"],
      drums: ["drums"],
      perc: ["drums"],
      arp: ["arp", "chords"],
      custom: ["vocal", "chords", "arp", "bass", "drums"],
    };
    const groups = poolGroupsByRole[role] || poolGroupsByRole.custom;
    const langKey = state.uiLang === "ja" ? "label_ja" : state.uiLang === "en" ? "label_en" : "label_zh";
    const seen = new Set();
    const out = [];
    for (const gk of groups) {
      for (const item of _getCatalogPool(gk)) {
        if (!item?.id || seen.has(item.id)) continue;
        seen.add(item.id);
        out.push({
          id: item.id,
          label: item[langKey] || item.label_zh || item.label_en || item.id,
        });
      }
    }
    if (currentId && !out.some((x) => x.id === currentId)) {
      out.unshift({ id: currentId, label: currentId });
    }
    return out;
  }

  function auditionTrackInstrument(trackName:string,instId:string,trackRole = "") {
    try {
      const sec = getActiveSection();
      const role = inferTrackRoleJs(trackName, trackRole);
      const busName = trackName || role;
      if (role === "chords" || role === "rhythm" || role === "pad") {
        const voicing = sec?.chords?.[0]?.midi_voicing || [60, 64, 67, 71];
        synth.triggerChord(voicing, 0.95, 90, null, instId, busName);
      } else if (role === "bass") {
        const pitch = sec?.bass_notes?.[0]?.pitch || 41;
        synth.triggerBassNote(pitch, 0.42, 102, null, instId, busName);
      } else if (role === "arp") {
        const base = sec?.arp_notes?.[0]?.pitch || 69;
        const ctx = synth.ensureContext();
        const now = ctx.currentTime + 0.005;
        [0, 4, 7].forEach((iv, idx) => synth.triggerArpNote(base + iv, 0.24, 84, now + idx * 0.08, instId, busName));
      } else if (role === "drums" || role === "perc") {
        const ctx = synth.ensureContext();
        const now = ctx.currentTime + 0.005;
        synth.triggerDrum("kick", 112, now, instId, busName);
        synth.triggerDrum("snare", 104, now + 0.16, instId, busName);
        synth.triggerDrum("tom", 96, now + 0.30, instId, busName);
      } else {
        const customNotes = sec?.track_notes?.[trackName];
        const pitch = customNotes?.[0]?.pitch || sec?.melody_notes?.[0]?.pitch || 67;
        synth.triggerMelodyNote(pitch, 0.46, 98, null, instId, busName);
      }
    } catch (_e) {
      // Ignore WebAudio gesture errors in non-interactive headless harnesses
    }
  }

  const listeners = new Set<Listener>();
  function emitChange(reason = "update") {
    for (const fn of listeners) {
      try {
        fn(state, reason);
      } catch (err) {
        console.error("[MuseStore listener error]", err);
      }
    }
  }

  function t(key:string) {
    const dict = I18N[state.uiLang] || I18N.zh;
    const textKey = key as StudioTextKey;
    return dict[textKey] ?? I18N.zh[textKey] ?? key;
  }

  function getBlueprint() {
    return state.currentProject ? state.currentProject.blueprint : null;
  }

  function getActiveSection() {
    const bp = getBlueprint();
    if (!bp || !Array.isArray(bp.sections) || !bp.sections.length) return null;
    return bp.sections.find((s) => s.id === state.activeSectionId) || bp.sections[0];
  }

  function setBusy(flag:boolean) {
    state.busy = Boolean(flag);
    updateHistoryControls();
    const bar = byId("top-busy-bar");
    if (bar) bar.hidden = !state.busy;
  }

  function showToast(message:string, kind = "info", durationMs = 3400) {
    const stack = byId("toast-stack");
    if (!stack) return;
    const item = document.createElement("div");
    item.className = `toast-item ${kind}`;
    item.textContent = message;
    stack.appendChild(item);
    global.setTimeout(() => {
      item.style.opacity = "0";
      item.style.transition = "opacity 0.2s ease";
      global.setTimeout(() => item.remove(), 220);
    }, durationMs);
  }

  // ====================================================================
  // 5. Typed Fetch Helper
  // ====================================================================

  async function apiRequest<T=WireRecord>(path:string,options:StudioRequest = {}):Promise<T> {
    const opts = { ...options };
    if (opts.body && !(opts.body instanceof FormData) && typeof opts.body !== "string") {
      opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
      opts.body = JSON.stringify(opts.body);
    }
    const resp = await fetch(path, opts as RequestInit);
    let data = null;
    const ct = resp.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      data = await resp.json();
    } else {
      data = await resp.text();
    }
    if (!resp.ok) {
      const detail = (data && typeof data === "object" && data.detail) || String(data || resp.statusText);
      const err:StudioHttpError = new Error(`HTTP ${resp.status}: ${detail}`);
      err.status = resp.status;
      err.detail = detail;
      throw err;
    }
    return data as T;
  }

  // Materializes sandbox preview into a real project seamlessly if user triggers a backend action
  async function ensurePersistedProject() {
    if (state.currentProject && !state.currentProject.isSandbox) {
      return state.currentProject.project_id;
    }
    const bp = getBlueprint();
    const res = await submitWish({
      wish_text:
        (byId("wish-input")?.value || "").trim() ||
        (bp && bp.wish_text) ||
        "夏夜末班电车昭和 City Pop，便利店冰块撞响塑料杯沿",
      genre_pack_id: (bp && bp.genre_pack_id) || undefined,
      language_mode: (bp && bp.language_mode) || "zh",
      vocal_gender: (bp && bp.vocal_gender) || "female",
      mood_x: state.wishForm.mood_x,
      mood_y: state.wishForm.mood_y,
      auto_render: false,
    });
    return res.project_id;
  }
  return {CANONICAL_CORE_TRACKS, MAX_MIXER_TRACKS, inferTrackRoleJs, getAllCatalogInstrumentsFormatted, getTrackInstrumentOptions, auditionTrackInstrument, listeners, emitChange, t, getBlueprint, getActiveSection, setBusy, showToast, apiRequest, ensurePersistedProject};
}
