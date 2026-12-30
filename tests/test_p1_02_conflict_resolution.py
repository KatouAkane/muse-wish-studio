"""P1-02 regression suite: unconfirmed patch preservation & real two-client HTTP 409 conflict resolution.

Starts a real FastAPI/Uvicorn loopback server backed by a temporary `%TEMP%` projects directory and runs
two independent `frontend/studio.js` client instances over real HTTP (`fetch`) to verify:
1. Two clients editing distinct fields (BPM vs Key): real 409 -> field diff -> safe replay -> both edits persisted.
2. Two clients editing the same field (BPM): real 409 -> user chooses local vs server -> chosen version persisted.
3. Mixed edits + recursive 409 during resolution -> preserves original base & local patch -> converges cleanly.
4. Transient HTTP 500 -> preserves unconfirmed patch, blocks project/variant switch & export, clears dirty on recovery.
5. Late response isolation (late 200 and late 409 after switching projects) -> never clobbers target project.
"""

from __future__ import annotations

import json
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from tests.parallel_suite import load_tests
import urllib.request
from pathlib import Path

import uvicorn

from backend.app import create_app


WORKSPACE_ROOT = Path(__file__).resolve().parents[1]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_health(base_url: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.08)
    raise TimeoutError(f"Server at {base_url} did not become healthy within {timeout}s")


def _http_json(url: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


class TestP102RealTwoClientConflictResolution(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="mw_p1_02_test_")))
        self.projects_dir = self.tmp / "projects"
        self.app = create_app(workspace_root=WORKSPACE_ROOT, projects_dir=self.projects_dir)
        self.port = _find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.config = uvicorn.Config(
            self.app,
            host="127.0.0.1",
            port=self.port,
            log_level="error",
            access_log=False,
        )
        self.server = uvicorn.Server(self.config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        _wait_health(self.base_url)

        # Create two lightweight test projects in %TEMP%
        st1, res1 = _http_json(
            f"{self.base_url}/api/wish",
            method="POST",
            payload={
                "form_preset": "sketch_45s",
                "wish_text": "便利店雨夜玻璃窗上的水珠",
                "genre_pack_id": "citypop_1984",
                "bpm_override": 108,
                "key_override": "F",
                "vocal_gender": "instrumental",
                "generate_variants": True,
                "auto_render": False,
            },
        )
        self.assertEqual(st1, 200)
        self.p1_id = res1["project_id"]

        st2, res2 = _http_json(
            f"{self.base_url}/api/wish",
            method="POST",
            payload={
                "form_preset": "sketch_45s",
                "wish_text": "清晨站台风里的旧吉他",
                "genre_pack_id": "indie_folk_ballad",
                "bpm_override": 92,
                "key_override": "D",
                "vocal_gender": "instrumental",
                "generate_variants": False,
                "auto_render": False,
            },
        )
        self.assertEqual(st2, 200)
        self.p2_id = res2["project_id"]

    def tearDown(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)

    def test_two_real_clients_409_conflict_resolution_500_blocking_and_late_isolation(self) -> None:
        studio_js = WORKSPACE_ROOT / "frontend" / "studio.js"
        driver_path = self.tmp / "p1_02_two_client_driver.mjs"
        driver_code = r"""
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const [studioJsPath, baseUrl, p1Id, p2Id] = process.argv.slice(2);
const code = fs.readFileSync(studioJsPath, 'utf8');

function createClient(name) {
  const elements = new Map();
  const netLog = [];
  let fetchInterceptor = null;

  function makeElement(tag = 'div') {
    const children = [];
    return {
      tagName: tag.toUpperCase(),
      id: '',
      value: '',
      textContent: '',
      innerHTML: '',
      checked: false,
      disabled: false,
      hidden: false,
      style: {},
      dataset: {},
      children,
      classList: {
        _s: new Set(),
        add(...xs) { xs.forEach(x => this._s.add(x)); },
        remove(...xs) { xs.forEach(x => this._s.delete(x)); },
        toggle(x, f) {
          if (f === undefined) {
            if (this._s.has(x)) this._s.delete(x);
            else this._s.add(x);
          } else if (f) this._s.add(x);
          else this._s.delete(x);
        },
        contains(x) { return this._s.has(x); },
      },
      attributes: {},
      setAttribute(k, v) { this.attributes[k] = String(v); },
      getAttribute(k) { return this.attributes[k] ?? null; },
      addEventListener() {},
      removeEventListener() {},
      appendChild(ch) { children.push(ch); return ch; },
      remove() {},
      pause() {},
      play() { return Promise.resolve(); },
      currentTime: 0,
      querySelector() { return null; },
      querySelectorAll() { return []; },
      getContext() {
        return new Proxy({}, {
          get: (_, k) => (k === 'measureText' ? () => ({ width: 20 }) : () => ({ addColorStop() {} })),
        });
      },
      getBoundingClientRect() { return { width: 600, height: 240, left: 0, top: 0 }; },
    };
  }

  async function realFetch(pathOrUrl, opts = {}) {
    const fullUrl = String(pathOrUrl).startsWith('http') ? String(pathOrUrl) : `${baseUrl}${pathOrUrl}`;
    const method = (opts && opts.method) || 'GET';
    if (fetchInterceptor) {
      const intercepted = await fetchInterceptor(fullUrl, opts, () => fetch(fullUrl, opts));
      if (intercepted) {
        netLog.push({ client: name, method, url: String(pathOrUrl), status: intercepted.status, injected: true });
        return intercepted;
      }
    }
    const resp = await fetch(fullUrl, opts);
    netLog.push({ client: name, method, url: String(pathOrUrl), status: resp.status, injected: false });
    return resp;
  }

  const win = {
    addEventListener() {},
    removeEventListener() {},
    setTimeout,
    clearTimeout,
    FormData,
    requestAnimationFrame: () => 0,
    cancelAnimationFrame() {},
    fetch: realFetch,
    MuseWebSynth: class {
      setBlueprint() {}
      applyTracksMix() {}
      stop() {}
      play() {}
      previewChord() {}
      previewNote() {}
      previewDrum() {}
      getAnalyserData() { return new Uint8Array(16); }
    },
    MuseHumRecorder: class { start() {} stop() {} },
    document: {
      activeElement: null,
      addEventListener() {},
      getElementById(id) {
        if (!elements.has(id)) {
          const el = makeElement();
          el.id = id;
          if (id.startsWith('modal-')) el.hidden = true;
          elements.set(id, el);
        }
        return elements.get(id);
      },
      querySelector() { return null; },
      querySelectorAll() { return []; },
      createElement(tag) { return makeElement(tag); },
      body: makeElement('body'),
      documentElement: makeElement('html'),
    },
    location: { search: '' },
    navigator: { clipboard: { writeText: async () => {} } },
    AudioContext: class {},
    console,
  };
  win.window = win;
  win.globalThis = win;

  vm.runInNewContext(code, win, { filename: `${name}:studio.js` });
  return {
    name,
    store: win.__museStore,
    elements,
    netLog,
    setInterceptor(fn) { fetchInterceptor = fn; },
  };
}

function mkJsonResp(ok, status, obj) {
  return {
    ok,
    status,
    statusText: ok ? 'OK' : 'Error',
    headers: { get: (k) => (String(k).toLowerCase() === 'content-type' ? 'application/json' : '') },
    json: async () => obj,
    text: async () => JSON.stringify(obj),
  };
}

async function fetchServerProject(pid) {
  const r = await fetch(`${baseUrl}/api/projects/${encodeURIComponent(pid)}`);
  assert.equal(r.status, 200);
  return await r.json();
}

const clientA = createClient('clientA');
const clientB = createClient('clientB');

// ---------------------------------------------------------------------------
// 1. Both real clients load P1 at rev 1 (bpm=108, key_root=F)
// ---------------------------------------------------------------------------
await clientA.store.selectProject(p1Id);
await clientB.store.selectProject(p1Id);
assert.equal(clientA.store.state.currentProject.revision, 1);
assert.equal(clientB.store.state.currentProject.revision, 1);
assert.equal(clientA.store.state.currentProject.blueprint.bpm, 108);
assert.equal(clientB.store.state.currentProject.blueprint.key_root, 'F');

// ---------------------------------------------------------------------------
// 2. Non-overlapping edits: Client A edits BPM -> 126, Client B edits Key -> G
// ---------------------------------------------------------------------------
clientA.store.state.currentProject.blueprint.bpm = 126;
clientA.store.scheduleBlueprintSave({ bpm: 126 });
const saveA1 = await clientA.store.flushBlueprintSave();
assert.equal(saveA1.ok, true);
assert.equal(saveA1.status, 'saved');
assert.equal(clientA.store.state.currentProject.revision, 2);

// Client B edits key_root on stale rev 1 -> REAL HTTP 409!
clientB.store.state.currentProject.blueprint.key_root = 'G';
clientB.store.scheduleBlueprintSave({ key_root: 'G' });
const saveB1 = await clientB.store.flushBlueprintSave();
assert.equal(saveB1.ok, false);
assert.equal(saveB1.status, 'conflict');
assert.equal(clientB.netLog.some(e => e.method === 'PUT' && e.status === 409), true, 'Must hit real HTTP 409');

const pendB1 = clientB.store.getPendingSaveState();
assert.equal(pendB1.dirty, true);
assert.equal(pendB1.hasConflict, true);
assert.equal(pendB1.patch.key_root, 'G');
assert.equal(pendB1.baseRevision, 1);
assert.equal(pendB1.conflict.serverRevision, 2);
assert.equal(pendB1.conflict.hasSameFieldConflicts, false);
assert.equal(pendB1.conflict.canAutoSafeReplay, true);
assert.equal(clientB.elements.get('modal-save-conflict').hidden, false, 'Conflict modal must open on 409');
assert.equal(clientB.elements.get('btn-save-status').hidden, false, 'Topbar conflict button must be visible');

const keyEntry = pendB1.conflict.entries.find(e => e.id === 'key_root');
const remoteBpmEntry = pendB1.conflict.entries.find(e => e.id === 'remote:bpm');
assert.equal(keyEntry.status, 'safe_replay');
assert.equal(keyEntry.baseValue, 'F');
assert.equal(keyEntry.localValue, 'G');
assert.equal(keyEntry.serverValue, 'F');
assert.equal(keyEntry.choice, 'local');
assert.equal(remoteBpmEntry.status, 'remote_only');
assert.equal(remoteBpmEntry.baseValue, 108);
assert.equal(remoteBpmEntry.serverValue, 126);

// Blocking switch & export while 409 conflict is unresolved
const netBeforeBlock = clientB.netLog.length;
const swBlocked = await clientB.store.selectProject(p2Id);
assert.equal(swBlocked?.aborted, true);
const varBlocked = await clientB.store.switchVariant('B');
assert.equal(varBlocked?.aborted, true);
const expBlocked = await clientB.store.exportBundle({ create_zip: true });
assert.equal(expBlocked?.aborted, true);
assert.equal(clientB.netLog.length, netBeforeBlock, 'Blocked actions during unresolved 409 must not send switch/export/duplicate PUT');
assert.equal(clientB.store.getPendingSaveState().patch.key_root, 'G');

// Resolve non-overlapping 409 -> safe replay onto rev 2 -> rev 3 with BOTH edits preserved!
const resNonOverlap = await clientB.store.resolveSaveConflict();
assert.equal(resNonOverlap.ok, true);
assert.equal(resNonOverlap.status, 'resolved');
assert.equal(resNonOverlap.revision, 3);
assert.equal(clientB.store.getPendingSaveState().dirty, false);
assert.equal(clientB.store.getPendingSaveState().hasConflict, false);
assert.equal(clientB.elements.get('modal-save-conflict').hidden, true);
assert.equal(clientB.elements.get('btn-save-status').hidden, true);
assert.equal(clientB.store.state.currentProject.blueprint.bpm, 126);
assert.equal(clientB.store.state.currentProject.blueprint.key_root, 'G');

const srvAfterNonOverlap = await fetchServerProject(p1Id);
assert.equal(srvAfterNonOverlap.project.revision, 3);
assert.equal(srvAfterNonOverlap.project.blueprint.bpm, 126);
assert.equal(srvAfterNonOverlap.project.blueprint.key_root, 'G');

// ---------------------------------------------------------------------------
// 3. Same-field conflict (BPM): user chooses LOCAL version (144 over 132)
// ---------------------------------------------------------------------------
await clientA.store.selectProject(p1Id);
assert.equal(clientA.store.state.currentProject.revision, 3);

clientA.store.state.currentProject.blueprint.bpm = 132;
clientA.store.scheduleBlueprintSave({ bpm: 132 });
assert.equal((await clientA.store.flushBlueprintSave()).status, 'saved'); // rev 4

clientB.store.state.currentProject.blueprint.bpm = 144;
clientB.store.scheduleBlueprintSave({ bpm: 144 });
const saveB2 = await clientB.store.flushBlueprintSave();
assert.equal(saveB2.ok, false);
assert.equal(saveB2.status, 'conflict');

const pendB2 = clientB.store.getPendingSaveState();
assert.equal(pendB2.conflict.hasSameFieldConflicts, true);
assert.equal(pendB2.conflict.canAutoSafeReplay, false);
const bpmConflict = pendB2.conflict.entries.find(e => e.id === 'bpm');
assert.equal(bpmConflict.status, 'conflict');
assert.equal(bpmConflict.baseValue, 126);
assert.equal(bpmConflict.localValue, 144);
assert.equal(bpmConflict.serverValue, 132);
assert.equal(bpmConflict.choice, null);

// Attempting resolve before choosing MUST refuse with needs_choice
const needChoice = await clientB.store.resolveSaveConflict();
assert.equal(needChoice.ok, false);
assert.equal(needChoice.status, 'needs_choice');
assert.deepEqual(Array.from(needChoice.unresolvedFields), ['bpm']);

// Choose LOCAL (144) -> submits PUT rev 4 -> rev 5
assert.equal(clientB.store.setConflictChoice('bpm', 'local'), true);
const resLocal = await clientB.store.resolveSaveConflict();
assert.equal(resLocal.ok, true);
assert.equal(resLocal.status, 'resolved');
assert.equal(resLocal.revision, 5);
assert.equal(clientB.store.getPendingSaveState().dirty, false);
assert.equal(clientB.store.state.currentProject.blueprint.bpm, 144);
assert.equal((await fetchServerProject(p1Id)).project.blueprint.bpm, 144);

// ---------------------------------------------------------------------------
// 4. Same-field conflict (BPM): user chooses SERVER version (116 over 158)
// ---------------------------------------------------------------------------
await clientA.store.selectProject(p1Id); // rev 5
clientA.store.state.currentProject.blueprint.bpm = 116;
clientA.store.scheduleBlueprintSave({ bpm: 116 });
assert.equal((await clientA.store.flushBlueprintSave()).status, 'saved'); // rev 6

clientB.store.state.currentProject.blueprint.bpm = 158;
clientB.store.scheduleBlueprintSave({ bpm: 158 });
const saveB3 = await clientB.store.flushBlueprintSave();
assert.equal(saveB3.status, 'conflict');
assert.equal(clientB.store.setConflictChoice('bpm', 'server'), true);

const resServer = await clientB.store.resolveSaveConflict();
assert.equal(resServer.ok, true);
assert.equal(resServer.status, 'adopted_server');
assert.equal(resServer.revision, 6);
assert.equal(clientB.store.getPendingSaveState().dirty, false);
assert.equal(clientB.store.getPendingSaveState().hasConflict, false);
assert.equal(clientB.store.state.currentProject.revision, 6);
assert.equal(clientB.store.state.currentProject.blueprint.bpm, 116);
assert.equal(clientB.elements.get('global-bpm').value, 116);
assert.equal((await fetchServerProject(p1Id)).project.blueprint.bpm, 116);

// ---------------------------------------------------------------------------
// 5. Mixed conflict + recursive 409 during resolution
// ---------------------------------------------------------------------------
await clientA.store.selectProject(p1Id); // rev 6 (bpm=116, key=G, scale=major)
clientA.store.state.currentProject.blueprint.bpm = 122;
clientA.store.scheduleBlueprintSave({ bpm: 122 });
assert.equal((await clientA.store.flushBlueprintSave()).status, 'saved'); // rev 7

clientB.store.state.currentProject.blueprint.bpm = 150;
clientB.store.state.currentProject.blueprint.scale_mode = 'dorian';
clientB.store.scheduleBlueprintSave({ bpm: 150 });
clientB.store.scheduleBlueprintSave({ scale_mode: 'dorian' });
assert.equal((await clientB.store.flushBlueprintSave()).status, 'conflict'); // sees rev 7

// Before Client B resolves rev 7, Client A advances server to rev 8 (key_root -> D)
clientA.store.state.currentProject.blueprint.key_root = 'D';
clientA.store.scheduleBlueprintSave({ key_root: 'D' });
assert.equal((await clientA.store.flushBlueprintSave()).status, 'saved'); // rev 8

// Client B picks server for bpm (122), keeps safe_replay scale_mode ('dorian'), submits against stale rev 7 -> recursive 409!
clientB.store.setConflictChoice('bpm', 'server');
const resRec = await clientB.store.resolveSaveConflict();
assert.equal(resRec.ok, false);
assert.equal(resRec.status, 'conflict');
const pendRec = clientB.store.getPendingSaveState();
assert.equal(pendRec.conflict.serverRevision, 8);
assert.equal(pendRec.conflict.entries.find(e => e.id === 'bpm').choice, 'server', 'Unchanged server BPM preserves choice');
assert.equal(pendRec.conflict.entries.find(e => e.id === 'scale_mode').status, 'safe_replay');
assert.equal(pendRec.conflict.entries.find(e => e.id === 'remote:key_root').serverValue, 'D');

// Re-submit against rev 8 -> succeeds rev 9 with bpm=122 (A), key=D (A), scale=dorian (B)!
const resMixed = await clientB.store.resolveSaveConflict();
assert.equal(resMixed.ok, true);
assert.equal(resMixed.status, 'resolved');
assert.equal(resMixed.revision, 9);
assert.equal(clientB.store.getPendingSaveState().dirty, false);
const srvMixed = await fetchServerProject(p1Id);
assert.equal(srvMixed.project.revision, 9);
assert.equal(srvMixed.project.blueprint.bpm, 122);
assert.equal(srvMixed.project.blueprint.key_root, 'D');
assert.equal(srvMixed.project.blueprint.scale_mode, 'dorian');

// ---------------------------------------------------------------------------
// 6. Re-verify HTTP 500: preserves patch, blocks switch & export, clears dirty on recovery
// ---------------------------------------------------------------------------
let inject500 = true;
clientB.setInterceptor(async (url, opts) => {
  if (inject500 && url.includes('/blueprint') && opts?.method === 'PUT') {
    return mkJsonResp(false, 500, { detail: 'injected temporary disk error' });
  }
  return null;
});
clientB.store.state.currentProject.blueprint.bpm = 138;
clientB.store.scheduleBlueprintSave({ bpm: 138 });
const res500 = await clientB.store.flushBlueprintSave();
assert.equal(res500.ok, false);
assert.equal(res500.status, 'failed');
assert.equal(clientB.store.getPendingSaveState().dirty, true);
assert.equal(clientB.store.getPendingSaveState().hasConflict, false);
assert.equal(clientB.store.getPendingSaveState().patch.bpm, 138);
assert.equal(clientB.elements.get('btn-save-status').hidden, false);
assert.equal(clientB.elements.get('modal-save-conflict').hidden, true, '500 must not open 409 conflict modal');

assert.equal((await clientB.store.selectProject(p2Id))?.aborted, true);
assert.equal((await clientB.store.switchVariant('B'))?.aborted, true);
assert.equal((await clientB.store.exportBundle({ create_zip: true }))?.aborted, true);
assert.equal(clientB.store.getPendingSaveState().patch.bpm, 138);

// Recover from 500 -> retry clears dirty cleanly!
inject500 = false;
const resRec500 = await clientB.store.flushBlueprintSave();
assert.equal(resRec500.ok, true);
assert.equal(resRec500.status, 'saved');
assert.equal(clientB.store.getPendingSaveState().dirty, false);
assert.equal(clientB.store.getPendingSaveState().patch, null);
assert.equal(clientB.elements.get('btn-save-status').hidden, true);
assert.equal((await fetchServerProject(p1Id)).project.blueprint.bpm, 138);

// ---------------------------------------------------------------------------
// 7. Re-verify late response isolation (both late 200 AND late 409 after switching to P2)
// ---------------------------------------------------------------------------
let releaseLatePut200;
const latePut200Gate = new Promise(r => { releaseLatePut200 = r; });
clientB.setInterceptor(async (url, opts, pass) => {
  if (url.includes(`/${p1Id}/blueprint`) && opts?.method === 'PUT') {
    await latePut200Gate;
    return await pass();
  }
  return null;
});
clientB.store.scheduleBlueprintSave({ bpm: 141 });
const slow200Task = clientB.store.flushBlueprintSave();
clientB.store.discardPendingEdits();
await clientB.store.selectProject(p2Id, { forceDiscard: true });
assert.equal(clientB.store.state.currentProject.project_id, p2Id);
assert.equal(clientB.store.state.currentProject.blueprint.bpm, 92);
releaseLatePut200();
await slow200Task;
assert.equal(clientB.store.state.currentProject.project_id, p2Id, 'Late 200 for P1 must not overwrite P2');
assert.equal(clientB.store.state.currentProject.blueprint.bpm, 92);
assert.equal(clientB.store.getPendingSaveState().dirty, false);

// Now test late 409 arriving after switching from P1 to P2
await clientB.store.selectProject(p1Id);
let releaseLatePut409;
const latePut409Gate = new Promise(r => { releaseLatePut409 = r; });
clientB.setInterceptor(async (url, opts) => {
  if (url.includes(`/${p1Id}/blueprint`) && opts?.method === 'PUT') {
    await latePut409Gate;
    return mkJsonResp(false, 409, { detail: 'Late Revision conflict for P1' });
  }
  return null;
});
clientB.store.scheduleBlueprintSave({ bpm: 149 });
const slow409Task = clientB.store.flushBlueprintSave();
clientB.store.discardPendingEdits();
await clientB.store.selectProject(p2Id, { forceDiscard: true });
releaseLatePut409();
await slow409Task;
assert.equal(clientB.store.state.currentProject.project_id, p2Id, 'Late 409 for P1 must not overwrite P2');
assert.equal(clientB.store.state.currentProject.blueprint.bpm, 92);
assert.equal(clientB.store.getPendingSaveState().dirty, false, 'Late 409 for P1 must not dirty P2');
assert.equal(clientB.store.getPendingSaveState().hasConflict, false, 'Late 409 for P1 must not set conflict on P2');
assert.equal(clientB.elements.get('modal-save-conflict').hidden, true, 'Late 409 for P1 must not open conflict modal on P2');

console.log('P1_02_TWO_CLIENT_MATRIX_OK');
"""
        driver_path.write_text(driver_code, encoding="utf-8")
        proc = subprocess.run(
            ["node", str(driver_path), str(studio_js), self.base_url, self.p1_id, self.p2_id],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"P1-02 two-client driver failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("P1_02_TWO_CLIENT_MATRIX_OK", proc.stdout)

        # Confirm on-disk project.json reflects the real CAS updates (rev 11 after late 200 save of 141 BPM)
        disk_p1 = json.loads((self.projects_dir / self.p1_id / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(disk_p1["blueprint"]["key_root"], "D")
        self.assertEqual(disk_p1["blueprint"]["scale_mode"], "dorian")
        self.assertEqual(disk_p1["blueprint"]["bpm"], 141)

    def test_section_locks_and_tracks_mix_non_overlapping_plus_variant_mismatch_409(self) -> None:
        studio_js = WORKSPACE_ROOT / "frontend" / "studio.js"
        driver_path = self.tmp / "p1_02_edge_cases_driver.mjs"
        driver_code = r"""
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const [studioJsPath, baseUrl, p1Id] = process.argv.slice(2);
const code = fs.readFileSync(studioJsPath, 'utf8');

function createClient(name) {
  const elements = new Map();
  function makeElement(tag = 'div') {
    return {
      tagName: tag.toUpperCase(),
      id: '',
      value: '',
      textContent: '',
      innerHTML: '',
      checked: false,
      disabled: false,
      hidden: false,
      style: {},
      dataset: {},
      classList: {
        _s: new Set(),
        add(...xs) { xs.forEach(x => this._s.add(x)); },
        remove(...xs) { xs.forEach(x => this._s.delete(x)); },
        toggle(x, f) { if (f === undefined) { if (this._s.has(x)) this._s.delete(x); else this._s.add(x); } else if (f) this._s.add(x); else this._s.delete(x); },
        contains(x) { return this._s.has(x); },
      },
      attributes: {},
      setAttribute(k, v) { this.attributes[k] = String(v); },
      getAttribute(k) { return this.attributes[k] ?? null; },
      addEventListener() {},
      removeEventListener() {},
      appendChild() {},
      remove() {},
      pause() {},
      play() { return Promise.resolve(); },
      currentTime: 0,
      querySelector() { return null; },
      querySelectorAll() { return []; },
      getContext() { return new Proxy({}, { get: (_, k) => (k === 'measureText' ? () => ({ width: 20 }) : () => ({ addColorStop() {} })) }); },
      getBoundingClientRect() { return { width: 600, height: 240, left: 0, top: 0 }; },
    };
  }
  const win = {
    addEventListener() {},
    removeEventListener() {},
    setTimeout,
    clearTimeout,
    FormData,
    requestAnimationFrame: () => 0,
    cancelAnimationFrame() {},
    fetch: (p, o) => fetch(String(p).startsWith('http') ? String(p) : `${baseUrl}${p}`, o),
    MuseWebSynth: class { setBlueprint() {} applyTracksMix() {} stop() {} play() {} previewChord() {} previewNote() {} previewDrum() {} getAnalyserData() { return new Uint8Array(16); } },
    MuseHumRecorder: class { start() {} stop() {} },
    document: {
      activeElement: null,
      addEventListener() {},
      getElementById(id) {
        if (!elements.has(id)) {
          const el = makeElement();
          el.id = id;
          if (id.startsWith('modal-')) el.hidden = true;
          elements.set(id, el);
        }
        return elements.get(id);
      },
      querySelector() { return null; },
      querySelectorAll() { return []; },
      createElement(tag) { return makeElement(tag); },
      body: makeElement('body'),
      documentElement: makeElement('html'),
    },
    location: { search: '' },
    navigator: { clipboard: { writeText: async () => {} } },
    AudioContext: class {},
    console,
  };
  win.window = win;
  win.globalThis = win;
  vm.runInNewContext(code, win, { filename: `${name}:studio.js` });
  return { store: win.__museStore };
}

const cA = createClient('A');
const cB = createClient('B');

await cA.store.selectProject(p1Id);
await cB.store.selectProject(p1Id);

const sec0 = cA.store.state.currentProject.blueprint.sections[0].id;
const sec1 = cA.store.state.currentProject.blueprint.sections[1].id;

// 1. Non-overlapping section_locks + tracks_mix:
// Client A locks sec0 and adjusts bass gain_db; Client B locks sec1 and adjusts drums gain_db
await cA.store.toggleSectionLock(sec0);
cA.store.updateMixTrack('bass', { gain_db: 2.5 });
assert.equal((await cA.store.flushBlueprintSave()).status, 'saved'); // rev 2

await cB.store.toggleSectionLock(sec1);
cB.store.updateMixTrack('drums', { gain_db: -3.0 });
const r409 = await cB.store.flushBlueprintSave();
assert.equal(r409.status, 'conflict');
const st1 = cB.store.getPendingSaveState();
assert.equal(st1.conflict.hasSameFieldConflicts, false, 'Distinct section_locks & tracks_mix tracks must be non-overlapping');
assert.equal(st1.conflict.canAutoSafeReplay, true);

const resolved1 = await cB.store.resolveSaveConflict();
assert.equal(resolved1.ok, true);
assert.equal(resolved1.revision, 3);
const bp3 = cB.store.state.currentProject.blueprint;
assert.equal(bp3.sections.find(s => s.id === sec0).locked, true, 'Client A lock preserved');
assert.equal(bp3.sections.find(s => s.id === sec1).locked, true, 'Client B lock preserved');
assert.equal(bp3.tracks_mix.find(t => t.name === 'bass').gain_db, 2.5, 'Client A bass mix preserved');
assert.equal(bp3.tracks_mix.find(t => t.name === 'drums').gain_db, -3.0, 'Client B drums mix preserved');

// 2. Remote active_variant switch (A -> B) while Client B edits Variant A:
await cA.store.selectProject(p1Id); // rev 3, variant A
await cA.store.switchVariant('B'); // rev 4, variant B
assert.equal(cA.store.state.currentProject.active_variant, 'B');

cB.store.state.currentProject.blueprint.key_root = 'Ab';
cB.store.scheduleBlueprintSave({ key_root: 'Ab' });
const rVar409 = await cB.store.flushBlueprintSave();
assert.equal(rVar409.status, 'conflict');
const stVar = cB.store.getPendingSaveState();
assert.equal(stVar.conflict.variantMismatch, true);
assert.equal(stVar.conflict.hasSameFieldConflicts, true);
assert.equal(stVar.conflict.canAutoSafeReplay, false, 'Variant mismatch must require explicit user choice');

// User chooses server Variant B -> adopts Variant B cleanly, clears dirty, does not clobber Variant B key
const adoptB = await cB.store.resolveSaveConflict({ choices: { active_variant: 'server', key_root: 'server' } });
assert.equal(adoptB.ok, true);
assert.equal(adoptB.status, 'adopted_server');
assert.equal(cB.store.state.currentProject.active_variant, 'B');
assert.equal(cB.store.getPendingSaveState().dirty, false);

console.log('P1_02_EDGE_CASES_OK');
"""
        driver_path.write_text(driver_code, encoding="utf-8")
        proc = subprocess.run(
            ["node", str(driver_path), str(studio_js), self.base_url, self.p1_id],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"P1-02 edge cases driver failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("P1_02_EDGE_CASES_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
