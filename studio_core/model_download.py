"""One audited VAE, explicit local download, per-source verified byte publication."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
from threading import Event, Lock, Thread
import time

from . import model_download_transport as transport
from .model_resume_protocol import ResumeDecision, decide_resume
from .safe_fs import directory_session, open_session_file, session_lock, write_session_file


_SOURCE_TREE = Path(__file__).resolve().parents[1]
_CHECKPOINT_STEP = 4 << 20
_HEX = re.compile(r"[a-f0-9]{64}", re.ASCII)
_ETAG = re.compile(r'"[!#-~]{1,128}"', re.ASCII)
_PART = "payload.part"
_STATE = "state.json"


@dataclass(frozen=True)
class Artifact:
    size: int = transport.SIZE
    digest: str = transport.DIGEST
    final: str = "diffusion_pytorch_model.safetensors"


@dataclass(frozen=True)
class Partial:
    offset: int
    etag: str
    resource: str
    digest: str


def _fail(reason):
    raise transport.TransferError(reason)


def _same(a, b):
    return hmac.compare_digest(a, b)


def _headers(fields):
    result = {}
    for k, v in fields:
        name = k.lower()
        if name in result or not isinstance(v, str) or not v.isascii() or len(v) > 512:
            _fail("response_rejected")
        if any(ord(c) < 32 and c != "\t" or ord(c) == 127 for c in v):
            _fail("response_rejected")
        result[name] = v.strip(" \t")
    if ("transfer-encoding" in result or result.get("content-encoding", "identity").lower() != "identity"
            or result.get("content-type", "application/octet-stream").lower() != "application/octet-stream"):
        _fail("response_rejected")
    return result


def _length_hash(stream, size, stop):
    stream.seek(0)
    digest = hashlib.sha256()
    taken = 0
    while taken < size:
        if stop():
            raise transport.TransferCancelled("cancelled")
        data = stream.read(min(transport.PART_SIZE, size - taken))
        if not data:
            _fail("local_file_changed")
        digest.update(data)
        taken += len(data)
    return digest


@contextmanager
def _private_stage(models, source, *, create=False):
    parts = (".musewish-parts", transport.MODEL_ID, source.key)
    if os.name == "nt":
        with models.directory(parts, create=create) as stage:
            yield stage
        return
    # Keep each directory handle while descending. Existing unsafe directories
    # are refused rather than chmodded; only newly created entries get 0700.
    with ExitStack() as pins:
        current = models
        for name in parts:
            if create:
                try:
                    os.mkdir(name, mode=0o700, dir_fd=current.fd)
                except FileExistsError:
                    pass
            current = pins.enter_context(current.directory((name,)))
            info = os.fstat(current.fd)
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                _fail("unsafe_stage_permissions")
        yield current


@contextmanager
def _part(stage):
    if os.name == "nt":
        from . import _windows_fs as win

        leaf = stage.open_leaf(_PART, access=win.READ | win.WRITE | win.DELETE,
                               share=1, disposition=win.OPEN_OR_CREATE)
        stream = win.to_file(leaf, writable=True)
        with stream:
            yield stream, win.identity(win.file_handle(stream))
    else:
        with os.fdopen(stage.open_file(_PART, os.O_CREAT | os.O_RDWR), "r+b") as stream:
            info = os.fstat(stream.fileno())
            if info.st_nlink != 1 or info.st_mode & 0o077:
                _fail("local_file_changed")
            yield stream, (info.st_dev, str(info.st_ino))


def _load_part(stage, part, identity, artifact, stop):
    try:
        with open_session_file(stage, _STATE, max_bytes=2048) as state:
            record = json.loads(state.read(2049))
    except (FileNotFoundError, OSError, TypeError, ValueError):
        return None, None
    if not isinstance(record, dict) or record.get("identity") != list(identity):
        return None, None
    size = record.get("offset")
    if (type(size) is not int or not 0 < size <= artifact.size
            or not all(isinstance(record.get(k), str) for k in ("digest", "etag", "resource"))
            or not _HEX.fullmatch(record["digest"]) or not _HEX.fullmatch(record["resource"])
            or not _ETAG.fullmatch(record["etag"]) or record.get("artifact") != artifact.digest):
        return None, None
    on_disk = os.fstat(part.fileno()).st_size
    if not size <= on_disk <= artifact.size:
        return None, None
    current = _length_hash(part, size, stop)
    if not _same(current.hexdigest(), record["digest"]):
        return None, None
    part.truncate(size)
    return Partial(size, record["etag"], record["resource"], record["digest"]), current


def _forget_checkpoint(stage):
    try:
        stage.remove(_STATE)
    except FileNotFoundError:
        pass


def _checkpoint(stage, part, identity, artifact, count, etag, resource, digest):
    if not count or etag is None:
        return
    part.flush()
    os.fsync(part.fileno())
    record = {"artifact": artifact.digest, "identity": identity, "offset": count,
              "etag": etag, "resource": resource, "digest": digest.hexdigest()}
    write_session_file(stage, _STATE, lambda dst: dst.write(json.dumps(record).encode("ascii")))


def _complete(directory, artifact, stop):
    try:
        with open_session_file(directory, artifact.final) as file:
            if os.fstat(file.fileno()).st_size == artifact.size:
                digest = _length_hash(file, artifact.size, stop).hexdigest()
                if not file.read(1) and _same(digest, artifact.digest):
                    return True
    except FileNotFoundError:
        return False
    _fail("existing_file_conflict")


def _publish(directory, stage, part, identity, artifact, stop, guard):
    part.flush()
    os.fsync(part.fileno())
    digest = _length_hash(part, artifact.size, stop).hexdigest()
    if part.read(1) or not _same(digest, artifact.digest):
        part.truncate(0)
        _fail("digest_mismatch")
    with guard():
        if stop():
            raise transport.TransferCancelled("cancelled")
        if os.name == "nt":
            from . import _windows_fs as win

            handle = win.file_handle(part)
            if win.identity(handle) != identity:
                _fail("local_file_changed")
            directory.rename(handle, artifact.final, replace=False)
        else:
            now = os.stat(_PART, dir_fd=stage.fd, follow_symlinks=False)
            if (now.st_dev, str(now.st_ino)) != identity or now.st_nlink != 1:
                _fail("local_file_changed")
            os.link(_PART, artifact.final, src_dir_fd=stage.fd, dst_dir_fd=directory.fd, follow_symlinks=False)
            os.fsync(directory.fd)
            stage.remove(_PART, expected=identity)
    _forget_checkpoint(stage)


class ModelDownload:
    def __init__(self, data_root, *, artifact=Artifact(), sources=transport.SOURCES,
                 wire=transport.Wire, clock=time.monotonic):
        self.root = Path(os.path.abspath(data_root))
        self.artifact, self.sources = artifact, sources
        self._clock, self._wire = clock, wire
        self._job, self._wires = None, []
        self._lock = Lock()
        self._stop = Event()
        self._state = {"state": "idle", "bytes": 0, "source": None, "reason": None}

    def snapshot(self):
        with self._lock:
            return {**self._state, "id": transport.MODEL_ID,
                    "size": self.artifact.size, "sha256": self.artifact.digest}

    def _set(self, **updates):
        with self._lock:
            self._state.update(updates)

    def start(self):
        with self._lock:
            self._wires[:] = [reader for reader in self._wires if reader.alive]
            if (self._job and self._job.is_alive()) or self._wires:
                return False
            self._stop = Event()
            self._state = {"state": "running", "bytes": 0, "source": self.sources[0].key, "reason": None}
            self._job = Thread(target=self._run, daemon=True, name="muse-model-download")
            self._job.start()
            return True

    def cancel(self):
        with self._lock:
            if self._job and self._job.is_alive() and self._state["state"] == "running":
                self._stop.set()
                self._state["state"] = "cancelling"

    @contextmanager
    def _publishing(self):
        with self._lock:
            if self._stop.is_set():
                raise transport.TransferCancelled("cancelled")
            yield
            self._state.update(state="verified", bytes=self.artifact.size, reason=None)

    def _make_wire(self, source, resume):
        reader = self._wire(source, resume.offset if resume else 0, resume.etag if resume else None,
                            resume.resource if resume else None, clock=self._clock)
        with self._lock:
            self._wires.append(reader)
        return reader

    def _run(self):
        deadline = self._clock() + 3600
        stop = self._stop.is_set
        try:
            resolved_root = self.root.resolve()
            if resolved_root == _SOURCE_TREE or resolved_root.is_relative_to(_SOURCE_TREE):
                _fail("external_data_root_required")
            with directory_session(self.root) as root:
                try:
                    with root.directory((".phase2_models", "ACE-Step", ".git")):
                        pass
                except FileNotFoundError:
                    _fail("ace_step_not_initialized")
                with (root.directory((".phase2_models",)) as models,
                      session_lock(models, ".musewish-models.lock", timeout=.1),
                      models.directory(("ACE-Step", "checkpoints", "vae"), create=True) as directory):
                    if _complete(directory, self.artifact, stop):
                        self._clear_parts(models)
                        self._set(state="verified", bytes=self.artifact.size, source=None, reason=None)
                        return
                    last = None
                    for source in self.sources:
                        if stop():
                            raise transport.TransferCancelled("cancelled")
                        self._set(source=source.key, bytes=0, resumed=False, reason=last)
                        try:
                            with _private_stage(models, source, create=True) as stage:
                                self._download(directory, stage, source, deadline, stop)
                            self._clear_parts(models)
                            self._set(state="verified", bytes=self.artifact.size, reason=None)
                            return
                        except transport.TransferCancelled:
                            raise
                        except transport.TransferError as exc:
                            last = str(exc)
                            if last not in {"stalled", "unreachable", "redirect_rejected",
                                            "response_rejected", "source_unavailable"}:
                                raise
                    _fail(last or "source_unavailable")
        except transport.TransferCancelled:
            self._set(state="paused", reason="cancelled")
        except transport.TransferError as exc:
            reason = str(exc)
            self._set(state="paused" if reason in {"stalled", "total_timeout"} else "failed", reason=reason)
        except TimeoutError:
            self._set(state="failed", reason="model_storage_busy")
        except (OSError, ValueError, RuntimeError):
            if self.snapshot()["state"] != "verified":
                self._set(state="failed", reason="local_storage_error")

    def _clear_parts(self, models):
        """After a verified result, drop only our fixed staging leaves for both sources."""
        for source in self.sources:
            try:
                with _private_stage(models, source) as stage:
                    for entry in (_PART, _STATE):
                        try:
                            stage.remove(entry)
                        except (OSError, ValueError):
                            pass
            except (OSError, ValueError, transport.TransferError):
                pass

    def _download(self, directory, stage, source, deadline, stop):
        artifact = self.artifact
        with _part(stage) as (file, identity):
            resume, digest = _load_part(stage, file, identity, artifact, stop)
            if resume and resume.offset == artifact.size:
                _publish(directory, stage, file, identity, artifact, stop, self._publishing)
                return
            for _ in range(2):
                with self._make_wire(source, resume) as wire:
                    kind, head = wire.receive(stop, deadline)
                    if kind != "headers":
                        _fail("response_rejected")
                    status, fields, resource = head
                    if status in {403, 404, 408, 429} or status >= 500:
                        _fail("source_unavailable")
                    headers = _headers(fields)
                    if resume and (status in {200, 416} or resource != resume.resource):
                        # Never append a full body or transfer a validator to another object.
                        resume = None
                        continue
                    if resume:
                        decision = decide_resume(expected_size=artifact.size, expected_sha256=artifact.digest,
                                                 verified_offset=resume.offset, strong_etag=resume.etag,
                                                 status=status, headers=fields)
                        if decision is not ResumeDecision.APPEND_EXACT_SUFFIX:
                            resume = None
                            continue
                        count, etag = resume.offset, resume.etag
                        self._set(bytes=count, resumed=True)
                    else:
                        if status != 200 or "content-range" in headers or headers.get("content-length") != str(artifact.size):
                            _fail("response_rejected")
                        _forget_checkpoint(stage)
                        file.seek(0)
                        file.truncate(0)
                        candidate = headers.get("etag", "")
                        etag = candidate if _ETAG.fullmatch(candidate) else None
                        count, digest = 0, hashlib.sha256()
                    saved = count
                    wire.accept_body()
                    try:
                        while True:
                            kind, data = wire.receive(stop, deadline)
                            if kind == "eof":
                                if count != artifact.size:
                                    _fail("source_unavailable")
                                break
                            if (kind != "data" or type(data) is not bytes
                                    or not 0 < len(data) <= min(transport.PART_SIZE, artifact.size - count)):
                                _fail("response_rejected")
                            file.write(data)
                            count += len(data)
                            digest.update(data)
                            wire.made_progress()
                            self._set(bytes=count)
                            if count - saved >= _CHECKPOINT_STEP:
                                _checkpoint(stage, file, identity, artifact, count, etag, resource, digest)
                                saved = count
                    except transport.TransferError:
                        if etag is None:
                            # Without a strong validator these bytes cannot be reused.
                            file.truncate(0)
                            file.flush()
                        else:
                            _checkpoint(stage, file, identity, artifact, count, etag, resource, digest)
                        raise
                    _checkpoint(stage, file, identity, artifact, count, etag, resource, digest)
                    _publish(directory, stage, file, identity, artifact, stop, self._publishing)
                    return
        _fail("response_rejected")
