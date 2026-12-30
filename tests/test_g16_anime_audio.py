"""G16 offline end-to-end synthetic timing, side-chain and wire contracts."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

import numpy as np

from studio_core.anime_dialogue import duck_gain, mouth_track
from studio_core.anime_loudness import integrated_lufs, true_peak
from studio_core.anime_timing import _section_markers

CLI = Path(__file__).resolve().parents[1] / "studio_cli.py"
RATE = 24000


def _write(path, audio, rate=RATE):
    pcm = np.rint(audio * 32768).clip(-32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1 if audio.ndim == 1 else audio.shape[1])
        f.setframerate(rate)
        f.setsampwidth(2)
        f.writeframes(pcm.tobytes())


def _timing_clip(bpm: float):
    t = np.arange(12 * RATE) / RATE
    onset = ((t - .13) % (60 / bpm))
    clicks = np.where(t >= .13, .9 * np.exp(-onset / .018) * (onset < .07), 0.)
    amp = np.where(t < 4.125, .064, np.where(t < 8.255, .2, .36))
    return amp * (1.0 + clicks) * np.sin(2 * np.pi * 311 * t)


def _dialogue_clip():
    t = np.arange(6 * RATE + 11) / RATE
    bg = .17 * np.sin(2 * np.pi * 439 * t)
    def voice(begin, end, frequency):
        env = np.clip((t-begin) / .025, 0, 1) * np.clip((end-t) / .025, 0, 1)
        amplitude = np.where(t < (begin+end) / 2, .034, .16)
        return env * amplitude * (np.sin(2 * np.pi * frequency * t) + .20 * np.sin(2 * np.pi * 3 * frequency * t))
    return bg, voice(.7, 2.5, 191), voice(3.4, 5.1, 132)


class AnimeAudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Windows paths can include spaces, and the test still uses one CLI arg.
        self.work = Path(self.tmp.name) / "anime source"
        self.work.mkdir()

    def run_cli(self, *args, expected=0, out="output"):
        p = subprocess.run([sys.executable, "-B", str(CLI), *args, "--input-root", str(self.work),
                            "--out-dir", str(self.work / out)], cwd=self.work, capture_output=True,
                           text=True, encoding="utf-8",
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                           timeout=40)
        self.assertEqual(p.returncode, expected, (p.stdout, p.stderr))
        return p

    def test_ingest_three_tempi_and_known_section_boundaries(self):
        for i, bpm in enumerate((96., 128., 158.)):
            with self.subTest(bpm=bpm):
                _write(self.work / "reference.wav", _timing_clip(bpm))
                out = f"timing-{i}"
                self.run_cli("ingest-audio", "reference.wav", out=out)
                doc = json.loads((self.work / out / "anime_timing_grid.json").read_text("utf-8"))
                self.assertEqual(set(doc), {"schema_version", "fps", "duration_sec", "bpm",
                    "beat_frames_24fps", "section_markers", "recommended_cut_frames_24fps"})
                self.assertEqual((doc["schema_version"], doc["fps"], doc["duration_sec"]), ("1.0", 24, 12.))
                self.assertLessEqual(abs(doc["bpm"] - bpm), 1.)
                self.assertGreater(len(doc["beat_frames_24fps"]), 15)
                self.assertEqual(doc["beat_frames_24fps"][0], 3)  # measured pickup, not invented frame 0
                sections = doc["section_markers"]
                self.assertEqual([m["label"] for m in sections], ["intro", "buildup", "drop_chorus"])
                errors = [abs(m["sec"] - target) for m, target in zip(sections, (0., 4.125, 8.255))]
                self.assertLessEqual(max(errors), .050)
                self.assertEqual(sections[1]["frame_24fps"], round(sections[1]["sec"] * 24))
                self.assertTrue({m["frame_24fps"] for m in sections}.issubset(doc["recommended_cut_frames_24fps"]))
                print(f"G16 timing reference={bpm:.3f} measured={doc['bpm']:.6f} max_cut_error_ms={1000*max(errors):.3f}")

    def test_section_half_ties_keep_exact_sample_time_and_advance(self):
        for rate, hop, index, expected_frame in ((16320, 82, 850, 103), (16416, 82, 1881, 226)):
            with self.subTest(rate=rate, hop=hop, index=index):
                sample = hop * index
                self.assertEqual(2 * sample * 24, (2 * expected_frame - 1) * rate)
                rms = np.r_[np.full(index, .1), np.full(128, .2)]
                count = (len(rms) * hop * 24 + rate - 1) // rate
                mark = _section_markers(rms, hop, rate, count)[1]
                self.assertEqual(mark["frame_24fps"], expected_frame)
                self.assertEqual(mark["sec"], sample / rate)
                self.assertLessEqual(abs(mark["sec"] * 24 - expected_frame), .500001)

    def test_mouth_tracks_use_half_open_sample_windows_and_keep_partial_tail(self):
        for rate, n, cases in ((24000, 2001, ((999, 0), (1000, 1), (2000, 2))),
                               (22050, 1839, ((918, 0), (919, 1), (1838, 2)))):
            for sample, active in cases:
                with self.subTest(rate=rate, sample=sample):
                    audio = np.zeros((n, 1), dtype=np.float32)
                    audio[sample, 0] = .9
                    states = mouth_track(audio, rate, n)
                    self.assertEqual(len(states), 3)
                    self.assertEqual([i for i, state in enumerate(states) if state != "closed"],
                                     [active])

    def test_no_synthetic_timing_for_silence_or_overwrite(self):
        _write(self.work / "silence.wav", np.zeros(3 * RATE, dtype=np.float32))
        p = self.run_cli("ingest-audio", "silence.wav", expected=2)
        self.assertIn("silent", p.stderr)
        self.assertFalse((self.work / "output").exists())
        _write(self.work / "ref.wav", _timing_clip(128.))
        self.run_cli("ingest-audio", "ref.wav")
        before = (self.work / "output" / "anime_timing_grid.json").read_bytes()
        self.run_cli("ingest-audio", "ref.wav", expected=2)
        self.assertEqual((self.work / "output" / "anime_timing_grid.json").read_bytes(), before)

    def test_published_master_and_independent_mouth_tracks(self):
        bg, a, b = _dialogue_clip()
        for name, parts in (("score", bg), ("iris", a), ("twin", b[:5*RATE + RATE//5])):
            _write(self.work / f"{name}.wav", parts)
        self.run_cli("mix-dialogue", "score.wav", "--dialogue", "iris=iris.wav", "--dialogue", "twin=twin.wav")
        out = self.work / "output"
        doc = json.loads((out / "dialogue_mix_manifest.json").read_text("utf-8"))
        self.assertEqual(set(doc), {"schema_version", "fps", "mixed_master_wav", "integrated_lufs", "true_peak_dbtp",
                                   "tracks", "subtitles_ass", "subtitles_vtt"})
        self.assertEqual((doc["schema_version"], doc["fps"]), ("1.0", 24))
        self.assertEqual(set(doc["tracks"]), {"iris", "twin"})
        iris = doc["tracks"]["iris"]["mouth_track_24fps"]
        twin = doc["tracks"]["twin"]["mouth_track_24fps"]
        self.assertEqual(len(iris), math.ceil(24 * len(bg) / RATE))
        self.assertEqual(len(iris), len(twin))
        for sequence in (iris, twin):
            self.assertEqual(set(sequence), {"closed", "half_a_e", "open_a_o"})
        self.assertTrue(all(s == "closed" for s in twin[:70]))
        self.assertTrue(all(s == "closed" for s in iris[70:]))
        self.assertEqual((iris[24], iris[48], twin[93], twin[110]),
                         ("half_a_e", "open_a_o", "half_a_e", "open_a_o"))
        self.assertTrue((out / doc["subtitles_ass"]).read_text("utf-8").startswith("[Script Info]"))
        self.assertEqual((out / doc["subtitles_vtt"]).read_bytes(), b"WEBVTT\n\n")
        with wave.open(str(out / doc["mixed_master_wav"]), "rb") as f:
            self.assertEqual((f.getframerate(), f.getsampwidth(), f.getnchannels()), (RATE, 2, 2))
            self.assertEqual(f.getnframes(), len(bg))
            published = np.frombuffer(f.readframes(len(bg)), "<i2").reshape(-1, 2).astype(np.float32)/32768
        self.assertTrue(-15 <= doc["integrated_lufs"] <= -13)
        self.assertLessEqual(doc["true_peak_dbtp"], -1.)
        self.assertAlmostEqual(integrated_lufs(published, RATE), doc["integrated_lufs"], places=6)
        self.assertAlmostEqual(20*math.log10(true_peak(published)), doc["true_peak_dbtp"], places=6)
        print(f"G16 dialogue PCM stereo frames={len(bg)} LUFS={doc['integrated_lufs']:.6f} dBTP={doc['true_peak_dbtp']:.6f}")

    def test_smooth_sidechain_plateau_and_release(self):
        bg, a, b = _dialogue_clip()
        gain = duck_gain(len(bg), RATE, [a[:, None], b[:, None]], 7.5)
        measured = 20 * math.log10(float(gain[RATE]))
        self.assertAlmostEqual(measured, -7.5, places=4)
        self.assertAlmostEqual(float(gain[RATE*3]), 1., places=5)
        self.assertAlmostEqual(float(gain[RATE//4]), 1., places=5)
        self.assertLess(float(np.max(np.abs(np.diff(gain)))), .0015)
        print(f"G16 BGM plateau_db={measured:.6f} max_sample_gain_step={np.max(np.abs(np.diff(gain))):.7f}")

    def test_peak_is_not_sample_peak_and_weighting_is_frequency_dependent(self):
        t = np.arange(48000) / 48000
        x = .7 * np.sin(2*np.pi*12000*t + np.pi/4)
        self.assertGreater(true_peak(x[:, None]), float(np.max(np.abs(x))) * 1.27)
        near_1k = .1 * np.sin(2*np.pi*997*t)
        sub = .1 * np.sin(2*np.pi*18*t)
        level = integrated_lufs(np.column_stack((near_1k, near_1k)), 48000)
        low = integrated_lufs(np.column_stack((sub, sub)), 48000)
        self.assertAlmostEqual(level, -20., delta=.2)
        self.assertLess(low, level-10.)

    def test_mismatched_scene_clock_does_not_publish(self):
        bg, a, _ = _dialogue_clip()
        _write(self.work / "score.wav", bg)
        _write(self.work / "stem.wav", a, RATE // 3 * 2)
        p = self.run_cli("mix-dialogue", "score.wav", "--dialogue", "iris=stem.wav", expected=2)
        self.assertIn("sample clock", p.stderr)
        self.assertFalse((self.work / "output").exists())
