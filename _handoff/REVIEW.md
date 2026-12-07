# MuseWish Studio 全仓只读盲审

**BLOCK (P0 FOUND)**　P0: 11，P1: 9，P2: 1。工单 `MUSEWISH-M7A-AUDIT-20261207`，2026-12-07。

阻断发布。一次正常的“编辑后再次导出”即可交付旧母带与新乐谱；QA 失败也可取得发行 ZIP。工程存储的原子替换只能保证单个 JSON 文件写完整，无法保住并行编辑的两份改动。

## 本次验证

| 检查 | 结果与范围 |
|---|---|
| Python 硬门禁 | 本机 Python 3.12，禁用字节码写入，按宪章运行 unittest discovery。33/33 通过，45.700 秒。涵盖合成、YIN、滤波器、循环、SMF、API、CLI、洁净室及模拟 GPU。 |
| 插件 | 使用已安装的 MCP 服务及 dist 包，CLI 与工程数据隔离到系统临时目录。六阶段 smoke 通过，得到 128044 字节 WAV 片段。覆盖握手、资源、工具、建曲、锁定、QA 与重抽。 |
| 浏览器 | 在本机 8765 打开已有工程「夏夜末班电车昭和」。观察到 A/B/C 为 109/115/104 BPM、主歌已锁、局部再许愿禁用、五轨混音台与既存 QA 99.8。依次切换 02、03、04，均观察到对应页签被选中，本次页签日志无 error。未在用户工程上执行保存、渲染或导出。 |
| 独立边界检查 | 在内存与临时目录调用生产函数，核验重复创建、旧快照保存、旧母带复用、失败 ZIP、缺旋律、低音支持率、VLQ 与小调调号。下文标出实测值；并发跨语言交错、链接边界与 HTML 输出按代码审查，未对运行服务发起攻击。 |
| 范围 | 工单 A–E：核心、音频与导出、六个包、API/CLI/BAT、Web DAW、配套插件源码/清单/构建/协议测试和两份 Python 测试。下文 `plugin/` 指工单指定的本机插件根。无 Git 元数据，依据当前磁盘文件与行号定位。未调用真实 GPU、云模型、在线 TTS 或执行安装脚本。 |

## [P0] 发布阻断

| ID · 类别 | 文件、行号与原文证据 | 失败路径与影响 | 最小修复 |
|---|---|---|---|
| P0-01 · 导出一致性 | `backend/app.py:823` 检查 `proj.qa_report.get("blueprint_hash") == current_hash`；`studio_core/export/export_suite.py:565` 的 `if not master_wav.exists():`；`backend/app.py:834` 保存导出 QA。 | 先导出，再改速度或旋律。调用方放弃复用，但目标目录中的旧母带仍会跳过渲染；G1/G2 检旧 WAV，G3/G4 检新蓝图。第二次导出还可能把这份 QA 哈希当作 audio/ 母带的凭据。实测向临时目录放入 8 kHz 静音 WAV，显式不提供源并请求 22050 Hz，导出后 WAV 哈希原样保留。 | 每次导出用空的暂存目录，只复用带匹配渲染凭据的母带和分轨。凭据绑定蓝图、引擎、采样率及音频摘要，分别记录 audio/ 与 export/；成功后发布当次清单。 |
| P0-02 · 发行门禁 | `studio_core/export/export_suite.py:575` 的 `qa_report = run_audio_qa_gate`，同文件第 619 行 `if create_zip:` 是打包条件。 | 上述静音用例实际返回 `qa_report.passed=False`，同时在磁盘上生成了 ZIP。编曲者可把失败母带当正式包交付。 | 保留诊断报告；仅在四门全部通过时发布正式 ZIP 和下载地址，撤销本次请求中的旧包链接。 |
| P0-03 · 并发编辑丢失 | `backend/project_store.py:131` 的 `os.replace(tmp_path, target)`；`plugin/server/index.mjs:432` 的 `safeReadJson(pjson)` 与第 448 行 `fs.renameSync(tmpFile, pjson)`。 | 两端都提交全量旧快照。插件在 DAW 读后保存锁定状态，DAW 随后的保存可把锁恢复。用同一生产 Store 的两份快照依次保存标题、BPM，实测标题编辑丢失。两个临时文件名不同也会发生。 | 两端统一走带修订号的存储事务，在同一跨进程锁内比较修订并替换。陈旧编辑返回冲突；长时渲染结束后按原修订提交产物。 |
| P0-04 · 新建覆盖已有工程 | `backend/app.py:432` 接收 `project_id=req.project_id`；`backend/project_store.py:118` 的 `return self.save_project(project)` 走同一替换路径。 | API 和 CLI 的显式 ID 再次创建会覆盖蓝图、变体和 QA，留下前一工程音频。临时工程 BPM 从 120 被第二次 create 改回 109，全程无冲突。 | 创建时排他占用工程目录/ID，已存在返回 409，CLI 非零退出；仅明确的更新入口可改已有工程。 |
| P0-05 · 持久化 HTML 注入 | `studio_core/models.py:112` 的 `chords=list(data.get("chords", []))`；`frontend/studio.js:2287` 的 `data-bar="${ch.bar ?? idx}"`，下一行也直接输出 bar。 | 保存的和弦字典允许字符串 bar。DAW 构造 HTML 时在属性与文本中原样插入，打开该工程的浏览器会解析用户控制的标记。 | 入库时校验 bar 为非负整数；前端使用 DOM 的 dataset 与 textContent 构造按钮，兼容既存异常数据。以含引号和尖括号的普通文本验证其只作文本处理。 |
| P0-06 · 文件边界 | `plugin/server/index.mjs:65` 的 `path.resolve(root, pid)`、第 456 行 `path.resolve(pdir, relWav)`；`backend/project_store.py:66` 的 `self.project_dir(project_id) / "audio"`。 | 插件检查路径字符串，Python 的写入助手仅校验项目父目录。在共享目录已有指向外部的符号链接或 Windows junction 时，读写目标可落在工程外。Python 文件下载在 `backend/project_store.py:84` 单独解析最终路径，该保护未覆盖上述入口。 | 对工程、产物及写入父目录统一检验真实路径和重解析点；限制项目内部别名，关键读写使用受控目录句柄或拒绝经过链接。 |
| P0-07 · 段落锁失效 | `backend/app.py:338` 的 `WishBlueprint.from_dict(req.blueprint)`、第 364 行 `bp.sections = [SectionSpec.from_dict(s) for s in req.sections]`；另见第 538 行 `evaluate_and_align_section(sec,` 与 `studio_core/prosody_guard.py:441` 的 `section.lyric_tokens = all_tokens`。 | 全量蓝图或 sections 补丁可改写、删除已锁段；“仅体检”还会在实际段落实例上重建 token 并持久化。普通 Re-Wish 与 reroll 各自的跳过判断无法保护这些入口。 | 对选中变体的旧锁段逐一比对，单独处理显式解锁，拒绝改写或删除；体检操作只评估副本。 |
| P0-08 · G4 假通过 | `studio_core/prosody_guard.py:293` 的 `if not section.lyrics_lines or not section.melody_notes:` 返回 100；`studio_core/audio_qa_gate.py:286` 的 `or not all_lines` 也会返回器乐满分。 | 保留示例工程真实歌词，在内存清空各段旋律，实测 G4 仍通过且咬合分 100；人声工程丢失所有歌词也被标作器乐。 | 仅显式器乐模式可豁免。人声工程需要有可评估的词曲配对；有歌词的段落缺旋律或有效 token 时列出段落并失败，保留纯器乐间奏。 |
| P0-09 · G3 忽略低音 | `studio_core/audio_qa_gate.py:265` 的 `bass_ratio * 15.0` 参与评分；第 268 行 `passed = harm_ratio >= 0.85 and strong_ratio >= 0.80 and avg_leap <= 7.0`。 | 令旋律调内、低音全部调外，实测 `bass_support_ratio=0.0`、`passed=True`；门禁报告承认低音完全失配，发行判定仍为通过。 | 对存在低音的歌曲把强拍低音支持率纳入通过条件，明确无低音段规则，并按活动和弦区分支撑音与经过音。 |
| P0-10 · GPU 母带损坏 | `studio_core/audio/engine_router.py:141` 的 `if "audio/" in content_type or raw_bytes[:4] == b"RIFF":`；第 310 行 `Path(wb_result["master_wav"]).replace(wb_backup)` 后再提升 GPU 文件。 | 成功响应只靠 MIME 或四字节前缀即可替换有效母带。截断音频能在后续 QA 解码时失败；若第二次 rename 失败，回退响应仍引用已移走的 master.wav。真实 GPU 未接入，此项为控制流证据。 | 先解码暂存 WAV，校验声道、帧数、采样率和有限值；复制白盒备份，最后一步原子替换母带，失败时返回已验证存在的白盒文件。 |
| P0-11 · GPU 工作进程返回路径越界 | `studio_core/audio/engine_router.py:148` 的 `Path(parsed["wav_path"]).exists()` 与第 149 行 `output_wav_path.write_bytes(Path(parsed["wav_path"]).read_bytes())`。 | 仅在启用可配置的 GPU worker 且其响应错误或不可信时，服务会读取 worker 指定的本机文件并复制到工程产物。 | 移除任意本机绝对路径协议，接受有界的音频流，或只接受受控交换目录内经真实路径校验的文件。 |

## [P1] 高优先级缺陷

| ID · 类别 | 文件、行号与原文证据 | 失败路径与影响 | 最小修复 |
|---|---|---|---|
| P1-01 · 上传与事件循环 | `backend/app.py:606` 的 `await file.read()`，第 615 行 `hum_to_blueprint(`；第 674 行 `await up.read()`；`studio_core/audio/alchemy_ingestor.py:145` 的 `sf.read(str(audio_or_path), always_2d=True)`。 | 两个 async 路由整文件入内存，随后同步运行 YIN 或风格分析；长录音会占用事件循环并放大内存，其他请求一起等待。 | 分块限流并限制总字节、文件数和解码帧数；将 DSP 和可选渲染移到有并发上限的工作线程/进程。 |
| P1-02 · 自动保存丢字段及过期响应 | `frontend/studio.js:817` 的 `clearTimeout(_persistTimer)`、第 822 行 `body: patchPayload`、第 833 行 `state.currentProject = { ...res.project, isSandbox: false }`。 | 260 ms 内依次改 BPM 和调号，后一补丁取消前一补丁；已发出的旧请求还可能在切换工程后将视图切回。 | 按工程和变体合并待写字段，切换前提交对应队列，按请求序号和当前工程核验响应。 |
| P1-03 · 小调 SMF 调号错误 | `studio_core/export/midi_writer.py:62` 的 `"A": 3`；第 145 行 `KEY_SIGNATURE_SF_MAP.get(blueprint.key_root, 0)` 与第 147 行 `struct.pack(">bb", sf_sharps, is_minor)`。 | A 自然小调实测导出 `ff59020301`，被记成三个升号的小调，DAW 总谱调号出错。A 小调应为 `ff59020001`。 | 大小调分别计算升降号数量，给 A 小调和带降号小调加独立字节断言。 |
| P1-04 · SMF 变长数边界 | `studio_core/export/midi_writer.py:72` 的 `while v > 0:` 和第 83 行 `while idx < len(buf):`。 | 正常值 0、127、128、16383、2097152 实测分别为 00、7f、8100、ff7f、81808000；268435456 却输出五字节 8180808000。解码也会把未终止的输入当成功。 | SMF 编解码限制四字节和最大值 0x0fffffff；缺终止字节返回格式错误。保留同 tick 先 note-off 的现有顺序。 |
| P1-05 · 气口与英语重音漏报 | `studio_core/prosody_guard.py:375` 的 `(win_end - phrase_tail) < 0.40`、第 422 行 `tok.tone_or_stress == 0 and is_strong_beat`；`studio_core/audio_qa_gate.py:315` 使用 `prosody_avg >= 80.0`。 | 宪章要求至少半拍；0.40–0.49 拍气口会被接受，更短时 breath_ok 也未参与 G4。英语仅检测一种虚词压过下一实词的组合，单个实词主重音落在无强调的弱位仍可满分。 | 按 0.5 拍检查真实句尾并传入 G4；直接判断主重音的强拍或切分强调，保留可解释的位置记录。 |
| P1-06 · 日语未知读音误判 | `studio_core/prosody_guard.py:141` 只替换 `JA_KANJI_LEXICON`，第 154 行 `mora_str = ch`、第 157 行 `KANA_TO_ROMAJI.get(hira, hira)`。 | 词表外汉字即使读作多个 Mora，也以单字一拍和汉字原文作为读音；局部对齐会持续偏移。 | 支持显式假名读音，未解析的词标记待确认并抑制精确对齐满分，再用现有假名拆分处理。 |
| P1-07 · 原创检查证据缺失 | `studio_core/style_learner.py:133` 宣称“已提取参考音程指纹并激活 5-gram”，第 177 行起的 WAV `StyleDNA(` 未填音程；`studio_core/models.py:140` 默认空列表；`backend/app.py:422` 的 `if style_dna and style_dna.reference_melody_intervals:`。 | WAV 学习后会展示已激活文案，但实际跳过比较。MIDI 有指纹时，API 只检查主变体，并在结果为失败时仍走第 427 行创建流程。 | 区分通过、碰撞、证据不足。先修正文案；为 WAV 生成可信指纹前显示未评估，对候选变体逐一评估并展示结果。 |
| P1-08 · 门禁返修策略脱节 | `studio_core/model_router.py:231` 的 `if attempt >= 1 and (new_score - prev_score) < 0.5:`；`backend/project_store.py:116` 的 `retry_count=0`。 | 首次低增益就会触发判定，早于宪章的连续两轮。生产返修入口未调用该函数，也未维护连续得分与 checkpoint；现有测试覆盖的是谓词。 | 记录每轮得分与低增益次数，将两轮上限、停止原因、checkpoint 接入真实返修入口，并区分自动返修与用户主动编辑。 |
| P1-09 · 安装版本不可核验 | `scripts/setup_phase2_gpu.bat:83` 的 `pip install demucs basic-pitch`；第 94、97、100、103 行均为 `git clone --depth 1`。 | 获取时跟随上游默认分支或最新包，无法由本次仓库审查证明未来安装的代码和权重与白名单版本、许可证相符。 | 固定审核过的 tag/commit、包版本和权重摘要，保留对应许可证标识；版本不符时终止安装。 |

## [P2] 可访问性

| ID · 类别 | 文件、行号与原文证据 | 影响 | 最小修复 |
|---|---|---|---|
| P2-01 · 混音推子可访问名称 | `frontend/studio.js:2636` 的 `type="range" class="daw-range" data-param="gain_db"`。 | 实机可访问性树显示多条只有数值的 slider；独立聚焦时无法区分轨名、音量、声像。 | 给每条推子关联含轨名和参数名的 label 或 aria-labelledby，并为 dB、声像等提供可读数值。 |

## 洁净室与安全结论

| 项目 | 判定与证据边界 |
|---|---|
| 自研 MIT 声明、六个包、红名单 | **范围内通过**。`LICENSE:1`、六个 pack 第 5 行、插件 package.json 均声明 MIT。生产路径红牌词命中为说明性注释，洁净室及占位检查通过。插件 lockfile 的许可证字段包括 MIT、ISC、BSD-2-Clause、BSD-3-Clause。源码扫描不能证明独立创作历史或替下载权重作许可鉴定；安装版本见 P1-09。 |
| 路径安全 | **失败**。常规文件下载通过现有路径测试；插件/产物目录对链接的处理及 GPU 交换协议仍有缺口。 |
| XSS | **失败**。工程和弦的 bar 可进入 DAW 的 HTML；标题、歌词等处可见显式转义，无法覆盖该入口。插件 stdio 采用参数数组调用 CLI，未发现服务端 console.log 污染 stdout；smoke 对已打包页面检查了外部脚本/样式与握手，未做宿主 CSP 全协议认证。 |
| 跨进程并发 | **失败**。Python 和 Node 均使用唯一临时文件再替换，但缺少共享修订核验；独立 Store 用例已证实旧快照覆盖。Windows 文件占用冲突未做故障注入。 |
| 配额与编制 | `studio_core/model_router.py:191` 用严格小于阈值判断护池，第 204 行对 3p 分流；现有阈值回归通过。未发现常驻自定义 Agent 目录。两轮返修另见 P1-08。审查使用当前 Codex 会话，具体模型及推理档未得到独立运行凭据。 |

## 修复顺序与放行条件

1. **先保护工程数据。** 实现跨端修订事务、排他创建与锁段约束。用两个独立进程交错保存，以及重复 ID、锁段删除、只读体检用例验证。
2. **再封住文件与显示边界。** 统一校验最终文件、GPU 交换目录和工程字段，验证历史工程打开时的 HTML 文本处理。
3. **重建发行判定。** 绑定渲染凭据、逐次暂存导出、验证 GPU 母带，在 G1–G4 通过后才发布本次 ZIP。必测“渲染 A → 改 BPM → 导出 B → 重复导出 B”、静音 WAV、缺旋律与全部低音失配。
4. **补音乐与交互回归。** 按上述边界修正 MIDI、三语、原创检查、保存队列、上传与安装版本。由后续 Gemini 4 Neon (High) 修复会话重跑 Python、MCP 及浏览器双端验收，按本报告 ID 逐项核销。
