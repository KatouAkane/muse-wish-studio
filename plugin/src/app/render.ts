import { synth } from './synth.js';
import type {
  ProsodyOverview,
  SidebarBlueprint,
  SidebarLyricToken,
  SidebarPack,
  SidebarProject,
  SidebarSection,
  SidebarTrack,
} from './contracts.js';
import {
  applySnapshot,
  buildActionableIssues,
  callServer,
  clampMixerWidth,
  computeSongWaveform,
  formatTimecode,
  getEffectiveBlueprint,
  getQaDrawerOpen,
  getShowAnnotations,
  handleAdoptAbVersion,
  handleApplyQuickFix,
  handleApplySampleWish,
  handleAttachSectionContext,
  handleCancelInlineEdit,
  handleDiscardAbCompare,
  handleLaunchFullscreenStudio,
  handleLoadWavPreview,
  handleLocateIssue,
  handleOpenProjectJsonTab,
  handlePlaySynth,
  handlePreviewLyricEdit,
  handleQuickWish,
  handleRefresh,
  handleRerollTrack,
  handleRunQa,
  handleSelectLyricLine,
  handleSelectProject,
  handleSelectSection,
  handleSendIssueFix,
  handleSendSectionRefine,
  handleStartInlineEdit,
  handleSwitchAbSlot,
  handleToggleLock,
  handleTogglePlay,
  handleToggleSectionLoop,
  isAuxMode,
  LANG_LABELS,
  matchLineTokens,
  QUICK_REFINE_PRESETS,
  SAMPLE_WISHES,
  scoreTone,
  setLyricsScope,
  setMixerWidth,
  showToast,
  state,
  toggleAnnotations,
  toggleMixerCollapsed,
  toggleQaDrawer,
} from './controller.js';

const root = document.getElementById('app')!;

type Child = Node | string | number | false | null | undefined;
type ViewEvent<T extends HTMLElement> = Event & { target: T; currentTarget: T };
type Attributes<T extends HTMLElement> = Record<string, unknown> & {
  onClick?: (event: ViewEvent<T>) => unknown;
  onDblClick?: (event: ViewEvent<T>) => unknown;
  onInput?: (event: ViewEvent<T>) => unknown;
  onChange?: (event: ViewEvent<T>) => unknown;
  onKeyDown?: (event: KeyboardEvent & { target: T; currentTarget: T }) => unknown;
  onPointerDown?: (event: PointerEvent & { target: T; currentTarget: T }) => unknown;
};

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Attributes<HTMLElementTagNameMap[K]> | null = null,
  ...children: (Child | Child[])[]
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'className') node.className = v as string;
      else if (k === 'style' && typeof v === 'object') Object.assign(node.style, v);
      else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v as EventListener);
      else if (k === 'checked') (node as HTMLInputElement).checked = Boolean(v);
      else if (k === 'value') (node as HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement).value = String(v);
      else if (k === 'disabled') (node as HTMLButtonElement).disabled = Boolean(v);
      else node.setAttribute(k, String(v));
    }
  }
  for (const ch of children.flat()) {
    if (ch === undefined || ch === null || ch === false) continue;
    node.appendChild(typeof ch === 'string' || typeof ch === 'number' ? document.createTextNode(String(ch)) : ch);
  }
  return node;
}

type GlyphName =
  | 'wave'
  | 'chip'
  | 'retry'
  | 'play'
  | 'stop'
  | 'loop'
  | 'sliders'
  | 'lock'
  | 'unlock'
  | 'spark'
  | 'edit'
  | 'external'
  | 'refresh'
  | 'close'
  | 'check'
  | 'plus'
  | 'chevronRight'
  | 'chevronLeft';

function glyph(name: GlyphName) {
  const paths: Record<GlyphName, string> = {
    wave: 'M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4',
    chip: 'M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3M9 19v3m6-3v3',
    retry: 'M20 10a8 8 0 1 0 0 5M20 4v6h-6',
    play: 'M6 4v16l14-8Z',
    stop: 'M5 5h14v14H5Z',
    loop: 'M17 2l4 4-4 4M3 11V9a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v2a4 4 0 0 1-4 4H3',
    sliders: 'M4 21v-7m0-4V3m8 18v-9m0-4V3m8 18v-5m0-4V3M2 14h4m4-6h4m4 8h4',
    lock: 'M6 11h12v9H6ZM8 11V7a4 4 0 0 1 8 0v4',
    unlock: 'M6 11h12v9H6ZM8 11V7a4 4 0 0 1 7.6-1.7',
    spark: 'M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9Z',
    edit: 'M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z',
    external: 'M14 4h6v6M10 14L20 4M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5',
    refresh: 'M21 12a9 9 0 1 1-2.6-6.3L21 8m0-5v5h-5',
    close: 'M6 6l12 12M18 6L6 18',
    check: 'M5 13l4 4L19 7',
    plus: 'M12 5v14M5 12h14',
    chevronRight: 'M9 6l6 6-6 6',
    chevronLeft: 'M15 6l-6 6 6 6',
  };
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const path = document.createElementNS(svg.namespaceURI, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', paths[name]);
  svg.appendChild(path);
  return svg;
}

function getGateLampEntries(ap: SidebarProject) {
  const gates = ap.qa_report?.gates || {};
  const list = [
    { id: 'G1', fullKey: 'G1_true_peak', label: 'G1 防破音（真峰值）', g: gates.G1_true_peak },
    { id: 'G2', fullKey: 'G2_loudness_dynamics', label: 'G2 音量平稳（响度与动态）', g: gates.G2_loudness_dynamics },
    { id: 'G3', fullKey: 'G3_harmonic_alignment', label: 'G3 和声贴合（强拍对齐）', g: gates.G3_harmonic_alignment },
    { id: 'G4', fullKey: 'G4_prosody_and_cliche', label: 'G4 咬字防倒字与去套话', g: gates.G4_prosody_and_cliche },
  ];
  if (gates.G5_acoustic_clarity) {
    list.push({ id: 'G5', fullKey: 'G5_acoustic_clarity', label: 'G5 人声清晰度与音准', g: gates.G5_acoustic_clarity });
  }
  return list;
}

function renderQaLamps(ap: SidebarProject, bp: SidebarBlueprint) {
  const lamps = getGateLampEntries(ap);
  const issuesCount = buildActionableIssues(ap, bp).length;
  const drawerOpen = getQaDrawerOpen();

  return el(
    'div',
    { className: 'mw-qa-lamps', role: 'group', 'aria-label': 'QA 门禁状态灯' },
    lamps.map((item) => {
      const tone = item.g ? scoreTone(item.g.score, item.g.passed) : '';
      const isFocused = drawerOpen && state.focusedGateKey === item.id;
      const tip = item.g
        ? `${item.label}：${Number(item.g.score ?? 0).toFixed(0)} 分（点击展开详情）`
        : `${item.label}：尚未跑 QA（点击展开）`;
      return el(
        'button',
        {
          type: 'button',
          className: `mw-qa-lamp ${tone} ${isFocused ? 'is-open' : ''}`.trim(),
          title: tip,
          'aria-expanded': String(drawerOpen),
          'data-gate-lamp': item.id,
          onClick: () => toggleQaDrawer(item.id),
        },
        el('span', { className: 'mw-lamp-dot' }),
        item.id
      );
    }),
    issuesCount > 0 &&
      el(
        'button',
        {
          type: 'button',
          className: 'mw-qa-lamp bad',
          title: `检出 ${issuesCount} 项待修复，点击展开修复面板`,
          onClick: () => toggleQaDrawer('G4'),
        },
        el('span', { className: 'mw-qa-lamp-count' }, `${issuesCount} 项`)
      )
  );
}

function renderQaDrawer(ap: SidebarProject, bp: SidebarBlueprint) {
  const qa = ap.qa_report;
  const p: ProsodyOverview = ap.prosody_overview || {};
  const lamps = getGateLampEntries(ap);
  const hasG5 = Boolean(qa?.gates?.G5_acoustic_clarity);
  const issues = buildActionableIssues(ap, bp);
  const canMessage = Boolean(state.hostCaps?.message);

  const overallTone = qa ? scoreTone(qa.overall_score, qa.passed) : 'warn';
  const prosodyTone = scoreTone(p.prosody_score, p.passed);
  const linterTone = (p.banned_p0_count || 0) > 0 ? 'bad' : scoreTone(p.linter_score ?? 100);

  return el(
    'section',
    { className: 'mw-qa-drawer', id: 'mw-qa-drawer', 'aria-label': 'QA 门禁与修复抽屉' },
    el(
      'div',
      { className: 'mw-drawer-head' },
      el(
        'div',
        { className: 'mw-drawer-title' },
        'QA 门禁质检与就地修复',
        qa && el('span', { className: `mw-pill ${overallTone}` }, qa.passed ? `PASS · ${qa.overall_score}/100` : `待优化 · ${qa.overall_score}/100`)
      ),
      el(
        'div',
        { style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },
        el(
          'button',
          {
            type: 'button',
            className: 'mw-btn mw-btn-sm mw-btn-accent',
            disabled: Boolean(state.busyAction),
            onClick: handleRunQa,
          },
          glyph('refresh'),
          qa ? '复跑 QA' : '渲染并跑 QA'
        ),
        el(
          'button',
          {
            type: 'button',
            className: 'mw-btn mw-btn-sm mw-btn-ghost',
            'aria-label': '收起 QA 抽屉',
            onClick: () => toggleQaDrawer(null),
          },
          glyph('close'),
          '收起'
        )
      )
    ),
    el(
      'div',
      { className: 'mw-qa-kpi-strip' },
      el(
        'div',
        { className: 'mw-kpi' },
        el('span', { className: 'mw-kpi-label' }, '三语防倒字分'),
        el('span', { className: `mw-kpi-val ${prosodyTone}` }, p.prosody_score !== null && p.prosody_score !== undefined ? `${p.prosody_score}` : '—'),
        el('span', { className: 'mw-kpi-sub' }, `冲突音节 ${p.conflict_count ?? 0} · ${LANG_LABELS[p.mode || 'zh'] || p.mode || 'zh'}`)
      ),
      el(
        'div',
        { className: 'mw-kpi' },
        el('span', { className: 'mw-kpi-label' }, '去 AI 匠气词检'),
        el('span', { className: `mw-kpi-val ${linterTone}` }, p.linter_score !== null && p.linter_score !== undefined ? `${p.linter_score}` : p.banned_p0_count === 0 ? '100' : '—'),
        el('span', { className: 'mw-kpi-sub' }, (p.banned_p0_count || 0) > 0 ? `命中 ${p.banned_p0_count} 个 P0 禁词` : '零 P0 禁词命中')
      ),
      el(
        'div',
        { className: 'mw-kpi' },
        el('span', { className: 'mw-kpi-label' }, '适用 QA 综合分'),
        el('span', { className: `mw-kpi-val ${overallTone}` }, qa ? `${qa.overall_score}` : '待测'),
        el('span', { className: 'mw-kpi-sub' }, qa ? (qa.passed ? '已评估门禁全部通过' : '存在待修复门禁项') : '点击右上角运行审计')
      )
    ),
    qa &&
      el(
        'div',
        { className: `mw-gate-grid ${hasG5 ? 'has-g5' : ''}`.trim() },
        lamps.map(({ id, label, g }) => {
          const sc = g ? Number(g.score ?? 0) : 0;
          const tone = g ? scoreTone(sc, g.passed) : 'warn';
          const focused = state.focusedGateKey === id;
          return el(
            'div',
            { className: `mw-gate-card ${focused ? 'is-focused' : ''}`.trim(), title: g?.summary || '' },
            el('div', { className: 'mw-gate-top' }, el('span', null, label), el('span', null, g ? `${sc.toFixed(0)}` : '未测')),
            el('div', { className: 'mw-bar-bg' }, el('div', { className: `mw-bar-val ${tone}`, style: { width: `${g ? Math.min(100, Math.max(4, sc)) : 0}%` } }))
          );
        })
      ),
    qa &&
      !hasG5 &&
      el(
        'div',
        { className: 'mw-g5-footnote' },
        el('span', null, 'G5 音准与清晰度：当前为纯白盒/未适用（仅真人实录或人声克隆轨道触发，已自动折叠）'),
        el('span', { className: 'mw-pill' }, '未适用')
      ),
    issues.length > 0
      ? el(
          'div',
          { className: 'mw-issues-list' },
          issues.map((iss) =>
            el(
              'div',
              { className: 'mw-issue-card', 'data-issue-id': iss.id },
              el(
                'div',
                { className: 'mw-issue-main' },
                el('div', { className: 'mw-issue-loc' }, iss.locationText),
                el('div', { className: 'mw-issue-suggest' }, `建议改法：${iss.suggestionText}`)
              ),
              el(
                'div',
                { className: 'mw-issue-actions' },
                iss.sectionId &&
                  el(
                    'button',
                    {
                      type: 'button',
                      className: 'mw-btn mw-btn-xs',
                      onClick: () => handleLocateIssue(iss, false),
                    },
                    '定位句'
                  ),
                iss.sectionId &&
                  el(
                    'button',
                    {
                      type: 'button',
                      className: 'mw-btn mw-btn-xs mw-btn-accent',
                      onClick: () => handleApplyQuickFix(iss),
                    },
                    iss.candidate ? `一键试改「${iss.candidate}」` : '原位改词'
                  ),
                el(
                  'button',
                  {
                    type: 'button',
                    className: 'mw-btn mw-btn-xs mw-btn-primary',
                    onClick: () => handleSendIssueFix(iss),
                  },
                  canMessage ? '发给制作人修复' : '复制修复指令'
                )
              )
            )
          )
        )
      : el(
          'div',
          { className: 'mw-g5-footnote' },
          el('span', null, '当前未检出歌词倒字或 P0 禁词冲突。'),
          el('span', { className: 'mw-pill ok' }, '词曲洁净')
        )
  );
}

function renderUtilityBar(ap: SidebarProject, tier: number) {
  const labels: Record<string, string> = {
    symbolic_whitebox: '白盒真采样',
    cosyvoice_2: 'CosyVoice 2',
    openvoice_v2: 'OpenVoice V2',
    ace_step_1_5: 'ACE-Step 1.5',
    remote_gpu: '远程 Colab GPU · ACE',
    remote_cosyvoice_2: '远程 Colab · CosyVoice',
    remote_openvoice_v2: '远程 Colab · OpenVoice',
  };
  return el(
    'div',
    { className: 'mw-utility-bar', id: 'mw-utility-bar' },
    el(
      'div',
      { style: { display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' } },
      el('span', { className: 'mw-pill ok' }, `AI 模型显存 · Tier ${tier}`),
      el(
        'select',
        {
          id: 'mw-engine-select',
          name: 'engine_mode',
          className: 'mw-select',
          'aria-label': '渲染引擎',
          disabled: Boolean(state.busyAction),
          onChange: async (e) => {
            try {
              const next = await callServer(
                'musewish_set_engine',
                { projectId: ap.project_id, engine: e?.target?.value, expectedRevision: ap.revision },
                '切换引擎...'
              );
              if (next) applySnapshot(next);
            } catch (err) {
              showToast(err.message, 'err');
              render();
            }
          },
        },
        Object.entries(labels).map(([value, label]) => el('option', { value, ...(value === ap.engine_mode ? { selected: 'selected' } : {}) }, label))
      )
    ),
    el(
      'div',
      { style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },
      el(
        'button',
        {
          type: 'button',
          className: 'mw-btn mw-btn-sm',
          disabled: Boolean(state.busyAction),
          onClick: async () => {
            try {
              const result = await callServer('musewish_free_vram', {}, '正在释放 AI 模型显存...');
              showToast(result?.evicted_model ? `已卸载 ${result.evicted_model}` : '当前没有驻留模型');
            } catch (err) {
              showToast(err.message, 'err');
            }
          },
        },
        glyph('chip'),
        '释放 AI 模型显存'
      ),
      el(
        'button',
        {
          type: 'button',
          className: 'mw-btn mw-btn-sm',
          title: '在侧栏文件标签中查看 project.json',
          onClick: handleOpenProjectJsonTab,
        },
        'project.json'
      )
    )
  );
}

function renderGlobalTransportBar(ap: SidebarProject | null, bp: SidebarBlueprint | null) {
  const snap = state.snapshot;
  const projects = snap?.projects || [];
  const studioOnline = Boolean(snap?.studio?.online);
  const isPlaying = state.playingMode === 'synth';
  const totalSec = state.totalSec || bp?.duration_seconds || 0;
  const elapsedSec = isPlaying ? state.elapsedSec : 0;
  const selectedSecId = state.selectedSectionId || bp?.sections?.[0]?.id || null;
  const isLooping = Boolean(state.loopSectionId);

  return el(
    'header',
    { className: 'mw-transport-bar', id: 'mw-transport-bar' },
    // Left cluster: brand + project selector + new wish + refresh
    el(
      'div',
      { className: 'mw-tb-left' },
      el('span', { className: 'mw-brand-dot', title: '音愿制作人审阅台 · MuseWish Studio' }, glyph('wave')),
      el(
        'select',
        {
          id: 'mw-project-select',
          name: 'active_project_id',
          className: 'mw-select mw-project-select',
          'aria-label': '切换音乐工程',
          disabled: Boolean(state.busyAction) || !projects.length,
          value: snap?.active_project_id || '',
          onChange: (e) => handleSelectProject(e.target.value),
        },
        projects.length
          ? projects.map((p) =>
              el(
                'option',
                { value: p.project_id, ...(p.project_id === snap?.active_project_id ? { selected: 'selected' } : {}) },
                `《${p.title}》 ${p.bpm}BPM${p.qa_score !== null ? ` · QA${p.qa_score}` : ''}`
              )
            )
          : el('option', { value: '' }, '尚无工程 · 立即许愿开始')
      ),
      el(
        'button',
        {
          type: 'button',
          className: `mw-btn mw-btn-sm ${state.wishOpen ? 'is-active' : ''}`.trim(),
          disabled: Boolean(state.busyAction),
          onClick: () => {
            state.wishOpen = !state.wishOpen;
            render();
          },
        },
        glyph('plus'),
        state.wishOpen ? '收起许愿' : '许愿'
      ),
      el(
        'button',
        {
          type: 'button',
          className: 'mw-btn mw-btn-sm mw-btn-icon',
          title: '刷新共享工程目录',
          'aria-label': '刷新工程',
          disabled: Boolean(state.busyAction),
          onClick: () => handleRefresh(snap?.active_project_id || null),
        },
        glyph('refresh')
      )
    ),
    // Center cluster: Play/Pause (Space) + Loop + Timecode + BPM/Key + WAV
    ap &&
      bp &&
      el(
        'div',
        { className: 'mw-tb-center' },
        el(
          'button',
          {
            type: 'button',
            id: 'mw-play-btn',
            className: 'mw-btn mw-btn-sm mw-btn-primary',
            title: '播放 / 暂停（快捷键 Space）',
            onClick: handleTogglePlay,
          },
          glyph(isPlaying ? 'stop' : 'play'),
          isPlaying ? '暂停' : '播放'
        ),
        selectedSecId &&
          el(
            'button',
            {
              type: 'button',
              id: 'mw-loop-btn',
              className: `mw-btn mw-btn-sm ${isLooping ? 'is-active' : ''}`.trim(),
              title: isLooping ? `正在循环 ${state.loopSectionId}，点击关闭` : `单段循环播放 ${selectedSecId}`,
              'aria-pressed': String(isLooping),
              onClick: () => handleToggleSectionLoop(state.loopSectionId || selectedSecId),
            },
            glyph('loop'),
            isLooping ? `循环 ${state.loopSectionId}` : '单段循环'
          ),
        el('span', { className: 'mw-timecode', id: 'mw-timecode' }, `${formatTimecode(elapsedSec)} / ${formatTimecode(totalSec)}`),
        el('span', { className: 'mw-bpm-badge' }, `${bp.bpm} BPM · ${bp.key_root} ${bp.scale_mode} · ${bp.time_sig}`),
        ap.has_master_wav &&
          el(
            'button',
            {
              type: 'button',
              className: `mw-btn mw-btn-xs ${state.playingMode === 'wav' ? 'is-active' : ''}`.trim(),
              disabled: Boolean(state.busyAction),
              title: '试听已渲染的离线母带 WAV 片段',
              onClick: handleLoadWavPreview,
            },
            'WAV'
          )
      ),
    // Right cluster: QA Gate Lamps + Mixer Toggle + Utility Toggle + Open in DAW
    el(
      'div',
      { className: 'mw-tb-right' },
      ap && bp && renderQaLamps(ap, bp),
      ap &&
        bp &&
        el(
          'button',
          {
            type: 'button',
            id: 'mw-mixer-toggle',
            className: `mw-btn mw-btn-sm ${!state.mixerCollapsed ? 'is-active' : ''}`.trim(),
            title: state.mixerCollapsed ? '展开右侧竖推子混音台' : '收起右侧混音台以扩大歌词阅读区',
            'aria-pressed': String(!state.mixerCollapsed),
            onClick: toggleMixerCollapsed,
          },
          glyph('sliders'),
          '混音台'
        ),
      ap &&
        el(
          'button',
          {
            type: 'button',
            className: `mw-btn mw-btn-sm ${state.utilityOpen ? 'is-active' : ''}`.trim(),
            title: 'AI 模型显存、渲染引擎与 project.json',
            onClick: () => {
              state.utilityOpen = !state.utilityOpen;
              render();
            },
          },
          glyph('chip'),
          '引擎'
        ),
      el(
        'button',
        {
          type: 'button',
          id: 'mw-open-daw-btn',
          className: 'mw-btn mw-btn-sm mw-btn-accent',
          disabled: Boolean(state.busyAction),
          title: '自动检测/拉起 127.0.0.1:8765 并在独立全屏 Web DAW 中精修',
          onClick: handleLaunchFullscreenStudio,
        },
        el('span', { className: `mw-status-dot ${studioOnline ? 'online' : ''}` }),
        '全屏 DAW',
        glyph('external')
      )
    )
  );
}

function renderWaveformSvg(bp: SidebarBlueprint) {
  const bins = computeSongWaveform(bp, 96);
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'mw-wave-svg');
  svg.setAttribute('viewBox', '0 0 960 28');
  svg.setAttribute('preserveAspectRatio', 'none');
  svg.setAttribute('aria-hidden', 'true');
  for (let i = 0; i < bins.length; i += 1) {
    const h = Math.max(3, Math.round(bins[i] * 24));
    const y = Math.round((28 - h) / 2);
    const rect = document.createElementNS(svg.namespaceURI, 'rect');
    rect.setAttribute('x', String(i * 10 + 1));
    rect.setAttribute('y', String(y));
    rect.setAttribute('width', '6');
    rect.setAttribute('height', String(h));
    rect.setAttribute('rx', '1.5');
    rect.setAttribute('fill', 'currentColor');
    rect.setAttribute('fill-opacity', (0.28 + bins[i] * 0.55).toFixed(2));
    svg.appendChild(rect);
  }
  return svg;
}

function renderStructureMap(ap: SidebarProject, bp: SidebarBlueprint) {
  const sections = bp.sections || [];
  const pct =
    state.playingMode === 'synth' ? Math.min(100, Math.max(0, (state.activeBeat / Math.max(1, state.totalBeats)) * 100)) : 0;

  return el(
    'section',
    { className: 'mw-structure-map', id: 'mw-structure-map', 'aria-label': '全曲段落结构地图' },
    el(
      'div',
      { className: 'mw-map-head' },
      el(
        'div',
        { className: 'mw-map-title-group' },
        el('h1', { className: 'mw-song-title' }, bp.title),
        bp.wish_text && el('p', { className: 'mw-wish-quote' }, `“${bp.wish_text}”`)
      ),
      el(
        'div',
        { className: 'mw-map-meta' },
        el('span', { className: 'mw-pill cyan' }, `变体 ${ap.active_variant}`),
        el('span', { className: 'mw-pill' }, bp.genre_pack_id),
        el('span', { className: 'mw-pill' }, `${LANG_LABELS[bp.language_mode] || bp.language_mode} · ${bp.vocal_gender}`),
        el('span', { className: 'mw-pill' }, `${bp.total_bars} 小节`),
        ap.has_bundle_zip && el('span', { className: 'mw-pill ok' }, 'ZIP 就绪')
      )
    ),
    el(
      'div',
      { className: 'mw-map-canvas' },
      el('div', {
        id: 'mw-map-playhead',
        className: `mw-map-playhead ${state.playingMode === 'synth' ? 'is-active' : ''}`.trim(),
        style: { left: `${pct}%` },
      }),
      el(
        'div',
        { className: 'mw-map-blocks' },
        sections.map((sec) => {
          const kindNorm = String(sec.kind || 'verse').toLowerCase().replace(/\s+/g, '_');
          const isSelected = sec.id === state.selectedSectionId;
          const isPlaying = state.playingMode === 'synth' && state.activePlaySectionId === sec.id;
          const isLoop = state.loopSectionId === sec.id;
          return el(
            'button',
            {
              type: 'button',
              className: `mw-map-block ${isSelected ? 'is-selected' : ''} ${isPlaying ? 'is-playing' : ''}`.trim(),
              style: { flex: `${Math.max(1, sec.bars)} 1 0` },
              'data-kind': kindNorm,
              'data-sec-id': sec.id,
              title: `点击跳转 ${sec.label}（${sec.bars} 小节）；双击切换单段循环`,
              onClick: () => handleSelectSection(sec.id, { scrollIntoView: true }),
              onDblClick: () => handleToggleSectionLoop(sec.id),
            },
            el(
              'div',
              { className: 'mw-map-block-top' },
              el('span', { className: 'mw-map-block-name' }, sec.label),
              el(
                'span',
                { className: 'mw-map-block-badges' },
                isLoop && el('span', { className: 'mw-loop-tag' }, 'LOOP'),
                sec.locked && el('span', { className: 'mw-icon', title: '已锁定' }, glyph('lock')),
                sec.prosody_conflict_count > 0 &&
                  el('span', { className: 'mw-conflict-dot', title: `${sec.prosody_conflict_count} 处咬合冲突` }, String(sec.prosody_conflict_count))
              )
            ),
            el(
              'div',
              { className: 'mw-map-block-sub' },
              el('span', null, `${sec.bars} 小节`),
              el('span', null, `E ${Math.round(Number(sec.energy ?? 0.5) * 100)}%`)
            )
          );
        })
      ),
      renderWaveformSvg(bp)
    ),
    state.wavDataUri &&
      state.wavProjectId === ap.project_id &&
      el(
        'div',
        { className: 'mw-wav-strip' },
        el('audio', { id: 'mw-wav-audio', className: 'mw-wav-player', controls: 'true', src: state.wavDataUri }),
        el('span', { className: 'mw-muted' }, `离线母带前 ${state.wavDurationSec}s 预览（全长 ${state.wavTotalSec}s）`)
      )
  );
}

function formatTokenTag(tok: SidebarLyricToken, langMode: string): string {
  const lang = tok.lang || langMode || 'zh';
  if (lang.startsWith('zh')) {
    const t = Number(tok.tone_or_stress || 0);
    const toneName = t >= 1 && t <= 4 ? `${t}声` : '轻';
    return tok.phonetic ? `${tok.phonetic}·${toneName}` : toneName;
  }
  if (lang.startsWith('ja')) {
    return tok.phonetic || (tok.tone_or_stress ? 'H' : 'L');
  }
  const stress = Number(tok.tone_or_stress || 0);
  return stress >= 2 ? '主重音' : stress === 1 ? '次重音' : tok.phonetic || '';
}

function renderAnnotatedLineText(line: string, spans: { start: number; end: number; token: SidebarLyricToken }[], langMode: string, showAllRuby: boolean) {
  if (!spans.length) return [line];
  const nodes: Child[] = [];
  let pos = 0;
  for (const sp of spans) {
    if (sp.start > pos) nodes.push(line.slice(pos, sp.start));
    const slice = line.slice(sp.start, sp.end);
    const bad = sp.token.prosody_ok === false;
    const tag = formatTokenTag(sp.token, langMode);
    if (bad) {
      const tip = sp.token.issue_hint || `检测到防倒字/节拍重音冲突（${tag}）`;
      if (showAllRuby && tag) {
        nodes.push(
          el(
            'span',
            { className: 'mw-token-ruby is-bad', title: tip },
            el('span', { className: 'mw-token-rt' }, tag),
            el('span', { className: 'mw-token-bad' }, slice)
          )
        );
      } else {
        nodes.push(el('span', { className: 'mw-token-bad', title: tip }, slice));
      }
    } else if (showAllRuby && tag) {
      nodes.push(
        el(
          'span',
          { className: 'mw-token-ruby' },
          el('span', { className: 'mw-token-rt' }, tag),
          el('span', null, slice)
        )
      );
    } else {
      nodes.push(slice);
    }
    pos = sp.end;
  }
  if (pos < line.length) nodes.push(line.slice(pos));
  return nodes;
}

function renderAbCompareBar() {
  const ab = state.abCompare;
  if (!ab?.active) return null;
  return el(
    'div',
    { className: 'mw-ab-bar', id: 'mw-ab-bar', role: 'region', 'aria-label': 'A/B 版本试听对比' },
    el(
      'div',
      { className: 'mw-ab-info' },
      el('div', { className: 'mw-ab-title' }, `A/B 版本试听对比 · 当前：${ab.slot === 'A' ? 'A（旧版）' : 'B（新版）'}`),
      el('div', { className: 'mw-ab-sub' }, `${ab.label} · 随时切换试听，点击「采用此版」确认落盘`)
    ),
    el(
      'div',
      { className: 'mw-ab-controls' },
      el(
        'div',
        { className: 'mw-segmented', role: 'group', 'aria-label': '切换 A/B 版本' },
        el(
          'button',
          {
            type: 'button',
            id: 'mw-ab-btn-a',
            className: `mw-seg-btn ${ab.slot === 'A' ? 'is-active' : ''}`.trim(),
            onClick: () => handleSwitchAbSlot('A'),
          },
          'A（旧版）'
        ),
        el(
          'button',
          {
            type: 'button',
            id: 'mw-ab-btn-b',
            className: `mw-seg-btn ${ab.slot === 'B' ? 'is-active' : ''}`.trim(),
            onClick: () => handleSwitchAbSlot('B'),
          },
          'B（新版）'
        )
      ),
      el(
        'button',
        {
          type: 'button',
          id: 'mw-ab-adopt',
          className: 'mw-btn mw-btn-sm mw-btn-primary',
          onClick: handleAdoptAbVersion,
        },
        glyph('check'),
        `采用${ab.slot}版`
      ),
      el(
        'button',
        {
          type: 'button',
          className: 'mw-btn mw-btn-sm mw-btn-ghost',
          onClick: handleDiscardAbCompare,
        },
        '退出'
      )
    )
  );
}

function renderSectionManuscript(ap: SidebarProject, bp: SidebarBlueprint, sec: SidebarSection, showAnnotations: boolean) {
  const isSelected = sec.id === state.selectedSectionId;
  const isPlaying = state.playingMode === 'synth' && state.activePlaySectionId === sec.id;
  const isLoop = state.loopSectionId === sec.id;
  const lines = Array.isArray(sec.lyrics_lines) ? sec.lyrics_lines : [];
  const tokenSpans = matchLineTokens(sec);
  const canMessage = Boolean(state.hostCaps?.message);
  const canUpdateCtx = Boolean(state.hostCaps?.updateModelContext);

  // Compare with other A/B version to highlight changed lines
  const otherBp = state.abCompare?.active ? (state.abCompare.slot === 'A' ? state.abCompare.versionB : state.abCompare.versionA) : null;
  const otherSec = otherBp?.sections?.find((s) => s.id === sec.id) || null;

  return el(
    'article',
    {
      id: `mw-sec-${sec.id}`,
      'data-sec-id': sec.id,
      className: `mw-section-manuscript ${isSelected ? 'is-selected' : ''} ${isPlaying ? 'is-playing' : ''}`.trim(),
    },
    el(
      'div',
      { className: 'mw-ms-head' },
      el(
        'div',
        { className: 'mw-ms-title-row' },
        el('span', { className: 'mw-ms-name' }, `${sec.label}`),
        el('span', { className: 'mw-pill' }, `${sec.id} · ${sec.bars} 小节`),
        sec.prosody_conflict_count > 0 && el('span', { className: 'mw-pill bad' }, `${sec.prosody_conflict_count} 处冲突`),
        sec.locked && el('span', { className: 'mw-pill warn' }, '已锁定')
      ),
      el(
        'div',
        { className: 'mw-ms-actions' },
        el(
          'button',
          {
            type: 'button',
            className: `mw-btn mw-btn-xs ${isLoop ? 'is-active' : ''}`.trim(),
            title: isLoop ? '关闭单段循环' : '循环试听本段',
            onClick: () => handleToggleSectionLoop(sec.id),
          },
          glyph('loop'),
          isLoop ? '循环中' : '循环'
        ),
        el(
          'button',
          {
            type: 'button',
            className: 'mw-btn mw-btn-xs',
            onClick: () => handlePlaySynth(sec.id, { loop: false }),
          },
          glyph(state.playingMode === 'synth' && state.playingSectionId === sec.id && !isLoop ? 'stop' : 'play'),
          state.playingMode === 'synth' && state.playingSectionId === sec.id && !isLoop ? '停止' : '听此段'
        ),
        el(
          'button',
          {
            type: 'button',
            className: 'mw-btn mw-btn-xs',
            disabled: Boolean(state.busyAction),
            onClick: () => handleToggleLock(sec.id, sec.locked),
          },
          glyph(sec.locked ? 'unlock' : 'lock'),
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
              onClick: () => {
                try {
                  synth.triggerChord(ch.midi_voicing || [], 1.1, 86);
                } catch {}
              },
            },
            ch.symbol || 'Chord'
          )
        )
      ),
    lines.length > 0
      ? el(
          'div',
          { className: 'mw-lyrics-list' },
          lines.map((line, idx) => {
            const spans = tokenSpans[idx] || [];
            const badSpans = spans.filter((s) => s.token.prosody_ok === false);
            const isActive = state.activeLine?.sectionId === sec.id && state.activeLine?.lineIndex === idx;
            const isEditing = state.editingLine?.sectionId === sec.id && state.editingLine?.lineIndex === idx;
            const isDiff = Boolean(otherSec && otherSec.lyrics_lines?.[idx] !== line);

            return el(
              'div',
              {
                id: `mw-line-${sec.id}-${idx}`,
                'data-lyric-line': `${sec.id}:${idx}`,
                className: `mw-lyric-line ${isActive ? 'is-active' : ''} ${badSpans.length ? 'has-conflict' : ''} ${isDiff ? 'is-diff' : ''}`.trim(),
                onClick: () => {
                  if (!isEditing) handleSelectLyricLine(sec.id, idx);
                },
              },
              el(
                'div',
                { className: 'mw-lyric-row-main' },
                el(
                  'div',
                  { className: 'mw-lyric-text-wrap' },
                  el('span', { className: 'mw-line-num' }, String(idx + 1).padStart(2, '0')),
                  el('div', { className: 'mw-line-text' }, ...renderAnnotatedLineText(line, spans, bp.language_mode, showAnnotations))
                ),
                (badSpans.length > 0 || isDiff) &&
                  el(
                    'div',
                    { className: 'mw-line-marginalia' },
                    isDiff && el('span', { className: 'mw-pill warn' }, `版本 ${state.abCompare?.slot} 改动`),
                    badSpans.slice(0, 2).map((b) =>
                      el(
                        'span',
                        { className: 'mw-pill bad', title: b.token.issue_hint || '防倒字/节拍冲突' },
                        `「${b.token.text}」${formatTokenTag(b.token, bp.language_mode)} 冲突`
                      )
                    )
                  )
              ),
              isActive &&
                !isEditing &&
                el(
                  'div',
                  {
                    className: 'mw-line-float',
                    id: 'mw-line-float',
                    onClick: (e) => e.stopPropagation(),
                  },
                  el(
                    'div',
                    { className: 'mw-line-float-actions' },
                    el(
                      'button',
                      {
                        type: 'button',
                        className: 'mw-btn mw-btn-xs mw-btn-primary',
                        onClick: () =>
                          handleSendSectionRefine(
                            sec,
                            `请重点再许愿优化第 ${idx + 1} 句「${line}」的词曲咬合、意象画面与旋律张力`,
                            idx
                          ),
                      },
                      glyph('spark'),
                      '再许愿'
                    ),
                    el(
                      'button',
                      {
                        type: 'button',
                        className: `mw-btn mw-btn-xs ${state.lineRerollOpen ? 'is-active' : ''}`.trim(),
                        disabled: Boolean(state.busyAction) || sec.locked,
                        title: sec.locked ? '请先解锁该段落' : '选择声部进行单轨重抽并生成 A/B 对比',
                        onClick: () => {
                          state.lineRerollOpen = !state.lineRerollOpen;
                          render();
                        },
                      },
                      glyph('retry'),
                      '重抽'
                    ),
                    el(
                      'button',
                      {
                        type: 'button',
                        className: 'mw-btn mw-btn-xs mw-btn-accent',
                        onClick: () => handleStartInlineEdit(sec.id, idx),
                      },
                      glyph('edit'),
                      '改词'
                    )
                  ),
                  el('span', { className: 'mw-muted' }, canMessage ? '对话通道已连' : '本地改词 / 复制指令'),
                  state.lineRerollOpen &&
                    el(
                      'div',
                      { style: { width: '100%', display: 'flex', alignItems: 'center', gap: '5px', flexWrap: 'wrap', paddingTop: '4px', borderTop: '1px solid var(--mw-border)' } },
                      el('span', { className: 'mw-muted' }, `重抽 ${sec.label} 声部：`),
                      (bp.tracks_mix || []).map((t) =>
                        el(
                          'button',
                          {
                            type: 'button',
                            className: 'mw-btn mw-btn-xs',
                            disabled: Boolean(state.busyAction),
                            onClick: () => handleRerollTrack(t.name, sec.id),
                          },
                          t.label || t.name
                        )
                      )
                    )
                ),
              isEditing &&
                el(
                  'div',
                  {
                    className: 'mw-inline-editor',
                    id: 'mw-inline-editor',
                    onClick: (e) => e.stopPropagation(),
                  },
                  el('input', {
                    id: `mw-inline-input-${sec.id}-${idx}`,
                    name: 'inline_lyric_text',
                    type: 'text',
                    className: 'mw-input mw-inline-editor-input',
                    'aria-label': `编辑第 ${idx + 1} 句歌词`,
                    value: state.editingLine?.text ?? line,
                    onInput: (e) => {
                      if (state.editingLine) state.editingLine.text = e.target.value;
                    },
                    onKeyDown: (e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handlePreviewLyricEdit();
                      } else if (e.key === 'Escape') {
                        e.preventDefault();
                        handleCancelInlineEdit();
                      }
                    },
                  }),
                  el(
                    'div',
                    { style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '6px', flexWrap: 'wrap' } },
                    el('span', { className: 'mw-muted' }, '生成 B 版草稿后可 A/B 试听对比，确认后再采用'),
                    el(
                      'div',
                      { style: { display: 'flex', gap: '5px' } },
                      el(
                        'button',
                        { type: 'button', className: 'mw-btn mw-btn-xs mw-btn-primary', onClick: handlePreviewLyricEdit },
                        '生成 A/B 对比'
                      ),
                      el(
                        'button',
                        { type: 'button', className: 'mw-btn mw-btn-xs', onClick: handleCancelInlineEdit },
                        '取消'
                      )
                    )
                  )
                )
            );
          })
        )
      : el('div', { className: 'mw-muted', style: { padding: '6px 2px' } }, '器乐段落（无歌词）'),
    isSelected &&
      state.refineDrawerOpen &&
      el(
        'div',
        { className: 'mw-refine-panel' },
        el(
          'div',
          { className: 'mw-drawer-head' },
          el('strong', { style: { fontSize: '12.5px' } }, `段落定向精修：${sec.label} (${sec.id})`),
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
          id: 'mw-refine-instruction',
          name: 'refine_instruction',
          className: 'mw-textarea',
          placeholder: `输入对 ${sec.id} 的定向修改建议...`,
          value: state.refineInstruction,
          onInput: (e) => {
            state.refineInstruction = e.target.value;
          },
        }),
        el(
          'div',
          { style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },
          el(
            'button',
            { type: 'button', className: 'mw-btn mw-btn-sm mw-btn-primary', onClick: () => handleSendSectionRefine(sec) },
            canMessage ? '发给制作人定向精修' : '复制定向精修指令'
          ),
          canUpdateCtx &&
            el(
              'button',
              { type: 'button', className: 'mw-btn mw-btn-sm', onClick: () => handleAttachSectionContext(sec) },
              '附加为对话上下文'
            )
        )
      )
  );
}

function renderLyricsPane(ap: SidebarProject, bp: SidebarBlueprint) {
  const sections = bp.sections || [];
  const showAll = state.lyricsScope === 'all';
  const showAnnotations = getShowAnnotations();
  const visibleSections = showAll ? sections : sections.filter((s) => s.id === state.selectedSectionId);
  const renderedSections = visibleSections.length ? visibleSections : sections.slice(0, 1);

  return el(
    'section',
    { className: 'mw-lyrics-pane', id: 'mw-lyrics-pane', 'aria-label': '歌词阅读与精修主栏' },
    el(
      'div',
      { className: 'mw-lyrics-column' },
      renderAbCompareBar(),
      el(
        'div',
        { className: 'mw-lyrics-head' },
        el(
          'div',
          { className: 'mw-lyrics-head-left' },
          el('span', { className: 'mw-lyrics-head-title' }, '歌词审阅与精修'),
          el('span', { className: 'mw-muted' }, '点击任意一句弹出「再许愿 / 重抽 / 改词」')
        ),
        el(
          'div',
          { className: 'mw-lyrics-head-right' },
          el(
            'div',
            { className: 'mw-segmented', role: 'group', 'aria-label': '歌词显示范围' },
            el(
              'button',
              {
                type: 'button',
                className: `mw-seg-btn ${showAll ? 'is-active' : ''}`.trim(),
                onClick: () => setLyricsScope('all'),
              },
              '全曲分段'
            ),
            el(
              'button',
              {
                type: 'button',
                className: `mw-seg-btn ${!showAll ? 'is-active' : ''}`.trim(),
                onClick: () => setLyricsScope('section'),
              },
              '仅看当前段'
            )
          ),
          el(
            'button',
            {
              type: 'button',
              className: `mw-btn mw-btn-xs ${showAnnotations ? 'is-active' : ''}`.trim(),
              'aria-pressed': String(showAnnotations),
              onClick: toggleAnnotations,
            },
            '声调/Mora 标注'
          ),
          el(
            'button',
            {
              type: 'button',
              className: `mw-btn mw-btn-xs ${state.refineDrawerOpen ? 'is-active' : ''}`.trim(),
              onClick: () => {
                state.refineDrawerOpen = !state.refineDrawerOpen;
                render();
              },
            },
            '段落指令'
          )
        )
      ),
      renderedSections.map((sec) => renderSectionManuscript(ap, bp, sec, showAnnotations))
    )
  );
}

function gainToPercent(db: number): number {
  const clamped = Math.max(-36, Math.min(6, Number(db || 0)));
  return ((clamped + 36) / 42) * 100;
}

function renderVerticalChannelStrip(track: SidebarTrack, index: number) {
  const dbOutput = el('output', { className: 'mw-ch-db' }, `${track.gain_db >= 0 ? '+' : ''}${track.gain_db.toFixed(1)}`);
  const fillEl = el('div', { className: 'mw-fader-fill', style: { height: `${gainToPercent(track.gain_db)}%` } });
  const thumbEl = el('div', { className: 'mw-fader-thumb', style: { bottom: `${gainToPercent(track.gain_db)}%` } });
  const unityBottom = gainToPercent(0);

  const applyGain = (nextDb: number, wellNode: HTMLElement) => {
    const snapped = Math.round(Math.max(-36, Math.min(6, nextDb)) * 10) / 10;
    track.gain_db = snapped;
    const pct = gainToPercent(snapped);
    fillEl.style.height = `${pct}%`;
    thumbEl.style.bottom = `${pct}%`;
    dbOutput.textContent = `${snapped >= 0 ? '+' : ''}${snapped.toFixed(1)}`;
    wellNode.setAttribute('aria-valuenow', String(snapped));
    synth.updateLevels();
  };

  const well = el(
    'div',
    {
      className: 'mw-fader-well',
      role: 'slider',
      tabindex: '0',
      'aria-orientation': 'vertical',
      'aria-valuemin': '-36',
      'aria-valuemax': '6',
      'aria-valuenow': String(track.gain_db),
      'aria-label': `${track.label || track.name} 音量推子 dB`,
      title: '上下拖动调整音量，双击归零 0.0 dB',
      onDblClick: (e) => applyGain(0, e.currentTarget),
      onKeyDown: (e) => {
        if (e.key === 'ArrowUp') {
          e.preventDefault();
          applyGain(track.gain_db + 0.5, e.currentTarget);
        } else if (e.key === 'ArrowDown') {
          e.preventDefault();
          applyGain(track.gain_db - 0.5, e.currentTarget);
        } else if (e.key === 'PageUp') {
          e.preventDefault();
          applyGain(track.gain_db + 3, e.currentTarget);
        } else if (e.key === 'PageDown') {
          e.preventDefault();
          applyGain(track.gain_db - 3, e.currentTarget);
        } else if (e.key === 'Home') {
          e.preventDefault();
          applyGain(6, e.currentTarget);
        } else if (e.key === 'End') {
          e.preventDefault();
          applyGain(-36, e.currentTarget);
        }
      },
      onPointerDown: (e) => {
        const target = e.currentTarget;
        target.setPointerCapture?.(e.pointerId);
        const updateFromY = (clientY: number) => {
          const rect = target.getBoundingClientRect();
          const pad = 8;
          const usable = Math.max(1, rect.height - pad * 2);
          const ratio = 1 - Math.max(0, Math.min(1, (clientY - (rect.top + pad)) / usable));
          applyGain(-36 + ratio * 42, target);
        };
        updateFromY(e.clientY);
        const onMove = (ev: PointerEvent) => updateFromY(ev.clientY);
        const onUp = () => {
          window.removeEventListener('pointermove', onMove);
          window.removeEventListener('pointerup', onUp);
        };
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', onUp);
      },
    },
    el('div', { className: 'mw-fader-unity', style: { bottom: `${unityBottom}%` } }),
    el('div', { className: 'mw-fader-track' }, fillEl),
    thumbEl
  );

  const toggleBtn = (key: 'mute' | 'solo', label: string) =>
    el(
      'button',
      {
        type: 'button',
        className: 'mw-ms-btn',
        'data-role': key,
        'aria-pressed': String(Boolean(track[key])),
        'aria-label': `${track.label || track.name} ${key === 'solo' ? '独奏' : '静音'}`,
        onClick: (e) => {
          track[key] = !track[key];
          e.currentTarget.setAttribute('aria-pressed', String(track[key]));
          synth.updateLevels();
        },
      },
      label
    );

  return el(
    'div',
    { className: 'mw-channel-strip', 'data-track-name': track.name },
    el('span', { className: 'mw-ch-index' }, String(index + 1).padStart(2, '0')),
    el('div', { className: 'mw-ch-name', title: track.label || track.name }, track.label || track.name),
    el('div', { className: 'mw-ch-inst', title: track.instrument || track.role }, track.instrument || track.role || '—'),
    el('div', { className: 'mw-ch-ms' }, toggleBtn('mute', 'M'), toggleBtn('solo', 'S')),
    well,
    dbOutput,
    el(
      'button',
      {
        type: 'button',
        className: 'mw-btn mw-btn-xs mw-ch-reroll',
        title: `单轨重抽 ${track.label || track.name}（自动生成 A/B 对比）`,
        'aria-label': `重抽 ${track.label || track.name}`,
        disabled: Boolean(state.busyAction),
        onClick: () => handleRerollTrack(track.name),
      },
      glyph('retry')
    )
  );
}

function renderVerticalMixer(bp: SidebarBlueprint) {
  const tracks = bp.tracks_mix || [];
  return el(
    'aside',
    {
      className: 'mw-mixer-pane',
      id: 'mw-mixer-pane',
      style: { width: `${state.mixerWidth}px` },
      'aria-label': '竖推子分轨混音台',
    },
    el(
      'div',
      { className: 'mw-mixer-head' },
      el('span', { className: 'mw-mixer-title' }, `分轨混音 · ${tracks.length} 轨`),
      el(
        'button',
        {
          type: 'button',
          className: 'mw-btn mw-btn-xs mw-btn-ghost',
          title: '收起右侧混音台',
          onClick: toggleMixerCollapsed,
        },
        '收起',
        glyph('chevronRight')
      )
    ),
    el('span', { className: 'mw-muted' }, '竖推子实时试听 · 双击归零 · 支持拖拽左侧调宽'),
    el(
      'div',
      { className: 'mw-fader-rack' },
      tracks.map((track, index) => renderVerticalChannelStrip(track, index))
    )
  );
}

function renderSplitter() {
  return el(
    'div',
    {
      className: 'mw-splitter',
      id: 'mw-mixer-splitter',
      role: 'separator',
      'aria-orientation': 'vertical',
      'aria-label': '拖拽调整右侧混音台宽度',
      title: '左右拖拽调整混音台宽度',
      onPointerDown: (e) => {
        e.preventDefault();
        const splitter = e.currentTarget;
        const pane = document.getElementById('mw-mixer-pane');
        if (!pane) return;
        const startX = e.clientX;
        const startWidth = state.mixerWidth;
        splitter.classList.add('is-dragging');
        const onMove = (ev: PointerEvent) => {
          const next = clampMixerWidth(startWidth + (startX - ev.clientX));
          pane.style.width = `${next}px`;
          state.mixerWidth = next;
        };
        const onUp = () => {
          splitter.classList.remove('is-dragging');
          setMixerWidth(state.mixerWidth, false);
          window.removeEventListener('pointermove', onMove);
          window.removeEventListener('pointerup', onUp);
        };
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', onUp);
      },
    },
    el('div', { className: 'mw-splitter-grip' })
  );
}

function renderOnboardingWish(packs: SidebarPack[], hasExistingProjects: boolean) {
  return el(
    'section',
    { className: 'mw-onboarding', id: 'mw-onboarding', 'aria-label': '快速许愿与新手引导' },
    el(
      'div',
      { className: 'mw-drawer-head' },
      el(
        'div',
        null,
        el('h2', { className: 'mw-onboarding-title' }, hasExistingProjects ? '新建音乐愿望 · 短曲草稿' : '欢迎来到音愿制作人审阅台'),
        el(
          'p',
          { className: 'mw-onboarding-sub' },
          hasExistingProjects
            ? '输入具象画面与曲风愿望，0 门槛生成带三语防倒字与 QA 门禁的新工程。'
            : '用一句自然语言描述画面、情绪或曲风，或直接点击下方示例一键填充起步。'
        )
      ),
      hasExistingProjects &&
        el(
          'button',
          {
            type: 'button',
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
      id: 'mw-wish-textarea',
      name: 'wish_text',
      className: 'mw-textarea',
      placeholder: '例：夏夜海风昭和 City Pop，便利店门口半罐温汽水与末班电车扶手，温暖松弛女声...',
      value: state.wishText,
      onInput: (e) => {
        state.wishText = e.target.value;
      },
    }),
    el(
      'div',
      { className: 'mw-sample-grid' },
      SAMPLE_WISHES.map((sample, idx) =>
        el(
          'button',
          {
            type: 'button',
            className: 'mw-sample-btn',
            'data-sample-wish': String(idx),
            onClick: () => handleApplySampleWish(sample),
          },
          el('span', { className: 'mw-sample-tag' }, sample.tag),
          el('span', { className: 'mw-sample-text' }, sample.text)
        )
      )
    ),
    el(
      'div',
      { className: 'mw-form-grid' },
      el(
        'select',
        {
          id: 'mw-wish-pack',
          name: 'wish_pack',
          className: 'mw-select',
          'aria-label': '曲风包',
          value: state.wishPack,
          onChange: (e) => {
            state.wishPack = e.target.value;
          },
        },
        el('option', { value: '' }, '自动匹配曲风包'),
        (packs || []).map((pk) =>
          el('option', { value: pk.id, ...(pk.id === state.wishPack ? { selected: 'selected' } : {}) }, `${pk.name} (${pk.default_bpm} BPM)`)
        )
      ),
      el(
        'select',
        {
          id: 'mw-wish-lang',
          name: 'wish_lang',
          className: 'mw-select',
          'aria-label': '语种与咬合模式',
          value: state.wishLang,
          onChange: (e) => {
            state.wishLang = e.target.value;
          },
        },
        Object.entries(LANG_LABELS).map(([k, lbl]) =>
          el('option', { value: k, ...(k === state.wishLang ? { selected: 'selected' } : {}) }, lbl)
        )
      ),
      el(
        'select',
        {
          id: 'mw-wish-vocal',
          name: 'wish_vocal',
          className: 'mw-select',
          'aria-label': '人声声线',
          value: state.wishVocal,
          onChange: (e) => {
            state.wishVocal = e.target.value;
          },
        },
        el('option', { value: 'female', ...(state.wishVocal === 'female' ? { selected: 'selected' } : {}) }, '女声导唱'),
        el('option', { value: 'male', ...(state.wishVocal === 'male' ? { selected: 'selected' } : {}) }, '男声导唱'),
        el('option', { value: 'instrumental', ...(state.wishVocal === 'instrumental' ? { selected: 'selected' } : {}) }, '纯器乐 / 配乐')
      ),
      el(
        'select',
        {
          id: 'mw-wish-meter',
          name: 'wish_meter',
          className: 'mw-select',
          'aria-label': '拍号',
          value: state.wishMeter,
          onChange: (e) => {
            state.wishMeter = e.target.value;
          },
        },
        ['4/4', '3/4', '6/8'].map((sig) =>
          el('option', { value: sig, ...(sig === state.wishMeter ? { selected: 'selected' } : {}) }, sig)
        )
      )
    ),
    el(
      'div',
      { className: 'mw-wish-footer' },
      el(
        'label',
        { className: 'mw-checkbox-label' },
        el('input', {
          id: 'mw-wish-game-loop',
          name: 'wish_game_loop',
          type: 'checkbox',
          checked: state.wishGameLoop,
          onChange: (e) => {
            state.wishGameLoop = e.target.checked;
          },
        }),
        '游戏过零点无缝循环模式'
      ),
      el(
        'button',
        {
          type: 'button',
          id: 'mw-submit-wish',
          className: 'mw-btn mw-btn-primary',
          disabled: Boolean(state.busyAction),
          onClick: handleQuickWish,
        },
        glyph('spark'),
        state.busyAction ? state.busyAction : '立即许愿成曲并质检'
      )
    )
  );
}

// =========================================================================
// aux_pane (<= 520px) Dedicated Single-Line Flow: 许愿 -> 试听 -> QA 灯 -> 全屏打开
// =========================================================================

function renderAuxPane(shell: HTMLElement) {
  const snap = state.snapshot;
  const ap = snap?.active_project || null;
  const bp = getEffectiveBlueprint();
  const projects = snap?.projects || [];
  const packs = snap?.packs || [];
  const studioOnline = Boolean(snap?.studio?.online);

  shell.appendChild(
    el(
      'header',
      { className: 'mw-aux-header', id: 'mw-aux-header' },
      el(
        'div',
        { className: 'mw-aux-brand' },
        el('span', { className: 'mw-brand-dot' }, glyph('wave')),
        el('span', { className: 'mw-aux-brand-title' }, '音愿迷你调音台')
      ),
      el(
        'div',
        { style: { display: 'flex', alignItems: 'center', gap: '5px' } },
        el(
          'button',
          {
            type: 'button',
            className: `mw-btn mw-btn-xs ${state.wishOpen ? 'is-active' : ''}`.trim(),
            onClick: () => {
              state.wishOpen = !state.wishOpen;
              render();
            },
          },
          glyph('plus'),
          state.wishOpen ? '收起' : '许愿'
        ),
        el(
          'button',
          {
            type: 'button',
            className: 'mw-btn mw-btn-xs mw-btn-accent',
            disabled: Boolean(state.busyAction),
            onClick: handleLaunchFullscreenStudio,
          },
          el('span', { className: `mw-status-dot ${studioOnline ? 'online' : ''}` }),
          '全屏',
          glyph('external')
        )
      )
    )
  );

  // Project Switcher row
  if (projects.length > 0) {
    shell.appendChild(
      el(
        'div',
        { style: { display: 'flex', gap: '5px', alignItems: 'center' } },
        el(
          'select',
          {
            id: 'mw-aux-project-select',
            name: 'aux_project_id',
            className: 'mw-select',
            style: { flex: '1 1 auto', minWidth: '0' },
            'aria-label': '切换音乐工程',
            disabled: Boolean(state.busyAction),
            value: snap?.active_project_id || '',
            onChange: (e) => handleSelectProject(e.target.value),
          },
          projects.map((p) =>
            el(
              'option',
              { value: p.project_id, ...(p.project_id === snap?.active_project_id ? { selected: 'selected' } : {}) },
              `《${p.title}》 · ${p.bpm} BPM`
            )
          )
        ),
        el(
          'button',
          {
            type: 'button',
            className: 'mw-btn mw-btn-xs mw-btn-icon',
            'aria-label': '刷新',
            onClick: () => handleRefresh(snap?.active_project_id || null),
          },
          glyph('refresh')
        )
      )
    );
  }

  if (state.wishOpen || (!state.loading && !ap)) {
    shell.appendChild(renderOnboardingWish(packs, projects.length > 0));
  }

  if (state.loading) {
    shell.appendChild(el('div', { className: 'mw-aux-card mw-empty' }, '正在连接音愿工坊共享工程目录...'));
    return;
  }

  if (ap && bp) {
    const isPlaying = state.playingMode === 'synth';
    const pct = isPlaying ? Math.min(100, Math.max(0, (state.activeBeat / Math.max(1, state.totalBeats)) * 100)) : 0;
    const totalSec = state.totalSec || bp.duration_seconds || 0;
    const selectedSec = bp.sections.find((s) => s.id === state.selectedSectionId) || bp.sections[0] || null;

    // Step 2 in aux flow: Compact Audition Card
    shell.appendChild(
      el(
        'section',
        { className: 'mw-aux-card', id: 'mw-aux-audition' },
        el(
          'div',
          { className: 'mw-drawer-head' },
          el('strong', { style: { fontSize: '14px' } }, bp.title),
          el('span', { className: 'mw-bpm-badge' }, `${bp.bpm} BPM · ${bp.key_root} ${bp.scale_mode}`)
        ),
        el(
          'div',
          { style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },
          el(
            'button',
            { type: 'button', className: 'mw-btn mw-btn-sm mw-btn-primary', onClick: handleTogglePlay },
            glyph(isPlaying ? 'stop' : 'play'),
            isPlaying ? '暂停' : '试听全曲'
          ),
          selectedSec &&
            el(
              'button',
              {
                type: 'button',
                className: `mw-btn mw-btn-sm ${state.loopSectionId === selectedSec.id ? 'is-active' : ''}`.trim(),
                onClick: () => handleToggleSectionLoop(selectedSec.id),
              },
              glyph('loop'),
              state.loopSectionId === selectedSec.id ? '循环中' : '循环此段'
            ),
          ap.has_master_wav &&
            el(
              'button',
              { type: 'button', className: 'mw-btn mw-btn-sm', onClick: handleLoadWavPreview },
              'WAV'
            )
        ),
        el(
          'div',
          { className: 'mw-aux-progress-track' },
          el('div', { id: 'mw-aux-fill', className: 'mw-aux-progress-fill', style: { width: `${pct}%` } })
        ),
        el(
          'div',
          { id: 'mw-aux-time', className: 'mw-muted' },
          isPlaying
            ? `${state.activePlaySectionId || ''} · ${formatTimecode(state.elapsedSec)} / ${formatTimecode(totalSec)}`
            : `全曲 ${bp.total_bars} 小节 · ${formatTimecode(totalSec)}`
        ),
        el(
          'div',
          { className: 'mw-aux-sec-pills' },
          bp.sections.map((s) =>
            el(
              'button',
              {
                type: 'button',
                className: `mw-btn mw-btn-xs ${s.id === state.selectedSectionId ? 'is-active' : ''}`.trim(),
                onClick: () => handleSelectSection(s.id),
              },
              s.label,
              s.prosody_conflict_count > 0 ? ` (${s.prosody_conflict_count})` : ''
            )
          )
        )
      )
    );

    // Step 3 in aux flow: QA Status Lamp Strip + Expandable Drawer
    shell.appendChild(
      el(
        'section',
        { className: 'mw-aux-card', id: 'mw-aux-qa' },
        el(
          'div',
          { className: 'mw-drawer-head' },
          el('strong', { style: { fontSize: '12.5px' } }, 'QA 门禁状态灯'),
          el(
            'button',
            { type: 'button', className: 'mw-btn mw-btn-xs mw-btn-accent', disabled: Boolean(state.busyAction), onClick: handleRunQa },
            '复跑 QA'
          )
        ),
        renderQaLamps(ap, bp)
      )
    );

    if (getQaDrawerOpen()) {
      shell.appendChild(renderQaDrawer(ap, bp));
    }

    // Selected section full lyrics preview (never truncated to 4 lines)
    if (selectedSec) {
      const lines = selectedSec.lyrics_lines || [];
      const spans = matchLineTokens(selectedSec);
      shell.appendChild(
        el(
          'section',
          { className: 'mw-aux-card' },
          el(
            'div',
            { className: 'mw-drawer-head' },
            el('strong', { style: { fontSize: '12.5px' } }, `${selectedSec.label} · 完整歌词`),
            el('span', { className: 'mw-pill' }, `${lines.length} 句`)
          ),
          lines.length > 0
            ? el(
                'div',
                { className: 'mw-lyrics-list' },
                lines.map((line, i) =>
                  el(
                    'div',
                    { className: 'mw-lyric-row-main', style: { padding: '2px 0' } },
                    el(
                      'div',
                      { className: 'mw-lyric-text-wrap', style: { gap: '7px' } },
                      el('span', { className: 'mw-line-num' }, String(i + 1).padStart(2, '0')),
                      el('div', { className: 'mw-line-text', style: { fontSize: '13.5px', lineHeight: '1.6' } }, ...renderAnnotatedLineText(line, spans[i] || [], bp.language_mode, false))
                    )
                  )
                )
              )
            : el('div', { className: 'mw-muted' }, '器乐段落（无歌词）')
        )
      );
    }

    // Prominent Fullscreen CTA
    shell.appendChild(
      el(
        'button',
        {
          type: 'button',
          id: 'mw-aux-open-full',
          className: 'mw-btn mw-btn-primary mw-aux-cta',
          disabled: Boolean(state.busyAction),
          onClick: handleLaunchFullscreenStudio,
        },
        '在全屏中打开（竖推子混音与逐句精修）',
        glyph('external')
      )
    );
  }
}

// =========================================================================
// Main Render Entry
// =========================================================================

export function render() {
  root.innerHTML = '';
  const snap = state.snapshot;
  const ap = snap?.active_project || null;
  const bp = getEffectiveBlueprint();
  const projects = snap?.projects || [];
  const packs = snap?.packs || [];
  const aux = isAuxMode();

  const shell = el('div', { className: `mw-shell ${aux ? 'is-aux' : 'is-global'}` });

  if (aux) {
    renderAuxPane(shell);
  } else {
    // Zone 1: Sticky Top Transport Bar + Integrated QA Lamps
    shell.appendChild(renderGlobalTransportBar(ap, bp));

    // Optional Expandable QA Inspection Drawer
    if (ap && bp && getQaDrawerOpen()) {
      shell.appendChild(renderQaDrawer(ap, bp));
    }

    // Optional Engine / AI 模型显存 Utility Strip
    if (ap && state.utilityOpen) {
      shell.appendChild(renderUtilityBar(ap, snap?.tier ?? 0));
    }

    // Empty-State Onboarding or New Wish Composer
    if (state.wishOpen || (!state.loading && !ap)) {
      shell.appendChild(renderOnboardingWish(packs, projects.length > 0));
    }

    if (state.loading) {
      shell.appendChild(el('div', { className: 'mw-aux-card mw-empty' }, '正在连接音愿工坊共享工程目录...'));
    } else if (state.error) {
      shell.appendChild(el('div', { className: 'mw-aux-card mw-empty' }, `加载失败：${state.error}`));
    } else if (ap && bp) {
      // Zone 2: Full-Width Section Structure Map + Offline Waveform
      shell.appendChild(renderStructureMap(ap, bp));

      // Zone 3: Main 2-Column Workspace (Central Lyrics + Right Collapsible Vertical-Fader Mixer)
      const workspace = el('main', { className: 'mw-workspace', id: 'mw-workspace' }, renderLyricsPane(ap, bp));
      if (!state.mixerCollapsed) {
        workspace.appendChild(renderSplitter());
        workspace.appendChild(renderVerticalMixer(bp));
      }
      shell.appendChild(workspace);
    }
  }

  if (state.toast) {
    shell.appendChild(el('div', { className: `mw-toast ${state.toastType === 'err' ? 'err' : ''}`.trim() }, state.toast));
  }

  root.appendChild(shell);
}
