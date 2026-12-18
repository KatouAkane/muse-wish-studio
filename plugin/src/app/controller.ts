import { App } from '@modelcontextprotocol/ext-apps';
import { z } from 'zod';
import { synth } from './synth.js';
import type {
  ProsodyConflict,
  SidebarBlueprint,
  SidebarLyricToken,
  SidebarProject,
  SidebarSection,
  SidebarSnapshot,
  SidebarToolResults,
  StyleIssue,
} from './contracts.js';

export const app = new App({ name: '音愿迷你调音台', version: '5.0.0' }, {});

export const GLOBAL_PREFS_KEY = 'mw.reviewdesk.global.v1';
export const AUX_PREFS_KEY = 'mw.reviewdesk.aux.v1';
export const AUX_BREAKPOINT_PX = 520;
export const MIXER_MIN_WIDTH = 240;
export const MIXER_MAX_WIDTH = 520;

export const QUICK_REFINE_PRESETS = [
  '把此段副歌做得更燃并加入爵士七九替代和弦',
  '修复此段歌词倒字与节奏重音冲突，保留情绪原意',
  '换用更具体日常的生活物件意象，彻底去除套话感',
  '精简歌词留白并拉大旋律动态起伏',
];

export interface SampleWishPreset {
  tag: string;
  text: string;
  pack: string;
  lang: string;
  vocal: string;
  meter: string;
  gameLoop: boolean;
}

export const SAMPLE_WISHES: SampleWishPreset[] = [
  {
    tag: '昭和 City Pop · 中文女声',
    text: '夏夜海风昭和 City Pop，便利店门口半罐温汽水与末班电车扶手，温暖松弛女声',
    pack: 'citypop_1984',
    lang: 'zh',
    vocal: 'female',
    meter: '4/4',
    gameLoop: false,
  },
  {
    tag: '国风五声 R&B · 江南雨巷',
    text: '青石板巷口油纸伞与晚茶热气，五声调式融合现代 R&B 律动，克制温柔男声',
    pack: 'oriental_pentatonic_rnb',
    lang: 'zh',
    vocal: 'male',
    meter: '4/4',
    gameLoop: false,
  },
  {
    tag: '日系疾走摇滚 · 日语女声',
    text: '放学后堤坝上逆风骑车追落日，清脆双吉他分解与高燃副歌，青春感日语女声',
    pack: 'jrock_shinkai_sprint',
    lang: 'ja',
    vocal: 'female',
    meter: '4/4',
    gameLoop: false,
  },
  {
    tag: 'Lo-Fi 咖啡馆 · 游戏循环配乐',
    text: '雨天木桌暖黄台灯与黑胶沙沙声，温暖电钢爵士七和弦，适合循环播放的轻配乐',
    pack: '',
    lang: 'en',
    vocal: 'instrumental',
    meter: '4/4',
    gameLoop: true,
  },
];

export const LANG_LABELS: Record<string, string> = {
  zh: '中文 · 四声防倒字',
  ja: '日语 · Mora 对拍',
  en: '英语 · 重音对齐',
  zh_en: '中英双语混唱',
  ja_en: '日英双语混唱',
};

export interface AbCompareState {
  active: boolean;
  slot: 'A' | 'B';
  projectId: string;
  source: 'reroll' | 'lyrics' | 'fix';
  label: string;
  sectionId: string | null;
  track: string | null;
  versionA: SidebarBlueprint;
  versionB: SidebarBlueprint;
}

export interface ActionableIssue {
  id: string;
  kind: 'cliche' | 'prosody';
  sectionId: string | null;
  sectionLabel: string;
  lineIndex: number | null;
  badText: string;
  locationText: string;
  suggestionText: string;
  candidate: string | null;
}

export interface MatchedTokenSpan {
  start: number;
  end: number;
  token: SidebarLyricToken;
}

interface GlobalUiPrefs {
  mixerCollapsed: boolean;
  mixerWidth: number;
  lyricsScope: 'all' | 'section';
  showAnnotations: boolean;
}

interface AuxUiPrefs {
  qaDrawerOpen: boolean;
  showAnnotations: boolean;
}

function readStorage<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage?.getItem(key);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return fallback;
    return { ...fallback, ...parsed };
  } catch {
    return fallback;
  }
}

function writeStorage(key: string, value: unknown): void {
  try {
    window.localStorage?.setItem(key, JSON.stringify(value));
  } catch {}
}

export function clampMixerWidth(width: number): number {
  const n = Number(width);
  if (!Number.isFinite(n)) return 336;
  return Math.max(MIXER_MIN_WIDTH, Math.min(MIXER_MAX_WIDTH, Math.round(n)));
}

export function cloneBlueprint(bp: SidebarBlueprint): SidebarBlueprint {
  return JSON.parse(JSON.stringify(bp)) as SidebarBlueprint;
}

export function detectLayoutMode(): 'aux' | 'global' {
  const w = typeof window !== 'undefined' ? window.innerWidth : 1280;
  return w > 0 && w <= AUX_BREAKPOINT_PX ? 'aux' : 'global';
}

const initialGlobalPrefs = readStorage<GlobalUiPrefs>(GLOBAL_PREFS_KEY, {
  mixerCollapsed: false,
  mixerWidth: 336,
  lyricsScope: 'all',
  showAnnotations: true,
});

const initialAuxPrefs = readStorage<AuxUiPrefs>(AUX_PREFS_KEY, {
  qaDrawerOpen: false,
  showAnnotations: true,
});

export const state = {
  snapshot: null as SidebarSnapshot | null,
  loading: true,
  busyAction: '',
  error: null as string | null,
  toast: null as string | null,
  toastType: 'ok' as 'ok' | 'err',
  hostCaps: {} as ReturnType<App['getHostCapabilities']>,
  layoutMode: detectLayoutMode() as 'aux' | 'global',

  // Persisted per-surface preferences (global vs aux_pane independent)
  mixerCollapsed: Boolean(initialGlobalPrefs.mixerCollapsed),
  mixerWidth: clampMixerWidth(initialGlobalPrefs.mixerWidth),
  lyricsScope: (initialGlobalPrefs.lyricsScope === 'section' ? 'section' : 'all') as 'all' | 'section',
  showAnnotationsGlobal: Boolean(initialGlobalPrefs.showAnnotations),
  showAnnotationsAux: Boolean(initialAuxPrefs.showAnnotations),
  auxQaDrawerOpen: Boolean(initialAuxPrefs.qaDrawerOpen),

  // Drawers & utility panels
  qaDrawerOpen: false,
  focusedGateKey: null as string | null,
  utilityOpen: false,
  refineDrawerOpen: false,

  // Selection & inline lyric editing
  selectedSectionId: null as string | null,
  activeLine: null as { sectionId: string; lineIndex: number } | null,
  editingLine: null as { sectionId: string; lineIndex: number; text: string } | null,
  lineRerollOpen: false,
  refineInstruction: '',

  // Wish composer
  wishOpen: false,
  wishText: '',
  wishPack: '',
  wishLang: 'zh',
  wishMeter: '4/4',
  wishVocal: 'female',
  wishGameLoop: false,

  // A/B version comparison
  abCompare: null as AbCompareState | null,

  // Playback state
  playingMode: null as 'synth' | 'wav' | null,
  playingSectionId: null as string | null,
  loopSectionId: null as string | null,
  activeBeat: 0,
  totalBeats: 1,
  elapsedSec: 0,
  totalSec: 0,
  activePlaySectionId: null as string | null,
  wavDataUri: null as string | null,
  wavProjectId: null as string | null,
  wavDurationSec: 0,
  wavTotalSec: 0,
};

let toastTimer: number | null = null;
let wavAudioEl: HTMLAudioElement | null = null;

// Bound by the single MCP entry point before any callbacks can update the view.
let render: () => void = () => {};
export function attachRenderer(callback: () => void): void {
  render = callback;
}

export function isAuxMode(): boolean {
  return state.layoutMode === 'aux';
}

export function getShowAnnotations(): boolean {
  return isAuxMode() ? state.showAnnotationsAux : state.showAnnotationsGlobal;
}

export function getQaDrawerOpen(): boolean {
  return isAuxMode() ? state.auxQaDrawerOpen : state.qaDrawerOpen;
}

export function persistGlobalPrefs(): void {
  writeStorage(GLOBAL_PREFS_KEY, {
    mixerCollapsed: state.mixerCollapsed,
    mixerWidth: state.mixerWidth,
    lyricsScope: state.lyricsScope,
    showAnnotations: state.showAnnotationsGlobal,
  } satisfies GlobalUiPrefs);
}

export function persistAuxPrefs(): void {
  writeStorage(AUX_PREFS_KEY, {
    qaDrawerOpen: state.auxQaDrawerOpen,
    showAnnotations: state.showAnnotationsAux,
  } satisfies AuxUiPrefs);
}

export function syncLayoutMode(forceRender = false): void {
  const next = detectLayoutMode();
  if (next !== state.layoutMode) {
    state.layoutMode = next;
    render();
  } else if (forceRender) {
    render();
  }
}

export function toggleMixerCollapsed(): void {
  state.mixerCollapsed = !state.mixerCollapsed;
  persistGlobalPrefs();
  render();
}

export function setMixerWidth(width: number, shouldRender = false): void {
  state.mixerWidth = clampMixerWidth(width);
  persistGlobalPrefs();
  if (shouldRender) render();
}

export function setLyricsScope(scope: 'all' | 'section'): void {
  state.lyricsScope = scope;
  persistGlobalPrefs();
  render();
}

export function toggleAnnotations(): void {
  if (isAuxMode()) {
    state.showAnnotationsAux = !state.showAnnotationsAux;
    persistAuxPrefs();
  } else {
    state.showAnnotationsGlobal = !state.showAnnotationsGlobal;
    persistGlobalPrefs();
  }
  render();
}

export function toggleQaDrawer(gateKey: string | null = null): void {
  const currentlyOpen = getQaDrawerOpen();
  if (gateKey && currentlyOpen && state.focusedGateKey === gateKey) {
    if (isAuxMode()) {
      state.auxQaDrawerOpen = false;
      persistAuxPrefs();
    } else {
      state.qaDrawerOpen = false;
    }
    state.focusedGateKey = null;
  } else if (gateKey) {
    if (isAuxMode()) {
      state.auxQaDrawerOpen = true;
      persistAuxPrefs();
    } else {
      state.qaDrawerOpen = true;
    }
    state.focusedGateKey = gateKey;
  } else {
    const nextOpen = !currentlyOpen;
    if (isAuxMode()) {
      state.auxQaDrawerOpen = nextOpen;
      persistAuxPrefs();
    } else {
      state.qaDrawerOpen = nextOpen;
    }
    if (!nextOpen) state.focusedGateKey = null;
  }
  render();
}

export function showToast(msg: string, type: 'ok' | 'err' = 'ok', ms = 3600) {
  state.toast = msg;
  state.toastType = type;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    state.toast = null;
    render();
  }, ms);
  render();
}

export function stopAllPlayback() {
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
  state.elapsedSec = 0;
}

export function scoreTone(score: number | null | undefined, passed: boolean | null = null): 'ok' | 'warn' | 'bad' {
  if (passed === false) return 'bad';
  if (score === null || score === undefined) return 'warn';
  const n = Number(score);
  if (n >= 85) return 'ok';
  if (n >= 70) return 'warn';
  return 'bad';
}

export function formatTimecode(sec: number): string {
  const safe = Math.max(0, Math.floor(Number.isFinite(sec) ? sec : 0));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function getEffectiveBlueprint(): SidebarBlueprint | null {
  const ap = state.snapshot?.active_project;
  if (!ap?.blueprint) return null;
  if (state.abCompare?.active && state.abCompare.projectId === ap.project_id) {
    return state.abCompare.slot === 'A' ? state.abCompare.versionA : state.abCompare.versionB;
  }
  return ap.blueprint;
}

export function matchLineTokens(sec: SidebarSection): MatchedTokenSpan[][] {
  const lines = Array.isArray(sec.lyrics_lines) ? sec.lyrics_lines : [];
  const tokens = Array.isArray(sec.lyric_tokens) ? sec.lyric_tokens : [];
  const perLine: MatchedTokenSpan[][] = lines.map((): MatchedTokenSpan[] => []);
  if (!lines.length || !tokens.length) return perLine;

  let tokIdx = 0;
  for (let li = 0; li < lines.length; li += 1) {
    const line = lines[li] || '';
    let cursor = 0;
    while (tokIdx < tokens.length) {
      const tok = tokens[tokIdx];
      const needle = String(tok?.text || '').trim();
      if (!needle) {
        tokIdx += 1;
        continue;
      }
      const pos = line.indexOf(needle, cursor);
      if (pos === -1) break;
      perLine[li].push({ start: pos, end: pos + needle.length, token: tok });
      cursor = pos + needle.length;
      tokIdx += 1;
    }
  }
  return perLine;
}

export function buildActionableIssues(ap: SidebarProject, bp: SidebarBlueprint): ActionableIssue[] {
  const p = ap.prosody_overview || {};
  // Resolve QA line indices against the audited baseline blueprint first so A/B edits never shift issue locations
  const baseSections = ap.blueprint?.sections || bp.sections || [];
  const sections = baseSections.length ? baseSections : bp.sections || [];
  const result: ActionableIssue[] = [];
  const seen = new Set<string>();

  const findLineForText = (secId: string | null, needle: string): { sec: SidebarSection | null; lineIndex: number | null } => {
    const targetSecs = secId ? sections.filter((s) => s.id === secId) : sections;
    const pool = targetSecs.length ? targetSecs : sections;
    for (const sec of pool) {
      const lines = sec.lyrics_lines || [];
      if (needle) {
        for (let i = 0; i < lines.length; i += 1) {
          if (lines[i].includes(needle)) return { sec, lineIndex: i };
        }
      }
    }
    return { sec: pool[0] || null, lineIndex: pool[0]?.lyrics_lines?.length ? 0 : null };
  };

  for (let i = 0; i < (p.issues || []).length; i += 1) {
    const raw = p.issues[i];
    const obj: StyleIssue = typeof raw === 'string' ? { message: raw } : raw || {};
    const phrase = String(obj.phrase || '').trim();
    const message = String(obj.message || phrase || '命中禁止套话').trim();
    const found = findLineForText(obj.section_id || null, phrase);
    const secLabel = obj.section_label || found.sec?.label || '全曲';
    const lineIdx = typeof obj.line_index === 'number' ? obj.line_index : found.lineIndex;
    const lineTag = lineIdx !== null ? `第 ${lineIdx + 1} 句` : '';
    const key = `cliche:${found.sec?.id || ''}:${lineIdx}:${phrase || message}`;
    if (seen.has(key)) continue;
    seen.add(key);
    result.push({
      id: `issue-cliche-${i}`,
      kind: 'cliche',
      sectionId: found.sec?.id || null,
      sectionLabel: secLabel,
      lineIndex: lineIdx,
      badText: phrase,
      locationText: `${secLabel}${lineTag ? ` ${lineTag}` : ''}${phrase ? `「${phrase}」` : ''} · P0 禁词/套话`,
      suggestionText: obj.suggestion || `替换为具象生活物件或感官细节（${message}）`,
      candidate: null,
    });
  }

  for (let i = 0; i < (p.prosody_conflicts || []).length; i += 1) {
    const c: ProsodyConflict = p.prosody_conflicts[i] || {};
    const badText = String(c.text || c.syllable || '').trim();
    const found = findLineForText(c.section_id || null, badText);
    const sec = found.sec;
    const secLabel = c.section_label || sec?.label || c.section_id || '段落';
    const lineIdx = typeof c.line_index === 'number' ? c.line_index : found.lineIndex;
    const lineTag = lineIdx !== null ? `第 ${lineIdx + 1} 句` : '';
    const matchedToken = sec?.lyric_tokens?.find((t) => t.prosody_ok === false && t.text === badText);
    const candidates = c.candidates?.length ? c.candidates : matchedToken?.candidates || [];
    const candidate = candidates.length ? String(candidates[0]) : null;
    const reason = c.hint || c.reason || matchedToken?.issue_hint || '声调/重音与旋律走势冲突';
    const key = `prosody:${sec?.id || ''}:${lineIdx}:${badText}`;
    if (seen.has(key)) continue;
    seen.add(key);
    result.push({
      id: `issue-prosody-${i}`,
      kind: 'prosody',
      sectionId: sec?.id || c.section_id || null,
      sectionLabel: secLabel,
      lineIndex: lineIdx,
      badText,
      locationText: `${secLabel}${lineTag ? ` ${lineTag}` : ''}${badText ? `「${badText}」` : ''} · 咬合冲突`,
      suggestionText: candidate ? `建议替换为「${candidate}」以顺应旋律走向（${reason}）` : reason,
      candidate,
    });
  }

  return result;
}

export function computeSongWaveform(bp: SidebarBlueprint, bins = 96): number[] {
  const sections = bp.sections || [];
  if (!sections.length) return Array.from({ length: bins }, () => 0.2);
  const totalBars = Math.max(1, sections.reduce((sum, s) => sum + Math.max(1, Number(s.bars || 4)), 0));
  const out: number[] = [];
  for (let i = 0; i < bins; i += 1) {
    const targetBar = (i / bins) * totalBars;
    let acc = 0;
    let sec = sections[sections.length - 1];
    for (const s of sections) {
      const len = Math.max(1, Number(s.bars || 4));
      if (targetBar < acc + len) {
        sec = s;
        break;
      }
      acc += len;
    }
    const baseEnergy = Math.max(0.18, Math.min(0.95, Number(sec.energy ?? 0.55)));
    const noteDensity = Math.min(1, ((sec.melody_notes?.length || 0) + (sec.chords?.length || 0) * 2) / Math.max(8, sec.bars * 6));
    const localPhase = ((targetBar - acc) / Math.max(1, sec.bars)) * Math.PI * 4;
    const ripple = 0.72 + 0.28 * Math.abs(Math.sin(localPhase + i * 0.43));
    const amp = Math.max(0.14, Math.min(1, (baseEnergy * 0.7 + noteDensity * 0.3) * ripple));
    out.push(Number(amp.toFixed(3)));
  }
  return out;
}

export function applySnapshot(snap: SidebarSnapshot) {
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
    state.loopSectionId = null;
    state.activeLine = null;
    state.editingLine = null;
    state.lineRerollOpen = false;
    state.abCompare = null;
  }

  if (ap && Array.isArray(ap.blueprint?.sections)) {
    const stillExists = ap.blueprint.sections.some((s) => s.id === state.selectedSectionId);
    if (!stillExists) {
      const chorus = ap.blueprint.sections.find((s) => String(s.kind).toLowerCase() === 'chorus');
      const withLyrics = ap.blueprint.sections.find((s) => (s.lyrics_lines?.length || 0) > 0);
      state.selectedSectionId = chorus?.id || withLyrics?.id || ap.blueprint.sections[0]?.id || null;
    }
    state.totalSec = Number(ap.blueprint.duration_seconds || 0);
  } else {
    state.selectedSectionId = null;
    state.loopSectionId = null;
    state.activeLine = null;
    state.editingLine = null;
    if (!snap.projects?.length) state.wishOpen = true;
  }

  render();
}

export async function callServer<K extends keyof SidebarToolResults>(
  name: K,
  args: Record<string, unknown> = {},
  busyLabel = ''
): Promise<SidebarToolResults[K] | null> {
  if (busyLabel) {
    state.busyAction = busyLabel;
    render();
  }
  try {
    const res = await app.callServerTool({ name, arguments: args });
    if (res?.isError) {
      const msg = res.content?.map((c) => (c as { text?: string }).text).join(' ') || `工具 ${name} 调用失败`;
      throw new Error(msg);
    }
    return (res?.structuredContent ?? null) as SidebarToolResults[K] | null;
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

export async function handleRefresh(projectId: string | null = null) {
  try {
    const snap = await callServer('musewish_list_projects', projectId ? { projectId } : {}, '刷新工程...');
    if (snap) applySnapshot(snap);
  } catch (err) {
    showToast(`刷新失败：${err.message}`, 'err');
  }
}

export async function handleSelectProject(projectId: string) {
  if (!projectId) return;
  try {
    const snap = await callServer('musewish_get_project_detail', { projectId }, '载入工程...');
    if (snap) applySnapshot(snap);
  } catch (err) {
    showToast(`载入工程失败：${err.message}`, 'err');
  }
}

export function handleApplySampleWish(sample: SampleWishPreset) {
  state.wishText = sample.text;
  state.wishPack = sample.pack;
  state.wishLang = sample.lang;
  state.wishVocal = sample.vocal;
  state.wishMeter = sample.meter;
  state.wishGameLoop = sample.gameLoop;
  render();
}

export async function handleQuickWish() {
  const wishText = state.wishText.trim();
  if (wishText.length < 2) {
    showToast('请先输入一句音乐愿望（至少 2 个字）', 'err');
    return;
  }
  try {
    const payload: Record<string, string | boolean> = {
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

export async function handleRunQa() {
  const pid = state.snapshot?.active_project_id;
  if (!pid) return;
  try {
    const snap = await callServer('musewish_run_qa', { projectId: pid }, '运行适用的 G1–G5 QA 门禁...');
    if (snap) {
      applySnapshot(snap);
      const passed = snap.active_project?.qa_report?.passed;
      const score = snap.active_project?.qa_report?.overall_score;
      showToast(passed ? `适用 QA 门禁通过（${score}/100）` : `QA 检出待优化项（${score}/100）`, passed ? 'ok' : 'err');
    }
  } catch (err) {
    showToast(`QA 执行失败：${err.message}`, 'err');
  }
}

export async function handleRerollTrack(track: string, sectionId: string | null = null) {
  const ap = state.snapshot?.active_project;
  const pid = ap?.project_id;
  if (!pid || !ap?.blueprint) return;
  const beforeBp = cloneBlueprint(getEffectiveBlueprint() || ap.blueprint);
  try {
    const snap = await callServer(
      'musewish_reroll_track',
      { projectId: pid, track, ...(sectionId ? { sectionId } : {}), render: false },
      `重抽 ${track}...`
    );
    if (snap?.active_project?.blueprint) {
      const afterBp = cloneBlueprint(snap.active_project.blueprint);
      state.abCompare = {
        active: true,
        slot: 'B',
        projectId: pid,
        source: 'reroll',
        label: `单轨重抽 · ${track}${sectionId ? ` (${sectionId})` : ''}`,
        sectionId,
        track,
        versionA: beforeBp,
        versionB: afterBp,
      };
      state.lineRerollOpen = false;
      applySnapshot(snap);
      showToast(`已重抽 ${sectionId ? `${sectionId} 的 ` : ''}${track}，可点击 A/B 切换对比试听`);
    }
  } catch (err) {
    showToast(`单轨重抽失败：${err.message}`, 'err');
  }
}

export async function handleToggleLock(sectionId: string, currentLocked: boolean) {
  const pid = state.snapshot?.active_project_id;
  if (!pid) return;
  const expectedRevision = state.snapshot?.active_project?.revision;
  try {
    const args: Record<string, string | number | boolean> = { projectId: pid, sectionId, locked: !currentLocked };
    if (Number.isInteger(expectedRevision) && expectedRevision > 0) {
      args.expectedRevision = expectedRevision;
    }
    const snap = await callServer('musewish_toggle_section_lock', args, '更新段落锁...');
    if (snap) {
      applySnapshot(snap);
      showToast(`${sectionId} 已${!currentLocked ? '锁定保护' : '解锁'}`);
    }
  } catch (err) {
    showToast(`切换锁定失败：${err.message}`, 'err');
  }
}

function updateLivePlaybackDom(beat: number, totalBeats: number, curSec: string, elapsedSec: number, totalSec: number) {
  const tc = document.getElementById('mw-timecode');
  if (tc) {
    tc.textContent = `${formatTimecode(elapsedSec)} / ${formatTimecode(totalSec)}`;
  }
  const pct = Math.min(100, Math.max(0, (beat / Math.max(1, totalBeats)) * 100));
  const playhead = document.getElementById('mw-map-playhead');
  if (playhead) {
    playhead.style.left = `${pct}%`;
    playhead.classList.add('is-active');
  }
  const auxFill = document.getElementById('mw-aux-fill');
  if (auxFill) {
    auxFill.style.width = `${pct}%`;
  }
  const auxTime = document.getElementById('mw-aux-time');
  if (auxTime) {
    auxTime.textContent = `${curSec} · ${formatTimecode(elapsedSec)} / ${formatTimecode(totalSec)}`;
  }
}

export function handlePlaySynth(
  sectionId: string | null = null,
  options: { startSectionId?: string | null; loop?: boolean; forceRestart?: boolean } = {}
) {
  const bp = getEffectiveBlueprint();
  if (!bp) return;

  const targetLoop = Boolean(options.loop);
  if (!options.forceRestart && state.playingMode === 'synth' && state.playingSectionId === sectionId && (!sectionId || Boolean(state.loopSectionId) === targetLoop)) {
    stopAllPlayback();
    render();
    return;
  }

  stopAllPlayback();
  state.playingMode = 'synth';
  state.playingSectionId = sectionId;
  state.activePlaySectionId = sectionId || options.startSectionId || bp.sections?.[0]?.id || null;
  state.activeBeat = 0;

  try {
    synth.play(bp, {
      sectionId,
      startSectionId: options.startSectionId || null,
      loop: targetLoop,
      onTick: ({ beat, totalBeats, sectionId: curSec, elapsedSec, totalSec }) => {
        const secChanged = state.activePlaySectionId !== curSec;
        state.activeBeat = beat;
        state.totalBeats = Math.max(1, totalBeats);
        state.elapsedSec = elapsedSec;
        state.totalSec = totalSec;
        state.activePlaySectionId = curSec;
        updateLivePlaybackDom(beat, state.totalBeats, curSec, elapsedSec, totalSec);
        if (secChanged) {
          document.querySelectorAll('.mw-map-block.is-playing, .mw-section-manuscript.is-playing').forEach((n) => n.classList.remove('is-playing'));
          document.querySelectorAll(`[data-sec-id="${curSec}"]`).forEach((n) => n.classList.add('is-playing'));
        }
      },
      onEnded: () => {
        state.playingMode = null;
        state.playingSectionId = null;
        state.activePlaySectionId = null;
        state.activeBeat = 0;
        state.elapsedSec = 0;
        render();
      },
    });
    render();
  } catch (err) {
    stopAllPlayback();
    showToast(`合成试听失败：${err.message}`, 'err');
  }
}

export function handleTogglePlay() {
  if (state.playingMode === 'synth') {
    stopAllPlayback();
    render();
    return;
  }
  if (state.loopSectionId) {
    handlePlaySynth(state.loopSectionId, { loop: true, forceRestart: true });
    return;
  }
  handlePlaySynth(null, { forceRestart: true });
}

export function handleSelectSection(sectionId: string, opts: { scrollIntoView?: boolean } = {}) {
  state.selectedSectionId = sectionId;
  if (state.loopSectionId && state.loopSectionId !== sectionId) {
    state.loopSectionId = null;
  }
  if (state.playingMode === 'synth') {
    handlePlaySynth(null, { startSectionId: sectionId, loop: false, forceRestart: true });
  } else {
    render();
  }
  if (opts.scrollIntoView) {
    window.setTimeout(() => {
      document.getElementById(`mw-sec-${sectionId}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }, 20);
  }
}

export function handleToggleSectionLoop(sectionId: string) {
  if (!sectionId) return;
  if (state.loopSectionId === sectionId) {
    state.loopSectionId = null;
    if (state.playingMode === 'synth' && state.playingSectionId === sectionId) {
      stopAllPlayback();
    }
    showToast(`已关闭 ${sectionId} 单段循环`);
    render();
    return;
  }
  state.selectedSectionId = sectionId;
  state.loopSectionId = sectionId;
  handlePlaySynth(sectionId, { loop: true, forceRestart: true });
  showToast(`单段循环播放：${sectionId}`);
}

// =========================================================================
// Inline Lyric Editing & A/B Version Audition Comparison
// =========================================================================

export function handleSelectLyricLine(sectionId: string, lineIndex: number) {
  state.selectedSectionId = sectionId;
  if (state.activeLine?.sectionId === sectionId && state.activeLine?.lineIndex === lineIndex && !state.editingLine) {
    state.activeLine = null;
    state.lineRerollOpen = false;
  } else {
    state.activeLine = { sectionId, lineIndex };
    state.lineRerollOpen = false;
    if (state.editingLine && (state.editingLine.sectionId !== sectionId || state.editingLine.lineIndex !== lineIndex)) {
      state.editingLine = null;
    }
  }
  render();
}

export function handleStartInlineEdit(sectionId: string, lineIndex: number) {
  const bp = getEffectiveBlueprint();
  const sec = bp?.sections?.find((s) => s.id === sectionId);
  const currentText = sec?.lyrics_lines?.[lineIndex] ?? '';
  state.selectedSectionId = sectionId;
  state.activeLine = { sectionId, lineIndex };
  state.editingLine = { sectionId, lineIndex, text: currentText };
  state.lineRerollOpen = false;
  render();
}

export function handleCancelInlineEdit() {
  state.editingLine = null;
  render();
}

export function handlePreviewLyricEdit() {
  const ap = state.snapshot?.active_project;
  const edit = state.editingLine;
  if (!ap?.blueprint || !edit) return;
  const trimmed = edit.text.trim();
  if (!trimmed) {
    showToast('歌词不能为空', 'err');
    return;
  }

  const baseA =
    state.abCompare?.active && state.abCompare.projectId === ap.project_id
      ? cloneBlueprint(state.abCompare.versionA)
      : cloneBlueprint(ap.blueprint);
  const nextB = cloneBlueprint(getEffectiveBlueprint() || ap.blueprint);
  const targetSec = nextB.sections.find((s) => s.id === edit.sectionId);
  if (!targetSec || !Array.isArray(targetSec.lyrics_lines)) return;
  targetSec.lyrics_lines[edit.lineIndex] = trimmed;

  state.abCompare = {
    active: true,
    slot: 'B',
    projectId: ap.project_id,
    source: 'lyrics',
    label: `改词预览 · ${targetSec.label} 第 ${edit.lineIndex + 1} 句`,
    sectionId: edit.sectionId,
    track: 'vocal',
    versionA: baseA,
    versionB: nextB,
  };
  state.editingLine = null;
  render();
  showToast('已生成 B（新版）草稿，可随时切换 A/B 试听对比，点击「采用此版」确认');
}

export function handleApplyQuickFix(issue: ActionableIssue) {
  const ap = state.snapshot?.active_project;
  const bp = getEffectiveBlueprint();
  if (!ap?.blueprint || !bp || !issue.sectionId) return;
  const sec = bp.sections.find((s) => s.id === issue.sectionId);
  if (!sec) return;
  const lineIdx = issue.lineIndex ?? 0;

  if (issue.candidate && issue.badText && sec.lyrics_lines?.[lineIdx]?.includes(issue.badText)) {
    const baseA =
      state.abCompare?.active && state.abCompare.projectId === ap.project_id
        ? cloneBlueprint(state.abCompare.versionA)
        : cloneBlueprint(ap.blueprint);
    const nextB = cloneBlueprint(bp);
    const targetSec = nextB.sections.find((s) => s.id === issue.sectionId);
    if (targetSec?.lyrics_lines?.[lineIdx]) {
      targetSec.lyrics_lines[lineIdx] = targetSec.lyrics_lines[lineIdx].replace(issue.badText, issue.candidate);
      state.abCompare = {
        active: true,
        slot: 'B',
        projectId: ap.project_id,
        source: 'fix',
        label: `QA 建议试改 · ${sec.label} 第 ${lineIdx + 1} 句（「${issue.badText}」→「${issue.candidate}」）`,
        sectionId: issue.sectionId,
        track: 'vocal',
        versionA: baseA,
        versionB: nextB,
      };
      state.selectedSectionId = issue.sectionId;
      state.activeLine = { sectionId: issue.sectionId, lineIndex: lineIdx };
      render();
      showToast(`已将「${issue.badText}」试改为「${issue.candidate}」（B 版），请试听对比后决定采用`);
      return;
    }
  }

  // Fallback: locate & open inline editor directly on that line
  handleLocateIssue(issue, true);
}

export function handleLocateIssue(issue: ActionableIssue, openEditor = false) {
  if (!issue.sectionId) return;
  state.selectedSectionId = issue.sectionId;
  const idx = issue.lineIndex ?? 0;
  state.activeLine = { sectionId: issue.sectionId, lineIndex: idx };
  if (openEditor) {
    handleStartInlineEdit(issue.sectionId, idx);
  } else {
    render();
  }
  window.setTimeout(() => {
    const lineNode = document.getElementById(`mw-line-${issue.sectionId}-${idx}`);
    (lineNode || document.getElementById(`mw-sec-${issue.sectionId}`))?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, 30);
}

export function handleSwitchAbSlot(slot: 'A' | 'B') {
  if (!state.abCompare?.active || state.abCompare.slot === slot) return;
  state.abCompare.slot = slot;
  if (state.playingMode === 'synth') {
    const playSec = state.playingSectionId;
    const isLoop = Boolean(state.loopSectionId && playSec === state.loopSectionId);
    handlePlaySynth(playSec, { loop: isLoop, forceRestart: true });
  } else {
    render();
  }
}

export async function handleAdoptAbVersion() {
  const ab = state.abCompare;
  const ap = state.snapshot?.active_project;
  if (!ab?.active || !ap) return;

  const chosenBp = ab.slot === 'A' ? ab.versionA : ab.versionB;
  if (ab.slot === 'A' && (ab.source === 'lyrics' || ab.source === 'fix')) {
    state.abCompare = null;
    render();
    showToast('已保留旧版（A），已放弃未落盘草稿');
    return;
  }

  ap.blueprint = cloneBlueprint(chosenBp);
  state.abCompare = null;

  if (ab.source === 'reroll') {
    render();
    if (ab.slot === 'B') {
      showToast(`已采用新版（B · ${ab.label}）`);
    } else {
      const prompt = `请将工程 \`${ap.project_id}\` 的段落 \`${ab.sectionId || '全曲'}\` ${ab.track || ''} 声部恢复到重抽前（A 版）设定并重新渲染。`;
      await dispatchOrCopyPrompt(prompt, '已在试听台切回 A 版；已向制作人发送恢复指令', '已在试听台切回 A 版；已复制恢复指令到剪贴板');
    }
    return;
  }

  // Lyrics / QA fix adoption: dispatch exact rewish command/prompt to persist on disk
  const sec = ab.sectionId ? chosenBp.sections.find((s) => s.id === ab.sectionId) : null;
  if (sec) {
    const joined = (sec.lyrics_lines || []).join(' | ');
    const prompt = [
      `请将工程 \`${ap.project_id}\`（《${chosenBp.title}》）段落 \`${sec.id}\`（${sec.label}）的歌词更新为以下采用版（B 版）并重新运行适用 QA 门禁：`,
      `- **新歌词**：\`${joined}\``,
      `- **推荐命令**：\`python -B studio_cli.py rewish ${ap.project_id} --section ${sec.id} --instruction "采用制作人审阅台定稿歌词" --lyrics "${joined.replace(/"/g, '\\"')}" --render\``,
    ].join('\n');
    render();
    await dispatchOrCopyPrompt(prompt, '已采用新版歌词并发送给制作人落盘', '已采用新版歌词，并已复制落盘指令到剪贴板');
  } else {
    render();
    showToast('已采用当前版本');
  }
}

export function handleDiscardAbCompare() {
  state.abCompare = null;
  render();
  showToast('已退出 A/B 对比模式');
}

// =========================================================================
// Audio WAV Preview & Host Messaging
// =========================================================================

export async function handleLoadWavPreview() {
  const pid = state.snapshot?.active_project_id;
  if (!pid) return;
  stopAllPlayback();
  try {
    const res = await callServer('musewish_get_audio_snippet', { projectId: pid, maxSeconds: 14 }, '载入渲染 WAV...');
    if (!res?.available || !res?.data_uri) {
      showToast('尚未渲染 master.wav，可先点击 QA 抽屉「复跑 QA」或直接用 WebAudio 试听', 'err');
      return;
    }
    state.wavDataUri = res.data_uri;
    state.wavProjectId = pid;
    state.wavDurationSec = res.duration_sec;
    state.wavTotalSec = res.total_duration_sec;
    state.playingMode = 'wav';
    render();
    window.setTimeout(() => {
      const audio = document.getElementById('mw-wav-audio') as HTMLAudioElement | null;
      if (audio) {
        wavAudioEl = audio;
        audio.play().catch(() => {});
      }
    }, 30);
  } catch (err) {
    showToast(`载入 WAV 失败：${err.message}`, 'err');
  }
}

async function dispatchOrCopyPrompt(promptText: string, sentMsg: string, copiedMsg: string) {
  if (state.hostCaps?.message) {
    try {
      await app.sendMessage({
        role: 'user',
        content: [{ type: 'text', text: promptText }],
      });
      showToast(sentMsg);
      return;
    } catch (err) {
      showToast(`发送消息失败：${err.message}`, 'err');
      return;
    }
  }
  try {
    await navigator.clipboard.writeText(promptText);
    showToast(copiedMsg);
  } catch {
    showToast('当前为全局视图，请复制或在对话侧栏中使用定向精修发送功能', 'err');
  }
}

export function buildSectionRefinePrompt(
  ap: SidebarProject,
  sec: SidebarSection,
  customInstruction: string,
  focusLineIndex: number | null = null
) {
  const bp = getEffectiveBlueprint() || ap.blueprint;
  const chordsStr = (sec.chords || []).map((c) => c.symbol).filter(Boolean).join(' -> ') || '未指定';
  const lyricsStr = (sec.lyrics_lines || []).join(' / ') || '（纯器乐段）';
  const lineFocus =
    focusLineIndex !== null && sec.lyrics_lines?.[focusLineIndex]
      ? `\n- **聚焦句（第 ${focusLineIndex + 1} 句）**：「${sec.lyrics_lines[focusLineIndex]}」`
      : '';
  const inst = customInstruction.trim() || '优化本段旋律张力、和声色彩与三语词曲咬合，消除任何倒字或套话';
  return [
    `请使用 muse-wish 制作人技能定向精修共享工程 \`${ap.project_id}\`（《${bp.title}》）的段落 \`${sec.id}\`（${sec.label}，${sec.bars} 小节，语种=${bp.language_mode}）：`,
    `- **精修目标**：${inst}${lineFocus}`,
    `- **当前和弦**：${chordsStr}`,
    `- **当前歌词**：${lyricsStr}`,
    `- **当前防倒字状态**：本段冲突音节=${sec.prosody_conflict_count}，全曲咬合分=${ap.prosody_overview?.prosody_score ?? '未测'}`,
    sec.locked
      ? `- 注意：该段落当前处于 locked 锁定状态，请先提示或按我的明确要求解锁后再改写。`
      : `- 请仅针对 \`${sec.id}\` 执行 \`studio_cli.py rewish\`（必要时附带去 AI 匠气的新歌词）并重新渲染运行适用的 G1–G5 QA，完成后调用 \`open_musewish_console\` 刷新审阅台供我试听。`,
  ].join('\n');
}

export async function handleSendSectionRefine(sec: SidebarSection, customInstruction?: string, focusLineIndex: number | null = null) {
  const ap = state.snapshot?.active_project;
  if (!ap || !sec) return;
  const promptText = buildSectionRefinePrompt(ap, sec, customInstruction ?? state.refineInstruction, focusLineIndex);
  if (customInstruction === undefined) state.refineInstruction = '';
  await dispatchOrCopyPrompt(
    promptText,
    `已将段落 ${sec.id}${focusLineIndex !== null ? ` 第 ${focusLineIndex + 1} 句` : ''} 精修指令发给制作人`,
    '当前为全局视图（无关联对话），已复制精准精修指令到剪贴板'
  );
}

export async function handleSendIssueFix(issue: ActionableIssue) {
  const ap = state.snapshot?.active_project;
  const bp = getEffectiveBlueprint();
  if (!ap || !bp) return;
  const sec = issue.sectionId ? bp.sections.find((s) => s.id === issue.sectionId) : bp.sections[0];
  const inst = `精准修复 QA 检出项：${issue.locationText}。建议方向：${issue.suggestionText}`;
  if (sec) {
    await handleSendSectionRefine(sec, inst, issue.lineIndex);
  } else {
    await dispatchOrCopyPrompt(inst, '已将 QA 修复指令发给制作人', '已复制 QA 修复指令到剪贴板');
  }
}

export async function handleAttachSectionContext(sec: SidebarSection) {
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

export async function handleLaunchFullscreenStudio() {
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
      showToast(res.started ? '已自动拉起并在浏览器打开全屏 Web DAW' : '正在浏览器打开全屏 Web DAW');
    } else {
      try {
        await navigator.clipboard.writeText(targetUrl);
        showToast(`全屏 Web DAW 已在线，已复制地址：${targetUrl}`);
      } catch {
        showToast(`全屏 Web DAW 已在线：${targetUrl}`);
      }
    }
    render();
  } catch (err) {
    showToast(`唤起全屏工作台失败：${err.message}`, 'err');
  }
}

export async function handleOpenProjectJsonTab() {
  const uri = state.snapshot?.active_project?.project_file_uri;
  if (!uri) return;
  try {
    const resultSchema = z.object({ isError: z.boolean().optional() }).passthrough();
    const hostPane = app as unknown as {
      request(
        request: { method: 'com.google.antigravity/toggle-aux-pane'; params: { tabType: 'fileView'; uri: string } },
        schema: typeof resultSchema
      ): Promise<z.infer<typeof resultSchema>>;
    };
    const res = await hostPane.request(
      {
        method: 'com.google.antigravity/toggle-aux-pane',
        params: { tabType: 'fileView', uri },
      },
      resultSchema
    );
    if (res?.isError) {
      showToast('当前视图不支持侧栏文件标签，可在工作区直接查看 project.json', 'err');
    }
  } catch {
    showToast('宿主未启用侧栏文件视图扩展', 'err');
  }
}
