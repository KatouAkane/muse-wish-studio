"""Explicit local FFmpeg selection and one-frame encoder checks. Never installs programs."""

import hashlib
import hmac
import os
import re
import subprocess
import sys
import tempfile
import threading
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

from .. import providers
from ..safe_fs import directory_session

CODECS = ("h264_nvenc", "libx264")
_NAME = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
_MAX_PROGRAM = 512 << 20
_FRAME = bytes(320 * 192 * 3 // 2)
_WIZARD = threading.Lock()


@dataclass(frozen=True)
class Selection:
    path: Path
    sha256: str | None = None
    codecs: tuple[str, ...] = ()


def _local_path(value):
    if (type(value) is not str or not 1 <= len(value) <= 1024
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError("Invalid FFmpeg path")
    path = Path(value)
    if (not path.is_absolute() or path.name.lower() != _NAME or value.startswith(("//", "\\\\"))
            or any(part in (".", "..") for part in re.split(r"[/\\]", value))):
        raise ValueError("Expected an absolute local FFmpeg path")
    if os.name == "nt":
        import ctypes

        if (not re.fullmatch(r"[A-Za-z]:", path.drive) or ":" in value[2:]
                or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3)):
            raise ValueError("FFmpeg must be on a local drive")
    elif not sys.platform.startswith("linux"):
        raise ValueError("Custom FFmpeg selection requires Windows or Linux")
    return path


def _valid_digest(value):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _path_encoder():
    for entry in os.get_exec_path():
        root = Path(entry)
        if root.is_absolute():
            path = root / _NAME
            if path.is_file() and os.access(path, os.X_OK):
                return Selection(path)
    return None


def select():
    record = providers.local_ffmpeg_config()
    if record is None:
        return _path_encoder()
    if (type(record) is not dict or not _valid_digest(record.get("sha256"))
            or type(record.get("codecs")) is not list or not record["codecs"]
            or any(codec not in CODECS for codec in record["codecs"])):
        raise ValueError("Invalid saved FFmpeg selection")
    path = _local_path(record.get("path"))
    if not path.is_file():
        raise ValueError("Selected FFmpeg is unavailable")
    return Selection(path, record["sha256"], tuple(record["codecs"]))


def _fingerprint(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def _pinned(path):
    """Verify one directory-relative regular file and retain it through process creation."""
    with ExitStack() as stack:
        if os.name == "nt":
            from .. import _windows_fs as win

            directory = stack.enter_context(directory_session(Path(path.anchor)))
            directory = stack.enter_context(directory.directory(path.parts[1:-1]))
            stream = stack.enter_context(win.to_file(directory.open_leaf(path.name, share=1)))
            native = b"MZ"
            spawn = {"executable": str(path)}
        else:
            directory = stack.enter_context(directory_session(path.parent))
            stream = stack.enter_context(os.fdopen(directory.open_file(path.name, os.O_RDONLY), "rb"))
            native = b"\x7fELF"
            spawn = {"executable": f"/proc/self/fd/{stream.fileno()}", "pass_fds": (stream.fileno(),)}
        before = os.fstat(stream.fileno())
        if (not 4 <= before.st_size <= _MAX_PROGRAM or stream.read(len(native)) != native
                or (os.name != "nt" and (not before.st_mode & 0o111 or before.st_mode & 0o022))):
            raise ValueError("Expected a native executable in a trusted installation directory")
        stream.seek(0)
        digest = hashlib.sha256()
        remaining = before.st_size
        while remaining:
            data = stream.read(min(remaining, 1 << 20))
            if not data:
                raise ValueError("FFmpeg changed while being read")
            digest.update(data)
            remaining -= len(data)
        if stream.read(1) or _fingerprint(before) != _fingerprint(os.fstat(stream.fileno())):
            raise ValueError("FFmpeg changed while being read")
        yield digest.hexdigest(), spawn


def environment():
    """Do not pass provider tokens, downloader configuration or loader overrides to FFmpeg."""
    if os.name == "nt":
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ}
        root = env.get("SystemRoot")
        if root:
            env["PATH"] = str(Path(root) / "System32")
        return env
    return {"PATH": os.defpath, "LC_ALL": "C"}


@contextmanager
def launch(selection):
    if selection.sha256 is None:
        # Ordinary system PATH remains opt-in by using the local FFmpeg export button.
        yield {"env": environment()}
        return
    with _pinned(selection.path) as (digest, spawn):
        if not hmac.compare_digest(digest, selection.sha256):
            raise ValueError("FFmpeg 已变更，请重新自检")
        yield {**spawn, "env": environment()}


def _run_probe(path, codec, cwd, spawn):
    args = [str(path), "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output+empty_output_stream",
            "-protocol_whitelist", "pipe", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-video_size", "320x192",
            "-i", "pipe:0", "-frames:v", "1", "-c:v", codec, "-threads", "1", "-f", "null", "-"]
    try:
        result = subprocess.run(args, input=_FRAME, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=8, cwd=cwd, shell=False, env=environment(), **spawn)
        return "passed" if result.returncode == 0 else "unavailable"
    except subprocess.TimeoutExpired:
        return "timeout"
    except OSError:
        return "unavailable"


def wizard(data):
    if type(data) is not dict:
        raise ValueError("Invalid FFmpeg operation")
    action = data.get("action")
    if not _WIZARD.acquire(blocking=False):
        raise TimeoutError("FFmpeg self-check is busy")
    try:
        if action == "reset" and set(data) == {"action"}:
            providers.save_local_ffmpeg(None)
            return {"source": "path", "saved": True}
        keys = {"action", "path"}
        if action == "test_save" and _valid_digest(data.get("sha256")):
            keys.add("sha256")
        elif action != "inspect":
            raise ValueError("Expected an inspected FFmpeg binary")
        if set(data) != keys:
            raise ValueError("Invalid FFmpeg request fields")
        path = _local_path(data["path"])
        with _pinned(path) as (digest, spawn):
            if action == "inspect":
                return {"sha256": digest}
            if not hmac.compare_digest(digest, data["sha256"]):
                raise ValueError("FFmpeg changed since inspection")
            with tempfile.TemporaryDirectory(prefix="musewish-ffmpeg-") as cwd:
                results = {codec: _run_probe(path, codec, cwd, spawn) for codec in CODECS}
            good = [codec for codec in CODECS if results[codec] == "passed"]
            if good:
                providers.save_local_ffmpeg({"path": str(path), "sha256": digest, "codecs": good})
            return {"saved": bool(good), "codecs": results}
    finally:
        _WIZARD.release()
