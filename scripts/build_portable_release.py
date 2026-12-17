"""Deterministic Windows x64 portable ZIP. Build inputs are explicit; no downloads."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_SHA256 = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
MAX_MEMBER = 128 << 20
MAX_TOTAL = 512 << 20
MAX_FILES = 12000
APP = re.compile(r'LICENSE|THIRD_PARTY_NOTICES\.md|README\.md|studio_cli\.py|scripts/phase2_lock\.json|'
                 r'(?:backend|studio_core)/.+\.(?:py|c)|frontend/(?:index\.html|styles\.css|[\w-]+\.js)|'
                 r'packs/(?:[\w-]+\.musepack\.json|samples/.+\.(?:wav|sfz|sha256|json))')
RESERVED = re.compile(r'(?i:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])')
LAUNCH = (
    '@echo off\r\nsetlocal DisableDelayedExpansion\r\nif not defined LOCALAPPDATA exit /b 1\r\n'
    'set "MUSEWISH_DATA_ROOT=%LOCALAPPDATA%\\MuseWish"\r\ncd /d "%~dp0app" || exit /b 1\r\n'
    '"%~dp0runtime\\python.exe" -I -B -X utf8 studio_cli.py serve --host 127.0.0.1 --port 8765 '
    '--projects-dir "%LOCALAPPDATA%\\MuseWish\\projects"\r\n'
).encode('ascii')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def valid_name(name):
    return 0 < len(name) <= 225 and all(
        part and not part.endswith((' ', '.')) and not re.search(r'[\\:*?"<>|~\x00-\x1f\x7f]', part)
        and not RESERVED.fullmatch(part.split('.')[0].rstrip()) for part in name.split('/')
    )


def file_bytes(path, limit):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 1024
            or info.st_size > limit):
        raise ValueError('Unsupported build input')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) != info.st_size or len(data) > limit:
        raise ValueError('Build input size changed')
    return data


def runtime_payload(path):
    data = file_bytes(path, 32 << 20)
    if digest(data) != RUNTIME_SHA256:
        raise ValueError('CPython 3.12.10 amd64 runtime does not match its pinned SHA-256')
    with ZipFile(io.BytesIO(data)) as archive:
        rows = archive.infolist()
        if not 4 <= len(rows) <= 128 or sum(row.file_size for row in rows) > 64 << 20:
            raise ValueError('Unexpected runtime archive shape')
        for row in rows:
            name = row.filename
            if '/' in name or not valid_name(name):
                raise ValueError('Runtime member name is not a simple filename')
            contents = (b'python312.zip\r\n.\r\n../app\r\n../vendor\r\n'
                        if name == 'python312._pth' else archive.read(row))
            yield 'runtime/' + name, contents


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def app_payload(source_commit):
    if not re.fullmatch(r'[a-f0-9]{40}', source_commit):
        raise ValueError('Expected an exact source commit')
    for item in git('ls-tree', '-rz', source_commit).split(b'\x00'):
        if not item:
            continue
        meta, path = item.decode('utf8').split('\t', 1)
        if not APP.fullmatch(path):
            continue
        mode, kind, sha = meta.split()
        if mode not in {'100644', '100755'} or kind != 'blob':
            raise ValueError('Non-regular source item')
        if int(git('cat-file', '-s', sha)) > MAX_MEMBER:
            raise ValueError('Source member exceeds size limit')
        yield 'app/' + path, git('cat-file', 'blob', sha)


def vendor_payload(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 1024:
        raise ValueError('Vendor directory must be local and not redirected')
    for current, dirs, files in os.walk(path, followlinks=False):
        parent = Path(current)
        for name in list(dirs):
            item = (parent / name).lstat()
            if not stat.S_ISDIR(item.st_mode) or getattr(item, 'st_file_attributes', 0) & 1024:
                raise ValueError('Redirected vendor directory')
            if name == '__pycache__' or (parent == path and name.casefold() in {'bin', 'scripts'}):
                dirs.remove(name)
        for name in files:
            if name.endswith(('.pyc', '.pyo')):
                continue
            child = parent / name
            yield 'vendor/' + child.relative_to(path).as_posix(), file_bytes(child, MAX_MEMBER)


def write_bundle(entries, output, *, source_commit, runtime_sha256):
    payload, case_paths, directories = {}, set(), set()
    total = 0
    for name, data in entries:
        if not valid_name(name) or name.casefold() == 'manifest.json':
            raise ValueError('Invalid archive path')
        key = name.casefold()
        path = key.split('/')
        parents = {'/'.join(path[:n]) for n in range(1, len(path))}
        if key in case_paths or key in directories or parents & case_paths:
            raise ValueError('Ambiguous Windows archive path')
        directories.update(parents)
        case_paths.add(key)
        total += len(data)
        if len(data) > MAX_MEMBER or total > MAX_TOTAL or len(payload) >= MAX_FILES:
            raise ValueError('Bundle exceeds build limits')
        payload[name] = data
    needed = {'Start.cmd', 'app/LICENSE', 'app/THIRD_PARTY_NOTICES.md', 'app/studio_cli.py',
              'app/frontend/index.html', 'runtime/python.exe', 'runtime/LICENSE.txt',
              'runtime/python312.zip', 'runtime/python312.dll', 'runtime/python312._pth'}
    if not needed.issubset(payload) or not any(n.startswith('vendor/') for n in payload):
        raise ValueError('Missing runtime, application, notices, or offline dependencies')
    rows = [dict(name=n, bytes=len(d), sha256=digest(d)) for n, d in sorted(payload.items())]
    manifest = dict(schema='musewish/portable/1', version='5.0.0', target='windows-x64',
                    source_commit=source_commit, runtime_sha256=runtime_sha256, members=rows)
    payload['manifest.json'] = (json.dumps(manifest, sort_keys=True, separators=(',', ':')) + '\n').encode()
    with TemporaryDirectory(dir=output.parent, prefix='.muse-portable-') as tmp:
        stage = Path(tmp) / 'bundle.zip'
        with ZipFile(stage, 'x', compression=ZIP_DEFLATED, compresslevel=6) as archive:
            for name, data in sorted(payload.items()):
                entry = ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=6)
        with ZipFile(stage) as archive:
            if archive.namelist() != sorted(payload) or any(archive.read(n) != d for n, d in payload.items()):
                raise ValueError('Staged bundle readback did not match')
        os.link(stage, output)  # same volume, atomic, no replacement
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-zip', type=Path, required=True)
    parser.add_argument('--vendor', type=Path, required=True, help='Explicit offline CPython 3.12 Windows x64 dependencies')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    commit = git('rev-parse', '--verify', 'HEAD^{commit}').decode().strip()

    def entries():
        yield from runtime_payload(args.runtime_zip)
        yield from app_payload(commit)
        yield from vendor_payload(args.vendor)
        yield 'Start.cmd', LAUNCH

    write_bundle(entries(), args.output, source_commit=commit, runtime_sha256=RUNTIME_SHA256)
    print(f'Built Windows portable candidate from {commit}')


if __name__ == '__main__':
    main()
