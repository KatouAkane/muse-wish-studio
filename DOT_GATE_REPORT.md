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
