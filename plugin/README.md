# 音愿工坊 · MuseWish Studio（Antigravity 双栖插件）

本插件是 `d:\ai\gemini\音乐`（MuseWish Studio）的 Antigravity 原生双栖扩展，与本地全屏 Web DAW（`http://127.0.0.1:8765`）共享同一套 `projects/` 工程目录。

## 包含能力
- **全能制作人 Skill (`skills/muse-wish/SKILL.md`)**：统一编排自然语言许愿成曲、局部再许愿、单轨重抽、三语防倒字修正、曲风学习与商用品质导出。
- **全局制作人宪章 (`rules/AGENTS.md`)**：护池配额纪律、100% MIT 洁净室红黑榜与三语去 AI 匠气红线。
- **侧栏迷你许愿调音台（MCP App，`aux_pane` + `global` 双入口）**：
  - 单文件内联打包至 `dist/app.html`（零外部 CDN，严格兼容 SEP-1865 隔离 CSP）
  - 内置 WebAudio 实时合成试听 + CSP 安全 WAV 渲染片段试听
  - 四维 QA（G1–G4）与三语防倒字 / 去 AI 套话评分仪表盘
  - 点击任意段落通过 `app.sendMessage` 发送定向精修指令至当前对话制作人
  - 一键拉起并打开 `http://127.0.0.1:8765` 全屏黑曜极光 Web DAW

## 开发与验收命令
```powershell
npm.cmd install
npm.cmd run build
node tests/smoke_mcp.mjs
```
