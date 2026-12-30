"""Regression Tests for 54-Patch Physical-Modeling Instrument Library, 8-Lane Drum Kits & GPU VRAM Auto-Unload (MIT)."""

from __future__ import annotations

import re
import sys
import tempfile
import time
import unittest
from tests.parallel_suite import load_tests
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from backend.app import create_app  # noqa: E402
from scripts.gpu_worker_server import (  # noqa: E402
    Core2RenderRequest,
    SingleSlotGPUModelManager,
    _fit_duration_and_master,
    create_gpu_worker_app,
)
from studio_core.audio.engine_router import AudioEngineRouter  # noqa: E402
from studio_core.audio.offline_synth import (  # noqa: E402
    _build_drum_one_shots,
    _synth_arp_or_lead_note,
    _synth_bass_note,
    _synth_chord_voice,
    render_blueprint_stems_and_master,
)
from studio_core.audio_qa_gate import evaluate_g1_true_peak, evaluate_g2_loudness_dynamics  # noqa: E402
from studio_core.export.midi_writer import build_blueprint_midi_bytes  # noqa: E402
from studio_core.instrument_catalog import (  # noqa: E402
    DRUM_LANES,
    GM_DRUM_NOTE_MAP,
    GM_PROGRAM_BY_INSTRUMENT,
    INSTRUMENT_CATALOG,
    build_dynamic_instrumentation_prompt,
    get_instrument_catalog_payload,
)
from studio_core.pack_loader import PackRegistry  # noqa: E402
from studio_core.wish_composer import compose_wish_blueprint  # noqa: E402


class _FastStubRunner:
    def __init__(self, engine_id: str, events: list[str]) -> None:
        self.engine_id = engine_id
        self._events = events
        self._events.append(f"load:{engine_id}")

    def render(self, req: Core2RenderRequest, guide_arr, guide_sr, guide_path):
        sr = 24000
        n = max(512, int(round(req.duration_seconds * sr)))
        t = np.arange(n, dtype=np.float32) / float(sr)
        sig = 0.30 * np.sin(2.0 * np.pi * 220.0 * t)
        stereo = np.column_stack([sig, sig]).astype(np.float32)
        master = _fit_duration_and_master(stereo, sr, req.duration_seconds, game_loop_mode=req.game_loop_mode)
        return master, sr, {"runner": self.engine_id}


class TestInstrumentExpansionAndVRAMGuard(unittest.TestCase):
    def test_catalog_completeness_midi_mapping_and_frontend_parity(self) -> None:
        payload = get_instrument_catalog_payload()
        self.assertEqual(payload["total_patches"], 54)
        self.assertEqual(tuple(payload["drum_lanes"]), DRUM_LANES)
        self.assertEqual(len(DRUM_LANES), 8)
        for lane in ("kick", "snare", "chh", "ohh", "clap", "tom", "rim", "crash"):
            self.assertIn(lane, GM_DRUM_NOTE_MAP)

        all_ids: set[str] = set()
        for track_name, entries in INSTRUMENT_CATALOG.items():
            self.assertGreaterEqual(len(entries), 8, msg=f"Track {track_name} has too few instruments")
            for item in entries:
                iid = item["id"]
                all_ids.add(iid)
                self.assertTrue(item["label_zh"] and item["label_ja"] and item["label_en"])
                self.assertTrue(item["prompt_tag"])
                if track_name != "drums":
                    self.assertIn(iid, GM_PROGRAM_BY_INSTRUMENT)
                    self.assertTrue(0 <= GM_PROGRAM_BY_INSTRUMENT[iid] <= 127)

        # Verify frontend BUILTIN_INSTRUMENT_CATALOG mirrors every backend instrument ID
        studio_js = (WORKSPACE_ROOT / "frontend" / "studio.js").read_text(encoding="utf-8")
        for iid in all_ids:
            self.assertIsNotNone(
                re.search(rf'\bid:\s*"{re.escape(iid)}"', studio_js),
                msg=f"Frontend BUILTIN_INSTRUMENT_CATALOG missing '{iid}'",
            )

    def test_all_54_patches_synthesize_clean_distinct_waveforms(self) -> None:
        sr = 22050
        n_samp = int(sr * 0.25)

        # 1. Lead / Vocal Guide instruments (previously collapsed to 1 formula when is_lead=True)
        lead_waves: dict[str, np.ndarray] = {}
        for item in INSTRUMENT_CATALOG["vocal"]:
            wl, wr = _synth_arp_or_lead_note(440.0, n_samp, sr, item["id"], is_lead=True)
            self.assertTrue(np.all(np.isfinite(wl)) and np.all(np.isfinite(wr)))
            self.assertGreater(float(np.max(np.abs(wl))), 0.03, msg=item["id"])
            lead_waves[item["id"]] = wl

        for a, b in (
            ("airy_pop", "alto_sax_lead"),
            ("alto_sax_lead", "erhu_lead"),
            ("violin_solo", "dizi_bamboo_flute"),
            ("intimate_folk", "clear_energetic"),
            ("ethereal_choir", "muted_trumpet_lead"),
        ):
            diff = float(np.max(np.abs(lead_waves[a] - lead_waves[b])))
            self.assertGreater(diff, 0.05, msg=f"Lead timbres '{a}' and '{b}' are not distinct")

        # 2. Chord instruments
        chord_waves: dict[str, np.ndarray] = {}
        for item in INSTRUMENT_CATALOG["chords"]:
            cl, cr = _synth_chord_voice(261.63, n_samp, sr, item["id"], mood_x=0.6)
            self.assertTrue(np.all(np.isfinite(cl)) and np.all(np.isfinite(cr)))
            self.assertGreater(float(np.max(np.abs(cl))), 0.03, msg=item["id"])
            chord_waves[item["id"]] = cl

        for a, b in (
            ("rhodes_ep", "electric_piano"),
            ("silk_strings", "analog_saw_pad"),
            ("clean_jazz_guitar", "overdrive_rock_guitar"),
            ("hammond_jazz_organ", "accordion_musette"),
            ("warm_piano", "synth_brass_80s"),
        ):
            diff = float(np.max(np.abs(chord_waves[a] - chord_waves[b])))
            self.assertGreater(diff, 0.05, msg=f"Chord timbres '{a}' and '{b}' are not distinct")

        # 3. Bass instruments
        bass_waves: dict[str, np.ndarray] = {}
        for item in INSTRUMENT_CATALOG["bass"]:
            bw = _synth_bass_note(82.41, n_samp, sr, item["id"])
            self.assertTrue(np.all(np.isfinite(bw)))
            self.assertGreater(float(np.max(np.abs(bw))), 0.05, msg=item["id"])
            bass_waves[item["id"]] = bw

        for a, b in (
            ("warm_upright_bass", "deep_cello_pulse"),
            ("driving_pick_bass", "rolling_synth_bass"),
            ("glide_808_bass", "fretless_mwah_bass"),
            ("reese_neuro_bass", "acid_303_bass"),
        ):
            diff = float(np.max(np.abs(bass_waves[a] - bass_waves[b])))
            self.assertGreater(diff, 0.05, msg=f"Bass timbres '{a}' and '{b}' are not distinct")

        # 4. Arp / Pluck instruments (especially Guzheng vs Nylon Guitar vs Pipa vs 8-bit)
        arp_waves: dict[str, np.ndarray] = {}
        for item in INSTRUMENT_CATALOG["arp"]:
            al, ar = _synth_arp_or_lead_note(523.25, n_samp, sr, item["id"], is_lead=False)
            self.assertTrue(np.all(np.isfinite(al)) and np.all(np.isfinite(ar)))
            self.assertGreater(float(np.max(np.abs(al))), 0.03, msg=item["id"])
            arp_waves[item["id"]] = al

        for a, b in (
            ("silk_pluck", "fingerstyle_pluck"),
            ("silk_pluck", "pipa_jade_pluck"),
            ("brass_bell_arp", "sparkle_bell_arp"),
            ("kalimba_thumb_arp", "chiptune_8bit_arp"),
        ):
            diff = float(np.max(np.abs(arp_waves[a] - arp_waves[b])))
            self.assertGreater(diff, 0.04, msg=f"Arp timbres '{a}' and '{b}' are not distinct")

        # 5. Drum kits x 8 lanes
        kits: dict[str, dict[str, np.ndarray]] = {}
        for item in INSTRUMENT_CATALOG["drums"]:
            kit = _build_drum_one_shots(sr, item["id"])
            self.assertEqual(set(kit.keys()), set(DRUM_LANES))
            for lane, hit in kit.items():
                self.assertTrue(np.all(np.isfinite(hit)), msg=f"{item['id']}:{lane}")
                self.assertGreater(float(np.max(np.abs(hit))), 0.05, msg=f"{item['id']}:{lane}")
            kits[item["id"]] = kit

        self.assertNotEqual(len(kits["tr808_trap_kit"]["kick"]), len(kits["rnb_pocket"]["kick"]))
        self.assertGreater(
            float(np.max(np.abs(kits["chiptune_arcade_kit"]["snare"][:1000] - kits["retro_linn"]["snare"][:1000]))),
            0.05,
        )

    def test_cross_genre_instrument_swap_passes_gates_midi_and_core2_tags(self) -> None:
        bp = compose_wish_blueprint(
            wish_text="深夜海风爵士摇滚跨界实验",
            packs_dir=str(WORKSPACE_ROOT / "packs"),
            genre_pack_id="citypop_1984",
            vocal_gender="instrumental",
        )
        # Slice to 2 sections for fast DSP/MIDI unit verification while retaining multi-track ensemble
        bp.sections = bp.sections[:2]
        swap_map = {
            "vocal": "alto_sax_lead",
            "chords": "overdrive_rock_guitar",
            "bass": "glide_808_bass",
            "drums": "tr808_trap_kit",
            "arp": "pipa_jade_pluck",
        }
        for tr in bp.tracks_mix:
            if tr.name in swap_map:
                tr.instrument = swap_map[tr.name]
            tr.mute = False

        # Activate new drum lanes (`tom`, `rim`, `crash`) on section 0
        bp.sections[0].drum_grid["tom"] = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1]
        bp.sections[0].drum_grid["rim"] = [0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0]
        bp.sections[0].drum_grid["crash"] = [1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]

        # 1. Core 2 prompt tags dynamically include swapped active instruments
        dyn_prompt = build_dynamic_instrumentation_prompt(bp)
        self.assertIn("alto saxophone", dyn_prompt)
        self.assertIn("overdriven electric guitar", dyn_prompt)
        self.assertIn("808 bass", dyn_prompt)
        self.assertIn("Pipa", dyn_prompt)

        router = AudioEngineRouter(workspace_root=WORKSPACE_ROOT)
        c2_payload = router.build_core2_generation_payload(bp)
        self.assertIn("active instrumentation:", c2_payload["prompt_tags"])

        # Muting arp removes Pipa from dynamic prompt tags
        for tr in bp.tracks_mix:
            if tr.name == "arp":
                tr.mute = True
        muted_prompt = build_dynamic_instrumentation_prompt(bp)
        self.assertNotIn("Pipa", muted_prompt)
        for tr in bp.tracks_mix:
            tr.mute = False

        # 2. Offline render passes G1 True Peak & G2 Loudness/Dynamics cleanly
        rendered = render_blueprint_stems_and_master(bp, sample_rate=22050)
        g1 = evaluate_g1_true_peak(rendered["master"], 22050)
        g2 = evaluate_g2_loudness_dynamics(rendered["master"], 22050)
        self.assertTrue(g1["passed"], msg=str(g1))
        self.assertTrue(g2["passed"], msg=str(g2))

        # 3. SMF MIDI contains Program Changes for new instruments & Channel 10 notes for tom/rim/crash
        midi_bytes = build_blueprint_midi_bytes(bp)
        self.assertIn(bytes([0xC0, 65]), midi_bytes)   # Ch 0 Alto Sax (65)
        self.assertIn(bytes([0xC1, 29]), midi_bytes)   # Ch 1 Overdriven Guitar (29)
        self.assertIn(bytes([0xC2, 39]), midi_bytes)   # Ch 2 808 Synth Bass 2 (39)
        self.assertIn(bytes([0xC3, 105]), midi_bytes)  # Ch 3 Pipa / Plucked Lute (105)
        self.assertIn(bytes([0x99, 45]), midi_bytes)   # Ch 9 Tom (45)
        self.assertIn(bytes([0x99, 37]), midi_bytes)   # Ch 9 Rimshot (37)
        self.assertIn(bytes([0x99, 49]), midi_bytes)   # Ch 9 Crash (49)

    def test_gpu_worker_idle_auto_unload_and_backend_vram_endpoints(self) -> None:
        events: list[str] = []
        with tempfile.TemporaryDirectory(prefix="mw_vram_idle_") as tmp:
            tmp_path = Path(tmp)
            models_dir = tmp_path / "models"
            marker = models_dir / "ACE-Step" / "checkpoints" / "acestep-v15-turbo" / "model.safetensors"
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_bytes(b"stub")

            mgr = SingleSlotGPUModelManager(
                models_dir=models_dir,
                workspace_root=tmp_path,
                device="cpu",
                idle_unload_sec=0.16,
            )
            try:
                mgr._builders = {
                    "ace_step_1_5": (models_dir / "ACE-Step", lambda: _FastStubRunner("ace_step_1_5", events)),
                }
                gpu_client = TestClient(create_gpu_worker_app(manager=mgr))

                # Render loads ace_step_1_5 into active slot
                r_gen = gpu_client.post("/v1/ace-step/generate", json={"duration_seconds": 1.0})
                self.assertEqual(r_gen.status_code, 200)
                self.assertEqual(gpu_client.get("/health").json()["active_loaded_model"], "ace_step_1_5")

                # Wait > 0.16s -> background idle timer automatically evicts model from VRAM!
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    if gpu_client.get("/health").json()["active_loaded_model"] is None:
                        break
                    time.sleep(0.04)
                self.assertIsNone(
                    gpu_client.get("/health").json()["active_loaded_model"],
                    msg="Active GPU model should have been automatically unloaded after idle timeout",
                )

                # `auto_free_after_render=True` unloads immediately inside the render transaction
                r_pol = gpu_client.post("/v1/idle-policy", json={"idle_unload_sec": 600.0})
                self.assertEqual(r_pol.status_code, 200)
                self.assertEqual(r_pol.json()["idle_unload_sec"], 600.0)

                r_imm = gpu_client.post(
                    "/v1/ace-step/generate",
                    json={"duration_seconds": 1.0, "auto_free_after_render": True},
                )
                self.assertEqual(r_imm.status_code, 200)
                self.assertEqual(r_imm.json().get("auto_freed_model"), "ace_step_1_5")
                self.assertIsNone(gpu_client.get("/health").json()["active_loaded_model"])
            finally:
                mgr.close()

            # Verify Studio Backend (:8765) endpoints (/api/instruments, /api/engines/free-vram, /api/engines/idle-policy)
            studio_app = create_app(
                workspace_root=WORKSPACE_ROOT,
                projects_dir=tmp_path / "projects",
                local_gpu_url="http://127.0.0.1:59999",  # Offline loopback port
            )
            studio_client = TestClient(studio_app)
            r_inst = studio_client.get("/api/instruments")
            self.assertEqual(r_inst.status_code, 200)
            self.assertEqual(r_inst.json()["total_patches"], 54)

            r_status = studio_client.get("/api/engines/status")
            self.assertEqual(r_status.status_code, 200)
            self.assertEqual(r_status.json()["instrument_catalog"]["total_patches"], 54)

            r_free = studio_client.post("/api/engines/free-vram", json={})
            self.assertEqual(r_free.status_code, 200)
            self.assertFalse(r_free.json()["free_result"]["online"])


if __name__ == "__main__":
    unittest.main()
