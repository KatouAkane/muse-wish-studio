# MuseWish · G1 / Stage 1 open protocols

Scope: KatouAkane/muse-wish-studio-dot only, branch dot/g1-stage1-protocols,
[draft #1](https://github.com/KatouAkane/muse-wish-studio-dot/pull/1).

## Evidence before this patch

- [Baseline](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49606912781):
  setup-python found neither requirements.txt nor pyproject.toml.
- [2ff1838](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49607325993):
  pip setup repaired, 165 tests discovered, 3 errors (Linux directory symlinks) and 8 skips.
- [80305c0 push](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49609095979)
  and [same head PR](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49609525889):
  the first exception conversion was too broad. The directory-tree verifier needs
  NotADirectoryError for ordinary WAV files. test_deployment also requires the
  embedded Colab source to match the POSIX adapter and worker exactly.
- The two latter runs cover the same repair push. The source and regenerated notebook were committed to the same draft branch.
  Superseded intermediate runs were cancelled during serial browser commits.

## Decisions and coverage

The source keeps O_NOFOLLOW and the original regular-file fallback. Regenerate the
notebook with python3 -B scripts/build_colab_notebook.py together with storage or
worker changes. No CI or test exemption is involved.

The existing 6/8 clock uses quarter-note BPM, six eighths per bar. The flat payload
is retained, with section-local beat arrays added. The existing album.cue and
ALBUM_PROVENANCE.json are covered by test_phase_d; /api/health and the CLI flow
are exercised by test_stage1_protocols. Its Iris fixtures use synthetic PCM and
fixed-clock SHA-256 checks for the two outgoing contracts. No actual GPU, remote
session, private song, approval or paid generation is required by those tests.

Use existing external directories; the commands never launch the receiver. Replace
SLOT, OUT, PROJECTS and FLOW_PROJECTS with directory paths and SONG_ID with a
freshly rendered DAW project containing an authenticated dry vocal index.

    python3 -B studio_cli.py read-character --slot SLOT --file iris.character-card.json
    python3 -B studio_cli.py cover-recipe --slot SLOT --file visual_dna.json --index 0 --out-dir OUT --slug iris
    python3 -B studio_cli.py handoff-flow SONG_ID --projects-dir PROJECTS --flow-projects FLOW_PROJECTS --slug iris

The cover preset uses review_first and safe_720p. Flow's strict schema stores both
approval flags under quote_budget, initially false. Files are relative siblings,
not local absolute paths. The two WAVs come from checked master and dry records;
a missing dry vocal never falls back to a processed stem. The local 8 GB worker
requests ComfyUI /free only after an empty /queue on 127.0.0.1:8188. /v1/free on
the MuseWish side refuses a busy slot without waiting on active inference.

## Verified GitHub Actions scope

- Code and notebook head [b9b67c2](https://github.com/KatouAkane/muse-wish-studio-dot/commit/b9b67c29ffc0d85d4d6670c93f6f0b90a2191c93): [push #23](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49615347899) and [draft PR #24](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49615359279) succeeded on Ubuntu with Python 3.12 and Node 22.
- The portable gate ran 173 tests: 165 passed, 8 skipped (Windows-only integration and unavailable installed-plugin cases). All eight new G1 tests passed. The existing album CUE/provenance, notebook source-equivalence and three POSIX link regressions passed.
- The synchronized notebook content was read back and verified by SHA-256: `df16d876c78a3a406f610c3f9e61229fad3a85bc2dbc812bbd1a3d820eed248d`.
- Shared Iris test fixtures assert exact SHA-256 values for the exported cover recipe and unapproved Flow draft. Actual DAW WAV bytes are verified and preserved; no real GPU worker or paid provider is exercised in CI.
- The worker advertises `free_if_idle: true` on its authenticated-if-configured `GET /health`. This is a local courtesy, not a distributed GPU lock. No claims are made about Windows or real GPU behavior.

The report is a documentation-only follow-up to this tested head; the draft must still remain unmerged.


## G3 · MuseWish Wave M0：工程验证通过，完整性能未达标

- 范围：`dot/g3-muse-m0`，基线 `273b6ec3a3ffbcf853f665abe277986f0f1fbb1f`。[Draft PR #2](https://github.com/KatouAkane/muse-wish-studio-dot/pull/2) 不合并、不发布。
- 主工作台改用 26 个 TypeScript 源模块（主源最大 642 行），MCP 侧栏另有 5 个模块（最大 763 行）。esbuild 单一静态 IIFE 保留原 `frontend/studio.js` 路径、原 HTML/CSS、双主题、单次初始化，实际产物复核 47 个面向调用方的 Store 键与启动顺序、33 个相对 API 字面和 191 个 DOM ID 字面，未添加 CDN 或新的 pictographic emoji。锁定构建产物 333,942 B，SHA-256 `66065f0b9f4391d8a882306d364844621dc9fb8563727556e2f68889eac4f928`。类型、DOM 与接口声明单独 strict；整个工作台另有渐进式 tsc。没有迁移不在任务内的辅助脚本。
- 实际入库 IIFE 在 VM 通过 6/8、3/4、4/4 模拟 transport 与初始化断言，既有 409 冲突和炼金测试保留。MCP HTML 单文件构建及隔离 stdio 冒烟通过；没有实机 Antigravity、GPU 或人工 DOM 操作验收。Windows 检查入口已接入，云端这里只验 PowerShell AST，未运行 Windows。
- 后端入口 2,694→621 行；66 条明示业务路由的顺序、方法、同步性、OpenAPI、14 处环回依赖、三条带预算上传、SSE、二次启动的队列、条件静态挂载均通过回归。
- 固定 G1 与候选在各同一 runner 上成对比较：真 loopback HTTP 请求直到最终写入，九轨、54.68 秒、44.1 kHz、6/8，固定种子，1 次冷启动 + 24 次不同热重混。两种模式的 25 次提交母带+九分轨 WAV 序列、冷末 PCM16 和五项声学门禁严格相等；旧 500 ms 的独立混音数学检查仍通过，并非完整 HTTP 时间。

| 同机对照 | 固定 G1 中位 | 候选中位 | 候选 P95 |
| --- | ---: | ---: | ---: |
| #204 推子 | 1593.775 ms | 1387.305 ms | 1584.599 ms |
| #204 VOL/PAN | 1407.101 ms | 1299.388 ms | 1400.151 ms |
| #205 推子 | 1791.798 ms | 1630.388 ms | 1677.449 ms |
| #205 VOL/PAN | 1775.840 ms | 1636.388 ms | 1674.448 ms |

- **180 ms 仍未达标**：各候选场景 0/24 <180 ms、0/24 <500 ms。前一精确实现检查点测到监督式原子发布单阶段 149–215 ms，另有源核验、总线和真峰值等环节；阶段可能重叠，未用删减完整性或缩小负载来换速度。当时的流程曾暂缓依赖完整 G3 验收的 MuseWish 后续阶段；当前放行规则见下节。
- 实现提交 `14298329215e029d5df5a830195ecdc5d0f4f02d` 的 [push #204](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49721475627) 与 [PR #205](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49721480568) 均成功，各 173 项通过、8 项跳过，98 项 Python / 2 项 PowerShell AST 检查。临时预览流程已完整撤除。最新文档提交的测试见草稿 PR Checks，不替代上述未达标结果。

### G3 性能迭代收口 · 三轮上限（2026-12-16）

每条候选先跑原有 Dot Gate，再与该轮已采纳基线在同一 GitHub Actions runner 上成对比较。每种模式各跑基线 24 次和候选 24 次完整 loopback HTTP 热重混，计时到响应最后一字节；保留九轨、54.68 秒、44.1 kHz、6/8 的合成工程及冷启动提交。调用范围、全部提交的母带和九分轨 WAV、冷末 PCM16、五项声学门禁均与固定 G1 `273b6ec3a3ffbcf853f665abe277986f0f1fbb1f` 严格一致。

表内为相对各自同机基线的中位耗时改善，正数代表更快；采纳要求两个模式都至少改善 5%。三轮百分比不相加，也不把不同 runner 的绝对耗时差算作优化收益。

| 轮次 | 候选及裁判记录 | 推子 | 音量/声像 | 结论 |
| --- | --- | ---: | ---: | --- |
| R1 | [监督式发布 I/O #215](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49726437085/job/153182092365) | +8.779% | +10.265% | 采纳 |
| R1 | [便携真峰值 #220](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49727379671/job/153185044453) | +7.857% | +7.740% | 双模式达标；保留到 R2 对新基线重测 |
| R1 | [原生 DSP（实际启用） #212](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49726234083/job/153181337628) | +0.781% | +5.879% | 拒绝：推子 <5% |
| R2 | [便携真峰值 #234](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49731128076/job/153197269707) | +7.959% | +6.717% | 采纳 |
| R2 | [原生 DSP（实际启用） #235](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49731563266/job/153198762906) | +0.172% | +8.952% | 拒绝：推子 <5% |
| R2 | [写入并发上限 #230](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49730967633/job/153196860037) | +0.498% | -0.512% | 拒绝：双模式均 <5% |
| R3 | [双层真峰值分块 #253](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49735381481/job/153211239873) | +6.406% | +5.615% | 采纳 |
| R3 | [选择性 C 原生内核（实际启用） #256](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49736062960/job/153213437071) | +0.967% | +3.515% | 拒绝：双模式均 <5% |
| R3 | [流式 I/O #255](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49735437439/job/153211306779) | -0.317% | +0.032% | 拒绝：双模式均 <5% |

最终采纳 R3 的两级分块仅优化原真峰值 FIR 的扫描范围，并保留原有滤波、数值保护和回退条件。R3 同机裁判实测：

| 模式 | 中位耗时（基线 → 候选） | P95（基线 → 候选） |
| --- | ---: | ---: |
| 推子 | 802.723 → 751.299 ms | 814.256 → 816.694 ms（+0.30%） |
| 音量/声像 | 845.716 → 798.228 ms | 891.675 → 831.963 ms |

**云端工程放行**：三轮迭代到此结束；按最新验收规则，最终同一提交的原有 push 与 [Draft PR #2](https://github.com/KatouAkane/muse-wish-studio-dot/pull/2) 门禁均通过后即可推进后续阶段。两种云端模式均为 0/24 次低于 500 ms，也均为 0/24 次低于 180 ms；Windows 实机完整路径 <180 ms 仍待验证，不阻塞本轮云端放行，也不等于性能目标已达成。

有 Windows 实机时，可从门禁通过的同一提交运行 `python -B scripts/benchmark_remix.py --runs 24 --both`，记录 `runtime.native_dsp` 和两种模式的中位数/P95。旧 `check.ps1` 的混音数学检查不代替这项完整 HTTP 测量。

## G6 · Wave M1：热编辑裁判与阶段验证

范围：[Draft PR #3](https://github.com/KatouAkane/muse-wish-studio-dot/pull/3)（`dot/g6-muse-m1`）未合并、未发布。旧预检 [#270](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49776524865)（`6818bde`）每种仅测 2 次：punch 中位/P95 2002.333/2033.162 ms，vocal-tune 1961.363/1985.592 ms，各 0/2 <380 ms。它不是配对比较，不计成绩。

正式裁判对照固定 G3 `70f01c1a884e394350507ec8b4e9b57b7815ef1e`。每轮同一 Linux runner、隔离进程、同一合成九轨（54.68 秒、44.1 kHz、6/8），每种 24 对不同热编辑，计时到完整环回 HTTP 响应最后一字节；冷启动和预热不计时，但仍核验输出与 QA。每次都是完整候选对该轮同机 G3，不是 R2/R3 在 CoW 上的增量，不能跨 runner 相加。两个模式的中位耗时都须至少改善 5%，且输出严格一致、全部 QA 通过才有采纳资格；完整路径的目标仍严格 <380 ms。

| 试验 | punch 中位 / P95 / 最大（G3→候选，ms） | vocal-tune 中位 / P95 / 最大（G3→候选，ms） | 判定 |
| --- | --- | --- | --- |
| R1 CoW [`6947265` #331](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49812592426) | 2042.608→1950.976（+4.4860%） / 2136.869→2003.839 / 2145.111→2067.070 | 2041.443→1971.968（+3.4032%） / 2119.239→2055.041 / 2155.326→2055.105 | 两种均 <5%，调音也有共同 QA 未过 |
| R2 有序总线分块 [`c66283d` #352](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49819943535) | 2620.925→1876.951（+28.3859%） / 2710.851→1970.428 / 2839.317→1987.006 | 2580.362→1882.951（+27.0276%） / 2636.146→1927.630 / 2738.976→1934.621 | 调音 QA 共同未过，不采纳 |
| R2 缓存转换 [`cb78db0` #353](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49820028204) | 2496.924→2391.551（+4.2201%） / 2584.973→2448.583 / 2608.467→2488.156 | 2481.330→2432.385（+1.9725%） / 2521.075→2476.861 / 2553.552→2526.937 | 两种均 <5%，调音也有共同 QA 未过 |
| R2 成品写入 [`7fe10d1` #354](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49820910991) | 2603.042→1828.686（+29.7481%） / 2694.552→1924.754 / 2834.258→1931.741 | 2533.814→1822.248（+28.0828%） / 2660.327→1868.562 / 2685.107→1925.481 | 调音 QA 共同未过，不采纳 |
| R3 和弦前缀 [`8e10d73` #393](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49830432826) | 2559.831→1740.312（+32.0146%） / 2635.081→1791.433 / 2670.866→1802.415 | 2455.925→1710.693（+30.3442%） / 2511.262→1806.841 / 2571.027→1820.175 | 调音 G5 共同未过，不采纳 |

以上各臂、各模式均 0/24 <380 ms。逐对核验母带与九条分轨的 PCM16 WAV 字节、解码 PCM 和 G1–G5 数值，均一致。punch 样本全部通过；R3 调音仅计时第 8–19 次（含两端，12 对）两组均未过 G5，冷启动、预热和其余计时样本通过。R1/R2 日志只保存了共同未过的汇总，不能据此指定编号。门禁结果一致不等于通过。

受影响的干音 Float32 采样字节一致，实际读取并核验了借用干音。每种模式 26 对内部原始 FLOAT WAV 容器的差异均验证为 PEAK 时间戳（0 对容器字节相同，0 对有未解释差异），并非所有文件都字节相同。末次修订做了合成样本的本地导出与资格校验：两组各十个 ZIP 音频成员及五门禁一致，不代表实际发布。

[#335 profiler](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49816858811/job/153488565605) 仅供定位：punch / vocal-tune 的单次完整观测约 2212 / 2280 ms；四个重算音轨效果从最早开始到最晚结束约 834 / 872 ms，母带归一化约 220 / 222 ms，独立五项 QA 约 234 / 239 ms，发布 RPC 约 129 / 125 ms。记录会扰动计时，重叠区间不能相加；RPC 也不是子进程 CPU 或 fsync 时间。该试验的独立普通门禁因本地缺固定 G1 对照未通过，不作为放行或提速证据。

**结论：三个试验轮次已结束，无性能优化获采纳，不降低 5%、380 ms 或 QA 标准。** Windows 实机完整路径、生产音频和实际发布均未验证。

- **MCP v5.0.0：** `eb8b075` 的 [push #376](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49826385894) 和 [PR #377](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49826406194) 同提交通过（各 206 通过、8 跳过）。TypeScript 和 413,869 B 单文件 UI 通过；真实 stdio 保留原 11 工具、`aux_pane`/`global` 双入口、同字节构建资源、引擎切换及过期 revision 拒绝。适用 G1–G5；缺项显示未评估。两次普通门禁均跳过性能手动步骤，未安装宿主、未部署。
- **SFZ 后端：** `b3fad4d` 的 [push #400](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49834123224) 和 [PR #401](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49834142923) 同提交通过（各 210 通过、8 跳过）。保留原 66 条路由顺序与行为，加 1 条受限 SFZ 路由；57 个内置音色保留。浏览器接入与其他独立 G6 功能仍按各自结果验收，不在此宣称完成。

本节只记录上述已验证提交；最新分支状态见草稿 PR Checks。


### G6 功能补充 · 本机试点和可用入口

下表为**各自精确提交**的普通 push / Draft PR 门禁，均通过；不计作 380 ms 性能裁判。[Draft PR #3](https://github.com/KatouAkane/muse-wish-studio-dot/pull/3) 仍未合并、未发布。

| 检查点 | 源提交与门禁 | 每边通过 / 跳过 |
| --- | --- | ---: |
| 用户 SFZ 试听接入 | [`56a3705`](https://github.com/KatouAkane/muse-wish-studio-dot/commit/56a37050fbf9b86a69ae5d478155f8656963ffdb)，[#412 push](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49838307162) / [#413 PR](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49838323925) | 211 / 8 |
| 1–3.5 kHz 人声避让 | [`939fcbe`](https://github.com/KatouAkane/muse-wish-studio-dot/commit/939fcbea4380709b9707397946d1c137a6b2fe43)，[#447 push](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49845771375) / [#448 PR](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49845789311) | 216 / 8 |
| 电脑键盘和 Web MIDI 录入 | [`d35ea13`](https://github.com/KatouAkane/muse-wish-studio-dot/commit/d35ea13e6aa5b9185e344888ac1ca79053cbcc70)，[#468 push](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49850362196) / [#469 PR](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49850382655) | 218 / 8 |
| 既有谱面单音和声 | [`b6e3259`](https://github.com/KatouAkane/muse-wish-studio-dot/commit/b6e3259fe14b75e5b1f35b2a68a5afbc27eb7fa9)，[#482 push](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49857961611) / [#483 PR](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49857978795) | 222 / 8 |
| 修音面板的两项本机入口 | [`973f2a7`](https://github.com/KatouAkane/muse-wish-studio-dot/commit/973f2a70a41cae04d00213d461b589890c45f8de)，[#494 push](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49863208076) / [#495 PR](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49863223111) | 224 / 8 |

- **用户 SFZ：** 同源按需试听，保留 57 个内置音色。实际服务返回的静态合成器与 WAV 通过 Node VM 的合成 Web Audio 测试：选择受限、单音不等待私有样本、下一次可用、取消且最多两项并发；不等于实体设备或批量 SFZ 验证。入库 `frontend/web_synth.js` 为 73,193 B，SHA-256 `e14a3ca48ca4fe5d1169052d3851b9554f5080ca06652386578bde4fb366f3bc`。
- **录入：** 精确入库 IIFE 的独立时钟与 Chromium 挂载测试覆盖电脑键盘、模拟 Web MIDI、6/8 栅格和既有保存路径；未测实体 MIDI、实体音频设备或 Windows。入库 `frontend/studio.js` 为 352,763 B，SHA-256 `ad669e4efeb91937b377a86d5a62964fb4a17ec0b08b42e2f2dac21f55ef89ae`，在最后 UI 检查点未变化。
- **避让与和声：** 实际本机环回请求验证 1–3.5 kHz 避让仅改变既有和弦湿轨及母带，输入干声未变；默认 1.2–3.2 kHz 的冷、热输出与旧版逐字节一致。另一项以经 SHA-256 校验的 16 kHz、6/8 合成留存主唱生成一枚现有谱面和声：干湿声基频误差均小于 15 音分，前两个独立 LPC 共振峰偏差均不超过 10%；朴素同音高重采样的两个共振峰各偏移至少 20%。和声干轨只改选定片段，原留存录音及主唱在内的其余八轨干湿字节一致。锁定段、现有用户和声录音或无效来源不会被覆盖；未验证真人录音、完整乐句或批量处理。
- **修音面板：** 独立区分全曲和弦避让和本段单音和声。只在本机同源、选定当前段落和版本后读取至多三条留存录音候选，响应禁止缓存，界面不展示内容指纹或路径。真实沙箱 Chromium 在挂载 FastAPI 上验证旧段落迟到响应被丢弃、取消和脚本模拟点击不写入、每项明确确认才提交；没有外部请求或自动播放。入库 `frontend/performance.js` 为 25,661 B，SHA-256 `ebd185e8db5624f15f84d39f1d0dc6fc00d4eceeddec9dd11b3eadb874e81839`。

**功能试点验证不等于 G6 严格性能验收。** 保留 [#393](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49830432826) 的实测记录：两模式各 0/24 次低于 380 ms；vocal-tune 第 8–19 次（含两端）两组共同未过 G5。没有采纳 R1–R3 性能候选，没有第四轮。未做生产发布、实机宿主部署或真人录音验收。


## G18 Wave 1 保底验收（2026-12-18 JST）

- 四仓交叉基线：Bunko `bdc5a527c10b002481cb62bd1ece395cd1df8b03`；Comfy `74fc28fc4fbecffdc59ae1693fc2c840952da817`；MuseWish `772bd799a40767123e2d05437df57ad4af869536`；Flow `56ed31619a5cda1fbd1b979ba00e6883d42af393`。本节是报告补记，不替代这些已跑产物的原始收据。
- [G18 联跑](https://github.com/KatouAkane/flow-video-director-dot/actions/runs/50115394130) 17 步退出 0，收录 38 项输入；加固复跑的 MP4、原 WAV/PCM16、ASS/VTT 均逐字节一致。[回放包](https://github.com/KatouAkane/flow-video-director-dot/actions/runs/50115394130/artifacts/17145581772) 为合成数据，保留至 2026-12-25 02:38 JST，不是永久归档。
- 画面审计：1280×720、24 fps、288 帧、12 秒；PTS 首尾 0 / 287000（1/24000）。Iris 运动/口型取样第一句约 0.33–0.92 秒，第二句约 4.50–5.79 秒；另一路 Twin 不应驱动 Iris（核对线索，非主观观测）。黑板连续可读性、光包边缘观感仍待原生验看。
- 波形审计：独立 WAV 24 kHz 双声道 PCM16，288000 采样帧；闪避 -7.5000 dB，原 WAV -14.0 LUFS / -4.1 dBTP；MP4 AAC 的 1197 个 40 ms 窗（10 ms 步进）最低相关 0.99808、最差绝对增益差 0.172 dB。计量不替代试听。
- **原生双遍视听未执行**：云端控制界面未提供可供助手直接接收的连续有声回放。本保底封存按指令采用画面/波形量化替代，不宣称已看完或听完，也不把它算作真机验收。
- 同线程 Top-10 / Fix-Top-3：① 子进程超时与清理（已修）；② 局部掉音、增益/尾长异常（已修）；③ 输入篡改/发布前分支漂移（已修）；④ 主观原生 AV；⑤ 源 WAV 与交付 AAC 响度不可混称；⑥ 工具链版本重现；⑦ Windows 11 真机；⑧ 实际 GPU/桌面绘图软件；⑨ preflight 结构化故障报告；⑩ 单镜头及占位字幕的覆盖限制。前三项修复以已链接复跑为证，未修改 Wire A–D。

本仓口径：MuseWish：Wave 1 程序化双角色音轨、分角色时序与闪避；此轮字幕边车为占位，不算 G21 字幕交付。

## G23 Wave 2 机器验收记录

- 六卡专用联跑：[50201733065](https://github.com/KatouAkane/flow-video-director-dot/actions/runs/50201733065)，四站实际退出码均为 0。Flow 同源普通 [Dot Gate 50201733072](https://github.com/KatouAkane/flow-video-director-dot/actions/runs/50201733072) 另行全绿。验收绑定下列实现 SHA；本档案提交不改实现。
- 准确来源：Bunko `1f31d4a787d14777edcafa06a78c2afe137fdb52`；Comfy `027c69ece2590c4dc79e4f1e94f9f4f6bc5bbd7d`；MuseWish `d0291c999dd268875e7a35e47ce9bb4225bfdeb2`；Flow `5b59c4a53410d501ae7e888998316340cf231274`。Flow 的 G22 先行基线 `2f94dd18504d51c37ee155b3e20a6f553d38b5a0`。
- [合成回放与五轨工程](https://github.com/KatouAkane/flow-video-director-dot/actions/runs/50201733065/artifacts/17184538458)：12 秒、24 fps、288 帧；回放 MP4 SHA-256 `0653eb7601a596cd94921da1e97308e0e4c2a42952165d834380b2b47defc8bc`，五轨包 `132f0e30356db0f471aa3c0ff674785fda4697da3a03bc273e9d4d302e52115c`。外层 GitHub artifact 由 Actions 保留至 2026-12-25 10:32 JST，不是永久文件库。
- 同线程 Fix-Top-3：① 从真实四仓入口、校验实时分支与完整有界收据；修复首轮 Flow 将 Job 的切段 ID 读错，复跑四站 exit 0。② 验实际 B/姿势/像素，单层改动、13 PNG 未改、Twin 清单相同，前两卡各 28 帧检验说话者与闭口听者。③ 验三个实际渲染平面与同钟的两条 Muse 前母带 PCM，不复用扁平轨；独立解码查 Alpha/起点/长度，另以原主混输出预演。
- Top-10 余项：真实机位越轴（第 3、5 卡）、黑板/字幕读得清的主观验收、FCPXML 模式及实机导入、连续有声回放、Krita/Win11/NVENC 真机、整集与性能棘轮、制品留存。第 1 帧段黑板投影与字幕像素检查不是实机双遍回放。
- **验收口径：2026-12-18 10:40 JST，仓主同意按本轮机器量化证据收口与封存，原生两遍带声视听及官方 FCPXML 1.9 DTD 校验待本机终审补验。** 官方 Apple 1.9 DTD 未取得可信固定拷贝，未实际验证；macOS/Windows 非编导入、桌面 Krita、Windows 11/RTX5070 以及 G21 同机 24 次双模棘轮未验。只交合成、未使用付费 API，没有 main 或 G18 修改。最终报告分支以各自精确 SHA 的实际门禁为准。

## Wave 2.5 B 本地 BUILD 同线程自审

基线 `f4793ab`。专项证据见 `tests/test_wave25_music_kitchen.py`，13 项离线测试通过。前三项已修复并复测。

| 排位 | 风险与处理 | 证据 |
| --- | --- | --- |
| 1 | 异常文本或音频回显泄漏凭据。隔离异常上下文，拦截两种环境密钥的明文回显 | `lyria4_byok.py:77`，测试第 187 行 |
| 2 | Flow 拒收静音或相同的对白轨。在 PCM16 量化后校验，按下游 path 和 sha256 生成可选六轨清单 | `seiyuu_voice_bank.py:127–179`，测试第 319 行 |
| 3 | 截断 MP3 被记为成功。检查 ID3 偏移与首帧长度，未对整曲解码 | `lyria4_byok.py:50`，测试第 187、201 行 |
| 4 | 未授权调用、非有限预算与目录冲突。十进制审批，先独占建目录再请求，禁止自动重试 | 测试第 145、212 行 |
| 5 | 声卡授权和人声输入。闭合字段、授权白名单和纯器乐校验，授权证明与生成内容仍需人工核对 | 测试第 145、232 行 |
| 6 | 奇数帧半采样偏差。绝对帧换算，口型截至指定帧数 | 测试第 245 行，25 帧在 44.1/48 kHz 分别为 45938/50000 个采样 |
| 7 | 跨镜互切、削波。拒绝第三路并发，5 ms 边缘窗，双轨共用余量 | 测试第 245、304 行，两种采样率的合成双轨及合混各试听两遍 |
| 8 | NTFS 路径逃逸。沿用 safe_fs 钉住目录，临时目录实测输入和输出 junction 均拒绝，未新增 ctime 比较 | 测试第 280 行，另做 Windows 目录联接实验 |
| 9 | Colab 误断连或脚本注入。独立任务脚本以 JSON 嵌入数据，成功与失败均按显式开关执行 | 测试第 103 行，未连接实际 Colab |
| 10 | 跨仓时钟与 XML 互通。相邻 Flow v2 工作副本用合成视频标识和 PCM 执行 compile_edit 与 verify，两种时钟均通过 | 内存接口验证 FCPXML 1.9 结构，未验证真实视频解码、官方 DTD 或非编软件导入 |
