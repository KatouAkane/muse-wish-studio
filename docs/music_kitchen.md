# Wave 2.5 B 音乐任务与对白交换

四条命令都从 UTF-8 JSON 读取参数。输出目录必须是现有父目录下的新目录，放在源码树及插件树外。命令向标准输出写 JSON。示例中的文件放在外部工作目录。

## 生成 Colab 任务

```powershell
python -B studio_cli.py colab-music-kitchen --request song.json --out-dir ../jobs/song01
```

```json
{"engine":"ace_step_1_5","tier":"8GB","operation":"cover","duration_sec":120,"source_wav":"dry.wav","prompt":"quiet piano trio","lang":"ja"}
```

输出 `job.json`、`kitchen.py`、`kitchen.ipynb`。在 Colab 前置单元中将已审阅引擎的调用函数注册到 `music_workers[engine]`，函数接收整个任务字典并负责把结果写到持久存储。翻唱前将 WAV 放入工作目录。包内不带权重、安装器或推理服务。交互模式保持连接，只有命令行显式传入 `--overnight-auto-teardown` 才会在任务结束或失败时断开。既有 GPU Worker 的生命周期不变。

| engine | operation | tier |
| --- | --- | --- |
| ace_step_1_5 | song、cover、accompaniment | 8GB、L4、A100 |
| diffrhythm_2 | long_song | L4、A100 |
| heartmula | arrangement | L4、A100 |
| mmaudio | foley | L4、A100 |
| magenta_realtime | realtime_accompaniment、jam_stream | L4、A100 |
| yue2_3b | song、flat_master | L4、A100 |

`yue2_3b` 默认编码 Phase 4 Stage 1 实证护栏：`demucs_post_split: false`（零 Demucs 平坦暖母带，避免分轨相位伪影与呼吸抽动）、`sample_rate_hz: 48000`、`overnight_auto_teardown: false`（Colab 交互保活），支持 `ja` / `zh` / `en` 语种与 `lyrics_lines`；`flat_master` 模式禁止开启 `demucs_post_split: true`。

默认使用 L4 和该引擎的第一种操作。歌曲时长为 1–600 整秒，可提供 `lyrics_lines` 字符串数组，伴奏模式须留空。MMAudio 接收分镜时长和事件，用绝对帧序号定位 48 kHz 输出，结束采样不包含在事件内。

```json
{"engine":"mmaudio","storyboard":{"fps":24,"duration_frames":96,"events":[{"start_frame":30,"duration_frames":12,"prompt":"door latch clicks"}]}}
```

## Lyria 4 器乐参考

```json
{"prompt":"A 60-second soft string quartet","vocal_mode":"instrumental","lyrics_lines":[]}
```

```powershell
python -B studio_cli.py lyria4-reference --request reference.json
```

无预算只报价。确认后才可追加 `--approved-budget-usd 0.10 --out-dir ../jobs/ref01` 发出一次付费请求。密钥由进程环境 `GOOGLE_LYRIA_API_KEY` 提供，缺省时读取 `GEMINI_API_KEY`。请勿将凭据写入请求。使用 [Google Music Generation](https://ai.google.dev/gemini-api/docs/music-generation) 的 v1beta Interactions 接口。失败时不会自动重试，网络超时后先核对账单。输出 MP3 或 WAV 与 `receipt.json`（均含 `credit_pool: "flow_music_independent"`，标明 Flow Music 音乐积分池独立于 Google Flow 视频积分池）。器乐约束应用于输入，仍需试听模型结果。

### Stage 1 实证曲库路由（`FLOW_MUSIC_POOL_INFO`）

| 创作场景 | 推荐引擎 | 说明 |
| --- | --- | --- |
| 日语/中文/英文人声 + 吉他 OP/ED 母带 | `yue2_3b`（`flat_master`） | 48 kHz 零 Demucs 平坦暖母带，规避分轨相位抽动 |
| 纯器乐配乐 / BGM / 弦乐参考 | `Flow Music (Lyria 4)` | `credit_pool: "flow_music_independent"`，不消耗 Flow 视频积分 |
| 本机 8GB 显卡 / 快速编曲草稿 / 翻唱 | `ace_step_1_5` | 支持本机 8GB 档与快速迭代 |

## 声卡与双轨交换

```powershell
python -B studio_cli.py seiyuu-register --request cards.json --out-dir ../jobs/cast01
python -B studio_cli.py flow-v2-dialogue --request scene.json --out-dir ../jobs/edit01
```

注册输入只含 `cards` 数组，导出的 `voice_bank.json` 可直接用作场景的声卡部分。音色参考的 SHA-256 和商用授权由录入方核实。授权枚举为 `owned`、`licensed_commercial`、`CC0-1.0`、`MIT`、`Apache-2.0`。变调 ±12 半音、语速 0.5–2 倍由上游合成引擎执行。桥接读取已合成、同采样率的 PCM16/24/32 单声道或立体声台词，路径相对于场景文件。

以下示例需两段各 0.625 秒的 WAV，示意摘要请换成实际参考音频摘要。

```json
{
  "cards": [
    {"character_id":"aki","engine":"cosyvoice_2","lang":"ja","pitch_shift_semitones":0,"speaking_rate":1,"rights_tier":"owned","voice_ref_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
    {"character_id":"yuki","engine":"qwen3_tts","lang":"ja","pitch_shift_semitones":0,"speaking_rate":1,"rights_tier":"owned","voice_ref_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}
  ],
  "duration_frames":25,
  "sample_rate_hz":48000,
  "script":{"schema_version":"1.0","bar_frames_24fps":[],"breath_frames_24fps":[],"lines":[
    {"line_id":"C001","character_id":"aki","wav":"aki.wav","earliest_frame_24fps":0,"latest_frame_24fps":0,"zh":"嗯","ja":"うん"},
    {"line_id":"C002","character_id":"yuki","wav":"yuki.wav","earliest_frame_24fps":9,"latest_frame_24fps":9,"zh":"好","ja":"はい"}
  ]},
  "cuts":[
    {"cut_id":"C001","start_frame":0,"duration_frames":12,"audio_tail_ms":125},
    {"cut_id":"C002","start_frame":12,"duration_frames":13,"audio_lead_ms":125}
  ]
}
```

- 24 fps，最长 90 秒。镜头连续且从 0 开始，每镜一条主对白，默认以 cut_id 匹配 line_id，可在镜头中显式设置 line_id，静默镜填 null。剪辑模式在偏移后的镜头区间和台词窗口内最早一帧开始，不套用单轨 180 ms 间隔。越界、同角色自叠、超过两条并发轨或整轨静音均拒绝。
- 默认 48 kHz，也可用 44.1 kHz。两条 WAV 均从采样 0 开始。直接使用 `cut_audio_offsets.json` 作为 Flow v2 的同名字段。口型文件以角色为键，数组下标为帧号，采用能量估计。逐句起止采样和轨道摘要见 `dialogue_bridge.json`。
- 若已持有 Flow 的其他素材，在场景根部添加 `flow_base`，包含 `animatic_manifest_sha256` 和 `tracks`。后者为 V1_BG、V2_Char、V3_FX、A1_BGM_Ducked 四项，每项含 `path`（独立文件名）和 `sha256`。此时另输出完整 `flow_tracks.json`，按该清单将其他素材与双轨放在同一输入目录。Flow 负责核验外部素材和母带。

## 番剧后期分轨包与节拍表 v2（`anime-post-pack` · `BV1fhWf6bELE` 分离律）

```powershell
python -B studio_cli.py anime-post-pack --request post_pack.json --out-dir ../jobs/post01
```

```json
{"bgm_master":"chorus_15s.wav","dialogue_dry":"dialog.wav","room_tone_dbfs":-43.0,"room_tone_seed":42,"bpm":178.0,"title":"OP Chorus 15s"}
```

- 统一锁定 **48 kHz 立体声 PCM16**，输出分离母线：`bgm_master.wav`、`sfx_bus.wav`、`room_tone_48k.wav`（可配 `-48..-38 dBFS` 确定性滤波环境底噪，首尾 50 ms 升余弦淡入淡出零爆音，防止剪映/Premiere/Resolve 对白切口出现死寂数字静音）、可选 `dialogue_dry.wav`，以及末尾落盘的 `anime_post_stem_manifest.json`。
- `beat_grid_storyboard.json` 升级至向后兼容的 **`musewish-beat-grid/2`** 契约（保留全部 `MuseWish/beat-grid/1` 字段），补充 48 kHz 毫秒精度数组 `beat_times_sec`、`beat_times_ms`、`downbeat_times_sec`、`strong_cut_ms` 与 `duration_sec`，供 `flow-video-director` 零漂移卡点。
