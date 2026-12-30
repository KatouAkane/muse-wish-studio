"""G21 regression: actual scripted CLI, independent mouth tracks and subtitle cues."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

import numpy as np

from studio_core.anime_dialogue import mouth_track
from studio_core import dialogue_subtitles as captions
from studio_core import dialogue_timeline as timeline

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "studio_cli.py"
RATE, FRAMES = 24000, 96
N = RATE * 4
D_KEYS = {"schema_version", "fps", "mixed_master_wav", "integrated_lufs", "true_peak_dbtp",
          "tracks", "subtitles_ass", "subtitles_vtt"}


def _line(line_id, role, start, end, *, zh="今天是合成测试。", ja="今日は合成テストです。"):
    return {"line_id": line_id, "character_id": role, "wav": f"{line_id}.wav",
            "earliest_frame_24fps": start, "latest_frame_24fps": end, "zh": zh, "ja": ja}


def _script(*lines, bars=None, breaths=None):
    return {"schema_version": "1.0", "lines": list(lines), "bar_frames_24fps": bars or [],
            "breath_frames_24fps": breaths or []}


def _grid():
    return {"schema_version": "1.0", "fps": 24, "duration_sec": 4., "bpm": 120.,
            "beat_frames_24fps": [0, 12, 24, 36, 48, 60, 72, 84],
            "section_markers": [{"label": "intro", "sec": 0., "frame_24fps": 0}],
            "recommended_cut_frames_24fps": [0, 48]}


def _source(size: int, f: float, a: float = .16) -> np.ndarray:
    t = np.arange(size) / RATE
    down = t[-1] - t
    env = np.clip(t / .025, 0, 1) * np.clip(down / .025, 0, 1)
    amp = np.where(t < t[-1] * .5, .034, a)
    return env * amp * (np.sin(2 * np.pi * f * t) + .2 * np.sin(6 * np.pi * f * t))


def _wav(path: Path, values: np.ndarray, rate: int = RATE):
    signed = np.rint(values * 32768).clip(-32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1 if signed.ndim == 1 else signed.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(signed.tobytes())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pcm(path: Path) -> tuple[int, np.ndarray]:
    with wave.open(str(path), "rb") as w:
        assert w.getsampwidth() == 2 and w.getcomptype() == "NONE"
        rate = w.getframerate()
        values = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels())
    return rate, values


class DialogueTimelineTests(unittest.TestCase):
    def test_exact_gap_and_no_slot_one_sample_too_close(self):
        script = timeline.parse_script(_script(_line("a", "iris", 0, 0), _line("b", "twin", 6, 6)), FRAMES)
        lengths = {"a.wav": 1680, "b.wav": 1000}
        cues = timeline.plan(script, ((), ()), lengths, N, RATE)
        self.assertEqual([c.start for c in cues], [0, 6000])
        self.assertEqual(cues[1].start - cues[0].end, 4320)
        self.assertEqual(timeline.minimum_gap_samples(44101), 7939)
        with self.assertRaisesRegex(ValueError, "180 ms gap"):
            timeline.plan(script, ((), ()), {**lengths, "a.wav": 1681}, N, RATE)

    def test_breath_bar_priority_and_backward_feasibility(self):
        script = timeline.parse_script(_script(_line("a", "iris", 0, 40), _line("b", "twin", 16, 16),
                                                       bars=[4, 12], breaths=[4, 16]), FRAMES)
        cues = timeline.plan(script, ((12,), ()), {"a.wav": 4000, "b.wav": 2000}, N, RATE)
        self.assertEqual([(c.start, c.anchor) for c in cues], [(4000, "breath"), (16000, "breath")])
        forced = timeline.parse_script(_script(_line("a", "iris", 0, 40), _line("b", "twin", 16, 16),
                                                       bars=[12]), FRAMES)
        rows = timeline.plan(forced, ((), ()), {"a.wav": 4000, "b.wav": 2000}, N, RATE)
        self.assertEqual([(c.start, c.anchor) for c in rows], [(0, "window"), (16000, "window")])

    def test_actor_edit_does_not_touch_listening_actor_or_alias(self):
        script = timeline.parse_script(_script(_line("a", "iris", 8, 8), _line("b", "twin", 28, 28)), FRAMES)
        a, b = _source(15000, 191)[:, None], _source(18000, 132)[:, None]
        rows = timeline.plan(script, ((), ()), {"a.wav": len(a), "b.wav": len(b)}, N, RATE)
        original = timeline.align(rows, {"a.wav": a, "b.wav": b}, N, 4 * N)
        reduced = timeline.align(rows, {"a.wav": a * .07, "b.wav": b}, N, 4 * N)
        first, second = (mouth_track(original[role], RATE, N) for role in ("iris", "twin"))
        self.assertTrue(all(x == "closed" for x in first[23:]))
        self.assertTrue(all(x == "closed" for x in second[:28]))
        self.assertEqual((first[11], first[19], second[32], second[42]),
                         ("half_a_e", "open_a_o", "half_a_e", "open_a_o"))
        self.assertNotEqual(first, mouth_track(reduced["iris"], RATE, N))
        self.assertEqual(second, mouth_track(reduced["twin"], RATE, N))
        self.assertFalse(np.shares_memory(original["iris"], original["twin"]))
        with self.assertRaisesRegex(ValueError, "sample budget"):
            timeline.align(rows, {"a.wav": a, "b.wav": b}, N, 4 * N - 1)
        with self.assertRaisesRegex(ValueError, "case-ambiguous"):
            timeline.parse_script(_script(_line("a", "iris", 8, 8), _line("b", "IRIS", 28, 28)), FRAMES)

    def test_explicit_cast_keeps_a_zeroed_visible_listener_and_rejects_wrong_cast(self):
        setup = _script(_line("a", "iris", 8, 8))
        script = timeline.parse_script({**setup, "visible_cast": ["iris", "twin"]}, FRAMES)
        a = _source(15000, 191)[:, None]
        rows = timeline.plan(script, ((), ()), {"a.wav": len(a)}, N, RATE)
        aligned = timeline.align(rows, {"a.wav": a}, N, 4 * N, visible_cast=script.visible_cast)
        self.assertEqual(set(aligned), {"iris", "twin"})
        self.assertTrue(np.any(aligned["iris"]))
        self.assertFalse(np.any(aligned["twin"]))
        self.assertEqual(mouth_track(aligned["twin"], RATE, N), ["closed"] * FRAMES)
        with self.assertRaisesRegex(ValueError, "listed in visible_cast"):
            timeline.parse_script({**setup, "visible_cast": ["twin"]}, FRAMES)
        with self.assertRaisesRegex(ValueError, "case-ambiguous visible_cast"):
            timeline.parse_script({**setup, "visible_cast": ["iris", "IRIS"]}, FRAMES)

    def test_captions_static_safe_area_literal_text_and_integer_clocks(self):
        script = timeline.parse_script(_script(
            _line("only", "iris", 8, 8, zh="甲，乙 & < 丙", ja=r"括弧 { } と \ のテスト")), FRAMES)
        cue = timeline.Cue(script.lines[0], 8001, 12001, "window")
        ass_bytes, vtt_bytes = captions.render((cue,), RATE)
        ass, vtt = ass_bytes.decode(), vtt_bytes.decode()
        events = [l for l in ass.splitlines() if l.startswith("Dialogue: ")]
        self.assertEqual(len(events), 1)
        self.assertIn("0:00:00.33,0:00:00.51,BottomBilingual,iris,0,0,0,,", events[0])
        self.assertIn("｛ ｝ と ＼", events[0])
        self.assertIn(r"\N甲，乙", events[0])
        self.assertIn("2,144,144,108,1", ass)
        self.assertIn("00:00:00.333 --> 00:00:00.501 line:90%,end", vtt)
        self.assertIn("<lang zh>甲，乙 &amp; &lt; 丙</lang>", vtt)
        with self.assertRaisesRegex(ValueError, "printable"):
            timeline.parse_script(_script(_line("x", "iris", 0, 0, zh="换\n行")), FRAMES)
        with self.assertRaisesRegex(ValueError, "too wide"):
            timeline.parse_script(_script(_line("x", "iris", 0, 0, zh="界" * 30)), FRAMES)


class ScriptedDialogueCLITests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve() / "anime dialogue"
        self.work.mkdir()
        self.a = _source(15000, 191)
        self.b = _source(18000, 132)
        self.bg = .17 * np.sin(2 * np.pi * 439 * np.arange(N) / RATE)
        for name, samples in (("score", self.bg), ("a", self.a), ("b", self.b)):
            _wav(self.work / (name + ".wav"), samples)
        self.save("clock.json", _grid())
        self.save("script.json", _script(_line("a", "iris", 8, 8), _line("b", "twin", 28, 28),
                                        bars=[8], breaths=[28]))

    def save(self, name, payload):
        (self.work / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def read(self, name):
        return json.loads((self.work / name).read_text("utf-8"))

    def cli(self, out, command, *args, code=0):
        dst = self.work / out
        result = subprocess.run([sys.executable, "-B", str(CLI), command, "score.wav", *args,
                                 "--input-root", str(self.work), "--out-dir", str(dst)],
                                cwd=self.work, text=True, encoding="utf-8", capture_output=True,
                                timeout=70, check=False)
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        return result

    def scripted(self, out, *extra, code=0):
        return self.cli(out, "mix-dialogue-scripted", "--timing-grid", "clock.json",
                        "--script", "script.json", *extra, code=code)

    def test_real_cli_bilingual_stems_and_legacy_d_wire_byte_equivalence(self):
        run = self.scripted("scripted", "--edit-stems")
        out = self.work / "scripted"
        reply = json.loads(run.stdout)
        self.assertEqual(set(reply), {"manifest", "timeline", "editable_stems"})
        self.assertEqual(Path(reply["manifest"]), out / "dialogue_mix_manifest.json")
        doc = self.read("scripted/dialogue_mix_manifest.json")
        self.assertEqual(set(doc), D_KEYS)
        self.assertEqual(set(doc["tracks"]), {"iris", "twin"})
        seq_a, seq_b = (doc["tracks"][role]["mouth_track_24fps"] for role in ("iris", "twin"))
        self.assertEqual((len(seq_a), len(seq_b)), (FRAMES, FRAMES))
        self.assertFalse(any(a != "closed" and b != "closed" for a, b in zip(seq_a, seq_b, strict=True)))
        self.assertEqual((seq_a[11], seq_a[19], seq_b[32], seq_b[42]),
                         ("half_a_e", "open_a_o", "half_a_e", "open_a_o"))
        witnesses = self.read("scripted/dialogue_timeline.json")
        self.assertEqual((witnesses["sample_frames"], witnesses["min_gap_samples"]), (N, 4320))
        self.assertEqual(witnesses["timing_grid_sha256"], _sha(self.work / "clock.json"))
        self.assertEqual(witnesses["script_sha256"], _sha(self.work / "script.json"))
        self.assertEqual([(c["start_sample"], c["end_sample"], c["anchor"]) for c in witnesses["cues"]],
                         [(8000, 23000, "bar"), (28000, 46000, "breath")])
        self.assertEqual((out / doc["subtitles_ass"]).read_text("utf-8").count("Dialogue: "), 2)
        self.assertEqual((out / doc["subtitles_vtt"]).read_text("utf-8").count(" --> "), 2)

        report = self.read("scripted/dialogue_stems_manifest.json")
        self.assertEqual((report["stage"], report["sample_rate_hz"], report["channels"],
                          report["sample_frames"], report["sample_format"], report["start_sample"]),
                         ("pre_master", RATE, 2, N, "s16le", 0))
        self.assertEqual(report["dialogue_manifest_sha256"], _sha(out / "dialogue_mix_manifest.json"))
        self.assertEqual(report["reference_master"]["sha256"], _sha(out / doc["mixed_master_wav"]))
        self.assertEqual(set(report["tracks"]), {"A1_BGM_Ducked", "A2_Dialogue"})
        stems = {}
        for bus, detail in report["tracks"].items():
            self.assertEqual(detail["wav"], bus + ".wav")
            self.assertEqual(detail["sha256"], _sha(out / detail["wav"]))
            rate, pcm = _pcm(out / detail["wav"])
            self.assertEqual((rate, pcm.shape), (RATE, (N, 2)))
            stems[bus] = pcm
        self.assertTrue(np.all(stems["A2_Dialogue"][23000:28000] == 0))
        self.assertTrue(np.any(stems["A2_Dialogue"][8000:23000] != 0))
        self.assertTrue(np.any(stems["A2_Dialogue"][28000:46000] != 0))
        _, score_pcm = _pcm(self.work / "score.wav")
        window = slice(13500, 16400)
        ratio = (np.linalg.norm(stems["A1_BGM_Ducked"][window, 0].astype(float)) /
                 np.linalg.norm(score_pcm[window, 0].astype(float)))
        self.assertAlmostEqual(20 * math.log10(ratio), -7.5, delta=.08)

        for stem, original, start in (("iris", self.a, 8000), ("twin", self.b, 28000)):
            aligned = np.zeros(N)
            aligned[start:start + len(original)] = original
            _wav(self.work / (stem + ".wav"), aligned)
        self.cli("legacy", "mix-dialogue", "--dialogue", "iris=iris.wav", "--dialogue", "twin=twin.wav")
        old = self.work / "legacy"
        for name in ("dialogue_mix_manifest.json", "mixed_master.wav"):
            self.assertEqual((old / name).read_bytes(), (out / name).read_bytes(), name)
        self.assertEqual((old / "dialogue.vtt").read_bytes(), b"WEBVTT\n\n")
        self.assertFalse((old / "dialogue_stems_manifest.json").exists())
        self.assertFalse((old / "dialogue_timeline.json").exists())

    def test_real_cli_preserves_a_silent_visible_role_and_a_score_only_scene(self):
        self.save("script.json", {**_script(_line("a", "iris", 8, 8)), "visible_cast": ["iris", "twin"]})
        self.scripted("listener")
        d = self.read("listener/dialogue_mix_manifest.json")
        self.assertEqual(set(d), D_KEYS)
        self.assertEqual(set(d["tracks"]), {"iris", "twin"})
        self.assertTrue(any(s != "closed" for s in d["tracks"]["iris"]["mouth_track_24fps"]))
        self.assertEqual(d["tracks"]["twin"]["mouth_track_24fps"], ["closed"] * FRAMES)

        self.save("script.json", {**_script(), "visible_cast": ["iris", "twin"]})
        self.scripted("score-only")
        d = self.read("score-only/dialogue_mix_manifest.json")
        self.assertEqual(set(d["tracks"]), {"iris", "twin"})
        self.assertTrue(all(track["mouth_track_24fps"] == ["closed"] * FRAMES for track in d["tracks"].values()))
        self.assertEqual((self.work / "score-only" / d["subtitles_vtt"]).read_bytes(), b"WEBVTT\n\n")

    def test_preflight_blocks_wrong_clock_missing_gap_and_duplicate_json(self):
        self.save("clock.json", {**_grid(), "duration_sec": 4.001})
        bad = self.scripted("wrong-clock", code=2)
        self.assertIn("exact BGM clock", bad.stderr)
        self.assertFalse((self.work / "wrong-clock").exists())
        self.save("clock.json", _grid())
        self.save("script.json", _script(_line("a", "iris", 8, 8), _line("b", "twin", 26, 26)))
        gap = self.scripted("no-gap", code=2)
        self.assertIn("180 ms gap", gap.stderr)
        self.assertFalse((self.work / "no-gap").exists())
        (self.work / "script.json").write_text('{"schema_version":"1.0","schema_version":"1.0"}', encoding="utf-8")
        duplicate = self.scripted("duplicate", code=2)
        self.assertIn("Duplicate JSON key", duplicate.stderr)
        self.assertFalse((self.work / "duplicate").exists())


if __name__ == "__main__":
    unittest.main()
