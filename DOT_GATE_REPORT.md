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

- **180 ms 仍未达标**：各候选场景 0/24 <180 ms、0/24 <500 ms。前一精确实现检查点测到监督式原子发布单阶段 149–215 ms，另有源核验、总线和真峰值等环节；阶段可能重叠，未用删减完整性或缩小负载来换速度。依赖完整 G3 验收的 MuseWish 后续暂不推进。
- 实现提交 `14298329215e029d5df5a830195ecdc5d0f4f02d` 的 [push #204](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49721475627) 与 [PR #205](https://github.com/KatouAkane/muse-wish-studio-dot/actions/runs/49721480568) 均成功，各 173 项通过、8 项跳过，98 项 Python / 2 项 PowerShell AST 检查。临时预览流程已完整撤除。最新文档提交的测试见草稿 PR Checks，不替代上述未达标结果。
