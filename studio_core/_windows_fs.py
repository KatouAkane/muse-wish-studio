"""Handle-relative filesystem and locking operations for local Windows volumes."""

from __future__ import annotations

import ctypes
import msvcrt
import os
import time
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as win
from pathlib import Path


_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_nt = ctypes.WinDLL("ntdll")

SHARE_ALL = 7
SHARE_PINNED = 3
READ = 0x80000000
WRITE = 0x40000000
DELETE = 0x00010000
LIST_DIRECTORY = 1
READ_ATTRIBUTES = 0x80
SYNCHRONIZE = 0x00100000
ATTR_DIRECTORY = 0x10
ATTR_REPARSE = 0x400
OPEN_EXISTING = 1
CREATE_NEW = 2
OPEN_OR_CREATE = 3


class _UnicodeString(ctypes.Structure):
    _fields_ = [("length", win.USHORT), ("capacity", win.USHORT), ("buffer", ctypes.c_void_p)]


class _ObjectAttributes(ctypes.Structure):
    _fields_ = [
        ("size", win.ULONG), ("parent", win.HANDLE),
        ("name", ctypes.POINTER(_UnicodeString)), ("flags", win.ULONG),
        ("security", ctypes.c_void_p), ("quality", ctypes.c_void_p),
    ]


class _IoStatus(ctypes.Structure):
    _fields_ = [("status_or_pointer", ctypes.c_void_p), ("information", ctypes.c_size_t)]


class _FileId(ctypes.Structure):
    _fields_ = [("volume", ctypes.c_uint64), ("file", ctypes.c_ubyte * 16)]


class _AttributeTag(ctypes.Structure):
    _fields_ = [("attributes", win.DWORD), ("tag", win.DWORD)]


class _Rename(ctypes.Structure):
    _fields_ = [
        ("flags", win.ULONG), ("parent", win.HANDLE), ("name_length", win.ULONG),
        ("name", win.WCHAR * 1),
    ]


class _DirEntry(ctypes.Structure):
    _fields_ = [
        ("next", win.ULONG), ("index", win.ULONG),
        ("created", ctypes.c_int64), ("accessed", ctypes.c_int64),
        ("written", ctypes.c_int64), ("changed", ctypes.c_int64),
        ("size", ctypes.c_int64), ("allocated", ctypes.c_int64),
        ("attributes", win.ULONG), ("name_length", win.ULONG), ("ea_size", win.ULONG),
        ("short_length", ctypes.c_ubyte), ("short_name", win.WCHAR * 12),
        ("file_id", ctypes.c_int64), ("name", win.WCHAR * 1),
    ]


class _Overlapped(ctypes.Structure):
    _fields_ = [
        ("internal", ctypes.c_size_t), ("internal_high", ctypes.c_size_t),
        ("offset", win.DWORD), ("offset_high", win.DWORD), ("event", win.HANDLE),
    ]


_nt.NtCreateFile.argtypes = [
    ctypes.POINTER(win.HANDLE), win.ULONG, ctypes.POINTER(_ObjectAttributes),
    ctypes.POINTER(_IoStatus), ctypes.c_void_p, win.ULONG, win.ULONG, win.ULONG,
    win.ULONG, ctypes.c_void_p, win.ULONG,
]
_nt.NtCreateFile.restype = win.LONG
_nt.NtSetInformationFile.argtypes = [
    win.HANDLE, ctypes.POINTER(_IoStatus), ctypes.c_void_p, win.ULONG, win.ULONG,
]
_nt.NtSetInformationFile.restype = win.LONG
_nt.RtlNtStatusToDosError.argtypes = [win.LONG]
_nt.RtlNtStatusToDosError.restype = win.ULONG

_kernel.CloseHandle.argtypes = [win.HANDLE]
_kernel.CloseHandle.restype = win.BOOL
_kernel.GetFileInformationByHandleEx.argtypes = [win.HANDLE, ctypes.c_int, ctypes.c_void_p, win.DWORD]
_kernel.GetFileInformationByHandleEx.restype = win.BOOL
_kernel.GetFileType.argtypes = [win.HANDLE]
_kernel.GetFileType.restype = win.DWORD
_kernel.LockFileEx.argtypes = [win.HANDLE, win.DWORD, win.DWORD, win.DWORD, win.DWORD, ctypes.POINTER(_Overlapped)]
_kernel.LockFileEx.restype = win.BOOL
_kernel.UnlockFileEx.argtypes = [win.HANDLE, win.DWORD, win.DWORD, win.DWORD, ctypes.POINTER(_Overlapped)]
_kernel.UnlockFileEx.restype = win.BOOL


def close(handle: int) -> None:
    _kernel.CloseHandle(handle)


def _check_status(status: int) -> None:
    if status < 0:
        err = _nt.RtlNtStatusToDosError(status)
        raise ctypes.WinError(err)


def _validate_name(name: str) -> None:
    if not name or name in (".", "..") or name[-1] in ". " or any(c in name for c in "/\\:\0"):
        raise ValueError(f"Invalid relative Windows name {name!r}")


def _open(name: str, parent: int | None, *, access: int, share: int, disposition: int,
          directory: bool | None) -> int:
    if parent is not None:
        _validate_name(name)
    encoded = name.encode("utf-16-le")
    if len(encoded) > 65532:
        raise ValueError("Windows path component is too long")
    buffer = ctypes.create_string_buffer(encoded + b"\0\0")
    filename = _UnicodeString(len(encoded), len(encoded) + 2, ctypes.addressof(buffer))
    attributes = _ObjectAttributes(ctypes.sizeof(_ObjectAttributes), parent, ctypes.pointer(filename), 0x40, None, None)
    handle = win.HANDLE()
    options = 0x00200000 | 0x20  # FILE_OPEN_REPARSE_POINT | FILE_SYNCHRONOUS_IO_NONALERT
    if directory is not None:
        options |= 1 if directory else 0x40  # FILE_DIRECTORY_FILE / FILE_NON_DIRECTORY_FILE
    _check_status(_nt.NtCreateFile(
        ctypes.byref(handle), access | SYNCHRONIZE, ctypes.byref(attributes), ctypes.byref(_IoStatus()),
        None, 0, share, disposition, options, None, 0,
    ))
    return handle.value


def _info(handle: int, info_class: int, result: ctypes.Structure) -> None:
    if not _kernel.GetFileInformationByHandleEx(handle, info_class, ctypes.byref(result), ctypes.sizeof(result)):
        raise ctypes.WinError(ctypes.get_last_error())


def identity(handle: int) -> tuple[int, str]:
    result = _FileId()
    _info(handle, 18, result)
    return result.volume, bytes(result.file).hex()


def attributes(handle: int) -> int:
    result = _AttributeTag()
    _info(handle, 9, result)
    return result.attributes


def _validate(handle: int, directory: bool | None = None) -> None:
    flags = attributes(handle)
    if flags & ATTR_REPARSE:
        raise ValueError("Reparse point blocked on Windows filesystem handle")
    if directory is not None and bool(flags & ATTR_DIRECTORY) != directory:
        raise ValueError("Unexpected Windows filesystem object type")
    if _kernel.GetFileType(handle) != 1:
        raise ValueError("Non-disk Windows filesystem handle")


class Directory:
    def __init__(self, handle: int, ancestry: tuple[tuple[int, str], ...] = ()) -> None:
        self.handle = handle
        self.identity = identity(handle)
        self.ancestry = ancestry + (self.identity,)

    @contextmanager
    def directory(self, parts: tuple[str, ...], *, create: bool = False) -> object:
        current = self
        with ExitStack() as stack:
            for part in parts:
                handle = _open(part, current.handle, access=LIST_DIRECTORY | READ_ATTRIBUTES,
                               share=SHARE_PINNED, disposition=OPEN_OR_CREATE if create else OPEN_EXISTING,
                               directory=True)
                stack.callback(close, handle)
                _validate(handle, True)
                current = Directory(handle, current.ancestry)
            yield current

    def open_leaf(self, name: str, *, access: int = READ, share: int = SHARE_ALL,
                  disposition: int = OPEN_EXISTING, directory: bool | None = False) -> int:
        handle = _open(name, self.handle, access=access, share=share, disposition=disposition, directory=directory)
        try:
            _validate(handle, directory)
            return handle
        except BaseException:
            close(handle)
            raise

    @contextmanager
    def new_directory(self, name: str):
        handle = self.open_leaf(name, access=LIST_DIRECTORY | READ_ATTRIBUTES, share=SHARE_PINNED,
                                disposition=CREATE_NEW, directory=True)
        try:
            yield Directory(handle, self.ancestry)
        finally:
            close(handle)

    def names(self) -> list[str]:
        buffer = ctypes.create_string_buffer(65536)
        names = []
        info_class = 11
        while _kernel.GetFileInformationByHandleEx(self.handle, info_class, buffer, ctypes.sizeof(buffer)):
            info_class = 10
            offset = 0
            while True:
                entry = _DirEntry.from_buffer(buffer, offset)
                name = ctypes.string_at(ctypes.addressof(buffer) + offset + _DirEntry.name.offset,
                                        entry.name_length).decode("utf-16-le")
                if name not in (".", ".."):
                    names.append(name)
                if not entry.next:
                    break
                offset += entry.next
        if ctypes.get_last_error() not in (2, 18):
            raise ctypes.WinError(ctypes.get_last_error())
        return names

    def rename(self, source: int, name: str, *, replace: bool = False) -> None:
        _validate_name(name)
        if replace:
            try:
                target = self.open_leaf(name, access=READ_ATTRIBUTES, directory=None)
            except FileNotFoundError:
                pass
            else:
                try:
                    _validate(target, False)
                finally:
                    close(target)
        encoded = name.encode("utf-16-le")
        length = _Rename.name.offset + len(encoded)
        buffer = ctypes.create_string_buffer(max(length, ctypes.sizeof(_Rename)))
        request = _Rename.from_buffer(buffer)
        request.flags = 3 if replace else 0
        request.parent = self.handle
        request.name_length = len(encoded)
        ctypes.memmove(ctypes.addressof(buffer) + _Rename.name.offset, encoded, len(encoded))
        _check_status(_nt.NtSetInformationFile(source, ctypes.byref(_IoStatus()), buffer, length, 65))

    def remove(self, name: str, *, expected: tuple[int, str] | None = None, recursive: bool = False) -> None:
        handle = _open(name, self.handle, access=DELETE | LIST_DIRECTORY | READ_ATTRIBUTES,
                       share=SHARE_PINNED, disposition=OPEN_EXISTING, directory=None)
        try:
            if expected is not None and identity(handle) != tuple(expected):
                raise ValueError("Cleanup target identity changed")
            flags = attributes(handle)
            if flags & ATTR_DIRECTORY and not flags & ATTR_REPARSE and recursive:
                child = Directory(handle, self.ancestry)
                for entry in child.names():
                    child.remove(entry, recursive=True)
            dispose(handle)
        finally:
            close(handle)


def dispose(handle: int) -> None:
    flags = win.ULONG(3)  # FILE_DISPOSITION_DELETE | FILE_DISPOSITION_POSIX_SEMANTICS
    _check_status(_nt.NtSetInformationFile(handle, ctypes.byref(_IoStatus()), ctypes.byref(flags), ctypes.sizeof(flags), 64))


def to_file(handle: int, *, writable: bool = False):
    try:
        fd = msvcrt.open_osfhandle(handle, (os.O_RDWR if writable else os.O_RDONLY) | os.O_BINARY)
    except BaseException:
        close(handle)
        raise
    try:
        return os.fdopen(fd, "w+b" if writable else "rb")
    except BaseException:
        os.close(fd)
        raise


def file_handle(file) -> int:
    return msvcrt.get_osfhandle(file.fileno())


@contextmanager
def root_directory(path: Path, *, create: bool = False):
    absolute = Path(os.path.abspath(path))
    if len(absolute.drive) != 2 or absolute.drive[1] != ":":
        raise ValueError("A local drive is required for a Windows filesystem root")
    with ExitStack() as ancestors:
        parts = absolute.parts[1:]
        handle = _open("\\??\\" + absolute.anchor, None, access=LIST_DIRECTORY | READ_ATTRIBUTES,
                       share=SHARE_ALL if parts else SHARE_PINNED, disposition=OPEN_EXISTING, directory=True)
        ancestors.callback(close, handle)
        _validate(handle, True)
        directory = Directory(handle)
        for part in parts[:-1]:
            handle = _open(part, directory.handle, access=LIST_DIRECTORY | READ_ATTRIBUTES, share=SHARE_ALL,
                           disposition=OPEN_OR_CREATE if create else OPEN_EXISTING, directory=True)
            ancestors.callback(close, handle)
            _validate(handle, True)
            directory = Directory(handle, directory.ancestry)
        if parts:
            with directory.directory(parts[-1:], create=create) as pinned:
                ancestors.close()
                yield pinned
        else:
            yield directory


@contextmanager
def byte_lock(directory: Directory, name: str, *, timeout: float = 6, shared: bool = False, create: bool = True):
    handle = directory.open_leaf(name, access=READ if shared else READ | WRITE, share=SHARE_PINNED,
                                disposition=OPEN_OR_CREATE if create else OPEN_EXISTING)
    locked = False
    span = _Overlapped()
    try:
        deadline = time.monotonic() + timeout
        flags = 1 if shared else 3
        while not _kernel.LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(span)):
            error = ctypes.get_last_error()
            if error != 33:
                raise ctypes.WinError(error)
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out acquiring Windows lock {name}")
            time.sleep(0.02)
        locked = True
        yield identity(handle)
    finally:
        if locked:
            _kernel.UnlockFileEx(handle, 0, 1, 0, ctypes.byref(span))
        close(handle)
