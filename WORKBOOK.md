# 📋 音愿工坊 (MuseWish Studio) · 分阶段手动会话与模型档位核对工作表

> **使用方式**：遵循「**一里程碑一洁净会话 + 精确模型与档位匹配**」原则。每完成一个阶段，勾选下方复选框 `[x]`，按表中指定的**平台 + 模型 + 档位（Effort Slider）**手动新开一个干净会话，直接复制该阶段的**「一键接棒启动指令」**发送即可无缝推进。

---

## 一、全局进度与模型档位总览表（速查核对单）

| 阶段 | 状态 | 手动选择的平台 · 模型 · 推理档位 | 所属配额池 | 为什么此阶段必须用该模型+档位 | 核心交付物边界 |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **M1** | `[x]` | **Antigravity · `Gemini 4 Carbon (High)`** | `Gemini` 主池 | 声部连接指法寻优、中文四声变调防倒字、日语拗音/促音 Mora 切分、英语词重音对齐与 5-gram 查重需最强数理与语言学推理 | `LICENSE`、`AGENTS.md`、6 套 `packs/*.musepack.json`、`models.py`、`providers.py`、`model_router.py`、`lyric_style_linter.py`、`prosody_guard.py`、`wish_composer.py`、`style_learner.py` |
| **M2** | `[x]` | **Antigravity · `Gemini 4 Carbon (High)`** | `Gemini` 主池 | 双二阶 Biquad EQ 极点稳定性、侧链压缩、过零点无缝游戏循环、YIN 基频提取、SMF `.mid` 变长字节序编码与声学门禁均属硬核数学/字节流攻坚 | `studio_core/audio/{offline_synth,vocal_guide,alchemy_ingestor,engine_router}.py`、`studio_core/export/{midi_writer,export_suite}.py`、`studio_core/audio_qa_gate.py`、`tests/test_m1_m2_core.py` |
| **M3** | `[x]` | **Antigravity · `Gemini 4 Neon (High)`** | `Gemini` 主池 | 核心算法已封箱，本步为 FastAPI 路由编排、文件流处理、CLI 与 Windows `.bat` 脚本；`Neon (High)` 工程利落、速度快且比 Carbon 更省主池额度 | `backend/{__init__,project_store,app}.py`、`studio_cli.py`、`scripts/{start_studio.bat,setup_phase2_gpu.bat}`、`tests/test_m3_api_and_cleanroom.py` |
| **M4** | `[x]` | **Antigravity · `Gemini 4 Neon (XHigh)`**<br>*(注：关闭编排器，拉满独有 `XHigh`)* | `Gemini` 主池 | 高密度黑曜极光暗色 UI、Canvas 可拖拽钢琴卷帘、16 步鼓机、XY 情绪板、FFT 频谱仪与 `WebAudio` 实时合成状态机极度密集，必须用前端天花板 `Neon (XHigh)` 一次成型防写糙 | `frontend/{index.html,styles.css,web_synth.js,studio.js}` |
| **M5** | `[x]` | **Antigravity · `Gemini 4 Neon (High)`** | `Gemini` 主池 | 遵循 SEP-1865 隔离 CSP 规范构建 Node ESM MCP Server、`esbuild` 单文件 `dist/app.html` 侧栏迷你调音台与 `muse-wish` Skill，用 `Neon (High)` 恰到好处 | `C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio\` 全套插件文件与 `tests/smoke_mcp.mjs` |
| **M6** | `[x]` | **Antigravity · `Gemini 4 Hydrogen (High)`**<br>*(注：锁死甜点档 `High`，不开低档)* | `Gemini` 主池 | 代码已齐备，本步以跑全量测试、启动 `127.0.0.1:8765` 并调用内置浏览器做视觉轨点击/截图验收为主；`Hydrogen` 费率仅为 Carbon 的 ~37%，开 `High` 兼顾省额与满血准确率 | 全套测试跑绿报告、浏览器视觉轨截图验收、生成 `_handoff/CURRENT_TASK.md` 盲审单 |
| **M7A** | `[x]` | **ChatGPT Plus · Codex `GPT-6.2 Astra (High)`** | `ChatGPT Plus` 外部独立池 | `Astra` 为跨多文件重装顶配（单次消耗约为 `Sol` 的 **4 倍**）：日常 M1–M6 建设优先用 Gemini 主池，收尾由它跑 **1 次全仓异构红队盲审**（抓二进制字节序/异步竞态一锤定音） | `_handoff/REVIEW.md` & `_handoff/FINAL_REVIEW_M7B_R3.md`（全量 `84/84` 通过，P0/P1/P2 清零） |
| **M7B** | `[ ]` | **日常初稿：`Carbon (Medium)`**<br>**欧美词/常规重配：Plus `GPT-6.2 Sol (Medium/High)`**<br>**终稿点睛：`Claude Opus 5.5 (Medium)`** | `Gemini` / `Plus` / `3p` 三池各司其职 | `GPT-6.2 Sol` 仅耗 `Astra` **1/4 配额**，最适合经「🤝 Plus 协同桥」高频刷地道英文 R&B/Pop 俚语（`Medium`）与爵士替代和声（`High`）；终稿再用 `Opus 5.5 (Medium)` 点睛 | 首支实测三语原创工程（`projects/<song>/` 全套 WAV/Stems/MIDI/简谱/黑胶歌词卡） |

---

## 二、各阶段详细核对单与「一键接棒启动指令」

### ✅ 阶段 M1：核心契约、曲风资产包与三语白盒作曲核（已完成）
- **使用模型与档位**：`Antigravity · Gemini 4 Carbon (High)`
- **核对清单**：
  - [x] `LICENSE`（100% MIT 洁净室协议）与 `AGENTS.md`（全局模型档位与商用红黑榜宪章）
  - [x] 6 套可商用声明式曲风资产包 `packs/*.musepack.json`（昭和 City Pop、东方五声 R&B、夏空疾走 J-Rock、温暖民谣、午夜 Synthwave、奇幻独立游戏动态配乐包）与 `pack_loader.py`
  - [x] `models.py`、`providers.py`（含零 API 费 `PlusCoProducerBridge` 与外部 API/远程 GPU 纯抽象接口槽）、`model_router.py`（含 Prism `3p < 30%` 自动护池锁）
  - [x] `lyric_style_linter.py`（0-Token 三语 AI 套话拦截器）与 `prosody_guard.py`（中文四声变调防倒字、日语拗音/促音 Mora 拆分、英语词重音对齐）
  - [x] `wish_composer.py`（`LEGO Pipeline` 逐层咬合叠轨、平滑声部连接、A/B/C 变体、局部二次许愿锁定保护、单轨重抽、`MusePattern` 简谱微语法双向互转、游戏循环模式）与 `style_learner.py`（WAV/MIDI `StyleDNA` 提取、编曲拉片报告、5-gram 原创查重护栏）

---

### ✅ 阶段 M2：离线 DSP 物理波表混音、三语导唱、哼唱转谱与硬门禁导出（已完成）
- **手动切换设置**：新开 Antigravity 会话 → 选择 **`Gemini 4 Carbon`** → 档位调至 **`High`**
- **允许新建/修改文件**：
  - `studio_core/audio/__init__.py`
  - `studio_core/audio/offline_synth.py`（纯 `numpy`+`scipy` 多乐器合成 + 三段 Biquad EQ + 底鼓侧链闪避 + 立体声混响 + 游戏模式首尾过零点无缝循环交叉淡化，严禁引入 GPL `pedalboard`）
  - `studio_core/audio/vocal_guide.py`（中/日/英三语 `edge-tts` 自动声线路由 + 离线多语元音共振峰歌唱合成器回退 + MIDI 音高与颤音吸附）
  - `studio_core/audio/alchemy_ingestor.py`（YIN 基频追踪麦克风哼唱转量化 MIDI 动机 + Phase 2 `Demucs`/`BasicPitch` 自动探针）
  - `studio_core/audio/engine_router.py`（Core 1 白盒导唱就绪 + Core 2 本机 8G `ACE-Step 1.5` / `OpenVoice V2` / `CosyVoice 2` 本地 REST 适配器 + Core 3 云端接口槽）
  - `studio_core/export/__init__.py`、`midi_writer.py`（原生 SMF Format 1 多轨 `.mid`）、`export_suite.py`（A4 可打印简谱+和弦谱 `lead_sheet.html`、旋转黑胶动态歌词卡 `lyric_card.html`、分轨 ZIP 打包）
  - `studio_core/audio_qa_gate.py`（G1 防削波真峰值、G2 响度动态、G3 强拍调内和声、G4 三语咬合与禁词评分）
  - `tests/test_m1_m2_core.py`（全面覆盖 M1+M2 所有模块并真实跑绿，完成后将本表 M2 改为 `[x]`）
- **复制粘贴启动指令**：
  ```text
  请先阅读 d:\ai\gemini\音乐\AGENTS.md 与 d:\ai\gemini\音乐\WORKBOOK.md，确认已完成阶段 M1 的代码契约（位于 studio_core/）。现在请严格执行【阶段 M2】（不越界写 M3/M4 前端代码）：实现 studio_core/audio/（offline_synth.py, vocal_guide.py, alchemy_ingestor.py, engine_router.py）、studio_core/export/（midi_writer.py, export_suite.py）、studio_core/audio_qa_gate.py 以及单元测试 tests/test_m1_m2_core.py。要求零 TODO 占位、100% MIT 洁净室实现，跑绿全部单测后将 WORKBOOK.md 中的 M2 勾选为 [x] 并汇报验收结果。
  ```

---

### ✅ 阶段 M3：FastAPI 工作台后端服务、CLI 命令行与本地 8GB 部署脚本（已完成）
- **手动切换设置**：新开 Antigravity 会话 → 选择 **`Gemini 4 Neon`** → 档位调至 **`High`**
- **允许新建/修改文件**：
  - `backend/__init__.py`、`backend/project_store.py`、`backend/app.py`（监听 `127.0.0.1:8765`，完整暴露 `/api/wish`、`/api/projects/{id}/rewish`、`/api/projects/{id}/reroll-track`、`/api/projects/{id}/prosody-fix`、`/api/hum-to-song`、`/api/style/learn`、`/api/projects/{id}/plus-bridge`、`/api/projects/{id}/render`、`/api/projects/{id}/export`、`/api/engines/status` 并挂载 `frontend/` 静态目录）
  - `studio_cli.py`（命令行 `serve` / `wish` / `rewish` / `reroll-track` / `learn-style` / `qa`）
  - `scripts/start_studio.bat` & `scripts/setup_phase2_gpu.bat`（独立 `.venv-gpu` 挂载商用友好的 `ACE-Step 1.5`、`OpenVoice V2`、`CosyVoice 2`、`Demucs v4`、`BasicPitch`）
  - `tests/test_m3_api_and_cleanroom.py`（FastAPI `TestClient` 全路由测试 + 全仓 MIT 洁净室无 GPL/AGPL 传染扫描测试）
- **复制粘贴启动指令**：
  ```text
  请先阅读 d:\ai\gemini\音乐\AGENTS.md 与 d:\ai\gemini\音乐\WORKBOOK.md，核对 M1–M2 已实现的 studio_core 接口。现在请严格执行【阶段 M3】（暂不写 M4 前端页面）：构建 backend/app.py、backend/project_store.py、studio_cli.py、scripts/{start_studio.bat, setup_phase2_gpu.bat} 及 tests/test_m3_api_and_cleanroom.py（含全仓许可证洁净室扫描）。真实跑绿 python -m unittest discover -s "d:\ai\gemini\音乐\tests" -p "test_*.py" -v 后，将 WORKBOOK.md 中的 M3 勾选为 [x]。
  ```

---

### ✅ 阶段 M4：「黑曜极光」全屏 Web DAW 音乐工作台（已完成）
- **手动切换设置**：新开 Antigravity 会话 → 选择 **`Gemini 4 Neon`** → 档位拉满至 **`XHigh`**（关闭编排器）
- **允许新建/修改文件**：
  - `frontend/index.html`、`frontend/styles.css`、`frontend/web_synth.js`、`frontend/studio.js`
- **核心视觉与交互核对点**：
  - [x] 暴露 `window.__museStore` 全局透明状态树（供 Agent 与 UI 双向实时同步）及 `zh / ja / en` 轻量界面多语字典切换口
  - [x] 顶栏：工程切换、BPM/调号、Play/Stop/Loop 走带、实时 Canvas FFT 频谱仪、三核引擎胶囊、游戏无缝循环开关、「🤝 Plus 协同桥」弹窗、一键全格式导出
  - [x] 左栏：自然语言许愿框、三语及双语混唱选择、🧬 曲风学习拖入框（展示拉片报告）、XY 情绪触控板、麦克风录哼唱成曲、A/B/C 三方案盲盒试听对比卡
  - [x] 中央四标签页：① 曲式与和弦积木图（点按实时琶音发声、段落 `✨ 局部再许愿`、`🔒 锁定保护`）；② 三语词曲咬合室（四声/Mora/重音高亮、一键修倒字、单句重写）；③ 可拖拽 Canvas 钢琴卷帘 + `MusePattern` 简谱微语法同步框 + 16 步鼓机矩阵；④ A4 简谱与旋转黑胶歌词卡实时预览
  - [x] 底栏五轨混音台：独立 Mute/Solo、音量推子、声像、高低频 EQ、混响、侧链闪避深度、**`🎲 单轨重抽 (Reroll Track)`** 按钮与右侧 `Gate QA` 质检徽章
- **复制粘贴启动指令**：
  ```text
  请先阅读 d:\ai\gemini\音乐\AGENTS.md、d:\ai\gemini\音乐\WORKBOOK.md 与 d:\ai\gemini\音乐\backend\app.py 的真实 API 定义（事实前置，严禁盲猜接口字段）。现在请发挥 Neon (XHigh) 的最高视觉与前端状态机水准，完整实现【阶段 M4】全屏黑曜极光 Web DAW 工作台 frontend/{index.html, styles.css, web_synth.js, studio.js}。要求零外部 CDN 阻断依赖、WebAudio 点击和弦/音符/鼓机毫秒级实时发声、暴露 window.__museStore 与三语 UI 切换口。完成后将 WORKBOOK.md 中的 M4 勾选为 [x]。
  ```

---

### ✅ 阶段 M5：反重力原生双栖插件（`muse-wish` Skill + MCP App 侧栏面板）（已完成）
- **手动切换设置**：新开 Antigravity 会话 → 选择 **`Gemini 4 Neon`** → 档位调至 **`High`**
- **允许新建/修改文件**：
  - `C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio\` 下的 `plugin.json`、`mcp_config.json`、`package.json`、`assets/logo.svg`、`rules/AGENTS.md`、`skills/muse-wish/SKILL.md`、`server/index.mjs`、`src/app-client.js`、`dist/app.html`（`esbuild` 单文件打包）与 `tests/smoke_mcp.mjs`
- **复制粘贴启动指令**：
  ```text
  请先阅读反重力内置 plugin 与 mcp-app-development 技能说明，以及 d:\ai\gemini\音乐\WORKBOOK.md。现在请严格执行【阶段 M5】：在 C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio 创建双栖插件（共享工作区 d:\ai\gemini\音乐\projects），包含 muse-wish 全能制作人 Skill、rules/AGENTS.md，以及挂载 aux_pane 和 global 入口的 MCP App 侧栏迷你许愿调音台（单文件内联打包至 dist/app.html，支持试听、查看防倒字评分、点击段落 sendMessage 定向精修及唤起 127.0.0.1:8765 全屏工作台）。跑通 build 与 tests/smoke_mcp.mjs 协议握手测试后，将 WORKBOOK.md 中的 M5 勾选为 [x]。
  ```

---

### ✅ 阶段 M6：全链路硬门禁回归、内置浏览器视觉轨验收与盲审单生成（已完成）
- **手动切换设置**：新开 Antigravity 会话 → 选择 **`Gemini 4 Hydrogen`** → 档位锁死 **`High`**
- **核心核对点**：
  - [x] 运行 `python -m unittest discover -s "d:\ai\gemini\音乐\tests" -p "test_*.py" -v` 100% 通过
  - [x] 运行 `node "C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio\tests\smoke_mcp.mjs"` 100% 通过
  - [x] 启动本地工作台服务，调用内置浏览器打开 `http://127.0.0.1:8765` 实测许愿生成、四标签页切换、局部再许愿、单轨重抽与导出，确认暗色对比度清晰且浏览器控制台零报错，保存截图
  - [x] 生成标准 `_handoff/CURRENT_TASK.md` 只读红队盲审工单（供下一阶段 ChatGPT Plus Codex 使用）
- **复制粘贴启动指令**：
  ```text
  请阅读 d:\ai\gemini\音乐\AGENTS.md 与 d:\ai\gemini\音乐\WORKBOOK.md，执行【阶段 M6】双轨验收：1) 运行全部 Python 单测与 MCP 插件冒烟测试；2) 启动本地 127.0.0.1:8765 服务并用内置浏览器真实走查许愿成曲、三语防倒字歌词室、钢琴卷帘与五轨混音台交互，核查控制台零报错并截图；3) 按 SE-Collab 标准写入 d:\ai\gemini\音乐\_handoff\CURRENT_TASK.md（AUDIT 模式全仓红队盲审单），最后将 WORKBOOK.md 中的 M6 勾选为 [x]。
  ```

---

### ⏳ 阶段 M7：异构红队盲审（`GPT-6.2 Astra`）& 创作协同（`GPT-6.2 Sol` / `Opus 5.5`）
- **✅ M7A（跨平台代码盲审与闭环核销 —— 已完成）**：
  - [x] `GPT-6.2 Astra (High)` 完成三轮盲审与故障注入复验（`P0-01`..`P0-11`、`P1-01`..`P1-08`、`R2-01`..`R2-03`、`R3-01`、`P2-01` 全部关闭）；
  - [x] `P1-09` 完成闭环：剔除默认推理依赖非商用编码器的 `DiffRhythm 2`，实装 `.venv-gpu`（CUDA 12.8）与三组绿牌模型共 29 个 SHA-256 校验权重，全量 `84/84` 单测跑绿（归档于 `_handoff/FINAL_REVIEW_M7B_R3.md`）。
- **M7B（创作试玩与多模型各显神通）**：
  - **日常编曲与中文/日文初稿**：开 **`Gemini 4 Carbon (Medium)`**。
  - **地道英文俚语填词 & 爵士重配和声（经工作台「🤝 Plus 协同桥」）**：在 ChatGPT Plus 网页端选高性价比主力 **`GPT-6.2 Sol`**（写英文词开 **`Medium`** 保母语松弛度，算三全音替代爵士和弦开 **`High`**；消耗仅为 `Astra` 的 **1/4**，完全耐刷，别浪费 `Astra` 写普通歌词）。
  - **主打歌终稿灵魂点睛**（当 Prism 显示 `3p` 池剩余 `>= 30%` 时）：开 **`Claude Opus 5.5 (Medium)`**，仅把定稿的 8–12 句歌词交由它做一次 `<2K tokens` 的生活切片留白润色，再粘回工作台过 0-Token 防倒字与 Mora 门禁渲染成曲！

---

> **后续演进指南（v1.1 → v2.0）**：Phase 2 深度炼金管线、专业编曲扩展、插件 2.0 与桌面端商业化打包方案及各阶段「一键接棒启动指令」已归档至同目录 `ROADMAP.md`。
