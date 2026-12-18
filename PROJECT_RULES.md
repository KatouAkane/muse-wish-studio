# PROJECT_RULES — `muse-wish-studio` 项目宪法（v5.1 · Wave Plus W2 契约冻结）

> **定位**：面向 Antigravity（Windows 11 + **NVIDIA GeForce RTX 5070 Laptop GPU 8GB VRAM**）与本地全屏 Web DAW（`http://127.0.0.1:8765`）的**双栖许愿式 AI 音乐创作、真人实录修音、番剧音轨拉片/对白闪避与 EP 专辑母带平台**（仓库源码遵循根目录 `PolyForm Noncommercial License 1.0.0`，第三方依赖与创作者产出坚持 100% MIT/Apache-2.0/CC0-1.0 洁净室商业合规，见 `THIRD_PARTY_NOTICES.md`），通过开放文件协议松耦合打通 `bunko-illustrator`、`dsh-plugin-comfy-scratch` 与 `flow-video-director`。

---

## 1. 研发源码与创作资产彻底对称隔离红线（SE Physical Isolation）

1. **目录职责一刀切**：
   - **纯源码研发仓**：`<WORKSPACE_ROOT>/projects/muse-wish-studio/`（独立 Git 仓，仅存 `studio_core/`、`backend/`、`frontend/`、`packs/`、`plugin/`、`desktop-tauri/`、`notebooks/`、`scripts/`、`tests/` 与工程文档；**严禁**在源码仓内生成 `projects/`、`.musewish-control/` 或 `__pycache__/`）。
   - **创作数据与 GPU 权重盘**：`<MUSEWISH_DATA_ROOT>`（由 `studio_core.safe_fs.resolve_data_root()` 自动解析，存放用户歌曲工程 `projects/mw_*`、风格音色库 `projects/_personas/`、独立 CUDA 虚拟环境 `.venv-gpu/` 与绿牌模型权重 `.phase2_models/`）。
   - **宿主插件镜像**：`~/.gemini/config/plugins/muse-wish-studio/`，**仅在双轨验收 `PASS` 并 `git commit` 后由 `.\sync-plugin.ps1` 事务镜像同步**；Codex 施工（`BUILD`）与审计（`AUDIT`）阶段**严禁**触碰 `~/.gemini/config/**` 或运行 `sync-plugin.ps1`，亦严禁篡改 `~/.gemini/config/config.json`。
2. **测试完全临时隔离**：所有单测与 `.\check.ps1` 统一在自动清理的系统 `%TEMP%` 目录下以 `python -B` 运行，**严禁读写或删除真实用户歌曲工程**。

---

## 2. 仓库协议与第三方依赖洁净室合规（PolyForm Repo + Clean-Room Dependencies）

1. **协议边界与零空壳铁律**：
   - **仓库源码协议**：本仓库整体源码采用根目录 `LICENSE` 指定的 **`PolyForm Noncommercial License 1.0.0`**（防止商业倒卖）；创作者使用本工具产出的原创词曲/音频/工程归创作者自由使用（详见 `THIRD_PARTY_NOTICES.md`）。
   - **依赖与素材洁净室**：`studio_core/`、`backend/`、`frontend/`、`packs/`、`plugin/`、`desktop-tauri/` 仅引入宽松开源（MIT / Apache-2.0 / BSD）依赖，正式代码零 `TODO` / `FIXME` / `XXX` 占位；内置 57 条真采样保持 100% `CC0-1.0` 离线 SHA-256 可复现校验（`scripts/build_cc0_sample_bank.py --verify`）。
   - **红牌永久封杀**：严禁引入任何传染性开源协议或非商用依赖、权重及内置编码器二进制（严禁在仓库内置或静默下载 `ffmpeg.exe`，仅按需通过 `shutil.which("ffmpeg")` 或用户显式配置的外部路径子进程调用）。
   - **绿牌解耦模型簇（`:8019` 独立进程 / Colab 隧道）**：仅挂载 `ACE-Step 1.5 (MIT)`（LoRA 严格白名单锁死纯 `.safetensors`，拒绝一切 Pickle 权重格式）、`OpenVoice V2 (MIT)`、`CosyVoice 2 (Apache-2.0)`、`Demucs v4 (MIT)`、`BasicPitch (Apache-2.0)`。
2. **文件系统与凭据零泄漏**：
   - 所有跨目录/上传读写必须经 `studio_core/safe_fs.py`（Windows 句柄身份钉死、重解析点/符号链接阻断、原子替换与大小/格式头校验）。
   - BYOK / 远程 GPU 令牌仅存 `~/.musewish/providers.json`（用户目录 ACL 保护）或环境变量，**严禁**写入 `project.json`、日志或导出 ZIP；Colab 脚本顶层强制包裹 `try: ... finally: runtime.unassign()`。

---

## 3. 三语词曲审美、五维声学门禁与 `< 0.5s` 热重混铁律

1. **0-Token Python 确定性先行 & 2 轮熔断**：中文四声防倒字与十四韵部、日语 Mora 切分（`檸檬` 保持排除于汉字词表以维持负向校准契约）、英语实词重音对齐、SMF MIDI、DSP 混音与 `G1–G5` 五维门禁全部走本地 Python 确定性计算；自动返修连续 **2 轮**净提升 `< 0.5` 立即熔断交人工。
2. **零容忍陈腐套话（`lyric_style_linter.py` P0 拦截）**：严禁出现 `霓虹闪烁`、`命运的齿轮`、`心中的枷锁`、`代码与远方`、`星辰大海`、`灵魂的共鸣`、`编织着梦想`、`撕裂黑暗`、`運命の歯車`、`neon lights`、`shadows in the night`、`echoes of time`、`chains of fate`、`digital dreams`、`symphony of souls`。
3. **硬件显存与性能门禁**：
   - RTX 5070 Laptop 8GB 单槽串行推理，默认空闲 `180s` 自动卸载释放；
   - 9 轨 54.68s 44.1kHz 基准下，单轨推子与 `VOL/PAN` 包络热重混（`scripts/benchmark_remix.py --runs 24 [--automation]`）必须满足 **24/24 `< 500 ms`** 且独立回读 SHA-256 与便携 DSP `G1–G5` 一致。

---

## 4. 双主题工业级 Web DAW 设计系统契约（UI Design Tokens）

凡触碰 `frontend/` 或 `plugin/src/` 的工单，必须严格遵守以下视觉与兼容不变量：
1. **双主题色板 Token（WCAG AA 对比度 `>= 4.5:1`）**：
   - **黑曜石暗夜（`:root`）**：`--bg-void:#0d1011`、`--bg-chassis:#191d1f`、`--bg-panel:#212628`、`--bg-elevated:#2d3336`、`--bg-input:#131719`、`--text-primary:#ecedeb`、`--text-secondary:#bdc5c7`、`--aurora-cyan:#83d6d0`、`--aurora-amber:#edbb69`、`--aurora-emerald:#81cca0`、`--aurora-red:#e58e78`。
   - **暖铝白昼（`:root[data-theme="silver"]`）**：`--bg-void:#b1b3b1`、`--bg-chassis:#deded9`、`--bg-panel:#ecece7`、`--bg-elevated:#f7f6f0`、`--bg-input:#f9f8f3`、`--text-primary:#202729`、`--text-secondary:#384748`、`--aurora-cyan:#086960`、`--aurora-amber:#915c0d`、`--aurora-emerald:#227144`、`--aurora-red:#9c3927`（电平空槽 `#b9bebc`）。
2. **反俗套与契约硬约束**：
   - **零彩色 Emoji**（全站 HTML/JS/MV Canvas 帧严禁 `[\U0001f300-\U0001faff]`，统一使用 `1.5px` 单色矢量 `.glyph` SVG）、**零外部 CDN**、禁止 `transition: all`、`<select>` 严禁设 `display: block`；
   - 所有 DOM 读取必须带 `?.` 可选链以兼容 `tests/test_v25_studio_ui_architecture_and_alchemy.py` Node `vm` 假 DOM 沙盒；
   - GPU 显存指示器固定使用中文 **「AI 模型显存」**；静态资源保持 `_NoCacheStaticFiles`（`Cache-Control: no-cache`）与 `?v=...` 版本号；适配 `1440×900` / `920×900` 零横向溢出及 MV `16:9` / `9:16` 零文字碰撞。

---

## 5. 四插件开放文件协议与单一硬门禁

1. **跨插件开放文件协议（零私有硬耦合）**：
   - **`bunko-illustrator`**：只读解析 `visual_dna.json` / `.character-card.json` 白名单角色意象、色板与安全原画；
   - **`dsh-plugin-comfy-scratch`**：导出专辑/单曲封面 `.csrecipe.json` 安全积木配方（锁死 RX 9070 XT / RTX 5070 防死锁参数与 `review_first`）；
   - **`flow-video-director`**：产出 `MuseWish/beat-grid/1`（`beat_grid_storyboard.json`）、`anime_timing_grid.json`、`dialogue_mix_manifest.json` 及合规 `video_project.json` 至 `<VIDEO_PROJECTS_ROOT>/<slug>/`（默认 `quote_budget.approved_by_user: false` 严守 Gate 0 事前报价红线）。
2. **单一硬门禁命令**：
   - **Windows 本机**：`powershell -NoProfile -ExecutionPolicy Bypass -File .\check.ps1`
   - **Linux 云端沙盒（`Dot` / CI）**：`python3 -B scripts/check_portable.py`
