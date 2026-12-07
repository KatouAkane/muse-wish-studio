# 🗺️ 音愿工坊 · MuseWish Studio 后续开发与演进指导方案（v1.1 → v2.0）

> **当前基线锚点**：主仓已固定于 `v1.1.0-phase2-gpu-worker`（`88/88` 单测全绿，P0/P1/P2 清零，44 个 Python 依赖与 3 组商用绿牌模型共 29 个权重 SHA-256 实装就绪，`:8765` Web DAW 与 `:8019` RTX 5070 推理服务双端跑通）。后续所有迭代严守 `AGENTS.md` 的**三池非对称护池纪律**与 **100% MIT / Apache-2.0 商用洁净室红线**。

---

## 一、后续阶段与模型档位总览表（速查核对单）

| 阶段 | 状态 | 手动选择的平台 · 模型 · 推理档位 | 所属配额池 | 核心交付物边界 |
| :--- | :---: | :--- | :---: | :--- |
| **M7B** | `[ ]` | **日常初稿：`Gemini 4 Carbon (Medium)`**<br>**欧美词/重配：Plus `GPT-6.2 Sol (Medium/High)`**<br>**终稿点睛：`Claude Opus 5.5 (Medium)`** | `Gemini` / `Plus` / `3p` | 3 首标杆三语示范工程（中日流行/City Pop、欧美 R&B、独立游戏无缝循环曲），过 G1–G4 导出发行 ZIP |
| **P2.5** | `[ ]` | **算法核：`Gemini 4 Carbon (High)`**<br>**UI 联动：`Gemini 4 Neon (High)`** | `Gemini` 主池 | `:8019` 接入 `Demucs v4 + BasicPitch (ONNX)` 真机分轨转谱（打通 WAV 5-gram 原创查重 + 弹唱多音转谱）、`ACE-Step 1.5` 白盒引导翻奏（`Cover`）与段落重绘（`Repaint`）、自有歌手音色卡与一键显存释放 UI |
| **P3** | `[ ]` | **DSP/MIDI：`Gemini 4 Carbon (High)`**<br>**前端：`Gemini 4 Neon (XHigh)`** | `Gemini` 主池 | 神经网络高清人声干声回填五轨混音台（30 推子实时 EQ/侧链调音）、`3/4` & `6/8` 复合拍号与副歌转调、曲风包扩充至 12+ 套与 `validate-pack` 校验器、MusicXML / 三语注音谱 / `.lrc` 字幕导出 |
| **P4** | `[ ]` | **Antigravity · `Gemini 4 Neon (High)`** | `Gemini` 主池 | 双栖插件 `muse-wish-studio` 2.0（侧栏显存遥测与声学核切换）、按需激活 `providers.py` 三大 BYOK 环境变量接口槽（`CloudLLM` / `CloudMusic` / `RemoteGPU`） |
| **P5** | `[ ]` | **封装：`Gemini 4 Neon (High)`**<br>**验收：`Gemini 4 Hydrogen (High)`**<br>**封箱盲审：`GPT-6.2 Astra (High)`** | `Gemini` + `Plus` | 导出包内置 `COMMERCIAL_PROVENANCE.json` 商用溯源证书、Tauri v2（MIT/Apache-2.0）桌面端打包与硬件显存自动分级向导、GitHub Actions 四道 CI 硬门禁 |

---

## 二、分阶段技术方案与「一键接棒启动指令」

### 🎵 阶段 M7B：三池协同标杆原创实战（零代码优先项）
- **核对清单**：
  - [ ] 双端启动 `scripts\start_gpu_worker.bat`（`:8019`）与 `scripts\start_studio.bat`（`:8765`）
  - [ ] 标杆曲 1：华语或中日混唱 City Pop / J-Rock（验证四声防倒字、日语 Mora 与 `CosyVoice 2` / `ACE-Step 1.5` 真机渲染）
  - [ ] 标杆曲 2：欧美 R&B（经顶栏「🤝 Plus 协同桥」交 `GPT-6.2 Sol` 打磨俚语词与爵士替代和声后导回）
  - [ ] 标杆曲 3：独立游戏动态循环配乐（开启 `game_loop_mode` 验证过零点无缝循环）
- **一键接棒启动指令**（新开会话 → 选 **`Gemini 4 Carbon (Medium)`**）：
  ```text
  请阅读 d:\ai\gemini\音乐\AGENTS.md 与 d:\ai\gemini\音乐\ROADMAP.md，加载 muse-wish 技能执行【阶段 M7B】首支三语标杆原创主打歌制作：严守八分素白真句与零禁词红线，完成白盒编曲、0-Token 防倒字/Mora/重音门禁核验、Core 2 (:8019) 真机渲染与 G1–G4 正式发行包导出，并打开侧栏音愿迷你调音台供我试听。
  ```

---

### 🧪 阶段 P2.5：炼金管线真机深接与白盒潜空间引导（最高技术 ROI）
- **核心架构落点**：
  1. **WAV 分轨转谱与 5-gram 查重闭环**：在 `scripts/gpu_worker_server.py` 增加 `POST /v1/alchemy/separate-and-transcribe`（受 8GB 单槽显存锁与 `<= 80 MiB` 路径重解析点保护），联动 `studio_core/style_learner.py` 与 `studio_core/audio/alchemy_ingestor.py`，对上传 WAV 先用 `Demucs v4` 提取纯净人声轨，再用 `BasicPitch (nmp.onnx)` 转出主旋律音程指纹激活 WAV 级 5-gram 查重，并支持吉他/钢琴多声部弹唱转蓝图。
  2. **白盒潜空间引导翻奏与局部重绘**：扩展 `ACE-Step 1.5` 推理器支持以 Core 1 的 `master_whitebox.wav` 为潜空间引导源（`cover` 模式贴合钢琴卷帘旋律）及未锁定段落局部 `repaint`。
  3. **自有音色卡与显存面板**：支持 5–10 秒自有授权干声提取 `OpenVoice V2` / `CosyVoice 2` 音色卡存入 `projects/_personas/voices/`；在 `frontend/` 引擎弹窗新增一键 `释放显存 (/v1/free)` 按钮与实时显存占用展示。
- **一键接棒启动指令**（新开会话 → 选 **`Gemini 4 Carbon (High)`**）：
  ```text
  请阅读 d:\ai\gemini\音乐\AGENTS.md 与 d:\ai\gemini\音乐\ROADMAP.md，严格执行【阶段 P2.5】：1) 在 scripts/gpu_worker_server.py 新增受单槽显存锁与路径边界保护的 Demucs v4 + BasicPitch (ONNX) 分轨转谱端点，联动 style_learner.py 与 alchemy_ingestor.py 打通 WAV 参考源的 5-gram 原创查重与多声部弹唱转谱；2) 为 ACE-Step 1.5 增加基于白盒母带引导的 Cover/Repaint 能力及自有音色卡支持，并在前端引擎弹窗加入 /v1/free 显存释放按钮；3) 补充单测并跑绿全量硬门禁后勾选 ROADMAP.md 中的 P2.5 为 [x]。
  ```

---

### 🎛️ 阶段 P3：专业编曲能力深化与曲风资产包生态
- **核心架构落点**：
  1. **神经网络干声回填五轨混音台**：Core 2 人声输出同步写回独立高清干声分轨，使底栏五轨混音台（30 推子、三段 Biquad EQ、底鼓侧链闪避、立体声混响）可直接实时调音神经网络人声。
  2. **复合拍号与曲内转调**：在 `models.py`、`wish_composer.py`、`midi_writer.py` 支持 `3/4`、`6/8` 拍号及段落级升调（`section.key_override` + SMF `FF 59 02` 调号事件）。
  3. **曲风包扩充（6 → 12 套）与谱面导出升级**：新增 `bossa_jazz_cafe`、`lofi_tape_study`、`cinematic_orchestral`、`neo_cantopop_ballad`、`acoustic_fingerstyle`、`chiptune_arcade_loop` 六套 MIT 曲风包及 `validate-pack` 校验命令；`export_suite.py` 新增 `.musicxml`、三语注音谱与逐词 `.lrc` 字幕导出。
- **一键接棒启动指令**（算法步选 **`Gemini 4 Carbon (High)`**，前端步选 **`Gemini 4 Neon (XHigh)`**）：
  ```text
  请阅读 d:\ai\gemini\音乐\AGENTS.md 与 d:\ai\gemini\音乐\ROADMAP.md，执行【阶段 P3】：实现神经网络人声干声回填五轨混音台、3/4 与 6/8 复合拍号及副歌转调、扩充 6 套新 MIT 曲风包与 validate-pack 命令，并在 export_suite.py 新增 MusicXML 与逐词 LRC 导出。零 TODO、100% MIT 洁净室实现，跑绿全部单测后勾选 P3 为 [x]。
  ```

---

### 🔌 阶段 P4：双栖插件 2.0 与 BYOK 弹性云接口按需激活
- **核心架构落点**：
  1. 升级 `C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio` 侧栏迷你调音台支持显示 `:8019` 显存状态与一键切换 Core 1 / Core 2 引擎试听（跑绿 `node tests/smoke_mcp.mjs`）。
  2. 在保持默认零 API 费本地运行的前提下，为 `studio_core/providers.py` 预留的 `CloudLLMInterface` / `RemoteGPUWorkerInterface` 实现基于环境变量密钥的按需激活适配器（绝不将密钥写入 `project.json`）。
- **一键接棒启动指令**（新开会话 → 选 **`Gemini 4 Neon (High)`**）：
  ```text
  请阅读 d:\ai\gemini\音乐\AGENTS.md 与 d:\ai\gemini\音乐\ROADMAP.md，执行【阶段 P4】：升级双栖插件 muse-wish-studio 侧栏面板支持 Core 2 引擎状态与切换（跑通 build 与 smoke_mcp.mjs），并在 studio_core/providers.py 实现仅通过环境变量按需激活的 BYOK 云端/远程 GPU 适配器（默认保持零费用本地模式）。跑绿全量硬门禁后勾选 P4 为 [x]。
  ```

---

### 📦 阶段 P5：独立开发者商业化发行与自动化合规护城河
- **核心架构落点**：
  1. **商用溯源证书**：正式导出 ZIP 内自动生成 `COMMERCIAL_PROVENANCE.json`（记录曲风包 MIT 许可、禁词 0 命中、5-gram 原创查重结果、所用模型 SPDX 许可与权重 SHA-256 指纹）。
  2. **轻量化桌面打包与 CI**：采用 MIT/Apache-2.0 许可的 Tauri v2 封装 `:8765` 与 `:8019` 进程生命周期管理及首次启动显存自动分级向导（0GB 白盒档 / 6–8GB 单槽 Turbo 档 / 12GB+ 满血档），并补齐 `.github/workflows/ci.yml` 四道自动化门禁。
- **一键接棒启动指令**（封装选 **`Gemini 4 Neon (High)`**，视觉巡检选 **`Gemini 4 Hydrogen (High)`**）：
  ```text
  请阅读 d:\ai\gemini\音乐\AGENTS.md 与 d:\ai\gemini\音乐\ROADMAP.md，执行【阶段 P5】：1) 在 export_suite.py 正式发行包中生成带 SHA-256 签名的 COMMERCIAL_PROVENANCE.json 商用合规溯源证书；2) 构建 CI 四道硬门禁工作流与桌面端显存自动分级启动向导；3) 跑绿全量门禁并生成封箱终审单后勾选 P5 为 [x]。
  ```

---

## 三、每次里程碑收尾必跑的四道硬门禁

```powershell
# 1. Phase 2 商用锁文件与无传染依赖预检
python scripts/verify_phase2_lock.py --check-install

# 2. 双服务启动脚本无副作用预检
cmd /c scripts\start_studio.bat --check
cmd /c scripts\start_gpu_worker.bat --check

# 3. 全量 Python 单元、并发事务、文件边界与洁净室回归套件
$env:PYTHONDONTWRITEBYTECODE = "1"
python -m unittest discover -s "d:\ai\gemini\音乐\tests" -p "test_*.py" -v

# 4. 配套双栖插件 MCP 协议六阶段冒烟测试
node "C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio\tests\smoke_mcp.mjs"
```
