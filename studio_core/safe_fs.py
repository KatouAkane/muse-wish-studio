"""Unified Symlink/Junction/TOCTOU-Safe Filesystem Primitives for MuseWish Studio (100% MIT Clean-Room).

Enforces end-to-end boundary protection from the raw configured root path down to the live opened
kernel file handle on Windows (`CreateFileW` + `FILE_FLAG_OPEN_REPARSE_POINT` +
`GetFinalPathNameByHandleW`) and POSIX (`O_NOFOLLOW` + `dir_fd` walk).
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import stat
import time
import threading
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from functools import lru_cache
from ctypes import wintypes
from pathlib import Path
from typing import Any, BinaryIO

if os.name == "nt":
    from studio_core import _windows_fs as _win

_FILE_ATTRIBUTE_DIRECTORY = 0x00000010
_FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x00000400)
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5
_ERROR_INVALID_PARAMETER = 87


def resolve_data_root(repo_root: str | Path | None = None) -> Path:
    """Resolves runtime data root (`projects/`, `.venv-gpu`, `.phase2_models`, `.musewish-control`)."""
    base = Path(os.path.abspath(str(repo_root or Path(__file__).resolve().parents[1])))
    explicit = os.environ.get("MUSEWISH_DATA_ROOT", "").strip()
    if explicit:
        return Path(os.path.abspath(explicit))
    proj_env = os.environ.get("MUSEWISH_PROJECTS_DIR", "").strip()
    if proj_env:
        p = Path(os.path.abspath(proj_env))
        return p.parent if p.name.lower() == "projects" else p
    if (base / ".git").exists() or (base / "check.ps1").is_file():
        return base.parent / "musewish-data"
    return base


@lru_cache(maxsize=1)
def _windows_sha256():
    """Windows SHA-256 pseudo-handle, enabled only after a full known-answer check."""
    if os.name != "nt":
        return None
    try:
        bcrypt = ctypes.WinDLL("bcrypt.dll", winmode=0x800)  # System32 only
        compute = bcrypt.BCryptHash
        compute.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG,
                            ctypes.c_char_p, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG]
        compute.restype = wintypes.LONG
        output = ctypes.create_string_buffer(32)
        # BCRYPT_SHA256_ALG_HANDLE is an immutable pseudo-handle on Windows 10+.
        if compute(0x41, None, 0, b"abc", 3, output, 32) == 0 and output.raw == hashlib.sha256(b"abc").digest():
            return compute
    except (AttributeError, OSError):
        pass
    return None


_scratch=threading.local()


def read_for_digest(stream: BinaryIO, *, limit: int | None = None):
    """Borrow a thread-private buffer until the next read on this thread.

    Large files stay transient. Read through EOF and check both truncation
    and growth. Never expose these mutable bytes to a cache or another task.
    """
    size=os.fstat(stream.fileno()).st_size
    if limit is not None and size>limit:
        raise ValueError("Audio file exceeds digest budget")
    if not (65536 <= size <= 20<<20):
        data=stream.read(size+1)
        if len(data)!=size:
            raise ValueError("Audio file length changed")
        return data
    field="short" if size<=10<<20 else "long"
    buf=getattr(_scratch,field,None)
    if buf is None or len(buf)!=size:
        buf=bytearray(size)
        setattr(_scratch,field,buf)
    if stream.readinto(buf)!=size or stream.read(1):
        raise ValueError("Audio file length changed")
    return buf


def sha256_bytes(data: bytes | bytearray) -> str:
    """Digest every byte, including embedded NULs, with a portable fallback."""
    if isinstance(data, (bytes, bytearray)) and (1 << 16) <= len(data) <= 0xffffffff:
        compute = _windows_sha256()
        if compute:
            output = ctypes.create_string_buffer(32)
            source = data if isinstance(data,bytes) else (ctypes.c_char * len(data)).from_buffer(data)
            if compute(0x41, None, 0, source, len(data), output, 32) == 0:
                return output.raw.hex()
    return hashlib.sha256(data).hexdigest()


if os.name == "nt":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE

    _kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetExitCodeProcess.restype = wintypes.BOOL


def is_pid_alive(pid: int) -> bool:
    """Returns True if a local OS process with `pid` appears to be alive."""
    try:
        pid_int = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    if pid_int == os.getpid():
        return True

    if os.name == "nt":
        handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid_int)
        if not handle:
            err = ctypes.get_last_error()
            if err == _ERROR_ACCESS_DENIED:
                return True
            if err == _ERROR_INVALID_PARAMETER:
                return False
            return False
        try:
            exit_code = wintypes.DWORD(0)
            if not _kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return int(exit_code.value) == _STILL_ACTIVE
        finally:
            _kernel32.CloseHandle(handle)

    try:
        os.kill(pid_int, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def is_reparse_or_symlink(path: str | Path) -> bool:
    """Returns True if `path` is a symlink or Windows NTFS junction/reparse point."""
    p = Path(path)
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    if getattr(st, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT:
        return True
    if hasattr(p, "is_junction"):
        try:
            if p.is_junction():
                return True
        except OSError:
            return True
    return False


def _normalize_rel_parts(rel_path: str | Path, *, allow_empty: bool = False) -> tuple[str, ...]:
    raw_str = str(rel_path)
    if "\x00" in raw_str:
        raise ValueError("NUL byte blocked in path.")
    if raw_str.startswith(("/", "\\")):
        raise ValueError(f"Absolute or leading-slash path blocked: '{raw_str}'.")
    p = Path(raw_str)
    if p.is_absolute() or p.drive:
        raise ValueError(f"Absolute path blocked: '{raw_str}'.")
    parts: list[str] = []
    for part in p.parts:
        if part in ("", ".", ".."):
            if part == "." and allow_empty and len(p.parts) == 1:
                continue
            raise ValueError(f"Path traversal or dot segment blocked: '{part}'.")
        if "\x00" in part or ":" in part:
            raise ValueError(f"Invalid path segment blocked: '{part}'.")
        parts.append(part)
    if not allow_empty and not parts:
        raise ValueError("Relative path cannot be empty.")
    return tuple(parts)


def assert_safe_root_dir(
    raw_root: str | Path,
    *,
    allow_missing: bool = False,
    check_posix_world_writable: bool = False,
) -> Path:
    """Validates a configured root directory starting from its ORIGINAL unresolved path chain.

    Rejects any symlink/junction on the configured path itself or any existing ancestor component.
    """
    raw = Path(raw_root)
    if "\x00" in str(raw):
        raise ValueError("NUL byte blocked in root path.")
    abs_unres = Path(os.path.abspath(str(raw)))

    if os.name == "nt":
        try:
            with directory_session(abs_unres):
                return abs_unres
        except FileNotFoundError:
            if allow_missing:
                return abs_unres
            raise
        except NotADirectoryError as exc:
            raise ValueError(f"Configured root path is not a directory: '{abs_unres}'.") from exc

    # Walk every existing component from filesystem root down to the configured target BEFORE resolving
    chain = list(reversed(abs_unres.parents)) + [abs_unres]
    for comp in chain:
        if comp == comp.parent:
            # Filesystem root anchor (e.g. C:\ or /)
            continue
        if is_reparse_or_symlink(comp):
            raise ValueError(f"Symlink or reparse point blocked in root path chain at '{comp.name}'.")

    if not abs_unres.exists():
        if allow_missing:
            return abs_unres
        raise FileNotFoundError(f"Configured root directory does not exist: '{abs_unres}'.")

    if not abs_unres.is_dir():
        raise ValueError(f"Configured root path is not a directory: '{abs_unres}'.")

    if check_posix_world_writable and os.name != "nt":
        st = os.lstat(abs_unres)
        if st.st_mode & stat.S_IWOTH:
            raise ValueError(f"World-writable root directory blocked: '{abs_unres}'.")

    real_root = Path(os.path.realpath(str(abs_unres)))
    if is_reparse_or_symlink(real_root):
        raise ValueError(f"Symlink or reparse point blocked at resolved root '{real_root.name}'.")
    return real_root


def assert_safe_descendant(
    raw_root: str | Path,
    candidate: str | Path,
    *,
    allow_equal: bool = False,
) -> Path:
    """Verifies `candidate` stays strictly under `raw_root` and traverses zero symlinks/junctions."""
    root_real = assert_safe_root_dir(raw_root, allow_missing=True)
    cand_abs = Path(os.path.abspath(str(candidate)))
    try:
        rel = cand_abs.relative_to(root_real)
    except ValueError:
        # Also test relative to raw absolute root when case/short-name differs on Windows
        raw_abs = Path(os.path.abspath(str(raw_root)))
        try:
            rel = cand_abs.relative_to(raw_abs)
        except ValueError as exc:
            raise ValueError(f"Path traversal blocked outside root '{root_real.name}'.") from exc

    if not allow_equal and not rel.parts:
        raise ValueError("Path cannot point directly to the root directory.")

    if os.name == "nt":
        if rel.parts:
            parts = _normalize_rel_parts(rel)
            try:
                with directory_session(root_real) as root, root.directory(parts[:-1]) as parent:
                    handle = parent.open_leaf(parts[-1], access=_win.READ_ATTRIBUTES, directory=None)
                    _win.close(handle)
            except FileNotFoundError:
                pass
            except NotADirectoryError as exc:
                raise ValueError("Artifact parent is not a directory.") from exc
        return root_real / rel

    cur = root_real
    for part in rel.parts:
        if part in ("", ".", "..") or "\x00" in part or ":" in part:
            raise ValueError(f"Invalid path segment '{part}'.")
        cur = cur / part
        if is_reparse_or_symlink(cur):
            raise ValueError(f"Symlink or reparse point blocked at '{cur.name}'.")

    resolved = Path(os.path.realpath(str(cur)))
    if not resolved.is_relative_to(root_real) or (not allow_equal and resolved == root_real):
        raise ValueError("Resolved path escapes boundary.")
    return resolved


def atomic_replace_with_retry(src: str | Path, dst: str | Path, retries: int = 12) -> None:
    """Performs `os.replace` with brief backoff for transient Windows reader locks."""
    src_p = Path(src)
    dst_p = Path(dst)
    if os.name == "nt":
        root = Path(os.path.commonpath((src_p.absolute().parent, dst_p.absolute().parent)))
        safe_replace_within(root, src_p.absolute().relative_to(root), dst_p.absolute().relative_to(root))
        return
    if is_reparse_or_symlink(src_p):
        raise ValueError(f"Symlink or reparse point blocked at replace source '{src_p.name}'.")
    if is_reparse_or_symlink(dst_p):
        raise ValueError(f"Symlink or reparse point blocked at replace target '{dst_p.name}'.")
    last_exc: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src_p, dst_p)
            return
        except PermissionError as exc:
            last_exc = exc
            time.sleep(0.015 * (attempt + 1))
    if last_exc is not None:
        raise last_exc




def _posix_open_verified_file(
    raw_root: str | Path,
    rel_path: str | Path,
    *,
    write_create_new: bool = False,
    max_bytes: int | None = None,
) -> BinaryIO:
    root_real = assert_safe_root_dir(raw_root, allow_missing=False)
    parts = _normalize_rel_parts(rel_path, allow_empty=False)
    o_nofollow = getattr(os, "O_NOFOLLOW", 0)
    o_dir = getattr(os, "O_DIRECTORY", 0)
    dir_fd = os.open(str(root_real), os.O_RDONLY | o_dir | o_nofollow)
    try:
        for seg in parts[:-1]:
            next_fd = os.open(seg, os.O_RDONLY | o_dir | o_nofollow, dir_fd=dir_fd)
            os.close(dir_fd)
            dir_fd = next_fd
        flags = (os.O_CREAT | os.O_EXCL | os.O_RDWR | o_nofollow) if write_create_new else (os.O_RDONLY | o_nofollow)
        file_fd = os.open(parts[-1], flags, 0o600, dir_fd=dir_fd)
        try:
            st = os.fstat(file_fd)
            if not stat.S_ISREG(st.st_mode):
                raise ValueError(f"Non-regular file blocked: '{parts[-1]}'.")
            if not write_create_new and max_bytes is not None and st.st_size > int(max_bytes):
                raise ValueError(f"File '{parts[-1]}' exceeds size limit ({int(max_bytes)} bytes).")
            return os.fdopen(file_fd, "w+b" if write_create_new else "rb")
        except Exception:
            os.close(file_fd)
            raise
    finally:
        os.close(dir_fd)


def safe_mkdir_within(raw_root: str | Path, rel_dir: str | Path) -> Path:
    """Safely creates and verifies a nested directory strictly inside `raw_root` (zero reparse traversal)."""
    if os.name == "nt":
        with directory_session(raw_root) as root, root.directory(_normalize_rel_parts(rel_dir), create=True):
            return Path(os.path.abspath(raw_root)) / rel_dir
    root_real = assert_safe_root_dir(raw_root, allow_missing=False)
    parts = _normalize_rel_parts(rel_dir, allow_empty=False)
    cur = root_real
    for part in parts:
        cur = cur / part
        if is_reparse_or_symlink(cur):
            raise ValueError(f"Symlink or reparse point blocked at '{part}'.")
        if not cur.exists():
            try:
                os.mkdir(cur)
            except FileExistsError:
                pass
        if is_reparse_or_symlink(cur) or not cur.is_dir():
            raise ValueError(f"Unsafe or non-directory path at '{part}'.")
    return assert_safe_descendant(root_real, cur, allow_equal=False)


def safe_open_read_binary(
    raw_root: str | Path,
    rel_path: str | Path,
    *,
    max_bytes: int | None = None,
) -> BinaryIO:
    """Opens a verified regular file strictly inside `raw_root` through a single TOCTOU-checked handle."""
    if os.name == "nt":
        with directory_session(raw_root) as root:
            return open_session_file(root, rel_path, max_bytes=max_bytes)
    return _posix_open_verified_file(raw_root, rel_path, write_create_new=False, max_bytes=max_bytes)


def safe_open_exclusive_write_binary(
    raw_root: str | Path,
    rel_path: str | Path,
) -> BinaryIO:
    """Atomically creates (`CREATE_NEW`/`O_EXCL`) and verifies a new writable file handle strictly inside `raw_root`."""
    if os.name == "nt":
        parts = _normalize_rel_parts(rel_path)
        with directory_session(raw_root) as root, root.directory(parts[:-1]) as parent:
            return _win.to_file(parent.open_leaf(parts[-1], access=_win.READ | _win.WRITE,
                                                  disposition=_win.CREATE_NEW), writable=True)
    return _posix_open_verified_file(raw_root, rel_path, write_create_new=True)


def safe_read_bytes(
    raw_root: str | Path,
    rel_path: str | Path,
    *,
    max_bytes: int | None = None,
) -> bytes:
    """Reads bounded bytes strictly from a single handle-verified file inside `raw_root`."""
    with safe_open_read_binary(raw_root, rel_path, max_bytes=max_bytes) as fh:
        if max_bytes is None:
            return fh.read()
        raw = fh.read(int(max_bytes) + 1)
        if len(raw) > max_bytes:
            raise ValueError(f"File '{rel_path}' exceeded read limit ({max_bytes} bytes) while reading.")
        return raw


def safe_read_text(
    raw_root: str | Path,
    rel_path: str | Path,
    *,
    max_bytes: int | None = None,
    encoding: str = "utf-8",
) -> str:
    return safe_read_bytes(raw_root, rel_path, max_bytes=max_bytes).decode(encoding)


def safe_write_via_callback_atomic(
    raw_root: str | Path,
    rel_path: str | Path,
    writer_fn: Callable[[BinaryIO], None],
) -> Path:
    """Writes a file via an exclusive handle-verified temp file strictly inside `raw_root`, then replaces atomically."""
    if os.name == "nt":
        with directory_session(raw_root) as root:
            write_session_file(root, rel_path, writer_fn)
        return Path(os.path.abspath(raw_root)) / rel_path
    root_real = assert_safe_root_dir(raw_root, allow_missing=False)
    parts = _normalize_rel_parts(rel_path, allow_empty=False)
    if len(parts) > 1:
        safe_mkdir_within(root_real, Path(*parts[:-1]))
    parent_rel = Path(*parts[:-1]) if len(parts) > 1 else Path()
    tmp_name = f".{parts[-1]}.{uuid.uuid4().hex[:8]}.tmp"
    tmp_rel = (parent_rel / tmp_name) if len(parts) > 1 else Path(tmp_name)
    tmp_abs = root_real / tmp_rel
    dst_abs = assert_safe_descendant(root_real, root_real / Path(*parts), allow_equal=False)

    try:
        with safe_open_exclusive_write_binary(root_real, tmp_rel) as fh:
            writer_fn(fh)
            fh.flush()
            os.fsync(fh.fileno())
        # Re-verify target is not a symlink/junction right before atomic replace
        assert_safe_descendant(root_real, dst_abs, allow_equal=False)
        atomic_replace_with_retry(tmp_abs, dst_abs)
        return dst_abs
    finally:
        if tmp_abs.exists() and not is_reparse_or_symlink(tmp_abs):
            try:
                tmp_abs.unlink()
            except OSError:
                pass


def safe_write_bytes_atomic(
    raw_root: str | Path,
    rel_path: str | Path,
    data: bytes,
) -> Path:
    """Atomically writes `data` through a verified exclusive handle strictly inside `raw_root`."""
    return safe_write_via_callback_atomic(raw_root, rel_path, lambda fh: fh.write(data))


def safe_write_text_atomic(
    raw_root: str | Path,
    rel_path: str | Path,
    text: str,
    *,
    encoding: str = "utf-8",
) -> Path:
    return safe_write_bytes_atomic(raw_root, rel_path, text.encode(encoding))


def safe_copy_file_verified(
    src_root: str | Path,
    src_rel: str | Path,
    dst_root: str | Path,
    dst_rel: str | Path,
    *,
    expected_sha256: str | None = None,
    max_bytes: int | None = None,
) -> dict[str, Any]:
    """Copies a file via verified single read handle -> SHA-256 verification -> verified atomic write handle."""
    raw = safe_read_bytes(src_root, src_rel, max_bytes=max_bytes)
    actual_sha = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and actual_sha != str(expected_sha256).lower():
        raise ValueError(
            f"SHA-256 mismatch while copying '{src_rel}': expected {expected_sha256}, got {actual_sha}."
        )
    dst_path = safe_write_bytes_atomic(dst_root, dst_rel, raw)
    return {"path": str(dst_path), "bytes": len(raw), "sha256": actual_sha}


@contextmanager
def directory_session(raw_root: str | Path, *, expected=None, create: bool = False):
    """Open one directory identity for the duration of an operation."""
    if os.name == "nt":
        with _win.root_directory(Path(raw_root), create=create) as directory:
            if expected is not None and directory.identity != tuple(expected):
                raise ValueError(f"Configured root identity changed: {raw_root}")
            yield directory
    else:
        from studio_core._posix_fs import root_directory
        with root_directory(Path(raw_root), create=create) as directory:
            if expected is not None and directory.identity != tuple(expected):
                raise ValueError(f"Configured root identity changed: {raw_root}")
            yield directory


def open_session_file(root, rel_path: str | Path, *, max_bytes: int | None = None) -> BinaryIO:
    parts = _normalize_rel_parts(rel_path)
    with root.directory(parts[:-1]) as parent:
        if os.name == "nt":
            fh = _win.to_file(parent.open_leaf(parts[-1]))
        else:
            fh = os.fdopen(parent.open_file(parts[-1], os.O_RDONLY), "rb")
        try:
            if max_bytes is not None and os.fstat(fh.fileno()).st_size > max_bytes:
                raise ValueError(f"File '{rel_path}' exceeds size limit ({max_bytes} bytes)")
            return fh
        except BaseException:
            fh.close()
            raise


def write_session_file(root, rel_path: str | Path, writer_fn: Callable[[BinaryIO], None]) -> None:
    parts = _normalize_rel_parts(rel_path)
    temporary = f".{parts[-1]}.{uuid.uuid4().hex}.tmp"
    with root.directory(parts[:-1], create=True) as parent:
        if os.name == "nt":
            source = parent.open_leaf(temporary, access=_win.READ | _win.WRITE | _win.DELETE,
                                      disposition=_win.CREATE_NEW)
            with _win.to_file(source, writable=True) as fh:
                try:
                    writer_fn(fh)
                    fh.flush()
                    os.fsync(fh.fileno())
                    parent.rename(source, parts[-1], replace=True)
                except BaseException:
                    try:
                        _win.dispose(source)
                    except OSError:
                        pass
                    raise
        else:
            with os.fdopen(parent.open_file(temporary, os.O_EXCL | os.O_CREAT | os.O_WRONLY), "wb") as fh:
                try:
                    writer_fn(fh)
                    fh.flush()
                    os.fsync(fh.fileno())
                    parent.rename_from(parent, temporary, parts[-1], replace=True)
                finally:
                    try:
                        parent.remove(temporary)
                    except FileNotFoundError:
                        pass


def safe_replace_within(raw_root: str | Path, source_rel: str | Path, target_rel: str | Path, *,
                        directory: bool = False, replace: bool = True, expected=None,
                        expected_root=None) -> None:
    with directory_session(raw_root, expected=expected_root) as root:
        replace_session_entry(root, source_rel, target_rel, directory=directory, replace=replace, expected=expected)


def replace_session_entry(root, source_rel: str | Path, target_rel: str | Path, *,
                          directory: bool = False, replace: bool = True, expected=None) -> None:
    source, target = _normalize_rel_parts(source_rel), _normalize_rel_parts(target_rel)
    with root.directory(source[:-1]) as src, root.directory(target[:-1]) as dst:
        if os.name == "nt":
            access = _win.DELETE | _win.READ_ATTRIBUTES | (_win.LIST_DIRECTORY if directory else 0)
            handle = src.open_leaf(source[-1], access=access,
                                   share=_win.SHARE_PINNED, directory=directory)
            try:
                if expected is not None and _win.identity(handle) != tuple(expected):
                    raise ValueError("Publication source directory identity changed")
                if directory:
                    _verify_tree(_win.Directory(handle, src.ancestry))
                dst.rename(handle, target[-1], replace=replace)
            finally:
                _win.close(handle)
        else:
            if directory:
                with src.directory(source[-1:]) as staged:
                    if expected is not None and staged.identity != tuple(expected):
                        raise ValueError("Publication source directory identity changed")
                    _verify_tree(staged)
            dst.rename_from(src, source[-1], target[-1], replace=replace)


def _verify_tree(root) -> None:
    for name in root.names():
        if os.name == "nt":
            # Open and validate every entry once. The handle pins the same
            # identity during descent, including the reparse-point check.
            handle = root.open_leaf(name, access=_win.LIST_DIRECTORY | _win.READ_ATTRIBUTES,
                                    share=_win.SHARE_PINNED, directory=None)
            try:
                if _win.attributes(handle) & _win.ATTR_DIRECTORY:
                    _verify_tree(_win.Directory(handle, root.ancestry))
            finally:
                _win.close(handle)
            continue
        try:
            with root.directory((name,)) as child:
                _verify_tree(child)
        except NotADirectoryError:
            with open_session_file(root, name):
                pass


def safe_remove_within(raw_root: str | Path, rel_path: str | Path, *, recursive: bool = False,
                       missing_ok: bool = False, expected=None, expected_root=None) -> None:
    parts = _normalize_rel_parts(rel_path)
    try:
        with directory_session(raw_root, expected=expected_root) as root, root.directory(parts[:-1]) as parent:
            parent.remove(parts[-1], expected=expected, recursive=recursive)
    except FileNotFoundError:
        if not missing_ok:
            raise


@contextmanager
def session_lock(root, name: str, *, timeout: float = 6, shared: bool = False, create: bool = True):
    if os.name == "nt":
        with _win.byte_lock(root, name, timeout=timeout, shared=shared, create=create) as locked:
            yield locked
    else:
        from studio_core._posix_fs import byte_lock
        with byte_lock(root, name, timeout=timeout, shared=shared, create=create) as locked:
            yield locked
