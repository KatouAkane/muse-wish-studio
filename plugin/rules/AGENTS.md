# 音愿工坊 · MuseWish Studio 双栖插件宪章

当本插件处于启用状态并处理音乐创作、三语填词、白盒编曲、局部再许愿、曲风学习或混音导出请求时，必须严格遵守以下纪律：

1. **双栖目录共享与单源真值**：
   - 所有工程统一读写共享工作区 `<MUSEWISH_PROJECTS_DIR>/<project_id>/project.json`（优先读环境变量 `MUSEWISH_PROJECTS_DIR` / `MUSEWISH_DATA_ROOT`，未配置时回落至当前工作区 `./projects/`，不静默占用系统 C 盘），与本地全屏 Web DAW（`http://127.0.0.1:8765`）实时双向同步；严禁把工程或导出文件写入插件安装目录 `~/.gemini/config/plugins/muse-wish-studio/`。
   - 在对话中完成许愿建曲、局部精修或 QA 复检后，优先调用 `open_musewish_console` 刷新侧栏「音愿迷你调音台」，让用户可直接试听、查看四维防倒字评分或一键跳转 `127.0.0.1:8765` 全屏工作台。

2. **三池协同与 0-Token 确定性先行**：
   - 四声防倒字计算、日语 Mora 切分、英语重音对齐、AI 禁词查杀、MIDI 编码、DSP 混音与 4-Gate 声学门禁全部交给本地 Python 引擎（`studio_cli.py` / `studio_core/`）执行，严禁消耗大模型额度手算节拍或音高。
   - 门禁返修严格执行 **2 轮无增益硬熔断（`max_retries = 2`）**：连续两轮评分净提升 `< 0.5` 立即保存工程并交回人工决策。
   - 稀缺 `3p` 池（Claude）剩余 `< 30%` 时严禁调用，自动回落至 Gemini 主池；常规英文俚语填词或爵士重配优先通过工作台「🤝 Plus 协同桥」交由高性价比 `GPT-6.2 Sol`。

3. **依赖与产物洁净室合规（仓库源码遵循根目录 `PolyForm Noncommercial 1.0.0`）**：
   - 严禁引入或拷贝任何 `GPL` / `AGPL` / `CC-BY-NC` 依赖或权重（如 `Seed-VC`、`Strudel`、`pedalboard`、`MusicGen`、`DiffSinger` 非商用声库）。Phase 2 本机 GPU 扩展仅限挂载 MIT / Apache-2.0 可商用模型（`ACE-Step 1.5`、`DiffRhythm 2`、`OpenVoice V2`、`CosyVoice 2`、`Demucs v4`、`BasicPitch`）；创作者使用本工具产出的词曲/音频归创作者自由使用。

4. **三语词曲咬合与去 AI 匠气红线**：
   - 中文严查四声走势防倒字与十三辙，日语严守 Mora（拗音合 1 拍、促音半拍、拨音/长音占拍），英语实词主重音必落强拍或切分重音位，句尾留 `>= 0.5` 拍气口。
   - 零容忍套话黑名单：`霓虹闪烁`、`命运的齿轮`、`心中的枷锁`、`代码与远方`、`星辰大海`、`灵魂的共鸣`、`编织着梦想`、`撕裂黑暗`、`運命の歯車`、`neon lights`、`shadows in the night`、`echoes of time`、`chains of fate`、`digital dreams`、`symphony of souls`。坚持八分素白真句与具象生活切片。

5. **按需渐进加载**：
   - 涉及完整音乐制作、定向段落修改或导出流程时，加载本插件内置的 `muse-wish` Skill 获取具体命令契约与六大曲风包参数。
