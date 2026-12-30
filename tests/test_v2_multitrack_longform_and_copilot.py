"""v2.0 Regression & Integration Suite:
1. 9–11 Default Multi-Track Ensembles + Expandable up to 24 Custom Tracks
2. 4-Tier Song Forms (`standard_3m15s`, `epic_5m30s`, `sketch_45s`, `game_loop_64b`) + Custom Duration up to 600s (10 min)
3. Musical Completeness: Non-repeating Verse/PreChorus/Bridge lyrics (0 clichés), Final Chorus +2 Semitone Key Lift,
   Final-Bar Drum Fills, 3rd/6th Chorus Harmony & Vocal-Gap Obligato, G1–G4 Gates, Multi-Channel SMF MIDI & Dynamic Stems ZIP
4. RTX 5070 White-Box `cover` Conditioning Payload + Long-Form Section-Boundary Chunk Planner & Equal-Power Cosine Stitcher
5. Left-Chat <-> Right-Pane Live Co-Pilot (`/api/ui-focus`, `/api/director`, `/api/live-events/poll`, 10-Step `/undo`)
"""

from __future__ import annotations

import tempfile
import unittest
from tests.parallel_suite import load_tests
import zipfile
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from backend.app import create_app
from scripts.gpu_worker_server import (
    Core2RenderRequest,
    plan_longform_chunks,
    stitch_audio_chunks_equal_power,
)
from studio_core.audio.engine_router import AudioEngineRouter
from studio_core.audio.offline_synth import render_blueprint_stems_and_master
from studio_core.audio_qa_gate import run_audio_qa_gate
from studio_core.export.export_suite import export_project_bundle, expected_stem_names_for_blueprint
from studio_core.export.midi_writer import build_blueprint_midi_bytes
from studio_core.lyric_style_linter import lint_lyrics_lines
from studio_core.models import MAX_DYNAMIC_TRACKS
from studio_core.wish_composer import compose_wish_blueprint

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
PACKS_DIR = str(WORKSPACE_ROOT / "packs")


class TestV2MultiTrackLongFormAndCoPilot(unittest.TestCase):
    def test_default_standard_form_has_rich_ensemble_nonrepeating_lyrics_and_key_lift(self) -> None:
        bp = compose_wish_blueprint(
            wish_text="夏夜末班电车昭和 City Pop，便利店冰块撞响塑料杯沿",
            genre_pack_id="citypop_1984",
            language_mode="zh",
            vocal_gender="female",
            packs_dir=PACKS_DIR,
        )
        self.assertEqual(bp.form_preset, "standard_3m15s")
        self.assertGreaterEqual(len(bp.tracks_mix), 9)
        self.assertLessEqual(len(bp.tracks_mix), MAX_DYNAMIC_TRACKS)
        self.assertGreaterEqual(len(bp.sections), 10)
        self.assertGreaterEqual(bp.duration_seconds(), 155.0)
        self.assertLessEqual(bp.duration_seconds(), 245.0)

        # Verify rich auxiliary tracks exist with populated track_notes in active sections
        track_names = {t.name for t in bp.tracks_mix}
        self.assertTrue({"vocal", "harmony", "lead_solo", "chords", "rhythm", "strings_pad", "bass", "drums", "arp"}.issubset(track_names))

        # Verify Verse 1 vs Verse 2 have distinct non-repeating lyrics and zero AI clichés
        verses = [s for s in bp.sections if s.kind == "Verse"]
        self.assertGreaterEqual(len(verses), 2)
        self.assertNotEqual(verses[0].lyrics_lines, verses[1].lyrics_lines)

        all_lyrics = [ln for s in bp.sections for ln in s.lyrics_lines]
        lint = lint_lyrics_lines(all_lyrics)
        self.assertTrue(lint["passed"], msg=str(lint))
        self.assertEqual(lint["p0_count"], 0)

        # Verify Final Chorus has +2 semitone Key Lift and transition sections have drum fills
        modulated_choruses = [s for s in bp.sections if s.kind == "Chorus" and s.key_offset_semitones >= 2]
        self.assertGreaterEqual(len(modulated_choruses), 1)
        fill_sections = [s for s in bp.sections if s.has_drum_fill and s.drum_fill_grid]
        self.assertGreaterEqual(len(fill_sections), 4)

        # Verify Chorus has 3rd/6th backing harmony notes & Interlude/Chorus have lead_solo notes
        first_chorus = next(s for s in bp.sections if s.kind == "Chorus")
        self.assertGreater(len(first_chorus.track_notes.get("harmony", [])), 0)
        interlude = next(s for s in bp.sections if s.kind == "Interlude")
        self.assertGreater(len(interlude.track_notes.get("lead_solo", [])), 0)

    def test_epic_and_10min_custom_duration_plus_modulated_g1_g4_midi_and_stems_export(self) -> None:
        epic_bp = compose_wish_blueprint(
            wish_text="放課後の屋上へ走る夏空疾走 J-Rock、ぬるいサイダー",
            genre_pack_id="jrock_shinkai_sprint",
            language_mode="ja",
            form_preset="epic_5m30s",
            packs_dir=PACKS_DIR,
        )
        self.assertEqual(epic_bp.form_preset, "epic_5m30s")
        self.assertGreaterEqual(len(epic_bp.sections), 12)
        self.assertGreaterEqual(epic_bp.duration_seconds(), 270.0)

        ten_min_bp = compose_wish_blueprint(
            wish_text="Late coastal highway synthwave nocturne, warm analog tape",
            genre_pack_id="cyber_synthwave_drive",
            language_mode="en",
            form_preset="epic_5m30s",
            target_duration_seconds=580.0,
            packs_dir=PACKS_DIR,
        )
        self.assertGreaterEqual(ten_min_bp.duration_seconds(), 520.0)
        self.assertLessEqual(ten_min_bp.duration_seconds(), 640.0)

        # Slice epic blueprint to Intro + Verse + Modulated Final Chorus to test 10-track DSP, G3 key modulation, MIDI & ZIP stems quickly
        mod_chorus = next(s for s in epic_bp.sections if s.key_offset_semitones != 0)
        verse_sec = next(s for s in epic_bp.sections if s.kind == "Verse")
        epic_bp.sections = [epic_bp.sections[0], verse_sec, mod_chorus]

        rendered = render_blueprint_stems_and_master(epic_bp, sample_rate=22050)
        self.assertEqual(set(rendered["stems"].keys()), set(expected_stem_names_for_blueprint(epic_bp)))
        self.assertGreaterEqual(len(rendered["stems"]), 9)

        qa_obj = run_audio_qa_gate(epic_bp, rendered["master"], sample_rate=22050)
        qa = qa_obj.to_dict()
        self.assertTrue(qa["passed"], msg=str(qa))
        self.assertTrue(qa["gates"]["G3_harmonic_alignment"]["passed"], msg=str(qa["gates"]["G3_harmonic_alignment"]))

        # Multi-channel SMF MIDI should contain Key Signature meta events (FF 59 02) for modulation
        midi_bytes = build_blueprint_midi_bytes(epic_bp)
        self.assertGreaterEqual(midi_bytes.count(b"\xff\x59\x02"), 2)

        # Commercial export suite packages all 9+ declared stems into stems/*.wav and release ZIP
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            router = AudioEngineRouter(workspace_root=WORKSPACE_ROOT)
            exp = export_project_bundle(
                blueprint=epic_bp,
                export_dir=tmp_root / "export_out",
                sample_rate=22050,
                create_zip=True,
                audio_router=router,
            )
            self.assertFalse(exp["release_zip_blocked"], msg=str(exp))
            zip_path = Path(exp["bundle_zip"])
            self.assertTrue(zip_path.is_file())
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                for stem_name in expected_stem_names_for_blueprint(epic_bp):
                    self.assertIn(f"stems/{stem_name}.wav", names)

    def test_rtx5070_cover_payload_and_longform_chunk_stitcher(self) -> None:
        bp = compose_wish_blueprint(
            wish_text="烟雨江南竹影茶烟的东方五声 R&B，松弛律动留白",
            genre_pack_id="oriental_pentatonic_rnb",
            language_mode="zh",
            form_preset="epic_5m30s",
            target_duration_seconds=450.0,
            packs_dir=PACKS_DIR,
        )
        bp.cover_strength = 0.72
        router = AudioEngineRouter(workspace_root=WORKSPACE_ROOT)
        payload = router.build_core2_generation_payload(bp)
        self.assertAlmostEqual(payload["cover_strength"], 0.72, places=2)
        self.assertGreaterEqual(len(payload["section_boundaries_sec"]), 10)
        self.assertGreater(payload["duration_seconds"], 400.0)

        # Core2RenderRequest accepts up to 660s (11 min ceiling for 10-min songs) + cover_strength + boundaries
        req = Core2RenderRequest(**payload)
        windows = plan_longform_chunks(
            req.duration_seconds,
            req.section_boundaries_sec,
            max_single_sec=165.0,
            target_chunk_sec=120.0,
            overlap_sec=2.5,
        )
        self.assertGreaterEqual(len(windows), 3)
        self.assertAlmostEqual(windows[0][0], 0.0, places=3)
        self.assertAlmostEqual(windows[-1][1], round(req.duration_seconds, 3), places=2)

        # Equal-power cosine stitcher joins overlapping chunks seamlessly without NaN or amplitude spikes
        sr = 16000
        overlap_sec = 1.0
        fake_chunks: list[np.ndarray] = []
        for idx, (w_st, w_en) in enumerate([(0.0, 5.0), (4.0, 9.0), (8.0, 12.0)]):
            frames = int(round((w_en - w_st) * sr))
            t = np.arange(frames, dtype=np.float32) / float(sr)
            freq = 220.0 * (1.0 + 0.25 * idx)
            tone = 0.4 * np.sin(2.0 * np.pi * freq * t)
            fake_chunks.append(np.column_stack([tone, tone]).astype(np.float32))

        stitched = stitch_audio_chunks_equal_power(fake_chunks, sr=sr, overlap_sec=overlap_sec)
        expected_frames = int(round(12.0 * sr))
        self.assertEqual(stitched.shape, (expected_frames, 2))
        self.assertFalse(np.isnan(stitched).any())
        self.assertLessEqual(float(np.max(np.abs(stitched))), 0.65)

    def test_live_copilot_director_active_focus_sse_poll_and_10_step_undo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=tmp_root / "projects")
            client = TestClient(app)

            # 1. Create a sketch wish project via /api/wish
            w_resp = client.post(
                "/api/wish",
                json={
                    "wish_text": "夏夜海风昭和 City Pop，便利店冰块声",
                    "genre_pack_id": "citypop_1984",
                    "language_mode": "zh",
                    "form_preset": "sketch_45s",
                },
            )
            self.assertEqual(w_resp.status_code, 200, msg=w_resp.text)
            pid = w_resp.json()["project_id"]
            initial_tracks = len(w_resp.json()["project"]["blueprint"]["tracks_mix"])
            self.assertGreaterEqual(initial_tracks, 9)

            # 2. Report Right-Pane UI focus so Left-Chat `project_id="active"` targets `pid` automatically
            f_resp = client.post(
                "/api/ui-focus",
                json={"project_id": pid, "active_section_id": "chorus_1", "active_tab": "structure"},
            )
            self.assertEqual(f_resp.status_code, 200)
            self.assertEqual(f_resp.json()["ui_focus"]["project_id"], pid)

            # 3. Left-Chat Director adds an Erhu solo track and duplicates chorus_1 with +2 key lift on "active"
            d1 = client.post(
                "/api/director",
                json={
                    "project_id": "active",
                    "actions": [
                        {"action": "add_track", "instrument": "erhu_lead", "label": "江南二胡应答 (Erhu)"},
                        {"action": "duplicate_section", "section_id": "chorus_1", "key_offset_delta": 2},
                    ],
                },
            )
            self.assertEqual(d1.status_code, 200, msg=d1.text)
            d1_json = d1.json()
            self.assertTrue(d1_json["modified"])
            self.assertEqual(d1_json["undo_depth"], 1)
            bp_after_d1 = d1_json["project"]["blueprint"]
            self.assertEqual(len(bp_after_d1["tracks_mix"]), initial_tracks + 1)
            self.assertTrue(any(t["instrument"] == "erhu_lead" for t in bp_after_d1["tracks_mix"]))
            self.assertTrue(any(s["key_offset_semitones"] == 2 for s in bp_after_d1["sections"]))

            # 4. Expand song form to `epic_5m30s` via director (undo depth becomes 2)
            d2 = client.post(
                "/api/director",
                json={"project_id": "active", "action": "change_form", "form_preset": "epic_5m30s"},
            )
            self.assertEqual(d2.status_code, 200, msg=d2.text)
            self.assertEqual(d2.json()["undo_depth"], 2)
            self.assertGreaterEqual(len(d2.json()["project"]["blueprint"]["sections"]), 12)

            # 5. Live events ring buffer captured wish_created + both copilot_action events
            poll = client.get("/api/live-events/poll?since_seq=0")
            self.assertEqual(poll.status_code, 200)
            event_types = [e["type"] for e in poll.json()["events"]]
            self.assertIn("wish_created", event_types)
            self.assertGreaterEqual(event_types.count("copilot_action"), 2)

            # 6. Two-step Undo cleanly rolls back epic expansion -> d1 -> initial sketch blueprint
            u1 = client.post("/api/projects/active/undo")
            self.assertEqual(u1.status_code, 200, msg=u1.text)
            self.assertEqual(u1.json()["undo_depth"], 1)
            self.assertEqual(len(u1.json()["project"]["blueprint"]["tracks_mix"]), initial_tracks + 1)

            u2 = client.post("/api/projects/active/undo")
            self.assertEqual(u2.status_code, 200, msg=u2.text)
            self.assertEqual(u2.json()["undo_depth"], 0)
            self.assertEqual(len(u2.json()["project"]["blueprint"]["tracks_mix"]), initial_tracks)

    def test_frontend_gpu_vram_label_uses_plain_chinese_ai_model_vram(self) -> None:
        js_text = (WORKSPACE_ROOT / "frontend" / "studio.js").read_text(encoding="utf-8")
        self.assertIn('aiVramLabel: "AI 模型显存"', js_text)
        self.assertNotIn("PyTorch:", js_text)


if __name__ == "__main__":
    unittest.main()
