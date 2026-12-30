"""Guarded loopback Harmony from a physical synthetic retained section take."""
from collections import OrderedDict
from contextlib import contextmanager
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import numpy as np
import soundfile as sf
import uvicorn

from backend import app as backend_app
from studio_core.audio import live_recorder, remix
from studio_core.audio_qa_gate import run_audio_qa_gate
from studio_core.dry_ownership import OWNER_SCHEMA, read_owned_take
from studio_core.models import SectionSpec
from tests import test_g6_wide_pocket_activation as physical
from tests.test_g6_local_harmony import RATE, FRAMES, TARGET_F0, TARGET_MIDI, cents, f0_fft, formants_lpc, source_vowel


START = RATE
END = START + FRAMES
RENDER = {**physical.RENDER, "prefer_edge_tts": False}


def blueprint(*, locked_outside=False):
    bp = physical.fixture()
    bp.title = "Retained single Harmony note synthetic fixture"
    section = bp.sections[0]
    section.bars = 2
    section.chords = section.chords[:2]
    section.melody_notes = [dict(beat=2., duration=3., pitch=47, velocity=79)]
    section.track_notes["harmony"] = [dict(beat=2., duration=3., pitch=TARGET_MIDI, velocity=74)]
    bp.sections.append(SectionSpec(id="outside", kind="Outro", label="Other scored note",
                                   bars=1, locked=locked_outside, has_drum_fill=False,
                                   track_notes={"harmony": [dict(beat=.5, duration=1.5, pitch=59, velocity=74)]}))
    return bp


def pcm(raw, dtype="float32"):
    samples, rate = sf.read(io.BytesIO(raw), dtype=dtype, always_2d=True)
    if rate != RATE:
        raise AssertionError("Fixture rate changed")
    return samples


@contextmanager
def mounted_site(app):
    """Bind one throwaway loopback listener; return the real native frontend origin."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        conn = HTTPConnection(*listener.getsockname(), timeout=100)
        try:
            limit = monotonic()+12
            while not server.started:
                if not worker.is_alive() or monotonic() >= limit:
                    raise RuntimeError("Synthetic native app failed to open")
                worker.join(.01)
            def call(method, path, payload=None, *, wav=None, origin=None, with_headers=False):
                mime = "audio/wav" if wav is not None else "application/json"
                raw = wav if wav is not None else json.dumps(payload).encode() if payload is not None else None
                headers = {"Content-Type": mime}
                if origin is not None:
                    headers["Origin"] = origin
                conn.request(method, path, raw, headers)
                reply = conn.getresponse()
                out = reply.status, json.loads(reply.read())
                return (*out, {name.lower(): value for name, value in reply.getheaders()}) if with_headers else out
            yield origin, call
        finally:
            conn.close()
            server.should_exit = True
            worker.join(16)
            if worker.is_alive():
                raise RuntimeError("Synthetic native app failed to shut down")


class RetainedHarmonyActivationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        (self.root/"models").mkdir()
        env = {"MUSEWISH_DATA_ROOT": str(self.root), "MUSEWISH_MODELS_DIR": str(self.root/"models"),
               "MUSEWISH_PROJECTS_DIR": str(self.root/"projects"), "MUSEWISH_CONTROL_DIR": str(self.root/"control"),
               "MUSEWISH_LOCAL_GPU_URL": "http://127.0.0.1:19999"}
        self.enterContext(patch.dict(os.environ, env))
        self.enterContext(patch.object(remix, "_fx", OrderedDict()))
        self.app = backend_app.create_app(packs_dir=physical.SOURCE/"packs", local_gpu_url=env["MUSEWISH_LOCAL_GPU_URL"])
        self.store = self.app.state.store
        self.origin, self.call = self.enterContext(mounted_site(self.app))

    def ok(self, method, path, payload=None, **kwargs):
        status, reply = self.call(method, path, payload, **kwargs)
        self.assertEqual(status, 200, reply)
        return reply

    def capture(self, pid):
        return physical.WidePocketActivationTest.capture(self, self.store, pid)

    def record(self, pid, api, wave, track="vocal", section="tone"):
        query = urlencode(dict(revision=self.store.load_project(pid).revision, track=track, section=section, gate=-80))
        self.ok("POST", api+"/takes?"+query, wav=live_recorder.wav(wave, RATE))

    def seed(self, *, locked_outside=False):
        pid = self.store.create_project(blueprint(locked_outside=locked_outside)).project_id
        api = "/api/projects/"+pid
        self.ok("POST", api+"/render", RENDER)
        wave = np.zeros((3*RATE, 2), dtype=np.float32)
        wave[START:END] = source_vowel()
        self.record(pid, api, wave)
        prior, dry_index, dry, wet = self.capture(pid)
        self.assertEqual(dry_index.version, OWNER_SCHEMA)
        digest, = dry_index.mutable_metadata()["takes"]["vocal:tone"]
        q = {"revision": prior.revision, "confirm_apply": True, "section_id": "tone", "take_sha256": digest}
        return pid, api, wave, q, (prior, dry_index, dry, wet)

    def denied(self, pid, route, q, status=409, **kwargs):
        before = self.store.load_project(pid)
        code, response = self.call("POST", route, q, **kwargs)
        self.assertEqual(code, status, response)
        after = self.store.load_project(pid)
        self.assertEqual(after.revision, before.revision)
        self.assertEqual(after.render_manifests, before.render_manifests)
        self.assertEqual(after.artifacts, before.artifacts)

    def test_http_harmony_retained_formants_exact_dry_outside_and_other_wet(self):
        pid, api, wave, q, (prior, previous, dry_before, wet_before) = self.seed()
        route = api+"/retained-harmony"
        with self.store.stable_audio_snapshot(prior) as (_, audio):
            take = read_owned_take(audio, previous, q["take_sha256"])
        self.assertEqual(pcm(take).shape, wave.shape)
        source = pcm(take)[START:END, 0]
        self.assertLess(cents(f0_fft(source), 125.), 15.)
        reference = formants_lpc(source)

        reply = self.ok("POST", route, q)
        self.assertEqual(reply["harmony_profile"], "retained-single-note/1")
        current, active, dry_after, wet_after = self.capture(pid)
        self.assertEqual(current.revision, prior.revision+1)
        self.assertEqual(current.blueprint.to_dict(), prior.blueprint.to_dict())
        self.assertEqual(current.active_variant, prior.active_variant)
        self.assertEqual(set(active.tracks), set(previous.tracks))
        self.assertEqual(active.clips, previous.clips)
        self.assertEqual(active.mutable_metadata()["takes"], previous.mutable_metadata()["takes"])
        self.assertEqual(active.tracks["harmony"].owner, active.generation)
        self.assertNotEqual(active.tracks["harmony"], previous.tracks["harmony"])
        for name in set(active.tracks)-{"harmony"}:
            self.assertEqual(active.tracks[name], previous.tracks[name])
            self.assertEqual(dry_after[name], dry_before[name])
            self.assertEqual(wet_after[name], wet_before[name])
        self.assertNotEqual(wet_after["master"], wet_before["master"])
        self.assertNotEqual(wet_after["harmony"], wet_before["harmony"])
        with self.store.stable_audio_snapshot(current) as (_, audio):
            self.assertEqual(read_owned_take(audio, active, q["take_sha256"]), take)
        result = pcm(dry_after["harmony"])
        original = pcm(dry_before["harmony"])
        self.assertEqual(original[:START].tobytes(), result[:START].tobytes())
        self.assertEqual(original[END:].tobytes(), result[END:].tobytes())
        for observed in (result[START:END, 0], pcm(wet_after["harmony"])[START:END, 0]):
            self.assertLess(cents(f0_fft(observed), TARGET_F0), 15.)
            measured = formants_lpc(observed)
            self.assertTrue(np.all(np.abs(measured-reference)/reference <= .10), (reference, measured))
        self.assertGreater(float(np.sqrt(np.mean(pcm(wet_after["harmony"])[START:END]**2))), .008)

        manifest = current.render_manifests["audio"]
        master = self.store.projects_dir/pid/"audio"/manifest["generation_id"]/"master.wav"
        independent = run_audio_qa_gate(current.blueprint, master, sample_rate=RATE,
                                        dry_vocal=pcm(dry_before["vocal"], "float64"),
                                        engine_mode="symbolic_whitebox").to_dict()
        self.assertEqual(reply["qa_report"]["gates"], independent["gates"])
        self.assertEqual(reply["qa_report"]["passed"], independent["passed"])
        current_q = {**q, "revision": current.revision}
        self.denied(pid, route, current_q)  # same owned input and fixed anchors are a true no-op

        self.ok("POST", api+"/wide-vocal-pocket", {"revision": current.revision, "confirm_apply": True})
        wide, _, _, wide_wet = self.capture(pid)
        self.denied(pid, route, {**q, "revision": wide.revision})
        self.assertEqual(self.capture(pid)[3], wide_wet)
        self.ok("POST", api+"/render", RENDER)
        self.record(pid, api, wave, track="harmony")
        authored, authored_index, _, authored_wet = self.capture(pid)
        self.assertIn("harmony:tone", authored_index.mutable_metadata()["takes"])
        self.denied(pid, route, {**q, "revision": authored.revision})
        self.assertEqual(self.capture(pid)[3], authored_wet)

    def test_confirmation_digest_lock_and_physical_stage_fail_without_publication(self):
        pid, api, _, q, (prior, previous, _, wet) = self.seed()
        route = api+"/retained-harmony"
        for modified, status, options in (
            (q, 403, {"origin": "https://outside.invalid"}),
            ({**q, "confirm_apply": False}, 400, {}),
            ({**q, "confirm_apply": "true"}, 422, {}),
            ({**q, "revision": str(q["revision"])}, 422, {}),
            ({**q, "revision": q["revision"]-1}, 409, {}),
            ({k:v for k,v in q.items() if k!="take_sha256"}, 422, {}),
            ({**q, "take_sha256": "0"*64}, 409, {}),
            ({**q, "section_id": "outside"}, 409, {}),
            ({**q, "pitch": TARGET_MIDI}, 422, {}),
            ({**q, "extra": "x"*1024}, 413, {}),
        ):
            self.denied(pid, route, modified, status, **options)

        # Corrupt only the disposable synthetic take, not the current score/index.
        leaf = previous.clips[q["take_sha256"]]
        synthetic_file = self.store.projects_dir/pid/"audio"/leaf.owner/"dry"/leaf.filename
        original = synthetic_file.read_bytes()
        try:
            synthetic_file.write_bytes(original[:-1]+bytes([original[-1]^1]))
            self.denied(pid, route, q)
        finally:
            synthetic_file.write_bytes(original)

        # Independently exercise the last gate on a real rendered stage. Alter
        # only the staged receipt presented to the publisher, never active audio.
        build = backend_app.build_render_credential
        def changed_lead(**kwargs):
            observed = build(**kwargs)
            observed["stems"]["vocal"]["sha256"] = "0"*64
            return observed
        with patch.object(backend_app, "build_render_credential", side_effect=changed_lead) as inspected:
            self.denied(pid, route, q)
            self.assertEqual(inspected.call_count, 1)
        self.assertEqual(self.capture(pid)[3], wet)
        self.assertEqual(self.store.load_project(pid).revision, prior.revision)

        locked_pid, locked_api, _, locked_q, (locked, _, _, locked_wet) = self.seed(locked_outside=True)
        self.assertTrue(locked.blueprint.sections[1].locked)
        self.denied(locked_pid, locked_api+"/retained-harmony", locked_q)
        self.assertEqual(self.capture(locked_pid)[3], locked_wet)


    def test_harmony_context_scope_privacy_and_three_candidate_cap(self):
        pid, api, wave, q, _ = self.seed()
        for scale in (.98, .97, .96):
            self.record(pid, api, wave*scale)
        project, index, _, wet = self.capture(pid)
        row = index.mutable_metadata()["takes"]["vocal:tone"]
        self.assertEqual(len(row), 3)
        path = api+"/retained-harmony-context"
        query = urlencode(dict(revision=project.revision, section_id="tone"))
        status, payload, headers = self.call("GET", path+"?"+query, with_headers=True)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("cache-control"), "no-store")
        expected_context = {"revision": project.revision, "section_id": "tone",
                                   "generation_id": project.render_manifests["audio"]["generation_id"],
                                   "note_midi": TARGET_MIDI, "takes": [
                                       {"ordinal": i, "take_sha256": digest}
                                       for i, digest in enumerate(row, 1)]}
        self.assertTrue(payload == expected_context, "Scoped context differs from the exact retained rows")
        out = urlencode(dict(revision=project.revision, section_id="outside"))
        self.assertEqual(self.call("GET", path+"?"+out)[1]["takes"], [])
        stale = urlencode(dict(revision=q["revision"], section_id="tone"))
        for query_text, expected, kwargs in (
            (query, 403, {"origin": "https://outside.invalid"}),
            (stale, 409, {}),
            (query+"&revision=1", 422, {}),
            (query+"&track=chords", 422, {}),
            ("revision=1&section_id=..%2Fprivate", 422, {}),
        ):
            status, body = self.call("GET", path+"?"+query_text, **kwargs)
            self.assertEqual(status, expected, body)
            self.assertNotIn("takes", body)
        after, _, _, after_wet = self.capture(pid)
        self.assertEqual(after.revision, project.revision)
        self.assertEqual(after_wet, wet)

    def test_mounted_chromium_explicit_confirm_and_actual_local_vocal_edits(self):
        node = shutil.which("node")
        chrome = next((exe for name in ("google-chrome", "chromium", "chromium-browser", "msedge")
                       if (exe := shutil.which(name))), None)
        if not (node and chrome):
            self.skipTest("Node/Chromium unavailable; no mounted local-vocal proof here")
        pid, _, _, _, (prior, owned_before, dry_before, wet_before) = self.seed()
        script = physical.SOURCE/"tests/g6_local_harmony_chromium.cjs"
        result = subprocess.run([node, str(script), chrome, self.origin, pid, str(prior.revision)],
                                cwd=self.root, encoding="utf-8", capture_output=True, timeout=100, check=False)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertIn("G6_LOCAL_VOCAL_BROWSER_PASS", result.stdout)
        after, owner, dry, wet = self.capture(pid)
        self.assertEqual(after.revision, prior.revision+2)
        self.assertEqual(after.blueprint.to_dict(), prior.blueprint.to_dict())
        self.assertEqual(owned_before.clips, owner.clips)
        self.assertEqual({k for k in wet if wet[k]!=wet_before[k]}, {"harmony", "chords", "master"})
        self.assertEqual({k for k in dry if dry[k]!=dry_before[k]}, {"harmony"})
        self.assertEqual(pcm(dry["harmony"])[:START].tobytes(), pcm(dry_before["harmony"])[:START].tobytes())
        self.assertEqual(pcm(dry["harmony"])[END:].tobytes(), pcm(dry_before["harmony"])[END:].tobytes())


if __name__ == "__main__":
    unittest.main()
