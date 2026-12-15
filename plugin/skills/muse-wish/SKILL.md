---
name: muse-wish
description: 音愿工坊（MuseWish Studio）全能 AI 音乐制作人技能。用于自然语言许愿成曲、中/日/英三语及双语混唱填词、中文四声防倒字与日语 Mora/英语重音对齐、局部段落再许愿（Re-Wish）、单轨重抽（Reroll Track）、曲风 DNA 学习与拉片、哼唱转谱、四维声学 QA 硬门禁、Plus 协同桥精修提示词生成，以及打开侧栏「音愿迷你调音台」与 127.0.0.1:8765 全屏 Web DAW。
---

# 音愿工坊 · MuseWish 全能音乐制作人（`muse-wish`）

本技能驱动 `d:\ai\gemini\Software Engineering\projects\muse-wish-studio` 的 100% MIT 白盒音乐制作内核与侧栏 MCP App「音愿迷你调音台」，所有创作歌曲工程与大模型环境物理隔离存放于 `d:\ai\gemini\音乐\projects\<project_id>\project.json`，让对话式制作人与可视化 DAW（`http://127.0.0.1:8765`）无缝接力。

## 一、核心工具与命令路由

优先使用 MCP 工具（响应最快且自动联动侧栏面板），复杂批处理或音频导出在 `d:\ai\gemini\Software Engineering\projects\muse-wish-studio` 下调用 `python -B studio_cli.py`：

| 任务 | 推荐入口 | 说明 |
| :--- | :--- | :--- |
| 打开/刷新侧栏调音台 | MCP `open_musewish_console` | 支持 `projectId` 可选参数；打开侧栏试听、查四维 QA/防倒字评分与段落精修 |
| 自然语言许愿新建工程 | MCP `musewish_quick_wish` 或 `python -B studio_cli.py wish "..." --lang zh --render --json` | 自动生成 A/B/C 三套变体并落盘至 `d:\ai\gemini\音乐\projects\` |
| 单段落局部再许愿 | `python -B studio_cli.py rewish <project_id> --section <sec_id> --instruction "..." [--lyrics "句1\|句2"] [--chords "Fmaj7,Em7,Dm7,Cmaj7"] --render --json` | 自动尊重 `section.locked = true` 保护，不改动未点名段落 |
| 单轨重抽（锁定其余轨） | `python -B studio_cli.py reroll-track <project_id> --track drums\|bass\|chords\|vocal\|arp\|lead_solo\|harmony\|strings_pad [--section <sec_id>] --render --json` | 仅重抽指定声部，其余乐器与歌词保持原样 |
| 左聊右动实时导演操控（`:8765` SSE 热同步） | `python -B studio_cli.py director --project active --action add_track\|remove_track\|mix_track\|add_section\|duplicate_section\|change_form\|modulate_section\|playwright\|undo ... --json` | 0.1 秒经 SSE 实时驱动右侧 `127.0.0.1:8765` 全屏/分屏工作台自动加轨（最高 24 轨）、换韵脚/动机、扩写长曲并压入 10 步撤回栈 |
| 五维 QA 审计与商业导出 | `python -B studio_cli.py qa <project_id> --export --json` | 跑 G1–G5 硬门禁并导出 WAV/Stems/SMF MIDI/双谱 SVG/MusicXML/节拍网格/溯源证书 ZIP |
| 曲风学习与编曲拉片 | `python -B studio_cli.py learn-style <ref1.wav/mid> [...] --name "<风格名>" --json` | 提取 `StyleDNA` 存入 `d:\ai\gemini\音乐\projects\_personas\` 并输出 5-gram 原创查重基线 |
| 查看三核引擎与护池状态 | `python -B studio_cli.py engines --json` | 检查 Core 1 白盒、Core 2 本机 8GB GPU 及 Prism `3p` 护池锁 |
| 启动全屏黑曜极光 DAW | `d:\ai\gemini\Software Engineering\projects\muse-wish-studio\scripts\start_desktop.bat`（或 `d:\ai\gemini\音乐\start_desktop.bat`） | 桌面 WebView / 全屏浏览器工作台 `http://127.0.0.1:8765` |

## 二、六大可商用声明式曲风包（`packs/*.musepack.json`）

- `citypop_1984`：昭和都市 City Pop（温暖电钢、Slap Bass、四连音复古鼓、夏夜霓虹感但避开套话）
- `oriental_pentatonic_rnb`：东方五声新国风 R&B（五声羽/宫调式、Neo-Soul 七九和弦、律动松弛）
- `jrock_shinkai_sprint`：夏空疾走 J-Rock（高能吉他驱动、青春切分副歌、适合日语/中日混唱）
- `indie_folk_ballad`：温暖木吉他民谣（叙事留白、自然呼吸气口、原声质地）
- `cyber_synthwave_drive`：午夜合成波 Synthwave（模拟脉冲贝斯、门控军鼓、公路推进感）
- `fantasy_game_suite`：奇幻独立游戏动态配乐（支持 `--game-loop` 过零点无缝循环与分层能量）

## 三、标准制作人闭环工作流

### 1. 许愿建曲（Zero-to-Demo）
1. 从用户愿望中抽取：情绪意象（具象生活物件）、曲风包、语种（`zh` / `ja` / `en` / `zh_en` / `ja_en`）、人声（`female` / `male` / `instrumental`）与是否需要游戏无缝循环。
2. 调用 `musewish_quick_wish`（勾选 `render: true`）或 `studio_cli.py wish ... --render --json`。
3. 核查返回的 `G4_prosody_and_cliche` 分数与 `lyric_lint`：确保 `banned_p0_count == 0` 且 `prosody_score >= 80`。
4. 调用 `open_musewish_console({ projectId })` 在侧栏展示成品供用户即时试听。

### 2. 响应侧栏「点击段落定向精修」消息
当用户从侧栏迷你调音台通过 `sendMessage` 发送类似“请定向精修工程 `<project_id>` 的段落 `<section_id>` ...”的指令时：
1. 读取 `d:\ai\gemini\音乐\projects\<project_id>\project.json` 核对该段落是否被 `locked: true` 锁定；若已锁定，先提醒用户确认是否解锁。
2. 若涉及改词：亲自撰写真实具象、去 AI 匠气的替换歌词（避开全部中/日/英禁词），严守字数/Mora/重音拍位。
3. 执行 `python studio_cli.py rewish <project_id> --section <section_id> --instruction "..." --lyrics "..." --render --json`（或针对性执行 `reroll-track`）。
4. 复跑 QA 门禁验证 `G1..G4` 改善幅度；若连续 **2 轮** 净提升 `< 0.5`，触发熔断并汇报瓶颈交由用户定夺。
5. 调用 `open_musewish_console({ projectId })` 实时刷新侧栏视图，让用户马上点击试听对比。

### 3. 四维声学与词曲门禁解读（`G1..G4`）
- **G1 真峰值防削波 (`G1_true_peak`)**：母带峰值留足安全余量，杜绝数字削波。
- **G2 响度与动态 (`G2_loudness_dynamics`)**：目标响度区间与健康动态范围，避免过度压扁。
- **G3 强拍和声贴合 (`G3_harmonic_alignment`)**：检查旋律强拍音与当前和弦内音/延伸音的协和度。
- **G4 三语咬合与去套话 (`G4_prosody_and_cliche`)**：60% 三语防倒字/Mora/重音分 + 40% 去 AI 匠气词检分；出现任何 P0 禁词直接不通过。

### 4. 高阶协同分工（护池原则）
- **欧美地道俚语填词 / 爵士替代和声**：在全屏工作台「🤝 Plus 协同桥」导出轻量提示词给 ChatGPT Plus `GPT-6.2 Sol`（`Medium` 写词 / `High` 算和弦）。
- **主打歌终稿 8–12 句灵魂点睛**：确认 Prism 遥测 `3p` 池 `>= 30%` 后，再交由 `Claude Opus 5.5 (Medium)` 做 `<2K tokens` 精修，贴回工程后必过 0-Token `G4` 门禁。
