# PROGRESS — `muse-wish-studio`（音愿工坊 · 双栖 AI 音乐与白盒 DAW 平台）

## 当前状态
- **最新完成**：**`Wave 1` 插件「制作人审阅台」桌面化重铸与实机 BUG 清零（2026-12-18）**——在 `v5.1.0-w2` 基线上重铸 `plugin/` MCP App 前端（不动 `frontend/` 独立 Web DAW，11 个 MCP 工具契约与 `5.0.0` 身份零变更）：
  - **4 项实机 BUG 清零**：解除 `960px` 单列死锁扩至 `~1600px` 宽屏宿主底色收边；取消 `lines.slice(0, 4)` 歌词截断并将歌词与四声/Mora 标注升格为中央主栏（`680–760px` 黄金阅读宽）；4+1 颗 QA 门禁灯并入吸顶走带条并折叠未适用 G5，抽屉内每条倒字/禁词附精确句位、建议改法与「定位句 / 一键试改 / 发给制作人修复」；右侧改为可拖拽调宽、可收起（`global`/`aux_pane` 独立 `localStorage`）的紧凑竖推子通道条。
  - **核心交互与双形态**：全宽段落结构地图 + 离线 SVG 波形缩略图 + 跳转与单段循环播放（`MiniWishSynth` 无缝循环 + `Space` 播停）；点击任意句浮出「再许愿 / 重抽 / 改词」行内浮条与 **A/B 版本试听对比**；空工程 4 条示例一键填充新手引导；`<= 520px` `aux_pane` 专享单线流（许愿 → 试听 → QA 状态灯 → 在全屏中打开）。
  - **Windows 11 双轨终审 PASS**：`.\check.ps1` 与 `python -B scripts/check_portable.py`（300 项单测含新增 `tests/test_wave1_producer_review_desk.py`、TS/MCP 冒烟、24/24 `< 500ms` G1 字节锁、零 `__pycache__`）全绿；真机 Chrome（`browser (Model="flash")`）实测深/浅双主题 × `1440×900` / `1280×720` / `460×840` + 空态引导全项通过（WCAG AA 最低对比度浅色 `5.17:1` / 暗色 diff `6.11:1`，0 Console 报错、0 表单告警、0 外网请求）。

## 里程碑路线图
- [x] **`v1.0–v4.0`**｜白盒编曲内核、三语防倒字、57 条 CC0 采样、跟伴奏 3-Take、类 Melodyne 修音、双通道 MV 与 EP 母带台
- [x] **`v5.0.0`（`G1→G13` Stage 2 收官）**｜前后端模块化 TS 重铸、CoW 修音补录、魔搭 SHA-256 断点续传、本机 FFmpeg NVENC 向导、干声单句实时试听与 Windows x64 确定性便携构建器（279 测试 PASS）
- [x] **`v5.1.0-w2`（`Wave Plus W1+W2 · G16/G18/G21/G23`）**｜离线番剧 24fps 节拍拉片、对白侧链闪避、多角色独立口型时间轴与 `ASS/VTT` 字幕（298 测试 PASS）
- [x] **`Wave 1`（插件「制作人审阅台」）**｜`plugin/` 宽屏三区重铸、全宽段落地图单段循环、中央完整歌词行内浮条 + A/B 对比、可折叠竖推子混音台与 `aux_pane` 单线流（300 测试 + 真机双主题验屏 PASS）

## 新会话 5 秒接力启动口令
> 在 Antigravity 打开工作区，输入：
> `请读取 projects/muse-wish-studio/PROJECT_RULES.md 与 PROGRESS.md，确认 Wave 1 插件制作人审阅台基线并规划 Wave 2（独立 Web DAW frontend/ 优化）。`
