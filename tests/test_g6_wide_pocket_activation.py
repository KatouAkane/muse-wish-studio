"""A real local request, independent wet/dry readback, and hot/cold legacy reversion."""
from collections import OrderedDict
from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import numpy as np
import soundfile as sf
import uvicorn

from backend.app import create_app
from studio_core.audio import live_recorder, remix
from studio_core.audio_qa_gate import run_audio_qa_gate
from studio_core.dry_ownership import OWNER_SCHEMA, open_leaves, read_active_index
from studio_core.models import SectionSpec, TrackMixSpec, WishBlueprint
from studio_core.safe_fs import open_session_file


RATE = 16000
SOURCE = Path(__file__).resolve().parents[1]
RENDER = {"engine_mode": "symbolic_whitebox", "sample_rate": RATE, "run_qa": True}
FREQ = (400, 1100, 1800, 3300, 6500)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def loopback(app):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        peer = HTTPConnection(*listener.getsockname(), timeout=100)
        try:
            deadline = monotonic()+12
            while not server.started:
                if not thread.is_alive() or monotonic() >= deadline:
                    raise RuntimeError("Synthetic loopback server failed to start")
                thread.join(.01)

            def call(method, path, payload=None, *, wav=None, origin=None):
                content = "audio/wav" if wav is not None else "application/json"
                raw = wav if wav is not None else (json.dumps(payload).encode() if payload is not None else None)
                headers = {"Content-Type": content}
                if origin is not None:
                    headers["Origin"] = origin
                peer.request(method, path, raw, headers)
                reply = peer.getresponse()
                return reply.status, json.loads(reply.read())

            yield call
        finally:
            peer.close()
            server.should_exit = True
            thread.join(16)
            if thread.is_alive():
                raise RuntimeError("Synthetic loopback server failed to stop")


def fixture():
    names = {"vocal": "airy_pop", "chords": "rhodes_ep", "bass": "funky_bass", "drums": "retro_linn",
             "arp": "brass_bell_arp", "harmony": "ethereal_choir", "lead_solo": "air_lead",
             "rhythm": "rhodes_ep", "strings_pad": "rhodes_ep"}
    tracks = [TrackMixSpec(name=n, label=n, instrument=instrument, gain_db=0.,
                           comp_amount=0., reverb_send=0., sidechain_duck=0., deesser_amount=0.,
                           vocal_pocket_duck=1. if n == "chords" else 0.)
              for n, instrument in names.items()]
    sec = SectionSpec(id="tone", kind="Verse", label="Synthetic", bars=4, has_drum_fill=False,
                      chords=[dict(bar=i, symbol="C", midi_voicing=[48, 55, 60, 64])
                              for i in range(1, 5)],
                      melody_notes=[dict(beat=b, duration=1., pitch=60, velocity=79)
                                    for b in (2., 4., 7., 9.)],
                      bass_notes=[dict(beat=0., duration=6., pitch=36, velocity=80)])
    return WishBlueprint("Wide pocket tone fixture", "synthetic source", vocal_gender="female",
                         bpm=120, key_root="C", time_sig="6/8", ambience_texture="none",
                         form_preset="custom", tracks_mix=tracks, sections=[sec])


class WidePocketActivationTest(unittest.TestCase):
    def capture(self, store, pid):
        project = store.load_project(pid)
        cred = project.render_manifests["audio"]
        with store.stable_audio_snapshot(project) as (active, audio):
            self.assertEqual(active.render_manifests["audio"], cred)
            index = read_active_index(audio, cred, expected_tracks=cred["stems"])
            with open_leaves(audio, index, index.tracks.values()) as read:
                dry = {n: read(leaf) for n, leaf in index.tracks.items()}
            self.assertEqual({n: sha(raw) for n, raw in dry.items()}, {n: leaf.sha256 for n, leaf in index.tracks.items()})
            with audio.directory((cred["generation_id"],)) as generation:
                with open_session_file(generation, "master.wav") as handle:
                    master = handle.read()
                with generation.directory(("stems",)) as stems:
                    wet = {}
                    for n, record in cred["stems"].items():
                        with open_session_file(stems, n+".wav") as handle:
                            wet[n] = handle.read()
                        self.assertEqual(sha(wet[n]), record["sha256"])
            self.assertEqual(sha(master), cred["master"]["sha256"])
        return project, index, dry, {"master": master, **wet}

    def db(self, before, after, freq):
        t = np.arange(RATE, RATE+RATE//4, dtype=np.float64)/RATE
        phase = np.exp(-2j*np.pi*freq*t)
        start, end = RATE, RATE+RATE//4
        return 20*np.log10(abs(after[start:end, 0] @ phase)/abs(before[start:end, 0] @ phase))

    def test_physical_pocket_and_default_fader_and_revert_do_not_mix_profiles(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            models = root/"models"
            models.mkdir()
            settings = {"MUSEWISH_DATA_ROOT": str(root), "MUSEWISH_MODELS_DIR": str(models),
                        "MUSEWISH_PROJECTS_DIR": str(root/"projects"), "MUSEWISH_CONTROL_DIR": str(root/"control"),
                        "MUSEWISH_LOCAL_GPU_URL": "http://127.0.0.1:19999"}
            with patch.dict(os.environ, settings), patch.object(remix, "_fx", OrderedDict()):
                app = create_app(packs_dir=SOURCE/"packs", local_gpu_url=settings["MUSEWISH_LOCAL_GPU_URL"])
                store = app.state.store
                pid = store.create_project(fixture()).project_id
                api = "/api/projects/"+pid
                route = api+"/wide-vocal-pocket"
                with loopback(app) as call:
                    def ok(method, path, payload=None, **kw):
                        status, result = call(method, path, payload, **kw)
                        self.assertEqual(status, 200, result)
                        return result

                    def apply():
                        revision = store.load_project(pid).revision
                        return ok("POST", route, {"revision": revision, "confirm_apply": True})

                    def fader(gain):
                        rev = store.load_project(pid).revision
                        ok("PATCH", api+"/tracks/bass", {"gain_db": gain, "expected_revision": rev})
                        return ok("POST", api+"/render", RENDER)

                    ok("POST", api+"/render", RENDER)
                    initial, _, dry0, _ = self.capture(store, pid)
                    self.assertEqual(call("POST", route, {"revision": initial.revision, "confirm_apply": True})[0], 409)
                    vocal, sr = sf.read(io.BytesIO(dry0["vocal"]), dtype="float64", always_2d=True)
                    self.assertEqual(sr, RATE)
                    t = np.arange(len(vocal), dtype=np.float64)/RATE
                    cover = np.interp(t, [0., .25, .55, 2.3, 2.7, 3.1, 3.5, 5.7, 6.],
                                         [0., 0., 1., 1., 0., 0., 1., 1., 0.])
                    phase = 2*np.pi*261.625565*t
                    voice = .22*cover*(np.sin(phase)+.22*np.sin(2*phase)+.13*np.sin(4*phase))
                    backing = .049*np.sin(t[:,None]*(2*np.pi*np.asarray(FREQ))).sum(axis=1)
                    for name, wave in (("vocal", voice), ("chords", backing)):
                        rev = store.load_project(pid).revision
                        query = urlencode(dict(revision=rev, track=name, gate=-80))
                        ok("POST", api+"/takes?"+query, wav=live_recorder.wav(np.column_stack((wave, wave)), RATE))

                    fader(-7.25)
                    _, _, _, legacy_fader = self.capture(store, pid)
                    fader(0.)
                    prior, dry_owner, dry_bytes, legacy = self.capture(store, pid)
                    self.assertEqual(dry_owner.version, OWNER_SCHEMA)
                    self.assertEqual(len(legacy), 10)
                    good = {"revision": prior.revision, "confirm_apply": True}
                    for payload, origin, status in ((good, "https://outside.invalid", 403),
                        ({**good, "revision": prior.revision-1}, None, 409),
                        ({**good, "confirm_apply": False}, None, 400),
                        ({**good, "confirm_apply": "true"}, None, 422),
                        ({**good, "track": "bass"}, None, 422)):
                        self.assertEqual(call("POST", route, payload, origin=origin)[0], status)
                    self.assertEqual(store.load_project(pid).revision, prior.revision)

                    with patch.object(remix, "_plan", side_effect=AssertionError("legacy speculation used for opt-in")):
                        reply = apply()
                    wide, wide_owner, wide_dry, wide_wet = self.capture(store, pid)
                    prev, next_ = prior.render_manifests["audio"], wide.render_manifests["audio"]
                    self.assertEqual(reply["pocket_profile"], remix.WIDE_CHORD_POCKET_SIGNATURE)
                    self.assertEqual(wide.revision, prior.revision+1)
                    self.assertEqual(wide.blueprint.to_dict(), prior.blueprint.to_dict())
                    self.assertEqual(wide_owner.tracks, dry_owner.tracks)
                    self.assertEqual(wide_owner.clips, dry_owner.clips)
                    self.assertEqual(wide_dry, dry_bytes)
                    self.assertEqual(next_["dry_digest"], prev["dry_digest"])
                    self.assertEqual(next_["dry_generation"], prev["dry_generation"])
                    with store.stable_audio_snapshot(wide) as (_, audio):
                        with audio.directory((next_["generation_id"],)) as current:
                            self.assertNotIn("dry", current.names())
                    names = {n for n in prev["mix_signatures"] if prev["mix_signatures"][n] != next_["mix_signatures"][n]}
                    self.assertEqual(names, {"chords"})
                    self.assertEqual({n for n in legacy if legacy[n] != wide_wet[n]}, {"chords", "master"})
                    before, _ = sf.read(io.BytesIO(legacy["chords"]), dtype="float64", always_2d=True)
                    after, _ = sf.read(io.BytesIO(wide_wet["chords"]), dtype="float64", always_2d=True)
                    for freq in (1100, 3300):
                        self.assertLess(self.db(before, after, freq), -.22)
                    for freq in (400, 6500):
                        self.assertLess(abs(self.db(before, after, freq)), .24)
                    np.testing.assert_array_equal(after[:RATE//10], before[:RATE//10])
                    lead, _ = sf.read(io.BytesIO(wide_dry["vocal"]), dtype="float64", always_2d=True)
                    path = store.projects_dir/pid/"audio"/next_["generation_id"]/"master.wav"
                    reference_qa = run_audio_qa_gate(wide.blueprint, path, sample_rate=RATE, dry_vocal=lead,
                                                     engine_mode="symbolic_whitebox").to_dict()
                    self.assertEqual(reply["qa_report"]["gates"], reference_qa["gates"])
                    self.assertEqual(reply["qa_report"]["passed"], reference_qa["passed"])

                    legacy_plan = remix._plan
                    seen = []

                    def inspect(*args, **kwargs):
                        observed = legacy_plan(*args, **kwargs)
                        seen.append(observed)
                        return observed

                    with patch.object(remix, "_plan", side_effect=inspect):
                        fader(-7.25)
                    self.assertTrue(any(x is not None and x.accepted for x in seen))
                    warm, warm_index, warm_dry, warm_wet = self.capture(store, pid)
                    self.assertEqual(warm_wet, legacy_fader)
                    self.assertEqual(warm_index.tracks, dry_owner.tracks)
                    self.assertEqual(warm_dry, dry_bytes)
                    self.assertEqual(warm.render_manifests["audio"]["mix_signatures"], remix.mix_signatures(warm.blueprint))

                    apply()
                    with remix._fx_lock:
                        remix._fx.clear()
                    seen.clear()
                    with patch.object(remix, "_plan", side_effect=inspect):
                        ok("POST", api+"/render", RENDER)
                    self.assertEqual(seen, [None])
                    cold, cold_index, cold_dry, cold_wet = self.capture(store, pid)
                    self.assertEqual(cold_wet, legacy_fader)
                    self.assertEqual(cold_index.tracks, dry_owner.tracks)
                    self.assertEqual(cold_dry, dry_bytes)
                    self.assertEqual(cold.render_manifests["audio"]["mix_signatures"], warm.render_manifests["audio"]["mix_signatures"])

                    # Obtain the same owned receipt by exercising an unlocked
                    # tail. Even so, a different locked span blocks full-song mix.
                    locked = fixture()
                    locked.sections[0].locked = True
                    locked.sections.append(SectionSpec(id="open_tail", kind="Outro", label="Open tail",
                                                        bars=1, has_drum_fill=False))
                    locked_pid = store.create_project(locked).project_id
                    locked_api = "/api/projects/"+locked_pid
                    ok("POST", locked_api+"/render", RENDER)
                    plain, _, locked_raw, _ = self.capture(store, locked_pid)
                    reference, _ = sf.read(io.BytesIO(locked_raw["vocal"]), dtype="float64", always_2d=True)
                    a, b = live_recorder.window(plain.blueprint, "open_tail", RATE, len(reference))
                    query = urlencode(dict(revision=plain.revision, track="vocal", section="open_tail", gate=-80))
                    ok("POST", locked_api+"/takes?"+query, wav=live_recorder.wav(reference[a:b], RATE))
                    locked_before, locked_index, _, locked_wet = self.capture(store, locked_pid)
                    self.assertEqual(locked_index.version, OWNER_SCHEMA)
                    status, error = call("POST", locked_api+"/wide-vocal-pocket",
                                         {"revision": locked_before.revision, "confirm_apply": True})
                    self.assertEqual(status, 409)
                    self.assertIn("锁定", error["detail"])
                    retained, _, _, retained_wet = self.capture(store, locked_pid)
                    self.assertEqual(retained.revision, locked_before.revision)
                    self.assertEqual(retained_wet, locked_wet)


if __name__ == "__main__":
    unittest.main()
