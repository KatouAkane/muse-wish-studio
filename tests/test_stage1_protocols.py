"""G1 interoperability checks: synthetic Iris material, no model or external network."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import wave

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import create_app
from scripts import gpu_worker_server as gpu
from studio_cli import build_parser
from studio_core.character import read_character_slot
from studio_core.export import open_protocols as bridge
from studio_core.export.storyboard_grid import storyboard
from studio_core.models import LyricToken, SectionSpec, WishBlueprint
from studio_core.safe_fs import safe_mkdir_within, safe_read_bytes, safe_write_bytes_atomic


CARD = (
    '{"schemaVersion":1,"id":"iris","name":"Iris","engine":"illustrious",'
    '"identityTags":["blue eyes"],"paletteHex":["#123456","#ABCDEF"],'
    '"referenceImage":"iris_character_sheet.png","views":["front_full","side_portrait"]}'
).encode()
GRID = (
    '{"schema":"MuseWish/beat-grid/1","title":"Iris","key":"C","bpm":120,"time_sig":"6/8",'
    '"duration_ms":1500,"bars":[{"bar":1,"ms":0,"chord":"C"}],"beats":[{"bar":1,"beat":1,'
    '"ms":0,"accent":"strong"},{"bar":1,"beat":2,"ms":250,"accent":"weak"},{"bar":1,"beat":3,'
    '"ms":500,"accent":"weak"},{"bar":1,"beat":4,"ms":750,"accent":"secondary"},{"bar":1,'
    '"beat":5,"ms":1000,"accent":"weak"},{"bar":1,"beat":6,"ms":1250,"accent":"weak"}],'
    '"section_cuts":[{"id":"A","start_ms":0,"end_ms":1500,"energy":0.8,"motion":"cut",'
    '"climax":true}],"impact_peaks_ms":[250,750],"words":[{"start_ms":250,"end_ms":750,'
    '"text":"星","reading":"ほし","pitch":60,"line":1,"lang":"ja","section":"A"}]}'
).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def wav(frames):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes(frames)
    return stream.getvalue()


class G1Protocols(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def cli(self, *args):
        parsed = build_parser().parse_args(["--json", *args])
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(parsed.func(parsed), 0)
        return json.loads(output.getvalue())

    def test_iris_external_slot_to_review_only_recipe(self):
        filename = "iris.character-card.json"
        safe_write_bytes_atomic(self.root, filename, CARD)
        args = ["--slot", str(self.root), "--file", filename]
        card = self.cli("read-character", *args)["characters"][0]
        self.assertEqual(card["colors"], ["#123456", "#ABCDEF"])
        self.assertEqual(card["tags"], ["blue eyes"])
        self.assertEqual(card["locked_ref_image"], "iris_character_sheet.png")
        with patch.object(bridge, "datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 15, tzinfo=timezone.utc)
            result = self.cli("cover-recipe", *args, "--out-dir", str(self.root), "--slug", "iris")
        self.assertEqual(result, {"recipe": "iris.csrecipe.json", "review_first": True})
        raw = safe_read_bytes(self.root, result["recipe"])
        self.assertEqual(digest(raw), "27f5062e026c455a9316875cb9ab843ccbd5e1d458a5269185204beca7fc1dcc")
        recipe = json.loads(raw)
        self.assertIs(recipe["review_first"], True)
        self.assertEqual(recipe["workspace"]["blocks"]["hat_1"]["params"]["gateMode"], "review_first")
        with self.assertRaises(FileExistsError):
            bridge.export_cover(self.root, filename, self.root, "iris")
        self.assertEqual(safe_read_bytes(self.root, filename), CARD)

    def test_bunko_envelopes_and_unsafe_metadata(self):
        row = dict(name_zh="星", palette_hex={"eyes": "#123456"}, immutable_identity_tags="blue eyes",
                   locked_ref_image="sub/iris.png", token="not-for-publication")
        for name, data in ((".character-card.json", {"character": row}),
                           ("visual_dna.json", {"characters": [row]})):
            safe_write_bytes_atomic(self.root, name, json.dumps(data).encode())
            profile, = read_character_slot(self.root, name)
            self.assertEqual(profile["name"], "星")
            self.assertEqual(profile["colors"], ["#123456"])
            self.assertIsNone(profile["locked_ref_image"])
            self.assertNotIn("not-for-publication", str(profile))
        for name in ("../visual_dna.json", "not-a-card.json", "nested/a.character-card.json"):
            with self.assertRaises(ValueError):
                read_character_slot(self.root, name)
        safe_write_bytes_atomic(self.root, "visual_dna.json", b" " * ((256 << 10) + 1))
        with self.assertRaises(ValueError):
            read_character_slot(self.root, "visual_dna.json")

    def test_iris_clock_impacts_and_readings_from_real_score(self):
        bp = WishBlueprint("Iris", "星", bpm=120, time_sig="6/8", language_mode="ja", key_root="C",
                           sections=[SectionSpec("A", "Verse", "A", 1, energy=.8,
                           chords=[{"bar": 0, "symbol": "C"}], lyrics_lines=["星"],
                           lyric_tokens=[LyricToken("星", lang="ja", phonetic_override="ほし",
                                                   beat_start=.5, duration_beats=1)])])
        pcm = bytearray(48000)
        for sample in (4000, 12000):
            pcm[2*sample:2*sample+2] = b"\xff\x7f"
        raw = wav(bytes(pcm))
        index = json.dumps({"files": {"drums": digest(raw)}}).encode()
        safe_mkdir_within(self.root, "dry")
        safe_write_bytes_atomic(self.root, "dry/drums.wav", raw)
        safe_write_bytes_atomic(self.root, "dry/index.json", index)
        actual = storyboard(bp, self.root, {"dry_digest": digest(index)})
        expected = json.loads(GRID)
        for key in ("schema", "bpm", "time_sig", "bars", "beats", "duration_ms", "impact_peaks_ms"):
            self.assertEqual(actual[key], expected[key])
        self.assertEqual(actual["sections"][0]["beats"], expected["beats"])
        self.assertEqual(actual["sections"][0]["lyrics_lines"], ["星"])
        self.assertEqual(actual["section_cuts"][0]["end_ms"], 1500)
        word = actual["words"][0]
        self.assertEqual((word["text"], word["start_ms"], word["end_ms"]), ("星", 250, 750))
        self.assertEqual(word["reading"].split()[0], "ほし")
        bp.sections[0].bars = 2
        self.assertEqual(storyboard(bp)["beats"][6]["ms"], 1500)

    def test_iris_handoff_preserves_audio_and_requires_approval(self):
        bgm, dry = wav(b"\x02\x00" * 24000), wav(b"\x01\x00" * 24000)
        project = bridge.handoff_flow(self.root, "iris", json.loads(GRID), bgm, dry)
        self.assertEqual(project["quote_budget"], {"approved_by_user": False, "double_confirmed": False})
        folder = self.root / "iris"
        self.assertEqual(safe_read_bytes(folder, "bgm_master.wav"), bgm)
        self.assertEqual(safe_read_bytes(folder, "vocal_dry.wav"), dry)
        self.assertEqual(safe_read_bytes(folder, "beat_grid_storyboard.json"), GRID)
        raw = safe_read_bytes(folder, "video_project.json")
        self.assertEqual(digest(raw), "d6a367dab0ac9cb1fc73f9ad9ac514b6bac9bf9da001af8f245c21a6c1ce055c")
        self.assertEqual(json.loads(raw), project)
        with self.assertRaises(FileExistsError):
            bridge.handoff_flow(self.root, "iris", json.loads(GRID), dry, bgm)
        self.assertEqual(safe_read_bytes(folder, "bgm_master.wav"), bgm)
        with self.assertRaises(ValueError):
            bridge.handoff_flow(self.root, "bad", json.loads(GRID), bgm, b"not a WAV")
        with self.assertRaises(ValueError):
            bridge.handoff_flow(self.root, "../iris", json.loads(GRID), bgm, dry)
        with patch.object(bridge, "_write", side_effect=OSError("test: disk full")):
            with self.assertRaises(OSError):
                bridge.handoff_flow(self.root, "interrupted", json.loads(GRID), bgm, dry)
        self.assertEqual(list(self.root.iterdir()), [folder])

    def test_long_sections_split_without_roundoff_or_short_tail(self):
        grid = json.loads(GRID)
        grid.update(duration_ms=60101, section_cuts=[dict(start_ms=0, end_ms=60000),
                                                    dict(start_ms=60000, end_ms=60101)])
        shots = bridge.flow_project(grid, "iris")["shots"]
        self.assertTrue(all(.5 <= shot["duration_sec"] <= 30 for shot in shots))
        self.assertEqual(sum(round(shot["duration_sec"] * 1000) for shot in shots), 60101)

    def test_real_daw_render_to_cli_handoff_and_health(self):
        projects = self.root / "projects"
        with TestClient(create_app(projects_dir=projects)) as api:
            self.assertEqual(api.get("/api/health").json()["service"], "musewish-studio-backend")
            song = api.post("/api/wish", json=dict(wish_text="下雨", generate_variants=False,
                                                  form_preset="sketch_45s")).json()["project"]
            pid = song["project_id"]
            path = "/api/projects/" + pid
            sec = SectionSpec("v", "Verse", "主歌", 1, lyrics_lines=["雨"],
                              lyric_tokens=[LyricToken("雨", beat_start=.2, duration_beats=1.5,
                                                       midi_pitch=69)])
            api.patch(path + "/blueprint", json={"sections": [sec.to_dict()]}).raise_for_status()
            rendered = api.post(path + "/render", json={"sample_rate": 16000}).json()["project"]
            cred = rendered["render_manifests"]["audio"]
            args = ["handoff-flow", pid, "--projects-dir", str(projects), "--flow-projects", str(self.root)]
            result = self.cli(*args, "--slug", "studio")
            self.assertIs(result["quote_budget"]["approved_by_user"], False)
            self.assertEqual(digest(safe_read_bytes(self.root, "studio/bgm_master.wav")), cred["master"]["sha256"])
            owner = projects / pid / "audio" / cred["dry_generation"]
            self.assertEqual(safe_read_bytes(self.root, "studio/vocal_dry.wav"),
                             safe_read_bytes(owner, "dry/vocal.wav"))
            safe_write_bytes_atomic(owner, "dry/vocal.wav", b"changed")
            parsed = build_parser().parse_args([*args, "--slug", "stale"])
            self.assertEqual(parsed.func(parsed), 2)
            self.assertFalse((self.root / "stale").exists())

    def test_comfy_idle_only_fixed_peer(self):
        with patch("http.client.HTTPConnection") as connect:
            peer = connect.return_value
            for response, expected in ((b'{"queue_running":[],"queue_pending":[1]}', "busy"),
                                       (b'{"queue_running":[1],"queue_pending":[]}', "busy"),
                                       (b'{}', "unavailable"), (b'bad', "unavailable")):
                peer.reset_mock()
                peer.getresponse.return_value.status = 200
                peer.getresponse.return_value.read.return_value = response
                self.assertEqual(gpu.request_comfy_release(), expected)
                self.assertEqual(peer.request.call_count, 1)
            peer.reset_mock()
            peer.getresponse.return_value.status = 302
            self.assertEqual(gpu.request_comfy_release(), "unavailable")
            self.assertEqual(peer.request.call_count, 1)
            peer.reset_mock()
            idle = Mock(status=200)
            idle.read.return_value = b'{"queue_running":[],"queue_pending":[]}'
            peer.getresponse.side_effect = [idle, Mock(status=200)]
            self.assertEqual(gpu.request_comfy_release(), "requested")
            connect.assert_called_with("127.0.0.1", 8188, timeout=.6)
            get, post = peer.request.call_args_list
            self.assertEqual(get.args, ("GET", "/queue"))
            self.assertEqual(post.args, ("POST", "/free"))
            self.assertEqual(json.loads(post.kwargs["body"]), {"unload_models": True, "free_memory": True})
            self.assertEqual(post.kwargs["headers"], {"Content-Type": "application/json"})
            peer.close.assert_called_once()

    def test_worker_busy_is_nonblocking_and_courtesy_is_local_only(self):
        with patch.dict(os.environ, {"MUSEWISH_WORKER_TOKEN": ""}), patch.object(gpu, "_try_import_torch", return_value=None):
            mgr = gpu.SingleSlotGPUModelManager(self.root, self.root, device="cuda:0", idle_unload_sec=0)
            self.addCleanup(mgr.close)
            mgr._builders = {"test": (self.root, object)}
            with patch.object(mgr, "vram_telemetry", return_value={"vram_total_gb": 8.0}), \
                    patch.object(gpu, "request_comfy_release", return_value="busy") as request:
                with self.assertRaises(HTTPException) as raised:
                    mgr.preload("test")
                self.assertEqual(raised.exception.status_code, 409)
                self.assertIsNone(mgr._active_runner)
                with patch.dict(os.environ, {"MUSEWISH_WORKER_TOKEN": "test-only"}):
                    mgr.preload("test")
                request.assert_called_once_with()
            with TestClient(gpu.create_gpu_worker_app(manager=mgr)) as client:
                with mgr._lock:
                    self.assertEqual(client.post("/v1/free", json={}).status_code, 409)
                    self.assertIsNotNone(mgr._active_runner)
                self.assertTrue(client.post("/v1/free", json={}).json()["freed"])
