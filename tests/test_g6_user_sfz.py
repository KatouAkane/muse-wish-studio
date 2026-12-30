"""Real application local SFZ routing with disposable, independent sample banks."""
from base64 import b64encode
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

from fastapi.testclient import TestClient
import numpy as np
import soundfile as sf

from backend.app import create_app
from studio_core.audio import user_sample_registry as registry

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8765"
REGION = "/api/samples/user-region"
HEADERS = {"X-MuseWish-User-Sample": "1", "Sec-Fetch-Site": "same-origin", "Origin": BASE}
PARAMS = {"instrument": "local_fixture", "key": 60, "velocity": 88, "rr": 0}


def write_wav(path, amp):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        out.writeframes(struct.pack("<128h", *([amp, -amp] * 64)))


def fixture(root, amp):
    samples = root / ".phase2_models" / "Samples"
    media = samples / "voices"
    media.mkdir(parents=True)
    (samples / "local_fixture.sfz").write_text(
        "<control> default_path=voices/\n"
        "<group> lokey=C4 hikey=60 lovel=70 hivel=98 seq_length=2\n"
        '<region> sample="first private.wav" seq_position=1 pitch_keycenter=59\n'
        "<region> sample=second.flac seq_position=2 pitch_keycenter=60 "
        "loop_mode=loop_sustain loop_start=16 loop_end=95\n"
        "<region> sample=not-needed.wav lokey=61 hikey=61 pitch_keycenter=61 seq_position=1\n", encoding="utf-8",
    )
    write_wav(media / "first private.wav", amp)
    sf.write(media / "second.flac", np.tile([amp / 16384, -amp / 16384], 64), 8000, subtype="PCM_16")
    write_wav(media / "not-needed.wav", amp + 2)
    return samples


def audition_app(root):
    return create_app(workspace_root=root, projects_dir=root / "projects", packs_dir=ROOT / "packs")


def mounted(root):
    return TestClient(audition_app(root), base_url=BASE, client=("127.0.0.1", 53133))


class UserSfzTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"MUSEWISH_CONTROL_DIR": str(self.root / "controls"),
                                                  "MUSEWISH_MODELS_DIR": str(self.root / "excluded-models")}))

    def region(self, api, **values):
        return api.get(REGION, params={**PARAMS, **values}, headers=HEADERS)

    def test_real_app_owns_exact_selection_and_refreshes_safe_replacement(self):
        a, b = (self.root / name for name in ("a", "b"))
        ar, _ = fixture(a, 1000), fixture(b, 2000)
        with mounted(a) as first, mounted(b) as second, patch.dict(
                os.environ, {"MUSEWISH_MODELS_DIR": str(b / ".phase2_models")}):
            with patch.object(registry, "_bounded_read", wraps=registry._bounded_read) as read:
                ra = self.region(first)
                self.assertEqual([call.args[1] for call in read.call_args_list],
                                 ["local_fixture.sfz", "voices/first private.wav"])
            rb = self.region(second)
            self.assertEqual((ra.status_code, rb.status_code), (200, 200))
            self.assertNotEqual(ra.content, rb.content)
            self.assertEqual(ra.headers["cache-control"], "private, no-store")
            self.assertEqual(ra.headers["cross-origin-resource-policy"], "same-origin")
            self.assertEqual(ra.headers["x-content-type-options"], "nosniff")
            self.assertEqual(ra.headers["x-musewish-period"], "2")
            self.assertEqual(ra.headers["x-musewish-center"], "59")
            self.assertNotIn(b"first private", ra.content)
            with wave.open(BytesIO(ra.content), "rb") as out:
                self.assertEqual((out.getnchannels(), out.getsampwidth(), out.getframerate(), out.getnframes()),
                                 (1, 2, 8000, 128))
                self.assertEqual(out.readframes(2), struct.pack("<2h", 1000, -1000))
            flac = self.region(first, rr=1)
            self.assertEqual(flac.status_code, 200)
            self.assertEqual((flac.headers["x-musewish-loop-start"], flac.headers["x-musewish-loop-end"]),
                             ("16", "96"))
            self.assertEqual(self.region(first, rr=5).content, flac.content)
            self.assertEqual(self.region(first, velocity=60).status_code, 404)
            self.assertEqual(self.region(first, key=62).status_code, 404)
            replacement = ar / "voices/replacement.wav"
            write_wav(replacement, 777)
            replacement.replace(ar / "voices/first private.wav")
            self.assertNotEqual(self.region(first).content, ra.content)
            self.assertEqual(self.region(second).content, rb.content)
            ar.rename(ar.with_name("PreviousSamples"))
            fixture(a, 900)
            self.assertEqual(self.region(first).status_code, 404)

    def test_default_factory_pins_owner_model_setting_before_requests(self):
        a, b = (self.root / name for name in ("owned", "fallback"))
        fixture(a, 707)
        fixture(b, 808)
        with patch.dict(os.environ, {"MUSEWISH_DATA_ROOT": str(b),
                                     "MUSEWISH_MODELS_DIR": str(a / ".phase2_models")}):
            app = create_app(projects_dir=self.root / "default_projects", packs_dir=ROOT / "packs")
        with TestClient(app, base_url=BASE, client=("127.0.0.1", 53133)) as api, patch.dict(
                os.environ, {"MUSEWISH_MODELS_DIR": str(b / ".phase2_models")}):
            result = self.region(api)
            self.assertEqual(result.status_code, 200)
            with wave.open(BytesIO(result.content), "rb") as out:
                self.assertEqual(out.readframes(2), struct.pack("<2h", 707, -707))

    def test_scope_or_input_refusals_happen_before_loading(self):
        root = self.root / "guard"
        fixture(root, 1300)
        with mounted(root) as api, patch.object(registry.UserRegionRegistry, "select", autospec=True) as load:
            self.assertEqual(api.get(REGION, params=PARAMS).status_code, 403)
            self.assertEqual(api.get(REGION, params=PARAMS, headers={
                **HEADERS, "Origin": "http://localhost:8765",
            }).status_code, 403)
            self.assertEqual(api.get(REGION, params=PARAMS, headers={
                **HEADERS, "Sec-Fetch-Site": "same-site",
            }).status_code, 403)
            for args in ({"instrument": "not a semantic id"}, {"rr": "65536"}, {"velocity": 0},
                         {"key": -1}, {"ignored": "synthetic only"}):
                result = self.region(api, **args)
                self.assertEqual(result.status_code, 422)
                self.assertEqual(result.json(), {"detail": "Invalid audition selector"})
            load.assert_not_called()
        with TestClient(audition_app(root), base_url=BASE, client=("192.0.2.5", 53133)) as external, patch.object(
                registry.UserRegionRegistry, "select", autospec=True) as load:
            self.assertEqual(self.region(external).status_code, 403)
            load.assert_not_called()

    def test_installed_builtins_still_serve_all_57_and_bad_local_audio_stays_private(self):
        root = self.root / "banks"
        samples = fixture(root, 400)
        with mounted(root) as api:
            old = api.get("/api/samples/manifest")
            self.assertEqual(old.headers["cache-control"], "public, max-age=300")
            entries = old.json()["samples"]
            self.assertEqual(len(entries), 57)
            for row in entries:
                actual = api.get("/api/samples/" + row["sample"])
                self.assertEqual(actual.status_code, 200)
                self.assertEqual(hashlib.sha256(actual.content).hexdigest(), row["sha256"])
                self.assertEqual(actual.headers["cache-control"], "public, max-age=86400")
            self.assertEqual(api.get("/api/samples/bass/index.json").status_code, 404)
            self.assertEqual(self.region(api, instrument="unavailable").headers["x-musewish-period"], "0")
            (samples / "voices/first private.wav").write_bytes(b"not audio")
            invalid = self.region(api)
            self.assertEqual(invalid.status_code, 404)
            self.assertEqual(invalid.json(), {"detail": "No matching audition sample"})
            self.assertNotIn(str(root), invalid.text)

    def test_served_synth_uses_next_note_without_waiting_for_private_sample(self):
        root = self.root / "mounted_synth"
        samples = fixture(root, 777)
        with patch.dict(os.environ, {"MUSEWISH_DATA_ROOT": str(root),
                                     "MUSEWISH_MODELS_DIR": str(samples.parent)}):
            app = create_app(projects_dir=root / "projects", packs_dir=ROOT / "packs")
        with TestClient(app, base_url=BASE, client=("127.0.0.1", 53133)) as api:
            page = api.get("/")
            self.assertEqual(page.status_code, 200)
            urls = re.findall(r'<script defer src="(/web_synth\.js\?v=[A-Za-z0-9.]+)"></script>', page.text)
            self.assertEqual(len(urls), 1)
            script = api.get(urls[0])
            self.assertEqual(script.status_code, 200)
            self.assertEqual(script.headers["cache-control"], "no-cache")
            self.assertEqual(script.content, (ROOT / "frontend/web_synth.js").read_bytes())
            packets = []
            for rr in range(2):
                result = self.region(api, rr=rr)
                self.assertEqual(result.status_code, 200)
                packets.append({"headers": dict(result.headers), "wav": b64encode(result.content).decode("ascii")})
        payload = {"served_js": b64encode(script.content).decode("ascii"), "script_url": urls[0], "samples": packets}
        subprocess.run(["node", str(ROOT / "tests/g6_user_sfz_browser.cjs")], check=True, cwd=ROOT,
                       input=json.dumps(payload), encoding="utf-8", timeout=25)
