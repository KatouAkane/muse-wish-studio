# PROGRESS — `muse-wish-studio`（音愿工坊 · 双栖 AI 音乐与白盒 DAW 平台）

## 当前状态
- **最新完成**：`v4.0`（Phase C + Phase D）双轨验收封版并完成 **SE 工作区彻底对称迁入**（2026-12-15）——纯源码仓迁入 `projects/muse-wish-studio/`，歌曲资产与 `.venv-gpu` / `.phase2_models` 物理隔离于 `d:\ai\gemini\音乐\`；全量 **165/165** 项单测、57 条 CC0 真采样离线验签、两组 24 轮干声/包络热重混（**24/24 `< 500 ms`**，中位 `275.0 / 294.2 ms`）及 `.\check.ps1` / `.\sync-plugin.ps1` 全部跑绿。
- **下一里程碑**：`v5.0 Wave M1`（`< 0.4s` 写时复制秒级单字修音与补录 + WebMIDI/QWERTY 实时弹录与网页外部 SFZ 发声 + 真唱智能和声派生与 ACE 拆轨自动配平 + 四插件大闭环与侧栏 MCP 满血同步）。

## 里程碑路线图
- [x] **`v1.0–v2.5`｜100% MIT 白盒编曲内核、三语防倒字、`:8019` 8GB 单槽 GPU、动态 24 轨长曲、SSE 导演与 `< 0.5s` 干声热重混（126/126 PASS）**
- [x] **`v3.0`（Phase A + B）｜原声采样+物理建模双擎、唱功和声、G5 清晰度门禁、双模矢量领唱谱、Colab 自毁远程节点与 Tauri/Edge 桌面宿主（145/145 PASS）**
- [x] **`v4.0`（Phase C + D）｜原创词曲主创脑、5 模时间轴包络、57 条 CC0 采样与安全 LoRA、跟伴奏实录 3-Take、类 Melodyne 修音、双通道三模板 MV 与多曲 EP 母带台 + SE 分舱迁入（165/165 PASS）**
- [ ] **`v5.0 Wave M1`｜`< 0.4s` CoW 秒级修音补录 + WebMIDI/QWERTY 弹录与网页外部 SFZ 同步 + 真唱智能和声/ACE 配平 + Bunko/Comfy-Scratch/Flow 四插件直通与侧栏 MCP v5.0**
- [ ] **`v5.0 Wave M2`｜可视化绿牌模型断点下载/SHA-256 校验与外部 FFmpeg 向导 + 免 Python 绿色便携包构建器 + Tauri v2 安装包 CI/Release + 中英双语开源门面封版**

## 新会话 5 秒接力启动口令
> 在 Antigravity（`Carbon High`）打开 `d:\ai\gemini\Software Engineering` 工作区，输入：
> `请读取 projects/muse-wish-studio/PROJECT_RULES.md 与 PROGRESS.md，按 se-codex-handoff 规范编写并派发 muse-wish-studio v5.0 Wave M1 的 BUILD 施工单至 _handoff/muse-wish-studio/CURRENT_TASK.md。`
