"""Regression & Security Tests for Decoupled Phase 2 Local 8GB GPU REST Worker (:8019, MIT)."""

from __future__ import annotations

import base64
import io
import os
import subprocess
import sys
import tempfile
import unittest
from tests.parallel_suite import load_tests
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from scripts.gpu_worker_server import (  # noqa: E402
    Core2RenderRequest,
    SingleSlotGPUModelManager,
    _fit_duration_and_master,
    create_gpu_worker_app,
    parse_timestamped_lyrics,
)
from studio_core.audio.engine_router import _validate_wav_bytes  # noqa: E402


class _FakeNeuralRunner:
    def __init__(self, engine_id: str, freq_hz: float, log: list[str]) -> None:
        self.engine_id = engine_id
        self.freq_hz = freq_hz
        self._log = log
        self._log.append(f"load:{engine_id}")

    def render(self, req: Core2RenderRequest, guide_arr, guide_sr, guide_path):
        sr = int(guide_sr or 24000)
        frames = max(512, int(round(req.duration_seconds * sr)))
        t = np.arange(frames, dtype=np.float32) / float(sr)
        wave = 0.35 * np.sin(2.0 * np.pi * self.freq_hz * t)
        stereo = np.column_stack([wave, wave]).astype(np.float32)
        master = _fit_duration_and_master(stereo, sr, req.duration_seconds, game_loop_mode=req.game_loop_mode)
        return master, sr, {"runner": self.engine_id}


class TestPhase2GPUWorkerServer(unittest.TestCase):
    def test_start_gpu_worker_bat_check_mode(self) -> None:
        bat = WORKSPACE_ROOT / "scripts" / "start_gpu_worker.bat"
        self.assertTrue(bat.is_file())
        if os.name == "nt":
            proc = subprocess.run(
                ["cmd", "/c", str(bat), "--check"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            self.assertIn("Check mode passed", proc.stdout)

    def test_single_slot_swap_free_vram_and_engine_router_wav_contract(self) -> None:
        lifecycle: list[str] = []
        with tempfile.TemporaryDirectory(prefix="mw_gpu_mgr_") as tmp:
            models_dir = Path(tmp) / "models"
            for rel in (
                "ACE-Step/checkpoints/acestep-v15-turbo/model.safetensors",
                "OpenVoice/checkpoints_v2/converter/checkpoint.pth",
                "CosyVoice/pretrained_models/CosyVoice2-0.5B/llm.pt",
            ):
                p = models_dir / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"stub")

            mgr = SingleSlotGPUModelManager(models_dir=models_dir, workspace_root=Path(tmp), device="cpu")
            mgr._builders = {
                "ace_step_1_5": (models_dir / "ACE-Step", lambda: _FakeNeuralRunner("ace_step_1_5", 220.0, lifecycle)),
                "openvoice_v2": (models_dir / "OpenVoice", lambda: _FakeNeuralRunner("openvoice_v2", 330.0, lifecycle)),
                "cosyvoice_2": (models_dir / "CosyVoice", lambda: _FakeNeuralRunner("cosyvoice_2", 440.0, lifecycle)),
            }
            client = TestClient(create_gpu_worker_app(manager=mgr))

            h0 = client.get("/health").json()
            self.assertEqual(h0["status"], "ok")
            self.assertEqual(set(h0["models"]), {"ace_step_1_5", "openvoice_v2", "cosyvoice_2"})
            self.assertIsNone(h0["active_loaded_model"])

            # 1. Render ACE-Step (game_loop_mode=True) and validate strict EngineRouter WAV contract
            r_ace = client.post(
                "/v1/ace-step/generate",
                json={"title": "Loop Test", "bpm": 120, "duration_seconds": 4.0, "game_loop_mode": True},
            )
            self.assertEqual(r_ace.status_code, 200)
            b_ace = r_ace.json()
            self.assertEqual(b_ace["engine"], "ace_step_1_5")
            wav_bytes = base64.b64decode(b_ace["audio_base64"], validate=True)
            info = _validate_wav_bytes(wav_bytes, "ace.wav", expected_duration_sec=4.0, game_loop_mode=True)
            self.assertAlmostEqual(info["duration_sec"], 4.0, places=2)
            self.assertEqual(client.get("/health").json()["active_loaded_model"], "ace_step_1_5")

            # 2. Switching to OpenVoice V2 swaps the single active slot
            r_ov = client.post(
                "/v1/openvoice/convert",
                json={"title": "OV Test", "bpm": 100, "duration_seconds": 3.0},
            )
            self.assertEqual(r_ov.status_code, 200)
            self.assertEqual(client.get("/health").json()["active_loaded_model"], "openvoice_v2")
            self.assertEqual(lifecycle, ["load:ace_step_1_5", "load:openvoice_v2"])

            # 3. POST /v1/free evicts active model back to None
            r_free = client.post("/v1/free")
            self.assertEqual(r_free.status_code, 200)
            self.assertEqual(r_free.json()["evicted_model"], "openvoice_v2")
            self.assertIsNone(client.get("/health").json()["active_loaded_model"])

    def test_guide_wav_security_blocks_outside_roots_and_junctions(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mw_gpu_sec_") as tmp:
            ws = Path(tmp) / "ws"
            (ws / "projects" / "p1").mkdir(parents=True)
            outside = Path(__file__).resolve()  # Outside projects/ and %TEMP%

            mgr = SingleSlotGPUModelManager(models_dir=ws / "models", workspace_root=ws, device="cpu")
            mgr._builders["openvoice_v2"] = (
                ws / "models",
                lambda: _FakeNeuralRunner("openvoice_v2", 330.0, []),
            )
            (ws / "models").mkdir(parents=True, exist_ok=True)
            client = TestClient(create_gpu_worker_app(manager=mgr))

            # Non-wav rejected (400)
            r_bad_ext = client.post(
                "/v1/openvoice/convert",
                json={"duration_seconds": 2.0, "guide_wav_path": str(outside)},
            )
            self.assertEqual(r_bad_ext.status_code, 400)

            # Outside workspace/temp .wav rejected (403), even if repo checkout resides under %TEMP%
            temp_root = Path(tempfile.gettempdir()).resolve()
            outside_base = (
                Path.home()
                if WORKSPACE_ROOT.resolve().is_relative_to(temp_root)
                and not Path.home().resolve().is_relative_to(temp_root)
                else Path(ws.anchor)
                if WORKSPACE_ROOT.resolve().is_relative_to(temp_root)
                else WORKSPACE_ROOT
            )
            fake_outside_wav = outside_base / "outside_probe.wav"
            r_out = client.post(
                "/v1/openvoice/convert",
                json={"duration_seconds": 2.0, "guide_wav_path": str(fake_outside_wav)},
            )
            self.assertEqual(r_out.status_code, 403)

            # Valid WAV inside workspace/projects succeeds (200)
            good_wav = ws / "projects" / "p1" / "vocal.wav"
            buf = io.BytesIO()
            sf.write(buf, np.zeros((8000, 1), dtype=np.float32), 16000, format="WAV", subtype="PCM_16")
            good_wav.write_bytes(buf.getvalue())
            r_ok = client.post(
                "/v1/openvoice/convert",
                json={"duration_seconds": 2.0, "guide_wav_path": str(good_wav)},
            )
            self.assertEqual(r_ok.status_code, 200)

    def test_lrc_timestamp_parser_skips_section_headers(self) -> None:
        lrc = "[00:00.00][Intro]\n[00:04.00][Verse]\n[00:04.00]末班电车驶过站台\n[00:08.00]便利店收据折进衣袋"
        parsed = parse_timestamped_lyrics(lrc, 12.0)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0][2], "末班电车驶过站台")
        self.assertAlmostEqual(parsed[0][0], 4.0)
        self.assertAlmostEqual(parsed[1][0], 8.0)


if __name__ == "__main__":
    unittest.main()
