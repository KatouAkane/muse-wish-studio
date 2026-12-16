import { App } from '@modelcontextprotocol/ext-apps';
import { z } from 'zod';
import { synth } from './synth.js';
import type { SidebarProject, SidebarSection, SidebarSnapshot, SidebarToolResults } from './contracts.js';

export const app = new App({ name: '音愿迷你调音台', version: '5.0.0' }, {});

export const QUICK_REFINE_PRESETS = [
  '把此段副歌做得更燃并加入爵士七九替代和弦',
  '修复此段歌词倒字与节奏重音冲突，保留情绪原意',
  '换用更具体日常的生活物件意象，彻底去除套话感',
  '精简歌词留白并拉大旋律动态起伏',
];

export const LANG_LABELS: Record<string, string> = {
  zh: '中文 · 四声防倒字',
  ja: '日语 · Mora 对拍',
  en: '英语 · 重音对齐',
  zh_en: '中英双语混唱',
  ja_en: '日英双语混唱',
};

export const state = {
  snapshot: null as SidebarSnapshot | null,
  loading: true,
  busyAction: '',
  error: null as string | null,
  toast: null as string | null,
  toastType: 'ok' as 'ok' | 'err',
  hostCaps: {} as ReturnType<App['getHostCapabilities']>,
  selectedSectionId: null as string | null,
  refineInstruction: '',
  wishOpen: false,
  wishText: '',
  wishPack: '',
  wishLang: 'zh',
  wishMeter: '4/4',
  wishVocal: 'female',
  wishGameLoop: false,
  // Playback state
  playingMode: null as 'synth' | 'wav' | null, // null | 'synth' | 'wav'
  playingSectionId: null as string | null,
  activeBeat: 0,
  totalBeats: 1,
  activePlaySectionId: null as string | null,
  wavDataUri: null as string | null,
  wavProjectId: null as string | null,
  wavDurationSec: 0,
  wavTotalSec: 0,
};

let toastTimer: number | null = null;
let wavAudioEl: HTMLAudioElement | null = null;

// Bound by the single MCP entry point before any callbacks can update the view.
let render: () => void;
export function attachRenderer(callback: () => void): void {
  render = callback;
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

export function scoreTone(score: number | null | undefined, passed: boolean | null = null) {
  if (passed === false) return 'bad';
  if (score === null || score === undefined) return 'warn';
  const n = Number(score);
  if (n >= 85) return 'ok';
  if (n >= 70) return 'warn';
  return 'bad';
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

export async function callServer<K extends keyof SidebarToolResults>(name: K, args: Record<string, unknown> = {}, busyLabel = ''): Promise<SidebarToolResults[K] | null> {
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

export async function handleSelectProject(projectId: string) {
  if (!projectId) return;
  try {
    const snap = await callServer('musewish_get_project_detail', { projectId }, '载入工程...');
    if (snap) applySnapshot(snap);
  } catch (err) {
    showToast(`载入工程失败：${err.message}`, 'err');
  }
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

export async function handleToggleLock(sectionId: string, currentLocked: boolean) {
  const pid = state.snapshot?.active_project_id;
  if (!pid) return;
  const expectedRevision = state.snapshot?.active_project?.revision;
  try {
    const args: Record<string, string | number | boolean> = { projectId: pid, sectionId, locked: !currentLocked };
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

export function handlePlaySynth(sectionId: string | null = null) {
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

export async function handleLoadWavPreview() {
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

function buildSectionRefinePrompt(ap: SidebarProject, sec: SidebarSection, customInstruction: string) {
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
    sec.locked ? `- 注意：该段落当前处于 locked 锁定状态，请先提示或按我的明确要求解锁后再改写。` : `- 请仅针对 \`${sec.id}\` 执行 \`studio_cli.py rewish\`（必要时附带去 AI 匠气的新歌词）并重新渲染运行适用的 G1–G5 QA，完成后调用 \`open_musewish_console\` 刷新侧栏供我试听。`,
  ].join('\n');
}

export async function handleSendSectionRefine(sec: SidebarSection) {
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

export async function handleOpenProjectJsonTab() {
  const uri = state.snapshot?.active_project?.project_file_uri;
  if (!uri) return;
  try {
    // Preserve the existing vendor extension without widening the SDK's standard request surface.
    const resultSchema = z.object({ isError: z.boolean().optional() }).passthrough();
    const hostPane = app as unknown as {
      request(
        request: { method: 'com.google.antigravity/toggle-aux-pane'; params: { tabType: 'fileView'; uri: string } },
        schema: typeof resultSchema,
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
