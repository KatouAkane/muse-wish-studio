import fs from 'node:fs';
import path from 'node:path';
import { execFile, spawn } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';

const execFileAsync = promisify(execFile);

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PLUGIN_ROOT = path.resolve(__dirname, '..');
const APP_URI = 'ui://muse-wish-studio/app.html';
const DEFAULT_HTML_PATH = path.join(PLUGIN_ROOT, 'dist', 'app.html');
function resolveDefaultWorkspace() {
  const candidates = [
    path.resolve(PLUGIN_ROOT, '..'),
    'd:\\ai\\gemini\\Software Engineering\\projects\\muse-wish-studio',
    'd:\\ai\\gemini\\音乐',
  ];
  for (const dir of candidates) {
    if (fs.existsSync(path.join(dir, 'studio_cli.py'))) return dir;
  }
  return 'd:\\ai\\gemini\\Software Engineering\\projects\\muse-wish-studio';
}
function resolveDefaultProjectsDir(wsRoot) {
  const localProj = path.join(wsRoot, 'projects');
  if (fs.existsSync(localProj)) return localProj;
  const musicProj = 'd:\\ai\\gemini\\音乐\\projects';
  if (fs.existsSync(musicProj)) return musicProj;
  return localProj;
}
const DEFAULT_WORKSPACE = resolveDefaultWorkspace();
const DEFAULT_STUDIO_URL = 'http://127.0.0.1:8765';

const PROJECT_ID_RE = /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$/;
const RESERVED_PROJECT_NAMES = new Set(['_personas', '_uploads', '_tmp', 'con', 'prn', 'aux', 'nul']);
const VALID_LANGS = ['zh', 'ja', 'en', 'zh_en', 'ja_en'];
const VALID_VOCALS = ['female', 'male', 'instrumental'];

function parseCliArgs(argv) {
  const opts = {};
  for (const arg of argv) {
    if (arg.startsWith('--workspace=')) opts.workspace = arg.slice('--workspace='.length).trim();
    else if (arg.startsWith('--projects-dir=')) opts.projectsDir = arg.slice('--projects-dir='.length).trim();
    else if (arg.startsWith('--packs-dir=')) opts.packsDir = arg.slice('--packs-dir='.length).trim();
    else if (arg.startsWith('--data-dir=')) opts.dataDir = arg.slice('--data-dir='.length).trim();
    else if (arg.startsWith('--studio-url=')) opts.studioUrl = arg.slice('--studio-url='.length).trim();
  }
  return opts;
}

const CLI_OPTS = parseCliArgs(process.argv.slice(2));
const WORKSPACE_ROOT = path.resolve(CLI_OPTS.workspace || process.env.MUSEWISH_WORKSPACE || DEFAULT_WORKSPACE);
const RAW_PROJECTS_DIR = CLI_OPTS.projectsDir || process.env.MUSEWISH_PROJECTS_DIR || resolveDefaultProjectsDir(WORKSPACE_ROOT);
const PROJECTS_DIR = path.resolve(RAW_PROJECTS_DIR);
const PACKS_DIR = path.resolve(
  CLI_OPTS.packsDir || process.env.MUSEWISH_PACKS_DIR || path.join(WORKSPACE_ROOT, 'packs')
);
const STUDIO_URL = (CLI_OPTS.studioUrl || process.env.MUSEWISH_STUDIO_URL || DEFAULT_STUDIO_URL).replace(/\/+$/, '');
const PYTHON_BIN = process.env.MUSEWISH_PYTHON || 'python';
let rootIdentities = null;
let rootError = null;

function validateProjectId(projectId) {
  const pid = String(projectId || '').trim();
  if (!pid || RESERVED_PROJECT_NAMES.has(pid.toLowerCase()) || !PROJECT_ID_RE.test(pid)) {
    throw new Error(`Invalid project_id '${projectId}'.`);
  }
  return pid;
}

function safeReadJson(filePath) {
  try {
    if (fs.lstatSync(filePath).isSymbolicLink()) return null;
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch {
    return null;
  }
}

function listPacks() {
  if (!fs.existsSync(PACKS_DIR)) return [];
  const packs = [];
  for (const name of fs.readdirSync(PACKS_DIR)) {
    if (!name.endsWith('.musepack.json')) continue;
    const raw = safeReadJson(path.join(PACKS_DIR, name));
    if (!raw || !raw.id) continue;
    packs.push({
      id: String(raw.id),
      name: String(raw.display_name || raw.name || raw.id),
      description: String(raw.description || ''),
      default_bpm: Number(raw.default_bpm || raw.bpm || 108),
      default_key: String(raw.default_key || raw.key_root || 'F'),
      scale_mode: String(raw.scale_mode || 'major'),
      license: String(raw.license || 'MIT'),
    });
  }
  packs.sort((a, b) => a.id.localeCompare(b.id));
  return packs;
}

function computeProsodyOverview(rawProject) {
  const bp = rawProject?.blueprint || {};
  const sections = Array.isArray(bp.sections) ? bp.sections : [];
  const qa = rawProject?.qa_report || {};
  const g4 = qa?.gates?.G4_prosody_and_cliche || null;

  let totalTokens = 0;
  let badTokens = 0;
  const tokenIssues = [];
  for (const sec of sections) {
    const toks = Array.isArray(sec.lyric_tokens) ? sec.lyric_tokens : [];
    for (const tok of toks) {
      totalTokens += 1;
      if (tok && tok.prosody_ok === false) {
        badTokens += 1;
        if (tokenIssues.length < 16) {
          tokenIssues.push({
            section_id: sec.id,
            section_label: sec.label || sec.kind || sec.id,
            text: String(tok.text || ''),
            phonetic: String(tok.phonetic || ''),
            lang: String(tok.lang || bp.language_mode || 'zh'),
            tone_or_stress: Number(tok.tone_or_stress ?? 0),
            candidates: Array.isArray(tok.candidates) ? tok.candidates.slice(0, 4).map(String) : [],
            hint: String(tok.issue_hint || '声调/重音与旋律走势冲突'),
          });
        }
      }
    }
  }

  const inferredProsody = totalTokens > 0 ? Math.round(((totalTokens - badTokens) / totalTokens) * 1000) / 10 : null;
  const prosodyScore = g4 && typeof g4.prosody_score === 'number' ? g4.prosody_score : inferredProsody;
  const linterScore = g4 && typeof g4.linter_score === 'number' ? g4.linter_score : null;
  const combinedScore = g4 && typeof g4.score === 'number' ? g4.score : prosodyScore;

  return {
    available: Boolean(g4 || totalTokens > 0),
    passed: g4 ? Boolean(g4.passed) : badTokens === 0,
    mode: String(g4?.mode || bp.language_mode || 'zh'),
    score: combinedScore,
    prosody_score: prosodyScore,
    linter_score: linterScore,
    banned_p0_count: Number(g4?.banned_p0_count ?? 0),
    conflict_count: Number(g4?.conflict_count ?? badTokens),
    total_tokens: totalTokens,
    issues: Array.isArray(g4?.issues) ? g4.issues : [],
    prosody_conflicts: Array.isArray(g4?.prosody_conflicts) && g4.prosody_conflicts.length
      ? g4.prosody_conflicts
      : tokenIssues,
    summary: String(
      g4?.summary ||
      (totalTokens > 0
        ? `词曲对位估算 ${prosodyScore ?? 100}/100（检出 ${badTokens} 处待精修音节，运行 QA 门禁获取适用的 G1–G5 报告）`
        : '纯器乐或尚未生成歌词音节')
    ),
  };
}

function formatProjectDetail(raw) {
  const pjson = path.join(PROJECTS_DIR, raw.project_id, 'project.json');
  const bp = raw.blueprint || {};
  const qa = raw.qa_report || {};
  const prosody = computeProsodyOverview(raw);
  const artifacts = raw.artifacts || {};
  const variantSummaries = Object.entries(raw.variants || {}).map(([key, vbp]) => ({
    key,
    title: String(vbp?.title || bp.title || ''),
    bpm: Number(vbp?.bpm || bp.bpm || 108),
    key_root: String(vbp?.key_root || bp.key_root || 'F'),
    scale_mode: String(vbp?.scale_mode || bp.scale_mode || 'major'),
    section_count: Array.isArray(vbp?.sections) ? vbp.sections.length : 0,
  }));

  const sections = (Array.isArray(bp.sections) ? bp.sections : []).map((sec) => {
    const toks = Array.isArray(sec.lyric_tokens) ? sec.lyric_tokens : [];
    const badCount = toks.filter((t) => t && t.prosody_ok === false).length;
    return {
      id: String(sec.id || ''),
      kind: String(sec.kind || 'Verse'),
      label: String(sec.label || sec.kind || sec.id || ''),
      bars: Number(sec.bars || 4),
      energy: Number(sec.energy ?? 0.6),
      locked: Boolean(sec.locked),
      lyrics_lines: Array.isArray(sec.lyrics_lines) ? sec.lyrics_lines : [],
      lyric_tokens: toks.slice(0, 256),
      prosody_conflict_count: badCount,
      chords: Array.isArray(sec.chords) ? sec.chords : [],
      melody_notes: Array.isArray(sec.melody_notes) ? sec.melody_notes : [],
      bass_notes: Array.isArray(sec.bass_notes) ? sec.bass_notes : [],
      arp_notes: Array.isArray(sec.arp_notes) ? sec.arp_notes : [],
      drum_grid: sec.drum_grid && typeof sec.drum_grid === 'object' ? sec.drum_grid : {},
      has_drum_fill: Boolean(sec.has_drum_fill),
      drum_fill_grid: sec.drum_fill_grid || {},
      track_notes: sec.track_notes || {},
      key_offset_semitones: Number(sec.key_offset_semitones || 0),
      pattern_dsl: String(sec.pattern_dsl || ''),
    };
  });

  return {
    project_id: String(raw.project_id),
    revision: Math.max(1, Number(raw.revision || 1)),
    project_file_uri: `file:///${pjson.replace(/\\/g, '/')}`,
    created_at: String(raw.created_at || ''),
    updated_at: String(raw.updated_at || ''),
    active_variant: String(raw.active_variant || 'A'),
    engine_mode: String(raw.engine_mode || 'symbolic_whitebox'),
    retry_count: Number(raw.retry_count || 0),
    has_master_wav: raw.has_master_wav,
    has_bundle_zip: raw.has_bundle_zip,
    release_status: raw.release_status,
    artifacts,
    variants: variantSummaries,
    blueprint: {
      title: String(bp.title || '未命名音愿'),
      wish_text: String(bp.wish_text || ''),
      genre_pack_id: String(bp.genre_pack_id || 'citypop_1984'),
      language_mode: String(bp.language_mode || 'zh'),
      vocal_gender: String(bp.vocal_gender || 'female'),
      key_root: String(bp.key_root || 'F'),
      scale_mode: String(bp.scale_mode || 'major'),
      bpm: Number(bp.bpm || 108),
      time_sig: String(bp.time_sig || '4/4'),
      mood_x: Number(bp.mood_x ?? 0.62),
      mood_y: Number(bp.mood_y ?? 0.58),
      game_loop_mode: Boolean(bp.game_loop_mode),
      ambience_texture: String(bp.ambience_texture || 'vinyl_breeze'),
      total_bars: Number(bp.total_bars || sections.reduce((sum, s) => sum + s.bars, 0)),
      duration_seconds: Number(bp.duration_seconds || 0),
      tracks_mix: Array.isArray(bp.tracks_mix) ? bp.tracks_mix : [],
      prompt_tags_export: String(bp.prompt_tags_export || ''),
      sections,
    },
    qa_report: qa && Object.keys(qa).length ? qa : null,
    prosody_overview: prosody,
  };
}

async function checkStudioHealth(timeoutMs = 700) {
  try {
    const res = await fetch(`${STUDIO_URL}/api/health`, {
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!res.ok) return { online: false, url: STUDIO_URL, httpStatus: res.status };
    const data = await res.json().catch(() => ({}));
    return {
      online: true,
      url: STUDIO_URL,
      status: String(data.status || 'ok'),
      packs_count: Number(data.packs_count || 0),
    };
  } catch {
    return { online: false, url: STUDIO_URL };
  }
}

async function ensureStudioServer({ projectId = null, autoStart = true } = {}) {
  const targetUrl = projectId
    ? `${STUDIO_URL}/?project=${encodeURIComponent(projectId)}`
    : STUDIO_URL;

  const initial = await checkStudioHealth(650);
  if (initial.online) {
    return { online: true, started: false, url: targetUrl, health: initial };
  }
  if (!autoStart) {
    return { online: false, started: false, url: targetUrl, health: initial };
  }

  const cliPath = path.join(WORKSPACE_ROOT, 'studio_cli.py');
  if (!fs.existsSync(cliPath)) {
    return {
      online: false,
      started: false,
      url: targetUrl,
      error: `studio_cli.py not found at ${cliPath}`,
    };
  }

  let host = '127.0.0.1';
  let port = '8765';
  try {
    const parsed = new URL(STUDIO_URL);
    host = parsed.hostname || '127.0.0.1';
    port = parsed.port || (parsed.protocol === 'https:' ? '443' : '80');
  } catch {
    // keep defaults
  }

  try {
    const child = spawn(
      PYTHON_BIN,
      [cliPath, 'serve', '--host', host, '--port', String(port), '--projects-dir', PROJECTS_DIR],
      {
        cwd: WORKSPACE_ROOT,
        detached: true,
        stdio: 'ignore',
        windowsHide: true,
        env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1',
        ...(rootIdentities ? { MUSEWISH_EXPECT_ROOT: JSON.stringify(rootIdentities), MUSEWISH_EXPECT_PROJECTS_DIR: PROJECTS_DIR } : {}), },
      }
    );
    child.unref();
  } catch (err) {
    return {
      online: false,
      started: false,
      url: targetUrl,
      error: `Failed to spawn studio server: ${err.message}`,
    };
  }

  for (let i = 0; i < 16; i += 1) {
    await new Promise((r) => setTimeout(r, 300));
    const probe = await checkStudioHealth(500);
    if (probe.online) {
      return { online: true, started: true, url: targetUrl, health: probe };
    }
  }

  return {
    online: false,
    started: true,
    url: targetUrl,
    error: 'Studio server spawned but health check timed out after 4.8s; try opening again shortly.',
  };
}

function extractLastJsonObject(text) {
  const trimmed = String(text || '').trim();
  if (!trimmed) return null;
  try {
    return JSON.parse(trimmed);
  } catch {
    const firstBrace = trimmed.indexOf('{');
    const lastBrace = trimmed.lastIndexOf('}');
    if (firstBrace >= 0 && lastBrace > firstBrace) {
      try {
        return JSON.parse(trimmed.slice(firstBrace, lastBrace + 1));
      } catch {
        return null;
      }
    }
    return null;
  }
}

async function runStudioCli(args, { allowExitOne = false } = {}) {
  if (rootError) throw rootError;
  const cliPath = path.join(WORKSPACE_ROOT, 'studio_cli.py');
  if (!fs.existsSync(cliPath)) {
    throw new Error(`MuseWish CLI not found at ${cliPath}`);
  }
  const fullArgs = args[0] === 'project-bridge'
    ? ['-B', '-m', 'backend._project_bridge', ...args.slice(1), '--projects-dir', PROJECTS_DIR]
    : ['-B', cliPath, ...args, '--projects-dir', PROJECTS_DIR, '--packs-dir', PACKS_DIR, '--json'];
  try {
    const { stdout } = await execFileAsync(PYTHON_BIN, fullArgs, {
      cwd: WORKSPACE_ROOT,
      timeout: 120000,
      maxBuffer: 10 * 1024 * 1024,
      windowsHide: true,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1',
        ...(rootIdentities ? { MUSEWISH_EXPECT_ROOT: JSON.stringify(rootIdentities), MUSEWISH_EXPECT_PROJECTS_DIR: PROJECTS_DIR } : {}), },
    });
    const parsed = extractLastJsonObject(stdout);
    if (!parsed) throw new Error(`CLI produced non-JSON output: ${stdout.slice(0, 240)}`);
    return parsed;
  } catch (err) {
    if (allowExitOne && err && err.code === 1 && err.stdout) {
      const parsed = extractLastJsonObject(err.stdout);
      if (parsed) return parsed;
    }
    const detail = (err?.stderr || err?.stdout || err?.message || 'Unknown CLI error').toString().trim();
    throw new Error(`MuseWish CLI failed: ${detail.slice(0, 400)}`);
  }
}

async function buildConsoleSnapshot({ projectId = null, strict = false } = {}) {
  if (rootError) throw rootError;
  const args = ['project-bridge', 'snapshot'];
  if (projectId) args.push('--project-id=' + projectId);
  if (strict) args.push('--strict');
  const [snapshot, studio] = await Promise.all([runStudioCli(args), checkStudioHealth()]);
  const active = snapshot.active_project ? formatProjectDetail(snapshot.active_project) : null;
  return {
    workspace_root: WORKSPACE_ROOT,
    projects_dir: PROJECTS_DIR,
    studio,
    packs: listPacks(),
    projects: snapshot.projects,
    tier: snapshot.tier,
    active_project_id: active?.project_id || null,
    active_project: active,
    generated_at: new Date().toISOString(),
  };
}

function buildConsoleSummaryText(snapshot) {
  const lines = [
    `## 音愿工坊 · MuseWish 迷你调音台`,
    `- **共享工程目录**：\`${snapshot.projects_dir}\`（共 ${snapshot.projects.length} 个工程，${snapshot.packs.length} 套 MIT 曲风包）`,
    `- **全屏 Web DAW**：${snapshot.studio.url}（${snapshot.studio.online ? '在线' : '未启动，可在侧栏一键唤起'}）`,
  ];

  const ap = snapshot.active_project;
  if (ap) {
    const bp = ap.blueprint;
    const p = ap.prosody_overview;
    const qa = ap.qa_report;
    lines.push(
      `- **当前工程**：\`${ap.project_id}\` — 《${bp.title}》（${bp.genre_pack_id} · ${bp.bpm} BPM · ${bp.key_root} ${bp.scale_mode} · ${bp.language_mode}）`
    );
    lines.push(
      `- **防倒字与 QA 评分**：总评 ${qa ? `${qa.overall_score}/100 (${qa.passed ? 'PASS' : 'WARN'})` : '未渲染'} · 三语咬合 ${p.prosody_score ?? '—'}/100 · 去套话 ${p.linter_score ?? '—'}/100（P0 禁词=${p.banned_p0_count}，冲突音节=${p.conflict_count}）`
    );
    lines.push(
      `- **曲式段落**：${bp.sections.map((s) => `${s.id}${s.locked ? '🔒' : ''}`).join(' → ')}`
    );
  } else {
    lines.push('- **当前工程**：尚无已保存工程，可直接在侧栏输入自然语言愿望一键生成首支作品。');
  }
  return lines.join('\n');
}

const server = new McpServer(
  { name: 'muse-wish-studio', version: '5.0.0' },
  { capabilities: { resources: {}, tools: {} } }
);

server.registerResource(
  'musewish-mini-console',
  APP_URI,
  {
    title: '音愿迷你调音台',
    description: '音愿工坊（MuseWish Studio）侧栏迷你许愿调音台：实时试听、防倒字评分、点击段落定向精修与一键唤起全屏工作台。',
    mimeType: 'text/html;profile=mcp-app',
    _meta: {
      ui: {
        prefersBorder: false,
      },
    },
  },
  async () => {
    const htmlPath = process.env.MUSEWISH_APP_HTML || DEFAULT_HTML_PATH;
    const html = fs.existsSync(htmlPath)
      ? fs.readFileSync(htmlPath, 'utf8')
      : '<!doctype html><html lang="zh-CN"><body><p>dist/app.html尚未打包，请先运行 npm run build。</p></body></html>';
    return {
      contents: [
        {
          uri: APP_URI,
          mimeType: 'text/html;profile=mcp-app',
          text: html,
        },
      ],
    };
  }
);

server.registerTool('musewish_set_engine', {
  title: '切换渲染引擎',
  inputSchema: {projectId:z.string(),expectedRevision:z.number().int().positive(),
    engine:z.enum(['symbolic_whitebox','cosyvoice_2','openvoice_v2','ace_step_1_5','remote_gpu','remote_cosyvoice_2','remote_openvoice_v2'])},
  _meta:{ui:{visibility:['app']}}
}, async ({projectId,expectedRevision,engine})=>{
  const pid=validateProjectId(projectId);
  await runStudioCli(['project-bridge','engine','--project-id='+pid,'--engine='+engine,'--revision='+expectedRevision]);
  return {content:[{type:'text',text:'渲染引擎已更新'}],structuredContent:await buildConsoleSnapshot({projectId:pid,strict:true})};
});

server.registerTool(
  'open_musewish_console',
  {
    title: '音愿迷你调音台',
    description:
      '打开音愿工坊（MuseWish Studio）侧栏迷你许愿调音台：浏览共享目录 d:\\ai\\gemini\\音乐\\projects 中的工程、试听合成音频与渲染 WAV、查看适用的 G1–G5 QA 与三语防倒字评分、点击段落发送定向精修指令，或一键唤起 127.0.0.1:8765 全屏 DAW。',
    inputSchema: {
      projectId: z.string().optional().describe('可选：指定要聚焦展示的工程 ID；留空时默认加载最近更新的工程'),
    },
    _meta: {
      ui: {
        resourceUri: APP_URI,
      },
      'com.google.antigravity/ui': {
        entrypoints: [
          { type: 'aux_pane', title: '音愿迷你调音台' },
          { type: 'global', title: '音愿工坊' },
        ],
      },
    },
  },
  async (args = {}) => {
    const snapshot = await buildConsoleSnapshot({ projectId: args.projectId || null });
    return {
      content: [{ type: 'text', text: buildConsoleSummaryText(snapshot) }],
      structuredContent: snapshot,
    };
  }
);

server.registerTool(
  'musewish_quick_wish',
  {
    title: '自然语言快速许愿成曲',
    description:
      '根据自然语言愿望在共享目录 d:\\ai\\gemini\\音乐\\projects 中生成全新白盒音乐工程（含 A/B/C 变体、三语防倒字对齐与可选离线 DSP 渲染+QA 门禁），并在侧栏迷你调音台中立即呈现。',
    inputSchema: {
      wishText: z.string().min(2).max(500).describe('自然语言音乐愿望（建议包含具象画面、情绪与曲风）'),
      pack: z.string().optional().describe('可选曲风包 ID（如 citypop_1984 / oriental_pentatonic_rnb / jrock_shinkai_sprint）'),
      lang: z.enum(VALID_LANGS).optional().describe('语种模式：zh / ja / en / zh_en / ja_en，默认 zh'),
      vocal: z.enum(VALID_VOCALS).optional().describe('人声声线：female / male / instrumental，默认 female'),
      form: z.enum(['sketch_45s', 'standard_3m15s', 'epic_5m30s', 'game_loop_64b']).optional(),
      timeSig: z.enum(['4/4', '3/4', '6/8']).optional(),
      gameLoop: z.boolean().optional().describe('是否启用游戏过零点无缝循环模式'),
      render: z.boolean().optional().describe('是否立即执行离线 DSP 渲染与适用的 G1–G5 QA 审计，默认 true'),
    },
    _meta: {
      ui: {
        resourceUri: APP_URI,
      },
    },
  },
  async (args) => {
    const cliArgs = ['wish', args.wishText, '--lang', args.lang || 'zh', '--vocal', args.vocal || 'female'];
    if (args.pack) cliArgs.push('--pack', args.pack);
    if (args.form) cliArgs.push('--form', args.form);
    if (args.timeSig) cliArgs.push('--time-sig', args.timeSig);
    if (args.gameLoop) cliArgs.push('--game-loop');
    if (args.render !== false) cliArgs.push('--render');

    const result = await runStudioCli(cliArgs);
    const snapshot = await buildConsoleSnapshot({ projectId: result.project_id });
    return {
      content: [
        {
          type: 'text',
          text: `已许愿生成工程 \`${result.project_id}\`（《${result.title}》 · ${result.bpm} BPM · ${result.key}）。\n\n${buildConsoleSummaryText(snapshot)}`,
        },
      ],
      structuredContent: {
        ...snapshot,
        last_action: { type: 'wish', project_id: result.project_id, title: result.title },
      },
    };
  }
);

server.registerTool(
  'musewish_list_projects',
  {
    title: '刷新共享工程列表',
    description: 'App 内部调用：刷新共享工作区工程列表、曲风包、全屏工作台状态与当前工程详情。',
    inputSchema: {
      projectId: z.string().optional(),
    },
    _meta: {
      ui: {
        visibility: ['app'],
      },
    },
  },
  async (args = {}) => {
    const snapshot = await buildConsoleSnapshot({ projectId: args.projectId || null });
    return {
      content: [{ type: 'text', text: 'ok' }],
      structuredContent: snapshot,
    };
  }
);

server.registerTool(
  'musewish_get_project_detail',
  {
    title: '读取工程完整详情',
    description: 'App 内部调用：读取指定工程的曲式段落、和弦、旋律音符、歌词音节与防倒字评分。',
    inputSchema: {
      projectId: z.string().min(1),
    },
    _meta: {
      ui: {
        visibility: ['app'],
      },
    },
  },
  async (args) => {
    const pid = validateProjectId(args.projectId);
    const snapshot = await buildConsoleSnapshot({ projectId: pid, strict: true });
    return {
      content: [{ type: 'text', text: 'ok' }],
      structuredContent: snapshot,
    };
  }
);

server.registerTool(
  'musewish_run_qa',
  {
    title: '执行 G1–G5 QA 与防倒字审计',
    description: 'App 内部调用：运行本地 Python QA（G1–G5，G5 适用时；缺音频时自动离线渲染）并刷新工程快照。',
    inputSchema: {
      projectId: z.string().min(1),
    },
    _meta: {
      ui: {
        visibility: ['app'],
      },
    },
  },
  async (args) => {
    const pid = validateProjectId(args.projectId);
    const qaRes = await runStudioCli(['qa', pid], { allowExitOne: true });
    const snapshot = await buildConsoleSnapshot({ projectId: pid });
    return {
      content: [{ type: 'text', text: 'qa_done' }],
      structuredContent: {
        ...snapshot,
        last_action: { type: 'qa', project_id: pid, passed: Boolean(qaRes?.qa_report?.passed) },
      },
    };
  }
);

server.registerTool(
  'musewish_reroll_track',
  {
    title: '单轨重抽声部',
    description: 'App 内部调用：在锁定其他轨道的前提下重抽单条声部（可选限定单一段落）。',
    inputSchema: {
      projectId: z.string().min(1),
      track: z.string().regex(/^[A-Za-z0-9_][A-Za-z0-9_-]{0,39}$/),
      sectionId: z.string().optional(),
      render: z.boolean().optional(),
    },
    _meta: {
      ui: {
        visibility: ['app'],
      },
    },
  },
  async (args) => {
    const pid = validateProjectId(args.projectId);
    const cliArgs = ['reroll-track', pid, '--track', args.track];
    if (args.sectionId) cliArgs.push('--section', args.sectionId);
    if (args.render) cliArgs.push('--render');
    const res = await runStudioCli(cliArgs);
    const snapshot = await buildConsoleSnapshot({ projectId: pid });
    return {
      content: [{ type: 'text', text: 'rerolled' }],
      structuredContent: {
        ...snapshot,
        last_action: {
          type: 'reroll',
          project_id: pid,
          track: args.track,
          section_id: args.sectionId || null,
          seed_salt: res.seed_salt,
        },
      },
    };
  }
);

server.registerTool(
  'musewish_toggle_section_lock',
  {
    title: '切换段落锁定保护',
    description: 'App 内部调用：原子写入 project.json 切换指定段落的 locked 锁定保护开关。',
    inputSchema: {
      projectId: z.string().min(1),
      sectionId: z.string().min(1),
      locked: z.boolean().optional(),
      expectedRevision: z.number().int().positive().optional(),
    },
    _meta: {
      ui: {
        visibility: ['app'],
      },
    },
  },
  async (args) => {
    const pid = validateProjectId(args.projectId);
    const request = ['project-bridge', 'lock', '--project-id=' + pid, '--section=' + args.sectionId];
    if (typeof args.locked === 'boolean') request.push('--locked=' + args.locked);
    if (args.expectedRevision != null) request.push('--revision=' + args.expectedRevision);
    const toggled = await runStudioCli(request);
    const snapshot = await buildConsoleSnapshot({ projectId: pid });
    return {
      content: [{ type: 'text', text: 'locked_updated' }],
      structuredContent: {
        ...snapshot,
        last_action: { type: 'lock', ...toggled },
      },
    };
  }
);

server.registerTool(
  'musewish_get_audio_snippet',
  {
    title: '读取渲染 WAV 试听片段',
    description: 'App 内部调用：将 master.wav 转为 CSP 安全的 16kHz 单声道 WAV data URI 供侧栏内置播放器直接试听。',
    inputSchema: {
      projectId: z.string().min(1),
      maxSeconds: z.number().min(2).max(18).optional(),
    },
    _meta: {
      ui: {
        visibility: ['app'],
      },
    },
  },
  async (args) => {
    const pid = validateProjectId(args.projectId);
    const snippet = await runStudioCli(['project-bridge', 'preview', '--project-id=' + pid, '--seconds=' + (args.maxSeconds || 14)]);
    return {
      content: [{ type: 'text', text: snippet.available ? 'audio_ready' : 'audio_unavailable' }],
      structuredContent: snippet,
    };
  }
);

server.registerTool(
  'musewish_free_vram',
  {
    title: '释放 AI 模型显存',
    description: '请求本机 GPU Worker 卸载驻留模型。',
    inputSchema: {},
    _meta: { ui: { visibility: ['app'] } },
  },
  async () => {
    try {
      const response = await fetch('http://127.0.0.1:8019/v1/free', {
        method: 'POST', redirect: 'error', signal: AbortSignal.timeout(8000),
      });
      const data = await response.json();
      if (!response.ok || !data.freed) throw new Error('busy');
      return { content: [{ type: 'text', text: '显存已释放' }], structuredContent: data };
    } catch {
      return { isError: true, content: [{ type: 'text', text: 'GPU Worker 忙或未启动，无法确认显存释放。' }] };
    }
  }
);

server.registerTool(
  'musewish_ensure_studio_server',
  {
    title: '检测或唤起全屏工作台服务',
    description: 'App 内部调用：检测 127.0.0.1:8765 是否在线，离线时自动后台拉起 studio_cli.py serve 并返回跳转链接。',
    inputSchema: {
      projectId: z.string().optional(),
      autoStart: z.boolean().optional(),
    },
    _meta: {
      ui: {
        visibility: ['app'],
      },
    },
  },
  async (args = {}) => {
    const res = await ensureStudioServer({
      projectId: args.projectId ? validateProjectId(args.projectId) : null,
      autoStart: args.autoStart !== false,
    });
    return {
      content: [{ type: 'text', text: res.online ? 'online' : 'offline' }],
      structuredContent: res,
    };
  }
);

try {
  rootIdentities = (await runStudioCli(['project-bridge', 'bind'])).roots;
} catch (err) {
  rootError = err;
}
const transport = new StdioServerTransport();
await server.connect(transport);
