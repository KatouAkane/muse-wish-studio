"""G11 local FFmpeg contract; no installed FFmpeg, encoder hardware or network required."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import create_app
from studio_core import providers
from studio_core.export import ffmpeg_local as ff
from studio_core.export import mv_renderer

ROOT = Path(__file__).resolve().parents[1]
ROUTE = "/api/engines/providers"
ORIGIN = {"origin": "http://testserver", "sec-fetch-site": "same-origin"}


class LocalFfmpegTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.config = self.root / ".musewish" / "providers.json"
        self.enterContext(patch.object(providers, "_path", return_value=self.config))
        self.enterContext(patch.dict(os.environ, {"MUSEWISH_CONTROL_DIR": str(self.root / "control")}))
        install = self.root / "外部 Tools"
        install.mkdir()
        self.path = install / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        self.program = (b"MZ" if os.name == "nt" else b"\x7fELF") + b"-synthetic-never-launched"
        self.path.write_bytes(self.program)
        self.path.chmod(0o755)
        self.sha256 = hashlib.sha256(self.program).hexdigest()

    def post(self, client, action, *, headers=ORIGIN, **payload):
        return client.post(ROUTE, headers=headers, json={"ffmpeg_wizard": {"action": action, **payload}})

    def test_local_wizard_guard_persistence_and_no_implicit_launch(self):
        app = create_app(workspace_root=self.root, projects_dir=self.root / "projects", packs_dir=ROOT / "packs")
        with TestClient(app) as client, patch.object(ff, "_run_probe", side_effect=("unavailable", "passed")) as probe:
            self.assertEqual(client.get(ROUTE).json()["ffmpeg"]["source"], "path")
            for headers in ({}, {**ORIGIN, "origin": "https://example.test"},
                            {**ORIGIN, "sec-fetch-site": "cross-site"},
                            {**ORIGIN, "content-type": "text/plain"}):
                resp = self.post(client, "test_save", headers=headers, path=str(self.path), sha256=self.sha256)
                self.assertEqual(resp.status_code, 403)
            inspect = self.post(client, "inspect", path=str(self.path))
            self.assertEqual(inspect.json(), {"sha256": self.sha256})
            self.assertEqual(self.post(client, "test_save", path=str(self.path), sha256="0" * 64).status_code, 400)
            self.assertFalse(self.config.exists())
            probe.assert_not_called()
            mixed = client.post(ROUTE, headers=ORIGIN, json={"tier": 1, "ffmpeg_wizard": {"action": "reset"}})
            self.assertEqual(mixed.status_code, 400)
            providers.save_config({"tier": 0, "gpu_url": "https://example.test", "gpu_token": "synthetic-token"})
            with patch.dict(os.environ, {"OPENAI_API_KEY": "environment-only"}):
                saved = self.post(client, "test_save", path=str(self.path), sha256=self.sha256)
            self.assertEqual(saved.json(), {"saved": True, "codecs": {"h264_nvenc": "unavailable", "libx264": "passed"}})
            self.assertEqual([call.args[1] for call in probe.call_args_list], ["h264_nvenc", "libx264"])
            config = json.loads(self.config.read_text(encoding="utf-8"))
            self.assertEqual(config["ffmpeg"], {"path": str(self.path), "sha256": self.sha256, "codecs": ["libx264"]})
            self.assertEqual(config["gpu_token"], "synthetic-token")
            self.assertEqual(config["tier"], 0)
            self.assertNotIn("llm_key", config)
            status = client.get(ROUTE)
            self.assertNotIn("外部 Tools", status.text)
            self.assertNotIn("synthetic-token", status.text)
            self.assertEqual(status.json()["ffmpeg"], {"source": "local", "codecs": ["libx264"]})
            self.assertEqual(self.post(client, "reset").json(), {"source": "path", "saved": True})
            after = json.loads(self.config.read_text(encoding="utf-8"))
            self.assertNotIn("ffmpeg", after)
            self.assertEqual(after["gpu_token"], "synthetic-token")
            self.assertEqual(probe.call_count, 2)

    def test_bad_or_replaced_binary_cannot_be_used_and_failed_probe_keeps_config(self):
        self.assertRaises(ValueError, ff.wizard, {"action": "inspect", "path": "relative/ffmpeg"})
        if sys.platform.startswith("linux"):
            linked = self.root / "ffmpeg"
            linked.symlink_to(self.path)
            with self.assertRaises((OSError, ValueError)):
                ff.wizard({"action": "inspect", "path": str(linked)})
        record = {"path": str(self.path), "sha256": self.sha256, "codecs": ["libx264"]}
        providers.save_local_ffmpeg(record)
        with patch.object(ff, "_run_probe", side_effect=("timeout", "unavailable")):
            result = ff.wizard({"action": "test_save", "path": str(self.path), "sha256": self.sha256})
        self.assertFalse(result["saved"])
        self.assertEqual(providers.local_ffmpeg_config(), record)
        chosen = ff.select()
        with patch.object(mv_renderer, "_encode") as encoder:
            mv_renderer.encode(None,None,None,None,None,None,None,None,selection=chosen)
            self.assertEqual(encoder.call_args.args[-2], chosen)
        self.path.write_bytes(self.program + b"-replaced")
        with patch.object(mv_renderer, "_encode") as encoder:
            with self.assertRaises(ValueError):
                mv_renderer.encode(None,None,None,None,None,None,None,None,selection=chosen)
            encoder.assert_not_called()
        self.path.unlink()
        with patch.object(ff, "_path_encoder") as fallback, self.assertRaises(ValueError):
            ff.select()
        fallback.assert_not_called()

    def test_probe_is_real_fixed_frame_shape_bounded_and_does_not_inherit_secrets(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "secret", "FFREPORT": "no"}), patch.object(subprocess, "run") as run:
            run.side_effect = (subprocess.CompletedProcess([], 0), subprocess.TimeoutExpired([], 8))
            self.assertEqual(ff._run_probe(self.path, "h264_nvenc", self.root, {}), "passed")
            self.assertEqual(ff._run_probe(self.path, "libx264", self.root, {}), "timeout")
        for call, codec in zip(run.call_args_list, ff.CODECS):
            args = call.args[0]
            self.assertEqual(args[0], str(self.path))
            self.assertEqual(args[args.index("-c:v") + 1], codec)
            self.assertEqual(args[args.index("-frames:v") + 1], "1")
            self.assertIn("empty_output+empty_output_stream", args)
            self.assertEqual(len(call.kwargs["input"]), 320 * 192 * 3 // 2)
            self.assertEqual(call.kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(call.kwargs["stderr"], subprocess.DEVNULL)
            self.assertEqual(call.kwargs["timeout"], 8)
            self.assertFalse(call.kwargs["shell"])
            self.assertNotIn("OPENAI_API_KEY", call.kwargs["env"])
            self.assertNotIn("FFREPORT", call.kwargs["env"])

    def test_browser_wizard_requires_fresh_review(self):
        js = """
const assert=require('node:assert/strict');global.window={};require('./frontend/mv_exporter.js');
const keys=['mw-ffmpeg','mw-ffmpeg-path','mw-ffmpeg-result','mw-ffmpeg-inspect','mw-ffmpeg-test','mw-ffmpeg-reset'];
const elements=Object.fromEntries(keys.map(k=>[k,{value:'',open:false,handlers:{},addEventListener(e,h){this.handlers[e]=h;}}]));
const [panel,input,status,inspect,test,reset]=keys.map(k=>elements[k]);
const calls=[];let resolve;
window.MuseMV.bind({byId:id=>elements[id],apiRequest:(_,options)=>{
  calls.push(options?.body?.ffmpeg_wizard??null);
  const action=calls.at(-1)?.action;
  if(action==='inspect')return new Promise(r=>{resolve=r;});
  if(action==='test_save')return Promise.resolve({saved:true,codecs:{h264_nvenc:'unavailable',libx264:'passed'}});
  return Promise.resolve({saved:true,ffmpeg:{source:'path',codecs:[]}});
}});
(async()=>{
  assert.equal(calls.length,0);assert.equal(test.disabled,true);
  panel.open=true;panel.handlers.toggle();assert.deepEqual(calls,[null]);
  input.value='/first/ffmpeg';input.handlers.input();const stale=inspect.handlers.click();
  input.value='/new/ffmpeg';input.handlers.input();resolve({sha256:'a'.repeat(64)});await stale;
  assert.equal(test.disabled,true);await test.handlers.click();assert.equal(calls.length,2);
  const fresh=inspect.handlers.click();resolve({sha256:'b'.repeat(64)});await fresh;assert.equal(test.disabled,false);
  await test.handlers.click();assert.deepEqual(calls.at(-1),{action:'test_save',path:'/new/ffmpeg',sha256:'b'.repeat(64)});
  assert.match(status.textContent,/libx264.*已保存/);
  await reset.handlers.click();assert.deepEqual(calls.at(-1),{action:'reset'});assert.equal(input.value,'');
})().catch(err=>{console.error(err);process.exitCode=1;});
"""
        subprocess.run(["node", "-e", js], cwd=ROOT, check=True, timeout=10)
