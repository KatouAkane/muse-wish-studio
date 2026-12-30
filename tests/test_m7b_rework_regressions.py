"""M7B Rework Regression Suite — Release Transactions, Boundaries, Audio/Prosody Gates & P1 Closure.

All test projects, fault injections, and temporary artifacts stay strictly inside `tempfile.TemporaryDirectory()`.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from tests.parallel_suite import load_tests
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from backend.app import create_app
from backend.project_store import ProjectStore, RevisionConflictError


def _unpack_zip_blueprint_bpm(zip_bytes: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        bp = json.loads(zf.read("blueprint.json").decode("utf-8"))
        return int(bp["bpm"])


class TestM7BGroup1ReleaseTransactionsAndLocks(unittest.TestCase):
    """P0-01, P0-02, P0-03: Immutable generations, transactional publish, download gating & lock ownership."""

    def test_primary_concurrent_export_96_to_140_vs_165_conflict(self) -> None:
        """96 BPM export -> edit 140 BPM -> start export 140 -> concurrent edit 165 before commit -> 409."""
        with tempfile.TemporaryDirectory(prefix="mw_m7b_g1_conc_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            store: ProjectStore = app.state.store

            r_wish = client.post(
                "/api/wish",
                json={
                    "form_preset": "sketch_45s",
                    "wish_text": "夏夜海风民谣并发事务验证",
                    "genre_pack_id": "indie_folk_ballad",
                    "bpm_override": 96,
                    "generate_variants": False,
                },
            )
            self.assertEqual(r_wish.status_code, 200)
            pid = r_wish.json()["project_id"]
            secs = r_wish.json()["project"]["blueprint"]["sections"][:2]
            r_trim = client.put(f"/api/projects/{pid}/blueprint", json={"sections": secs})
            self.assertEqual(r_trim.status_code, 200)

            # 1. Export 96 BPM succeeds
            r_exp96 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_exp96.status_code, 200)
            exp96 = r_exp96.json()
            self.assertTrue(exp96["export_result"]["qa_report"]["passed"])
            url_96 = exp96["download_urls"]["bundle_zip"]
            zip_96_disk = Path(exp96["export_result"]["bundle_zip"])
            self.assertTrue(zip_96_disk.is_file())
            zip_96_bytes = zip_96_disk.read_bytes()
            zip_96_sha = hashlib.sha256(zip_96_bytes).hexdigest()

            r_dl96 = client.get(url_96)
            self.assertEqual(r_dl96.status_code, 200)
            self.assertEqual(_unpack_zip_blueprint_bpm(r_dl96.content), 96)

            # 2. Edit to 140 BPM
            r_140 = client.put(f"/api/projects/{pid}/blueprint", json={"bpm": 140})
            self.assertEqual(r_140.status_code, 200)

            # 3. Start 140 BPM export; right before commit_artifacts, concurrent edit saves 165 BPM
            orig_commit = store.commit_artifacts
            injected = {"done": False}

            def _commit_with_race(*args, **kwargs):
                if not injected["done"]:
                    injected["done"] = True
                    r_165 = client.put(f"/api/projects/{pid}/blueprint", json={"bpm": 165})
                    assert r_165.status_code == 200
                return orig_commit(*args, **kwargs)

            with mock.patch.object(store, "commit_artifacts", side_effect=_commit_with_race):
                r_exp140 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})

            self.assertEqual(r_exp140.status_code, 409, msg=f"Expected 409 conflict, got {r_exp140.status_code}: {r_exp140.text}")

            # 4. Verify project detail is 165 BPM and does NOT advertise stale/rejected bundle as 165 BPM release
            r_det = client.get(f"/api/projects/{pid}")
            self.assertEqual(r_det.status_code, 200)
            det = r_det.json()
            self.assertEqual(det["project"]["blueprint"]["bpm"], 165)
            self.assertNotIn("bundle_zip", det["artifact_urls"])
            self.assertNotIn("bundle_zip", det["project"]["artifacts"])

            # 5. Original download URL MUST obey committed release state (never serve rejected 140 BPM!)
            r_dl_after = client.get(url_96)
            if r_dl_after.status_code == 200:
                self.fail(
                    f"Old download URL returned 200 after edit to 165 BPM! ZIP BPM={_unpack_zip_blueprint_bpm(r_dl_after.content)}"
                )
            self.assertIn(r_dl_after.status_code, (404, 409))

            # 6. Disk bytes of previously committed 96 BPM ZIP untouched & ZERO 140 BPM ZIP on disk
            self.assertTrue(zip_96_disk.is_file())
            self.assertEqual(hashlib.sha256(zip_96_disk.read_bytes()).hexdigest(), zip_96_sha)
            for zfp in Path(tmp, pid, "export").rglob("*.zip"):
                self.assertNotEqual(_unpack_zip_blueprint_bpm(zfp.read_bytes()), 140)

    def test_p0_01_stray_file_in_stems_never_enters_reused_export_zip(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7b_g1_stray_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            r_wish = client.post(
                "/api/wish",
                json={"form_preset": "sketch_45s", "wish_text": "多余分轨文件隔离验证", "genre_pack_id": "indie_folk_ballad", "generate_variants": False},
            )
            pid = r_wish.json()["project_id"]
            secs = r_wish.json()["project"]["blueprint"]["sections"][:2]
            client.put(f"/api/projects/{pid}/blueprint", json={"sections": secs})

            r1 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r1.status_code, 200)
            gen1_dir = Path(r1.json()["export_result"]["export_dir"])
            stray_file = gen1_dir / "stems" / "old_take.txt"
            stray_file.write_text("stale draft take", encoding="utf-8")

            # Repeat export reuses verified audio from gen1, MUST copy only verified manifest files!
            r2 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r2.status_code, 200)
            e2 = r2.json()["export_result"]
            self.assertTrue(e2["reused_verified_audio"])
            zip_url = r2.json()["download_urls"]["bundle_zip"]
            r_dl = client.get(zip_url)
            self.assertEqual(r_dl.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(r_dl.content), "r") as zf:
                names = set(zf.namelist())
                self.assertNotIn("stems/old_take.txt", names)
                self.assertTrue({"stems/vocal.wav", "stems/bass.wav", "stems/drums.wav", "stems/chords.wav", "stems/arp.wav"}.issubset(names))
            self.assertFalse((Path(e2["export_dir"]) / "stems" / "old_take.txt").exists())

    def test_p0_02_qa_exception_revokes_release_and_blocks_download(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7b_g1_qaerr_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app, raise_server_exceptions=False)
            r_wish = client.post(
                "/api/wish",
                json={"form_preset": "sketch_45s", "wish_text": "QA异常撤销发行资格验证", "genre_pack_id": "indie_folk_ballad", "generate_variants": False},
            )
            pid = r_wish.json()["project_id"]
            secs = r_wish.json()["project"]["blueprint"]["sections"][:2]
            client.put(f"/api/projects/{pid}/blueprint", json={"sections": secs})

            r1 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r1.status_code, 200)
            url_1 = r1.json()["download_urls"]["bundle_zip"]
            self.assertEqual(client.get(url_1).status_code, 200)

            # Case A: Edit BPM then QA raises exception during export -> HTTP 500, no bundle_zip, GET url_1 rejected!
            client.put(f"/api/projects/{pid}/blueprint", json={"bpm": 132})
            with mock.patch("studio_core.export.export_suite.run_audio_qa_gate", side_effect=OSError("injected wav read failure")):
                r_err = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_err.status_code, 500)

            r_det = client.get(f"/api/projects/{pid}")
            self.assertEqual(r_det.status_code, 200)
            self.assertNotIn("bundle_zip", r_det.json()["artifact_urls"])
            self.assertNotIn("bundle_zip", r_det.json()["project"]["artifacts"])
            self.assertIn(client.get(url_1).status_code, (404, 409))

            # Re-export cleanly at 132 BPM -> succeeds again
            r2 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r2.status_code, 200)
            url_2 = r2.json()["download_urls"]["bundle_zip"]
            self.assertEqual(client.get(url_2).status_code, 200)

            # Case B: WITHOUT editing BPM, QA raises exception on re-export -> MUST also revoke url_2!
            with mock.patch("studio_core.export.export_suite.run_audio_qa_gate", side_effect=OSError("injected same-bpm qa crash")):
                r_err2 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_err2.status_code, 500)
            r_det2 = client.get(f"/api/projects/{pid}")
            self.assertNotIn("bundle_zip", r_det2.json()["artifact_urls"])
            self.assertIn(client.get(url_2).status_code, (404, 409))

    def test_p0_01_03_publish_midway_io_failure_preserves_prior_committed_release(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7b_g1_iofail_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app, raise_server_exceptions=False)
            store: ProjectStore = app.state.store

            r_wish = client.post(
                "/api/wish",
                json={"form_preset": "sketch_45s", "wish_text": "发布中途IO失败保护旧产物", "genre_pack_id": "indie_folk_ballad", "bpm_override": 96, "generate_variants": False},
            )
            pid = r_wish.json()["project_id"]
            secs = r_wish.json()["project"]["blueprint"]["sections"][:2]
            client.put(f"/api/projects/{pid}/blueprint", json={"sections": secs})

            r1 = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r1.status_code, 200)
            url_1 = r1.json()["download_urls"]["bundle_zip"]
            zip_1_disk = Path(r1.json()["export_result"]["bundle_zip"])
            bytes_1 = zip_1_disk.read_bytes()

            from backend._commit_supervisor import run_commit
            from tests.test_m7b_r3_windows_boundaries import run_faulted_commit

            # Inject the write error in the commit worker, after the staged generation is promoted.
            def commit_with_write_error(request):
                if request["op"] == "artifact":
                    return run_faulted_commit(Path(tmp), request, "write_error")
                return run_commit(request)

            with mock.patch("backend._commit_supervisor.run_commit", side_effect=commit_with_write_error):
                r_fail = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 44100})
            self.assertEqual(r_fail.status_code, 500)

            # Prior committed generation bytes, project detail, and download MUST stay 100% intact!
            self.assertTrue(zip_1_disk.is_file())
            self.assertEqual(zip_1_disk.read_bytes(), bytes_1)
            r_det = client.get(f"/api/projects/{pid}")
            self.assertEqual(r_det.json()["artifact_urls"]["bundle_zip"], url_1)
            r_dl = client.get(url_1)
            self.assertEqual(r_dl.status_code, 200)
            self.assertEqual(r_dl.content, bytes_1)


if __name__ == "__main__":
    unittest.main()


class TestM7BGroup2LocksAndFileBoundaries(unittest.TestCase):
    """P0-06, P0-07, P0-11: Persisted lock snapshot, combined update/variant switch, nested/exchange boundaries."""

    def test_p0_07_combined_blueprint_sections_locks_variant_switch_and_all_edit_endpoints(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7b_g2_lock_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)

            r_wish = client.post(
                "/api/wish",
                json={"form_preset": "sketch_45s", "wish_text": "组合更新与变体切换锁段不变性测试", "language_mode": "zh", "generate_variants": True},
            )
            self.assertEqual(r_wish.status_code, 200)
            proj = r_wish.json()["project"]
            pid = proj["project_id"]
            verse_id = next(s["id"] for s in proj["blueprint"]["sections"] if s["kind"] == "Verse")

            # Lock verse in Variant A
            r_lock = client.put(f"/api/projects/{pid}/blueprint", json={"section_locks": {verse_id: True}})
            self.assertEqual(r_lock.status_code, 200)
            locked_proj = r_lock.json()["project"]
            orig_verse = next(s for s in locked_proj["blueprint"]["sections"] if s["id"] == verse_id)

            # 1. Exact FINAL_REVIEW bypass: `blueprint` unlocks verse (same content) + `sections` mutates verse in SAME request!
            bp_unlock = json.loads(json.dumps(locked_proj["blueprint"]))
            for s in bp_unlock["sections"]:
                if s["id"] == verse_id:
                    s["locked"] = False
            secs_mut = json.loads(json.dumps(locked_proj["blueprint"]["sections"]))
            for s in secs_mut:
                if s["id"] == verse_id:
                    s["locked"] = False
                    s["lyrics_lines"] = ["组合更新非法篡改锁段歌词"]
            r_combo = client.put(
                f"/api/projects/{pid}/blueprint",
                json={"blueprint": bp_unlock, "sections": secs_mut, "section_locks": {verse_id: False}},
            )
            self.assertEqual(r_combo.status_code, 409)

            # Also without section_locks (pure blueprint unlock + sections mutate)
            r_combo2 = client.put(
                f"/api/projects/{pid}/blueprint",
                json={"blueprint": bp_unlock, "sections": secs_mut},
            )
            self.assertEqual(r_combo2.status_code, 409)

            # Duplicate section IDs attempting to shadow locked section must be rejected
            dup_secs = json.loads(json.dumps(locked_proj["blueprint"]["sections"]))
            dup_copy = json.loads(json.dumps(orig_verse))
            dup_copy["lyrics_lines"] = ["重复ID篡改"]
            dup_secs.append(dup_copy)
            r_dup = client.put(f"/api/projects/{pid}/blueprint", json={"sections": dup_secs})
            self.assertEqual(r_dup.status_code, 409)

            # Verify persisted verse in A is STILL completely intact and locked!
            cur_a = client.get(f"/api/projects/{pid}").json()["project"]
            cur_verse = next(s for s in cur_a["blueprint"]["sections"] if s["id"] == verse_id)
            self.assertTrue(cur_verse["locked"])
            self.assertEqual(cur_verse["lyrics_lines"], orig_verse["lyrics_lines"])

            # 2. Switch to Variant B, lock B's verse, switch back to A, then try switching A -> B + mutating B's locked verse in ONE request!
            r_sw_b = client.put(f"/api/projects/{pid}/blueprint", json={"active_variant": "B"})
            self.assertEqual(r_sw_b.status_code, 200)
            b_proj = r_sw_b.json()["project"]
            b_verse_id = next(s["id"] for s in b_proj["blueprint"]["sections"] if s["kind"] == "Verse")
            r_lock_b = client.put(f"/api/projects/{pid}/blueprint", json={"section_locks": {b_verse_id: True}})
            self.assertEqual(r_lock_b.status_code, 200)
            b_locked_proj = r_lock_b.json()["project"]
            b_orig_verse = next(s for s in b_locked_proj["blueprint"]["sections"] if s["id"] == b_verse_id)

            client.put(f"/api/projects/{pid}/blueprint", json={"active_variant": "A"})
            b_secs_mut = json.loads(json.dumps(b_locked_proj["blueprint"]["sections"]))
            for s in b_secs_mut:
                if s["id"] == b_verse_id:
                    s["locked"] = False
                    s["lyrics_lines"] = ["切换变体顺手篡改B锁段"]
            r_sw_mut = client.put(
                f"/api/projects/{pid}/blueprint",
                json={"active_variant": "B", "sections": b_secs_mut, "section_locks": {b_verse_id: False}},
            )
            self.assertEqual(r_sw_mut.status_code, 409)

            # 3. Verify Re-Wish, reroll, pattern-sync, Plus import, prosody-fix all preserve locked verse in A
            r_rw = client.post(
                f"/api/projects/{pid}/rewish",
                json={"target_section_id": verse_id, "rewish_instruction": "尝试改锁段", "new_lyrics_lines": ["不允许改"]},
            )
            self.assertEqual(r_rw.status_code, 200)
            self.assertFalse(r_rw.json()["rewish_report"]["modified"])

            r_rr = client.post(
                f"/api/projects/{pid}/reroll-track",
                json={"track_name": "melody", "section_id": verse_id},
            )
            self.assertEqual(r_rr.status_code, 409)

            r_ps = client.post(
                f"/api/projects/{pid}/pattern-sync",
                json={"section_id": verse_id, "direction": "dsl_to_notes", "pattern_dsl": "1 2 3 4"},
            )
            self.assertEqual(r_ps.status_code, 409)

            r_plus = client.post(
                f"/api/projects/{pid}/plus-bridge",
                json={
                    "action": "import",
                    "patch_payload": {"sections": [{"section_id": verse_id, "lyrics_lines": ["Plus篡改尝试"]}]},
                },
            )
            self.assertEqual(r_plus.status_code, 200)
            self.assertEqual(r_plus.json()["updated_section_ids"], [])

            r_pf_ro = client.post(
                f"/api/projects/{pid}/prosody-fix",
                json={"section_id": verse_id, "lyrics_lines": ["只读体检不落盘"], "apply_fix": False},
            )
            self.assertEqual(r_pf_ro.status_code, 200)
            self.assertFalse(r_pf_ro.json()["mutated"])

            r_pf_wr = client.post(
                f"/api/projects/{pid}/prosody-fix",
                json={"section_id": verse_id, "apply_fix": True},
            )
            self.assertEqual(r_pf_wr.status_code, 409)

            # Confirm A's verse is STILL untouched and B's verse is STILL untouched
            final_a = client.get(f"/api/projects/{pid}").json()["project"]
            self.assertEqual(
                next(s for s in final_a["blueprint"]["sections"] if s["id"] == verse_id)["lyrics_lines"],
                orig_verse["lyrics_lines"],
            )
            self.assertEqual(
                next(s for s in final_a["variants"]["B"]["sections"] if s["id"] == b_verse_id)["lyrics_lines"],
                b_orig_verse["lyrics_lines"],
            )

            # 4. Separate explicit unlock succeeds cleanly
            r_un = client.put(f"/api/projects/{pid}/blueprint", json={"section_locks": {verse_id: False}})
            self.assertEqual(r_un.status_code, 200)
            self.assertFalse(next(s for s in r_un.json()["project"]["blueprint"]["sections"] if s["id"] == verse_id)["locked"])

    def test_p0_06_and_p0_11_nested_stems_personas_and_raw_exchange_root_junctions_blocked(self) -> None:
        import subprocess
        from studio_core.audio.engine_router import LocalGPUModelAdapter
        from studio_core.audio.offline_synth import render_blueprint_to_files
        from studio_core.style_learner import list_style_personas, save_style_persona
        from studio_core.wish_composer import compose_wish_blueprint

        def _make_junction(link_path: Path, target_path: Path) -> None:
            if os.name == "nt":
                r = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_path), str(target_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if r.returncode != 0:
                    raise RuntimeError(f"mklink /J failed: {r.stderr or r.stdout}")
            else:
                os.symlink(target_path, link_path)

        def _remove_junction(link_path: Path) -> None:
            if os.name == "nt":
                subprocess.run(["cmd", "/c", "rmdir", str(link_path)], capture_output=True, check=False)
            elif link_path.is_symlink():
                link_path.unlink()

        with tempfile.TemporaryDirectory(prefix="mw_m7b_g2_fs_") as tmp:
            tmp_root = Path(tmp)
            outside = tmp_root / "outside"
            outside.mkdir()
            (outside / "secret.wav").write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
            (outside / "leak_persona.json").write_text(json.dumps({"id": "leak", "name": "Leak"}), encoding="utf-8")

            # 1. P0-06: nested `stems/` junction inside render output_dir MUST be blocked before writing any stem!
            render_out = tmp_root / "render_out"
            render_out.mkdir()
            stems_junc = render_out / "stems"
            _make_junction(stems_junc, outside)
            try:
                bp = compose_wish_blueprint("嵌套stems边界检查", genre_pack_id="indie_folk_ballad")
                bp.sections = bp.sections[:1]
                with self.assertRaises(ValueError):
                    render_blueprint_to_files(bp, render_out, sample_rate=22050)
                self.assertFalse((outside / "vocal.wav").exists(), "Must not write stem outside via stems/ junction!")
            finally:
                _remove_junction(stems_junc)

            # 2. P0-06: `_personas` root configured as junction MUST be blocked on both save & list!
            personas_junc = tmp_root / "_personas_link"
            _make_junction(personas_junc, outside)
            try:
                with self.assertRaises(ValueError):
                    list_style_personas(personas_junc)
            finally:
                _remove_junction(personas_junc)

            # 3. P0-11: GPU `exchange_dir` ITSELF configured as a junction -> MUST be blocked from raw configured path!
            ex_junc = tmp_root / "exchange_link"
            _make_junction(ex_junc, outside)
            try:
                adapter = LocalGPUModelAdapter(base_url="http://127.0.0.1:59997", exchange_dir=ex_junc)
                with self.assertRaises((RuntimeError, ValueError)):
                    adapter._resolve_exchange_file("secret.wav")
            finally:
                _remove_junction(ex_junc)


class TestM7BGroup3AudioAndProsodyGates(unittest.TestCase):
    """P0-08, P0-10: Per-phrase real melody coverage in G4 & container/frame/duration validation in GPU WAV gate."""

    def test_p0_08_g4_two_bar_two_lines_only_first_line_has_note_must_fail_and_report_line2(self) -> None:
        from studio_core.audio_qa_gate import evaluate_g4_prosody_and_lyrics
        from studio_core.models import SectionSpec
        from studio_core.prosody_guard import evaluate_and_align_section
        from studio_core.wish_composer import compose_wish_blueprint

        bp = compose_wish_blueprint("两小节两句词缺谱测试", genre_pack_id="citypop_1984", language_mode="zh")
        sec = SectionSpec(
            id="verse_gap",
            kind="Verse",
            label="Verse Gap",
            bars=2,  # 8 beats -> line 1 in [0, 4), line 2 in [4, 8)
            lyrics_lines=["便利店灯光暖", "末班车还没来"],
            melody_notes=[
                {"beat": 0.0, "duration": 1.0, "pitch": 65, "velocity": 90},
            ],
            chords=[
                {"bar": 0, "beat": 0.0, "duration": 4.0, "symbol": "Fmaj7", "midi_voicing": [60, 64, 65, 69]},
                {"bar": 1, "beat": 4.0, "duration": 4.0, "symbol": "Am7", "midi_voicing": [60, 64, 67, 69]},
            ],
        )
        bp.sections = [sec]

        sec_rep = evaluate_and_align_section(sec, language_mode="zh", beats_per_bar=4)
        self.assertTrue(len(sec_rep.get("missing_melody_phrases", [])) >= 1)
        self.assertTrue(
            any(p.get("line_index") == 1 for p in sec_rep.get("missing_melody_phrases", [])),
            msg=f"Expected line 2 (index 1) missing melody in {sec_rep}",
        )

        g4 = evaluate_g4_prosody_and_lyrics(bp)
        self.assertFalse(g4["passed"], msg=f"G4 must fail when line 2 has no melody notes: {g4}")
        self.assertIn("verse_gap", g4["missing_melody_sections"])
        self.assertTrue(
            any(p.get("section_id") == "verse_gap" and p.get("line_index") == 1 for p in g4.get("missing_melody_phrases", [])),
            msg=f"G4 report must identify verse_gap line 2 missing melody: {g4}",
        )

        # Explicit instrumental mode still exempt
        bp_inst = bp.from_dict(bp.to_dict())
        bp_inst.vocal_gender = "instrumental"
        self.assertTrue(evaluate_g4_prosody_and_lyrics(bp_inst)["passed"])

        # Legitimate instrumental interlude inside a vocal song still passes
        bp_inter = compose_wish_blueprint("合法间奏验证", genre_pack_id="citypop_1984", language_mode="zh")
        bp_inter.sections = bp_inter.sections[:2]
        bp_inter.sections[0].lyrics_lines = []  # instrumental intro
        self.assertTrue(evaluate_g4_prosody_and_lyrics(bp_inter)["passed"])

    def test_p0_10_gpu_wav_truncated_frames_short_snippet_valid_duration_and_promotion_rollback(self) -> None:
        import base64
        import math
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from studio_core.audio.engine_router import AudioEngineRouter, validate_wav_file
        from studio_core.wish_composer import compose_wish_blueprint

        def _make_wav(sr: int, duration_sec: float, freq: float = 440.0) -> bytes:
            n = int(round(sr * duration_sec))
            t = np.linspace(0.0, duration_sec, n, endpoint=False)
            stereo = np.column_stack([0.25 * np.sin(2.0 * math.pi * freq * t)] * 2).astype(np.float32)
            buf = io.BytesIO()
            sf.write(buf, stereo, sr, format="WAV", subtype="PCM_16")
            return buf.getvalue()

        bp = compose_wish_blueprint("GPU母带完整度与曲长校验", genre_pack_id="cyber_synthwave_drive", bpm_override=120)
        bp.sections = bp.sections[:1]  # 4 bars @ 120 BPM = 8.0s target duration
        target_dur = bp.duration_seconds()
        self.assertGreaterEqual(target_dur, 6.0)

        # Build Case 1 payload: valid header declaring 22050 frames (1.0s @ 22050Hz), truncated to only 1000 frames!
        full_1s = _make_wav(22050, 1.0, freq=440.0)
        # PCM_16 stereo = 4 bytes/frame; keep 44-byte header + 1000 frames (4000 bytes)
        truncated_1000_frames = full_1s[: 44 + 1000 * 4]

        # Build Case 2 payload: complete valid WAV container, but only 0.5 seconds for an 8-second full song!
        short_05s = _make_wav(22050, 0.5, freq=523.25)

        # Build Case 3 payload: valid full-duration WAV matching `target_dur`
        valid_full = _make_wav(22050, target_dur, freq=330.0)

        with tempfile.TemporaryDirectory(prefix="mw_m7b_g3_gpu_") as tmp:
            trunc_fp = Path(tmp) / "trunc.wav"
            trunc_fp.write_bytes(truncated_1000_frames)
            with self.assertRaises(ValueError):
                validate_wav_file(trunc_fp)

            short_fp = Path(tmp) / "short05.wav"
            short_fp.write_bytes(short_05s)
            with self.assertRaises(ValueError):
                validate_wav_file(short_fp, expected_duration_sec=target_dur)

            mode = {"val": "truncated"}
            exchange = Path(tmp) / "exchange"
            nested = exchange / "nested"
            nested.mkdir(parents=True)
            (nested / "take.wav").write_bytes(valid_full)
            sentinel_bytes = _make_wav(22050, target_dur, freq=660.0)

            class _GPUHandler(BaseHTTPRequestHandler):
                def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                    return

                def do_GET(self) -> None:  # noqa: N802
                    body = json.dumps({"models": ["ace_step_1_5"], "vram_free_gb": 7.5}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def do_POST(self) -> None:  # noqa: N802
                    _ = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                    case = mode["val"]
                    if case == "replace_exchange":
                        nested.rename(exchange / "retired")
                        nested.mkdir()
                        (nested / "take.wav").write_bytes(sentinel_bytes)
                        payload = {"exchange_file": "nested/take.wav"}
                    elif case == "unregistered_exchange":
                        dynamic = exchange / "dynamic"
                        dynamic.mkdir()
                        (dynamic / "take.wav").write_bytes(sentinel_bytes)
                        payload = {"exchange_file": "dynamic/take.wav"}
                    elif case == "registered_exchange":
                        payload = {"exchange_file": "nested/take.wav"}
                    else:
                        audio = {"truncated": truncated_1000_frames, "short_05s": short_05s}.get(case, valid_full)
                        payload = {"audio_base64": base64.b64encode(audio).decode("ascii")}
                    body = json.dumps(payload).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            server = HTTPServer(("127.0.0.1", 0), _GPUHandler)
            port = server.server_address[1]
            th = threading.Thread(target=server.serve_forever, daemon=True)
            th.start()
            try:
                router = AudioEngineRouter(local_gpu_url=f"http://127.0.0.1:{port}", gpu_exchange_dir=exchange)

                # 1. Truncated 1000/22050 frames -> rejected, full white-box master preserved!
                mode["val"] = "truncated"
                out1 = Path(tmp) / "case_trunc"
                r1 = router.render_project_audio(bp, out1, engine_mode="ace_step_1_5", sample_rate=22050, fallback_to_whitebox=True)
                self.assertTrue(r1["degraded_to_whitebox"])
                self.assertEqual(r1["engine"], "symbolic_whitebox")
                info1 = sf.info(r1["master_wav"])
                self.assertGreaterEqual(info1.frames / info1.samplerate, target_dur * 0.95)

                # 2. Container-valid 0.5s snippet -> rejected, full white-box master preserved!
                mode["val"] = "short_05s"
                out2 = Path(tmp) / "case_short"
                r2 = router.render_project_audio(bp, out2, engine_mode="ace_step_1_5", sample_rate=22050, fallback_to_whitebox=True)
                self.assertTrue(r2["degraded_to_whitebox"])
                self.assertEqual(r2["engine"], "symbolic_whitebox")
                info2 = sf.info(r2["master_wav"])
                self.assertGreaterEqual(info2.frames / info2.samplerate, target_dur * 0.95)

                # 3. Full-duration valid GPU return -> accepted & promoted!
                mode["val"] = "valid_full"
                out3 = Path(tmp) / "case_ok"
                r3 = router.render_project_audio(bp, out3, engine_mode="ace_step_1_5", sample_rate=22050, fallback_to_whitebox=False)
                self.assertFalse(r3["degraded_to_whitebox"])
                self.assertEqual(r3["engine"], "ace_step_1_5")
                self.assertEqual(Path(r3["master_wav"]).read_bytes(), valid_full)
                self.assertTrue(Path(r3["whitebox_reference_wav"]).is_file())

                # 4. Promotion failure injection -> falls back cleanly, preserving full white-box master!
                out4 = Path(tmp) / "case_promote_fail"
                from studio_core.audio.engine_router import replace_session_entry

                def _fail_master_promote(root, src, dst, **kwargs):
                    if Path(dst).name == "master.wav" and ".gpu_stage_" in Path(src).name:
                        raise PermissionError("simulated promotion lock error")
                    return replace_session_entry(root, src, dst, **kwargs)

                with mock.patch("studio_core.audio.engine_router.replace_session_entry", side_effect=_fail_master_promote):
                    r4 = router.render_project_audio(bp, out4, engine_mode="ace_step_1_5", sample_rate=22050, fallback_to_whitebox=True)
                self.assertTrue(r4["degraded_to_whitebox"])
                self.assertEqual(r4["engine"], "symbolic_whitebox")
                info4 = sf.info(r4["master_wav"])
                self.assertGreaterEqual(info4.frames / info4.samplerate, target_dur * 0.95)
                self.assertNotEqual(Path(r4["master_wav"]).read_bytes(), valid_full)

                mode["val"] = "registered_exchange"
                accepted = router.render_project_audio(bp, Path(tmp) / "case_registered", "ace_step_1_5", 22050)
                self.assertEqual(accepted["engine"], "ace_step_1_5")
                self.assertEqual(Path(accepted["master_wav"]).read_bytes(), valid_full)

                from studio_core.audio.engine_router import open_session_file

                for mode_name in ("replace_exchange", "unregistered_exchange"):
                    with self.subTest(mode=mode_name):
                        mode["val"] = mode_name
                        with mock.patch("studio_core.audio.engine_router.open_session_file", wraps=open_session_file) as opens:
                            refused = router.render_project_audio(bp, Path(tmp) / mode_name, "ace_step_1_5", 22050)
                        self.assertTrue(refused["degraded_to_whitebox"])
                        self.assertIn("unregistered or has changed", refused["degrade_reason"])
                        self.assertFalse(any(call.args[1] == "take.wav" for call in opens.call_args_list))
                        info = sf.info(refused["master_wav"])
                        self.assertGreaterEqual(info.frames / info.samplerate, target_dur * 0.95)
                        self.assertNotEqual(Path(refused["master_wav"]).read_bytes(), sentinel_bytes)
            finally:
                server.shutdown()
                server.server_close()


class TestM7BGroup4RemainingP1Items(unittest.TestCase):
    """P1-01, P1-02, P1-07, P1-08, P1-09, New P1-A, New P1-B."""

    def test_p1_01_releases_reservations_after_staging_write_failure(self) -> None:
        from backend.app import safe_open_exclusive_write_binary

        with tempfile.TemporaryDirectory(prefix="mw_upload_io_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=Path(tmp) / "projects")
            budget = app.state.upload_budget
            reference = ("reference.wav", bytes(8192), "audio/wav")

            for route, files, reservations in (
                ("/api/hum-to-song", {"file": reference}, [8192]),
                ("/api/style/learn", [("files", reference), ("files", reference)], [8192, 16384]),
            ):
                with self.subTest(route=route):
                    observed = []

                    @contextmanager
                    def open_with_last_write_failure(*args):
                        with safe_open_exclusive_write_binary(*args) as stream:
                            def write(chunk):
                                snapshot = budget.snapshot()
                                self.assertEqual(snapshot["active_jobs"], 1)
                                observed.append(snapshot["active_bytes"])
                                if len(observed) == len(reservations):
                                    raise OSError("injected staging disk failure")
                                return stream.write(chunk)

                            yield mock.Mock(write=write)

                    with TestClient(app, raise_server_exceptions=False) as client, mock.patch(
                        "backend.app.safe_open_exclusive_write_binary", side_effect=open_with_last_write_failure,
                    ):
                        request = client.build_request("POST", route, files=files)
                        body_bytes = int(request.headers["content-length"])
                        self.assertEqual(client.send(request).status_code, 500)
                    self.assertGreater(body_bytes, reservations[-1])
                    self.assertEqual(observed, [body_bytes] * len(reservations))
                    snapshot = budget.snapshot()
                    self.assertEqual((snapshot["active_jobs"], snapshot["active_bytes"]), (0, 0))

    def test_upload_admission_precedes_multipart_and_counts_chunked_input(self) -> None:
        from starlette.formparsers import MultiPartParser

        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp,
                             max_inflight_upload_jobs=1, max_inflight_upload_bytes=2048)
            budget = app.state.upload_budget
            with TestClient(app) as client:
                for url in ("/api/hum-to-song", "/api/style/learn"):
                    with budget.upload_job(), mock.patch.object(MultiPartParser, "parse") as parse:
                        response = client.post(url, files={"file": ("take.wav", b"small")})
                        self.assertEqual(response.status_code, 503)
                        parse.assert_not_called()
                    response = client.post(url, headers={"Content-Type": "multipart/form-data; boundary=part"},
                                           content=iter([b'--part\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n\r\n',
                                                         bytes(2500), b"\r\n--part--\r\n"]))
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(budget.snapshot()["active_bytes"], 0)
                    self.assertEqual(budget.snapshot()["active_jobs"], 0)

    def test_r2_03_artifact_byte_range_validation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_artifact_range_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=Path(tmp) / "projects")
            with TestClient(app) as client:
                wish = client.post("/api/wish", json={"form_preset": "sketch_45s", "wish_text": "末班车扶手", "generate_variants": False})
                self.assertEqual(wish.status_code, 200, wish.text)
                pid = wish.json()["project_id"]
                project = app.state.store.load_project(pid)
                app.state.store.write_upload_bytes(
                    pid, "preview.wav", b"0123456789", expected_directory=project._directory_identity,
                )
                url = f"/api/projects/{pid}/files/uploads/preview.wav"
                for header in ("bytes=x-3", "bytes=0-1,4-5", "bytes=1--2", "bytes=-", "bytes=-0", "bytes=8-2", "bytes=10-"):
                    with self.subTest(header=header):
                        response = client.get(url, headers={"Range": header})
                        self.assertEqual(response.status_code, 416)
                        self.assertEqual(response.headers["Content-Range"], "bytes */10")

                for header, content in (("bytes=1-3", b"123"), ("bytes=8-", b"89"), ("bytes=-2", b"89"), ("bytes=8-" + "9" * 5000, b"89")):
                    with self.subTest(header=header[:30]):
                        response = client.get(url, headers={"Range": header})
                        self.assertEqual(response.status_code, 206)
                        self.assertEqual(response.content, content)
                self.assertEqual(client.get(url).content, b"0123456789")

    def test_p1_01_concurrent_upload_queue_budget_and_decoded_channel_sample_caps(self) -> None:
        import math
        from studio_core.audio.alchemy_ingestor import extract_hum_motif
        from studio_core.style_learner import extract_style_dna_from_wav

        with tempfile.TemporaryDirectory(prefix="mw_m7b_p101_") as tmp:
            # 1. Excessive channel count (16 channels) MUST be rejected before full decode in both decoders
            sr = 8000
            arr_16ch = np.full((sr // 2, 16), 0.1, dtype=np.float32)
            bad_ch_wav = Path(tmp) / "16ch.wav"
            sf.write(str(bad_ch_wav), arr_16ch, sr, format="WAV", subtype="PCM_16")

            with self.assertRaises(ValueError):
                extract_hum_motif(bad_ch_wav)
            with self.assertRaises(ValueError):
                extract_style_dna_from_wav(bad_ch_wav)

            # 2. Global concurrent upload queue byte budget enforced across requests (tight 4096-byte budget)
            app = create_app(
                workspace_root=WORKSPACE_ROOT,
                projects_dir=Path(tmp) / "projects",
                max_inflight_upload_jobs=2,
                max_inflight_upload_bytes=4096,
            )
            client = TestClient(app)
            # Reserve 3500 bytes in budget to simulate another concurrent upload already queued
            self.assertTrue(app.state.upload_budget.try_acquire_job())
            self.assertTrue(app.state.upload_budget.try_reserve_bytes(3500))
            try:
                t = np.linspace(0, 0.2, 1600, endpoint=False)
                wav_buf = io.BytesIO()
                sf.write(wav_buf, (0.3 * np.sin(2 * math.pi * 261.6 * t)).astype(np.float32), 8000, format="WAV", subtype="PCM_16")
                r_over = client.post(
                    "/api/style/learn",
                    files={"file": ("ref.wav", wav_buf.getvalue(), "audio/wav")},
                )
                self.assertEqual(r_over.status_code, 503)
            finally:
                app.state.upload_budget.release_job(3500)

            # Once concurrent slot/bytes released, budget snapshot returns cleanly to zero
            snap = app.state.upload_budget.snapshot()
            self.assertEqual(snap["active_jobs"], 0)
            self.assertEqual(snap["active_bytes"], 0)

    def test_p1_02_frontend_save_queue_preserves_edits_on_failure_409_merge_and_late_response(self) -> None:
        """Executes actual `frontend/studio.js` save queue inside Node.js harness with controlled fetch mock."""
        import subprocess

        studio_js_path = WORKSPACE_ROOT / "frontend" / "studio.js"
        harness_code = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const code = fs.readFileSync(process.argv[1], 'utf8');

function makeElement(tag = 'div') {
  return {
    tagName: tag.toUpperCase(),
    id: '',
    value: '',
    textContent: '',
    innerHTML: '',
    checked: false,
    disabled: false,
    style: {},
    dataset: {},
    classList: {
      _s: new Set(),
      add(...xs) { xs.forEach(x => this._s.add(x)); },
      remove(...xs) { xs.forEach(x => this._s.delete(x)); },
      toggle(x, f) { if (f === undefined) { if (this._s.has(x)) this._s.delete(x); else this._s.add(x); } else if (f) this._s.add(x); else this._s.delete(x); },
      contains(x) { return this._s.has(x); },
    },
    attributes: {},
    setAttribute(k, v) { this.attributes[k] = String(v); },
    getAttribute(k) { return this.attributes[k] ?? null; },
    addEventListener() {},
    removeEventListener() {},
    appendChild() {},
    remove() {},
    pause() {},
    play() { return Promise.resolve(); },
    currentTime: 0,
    querySelector() { return null; },
    querySelectorAll() { return []; },
    getContext() {
      return new Proxy({}, {
        get: (_, k) => (k === 'measureText' ? () => ({ width: 20 }) : () => ({ addColorStop() {} })),
      });
    },
    getBoundingClientRect() { return { width: 600, height: 240, left: 0, top: 0 }; },
  };
}

function mkResp(ok, status, obj) {
  return {
    ok,
    status,
    statusText: ok ? 'OK' : 'Error',
    headers: { get: (k) => (String(k).toLowerCase() === 'content-type' ? 'application/json' : '') },
    json: async () => obj,
    text: async () => JSON.stringify(obj),
  };
}

let fetchImpl = async () => mkResp(true, 200, {});
const elements = new Map();

const win = {
  addEventListener() {},
  removeEventListener() {},
  setTimeout,
  clearTimeout,
  FormData: class {},
  requestAnimationFrame: () => 0,
  cancelAnimationFrame() {},
  fetch: (...args) => fetchImpl(...args),
  MuseWebSynth: class {
    setBlueprint() {}
    stop() {}
    play() {}
    setTrackMix() {}
    previewChord() {}
    previewNote() {}
    previewDrum() {}
    getAnalyserData() { return new Uint8Array(16); }
  },
  MuseHumRecorder: class {
    start() {}
    stop() {}
  },
  document: {
    addEventListener() {},
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, makeElement());
      return elements.get(id);
    },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    createElement(tag) { return makeElement(tag); },
    body: makeElement('body'),
  },
  location: { search: '' },
  navigator: { clipboard: { writeText: async () => {} } },
  AudioContext: class {},
  console,
};
win.window = win;
win.globalThis = win;

vm.runInNewContext(code, win, { filename: 'studio.js' });
const store = win.__museStore;
assert.ok(store, '__museStore must be exposed');
assert.equal(typeof store.scheduleBlueprintSave, 'function', 'scheduleBlueprintSave must be exposed');
assert.equal(typeof store.flushBlueprintSave, 'function', 'flushBlueprintSave must be exposed');
assert.equal(typeof store.getPendingSaveState, 'function', 'getPendingSaveState must be exposed');

function makeProj(pid, rev, bpm, key, variant = 'A') {
  const bp = {
    title: 'Test ' + pid,
    wish_text: 'test',
    genre_pack_id: 'citypop_1984',
    language_mode: 'zh',
    vocal_gender: 'female',
    key_root: key,
    scale_mode: 'major',
    bpm,
    time_sig: '4/4',
    mood_x: 0.5,
    mood_y: 0.5,
    game_loop_mode: false,
    ambience_texture: 'vinyl_breeze',
    sections: [{ id: 'verse_1', kind: 'Verse', label: 'Verse 1', bars: 4, energy: 0.6, locked: false, chords: [], melody_notes: [], bass_notes: [], arp_notes: [], drum_grid: {}, lyrics_lines: ['测试'], lyric_tokens: [] }],
    tracks_mix: [],
    provenance: {},
  };
  return {
    project_id: pid,
    revision: rev,
    active_variant: variant,
    engine_mode: 'symbolic_whitebox',
    isSandbox: false,
    blueprint: bp,
    variants: { A: JSON.parse(JSON.stringify(bp)), B: JSON.parse(JSON.stringify({ ...bp, bpm: bpm + 5 })) },
    artifacts: {},
    qa_report: {},
  };
}

(async () => {
  // 1. BPM + Key merge into a single PUT with revision
  store.state.currentProject = makeProj('p1', 1, 108, 'F');
  const calls = [];
  fetchImpl = async (url, opts) => {
    const body = opts?.body ? JSON.parse(opts.body) : null;
    calls.push({ url, method: opts?.method || 'GET', body });
    return mkResp(true, 200, { project: makeProj('p1', 2, body.bpm, body.key_root), artifact_urls: {} });
  };
  store.scheduleBlueprintSave({ bpm: 123 });
  store.scheduleBlueprintSave({ key_root: 'G' });
  const rMerge = await store.flushBlueprintSave();
  assert.equal(rMerge.ok, true);
  assert.equal(rMerge.status, 'saved');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].body.bpm, 123);
  assert.equal(calls[0].body.key_root, 'G');
  assert.equal(calls[0].body.expected_revision, 1);

  // 2. Transient write failure (HTTP 500): MUST preserve unconfirmed patch, report failure, and BLOCK switch/export!
  let exportAttempted = false;
  let switchAttempted = false;
  let variantAttempted = false;
  fetchImpl = async (url, opts) => {
    if (url.includes('/export')) { exportAttempted = true; }
    if (url.includes('/api/projects/p2')) { switchAttempted = true; }
    if (url.includes('/blueprint')) {
      const b = JSON.parse(opts.body);
      if (b.active_variant) { variantAttempted = true; }
      return mkResp(false, 500, { detail: 'disk full' });
    }
    return mkResp(true, 200, {});
  };
  store.scheduleBlueprintSave({ bpm: 135 });
  const rFail = await store.flushBlueprintSave();
  assert.equal(rFail.ok, false);
  assert.equal(rFail.status, 'failed');
  assert.equal(store.getPendingSaveState().dirty, true);
  assert.equal(store.getPendingSaveState().patch.bpm, 135);

  // Attempting export, switchVariant, or selectProject MUST recognize failure and abort!
  const expRes = await store.exportBundle({ create_zip: true });
  assert.equal(exportAttempted, false, 'Export MUST NOT run when pending save failed');
  assert.equal(expRes?.aborted, true);

  const swVarRes = await store.switchVariant('B');
  assert.equal(variantAttempted, false, 'switchVariant MUST NOT run when pending save failed');
  assert.equal(swVarRes?.aborted, true);

  const swProjRes = await store.selectProject('p2');
  assert.equal(switchAttempted, false, 'selectProject MUST NOT run when pending save failed');
  assert.equal(swProjRes?.aborted, true);
  assert.equal(store.getPendingSaveState().patch.bpm, 135, 'Preserved patch must remain intact across blocked actions');

  // 3. HTTP 409 conflict: MUST preserve unconfirmed edit and report conflict (not silently drop!)
  fetchImpl = async () => mkResp(false, 409, { detail: 'Revision conflict' });
  const r409 = await store.flushBlueprintSave();
  assert.equal(r409.ok, false);
  assert.equal(r409.status, 'conflict');
  assert.equal(store.getPendingSaveState().patch.bpm, 135);

  // 4. Retry succeeds -> patch clears cleanly!
  fetchImpl = async (url, opts) => {
    const b = JSON.parse(opts.body);
    return mkResp(true, 200, { project: makeProj('p1', 3, b.bpm, 'G'), artifact_urls: {} });
  };
  const rOk = await store.flushBlueprintSave();
  assert.equal(rOk.ok, true);
  assert.equal(rOk.status, 'saved');
  assert.equal(store.getPendingSaveState().dirty, false);
  assert.equal(store.state.currentProject.revision, 3);

  // 5. Late response guard: slow PUT for p1 finishes AFTER user explicitly switches to p2 -> MUST NOT clobber p2!
  let resolveSlowPut;
  const slowPutPromise = new Promise((res) => { resolveSlowPut = res; });
  fetchImpl = async (url) => {
    if (url.includes('/p1/blueprint')) {
      return await slowPutPromise;
    }
    if (url.includes('/api/projects/p2')) {
      return mkResp(true, 200, { project: makeProj('p2', 5, 92, 'D'), artifact_urls: {} });
    }
    return mkResp(true, 200, {});
  };
  store.scheduleBlueprintSave({ bpm: 148 });
  const inFlightSave = store.flushBlueprintSave();
  // Discard & switch to p2 while p1 PUT is still in flight
  store.discardPendingEdits();
  await store.selectProject('p2', { forceDiscard: true });
  assert.equal(store.state.currentProject.project_id, 'p2');
  // Now late p1 response arrives!
  resolveSlowPut(mkResp(true, 200, { project: makeProj('p1', 4, 148, 'G'), artifact_urls: {} }));
  await inFlightSave;
  assert.equal(store.state.currentProject.project_id, 'p2', 'Late response from p1 MUST NOT overwrite p2 view!');
  assert.equal(store.state.currentProject.blueprint.bpm, 92);

  console.log('FRONTEND_SAVE_QUEUE_OK');
  process.exit(0);
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
        proc = subprocess.run(
            ["node", "-e", harness_code, str(studio_js_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Frontend save queue test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        self.assertIn("FRONTEND_SAVE_QUEUE_OK", proc.stdout)

    def test_p1_07_colliding_variant_keeps_draft_but_blocks_zip_while_passing_variant_exports(self) -> None:
        from studio_core.models import StyleDNA
        from studio_core.wish_composer import generate_wish_variants

        with tempfile.TemporaryDirectory(prefix="mw_m7b_p107_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            store: ProjectStore = app.state.store

            # Pre-generate variants for a fixed wish so we know Variant A's exact interval fingerprint
            wish_text = "变体碰撞隔离发行测试"
            sample_vars = generate_wish_variants(wish_text=wish_text, form_preset="sketch_45s", genre_pack_id="citypop_1984", language_mode="zh")
            a_pitches = [
                int(n["pitch"])
                for sec in sample_vars["A"].sections
                for n in sorted(sec.melody_notes, key=lambda x: float(x.get("beat", 0.0)))
            ]
            a_intervals = [a_pitches[i + 1] - a_pitches[i] for i in range(len(a_pitches) - 1)]
            self.assertGreaterEqual(len(a_intervals), 8)

            # Save StyleDNA persona whose reference intervals match Variant A exactly
            dna = StyleDNA(
                id="dna_collide_a",
                name="Colliding Reference",
                source_type="midi_extract",
                bpm=108,
                key_root="F",
                scale_mode="major",
                reference_melody_intervals=a_intervals,
            )
            store.save_persona(dna)

            r_wish = client.post(
                "/api/wish",
                json={
                    "form_preset": "sketch_45s",
                    "wish_text": wish_text,
                    "genre_pack_id": "citypop_1984",
                    "language_mode": "zh",
                    "style_dna_id": dna.id,
                    "generate_variants": True,
                },
            )
            self.assertEqual(r_wish.status_code, 200)
            wdata = r_wish.json()
            pid = wdata["project_id"]
            orig_variants = wdata["originality_check"]["variants"]
            self.assertEqual(set(orig_variants.keys()), {"A", "B", "C"})
            self.assertEqual(orig_variants["A"]["status"], "collision")

            # Make Variant C explicitly passing (different melody intervals) for deterministic cross-variant check
            proj = store.load_project(pid)
            proj.variants["C"]["sections"] = proj.variants["C"]["sections"][:2]
            proj.variants["C"]["provenance"]["originality_guard"] = {
                "status": "passed",
                "evaluated": True,
                "passed": True,
                "overlap_ratio": 0.0,
                "max_consecutive_match": 1,
                "variant": "C",
                "style_dna_id": dna.id,
                "release_blocked": False,
            }
            # Trim A to 2 sections for fast export while preserving A's collision status
            proj.blueprint.sections = proj.blueprint.sections[:2]
            proj.blueprint.provenance["originality_guard"] = orig_variants["A"]
            store.save_project(proj)

            # Replace the complete blueprint with metadata missing, then with a false passing verdict.
            url = f"/api/projects/{pid}/blueprint"
            imported = proj.blueprint.to_dict()
            imported.pop("style_dna_id")
            imported.pop("provenance")
            for payload in (imported, {
                **imported,
                "style_dna_id": "other_persona",
                "provenance": {"originality_guard": {"status": "passed"}},
            }):
                response = client.put(url, json={"blueprint": payload})
                self.assertEqual(response.status_code, 200, response.text)
                saved = store.load_project(pid)
                self.assertEqual(saved.blueprint.style_dna_id, dna.id)
                self.assertEqual(saved.blueprint.provenance["originality_guard"]["status"], "collision")
                self.assertEqual(saved.variants["A"]["provenance"]["originality_guard"]["status"], "collision")

            # Export Variant A (collision): draft stays readable, diagnostic files written, ZERO release ZIP!
            r_exp_a = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_exp_a.status_code, 200)
            ea = r_exp_a.json()
            self.assertTrue(ea["export_result"]["originality_blocked"])
            self.assertTrue(ea["export_result"]["release_zip_blocked"])
            self.assertEqual(ea["export_result"]["bundle_zip"], "")
            self.assertNotIn("bundle_zip", ea["download_urls"])
            self.assertNotIn("bundle_zip", ea["artifact_urls"])
            self.assertFalse(ea["release_status"]["qualified"])
            self.assertEqual(ea["release_status"]["reason"], "originality_collision")

            (store.personas_dir / f"{dna.id}.json").unlink()
            response = client.put(url, json={"blueprint": imported})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["release_status"]["reason"], "originality_review_required")
            missing = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(missing.status_code, 200, missing.text)
            self.assertNotIn("bundle_zip", missing.json()["download_urls"])
            store.save_persona(dna)

            # Switch to Variant C (passing originality): export succeeds and produces downloadable release ZIP!
            r_sw = client.put(f"/api/projects/{pid}/blueprint", json={"active_variant": "C"})
            self.assertEqual(r_sw.status_code, 200)
            r_exp_c = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_exp_c.status_code, 200)
            ec = r_exp_c.json()
            self.assertFalse(ec["export_result"]["originality_blocked"])
            self.assertFalse(ec["export_result"]["release_zip_blocked"])
            self.assertIn("bundle_zip", ec["download_urls"])
            self.assertTrue(ec["release_status"]["qualified"])
            r_dl_c = client.get(ec["download_urls"]["bundle_zip"])
            self.assertEqual(r_dl_c.status_code, 200)

    def test_p1_08_manual_reroll_pattern_sync_and_plus_import_reset_circuit_breaker(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7b_p108_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            r_wish = client.post(
                "/api/wish",
                json={"form_preset": "sketch_45s", "wish_text": "手动编辑统一复位自动返修测试", "language_mode": "zh", "generate_variants": False},
            )
            pid = r_wish.json()["project_id"]
            verse_id = next(s["id"] for s in r_wish.json()["project"]["blueprint"]["sections"] if s["kind"] == "Verse")

            def _trip_breaker() -> None:
                client.post(f"/api/projects/{pid}/prosody-fix", json={"apply_fix": True, "repair_source": "manual_edit"})
                r1 = client.post(f"/api/projects/{pid}/prosody-fix", json={"apply_fix": True, "repair_source": "auto_repair"})
                self.assertFalse(r1.json()["repair_state"]["circuit_broken"])
                r2 = client.post(f"/api/projects/{pid}/prosody-fix", json={"apply_fix": True, "repair_source": "auto_repair"})
                self.assertTrue(r2.json()["repair_state"]["circuit_broken"])
                self.assertIsNotNone(r2.json()["repair_state"]["checkpoint"])

            # 1. Manual reroll-track resets breaker & re-allows auto_repair while keeping checkpoint
            _trip_breaker()
            r_rr = client.post(f"/api/projects/{pid}/reroll-track", json={"track_name": "melody", "section_id": verse_id})
            self.assertEqual(r_rr.status_code, 200)
            self.assertFalse(r_rr.json()["repair_state"]["circuit_broken"])
            self.assertEqual(r_rr.json()["repair_state"]["rounds_run"], 0)
            self.assertIsNotNone(r_rr.json()["repair_state"]["checkpoint"])
            r_auto_after_rr = client.post(f"/api/projects/{pid}/prosody-fix", json={"apply_fix": True, "repair_source": "auto_repair"})
            self.assertFalse(r_auto_after_rr.json().get("circuit_broken", False))
            self.assertEqual(r_auto_after_rr.json()["repair_state"]["rounds_run"], 1)

            # 2. Manual pattern-sync resets breaker
            _trip_breaker()
            r_ps = client.post(
                f"/api/projects/{pid}/pattern-sync",
                json={"section_id": verse_id, "direction": "dsl_to_notes", "pattern_dsl": "1 2 3 5 | 5 3 2 1"},
            )
            self.assertEqual(r_ps.status_code, 200)
            self.assertFalse(r_ps.json()["repair_state"]["circuit_broken"])
            self.assertEqual(r_ps.json()["repair_state"]["rounds_run"], 0)

            # 3. Manual plus-bridge import resets breaker
            _trip_breaker()
            r_plus = client.post(
                f"/api/projects/{pid}/plus-bridge",
                json={"action": "import", "patch_payload": {"sections": [{"section_id": verse_id, "lyrics_lines": ["便利店纸杯还有微温", "晚风吹过旧街角灯影"]}]}},
            )
            self.assertEqual(r_plus.status_code, 200)
            self.assertFalse(r_plus.json()["repair_state"]["circuit_broken"])
            self.assertEqual(r_plus.json()["repair_state"]["rounds_run"], 0)

    def test_p1_09_build_tools_and_weights_pinned_and_commercial_install_blocked(self) -> None:
        import subprocess

        bat = (WORKSPACE_ROOT / "scripts" / "setup_phase2_gpu.bat").read_text(encoding="utf-8")
        lock = json.loads((WORKSPACE_ROOT / "scripts" / "phase2_lock.json").read_text(encoding="utf-8"))

        # No floating pip/wheel/setuptools upgrade!
        self.assertNotIn("install --upgrade pip wheel setuptools", bat)
        for tool in ("pip", "setuptools", "wheel"):
            self.assertIn(tool, lock["pinned_packages"])
            ver = lock["pinned_packages"][tool]["version"]
            self.assertTrue(bool(ver))
            self.assertIn(f"{tool}=={ver}", bat)

        self.assertEqual(set(lock["pinned_repositories"].keys()), {"ACE-Step", "OpenVoice", "CosyVoice"})
        self.assertNotIn("DiffRhythm", lock["pinned_repositories"])
        self.assertIn("DiffRhythm", lock.get("excluded_repositories", {}))

        total_digests = 0
        for model in lock["pinned_repositories"].values():
            self.assertRegex(model["pinned_commit"], r"^[a-f0-9]{40}$")
            self.assertRegex(model["weight_source"]["revision"], r"^[a-f0-9]{40}$")
            self.assertTrue(model["weights_sha256"])
            for digest in model["weights_sha256"].values():
                self.assertRegex(digest, r"^[a-f0-9]{64}$")
                total_digests += 1
        self.assertEqual(total_digests, 29)
        self.assertIn("--check-install", bat)
        self.assertIn("--verify-alchemy-runtime", bat)

        lock_path = WORKSPACE_ROOT / "scripts" / "phase2_lock.json"
        verifier = WORKSPACE_ROOT / "scripts" / "verify_phase2_lock.py"
        p_ok = subprocess.run(
            [sys.executable, str(verifier), "--lock", str(lock_path), "--check-install"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p_ok.returncode, 0, msg=p_ok.stdout + p_ok.stderr)

        # Fail-closed guard: re-introducing excluded DiffRhythm into pinned_repositories MUST still abort before cloning!
        with tempfile.TemporaryDirectory(prefix="mw_m7b_p109_") as tmp:
            tampered = json.loads(lock_path.read_text(encoding="utf-8"))
            tampered["pinned_repositories"]["DiffRhythm"] = {
                "url": "https://github.com/ASLP-lab/DiffRhythm2.git",
                "spdx_license": "Apache-2.0",
                "license_keywords": ["Apache License", "Version 2.0"],
                "pinned_commit": "7804f821b797b4f276090e1a9dcd37e97d9915d5",
                "weights_sha256": {
                    "decoder.bin": "9ec403c3e8b9ef59f4adbb6d4e4a930f2a1c2d88ff488329fed74e04f15d1cfb",
                    "model.safetensors": "a3745f77199eef0615e3ec21288663f9c6b3234078b62c9be8ad040061fc921e",
                },
                "weight_source": {
                    "repo_id": "ASLP-lab/DiffRhythm2",
                    "revision": "9aa15742e4889c0eb2e198db6fdab1facf1b6761",
                    "license": "apache-2.0",
                    "local_dir": "ckpt/DiffRhythm2",
                },
            }
            bad_lock = Path(tmp) / "tampered_lock.json"
            sync_target = Path(tmp) / "models_out"
            bad_lock.write_text(json.dumps(tampered), encoding="utf-8")
            p = subprocess.run(
                [sys.executable, str(verifier), "--lock", str(bad_lock), "--sync-repos", str(sync_target)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("OpenMuQ/MuQ-MuLan-large", p.stderr)
            self.assertFalse(sync_target.exists())

    def test_new_p1_a_failed_create_with_invalid_variant_does_not_occupy_id(self) -> None:
        from backend.project_store import ProjectExistsError
        from studio_core.wish_composer import compose_wish_blueprint

        with tempfile.TemporaryDirectory(prefix="mw_m7b_p1a_") as tmp:
            store = ProjectStore(tmp)
            bp = compose_wish_blueprint("无效变体创建清理验证", genre_pack_id="citypop_1984")
            bad_variant = bp.to_dict()
            bad_variant["sections"][0]["chords"][0]["bar"] = "not_a_number"

            # 1. Invalid variant fails cleanly and MUST NOT leave an orphan directory occupying `retry_id_01`
            with self.assertRaises(ValueError):
                store.create_project(bp, variants={"A": bp, "B": bad_variant}, project_id="retry_id_01")
            self.assertFalse((Path(tmp) / "retry_id_01").exists())

            # 2. Retry with valid input using the EXACT SAME ID MUST succeed!
            created = store.create_project(bp, variants={"A": bp}, project_id="retry_id_01")
            self.assertEqual(created.project_id, "retry_id_01")
            self.assertTrue(store.exists("retry_id_01"))

            # 3. Existing valid project MUST still reject duplicate overwrite!
            with self.assertRaises(ProjectExistsError):
                store.create_project(bp, variants={"A": bp}, project_id="retry_id_01")

    def test_new_p1_b_dorian_smf_key_signature_bytes_and_mode_annotation(self) -> None:
        from studio_core.export.midi_writer import build_blueprint_midi_bytes, compute_key_signature_sf
        from studio_core.wish_composer import compose_wish_blueprint

        bp = compose_wish_blueprint("Dorian调号精确字节验证", genre_pack_id="oriental_pentatonic_rnb")
        bp.sections = bp.sections[:1]

        # 1. D Dorian (D E F G A B C): 0 sharps/flats -> ff 59 02 00 01 + mode text annotation
        self.assertEqual(compute_key_signature_sf("D", "dorian"), (0, 1))
        bp.key_root = "D"
        bp.scale_mode = "dorian"
        raw_d_dor = build_blueprint_midi_bytes(bp)
        self.assertIn(b"\xff\x59\x02\x00\x01", raw_d_dor)
        self.assertIn(b"Mode: D dorian", raw_d_dor)

        # 2. E Dorian (E F# G A B C# D): 2 sharps -> ff 59 02 02 01
        self.assertEqual(compute_key_signature_sf("E", "dorian"), (2, 1))
        bp.key_root = "E"
        bp.scale_mode = "dorian"
        raw_e_dor = build_blueprint_midi_bytes(bp)
        self.assertIn(b"\xff\x59\x02\x02\x01", raw_e_dor)
        self.assertIn(b"Mode: E dorian", raw_e_dor)

        # 3. G Dorian (G A Bb C D E F): 1 flat (-1 = 0xFF) -> ff 59 02 ff 01
        self.assertEqual(compute_key_signature_sf("G", "dorian"), (-1, 1))
        bp.key_root = "G"
        bp.scale_mode = "dorian"
        raw_g_dor = build_blueprint_midi_bytes(bp)
        self.assertIn(b"\xff\x59\x02\xff\x01", raw_g_dor)
        self.assertIn(b"Mode: G dorian", raw_g_dor)

        # 4. C Dorian (C D Eb F G A Bb): 2 flats (-2 = 0xFE) -> ff 59 02 fe 01
        self.assertEqual(compute_key_signature_sf("C", "dorian"), (-2, 1))
        bp.key_root = "C"
        bp.scale_mode = "dorian"
        raw_c_dor = build_blueprint_midi_bytes(bp)
        self.assertIn(b"\xff\x59\x02\xfe\x01", raw_c_dor)


class TestM7BCrossProcessAndEndToEndMatrix(unittest.TestCase):
    """Real Python<->Node MCP lock interop, complete junction boundary matrix, and P0-08 API export gate."""

    def test_p0_03_real_python_and_node_mcp_cross_process_cas_and_paused_lock_safety(self) -> None:
        import subprocess
        from studio_core.wish_composer import compose_wish_blueprint

        from tests.mcp_fixture import install_test_plugin

        with tempfile.TemporaryDirectory(prefix="mw_m7b_py_node_") as tmp:
            plugin_dir = install_test_plugin(Path(tmp))
            server_entry = plugin_dir / "server" / "index.mjs"
            tmp_projects = Path(tmp) / "projects"
            tmp_data = Path(tmp) / "data"
            store = ProjectStore(tmp_projects)
            bp = compose_wish_blueprint("Python与Node跨进程锁联调", genre_pack_id="citypop_1984")
            proj = store.create_project(bp, variants={"A": bp}, project_id="cross_lock_01")
            sec_id = proj.blueprint.sections[0].id
            node_driver = r"""
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const [pluginDir, serverEntry, projectsDir, dataDir, pid, secId] = process.argv.slice(2);
const { Client } = await import(pathToFileURL(path.join(pluginDir, 'node_modules/@modelcontextprotocol/sdk/dist/esm/client/index.js')).href);
const { StdioClientTransport } = await import(pathToFileURL(path.join(pluginDir, 'node_modules/@modelcontextprotocol/sdk/dist/esm/client/stdio.js')).href);

const transport = new StdioClientTransport({
  command: process.execPath,
  args: [serverEntry, `--projects-dir=${projectsDir}`, `--data-dir=${dataDir}`],
  env: { ...process.env },
});
const client = new Client({ name: 'm7b-cross-lock', version: '1.0.0' });
await client.connect(transport);
try {
  const res = await client.callTool({
    name: 'musewish_toggle_section_lock',
    arguments: { projectId: pid, sectionId: secId, locked: true, expectedRevision: 1 },
  });
  if (res.isError) {
    console.error('NODE_ERR:', JSON.stringify(res));
    process.exit(2);
  }
  console.log('NODE_REV=' + res.structuredContent.active_project.revision);
} finally {
  await client.close();
}
"""
            driver_fp = Path(tmp) / "node_driver.mjs"
            driver_fp.write_text(node_driver, encoding="utf-8")

            from tests.test_m7b_r3_windows_boundaries import start_faulted_commit, wait_for_commit_window
            from studio_core.safe_fs import directory_session, is_pid_alive, session_lock

            client = TestClient(create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp_projects))
            project_url = f"/api/projects/{proj.project_id}/blueprint"
            request = store._project_request("save", proj, project=proj.to_dict(), unlock=[])
            started = time.monotonic()
            holder, marker = start_faulted_commit(Path(tmp), request, "pause")
            try:
                holder_pid = wait_for_commit_window(holder, marker)
                with directory_session(store.control_dir) as control:
                    with self.assertRaises(TimeoutError), session_lock(control, "cross_lock_01.lock", timeout=0.1):
                        self.fail("A paused worker still owns the kernel lock")
                competing = client.put(project_url, json={"bpm": 142, "expected_revision": 1})
                self.assertEqual(competing.status_code, 503, competing.text)
                output, error = holder.communicate(timeout=45)
                self.assertEqual(holder.returncode, 0, error.decode())
                self.assertEqual(json.loads(output)["error"], "busy")
                self.assertGreaterEqual(time.monotonic() - started, 30)
                self.assertFalse(is_pid_alive(holder_pid))
                proc = subprocess.run(
                    ["node", str(driver_fp), str(plugin_dir), str(server_entry), str(tmp_projects), str(tmp_data), proj.project_id, sec_id],
                    env={**os.environ, "MUSEWISH_WORKSPACE": str(WORKSPACE_ROOT), "MUSEWISH_PYTHON": sys.executable},
                    cwd=str(plugin_dir), capture_output=True, text=True, check=False, timeout=60,
                )
                self.assertEqual(proc.returncode, 0, msg=f"Node MCP failed:\n{proc.stdout}\n{proc.stderr}")
                self.assertIn("NODE_REV=2", proc.stdout)
            finally:
                if holder.poll() is None:
                    holder.kill()
                holder.communicate()

            with self.assertRaises(RevisionConflictError):
                store._submit(request)

            # After Python exits its lock block, stale Python snapshot (rev 1) MUST be rejected with RevisionConflictError!
            proj.blueprint.bpm = 133
            with self.assertRaises(RevisionConflictError):
                store.save_project(proj, expected_revision=1)

            latest = store.load_project(proj.project_id)
            self.assertEqual(latest.revision, 2)
            self.assertTrue(latest.blueprint.sections[0].locked)
            stale = client.put(project_url, json={"bpm": 142, "expected_revision": 1})
            self.assertEqual(stale.status_code, 409, stale.text)
            print("Commit timeout: competing HTTP 503, installed MCP revision 2, stale HTTP 409", flush=True)

    def test_p0_06_and_p0_11_full_boundary_matrix_uploads_export_gamelayers_and_exchange_sub(self) -> None:
        import subprocess
        from studio_core.audio.engine_router import LocalGPUModelAdapter
        from studio_core.audio.offline_synth import render_blueprint_to_files
        from studio_core.wish_composer import compose_wish_blueprint

        def _mk_junc(link_p: Path, target_p: Path) -> None:
            if os.name == "nt":
                r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link_p), str(target_p)], capture_output=True, text=True)
                if r.returncode != 0:
                    raise RuntimeError(r.stderr or r.stdout)
            else:
                os.symlink(target_p, link_p)

        def _rm_junc(link_p: Path) -> None:
            if os.name == "nt":
                subprocess.run(["cmd", "/c", "rmdir", str(link_p)], capture_output=True)
            elif link_p.is_symlink():
                link_p.unlink()

        with tempfile.TemporaryDirectory(prefix="mw_m7b_matrix_") as tmp:
            root = Path(tmp)
            outside = root / "outside"
            outside.mkdir()
            (outside / "secret.wav").write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")

            # 1. game_layers/ junction blocked
            gl_out = root / "gl_out"
            gl_out.mkdir()
            gl_junc = gl_out / "game_layers"
            _mk_junc(gl_junc, outside)
            try:
                bp_gl = compose_wish_blueprint("游戏分层边界", genre_pack_id="fantasy_game_suite", game_loop_mode=True)
                bp_gl.sections = bp_gl.sections[:1]
                with self.assertRaises(ValueError):
                    render_blueprint_to_files(bp_gl, gl_out, sample_rate=22050)
                self.assertFalse((outside / "calm.wav").exists())
            finally:
                _rm_junc(gl_junc)

            # 2. uploads/ and export/ junctions inside project blocked
            store = ProjectStore(root / "projects")
            bp = compose_wish_blueprint("工程子目录边界", genre_pack_id="citypop_1984")
            proj = store.create_project(bp, project_id="bound_proj")
            pdir = store.project_dir("bound_proj")
            up_junc = pdir / "uploads"
            exp_junc = pdir / "export"
            _mk_junc(up_junc, outside)
            _mk_junc(exp_junc, outside)
            try:
                with self.assertRaises(ValueError):
                    store.write_upload_bytes("bound_proj", "hum.wav", b"RIFF0000")
                self.assertFalse((outside / "hum.wav").exists())
                with self.assertRaises(ValueError):
                    with store.prepared_stage(proj, "export"):
                        self.fail("Export junction must be rejected")
            finally:
                _rm_junc(up_junc)
                _rm_junc(exp_junc)

            # 3. Nested exchange_dir/sub junction blocked
            ex_dir = root / "exchange"
            ex_dir.mkdir()
            sub_junc = ex_dir / "sub"
            _mk_junc(sub_junc, outside)
            try:
                adapter = LocalGPUModelAdapter(base_url="http://127.0.0.1:59997", exchange_dir=ex_dir)
                with self.assertRaises(RuntimeError):
                    adapter._read_exchange_file_bytes("sub/secret.wav")
            finally:
                _rm_junc(sub_junc)

    def test_p0_08_api_export_blocks_release_zip_when_second_phrase_lacks_melody(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_m7b_p008_api_") as tmp:
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp)
            client = TestClient(app)
            r_wish = client.post(
                "/api/wish",
                json={"form_preset": "sketch_45s", "wish_text": "端到端缺谱阻断导出测试", "genre_pack_id": "citypop_1984", "language_mode": "zh", "generate_variants": False},
            )
            pid = r_wish.json()["project_id"]
            bp = r_wish.json()["project"]["blueprint"]
            # Build 2-bar section with 2 lyric lines and only 1 note in line 1 window
            sec = dict(bp["sections"][0])
            sec["bars"] = 2
            sec["lyrics_lines"] = ["便利店灯光暖", "末班车还没来"]
            sec["melody_notes"] = [{"beat": 0.0, "duration": 1.0, "pitch": 65, "velocity": 90}]
            sec["chords"] = [
                {"bar": 0, "beat": 0.0, "duration": 4.0, "symbol": "Fmaj7", "midi_voicing": [60, 64, 65, 69]},
                {"bar": 1, "beat": 4.0, "duration": 4.0, "symbol": "Am7", "midi_voicing": [60, 64, 67, 69]},
            ]
            r_upd = client.put(f"/api/projects/{pid}/blueprint", json={"sections": [sec]})
            self.assertEqual(r_upd.status_code, 200)

            r_exp = client.post(f"/api/projects/{pid}/export", json={"create_zip": True, "sample_rate": 22050})
            self.assertEqual(r_exp.status_code, 200)
            exp = r_exp.json()
            g4 = exp["export_result"]["qa_report"]["gates"]["G4_prosody_and_cliche"]
            self.assertFalse(g4["passed"])
            self.assertTrue(any(p["line_index"] == 1 for p in g4["missing_melody_phrases"]))
            self.assertTrue(exp["export_result"]["release_zip_blocked"])
            self.assertNotIn("bundle_zip", exp["download_urls"])
            self.assertFalse(exp["release_status"]["qualified"])
