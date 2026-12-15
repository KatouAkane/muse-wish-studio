# 音愿工坊 · MuseWish Studio

## v4.0 Phase D · 2026-12-14（v4.0 双轨验收封版）

**双轨独立验收通过并正式封版。** 全量测试 **165/165** 通过；空闲顺序复测单轨推子与包络热重混均 **24/24 轮低于 500 ms**（推子中位 **275.0 ms**，包络中位 **294.2 ms**）；双主题跨视口实机视觉终审零瑕疵通过。测试数据与设备覆盖范围见 [Phase D 验收记录](PHASE_D.md)。

### 实录、修音与授权声线

1. 先渲染当前编曲，左栏第三页「实录 / 哼唱」选择 vocal 或乐器轨，范围选择全曲或单段。戴耳机，一小节预备拍后开始录。4/4、3/4 和 6/8 的节拍器分别响 4、3、6 次。麦克风需要浏览器授权，默认关闭回声消除、降噪和自动增益，可独立开启环境降噪。AudioWorklet 按 AudioContext 样本时钟采集单声道 Float32 WAV，监听仅播放目标以外的未静音分轨。可拖入 WAV / FLAC，补录文件从所选段首开始，短文件余下部分补静音。原有哼唱转谱入口保留。
2. 正延迟提前录音，负值延后，范围 −150 至 +250 ms。瞬态辅助对齐以原轨的起音为参考，建议在没有明显共同节奏时关闭。门限范围 −90 至 −25 dB，使用平滑增益保留弱呼吸。每个轨道和范围组合保留最近三遍。点击 Take 会应用并试听，第四遍会淘汰最早一遍。局部补录在两端各做 18 ms 等功率交叉淡化。
3. Tab 03 切换「人声修音准」。音块边界跟随歌词音节或谱面，细线为 12 ms 步长的实测 F0。滑块按比例移动音高中心，起止保留滑音。拖动单块按半音提交，单次最多一个八度。倒谱声道包络和谐波重建保留原时长，无声帧保留原信号。多声部、气声和极短音可能误判。修音后重新运行 G1–G5，谱外移调可能触发 G5。零强度保留当前干声，不能撤回此前的修音。
4. 在引擎面板选择自有授权音色卡，回到实录页使用 OpenVoice V2。源音来自当前 vocal 干声，节点须确认同一张音色卡并返回独立人声。远程模式需在节点预置同 ID 的授权卡，确认后才上传。音色转换效果取决于模型、来源和录音质量。节点凭据使用既有本机配置，工程只记录音色 ID 和权重摘要。

[实录处理](studio_core/audio/live_recorder.py)和[修音器](studio_core/audio/pitch_tuner.py)通过[工作台 API](backend/phase_d.py)接入已有事务。GET vocal-pitch 返回音块与工程修订号，POST takes、vocal-tune、convert-recording 要求当前修订号。更改写入新音频代，dry/index.json 记录干声与录音摘要。混音推子可继续复用干声。保存原始录音备份，改编曲、引擎或采样率前建议先另建工程。

### 动态歌词 MV

Tab 04 打开「动态歌词 MV」。[浏览器通道](frontend/mv_exporter.js)读取 master.wav，以音频时钟计算 Canvas 帧，目标 60 fps。横屏 1080p / 4K 黑胶频谱、1080×1920 竖屏歌词卡、立绘缓推三种构图可切换。注音跟随修订后的读音。浏览器通过 MediaRecorder 实时录制，优先 H.264 / AAC MP4，回退 VP9 / Opus WebM。需保持页面前台，切后台或关闭弹窗会取消。实际编码帧率、容器与是否硬件加速由浏览器决定。

[离线通道](studio_core/export/mv_renderer.py)仅在系统 PATH 可找到 ffmpeg 时启用。没有内置或下载编码器。POST jobs/mv 返回 202，复用 /api/jobs/{id}/events 和 /cancel。使用固定参数数组、独立临时目录、ASS 逐字字幕及频谱滤镜。先尝试可用的 h264_nvenc，失败回退 libx264，校准到 −14 LUFS 后以 ALAC 封入 MP4。需要用户安装的 FFmpeg 支持相应滤镜、libass 和编码器。两种通道共用谱面时间窗，画面细节及编码格式有差异。

### 跨插件和 EP 发行

- [节拍分镜](studio_core/export/storyboard_grid.py)写出 beat_grid_storyboard.json，纳入单曲 ZIP 及 COMMERCIAL_PROVENANCE.json 的 files_sha256。时间戳从累计四分音符位置直接换算，6/8 每小节列六个八分音符。impact_peaks_ms 取鼓与贝斯 5 ms 能量上升峰。无干声摘要的旧版或独立导出使用已校验分轨。section_cuts 含段落能量、高潮标志与镜头建议。words 提供歌词、读音与起止毫秒。
- 许愿台导入 bunko-illustrator 的 visual_dna.json，选择角色后填入器物意象、身份、情绪与推荐曲风，显示推荐调式。仅在蓝图 provenance.character_profile 保存白名单字段。角色主色用于黑胶卡与 MV。可把授权原画预先放在 projects/_character_refs/，locked_ref_image 仅匹配该目录内的安全文件名。确认后在新工程保存 cover_art.png，其他位置可手动选图。JSON 限 256 KiB，图片限 32 MiB、16777216 像素，录音限 256 MiB、660 秒。所有后端素材读写经 safe_fs 核验。
- 顶栏「EP 专辑台」勾选 2–12 首已渲染且质检通过的单曲，上下调整顺序。默认 −14 LUFS，选配自然阶梯按平均段落能量最多降低 1.5 LU。留白 0.5–4 秒或等功率交叉淡化 0–6 秒，交叠须短于曲长一半。按 44.1 kHz 双声道输出，逐曲及连续文件复测 4 倍过采样真峰值，超过 −1 dBTP 即停止发布。
- [专辑母带](studio_core/export/album_mastering.py)逐曲读取已提交母带并校验摘要，在 projects/_albums/alb_时间戳_标题_随机串/ 发布编号 WAV、album_continuous.wav、album.cue、ALBUM_PROVENANCE.json、album.zip。CUE 以 75 帧/秒标记每首进入位置。证书包含源母带、采样、模型和 LoRA 记录及输出文件哈希。移除 signature_sha256 后，按键排序、紧凑分隔、保留 Unicode 的 UTF-8 JSON 计算 SHA-256 可核验内容完整性。授权须另行确认。

### Phase D 双轨验收标准

工程轨须通过 57 条 CC0 离线校验、Colab 源码同步、五个前端脚本语法、十二套曲风包、Phase 2 安装锁、三套启动器、完整 unittest、插件构建和两路 MCP 冒烟。性能基准执行普通与 --automation 两组各 24 轮，逐轮 HTTP 渲染均需小于 0.5 秒，并核对母带和九条分轨 SHA-256 及便携 DSP 的 G1–G5。完整实录提交、模型推理、全曲修音耗时另计。

视觉轨使用隔离工程检查两套主题、实录选轨和范围、Tab 03 音块与 F0、Tab 04 模板和注音、浏览器导出、无 FFmpeg 禁用状态和 EP 曲序。物理麦克风、真实授权卡及系统编码器需要另做设备实测。验收数据见 [Phase D 记录](PHASE_D.md)。

## v4.0 Phase C · 2026-12-14

[编剧与动机、时间轴自动化、采样扩展和 ACE-Step LoRA 使用说明](PHASE_C.md)

## v3.0 Phase B · 2026-12-14

### 从创作到发行

1. 双击 [start_desktop.bat](scripts/start_desktop.bat) 打开桌面工作台。Windows 有 Cargo 时启动 [Tauri v2](desktop-tauri/src/main.rs)，缺少 Cargo 时使用 Edge App。可指定 `--edge`、`--gpu` 或 `--build`。后端需要本仓库及可运行 Phase A 的 Python，GPU 另需已安装的独立环境。当前构建产出依赖工作区，未打包独立 Python 运行时。
2. 桌面守护会核对服务名及工程根目录。若已运行同一工作区的 `127.0.0.1:8765`，则沿用其 API 和 SSE。桌面自启的后端可按需启动本机 GPU，附着到现有后端时可用 `--gpu` 预启。退出会尝试向本机 `:8019` 发送 `/v1/free`，只回收本次托管的服务树。网页和侧栏仍可分别使用。
3. 在 Tab 02 字卡或 Tab 04 谱面点字，修改带调拼音、假名、连音或唱法。原词保留，PATCH 返回 G4 校验。Core 1 导唱、CosyVoice 2 时间戳歌词、MusicXML 第二行与 SVG 共用读音。多拍假名按 Mora 拆分发声。英语重音为启发式估算，生僻字需确认。文字前端的纠音结果不保证神经声学模型逐字读准。
4. Tab 04 切换简谱、五线谱和双谱对照，可直接打印 A4。发行目录和通过门禁的 ZIP 包含独立的 `lead_sheet.svg`、可切换的 `lead_sheet.html`、`score.musicxml` 和 SHA-256 文件清单。谱面按系统分页，高密度段落减至每行一小节。
5. `COMMERCIAL_PROVENANCE.json` 的 `acoustic_sample_packs` 记录实际触发的采样、音频和 SFZ 摘要。外部 `piano.sfz` 可配同目录 `piano.license`，内容为单个 MIT、Apache-2.0 或 CC0-1.0。未知许可标为 `NOASSERTION`。使用者需核实外部素材和声线授权。神经渲染的 `neural_model_checkpoints` 记录 Worker 回报的模型、权重及摘要，旧节点无记录时保留空数组。断网重混继承原始记录。移除 `signature_sha256` 字段后，对键排序、无多余空格、保留 Unicode 的 UTF-8 JSON 求 SHA-256 即可核对。该摘要校验内容完整性，不认证远端身份或素材权利。

### 算力和凭据

| AI 模型显存 | 应用档位后的配置 |
| --- | --- |
| Tier 0 · 未检出或低于 6 GB | Core 1 真采样与物理建模，可手动选择远程节点 |
| Tier 1 · 6 GB 至不足 16 GB | 默认 CosyVoice 2，模型单槽串行，ACE-Step 长曲分段等功率交叠，默认空闲 180 秒释放模型 |
| Tier 2 · 16 GB 及以上 | 默认 ACE-Step 1.5，最长 660 秒窗口，默认串接 Demucs v4 回填四轨 |

未指定的 4 至不足 6 GB、超过 10 至不足 16 GB 分别取较保守的 Tier 0、Tier 1。工作台可手动覆盖，侧栏显示档位并可切换引擎、释放 AI 模型显存。引擎修改校验工程修订号。探测优先读取本机 Worker，其次调用 `nvidia-smi`。本地默认模式不依赖云账户。

在引擎面板展开「远程 GPU / Colab 节点与 BYOK 接口配置」，保存后测速。地址和凭据只保存在当前用户的 `~/.musewish/providers.json` 或环境变量。配置目录限制访问，文件内容未加密。状态接口返回配置标志和掩码。替换地址时须重填密钥。可用 `MUSEWISH_REMOTE_GPU_URL`、`MUSEWISH_WORKER_TOKEN` 或 `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`OPENAI_MODEL` 成组覆盖。除本机回环调试外要求 HTTPS，拒绝重定向。LLM 兼容适配器提供结构化请求和探针，常规许愿不会自动调用付费接口。

[Colab Notebook](notebooks/musewish_colab_gpu_worker.ipynb) 内嵌 Worker 源码。仅在允许此类交互式 GPU 和隧道使用的环境运行，先核对 [Colab 使用限制](https://research.google.com/colaboratory/faq.html)。运行全部后将临时连接卡填入工作台，勿分享或保存含凭据的输出。安装复用 Phase 2 锁与权重校验，隧道程序按 [官方发布摘要](https://github.com/cloudflare/cloudflared/releases/tag/2025.8.1) 校验。更新 Worker 后执行 `python scripts/build_colab_notebook.py` 重建笔记本。

选择远程引擎后，将发送标题、歌词、编曲参数和引导音频。长引导文件超过 64 MiB 时先转成 24 kHz 单声道 PCM。新版 Worker 以心跳保持推理连接，按轨返回 WAV 并核对长度及 SHA-256。旧版接口保留 JSON 传输限制。只有完整校验通过后才发布干声世代。关闭节点后可调增益、声像、效果及母带，改谱或改音色需重新推理。

结束时点击「释放 Colab 实例」。鉴权后的 `/v1/shutdown` 或默认 30 分钟无请求且无任务会结束服务，笔记本顶层 `finally` 调用 [runtime.unassign()](https://github.com/googlecolab/colabtools/blob/main/google/colab/runtime.py)。释放请求和实际解绑分开，强制中断或平台错误后须查看运行时列表。普通本机显存释放按钮不会销毁云端会话。

### 双轨验收记录

- 2026-12-14 最终执行 `python -m unittest discover -s "d:\ai\gemini\音乐\tests" -p "test_*.py" -v`，原有 134 项加 Phase B 新增 11 项，**145/145 通过**，耗时 89.956 秒。含本机 Tier 2 和远程两种逐轨传输路径。新版 Worker 对本机 ACE-Step 的常规四轨渲染在 Tier 2 或超过 180 秒时使用逐轨传输，局部重绘保留原协议。
- 已安装的 `muse-wish-studio` 执行 `node scripts/build-ui.mjs` 和 `node tests/smoke_mcp.mjs`，六阶段通过。另从主仓运行 [侧栏引擎检查](plugin/tests/smoke_mcp.mjs)，通过 MCP 切换至 CosyVoice 2、读取档位并拒绝旧修订。已核对安装目录与仓库中客户端、服务端、构建脚本和依赖锁的 SHA-256 一致。临时工程均已清理，保留三个 `mw_20261207_*` 工程。

- 浏览器使用临时工程检查 1440×900、920×900 和黑曜石、暖铝双主题，切换三种谱面。点改「便」后，SVG 回显 `pián`。未执行实体打印。
- Windows x64、AVX2、9 轨、54.68 秒、6/8、44.1 kHz，`PYTHONHASHSEED=42`。运行 `python scripts/benchmark_remix.py --runs 24`，同步 HTTP 渲染 24/24 低于 500 ms，中位 292.0 ms、P95 461.9 ms、最慢 479.0 ms。另计 PATCH 后总耗时中位 385.8 ms。独立摘要和便携实现的母带、9 条分轨及 G1–G5 均一致。初测 14/24，与回归并行测量 11/24，负载会影响延迟。以上为白盒工程独立复测，非任意工程的延迟承诺。
- 30 条 CC0 录音共 8,387,877 字节、12 个曲风包、前端两个 JS 文件语法、44 个锁定包和 3 个模型仓库的安装前检查均通过。自研核心沿用 MIT。既有 GPU 依赖锁还包含 BSD、ISC 与 Unlicense 等宽松许可，不能将整个依赖树标作仅 MIT、Apache-2.0 和 CC0。
- 三个启动脚本的 `--check` 均通过。本机 RTX 5070 Laptop GPU 报告 7.96 GB，Worker 离线时独立探测为 8.0 GB，推荐 Tier 1。桌面检查使用临时端口和临时工程，验证启动、附着、访客退出、所有者退出及进程树回收。未安装 Cargo，已检查 Tauri 配置和 Edge 路径。原生编译、实际桌面关窗及 [GitHub Actions](.github/workflows/ci.yml) 云端执行未验证。
- [Phase B 回归](tests/test_phase_b.py) 使用回环 HTTP、模拟模型和临时权重，覆盖鉴权、凭据隔离、BYOK、读音、侧栏版本冲突、单人声及四轨下载、断开节点后重混与证书。Notebook 已检查 JSON、源文件一致性、顶层释放钩子和空输出。未向在线 Colab 或付费 API 发起任务，未验证实际云端安装、计费终止与声学准确率。

## v3.0 Phase A

[使用方法、音源来源、GPU 实测与验收检查点](PHASE_A.md) · 2026-12-13。下文保留 v2.5 历史基线。

## v2.5 开发与验收记录

2026-12-12 · 以 v2.0 动态编制、长曲和实时导演为基础。工作台使用 `http://127.0.0.1:8765`，本机 GPU 服务使用 `http://127.0.0.1:8019`。默认可独立使用白盒引擎。依赖和订阅池规则见 [AGENTS.md](AGENTS.md)。

## 一、本轮交付

### 工作台与侧栏

- 宽屏保留左栏、舞台和混音台。拖动分隔条调整大小，双击复位。720–1120 px 默认收起左侧许愿抽屉，低于 720 px 启用纵向滚动。导演消息栏在弹性容器中占位。两套主题保存在本地。
- LCD 支持 WebAudio 与母带 WAV 定位。预览波形根据编曲事件绘制，频谱和电平表取自播放信号。曲式卡片显示旋律和播放位置。卷帘缩放 0.5–2.5 倍，按轨读写扩展音符，常规鼓点与末小节过门分别编辑。
- 每个通道有垂直增益推子、六个旋钮、静音与独奏。主总线带压缩、左右声道电平和 M/S 复位。支持工程搜索、改名、克隆，使用 `Ctrl+Z`、`Ctrl+Y` 或 `Ctrl+Shift+Z` 操作已保存的工程历史。
- 反重力侧栏插件 `muse-wish-studio` 已同步本地图标、动态多轨试听、拍号与「AI 模型显存」释放操作。插件源码及构建产物位于用户插件目录，独立于主仓。

### 工程、任务与缓存

| 操作 | 接口与约束 |
| --- | --- |
| 后台渲染、导出 | `POST /api/projects/{id}/jobs/render` 或 `jobs/export` 返回 202。旧版同步入口继续可用，无 EventSource 时回退同步请求。 |
| 查询与取消 | `GET /api/jobs/{job_id}`、`GET /api/jobs/{job_id}/events` 和 `POST /api/jobs/{job_id}/cancel`。取消在安全检查点生效。提交后保留已发布结果。 |
| 局部编辑 | 工程路径下 `PATCH /blueprint`、`/sections/{sec_id}`、`/tracks/{track_name}`、`/meta` 及 `POST /duplicate`。保留段落锁与版本冲突 409。 |
| 双向历史 | `POST /undo`、`POST /redo`。最近 10 步保存于工程 `.history`，重新编辑后清除重做分支。历史和内部干声不进入发行包。 |
| 缓存重混 | 校验已提交分轨、干声 WAV 和索引的 SHA-256，以及编曲、音色、采样率等输入。只改混音时复用干声，重新生成母带与质检结果。校验失败退回完整合成。启动时回收失去有效租约的暂存目录。 |

### 作曲、炼金与发行

- 54 种音色支持按许愿词配器，可粘贴自有分段歌词。`4/4` 每小节 16 步，`3/4` 和 `6/8` 每小节 12 步。内部以四分音符为时间单位。拍号传递至哼唱、换曲式、段落转调、三语咬合、播放、离线渲染、SMF 与谱面。
- 使用 `python studio_cli.py validate-pack` 校验全部 12 套曲风包。新增 `bossa_jazz_cafe`、`lofi_tape_study`、`cinematic_orchestral`、`neo_cantopop_ballad`、`acoustic_fingerstyle`、`chiptune_arcade_loop`。
- GPU 单槽串行推理，默认空闲 180 秒卸载。`POST /v1/cancel` 发出取消信号，`POST /v1/free` 释放模型。显存不足时清理并返回可重试错误。ACE-Step 支持白盒引导和未锁段落重绘。OpenVoice V2 音色卡接受 5–15 秒授权干声，保存到 `projects/_personas/voices/`。
- `POST /v1/alchemy/separate-and-transcribe` 使用 Demucs v4 和 BasicPitch ONNX。将官方 `955717e8-8726e21a.th` 放在 `.phase2_models/Demucs/` 或 Torch 的 checkpoints 目录。工作进程加载前校验完整 SHA-256，推理时不联网下载。缺少权重时明确返回 `degraded=true`、`evaluated=false`，哼唱可回退本地单音检测。没有有效指纹时不声称完成 WAV 5-gram 比对。
- 正式发行 ZIP 增加 `score.musicxml`、`lyrics.lrc` 和 `COMMERCIAL_PROVENANCE.json`。证书列出其他发行文件的完整 SHA-256、引擎、曲风、蓝图摘要、原创性与质检状态。验证 `signature_sha256` 时移除此字段，按键名排序、紧凑分隔、保留 Unicode，以 UTF-8 计算 SHA-256。这是无密钥完整性摘要，无法验证签发者身份。原始素材及音色授权需另行留存。

## 二、后续验收与创作

### 🎵 阶段 M7B：三池协同标杆原创实战（零代码优先项）
- **核对清单**：
  - [x] 双端启动 `scripts\start_gpu_worker.bat`（`:8019`）与 `scripts\start_studio.bat`（`:8765`）
  - [x] 标杆曲 1：华语或中日混唱 City Pop / J-Rock（验证四声防倒字、日语 Mora 与 `CosyVoice 2` / `ACE-Step 1.5` 真机渲染）
  - [ ] 标杆曲 2：欧美 R&B（经顶栏「🤝 Plus 协同桥」交 `GPT-6.2 Sol` 打磨俚语词与爵士替代和声后导回）
  - [ ] 标杆曲 3：独立游戏动态循环配乐（开启 `game_loop_mode` 验证过零点无缝循环）

### 尚待验证或优化

- [x] 缓存干声重混。本机 9 轨、54.68 秒、6/8、44.1 kHz 工程连续更改和弦轨增益，48 次同步渲染请求全部低于 0.5 秒。此前同类请求为 2.10–3.44 秒。详见下方复测方法和适用范围。
- [x] P2.5 在 RTX 5070 Laptop GPU 上实测 12 秒引导音频第 4–8 秒重绘，两侧采样逐点一致。另以合成元音和低音实测分轨、转谱、5-gram 自匹配和 6/8 导入，识别出 13 个主旋律音程，自匹配报告碰撞，蓝图包含 `take_vocals`、`take_other`、`take_bass` 三条导入轨。
- [ ] P2.5 使用授权真人录音补充分轨与转谱准确率评估，覆盖多人声、强伴奏和无主唱场景。显存不足恢复和并发取消有模拟故障回归，未主动耗尽物理显存。
- [x] P3 神经干声回填和三语注音谱，见 v3.0 Phase A、B。
- [x] P4 侧栏引擎切换、BYOK 与远程 GPU 客户端，在线运行限制见 Phase B。
- [x] P5 Tauri v2 源码、Edge 降级、显存向导、CI 配置和溯源证书。编译与云端验证范围见 Phase B。

### 缓存重混复测

在 Windows x64、AVX2 和本机 Visual C++ x64 工具链下，从项目根目录运行以下命令。编译脚本只用本机工具。生成的动态库按 C 源文件的 SHA-256 前缀命名，不随源码提交。更换机器或修改内核后需重建。库缺失、CPU 不支持或启动前设置 `MUSEWISH_PORTABLE_DSP=1` 时，渲染自动使用 NumPy 和 SciPy。

```powershell
python scripts/build_mix_kernels.py
$env:PYTHONHASHSEED = "42"
python scripts/benchmark_remix.py --runs 48
```

基准在临时项目目录中启动本机 Uvicorn，使用 HTTP/1.1 连接。先完整合成一次，再逐次改变 `chords` 增益。每次从发送 `POST /api/projects/{id}/render` 到收齐响应计时，包括输入校验、混音、G1–G4、写盘回读和版本提交。冷启动与前置 `PATCH` 分开记录。

| 2026-12-12 本机实测 | 结果 |
| --- | --- |
| 首次完整合成 | 25.8241 秒 |
| 热缓存请求 | 48/48 低于 0.5 秒 |
| 最短 / 中位数 / P95 / 最长 | 0.3358 / 0.3912 / 0.4372 / 0.4903 秒 |
| 保存推子与渲染两次请求合计中位数 | 0.5304 秒 |
| 末次母带 | G1 为 −1.10 dBTP，G2 为 −13.9 LUFS |

- 快速路径适用于同进程中已缓存效果处理结果的白盒工程，复用前置效果和环境声，按原轨序累加未限幅的双精度声道。音量、声像、独奏和静音可以命中。倒换工程、修改效果、首轮合成、游戏循环和内存淘汰后不承诺同等耗时。效果缓存上限为 448 MiB。
- 每次从已提交版本读取并验证干声索引、全部干声和已渲染分轨的 SHA-256。热重混保留原干声所在版本，下一次直接校验该版本，避免反复复制干声。校验不符会丢弃预计算结果并重新合成。提交前回读暂存母带和每条分轨，逐个比对摘要。母带质检使用实际量化的 PCM16 样本，包括完整四倍过采样真峰值和 K 加权响度检测。
- 计时结束后，脚本使用 `hashlib` 独立复核最后一版母带和九条分轨，并对照便携路径的 G1–G4 结果。再用相同干声和效果缓存，经常规混音路径重新生成十个 WAV，对照完整文件的 SHA-256。本轮全部一致。

## 三、里程碑验收

本机本轮回归为 **126/126 通过**，unittest 计时 55.017 秒，含启动与退出共 61.502 秒。两个前端脚本、Phase 2 清单、两个启动器、12 套曲风包及侧栏构建与六阶段冒烟均通过。

从工作区根目录运行。单元测试发现模式按隔离测试类并行执行，设置 `MUSEWISH_TEST_WORKERS=1` 可串行复现。短工程用于事务和并发测试，默认时长、长曲、跨进程锁及真实发布路径单独覆盖。

```powershell
# 1. 前端脚本
node --check "d:\ai\gemini\音乐\frontend\studio.js"
node --check "d:\ai\gemini\音乐\frontend\web_synth.js"

# 2. Phase 2 锁清单与安装检查
python scripts/verify_phase2_lock.py --check-install

# 3. 双服务启动器自检
cmd /c scripts\start_studio.bat --check
cmd /c scripts\start_gpu_worker.bat --check

# 4. 全量回归
python -m unittest discover -s "d:\ai\gemini\音乐\tests" -p "test_*.py" -v

# 5. 插件构建和六阶段 MCP 冒烟
node "C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio\scripts\build-ui.mjs"
node "C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio\tests\smoke_mcp.mjs"
```

另行在浏览器检查宽屏、窄分屏和手机布局，验证双主题、抽屉、走带定位和混音交互。使用隔离工程验收，运行冒烟前后核对 `projects/`，保留用户工程与音色库。
