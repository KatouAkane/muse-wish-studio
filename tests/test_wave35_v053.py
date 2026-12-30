"""Wave 3.5 (v0.5.3) offline contract tests: YuE2-3B, Lyria 4 pool, anime post stem pack & beat-grid v2."""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import sys
import tempfile
import unittest
import wave
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

import studio_cli
from studio_core import colab_music_kitchen as kitchen
from studio_core import lyria4_byok as lyria
from studio_core.export import (
    ANIME_POST_PACK_SCHEMA,
    BEAT_GRID_V2_SCHEMA,
    build_beat_grid_v2,
    export_anime_post_stem_pack,
    open_protocols,
    synthesize_room_tone_48k,
    validate_beat_grid_v2,
)
from studio_core.export.storyboard_grid import storyboard
from studio_core.models import LyricToken, SectionSpec, WishBlueprint

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_wav_bytes(rate: int, frames: int, *, channels: int = 2, sampwidth: int = 2,
                    freq: float = 440.0, amp: float = 0.25) -> bytes:
    t = np.arange(frames, dtype=np.float64) / float(rate)
    mono = np.sin(2.0 * np.pi * freq * t) * amp
    if channels == 2:
        data = np.column_stack((mono, mono * 0.9))
    else:
        data = mono[:, None]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((channels, sampwidth, rate, frames, "NONE", "not compressed"))
        if sampwidth == 2:
            raw = np.rint(data * 32767.0).astype("<i2").tobytes()
        elif sampwidth == 3:
            ints = np.rint(data * 8388607.0).astype("<i4").reshape(-1)
            raw = np.column_stack((
                ints & 0xFF,
                (ints >> 8) & 0xFF,
                (ints >> 16) & 0xFF,
            )).astype(np.uint8).tobytes()
        else:
            raw = np.rint(data * 2147483647.0).astype("<i4").tobytes()
        wav.writeframes(raw)
    return buf.getvalue()


class TestYuE23BKitchen(unittest.TestCase):
    def test_yue2_defaults_and_flat_master(self):
        job = kitchen.compile_colab_music_kitchen(
            "yue2_3b",
            prompt="178 BPM anime guitar rock OP chorus",
            duration_sec=15,
            lang="ja",
            lyrics_lines=["夏の風が走る"],
        )
        self.assertEqual(job["schema_version"], "musewish-colab-kitchen/1")
        self.assertEqual(job["engine"], "yue2_3b")
        self.assertEqual(job["license"], "Apache-2.0")
        self.assertEqual(job["operation"], "song")
        self.assertEqual(job["compute"]["tier"], "L4")
        self.assertIs(job["demucs_post_split"], False)
        self.assertEqual(job["sample_rate_hz"], 48000)
        self.assertIs(job["overnight_auto_teardown"], False)
        self.assertEqual(job["lang"], "ja")
        self.assertEqual(job["lyrics_lines"], ["夏の風が走る"])
        self.assertEqual(job["output"], "song.wav")
        self.assertNotIn("unassign", kitchen.kitchen_script(job))

        flat = kitchen.compile_colab_music_kitchen(
            "yue2_3b",
            tier="A100",
            operation="flat_master",
            prompt="warm flat guitar vocal ED",
            duration_sec=186,
            lang="zh-CN",
            lyrics_lines=["晚风穿过窗台"],
        )
        self.assertEqual(flat["operation"], "flat_master")
        self.assertEqual(flat["output"], "flat_master.wav")
        self.assertEqual(flat["compute"]["tier"], "A100")
        self.assertIs(flat["demucs_post_split"], False)
        self.assertEqual(flat["sample_rate_hz"], 48000)

        # Explicit opt-in on song mode works; flat_master forbids demucs_post_split=True.
        split_song = kitchen.compile_colab_music_kitchen(
            "yue2_3b", prompt="rock", duration_sec=60, lang="en",
            demucs_post_split=True, sample_rate_hz=44100,
        )
        self.assertIs(split_song["demucs_post_split"], True)
        self.assertEqual(split_song["sample_rate_hz"], 44100)

    def test_yue2_rejections_and_backwards_compatibility(self):
        for bad in (
            dict(tier="8GB"),
            dict(operation="flat_master", demucs_post_split=True),
            dict(demucs_post_split=0),
            dict(demucs_post_split="false"),
            dict(sample_rate_hz=22050),
            dict(sample_rate_hz=True),
            dict(sample_rate_hz=48000.0),
            dict(lang="fr"),
            dict(lang="de-DE"),
            dict(operation="cover", source_wav="dry.wav"),
            dict(steering_mode="text"),
            dict(bpm=178),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                kitchen.compile_colab_music_kitchen("yue2_3b", prompt="op", duration_sec=30, **bad)

        # Existing 5 engines reject YuE2-3B-only overrides and stay 100% compatible.
        board = dict(fps=24, duration_frames=24, events=[dict(start_frame=0, duration_frames=1, prompt="tap")])
        for eng in ("ace_step_1_5", "diffrhythm_2", "heartmula", "mmaudio", "magenta_realtime"):
            base_args = dict(storyboard=board) if eng == "mmaudio" else dict(prompt="pop", duration_sec=30)
            compiled = kitchen.compile_colab_music_kitchen(eng, **base_args)
            self.assertNotIn("demucs_post_split", compiled)
            if eng != "mmaudio":
                self.assertNotIn("sample_rate_hz", compiled)
            for extra in (dict(demucs_post_split=False), dict(sample_rate_hz=48000)):
                with self.subTest(engine=eng, extra=extra), self.assertRaises(ValueError):
                    kitchen.compile_colab_music_kitchen(eng, **base_args, **extra)

    def test_yue2_colab_cli_and_notebook_teardown(self):
        job = kitchen.compile_colab_music_kitchen("yue2_3b", tier="A100", operation="flat_master",
                                                  prompt="secret prompt", duration_sec=15, lang="ja")
        cmds = kitchen.colab_cli_commands(job)
        self.assertEqual(cmds[0], "colab upload -s muse-a100 'run_kitchen.py' '/content/run_kitchen.py'")
        self.assertEqual(cmds[-1], "'%run -i /content/run_kitchen.py' | colab exec -s muse-a100")
        self.assertNotIn("secret", " ".join(cmds))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            req = root / "yue2.json"
            out = root / "out"
            req.write_text(json.dumps({
                "engine": "yue2_3b", "operation": "flat_master", "tier": "L4",
                "prompt": "anime op", "duration_sec": 15, "lang": "ja", "lyrics_lines": ["走れ"],
            }), encoding="utf-8")
            with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                rc = studio_cli.main(["colab-music-kitchen", "--request", str(req), "--out-dir", str(out), "--json"])
            self.assertEqual(rc, 0, stderr.getvalue())
            emitted = json.loads(stdout.getvalue())
            self.assertIs(emitted["demucs_post_split"], False)
            self.assertEqual(emitted["sample_rate_hz"], 48000)
            script = (out / "kitchen.py").read_text(encoding="utf-8")
            worker = Mock()
            runtime = Mock()
            with patch.dict(sys.modules, {"google.colab": SimpleNamespace(runtime=runtime)}):
                exec(script, {"music_workers": {"yue2_3b": worker}})
            worker.assert_called_once_with(emitted)
            runtime.unassign.assert_not_called()

        notices = (REPO_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        self.assertIn("YuE2-3B", notices)
        self.assertIn("Apache-2.0", notices)


class TestLyria4IndependentPool(unittest.TestCase):
    def test_pool_info_and_non_breaking_quote_receipt(self):
        info = lyria.flow_music_pool_info()
        self.assertEqual(info["credit_pool"], "flow_music_independent")
        self.assertIs(info["distinct_from_flow_video_credits"], True)
        self.assertEqual(info["empirical_routing"]["vocal_guitar_op_ed_master"], "yue2_3b")
        self.assertEqual(info["empirical_routing"]["instrumental_and_bgm"], "flow_music_lyria4")
        self.assertEqual(info["empirical_routing"]["local_or_fast_drafts"], "ace_step_1_5")

        # Detached copy: mutating returned helper does not pollute module constant.
        info["empirical_routing"]["instrumental_and_bgm"] = "mutated"
        self.assertEqual(lyria.FLOW_MUSIC_POOL_INFO["empirical_routing"]["instrumental_and_bgm"], "flow_music_lyria4")

        quote = lyria.generate_lyria4_reference("soft strings", vocal_mode="instrumental", lyrics_lines=[])
        self.assertEqual(quote["status"], "approval_required")
        self.assertEqual(quote["credit_pool"], "flow_music_independent")

        wav = _make_wav_bytes(48000, 12000, channels=1)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"GOOGLE_LYRIA_API_KEY": "k-synth"}):
            out = Path(tmp) / "ref"
            receipt = lyria.generate_lyria4_reference(
                "soft strings", vocal_mode="instrumental", lyrics_lines=[],
                out_dir=out, approved_budget_usd=0.10, transport=Mock(return_value=wav),
            )
            self.assertEqual(receipt["status"], "ok")
            self.assertEqual(receipt["credit_pool"], "flow_music_independent")
            self.assertEqual(json.loads((out / "receipt.json").read_bytes())["credit_pool"],
                             "flow_music_independent")


class TestBeatGridV2(unittest.TestCase):
    def test_storyboard_preserves_v1_and_emits_v2(self):
        bp = WishBlueprint(
            "Iris OP", "夏", bpm=120, time_sig="6/8", language_mode="ja", key_root="C",
            sections=[SectionSpec(
                "A", "Chorus", "A", 2, energy=0.9,
                chords=[{"bar": 0, "symbol": "C"}, {"bar": 1, "symbol": "G"}],
                lyrics_lines=["星"],
                lyric_tokens=[LyricToken("星", lang="ja", phonetic_override="ほし", beat_start=0.5, duration_beats=1)],
            )],
        )
        grid = storyboard(bp)
        self.assertEqual(grid["schema"], "MuseWish/beat-grid/1")
        self.assertEqual(grid["schema_version"], BEAT_GRID_V2_SCHEMA)
        self.assertEqual(grid["sample_rate_hz"], 48000)
        self.assertEqual(grid["duration_sec"], 3.0)
        self.assertEqual(grid["beat_times_ms"], [round(t * 1000) for t in grid["beat_times_sec"]])
        self.assertEqual(grid["strong_cut_ms"], [0, 1500])
        self.assertEqual(grid["downbeat_times_sec"], [0.0, 1.5])
        self.assertTrue(set(grid["strong_cut_ms"]) <= set(grid["beat_times_ms"]))
        validate_beat_grid_v2(grid, expected_sample_rate_hz=48000)

        # Open protocol bridge accepts both v1 and v2 grids.
        draft = open_protocols.flow_project(grid, "iris_v2")
        self.assertEqual(draft["project_id"], "iris_v2")

    def test_build_beat_grid_v2_178bpm_15s_and_validator(self):
        grid = build_beat_grid_v2(bpm=178.0, duration_sec=15.0, sample_rate_hz=48000, title="Demo Anime OP Chorus")
        validate_beat_grid_v2(grid, expected_sample_rate_hz=48000)
        self.assertEqual(grid["schema_version"], "musewish-beat-grid/2")
        self.assertEqual(grid["sample_rate_hz"], 48000)
        self.assertEqual(grid["bpm"], 178.0)
        self.assertEqual(grid["duration_sec"], 15.0)
        self.assertEqual(len(grid["beat_times_ms"]), 45)
        self.assertEqual(len(grid["strong_cut_ms"]), 12)
        self.assertEqual(grid["beat_times_ms"][:2], [0, 337])
        self.assertEqual(grid["beat_times_sec"][:2], [0.0, 0.337])
        self.assertEqual(grid["strong_cut_ms"][:3], [0, 1348, 2697])
        self.assertEqual(grid["downbeat_times_sec"][:3], [0.0, 1.348, 2.697])
        self.assertEqual(grid["beat_times_ms"], [round(t * 1000) for t in grid["beat_times_sec"]])
        self.assertTrue(set(grid["strong_cut_ms"]) <= set(grid["beat_times_ms"]))

        # Section boundaries snap cleanly onto beat_times_ms.
        snapped = build_beat_grid_v2(bpm=178.0, duration_sec=15.0, section_boundaries_sec=[0.0, 5.05, 10.1])
        validate_beat_grid_v2(snapped, expected_sample_rate_hz=48000)
        self.assertTrue(set(snapped["strong_cut_ms"]) <= set(snapped["beat_times_ms"]))
        self.assertGreater(len(snapped["strong_cut_ms"]), 12)

        # Validator rejects invariant violations (including duplicates and out-of-duration timestamps).
        for mutate in (
            lambda g: g.update(schema_version="musewish-beat-grid/1"),
            lambda g: g.update(beat_times_ms=[g["beat_times_ms"][1], g["beat_times_ms"][0], *g["beat_times_ms"][2:]]),
            lambda g: g.update(beat_times_ms=[m + 1 for m in g["beat_times_ms"]]),
            lambda g: g.update(beat_times_ms=[*g["beat_times_ms"], 15500],
                               beat_times_sec=[*g["beat_times_sec"], 15.5]),
            lambda g: g.update(downbeat_times_sec=[*g["downbeat_times_sec"], 15.5]),
            lambda g: g.update(strong_cut_ms=[*g["strong_cut_ms"], 999]),
            lambda g: g.update(strong_cut_ms=[0, 0, 1348]),
            lambda g: g.update(strong_cut_ms=[1348, 0]),
            lambda g: g.update(sample_rate_hz=True),
        ):
            bad = json.loads(json.dumps(grid))
            mutate(bad)
            with self.assertRaises(ValueError):
                validate_beat_grid_v2(bad)


class TestAnimePostStemPack(unittest.TestCase):
    def test_room_tone_determinism_levels_and_zero_clicks(self):
        a = synthesize_room_tone_48k(2.0, level_dbfs=-43.0, seed=77, fade_ms=50.0)
        b = synthesize_room_tone_48k(2.0, level_dbfs=-43.0, seed=77, fade_ms=50.0)
        c = synthesize_room_tone_48k(2.0, level_dbfs=-43.0, seed=78, fade_ms=50.0)
        np.testing.assert_array_equal(a, b)
        self.assertFalse(np.array_equal(a, c))
        self.assertEqual(a.shape, (96000, 2))
        self.assertEqual(a.dtype, np.dtype("<i2"))
        self.assertTrue(np.all(a[0] == 0) and np.all(a[-1] == 0))

        for target_db in (-48.0, -43.0, -38.0):
            pcm = synthesize_room_tone_48k(2.0, level_dbfs=target_db, seed=42, fade_ms=50.0)
            fade = 2400
            interior = pcm[fade:-fade].astype(np.float64) / 32768.0
            measured_db = 20.0 * math.log10(float(np.sqrt(np.mean(interior ** 2))))
            self.assertAlmostEqual(measured_db, target_db, delta=0.35)
            # Edge ramp starts and ends smoothly near zero (no click jump).
            self.assertLess(int(np.max(np.abs(pcm[:20]))), 8)
            self.assertLess(int(np.max(np.abs(pcm[-20:]))), 8)

        for bad in (
            dict(sample_rate_hz=44100),
            dict(level_dbfs=-49.0),
            dict(level_dbfs=-37.0),
            dict(level_dbfs=float("nan")),
            dict(fade_ms=49.0),
            dict(fade_ms=True),
            dict(seed=-1),
            dict(seed=True),
            dict(channels=3),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                synthesize_room_tone_48k(1.0, **bad)
        with self.assertRaises(ValueError):
            synthesize_room_tone_48k(0.08, fade_ms=50.0)
        # Top-3 Fix #3: short plateau (<50ms) rejected; odd frame counts stay exact without RMS blow-up.
        with self.assertRaises(ValueError):
            synthesize_room_tone_48k(0.20, fade_ms=100.0)
        odd = synthesize_room_tone_48k(96001 / 48000.0, level_dbfs=-43.0, seed=42, fade_ms=50.0, num_frames=96001)
        self.assertEqual(odd.shape, (96001, 2))
        self.assertTrue(np.all(odd[0] == 0) and np.all(odd[-1] == 0))

    def test_pack_staging_cli_and_security_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "media"
            media.mkdir()
            n_bgm = 48000 * 2  # 2.0s @ 48kHz
            (media / "bgm.wav").write_bytes(_make_wav_bytes(48000, n_bgm, channels=2, sampwidth=3, freq=220.0))
            (media / "dlg.wav").write_bytes(_make_wav_bytes(48000, 48000, channels=1, sampwidth=2, freq=330.0))
            (media / "bad44k.wav").write_bytes(_make_wav_bytes(44100, 44100, channels=2))
            (media / "toolong.wav").write_bytes(_make_wav_bytes(48000, n_bgm + 4800, channels=1))

            out = root / "pack01"
            manifest = export_anime_post_stem_pack(
                out_dir=out,
                input_root=media,
                bgm_master="bgm.wav",
                dialogue_dry="dlg.wav",
                room_tone_dbfs=-44.0,
                room_tone_seed=123,
                bpm=178.0,
                title="Episode 1 OP",
            )
            self.assertEqual(manifest["schema_version"], ANIME_POST_PACK_SCHEMA)
            self.assertEqual(manifest["separation_law"], "BV1fhWf6bELE")
            self.assertEqual(manifest["sample_rate_hz"], 48000)
            self.assertEqual(manifest["sample_frames"], n_bgm)
            self.assertIs(manifest["room_tone"]["edge_zero_clicks"], True)
            self.assertEqual(set(manifest["buses"].keys()), {"bgm_master", "sfx_bus", "room_tone_48k", "dialogue_dry"})
            self.assertEqual(manifest["buses"]["sfx_bus"]["source"], "synthesized_silence")
            self.assertEqual(manifest["buses"]["dialogue_dry"]["source"], "staged_input")

            # Verify every WAV on disk is 48kHz stereo PCM16 with exact SHA-256 and frame count.
            for bus_name, info in manifest["buses"].items():
                wav_path = out / info["file"]
                raw = wav_path.read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), info["sha256"])
                with wave.open(io.BytesIO(raw), "rb") as w:
                    self.assertEqual(w.getparams()[:4], (2, 2, 48000, n_bgm), bus_name)

            # Verify dialogue tail was zero-padded cleanly.
            with wave.open(str(out / "dialogue_dry.wav"), "rb") as w:
                dlg_pcm = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2)
            self.assertTrue(np.any(dlg_pcm[:48000]))
            self.assertFalse(np.any(dlg_pcm[48000:]))

            # Verify beat_grid_storyboard.json v2 sidecar and manifest on disk.
            grid_raw = (out / "beat_grid_storyboard.json").read_bytes()
            self.assertEqual(hashlib.sha256(grid_raw).hexdigest(), manifest["beat_grid_storyboard"]["sha256"])
            validate_beat_grid_v2(json.loads(grid_raw), expected_sample_rate_hz=48000)
            self.assertEqual(json.loads((out / "anime_post_stem_manifest.json").read_bytes()), manifest)

            # Omitting dialogue_dry emits 3 buses (no dialogue_dry.wav).
            out_nodlg = root / "pack_nodlg"
            m2 = export_anime_post_stem_pack(out_dir=out_nodlg, duration_sec=1.0, room_tone_dbfs=-42.0)
            self.assertEqual(set(m2["buses"].keys()), {"bgm_master", "sfx_bus", "room_tone_48k"})
            self.assertFalse((out_nodlg / "dialogue_dry.wav").exists())

            # CLI end-to-end check.
            req_path = media / "post_req.json"
            req_path.write_text(json.dumps({
                "bgm_master": "bgm.wav", "room_tone_dbfs": -45.0, "bpm": 178.0,
            }), encoding="utf-8")
            cli_out = root / "pack_cli"
            with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                rc = studio_cli.main(["anime-post-pack", "--request", str(req_path), "--out-dir", str(cli_out), "--json"])
            self.assertEqual(rc, 0, stderr.getvalue())
            self.assertEqual(json.loads(stdout.getvalue())["schema_version"], ANIME_POST_PACK_SCHEMA)

            # Reject bad sample rate, oversized optional bus, traversal, reserved names, existing dir, repo dir,
            # drive-relative paths (Top-3 Fix #2), mismatched beat_grid duration (Top-3 Fix #1).
            for bad_kwargs in (
                dict(out_dir=root / "e1", input_root=media, bgm_master="bad44k.wav"),
                dict(out_dir=root / "e2", input_root=media, bgm_master="bgm.wav", dialogue_dry="toolong.wav"),
                dict(out_dir=root / "e3", input_root=media, bgm_master="../media/bgm.wav"),
                dict(out_dir=root / "e4", input_root=media, bgm_master="bgm.wav:stream"),
                dict(out_dir=root / "e4b", input_root=media, bgm_master="\\bgm.wav"),
                dict(out_dir=root / "e4c", input_root=media, bgm_master="CON.wav"),
                dict(out_dir=root / "CON", duration_sec=1.0),
                dict(out_dir=REPO_ROOT / "forbidden_pack", duration_sec=1.0),
                dict(out_dir=root / "e5", duration_sec=1.0, bpm=120.0,
                     beat_grid=build_beat_grid_v2(bpm=120.0, duration_sec=1.0)),
                dict(out_dir=root / "e6", duration_sec=2.0,
                     beat_grid=build_beat_grid_v2(bpm=178.0, duration_sec=15.0)),
            ):
                with self.subTest(bad_kwargs=bad_kwargs), self.assertRaises((ValueError, OSError)):
                    export_anime_post_stem_pack(**bad_kwargs)
            # Top-3 Fix #3: odd-frame 48kHz WAV packs without float rounding mismatch.
            odd_wav = _make_wav_bytes(48000, 96001, channels=2)
            m_odd = export_anime_post_stem_pack(out_dir=root / "pack_odd", bgm_master=odd_wav)
            self.assertEqual(m_odd["sample_frames"], 96001)
            self.assertEqual(m_odd["buses"]["room_tone_48k"]["sample_frames"], 96001)
            with self.assertRaises(FileExistsError):
                export_anime_post_stem_pack(out_dir=out, duration_sec=1.0)


if __name__ == "__main__":
    unittest.main()
