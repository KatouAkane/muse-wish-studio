"""Windows commit process containment and explicit pipe-handle inheritance."""

import ctypes
import msvcrt
import os
import subprocess
import atexit
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as win
from threading import Lock, Thread, Timer, current_thread


kernel = ctypes.WinDLL("kernel32", use_last_error=True)


class _Security(ctypes.Structure):
    _fields_ = [("size", win.DWORD), ("descriptor", win.LPVOID), ("inherit", win.BOOL)]


class _Startup(ctypes.Structure):
    _fields_ = [
        ("size", win.DWORD), ("reserved", win.LPWSTR), ("desktop", win.LPWSTR), ("title", win.LPWSTR),
        ("x", win.DWORD), ("y", win.DWORD), ("width", win.DWORD), ("height", win.DWORD),
        ("chars_x", win.DWORD), ("chars_y", win.DWORD), ("fill", win.DWORD), ("flags", win.DWORD),
        ("show", win.WORD), ("reserved_bytes", win.WORD), ("reserved_data", win.LPVOID),
        ("stdin", win.HANDLE), ("stdout", win.HANDLE), ("stderr", win.HANDLE),
    ]


class _StartupEx(ctypes.Structure):
    _fields_ = [("startup", _Startup), ("attributes", win.LPVOID)]


class _Process(ctypes.Structure):
    _fields_ = [("process", win.HANDLE), ("thread", win.HANDLE), ("pid", win.DWORD), ("tid", win.DWORD)]


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", win.DWORD),
        ("min_working_set", ctypes.c_size_t), ("max_working_set", ctypes.c_size_t),
        ("process_limit", win.DWORD), ("affinity", ctypes.c_size_t), ("priority", win.DWORD),
        ("scheduling", win.DWORD),
    ]


class _Limits(ctypes.Structure):
    _fields_ = [("basic", _BasicLimits), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


_signature = {
    "CreateJobObjectW": (win.HANDLE, (win.LPVOID, win.LPCWSTR)),
    "SetInformationJobObject": (win.BOOL, (win.HANDLE, ctypes.c_int, win.LPVOID, win.DWORD)),
    "TerminateJobObject": (win.BOOL, (win.HANDLE, win.UINT)),
    "InitializeProcThreadAttributeList": (
        win.BOOL, (win.LPVOID, win.DWORD, win.DWORD, ctypes.POINTER(ctypes.c_size_t))),
    "UpdateProcThreadAttribute": (
        win.BOOL, (win.LPVOID, win.DWORD, ctypes.c_size_t, win.LPVOID, ctypes.c_size_t, win.LPVOID, win.LPVOID)),
    "DeleteProcThreadAttributeList": (None, (win.LPVOID,)),
    "CreatePipe": (win.BOOL, (ctypes.POINTER(win.HANDLE), ctypes.POINTER(win.HANDLE),
                               ctypes.POINTER(_Security), win.DWORD)),
    "SetHandleInformation": (win.BOOL, (win.HANDLE, win.DWORD, win.DWORD)),
    "CreateProcessW": (
        win.BOOL, (win.LPCWSTR, win.LPWSTR, win.LPVOID, win.LPVOID, win.BOOL,
                   win.DWORD, win.LPVOID, win.LPCWSTR, ctypes.POINTER(_StartupEx), ctypes.POINTER(_Process))),
    "WaitForSingleObject": (win.DWORD, (win.HANDLE, win.DWORD)),
    "CloseHandle": (win.BOOL, (win.HANDLE,)),
}
for _name, (_result, _parameters) in _signature.items():
    _fn = getattr(kernel, _name)
    _fn.restype, _fn.argtypes = _result, _parameters


def _check(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def _pipe(child_reads: bool, lifetime: ExitStack) -> tuple[int, object]:
    reader, writer = win.HANDLE(), win.HANDLE()
    security = _Security(ctypes.sizeof(_Security), None, True)
    _check(kernel.CreatePipe(ctypes.byref(reader), ctypes.byref(writer), ctypes.byref(security), 0))
    child, parent = (reader.value, writer.value) if child_reads else (writer.value, reader.value)
    try:
        _check(kernel.SetHandleInformation(parent, 1, 0))
        direction = os.O_WRONLY if child_reads else os.O_RDONLY
        fd = msvcrt.open_osfhandle(parent, direction | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(child)
        kernel.CloseHandle(parent)
        raise
    try:
        stream = lifetime.enter_context(os.fdopen(fd, "wb" if child_reads else "rb"))
        return child, stream
    except BaseException:
        os.close(fd)
        kernel.CloseHandle(child)
        raise


@contextmanager
def _contained_child(command, workspace, *, allow_descendants=False):
    with ExitStack() as lifetime, ExitStack() as inheritable:
        job = _check(kernel.CreateJobObjectW(None, None))
        lifetime.callback(kernel.CloseHandle, job)
        limits = _Limits()
        limits.basic.flags = 0x2000 | 0x8  # KILL_ON_JOB_CLOSE | ACTIVE_PROCESS_LIMIT
        if allow_descendants:
            limits.basic.flags = 0x2000
        else:
            limits.basic.process_limit = 1
        _check(kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))

        stdin, writer = _pipe(True, lifetime)
        inheritable.callback(kernel.CloseHandle, stdin)
        stdout, reader = _pipe(False, lifetime)
        inheritable.callback(kernel.CloseHandle, stdout)
        size = ctypes.c_size_t()
        kernel.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
        attributes = ctypes.create_string_buffer(size.value)
        _check(kernel.InitializeProcThreadAttributeList(attributes, 2, 0, ctypes.byref(size)))
        inheritable.callback(kernel.DeleteProcThreadAttributeList, attributes)
        job_list = (win.HANDLE * 1)(job)
        handle_list = (win.HANDLE * 2)(stdin, stdout)
        _check(kernel.UpdateProcThreadAttribute(attributes, 0, 0x2000D, job_list,
                                                ctypes.sizeof(job_list), None, None))
        _check(kernel.UpdateProcThreadAttribute(attributes, 0, 0x20002, handle_list,
                                                ctypes.sizeof(handle_list), None, None))

        start = _StartupEx()
        start.startup.size = ctypes.sizeof(start)
        start.startup.flags = 0x100
        start.startup.stdin = stdin
        start.startup.stdout = start.startup.stderr = stdout
        start.attributes = ctypes.addressof(attributes)
        command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
        info = _Process()
        _check(kernel.CreateProcessW(command[0], command_line, None, None, True, 0x08080000,
                                     None, str(workspace), ctypes.byref(start), ctypes.byref(info)))
        lifetime.callback(kernel.CloseHandle, info.process)
        kernel.CloseHandle(info.thread)
        inheritable.close()
        try:
            yield job, info.process, writer, reader
        finally:
            if kernel.WaitForSingleObject(info.process, 0) != 0:
                _check(kernel.TerminateJobObject(job, 1))
                if kernel.WaitForSingleObject(info.process, 5000) != 0:
                    raise OSError("Timed out confirming commit process exit")


def supervise_windows(request: bytes, command: list[str], workspace, timeout: float) -> bytes:
    with _contained_child(command, workspace) as (job, process, writer, reader):
        output = []

        def send() -> None:
            with writer:
                try:
                    writer.write(request)
                except (BrokenPipeError, OSError):
                    pass

        def receive() -> None:
            output.append(reader.read())

        sending = Thread(target=send, daemon=True)
        receiving = Thread(target=receive, daemon=True)
        sending.start()
        receiving.start()
        wait_result = kernel.WaitForSingleObject(process, int(timeout * 1000))
        if wait_result != 0:
            _check(kernel.TerminateJobObject(job, 1))
            if kernel.WaitForSingleObject(process, 5000) != 0:
                raise OSError("Timed out confirming commit process exit")
        sending.join()
        receiving.join()
        if wait_result != 0:
            return b'{"error":"busy","message":"Commit process timed out and was terminated"}'
        return output[0]


# Every leased worker serves exactly one caller at a time and owns no
# directory handles between transactions. Never retry an ambiguous write.
_idle = {}
_guard = Lock()


def _retire(worker, *, force=False):
    with _guard:
        if not force and _idle.get(worker, (None, None))[1] is not current_thread():
            return
        entry = _idle.pop(worker, None)
    if entry:
        entry[1].cancel()
        worker.close()


@atexit.register
def _shutdown():
    with _guard:
        workers = list(_idle)
    for worker in workers:
        _retire(worker, force=True)


def transact_windows(request: bytes, command, workspace, timeout: float) -> bytes:
    with _guard:
        entry = _idle.popitem() if _idle else None
    if entry:
        worker, (handles, timer) = entry
        timer.cancel()
        if kernel.WaitForSingleObject(handles[1], 0) != 0x102:  # WAIT_TIMEOUT means the worker is alive
            worker.close()
            entry = None
    if not entry:
        worker = ExitStack()
        handles = worker.enter_context(_contained_child(command, workspace))
    job, process, writer, reader = handles
    output = []

    def exchange():
        try:
            writer.write(request + b"\n")
            writer.flush()
            output.append(reader.readline())
        except OSError as exc:
            output.append(exc)

    try:
        thread = Thread(target=exchange, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            _check(kernel.TerminateJobObject(job, 1))
            if kernel.WaitForSingleObject(process, 5000) != 0:
                raise OSError("Timed out confirming commit process exit")
            thread.join()
            return b'{"error":"busy","message":"Commit process timed out and was terminated"}'
        if not output or not isinstance(output[0], bytes) or not output[0].startswith(b'{') or not output[0].endswith(b'\n'):
            raise OSError("Commit worker did not return a complete response")
        with _guard:
            if len(_idle) < 2:
                timer = Timer(20, _retire, args=(worker,))
                timer.daemon = True
                _idle[worker] = handles, timer
                timer.start()
                worker = None
        return output[0]
    finally:
        if worker is not None:
            worker.close()
