"""M7A Blind Audit Regression Suite (Covers P0-01..P0-11, P1-01..P1-09, P2-01).

All write-based verifications run strictly inside isolated temporary directories;
existing user projects in `d:\\ai\\gemini\\音乐\\projects` are never mutated.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from tests.parallel_suite import load_tests
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from backend.app import create_app
from backend.project_store import ProjectExistsError, ProjectStore, RevisionConflictError
from studio_core.audio.engine_router import AudioEngineRouter
from studio_core.audio_qa_gate import (
    compute_blueprint_hash,
    evaluate_g3_harmonic_alignment,
    evaluate_g4_prosody_and_lyrics,
    run_audio_qa_gate,
)
from studio_core.export.export_suite import export_project_bundle
from studio_core.export.midi_writer import build_blueprint_midi_bytes, decode_vlq, encode_vlq, write_blueprint_midi
from studio_core.models import SectionSpec, SongProject, WishBlueprint
from studio_core.prosody_guard import evaluate_and_align_section, split_japanese_morae
from studio_core.style_learner import check_melody_originality, extract_style_dna_from_midi, extract_style_dna_from_wav
from studio_core.wish_composer import compose_wish_blueprint


def _make_wav_bytes(sr: int = 22050, duration_sec: float = 0.6, freq_hz: float = 440.0, amp: float = 0.25) -> bytes:
    n = max(128, int(sr * duration_sec))
    t = np.linspace(0.0, duration_sec, n, endpoint=False)
    mono = amp * np.sin(2.0 * math.pi * freq_hz * t)
    stereo = np.column_stack([mono, mono]).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, stereo, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


class TestM7ADataProtectionAndConcurrency(unittest.TestCase):
    """P0-03, P0-04, P0-07: Cross-process CAS, exclusive create, lock invariance, legacy compatibility."""

    def test_p0_03_cross_process_interleaved_saves_and_legacy_compat(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_cas_") as tmp:
            store = ProjectStore(tmp)
            bp = compose_wish_blueprint("夏夜电车昭和 City Pop", genre_pack_id="citypop_1984")
            bp.sections = bp.sections[:2]
            proj = store.create_project(bp, project_id="cas_demo")
            self.assertEqual(proj.revision, 1)

            # Backward compatibility: strip `revision`, `render_manifests`, `repair_state` (legacy project.json)
            pjson = store.project_json_path("cas_demo")
            raw_legacy = json.loads(pjson.read_text(encoding="utf-8"))
            raw_legacy.pop("revision", None)
            raw_legacy.pop("render_manifests", None)
            raw_legacy.pop("repair_state", None)
            pjson.write_text(json.dumps(raw_legacy, ensure_ascii=False, indent=2), encoding="utf-8")

            loaded_legacy = store.load_project("cas_demo")
            self.assertEqual(loaded_legacy.revision, 1)

            # Spawn two independent Python processes that both load revision 1 and race to save different fields
            barrier_file = Path(tmp) / "go.flag"
            ready_a = Path(tmp) / "ready_a.flag"
            ready_b = Path(tmp) / "ready_b.flag"
            worker_code = """
import json, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from backend.project_store import ProjectStore, RevisionConflictError
store = ProjectStore(sys.argv[2])
proj = store.load_project(sys.argv[3])
Path(sys.argv[4]).write_text("ready", encoding="utf-8")
while not Path(sys.argv[5]).exists():
    time.sleep(0.01)
if sys.argv[6] == "title":
    proj.blueprint.title = "Process_A_Title"
else:
    proj.blueprint.bpm = 142
try:
    saved = store.save_project(proj)
    print(json.dumps({"status": "ok", "revision": saved.revision, "field": sys.argv[6]}))
except RevisionConflictError as exc:
    print(json.dumps({"status": "conflict", "expected": exc.expected_revision, "current": exc.current_revision, "field": sys.argv[6]}))
"""
            proc_a = subprocess.Popen(
                [sys.executable, "-c", worker_code, str(WORKSPACE_ROOT), tmp, "cas_demo", str(ready_a), str(barrier_file), "title"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            proc_b = subprocess.Popen(
                [sys.executable, "-c", worker_code, str(WORKSPACE_ROOT), tmp, "cas_demo", str(ready_b), str(barrier_file), "bpm"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline and not (ready_a.exists() and ready_b.exists()):
                time.sleep(0.02)
            self.assertTrue(ready_a.exists() and ready_b.exists(), "Both worker processes must reach load barrier")
            barrier_file.write_text("go", encoding="utf-8")

            out_a, err_a = proc_a.communicate(timeout=15)
            out_b, err_b = proc_b.communicate(timeout=15)
            self.assertEqual(proc_a.returncode, 0, msg=err_a)
            self.assertEqual(proc_b.returncode, 0, msg=err_b)

            res_a = json.loads(out_a.strip())
            res_b = json.loads(out_b.strip())
            statuses = sorted([res_a["status"], res_b["status"]])
            self.assertEqual(statuses, ["conflict", "ok"], msg=f"Expected 1 ok + 1 conflict, got {res_a}, {res_b}")

            final_proj = store.load_project("cas_demo")
            self.assertEqual(final_proj.revision, 2)
            winner = res_a if res_a["status"] == "ok" else res_b
            if winner["field"] == "title":
                self.assertEqual(final_proj.blueprint.title, "Process_A_Title")
            else:
                self.assertEqual(final_proj.blueprint.bpm, 142)

            # Long-running render commit_artifacts must reject stale blueprint hash without overwriting newer edits
            stale = store.load_project("cas_demo")
            final_proj.blueprint.bpm = 150
            store.save_project(final_proj)
            with self.assertRaises(RevisionConflictError):
                with store.prepared_stage(stale, "audio"):
                    self.fail("A stale snapshot must not obtain a preparation lease")

    def test_p0_04_exclusive_create_rejects_duplicate_id_api_store_and_cli(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_dup_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)

            r1 = client.post(
                "/api/wish",
                json={"wish_text": "初次创建的测试工程", "project_id": "unique_id_01", "bpm_override": 124, "generate_variants": False},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()["project"]["blueprint"]["bpm"], 124)

            # Second API create with same ID must return 409 and preserve original BPM
            r2 = client.post(
                "/api/wish",
                json={"wish_text": "企图覆盖的第二个工程", "project_id": "unique_id_01", "bpm_override": 92, "generate_variants": False},
            )
            self.assertEqual(r2.status_code, 409)
            r_get = client.get("/api/projects/unique_id_01")
            self.assertEqual(r_get.json()["project"]["blueprint"]["bpm"], 124)

            # Direct ProjectStore create must raise ProjectExistsError
            store = ProjectStore(tmp)
            bp2 = compose_wish_blueprint("直接 Store 覆盖尝试")
            with self.assertRaises(ProjectExistsError):
                store.create_project(bp2, project_id="unique_id_01")

            # CLI duplicate create must exit non-zero and preserve original project
            proc = subprocess.run(
                [
                    sys.executable,
                    str(WORKSPACE_ROOT / "studio_cli.py"),
                    "--projects-dir",
                    tmp,
                    "wish",
                    "CLI 重复 ID 测试",
                    "--project-id",
                    "unique_id_01",
                    "--no-variants",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(store.load_project("unique_id_01").blueprint.bpm, 124)

    def test_p0_07_section_lock_invariance_across_blueprint_sections_and_readonly_prosody_audit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_lock_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            r_wish = client.post(
                "/api/wish",
                json={"wish_text": "夏夜末班车昭和 City Pop", "language_mode": "zh", "generate_variants": False},
            )
            self.assertEqual(r_wish.status_code, 200)
            proj = r_wish.json()["project"]
            pid = proj["project_id"]
            verse_id = next(s["id"] for s in proj["blueprint"]["sections"] if s["kind"] == "Verse")

            # Lock verse explicitly via section_locks
            r_lock = client.put(f"/api/projects/{pid}/blueprint", json={"section_locks": {verse_id: True}})
            self.assertEqual(r_lock.status_code, 200)
            locked_proj = r_lock.json()["project"]
            rev_after_lock = locked_proj["revision"]
            locked_verse_before = next(s for s in locked_proj["blueprint"]["sections"] if s["id"] == verse_id)
            self.assertTrue(locked_verse_before["locked"])

            # 1. Mutating locked section via `sections` patch must return 409
            mutated_secs = json.loads(json.dumps(locked_proj["blueprint"]["sections"]))
            for s in mutated_secs:
                if s["id"] == verse_id:
                    s["lyrics_lines"] = ["企图篡改锁段歌词"]
            r_mut_sec = client.put(f"/api/projects/{pid}/blueprint", json={"sections": mutated_secs})
            self.assertEqual(r_mut_sec.status_code, 409)

            # 2. Simultaneously setting locked=False AND mutating content in one request must return 409
            for s in mutated_secs:
                if s["id"] == verse_id:
                    s["locked"] = False
            r_bypass = client.put(f"/api/projects/{pid}/blueprint", json={"sections": mutated_secs})
            self.assertEqual(r_bypass.status_code, 409)

            # 3. Deleting locked section via full `blueprint` replacement must return 409
            bp_del = json.loads(json.dumps(locked_proj["blueprint"]))
            bp_del["sections"] = [s for s in bp_del["sections"] if s["id"] != verse_id]
            r_del_sec = client.put(f"/api/projects/{pid}/blueprint", json={"blueprint": bp_del})
            self.assertEqual(r_del_sec.status_code, 409)

            # 4. Read-only prosody audit (`apply_fix=False`) must NOT mutate tokens, revision, or disk
            pjson_before = Path(tmp, pid, "project.json").read_text(encoding="utf-8")
            r_audit = client.post(
                f"/api/projects/{pid}/prosody-fix",
                json={"section_id": verse_id, "apply_fix": False},
            )
            self.assertEqual(r_audit.status_code, 200)
            self.assertFalse(r_audit.json()["mutated"])
            self.assertEqual(r_audit.json()["project"]["revision"], rev_after_lock)
            self.assertEqual(Path(tmp, pid, "project.json").read_text(encoding="utf-8"), pjson_before)

            # 5. Targeting locked section with `apply_fix=True` must return 409
            r_fix_locked = client.post(
                f"/api/projects/{pid}/prosody-fix",
                json={"section_id": verse_id, "lyrics_lines": ["覆盖测试"], "apply_fix": True},
            )
            self.assertEqual(r_fix_locked.status_code, 409)

            # 6. Explicit unlock only (no content change) must succeed
            r_unlock = client.put(f"/api/projects/{pid}/blueprint", json={"section_locks": {verse_id: False}})
            self.assertEqual(r_unlock.status_code, 200)
            unlocked_verse = next(s for s in r_unlock.json()["project"]["blueprint"]["sections"] if s["id"] == verse_id)
            self.assertFalse(unlocked_verse["locked"])


class TestM7AFileAndHtmlBoundaries(unittest.TestCase):
    """P0-05, P0-06, P0-11: Chord bar validation/legacy safe load, symlink/junction blocks, GPU exchange guard."""

    def test_p0_05_chord_bar_validation_and_historical_malformed_data_compat(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_xss_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            r_wish = client.post("/api/wish", json={"wish_text": "安全边界测试", "generate_variants": False})
            pid = r_wish.json()["project_id"]
            proj = r_wish.json()["project"]

            # Reject string/HTML-injection `bar` and negative `bar` on write
            bad_secs = json.loads(json.dumps(proj["blueprint"]["sections"]))
            bad_secs[0]["chords"][0]["bar"] = '0" onmouseover="alert(1)"><img src=x>'
            r_bad = client.put(f"/api/projects/{pid}/blueprint", json={"sections": bad_secs})
            self.assertEqual(r_bad.status_code, 400)

            bad_secs[0]["chords"][0]["bar"] = -2
            r_neg = client.put(f"/api/projects/{pid}/blueprint", json={"sections": bad_secs})
            self.assertEqual(r_neg.status_code, 400)

            # Historical abnormal project.json on disk still loads cleanly via GET for safe DOM text display
            pjson = Path(tmp, pid, "project.json")
            disk_raw = json.loads(pjson.read_text(encoding="utf-8"))
            payload_text = '0" onclick="alert(1)"><b>SAFE_TEXT</b>'
            disk_raw["blueprint"]["sections"][0]["chords"][0]["bar"] = payload_text
            pjson.write_text(json.dumps(disk_raw, ensure_ascii=False, indent=2), encoding="utf-8")

            r_get = client.get(f"/api/projects/{pid}")
            self.assertEqual(r_get.status_code, 200)
            self.assertEqual(r_get.json()["project"]["blueprint"]["sections"][0]["chords"][0]["bar"], payload_text)

            # Static check: studio.js builds chord buttons with DOM dataset & textContent, not raw ch.bar HTML
            studio_js = (WORKSPACE_ROOT / "frontend" / "studio.js").read_text(encoding="utf-8")
            self.assertNotIn('data-bar="${ch.bar', studio_js)
            self.assertIn("btn.dataset.bar =", studio_js)
            self.assertIn("barSpan.textContent =", studio_js)

    def test_p0_06_symlink_and_windows_junction_blocked_across_store_and_api(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_link_") as tmp:
            projects_dir = Path(tmp) / "projects"
            outside_dir = Path(tmp) / "outside_secret"
            projects_dir.mkdir()
            outside_dir.mkdir()
            secret_file = outside_dir / "master.wav"
            secret_file.write_bytes(_make_wav_bytes())

            store = ProjectStore(projects_dir)
            bp = compose_wish_blueprint("路径边界验证")
            bp.sections = bp.sections[:1]
            proj = store.create_project(bp, project_id="safe_proj")

            # Replace `audio` subdir with an NTFS junction (Windows) or symlink (POSIX) pointing outside
            audio_link = projects_dir / "safe_proj" / "audio"
            if os.name == "nt":
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(audio_link), str(outside_dir)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            else:
                audio_link.symlink_to(outside_dir, target_is_directory=True)

            # Store must refuse writing/resolving through the junction/symlink
            with self.assertRaises(ValueError):
                store.audio_dir("safe_proj")
            with self.assertRaises(ValueError):
                store.resolve_artifact_path("safe_proj", "audio/master.wav")

            # FastAPI file route must also refuse serving through the junction/symlink
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=projects_dir)
            client = TestClient(app)
            r_file = client.get("/api/projects/safe_proj/files/audio/master.wav")
            self.assertEqual(r_file.status_code, 400)

            # Project directory itself as junction must be blocked and skipped by list_projects
            proj_link = projects_dir / "linked_proj"
            if os.name == "nt":
                subprocess.run(["cmd", "/c", "mklink", "/J", str(proj_link), str(outside_dir)], check=True, capture_output=True)
            else:
                proj_link.symlink_to(outside_dir, target_is_directory=True)
            with self.assertRaises(ValueError):
                store.project_dir("linked_proj")
            listed_ids = [p["project_id"] for p in store.list_projects()]
            self.assertNotIn("linked_proj", listed_ids)

    def test_p0_10_and_p0_11_gpu_corrupt_wav_and_arbitrary_wav_path_preserve_whitebox(self) -> None:
        bp = compose_wish_blueprint("GPU 故障与越界路径验证", genre_pack_id="cyber_synthwave_drive")
        bp.sections = bp.sections[:1]

        with tempfile.TemporaryDirectory(prefix="mw_m7a_gpu_") as tmp:
            secret_outside = Path(tmp) / "outside_secret.wav"
            secret_outside.write_bytes(_make_wav_bytes(freq_hz=880.0))
            exchange_dir = Path(tmp) / "exchange"
            exchange_dir.mkdir()
            valid_exchange = exchange_dir / "ok_gpu.wav"
            valid_exchange.write_bytes(_make_wav_bytes(sr=22050, duration_sec=bp.duration_seconds(), freq_hz=523.25))

            mode_holder = {"mode": "corrupt_riff"}

            class _FaultyGPUHandler(BaseHTTPRequestHandler):
                def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                    return

                def do_GET(self) -> None:  # noqa: N802
                    body = json.dumps({"models": ["ace_step_1_5"], "vram_free_gb": 7.0}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def do_POST(self) -> None:  # noqa: N802
                    _ = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                    m = mode_holder["mode"]
                    if m == "corrupt_riff":
                        body = b"RIFF\x24\x00\x00\x00WAVEfmt truncated_garbage"
                        ct = "audio/wav"
                    elif m == "arbitrary_wav_path":
                        body = json.dumps({"wav_path": str(secret_outside)}).encode("utf-8")
                        ct = "application/json"
                    elif m == "traversal_exchange":
                        body = json.dumps({"exchange_file": "../outside_secret.wav"}).encode("utf-8")
                        ct = "application/json"
                    else:
                        body = json.dumps({"exchange_file": "ok_gpu.wav", "steps": 20}).encode("utf-8")
                        ct = "application/json"
                    self.send_response(200)
                    self.send_header("Content-Type", ct)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            server = HTTPServer(("127.0.0.1", 0), _FaultyGPUHandler)
            port = server.server_address[1]
            th = threading.Thread(target=server.serve_forever, daemon=True)
            th.start()
            try:
                router = AudioEngineRouter(local_gpu_url=f"http://127.0.0.1:{port}", gpu_exchange_dir=exchange_dir)

                # Case 1 (P0-10): Truncated RIFF audio/wav -> rejected, valid white-box master preserved!
                out1 = Path(tmp) / "out_corrupt"
                mode_holder["mode"] = "corrupt_riff"
                res1 = router.render_project_audio(bp, out1, engine_mode="ace_step_1_5", sample_rate=22050, fallback_to_whitebox=True)
                self.assertTrue(res1["degraded_to_whitebox"])
                self.assertEqual(res1["engine"], "symbolic_whitebox")
                master1 = Path(res1["master_wav"])
                self.assertTrue(master1.is_file())
                arr1, sr1 = sf.read(str(master1), always_2d=True)
                self.assertEqual(sr1, 22050)
                self.assertGreater(arr1.shape[0], 1000)

                # Case 2 (P0-11): Arbitrary local wav_path -> rejected, secret never copied, white-box preserved!
                out2 = Path(tmp) / "out_wavpath"
                mode_holder["mode"] = "arbitrary_wav_path"
                res2 = router.render_project_audio(bp, out2, engine_mode="ace_step_1_5", sample_rate=22050, fallback_to_whitebox=True)
                self.assertTrue(res2["degraded_to_whitebox"])
                self.assertNotEqual(Path(res2["master_wav"]).read_bytes(), secret_outside.read_bytes())

                # Case 3 (P0-11): Path traversal via exchange_file -> rejected!
                out3 = Path(tmp) / "out_trav"
                mode_holder["mode"] = "traversal_exchange"
                with self.assertRaises(RuntimeError):
                    router.render_project_audio(bp, out3, engine_mode="ace_step_1_5", sample_rate=22050, fallback_to_whitebox=False)

                # Case 4: Valid file inside controlled exchange_dir -> accepted and atomically promoted!
                out4 = Path(tmp) / "out_ok"
                mode_holder["mode"] = "valid_exchange"
                res4 = router.render_project_audio(bp, out4, engine_mode="ace_step_1_5", sample_rate=22050, fallback_to_whitebox=False)
                self.assertEqual(res4["engine"], "ace_step_1_5")
                self.assertFalse(res4["degraded_to_whitebox"])
                self.assertTrue(Path(res4["whitebox_reference_wav"]).is_file())
                self.assertEqual(Path(res4["master_wav"]).read_bytes(), valid_exchange.read_bytes())
            finally:
                server.shutdown()
                server.server_close()


class TestM7AMasteringQAAndReleaseFlow(unittest.TestCase):
    """P0-01, P0-02, P0-08, P0-09: Export A -> BPM change -> Export B -> Export B, silent/no-melody/bad-bass gates."""

    def test_p0_01_export_a_change_bpm_export_b_repeat_export_b_and_silent_preplant(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_exp_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            r_wish = client.post(
                "/api/wish",
                json={
                    "form_preset": "sketch_45s",
                    "wish_text": "夏夜海风温暖民谣",
                    "genre_pack_id": "indie_folk_ballad",
                    "bpm_override": 96,
                    "generate_variants": False,
                },
            )
            self.assertEqual(r_wish.status_code, 200)
            pid = r_wish.json()["project_id"]
            # Trim to 2 sections for fast deterministic rendering
            secs = r_wish.json()["project"]["blueprint"]["sections"][:2]
            client.put(f"/api/projects/{pid}/blueprint", json={"sections": secs})

            # Pre-plant an 8 kHz silent WAV into export/ before Export A (reproducing REVIEW.md P0-01 attack)
            edir = Path(tmp, pid, "export")
            edir.mkdir(parents=True, exist_ok=True)
            silent_8k = np.zeros((8000, 2), dtype=np.float32)
            sf.write(str(edir / "master.wav"), silent_8k, 8000, format="WAV", subtype="PCM_16")
            silent_sha = hashlib.sha256((edir / "master.wav").read_bytes()).hexdigest()

            # 1. Export A (BPM=96, sr=22050) -> MUST NOT reuse 8kHz silent WAV
            r_exp_a = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_exp_a.status_code, 200)
            ea = r_exp_a.json()
            self.assertTrue(ea["export_result"]["qa_report"]["passed"])
            self.assertIn("bundle_zip", ea["download_urls"])
            wav_a = Path(ea["export_result"]["master_wav"])
            info_a = sf.info(str(wav_a))
            sha_a = hashlib.sha256(wav_a.read_bytes()).hexdigest()
            self.assertNotEqual(sha_a, silent_sha)
            self.assertEqual(info_a.samplerate, 22050)
            dur_a = info_a.frames / info_a.samplerate
            stem_bass_a_info = sf.info(str(Path(ea["export_result"]["export_dir"]) / "stems" / "bass.wav"))
            self.assertEqual(stem_bass_a_info.samplerate, 22050)

            # 2. Change BPM (96 -> 144)
            r_bpm = client.put(f"/api/projects/{pid}/blueprint", json={"bpm": 144})
            self.assertEqual(r_bpm.status_code, 200)

            # 3. Export B (BPM=144, sr=22050) -> MUST re-render with shorter duration & fresh stems
            r_exp_b1 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_exp_b1.status_code, 200)
            eb1 = r_exp_b1.json()
            self.assertFalse(eb1["export_result"]["reused_verified_audio"])
            self.assertTrue(eb1["export_result"]["qa_report"]["passed"])
            wav_b1 = Path(eb1["export_result"]["master_wav"])
            info_b1 = sf.info(str(wav_b1))
            sha_b1 = hashlib.sha256(wav_b1.read_bytes()).hexdigest()
            dur_b1 = info_b1.frames / info_b1.samplerate
            self.assertEqual(info_b1.samplerate, 22050)
            self.assertNotEqual(sha_b1, sha_a)
            # 144 BPM is 1.5x faster than 96 BPM -> duration ratio ~ 96/144 = 0.667
            self.assertLess(dur_b1, dur_a * 0.78)
            stem_bass_b1_info = sf.info(str(Path(eb1["export_result"]["export_dir"]) / "stems" / "bass.wav"))
            self.assertAlmostEqual(stem_bass_b1_info.frames / stem_bass_b1_info.samplerate, dur_b1, delta=0.5)

            # 4. Repeat Export B (BPM=144, sr=22050) -> verifies & reuses matching B credential cleanly
            r_exp_b2 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_exp_b2.status_code, 200)
            eb2 = r_exp_b2.json()
            self.assertTrue(eb2["export_result"]["reused_verified_audio"])
            sha_b2 = hashlib.sha256(Path(eb2["export_result"]["master_wav"]).read_bytes()).hexdigest()
            self.assertEqual(sha_b2, sha_b1)

            # 5. Export B at different sample rate (44100 Hz) -> MUST re-render at 44100 Hz
            r_exp_b44 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 44100})
            self.assertEqual(r_exp_b44.status_code, 200)
            eb44 = r_exp_b44.json()
            self.assertFalse(eb44["export_result"]["reused_verified_audio"])
            info_b44 = sf.info(str(Path(eb44["export_result"]["master_wav"])))
            self.assertEqual(info_b44.samplerate, 44100)
            self.assertEqual(sf.info(str(Path(eb44["export_result"]["export_dir"]) / "stems" / "bass.wav")).samplerate, 44100)

    def test_p0_02_silent_master_fails_qa_blocks_zip_and_revokes_previous_zip(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_zipgate_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            r_wish = client.post(
                "/api/wish",
                json={"form_preset": "sketch_45s", "wish_text": "静默母带阻断发布测试", "genre_pack_id": "indie_folk_ballad", "generate_variants": False},
            )
            pid = r_wish.json()["project_id"]
            bp = r_wish.json()["project"]["blueprint"]
            client.put(f"/api/projects/{pid}/blueprint", json={"sections": bp["sections"][:2]})

            # First export passes -> produces release ZIP
            r_ok = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertTrue(r_ok.json()["export_result"]["qa_report"]["passed"])
            self.assertIn("bundle_zip", r_ok.json()["download_urls"])
            old_zip = Path(r_ok.json()["export_result"]["bundle_zip"])
            self.assertTrue(old_zip.is_file())

            # Mute ALL tracks + disable ambience -> produces true silent master -> G1 & G2 MUST FAIL and block/revoke ZIP!
            muted_mix = [dict(t, mute=True) for t in bp["tracks_mix"]]
            client.put(f"/api/projects/{pid}/blueprint", json={"tracks_mix": muted_mix, "ambience_texture": "none"})
            r_silent = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_silent.status_code, 200)
            es = r_silent.json()
            self.assertFalse(es["export_result"]["qa_report"]["passed"])
            self.assertFalse(es["export_result"]["qa_report"]["gates"]["G1_true_peak"]["passed"])
            self.assertFalse(es["export_result"]["qa_report"]["gates"]["G2_loudness_dynamics"]["passed"])
            self.assertTrue(es["export_result"]["release_zip_blocked"])
            self.assertEqual(es["export_result"]["bundle_zip"], "")
            self.assertNotIn("bundle_zip", es["download_urls"])
            self.assertNotIn("bundle_zip", es["artifact_urls"])
            self.assertFalse(old_zip.exists(), "Stale ZIP from earlier passing export must be purged!")
            self.assertEqual(list(Path(tmp, pid, "export").rglob("*.zip")), [])

    def test_p0_08_g4_rejects_vocal_lyrics_without_melody_and_missing_all_lyrics(self) -> None:
        bp = compose_wish_blueprint("夏夜末班电车昭和 City Pop", genre_pack_id="citypop_1984", language_mode="zh")
        # Clear melody_notes on all vocal sections while keeping real lyrics
        bp_no_mel = WishBlueprint.from_dict(bp.to_dict())
        vocal_sec_ids = [s.id for s in bp_no_mel.sections if s.lyrics_lines]
        self.assertGreater(len(vocal_sec_ids), 0)
        for s in bp_no_mel.sections:
            s.melody_notes = []

        g4 = evaluate_g4_prosody_and_lyrics(bp_no_mel)
        self.assertFalse(g4["passed"])
        self.assertEqual(g4["prosody_score"], 0.0)
        self.assertEqual(set(g4["missing_melody_sections"]), set(vocal_sec_ids))

        # Vocal project losing ALL lyrics must NOT be treated as instrumental pass
        bp_no_lyrics = WishBlueprint.from_dict(bp.to_dict())
        for s in bp_no_lyrics.sections:
            s.lyrics_lines = []
        g4_empty = evaluate_g4_prosody_and_lyrics(bp_no_lyrics)
        self.assertFalse(g4_empty["passed"])

        # Explicit instrumental mode IS exempt
        bp_inst = WishBlueprint.from_dict(bp_no_lyrics.to_dict())
        bp_inst.vocal_gender = "instrumental"
        g4_inst = evaluate_g4_prosody_and_lyrics(bp_inst)
        self.assertTrue(g4_inst["passed"])
        self.assertEqual(g4_inst["mode"], "instrumental")

        # Pure instrumental intro + valid vocal verse still passes
        bp_interlude = WishBlueprint.from_dict(bp.to_dict())
        bp_interlude.sections[0].lyrics_lines = []
        g4_ok = evaluate_g4_prosody_and_lyrics(bp_interlude)
        self.assertTrue(g4_ok["passed"], msg=f"Unexpected G4 failure: {g4_ok}")

    def test_p0_09_g3_enforces_strong_beat_bass_support_and_explicit_no_bass_rule(self) -> None:
        bp = compose_wish_blueprint("低音失配回归验证", genre_pack_id="citypop_1984")
        bp.key_root = "C"
        bp.scale_mode = "major"
        bp.sections = bp.sections[:2]
        for sec in bp.sections:
            sec.chords = [{"bar": b, "beat": b * 4.0, "duration": 4.0, "symbol": "C", "midi_voicing": [60, 64, 67, 72]} for b in range(sec.bars)]
            sec.melody_notes = [{"beat": float(b * 4), "duration": 1.0, "pitch": 64, "velocity": 90} for b in range(sec.bars)]
            # All bass notes C# (pc=1) -> completely out of C major & C chord!
            sec.bass_notes = [{"beat": float(b * 4), "duration": 1.0, "pitch": 37, "velocity": 90} for b in range(sec.bars)]

        g3_bad = evaluate_g3_harmonic_alignment(bp)
        self.assertTrue(g3_bad["bass_present"])
        self.assertEqual(g3_bad["bass_support_ratio"], 0.0)
        self.assertEqual(g3_bad["bass_strong_support_ratio"], 0.0)
        self.assertFalse(g3_bad["passed"], "All-mismatched bass MUST fail G3!")

        # Song with no bass notes follows explicit no-bass rule and passes when melody/chords align
        for sec in bp.sections:
            sec.bass_notes = []
        g3_nobass = evaluate_g3_harmonic_alignment(bp)
        self.assertFalse(g3_nobass["bass_present"])
        self.assertEqual(g3_nobass["bass_rule"], "exempt_no_bass_notes")
        self.assertTrue(g3_nobass["passed"])


class TestM7AP1AndP2Regressions(unittest.TestCase):
    """P1-01, P1-03..P1-09, P2-01."""

    def test_p1_03_and_p1_04_midi_minor_key_signature_and_vlq_bounds(self) -> None:
        # P1-03: A minor -> ff 59 02 00 01; C minor -> ff 59 02 fd 01; D minor -> ff 59 02 ff 01
        bp = compose_wish_blueprint("A小调调号测试", genre_pack_id="cyber_synthwave_drive")
        bp.sections = bp.sections[:1]

        bp.key_root = "A"
        bp.scale_mode = "minor"
        raw_am = build_blueprint_midi_bytes(bp)
        self.assertIn(b"\xff\x59\x02\x00\x01", raw_am)

        bp.key_root = "C"
        bp.scale_mode = "minor"
        raw_cm = build_blueprint_midi_bytes(bp)
        self.assertIn(b"\xff\x59\x02\xfd\x01", raw_cm)

        bp.key_root = "D"
        bp.scale_mode = "minor"
        raw_dm = build_blueprint_midi_bytes(bp)
        self.assertIn(b"\xff\x59\x02\xff\x01", raw_dm)

        # P1-04: VLQ 4-byte ceiling & unterminated decode rejection
        self.assertEqual(encode_vlq(0), b"\x00")
        self.assertEqual(encode_vlq(0x0FFFFFFF), b"\xff\xff\xff\x7f")
        with self.assertRaises(ValueError):
            encode_vlq(0x10000000)  # 268435456 -> would require 5 bytes
        with self.assertRaises(ValueError):
            encode_vlq(-1)
        with self.assertRaises(ValueError):
            decode_vlq(b"\x81\x80", 0)  # unterminated
        with self.assertRaises(ValueError):
            decode_vlq(b"\x81\x80\x80\x80\x00", 0)  # 5 bytes

    def test_p1_05_and_p1_06_breath_half_beat_english_stress_and_japanese_readings(self) -> None:
        # P1-05a: 0.45-beat breath gap (< 0.50) must fail breath_ok and G4
        bp = compose_wish_blueprint("气口边界测试", genre_pack_id="indie_folk_ballad", language_mode="zh")
        bp.sections = bp.sections[:1]
        sec = bp.sections[0]
        sec.bars = 2
        sec.lyrics_lines = ["便利店冰块"]
        # 5 chars, win_end = 8.0, last note ends at 7.55 -> breath = 0.45 < 0.50
        sec.melody_notes = [
            {"beat": 0.0, "duration": 1.0, "pitch": 65, "velocity": 90},
            {"beat": 2.0, "duration": 1.0, "pitch": 67, "velocity": 90},
            {"beat": 4.0, "duration": 1.0, "pitch": 69, "velocity": 90},
            {"beat": 6.0, "duration": 0.5, "pitch": 67, "velocity": 90},
            {"beat": 7.05, "duration": 0.5, "pitch": 65, "velocity": 90},  # tail = 7.55 -> 0.45 breath
        ]
        rep_breath = evaluate_and_align_section(sec, language_mode="zh")
        self.assertFalse(rep_breath["breath_ok"])
        self.assertGreater(len(rep_breath["breath_issues"]), 0)
        g4_breath = evaluate_g4_prosody_and_lyrics(bp)
        self.assertFalse(g4_breath["passed"])
        self.assertFalse(g4_breath["breath_ok"])

        # P1-05b: English primary stress on unaccented weak beat 1.0 must be flagged
        sec_en = SectionSpec(
            id="verse_en",
            kind="Verse",
            label="Verse EN",
            bars=2,
            lyrics_lines=["midnight"],
            melody_notes=[
                {"beat": 1.0, "duration": 0.25, "pitch": 64, "velocity": 85},  # primary 'mid' on unaccented weak beat 1
                {"beat": 2.0, "duration": 0.75, "pitch": 67, "velocity": 90},
            ],
        )
        rep_en = evaluate_and_align_section(sec_en, language_mode="en")
        self.assertTrue(
            any(c.get("reason") == "en_primary_stress_off_accent" for c in rep_en["conflicts"]),
            msg=f"Expected en_primary_stress_off_accent in {rep_en}",
        )

        # P1-06: Japanese unknown kanji flagged & capped below 100; explicit furigana resolves cleanly
        morae_explicit = split_japanese_morae("檸檬(れもん)と風")
        self.assertEqual([m[0] for m in morae_explicit], ["れ", "も", "ん", "と", "か", "ぜ"])

        sec_ja_unknown = SectionSpec(
            id="verse_ja",
            kind="Verse",
            label="Verse JA",
            bars=2,
            lyrics_lines=["檸檬の香り"],
            melody_notes=[
                {"beat": 0.0, "duration": 0.5, "pitch": 64, "velocity": 88},
                {"beat": 1.0, "duration": 0.5, "pitch": 66, "velocity": 88},
                {"beat": 2.0, "duration": 0.5, "pitch": 67, "velocity": 88},
                {"beat": 3.0, "duration": 0.5, "pitch": 69, "velocity": 88},
                {"beat": 4.0, "duration": 0.5, "pitch": 67, "velocity": 88},
            ],
        )
        rep_ja = evaluate_and_align_section(sec_ja_unknown, language_mode="ja")
        self.assertGreater(len(rep_ja["unresolved_ja_readings"]), 0)
        self.assertLess(rep_ja["prosody_score"], 100.0)

    def test_p1_07_originality_status_wav_honesty_and_all_variants_check(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_orig_") as tmp:
            wav_fp = Path(tmp) / "ref.wav"
            wav_fp.write_bytes(_make_wav_bytes(sr=22050, duration_sec=2.0))
            wav_dna = extract_style_dna_from_wav(wav_fp, persona_name="WAV拉片测试")
            self.assertEqual(wav_dna.reference_melody_intervals, [])
            self.assertIn("未评估", wav_dna.pull_sheet_markdown)

            bp = compose_wish_blueprint("测试变体原创检查")
            res_insuff = check_melody_originality(bp, [])
            self.assertEqual(res_insuff["status"], "insufficient_evidence")
            self.assertFalse(res_insuff["evaluated"])
            self.assertIsNone(res_insuff["passed"])

            # Create MIDI StyleDNA and verify POST /api/wish evaluates ALL variants A/B/C
            mid_fp = Path(tmp) / "ref.mid"
            write_blueprint_midi(bp, mid_fp)
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=Path(tmp) / "projects")
            client = TestClient(app)
            r_learn = client.post(
                "/api/style/learn",
                files={"file": ("ref.mid", mid_fp.read_bytes(), "audio/midi")},
                data={"persona_name": "MIDI参考人格"},
            )
            self.assertEqual(r_learn.status_code, 200)
            dna_id = r_learn.json()["style_dna"]["id"]

            r_wish = client.post(
                "/api/wish",
                json={"wish_text": "验证三变体原创检查", "style_dna_id": dna_id, "generate_variants": True},
            )
            self.assertEqual(r_wish.status_code, 200)
            orig = r_wish.json()["originality_check"]
            self.assertIn("variants", orig)
            self.assertEqual(set(orig["variants"].keys()), {"A", "B", "C"})
            self.assertIn(orig["overall_status"], {"passed", "collision", "insufficient_evidence"})

    def test_p1_08_two_round_auto_repair_circuit_breaker_and_manual_edit_separation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_breaker_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            r_wish = client.post(
                "/api/wish",
                json={"wish_text": "两轮熔断测试", "language_mode": "zh", "generate_variants": False},
            )
            pid = r_wish.json()["project_id"]
            # Baseline manual alignment first so subsequent auto-repair rounds have < 0.5 net score gain
            r_base = client.post(
                f"/api/projects/{pid}/prosody-fix",
                json={"apply_fix": True, "repair_source": "manual_edit"},
            )
            self.assertEqual(r_base.status_code, 200)

            # Round 1 auto-repair with <0.5 gain -> must NOT trip on round 1!
            r1 = client.post(
                f"/api/projects/{pid}/prosody-fix",
                json={"apply_fix": True, "repair_source": "auto_repair"},
            )
            self.assertEqual(r1.status_code, 200)
            rs1 = r1.json()["repair_state"]
            self.assertEqual(rs1["rounds_run"], 1)
            self.assertEqual(rs1["consecutive_low_gain_rounds"], 1)
            self.assertFalse(rs1["circuit_broken"])

            # Round 2 consecutive low-gain auto-repair -> MUST trip circuit breaker & record checkpoint!
            r2 = client.post(
                f"/api/projects/{pid}/prosody-fix",
                json={"apply_fix": True, "repair_source": "auto_repair"},
            )
            self.assertEqual(r2.status_code, 200)
            rs2 = r2.json()["repair_state"]
            self.assertEqual(rs2["rounds_run"], 2)
            self.assertEqual(rs2["consecutive_low_gain_rounds"], 2)
            self.assertTrue(rs2["circuit_broken"])
            self.assertEqual(rs2["stop_reason"], "two_consecutive_low_gain_rounds")
            self.assertIsNotNone(rs2["checkpoint"])

            # Round 3 auto-repair -> halted immediately without mutating revision
            rev_at_break = r2.json()["project"]["revision"]
            r3 = client.post(
                f"/api/projects/{pid}/prosody-fix",
                json={"apply_fix": True, "repair_source": "auto_repair"},
            )
            self.assertEqual(r3.status_code, 200)
            self.assertTrue(r3.json()["circuit_broken"])
            self.assertFalse(r3.json()["mutated"])
            self.assertEqual(r3.json()["project"]["revision"], rev_at_break)

            # User manual edit MUST NOT be blocked and resets auto-repair breaker
            r_manual = client.put(f"/api/projects/{pid}/blueprint", json={"bpm": 118})
            self.assertEqual(r_manual.status_code, 200)
            self.assertFalse(r_manual.json()["project"]["repair_state"]["circuit_broken"])
            self.assertEqual(r_manual.json()["project"]["repair_state"]["rounds_run"], 0)

    def test_p1_01_bounded_upload_limits_and_nonblocking_routes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7a_upload_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            # Exceed file count limit (> 8 files) -> 400
            too_many = [("files", (f"f{i}.wav", _make_wav_bytes(duration_sec=0.1), "audio/wav")) for i in range(9)]
            r_many = client.post("/api/style/learn", files=too_many)
            self.assertEqual(r_many.status_code, 400)

            # Unsupported extension on hum-to-song -> 400
            r_ext = client.post(
                "/api/hum-to-song",
                files={"file": ("bad.exe", b"MZ\x90\x00", "application/octet-stream")},
            )
            self.assertEqual(r_ext.status_code, 400)

    def test_p1_09_phase2_gpu_lock_pinned_and_fail_closed(self) -> None:
        gpu_bat = (WORKSPACE_ROOT / "scripts" / "setup_phase2_gpu.bat").read_text(encoding="utf-8")
        self.assertNotIn("git clone --depth 1", gpu_bat)
        self.assertIn("demucs==4.0.1", gpu_bat)
        self.assertIn("basic-pitch==0.4.0", gpu_bat)
        self.assertIn("verify_phase2_lock.py", gpu_bat)

        lock_path = WORKSPACE_ROOT / "scripts" / "phase2_lock.json"
        verifier = WORKSPACE_ROOT / "scripts" / "verify_phase2_lock.py"
        # Lock syntax check passes
        p_chk = subprocess.run(
            [sys.executable, str(verifier), "--lock", str(lock_path), "--check-lock"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p_chk.returncode, 0, msg=p_chk.stdout + p_chk.stderr)

        # Fail-closed: attempting --sync-repos without audited pinned_commit MUST abort non-zero!
        with tempfile.TemporaryDirectory(prefix="mw_m7a_p2_") as tmp:
            fixture = json.loads(lock_path.read_text(encoding="utf-8"))
            fixture["pinned_repositories"]["ACE-Step"]["pinned_commit"] = ""
            missing_pin = Path(tmp) / "missing-pin.json"
            missing_pin.write_text(json.dumps(fixture), encoding="utf-8")
            p_sync = subprocess.run(
                [sys.executable, str(verifier), "--lock", str(missing_pin), "--sync-repos", tmp],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(p_sync.returncode, 0)
            self.assertIn("floating branch clone is blocked", p_sync.stderr)

    def test_p2_01_mixer_sliders_have_accessible_names_and_valuetext(self) -> None:
        studio_js = (WORKSPACE_ROOT / "frontend" / "studio.js").read_text(encoding="utf-8")
        for param in ("gain_db", "pan", "reverb_send", "eq_low_db", "eq_high_db", "sidechain_duck"):
            self.assertIn(f'data-param="{param}"', studio_js)
            self.assertIn(f'-{param}"', studio_js)
        # The source uses the exact escaping helper; esbuild may suffix its local binding.
        mixer_source = (WORKSPACE_ROOT / "frontend" / "src" / "interactions" / "mixer-view.ts").read_text(encoding="utf-8")
        self.assertIn('aria-label="${escapeHtml(`${trackDisplay}', mixer_source)
        self.assertRegex(studio_js, r'aria-label="\$\{escapeHtml(?:[1-9]\d*)?\(`\$\{trackDisplay\}')
        self.assertIn("aria-valuetext=", studio_js)


if __name__ == "__main__":
    unittest.main()
