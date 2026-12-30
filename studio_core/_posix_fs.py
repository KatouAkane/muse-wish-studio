"""Directory-relative project storage on POSIX."""

import errno
import fcntl
import os
import stat
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path


class Directory:
    def __init__(self, fd: int, ancestry=()) -> None:
        self.fd = fd
        info = os.fstat(fd)
        self.identity = (info.st_dev, str(info.st_ino))
        self.ancestry = ancestry + (self.identity,)

    @contextmanager
    def directory(self, parts, *, create=False):
        current = self
        with ExitStack() as stack:
            for part in parts:
                if create:
                    try:
                        os.mkdir(part, dir_fd=current.fd)
                    except FileExistsError:
                        pass
                try:
                    fd = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=current.fd)
                except OSError as exc:
                    # Linux returns ENOTDIR for a symlink with O_DIRECTORY | O_NOFOLLOW;
                    # other POSIX implementations use ELOOP. Never retry following it.
                    # _verify_tree needs the original ENOTDIR for regular file leaves.
                    if exc.errno == errno.ENOTDIR:
                        info = os.stat(part, dir_fd=current.fd, follow_symlinks=False)
                        if not stat.S_ISLNK(info.st_mode):
                            raise
                    elif exc.errno != errno.ELOOP:
                        raise
                    raise ValueError("Directory symlink blocked") from exc
                stack.callback(os.close, fd)
                current = Directory(fd, current.ancestry)
            yield current

    def names(self):
        return os.listdir(self.fd)

    @contextmanager
    def new_directory(self, name):
        os.mkdir(name, dir_fd=self.fd)
        with self.directory((name,)) as directory:
            yield directory

    def open_file(self, name, flags):
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=self.fd)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise ValueError("Expected a regular file")
        return fd

    def rename_from(self, source, old_name, new_name, *, replace):
        try:
            info = os.stat(new_name, dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if not replace:
                raise FileExistsError(new_name)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Expected a regular replacement target")
        os.rename(old_name, new_name, src_dir_fd=source.fd, dst_dir_fd=self.fd)

    def remove(self, name, *, expected=None, recursive=False):
        info = os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        if expected is not None and (info.st_dev, str(info.st_ino)) != tuple(expected):
            raise ValueError("Cleanup target identity changed")
        if stat.S_ISDIR(info.st_mode):
            if recursive:
                with self.directory((name,)) as child:
                    for entry in child.names():
                        child.remove(entry, recursive=True)
            os.rmdir(name, dir_fd=self.fd)
        else:
            os.unlink(name, dir_fd=self.fd)


@contextmanager
def root_directory(path: Path, *, create=False):
    absolute = Path(os.path.abspath(path))
    fd = os.open(absolute.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        with Directory(fd).directory(absolute.parts[1:], create=create) as directory:
            yield directory
    finally:
        os.close(fd)


@contextmanager
def byte_lock(directory, name, *, timeout=6, shared=False, create=True):
    fd = directory.open_file(name, (os.O_RDONLY if shared else os.O_RDWR) | (os.O_CREAT if create else 0))
    try:
        deadline = time.monotonic() + timeout
        flags = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
        while True:
            try:
                fcntl.flock(fd, flags | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out acquiring project lock {name}") from None
                time.sleep(0.02)
        info = os.fstat(fd)
        yield info.st_dev, str(info.st_ino)
    finally:
        os.close(fd)
