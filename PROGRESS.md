# PROGRESS — `muse-wish-studio`（音愿工坊 · 双栖 AI 音乐与白盒 DAW 平台）

## 当前状态
- **最新完成**：**`v5.1.0-w2`（`Wave Plus W1+W2 · G16/G18/G21/G23` + Windows 11 双轨终审封版）**（2026-12-18）——在 `v5.0.0` 基线上新增纯 Python+NumPy 离线番剧音轨拉片与对白混音引擎：
  - **`G16`**：参考 WAV 节拍/段落能量拉片器（`studio_core/anime_timing.py`，`studio_cli.py ingest-audio` → `anime_timing_grid.json`）、侧链平滑自动闪避混音器与响度计量（`anime_dialogue.py`、`anime_loudness.py`，BGM `-6~-9 dB` 零咔哒闪避、母带 `-14.0 ± 1.0 LUFS` / `<= -1.0 dBTP`）及 24fps 三态口型提取；
  - **`G21`**：多角色防抢话对白时间轴编排器（`dialogue_timeline.py`，`>= 180 ms` 换气隔离 + 说话者/倾听者独立 `mouth_track_24fps`）与 Aegisub `ASS` / `WebVTT` 番剧字幕生成器（`dialogue_subtitles.py`、`anime_audio_cli.py`）；
  - **Windows 11 终审与规则纠偏**：Windows 11 `.\check.ps1` **298 项单测全绿**（TS/bundle/MCP/CC0 57 采样全通，Cache remix DSP+QA `0.090s`、HTTP `0.149s`，零 `__pycache__`）；修正 `PROJECT_RULES.md` 与 `plugin/rules/AGENTS.md` 中“全仓 MIT”口径冲突，明确区分仓库源码 `PolyForm Noncommercial 1.0.0` 与依赖/产物洁净室合规，并清理硬编码个人路径。
- **诚实实测边界**：G21 同机 24 次双模性能棘轮与公网大模型下载未在本轮实跑；G23 合成 6 卡混音主轨已通过机器量化验收，原生双遍听音复核由仓主在本机完成。

## 里程碑路线图
- [x] **`v1.0–v4.0`**｜白盒编曲内核、三语防倒字、57 条 CC0 采样、跟伴奏 3-Take、类 Melodyne 修音、双通道 MV 与 EP 母带台
- [x] **`v5.0.0`（`G1→G13` Stage 2 收官）**｜前后端模块化 TS 重铸、CoW 修音补录、魔搭 SHA-256 断点续传、本机 FFmpeg NVENC 向导、干声单句实时试听与 Windows x64 确定性便携构建器（279 测试 PASS）
- [x] **`v5.1.0-w2`（`Wave Plus W1+W2 · G16/G18/G21/G23`）**｜离线番剧 24fps 节拍拉片、对白侧链闪避、多角色独立口型时间轴与 `ASS/VTT` 字幕（298 测试 + Windows 11 终审 PASS）

## 新会话 5 秒接力启动口令
> 在 Antigravity 打开工作区，输入：
> `请读取 projects/muse-wish-studio/PROJECT_RULES.md 与 PROGRESS.md，确认 v5.1.0-w2 封版基线并规划下一阶段任务。`
