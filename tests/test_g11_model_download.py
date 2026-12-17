"""Synthetic offline evidence for fixed-source model download and its local controls."""

from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import stat
import subprocess
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from backend.app import create_app
from studio_core import model_download as service
from studio_core import model_download_transport as net


ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = b"synthetic model body: not a real weight"
DIGEST = sha256(PAYLOAD).hexdigest()
ARTIFACT = service.Artifact(len(PAYLOAD), DIGEST)
TAG = '"same-source-public-validator"'
RESOURCE = "a" * 64
ENDPOINT = "/api/engines/models"
ORIGIN = {"origin": "http://testserver", "sec-fetch-site": "same-origin"}


def headers(status=200, offset=0, etag=TAG, resource=RESOURCE):
    fields = [("Content-Length", str(len(PAYLOAD) - offset)), ("ETag", etag),
              ("Content-Type", "application/octet-stream")]
    if status == 206:
        fields.append(("Content-Range", f"bytes {offset}-{len(PAYLOAD) - 1}/{len(PAYLOAD)}"))
    return ("headers", (status, tuple(fields), resource))


class Scripted:
    def __init__(self, scripts):
        self.scripts, self.calls, self.streams = iter(scripts), [], []

    def __call__(self, source, offset, tag, resource, *, clock):
        if self.streams and not self.streams[-1].closed:
            raise AssertionError("previous source connection still open")
        self.calls.append((source.key, offset, tag, resource))
        stream = ScriptedWire(next(self.scripts))
        self.streams.append(stream)
        return stream


class ScriptedWire:
    alive = False

    def __init__(self, events):
        self.events, self.allowed, self.closed = iter(events), False, False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True

    def accept_body(self):
        self.allowed = True

    def made_progress(self):
        pass

    def receive(self, stop, deadline):
        if stop():
            raise net.TransferCancelled("cancelled")
        event = next(self.events)
        if isinstance(event, Exception):
            raise event
        if event[0] in {"data", "eof"} and not self.allowed:
            raise AssertionError("worker read unapproved body")
        return event


class ModelDownloadTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        base = self.root / ".phase2_models" / "ACE-Step"
        (base / ".git").mkdir(parents=True)
        self.final = base / "checkpoints" / "vae" / ARTIFACT.final

    def run_job(self, manager):
        self.assertTrue(manager.start())
        manager._job.join(15)
        self.assertFalse(manager._job.is_alive(), "synthetic model job failed to stop")
        return manager.snapshot()

    def test_catalog_pins_and_exact_authorities(self):
        lock = json.loads((ROOT / "scripts" / "phase2_lock.json").read_text(encoding="utf-8"))
        ace = lock["pinned_repositories"]["ACE-Step"]
        self.assertEqual(ace["weights_sha256"][net.WEIGHT], net.DIGEST)
        self.assertEqual(ace["weight_source"]["revision"], net.HF_REV)
        self.assertEqual(ace["weight_source"]["modelscope_revision"], net.MS_REV)
        self.assertEqual(ace["weight_source"]["license"], "mit")
        self.assertEqual(net.SIZE, 337431388)
        ms, hf = net.SOURCES
        self.assertEqual(net.target(ms, ms.url).hostname, "modelscope.cn")
        a = net.target(hf, "https://cdn-lfs-us-1.hf.co/object?lease=one")
        b = net.target(hf, "https://cdn-lfs-us-1.hf.co/object?lease=two")
        self.assertEqual(net.resource_key(a), net.resource_key(b))
        for url in ("https://example.test/object", "https://s3.us-east-1.amazonaws.com/object",
                    "http://cdn-lfs-us-1.hf.co/object", "https://cdn-lfs-us-1.hf.co:8443/object"):
            with self.assertRaises(net.TransferError):
                net.target(hf, url)
        self.assertFalse(net.public_ip("127.0.0.1"))
        self.assertFalse(net.public_ip("::ffff:10.0.0.2"))
        absent = self.root / "missing-data-root"
        never = Scripted([])
        result = self.run_job(service.ModelDownload(absent, artifact=ARTIFACT, wire=never))
        self.assertEqual(result["state"], "failed")
        self.assertFalse(absent.exists())
        empty = self.root / "existing-no-model"
        empty.mkdir()
        result = self.run_job(service.ModelDownload(empty, artifact=ARTIFACT, wire=never))
        self.assertEqual(result["reason"], "ace_step_not_initialized")
        self.assertFalse((empty / ".phase2_models").exists())
        self.assertFalse(never.calls)

    def test_idle_deadline_is_source_specific_and_closes_before_fallback(self):
        for source, limit in zip(net.SOURCES, (15, 25)):
            now = [100.0]
            wire = net.Wire(source, 0, None, None, clock=lambda: now[0])
            wire._messages.put(("headers", ()))
            now[0] += limit - .01
            self.assertEqual(wire.receive(lambda: False, 1000)[0], "headers")
            wire._messages.put(("data", b"progress"))
            self.assertEqual(wire.receive(lambda: False, 1000)[0], "data")
            wire.made_progress()
            now[0] += limit + .001
            with self.assertRaisesRegex(net.TransferError, "stalled"):
                wire.receive(lambda: False, 1000)
            with self.assertRaises(net.TransferCancelled):
                wire.receive(lambda: True, 1000)
        first = [headers(), ("data", PAYLOAD[:7]), net.TransferError("stalled")]
        second = [headers(), ("data", PAYLOAD), ("eof", None)]
        fake = Scripted([first, second])
        state = self.run_job(service.ModelDownload(self.root, artifact=ARTIFACT, wire=fake))
        self.assertEqual(state["state"], "verified")
        self.assertEqual(fake.calls, [("modelscope", 0, None, None), ("huggingface", 0, None, None)])
        self.assertTrue(all(stream.closed for stream in fake.streams))
        self.assertEqual(self.final.read_bytes(), PAYLOAD)
        owned = self.root / ".phase2_models" / ".musewish-parts"
        self.assertEqual(list(owned.glob("**/payload.part")), [])
        self.assertEqual(list(owned.glob("**/state.json")), [])
        if os.name != "nt":
            for stage in (owned, owned / net.MODEL_ID, *(owned / net.MODEL_ID / src.key for src in net.SOURCES)):
                self.assertEqual(stat.S_IMODE(stage.stat().st_mode), 0o700)
                self.assertEqual(stage.stat().st_uid, os.geteuid())

    def test_existing_unsafe_stage_is_refused_without_mutation_or_network(self):
        loose = self.root / ".phase2_models" / ".musewish-parts"
        loose.mkdir()
        sentinel = loose / "do-not-touch"
        sentinel.write_bytes(b"synthetic existing content")
        never = Scripted([])
        if os.name == "nt":
            # The POSIX mode check is inapplicable. The Windows path still uses
            # the directory handle to reject a non-directory staging leaf.
            (loose / net.MODEL_ID).write_bytes(b"not a staging directory")
            expected = "local_storage_error"
        else:
            loose.chmod(0o755)
            expected = "unsafe_stage_permissions"
        result = self.run_job(service.ModelDownload(self.root, artifact=ARTIFACT, wire=never))
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["reason"], expected)
        self.assertEqual(sentinel.read_bytes(), b"synthetic existing content")
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(loose.stat().st_mode), 0o755)
            self.assertFalse((loose / net.MODEL_ID).exists())
        self.assertFalse(never.calls)
        self.assertFalse(self.final.exists())

    def test_verified_local_offset_is_resumed_only_by_same_source(self):
        fake = Scripted([
            [headers(), ("data", PAYLOAD[:9]), net.TransferError("stalled")],
            [net.TransferError("unreachable")],
            [headers(206, 9), ("data", PAYLOAD[9:]), ("eof", None)],
        ])
        manager = service.ModelDownload(self.root, artifact=ARTIFACT, wire=fake)
        result = self.run_job(manager)
        self.assertEqual(result["state"], "failed")
        self.assertFalse(self.final.exists())
        result = self.run_job(manager)
        self.assertEqual(result["state"], "verified")
        self.assertTrue(result["resumed"])
        self.assertEqual(fake.calls[-1], ("modelscope", 9, TAG, RESOURCE))
        self.assertEqual(self.final.read_bytes(), PAYLOAD)

    def test_wrong_range_does_not_read_or_append_and_restarts_from_zero(self):
        fake = Scripted([
            [headers(), ("data", PAYLOAD[:9]), net.TransferError("stalled")],
            [net.TransferError("unreachable")],
            [headers(206, 10)],
            [headers(), ("data", PAYLOAD), ("eof", None)],
        ])
        manager = service.ModelDownload(self.root, artifact=ARTIFACT, wire=fake)
        self.assertEqual(self.run_job(manager)["state"], "failed")
        self.assertEqual(self.run_job(manager)["state"], "verified")
        self.assertFalse(fake.streams[2].allowed)
        self.assertEqual(fake.calls[2:], [("modelscope", 9, TAG, RESOURCE), ("modelscope", 0, None, None)])
        self.assertEqual(self.final.read_bytes(), PAYLOAD)

    def test_wrong_206_then_validatorless_disconnect_leaves_no_publish_or_stale_checkpoint(self):
        fake = Scripted([
            [headers(), ("data", PAYLOAD[:9]), net.TransferError("stalled")],
            [net.TransferError("unreachable")],
            [headers(206, 10)],
            [headers(etag='W/"weak"'), ("data", PAYLOAD[:12]), net.TransferError("stalled")],
            [net.TransferError("unreachable")],
        ])
        manager = service.ModelDownload(self.root, artifact=ARTIFACT, wire=fake)
        self.assertEqual(self.run_job(manager)["state"], "failed")
        stage = self.root / ".phase2_models" / ".musewish-parts" / net.MODEL_ID / "modelscope"
        self.assertTrue((stage / "state.json").is_file())
        self.assertEqual(self.run_job(manager)["state"], "failed")
        self.assertEqual(fake.calls[2:], [("modelscope", 9, TAG, RESOURCE), ("modelscope", 0, None, None),
                                          ("huggingface", 0, None, None)])
        self.assertFalse(fake.streams[2].allowed)
        self.assertFalse(self.final.exists())
        self.assertFalse((stage / "state.json").exists())
        self.assertEqual((stage / "payload.part").stat().st_size, 0)

    def test_bad_digest_never_publishes_and_existing_file_is_not_replaced(self):
        bad = PAYLOAD[:-1] + b"x"
        fake = Scripted([[headers(), ("data", bad), ("eof", None)]])
        manager = service.ModelDownload(self.root, artifact=ARTIFACT, wire=fake)
        self.assertEqual(self.run_job(manager)["reason"], "digest_mismatch")
        self.assertFalse(self.final.exists())
        self.final.write_bytes(b"keep this file")
        self.assertEqual(self.run_job(manager)["reason"], "existing_file_conflict")
        self.assertEqual(self.final.read_bytes(), b"keep this file")
        self.assertEqual(len(fake.calls), 1)

    def test_http_controls_are_explicit_bounded_and_same_origin(self):
        dummy = Mock()
        dummy.snapshot.return_value = {"state": "idle"}
        with patch.object(service, "ModelDownload", return_value=dummy):
            app = create_app(workspace_root=self.root, projects_dir=self.root / "projects", packs_dir=ROOT / "packs")
        post = f"{ENDPOINT}/{net.MODEL_ID}/start"
        with TestClient(app) as client:
            self.assertEqual(client.get(ENDPOINT).json(), {"state": "idle"})
            dummy.start.assert_not_called()
            for h in ({}, {**ORIGIN, "origin": "https://example.test"}, {**ORIGIN, "sec-fetch-site": "cross-site"}):
                self.assertEqual(client.post(post, headers=h, json={"confirmed": True}).status_code, 403)
            self.assertEqual(client.post(post, headers=ORIGIN, json={"confirmed": 1}).status_code, 400)
            self.assertEqual(client.post(post, headers=ORIGIN, json={"confirmed": True, "a": "b" * 180}).status_code, 413)
            self.assertEqual(client.post(ENDPOINT + "/unknown/start", headers=ORIGIN,
                                         json={"confirmed": True}).status_code, 404)
            dummy.start.assert_not_called()
            self.assertEqual(client.post(post, headers=ORIGIN, json={"confirmed": True}).status_code, 202)
            dummy.start.assert_called_once()
            self.assertEqual(client.post(f"{ENDPOINT}/{net.MODEL_ID}/cancel", headers=ORIGIN,
                                         json={"confirmed": True}).status_code, 202)
            dummy.cancel.assert_called_once()

    def test_browser_mount_never_starts_download(self):
        js = """
const assert=require('node:assert/strict');
const elements=Object.fromEntries(['modal-engine','mw-model-start','mw-model-cancel','mw-model-status',
  'mw-model-progress','mw-model-bytes'].map(id=>[id,{open:false,events:{},addEventListener(k,f){this.events[k]=f}}]));
const calls=[],events={};global.window={addEventListener(k,f){events[k]=f;}};
global.document={addEventListener(k,f){events[k]=f;},getElementById:id=>elements[id]};
global.fetch=async (url,init)=>{calls.push([url,init?.method??'GET']);return {ok:true,
  json:async()=>({state:init?.method?'running':'idle',bytes:0,size:337431388,source:'modelscope'})};};
global.setTimeout=()=>0;global.clearTimeout=()=>{};
require('./frontend/model_manager.js');events.DOMContentLoaded();
const panel=elements['modal-engine'];assert.deepEqual(calls,[]);
(async()=>{
  panel.open=true;panel.events.toggle();await new Promise(r=>setImmediate(r));
  assert.deepEqual(calls,[['/api/engines/models','GET']]);
  await elements['mw-model-start'].events.click();
  assert.deepEqual(calls.at(-1),['/api/engines/models/ace-step-vae/start','POST']);
  panel.open=false;panel.events.toggle();
  assert.deepEqual(calls.at(-1),['/api/engines/models/ace-step-vae/cancel','POST']);
})().catch(err=>{console.error(err);process.exitCode=1;});
"""
        subprocess.run(["node", "-e", js], cwd=ROOT, check=True, timeout=10)
