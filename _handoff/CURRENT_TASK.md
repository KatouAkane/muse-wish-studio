# SE-Collab Handoff Ticket — M7B Final Blind Re-Audit (`FINAL_AUDIT` Read-Only Mode)

- **Ticket ID**: `MUSEWISH-M7B-FINAL-AUDIT-20261207`
- **Protocol**: SE-Collab Cross-Model Heterogeneous Final Verification (`AUDIT` Read-Only)
- **Target Auditor**: ChatGPT Plus · Codex **`gpt-6.2-astra` (`High`)**
- **Workspace Root**: `d:\ai\gemini\音乐`
- **Companion Plugin Root**: `C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio`
- **Prior Audit Baseline (Preserved Intact)**: `d:\ai\gemini\音乐\_handoff\REVIEW.md` (`BLOCK` — 11 P0, 9 P1, 1 P2)
- **Patched By**: Antigravity · `Gemini 4 Neon (High)` (`2026-12-07`)

---

## 1. Strict Read-Only Contract (Mandatory Guardrails)

1. **Read-Only Scope**: Do **NOT** edit, format, or mutate any source, pack, script, test, plugin file, or existing user project (`d:\ai\gemini\音乐\projects\mw_20261207_043448_7c34fa`).
2. **Preserve Baseline Report**: Do **NOT** overwrite `d:\ai\gemini\音乐\_handoff\REVIEW.md`.
3. **Single Allowed Output File**: Write your complete final audit verdict exclusively to:
   - `d:\ai\gemini\音乐\_handoff\FINAL_REVIEW.md`
4. **Anti-Anchoring & Adversarial Re-Check**: Treat the patch summary below purely as a navigation index — independently read the actual files on disk, execute verification commands and adversarial boundary probes in temporary directories, and actively attempt to break each fix or find regressions introduced by the patch.

---

## 2. Modified & Added Files Inventory (M7A Patch Diff Scope)

### Workspace (`d:\ai\gemini\音乐`)
- `studio_core/models.py` — `revision`, `render_manifests`, `repair_state`, `validate_chord_bar` / `validate_section_chords` / `validate_blueprint_strict` (`strict=False` on legacy load, `strict=True` on write).
- `backend/project_store.py` — `ProjectExistsError`, `RevisionConflictError`, `is_reparse_or_symlink`, `assert_safe_descendant`, `cross_process_project_lock` (`.project.lock` via `O_CREAT|O_EXCL`), `_atomic_replace_with_retry`, exclusive `create_project`, CAS `save_project`, `commit_artifacts`.
- `backend/app.py` — `expected_revision` & 409 conflict handling, exclusive create 409, `_assert_locked_sections_intact` + `section_locks`, read-only copy evaluation for `prosody-fix (apply_fix=False)`, render credential verification in `/render` & `/export`, 4-gate ZIP gating + stale ZIP revocation, bounded chunked upload (`_read_upload_bounded`) + `ThreadPoolExecutor` / semaphore offload, multi-variant originality check (`A/B/C`), 2-round auto-repair circuit breaker integration.
- `studio_cli.py` — Exclusive create non-zero exit, `render_manifests["audio"]` / `render_manifests["export"]` credentials, `verify_render_credential` in `qa`, multi-variant originality check, 4-gate ZIP gating.
- `studio_core/export/export_suite.py` & `studio_core/export/__init__.py` — `build_render_credential`, `verify_render_credential`, clean empty staging directory export (`_replace_directory_contents`), strict 4-Gate ZIP release gating (`release_zip_blocked`).
- `studio_core/audio/engine_router.py` — `validate_wav_file`, bounded HTTP reads (`80 MiB`), removal of arbitrary absolute `wav_path` protocol, controlled `exchange_dir` relative `exchange_file` validation, copy-backup + final atomic promotion preserving white-box `master.wav` on GPU failure.
- `studio_core/audio_qa_gate.py` — G3 strong-beat bass chord support vs weak-beat passing tones + explicit `exempt_no_bass_notes` rule; G4 vocal-only-exempt-when-`instrumental`, missing-melody section failure, `breath_ok` gate wiring.
- `studio_core/prosody_guard.py` — Missing-melody / zero-token failure, true phrase-tail `>= 0.50` beat breath check, direct English primary-stress metric position check, Japanese explicit furigana `漢字(かな)` support & unresolved kanji `pending_reading_confirmation` score cap.
- `studio_core/export/midi_writer.py` — Separate major/minor SMF 0x59 key signature maps (`A minor -> ff59020001`), 4-byte / `0x0FFFFFFF` VLQ bounds & unterminated decode error.
- `studio_core/style_learner.py` — Bounded WAV frame decoding (`90s`), 4-byte `_read_vlq`, honest WAV pull-sheet wording when intervals are absent, explicit `passed` / `collision` / `insufficient_evidence` originality statuses.
- `studio_core/audio/alchemy_ingestor.py` — Bounded WAV frame decoding (`60s`) via `sf.SoundFile`.
- `studio_core/model_router.py` — Corrected 2-consecutive-low-gain-round circuit breaker (`should_circuit_break_retries`, `record_repair_round`, `reset_repair_state_on_manual_edit`).
- `frontend/studio.js` — DOM `dataset` + `textContent` chord button construction (P0-05), merged per-(project, variant) autosave queue + flush-before-switch + `_viewGen`/`_saveSeq` stale response guard (P1-02), mixer slider `id`/`name`/`<label>`/`aria-label`/`aria-valuetext` (P2-01), QA-blocked ZIP banner notice.
- `scripts/setup_phase2_gpu.bat`, `scripts/phase2_lock.json`, `scripts/verify_phase2_lock.py` — Removed floating `git clone --depth 1`, pinned exact pip package versions (`demucs==4.0.1`, `basic-pitch==0.4.0`, etc.), fail-closed verifier for versions, 40-char commit SHAs, SPDX licenses, and weight SHA-256 digests.
- `tests/test_m1_m2_core.py` (updated circuit breaker expectation) & `tests/test_m7a_audit_regressions.py` (17 new M7A regression tests).

### Companion Plugin (`C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio`)
- `server/index.mjs` — Shared `.project.lock` cross-process locking + `revision` CAS (`expectedRevision`), `isReparseOrSymlink` + `assertSafeDescendant` / `resolveProjectFile` boundary checks, explicit validation in `musewish_get_project_detail`.
- `src/app-client.js` & rebuilt `dist/app.html` — Passes `expectedRevision` on `musewish_toggle_section_lock`.
- `tests/smoke_mcp.mjs` — Added stale `expectedRevision` conflict check and symlink/junction escape check.

---

## 3. Patch Baseline Verification (Reported by Patch Session — Re-Verify Independently)

| Gate | Command | Reported Result |
| :--- | :--- | :--- |
| **Python Full Suite** | `python -m unittest discover -s "D:\ai\gemini\音乐\tests" -p "test_*.py" -v` | **50/50 OK** (`87.319s`) |
| **MCP Plugin Smoke** | `node "C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio\tests\smoke_mcp.mjs"` | **6/6 PASS** (`wavSnippet=128044B`, `prosody=100/100`) |
| **Browser Live Walkthrough** | Isolated temp server `127.0.0.1:8769` (`m7a_browser_demo_a` & `m7a_historical_xss`) | **0 console errors, 0 failed HTTP requests (28/28)**; verified historical malformed `bar` plain text, autosave BPM+Key merge, lock persistence, 30/30 mixer slider a11y & save, render QA 99.5, export ZIP |

**Unverified Environment Boundaries (Explicitly Disclosed)**:
- Real 8GB local GPU worker (`ACE-Step 1.5`, `DiffRhythm 2`, `OpenVoice V2`, `CosyVoice 2`), real upstream weight downloads (`pinned_commit` / `weights_sha256` kept fail-closed empty in `scripts/phase2_lock.json`), cloud BYOK slots, and online `edge-tts` were NOT executed; GPU checks used loopback mock HTTP handlers.

---

## 4. High-Priority Final Re-Audit Focus Areas

Please verify every item from `_handoff/REVIEW.md` (`P0-01`..`P0-11`, `P1-01`..`P1-09`, `P2-01`) and actively probe for edge-case regressions:
1. **Cross-Process Interleaving (`P0-03`)**: Probe Python `ProjectStore` vs Node `server/index.mjs` concurrent writes on the same temp project, stale lock recovery, and `commit_artifacts` vs concurrent edits.
2. **File & Junction Boundaries (`P0-06`, `P0-11`)**: Check symlink/junction escapes on `projects/<id>`, `audio/`, `export/`, `uploads/`, `_personas/`, and GPU `exchange_dir` (including nested paths or TOCTOU).
3. **Export Credential & Release Gate (`P0-01`, `P0-02`, `P0-08`, `P0-09`, `P0-10`)**: Re-test `Export A -> BPM change -> Export B -> repeat Export B -> sample_rate change`, pre-planted silent WAV, muted silent master revoking prior ZIP, missing melody on vocal section, all-mismatched bass, and corrupt GPU WAV preserving white-box master.
4. **Lock Invariance & HTML Safety (`P0-05`, `P0-07`, `P1-02`, `P2-01`)**: Verify no bypass remains in `PUT /blueprint`, `PATCH /projects/{id}`, `prosody-fix`, `rewish`, `reroll-track`, `pattern-sync`, `plus-bridge`, or `frontend/studio.js` save queue & DOM rendering.
5. **Musicology, Uploads, Repair Breaker & Clean-Room (`P1-01`, `P1-03`..`P1-09`)**: Verify minor key signatures, 4-byte VLQ limits, 0.50-beat breath & English stress, Japanese furigana/unknown kanji, originality statuses across A/B/C, 2-consecutive-low-gain-round breaker vs manual edits, fail-closed `phase2_lock.json`, and 100% MIT clean-room compliance.

---

## 5. Required Output Structure for `_handoff/FINAL_REVIEW.md`

1. **Final Executive Verdict**: `APPROVE` / `APPROVE WITH RESIDUAL P1/P2` / `BLOCK (P0 REMAINING)` + summary counts (`Closed: X/21`, `Reopened/New P0: Y`, `P1: Z`, `P2: W`).
2. **Issue-by-Issue Closure Table (`P0-01`..`P0-11`, `P1-01`..`P1-09`, `P2-01`)**: `ID` | `Status (CLOSED / PARTIAL / OPEN)` | `Independent Verification Evidence`.
3. **Any Remaining or Newly Discovered Findings**: With exact `File:Line`, reproduction/evidence, impact, and minimal fix.
4. **Clean-Room, Security & Release Sign-Off**: Explicit pass/fail table and disclosed scope boundaries (mock GPU vs real GPU).
