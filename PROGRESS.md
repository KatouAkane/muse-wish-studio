# PROGRESS — `muse-wish-studio`（音愿工坊 · 双栖 AI 音乐与白盒 DAW 平台）

## 当前状态
- **最新完成**：**`v0.5.4`（全仓默认零暴露加固：环境变量解耦数据/工程目录、Colab Notebook 同步重编译与隐私红线单测，334 项全绿）**（2026-12-30）——`frontend/`（`361,397 B`）、`plugin/`（`468,721 B`）与 AVX2 内核零改动：
  - **`YuE2-3B` 零 Demucs 暖母带引擎（`colab_music_kitchen.py`）**：新增 Apache-2.0 `yue2_3b`（`L4`/`A100` 独占，硬拒 `8GB`，默认 `demucs_post_split=False`、`sample_rate_hz=48000`、`overnight_auto_teardown=False`），同步补齐 `THIRD_PARTY_NOTICES.md` 与 `lyria4_byok.FLOW_MUSIC_POOL_INFO` 独立积分池元数据；
  - **番剧分轨空间底噪包与 48kHz 节拍 v2（`anime_post_pack.py` / `storyboard_grid.py`）**：确定性合成零爆音 `room_tone_48k.wav` 与分轨清单（`anime-post-pack` CLI），升级 `musewish-beat-grid/2`（兼容 v1 并补齐 `beat_times_ms`/`strong_cut_ms`）；
  - **Windows 11 独立终审与跨仓 E2E PASS**：独立复跑 `.\check.ps1` **333 项**（`330` 过/`3` 跳过，`0` `__pycache__`）全绿；AVX2 24 轮复测 `native_dsp: true`（`fader` 中位 `297.889 ms` / `volume_pan` 中位 `311.532 ms`，24/24 `<500 ms`，25/25 逐字节一致）；跨仓活体 E2E（`beat_grid_storyboard.json v2` + `room_tone_48k.wav` 喂入 `flow-video-director v0.4.6`）PASS。
  - **诚实边界**：真实 Lyria 4 联网、真实 Colab `YuE2-3B` / `Magenta RealTime` 推理与真实 NLE 听感留待实战联测。

## 里程碑路线图
- [x] **`legacy/v1.0–v4.0`**｜白盒编曲内核、三语防倒字、57 条 CC0 采样、跟伴奏 3-Take、类 Melodyne 修音、双通道 MV 与 EP 母带台
- [x] **`legacy/v5.0.0`（Stage 2 收官）**｜前后端模块化 TS 重铸、CoW 修音、魔搭断点续传、FFmpeg NVENC 向导、干声试听与 Windows 便携构建器
- [x] **`legacy/v5.1.0-w2`（Wave Plus W1+W2）**｜离线番剧 24fps 节拍拉片、对白侧链闪避、多角色口型时间轴与 `ASS/VTT` 字幕
- [x] **`legacy/v5.1.1-wave1-desk.1`**｜宽屏三区插件「制作人审阅台」、全宽段落地图、完整歌词浮条与 356px 零横滚混音台
- [x] **`legacy/v5.2.0-wave2-daw`**｜独立 Web DAW 重铸、44px 单行顶栏、黑曜石/暖纸银白双主题与 6 项 P1 清零（300 测试 PASS）
- [x] **`v0.5.0`（`train/wave2.5-a`）**｜版本号归零 `0.5.0` 与 `legacy/` 归档、AVX2 `native_dsp: true` 24 轮实测、`aux_pane` 安全区与三项门禁补盲（303 测试 PASS）
- [x] **`v0.5.1`（`train/wave2.5-b`）**｜开源 Colab 四引擎音乐后厨、`Lyria 4` BYOK 纯器乐参考轨与 `CosyVoice 2`/`Qwen3-TTS` Flow v2 双对白桥（316 测试 + AVX2 + 跨仓 E2E PASS）
- [x] **`v0.5.2`（`train/wave3-a`）**｜`Magenta RealTime` 第 5 引擎与 `google-colab-cli` PowerShell 终端直驱（325 测试 + Edge 2/2 + AVX2 `native_dsp: true` PASS）
- [x] **`v0.5.3`（`train/wave3.5-a`）**｜`YuE2-3B` 第 6 引擎、`Flow Music Lyria 4` 独立池、空间底噪分轨包与 `musewish-beat-grid/2`（333 测试 + AVX2 24 轮 + Flow 跨仓 E2E PASS）
- [x] **`v0.5.4`（零暴露加固）**｜全仓个人路径清零并全面切换 `MUSEWISH_DATA_ROOT`/`MUSEWISH_PROJECTS_DIR`/`MUSEWISH_WORKSPACE` 环境变量、同步重编译 Colab Notebook、新增 `test_privacy_hygiene.py`（334 测试全绿）

## 新会话 5 秒接力启动口令
> 在 Antigravity 打开工作区，输入：
> `请读取 projects/muse-wish-studio/PROJECT_RULES.md 与 PROGRESS.md，确认 Wave 2 独立 Web DAW 基线并规划下一阶段任务。`
