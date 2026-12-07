/**
 * MuseWish Studio — Obsidian Aurora Web DAW State Machine, Canvases & REST Controller
 * Exposes `window.__museStore` & `zh / ja / en` Trilingual UI Dictionary
 * 100% Original MIT Clean-Room · Zero External CDN Dependencies
 */
(function (global) {
  "use strict";

  // ====================================================================
  // 1. Trilingual UI Dictionary (zh / ja / en)
  // ====================================================================

  const I18N = {
    zh: {
      brandTitle: "音愿工坊",
      keyLabel: "调号",
      playTitle: "播放 / 暂停 (Space)",
      stopTitle: "停止走带",
      loopTitle: "循环播放",
      deleteProjectTitle: "删除当前工程",
      gameLoopBtn: "游戏循环",
      gameLoopTitle: "游戏无缝过零点循环 + 动态三层",
      plusBridgeBtn: "Plus 协同桥",
      exportBtn: "全格式导出",
      wishBoxTitle: "自然语言许愿台",
      sandboxBadge: "即点试听",
      wishPlaceholder: "描述画面、情绪或配器：例如「夏夜末班电车昭和 City Pop，便利店冰块撞响杯沿，微甜海风」",
      genrePackLabel: "曲风资产包",
      songLangLabel: "歌曲语种",
      vocalLabel: "人声声线",
      vocalFemale: "女声 (Female)",
      vocalMale: "男声 (Male)",
      vocalInst: "纯器乐 (Instrumental)",
      ambienceLabel: "环境底噪",
      autoRenderLabel: "同时渲染 WAV+质检",
      generateWishBtn: "许愿成曲 A/B/C",
      xyMoodTitle: "XY 情绪触控板",
      variantsTitle: "A / B / C 盲盒变体对比",
      styleDnaTitle: "🧬 曲风学习 & 编曲拉片",
      personaNamePlaceholder: "人格命名(可选)",
      styleDropHint: "拖入或点击上传 .wav / .mid 参考轨（支持多轨融合）",
      humTitle: "🎙️ 麦克风录哼唱成曲",
      humReady: "就绪",
      humRecording: "录音中…",
      humRecStart: "开始哼唱录音",
      humRecStop: "停止并转谱成曲",
      humUploadWav: "上传 WAV",
      tabStructure: "曲式与和弦积木",
      tabLyrics: "三语词曲咬合室",
      tabPianoRoll: "钢琴卷帘 · 简谱 · 鼓机",
      tabPreview: "简谱与黑胶歌词卡",
      chordClickTip: "点击任意和弦积木毫秒级琶音试听 · 可锁定段落保护或发起局部再许愿",
      prosodyAuditBtn: "🔍 仅体检",
      prosodyFixBtn: "🩹 一键修倒字 / 对齐咬合",
      prosodyTokensTitle: "逐字四声 / 日语 Mora / 英语重音咬合轨（点击音节实时试听音高）",
      lyricLinesTitle: "分句编辑与单句精修重写",
      applyLyricsBtn: "同步歌词并重评",
      layerMelody: "主旋律",
      layerBass: "低音 Bass",
      layerArp: "琶音 Arp",
      playSectionBtn: "▶ 试听本段",
      pianoRollHint: "左键空白处添音 · 拖拽移动音高/拍位 · 拖右缘调时值 · 右键/双击删音 · 点击左侧琴键试音",
      musePatternTitle: "MusePattern 简谱微语法双向同步",
      dslToNotesBtn: "简谱 → 卷帘",
      notesToDslBtn: "卷帘 → 简谱",
      dslCheat: "语法：1-7 音级 · #/b 升降 · +/- 八度 · _ 八分 · = 十六分 · - 延音 · 0 休止 · | 小节线",
      drumMatrixTitle: "16 步硬件鼓机矩阵（点击即响）",
      rerollDrumsBtn: "🎲 重抽鼓型",
      previewTip: "实时预览 A4 可打印简谱与 33⅓ RPM 旋转黑胶动态歌词卡，导出后可独立分享或打印",
      printLeadBtn: "🖨️ 打印 / 新窗打开简谱",
      openVinylBtn: "💿 打开独立黑胶卡",
      copyTagsBtn: "📋 复制引擎标签",
      leadSheetPreviewTitle: "A4 简谱与和弦总谱预览",
      vinylCardTitle: "33⅓ RPM 旋转黑胶动态歌词卡",
      renderQaBtn: "渲染 + 质检",
      gateG1: "真峰值",
      gateG2: "响度",
      gateG3: "调内和声",
      gateG4: "三语禁词",
      qaIdleHint: "点击「渲染 + 质检」运行 Core 1/2 音频合成与 4 项确定性硬门禁",
      plusModalDesc: "导出严卡拍数/重音/禁词约束的 JSON 工单，复制到 ChatGPT Plus (GPT-6.2 Sol Medium 填英文词 / High 算爵士替代和弦)，再将返回 JSON 粘贴导入直接回写时间轴。",
      plusTargetSec: "目标段落",
      plusTaskMode: "协同任务模式",
      plusExportBtn: "📤 生成协同工单",
      plusCopyBtn: "📋 复制 Prompt",
      plusImportLabel: "粘贴 ChatGPT Plus 返回的 JSON Patch（需含 sections 数组）",
      plusImportBtn: "📥 导入补丁并过 0-Token 咬合门禁",
      rewishInstLabel: "定向微调指令",
      rewishEnergyDelta: "能量增量",
      rewishChordsLabel: "指定和弦(逗号分隔，可选)",
      rewishLyricsLabel: "替换本段歌词(每行一句，留空保持原词)",
      cancelBtn: "取消",
      confirmRewishBtn: "✨ 执行局部再许愿",
      preferEdgeTts: "Core 1 导唱优先启用 edge-tts（关闭则使用 100% 离线多语共振峰歌唱合成）",
      refreshBtn: "刷新探针",
      reExportBtn: "📦 重新打包导出",
      closeBtn: "关闭",
      lockOn: "🔒 已锁定",
      lockOff: "🔓 锁定",
      localRewishBtn: "✨ 局部再许愿",
      rerollTrackBtn: "🎲 重抽",
      rewriteLineBtn: "✨ 重写",
      auditionBtn: "试听",
      allSectionsOpt: "全部段落 (All Sections)",
      autoPackOpt: "✨ 自动匹配 (Auto)",
      noPersonaOpt: "— 不绑定风格人格 —",
      xyLabels: { tl: "深沉 · 推进", tr: "闪耀 · 疾走", bl: "静谧 · 暗涌", br: "清透 · 舒展" },
      volLabel: "音量",
      panLabel: "声像",
      eqLowLabel: "低频",
      eqHighLabel: "高频",
      revLabel: "混响",
      duckLabel: "闪避",
      emptyLyricsHint: "本段为纯器乐呼吸段落（可在下方添加歌词行或切换至主歌/副歌）",
      conflictModalTitle: "⚠️ 保存冲突处理 (HTTP 409)",
      conflictChooseAllLocal: "冲突项全选本地",
      conflictChooseAllServer: "冲突项全选服务端",
      conflictRefreshBtn: "刷新服务端最新版",
      conflictDiscardLocalBtn: "放弃本地编辑并加载最新版",
      conflictLaterBtn: "稍后处理（保留本地草稿）",
      conflictApplyBtn: "合并并提交新修订",
    },
    ja: {
      brandTitle: "音願工房",
      keyLabel: "キー",
      playTitle: "再生 / 一時停止 (Space)",
      stopTitle: "停止",
      loopTitle: "ループ再生",
      deleteProjectTitle: "現在のプロジェクトを削除",
      gameLoopBtn: "ゲームループ",
      gameLoopTitle: "ゼロクロス完全ループ + 動的3レイヤー",
      plusBridgeBtn: "Plus 協創ブリッジ",
      exportBtn: "全形式エクスポート",
      wishBoxTitle: "自然言語ウィッシュ作曲台",
      sandboxBadge: "即試聴デモ",
      wishPlaceholder: "情景や感情を入力：例「放課後の屋上へ走る夏空疾走 J-Rock、ぬるいサイダー」",
      genrePackLabel: "ジャンルパック",
      songLangLabel: "歌唱言語",
      vocalLabel: "ボーカル",
      vocalFemale: "女性ボーカル",
      vocalMale: "男性ボーカル",
      vocalInst: "インスト (器楽)",
      ambienceLabel: "環境テクスチャ",
      autoRenderLabel: "WAV生成＋品質検査も同時実行",
      generateWishBtn: "ウィッシュ生成 A/B/C",
      xyMoodTitle: "XY ムードタッチパッド",
      variantsTitle: "A / B / C バリアント聴き比べ",
      styleDnaTitle: "🧬 スタイルDNA学習 & 分析",
      personaNamePlaceholder: "ペルソナ名(任意)",
      styleDropHint: ".wav / .mid 参照ファイルをドロップまたは選択",
      humTitle: "🎙️ 鼻歌マイク録音から作曲",
      humReady: "待機中",
      humRecording: "録音中…",
      humRecStart: "鼻歌を録音開始",
      humRecStop: "停止して自動編曲",
      humUploadWav: "WAV読込",
      tabStructure: "曲構成 & コード積木",
      tabLyrics: "3言語モーラ・韻律室",
      tabPianoRoll: "ピアノロール・簡譜・ドラム",
      tabPreview: "A4譜面 & レコード歌詞カード",
      chordClickTip: "コードブロックをクリックで即アルペジオ試聴・ロック保護・部分リウィッシュ対応",
      prosodyAuditBtn: "🔍 韻律チェック",
      prosodyFixBtn: "🩹 ワンクリック韻律補正",
      prosodyTokensTitle: "声調 / 日本語モーラ / 英語強勢トラック（タップで音高試聴）",
      lyricLinesTitle: "ライン編集 & 1行ピンポイント再構成",
      applyLyricsBtn: "歌詞を反映して再評価",
      layerMelody: "メロディ",
      layerBass: "ベース",
      layerArp: "アルペジオ",
      playSectionBtn: "▶ セクション試聴",
      pianoRollHint: "クリックで追加・ドラッグ移動・右端ドラッグで長さ調整・右クリック/Wクリック削除",
      musePatternTitle: "MusePattern 簡譜DSL双方向同期",
      dslToNotesBtn: "簡譜 → ノート",
      notesToDslBtn: "ノート → 簡譜",
      dslCheat: "記法：1-7 音度・#/b 臨時・+/- オクターブ・_ 8分・= 16分・- 延音・0 休符・| 小節",
      drumMatrixTitle: "16ステップ ドラムマシン（クリック即発音）",
      rerollDrumsBtn: "🎲 ドラム再抽選",
      previewTip: "A4印刷用リードシートと33⅓ RPM回転レコード歌詞カードをリアルタイムプレビュー",
      printLeadBtn: "🖨️ 譜面を印刷 / 開く",
      openVinylBtn: "💿 歌詞カードを開く",
      copyTagsBtn: "📋 タグをコピー",
      leadSheetPreviewTitle: "A4 簡譜・コードリードシート",
      vinylCardTitle: "33⅓ RPM 回転バイナル歌詞カード",
      renderQaBtn: "レンダー + QA",
      gateG1: "真ピーク",
      gateG2: "ラウドネス",
      gateG3: "和声整合",
      gateG4: "韻律/禁句",
      qaIdleHint: "「レンダー + QA」でCore 1/2音声出力と4項目品質ゲートを実行します",
      plusModalDesc: "拍数・モーラ制約付きJSONワークオーダーを出力し、ChatGPT Plusで仕上げたJSONパッチを直接タイムラインへ戻せます。",
      plusTargetSec: "対象セクション",
      plusTaskMode: "協創タスクモード",
      plusExportBtn: "📤 ワークオーダー生成",
      plusCopyBtn: "📋 プロンプト複製",
      plusImportLabel: "ChatGPT Plus から返された JSON Patch を貼り付け",
      plusImportBtn: "📥 パッチ取込 & 韻律検査",
      rewishInstLabel: "部分修正の指示",
      rewishEnergyDelta: "エネルギー変化",
      rewishChordsLabel: "コード指定(カンマ区切り・任意)",
      rewishLyricsLabel: "歌詞を上書き(1行ごと・空欄で維持)",
      cancelBtn: "キャンセル",
      confirmRewishBtn: "✨ 部分リウィッシュ実行",
      preferEdgeTts: "Core 1 ガイド歌唱で edge-tts を優先（オフ時は100%オフライン合成）",
      refreshBtn: "再探査",
      reExportBtn: "📦 再エクスポート",
      closeBtn: "閉じる",
      lockOn: "🔒 ロック中",
      lockOff: "🔓 ロック",
      localRewishBtn: "✨ 部分再願",
      rerollTrackBtn: "🎲 再抽選",
      rewriteLineBtn: "✨ 書き直し",
      auditionBtn: "試聴",
      allSectionsOpt: "全セクション (All)",
      autoPackOpt: "✨ 自動判定 (Auto)",
      noPersonaOpt: "— ペルソナ未設定 —",
      xyLabels: { tl: "ディープ・疾走", tr: "ブライト・高揚", bl: "静謐・陰影", br: "透明・チル" },
      volLabel: "音量",
      panLabel: "定位",
      eqLowLabel: "低域",
      eqHighLabel: "高域",
      revLabel: "残響",
      duckLabel: "ダック",
      emptyLyricsHint: "インストゥルメンタル区間です（下のエディタから歌詞行を追加できます）",
      conflictModalTitle: "⚠️ 保存競合の解決 (HTTP 409)",
      conflictChooseAllLocal: "競合をすべてローカル優先",
      conflictChooseAllServer: "競合をすべてサーバー優先",
      conflictRefreshBtn: "最新状態を再読込",
      conflictDiscardLocalBtn: "ローカル編集を破棄して最新版を読込",
      conflictLaterBtn: "後で処理（下書きを保持）",
      conflictApplyBtn: "マージして新リビジョンを保存",
    },
    en: {
      brandTitle: "MuseWish Studio",
      keyLabel: "Key",
      playTitle: "Play / Pause (Space)",
      stopTitle: "Stop",
      loopTitle: "Loop Transport",
      deleteProjectTitle: "Delete current project",
      gameLoopBtn: "Game Loop",
      gameLoopTitle: "Seamless zero-crossing loop + Calm/Tension/Combat layers",
      plusBridgeBtn: "Plus Bridge",
      exportBtn: "Export All",
      wishBoxTitle: "Natural-Language Wish Composer",
      sandboxBadge: "Live Sandbox",
      wishPlaceholder: "Describe scene, groove, or texture: e.g. 'Late coastal train 1984 City Pop, warm Rhodes & ocean breeze'",
      genrePackLabel: "Genre Pack",
      songLangLabel: "Vocal Lang",
      vocalLabel: "Voice",
      vocalFemale: "Female Vocal",
      vocalMale: "Male Vocal",
      vocalInst: "Instrumental",
      ambienceLabel: "Ambience",
      autoRenderLabel: "Auto-render WAV + QA",
      generateWishBtn: "Generate A/B/C",
      xyMoodTitle: "XY Mood Touchpad",
      variantsTitle: "A / B / C Blind-Box Variants",
      styleDnaTitle: "🧬 Style DNA & Pull-Sheet",
      personaNamePlaceholder: "Persona name (opt)",
      styleDropHint: "Drop or click to upload .wav / .mid references (multi-track persona)",
      humTitle: "🎙️ Mic Hum-to-Song Alchemy",
      humReady: "Ready",
      humRecording: "Recording…",
      humRecStart: "Record Hum",
      humRecStop: "Stop & Compose",
      humUploadWav: "Upload WAV",
      tabStructure: "Structure & Chords",
      tabLyrics: "Trilingual Prosody",
      tabPianoRoll: "Piano Roll · DSL · Drums",
      tabPreview: "Lead Sheet & Vinyl Card",
      chordClickTip: "Click any chord block for instant arpeggio · Lock sections or trigger Local Re-Wish",
      prosodyAuditBtn: "🔍 Audit Only",
      prosodyFixBtn: "🩹 Auto-Fix Prosody",
      prosodyTokensTitle: "Tone / Mora / Lexical Stress Ribbon (click syllable to audition pitch)",
      lyricLinesTitle: "Line Editor & Single-Line Rewrite",
      applyLyricsBtn: "Sync & Re-Audit",
      layerMelody: "Melody",
      layerBass: "Bass",
      layerArp: "Arp",
      playSectionBtn: "▶ Audition Section",
      pianoRollHint: "Click to add · Drag to move · Drag right edge to resize · Right-click/Dbl-click delete · Click keys",
      musePatternTitle: "MusePattern Jianpu DSL Bi-Directional Sync",
      dslToNotesBtn: "DSL → Roll",
      notesToDslBtn: "Roll → DSL",
      dslCheat: "Syntax: 1-7 degree · #/b acc · +/- octave · _ 8th · = 16th · - tie · 0 rest · | barline",
      drumMatrixTitle: "16-Step Drum Machine Matrix (Instant Trigger)",
      rerollDrumsBtn: "🎲 Reroll Drums",
      previewTip: "Live preview of A4 printable Lead Sheet & 33⅓ RPM Obsidian Vinyl Lyric Card",
      printLeadBtn: "🖨️ Print / Open Lead Sheet",
      openVinylBtn: "💿 Open Vinyl Card",
      copyTagsBtn: "📋 Copy Prompt Tags",
      leadSheetPreviewTitle: "A4 Numbered Jianpu & Chord Lead Sheet",
      vinylCardTitle: "33⅓ RPM Rotating Vinyl Lyric Card",
      renderQaBtn: "Render + QA",
      gateG1: "True Peak",
      gateG2: "Loudness",
      gateG3: "Harmony",
      gateG4: "Prosody",
      qaIdleHint: "Click 'Render + QA' to synthesize Core 1/2 audio and run 4 deterministic gates",
      plusModalDesc: "Export a beat-accurate JSON work order for ChatGPT Plus (GPT-6.2 Sol Medium lyrics / High jazz voicing), then paste the JSON patch straight back onto the timeline.",
      plusTargetSec: "Target Section",
      plusTaskMode: "Co-Producer Task",
      plusExportBtn: "📤 Export Work Order",
      plusCopyBtn: "📋 Copy Prompt",
      plusImportLabel: "Paste JSON Patch returned by ChatGPT Plus (`sections` array)",
      plusImportBtn: "📥 Import Patch & Run Prosody Gate",
      rewishInstLabel: "Localized Re-Wish Instruction",
      rewishEnergyDelta: "Energy Delta",
      rewishChordsLabel: "Custom Chords (comma-separated, opt)",
      rewishLyricsLabel: "Override Lyrics (one line per row, optional)",
      cancelBtn: "Cancel",
      confirmRewishBtn: "✨ Apply Local Re-Wish",
      preferEdgeTts: "Prefer edge-tts for Core 1 guide vocal (off = 100% offline formant synth)",
      refreshBtn: "Probe Engines",
      reExportBtn: "📦 Re-Export Bundle",
      closeBtn: "Close",
      lockOn: "🔒 Locked",
      lockOff: "🔓 Lock",
      localRewishBtn: "✨ Re-Wish",
      rerollTrackBtn: "🎲 Reroll",
      rewriteLineBtn: "✨ Rewrite",
      auditionBtn: "Play",
      allSectionsOpt: "All Sections",
      autoPackOpt: "✨ Auto-Match Pack",
      noPersonaOpt: "— No Style Persona —",
      xyLabels: { tl: "Dark · Driving", tr: "Bright · Driving", bl: "Deep · Calm", br: "Airy · Intimate" },
      volLabel: "Gain",
      panLabel: "Pan",
      eqLowLabel: "Low",
      eqHighLabel: "High",
      revLabel: "Rev",
      duckLabel: "Duck",
      emptyLyricsHint: "Instrumental breathing section (add lyric lines below or select Verse/Chorus)",
      conflictModalTitle: "⚠️ Save Conflict Resolution (HTTP 409)",
      conflictChooseAllLocal: "Keep Local for All Conflicts",
      conflictChooseAllServer: "Keep Server for All Conflicts",
      conflictRefreshBtn: "Refresh Server Latest",
      conflictDiscardLocalBtn: "Discard Local & Load Latest",
      conflictLaterBtn: "Resolve Later (Keep Draft)",
      conflictApplyBtn: "Merge & Save New Revision",
    },
  };

  // ====================================================================
  // 2. Music Theory & Formatting Utilities
  // ====================================================================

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

  function midiToNoteName(midi) {
    const m = Math.round(Number(midi || 60));
    const pc = ((m % 12) + 12) % 12;
    const oct = Math.floor(m / 12) - 1;
    return `${NOTE_NAMES[pc]}${oct}`;
  }

  function isBlackKey(midi) {
    return [1, 3, 6, 8, 10].includes(((midi % 12) + 12) % 12);
  }

  function getScalePitchClasses(keyRoot, scaleMode) {
    const rootPc = NOTE_TO_PC[keyRoot] ?? 0;
    const ivs = SCALE_SEMITONES[scaleMode] || SCALE_SEMITONES.major;
    return new Set(ivs.map((iv) => (rootPc + iv) % 12));
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDuration(sec) {
    const s = Math.max(0, Math.round(Number(sec || 0)));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${m}:${String(rem).padStart(2, "0")}`;
  }

  function formatTimecode(globalBeat) {
    const b = Math.max(0, Number(globalBeat || 0));
    const bar = Math.floor(b / 4) + 1;
    const beatInBar = Math.floor(b % 4) + 1;
    const step = Math.floor((b * 4) % 4) + 1;
    return `${String(bar).padStart(2, "0")}:${beatInBar}:${step}`;
  }

  function toneBadgeText(tok) {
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

  function buildSandboxProject() {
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
      total_bars: 12,
      duration_seconds: 26.67,
      sections: baseSections,
      tracks_mix: [
        { name: "vocal", label: "主唱 / 主旋律 (Lead)", instrument: "airy_pop", gain_db: 1.2, pan: 0.0, mute: false, solo: false, eq_low_db: 0.0, eq_mid_db: 0.0, eq_high_db: 1.5, reverb_send: 0.26, sidechain_duck: 0.0 },
        { name: "chords", label: "和声铺底 (Chords)", instrument: "rhodes_ep", gain_db: -2.0, pan: -0.15, mute: false, solo: false, eq_low_db: 0.0, eq_mid_db: 0.5, eq_high_db: 0.0, reverb_send: 0.3, sidechain_duck: 0.28 },
        { name: "bass", label: "低音律动 (Bass)", instrument: "funky_bass", gain_db: -1.0, pan: 0.0, mute: false, solo: false, eq_low_db: 2.0, eq_mid_db: 0.0, eq_high_db: 0.0, reverb_send: 0.05, sidechain_duck: 0.35 },
        { name: "drums", label: "鼓组节拍 (Drums)", instrument: "retro_linn", gain_db: 0.0, pan: 0.0, mute: false, solo: false, eq_low_db: 1.2, eq_mid_db: 0.0, eq_high_db: 1.0, reverb_send: 0.12, sidechain_duck: 0.0 },
        { name: "arp", label: "琶音与氛围 (Arp & Air)", instrument: "brass_bell_arp", gain_db: -4.5, pan: 0.22, mute: false, solo: false, eq_low_db: 0.0, eq_mid_db: 0.0, eq_high_db: 2.0, reverb_send: 0.38, sidechain_duck: 0.22 },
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

  // ====================================================================
  // 4. Reactive Global State Tree (`window.__museStore`)
  // ====================================================================

  const synth = new global.MuseWebSynth();
  const humRecorder = new global.MuseHumRecorder();

  const state = {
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

  const listeners = new Set();
  function emitChange(reason = "update") {
    for (const fn of listeners) {
      try {
        fn(state, reason);
      } catch (err) {
        console.error("[MuseStore listener error]", err);
      }
    }
  }

  function t(key) {
    const dict = I18N[state.uiLang] || I18N.zh;
    return dict[key] ?? I18N.zh[key] ?? key;
  }

  function getBlueprint() {
    return state.currentProject ? state.currentProject.blueprint : null;
  }

  function getActiveSection() {
    const bp = getBlueprint();
    if (!bp || !Array.isArray(bp.sections) || !bp.sections.length) return null;
    return bp.sections.find((s) => s.id === state.activeSectionId) || bp.sections[0];
  }

  function setBusy(flag) {
    state.busy = Boolean(flag);
    const bar = document.getElementById("top-busy-bar");
    if (bar) bar.hidden = !state.busy;
  }

  function showToast(message, kind = "info", durationMs = 3400) {
    const stack = document.getElementById("toast-stack");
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

  async function apiRequest(path, options = {}) {
    const opts = { ...options };
    if (opts.body && !(opts.body instanceof FormData) && typeof opts.body !== "string") {
      opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
      opts.body = JSON.stringify(opts.body);
    }
    const resp = await fetch(path, opts);
    let data = null;
    const ct = resp.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      data = await resp.json();
    } else {
      data = await resp.text();
    }
    if (!resp.ok) {
      const detail = (data && typeof data === "object" && data.detail) || String(data || resp.statusText);
      const err = new Error(`HTTP ${resp.status}: ${detail}`);
      err.status = resp.status;
      err.detail = detail;
      throw err;
    }
    return data;
  }

  // Materializes sandbox preview into a real project seamlessly if user triggers a backend action
  async function ensurePersistedProject() {
    if (state.currentProject && !state.currentProject.isSandbox) {
      return state.currentProject.project_id;
    }
    const bp = getBlueprint();
    const res = await submitWish({
      wish_text:
        (document.getElementById("wish-input")?.value || "").trim() ||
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

  let _viewGen = 0;
  let _saveSeq = 0;
  let _discardEpoch = 0;
  let _confirmedSnapshot = null;
  let _resolveInFlight = null;

  const _saveQueue = {
    projectId: null,
    activeVariant: null,
    baseRevision: null,
    baseSnapshot: null,
    patch: null,
    inFlightPatch: null,
    postResolvePatch: null,
    timer: null,
    inFlight: null,
    lastError: null,
    lastStatus: "idle", // "idle" | "dirty" | "saving" | "failed" | "conflict"
    conflict: null,
    dirty: false,
  };

  const CONFLICT_SCALAR_FIELDS = [
    "bpm",
    "key_root",
    "scale_mode",
    "title",
    "language_mode",
    "vocal_gender",
    "mood_x",
    "mood_y",
    "game_loop_mode",
    "ambience_texture",
    "engine_mode",
  ];

  const CONFLICT_FIELD_LABELS = {
    active_variant: "活动变体 (Active Variant)",
    bpm: "BPM (速度)",
    key_root: "调号 (Key)",
    scale_mode: "调式 (Scale)",
    title: "曲目标题",
    language_mode: "歌唱语种",
    vocal_gender: "人声声线",
    mood_x: "情绪 X (明暗)",
    mood_y: "情绪 Y (能量)",
    game_loop_mode: "游戏无缝循环",
    ambience_texture: "环境底噪",
    engine_mode: "音频引擎",
    section_locks: "段落锁定",
    tracks_mix: "混音轨参数",
    sections: "段落乐谱与歌词",
    blueprint: "整曲蓝图",
  };

  function _cloneJson(obj) {
    return obj === undefined || obj === null ? null : JSON.parse(JSON.stringify(obj));
  }

  function _canonicalValue(val) {
    if (val === null || val === undefined) return null;
    if (Array.isArray(val)) return val.map(_canonicalValue);
    if (typeof val === "object") {
      const out = {};
      for (const k of Object.keys(val).sort()) {
        if (val[k] !== undefined) out[k] = _canonicalValue(val[k]);
      }
      return out;
    }
    return val;
  }

  function _deepEqual(a, b) {
    if (a === b) return true;
    return JSON.stringify(_canonicalValue(a)) === JSON.stringify(_canonicalValue(b));
  }

  function _normalizeScalar(field, val) {
    if (val === undefined || val === null) return null;
    if (field === "mood_x" || field === "mood_y") {
      const n = Number(val);
      return Number.isFinite(n) ? Number(n.toFixed(2)) : null;
    }
    if (field === "bpm") {
      const n = Number(val);
      return Number.isFinite(n) ? Math.round(n) : null;
    }
    if (field === "game_loop_mode") return Boolean(val);
    return val;
  }

  function _isHttp409Error(err) {
    return Boolean(err && (err.status === 409 || String(err.message || "").includes("HTTP 409")));
  }

  function _sectionContentWithoutLock(sec) {
    if (!sec || typeof sec !== "object") return null;
    const copy = _cloneJson(sec);
    delete copy.locked;
    return copy;
  }

  function _formatFieldValue(field, val) {
    if (val === undefined || val === null) return "—";
    if (field === "bpm") return `${val} BPM`;
    if (field === "game_loop_mode") return val ? "ON (开启)" : "OFF (关闭)";
    if (field === "mood_x" || field === "mood_y") {
      const n = Number(val);
      return Number.isFinite(n) ? n.toFixed(2) : String(val);
    }
    if (field === "section_locks") return val ? "🔒 已锁定 (Locked)" : "🔓 未锁定 (Unlocked)";
    if (field === "tracks_mix") {
      if (Array.isArray(val)) return `${val.length} 条混音轨`;
      if (val && typeof val === "object") {
        const g = Number(val.gain_db ?? 0);
        const p = Number(val.pan ?? 0);
        const rev = Math.round(Number(val.reverb_send ?? 0) * 100);
        const duck = Math.round(Number(val.sidechain_duck ?? 0) * 100);
        const panStr = Math.abs(p) < 0.05 ? "C" : p < 0 ? `L${Math.round(-p * 100)}` : `R${Math.round(p * 100)}`;
        return `${val.name || "track"}: ${g >= 0 ? "+" : ""}${g.toFixed(1)}dB · Pan ${panStr} · Rev ${rev}% · Duck ${duck}%${val.mute ? " · MUTE" : ""}${val.solo ? " · SOLO" : ""}`;
      }
    }
    if (field === "sections") {
      if (Array.isArray(val)) return `${val.length} 个段落`;
      if (val && typeof val === "object") {
        const melN = Array.isArray(val.melody_notes) ? val.melody_notes.length : 0;
        const lyrN = Array.isArray(val.lyrics_lines) ? val.lyrics_lines.length : 0;
        const drumHits = Object.values(val.drum_grid || {}).reduce(
          (acc, steps) => acc + (Array.isArray(steps) ? steps.filter(Boolean).length : 0),
          0
        );
        return `${val.label || val.id || "section"} (${val.bars || 4}B · 旋律${melN}音 · 鼓点${drumHits} · 歌词${lyrN}行${val.locked ? " · 🔒" : ""})`;
      }
    }
    if (field === "blueprint") {
      return val && typeof val === "object"
        ? `${val.title || "Untitled"} (${val.bpm} BPM · ${val.key_root} ${val.scale_mode})`
        : String(val);
    }
    return String(val);
  }

  function _readProjectScalar(project, bp, field) {
    if (field === "engine_mode") return _normalizeScalar(field, project?.engine_mode);
    return _normalizeScalar(field, bp?.[field]);
  }

  function _getBlueprintForVariant(project, variantKey) {
    if (!project) return null;
    if (variantKey && project.active_variant && project.active_variant !== variantKey) {
      return project.variants?.[variantKey] || project.blueprint || null;
    }
    return project.blueprint || project.variants?.[variantKey] || null;
  }

  function _summarizeConflictForApi(conflict) {
    if (!conflict) return null;
    return {
      projectId: conflict.projectId,
      expectedVariant: conflict.expectedVariant,
      baseRevision: conflict.baseRevision,
      serverRevision: conflict.serverRevision,
      serverVariant: conflict.serverVariant,
      detail: conflict.detail,
      fetchError: conflict.fetchError,
      variantMismatch: Boolean(conflict.variantMismatch),
      isLockedSectionConflict: Boolean(conflict.isLockedSectionConflict),
      hasSameFieldConflicts: Boolean(conflict.hasSameFieldConflicts),
      hasNonOverlappingReplays: Boolean(conflict.hasNonOverlappingReplays),
      canAutoSafeReplay: Boolean(conflict.canAutoSafeReplay),
      allResolved: Boolean(conflict.allResolved),
      entries: (conflict.entries || []).map((e) => ({
        id: e.id,
        field: e.field,
        subKey: e.subKey || null,
        label: e.label,
        status: e.status,
        baseValue: _cloneJson(e.baseValue),
        localValue: _cloneJson(e.localValue),
        serverValue: _cloneJson(e.serverValue),
        baseDisplay: e.baseDisplay,
        localDisplay: e.localDisplay,
        serverDisplay: e.serverDisplay,
        choice: e.choice,
        remotelyLocked: Boolean(e.remotelyLocked),
        reason: e.reason || "",
      })),
    };
  }

  function _mergePatchPayload(base, incoming) {
    const merged = { ...(base || {}), ...(incoming || {}) };
    if (base?.section_locks || incoming?.section_locks) {
      merged.section_locks = { ...(base?.section_locks || {}), ...(incoming?.section_locks || {}) };
    }
    return merged;
  }

  function _buildConflictModel({
    pid,
    expectedVariant,
    baseRev,
    baseSnapshot,
    pendingPatch,
    serverResponse,
    errorDetail,
    fetchError,
    previousConflict,
  }) {
    const remoteProject = serverResponse?.project || null;
    const prevChoiceById = new Map();
    const prevServerValById = new Map();
    if (previousConflict && Array.isArray(previousConflict.entries)) {
      for (const pe of previousConflict.entries) {
        if (pe.choice) prevChoiceById.set(pe.id, pe.choice);
        prevServerValById.set(pe.id, pe.serverValue);
      }
    }

    if (fetchError || !remoteProject) {
      return {
        projectId: pid,
        expectedVariant,
        baseRevision: baseRev,
        serverRevision: null,
        serverVariant: null,
        serverResponse: null,
        serverProject: null,
        detail: errorDetail || "",
        fetchError: fetchError || "未能获取服务端最新工程状态。",
        variantMismatch: false,
        isLockedSectionConflict: false,
        entries: [],
        hasSameFieldConflicts: false,
        hasNonOverlappingReplays: false,
        canAutoSafeReplay: false,
        allResolved: false,
      };
    }

    const variantMismatch = Boolean(
      expectedVariant && remoteProject.active_variant && remoteProject.active_variant !== expectedVariant
    );
    const baseBp = _getBlueprintForVariant(baseSnapshot, expectedVariant);
    const remoteBp = _getBlueprintForVariant(remoteProject, expectedVariant);
    const hasReliableBase = Boolean(
      baseSnapshot &&
        baseBp &&
        baseSnapshot.project_id === pid &&
        (!Number.isInteger(baseRev) || !Number.isInteger(baseSnapshot.revision) || baseSnapshot.revision === baseRev)
    );
    const isLockedSectionConflict = Boolean(
      Number.isInteger(baseRev) &&
        Number.isInteger(remoteProject.revision) &&
        remoteProject.revision === baseRev &&
        /locked|unlock/i.test(String(errorDetail || ""))
    );

    const patch = pendingPatch || {};
    const entries = [];

    function _restoreChoice(id, status, serverVal) {
      const prev = prevChoiceById.get(id);
      if (status === "safe_replay") {
        return prev === "server" ? "server" : "local";
      }
      if (status === "conflict") {
        if (prev && prevServerValById.has(id) && _deepEqual(prevServerValById.get(id), serverVal)) {
          return prev;
        }
        return null;
      }
      return "server";
    }

    function _classifyThreeWay(localVal, baseVal, serverVal, forceConflict = false) {
      if (!forceConflict && _deepEqual(localVal, serverVal)) {
        return "converged";
      }
      if (!forceConflict && hasReliableBase && !variantMismatch && _deepEqual(serverVal, baseVal) && !_deepEqual(localVal, baseVal)) {
        return "safe_replay";
      }
      return "conflict";
    }

    // 1. Active variant mismatch
    if (variantMismatch) {
      const id = "active_variant";
      entries.push({
        id,
        field: "active_variant",
        subKey: null,
        label: CONFLICT_FIELD_LABELS.active_variant,
        status: "conflict",
        baseValue: expectedVariant,
        localValue: expectedVariant,
        serverValue: remoteProject.active_variant,
        baseDisplay: `Variant ${expectedVariant}`,
        localDisplay: `保持 Variant ${expectedVariant} 并重放本地修改`,
        serverDisplay: `Variant ${remoteProject.active_variant}`,
        choice: _restoreChoice(id, "conflict", remoteProject.active_variant),
        remotelyLocked: false,
        reason: `另一客户端已将活动变体切换为 ${remoteProject.active_variant}，请先决定保留哪一变体。`,
      });
    }

    // 2. Scalar fields (local pending vs remote)
    for (const field of CONFLICT_SCALAR_FIELDS) {
      const hasLocal = Object.prototype.hasOwnProperty.call(patch, field) && patch[field] !== undefined;
      const baseVal = hasReliableBase ? _readProjectScalar(baseSnapshot, baseBp, field) : undefined;
      const serverVal = _readProjectScalar(remoteProject, remoteBp, field);

      if (hasLocal) {
        const localVal = _normalizeScalar(field, patch[field]);
        const status = _classifyThreeWay(localVal, baseVal, serverVal);
        entries.push({
          id: field,
          field,
          subKey: null,
          label: CONFLICT_FIELD_LABELS[field] || field,
          status,
          baseValue: baseVal,
          localValue: localVal,
          serverValue: serverVal,
          baseDisplay: _formatFieldValue(field, baseVal),
          localDisplay: _formatFieldValue(field, localVal),
          serverDisplay: _formatFieldValue(field, serverVal),
          choice: _restoreChoice(field, status, serverVal),
          remotelyLocked: false,
          reason:
            status === "safe_replay"
              ? "服务端未修改该字段，可安全重放到最新修订。"
              : status === "converged"
                ? "服务端最新值已与本地修改一致。"
                : "两端均修改了该字段（或缺少基线），请选择保留哪一版。",
        });
      } else if (hasReliableBase && !_deepEqual(serverVal, baseVal)) {
        entries.push({
          id: `remote:${field}`,
          field,
          subKey: null,
          label: CONFLICT_FIELD_LABELS[field] || field,
          status: "remote_only",
          baseValue: baseVal,
          localValue: baseVal,
          serverValue: serverVal,
          baseDisplay: _formatFieldValue(field, baseVal),
          localDisplay: "（本地未修改）",
          serverDisplay: _formatFieldValue(field, serverVal),
          choice: "server",
          remotelyLocked: false,
          reason: "另一客户端已保存该字段更新，合并提交时将自动保留服务端最新版。",
        });
      }
    }

    // 3. Section locks (per section_id)
    const baseSecMap = new Map((baseBp?.sections || []).map((s) => [s.id, s]));
    const remoteSecMap = new Map((remoteBp?.sections || []).map((s) => [s.id, s]));
    const localLocks = patch.section_locks && typeof patch.section_locks === "object" ? patch.section_locks : {};

    for (const [sid, rawLocked] of Object.entries(localLocks)) {
      const id = `section_locks:${sid}`;
      const baseSec = baseSecMap.get(sid);
      const remoteSec = remoteSecMap.get(sid);
      const baseVal = baseSec !== undefined ? Boolean(baseSec.locked) : undefined;
      const localVal = Boolean(rawLocked);
      const serverVal = remoteSec !== undefined ? Boolean(remoteSec.locked) : undefined;
      const status = _classifyThreeWay(localVal, baseVal, serverVal);
      const secLabel = remoteSec?.label || baseSec?.label || sid;
      entries.push({
        id,
        field: "section_locks",
        subKey: sid,
        label: `段落锁定 · ${secLabel}`,
        status,
        baseValue: baseVal,
        localValue: localVal,
        serverValue: serverVal,
        baseDisplay: _formatFieldValue("section_locks", baseVal),
        localDisplay: _formatFieldValue("section_locks", localVal),
        serverDisplay: _formatFieldValue("section_locks", serverVal),
        choice: _restoreChoice(id, status, serverVal),
        remotelyLocked: Boolean(serverVal),
        reason:
          status === "safe_replay"
            ? "服务端未改变该段锁状态，可安全重放。"
            : status === "converged"
              ? "服务端锁状态已与本地一致。"
              : "服务端与本地对该段锁定状态不一致，请选择保留哪一版。",
      });
    }
    if (hasReliableBase) {
      for (const [sid, remoteSec] of remoteSecMap.entries()) {
        if (Object.prototype.hasOwnProperty.call(localLocks, sid)) continue;
        const baseSec = baseSecMap.get(sid);
        if (baseSec && Boolean(baseSec.locked) !== Boolean(remoteSec.locked)) {
          entries.push({
            id: `remote:section_locks:${sid}`,
            field: "section_locks",
            subKey: sid,
            label: `段落锁定 · ${remoteSec.label || sid}`,
            status: "remote_only",
            baseValue: Boolean(baseSec.locked),
            localValue: Boolean(baseSec.locked),
            serverValue: Boolean(remoteSec.locked),
            baseDisplay: _formatFieldValue("section_locks", Boolean(baseSec.locked)),
            localDisplay: "（本地未修改）",
            serverDisplay: _formatFieldValue("section_locks", Boolean(remoteSec.locked)),
            choice: "server",
            remotelyLocked: Boolean(remoteSec.locked),
            reason: "另一客户端更新了该段锁状态，合并时将保留服务端最新版。",
          });
        }
      }
    }

    // 4. Tracks mix (per track name when base available)
    if (Array.isArray(patch.tracks_mix)) {
      const baseTracks = Array.isArray(baseBp?.tracks_mix) ? baseBp.tracks_mix : null;
      const remoteTracks = Array.isArray(remoteBp?.tracks_mix) ? remoteBp.tracks_mix : null;
      if (hasReliableBase && baseTracks && remoteTracks) {
        const baseByName = new Map(baseTracks.map((tr) => [tr.name, tr]));
        const remoteByName = new Map(remoteTracks.map((tr) => [tr.name, tr]));
        const handledTracks = new Set();
        for (const localTr of patch.tracks_mix) {
          const name = localTr?.name;
          if (!name) continue;
          const baseTr = baseByName.get(name);
          const remoteTr = remoteByName.get(name);
          if (baseTr && _deepEqual(localTr, baseTr)) {
            continue; // untouched locally
          }
          handledTracks.add(name);
          const id = `tracks_mix:${name}`;
          const status = _classifyThreeWay(localTr, baseTr, remoteTr);
          entries.push({
            id,
            field: "tracks_mix",
            subKey: name,
            label: `混音轨 · ${name}`,
            status,
            baseValue: _cloneJson(baseTr),
            localValue: _cloneJson(localTr),
            serverValue: _cloneJson(remoteTr),
            baseDisplay: _formatFieldValue("tracks_mix", baseTr),
            localDisplay: _formatFieldValue("tracks_mix", localTr),
            serverDisplay: _formatFieldValue("tracks_mix", remoteTr),
            choice: _restoreChoice(id, status, remoteTr),
            remotelyLocked: false,
            reason:
              status === "safe_replay"
                ? "服务端未改动该音轨混音参数，可安全重放。"
                : status === "converged"
                  ? "服务端该音轨参数已与本地一致。"
                  : "两端均调整了该音轨混音参数，请选择保留哪一版。",
          });
        }
        for (const remoteTr of remoteTracks) {
          const name = remoteTr?.name;
          if (!name || handledTracks.has(name)) continue;
          const baseTr = baseByName.get(name);
          if (baseTr && !_deepEqual(remoteTr, baseTr)) {
            entries.push({
              id: `remote:tracks_mix:${name}`,
              field: "tracks_mix",
              subKey: name,
              label: `混音轨 · ${name}`,
              status: "remote_only",
              baseValue: _cloneJson(baseTr),
              localValue: _cloneJson(baseTr),
              serverValue: _cloneJson(remoteTr),
              baseDisplay: _formatFieldValue("tracks_mix", baseTr),
              localDisplay: "（本地未修改）",
              serverDisplay: _formatFieldValue("tracks_mix", remoteTr),
              choice: "server",
              remotelyLocked: false,
              reason: "另一客户端调整了该音轨参数，合并时将保留服务端最新版。",
            });
          }
        }
      } else {
        const status = _classifyThreeWay(patch.tracks_mix, baseTracks, remoteTracks);
        entries.push({
          id: "tracks_mix",
          field: "tracks_mix",
          subKey: null,
          label: CONFLICT_FIELD_LABELS.tracks_mix,
          status,
          baseValue: _cloneJson(baseTracks),
          localValue: _cloneJson(patch.tracks_mix),
          serverValue: _cloneJson(remoteTracks),
          baseDisplay: _formatFieldValue("tracks_mix", baseTracks),
          localDisplay: _formatFieldValue("tracks_mix", patch.tracks_mix),
          serverDisplay: _formatFieldValue("tracks_mix", remoteTracks),
          choice: _restoreChoice("tracks_mix", status, remoteTracks),
          remotelyLocked: false,
          reason: "混音台参数存在并发变更，请选择保留哪一版。",
        });
      }
    }

    // 5. Sections content (per section id when base available)
    if (Array.isArray(patch.sections)) {
      const baseSecs = Array.isArray(baseBp?.sections) ? baseBp.sections : null;
      const remoteSecs = Array.isArray(remoteBp?.sections) ? remoteBp.sections : null;
      const sameStructure = Boolean(
        hasReliableBase &&
          baseSecs &&
          remoteSecs &&
          baseSecs.length === patch.sections.length &&
          baseSecs.length === remoteSecs.length &&
          patch.sections.every((s, idx) => s?.id && s.id === baseSecs[idx]?.id && s.id === remoteSecs[idx]?.id)
      );
      if (sameStructure) {
        const handledSecs = new Set();
        for (const localSec of patch.sections) {
          const sid = localSec.id;
          const baseSec = baseSecMap.get(sid);
          const remoteSec = remoteSecMap.get(sid);
          const localContent = _sectionContentWithoutLock(localSec);
          const baseContent = _sectionContentWithoutLock(baseSec);
          const remoteContent = _sectionContentWithoutLock(remoteSec);
          if (_deepEqual(localContent, baseContent)) {
            continue; // untouched locally
          }
          handledSecs.add(sid);
          const remotelyLocked = Boolean(remoteSec?.locked);
          const id = `sections:${sid}`;
          const status = _classifyThreeWay(localContent, baseContent, remoteContent, remotelyLocked);
          entries.push({
            id,
            field: "sections",
            subKey: sid,
            label: `段落内容 · ${remoteSec?.label || localSec.label || sid}`,
            status,
            baseValue: _cloneJson(baseSec),
            localValue: _cloneJson(localSec),
            serverValue: _cloneJson(remoteSec),
            baseDisplay: _formatFieldValue("sections", baseSec),
            localDisplay: _formatFieldValue("sections", localSec),
            serverDisplay: _formatFieldValue("sections", remoteSec),
            choice: _restoreChoice(id, status, remoteSec),
            remotelyLocked,
            reason: remotelyLocked
              ? "服务端已锁定该段落，无法直接覆盖其内容（需先解锁或保留服务端版本）。"
              : status === "safe_replay"
                ? "服务端未修改该段落内容，可安全重放。"
                : status === "converged"
                  ? "服务端该段落内容已与本地一致。"
                  : "两端均修改了该段落的音符/鼓型/歌词，请选择保留哪一版。",
          });
        }
        for (const remoteSec of remoteSecs) {
          const sid = remoteSec.id;
          if (handledSecs.has(sid)) continue;
          const baseSec = baseSecMap.get(sid);
          if (!_deepEqual(_sectionContentWithoutLock(remoteSec), _sectionContentWithoutLock(baseSec))) {
            entries.push({
              id: `remote:sections:${sid}`,
              field: "sections",
              subKey: sid,
              label: `段落内容 · ${remoteSec.label || sid}`,
              status: "remote_only",
              baseValue: _cloneJson(baseSec),
              localValue: _cloneJson(baseSec),
              serverValue: _cloneJson(remoteSec),
              baseDisplay: _formatFieldValue("sections", baseSec),
              localDisplay: "（本地未修改）",
              serverDisplay: _formatFieldValue("sections", remoteSec),
              choice: "server",
              remotelyLocked: Boolean(remoteSec.locked),
              reason: "另一客户端更新了该段落内容，合并时将保留服务端最新版。",
            });
          }
        }
      } else {
        const status = _classifyThreeWay(patch.sections, baseSecs, remoteSecs, isLockedSectionConflict);
        entries.push({
          id: "sections",
          field: "sections",
          subKey: null,
          label: CONFLICT_FIELD_LABELS.sections,
          status,
          baseValue: _cloneJson(baseSecs),
          localValue: _cloneJson(patch.sections),
          serverValue: _cloneJson(remoteSecs),
          baseDisplay: _formatFieldValue("sections", baseSecs),
          localDisplay: _formatFieldValue("sections", patch.sections),
          serverDisplay: _formatFieldValue("sections", remoteSecs),
          choice: _restoreChoice("sections", status, remoteSecs),
          remotelyLocked: isLockedSectionConflict,
          reason: isLockedSectionConflict
            ? "服务端拒绝修改已锁定段落，请保留服务端版本或先单独解锁。"
            : "段落结构或内容存在并发变更，请选择保留哪一版。",
        });
      }
    }

    // 6. Full blueprint replacement (rare)
    if (patch.blueprint) {
      const status = _classifyThreeWay(patch.blueprint, baseBp, remoteBp, isLockedSectionConflict);
      entries.push({
        id: "blueprint",
        field: "blueprint",
        subKey: null,
        label: CONFLICT_FIELD_LABELS.blueprint,
        status,
        baseValue: _cloneJson(baseBp),
        localValue: _cloneJson(patch.blueprint),
        serverValue: _cloneJson(remoteBp),
        baseDisplay: _formatFieldValue("blueprint", baseBp),
        localDisplay: _formatFieldValue("blueprint", patch.blueprint),
        serverDisplay: _formatFieldValue("blueprint", remoteBp),
        choice: _restoreChoice("blueprint", status, remoteBp),
        remotelyLocked: isLockedSectionConflict,
        reason: "整曲蓝图存在并发修改，请选择保留哪一版。",
      });
    }

    const conflictEntries = entries.filter((e) => e.status === "conflict");
    const safeReplayEntries = entries.filter((e) => e.status === "safe_replay");
    const hasSameFieldConflicts = conflictEntries.length > 0;
    const hasNonOverlappingReplays = safeReplayEntries.length > 0;
    const canAutoSafeReplay = Boolean(!variantMismatch && !isLockedSectionConflict && !hasSameFieldConflicts);
    const allResolved = conflictEntries.every((e) => e.choice === "local" || e.choice === "server");

    return {
      projectId: pid,
      expectedVariant,
      baseRevision: baseRev,
      serverRevision: remoteProject.revision,
      serverVariant: remoteProject.active_variant,
      serverResponse,
      serverProject: remoteProject,
      detail: errorDetail || "",
      fetchError: null,
      variantMismatch,
      isLockedSectionConflict,
      entries,
      hasSameFieldConflicts,
      hasNonOverlappingReplays,
      canAutoSafeReplay,
      allResolved,
    };
  }

  function _recomputeConflictFlags(conflict) {
    if (!conflict) return;
    const conflictEntries = (conflict.entries || []).filter((e) => e.status === "conflict");
    const safeReplayEntries = (conflict.entries || []).filter((e) => e.status === "safe_replay");
    conflict.hasSameFieldConflicts = conflictEntries.length > 0;
    conflict.hasNonOverlappingReplays = safeReplayEntries.length > 0;
    conflict.canAutoSafeReplay = Boolean(
      !conflict.fetchError &&
        conflict.serverProject &&
        !conflict.variantMismatch &&
        !conflict.isLockedSectionConflict &&
        !conflict.hasSameFieldConflicts
    );
    conflict.allResolved = Boolean(
      !conflict.fetchError &&
        conflict.serverProject &&
        conflictEntries.every((e) => e.choice === "local" || e.choice === "server")
    );
  }

  function _buildResolvedSubmission(conflict) {
    const outPatch = {};
    const remoteProject = conflict.serverProject;
    const remoteBp = _getBlueprintForVariant(remoteProject, conflict.expectedVariant);

    if (conflict.variantMismatch) {
      const varEntry = conflict.entries.find((e) => e.id === "active_variant");
      if (!varEntry || varEntry.choice === "server") {
        return { adoptServerOnly: true, patch: {}, unlockFirst: null };
      }
      outPatch.active_variant = conflict.expectedVariant;
    }

    let tracksOut = null;
    let sectionsOut = null;

    for (const entry of conflict.entries) {
      if (entry.status !== "safe_replay" && entry.status !== "conflict") continue;
      if (entry.field === "active_variant") continue;
      if (entry.choice !== "local") continue;

      if (CONFLICT_SCALAR_FIELDS.includes(entry.field)) {
        outPatch[entry.field] = _cloneJson(entry.localValue);
      } else if (entry.field === "section_locks" && entry.subKey) {
        if (!outPatch.section_locks) outPatch.section_locks = {};
        outPatch.section_locks[entry.subKey] = Boolean(entry.localValue);
      } else if (entry.field === "tracks_mix") {
        if (entry.subKey) {
          if (!tracksOut) tracksOut = _cloneJson(remoteBp?.tracks_mix || []);
          const idx = tracksOut.findIndex((tr) => tr?.name === entry.subKey);
          if (idx >= 0) tracksOut[idx] = _cloneJson(entry.localValue);
          else tracksOut.push(_cloneJson(entry.localValue));
        } else {
          tracksOut = _cloneJson(entry.localValue);
        }
      } else if (entry.field === "sections") {
        if (entry.subKey) {
          if (!sectionsOut) sectionsOut = _cloneJson(remoteBp?.sections || []);
          const idx = sectionsOut.findIndex((s) => s?.id === entry.subKey);
          if (idx >= 0) {
            const keepLock = Boolean(sectionsOut[idx]?.locked);
            const mergedSec = _cloneJson(entry.localValue);
            mergedSec.locked = keepLock;
            sectionsOut[idx] = mergedSec;
          }
        } else {
          sectionsOut = _cloneJson(entry.localValue);
        }
      } else if (entry.field === "blueprint") {
        outPatch.blueprint = _cloneJson(entry.localValue);
      }
    }

    if (tracksOut) outPatch.tracks_mix = tracksOut;
    if (sectionsOut) outPatch.sections = sectionsOut;

    // Respect P0-07: never combine explicit section_locks unlock with sections/blueprint mutation in one PUT
    let unlockFirst = null;
    if (outPatch.section_locks && (outPatch.sections || outPatch.blueprint)) {
      const remoteLockedIds = new Set((remoteBp?.sections || []).filter((s) => s.locked).map((s) => s.id));
      const unlocks = {};
      const remainingLocks = {};
      for (const [sid, val] of Object.entries(outPatch.section_locks)) {
        if (!val && remoteLockedIds.has(sid)) unlocks[sid] = false;
        else remainingLocks[sid] = val;
      }
      if (Object.keys(unlocks).length > 0) {
        unlockFirst = { section_locks: unlocks };
        if (outPatch.active_variant) unlockFirst.active_variant = outPatch.active_variant;
        if (Object.keys(remainingLocks).length > 0) outPatch.section_locks = remainingLocks;
        else delete outPatch.section_locks;
      }
    }

    const hasAnyChange = Object.keys(outPatch).length > 0 || Boolean(unlockFirst);
    return {
      adoptServerOnly: !hasAnyChange,
      patch: outPatch,
      unlockFirst,
    };
  }

  function renderSaveStatusIndicator() {
    const btn = document.getElementById("btn-save-status");
    const led = document.getElementById("save-status-led");
    const txt = document.getElementById("save-status-text");
    if (!btn) return;

    const hasConflict = Boolean(_saveQueue.conflict || _saveQueue.lastStatus === "conflict");
    const hasFailed = Boolean(!hasConflict && _saveQueue.lastStatus === "failed" && _saveQueue.dirty);
    const hasDirty = Boolean(_saveQueue.dirty || _saveQueue.patch || _saveQueue.inFlightPatch);

    if (!hasConflict && !hasFailed) {
      btn.hidden = true;
      btn.classList.remove("is-conflict", "is-failed");
      btn.dataset.saveState = hasDirty ? "dirty" : "clean";
      return;
    }

    btn.hidden = false;
    btn.classList.toggle("is-conflict", hasConflict);
    btn.classList.toggle("is-failed", hasFailed);
    btn.dataset.saveState = hasConflict ? "conflict" : "failed";

    if (led) {
      led.className = `status-led ${hasConflict ? "danger" : "warn"}`;
    }
    if (txt) {
      if (hasConflict) {
        const c = _saveQueue.conflict;
        const revSpan =
          c && Number.isInteger(c.baseRevision) && Number.isInteger(c.serverRevision)
            ? ` (r${c.baseRevision}→r${c.serverRevision})`
            : "";
        txt.textContent = `保存冲突${revSpan} · 处理`;
      } else {
        txt.textContent = "保存失败 · 点击重试";
      }
    }
    btn.title = hasConflict
      ? "存在未处理的 409 保存冲突，点击打开冲突对比窗口"
      : `上次保存失败：${_saveQueue.lastError?.message || "请重试"}`;
  }

  function renderConflictModal() {
    const conflict = _saveQueue.conflict;
    const banner = document.getElementById("conflict-summary-banner");
    const metaStrip = document.getElementById("conflict-meta-strip");
    const quickBar = document.getElementById("conflict-quick-actions");
    const list = document.getElementById("conflict-fields-list");
    const errBox = document.getElementById("conflict-error-box");
    const applyBtn = document.getElementById("btn-conflict-apply");
    if (!list) return;

    list.innerHTML = "";
    if (metaStrip) metaStrip.innerHTML = "";
    if (errBox) {
      errBox.hidden = true;
      errBox.textContent = "";
    }

    if (!conflict) {
      if (banner) {
        banner.className = "conflict-banner";
        banner.textContent = "当前没有未处理的保存冲突。";
      }
      if (quickBar) quickBar.hidden = true;
      if (applyBtn) applyBtn.disabled = true;
      return;
    }

    _recomputeConflictFlags(conflict);

    if (metaStrip) {
      const pills = [
        ["工程", conflict.projectId || "—"],
        ["本地基线修订", Number.isInteger(conflict.baseRevision) ? `rev ${conflict.baseRevision}` : "—"],
        ["服务端最新修订", Number.isInteger(conflict.serverRevision) ? `rev ${conflict.serverRevision}` : "读取失败"],
        ["变体", conflict.variantMismatch ? `${conflict.expectedVariant} → ${conflict.serverVariant}` : (conflict.serverVariant || conflict.expectedVariant || "A")],
      ];
      for (const [k, v] of pills) {
        const pill = document.createElement("span");
        pill.className = "conflict-meta-pill";
        pill.textContent = `${k}: `;
        const strong = document.createElement("strong");
        strong.textContent = String(v);
        pill.appendChild(strong);
        metaStrip.appendChild(pill);
      }
    }

    if (conflict.fetchError) {
      if (banner) {
        banner.className = "conflict-banner is-error";
        banner.textContent = `无法读取服务端最新蓝图（${conflict.fetchError}）。您的本地未确认补丁仍安全保留，请点击「刷新服务端最新版」重试。`;
      }
      if (quickBar) quickBar.hidden = false;
      if (applyBtn) {
        applyBtn.disabled = true;
        applyBtn.textContent = "等待读取服务端最新版";
      }
      return;
    }

    const conflictEntries = conflict.entries.filter((e) => e.status === "conflict");
    const safeReplayEntries = conflict.entries.filter((e) => e.status === "safe_replay");
    const chosenConflicts = conflictEntries.filter((e) => e.choice === "local" || e.choice === "server").length;

    if (banner) {
      if (conflict.hasSameFieldConflicts) {
        banner.className = "conflict-banner has-conflict";
        banner.textContent = `检测到 ${conflictEntries.length} 项同字段并发冲突${
          safeReplayEntries.length ? `，以及 ${safeReplayEntries.length} 项无重叠本地修改` : ""
        }。请为每个冲突字段选择保留「本地版本」或「服务端版本」，再提交新修订。`;
      } else if (conflict.hasNonOverlappingReplays) {
        banner.className = "conflict-banner";
        banner.textContent = `好消息：服务端已更新至 rev ${conflict.serverRevision}，但您的 ${safeReplayEntries.length} 项本地修改与服务端变更无字段重叠，可直接安全重放并保留双端修改。`;
      } else {
        banner.className = "conflict-banner";
        banner.textContent = `服务端最新修订 rev ${conflict.serverRevision} 已包含您的修改（无剩余差异），点击确认即可同步最新版并清除脏态。`;
      }
    }

    if (quickBar) {
      quickBar.hidden = false;
      const btnLocal = document.getElementById("btn-conflict-choose-local");
      const btnServer = document.getElementById("btn-conflict-choose-server");
      if (btnLocal) btnLocal.hidden = !conflict.hasSameFieldConflicts;
      if (btnServer) btnServer.hidden = !conflict.hasSameFieldConflicts;
    }

    const badgeTextMap = {
      conflict: "同字段冲突 · 需选择",
      safe_replay: "无重叠 · 可安全重放",
      remote_only: "服务端新变更 · 自动保留",
      converged: "双端已一致",
    };

    for (const entry of conflict.entries) {
      const card = document.createElement("div");
      card.className = `conflict-entry-card status-${entry.status}`;
      card.dataset.entryId = entry.id;
      card.dataset.entryStatus = entry.status;
      card.dataset.entryChoice = entry.choice || "";

      const head = document.createElement("div");
      head.className = "conflict-entry-head";
      const titleEl = document.createElement("span");
      titleEl.className = "conflict-entry-title";
      titleEl.textContent = entry.label;
      const badgeEl = document.createElement("span");
      badgeEl.className = `conflict-status-badge status-${entry.status}`;
      badgeEl.textContent = badgeTextMap[entry.status] || entry.status;
      head.appendChild(titleEl);
      head.appendChild(badgeEl);
      card.appendChild(head);

      const grid = document.createElement("div");
      grid.className = "conflict-values-grid";
      const cols = [
        ["原基线值", entry.baseDisplay],
        ["我的本地修改", entry.localDisplay],
        ["服务端最新值", entry.serverDisplay],
      ];
      for (const [colLabel, colVal] of cols) {
        const box = document.createElement("div");
        box.className = "conflict-val-box";
        const lbl = document.createElement("span");
        lbl.className = "conflict-val-label";
        lbl.textContent = colLabel;
        const valEl = document.createElement("span");
        valEl.className = "conflict-val-text";
        valEl.textContent = colVal;
        box.appendChild(lbl);
        box.appendChild(valEl);
        grid.appendChild(box);
      }
      card.appendChild(grid);

      if (entry.reason) {
        const note = document.createElement("div");
        note.className = "conflict-entry-note";
        note.textContent = entry.reason;
        card.appendChild(note);
      }

      if (entry.status === "conflict" || entry.status === "safe_replay") {
        const choicesRow = document.createElement("div");
        choicesRow.className = "conflict-choice-group";

        const localBtn = document.createElement("button");
        localBtn.type = "button";
        localBtn.className = `conflict-choice-btn ${entry.choice === "local" ? "selected-local" : ""}`;
        localBtn.dataset.entryId = entry.id;
        localBtn.dataset.conflictChoice = "local";
        localBtn.setAttribute("aria-pressed", entry.choice === "local" ? "true" : "false");
        localBtn.textContent = `保留本地版本 (${entry.localDisplay})`;
        localBtn.addEventListener("click", () => setConflictChoice(entry.id, "local"));

        const serverBtn = document.createElement("button");
        serverBtn.type = "button";
        serverBtn.className = `conflict-choice-btn ${entry.choice === "server" ? "selected-server" : ""}`;
        serverBtn.dataset.entryId = entry.id;
        serverBtn.dataset.conflictChoice = "server";
        serverBtn.setAttribute("aria-pressed", entry.choice === "server" ? "true" : "false");
        serverBtn.textContent = `保留服务端版本 (${entry.serverDisplay})`;
        serverBtn.addEventListener("click", () => setConflictChoice(entry.id, "server"));

        choicesRow.appendChild(localBtn);
        choicesRow.appendChild(serverBtn);
        card.appendChild(choicesRow);
      }

      list.appendChild(card);
    }

    if (applyBtn) {
      applyBtn.disabled = !conflict.allResolved;
      if (!conflict.allResolved) {
        applyBtn.textContent = `请先选择冲突字段 (${chosenConflicts}/${conflictEntries.length})`;
      } else {
        const previewSub = _buildResolvedSubmission(conflict);
        if (previewSub.adoptServerOnly) {
          applyBtn.textContent = `采用服务端最新版 (rev ${conflict.serverRevision}) 并清除脏态`;
        } else if (conflict.canAutoSafeReplay) {
          applyBtn.textContent = `安全重放非重叠补丁并保存 (rev ${conflict.serverRevision} → ${conflict.serverRevision + 1})`;
        } else {
          applyBtn.textContent = `应用选择并提交新修订 (rev ${conflict.serverRevision} → ${conflict.serverRevision + 1})`;
        }
      }
    }
  }

  function setConflictChoice(entryId, choice) {
    if (!["local", "server"].includes(choice) || !_saveQueue.conflict) return false;
    const entry = (_saveQueue.conflict.entries || []).find((e) => e.id === entryId || e.field === entryId);
    if (!entry || (entry.status !== "conflict" && entry.status !== "safe_replay")) return false;
    entry.choice = choice;
    _recomputeConflictFlags(_saveQueue.conflict);
    renderConflictModal();
    emitChange("conflict");
    return true;
  }

  function setAllConflictChoices(choice) {
    if (!["local", "server"].includes(choice) || !_saveQueue.conflict) return false;
    for (const entry of _saveQueue.conflict.entries || []) {
      if (entry.status === "conflict") {
        entry.choice = choice;
      }
    }
    _recomputeConflictFlags(_saveQueue.conflict);
    renderConflictModal();
    emitChange("conflict");
    return true;
  }

  async function inspectSaveConflict(opts = {}) {
    if (!opts.fromFlush && _saveQueue.inFlight) {
      await _saveQueue.inFlight;
    }
    const pid = _saveQueue.projectId || (state.currentProject && !state.currentProject.isSandbox ? state.currentProject.project_id : null);
    if (!pid || !_saveQueue.patch) {
      return null;
    }
    const reqDiscardEpoch = _discardEpoch;
    const reqGen = _viewGen;
    const expectedVariant = _saveQueue.activeVariant || state.currentProject?.active_variant || "A";
    const baseRev = _saveQueue.baseRevision;
    const baseSnapshot = _saveQueue.baseSnapshot;
    const pendingPatch = _cloneJson(_saveQueue.patch);
    const prevConflict = opts.preserveChoices ? _saveQueue.conflict : null;
    const errorDetail = opts.errorDetail || _saveQueue.conflict?.detail || _saveQueue.lastError?.message || "";

    let serverResponse = null;
    let fetchError = null;
    try {
      serverResponse = await apiRequest(`/api/projects/${encodeURIComponent(pid)}`);
    } catch (err) {
      fetchError = err?.message || String(err);
    }

    if (reqDiscardEpoch !== _discardEpoch || reqGen !== _viewGen) {
      return null;
    }

    // Re-read latest accumulated patch in case user edited while GET was in flight
    const currentPatch = _cloneJson(_saveQueue.patch || pendingPatch);
    const model = _buildConflictModel({
      pid,
      expectedVariant,
      baseRev,
      baseSnapshot,
      pendingPatch: currentPatch,
      serverResponse,
      errorDetail,
      fetchError,
      previousConflict: prevConflict,
    });
    _saveQueue.conflict = model;
    _saveQueue.lastStatus = "conflict";
    renderSaveStatusIndicator();
    renderConflictModal();
    if (opts.openModal !== false && (!fetchError || !opts.silentOnFetchError)) {
      openModal("modal-save-conflict");
    }
    emitChange("conflict");
    return _summarizeConflictForApi(model);
  }

  async function openConflictModal(opts = {}) {
    if (!_saveQueue.conflict && _saveQueue.patch) {
      await inspectSaveConflict({ openModal: true, preserveChoices: true });
      return;
    }
    if (opts.refresh && _saveQueue.patch) {
      await inspectSaveConflict({ openModal: true, preserveChoices: true });
      return;
    }
    renderConflictModal();
    openModal("modal-save-conflict");
  }

  function closeConflictModal() {
    closeModal("modal-save-conflict");
  }

  async function resolveSaveConflict(options = {}) {
    if (_resolveInFlight) {
      return await _resolveInFlight;
    }
    const run = (async () => {
      if (_saveQueue.timer) {
        global.clearTimeout(_saveQueue.timer);
        _saveQueue.timer = null;
      }
      if (_saveQueue.inFlight) {
        await _saveQueue.inFlight;
      }
      if (!_saveQueue.patch && !_saveQueue.conflict) {
        closeModal("modal-save-conflict");
        return { ok: true, status: "noop" };
      }

      const reqDiscardEpoch = _discardEpoch;
      const reqGen = _viewGen;

      if (!_saveQueue.conflict || !_saveQueue.conflict.serverProject || options.refresh) {
        const refreshed = await inspectSaveConflict({
          openModal: false,
          preserveChoices: true,
        });
        if (!refreshed || reqDiscardEpoch !== _discardEpoch || reqGen !== _viewGen) {
          return { ok: false, status: "aborted" };
        }
      }

      const conflict = _saveQueue.conflict;
      if (!conflict || conflict.fetchError || !conflict.serverProject) {
        return {
          ok: false,
          status: "fetch_failed",
          error: conflict?.fetchError || "无法读取服务端最新蓝图",
        };
      }

      if (options.strategy === "keep_server") {
        for (const e of conflict.entries) {
          if (e.status === "conflict" || e.status === "safe_replay") e.choice = "server";
        }
      } else if (options.strategy === "keep_local") {
        for (const e of conflict.entries) {
          if (e.status === "conflict" || e.status === "safe_replay") e.choice = "local";
        }
      } else if (options.strategy === "merge_non_overlapping") {
        if (conflict.hasSameFieldConflicts) {
          renderConflictModal();
          return {
            ok: false,
            status: "needs_choice",
            unresolvedFields: conflict.entries.filter((e) => e.status === "conflict").map((e) => e.id),
          };
        }
      }

      if (options.choices && typeof options.choices === "object") {
        for (const [key, val] of Object.entries(options.choices)) {
          if (val === "local" || val === "server") {
            setConflictChoice(key, val);
          }
        }
      }

      _recomputeConflictFlags(conflict);
      const unresolved = conflict.entries.filter(
        (e) => e.status === "conflict" && e.choice !== "local" && e.choice !== "server"
      );
      if (unresolved.length > 0) {
        renderConflictModal();
        showToast(`请先为 ${unresolved.length} 项同字段冲突选择保留版本。`, "warn", 3200);
        return {
          ok: false,
          status: "needs_choice",
          unresolvedFields: unresolved.map((e) => e.id),
        };
      }

      const submission = _buildResolvedSubmission(conflict);
      const pid = conflict.projectId;
      const errBox = document.getElementById("conflict-error-box");
      if (errBox) {
        errBox.hidden = true;
        errBox.textContent = "";
      }

      // Case A: All chosen values already match server (e.g. user chose "keep server" for all conflicting fields)
      if (submission.adoptServerOnly) {
        if (reqDiscardEpoch !== _discardEpoch || reqGen !== _viewGen) {
          return { ok: false, status: "stale_aborted" };
        }
        const adoptedRes = conflict.serverResponse;
        _saveQueue.patch = null;
        _saveQueue.inFlightPatch = null;
        _saveQueue.projectId = null;
        _saveQueue.activeVariant = null;
        _saveQueue.baseRevision = null;
        _saveQueue.baseSnapshot = null;
        _saveQueue.lastError = null;
        _saveQueue.lastStatus = "idle";
        _saveQueue.conflict = null;
        _saveQueue.dirty = false;
        closeModal("modal-save-conflict");
        if (state.currentProject && !state.currentProject.isSandbox && state.currentProject.project_id === pid) {
          applyProjectResponse(adoptedRes, false);
          const bpmEl = document.getElementById("global-bpm");
          if (bpmEl && state.currentProject?.blueprint) {
            bpmEl.value = state.currentProject.blueprint.bpm;
          }
          refreshProjectsList();
        }
        renderSaveStatusIndicator();
        showToast(`✓ 已采用服务端最新版本 (rev ${conflict.serverRevision})，未确认草稿已清除。`, "success", 3200);
        return {
          ok: true,
          status: "adopted_server",
          revision: conflict.serverRevision,
          response: adoptedRes,
        };
      }

      // Case B: Submit merged patch against serverRevision (preserving original baseSnapshot in case of recursive 409)
      _saveQueue.postResolvePatch = null;
      const reqSeq = ++_saveSeq;
      let currentTargetRev = conflict.serverRevision;
      let res = null;

      setBusy(true);
      try {
        if (submission.unlockFirst) {
          const unlockRes = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/blueprint`, {
            method: "PUT",
            body: { ...submission.unlockFirst, expected_revision: currentTargetRev },
          });
          currentTargetRev = unlockRes?.project?.revision ?? currentTargetRev + 1;
          res = unlockRes;
        }
        if (Object.keys(submission.patch).length > 0) {
          res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/blueprint`, {
            method: "PUT",
            body: { ...submission.patch, expected_revision: currentTargetRev },
          });
        }
      } catch (err) {
        if (reqDiscardEpoch !== _discardEpoch || reqGen !== _viewGen) {
          return { ok: false, status: "stale_aborted", error: err };
        }
        if (_saveQueue.postResolvePatch) {
          _saveQueue.patch = _mergePatchPayload(_saveQueue.patch, _saveQueue.postResolvePatch);
          _saveQueue.postResolvePatch = null;
        }
        const isConflictAgain = _isHttp409Error(err);
        _saveQueue.lastError = err;
        _saveQueue.dirty = true;
        if (isConflictAgain) {
          _saveQueue.lastStatus = "conflict";
          const refreshed = await inspectSaveConflict({
            errorDetail: String(err?.message || ""),
            openModal: true,
            preserveChoices: true,
          });
          if (errBox) {
            errBox.hidden = false;
            errBox.textContent = `提交期间服务端再次发生更新 (${err.message})，已刷新最新冲突对比，请重新确认。`;
          }
          showToast("服务端在提交期间再次更新 (409)，已刷新最新差异。", "warn", 4000);
          return {
            ok: false,
            status: "conflict",
            error: err,
            conflict: refreshed,
          };
        }
        if (errBox) {
          errBox.hidden = false;
          errBox.textContent = `合并提交失败：${err.message}（本地补丁仍已保留，可稍后重试）`;
        }
        showToast(`合并提交失败（${err.message}），本地补丁已保留。`, "error", 4500);
        renderSaveStatusIndicator();
        return { ok: false, status: "failed", error: err };
      } finally {
        setBusy(false);
      }

      if (reqDiscardEpoch !== _discardEpoch) {
        return { ok: true, status: "stale_ignored", response: res };
      }

      const stillSameProject =
        state.currentProject &&
        !state.currentProject.isSandbox &&
        state.currentProject.project_id === pid;
      const stillSameView = reqGen === _viewGen;

      // Did user make brand-new edits while resolution PUT was in flight?
      const postEdits = _saveQueue.postResolvePatch;
      _saveQueue.postResolvePatch = null;
      if (postEdits && Object.keys(postEdits).length > 0 && res?.project) {
        _confirmedSnapshot = _cloneJson(res.project);
        _saveQueue.patch = postEdits;
        _saveQueue.baseRevision = res.project.revision;
        _saveQueue.baseSnapshot = _cloneJson(res.project);
        _saveQueue.conflict = null;
        _saveQueue.lastError = null;
        _saveQueue.lastStatus = "dirty";
        _saveQueue.dirty = true;
        if (stillSameProject && stillSameView) {
          state.currentProject.revision = res.project.revision;
        }
        closeModal("modal-save-conflict");
        renderSaveStatusIndicator();
        if (_saveQueue.timer) global.clearTimeout(_saveQueue.timer);
        _saveQueue.timer = global.setTimeout(() => {
          _saveQueue.timer = null;
          flushBlueprintSave();
        }, 260);
        return { ok: true, status: "resolved", revision: res.project.revision, response: res, hasMorePending: true };
      }

      _saveQueue.projectId = null;
      _saveQueue.activeVariant = null;
      _saveQueue.baseRevision = null;
      _saveQueue.baseSnapshot = null;
      _saveQueue.patch = null;
      _saveQueue.inFlightPatch = null;
      _saveQueue.postResolvePatch = null;
      _saveQueue.lastError = null;
      _saveQueue.lastStatus = "idle";
      _saveQueue.conflict = null;
      _saveQueue.dirty = false;

      closeModal("modal-save-conflict");
      if (stillSameProject && stillSameView && reqSeq === _saveSeq) {
        applyProjectResponse(res, false);
        const bpmEl = document.getElementById("global-bpm");
        if (bpmEl && state.currentProject?.blueprint) {
          bpmEl.value = state.currentProject.blueprint.bpm;
        }
        refreshProjectsList();
      }
      renderSaveStatusIndicator();
      showToast(
        `✓ 冲突已处理并保存至 rev ${res?.project?.revision ?? ""}（BPM ${res?.project?.blueprint?.bpm ?? ""} · ${res?.project?.blueprint?.key_root ?? ""}）`,
        "success",
        3800
      );
      return {
        ok: true,
        status: "resolved",
        revision: res?.project?.revision ?? null,
        response: res,
      };
    })();

    _resolveInFlight = run;
    try {
      return await run;
    } finally {
      if (_resolveInFlight === run) {
        _resolveInFlight = null;
      }
    }
  }

  async function discardConflictAndReload() {
    if (_saveQueue.conflict && _saveQueue.conflict.serverResponse) {
      return await resolveSaveConflict({ strategy: "keep_server" });
    }
    const pid = _saveQueue.projectId || (state.currentProject && !state.currentProject.isSandbox ? state.currentProject.project_id : null);
    discardPendingEdits();
    if (pid) {
      await selectProject(pid, { forceDiscard: true });
    }
    return { ok: true, status: "adopted_server" };
  }

  function getPendingSaveState() {
    return {
      projectId: _saveQueue.projectId,
      activeVariant: _saveQueue.activeVariant,
      baseRevision: _saveQueue.baseRevision,
      dirty: Boolean(_saveQueue.dirty || _saveQueue.patch || _saveQueue.inFlightPatch),
      patch: _cloneJson(_saveQueue.patch || _saveQueue.inFlightPatch),
      hasInFlight: Boolean(_saveQueue.inFlight),
      lastError: _saveQueue.lastError ? String(_saveQueue.lastError.message || _saveQueue.lastError) : null,
      status: _saveQueue.lastStatus,
      hasConflict: Boolean(_saveQueue.conflict || _saveQueue.lastStatus === "conflict"),
      conflict: _summarizeConflictForApi(_saveQueue.conflict),
    };
  }

  function discardPendingEdits() {
    _discardEpoch += 1;
    if (_saveQueue.timer) {
      global.clearTimeout(_saveQueue.timer);
      _saveQueue.timer = null;
    }
    _saveQueue.patch = null;
    _saveQueue.inFlightPatch = null;
    _saveQueue.postResolvePatch = null;
    _saveQueue.projectId = null;
    _saveQueue.activeVariant = null;
    _saveQueue.baseRevision = null;
    _saveQueue.baseSnapshot = null;
    _saveQueue.lastError = null;
    _saveQueue.lastStatus = "idle";
    _saveQueue.conflict = null;
    _saveQueue.dirty = false;
    closeModal("modal-save-conflict");
    renderSaveStatusIndicator();
  }

  async function flushBlueprintSave() {
    if (_saveQueue.timer) {
      global.clearTimeout(_saveQueue.timer);
      _saveQueue.timer = null;
    }
    if (_saveQueue.inFlight) {
      const prevRes = await _saveQueue.inFlight;
      if (!_saveQueue.patch && prevRes && !prevRes.ok) {
        return prevRes;
      }
    }
    if (!_saveQueue.patch || !_saveQueue.projectId) {
      return { ok: true, status: "noop", response: null };
    }

    const pid = _saveQueue.projectId;
    const expectedVariant = _saveQueue.activeVariant;
    const baseRev = Number.isInteger(_saveQueue.baseRevision)
      ? _saveQueue.baseRevision
      : (
          state.currentProject &&
          !state.currentProject.isSandbox &&
          state.currentProject.project_id === pid &&
          Number.isInteger(state.currentProject.revision)
            ? state.currentProject.revision
            : null
        );
    const baseSnap = _cloneJson(
      _saveQueue.baseSnapshot ||
        (_confirmedSnapshot && _confirmedSnapshot.project_id === pid ? _confirmedSnapshot : null)
    );
    const sentPatch = _cloneJson(_saveQueue.patch);
    const payload = { ...sentPatch };
    if (Number.isInteger(baseRev)) {
      payload.expected_revision = baseRev;
    }

    // Move queued patch into inFlightPatch so any edits typed during flight accumulate separately
    _saveQueue.inFlightPatch = sentPatch;
    _saveQueue.patch = null;
    _saveQueue.lastStatus = "saving";
    _saveQueue.dirty = true;

    const reqSeq = ++_saveSeq;
    const reqGen = _viewGen;
    const reqDiscardEpoch = _discardEpoch;

    const task = (async () => {
      let res;
      try {
        res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/blueprint`, {
          method: "PUT",
          body: payload,
        });
      } catch (err) {
        const isConflict = _isHttp409Error(err);
        if (reqDiscardEpoch === _discardEpoch) {
          // Preserve unconfirmed edits and original target identity/revision/snapshot on any save failure or 409!
          _saveQueue.inFlightPatch = null;
          _saveQueue.projectId = pid;
          _saveQueue.activeVariant = expectedVariant;
          _saveQueue.baseRevision = baseRev;
          _saveQueue.baseSnapshot = baseSnap;
          _saveQueue.patch = _mergePatchPayload(sentPatch, _saveQueue.patch);
          _saveQueue.dirty = true;
          _saveQueue.lastError = err;
          _saveQueue.lastStatus = isConflict ? "conflict" : "failed";
        }
        let conflictSummary = null;
        if (isConflict && reqDiscardEpoch === _discardEpoch && reqGen === _viewGen) {
          conflictSummary = await inspectSaveConflict({
            errorDetail: String(err?.message || ""),
            openModal: true,
            silentOnFetchError: true,
            preserveChoices: true,
            fromFlush: true,
          });
        } else if (reqDiscardEpoch === _discardEpoch) {
          _saveQueue.conflict = null;
          renderSaveStatusIndicator();
        }
        if (reqDiscardEpoch === _discardEpoch && reqGen === _viewGen) {
          showToast(
            isConflict
              ? `保存冲突 (409)：外部已更新工程，未确认编辑已保留，请在冲突窗口中合并或选择保留版本`
              : `保存失败（${err.message}）：未确认编辑已保留，切换或导出前将再次确认`,
            "error",
            4500
          );
        }
        return {
          ok: false,
          status: isConflict ? "conflict" : "failed",
          error: err,
          preservedPatch: reqDiscardEpoch === _discardEpoch ? _cloneJson(_saveQueue.patch) : null,
          conflict: conflictSummary,
        };
      }

      if (reqDiscardEpoch === _discardEpoch) {
        _saveQueue.inFlightPatch = null;
        _saveQueue.lastError = null;
        _saveQueue.conflict = null;
      }
      const stillSameProject =
        state.currentProject &&
        !state.currentProject.isSandbox &&
        state.currentProject.project_id === pid;
      const stillSameView =
        reqGen === _viewGen &&
        (!expectedVariant || state.currentProject?.active_variant === expectedVariant);

      if (reqDiscardEpoch === _discardEpoch && _saveQueue.patch && _saveQueue.projectId === pid) {
        // Newer local edits accumulated while this save was in flight: advance base revision & snapshot without losing them
        if (res?.project?.revision) {
          _confirmedSnapshot = _cloneJson(res.project);
          _saveQueue.baseRevision = res.project.revision;
          _saveQueue.baseSnapshot = _cloneJson(res.project);
          if (stillSameProject && stillSameView) {
            state.currentProject.revision = res.project.revision;
          }
        }
        _saveQueue.lastStatus = "dirty";
        _saveQueue.dirty = true;
        renderSaveStatusIndicator();
        return { ok: true, status: "saved", response: res, hasMorePending: true };
      }

      if (reqDiscardEpoch === _discardEpoch) {
        _saveQueue.projectId = null;
        _saveQueue.activeVariant = null;
        _saveQueue.baseRevision = null;
        _saveQueue.baseSnapshot = null;
        _saveQueue.lastStatus = "idle";
        _saveQueue.conflict = null;
        _saveQueue.dirty = false;
        closeModal("modal-save-conflict");
      }

      if (stillSameProject && stillSameView && reqSeq === _saveSeq) {
        applyProjectResponse(res, false);
      }
      renderSaveStatusIndicator();
      return { ok: true, status: "saved", response: res };
    })();

    _saveQueue.inFlight = task;
    try {
      return await task;
    } finally {
      if (_saveQueue.inFlight === task) {
        _saveQueue.inFlight = null;
      }
    }
  }

  async function ensureSavedBeforeAction(actionLabel, opts = {}) {
    if (opts && opts.forceDiscard === true) {
      discardPendingEdits();
      return true;
    }
    if (_saveQueue.conflict && _saveQueue.patch) {
      showToast(
        `存在未处理的保存冲突 (409)，已阻止${actionLabel}；未确认编辑已保留，请先处理冲突。`,
        "error",
        4500
      );
      openConflictModal({ refresh: Boolean(_saveQueue.conflict.fetchError) });
      renderSaveStatusIndicator();
      return false;
    }
    for (let attempt = 0; attempt < 3; attempt += 1) {
      const res = await flushBlueprintSave();
      if (!res.ok) {
        showToast(
          res.status === "conflict"
            ? `保存冲突 (409)，已阻止${actionLabel}；未确认编辑已保留，请先处理冲突。`
            : `未确认编辑保存失败（${res.status}），已阻止${actionLabel}；编辑内容仍保留。`,
          "error",
          4500
        );
        if (res.status === "conflict") {
          openConflictModal({ refresh: Boolean(_saveQueue.conflict?.fetchError) });
        }
        renderSaveStatusIndicator();
        return false;
      }
      if (!_saveQueue.patch && !_saveQueue.inFlight) {
        return true;
      }
    }
    return !_saveQueue.patch;
  }

  function scheduleBlueprintSave(patchPayload) {
    if (!state.currentProject || state.currentProject.isSandbox) return;
    const pid = state.currentProject.project_id;
    const activeVariant = state.currentProject.active_variant || "A";

    if (_resolveInFlight && _saveQueue.projectId === pid && _saveQueue.activeVariant === activeVariant) {
      _saveQueue.postResolvePatch = _mergePatchPayload(_saveQueue.postResolvePatch, patchPayload);
      _saveQueue.dirty = true;
      renderSaveStatusIndicator();
      return;
    }

    if (_saveQueue.patch && (_saveQueue.projectId !== pid || _saveQueue.activeVariant !== activeVariant)) {
      flushBlueprintSave();
    }

    if (!_saveQueue.patch && !_saveQueue.inFlightPatch) {
      _saveQueue.projectId = pid;
      _saveQueue.activeVariant = activeVariant;
      _saveQueue.baseRevision = Number.isInteger(state.currentProject.revision)
        ? state.currentProject.revision
        : null;
      const confirmedMatches =
        _confirmedSnapshot &&
        _confirmedSnapshot.project_id === pid &&
        (!Number.isInteger(_saveQueue.baseRevision) || _confirmedSnapshot.revision === _saveQueue.baseRevision) &&
        (!_confirmedSnapshot.active_variant || _confirmedSnapshot.active_variant === activeVariant);
      _saveQueue.baseSnapshot = _cloneJson(confirmedMatches ? _confirmedSnapshot : state.currentProject);
    }
    _saveQueue.patch = _mergePatchPayload(_saveQueue.patch, patchPayload);
    _saveQueue.dirty = true;

    // If a 409 conflict is already active with server data, update the diff model in place rather than spamming stale 409 PUTs
    if (_saveQueue.conflict && _saveQueue.conflict.serverResponse) {
      _saveQueue.lastStatus = "conflict";
      _saveQueue.conflict = _buildConflictModel({
        pid: _saveQueue.projectId,
        expectedVariant: _saveQueue.activeVariant,
        baseRev: _saveQueue.baseRevision,
        baseSnapshot: _saveQueue.baseSnapshot,
        pendingPatch: _cloneJson(_saveQueue.patch),
        serverResponse: _saveQueue.conflict.serverResponse,
        errorDetail: _saveQueue.conflict.detail,
        fetchError: null,
        previousConflict: _saveQueue.conflict,
      });
      renderSaveStatusIndicator();
      renderConflictModal();
      return;
    }

    if (_saveQueue.lastStatus === "idle") {
      _saveQueue.lastStatus = "dirty";
    }
    renderSaveStatusIndicator();

    if (_saveQueue.timer) global.clearTimeout(_saveQueue.timer);
    _saveQueue.timer = global.setTimeout(() => {
      _saveQueue.timer = null;
      flushBlueprintSave();
    }, 260);
  }

  function applyProjectResponse(res, resetSection = false) {
    if (!res || !res.project) return;
    state.currentProject = { ...res.project, isSandbox: false };
    _confirmedSnapshot = _cloneJson(state.currentProject);
    if (res.artifact_urls) {
      state.artifactUrls = res.artifact_urls;
    }
    if (res.lyric_lint) {
      state.lyricLint = res.lyric_lint;
    } else if (res.project.blueprint?.provenance?.lyric_linter) {
      state.lyricLint = res.project.blueprint.provenance.lyric_linter;
    }

    const bp = state.currentProject.blueprint;
    if (bp && Array.isArray(bp.sections) && bp.sections.length) {
      const exists = bp.sections.some((s) => s.id === state.activeSectionId);
      if (resetSection || !exists) {
        const preferred = bp.sections.find((s) => s.kind === "Verse") || bp.sections[0];
        state.activeSectionId = preferred.id;
      }
      state.wishForm.mood_x = Number(bp.mood_x ?? 0.62);
      state.wishForm.mood_y = Number(bp.mood_y ?? 0.58);
      synth.setBlueprint(bp);
    }

    // Update rendered audio source if master_wav is available (cache-bust on every render/update)
    const audioEl = document.getElementById("rendered-audio");
    if (audioEl && state.artifactUrls.master_wav) {
      const renderStamp = res.render_result ? String(Date.now()) : (res.project.updated_at || "1");
      const versionKey = `${state.artifactUrls.master_wav}|${renderStamp}`;
      if (audioEl.dataset.versionKey !== versionKey) {
        audioEl.dataset.versionKey = versionKey;
        audioEl.src = `${state.artifactUrls.master_wav}?v=${encodeURIComponent(renderStamp)}`;
      }
    }

    renderAll();
    renderSaveStatusIndicator();
    emitChange("project");
  }

  // ====================================================================
  // 6. Core Backend Actions
  // ====================================================================

  async function refreshBootstrap() {
    setBusy(true);
    try {
      const [packsRes, projRes, engRes, perRes] = await Promise.all([
        apiRequest("/api/packs"),
        apiRequest("/api/projects"),
        apiRequest("/api/engines/status"),
        apiRequest("/api/style/personas"),
      ]);
      state.packs = packsRes.packs || [];
      state.projects = projRes.projects || [];
      state.enginesStatus = engRes;
      state.personas = perRes.personas || [];

      populatePacksSelect();
      populatePersonasSelect();
      populateProjectsSelect();
      renderEngineCapsule();

      if (state.projects.length > 0) {
        await selectProject(state.projects[0].project_id);
      } else {
        synth.setBlueprint(getBlueprint());
        renderAll();
      }
    } catch (err) {
      showToast(`Backend connection notice: ${err.message}`, "warn");
      synth.setBlueprint(getBlueprint());
      renderAll();
    } finally {
      setBusy(false);
    }
  }

  async function refreshProjectsList() {
    try {
      const projRes = await apiRequest("/api/projects");
      state.projects = projRes.projects || [];
      populateProjectsSelect();
    } catch (_e) {}
  }

  async function selectProject(projectId, opts = {}) {
    const savedOk = await ensureSavedBeforeAction("切换工程", opts);
    if (!savedOk) {
      populateProjectsSelect();
      return { aborted: true, reason: "save_failed" };
    }
    const myGen = ++_viewGen;
    if (!projectId || projectId === "__sandbox__") {
      _confirmedSnapshot = null;
      state.currentProject = buildSandboxProject();
      state.artifactUrls = {};
      synth.setBlueprint(getBlueprint());
      renderAll();
      renderSaveStatusIndicator();
      return;
    }
    stopPlayback();
    setBusy(true);
    try {
      const res = await apiRequest(`/api/projects/${encodeURIComponent(projectId)}`);
      if (myGen !== _viewGen) return;
      applyProjectResponse(res, true);
      populateProjectsSelect();
    } catch (err) {
      if (myGen === _viewGen) showToast(err.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function deleteCurrentProject() {
    if (!state.currentProject || state.currentProject.isSandbox) {
      showToast("Sandbox preview cannot be deleted.", "warn");
      return;
    }
    discardPendingEdits();
    _confirmedSnapshot = null;
    ++_viewGen;
    const pid = state.currentProject.project_id;
    stopPlayback();
    setBusy(true);
    try {
      await apiRequest(`/api/projects/${encodeURIComponent(pid)}`, { method: "DELETE" });
      showToast(`Deleted project ${pid}`, "success");
      await refreshProjectsList();
      if (state.projects.length > 0) {
        await selectProject(state.projects[0].project_id, { forceDiscard: true });
      } else {
        state.currentProject = buildSandboxProject();
        state.artifactUrls = {};
        synth.setBlueprint(getBlueprint());
        renderAll();
        renderSaveStatusIndicator();
      }
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function submitWish(overrides = {}) {
    const savedOk = await ensureSavedBeforeAction("创建新工程", overrides);
    if (!savedOk) return { aborted: true, reason: "save_failed" };
    const myGen = ++_viewGen;
    stopPlayback();
    const wishInputEl = document.getElementById("wish-input");
    const wishText = (
      overrides.wish_text ??
      (wishInputEl ? wishInputEl.value : "") ??
      ""
    ).trim() || "夏夜末班电车昭和 City Pop，便利店冰块撞响塑料杯沿";

    const packVal = overrides.genre_pack_id ?? document.getElementById("wish-pack")?.value ?? "";
    const langVal = overrides.language_mode ?? document.getElementById("wish-lang")?.value ?? "zh";
    const vocalVal = overrides.vocal_gender ?? document.getElementById("wish-vocal")?.value ?? "female";
    const ambVal = overrides.ambience_texture ?? document.getElementById("wish-ambience")?.value ?? "vinyl_breeze";
    const autoRender = overrides.auto_render ?? Boolean(document.getElementById("wish-auto-render")?.checked);
    const personaVal = overrides.style_dna_id ?? document.getElementById("persona-select")?.value ?? "";

    const payload = {
      wish_text: wishText,
      genre_pack_id: packVal || null,
      language_mode: langVal,
      vocal_gender: vocalVal,
      mood_x: Number((overrides.mood_x ?? state.wishForm.mood_x).toFixed(2)),
      mood_y: Number((overrides.mood_y ?? state.wishForm.mood_y).toFixed(2)),
      game_loop_mode: Boolean(overrides.game_loop_mode ?? getBlueprint()?.game_loop_mode ?? false),
      style_dna_id: personaVal || null,
      generate_variants: true,
      auto_render: autoRender,
      engine_mode: state.currentProject?.engine_mode || "symbolic_whitebox",
    };

    setBusy(true);
    const btn = document.getElementById("btn-submit-wish");
    if (btn) btn.disabled = true;
    try {
      const res = await apiRequest("/api/wish", { method: "POST", body: payload });
      // Apply selected ambience texture if distinct from default
      if (ambVal && res.project?.blueprint?.ambience_texture !== ambVal) {
        const upd = await apiRequest(`/api/projects/${encodeURIComponent(res.project_id)}/blueprint`, {
          method: "PUT",
          body: { ambience_texture: ambVal },
        });
        res.project = upd.project;
      }
      if (myGen !== _viewGen) return res;
      applyProjectResponse(res, true);
      await refreshProjectsList();
      showToast(`✨ ${res.project.blueprint.title} (${res.project.blueprint.bpm} BPM · ${res.project.blueprint.key_root})`, "success");
      return res;
    } catch (err) {
      showToast(err.message, "error");
      throw err;
    } finally {
      setBusy(false);
      if (btn) btn.disabled = false;
    }
  }

  async function switchVariant(variantKey, opts = {}) {
    if (!["A", "B", "C"].includes(variantKey)) return;
    if (!state.currentProject?.variants?.[variantKey]) return;
    const savedOk = await ensureSavedBeforeAction("切换变体", opts);
    if (!savedOk) return { aborted: true, reason: "save_failed" };
    const myGen = ++_viewGen;
    stopPlayback();

    if (state.currentProject.isSandbox) {
      state.currentProject.active_variant = variantKey;
      state.currentProject.blueprint = JSON.parse(JSON.stringify(state.currentProject.variants[variantKey]));
      synth.setBlueprint(state.currentProject.blueprint);
      renderAll();
      emitChange("variant");
      return;
    }

    setBusy(true);
    try {
      const pid = state.currentProject.project_id;
      const body = { active_variant: variantKey };
      if (Number.isInteger(state.currentProject.revision)) {
        body.expected_revision = state.currentProject.revision;
      }
      const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/blueprint`, {
        method: "PUT",
        body,
      });
      if (myGen !== _viewGen) return;
      applyProjectResponse(res, false);
      showToast(`Variant ${variantKey} activated`, "success");
    } catch (err) {
      if (myGen === _viewGen) showToast(err.message, "error");
    } finally {
      setBusy(false);
    }
  }

  function auditionVariant(variantKey) {
    const vbp = state.currentProject?.variants?.[variantKey];
    if (!vbp) return;
    stopPlayback();
    const targetSec = vbp.sections.find((s) => s.kind === "Chorus") || vbp.sections[0];
    state.transport.playing = true;
    state.transport.playSource = "synth";
    updateTransportUI();
    synth.play(vbp, {
      sectionId: targetSec ? targetSec.id : null,
      loop: false,
      onTick: handleSequencerTick,
      onEnded: () => {
        state.transport.playing = false;
        updateTransportUI();
      },
    });
    showToast(`▶ Auditioning Variant ${variantKey} (${vbp.bpm} BPM)`, "info", 2200);
  }

  async function toggleSectionLock(sectionId) {
    const bp = getBlueprint();
    if (!bp) return;
    const sec = bp.sections.find((s) => s.id === sectionId);
    if (!sec) return;
    sec.locked = !sec.locked;
    renderStructureTab();
    renderSectionPills();
    emitChange("lock");

    if (!state.currentProject.isSandbox) {
      scheduleBlueprintSave({ section_locks: { [sec.id]: sec.locked } });
    }
    showToast(`${sec.label}: ${sec.locked ? "🔒 Locked" : "🔓 Unlocked"}`, "info", 1800);
  }

  async function rewishSection(sectionId, instruction, opts = {}) {
    if (!(await ensureSavedBeforeAction("局部再许愿", opts))) return { aborted: true, reason: "save_failed" };
    if (!instruction || !instruction.trim()) {
      showToast("Please enter a re-wish instruction.", "warn");
      return null;
    }
    const pid = await ensurePersistedProject();
    const curSections = getBlueprint()?.sections || [];
    const resolvedSectionId = curSections.some((s) => s.id === sectionId)
      ? sectionId
      : (curSections.find((s) => !s.locked)?.id || curSections[0]?.id || sectionId);
    setBusy(true);
    try {
      const payload = {
        target_section_id: resolvedSectionId,
        rewish_instruction: instruction.trim(),
      };
      if (opts.energy_delta !== undefined && opts.energy_delta !== null && Number(opts.energy_delta) !== 0) {
        payload.energy_delta = Number(opts.energy_delta);
      }
      if (Array.isArray(opts.new_chord_symbols) && opts.new_chord_symbols.length) {
        payload.new_chord_symbols = opts.new_chord_symbols;
      }
      if (Array.isArray(opts.new_lyrics_lines) && opts.new_lyrics_lines.length) {
        payload.new_lyrics_lines = opts.new_lyrics_lines;
      }

      const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/rewish`, {
        method: "POST",
        body: payload,
      });
      applyProjectResponse(res, false);
      const rep = res.rewish_report || {};
      if (rep.modified === false) {
        showToast(rep.reason || "Section is locked; unlock before re-wishing.", "warn");
      } else {
        showToast(`✨ Re-wished ${sectionId} (energy ${Math.round((rep.new_energy || 0.6) * 100)}%)`, "success");
      }
      return res;
    } catch (err) {
      showToast(err.message, "error");
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function rerollTrack(trackName, sectionId = null, opts = {}) {
    if (!(await ensureSavedBeforeAction("单轨重抽", opts))) return { aborted: true, reason: "save_failed" };
    const pid = await ensurePersistedProject();
    setBusy(true);
    try {
      const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/reroll-track`, {
        method: "POST",
        body: {
          track_name: trackName,
          section_id: sectionId || null,
        },
      });
      applyProjectResponse(res, false);
      showToast(`🎲 Rerolled track: ${trackName}${sectionId ? ` (${sectionId})` : ""}`, "success");
      return res;
    } catch (err) {
      showToast(err.message, "error");
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function runProsodyFix(sectionId = null, applyFix = true, lyricsLines = null, opts = {}) {
    if (!(await ensureSavedBeforeAction("词曲对齐体检", opts))) return { aborted: true, reason: "save_failed" };
    const pid = await ensurePersistedProject();
    const curSections = getBlueprint()?.sections || [];
    const resolvedSecId =
      sectionId && curSections.some((s) => s.id === sectionId)
        ? sectionId
        : sectionId
          ? (curSections.find((s) => s.lyrics_lines?.length)?.id || curSections[0]?.id || null)
          : null;
    setBusy(true);
    try {
      const payload = {
        section_id: resolvedSecId,
        apply_fix: Boolean(applyFix),
      };
      if (Array.isArray(lyricsLines)) {
        payload.lyrics_lines = lyricsLines;
      }
      const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/prosody-fix`, {
        method: "POST",
        body: payload,
      });
      applyProjectResponse(res, false);
      const rep = sectionId ? res.section_reports?.[sectionId] : Object.values(res.section_reports || {})[0];
      const pScore = rep ? rep.prosody_score : "—";
      const lScore = res.lyric_lint ? res.lyric_lint.score : "—";
      showToast(
        `${applyFix ? "🩹 Prosody aligned" : "🔍 Prosody audited"} · Score ${pScore} / Lint ${lScore}`,
        res.lyric_lint?.passed === false ? "warn" : "success"
      );
      return res;
    } catch (err) {
      showToast(err.message, "error");
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function syncPatternDsl(sectionId, direction = "dsl_to_notes", payloadData = {}) {
    if (!(await ensureSavedBeforeAction("同步乐谱", payloadData))) return { aborted: true, reason: "save_failed" };
    const pid = await ensurePersistedProject();
    const curSections = getBlueprint()?.sections || [];
    const resolvedSecId = curSections.some((s) => s.id === sectionId)
      ? sectionId
      : (curSections.find((s) => !s.locked)?.id || curSections[0]?.id || sectionId);
    setBusy(true);
    try {
      const body = {
        section_id: resolvedSecId,
        direction,
      };
      if (direction === "dsl_to_notes") {
        body.pattern_dsl = payloadData.pattern_dsl ?? document.getElementById("musepattern-input")?.value ?? "";
      } else {
        body.melody_notes = payloadData.melody_notes ?? getActiveSection()?.melody_notes ?? [];
      }
      const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/pattern-sync`, {
        method: "POST",
        body,
      });
      applyProjectResponse(res, false);
      showToast(
        direction === "dsl_to_notes" ? "⇄ MusePattern → Piano Roll synced" : "⇄ Piano Roll → MusePattern synced",
        "success",
        2000
      );
      return res;
    } catch (err) {
      showToast(err.message, "error");
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function renderAudio(opts = {}) {
    if (!(await ensureSavedBeforeAction("离线渲染", opts))) return { aborted: true, reason: "save_failed" };
    const pid = await ensurePersistedProject();
    const myGen = _viewGen;
    setBusy(true);
    try {
      const engineMode = opts.engine_mode || state.currentProject?.engine_mode || "symbolic_whitebox";
      const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/render`, {
        method: "POST",
        body: {
          engine_mode: engineMode,
          prefer_edge_tts: Boolean(opts.prefer_edge_tts ?? state.preferEdgeTts),
          fallback_to_whitebox: true,
          run_qa: true,
        },
      });
      if (myGen !== _viewGen || state.currentProject?.project_id !== pid) return res;
      applyProjectResponse(res, false);
      await refreshProjectsList();
      const qa = res.qa_report || {};
      showToast(
        `⚡ Rendered (${res.render_result?.engine || engineMode}) · Gate QA ${qa.passed ? "PASS" : "CHECK"} ${qa.overall_score ?? ""}`,
        qa.passed ? "success" : "warn",
        4000
      );
      return res;
    } catch (err) {
      showToast(err.message, "error");
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function exportBundle(opts = {}) {
    if (!(await ensureSavedBeforeAction("导出发布包", opts))) return { aborted: true, reason: "save_failed" };
    const pid = await ensurePersistedProject();
    const myGen = _viewGen;
    setBusy(true);
    try {
      const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/export`, {
        method: "POST",
        body: { create_zip: opts.create_zip ?? true },
      });
      if (myGen !== _viewGen || state.currentProject?.project_id !== pid) return res;
      state.lastExportResult = res;
      applyProjectResponse(res, false);
      await refreshProjectsList();
      renderExportModalContent(res);
      openModal("modal-export");
      const zipBlocked = Boolean(res?.export_result?.release_zip_blocked);
      const origBlocked = Boolean(res?.export_result?.originality_blocked);
      const origNeedsReview = res?.export_result?.originality_status === "review_required";
      showToast(
        !zipBlocked
          ? "📦 Commercial multi-format bundle exported!"
          : origNeedsReview
            ? "⚠️ Reference StyleDNA unavailable. Originality review required before release."
            : origBlocked
              ? "⚠️ Originality collision on this variant — draft kept, release ZIP withheld."
              : "⚠️ QA gate did not pass — diagnostic files exported, release ZIP withheld.",
        !zipBlocked ? "success" : "warn",
        4500
      );
      return res;
    } catch (err) {
      showToast(err.message, "error");
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function uploadStyleDnaFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    const pname = (document.getElementById("persona-name-input")?.value || "").trim();
    if (pname) fd.append("persona_name", pname);

    setBusy(true);
    try {
      const res = await apiRequest("/api/style/learn", { method: "POST", body: fd });
      state.lastStyleDna = res.style_dna;
      const perRes = await apiRequest("/api/style/personas");
      state.personas = perRes.personas || [];
      populatePersonasSelect(res.style_dna?.id);
      renderStylePullSheet(res.style_dna);
      showToast(`🧬 Style DNA learned: ${res.style_dna.name} (${res.style_dna.bpm} BPM)`, "success");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function submitHumWavBlob(wavBlob, filename = "mic_hum.wav") {
    const fd = new FormData();
    fd.append("file", wavBlob, filename);
    const wishText =
      (document.getElementById("wish-input")?.value || "").trim() || "根据哼唱动机编配温暖律动编曲";
    fd.append("wish_text", wishText);
    const packVal = document.getElementById("wish-pack")?.value || "";
    if (packVal) fd.append("genre_pack_id", packVal);
    fd.append("language_mode", document.getElementById("wish-lang")?.value || "zh");
    fd.append("vocal_gender", document.getElementById("wish-vocal")?.value || "female");
    fd.append("auto_render", document.getElementById("wish-auto-render")?.checked ? "true" : "false");

    setBusy(true);
    try {
      const res = await apiRequest("/api/hum-to-song", { method: "POST", body: fd });
      state.lastHumMotif = res.motif;
      applyProjectResponse(res, true);
      await refreshProjectsList();
      renderHumMotifCard(res.motif);
      showToast(
        `🎙️ Hum converted! ${res.motif.note_count} notes · ${res.motif.detected_key} ${res.motif.detected_scale} · ${res.motif.bpm} BPM`,
        "success",
        4200
      );
      return res;
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setBusy(false);
    }
  }

  // ====================================================================
  // 7. Transport & Playback Engine (WebAudio Live vs Rendered WAV)
  // ====================================================================

  function handleSequencerTick(tick) {
    state.transport.globalBeat = tick.globalBeat;
    state.transport.totalBeats = tick.totalBeats;
    state.transport.playingSectionId = tick.sectionId;
    state.transport.sectionBeat = tick.sectionBeat;
    state.transport.stepInBar = tick.stepInBar;
    state.transport.activeChordSymbol = tick.chordSymbol || "";

    const tcEl = document.getElementById("transport-timecode");
    if (tcEl) tcEl.textContent = formatTimecode(tick.globalBeat);

    const chordPill = document.getElementById("vinyl-chord-pill");
    if (chordPill && tick.chordSymbol) chordPill.textContent = tick.chordSymbol;

    // Highlight active section card & active chord block
    document.querySelectorAll(".section-card").forEach((el) => {
      el.classList.toggle("playing-now", el.dataset.sectionId === tick.sectionId);
    });
    document.querySelectorAll(".chord-block").forEach((el) => {
      const isMatch =
        el.dataset.sectionId === tick.sectionId && Number(el.dataset.bar) === tick.barInSection;
      el.classList.toggle("playing-chord", isMatch);
    });

    // Drum matrix step cursor
    document.querySelectorAll(".drum-pad.step-cursor").forEach((el) => el.classList.remove("step-cursor"));
    if (tick.sectionId === state.activeSectionId && tick.stepInBar >= 0) {
      document.querySelectorAll(`.drum-pad[data-step="${tick.stepInBar}"]`).forEach((el) => {
        el.classList.add("step-cursor");
      });
    }

    // Highlight vinyl lyric line
    syncVinylActiveLine(tick.sectionId, tick.sectionBeat);

    // Piano roll live playhead redraw
    if (state.activeTab === "pianoroll") {
      drawPianoRoll();
    }
  }

  function startPlayback(sectionId = null) {
    const bp = getBlueprint();
    if (!bp) return;

    if (state.transport.playSource === "wav" && !sectionId) {
      const audioEl = document.getElementById("rendered-audio");
      if (state.artifactUrls.master_wav && audioEl) {
        synth.stop();
        synth.attachMediaElement(audioEl);
        audioEl.loop = Boolean(state.transport.loop || bp.game_loop_mode);
        audioEl.currentTime = 0;
        audioEl.play().catch((err) => showToast(`Audio playback blocked: ${err.message}`, "warn"));
        state.transport.playing = true;
        updateTransportUI();
        return;
      }
      showToast("No rendered WAV yet — falling back to instant WebAudio synth.", "info", 2200);
      state.transport.playSource = "synth";
    }

    const audioEl = document.getElementById("rendered-audio");
    if (audioEl && !audioEl.paused) audioEl.pause();

    state.transport.playing = true;
    updateTransportUI();
    synth.play(bp, {
      sectionId,
      loop: Boolean(state.transport.loop || bp.game_loop_mode),
      onTick: handleSequencerTick,
      onEnded: () => {
        state.transport.playing = false;
        state.transport.stepInBar = -1;
        updateTransportUI();
      },
    });
  }

  function stopPlayback() {
    synth.stop();
    const audioEl = document.getElementById("rendered-audio");
    if (audioEl) {
      audioEl.pause();
      try {
        audioEl.currentTime = 0;
      } catch (_e) {}
    }
    state.transport.playing = false;
    state.transport.globalBeat = 0;
    state.transport.playingSectionId = null;
    state.transport.stepInBar = -1;

    const tcEl = document.getElementById("transport-timecode");
    if (tcEl) tcEl.textContent = "01:1:1";
    document.querySelectorAll(".section-card.playing-now").forEach((el) => el.classList.remove("playing-now"));
    document.querySelectorAll(".chord-block.playing-chord").forEach((el) => el.classList.remove("playing-chord"));
    document.querySelectorAll(".drum-pad.step-cursor").forEach((el) => el.classList.remove("step-cursor"));
    updateTransportUI();
    if (state.activeTab === "pianoroll") drawPianoRoll();
  }

  function updateTransportUI() {
    const playBtn = document.getElementById("btn-play");
    const iconPlay = document.getElementById("icon-play");
    const iconPause = document.getElementById("icon-pause");
    if (playBtn) playBtn.classList.toggle("playing", state.transport.playing);
    if (iconPlay) iconPlay.hidden = state.transport.playing;
    if (iconPause) iconPause.hidden = !state.transport.playing;

    const loopBtn = document.getElementById("btn-loop");
    if (loopBtn) loopBtn.classList.toggle("active", state.transport.loop);

    const srcBtn = document.getElementById("btn-play-source");
    const srcLabel = document.getElementById("play-source-label");
    if (srcBtn) srcBtn.classList.toggle("wav-mode", state.transport.playSource === "wav");
    if (srcLabel) srcLabel.textContent = state.transport.playSource === "wav" ? "Master WAV" : "WebAudio";

    const disc = document.getElementById("vinyl-disc");
    const arm = document.getElementById("vinyl-tonearm");
    if (disc) disc.classList.toggle("spinning", state.transport.playing);
    if (arm) arm.classList.toggle("engaged", state.transport.playing);
  }

  // ====================================================================
  // 8. Canvas Engines: FFT Spectrum, XY Mood Pad & Draggable Piano Roll
  // ====================================================================

  const fftData = new Uint8Array(128);
  const fftPeaks = new Float32Array(32);

  function startVisualAnimationLoop() {
    function frame() {
      drawFftSpectrum();
      updateMixerVuMeters();
      global.requestAnimationFrame(frame);
    }
    global.requestAnimationFrame(frame);
  }

  function drawFftSpectrum() {
    const canvas = document.getElementById("fft-canvas");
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
      grad.addColorStop(0, "#2ee6d6");
      grad.addColorStop(0.58, "#7c6cff");
      grad.addColorStop(1, "#ff5d8f");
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
    const meters = synth.decayMeters(0.86);
    for (const [track, val] of Object.entries(meters)) {
      const el = document.getElementById(`vu-${track}`);
      if (el) {
        el.style.width = `${Math.round(val * 100)}%`;
      }
    }
  }

  // --- XY Mood Pad ---
  function drawXyPad() {
    const canvas = document.getElementById("xy-pad-canvas");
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
    const ql = t("xyLabels");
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

    ctx.fillStyle = "#2ee6d6";
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(px, py, 6.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    ctx.restore();

    const ro = document.getElementById("xy-readout");
    if (ro) {
      ro.textContent = `X ${state.wishForm.mood_x.toFixed(2)} · Y ${state.wishForm.mood_y.toFixed(2)}`;
    }
  }

  function setupXyPadEvents() {
    const canvas = document.getElementById("xy-pad-canvas");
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
  const PIANO_KEY_W = 54;
  const PIANO_HEADER_H = 22;
  const rollDrag = {
    mode: null, // "move" | "resize" | null
    noteIdx: -1,
    startBeatOffset: 0,
    lastPitch: -1,
    dirty: false,
  };

  function getRollMetrics() {
    const canvas = document.getElementById("piano-roll-canvas");
    const sec = getActiveSection();
    const bars = Math.max(1, Number(sec?.bars || 4));
    const totalBeats = bars * 4;
    const isBass = state.rollLayer === "bass_notes";
    let minPitch = isBass ? 33 : 57;
    let maxPitch = isBass ? 60 : 81;

    const notes = Array.isArray(sec?.[state.rollLayer]) ? sec[state.rollLayer] : [];
    for (const n of notes) {
      const p = Number(n.pitch || 60);
      if (p < minPitch) minPitch = Math.max(24, p - 1);
      if (p > maxPitch) maxPitch = Math.min(96, p + 1);
    }

    const rect = canvas ? canvas.getBoundingClientRect() : { width: 900, height: 248 };
    const cssW = Math.max(360, rect.width || 900);
    const cssH = Math.max(220, rect.height || 248);
    const rows = maxPitch - minPitch + 1;
    const rowH = (cssH - PIANO_HEADER_H) / rows;
    const beatW = (cssW - PIANO_KEY_W) / totalBeats;

    return { canvas, sec, notes, bars, totalBeats, minPitch, maxPitch, rows, rowH, beatW, cssW, cssH };
  }

  function drawPianoRoll() {
    const m = getRollMetrics();
    if (!m.canvas) return;
    const dpr = global.devicePixelRatio || 1;
    const targetW = Math.round(m.cssW * dpr);
    const targetH = Math.round(m.cssH * dpr);
    if (m.canvas.width !== targetW || m.canvas.height !== targetH) {
      m.canvas.width = targetW;
      m.canvas.height = targetH;
    }

    const ctx = m.canvas.getContext("2d");
    ctx.save();
    ctx.scale(dpr, dpr);

    const bp = getBlueprint();
    const scalePcs = getScalePitchClasses(bp?.key_root || "C", bp?.scale_mode || "major");

    // 1. Background
    ctx.fillStyle = "#070b15";
    ctx.fillRect(0, 0, m.cssW, m.cssH);

    // 2. Chord Ruler Header
    ctx.fillStyle = "#0f1728";
    ctx.fillRect(0, 0, m.cssW, PIANO_HEADER_H);
    ctx.strokeStyle = "rgba(148, 180, 228, 0.2)";
    ctx.beginPath();
    ctx.moveTo(0, PIANO_HEADER_H);
    ctx.lineTo(m.cssW, PIANO_HEADER_H);
    ctx.stroke();

    const chords = m.sec?.chords || [];
    ctx.font = "700 11px JetBrains Mono, monospace";
    for (let b = 0; b < m.bars; b += 1) {
      const x = PIANO_KEY_W + b * 4 * m.beatW;
      const ch = chords[b % Math.max(1, chords.length)];
      ctx.fillStyle = "#9beee6";
      ctx.fillText(`Bar ${b + 1}${ch ? ` · ${ch.symbol}` : ""}`, x + 6, 15);
    }

    // 3. Pitch Rows + Left Piano Keys
    for (let p = m.maxPitch; p >= m.minPitch; p -= 1) {
      const rowIdx = m.maxPitch - p;
      const y = PIANO_HEADER_H + rowIdx * m.rowH;
      const black = isBlackKey(p);
      const inScale = scalePcs.has(((p % 12) + 12) % 12);

      // Grid row fill
      if (inScale) {
        ctx.fillStyle = black ? "rgba(46, 230, 214, 0.045)" : "rgba(46, 230, 214, 0.07)";
      } else {
        ctx.fillStyle = black ? "rgba(4, 7, 14, 0.9)" : "rgba(12, 18, 32, 0.72)";
      }
      ctx.fillRect(PIANO_KEY_W, y, m.cssW - PIANO_KEY_W, m.rowH);

      // Horizontal hairline
      ctx.strokeStyle = p % 12 === 0 ? "rgba(46, 230, 214, 0.25)" : "rgba(148, 180, 228, 0.08)";
      ctx.beginPath();
      ctx.moveTo(PIANO_KEY_W, y + m.rowH);
      ctx.lineTo(m.cssW, y + m.rowH);
      ctx.stroke();

      // Piano Key
      ctx.fillStyle = black ? "#0d1322" : "#cfd9ea";
      ctx.fillRect(0, y, PIANO_KEY_W - 1, Math.max(1, m.rowH - 0.6));
      if (p % 12 === 0 || m.rowH >= 11) {
        ctx.font = "600 8.5px JetBrains Mono, monospace";
        ctx.fillStyle = black ? "#8ea4c8" : "#111827";
        ctx.fillText(midiToNoteName(p), 5, y + Math.min(m.rowH - 1.5, m.rowH * 0.78));
      }
    }

    // 4. Vertical Beat & Bar Grid
    for (let s = 0; s <= m.totalBeats * 4; s += 1) {
      const beat = s * 0.25;
      const x = PIANO_KEY_W + beat * m.beatW;
      const isBar = s % 16 === 0;
      const isBeat = s % 4 === 0;
      ctx.strokeStyle = isBar
        ? "rgba(46, 230, 214, 0.34)"
        : isBeat
          ? "rgba(148, 180, 228, 0.16)"
          : "rgba(148, 180, 228, 0.05)";
      ctx.lineWidth = isBar ? 1.2 : 1;
      ctx.beginPath();
      ctx.moveTo(x, PIANO_HEADER_H);
      ctx.lineTo(x, m.cssH);
      ctx.stroke();
    }

    // 5. Note Blocks
    const layerColors = {
      melody_notes: ["#2ee6d6", "#7c6cff"],
      bass_notes: ["#26d782", "#149c7c"],
      arp_notes: ["#38bdf8", "#818cf8"],
    };
    const [cStart, cEnd] = layerColors[state.rollLayer] || layerColors.melody_notes;

    m.notes.forEach((n, idx) => {
      const x = PIANO_KEY_W + Number(n.beat || 0) * m.beatW;
      const w = Math.max(8, Number(n.duration || 0.5) * m.beatW - 1.5);
      const y = PIANO_HEADER_H + (m.maxPitch - Number(n.pitch || 60)) * m.rowH + 0.8;
      const h = Math.max(5, m.rowH - 1.6);

      const grad = ctx.createLinearGradient(x, y, x + w, y);
      grad.addColorStop(0, cStart);
      grad.addColorStop(1, cEnd);
      ctx.fillStyle = grad;

      ctx.beginPath();
      ctx.roundRect(x, y, w, h, 3);
      ctx.fill();

      ctx.strokeStyle = rollDrag.noteIdx === idx ? "#ffffff" : "rgba(255, 255, 255, 0.38)";
      ctx.lineWidth = rollDrag.noteIdx === idx ? 1.6 : 0.8;
      ctx.stroke();

      // Right resize handle indicator
      ctx.fillStyle = "rgba(6, 9, 17, 0.45)";
      ctx.fillRect(x + w - 3.5, y + 1.5, 2.5, Math.max(2, h - 3));

      if (w >= 26 && h >= 8) {
        ctx.font = "700 8.5px JetBrains Mono, monospace";
        ctx.fillStyle = "#060911";
        ctx.fillText(midiToNoteName(n.pitch), x + 4, y + h * 0.76);
      }
    });

    // 6. Live Sequencer Playhead Line
    if (state.transport.playing && state.transport.playingSectionId === m.sec?.id) {
      const px = PIANO_KEY_W + state.transport.sectionBeat * m.beatW;
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 2;
      ctx.shadowColor = "#2ee6d6";
      ctx.shadowBlur = 10;
      ctx.beginPath();
      ctx.moveTo(px, PIANO_HEADER_H);
      ctx.lineTo(px, m.cssH);
      ctx.stroke();
      ctx.shadowBlur = 0;
    }

    ctx.restore();
  }

  function setupPianoRollEvents() {
    const canvas = document.getElementById("piano-roll-canvas");
    if (!canvas) return;

    function hitTest(ev) {
      const m = getRollMetrics();
      const rect = canvas.getBoundingClientRect();
      const x = ev.clientX - rect.left;
      const y = ev.clientY - rect.top;
      const pitch = Math.max(
        m.minPitch,
        Math.min(m.maxPitch, m.maxPitch - Math.floor((y - PIANO_HEADER_H) / m.rowH))
      );
      const rawBeat = (x - PIANO_KEY_W) / m.beatW;
      const snapBeat = Math.max(0, Math.min(m.totalBeats - 0.25, Math.floor(rawBeat * 4) / 4));

      let hitIdx = -1;
      let hitEdge = false;
      for (let i = m.notes.length - 1; i >= 0; i -= 1) {
        const n = m.notes[i];
        const nx = PIANO_KEY_W + Number(n.beat || 0) * m.beatW;
        const nw = Math.max(8, Number(n.duration || 0.5) * m.beatW);
        const ny = PIANO_HEADER_H + (m.maxPitch - Number(n.pitch || 60)) * m.rowH;
        if (x >= nx && x <= nx + nw && y >= ny && y <= ny + m.rowH) {
          hitIdx = i;
          hitEdge = x >= nx + nw - 8;
          break;
        }
      }
      return { m, x, y, pitch, rawBeat, snapBeat, hitIdx, hitEdge };
    }

    function commitRollChanges(sec) {
      if (!sec) return;
      sec[state.rollLayer].sort((a, b) => Number(a.beat || 0) - Number(b.beat || 0));
      synth.setBlueprint(getBlueprint());
      drawPianoRoll();
      renderPreviewTab();

      if (state.currentProject && !state.currentProject.isSandbox) {
        if (state.rollLayer === "melody_notes" && !sec.locked) {
          syncPatternDsl(sec.id, "notes_to_dsl", { melody_notes: sec.melody_notes }).catch(() => {});
        } else {
          scheduleBlueprintSave({ sections: getBlueprint().sections });
        }
      }
    }

    const previewTrackForLayer = () =>
      state.rollLayer === "bass_notes" ? "bass" : state.rollLayer === "arp_notes" ? "arp" : "vocal";

    canvas.addEventListener("pointerdown", (ev) => {
      if (ev.button === 2) return; // handled by contextmenu
      const h = hitTest(ev);
      if (h.y < PIANO_HEADER_H) return;

      // Left piano key audition
      if (h.x < PIANO_KEY_W) {
        synth.previewNote(h.pitch, previewTrackForLayer());
        return;
      }

      if (!h.m.sec) return;
      if (h.m.sec.locked) {
        showToast("Section is locked — unlock to edit notes.", "warn", 2000);
        return;
      }

      if (h.hitIdx >= 0) {
        const note = h.m.notes[h.hitIdx];
        rollDrag.mode = h.hitEdge ? "resize" : "move";
        rollDrag.noteIdx = h.hitIdx;
        rollDrag.startBeatOffset = h.rawBeat - Number(note.beat || 0);
        rollDrag.lastPitch = Number(note.pitch || 60);
        rollDrag.dirty = false;
        synth.previewNote(note.pitch, previewTrackForLayer());
        canvas.setPointerCapture(ev.pointerId);
        drawPianoRoll();
      } else {
        // Add new note and audition immediately
        const newNote = {
          beat: Number(h.snapBeat.toFixed(3)),
          duration: 0.5,
          pitch: h.pitch,
          velocity: 94,
        };
        h.m.notes.push(newNote);
        rollDrag.mode = "move";
        rollDrag.noteIdx = h.m.notes.length - 1;
        rollDrag.startBeatOffset = 0;
        rollDrag.lastPitch = h.pitch;
        rollDrag.dirty = true;
        synth.previewNote(h.pitch, previewTrackForLayer());
        canvas.setPointerCapture(ev.pointerId);
        drawPianoRoll();
      }
    });

    canvas.addEventListener("pointermove", (ev) => {
      const h = hitTest(ev);
      const hoverEl = document.getElementById("roll-hover-note");
      if (hoverEl) {
        hoverEl.textContent =
          h.x >= PIANO_KEY_W && h.y >= PIANO_HEADER_H
            ? `${midiToNoteName(h.pitch)} · Beat ${h.snapBeat.toFixed(2)}`
            : midiToNoteName(h.pitch);
      }

      if (!rollDrag.mode || rollDrag.noteIdx < 0) {
        canvas.style.cursor = h.x < PIANO_KEY_W ? "pointer" : h.hitEdge ? "ew-resize" : h.hitIdx >= 0 ? "grab" : "crosshair";
        return;
      }

      const note = h.m.notes[rollDrag.noteIdx];
      if (!note) return;

      if (rollDrag.mode === "move") {
        const nextBeat = Math.max(
          0,
          Math.min(h.m.totalBeats - 0.25, Math.round((h.rawBeat - rollDrag.startBeatOffset) * 4) / 4)
        );
        if (nextBeat !== note.beat || h.pitch !== note.pitch) {
          note.beat = Number(nextBeat.toFixed(3));
          note.pitch = h.pitch;
          rollDrag.dirty = true;
          if (h.pitch !== rollDrag.lastPitch) {
            rollDrag.lastPitch = h.pitch;
            synth.previewNote(h.pitch, previewTrackForLayer());
          }
          drawPianoRoll();
        }
      } else if (rollDrag.mode === "resize") {
        const nextDur = Math.max(0.25, Math.min(4.0, Math.round((h.rawBeat - Number(note.beat || 0)) * 4) / 4));
        if (nextDur !== note.duration) {
          note.duration = Number(nextDur.toFixed(3));
          rollDrag.dirty = true;
          drawPianoRoll();
        }
      }
    });

    canvas.addEventListener("pointerup", (ev) => {
      if (!rollDrag.mode) return;
      const sec = getActiveSection();
      const wasDirty = rollDrag.dirty;
      rollDrag.mode = null;
      rollDrag.noteIdx = -1;
      rollDrag.dirty = false;
      try {
        canvas.releasePointerCapture(ev.pointerId);
      } catch (_e) {}
      if (wasDirty) {
        commitRollChanges(sec);
      } else {
        drawPianoRoll();
      }
    });

    canvas.addEventListener("contextmenu", (ev) => {
      ev.preventDefault();
      const h = hitTest(ev);
      if (h.hitIdx >= 0 && h.m.sec && !h.m.sec.locked) {
        h.m.notes.splice(h.hitIdx, 1);
        commitRollChanges(h.m.sec);
      }
    });

    canvas.addEventListener("dblclick", (ev) => {
      const h = hitTest(ev);
      if (h.hitIdx >= 0 && h.m.sec && !h.m.sec.locked) {
        h.m.notes.splice(h.hitIdx, 1);
        commitRollChanges(h.m.sec);
      }
    });
  }

  // ====================================================================
  // 9. DOM Renderers
  // ====================================================================

  function applyI18nToStaticDom() {
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = t(key);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const key = el.getAttribute("data-i18n-placeholder");
      if (key) el.setAttribute("placeholder", t(key));
    });
    document.querySelectorAll("[data-i18n-title]").forEach((el) => {
      const key = el.getAttribute("data-i18n-title");
      if (key) el.setAttribute("title", t(key));
    });
    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === state.uiLang);
    });
  }

  function populatePacksSelect() {
    const sel = document.getElementById("wish-pack");
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = `<option value="">${escapeHtml(t("autoPackOpt"))}</option>`;
    for (const p of state.packs) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = `${p.name} (${p.default_bpm} BPM)`;
      sel.appendChild(opt);
    }
    if (prev) sel.value = prev;
  }

  function populatePersonasSelect(selectedId = null) {
    const sel = document.getElementById("persona-select");
    if (!sel) return;
    const prev = selectedId ?? sel.value;
    sel.innerHTML = `<option value="">${escapeHtml(t("noPersonaOpt"))}</option>`;
    for (const dna of state.personas) {
      const opt = document.createElement("option");
      opt.value = dna.id;
      opt.textContent = `🧬 ${dna.name} (${dna.bpm} BPM · ${dna.key_root})`;
      sel.appendChild(opt);
    }
    if (prev) sel.value = prev;
  }

  function populateProjectsSelect() {
    const sel = document.getElementById("project-select");
    if (!sel) return;
    sel.innerHTML = "";
    if (!state.projects.length) {
      const opt = document.createElement("option");
      opt.value = "__sandbox__";
      opt.textContent = "✦ Sandbox Demo (Click Wish)";
      sel.appendChild(opt);
      return;
    }
    for (const p of state.projects) {
      const opt = document.createElement("option");
      opt.value = p.project_id;
      opt.textContent = `${p.title} (${p.bpm} BPM · ${p.key_root})`;
      sel.appendChild(opt);
    }
    if (state.currentProject && !state.currentProject.isSandbox) {
      sel.value = state.currentProject.project_id;
    }
  }

  function renderTopBarState() {
    const bp = getBlueprint();
    if (!bp) return;

    const bpmEl = document.getElementById("global-bpm");
    if (bpmEl && document.activeElement !== bpmEl) bpmEl.value = bp.bpm;
    const keyEl = document.getElementById("global-key");
    if (keyEl) keyEl.value = bp.key_root;
    const scaleEl = document.getElementById("global-scale");
    if (scaleEl) scaleEl.value = bp.scale_mode;

    const glBtn = document.getElementById("btn-game-loop");
    if (glBtn) glBtn.classList.toggle("active", Boolean(bp.game_loop_mode));

    const sandboxBadge = document.getElementById("sandbox-indicator");
    if (sandboxBadge) sandboxBadge.hidden = !state.currentProject?.isSandbox;

    const titlePill = document.getElementById("stage-song-title");
    if (titlePill) titlePill.textContent = bp.title;
    const statPill = document.getElementById("stage-song-stats");
    if (statPill) {
      const bars = bp.total_bars || bp.sections.reduce((acc, s) => acc + Number(s.bars || 4), 0);
      const dur = bp.duration_seconds || (bars * 4 * 60) / Math.max(48, bp.bpm);
      statPill.textContent = `${bars} Bars · ${formatDuration(dur)} · ${bp.language_mode}`;
    }

    updateTransportUI();
  }

  function renderEngineCapsule() {
    const led = document.getElementById("engine-led");
    const txt = document.getElementById("engine-capsule-text");
    const mode = state.currentProject?.engine_mode || "symbolic_whitebox";
    const gpuOnline = Boolean(state.enginesStatus?.core2_local_gpu_worker?.online);
    if (led) {
      led.className = `status-led ${mode === "symbolic_whitebox" || gpuOnline ? "ok" : "warn"}`;
    }
    if (txt) {
      const labelMap = {
        symbolic_whitebox: "Core 1 · White-Box",
        ace_step_1_5: "Core 2 · ACE-Step",
        openvoice_v2: "Core 2 · OpenVoice",
        cosyvoice_2: "Core 2 · CosyVoice",
      };
      txt.textContent = labelMap[mode] || mode;
    }
  }

  function renderVariantCards() {
    const grid = document.getElementById("variant-cards");
    const badge = document.getElementById("active-variant-badge");
    if (!grid) return;
    const variants = state.currentProject?.variants || {};
    const activeV = state.currentProject?.active_variant || "A";
    if (badge) badge.textContent = `Active: ${activeV}`;

    grid.innerHTML = "";
    for (const vKey of ["A", "B", "C"]) {
      const vbp = variants[vKey];
      if (!vbp) continue;
      const firstVocalSec = (vbp.sections || []).find((s) => s.kind === "Verse" || s.kind === "Chorus") || vbp.sections?.[0];
      const chordsPreview = (firstVocalSec?.chords || []).slice(0, 4).map((c) => c.symbol).join(" ");

      const card = document.createElement("div");
      card.className = `variant-card ${vKey === activeV ? "active" : ""}`;
      card.dataset.variant = vKey;
      card.innerHTML = `
        <div class="variant-top">
          <span class="variant-key">Var ${vKey}</span>
          <button type="button" class="variant-audition-btn" data-audition-variant="${vKey}">▶ ${escapeHtml(t("auditionBtn"))}</button>
        </div>
        <div class="variant-meta">${vbp.bpm} BPM · ${escapeHtml(vbp.key_root)}</div>
        <div class="variant-chords" title="${escapeHtml(chordsPreview)}">${escapeHtml(chordsPreview || "—")}</div>
      `;
      card.addEventListener("click", (ev) => {
        if (ev.target.closest("[data-audition-variant]")) return;
        switchVariant(vKey);
      });
      card.querySelector("[data-audition-variant]")?.addEventListener("click", (ev) => {
        ev.stopPropagation();
        auditionVariant(vKey);
      });
      grid.appendChild(card);
    }
  }

  function renderStylePullSheet(dna) {
    const box = document.getElementById("style-pullsheet");
    if (!box) return;
    if (!dna) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const chords = (dna.chord_progression_degrees || []).join(" → ") || "Imaj7 → vim7 → IVmaj7 → V7";
    const warmPct = Math.round(Number(dna.spectral_warmth || 0.5) * 100);
    const airPct = Math.round(Number(dna.spectral_air || 0.5) * 100);
    const groovePct = Math.round(Number(dna.groove_density || 0.5) * 100);
    const harmPct = Math.round(Number(dna.harmonic_complexity || 0.5) * 100);

    box.innerHTML = `
      <h4>🧬 ${escapeHtml(dna.name)}</h4>
      <ul>
        <li><strong>${dna.bpm} BPM</strong> · ${escapeHtml(dna.key_root)} ${escapeHtml(dna.scale_mode)} · Swing ${Math.round((dna.swing_ratio || 0) * 100)}%</li>
        <li>Chords: <code>${escapeHtml(chords)}</code></li>
        <li>5-gram Originality Guard: <strong>ACTIVE</strong></li>
      </ul>
      <div class="dna-bars">
        <div class="dna-bar-item">Warmth ${warmPct}%<div class="dna-bar-track"><div class="dna-bar-fill" style="width:${warmPct}%"></div></div></div>
        <div class="dna-bar-item">Air ${airPct}%<div class="dna-bar-track"><div class="dna-bar-fill" style="width:${airPct}%"></div></div></div>
        <div class="dna-bar-item">Groove ${groovePct}%<div class="dna-bar-track"><div class="dna-bar-fill" style="width:${groovePct}%"></div></div></div>
        <div class="dna-bar-item">Harmony ${harmPct}%<div class="dna-bar-track"><div class="dna-bar-fill" style="width:${harmPct}%"></div></div></div>
      </div>
    `;
  }

  function renderHumMotifCard(motif) {
    const box = document.getElementById("hum-motif-card");
    if (!box) return;
    if (!motif) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    box.innerHTML = `
      <div><strong>Motif:</strong> ${motif.note_count} notes · ${motif.bpm} BPM · ${escapeHtml(motif.detected_key)} ${escapeHtml(motif.detected_scale)}</div>
      <div class="mono" style="margin-top:3px;color:var(--aurora-cyan)">${escapeHtml(motif.pattern_dsl || "")}</div>
    `;
  }

  function renderSectionPills() {
    const bp = getBlueprint();
    const sections = bp?.sections || [];
    for (const containerId of ["lyrics-section-pills", "roll-section-pills"]) {
      const wrap = document.getElementById(containerId);
      if (!wrap) continue;
      wrap.innerHTML = "";
      for (const sec of sections) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `sec-pill ${sec.id === state.activeSectionId ? "active" : ""} ${sec.locked ? "locked" : ""}`;
        btn.textContent = `[${sec.kind}] ${sec.label}`;
        btn.addEventListener("click", () => selectSection(sec.id));
        wrap.appendChild(btn);
      }
    }
  }

  // --- TAB 1: Structure & Clickable Chords ---
  function renderStructureTab() {
    const bp = getBlueprint();
    const grid = document.getElementById("sections-grid");
    const arcWrap = document.getElementById("energy-arc-wrap");
    if (!bp || !grid) return;

    if (arcWrap) {
      arcWrap.innerHTML = bp.sections
        .map((s) => {
          const pct = Math.max(18, Math.round(Number(s.energy || 0.5) * 100));
          return `<div class="arc-bar" style="height:${pct}%" title="${escapeHtml(s.label)}: ${pct}%"></div>`;
        })
        .join("");
    }

    grid.innerHTML = "";
    for (const sec of bp.sections) {
      const energyPct = Math.round(Number(sec.energy || 0.5) * 100);
      const card = document.createElement("article");
      card.className = `section-card ${sec.locked ? "locked-card" : ""} ${state.transport.playingSectionId === sec.id ? "playing-now" : ""}`;
      card.dataset.sectionId = sec.id;

      const lyricPreview = (sec.lyrics_lines || []).length
        ? escapeHtml(sec.lyrics_lines.join(" / "))
        : escapeHtml("（器乐呼吸 / Instrumental）");

      card.innerHTML = `
        <div class="sec-card-head">
          <div class="sec-title-group">
            <span class="sec-kind-badge ${escapeHtml(sec.kind)}">${escapeHtml(sec.kind)}</span>
            <span class="sec-name">${escapeHtml(sec.label)}</span>
            <span class="sec-bars-meta">${Number(sec.bars || 4)}B</span>
          </div>
          <div class="sec-card-actions">
            <button type="button" class="sec-btn play-sec-btn" title="Audition section">▶</button>
            <button type="button" class="sec-btn lock-btn ${sec.locked ? "is-locked" : ""}">${escapeHtml(sec.locked ? t("lockOn") : t("lockOff"))}</button>
            <button type="button" class="sec-btn rewish-btn" ${sec.locked ? "disabled" : ""}>${escapeHtml(t("localRewishBtn"))}</button>
          </div>
        </div>
        <div class="sec-energy-row">
          <span>Energy</span>
          <div class="sec-energy-track"><div class="sec-energy-fill" style="width:${energyPct}%"></div></div>
          <span class="tabular">${energyPct}%</span>
        </div>
        <div class="chord-blocks-row"></div>
        <div class="sec-lyric-preview">${lyricPreview}</div>
      `;

      // Construct chord buttons strictly via DOM dataset & textContent (XSS-safe for historical data)
      const chordsRow = card.querySelector(".chord-blocks-row");
      if (chordsRow) {
        (sec.chords || []).forEach((ch, idx) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "chord-block";
          btn.dataset.sectionId = String(sec.id ?? "");
          const rawBar = ch?.bar;
          const isValidIntBar = typeof rawBar === "number" && Number.isInteger(rawBar) && rawBar >= 0;
          btn.dataset.bar = rawBar === undefined || rawBar === null ? String(idx) : String(rawBar);
          btn.dataset.chordIdx = String(idx);

          const barSpan = document.createElement("span");
          barSpan.className = "chord-bar-num";
          barSpan.textContent = isValidIntBar
            ? `BAR ${rawBar + 1}`
            : rawBar === undefined || rawBar === null
              ? `BAR ${idx + 1}`
              : `BAR ${String(rawBar)}`;

          const symSpan = document.createElement("span");
          symSpan.className = "chord-symbol";
          symSpan.textContent = String(ch?.symbol ?? "");

          const voicingSpan = document.createElement("span");
          voicingSpan.className = "chord-voicing";
          voicingSpan.textContent = (ch?.midi_voicing || []).map(midiToNoteName).join(" ");

          btn.appendChild(barSpan);
          btn.appendChild(symSpan);
          btn.appendChild(voicingSpan);
          chordsRow.appendChild(btn);
        });
      }

      // Bind section actions
      card.querySelector(".play-sec-btn")?.addEventListener("click", () => {
        selectSection(sec.id);
        startPlayback(sec.id);
      });
      card.querySelector(".lock-btn")?.addEventListener("click", () => toggleSectionLock(sec.id));
      card.querySelector(".rewish-btn")?.addEventListener("click", () => openRewishModal(sec.id));

      // Instant millisecond-latency chord arpeggio on click
      card.querySelectorAll(".chord-block").forEach((btn) => {
        btn.addEventListener("click", () => {
          const cIdx = Number(btn.dataset.chordIdx);
          const chordObj = sec.chords?.[cIdx];
          if (chordObj) {
            synth.previewChord(chordObj.midi_voicing || [60, 64, 67], chordObj.symbol);
            btn.classList.add("strum-flash");
            global.setTimeout(() => btn.classList.remove("strum-flash"), 280);
          }
        });
      });

      grid.appendChild(card);
    }
  }

  // --- TAB 2: Trilingual Prosody & Lyric Studio ---
  function renderLyricsTab() {
    const sec = getActiveSection();
    const ribbon = document.getElementById("prosody-tokens-ribbon");
    const linesWrap = document.getElementById("lyrics-lines-list");
    const scoreEl = document.getElementById("prosody-score-readout");
    const lintBadge = document.getElementById("lyric-lint-badge");
    const lintIssuesBox = document.getElementById("lyric-lint-issues");
    if (!sec || !ribbon || !linesWrap) return;

    // Linter Badge
    const lint = state.lyricLint || { passed: true, score: 100, p0_count: 0, issues: [] };
    if (lintBadge) {
      lintBadge.textContent = `De-AI Lint: ${lint.score ?? 100} (P0=${lint.p0_count ?? 0})`;
      lintBadge.classList.toggle("warn", lint.passed === false || (lint.p0_count || 0) > 0);
    }
    if (lintIssuesBox) {
      if (Array.isArray(lint.issues) && lint.issues.length > 0) {
        lintIssuesBox.hidden = false;
        lintIssuesBox.innerHTML = lint.issues
          .map(
            (iss) =>
              `<div><strong>[${escapeHtml(iss.severity)}]</strong> "${escapeHtml(iss.matched)}" → ${escapeHtml(iss.suggestion)}</div>`
          )
          .join("");
      } else {
        lintIssuesBox.hidden = true;
      }
    }

    // Tokens Ribbon
    const tokens = sec.lyric_tokens || [];
    const okCount = tokens.filter((tk) => tk.prosody_ok !== false).length;
    const pScore = tokens.length ? ((okCount / tokens.length) * 100).toFixed(1) : "100.0";
    if (scoreEl) {
      scoreEl.textContent = `Prosody: ${pScore}/100 (${okCount}/${tokens.length})`;
    }

    if (!tokens.length) {
      ribbon.innerHTML = `<div class="toolbar-tip" style="padding:14px">${escapeHtml(t("emptyLyricsHint"))}</div>`;
    } else {
      ribbon.innerHTML = "";
      tokens.forEach((tok) => {
        const chip = document.createElement("button");
        chip.type = "button";
        const isConflict = tok.prosody_ok === false;
        chip.className = `prosody-token lang-${tok.lang || "zh"} ${isConflict ? "conflict" : ""}`;
        chip.title = tok.issue_hint || `${tok.text} (${tok.phonetic || tok.lang}) · ${midiToNoteName(tok.midi_pitch)}`;
        chip.innerHTML = `
          <span class="tok-text">${escapeHtml(tok.text)}</span>
          <span class="tok-phonetic">${escapeHtml(tok.phonetic || tok.lang)}</span>
          <span class="tok-meta-row">
            <span class="tok-tone-pill">${escapeHtml(toneBadgeText(tok))}</span>
            <span class="tok-pitch">${escapeHtml(midiToNoteName(tok.midi_pitch))}</span>
          </span>
          ${isConflict && tok.issue_hint ? `<span class="tok-hint">${escapeHtml(tok.issue_hint.slice(0, 42))}</span>` : ""}
        `;
        chip.addEventListener("click", () => {
          synth.previewNote(Number(tok.midi_pitch || 64), "vocal");
        });
        ribbon.appendChild(chip);
      });
    }

    // Editable Lyric Lines + Single-Line Rewrite
    const lines = sec.lyrics_lines && sec.lyrics_lines.length ? sec.lyrics_lines : [""];
    linesWrap.innerHTML = "";
    lines.forEach((line, idx) => {
      const row = document.createElement("div");
      row.className = "lyric-line-row";
      row.innerHTML = `
        <span class="lyric-line-idx">${String(idx + 1).padStart(2, "0")}</span>
        <input type="text" class="lyric-line-input" data-line-idx="${idx}" value="${escapeHtml(line)}" ${sec.locked ? "disabled" : ""}>
        <button type="button" class="btn-subtle btn-xs rewrite-line-btn" data-line-idx="${idx}" ${sec.locked ? "disabled" : ""}>${escapeHtml(t("rewriteLineBtn"))}</button>
      `;
      row.querySelector(".rewrite-line-btn")?.addEventListener("click", () => {
        openRewishModal(sec.id, `精修重写第 ${idx + 1} 句歌词，保留具象生活物件意象并贴合当前旋律重音`);
      });
      linesWrap.appendChild(row);
    });
  }

  // --- TAB 3: Piano Roll + MusePattern DSL + 16-Step Drum Matrix ---
  function renderPianoRollTab() {
    const sec = getActiveSection();
    if (!sec) return;
    const dslEl = document.getElementById("musepattern-input");
    if (dslEl && document.activeElement !== dslEl) {
      dslEl.value = sec.pattern_dsl || "";
    }
    document.querySelectorAll(".layer-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.layer === state.rollLayer);
    });
    renderDrumMatrix(sec);
    drawPianoRoll();
  }

  function renderDrumMatrix(sec) {
    const container = document.getElementById("drum-matrix");
    if (!container || !sec) return;
    const grid = sec.drum_grid || {};
    const lanes = ["kick", "snare", "chh", "ohh", "clap"];
    container.innerHTML = "";

    for (const lane of lanes) {
      const steps = Array.isArray(grid[lane]) && grid[lane].length === 16 ? grid[lane] : new Array(16).fill(0);
      grid[lane] = steps;

      const row = document.createElement("div");
      row.className = "drum-row";
      row.dataset.lane = lane;

      const labelBtn = document.createElement("button");
      labelBtn.type = "button";
      labelBtn.className = "drum-lane-btn";
      labelBtn.textContent = lane;
      labelBtn.addEventListener("click", () => synth.previewDrum(lane));
      row.appendChild(labelBtn);

      for (let s = 0; s < 16; s += 1) {
        const pad = document.createElement("button");
        pad.type = "button";
        pad.className = `drum-pad ${s % 4 === 0 ? "beat-head" : ""} ${steps[s] ? "active" : ""} ${
          state.transport.playingSectionId === sec.id && state.transport.stepInBar === s ? "step-cursor" : ""
        }`;
        pad.dataset.lane = lane;
        pad.dataset.step = String(s);
        pad.setAttribute("aria-label", `${lane} step ${s + 1}`);
        pad.addEventListener("click", () => {
          if (sec.locked) {
            showToast("Section is locked — unlock to edit drums.", "warn", 1800);
            return;
          }
          steps[s] = steps[s] ? 0 : 1;
          pad.classList.toggle("active", Boolean(steps[s]));
          if (steps[s]) {
            synth.previewDrum(lane);
          }
          synth.setBlueprint(getBlueprint());
          scheduleBlueprintSave({ sections: getBlueprint().sections });
        });
        row.appendChild(pad);
      }
      container.appendChild(row);
    }
  }

  // --- TAB 4: Printable A4 Lead Sheet & Rotating Vinyl Lyric Card ---
  function renderPreviewTab() {
    const bp = getBlueprint();
    if (!bp) return;

    // 1. Live A4 Lead Sheet Engraving
    const paper = document.getElementById("live-leadsheet-paper");
    const modeTag = document.getElementById("leadsheet-mode-tag");
    if (modeTag) {
      modeTag.textContent = state.artifactUrls.lead_sheet_html ? "Exported HTML Ready" : "Live Engraving";
    }
    if (paper) {
      const qa = state.currentProject?.qa_report || {};
      const qaLabel = qa.overall_score !== undefined ? `QA ${qa.passed ? "PASS" : "CHECK"} · ${qa.overall_score}` : "White-Box Draft";
      let barNum = 1;
      const sectionsHtml = (bp.sections || [])
        .map((sec) => {
          const dslBars = String(sec.pattern_dsl || "")
            .split("|")
            .map((x) => x.trim());
          const cells = [];
          for (let b = 0; b < sec.bars; b += 1) {
            const chord = sec.chords?.[b % Math.max(1, (sec.chords || []).length)]?.symbol || bp.key_root;
            const jianpu = dslBars[b] || "0 - - -";
            const toks = (sec.lyric_tokens || []).filter(
              (tk) => tk.beat_start >= b * 4 - 0.05 && tk.beat_start < (b + 1) * 4 - 0.05
            );
            const sep = toks.some((tk) => tk.lang === "en") ? " " : "";
            const lyricStr = toks.length
              ? toks.map((tk) => tk.text).join(sep)
              : sec.lyrics_lines?.length
                ? "（呼吸）"
                : "—";
            const phonStr = toks.map((tk) => tk.phonetic).filter(Boolean).join(" ");
            cells.push(`
              <div class="a4-bar-cell">
                <div class="a4-bar-top"><span>${escapeHtml(chord)}</span><span>#${barNum}</span></div>
                <div class="a4-bar-jianpu">${escapeHtml(jianpu)}</div>
                <div class="a4-bar-lyric">${escapeHtml(lyricStr)}</div>
                ${phonStr ? `<div class="a4-bar-phon">${escapeHtml(phonStr)}</div>` : ""}
              </div>
            `);
            barNum += 1;
          }
          return `
            <div class="a4-sec-block">
              <div class="a4-sec-title">[${escapeHtml(sec.kind)}] ${escapeHtml(sec.label)} · ${sec.bars} Bars</div>
              <div class="a4-bar-grid">${cells.join("")}</div>
            </div>
          `;
        })
        .join("");

      paper.innerHTML = `
        <div class="a4-header">
          <div>
            <h3 class="a4-title">${escapeHtml(bp.title)}</h3>
            <div class="a4-meta">1=${escapeHtml(bp.key_root)} (${escapeHtml(bp.scale_mode)}) · ${bp.bpm} BPM · ${escapeHtml(bp.time_sig)} · ${escapeHtml(bp.language_mode)}</div>
          </div>
          <div class="a4-meta">${escapeHtml(qaLabel)}</div>
        </div>
        ${sectionsHtml}
      `;
    }

    // 2. Rotating Vinyl Lyric Card
    const vTitle = document.getElementById("vinyl-label-title");
    const vMeta = document.getElementById("vinyl-label-meta");
    const vLyrics = document.getElementById("vinyl-lyrics-window");
    const tagsEl = document.getElementById("preview-prompt-tags");

    if (vTitle) vTitle.textContent = bp.title.slice(0, 12);
    if (vMeta) vMeta.textContent = `${bp.bpm} · ${bp.key_root}`;
    if (tagsEl) tagsEl.textContent = bp.prompt_tags_export || "—";

    if (vLyrics) {
      const lyricItems = [];
      for (const sec of bp.sections || []) {
        (sec.lyrics_lines || []).forEach((ln, idx) => {
          lyricItems.push({ secId: sec.id, kind: sec.kind, lineIdx: idx, text: ln });
        });
      }
      if (!lyricItems.length) {
        vLyrics.innerHTML = `<div class="vinyl-lyric-line active-line">♪ Instrumental Obsidian Aurora Session ♪</div>`;
      } else {
        vLyrics.innerHTML = lyricItems
          .map(
            (it, idx) =>
              `<div class="vinyl-lyric-line ${idx === 0 ? "active-line" : ""}" data-sec-id="${escapeHtml(it.secId)}" data-line-idx="${it.lineIdx}">[${escapeHtml(it.kind)}] ${escapeHtml(it.text)}</div>`
          )
          .join("");
      }
    }
  }

  function syncVinylActiveLine(sectionId, sectionBeat) {
    const win = document.getElementById("vinyl-lyrics-window");
    if (!win) return;
    const rows = Array.from(win.querySelectorAll(".vinyl-lyric-line"));
    if (!rows.length) return;
    const secRows = rows.filter((r) => r.dataset.secId === sectionId);
    if (!secRows.length) return;
    const sec = getBlueprint()?.sections?.find((s) => s.id === sectionId);
    const totalBeats = Math.max(4, Number(sec?.bars || 4) * 4);
    const lineIdx = Math.min(secRows.length - 1, Math.floor((sectionBeat / totalBeats) * secRows.length));
    rows.forEach((r) => r.classList.remove("active-line"));
    secRows[lineIdx]?.classList.add("active-line");
  }

  // --- BOTTOM DOCK: 5-Track Mixer + Gate QA Master Panel ---
  function renderMixerDock() {
    const bp = getBlueprint();
    const wrap = document.getElementById("mixer-strips");
    if (!bp || !wrap) return;
    const tracks = bp.tracks_mix || [];
    wrap.innerHTML = "";

    for (const tr of tracks) {
      const strip = document.createElement("div");
      strip.className = "mixer-strip";
      strip.dataset.track = tr.name;

      const trackNameRaw = String(tr.name || "track");
      const trackSlug = trackNameRaw.replace(/[^a-zA-Z0-9_-]/g, "_");
      const trackDisplay = String(tr.label || tr.name || "Track");
      const gainVal = Number(tr.gain_db ?? 0);
      const gainStr = `${gainVal >= 0 ? "+" : ""}${gainVal.toFixed(1)}dB`;
      const panVal = Number(tr.pan || 0);
      const panStr = Math.abs(panVal) < 0.05 ? "C" : panVal < 0 ? `L${Math.round(-panVal * 100)}` : `R${Math.round(panVal * 100)}`;
      const panAccessible = Math.abs(panVal) < 0.05 ? "Center" : panVal < 0 ? `Left ${Math.round(-panVal * 100)}%` : `Right ${Math.round(panVal * 100)}%`;
      const revPct = Math.round((tr.reverb_send ?? 0.2) * 100);
      const duckPct = Math.round((tr.sidechain_duck ?? 0) * 100);
      const eqLowVal = Number(tr.eq_low_db ?? 0);
      const eqHighVal = Number(tr.eq_high_db ?? 0);

      strip.innerHTML = `
        <div class="strip-head">
          <div class="strip-name-block">
            <div class="strip-title">${escapeHtml(trackDisplay)}</div>
            <div class="strip-inst">${escapeHtml(tr.instrument || "")}</div>
          </div>
          <div class="strip-controls-top">
            <button type="button" class="ms-btn mute ${tr.mute ? "active" : ""}" data-action="mute" aria-label="${escapeHtml(`${trackDisplay} Mute`)}" aria-pressed="${tr.mute ? "true" : "false"}">M</button>
            <button type="button" class="ms-btn solo ${tr.solo ? "active" : ""}" data-action="solo" aria-label="${escapeHtml(`${trackDisplay} Solo`)}" aria-pressed="${tr.solo ? "true" : "false"}">S</button>
            <button type="button" class="reroll-btn" data-action="reroll" aria-label="${escapeHtml(`${trackDisplay} ${t("rerollTrackBtn")}`)}" title="Reroll this track via LEGO Pipeline">${escapeHtml(t("rerollTrackBtn"))}</button>
          </div>
        </div>
        <div class="vu-bar-track"><div class="vu-bar-fill" id="vu-${escapeHtml(trackSlug)}"></div></div>
        <div class="strip-sliders">
          <div class="slider-item full-span">
            <div class="slider-label-row"><label for="mix-${escapeHtml(trackSlug)}-gain_db">${escapeHtml(t("volLabel"))}</label><span class="slider-val" data-val="gain_db">${gainStr}</span></div>
            <input type="range" id="mix-${escapeHtml(trackSlug)}-gain_db" name="mix_${escapeHtml(trackSlug)}_gain_db" class="daw-range" data-param="gain_db" aria-label="${escapeHtml(`${trackDisplay} ${t("volLabel")}`)}" aria-valuetext="${escapeHtml(gainStr)}" min="-24" max="6" step="0.5" value="${gainVal}">
          </div>
          <div class="slider-item">
            <div class="slider-label-row"><label for="mix-${escapeHtml(trackSlug)}-pan">${escapeHtml(t("panLabel"))}</label><span class="slider-val" data-val="pan">${panStr}</span></div>
            <input type="range" id="mix-${escapeHtml(trackSlug)}-pan" name="mix_${escapeHtml(trackSlug)}_pan" class="daw-range" data-param="pan" aria-label="${escapeHtml(`${trackDisplay} ${t("panLabel")}`)}" aria-valuetext="${escapeHtml(panAccessible)}" min="-1" max="1" step="0.05" value="${panVal}">
          </div>
          <div class="slider-item">
            <div class="slider-label-row"><label for="mix-${escapeHtml(trackSlug)}-reverb_send">${escapeHtml(t("revLabel"))}</label><span class="slider-val" data-val="reverb_send">${revPct}%</span></div>
            <input type="range" id="mix-${escapeHtml(trackSlug)}-reverb_send" name="mix_${escapeHtml(trackSlug)}_reverb_send" class="daw-range" data-param="reverb_send" aria-label="${escapeHtml(`${trackDisplay} ${t("revLabel")}`)}" aria-valuetext="${revPct}%" min="0" max="1" step="0.02" value="${Number(tr.reverb_send ?? 0.2)}">
          </div>
          <div class="slider-item">
            <div class="slider-label-row"><label for="mix-${escapeHtml(trackSlug)}-eq_low_db">${escapeHtml(t("eqLowLabel"))}/${escapeHtml(t("eqHighLabel"))}</label><span class="slider-val" data-val="eq_high_db">${eqLowVal.toFixed(0)}/${eqHighVal.toFixed(0)}</span></div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:4px">
              <input type="range" id="mix-${escapeHtml(trackSlug)}-eq_low_db" name="mix_${escapeHtml(trackSlug)}_eq_low_db" class="daw-range" data-param="eq_low_db" aria-label="${escapeHtml(`${trackDisplay} ${t("eqLowLabel")}`)}" aria-valuetext="${eqLowVal.toFixed(0)} dB" min="-12" max="12" step="1" value="${eqLowVal}" title="EQ Low dB">
              <input type="range" id="mix-${escapeHtml(trackSlug)}-eq_high_db" name="mix_${escapeHtml(trackSlug)}_eq_high_db" class="daw-range" data-param="eq_high_db" aria-label="${escapeHtml(`${trackDisplay} ${t("eqHighLabel")}`)}" aria-valuetext="${eqHighVal.toFixed(0)} dB" min="-12" max="12" step="1" value="${eqHighVal}" title="EQ High dB">
            </div>
          </div>
          <div class="slider-item">
            <div class="slider-label-row"><label for="mix-${escapeHtml(trackSlug)}-sidechain_duck">${escapeHtml(t("duckLabel"))}</label><span class="slider-val" data-val="sidechain_duck">${duckPct}%</span></div>
            <input type="range" id="mix-${escapeHtml(trackSlug)}-sidechain_duck" name="mix_${escapeHtml(trackSlug)}_sidechain_duck" class="daw-range" data-param="sidechain_duck" aria-label="${escapeHtml(`${trackDisplay} ${t("duckLabel")}`)}" aria-valuetext="${duckPct}%" min="0" max="0.9" step="0.05" value="${Number(tr.sidechain_duck ?? 0)}">
          </div>
        </div>
      `;

      strip.querySelector('[data-action="mute"]')?.addEventListener("click", () => {
        updateMixTrack(tr.name, { mute: !tr.mute });
      });
      strip.querySelector('[data-action="solo"]')?.addEventListener("click", () => {
        updateMixTrack(tr.name, { solo: !tr.solo });
      });
      strip.querySelector('[data-action="reroll"]')?.addEventListener("click", () => {
        rerollTrack(tr.name, null);
      });

      strip.querySelectorAll("input[data-param]").forEach((inp) => {
        inp.addEventListener("input", () => {
          const p = inp.dataset.param;
          const v = Number(inp.value);
          tr[p] = v;
          synth.applyTracksMix(bp.tracks_mix);

          // Fast local readout + aria-valuetext update without destroying slider focus
          if (p === "gain_db") {
            const label = `${v >= 0 ? "+" : ""}${v.toFixed(1)}dB`;
            const out = strip.querySelector('[data-val="gain_db"]');
            if (out) out.textContent = label;
            inp.setAttribute("aria-valuetext", label);
          } else if (p === "pan") {
            const shortPan = Math.abs(v) < 0.05 ? "C" : v < 0 ? `L${Math.round(-v * 100)}` : `R${Math.round(v * 100)}`;
            const accPan = Math.abs(v) < 0.05 ? "Center" : v < 0 ? `Left ${Math.round(-v * 100)}%` : `Right ${Math.round(v * 100)}%`;
            const out = strip.querySelector('[data-val="pan"]');
            if (out) out.textContent = shortPan;
            inp.setAttribute("aria-valuetext", accPan);
          } else if (p === "reverb_send" || p === "sidechain_duck") {
            const pctStr = `${Math.round(v * 100)}%`;
            const out = strip.querySelector(`[data-val="${p}"]`);
            if (out) out.textContent = pctStr;
            inp.setAttribute("aria-valuetext", pctStr);
          } else if (p === "eq_low_db" || p === "eq_high_db") {
            const out = strip.querySelector('[data-val="eq_high_db"]');
            if (out) out.textContent = `${Number(tr.eq_low_db ?? 0).toFixed(0)}/${Number(tr.eq_high_db ?? 0).toFixed(0)}`;
            inp.setAttribute("aria-valuetext", `${v.toFixed(0)} dB`);
          }
        });
        inp.addEventListener("change", () => {
          scheduleBlueprintSave({ tracks_mix: bp.tracks_mix });
          emitChange("mixer");
        });
      });

      wrap.appendChild(strip);
    }
  }

  function updateMixTrack(trackName, patch) {
    const bp = getBlueprint();
    if (!bp || !Array.isArray(bp.tracks_mix)) return;
    const tr = bp.tracks_mix.find((x) => x.name === trackName);
    if (!tr) return;
    Object.assign(tr, patch);
    synth.applyTracksMix(bp.tracks_mix);
    renderMixerDock();
    scheduleBlueprintSave({ tracks_mix: bp.tracks_mix });
    emitChange("mixer");
  }

  function renderQaPanel() {
    const qa = state.currentProject?.qa_report || {};
    const statusPill = document.getElementById("qa-status-pill");
    const scoreEl = document.getElementById("qa-overall-score");
    const summaryEl = document.getElementById("qa-summary-line");
    const hasQa = Boolean(qa && qa.gates && Object.keys(qa.gates).length > 0);

    if (statusPill) {
      statusPill.className = `qa-badge-pill ${!hasQa ? "unrendered" : qa.passed ? "pass" : "fail"}`;
      statusPill.textContent = !hasQa ? "GATE QA" : qa.passed ? "QA PASS" : "QA CHECK";
    }
    if (scoreEl) {
      scoreEl.textContent = hasQa ? `${Number(qa.overall_score).toFixed(1)}` : "—";
    }

    const g1 = qa.gates?.G1_true_peak;
    const g2 = qa.gates?.G2_loudness_dynamics;
    const g3 = qa.gates?.G3_harmonic_alignment;
    const g4 = qa.gates?.G4_prosody_and_cliche;

    const map = [
      ["G1_true_peak", "gate-val-g1", g1 ? `${g1.true_peak_dbtp}dB` : "—"],
      ["G2_loudness_dynamics", "gate-val-g2", g2 ? `${g2.integrated_lufs}LU` : "—"],
      ["G3_harmonic_alignment", "gate-val-g3", g3 ? `${Math.round((g3.in_harmony_ratio ?? 1) * 100)}%` : "—"],
      ["G4_prosody_and_cliche", "gate-val-g4", g4 ? `${g4.score}` : "—"],
    ];

    for (const [gKey, valId, text] of map) {
      const chip = document.querySelector(`.gate-chip[data-gate="${gKey}"]`);
      const valEl = document.getElementById(valId);
      const gObj = qa.gates?.[gKey];
      if (valEl) valEl.textContent = text;
      if (chip) {
        chip.classList.toggle("pass", Boolean(gObj && gObj.passed));
        chip.classList.toggle("fail", Boolean(gObj && gObj.passed === false));
        chip.title = gObj?.summary || "";
      }
    }

    if (summaryEl) {
      if (!hasQa) {
        summaryEl.textContent = t("qaIdleHint");
      } else if (qa.warnings && qa.warnings.length) {
        summaryEl.textContent = qa.warnings.join(" | ");
      } else {
        summaryEl.textContent = `✓ G1–G4 All Passed · Hash ${qa.blueprint_hash || ""} · ${g2?.integrated_lufs ?? ""} LUFS`;
      }
    }
  }

  function renderAll() {
    applyI18nToStaticDom();
    renderTopBarState();
    renderEngineCapsule();
    renderVariantCards();
    renderSectionPills();
    renderStructureTab();
    renderLyricsTab();
    renderPianoRollTab();
    renderPreviewTab();
    renderMixerDock();
    renderQaPanel();
    drawXyPad();
  }

  // ====================================================================
  // 10. Modals (Plus Co-Producer Bridge, Local Re-Wish, 3-Core Engines, Export)
  // ====================================================================

  function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.hidden = false;
  }

  function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
  }

  function openPlusBridgeModal() {
    const bp = getBlueprint();
    const sel = document.getElementById("plus-section-select");
    if (sel && bp) {
      sel.innerHTML = `<option value="">${escapeHtml(t("allSectionsOpt"))}</option>`;
      for (const sec of bp.sections || []) {
        const opt = document.createElement("option");
        opt.value = sec.id;
        opt.textContent = `[${sec.kind}] ${sec.label}${sec.locked ? " 🔒" : ""}`;
        sel.appendChild(opt);
      }
    }
    openModal("modal-plus-bridge");
  }

  function openRewishModal(sectionId, prefillInstruction = "") {
    const bp = getBlueprint();
    const sec = bp?.sections?.find((s) => s.id === sectionId);
    if (!sec) return;
    if (sec.locked) {
      showToast("Section is locked; unlock before re-wishing.", "warn");
      return;
    }
    state.rewishTargetSectionId = sectionId;
    const banner = document.getElementById("rewish-target-banner");
    if (banner) {
      banner.textContent = `[${sec.kind}] ${sec.label} · ${sec.bars} Bars · Current Energy ${Math.round(sec.energy * 100)}%`;
    }
    const inst = document.getElementById("rewish-instruction");
    if (inst) inst.value = prefillInstruction;
    const delta = document.getElementById("rewish-energy-delta");
    const deltaVal = document.getElementById("rewish-energy-val");
    if (delta) delta.value = "0";
    if (deltaVal) deltaVal.textContent = "Auto";
    const chordsInp = document.getElementById("rewish-chords-input");
    if (chordsInp) chordsInp.value = "";
    const lyrInp = document.getElementById("rewish-lyrics-input");
    if (lyrInp) lyrInp.value = "";
    openModal("modal-rewish");
  }

  async function openEnginesModal() {
    openModal("modal-engines");
    await refreshEnginesModalContent();
  }

  async function refreshEnginesModalContent() {
    try {
      state.enginesStatus = await apiRequest("/api/engines/status");
    } catch (_e) {}
    renderEngineCapsule();

    const grid = document.getElementById("engines-status-grid");
    const poolBox = document.getElementById("pool-health-box");
    const engs = state.enginesStatus?.engines || {};
    const activeMode = state.currentProject?.engine_mode || "symbolic_whitebox";

    if (grid) {
      grid.innerHTML = "";
      for (const [eid, spec] of Object.entries(engs)) {
        const card = document.createElement("div");
        card.className = `engine-card ${eid === activeMode ? "selected" : ""}`;
        card.innerHTML = `
          <div class="engine-card-head">
            <span>${escapeHtml(spec.display_name || eid)}</span>
            <span class="engine-tag ${spec.ready ? "" : "standby"}">${spec.ready ? "READY" : "STANDBY"}</span>
          </div>
          <div class="engine-desc">${escapeHtml(spec.license)} · ${escapeHtml(spec.core_tier)} · VRAM ${spec.vram_gb_min || 0}GB</div>
          <div class="engine-desc">${escapeHtml(spec.notes || "")}</div>
        `;
        card.addEventListener("click", () => {
          if (state.currentProject) {
            state.currentProject.engine_mode = eid;
            renderEngineCapsule();
            scheduleBlueprintSave({ engine_mode: eid });
            refreshEnginesModalContent();
            showToast(`Engine mode set to ${spec.display_name || eid}`, "info", 2000);
          }
        });
        grid.appendChild(card);
      }
    }

    if (poolBox) {
      const ph = state.enginesStatus?.model_routing?.pool_health || {};
      const c3 = state.enginesStatus?.core3_cloud_slots || {};
      const slotNames = Object.keys(c3).join(", ") || "lyria_3_5_slot, minimax_music_slot";
      poolBox.innerHTML = `
        <div><strong>Prism Quota Telemetry:</strong> Gemini ${ph.gemini_weekly_remaining_pct ?? "—"}% · 3p Pool ${ph["3p_weekly_remaining_pct"] ?? "—"}% · 3p Guard Locked: <strong>${Boolean(ph["3p_guard_locked"])}</strong></div>
        <div style="margin-top:4px"><strong>Core 3 BYOK Slots (Interface Only):</strong> ${escapeHtml(slotNames)}</div>
      `;
    }
  }

  function renderExportModalContent(res) {
    const banner = document.getElementById("export-summary-banner");
    const grid = document.getElementById("export-links-grid");
    if (!grid) return;
    const urls = res?.download_urls || state.artifactUrls || {};
    const qa = res?.project?.qa_report || state.currentProject?.qa_report || {};
    const manifestCount = res?.export_result?.manifest?.length || 0;

    if (banner) {
      const zipBlocked = Boolean(res?.export_result?.release_zip_blocked);
      const origBlocked = Boolean(res?.export_result?.originality_blocked);
      if (zipBlocked && res?.export_result?.originality_status === "review_required") {
        banner.textContent = `⚠️ Exported ${manifestCount} diagnostic files · Reference StyleDNA unavailable · Originality review required before release`;
      } else if (zipBlocked && origBlocked) {
        banner.textContent = `⚠️ Exported ${manifestCount} diagnostic files · Originality COLLISION on active variant · Release ZIP withheld (switch variant or reroll melody)`;
      } else if (zipBlocked) {
        banner.textContent = `⚠️ Exported ${manifestCount} diagnostic files · Gate QA FAILED (${qa.overall_score ?? "—"}/100) · Release ZIP withheld until all 4 gates pass`;
      } else {
        banner.textContent = `✓ Exported ${manifestCount} files · Gate QA ${qa.passed ? "PASS" : "CHECK"} (${qa.overall_score ?? "—"}/100) · MIT Commercial Clean-Room`;
      }
    }

    const items = [
      { key: "bundle_zip", label: "📦 完整分轨发布包 (.ZIP)", featured: true },
      { key: "export_master_wav", label: "🔊 母带音频 (master.wav)" },
      { key: "midi", label: "🎹 多轨 SMF MIDI (song.mid)" },
      { key: "lead_sheet_html", label: "🎼 A4 可打印简谱 (lead_sheet.html)", openTab: true },
      { key: "lyric_card_html", label: "💿 旋转黑胶歌词卡 (lyric_card.html)", openTab: true },
      { key: "blueprint_json", label: "📄 白盒工程蓝图 (blueprint.json)" },
      { key: "prompt_tags_txt", label: "🏷️ 引擎标签文本 (prompt_tags.txt)" },
      { key: "qa_report_json", label: "🛡️ 4-Gate 质检报告 (qa_report.json)" },
    ];

    grid.innerHTML = items
      .filter((it) => Boolean(urls[it.key]))
      .map((it) => {
        const href = urls[it.key];
        const attr = it.openTab ? 'target="_blank" rel="noopener"' : "download";
        return `<a class="export-link-card ${it.featured ? "featured" : ""}" href="${escapeHtml(href)}" ${attr}><span>${escapeHtml(it.label)}</span><span>↗</span></a>`;
      })
      .join("");
  }

  // ====================================================================
  // 11. Navigation & Event Wiring
  // ====================================================================

  function selectTab(tabName) {
    if (!["structure", "lyrics", "pianoroll", "preview"].includes(tabName)) return;
    state.activeTab = tabName;
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.panel === tabName);
    });
    if (tabName === "pianoroll") {
      global.requestAnimationFrame(() => renderPianoRollTab());
    } else if (tabName === "preview") {
      renderPreviewTab();
    } else if (tabName === "lyrics") {
      renderLyricsTab();
    }
    emitChange("tab");
  }

  function selectSection(sectionId) {
    state.activeSectionId = sectionId;
    renderSectionPills();
    renderLyricsTab();
    renderPianoRollTab();
    emitChange("section");
  }

  function setUiLang(lang) {
    if (!I18N[lang]) return;
    state.uiLang = lang;
    document.documentElement.lang = lang === "zh" ? "zh-CN" : lang;
    populatePacksSelect();
    populatePersonasSelect();
    renderAll();
    emitChange("uiLang");
  }

  function bindAllEvents() {
    // UI Language Switcher
    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.addEventListener("click", () => setUiLang(btn.dataset.lang));
    });

    // Tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => selectTab(btn.dataset.tab));
    });

    // Project Selector & Delete
    document.getElementById("project-select")?.addEventListener("change", (ev) => {
      selectProject(ev.target.value);
    });
    document.getElementById("btn-delete-project")?.addEventListener("click", deleteCurrentProject);

    // Global BPM / Key / Scale
    document.getElementById("global-bpm")?.addEventListener("change", (ev) => {
      const bpm = Math.max(48, Math.min(220, Math.round(Number(ev.target.value || 108))));
      ev.target.value = bpm;
      const bp = getBlueprint();
      if (bp) {
        bp.bpm = bpm;
        synth.setBlueprint(bp);
        renderTopBarState();
        renderPreviewTab();
        scheduleBlueprintSave({ bpm });
      }
    });
    document.getElementById("global-key")?.addEventListener("change", (ev) => {
      const bp = getBlueprint();
      if (bp) {
        bp.key_root = ev.target.value;
        drawPianoRoll();
        renderPreviewTab();
        scheduleBlueprintSave({ key_root: bp.key_root });
      }
    });
    document.getElementById("global-scale")?.addEventListener("change", (ev) => {
      const bp = getBlueprint();
      if (bp) {
        bp.scale_mode = ev.target.value;
        drawPianoRoll();
        renderPreviewTab();
        scheduleBlueprintSave({ scale_mode: bp.scale_mode });
      }
    });

    // Transport Controls
    document.getElementById("btn-play")?.addEventListener("click", () => {
      if (state.transport.playing) stopPlayback();
      else startPlayback(null);
    });
    document.getElementById("btn-stop")?.addEventListener("click", stopPlayback);
    document.getElementById("btn-loop")?.addEventListener("click", () => {
      state.transport.loop = !state.transport.loop;
      synth.loop = state.transport.loop;
      updateTransportUI();
    });
    document.getElementById("btn-play-source")?.addEventListener("click", () => {
      stopPlayback();
      state.transport.playSource = state.transport.playSource === "synth" ? "wav" : "synth";
      updateTransportUI();
    });

    // Rendered audio ended event
    document.getElementById("rendered-audio")?.addEventListener("ended", () => {
      state.transport.playing = false;
      updateTransportUI();
    });

    // Spacebar Transport Shortcut (ignore when typing in inputs/textareas)
    document.addEventListener("keydown", (ev) => {
      const tag = (ev.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (ev.code === "Space") {
        ev.preventDefault();
        if (state.transport.playing) stopPlayback();
        else startPlayback(null);
      } else if (ev.key === "Escape") {
        document.querySelectorAll(".modal-backdrop").forEach((m) => (m.hidden = true));
      }
    });

    // Top Bar Capsules
    document.getElementById("btn-save-status")?.addEventListener("click", () => {
      if (_saveQueue.conflict || _saveQueue.lastStatus === "conflict") {
        openConflictModal({ refresh: true });
      } else {
        flushBlueprintSave();
      }
    });
    document.getElementById("btn-engine-capsule")?.addEventListener("click", openEnginesModal);
    document.getElementById("btn-game-loop")?.addEventListener("click", () => {
      const bp = getBlueprint();
      if (!bp) return;
      bp.game_loop_mode = !bp.game_loop_mode;
      renderTopBarState();
      scheduleBlueprintSave({ game_loop_mode: bp.game_loop_mode });
      showToast(bp.game_loop_mode ? "∞ Game Seamless Loop ON" : "Game Loop OFF", "info", 1800);
    });
    document.getElementById("btn-plus-bridge")?.addEventListener("click", openPlusBridgeModal);
    document.getElementById("btn-export-bundle")?.addEventListener("click", () => exportBundle({ create_zip: true }));

    // Left Dock: Wish Composer & Quick Chips
    document.querySelectorAll("#wish-quick-chips .chip-btn").forEach((chip) => {
      chip.addEventListener("click", () => {
        const wEl = document.getElementById("wish-input");
        const pEl = document.getElementById("wish-pack");
        const lEl = document.getElementById("wish-lang");
        if (wEl) wEl.value = chip.dataset.wish || "";
        if (pEl && chip.dataset.pack) pEl.value = chip.dataset.pack;
        if (lEl && chip.dataset.lang) lEl.value = chip.dataset.lang;
      });
    });
    document.getElementById("btn-submit-wish")?.addEventListener("click", () => submitWish());

    // Left Dock: Style DNA Dropzone
    const dropzone = document.getElementById("style-dropzone");
    const styleInput = document.getElementById("style-file-input");
    dropzone?.addEventListener("click", () => styleInput?.click());
    dropzone?.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        styleInput?.click();
      }
    });
    dropzone?.addEventListener("dragover", (ev) => {
      ev.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone?.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone?.addEventListener("drop", (ev) => {
      ev.preventDefault();
      dropzone.classList.remove("dragover");
      uploadStyleDnaFiles(ev.dataTransfer?.files);
    });
    styleInput?.addEventListener("change", (ev) => {
      uploadStyleDnaFiles(ev.target.files);
      ev.target.value = "";
    });
    document.getElementById("persona-select")?.addEventListener("change", (ev) => {
      const dna = state.personas.find((p) => p.id === ev.target.value);
      renderStylePullSheet(dna || null);
    });

    // Left Dock: Hum-to-Song Mic & WAV Upload
    const humBtn = document.getElementById("btn-hum-record");
    const humLabel = document.getElementById("hum-rec-label");
    const humStatus = document.getElementById("hum-status-text");
    const humFill = document.getElementById("hum-meter-fill");
    humBtn?.addEventListener("click", async () => {
      if (!humRecorder.isRecording) {
        try {
          await humRecorder.start((lvl) => {
            if (humFill) humFill.style.width = `${Math.round(lvl * 100)}%`;
          });
          humBtn.classList.add("recording");
          if (humLabel) humLabel.textContent = t("humRecStop");
          if (humStatus) humStatus.textContent = t("humRecording");
        } catch (err) {
          showToast(`Mic unavailable (${err.message}). You can upload a .wav file instead!`, "warn", 4200);
        }
      } else {
        humBtn.classList.remove("recording");
        if (humLabel) humLabel.textContent = t("humRecStart");
        if (humStatus) humStatus.textContent = t("humReady");
        if (humFill) humFill.style.width = "0%";
        const wavBlob = await humRecorder.stop();
        if (wavBlob && wavBlob.size > 200) {
          await submitHumWavBlob(wavBlob, "mic_hum.wav");
        } else {
          showToast("Recording too short — please hum for at least 1.5 seconds.", "warn");
        }
      }
    });
    document.getElementById("hum-file-input")?.addEventListener("change", async (ev) => {
      const f = ev.target.files?.[0];
      if (f) await submitHumWavBlob(f, f.name);
      ev.target.value = "";
    });

    // Tab 2: Lyrics & Prosody Buttons
    function collectEditedLyricsLines() {
      return Array.from(document.querySelectorAll("#lyrics-lines-list .lyric-line-input"))
        .map((inp) => inp.value.trim())
        .filter(Boolean);
    }
    document.getElementById("btn-prosody-audit")?.addEventListener("click", () => {
      runProsodyFix(state.activeSectionId, false, collectEditedLyricsLines());
    });
    document.getElementById("btn-prosody-fix")?.addEventListener("click", () => {
      runProsodyFix(state.activeSectionId, true, collectEditedLyricsLines());
    });
    document.getElementById("btn-save-lyrics")?.addEventListener("click", () => {
      runProsodyFix(state.activeSectionId, false, collectEditedLyricsLines());
    });

    // Tab 3: Piano Roll Layers, DSL Sync & Drum Reroll
    document.querySelectorAll("#roll-layer-switch .layer-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.rollLayer = btn.dataset.layer;
        renderPianoRollTab();
      });
    });
    document.getElementById("btn-play-section")?.addEventListener("click", () => {
      startPlayback(state.activeSectionId);
    });
    document.getElementById("btn-dsl-to-notes")?.addEventListener("click", () => {
      syncPatternDsl(state.activeSectionId, "dsl_to_notes");
    });
    document.getElementById("btn-notes-to-dsl")?.addEventListener("click", () => {
      syncPatternDsl(state.activeSectionId, "notes_to_dsl");
    });
    document.getElementById("btn-reroll-drums-inline")?.addEventListener("click", () => {
      rerollTrack("drums", state.activeSectionId);
    });

    // Tab 4: Preview Actions
    document.getElementById("btn-print-leadsheet")?.addEventListener("click", async () => {
      if (state.artifactUrls.lead_sheet_html) {
        global.open(state.artifactUrls.lead_sheet_html, "_blank", "noopener");
      } else {
        const res = await exportBundle({ create_zip: true });
        if (res?.download_urls?.lead_sheet_html) {
          global.open(res.download_urls.lead_sheet_html, "_blank", "noopener");
        }
      }
    });
    document.getElementById("btn-open-vinyl")?.addEventListener("click", async () => {
      if (state.artifactUrls.lyric_card_html) {
        global.open(state.artifactUrls.lyric_card_html, "_blank", "noopener");
      } else {
        const res = await exportBundle({ create_zip: true });
        if (res?.download_urls?.lyric_card_html) {
          global.open(res.download_urls.lyric_card_html, "_blank", "noopener");
        }
      }
    });
    document.getElementById("btn-copy-prompt-tags")?.addEventListener("click", async () => {
      const txt = getBlueprint()?.prompt_tags_export || "";
      try {
        await navigator.clipboard.writeText(txt);
        showToast("📋 Prompt tags copied to clipboard!", "success", 2000);
      } catch (_e) {
        showToast(txt.slice(0, 80), "info", 3000);
      }
    });

    // Bottom Dock: Render + QA
    document.getElementById("btn-render-qa")?.addEventListener("click", () => renderAudio());

    // Modal Close Controls
    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
    });
    document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
      backdrop.addEventListener("click", (ev) => {
        if (ev.target === backdrop) backdrop.hidden = true;
      });
    });

    // Modal: Plus Co-Producer Bridge
    document.getElementById("btn-plus-export")?.addEventListener("click", async () => {
      const pid = await ensurePersistedProject();
      const targetSec = document.getElementById("plus-section-select")?.value || null;
      const taskMode = document.getElementById("plus-task-mode")?.value || "english_idiomatic_lyrics_and_jazz_voicing";
      setBusy(true);
      try {
        const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/plus-bridge`, {
          method: "POST",
          body: { action: "export", target_section_id: targetSec, task_mode: taskMode },
        });
        const wo = res.work_order || {};
        const out = document.getElementById("plus-export-output");
        const hint = document.getElementById("plus-effort-hint");
        if (out) out.value = wo.prompt_to_copy || "";
        if (hint) hint.textContent = `${wo.recommended_model || "ChatGPT Plus"} · ${wo.recommended_effort || ""}`;
        showToast("📤 Plus Co-Producer work order generated!", "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        setBusy(false);
      }
    });

    document.getElementById("btn-plus-copy")?.addEventListener("click", async () => {
      const txt = document.getElementById("plus-export-output")?.value || "";
      if (!txt) return;
      try {
        await navigator.clipboard.writeText(txt);
        showToast("📋 Work order prompt copied!", "success", 2000);
      } catch (_e) {
        showToast("Select and copy the prompt text manually.", "info");
      }
    });

    document.getElementById("btn-plus-import")?.addEventListener("click", async () => {
      const pid = await ensurePersistedProject();
      const raw = (document.getElementById("plus-import-input")?.value || "").trim();
      if (!raw) {
        showToast("Paste a JSON patch first.", "warn");
        return;
      }
      setBusy(true);
      try {
        const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/plus-bridge`, {
          method: "POST",
          body: { action: "import", patch_payload: raw },
        });
        applyProjectResponse(res, false);
        const st = document.getElementById("plus-import-status");
        const ids = (res.updated_section_ids || []).join(", ") || "none";
        if (st) st.textContent = `Updated: ${ids} · Lint ${res.lyric_lint?.score ?? "—"}`;
        showToast(`📥 Imported Plus patch (${ids})`, "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        setBusy(false);
      }
    });

    // Modal: Local Re-Wish
    document.querySelectorAll("#rewish-chips .chip-btn").forEach((chip) => {
      chip.addEventListener("click", () => {
        const inp = document.getElementById("rewish-instruction");
        if (inp) inp.value = chip.dataset.rewish || "";
      });
    });
    document.getElementById("rewish-energy-delta")?.addEventListener("input", (ev) => {
      const v = Number(ev.target.value);
      const out = document.getElementById("rewish-energy-val");
      if (out) out.textContent = v === 0 ? "Auto" : `${v > 0 ? "+" : ""}${Math.round(v * 100)}%`;
    });
    document.getElementById("btn-confirm-rewish")?.addEventListener("click", async () => {
      const secId = state.rewishTargetSectionId;
      const inst = document.getElementById("rewish-instruction")?.value || "";
      const delta = Number(document.getElementById("rewish-energy-delta")?.value || 0);
      const chordsRaw = (document.getElementById("rewish-chords-input")?.value || "").trim();
      const lyricsRaw = (document.getElementById("rewish-lyrics-input")?.value || "").trim();
      const opts = {};
      if (delta !== 0) opts.energy_delta = delta;
      if (chordsRaw) {
        opts.new_chord_symbols = chordsRaw.split(/[,，\s]+/).map((x) => x.trim()).filter(Boolean);
      }
      if (lyricsRaw) {
        opts.new_lyrics_lines = lyricsRaw.split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
      }
      await rewishSection(secId, inst, opts);
      closeModal("modal-rewish");
    });

    // Modal: Engines, Export & Save Conflict Resolver (P1-02)
    document.getElementById("engine-prefer-edge-tts")?.addEventListener("change", (ev) => {
      state.preferEdgeTts = Boolean(ev.target.checked);
    });
    document.getElementById("btn-refresh-engines")?.addEventListener("click", refreshEnginesModalContent);
    document.getElementById("btn-rerun-export")?.addEventListener("click", () => exportBundle({ create_zip: true }));
    document.getElementById("btn-conflict-choose-local")?.addEventListener("click", () => setAllConflictChoices("local"));
    document.getElementById("btn-conflict-choose-server")?.addEventListener("click", () => setAllConflictChoices("server"));
    document.getElementById("btn-conflict-refresh")?.addEventListener("click", () =>
      inspectSaveConflict({ openModal: false, preserveChoices: true })
    );
    document.getElementById("btn-conflict-discard-local")?.addEventListener("click", () => discardConflictAndReload());
    document.getElementById("btn-conflict-apply")?.addEventListener("click", () => resolveSaveConflict());

    // Canvas Resize Handling
    global.addEventListener("resize", () => {
      drawXyPad();
      if (state.activeTab === "pianoroll") drawPianoRoll();
    });
  }

  // ====================================================================
  // 12. Expose `window.__museStore` Transparent Global State Tree
  // ====================================================================

  const museStore = {
    version: "1.0.0",
    state,
    synth,
    i18n: I18N,
    getState: () => JSON.parse(JSON.stringify(state)),
    subscribe: (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    setUiLang,
    selectTab,
    selectSection,
    selectProject,
    submitWish,
    switchVariant,
    auditionVariant,
    toggleSectionLock,
    rewishSection,
    rerollTrack,
    runProsodyFix,
    syncPatternDsl,
    updateMixTrack,
    scheduleBlueprintSave,
    flushBlueprintSave,
    getPendingSaveState,
    discardPendingEdits,
    inspectSaveConflict,
    setConflictChoice,
    setAllConflictChoices,
    resolveSaveConflict,
    discardConflictAndReload,
    openConflictModal,
    closeConflictModal,
    renderAudio,
    exportBundle,
    play: startPlayback,
    stop: stopPlayback,
    previewChord: (voicing, symbol) => synth.previewChord(voicing, symbol),
    previewNote: (pitch, trackName) => synth.previewNote(pitch, trackName),
    previewDrum: (lane) => synth.previewDrum(lane),
    refreshBootstrap,
  };

  global.__museStore = museStore;

  // ====================================================================
  // 13. Boot Sequence
  // ====================================================================

  document.addEventListener("DOMContentLoaded", () => {
    bindAllEvents();
    setupXyPadEvents();
    setupPianoRollEvents();
    renderAll();
    startVisualAnimationLoop();
    refreshBootstrap();
  });
})(window);
