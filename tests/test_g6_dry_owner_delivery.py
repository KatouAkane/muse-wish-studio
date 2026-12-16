"""Hosted G6 delivery uses real loopback HTTP, its existing CLI, and synthetic audio only."""

from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Thread
from time import monotonic
import unittest
from unittest.mock import patch
import zipfile

import soundfile as sf
import uvicorn

from backend.app import create_app
from backend.project_store import ProjectStore, render_commit_updates
from studio_core.audio_qa_gate import run_audio_qa_gate
from studio_core.export.export_suite import (
    build_render_credential, expected_stem_names_for_blueprint, export_project_bundle,
)
from studio_core.export.storyboard_grid import impacts
from studio_core.models import compute_blueprint_hash
from studio_core.safe_fs import safe_read_bytes, safe_write_bytes_atomic


RATE = 44100
ENGINE = "symbolic_whitebox"
CLI = Path(__file__).resolve().parents[1] / "studio_cli.py"
WISH = {"wish_text": "餐桌上的手风琴", "form_preset": "sketch_45s", "generate_variants": False,
        "time_sig": "6/8", "genre_pack_id": "indie_folk_ballad", "use_byok_playwright": False}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@contextmanager
def local_http(app):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        host, port = sock.getsockname()
        server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="critical", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        connection = HTTPConnection(host, port, timeout=120)
        try:
            expiry = monotonic() + 10
            while not server.started:
                if not thread.is_alive() or monotonic() >= expiry:
                    raise RuntimeError("Synthetic delivery server did not start")
                thread.join(.01)

            def request(method, path, payload=None, headers=None):
                fields = {"Content-Type": "application/json", **(headers or {})}
                connection.request(method, path, json.dumps(payload).encode() if payload is not None else None, fields)
                resp = connection.getresponse()
                return resp.status, dict(resp.getheaders()), resp.read()

            yield request
        finally:
            connection.close()
            server.should_exit = True
            thread.join(15)
            if thread.is_alive():
                raise RuntimeError("Synthetic delivery server did not stop")


class DryOwnerDeliveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.projects = self.root / "projects"
        self.models = self.root / "models"
        self.models.mkdir()
        owner = patch.dict(os.environ, {
            "MUSEWISH_DATA_ROOT": str(self.root), "MUSEWISH_PROJECTS_DIR": str(self.projects),
            "MUSEWISH_MODELS_DIR": str(self.models), "MUSEWISH_CONTROL_DIR": str(self.root / "control"),
            "MUSEWISH_LOCAL_GPU_URL": "http://127.0.0.1:19999",
        })
        owner.start()
        self.addCleanup(owner.stop)
        self.store = ProjectStore(self.projects)
        self.app = create_app(projects_dir=self.projects, local_gpu_url="http://127.0.0.1:19999")

    def _json(self, request, method, path, body, status=200):
        got, _, raw = request(method, path, body)
        self.assertEqual(got, status)
        return json.loads(raw)

    def _legacy(self, request):
        creation = self._json(request, "POST", "/api/wish", WISH)
        pid = creation["project"]["project_id"]
        api = "/api/projects/" + pid
        result = self._json(request, "POST", api + "/render",
                            {"engine_mode": ENGINE, "sample_rate": RATE, "run_qa": True,
                             "prefer_edge_tts": False})
        self.assertTrue(result["qa_report"]["passed"])
        return self.store.load_project(pid), api

    def _owned(self, original):
        old = original.render_manifests["audio"]
        folder = self.projects / original.project_id
        wet = folder / old["generation_dir"]
        dry = folder / "audio" / old["dry_generation"]
        prior = json.loads(safe_read_bytes(dry, "dry/index.json", max_bytes=1 << 20))
        vocal = safe_read_bytes(dry, "dry/vocal.wav", max_bytes=256 << 20)
        with self.store.prepared_stage(original, "audio") as stage:
            gen = stage.generation
            paths = ["master.wav", *(f"stems/{n}.wav" for n in expected_stem_names_for_blueprint(original.blueprint))]
            for path in paths:
                safe_write_bytes_atomic(stage.path, path, safe_read_bytes(wet, path))
            owners = dict.fromkeys(prior["files"], old["dry_generation"])
            owners["vocal"] = gen
            index = {**prior, "owner_schema": 1, "track_owners": owners, "take_owners": {}}
            raw = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
            safe_write_bytes_atomic(stage.path, "dry/index.json", raw)
            safe_write_bytes_atomic(stage.path, "dry/vocal.wav", vocal)
            cred = build_render_credential(original.blueprint, stage.path, engine_mode=ENGINE,
                                           sample_rate=RATE, generation_id=gen,
                                           active_variant=original.active_variant)
            cred.update(generation_dir="audio/" + gen, dry_generation=gen, dry_owner_schema=1,
                        dry_digest=sha(raw), dry_key=old["dry_key"], source_revision=original.revision,
                        performance=True)
            updates = render_commit_updates(
                {"stem_wavs": {n: "fixture" for n in cred["stems"]}},
                cred, "audio/" + gen, ENGINE, None,
            )
            updates["dry_owner_edit"] = {"track": "vocal", "source_revision": original.revision,
                                          "source_generation": old["generation_id"],
                                          "prior_index_sha256": old["dry_digest"]}
            current = self.store.commit_artifacts(original, expected_blueprint_hash=compute_blueprint_hash(
                original.blueprint), stage=stage, updates=updates)
        return current, dry, vocal

    def _cli(self, project):
        args = [sys.executable, "-B", str(CLI), "qa", project.project_id,
                "--projects-dir", str(self.projects), "--sample-rate", str(RATE), "--no-render", "--export", "--json"]
        return subprocess.run(args, cwd=self.root, capture_output=True, timeout=100)

    def _check_public_outputs(self, project, outcome, gates, peaks, audio):
        self.assertEqual(outcome["qa_report"]["gates"], gates)
        self.assertTrue(outcome["release_qualified"])
        export = self.projects / project.project_id / project.render_manifests["export"]["generation_dir"]
        self.assertEqual(sha(safe_read_bytes(export, "master.wav")), audio["master"]["sha256"])
        for name, record in audio["stems"].items():
            self.assertEqual(sha(safe_read_bytes(export, f"stems/{name}.wav")), record["sha256"])
        grid = json.loads(safe_read_bytes(export, "beat_grid_storyboard.json"))
        self.assertEqual((grid["time_sig"], grid["impact_peaks_ms"]), ("6/8", peaks))
        archive_path = Path(outcome["bundle_zip"])
        self.assertEqual(archive_path.parent, export)
        with zipfile.ZipFile(archive_path) as archive:
            names = set(archive.namelist())
            self.assertIn("master.wav", names)
            self.assertIn("beat_grid_storyboard.json", names)
            self.assertFalse(any("/dry/" in "/" + name or "index.json" in name for name in names))
            for name in ("beat_grid_storyboard.json", "render_manifest.json", "qa_report.json"):
                if name in names:
                    self.assertNotRegex(archive.read(name).decode(), r'"(?:track_owners|take_owners|dry_owner_schema)"')
        self.assertFalse((export / "dry").exists())

    def test_http_and_cli_release_use_pinned_dry_qa_and_peaks_without_private_metadata(self):
        with local_http(self.app) as request:
            original, api = self._legacy(request)
            current, earlier, voice = self._owned(original)
            manifest = current.render_manifests["audio"]
            folder = self.projects / current.project_id / manifest["generation_dir"]
            dry, sr = sf.read(io.BytesIO(voice), dtype="float64", always_2d=True)
            self.assertEqual(sr, RATE)
            reference = run_audio_qa_gate(current.blueprint, folder / "master.wav", sample_rate=RATE,
                                          engine_mode=ENGINE, dry_vocal=dry)
            self.assertTrue(reference.passed)
            peaks = sorted({p for n in ("drums", "bass") for p in impacts(
                safe_read_bytes(earlier, f"dry/{n}.wav", max_bytes=256 << 20))})
            self.assertTrue(peaks)
            result = self._json(request, "POST", api + "/export", {"sample_rate": RATE, "create_zip": True})
            self._check_public_outputs(self.store.load_project(current.project_id), result["export_result"],
                                       reference.gates, peaks, manifest)
            command = self._cli(current)
            self.assertEqual(command.returncode, 0, command.stderr.decode(errors="replace")[-400:])
            payload = json.loads(command.stdout)
            self._check_public_outputs(self.store.load_project(current.project_id), payload["export_result"],
                                       reference.gates, peaks, manifest)

    def test_legacy_index_ranges_and_wet_ranges_remain_and_private_v1_index_is_hidden(self):
        with local_http(self.app) as request:
            original, api = self._legacy(request)
            legacy = original.render_manifests["audio"]
            legacy_rel = legacy["generation_dir"] + "/dry/index.json"
            legacy_raw = safe_read_bytes(self.projects / original.project_id, legacy_rel)
            status, headers, raw = request("GET", api + "/files/" + legacy_rel, headers={"Range": "bytes=0-12"})
            self.assertEqual((status, raw), (206, legacy_raw[:13]))
            self.assertEqual(headers.get("content-range") or headers.get("Content-Range"), f"bytes 0-12/{len(legacy_raw)}")
            result = self._json(request, "POST", api + "/export", {"sample_rate": RATE, "create_zip": False})
            self.assertTrue(result["export_result"]["reused_verified_audio"])
            original = self.store.load_project(original.project_id)
            current, _, _ = self._owned(original)
            active = current.render_manifests["audio"]
            path = api + "/files/" + active["generation_dir"]
            self.assertEqual(request("GET", path + "/dry/index.json")[0], 404)
            self.assertEqual(request("GET", path + "/dry/index.json", headers={"Range": "bytes=0-12"})[0], 404)
            self.assertEqual(request("GET", api + "/files/" + legacy_rel)[0], 404)
            status, _, raw = request("GET", path + "/master.wav", headers={"Range": "bytes=0-12"})
            self.assertEqual((status, raw), (206, safe_read_bytes(
                self.projects / current.project_id, active["generation_dir"] + "/master.wav")[:13]))

    def test_corrupted_borrowed_dry_refuses_http_and_cli_without_fallback_publication(self):
        with local_http(self.app) as request:
            original, api = self._legacy(request)
            current, earlier, voice = self._owned(original)
            manifest = current.render_manifests["audio"]
            missing_proof = self.root / "no-release-proof"
            with self.assertRaisesRegex(ValueError, "requires its exact pinned dry source"):
                export_project_bundle(
                    current.blueprint, missing_proof,
                    source_audio_dir=self.projects / current.project_id / manifest["generation_dir"],
                    source_render_credential=manifest, sample_rate=RATE)
            self.assertFalse(missing_proof.exists())
            safe_write_bytes_atomic(earlier, "dry/drums.wav", voice)
            self.assertEqual(request("POST", api + "/export", {"sample_rate": RATE, "create_zip": True})[0], 409)
            command = self._cli(current)
            self.assertEqual(command.returncode, 3)
            latest = self.store.load_project(current.project_id)
            self.assertEqual(latest.revision, current.revision)
            self.assertEqual(latest.render_manifests, current.render_manifests)


if __name__ == "__main__":
    unittest.main()
