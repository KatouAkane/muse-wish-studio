# 音愿工坊 · MuseWish Studio（`muse-wish-studio` · v4.0）

**100% MIT 洁净室双栖许愿式 AI 音乐创作、真人实录修音、动态歌词 MV 与多曲 EP 母带平台**，联动 Antigravity 侧栏迷你调音台（MCP App）与本地全屏 Web DAW（`http://127.0.0.1:8765`）及 RTX 5070 8GB 单槽 GPU Worker（`http://127.0.0.1:8019`）。

---

## 1. SE-Collab 彻底对称目录拓扑

- **纯源码研发仓**：`d:\ai\gemini\Software Engineering\projects\muse-wish-studio\`（Git 工作树零歌曲、零字节码污染）
- **分舱交接区**：`d:\ai\gemini\Software Engineering\_handoff\muse-wish-studio\`（`CURRENT_TASK.md` / `DONE.md` / `REVIEW.md` / `archive/`）
- **创作数据与 GPU 权重盘**：`d:\ai\gemini\音乐\`（`projects/mw_*` 用户歌曲、`projects/_personas/` 风格与授权声线、`.venv-gpu/` CUDA 12.8 环境、`.phase2_models/` 绿牌权重与扩展 SFZ）
- **宿主插件镜像**：`C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio\`（仅在验收 `PASS` 并提交后经 `.\sync-plugin.ps1` 同步）

---

## 2. 一键门禁、启动与宿主同步命令

```powershell
# 1. 单一硬门禁（git diff --check + PS1 AST + 5 前端 JS + 57 CC0 采样 + 12 曲风包 + 隔离临时目录 165 单测 + 零 __pycache__）
powershell -NoProfile -ExecutionPolicy Bypass -File .\check.ps1

# 2. 启动桌面工作台（有 Cargo 走 Tauri v2，否则自动走 Edge App 窗口托管）
.\scripts\start_desktop.bat

# 3. 单独启动全屏 Web DAW (:8765) 与本机 8GB 单槽 GPU Worker (:8019)
.\scripts\start_studio.bat
.\scripts\start_gpu_worker.bat

# 4. 封版后同步至 Antigravity 宿主插件目录并执行隔离 MCP 冒烟校验
powershell -NoProfile -ExecutionPolicy Bypass -File .\sync-plugin.ps1
```

详细操作说明与版本演进记录见 [ROADMAP.md](ROADMAP.md)、[PHASE_A.md](PHASE_A.md)、[PHASE_C.md](PHASE_C.md) 与 [PHASE_D.md](PHASE_D.md)。
