"""Wave 2.5 B. Synthetic audio, mock transport and no model downloads."""
import base64
import copy
import hashlib
import io
import json
import os
import sys
import tempfile
import traceback
import unittest
import wave
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

import studio_cli
from studio_core import colab_music_kitchen as kitchen
from studio_core import lyria4_byok as lyria
from studio_core import seiyuu_voice_bank as voices


def tone(rate, count, frequency):
    samples = np.sin(np.arange(count) * (2 * np.pi * frequency / rate)) * 32200
    samples[:rate // 12] *= .2
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, rate, count, "NONE", ""))
        wav.writeframes(samples.astype("<i2").tobytes())
    return buf.getvalue()


def scene(root, rate=48000):
    cards, lines, cuts = [], [], []
    for i, (role, engine) in enumerate(zip(("aki", "yuki"), ("cosyvoice_2", "qwen3_tts"))):
        clip = tone(rate, rate * 5 // 8, 330 + i * 110)
        (root / (role + ".wav")).write_bytes(clip)
        cards.append(dict(character_id=role, engine=engine, lang="ja", speaking_rate=1.,
                          voice_ref_sha256=hashlib.sha256(clip).hexdigest(),
                          pitch_shift_semitones=0, rights_tier="owned"))
        cid = f"C{i+1:03}"
        lines.append(dict(line_id=cid, character_id=role, wav=role + ".wav",
                          earliest_frame_24fps=0, latest_frame_24fps=23, zh="嗯", ja="はい"))
        cuts.append(dict(cut_id=cid, start_frame=i * 12, duration_frames=12 + i,
                         audio_lead_ms=125 * i, audio_tail_ms=125 * (1-i)))
    return dict(cards=cards, duration_frames=25, sample_rate_hz=rate, cuts=cuts,
                script=dict(schema_version="1.0", breath_frames_24fps=[], bar_frames_24fps=[], lines=lines))


class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "export"

    def cli(self, command, request, *flags, code=0):
        path = self.root / "request.json"
        path.write_text(json.dumps(request), encoding="utf8")
        with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            result = studio_cli.main([command, "--request", str(path), "--json", *flags])
        self.assertEqual(result, code, stderr.getvalue())
        return stderr.getvalue() if code else json.loads(stdout.getvalue())


class KitchenTests(Local):
    def test_engines_and_tiers(self):
        for engine, op, license_id in [("ace_step_1_5", "song", "MIT"),
                                        ("diffrhythm_2", "long_song", "Apache-2.0"),
                                        ("heartmula", "arrangement", "Apache-2.0")]:
            job = kitchen.compile_colab_music_kitchen(engine, duration_sec=240, lang="ja",
                                                      prompt="clarinet", lyrics_lines=["春"])
            self.assertEqual((job["schema_version"], job["operation"], job["license"]),
                             ("musewish-colab-kitchen/1", op, license_id))
            self.assertFalse(job["overnight_auto_teardown"])
        for tier, size in [("8GB", 8), ("L4", 24), ("A100", 80)]:
            job = kitchen.compile_colab_music_kitchen("ace_step_1_5", tier=tier, prompt="jazz",
                        duration_sec=90, operation="cover", source_wav="dry.wav")
            self.assertEqual(job["compute"]["vram_gb"], size)
        for bad in (dict(engine="unknown"), dict(engine="ace_step_1_5", operation="cover"),
                    dict(engine="heartmula", overnight_auto_teardown=1),
                    dict(engine="ace_step_1_5", operation="accompaniment", lyrics_lines=["x"])):
            with self.assertRaises(ValueError):
                kitchen.compile_colab_music_kitchen(**bad, prompt="x", duration_sec=90)

    def test_foley(self):
        board = dict(fps=24, duration_frames=72, events=[
            dict(start_frame=36, duration_frames=36, prompt="rain"),
            dict(start_frame=1, duration_frames=12, prompt="step")])
        job = kitchen.compile_colab_music_kitchen("mmaudio", storyboard=board)
        self.assertEqual(job["output"], "foley.wav")
        events = job["storyboard"]["events"]
        self.assertEqual((events[0]["start_sample"], events[1]["end_sample"]), (2000, 144000))
        for start in (-1, 37, True):
            board["events"][0]["start_frame"] = start
            with self.assertRaises(ValueError):
                kitchen.compile_colab_music_kitchen("mmaudio", storyboard=board)

    def test_notebook_lifecycle(self):
        self.cli("colab-music-kitchen", dict(engine="ace_step_1_5", duration_sec=60,
                 prompt="piano", overnight_auto_teardown=True), "--out-dir", str(self.out), code=2)
        self.assertFalse(self.out.exists())
        for overnight in (False, True):
            out = self.root / str(overnight)
            flags = ["--overnight-auto-teardown"] if overnight else []
            job = self.cli("colab-music-kitchen", dict(engine="ace_step_1_5", duration_sec=60,
                           prompt="')\nraise SystemExit() #"), "--out-dir", str(out), *flags)
            nb = json.loads((out / "kitchen.ipynb").read_bytes())
            source = "".join(nb["cells"][-1]["source"])
            self.assertEqual(source, (out / "kitchen.py").read_text())
            self.assertEqual("runtime.unassign()" in source, overnight)
            self.assertEqual(job, json.loads((out / "job.json").read_bytes()))
            for failed in (False, True):
                runtime = Mock()
                worker = Mock(side_effect=RuntimeError if failed else None)
                with patch.dict(sys.modules, {"google.colab": SimpleNamespace(runtime=runtime)}):
                    scope = {"music_workers": {job["engine"]: worker}}
                    if failed:
                        with self.assertRaises(RuntimeError):
                            exec(source, scope)
                    else:
                        exec(source, scope)
                worker.assert_called_once_with(job)
                self.assertEqual(runtime.unassign.call_count, int(overnight))


class LyriaTests(Local):
    def setUp(self):
        super().setUp()
        self.secret = "synthetic-" + self.root.name
        env = patch.dict(os.environ, GOOGLE_LYRIA_API_KEY=self.secret, GEMINI_API_KEY="other-fixture")
        env.start()
        self.addCleanup(env.stop)
        self.request = dict(prompt="strings", vocal_mode="instrumental", lyrics_lines=[])
        self.audio = tone(48000, 12000, 220)

    def generate(self, transport, budget=.1, **changes):
        return lyria.generate_lyria4_reference(**{**self.request, **changes}, transport=transport,
                                               out_dir=self.out, approved_budget_usd=budget)

    def test_no_charge(self):
        t = Mock()
        self.assertEqual(lyria.estimate_lyria4_cost(3), .30)
        self.assertEqual(lyria.estimate_lyria4_cost(2, .25), .5)
        for n in (True, 0, -1, 2.5):
            with self.assertRaises(ValueError):
                lyria.estimate_lyria4_cost(n)
        for budget in (None, .09, True, float("nan"), float("inf"), Decimal("0.09999999999999999999")):
            quote = self.generate(t, budget)
            self.assertEqual((quote["status"], quote["estimated_usd"]), ("approval_required", .1))
        for changes in (dict(vocal_mode="vocal"), dict(lyrics_lines=[""]), dict(lyrics_lines=None)):
            with self.assertRaisesRegex(ValueError, "^lyria4_instrumental_only$"):
                self.generate(t, **changes)
        t.assert_not_called()
        self.assertFalse(self.out.exists())
        self.out.mkdir()
        with self.assertRaises((OSError, ValueError)):
            self.generate(t)
        t.assert_not_called()

    def test_key_precedence_receipt(self):
        t = Mock(return_value=self.audio)
        result = self.generate(t)
        t.assert_called_once()
        payload, key = t.call_args.args
        self.assertEqual(key, self.secret)
        self.assertNotIn(self.secret, str(payload))
        self.assertEqual(result["role"], "instrumental_reference")
        self.assertEqual(result["sha256"], hashlib.sha256(self.audio).hexdigest())
        self.assertEqual((self.out / result["file"]).read_bytes(), self.audio)
        self.assertEqual(json.loads((self.out / "receipt.json").read_bytes()), result)
        self.assertTrue(all(self.secret.encode() not in file.read_bytes() for file in self.out.iterdir()))
        self.out = self.root / "second"
        del os.environ["GOOGLE_LYRIA_API_KEY"]
        self.generate(t)
        self.assertEqual(t.call_args.args[1], "other-fixture")
        self.out = self.root / "third"
        del os.environ["GEMINI_API_KEY"]
        with self.assertRaisesRegex(ValueError, "key_required"):
            self.generate(t)
        self.assertEqual(t.call_count, 2)

    def test_failure_redaction(self):
        for t in (Mock(side_effect=OSError(self.secret)), Mock(return_value=self.audio + self.secret.encode()),
                  Mock(return_value=self.audio + b"other-fixture"),
                  Mock(return_value=bytes.fromhex("fffb940000")),
                  Mock(return_value=b"RIFF"), Mock(return_value=b"not audio")):
            try:
                self.generate(t)
            except RuntimeError as exc:
                self.assertIsNone(exc.__context__)
                self.assertNotIn(self.secret, traceback.format_exc())
            else:
                self.fail("unsafe transport result accepted")
            self.assertFalse(self.out.exists())

    def test_mp3_and_cli_errors(self):
        mp3 = b"ID3" + bytes(7) + (bytes.fromhex("fffb9400") + bytes(380)) * 2
        result = self.generate(Mock(return_value=mp3))
        self.assertTrue(result["file"].endswith(".mp3"))
        with patch.object(lyria, "_google", side_effect=OSError(self.secret)):
            error = self.cli("lyria4-reference", self.request, "--approved-budget-usd", "0.10",
                             "--out-dir", str(self.root / "failure"), code=2)
        self.assertEqual(error.strip(), "lyria4_transport_failed")
        self.assertNotIn(self.secret, error)

    @patch("studio_core.lyria4_byok.http.client.HTTPSConnection")
    def test_cli_official_wire(self, connection):
        self.assertEqual(self.cli("lyria4-reference", self.request)["status"], "approval_required")
        args = ["--approved-budget-usd", "0.10", "--out-dir", str(self.out)]
        self.cli("lyria4-reference", {**self.request, "approved_budget_usd": 100}, *args, code=2)
        connection.assert_not_called()
        client = connection.return_value
        response = client.getresponse.return_value.__enter__.return_value
        response.status = 200
        part = dict(type="audio", data=base64.b64encode(self.audio).decode())
        response.read.return_value = json.dumps(dict(steps=[dict(type="model_output", content=[part])])).encode()
        result = self.cli("lyria4-reference", self.request, *args)
        connection.assert_called_once_with("generativelanguage.googleapis.com", timeout=300)
        method, path, body, headers = client.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1beta/interactions"))
        self.assertEqual(headers["x-goog-api-key"], self.secret)
        self.assertEqual(json.loads(body)["model"], "lyria-4")
        self.assertNotIn(self.secret, str(result))


class VoiceTests(Local):
    def test_voice_bank(self):
        cards = scene(self.root)["cards"]
        result = self.cli("seiyuu-register", dict(cards=cards), "--out-dir", str(self.out))
        self.assertEqual(result["cards"], cards)
        self.assertEqual(json.loads((self.out / "voice_bank.json").read_bytes()), result)
        for field, value in (("engine", "other"), ("rights_tier", "CC-BY-NC"), ("lang", "ja/"),
                             ("voice_ref_sha256", "x"*64), ("character_id", "../a"), ("extra", 0),
                             ("pitch_shift_semitones", float("nan")), ("speaking_rate", True)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                voices.register_voice_card({**cards[0], field: value})
        with self.assertRaises(ValueError):
            voices.register_voice_bank(cards + [{**cards[0], "character_id": "AKI"}])

    def test_dual_clock_offsets_lips_and_headroom(self):
        for rate in (48000, 44100):
            root = self.root / str(rate)
            doc = scene(self.root, rate)
            result = self.cli("flow-v2-dialogue", doc, "--out-dir", str(root))
            offsets = json.loads((root / "cut_audio_offsets.json").read_bytes())
            self.assertEqual(offsets, {
                "C001": dict(audio_lead_ms=0, audio_tail_ms=125, dialogue_track="A2a_Dialogue"),
                "C002": dict(audio_lead_ms=125, audio_tail_ms=0, dialogue_track="A2b_Dialogue")})
            self.assertEqual(json.loads((root / "dialogue_bridge.json").read_bytes()), result)
            self.assertEqual(offsets, result["cut_audio_offsets"])
            buses = []
            for track in ("A2a_Dialogue", "A2b_Dialogue"):
                path = root / (track + ".wav")
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), result["tracks"][track]["sha256"])
                with wave.open(str(path)) as wav:
                    self.assertEqual(wav.getparams()[:4], (2, 2, rate, (25*rate + 23)//24))
                    pcm = np.frombuffer(wav.readframes(wav.getnframes()), "<i2").reshape(-1, 2)
                    np.testing.assert_array_equal(pcm[:, 0], pcm[:, 1])
                    buses.append(pcm[:, 0].astype(np.int32))
            a, b = buses
            begin = (9*rate + 23)//24
            end = rate*5//8
            self.assertFalse(b[:begin+1].any() or a[end-1:].any())
            self.assertTrue(a[begin:end].any() and b[begin:end].any())
            self.assertTrue(a[:begin].any() and b[end:].any())
            self.assertLessEqual(np.max(np.abs(a+b)), 32114)
            self.assertEqual(result["cues"][1]["start_sample"], begin)
            mouths = json.loads((root / "mouth_track_24fps.json").read_bytes())
            for row in mouths.values():
                self.assertEqual(len(row), 25)
                self.assertEqual(set(row), {"closed", "half_a_e", "open_a_o"})
            self.assertEqual(mouths["yuki"][:9], ["closed"]*9)
            self.assertEqual(mouths["aki"][15:], ["closed"]*10)

    def test_reject_bad_clock_paths_and_overlaps(self):
        doc = scene(self.root)
        for field, value in (("duration_frames", 24), ("duration_frames", 10**40),
                             ("sample_rate_hz", 32000), ("sample_rate_hz", 44100),
                             ("cards", doc["cards"][:1])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                voices.export_flow_v2_dialogue_bridge(input_root=self.root, out_dir=self.out,
                                                       **{**doc, field: value})
        for row, field, value in ((0, "audio_lead_ms", 125), (1, "audio_tail_ms", 125),
                                  (1, "audio_lead_ms", -1), (0, "audio_tail_ms", True),
                                  (0, "audio_tail_ms", 83), (1, "start_frame", 11),
                                  (1, "cut_id", "c001"), (0, "duration_frames", 1.0)):
            bad = copy.deepcopy(doc)
            bad["cuts"][row][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                voices.export_flow_v2_dialogue_bridge(input_root=self.root, out_dir=self.out, **bad)
        for field, value in (("wav", "../a.wav"), ("wav", "aki.wav:other.wav"),
                             ("character_id", "aki"), ("latest_frame_24fps", 8)):
            bad = copy.deepcopy(doc)
            bad["script"]["lines"][1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                voices.export_flow_v2_dialogue_bridge(input_root=self.root, out_dir=self.out, **bad)
        self.assertFalse(self.out.exists())

    def test_third_speaker_and_triple_overlap(self):
        doc = scene(self.root)
        doc["duration_frames"] = 40
        doc["cards"].append({**doc["cards"][0], "character_id": "mai"})
        doc["script"]["lines"].append({**doc["script"]["lines"][0], "line_id": "C003",
                                       "latest_frame_24fps": 39, "character_id": "mai"})
        doc["cuts"].append(dict(cut_id="C003", start_frame=25, duration_frames=15))
        doc["cuts"][2]["audio_lead_ms"] = 500
        with self.assertRaisesRegex(ValueError, "more than two"):
            voices.export_flow_v2_dialogue_bridge(input_root=self.root, out_dir=self.out, **doc)
        doc["cuts"][2]["audio_lead_ms"] = 0
        result = voices.export_flow_v2_dialogue_bridge(input_root=self.root, out_dir=self.out, **doc)
        self.assertEqual(result["cut_audio_offsets"]["C003"]["dialogue_track"], "A2a_Dialogue")
        self.assertEqual(result["mouth_track_24fps"]["mai"][:25], ["closed"]*25)

    def test_flow_manifest_and_silent_bus_rejection(self):
        doc = scene(self.root)
        other = {"V1_BG": ".mp4", "V2_Char": ".mov", "V3_FX": ".mov", "A1_BGM_Ducked": ".wav"}
        base = dict(animatic_manifest_sha256="a"*64, tracks={
            k: dict(path=k+ext, sha256=hashlib.sha256(k.encode()).hexdigest()) for k, ext in other.items()})
        doc["cuts"][0]["end_frame"] = 12
        result = voices.export_flow_v2_dialogue_bridge(input_root=self.root, out_dir=self.out, flow_base=base, **doc)
        spec = json.loads((self.out / "flow_tracks.json").read_bytes())
        self.assertEqual(spec["schema_version"], "flow-fcpxml-local/2")
        self.assertEqual(spec["tracks"], {**base["tracks"], **result["tracks"]})
        self.assertEqual(spec["cut_audio_offsets"], result["cut_audio_offsets"])
        self.assertEqual(spec["tracks"]["A2a_Dialogue"]["path"], "A2a_Dialogue.wav")
        for field, value in (("end_frame", 13), ("audio_tail_ms", -1)):
            bad = copy.deepcopy(doc)
            bad["cuts"][0][field] = value
            with self.assertRaises(ValueError):
                voices.export_flow_v2_dialogue_bridge(input_root=self.root, out_dir=self.root/"bad", **bad)
        doc["cuts"][1].update(line_id=None, audio_lead_ms=0)
        doc["script"]["lines"].pop()
        with self.assertRaisesRegex(ValueError, "audible"):
            voices.export_flow_v2_dialogue_bridge(input_root=self.root, out_dir=self.root/"bad", **doc)
        self.assertFalse((self.root/"bad").exists())
