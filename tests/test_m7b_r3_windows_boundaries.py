"""Windows filesystem identity and project transaction regressions."""

from __future__ import annotations

import os
import json
import subprocess
import sys
import tempfile
import time
import unittest
from tests.parallel_suite import load_tests
from pathlib import Path
from unittest import mock

from tests.lease_clock import age_leases
from backend.project_store import ProjectStore, RevisionConflictError
from studio_core.audio.engine_router import LocalGPUModelAdapter
from studio_core.wish_composer import compose_wish_blueprint
from studio_core.safe_fs import directory_session, is_pid_alive, session_lock


_FAULT_WORKER = """
import os
import sys
import time
from pathlib import Path
from backend import _project_transactions as transactions
from backend._commit_worker import main
from unittest import mock

mode, marker = sys.argv[1:]
original = transactions.write_json

def write_json(directory, name, value):
    if name == "project.json":
        if mode == "write_error":
            raise OSError("simulated disk full")
        Path(marker).write_text(str(os.getpid()), encoding="ascii")
        time.sleep(120)
    return original(directory, name, value)

with mock.patch.object(transactions, "write_json", side_effect=write_json):
    main()
"""
_FAULT_SUPERVISOR = """
import sys
from backend._commit_supervisor import supervise

worker, mode, marker = sys.argv[1:]
sys.stdout.buffer.write(supervise(sys.stdin.buffer.read(), [sys.executable, "-B", worker, mode, marker]))
"""


def start_faulted_commit(path: Path, request: dict, mode: str):
    worker = path / "fault_worker.py"
    worker.write_text(_FAULT_WORKER, encoding="utf-8")
    marker = path / "commit_window"
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    process = subprocess.Popen(
        [sys.executable, "-B", "-c", _FAULT_SUPERVISOR, str(worker), mode, str(marker)],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    process.stdin.write(json.dumps(request).encode())
    process.stdin.close()
    process.stdin = None
    return process, marker


def run_faulted_commit(path: Path, request: dict, mode: str):
    process, _ = start_faulted_commit(path, request, mode)
    try:
        output, error = process.communicate(timeout=45)
        if process.returncode:
            raise RuntimeError(error.decode())
        return json.loads(output)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


def wait_for_commit_window(process, marker: Path) -> int:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and process.poll() is None:
        if marker.is_file() and (pid := marker.read_text(encoding="ascii")):
            return int(pid)
        time.sleep(0.02)
    raise AssertionError("Commit worker did not reach the final project.json write")


@unittest.skipUnless(os.name == "nt", "NTFS and Windows process integration")
class TestM7BR3WindowsBoundaries(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="m7b-r3-win-")))
        self.enterContext(mock.patch.dict(os.environ, {"MUSEWISH_CONTROL_DIR": str(self.root / "control")}))

    def test_stale_save_cannot_resurrect_deleted_project(self) -> None:
        store = ProjectStore(self.root / "projects")
        bp = compose_wish_blueprint("站台长椅", form_preset="sketch_45s", genre_pack_id="indie_folk_ballad")
        stale = store.create_project(bp, project_id="delete_me")
        self.assertTrue(store.delete_project(stale.project_id))
        with self.assertRaises((FileNotFoundError, RevisionConflictError)):
            store.save_project(stale)
        self.assertFalse((self.root / "projects" / stale.project_id).exists())

    def test_killing_supervisor_after_final_check_ends_worker_and_releases_same_lock(self) -> None:
        store = ProjectStore(self.root / "projects")
        bp = compose_wish_blueprint("站台长椅", form_preset="sketch_45s", genre_pack_id="indie_folk_ballad")
        project = store.create_project(bp, project_id="crash_job")
        project.blueprint.bpm = 96
        request = store._project_request("save", project, project=project.to_dict(), unlock=[])
        proc, marker = start_faulted_commit(self.root, request, "pause")
        try:
            pid = wait_for_commit_window(proc, marker)
            with directory_session(store.control_dir) as control:
                name = "crash_job.lock"
                with self.assertRaises(TimeoutError), session_lock(control, name, timeout=0.1):
                    self.fail("Competing commit acquired a live worker's lock")
                proc.kill()
                proc.communicate(timeout=10)
                with session_lock(control, name, timeout=5, create=False) as identity:
                    self.assertFalse(is_pid_alive(pid))
                with session_lock(control, name, create=False) as next_identity:
                    self.assertEqual(identity, next_identity)
            self.assertEqual(store.load_project(project.project_id).revision, 1)
            with self.assertRaises(RevisionConflictError):
                store._submit(request)
            self.assertEqual(store.save_project(project).revision, 2)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate()

    def test_expired_parallel_preparation_remains_invalid_when_successor_fails(self) -> None:
        from studio_core.models import compute_blueprint_hash

        store = ProjectStore(self.root / "projects")
        project = store.create_project(compose_wish_blueprint("车站候车室", form_preset="sketch_45s"), project_id="prep_lease")
        prepare = store._project_request("prepare", project)
        old = store._submit(prepare)
        issued = time.monotonic()
        parallel = store._submit(store._project_request("prepare", project))
        self.assertGreater(parallel["epoch"], old["epoch"])
        self.assertLess(time.monotonic() - issued, 30)
        age_leases(store, project.project_id)
        successor = store._submit(store._project_request("prepare", project))
        self.assertGreater(successor["epoch"], parallel["epoch"])
        current_hash = compute_blueprint_hash(project.blueprint)
        # Deliberately fail after issuing the successor epoch, leaving the project unchanged.
        deposed = store._project_request("artifact", project, hash=current_hash, variant=project.active_variant,
                                         lease=successor, updates={"artifacts": {}, "scope": "audio", "manifest": {}},
                                         stage={"area": "audio"})
        with self.assertRaises(FileNotFoundError):
            store._submit(deposed)
        old_request = store._project_request("revoke", project, hash=current_hash, variant=project.active_variant,
                                             generation=None, bundle=None, reason="old", lease=old)
        with self.assertRaisesRegex(RevisionConflictError, "expired"):
            store._submit(old_request)
        with self.assertRaisesRegex(RevisionConflictError, "expired"):
            store._submit(prepare)
        self.assertEqual(store.load_project(project.project_id).revision, 1)

    def test_store_rejects_replaced_projects_root(self) -> None:
        root = self.root / "projects"
        store = ProjectStore(root, bind_root=True)
        self.assertEqual(store.list_projects(), [])
        root.rename(self.root / "old_projects")
        root.mkdir()
        with self.assertRaises((OSError, ValueError)):
            store.list_projects()
        with self.assertRaises((OSError, ValueError)):
            ProjectStore(root).list_projects()
        self.assertEqual(list(root.iterdir()), [])

    def test_final_windows_leaf_operation_keeps_old_reader_and_stays_inside_parent(self) -> None:
        from studio_core import _windows_fs as windows
        from studio_core.safe_fs import open_session_file, write_session_file

        root = self.root / "project"
        root.mkdir()
        outside = self.root / "outside"
        outside.mkdir()
        sentinel = outside / "secret.txt"
        sentinel.write_bytes(b"external sentinel")
        leaf = root / "project.json"
        leaf.write_bytes(b"old")

        def junction():
            subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(leaf), str(outside)],
                           check=True, capture_output=True)

        with directory_session(root) as directory:
            with self.assertRaises(OSError):
                root.rename(self.root / "moved_project")
            with directory.new_directory("audio") as audio_parent:
                with self.assertRaises(OSError):
                    (root / "audio").rename(root / "moved_audio")
                write_session_file(audio_parent, "take.wav", lambda stream: stream.write(b"pinned parent"))
            self.assertEqual((root / "audio" / "take.wav").read_bytes(), b"pinned parent")
            with open_session_file(directory, leaf.name) as old:
                write_session_file(directory, leaf.name, lambda stream: stream.write(b"new"))
                self.assertEqual(old.read(), b"old")
                self.assertEqual(leaf.read_bytes(), b"new")
            leaf.unlink()
            for directory_target in (True, False):
                with self.subTest(directory_target=directory_target):
                    if directory_target:
                        leaf.mkdir()
                    else:
                        junction()
                    with self.assertRaises(ValueError):
                        write_session_file(directory, leaf.name, lambda stream: stream.write(b"reject"))
                    leaf.rmdir()

            rename = windows._nt.NtSetInformationFile
            for target_type in ("empty", "nonempty", "junction"):
                with self.subTest(target_type=target_type):
                    leaf.write_bytes(b"regular at preflight")
                    status_codes = []

                    def inject(*args):
                        if args[-1] != 65:
                            return rename(*args)
                        leaf.unlink()
                        if target_type == "junction":
                            junction()
                        else:
                            leaf.mkdir()
                            if target_type == "nonempty":
                                (leaf / "child").write_bytes(b"child")
                        status = rename(*args)
                        status_codes.append(status & 0xFFFFFFFF)
                        return status

                    with mock.patch.object(windows._nt, "NtSetInformationFile", side_effect=inject):
                        if target_type == "junction":
                            write_session_file(directory, leaf.name, lambda stream: stream.write(b"verified source"))
                        else:
                            with self.assertRaises(OSError):
                                write_session_file(directory, leaf.name, lambda stream: stream.write(b"reject"))
                    if target_type == "junction":
                        self.assertEqual(status_codes, [0])
                        self.assertEqual(leaf.read_bytes(), b"verified source")
                        leaf.unlink()
                    else:
                        self.assertEqual(status_codes, [0xC00000BA])
                        if target_type == "nonempty":
                            (leaf / "child").unlink()
                        leaf.rmdir()
                    self.assertEqual(sentinel.read_bytes(), b"external sentinel")

    def test_gpu_rejects_replaced_exchange_root(self) -> None:
        exchange = self.root / "exchange"
        exchange.mkdir()
        (exchange / "take.wav").write_bytes(b"original")
        adapter = LocalGPUModelAdapter(exchange_dir=exchange)
        self.assertEqual(adapter._read_exchange_file_bytes("take.wav"), b"original")
        exchange.rename(self.root / "old_exchange")
        exchange.mkdir()
        (exchange / "take.wav").write_bytes(b"external sentinel")
        with self.assertRaises((RuntimeError, ValueError)):
            adapter._read_exchange_file_bytes("take.wav")
