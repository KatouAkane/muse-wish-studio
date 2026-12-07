# 音愿工坊 · MuseWish Studio 工作区全局宪章（AGENTS.md）

本工作区（`d:\ai\gemini\音乐`）为**双栖许愿式 AI 音乐创作与白盒编曲平台**主仓库，同步联动反重力插件 `muse-wish-studio` 与本地全屏 Web DAW（`http://127.0.0.1:8765`），面向未来独立开发者商业化与 MIT 开源标准构建。

---

## 一、三大订阅池 ×「模型底座 + 推理档位」纪律（必守铁律）

1. **严禁自定义常驻 Agent 高倍耗额**：禁止创建 `.agents/agents/` 或启动常驻自定义子智能体；统一通过本文件 + 按需渐进加载 `muse-wish` Skill 组织能力。
2. **精确锁档与 `19:1` 非对称护池法则**：
   - **`Python 确定性脚本（0 Token 先行）`**：四声/日语 Mora/英语重音对齐、`lyric_style_linter.py` 套话扫描、SMF MIDI 编码、DSP 峰值/LUFS 门禁、旋律 N-gram 查重一律走本地 Python，严禁消耗大模型额度手算拍数。
   - **`Gemini 4 Carbon`（`Gemini` 主池，上限为 `High`）**：数理乐理/声部连接/DSP 算法与 `.wav` 原生多模态听审开 **`High`**；日常中/日/英三语歌词初稿锁 **`Medium`**（防过度推理匠气并省 ~40% 思考开销）。
   - **`Gemini 4 Neon`（`Gemini` 主池）**：复杂 Canvas/WebAudio 全屏前端视觉直开 **`XHigh` / `High`**；常规 JSON 局部二次许愿微调开 **`Medium`**。
   - **`Gemini 4 Hydrogen`（`Gemini` 主池）**：统一锁死黄金甜点档 **`High`**（不降低档防返工），承担秒级标签扩写、预设巡检与内置浏览器视觉轨验收。
   - **`Claude Opus 5.5 / Sonnet 5.5`（稀缺 `3p` 池，上限为 `High`，周容仅 ~1/19）**：严禁写常规代码！当本机遥测 `3p` 池 `< 30%` 时自动开启护池锁回落至 `Carbon/Neon`；仅在主打歌定稿时用 `Opus 5.5 (Medium)` 做 `<2K tokens` 一次性灵魂润词，或用 `Sonnet 5.5 (High)` 做高难双语混唱单句精修。
   - **`ChatGPT Plus`（外部独立池，小闪电 `priority` 加速由用户自行开关）**：区分 `Astra` 与 `Sol`（配额权重约 **4:1**）——研发收尾全仓异构红队盲审 (`AUDIT`) 用 **`GPT-6.2 Astra (High)`** 一锤定音；日常小复查及工作台「🤝 Plus 协同桥」刷地道欧美俚语词作（`Medium`）/ 爵士替代和声（`High`）用高性价比 **`GPT-6.2 Sol`**。
3. **2 轮无增益硬熔断 (`max_retries = 2`)**：门禁返修连续 2 轮评分净提升 `< 0.5` 立即保存 Checkpoint 抛回人工，严防死循环烧穿 5h 窗口。

---

## 二、商用级洁净室许可证红黑榜（Commercial Clean-Room Law）

1. **自研内核 100% MIT 洁净**：`studio_core/`、`backend/`、`frontend/`、`packs/` 保持 100% 原创 MIT 状态，正式代码零 `TODO` 占位空壳。
2. **红牌严禁引入（防传染/防侵权）**：严禁集成或拷贝 `Seed-VC (GPL-3.0)`、`Strudel (AGPL-3.0)`、`pedalboard (GPL-3.0)`、`MusicGen 权重 (CC-BY-NC)`、`DiffSinger 非商用社区声库 (CC-BY-NC-SA)`。
3. **绿牌可商用模型簇（独立进程/HTTP 解耦）**：Phase 2 仅挂载 `ACE-Step 1.5 (MIT)`、`OpenVoice V2 (MIT)` / `CosyVoice 2 (Apache-2.0)`、`Demucs v4 (MIT)`、`BasicPitch (Apache-2.0)`（已剔除默认推理依赖非商用 `OpenMuQ/MuQ-MuLan-large` 编码器的 `DiffRhythm 2`）。外部付费 API 与远程云算力仅在 `providers.py` 保留轻量抽象接口槽。

---

## 三、三语词曲审美与「去 AI 匠气」禁词红线

1. **三语咬合硬标准**：中文严查四声跃迁防倒字与十三辙；日语严格按 Mora（拗音合 1 拍、促音半拍切分、拨音/长音独立占拍）对拍；英语实词主重音必落强拍或切分重音位；句尾预留 `>= 0.5` 拍气口。
2. **零容忍陈腐套话（由 `lyric_style_linter.py` 拦截）**：
   - 中文禁词：`霓虹闪烁`、`命运的齿轮`、`心中的枷锁`、`代码与远方`、`星辰大海`、`灵魂的共鸣`、`编织着梦想`、`撕裂黑暗`。
   - 日语禁腔：生硬堆砌 `運命の歯車`、句尾机械连用伪翻译助词。
   - 英语禁词：`neon lights`、`shadows in the night`、`echoes of time`、`chains of fate`、`digital dreams`、`symphony of souls`。
   - **正面铁律**：坚持八分素白真句与具象生活物件（便利店收据、末班车扶手、半罐温汽水）承载情绪留白。

---

## 四、单一硬门禁与双轨验收命令

每次里程碑收尾必须真实跑绿以下全部门禁并通过浏览器视觉轨核验：
```powershell
python -m unittest discover -s "d:\ai\gemini\音乐\tests" -p "test_*.py" -v
```
