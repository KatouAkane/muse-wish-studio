"""Exercise project history, targeted edits and queued publication in isolated stores."""

import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from tests.parallel_suite import load_tests
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import create_app
from studio_core.job_progress import job_id, on_cancel, report


class WorkbenchTransactions(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="mw_jobs_")))
        self.enterContext(patch.dict(os.environ, {"MUSEWISH_CONTROL_DIR": str(self.root / "control")}))
        self.app = self.new_app()
        self.client = self.enterContext(TestClient(self.app))
        response = self.client.post("/api/wish", json={
            "wish_text": "餐桌上的手风琴", "form_preset": "sketch_45s", "generate_variants": False,
            "time_sig": "6/8", "genre_pack_id": "indie_folk_ballad",
        })
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.project = response.json()["project"]
        self.pid = self.project["project_id"]
        self.url = "/api/projects/" + self.pid
        self.dir = self.root / "projects" / self.pid

    def new_app(self):
        return create_app(projects_dir=self.root / "projects", local_gpu_url="http://127.0.0.1:19999")

    def test_history_persists_and_branching_clears_redo(self):
        self.assertEqual(self.project["blueprint"]["time_sig"], "6/8")
        patched = self.client.patch(self.url + "/tracks/bass", json={"pan": 0.62, "expected_revision": 1})
        self.assertEqual(patched.json()["project"]["undo_depth"], 1)
        self.assertEqual(self.client.post(self.url + "/undo?expected_revision=1").status_code, 409)
        with TestClient(self.new_app()) as restarted:
            restored = restarted.post(self.url + "/undo?expected_revision=2").json()
            self.assertEqual(restored["project"]["blueprint"], self.project["blueprint"])
            self.assertEqual(restored["redo_depth"], 1)
            redo = restarted.post(self.url + "/redo").json()["project"]
            self.assertEqual(redo["blueprint"], patched.json()["project"]["blueprint"])
        self.assertEqual(self.client.post(self.url + "/undo").status_code, 200)
        renamed = self.client.patch(self.url + "/meta", json={"title": "餐桌"}).json()["project"]
        self.assertEqual(renamed["redo_depth"], 0)
        self.assertEqual(self.client.post(self.url + "/redo").status_code, 404)
        new = self.client.post(self.url + "/duplicate").json()["project"]
        self.assertNotEqual(new["project_id"], self.pid)
        self.assertTrue(new["blueprint"]["title"].startswith("餐桌"))
        self.assertEqual(new["undo_depth"], 0)
        self.assertEqual(new["artifacts"], {})
        checkpoint = next((self.dir / ".history").glob("*.json"))
        self.assertEqual(self.client.get(self.url + "/files/.history/" + checkpoint.name).status_code, 400)

    def test_targeted_patterns_preserve_voice_and_locked_sections(self):
        bp = self.project["blueprint"]
        sec = bp["sections"][0]
        url = self.url + "/sections/" + sec["id"]
        track = next(t["name"] for t in bp["tracks_mix"] if t["name"] not in
                     ("vocal", "bass", "chords", "drums", "arp") and t["role"] not in ("drums", "perc"))
        body = {"section_id": sec["id"], "track_name": track, "pattern_dsl": "[1,3,5] 2 3 | 4"}
        changed = self.client.post(self.url + "/pattern-sync", json=body).json()
        first = changed["project"]["blueprint"]["sections"][0]
        self.assertEqual(first["melody_notes"], sec["melody_notes"])
        self.assertEqual(first["track_notes"][track][-1]["beat"], 3)
        preview = self.client.post(self.url + "/pattern-sync",
                                   json={**body, "direction": "notes_to_dsl", "preview": True})
        self.assertIn("[1,3,5]", preview.json()["pattern_dsl"])
        lock = self.client.patch(url, json={"expected_revision": 2, "locked": True})
        self.assertEqual(lock.status_code, 200, lock.text[:500])
        self.assertEqual(self.client.patch(url, json={"energy": 0.2, "locked": False}).status_code, 409)
        self.assertEqual(self.client.post(self.url + "/pattern-sync", json=body).status_code, 409)
        self.assertEqual(self.client.patch(self.url + "/tracks/bass", json={"pan": 2}).status_code, 422)

    def test_cancel_during_export_keeps_revision_and_cleans_stage(self):
        entered, cancel = threading.Event(), threading.Event()

        def hold_export(**kwargs):
            with on_cancel(cancel.set):
                report(0.46, "正在整理分轨")
                self.assertTrue(job_id())
                entered.set()
                self.assertTrue(cancel.wait(10))
                report(0.8, "打包")

        with patch("backend.app.export_project_bundle", side_effect=hold_export):
            queued = self.client.post(self.url + "/jobs/export", json={})
            self.assertEqual(queued.status_code, 202)
            url = "/api/jobs/" + queued.json()["job_id"]
            self.assertTrue(entered.wait(10))
            self.assertEqual(self.client.get(url).json()["progress"], 0.46)
            self.assertEqual(self.app.state.store.recover_orphan_stages(), 0)
            self.client.post(url + "/cancel")
            done = self.client.get(url + "/events")
            self.assertIn('"cancelled"', done.text)
            self.assertEqual(self.client.get(url).json()["status"], "cancelled")
        self.assertEqual(self.client.get(self.url).json()["project"]["revision"], 1)
        self.assertFalse(list((self.dir / "export").glob(".stage_*")))
        orphan = self.dir / "export" / (".stage_" + "b" * 32)
        orphan.mkdir()
        keep = self.dir / "export" / ".stage_user"
        keep.mkdir()
        with TestClient(self.new_app()):
            self.assertFalse(orphan.exists())
            self.assertTrue(keep.exists())

    @staticmethod
    def flip_last_byte(path):
        with Path(path).open("r+b") as stream:
            stream.seek(-1, os.SEEK_END)
            last = stream.read(1)
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([last[0] ^ 1]))

    def prepare_mix(self):
        section = self.project["blueprint"]["sections"][:1]
        self.client.put(self.url + "/blueprint", json={"sections": section}).raise_for_status()
        first = self.client.post(self.url + "/render", json={"sample_rate": 8000})
        first.raise_for_status()
        self.client.patch(self.url + "/tracks/chords", json={"gain_db": -11, "pan": .23}).raise_for_status()
        return first.json()["render_result"]

    def test_cached_faders_match_reference_and_verify_retained_generation(self):
        from studio_core.audio import mix_math
        first = self.prepare_mix()

        def render():
            request = self.client.post(self.url + "/render", json={"sample_rate": 8000, "run_qa": False})
            request.raise_for_status()
            data = request.json()
            return data["render_result"], data["qa_report"].get("gates")

        fast, gates = render()
        self.assertTrue(fast["remixed"])
        self.assertEqual(fast["dry_generation"], first["generation_id"])
        self.assertIn("G1_true_peak", gates)
        self.assertIn("G2_loudness_dynamics", gates)
        cred = fast["render_credential"]
        for name, path in fast["stem_wavs"].items():
            self.assertEqual(hashlib.sha256(Path(path).read_bytes()).hexdigest(), cred["stems"][name]["sha256"])
        with patch("studio_core.audio.remix._plan", return_value=None), patch.object(mix_math, "_library", return_value=None):
            reference, expected_gates = render()
        self.assertTrue(reference["remixed"])
        self.assertEqual(cred["master"], reference["render_credential"]["master"])
        self.assertEqual(cred["stems"], reference["render_credential"]["stems"])
        self.assertEqual(gates, expected_gates)

        hot, _ = render()
        self.assertEqual(hot["dry_generation"], reference["generation_id"])
        self.flip_last_byte(Path(reference["master_wav"]).parent / "dry" / "bass.wav")
        fresh, _ = render()
        self.assertFalse(fresh["remixed"])
        self.flip_last_byte(fresh["stem_wavs"]["chords"])
        self.assertFalse(render()[0]["remixed"])

    def test_staged_pcm_tampering_rejects_publication(self):
        from studio_core.export.export_suite import build_render_credential
        first = self.prepare_mix()
        before = self.client.get(self.url).json()["project"]
        for rel in ("master.wav", "stems/chords.wav", "stems/bass.wav"):
            def change(**kwargs):
                self.flip_last_byte(Path(kwargs["audio_dir"]) / rel)
                return build_render_credential(**kwargs)

            with self.subTest(rel=rel), patch("backend.app.build_render_credential", side_effect=change):
                response = self.client.post(self.url + "/render", json={"sample_rate": 8000})
                self.assertEqual(response.status_code, 503, response.text[:400])
                project = self.client.get(self.url).json()["project"]
                self.assertEqual(project["revision"], before["revision"])
                self.assertEqual(project["render_manifests"]["audio"]["generation_id"], first["generation_id"])
                self.assertFalse(list((self.dir / "audio").glob(".stage_*")))

    def test_sse_replays_completed_render_and_export(self):
        section = self.project["blueprint"]["sections"][:1]
        saved = self.client.put(self.url + "/blueprint", json={"sections": section})
        self.assertEqual(saved.status_code, 200)
        for operation in ("render", "export"):
            queued = self.client.post(self.url + "/jobs/" + operation, json={"sample_rate": 8000})
            self.assertEqual(queued.status_code, 202)
            url = "/api/jobs/" + queued.json()["job_id"]
            stream = self.client.get(url + "/events")
            self.assertTrue(stream.headers["content-type"].startswith("text/event-stream"))
            states = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
            progress = [s["progress"] for s in states]
            self.assertEqual(progress, sorted(progress))
            self.assertEqual(states[-1]["status"], "succeeded", states[-1]["error"])
            self.assertEqual(self.client.post(url + "/cancel").json()["status"], "succeeded")
            self.assertEqual(states[-1], self.client.get(url).json())
            self.assertEqual(states[-1]["result"]["project"]["undo_depth"], 1 if operation == "render" else 2)
            if operation == "render":
                self.assertFalse(states[-1]["result"]["render_result"]["remixed"])
                patch_gain = self.client.patch(self.url + "/tracks/chords", json={"gain_db": -17})
                self.assertEqual(patch_gain.status_code, 200)
                start = time.perf_counter()
                again = self.client.post(self.url + "/render", json={"sample_rate": 8000, "run_qa": False})
                elapsed = time.perf_counter() - start
                self.assertEqual(again.status_code, 200, again.text[:500])
                render = again.json()["render_result"]
                self.assertTrue(render["remixed"])
                self.assertIn("passed", again.json()["qa_report"])
                print(f"Cache remix DSP + QA {render['dsp_qa_seconds']:.3f}s, HTTP {elapsed:.3f}s")
        downloads = states[-1]["result"]["download_urls"]
        for key in ("musicxml", "lrc", "provenance_json"):
            self.assertEqual(self.client.get(downloads[key]).status_code, 200)
