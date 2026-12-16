import { synth } from './synth.js';
import type { ProsodyOverview, SidebarBlueprint, SidebarPack, SidebarProject, SidebarSection } from './contracts.js';
import {
  showToast, applySnapshot, callServer, handleRefresh, handleSelectProject, handleQuickWish,
  handleRunQa, handleRerollTrack, handleToggleLock, handlePlaySynth, handleLoadWavPreview,
  handleSendSectionRefine, handleAttachSectionContext, handleLaunchFullscreenStudio, handleOpenProjectJsonTab,
  LANG_LABELS, QUICK_REFINE_PRESETS, scoreTone, state,
} from './controller.js';

const root = document.getElementById('app')!;

type Child = Node | string | number | false | null | undefined;
type ViewEvent<T extends HTMLElement> = Event & { target: T; currentTarget: T };
type Attributes<T extends HTMLElement> = Record<string, unknown> & {
  onClick?: (event: ViewEvent<T>) => unknown;
  onInput?: (event: ViewEvent<T>) => unknown;
  onChange?: (event: ViewEvent<T>) => unknown;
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

function renderLyricsWithHighlights(sec: SidebarSection) {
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

function renderGateDashboard(ap: SidebarProject) {
  const qa = ap.qa_report;
  const p: ProsodyOverview = ap.prosody_overview || {};
  const gates: NonNullable<NonNullable<SidebarProject['qa_report']>['gates']> = qa?.gates || {};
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
      el('span', { className: 'mw-card-title' }, '防倒字与 G1–G5 QA（G5 适用时）'),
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
        el('span', { className: 'mw-kpi-label' }, '适用 QA 综合分'),
        el('span', { className: `mw-kpi-val ${overallTone}` }, qa ? `${qa.overall_score}` : '待测'),
        el('span', { className: 'mw-kpi-sub' }, qa ? (qa.passed ? '已评估门禁通过 ✓' : '存在待优化门禁') : '点击右上角渲染审计')
      )
    ),
    qa &&
      el(
        'div',
        { className: 'mw-gate-bars' },
        gateEntries.map(({ key, g }) => {
          if (!g) {
            return el('div', { className: 'mw-gate-row' },
              el('div', { className: 'mw-gate-top' }, el('span', null, key), el('span', null, '未评估')));
          }
          const sc = Number(g.score ?? 0);
          const tone = scoreTone(sc, g.passed);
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

function renderSectionsCard(ap: SidebarProject) {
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

function glyph(name: 'wave' | 'chip' | 'retry' | 'play' | 'stop') {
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

function renderMixer(bp: SidebarBlueprint) {
  const tracks = bp.tracks_mix || [];
  return el('section', {className:'mw-card'},
    el('div', {className:'mw-card-head'},
      el('strong', null, '分轨试听 · ' + tracks.length + ' / 24'),
      el('span', {className:'mw-muted'}, 'M / S 与增益仅用于本次试听')),
    el('div', {className:'mw-tracks'}, tracks.map((track, index) => {
      const toggle = (key: 'solo' | 'mute', label: string) => el('button', {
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

function renderQuickWishCard(packs: SidebarPack[]) {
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

export function render() {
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
