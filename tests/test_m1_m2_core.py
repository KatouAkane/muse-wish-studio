"""Comprehensive Unit & Integration Tests for MuseWish Studio M1 + M2 Core (100% MIT Clean-Room)."""

from __future__ import annotations

import base64
import io
import json
import math
import struct
import tempfile
import threading
import unittest
from tests.parallel_suite import load_tests
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import numpy as np
import soundfile as sf

from studio_core.audio import (
    DEFAULT_SAMPLE_RATE,
    GREEN_ENGINE_CATALOG,
    AudioEngineRouter,
    apply_sidechain_ducking,
    apply_stereo_reverb,
    apply_three_band_eq,
    design_three_band_eq_sos,
    extract_hum_motif,
    hum_to_blueprint,
    probe_phase2_alchemy_tools,
    render_blueprint_stems_and_master,
    render_blueprint_to_files,
    select_edge_tts_voice,
    synthesize_formant_note,
    verify_sos_pole_stability,
    yin_pitch_track,
)
from studio_core.audio_qa_gate import (
    evaluate_g1_true_peak,
    evaluate_g2_loudness_dynamics,
    evaluate_g3_harmonic_alignment,
    evaluate_g4_prosody_and_lyrics,
    run_audio_qa_gate,
)
from studio_core.export import (
    build_blueprint_midi_bytes,
    decode_vlq,
    encode_vlq,
    export_project_bundle,
    render_lead_sheet_html,
    render_vinyl_lyric_card_html,
    write_blueprint_midi,
)
from studio_core.lyric_style_linter import lint_lyrics_lines
from studio_core.model_router import MultiModelRouter
from studio_core.models import (
    LyricToken,
    QAReport,
    SectionSpec,
    SongProject,
    StyleDNA,
    TrackMixSpec,
    WishBlueprint,
)
from studio_core.pack_loader import PackRegistry
from studio_core.prosody_guard import (
    auto_fix_section_prosody,
    evaluate_and_align_section,
    extract_zh_char_pinyin_and_tone,
    split_english_word_syllables,
    split_japanese_morae,
    tokenize_multilingual_line,
)
from studio_core.providers import PlusCoProducerBridge, UnconfiguredExternalSlot
from studio_core.style_learner import (
    aggregate_artist_persona,
    check_melody_originality,
    extract_style_dna_from_midi,
    extract_style_dna_from_wav,
    list_style_personas,
    save_style_persona,
)
from studio_core.wish_composer import (
    apply_local_rewish,
    compose_wish_blueprint,
    generate_wish_variants,
    musepattern_to_notes,
    notes_to_musepattern,
    reroll_single_track,
)

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent


class TestM1PacksModelsAndRouting(unittest.TestCase):
    def test_twelve_commercial_packs_and_inference(self) -> None:
        reg = PackRegistry()
        packs = reg.list_packs()
        self.assertEqual(len(packs), 12)
        pack_ids = {p["id"] for p in packs}
        self.assertEqual(
            pack_ids,
            {
                "citypop_1984",
                "cyber_synthwave_drive",
                "fantasy_game_suite",
                "indie_folk_ballad",
                "jrock_shinkai_sprint",
                "oriental_pentatonic_rnb",
                "bossa_jazz_cafe",
                "lofi_tape_study",
                "cinematic_orchestral",
                "neo_cantopop_ballad",
                "acoustic_fingerstyle",
                "chiptune_arcade_loop",
            },
        )
        for pid in pack_ids:
            raw = reg.get_pack(pid)
            self.assertEqual(raw.get("license"), "MIT")

        self.assertEqual(reg.infer_pack_from_wish("末班电车海风昭和 City Pop"), "citypop_1984")
        self.assertEqual(reg.infer_pack_from_wish("烟雨江南竹帘五声 R&B"), "oriental_pentatonic_rnb")
        self.assertEqual(reg.infer_pack_from_wish("RPG 遗迹探索战斗动态配乐", game_loop_mode=True), "fantasy_game_suite")

    def test_models_roundtrip_serialization(self) -> None:
        bp = compose_wish_blueprint("夏夜海风便利店汽水", language_mode="zh_en")
        proj = SongProject(project_id="proj_001", blueprint=bp)
        restored = SongProject.from_dict(proj.to_dict())
        self.assertEqual(restored.project_id, "proj_001")
        self.assertEqual(restored.blueprint.title, bp.title)
        self.assertEqual(restored.blueprint.total_bars(), bp.total_bars())
        self.assertEqual(len(restored.blueprint.sections), len(bp.sections))

    def test_pool_watermark_guard_and_circuit_breaker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            low_path = Path(tmp) / "cycles_low.json"
            low_path.write_text(
                json.dumps(
                    {
                        "cycles": [
                            {"status": "active", "poolKey": "gemini", "lastRemainingPct": 88.0},
                            {"status": "active", "poolKey": "3p", "lastRemainingPct": 19.5},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            router_low = MultiModelRouter(cycles_path=str(low_path))
            res_low = router_low.resolve_role("lyricist_soul_polish")
            self.assertTrue(res_low["degraded_by_pool_guard"])
            self.assertEqual(res_low["selected_model"], "Gemini 4 Carbon")
            self.assertEqual(res_low["selected_effort"], "Medium")

            high_path = Path(tmp) / "cycles_high.json"
            high_path.write_text(
                json.dumps(
                    {
                        "cycles": [
                            {"status": "active", "poolKey": "gemini", "lastRemainingPct": 91.0},
                            {"status": "active", "poolKey": "3p", "lastRemainingPct": 65.0},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            router_high = MultiModelRouter(cycles_path=str(high_path))
            res_high = router_high.resolve_role("lyricist_soul_polish")
            self.assertFalse(res_high["degraded_by_pool_guard"])
            self.assertEqual(res_high["selected_model"], "Claude Opus 5.5")

            # 2-round no-gain hard circuit breaker (`max_retries = 2`, 2 consecutive rounds delta < 0.5)
            self.assertFalse(router_high.should_circuit_break_retries(0, 75.0, 75.0))
            # First low-gain round alone must NOT trip early (allows round 2 per AGENTS.md)
            self.assertFalse(router_high.should_circuit_break_retries(1, 80.0, 80.3, consecutive_low_gain_rounds=1))
            self.assertFalse(router_high.should_circuit_break_retries(1, 80.0, 82.0, consecutive_low_gain_rounds=0))
            # Second consecutive low-gain round OR reaching max_retries=2 MUST trip
            self.assertTrue(router_high.should_circuit_break_retries(2, 80.3, 80.5, consecutive_low_gain_rounds=2))
            self.assertTrue(router_high.should_circuit_break_retries(2, 82.0, 90.0))

    def test_plus_bridge_and_external_slots(self) -> None:
        bp = compose_wish_blueprint("Midnight coastal highway")
        bp.sections[0].locked = True
        target_sid = bp.sections[1].id
        order = PlusCoProducerBridge.export_work_order(bp, target_section_id=target_sid)
        self.assertIn("patch_schema", order["prompt_to_copy"])

        modified = PlusCoProducerBridge.apply_imported_patch(
            bp,
            {
                "sections": [
                    {"section_id": bp.sections[0].id, "chord_symbols": ["C", "G", "Am", "F"]},
                    {"section_id": target_sid, "lyrics_lines": ["Sodium lamps reflect along the wet lane"]},
                ]
            },
        )
        self.assertEqual(modified, [target_sid])
        self.assertEqual(bp.sections[1].lyrics_lines, ["Sodium lamps reflect along the wet lane"])

        slot = UnconfiguredExternalSlot("lyria_test", "interface_only")
        self.assertFalse(slot.is_configured())
        self.assertEqual(slot.worker_status()["mode"], "interface_only")


class TestM1TrilingualProsodyAndLinter(unittest.TestCase):
    def test_trilingual_cliche_linter(self) -> None:
        bad = lint_lyrics_lines(
            [
                "命运的齿轮在霓虹闪烁中转动",
                "運命の歯車が回り出す",
                "Walking under neon lights and echoes of time",
            ]
        )
        self.assertFalse(bad["passed"])
        self.assertGreaterEqual(bad["p0_count"], 4)

        good = lint_lyrics_lines(
            [
                "便利店冰块撞响塑料杯沿",
                "終電の窓に揺れる街灯り",
                "Ice cubes clink inside a paper cup",
            ]
        )
        self.assertTrue(good["passed"])
        self.assertEqual(good["p0_count"], 0)

    def test_zh_sandhi_ja_mora_and_en_stress(self) -> None:
        # Mandarin 3+3 -> 2+3 sandhi
        zh_tones = extract_zh_char_pinyin_and_tone("买马")
        self.assertEqual([ zh_tones[0][2], zh_tones[1][2] ], [2, 3])

        # Japanese palatalized digraph (`しゅうでん` = 4 Morae: しゅ/う/で/ん) & geminate (`きって` = 3 Morae)
        mora_shuden = split_japanese_morae("終電")
        self.assertEqual([m[0] for m in mora_shuden], ["しゅ", "う", "で", "ん"])
        mora_kitte = split_japanese_morae("切って")
        self.assertEqual([m[0] for m in mora_kitte], ["き", "っ", "て"])

        # English lexical stress
        en_the = split_english_word_syllables("the")
        self.assertEqual(en_the[0][1], 0)
        en_inside = split_english_word_syllables("inside")
        self.assertEqual(len(en_inside), 2)
        self.assertEqual(en_inside[1][1], 2)

        # Mixed bilingual tokenization
        mixed_toks = tokenize_multilingual_line("夏夜 riding the coastal train", language_hint="zh")
        langs = {t.lang for t in mixed_toks}
        self.assertEqual(langs, {"zh", "en"})

    def test_prosody_inversion_detection_and_autofix(self) -> None:
        sec = SectionSpec(
            id="v1",
            kind="Verse",
            label="Verse",
            bars=2,
            chords=[{"bar": 0, "symbol": "Fmaj7", "midi_voicing": [60, 64, 65, 69]}],
            melody_notes=[
                {"beat": 0.0, "duration": 1.0, "pitch": 69, "velocity": 90},  # '海' (tone 3 low) put high
                {"beat": 1.0, "duration": 1.0, "pitch": 62, "velocity": 90},  # '风' (tone 1 high) drops -7 st -> 倒字!
            ],
            lyrics_lines=["海风"],
        )
        before = evaluate_and_align_section(sec, language_mode="zh")
        self.assertGreaterEqual(before["conflict_count"], 1)

        after = auto_fix_section_prosody(sec, key_root="F", scale_mode="major", language_mode="zh")
        self.assertGreater(after["prosody_score"], before["prosody_score"])
        self.assertEqual(after["conflict_count"], 0)


class TestM1ComposerAndStyleLearner(unittest.TestCase):
    def test_variants_local_rewish_lock_and_reroll(self) -> None:
        variants = generate_wish_variants("放学后夏空疾走摇滚", language_mode="ja_en")
        self.assertEqual(set(variants.keys()), {"A", "B", "C"})
        self.assertNotEqual(variants["A"].bpm, variants["B"].bpm)

        bp = variants["A"]
        verse_id = bp.sections[1].id
        chorus_id = bp.sections[2].id
        verse_snapshot = json.dumps(bp.sections[1].to_dict(), sort_keys=True)

        # Re-wish chorus ONLY -> verse stays byte-for-byte untouched
        rewished, info = apply_local_rewish(bp, chorus_id, "副歌更燃更有爆发力")
        self.assertTrue(info["modified"])
        self.assertEqual(json.dumps(rewished.sections[1].to_dict(), sort_keys=True), verse_snapshot)

        # Locked section rejects modification
        rewished.sections[1].locked = True
        locked_bp, lock_info = apply_local_rewish(rewished, verse_id, "改成安静木吉他")
        self.assertFalse(lock_info["modified"])
        self.assertEqual(json.dumps(locked_bp.sections[1].to_dict(), sort_keys=True), json.dumps(rewished.sections[1].to_dict(), sort_keys=True))

        # Single-track reroll mutates ONLY target track (`vocal`), leaving `bass` & `drum_grid` untouched
        rerolled = reroll_single_track(bp, track_name="vocal", seed_salt="test_99")
        self.assertEqual(rerolled.sections[2].bass_notes, bp.sections[2].bass_notes)
        self.assertEqual(rerolled.sections[2].drum_grid, bp.sections[2].drum_grid)
        self.assertNotEqual(rerolled.sections[2].melody_notes, bp.sections[2].melody_notes)

    def test_musepattern_dsl_and_originality_guard(self) -> None:
        notes = musepattern_to_notes("1 2 3 5_ 6_ | 5 - 3 2", key_root="F", scale_mode="major")
        self.assertEqual(len(notes), 8)
        dsl = notes_to_musepattern(notes, key_root="F", scale_mode="major", bars=2)
        self.assertIn("|", dsl)

        bp = compose_wish_blueprint("温暖木吉他民谣旧站台")
        clean_check = check_melody_originality(bp, [11, -9, 11, -9, 7, -7, 11, -9])
        self.assertTrue(clean_check["passed"])

        # Exact copy of generated melody intervals triggers anti-plagiarism guard
        pitches = [int(n["pitch"]) for s in bp.sections for n in s.melody_notes]
        copied_ivs = [pitches[i + 1] - pitches[i] for i in range(len(pitches) - 1)]
        copied_check = check_melody_originality(bp, copied_ivs)
        self.assertFalse(copied_check["passed"])


class TestM2OfflineDSPAndVocalGuide(unittest.TestCase):
    def test_biquad_pole_stability_and_eq_response(self) -> None:
        for sr in (22050, 44100, 48000):
            for low_db in (-15.0, 0.0, 15.0):
                for mid_db in (-12.0, 6.0, 14.0):
                    for high_db in (-15.0, 15.0):
                        sos = design_three_band_eq_sos(sr, low_db=low_db, mid_db=mid_db, high_db=high_db)
                        self.assertTrue(verify_sos_pole_stability(sos))

        # Verify +9 dB low-shelf boosts 90 Hz sine while leaving 4 kHz untouched
        sr = 44100
        t = np.arange(sr // 2, dtype=np.float64) / sr
        low_sine = np.column_stack([np.sin(2 * math.pi * 90.0 * t) * 0.2] * 2)
        boosted = apply_three_band_eq(low_sine, sr=sr, low_db=9.0, mid_db=0.0, high_db=0.0)
        rms_in = float(np.sqrt(np.mean(low_sine[2000:] ** 2)))
        rms_out = float(np.sqrt(np.mean(boosted[2000:] ** 2)))
        self.assertGreater(rms_out, rms_in * 1.8)

    def test_sidechain_ducking_and_stereo_reverb(self) -> None:
        sr = 22050
        pad = np.ones((sr, 2), dtype=np.float64) * 0.5
        ducked = apply_sidechain_ducking(pad, kick_onsets_samples=[1000], sr=sr, duck_amount=0.8)
        # Immediately after kick attack, gain must drop substantially, then recover near end
        self.assertLess(float(np.min(ducked[1000:1400, 0])), 0.30)
        self.assertGreater(float(ducked[-100, 0]), 0.49)

        impulse = np.zeros((sr // 2, 2), dtype=np.float64)
        impulse[100, :] = 0.8
        rev = apply_stereo_reverb(impulse, sr=sr, reverb_send=0.5)
        self.assertTrue(np.all(np.isfinite(rev)))
        # Reverb tail energy after sample 1500 is non-zero and decorrelated L != R
        self.assertGreater(float(np.sum(np.abs(rev[1500:, :]))), 0.05)
        self.assertGreater(float(np.max(np.abs(rev[1500:, 0] - rev[1500:, 1]))), 1e-4)

    def test_trilingual_vocal_guide_and_formants(self) -> None:
        self.assertEqual(select_edge_tts_voice("zh", "female"), "zh-CN-XiaoxiaoNeural")
        self.assertEqual(select_edge_tts_voice("ja", "male"), "ja-JP-KeitaNeural")
        self.assertEqual(select_edge_tts_voice("zh_en", "female", "Midnight coastal train"), "en-US-AriaNeural")
        self.assertEqual(select_edge_tts_voice("ja_en", "female", "終電の窓"), "ja-JP-NanamiNeural")

        tok_ja_gem = LyricToken(text="っ", lang="ja", phonetic="q", midi_pitch=65, duration_beats=0.3)
        gem_wave = synthesize_formant_note(tok_ja_gem, n_samples=4410, sr=22050)
        self.assertEqual(len(gem_wave), 4410)
        # Trailing half of geminate `っ` must be silent glottal pause
        self.assertEqual(float(np.max(np.abs(gem_wave[2500:]))), 0.0)

    def test_full_song_render_game_loop_and_wav_style_dna(self) -> None:
        sr = 22050
        # 1. Standard trilingual vocal song render + WAV StyleDNA extraction
        bp_song = compose_wish_blueprint("昭和海风末班电车便利店", genre_pack_id="citypop_1984", language_mode="zh")
        bp_song.sections = bp_song.sections[:2]  # Keep test crisp & fast (12 bars)
        with tempfile.TemporaryDirectory() as tmp:
            res = render_blueprint_to_files(bp_song, tmp, sample_rate=sr)
            self.assertTrue(Path(res["master_wav"]).exists())
            self.assertEqual(set(res["stem_wavs"].keys()), {t.name for t in bp_song.tracks_mix})
            self.assertTrue({"vocal", "chords", "bass", "drums", "arp"}.issubset(set(res["stem_wavs"].keys())))

            dna = extract_style_dna_from_wav(res["master_wav"], persona_name="Test WAV Persona")
            self.assertGreaterEqual(dna.bpm, 68)
            self.assertIn("编曲拉片解析报告", dna.pull_sheet_markdown)

            persona = aggregate_artist_persona([dna], "昭和合集人格")
            save_style_persona(persona, Path(tmp) / "personas")
            loaded_personas = list_style_personas(Path(tmp) / "personas")
            self.assertEqual(len(loaded_personas), 1)

        # 2. Game Loop Mode seamless circular boundary & adaptive stems (`Calm`, `Tension`, `Combat`)
        bp_game = compose_wish_blueprint("奇幻遗迹探索动态游戏配乐", game_loop_mode=True)
        bp_game.sections = bp_game.sections[:2]
        game_res = render_blueprint_stems_and_master(bp_game, sample_rate=sr)
        self.assertEqual(set(game_res["game_layers"].keys()), {"calm", "tension", "combat"})
        master_len = game_res["master"].shape[0]
        for layer_audio in game_res["game_layers"].values():
            self.assertEqual(layer_audio.shape[0], master_len)
        # Circular wrap-around step at `master[-1] -> master[0]` must be click-free (< 0.04)
        self.assertLess(game_res["loop_seamless_boundary_delta"], 0.04)


class TestM2AlchemyAndEngineRouter(unittest.TestCase):
    def test_yin_pitch_tracker_and_hum_to_blueprint(self) -> None:
        sr = 22050
        # Synthesize a realistic hummed 4-note motif: C4 (60), D4 (62), E4 (64), G4 (67) at 120 BPM (0.5s/beat)
        target_midis = [60, 62, 64, 67]
        segs: list[np.ndarray] = [np.zeros(int(sr * 0.10), dtype=np.float64)]
        for mp in target_midis:
            f0 = 440.0 * (2.0 ** ((mp - 69.0) / 12.0))
            n = int(sr * 0.42)
            t = np.arange(n, dtype=np.float64) / sr
            env = np.minimum(1.0, t / 0.02) * np.minimum(1.0, (0.42 - t) / 0.03)
            tone = (0.75 * np.sin(2 * math.pi * f0 * t) + 0.25 * np.sin(4 * math.pi * f0 * t)) * env * 0.5
            segs.append(tone)
            segs.append(np.zeros(int(sr * 0.08), dtype=np.float64))
        hum_wave = np.concatenate(segs)

        tracks = yin_pitch_track(hum_wave, sr=sr)
        voiced_f0s = [f["f0_hz"] for f in tracks if f["confidence"] > 0.7]
        self.assertGreater(len(voiced_f0s), 80)

        motif = extract_hum_motif(hum_wave, sample_rate=sr, bpm=120, key_root="C", scale_mode="major")
        extracted_pitches = [n["pitch"] for n in motif["notes"]]
        self.assertEqual(extracted_pitches, target_midis)
        self.assertEqual(motif["motif_intervals"], [2, 2, 3])

        bp, motif_meta = hum_to_blueprint(hum_wave, wish_text="哼唱转清晨民谣", sample_rate=sr)
        self.assertEqual(motif_meta["note_count"], 4)
        self.assertIn("hum_alchemy", bp.provenance)

        probes = probe_phase2_alchemy_tools(WORKSPACE_ROOT)
        self.assertEqual(probes["tools"]["demucs_v4"]["license"], "MIT")
        self.assertEqual(probes["tools"]["basic_pitch"]["license"], "Apache-2.0")

    def test_three_core_engine_router_offline_and_mock_gpu_worker(self) -> None:
        # 1. Offline worker fallback & green license verification
        router_offline = AudioEngineRouter(local_gpu_url="http://127.0.0.1:59997")
        status = router_offline.get_engines_status(probe_timeout_sec=0.15)
        self.assertTrue(status["core1_whitebox_ready"])
        self.assertFalse(status["core2_local_gpu_worker"]["online"])
        for spec in GREEN_ENGINE_CATALOG.values():
            self.assertIn(spec.license, {"MIT", "Apache-2.0"})

        bp = compose_wish_blueprint("午夜高架桥复古合成波", genre_pack_id="cyber_synthwave_drive")
        bp.sections = bp.sections[:2]

        with tempfile.TemporaryDirectory() as tmp:
            fb_res = router_offline.render_project_audio(
                bp,
                output_dir=tmp,
                engine_mode="ace_step_1_5",
                sample_rate=22050,
                fallback_to_whitebox=True,
            )
            self.assertTrue(fb_res["degraded_to_whitebox"])
            self.assertTrue(Path(fb_res["master_wav"]).exists())

            with self.assertRaises(RuntimeError):
                router_offline.render_project_audio(
                    bp,
                    output_dir=tmp,
                    engine_mode="lyria_3_5_slot",
                    sample_rate=22050,
                    fallback_to_whitebox=False,
                )

        # 2. Live loopback HTTP mock for Core 2 `ace_step_1_5` REST adapter (full song target duration)
        mem_wav = io.BytesIO()
        dur_sec = bp.duration_seconds()
        n_samples = int(round(22050 * dur_sec))
        t = np.linspace(0, dur_sec, n_samples, endpoint=False)
        mock_stereo = np.column_stack([0.25 * np.sin(2 * math.pi * 440.0 * t)] * 2).astype(np.float32)
        sf.write(mem_wav, mock_stereo, 22050, format="WAV", subtype="PCM_16")
        wav_b64 = base64.b64encode(mem_wav.getvalue()).decode("ascii")

        class _MockGPUHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                body = json.dumps({"models": ["ace_step_1_5"], "vram_free_gb": 7.4}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                body = json.dumps({"audio_base64": wav_b64, "steps": 24}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

        server = HTTPServer(("127.0.0.1", 0), _MockGPUHandler)
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            router_live = AudioEngineRouter(local_gpu_url=f"http://127.0.0.1:{port}")
            live_status = router_live.get_engines_status()
            self.assertTrue(live_status["engines"]["ace_step_1_5"]["ready"])
            with tempfile.TemporaryDirectory() as tmp2:
                gpu_out = router_live.render_project_audio(
                    bp,
                    output_dir=tmp2,
                    engine_mode="ace_step_1_5",
                    sample_rate=22050,
                    fallback_to_whitebox=False,
                )
                self.assertEqual(gpu_out["engine"], "ace_step_1_5")
                self.assertFalse(gpu_out["degraded_to_whitebox"])
                self.assertTrue(Path(gpu_out["whitebox_reference_wav"]).exists())
        finally:
            server.shutdown()
            server.server_close()


class TestM2MidiExportSuiteAndQAGate(unittest.TestCase):
    def test_vlq_and_smf_midi_roundtrip(self) -> None:
        for val in (0, 1, 127, 128, 8192, 16383, 16384, 1_048_575, 0x0FFFFFFF):
            enc = encode_vlq(val)
            dec, nxt = decode_vlq(enc, 0)
            self.assertEqual(dec, val)
            self.assertEqual(nxt, len(enc))

        bp = compose_wish_blueprint("烟雨江南青石板茶碗", genre_pack_id="oriental_pentatonic_rnb", bpm_override=96)
        raw_mid = build_blueprint_midi_bytes(bp)
        self.assertEqual(raw_mid[:4], b"MThd")
        hdr_len, fmt, ntrks, div = struct.unpack(">IHHH", raw_mid[4:14])
        self.assertEqual((hdr_len, fmt, ntrks, div), (6, 1, 1 + len(bp.tracks_mix), 480))

        with tempfile.TemporaryDirectory() as tmp:
            mid_file = write_blueprint_midi(bp, Path(tmp) / "test.mid")
            dna_mid = extract_style_dna_from_midi(mid_file)
            self.assertEqual(dna_mid.bpm, 96)
            self.assertGreater(len(dna_mid.reference_melody_intervals), 4)

    def test_four_hard_qa_gates_pass_and_reject_anomalies(self) -> None:
        sr = 22050
        bp = compose_wish_blueprint("晚风旧站台温暖民谣", genre_pack_id="indie_folk_ballad", language_mode="zh")
        bp.sections = bp.sections[:2]
        rendered = render_blueprint_stems_and_master(bp, sample_rate=sr)

        qa_ok = run_audio_qa_gate(bp, rendered["master"], sample_rate=sr)
        self.assertTrue(qa_ok.passed, msg=f"Expected QA pass, warnings={qa_ok.warnings}")
        self.assertGreaterEqual(qa_ok.overall_score, 85.0)
        restored_qa = QAReport.from_dict(qa_ok.to_dict())
        self.assertEqual(restored_qa.blueprint_hash, qa_ok.blueprint_hash)

        # Clipped signal must fail G1
        clipped_audio = np.ones((sr, 2), dtype=np.float64) * 1.15
        g1_fail = evaluate_g1_true_peak(clipped_audio, sr)
        self.assertFalse(g1_fail["passed"])

        # Near-silent signal must fail G2
        silent_audio = np.zeros((sr, 2), dtype=np.float64)
        g2_fail = evaluate_g2_loudness_dynamics(silent_audio, sr)
        self.assertFalse(g2_fail["passed"])

        # Dissonant out-of-key strong-beat cluster must fail G3
        bad_harm_bp = WishBlueprint.from_dict(bp.to_dict())
        for sec in bad_harm_bp.sections:
            sec.chords = [{"bar": b, "symbol": "C", "midi_voicing": [60, 64, 67, 72]} for b in range(sec.bars)]
            sec.melody_notes = [
                {"beat": float(b * 4), "duration": 1.0, "pitch": 61, "velocity": 95}  # C# clashes hard on C major Beat 1
                for b in range(sec.bars)
            ]
        bad_harm_bp.key_root = "C"
        bad_harm_bp.scale_mode = "major"
        g3_fail = evaluate_g3_harmonic_alignment(bad_harm_bp)
        self.assertFalse(g3_fail["passed"])

        # Banned AI cliché must fail G4
        bad_lyric_bp = WishBlueprint.from_dict(bp.to_dict())
        bad_lyric_bp.sections[1].lyrics_lines = ["命运的齿轮在霓虹闪烁里撕裂黑暗"]
        g4_fail = evaluate_g4_prosody_and_lyrics(bad_lyric_bp)
        self.assertFalse(g4_fail["passed"])

    def test_export_suite_html_and_zip_bundle(self) -> None:
        bp = compose_wish_blueprint("夏夜海风电车 <script>alert(1)</script>", language_mode="ja_en")
        bp.sections = bp.sections[:2]

        lead_html = render_lead_sheet_html(bp)
        self.assertIn("@page", lead_html)
        self.assertNotIn("<script>alert(1)</script>", lead_html)
        self.assertIn("&lt;script&gt;", lead_html)

        vinyl_html = render_vinyl_lyric_card_html(bp)
        self.assertIn("vinylDisc", vinyl_html)
        self.assertNotIn("https://cdn", vinyl_html)

        with tempfile.TemporaryDirectory() as tmp:
            bundle = export_project_bundle(bp, export_dir=tmp, sample_rate=22050, create_zip=True)
            self.assertTrue(Path(bundle["master_wav"]).exists())
            self.assertTrue(Path(bundle["midi_path"]).exists())
            self.assertTrue(Path(bundle["lead_sheet_html"]).exists())
            self.assertTrue(Path(bundle["lyric_card_html"]).exists())
            self.assertTrue(Path(bundle["bundle_zip"]).exists())
            self.assertTrue(bundle["qa_report"]["passed"])

            with zipfile.ZipFile(bundle["bundle_zip"], "r") as zf:
                self.assertIsNone(zf.testzip())
                names = set(zf.namelist())
                self.assertIn("master.wav", names)
                self.assertIn("song.mid", names)
                self.assertIn("lead_sheet.html", names)
                self.assertIn("lyric_card.html", names)
                self.assertIn("stems/vocal.wav", names)
                self.assertIn("stems/drums.wav", names)

    def test_clean_room_zero_placeholder_and_no_forbidden_imports(self) -> None:
        core_dir = WORKSPACE_ROOT / "studio_core"
        forbidden_tokens = ("TODO", "FIXME", "import pedalboard", "from pedalboard", "seed_vc", "diffsinger")
        py_files = sorted(core_dir.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 16)
        for fp in py_files:
            content = fp.read_text(encoding="utf-8")
            for bad in forbidden_tokens:
                self.assertNotIn(bad, content, msg=f"Found forbidden token '{bad}' in {fp}")


if __name__ == "__main__":
    unittest.main()
