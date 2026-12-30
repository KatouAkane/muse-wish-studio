# 音愿工坊 · MuseWish Studio（Antigravity 双栖插件 v0.5.0）

本插件是 `<MUSEWISH_DATA_ROOT>`（MuseWish Studio）的 Antigravity 原生双栖扩展，与本地全屏 Web DAW（`http://127.0.0.1:8765`）共享同一套 `projects/` 工程目录。

## 包含能力
- **全能制作人 Skill (`skills/muse-wish/SKILL.md`)**：统一编排自然语言许愿成曲、局部再许愿、单轨重抽、三语防倒字修正、曲风学习与商用品质导出。
- **全局制作人宪章 (`rules/AGENTS.md`)**：护池配额纪律、100% MIT 洁净室红黑榜与三语去 AI 匠气红线。
- **侧栏迷你许愿调音台（MCP App，`aux_pane` + `global` 双入口）**：
  - 单文件内联打包至 `dist/app.html`（零外部 CDN，严格兼容 SEP-1865 隔离 CSP）
  - 内置 WebAudio 实时合成试听 + CSP 安全 WAV 渲染片段试听
  - G1–G5 QA 与三语防倒字 / 去 AI 套话评分仪表盘；G5 适用时显示结果，未评估不计作 0 分
  - 点击任意段落通过 `app.sendMessage` 发送定向精修指令至当前对话制作人
  - 一键拉起并打开 `http://127.0.0.1:8765` 全屏黑曜极光 Web DAW

v0.5.0 是仓库侧 MCP 插件版本。现有 11 个工具、应用资源地址和双入口不变；仓库中的构建及协议 smoke 不等于已安装到宿主、已部署或完成所有 M1 功能。

## 开发与验收命令
```powershell
npm.cmd ci
npm.cmd run build
node tests/smoke_mcp.mjs
```
