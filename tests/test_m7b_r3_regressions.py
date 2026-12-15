"""Release generation, default playback, and installed MCP regressions."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
from tests.lease_clock import age_leases
import unittest
from tests.parallel_suite import load_tests
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from backend.app import create_app
from studio_cli import _export_project_local


WORKSPACE = Path(__file__).resolve().parents[1]
PLUGIN = Path.home() / ".gemini" / "config" / "plugins" / "muse-wish-studio"
EXPORT_OPTIONS = {"create_zip": True, "sample_rate": 22050}


class TestM7BR3ReleaseRegressions(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="m7b_r3_regression_")))
        app = create_app(workspace_root=WORKSPACE, projects_dir=self.tmp / "projects")
        self.client = self.enterContext(TestClient(app))
        self.store = app.state.store
        wish = self.client.post("/api/wish", json={
            "wish_text": "末班车扶手上的余温",
            "genre_pack_id": "indie_folk_ballad",
            "form_preset": "sketch_45s",
            "bpm_override": 96,
            "vocal_gender": "instrumental",
            "generate_variants": False,
        })
        self.assertEqual(wish.status_code, 200, wish.text)
        self.pid = wish.json()["project_id"]
        self.url = f"/api/projects/{self.pid}"
        sections = wish.json()["project"]["blueprint"]["sections"][:2]
        self.assertEqual(self.client.put(f"{self.url}/blueprint", json={"sections": sections}).status_code, 200)

    def export(self):
        return self.client.post(f"{self.url}/export", json=EXPORT_OPTIONS)

    def assert_zip(self, response, bpm: int) -> None:
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(json.loads(archive.read("blueprint.json"))["bpm"], bpm)

    def check_late_qa_failure(self, next_bpm: int) -> None:
        initial = self.export()
        self.assertEqual(initial.status_code, 200, initial.text)
        initial_url = initial.json()["download_urls"]["bundle_zip"]
        self.assert_zip(self.client.get(initial_url), 96)

        at_revoke = threading.Event()
        finish_revoke = threading.Event()
        real_revoke = self.store.revoke_release_qualification

        def pause_revoke(*args, **kwargs):
            at_revoke.set()
            if not finish_revoke.wait(45):
                raise TimeoutError("Test failed to release the old QA job")
            return real_revoke(*args, **kwargs)

        qa = "studio_core.export.export_suite.run_audio_qa_gate"
        with ThreadPoolExecutor(max_workers=1) as executor:
            with mock.patch.object(self.store, "revoke_release_qualification", side_effect=pause_revoke):
                try:
                    with mock.patch(qa, side_effect=OSError("injected read failure on 96 BPM export")):
                        old_export = executor.submit(self.export)
                        self.assertTrue(at_revoke.wait(30), "The older export never reached QA revocation")

                    if next_bpm != 96:
                        edit = self.client.put(f"{self.url}/blueprint", json={"bpm": next_bpm})
                        self.assertEqual(edit.status_code, 200, edit.text)
                    new_export = self.export()
                    self.assertEqual(new_export.status_code, 200, new_export.text)
                    current = new_export.json()
                    new_url = current["download_urls"]["bundle_zip"]
                    self.assertNotEqual(new_url, initial_url)
                    before = self.client.get(new_url)
                    self.assert_zip(before, next_bpm)
                finally:
                    finish_revoke.set()
                late = old_export.result(timeout=30)

        after = self.client.get(new_url)
        print(f"late QA failure, successor {next_bpm} BPM: old POST={late.status_code}, "
              f"new POST={new_export.status_code}, new GET={before.status_code}->{after.status_code}", flush=True)
        self.assertEqual(late.status_code, 500, late.text)
        self.assert_zip(after, next_bpm)
        self.assertEqual(before.content, after.content)
        detail = self.client.get(self.url).json()
        self.assertEqual(detail["project"]["revision"], current["project"]["revision"])
        self.assertEqual(detail["artifact_urls"]["bundle_zip"], new_url)

        with mock.patch(qa, side_effect=OSError("injected QA failure on current generation")):
            failed = self.export()
        withdrawn = self.client.get(new_url)
        print(f"current {next_bpm} BPM: QA POST={failed.status_code}, withdrawn GET={withdrawn.status_code}", flush=True)
        self.assertEqual(failed.status_code, 500, failed.text)
        self.assertEqual(withdrawn.status_code, 409)
        detail = self.client.get(self.url).json()
        self.assertTrue(detail["release_status"]["reason"].startswith("qa_exception:"))
        self.assertNotIn("bundle_zip", detail["artifact_urls"])

    def test_late_96_bpm_failure_preserves_140_bpm_release(self) -> None:
        self.check_late_qa_failure(140)

    def test_late_failure_preserves_new_generation_at_same_bpm(self) -> None:
        self.check_late_qa_failure(96)

    def test_uncontested_long_export_can_publish_and_withdraw_current_generation(self) -> None:
        from studio_core.export.export_suite import run_audio_qa_gate

        qa = "studio_core.export.export_suite.run_audio_qa_gate"

        def slow_pass(*args, **kwargs):
            result = run_audio_qa_gate(*args, **kwargs)
            age_leases(self.store, self.pid)
            return result

        def slow_failure(*args, **kwargs):
            age_leases(self.store, self.pid)
            raise OSError("late QA read error on current generation")

        with mock.patch(qa, side_effect=slow_pass):
            release = self.export()
        self.assertEqual(release.status_code, 200, release.text)
        url = release.json()["download_urls"]["bundle_zip"]
        self.assert_zip(self.client.get(url), 96)
        with mock.patch(qa, side_effect=slow_failure):
            self.assertEqual(self.export().status_code, 500)
        self.assertEqual(self.client.get(url).status_code, 409)
        detail = self.client.get(self.url).json()
        self.assertFalse(detail["release_status"]["qualified"])
        self.assertNotIn("bundle_zip", detail["artifact_urls"])

    def test_repeat_api_and_cli_exports_keep_default_master_playable(self) -> None:
        first = self.export()
        self.assertEqual(first.status_code, 200, first.text)
        first_master = first.json()["artifact_urls"]["master_wav"]
        second = self.export()
        self.assertEqual(second.status_code, 200, second.text)
        detail = self.client.get(self.url).json()["artifact_urls"]
        preview = self.client.get(detail["master_wav"], headers={"Range": "bytes=0-63"})
        direct = self.client.get(detail["export_master_wav"], headers={"Range": "bytes=0-63"})
        print(f"repeated API export: default WAV GET={preview.status_code}, export WAV GET={direct.status_code}", flush=True)
        self.assertEqual(preview.status_code, 206)
        self.assertEqual(preview.content, direct.content)
        self.assertEqual(preview.content[:4], b"RIFF")
        self.assertEqual(detail["master_wav"], detail["export_master_wav"])
        self.assertNotEqual(detail["master_wav"], first_master)
        self.assertEqual(self.client.get(first_master).status_code, 404)

        _, cli_project = _export_project_local(self.store, self.store.load_project(self.pid), sample_rate=22050)
        self.assertEqual(cli_project.artifacts["master_wav"], cli_project.artifacts["export_master_wav"])
        urls = self.client.get(self.url).json()["artifact_urls"]
        self.assertEqual(self.client.get(urls["master_wav"], headers={"Range": "bytes=0-63"}).status_code, 206)

        rendered = self.client.post(f"{self.url}/render", json={"sample_rate": 22050})
        self.assertEqual(rendered.status_code, 200, rendered.text)
        independent = rendered.json()["artifact_urls"]["master_wav"]
        self.assertNotEqual(independent, urls["master_wav"])
        after_render = self.export()
        self.assertEqual(after_render.status_code, 200, after_render.text)
        self.assertEqual(after_render.json()["artifact_urls"]["master_wav"], independent)
        self.assertEqual(self.client.get(independent, headers={"Range": "bytes=0-63"}).status_code, 206)

    def test_installed_mcp_lock_publishes_same_release_state_as_api(self) -> None:
        server = PLUGIN / "server" / "index.mjs"
        if not server.is_file():
            self.skipTest("Installed muse-wish-studio plugin not found")
        exported = self.export()
        self.assertEqual(exported.status_code, 200, exported.text)
        release = exported.json()
        zip_url = release["download_urls"]["bundle_zip"]
        self.assert_zip(self.client.get(zip_url), 96)
        project = release["project"]
        section = project["blueprint"]["sections"][0]

        driver = self.tmp / "check_mcp.mjs"
        driver.write_text("""
import assert from 'node:assert/strict';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [plugin, workspace, root, projectId, sectionId, revision] = process.argv.slice(2);
const sdk = path.join(plugin, 'node_modules/@modelcontextprotocol/sdk/dist/esm/client');
const { Client } = await import(pathToFileURL(path.join(sdk, 'index.js')).href);
const { StdioClientTransport } = await import(pathToFileURL(path.join(sdk, 'stdio.js')).href);
const client = new Client({ name: 'm7b-r3-release-check', version: '1.0.0' });
await client.connect(new StdioClientTransport({
  command: process.execPath,
  args: [path.join(plugin, 'server/index.mjs'), `--workspace=${workspace}`,
    `--projects-dir=${path.join(root, 'projects')}`, `--data-dir=${path.join(root, 'data')}`,
    '--studio-url=http://127.0.0.1:19998'],
  env: { ...process.env },
}));
async function call(name, args) {
  const result = await client.callTool({ name, arguments: args });
  assert.ok(!result.isError, JSON.stringify(result.content));
  const { active_project: detail, projects } = result.structuredContent;
  return {
    detail: detail.has_bundle_zip,
    listed: projects.find(p => p.project_id === projectId).has_bundle_zip,
    bundle: detail.artifacts.bundle_zip ?? null,
    release: detail.release_status ?? null,
    revision: detail.revision,
    locked: detail.blueprint.sections.find(s => s.id === sectionId).locked,
  };
}
try {
  const read = () => call('musewish_get_project_detail', { projectId });
  const before = await read();
  const lock = await call('musewish_toggle_section_lock',
    { projectId, sectionId, locked: true, expectedRevision: Number(revision) });
  const after = await read();
  console.log(JSON.stringify({ before, lock, after }));
} finally {
  await client.close();
}
""", encoding="utf-8")
        proc = subprocess.run(
            ["node", str(driver), str(PLUGIN), str(WORKSPACE), str(self.tmp), self.pid,
             section["id"], str(project["revision"])],
            env={**os.environ, "MUSEWISH_PYTHON": sys.executable},
            capture_output=True, encoding="utf-8", timeout=45, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        mcp = json.loads(proc.stdout)
        api = self.client.get(self.url)
        blocked = self.client.get(zip_url)
        self.assertEqual(api.status_code, 200, api.text)
        payload = api.json()
        print(f"MCP lock: detail={mcp['after']['detail']}, list={mcp['after']['listed']}, "
              f"API={payload['release_status']['reason']}, old ZIP GET={blocked.status_code}", flush=True)
        self.assertTrue(mcp["before"]["detail"])
        self.assertTrue(mcp["before"]["listed"])
        self.assertEqual(mcp["before"]["release"], release["release_status"])
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(payload["release_status"]["reason"], "stale_after_blueprint_edit")
        self.assertNotIn("bundle_zip", payload["artifact_urls"])
        for key in ("lock", "after"):
            self.assertTrue(mcp[key]["locked"])
            self.assertEqual(mcp[key]["revision"], payload["project"]["revision"])
            self.assertEqual(mcp[key]["release"], payload["release_status"])
            self.assertFalse(mcp[key]["detail"])
            self.assertFalse(mcp[key]["listed"])
            self.assertIsNone(mcp[key]["bundle"])
