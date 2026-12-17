# 音愿工坊 · MuseWish Studio（v5.0.0 候选 / release candidate）

本地许愿式音乐工作台，支持分轨混音、实录补录与修音、歌词 MV 和 EP 母带。浏览器工作台默认在 `http://127.0.0.1:8765`，可选 Antigravity MCP App 与本机 GPU Worker（默认 `http://127.0.0.1:8019`）。

## 1. SE-Collab 目录拓扑

- **源码仓**：使用自己的工作区。不要把工程、音频、模型权重、密钥或字节码提交到 Git。
- **交接区**：在源码仓之外保存 `CURRENT_TASK.md`、`DONE.md`、`REVIEW.md` 和历史归档。
- **创作数据**：使用独立的数据根保存 `projects/mw_*`、风格和授权声线、GPU 环境与权重。可用 `MUSEWISH_DATA_ROOT` 指定数据根。
- **宿主插件**：验收后用 `sync-plugin.ps1` 同步；默认在当前 Windows 用户的 `.gemini\config\plugins\muse-wish-studio`，也可用 `-TargetDir` 指定。

## 2. 门禁、启动与宿主同步

```powershell
# 1. 单一硬门禁
powershell -NoProfile -ExecutionPolicy Bypass -File .\check.ps1

# 2. 启动桌面工作台（Tauri v2 或 Edge App）
.\scripts\start_desktop.bat

# 3. 单独启动 Web DAW（:8765）或可选 GPU Worker（:8019）
.\scripts\start_studio.bat
.\scripts\start_gpu_worker.bat

# 4. 验收后同步宿主插件并执行 MCP 冒烟校验
powershell -NoProfile -ExecutionPolicy Bypass -File .\sync-plugin.ps1
```

单句试听只生成选中歌词行的干声，不保存补录、不重混或替换母带；整曲提交另外执行混音、质检和落盘。模型管理仅在手动确认后传输；ModelScope 是否可用取决于实际路由、来源授权及校验，不能视为离线预装。FFmpeg 可使用本地路径和编解码器自检，能否用 NVENC 以本机实测为准。

Windows x64 免装 Python 便携包构建使用显式 Embeddable ZIP 和离线依赖。构建定义不是已发布安装包，Windows 桌面、GPU、音频设备和供应商链路需分别终审。

## English quick start

- Use Windows PowerShell and the launch commands above, or install `requirements.txt` into a Python 3.12 virtual environment and start the local source app with `python -B -m uvicorn backend.app:app --host 127.0.0.1 --port 8765`.
- With Python 3.12 and Node 22, run `npm ci --prefix plugin`, then `python -B scripts/check_portable.py`. Run `python -I -B scripts/benchmark_edit_v50.py` to measure 24 synthetic phrase previews and 24 whole-song edits per mode. No audio or keys are sent to providers by this benchmark.
- Phrase audition is dry and read-only. A full transaction renders stems and master, runs QA, and publishes an audio generation. Do not compare those two latency figures as if they measured the same result.
- The [Linux observation for a44ad9b](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/50004741738/job/154144627905) recorded phrase medians of 61.435 ms (punch) and 92.701 ms (retune), versus 1,792.181 ms and 1,792.809 ms for full transactions. This is synthetic CI evidence, not Windows 11/NVENC latency or real audio-device qualification. That retune series did not pass G5 in every trial.

应用、后端和插件源码使用 [PolyForm Noncommercial License 1.0.0](LICENSE)，不是 MIT。Third-party libraries, assets, and optional model weights are covered by their own terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

更多说明 / More: [ROADMAP.md](ROADMAP.md), [PHASE_A.md](PHASE_A.md), [PHASE_C.md](PHASE_C.md), [PHASE_D.md](PHASE_D.md).
