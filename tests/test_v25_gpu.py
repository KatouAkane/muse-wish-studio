"""Worker boundaries. Exercise the real HTTP, audio, slot and project code without loading model weights."""

from __future__ import annotations

import base64
import io
import json
import tempfile
import threading
import unittest
from tests.parallel_suite import load_tests
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from scripts import gpu_worker_server as worker
from scripts.gpu_alchemy import _strongest_voices
from studio_core.audio.alchemy_ingestor import hum_to_blueprint
from studio_core.audio.engine_router import AudioEngineRouter, LocalGPUModelAdapter
from studio_core.job_progress import JobCancelled, JobControl
from studio_core.models import SectionSpec, WishBlueprint
from studio_core.style_learner import check_melody_originality, extract_style_dna_from_wav


class TestGPUJobs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.wav = self.root / "voice.wav"
        wave = np.sin(np.arange(6 * 16000) * (2 * np.pi * 220 / 16000)) * .18
        sf.write(self.wav, np.column_stack([wave, wave]), 16000)
        self.guide = {"guide_wav_path": str(self.wav)}
        no_torch = patch.object(worker, "_try_import_torch", return_value=None)
        no_torch.start()
        self.addCleanup(no_torch.stop)
        self.mgr = worker.SingleSlotGPUModelManager(self.root, self.root, device="cpu")
        self.addCleanup(self.mgr.close)
        self.client = TestClient(worker.create_gpu_worker_app(manager=self.mgr))
        self.addCleanup(self.client.close)

    def test_cooperative_cancel_does_not_wait_for_inference_or_cancel_another_job(self):
        running, resume = threading.Event(), threading.Event()
        runner = object.__new__(worker.AceStep15Runner)

        def first_window(**kwargs):
            running.set()
            self.assertTrue(resume.wait(5))
            return np.ones((16000, 2)), 16000, "cover"

        runner._render_single_window = Mock(side_effect=first_window)
        self.mgr._builders["ace_step_1_5"] = (self.root, lambda: runner)
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.client.post, "/v1/ace-step/generate",
                                 json={"duration_seconds": 260, "job_id": "alpha"})
            try:
                self.assertTrue(running.wait(5))
                self.assertFalse(self.client.post("/v1/cancel", json={"job_id": "beta"}).json()["cancelled"])
                self.assertTrue(self.client.get("/v1/progress?job_id=alpha").json()["active"])
                self.assertTrue(self.client.post("/v1/cancel", json={"job_id": "alpha"}).json()["cancelled"])
            finally:
                resume.set()
            response = future.result(5)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["code"], "cancelled")
        self.assertIsNone(self.mgr._active_id)
        self.assertEqual(runner._render_single_window.call_count, 1)

    def test_cancel_job_propagates_to_worker(self):
        adapter = LocalGPUModelAdapter()
        job = JobControl("test", lambda *_: None)
        cancelled = threading.Event()

        def post(endpoint, payload):
            if endpoint == "/v1/cancel" and payload == {"job_id": "test"}:
                cancelled.set()
            return {"cancelled": True}

        with patch.object(adapter, "_json", side_effect=post), job.activate(), self.assertRaises(JobCancelled):
            with adapter._watch_gpu(job.identity):
                self.assertTrue(job.cancel())
                self.assertTrue(cancelled.wait(1))

    def test_oom_releases_slot_and_accepts_subsequent_job(self):
        class FakeCudaOOM(RuntimeError):
            pass

        cuda = SimpleNamespace(OutOfMemoryError=FakeCudaOOM, empty_cache=Mock(), ipc_collect=Mock(),
                               is_available=lambda: True)
        runner = SimpleNamespace(render=Mock(side_effect=FakeCudaOOM("exhausted")))
        self.mgr._builders["ace_step_1_5"] = (self.root, lambda: runner)
        with patch.object(worker, "_try_import_torch", return_value=SimpleNamespace(cuda=cuda)):
            response = self.client.post("/v1/ace-step/generate", json={})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["code"], "cuda_oom")
        cuda.empty_cache.assert_called_once()
        self.assertIsNone(self.mgr._active_id)
        runner.render = lambda *_: (np.ones((100, 2)), 16000, {})
        self.assertEqual(self.client.post("/v1/ace-step/generate", json={}).status_code, 200)

    def test_repaint_preserves_every_sample_outside_the_only_unlocked_window(self):
        bp = WishBlueprint("Test", "", bpm=90, time_sig="6/8", sections=[
            SectionSpec(str(i), "Verse", str(i), bars=1, locked=(i != 1)) for i in range(3)
        ])
        request = AudioEngineRouter().build_core2_generation_payload(bp, str(self.wav))
        self.assertEqual(request["section_boundaries_sec"], [0, 2, 4])
        runner = object.__new__(worker.AceStep15Runner)
        runner._render_single_window = Mock(return_value=(np.full((6 * 16000, 2), .22), 16000, "repaint"))
        self.mgr._builders["ace_step_1_5"] = (self.root, lambda: runner)
        url = "/v1/ace-step/generate"
        self.assertEqual(self.client.post(url, json={**request, "repaint_section_id": "0"}).status_code, 409)
        response = self.client.post(url, json={**request, "repaint_section_id": "1"})
        self.assertEqual(response.status_code, 200)
        before, _ = sf.read(self.wav, dtype="int16")
        after, _ = sf.read(io.BytesIO(base64.b64decode(response.json()["audio_base64"])), dtype="int16")
        np.testing.assert_array_equal(before[:32000], after[:32000])
        np.testing.assert_array_equal(before[64000:], after[64000:])
        self.assertFalse(np.array_equal(before[32000:64000], after[32000:64000]))
        self.assertEqual(runner._render_single_window.call_args.kwargs["repaint"], (2, 4))

    def test_voice_card_duration_identity_and_reuse(self):
        endpoint = "/v1/voices/extract"
        runner = SimpleNamespace(extract_voice=lambda *_: [.1, .3, .5])
        self.mgr._builders["openvoice_v2"] = (self.root, lambda: runner)
        for duration in [4, 16]:
            bad = self.root / "length.wav"
            sf.write(bad, np.full(duration * 8000, .1), 8000)
            self.assertEqual(self.client.post(endpoint, json={"guide_wav_path": str(bad)}).status_code, 400)
        result = self.client.post(endpoint, json={**self.guide, "name": "Voice"})
        self.assertEqual(result.status_code, 200)
        identity = result.json()["voice_id"]
        card = self.root / "projects" / "_personas" / "voices" / f"{identity}.json"
        data = json.loads(card.read_text(encoding="utf-8"))
        self.assertEqual(data["embedding"], [.1, .3, .5])
        self.assertNotIn("embedding", result.json())
        runner.render = Mock(return_value=(np.ones((100, 2)), 16000, {}))
        response = self.client.post("/v1/openvoice/convert", json={**self.guide, "voice_id": identity})
        self.assertEqual(response.status_code, 200)
        np.testing.assert_allclose(runner.render.call_args.kwargs["target_embedding"], data["embedding"])
        self.assertEqual(self.client.post("/v1/openvoice/convert", json={"voice_id": "../bad"}).status_code, 422)

    def test_alchemy_degradation_fingerprint_and_polyphonic_import(self):
        endpoint = "/v1/alchemy/separate-and-transcribe"
        self.mgr._builders["alchemy"] = (self.root, Mock(side_effect=FileNotFoundError()))
        missing = self.client.post(endpoint, json=self.guide).json()
        self.assertTrue(missing["degraded"])
        self.assertFalse(missing["evaluated"])
        dna = extract_style_dna_from_wav(self.wav, transcribe=lambda _: missing)
        self.assertEqual(dna.reference_melody_intervals, [])
        self.assertEqual(self.client.post(endpoint, json={"guide_audio_base64": "!!!"}).status_code, 400)
        pitches = [61, 63, 65, 62, 65, 67]
        notes = [{"start_sec": i * .5, "end_sec": (i + 1) * .5, "velocity": 90, "pitch": p}
                 for i, p in enumerate(pitches)]
        self.assertEqual(_strongest_voices([*notes, {**notes[0], "velocity": 50, "pitch": 49}]), notes)
        chords = [{**notes[0], "pitch": p} for p in [60, 64, 67]]
        runner = SimpleNamespace(transcribe=lambda *_: {
            "degraded": False, "tracks": {"vocals": notes, "other": chords},
            "notes": notes, "reference_melody_intervals": [2, 2, -3, 3, 2],
        })
        self.mgr._builders["alchemy"] = (self.root, lambda: runner)

        def transcribe(path):
            return self.client.post(endpoint, json={"guide_wav_path": str(path)}).json()

        dna = extract_style_dna_from_wav(self.wav, transcribe=transcribe)
        self.assertIn("5-gram", dna.pull_sheet_markdown)
        bp = WishBlueprint("Test", "", sections=[SectionSpec("1", "Verse", "", melody_notes=notes)])
        self.assertEqual(check_melody_originality(bp, dna.reference_melody_intervals)["status"], "collision")
        bp, motif = hum_to_blueprint(self.wav, transcribe=transcribe)
        self.assertEqual(motif["engine"], "demucs_v4_basic_pitch_onnx")
        self.assertEqual(len(bp.sections[0].track_notes["take_other"]), 3)
        self.assertEqual(motif["motif_intervals"], dna.reference_melody_intervals)
        self.assertEqual(self.mgr._active_id, "alchemy")
        compound, _ = hum_to_blueprint(self.wav, transcribe=transcribe, time_sig="6/8")
        self.assertEqual(compound.time_sig, "6/8")
        self.assertTrue(all(len(s.drum_grid["kick"]) == 12 for s in compound.sections))
        self.assertEqual(len(compound.sections[0].track_notes["take_other"]), 3)
