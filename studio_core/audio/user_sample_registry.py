"""Local, bounded SFZ audition. It never enumerates banks or exports original files."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import ExitStack
from dataclasses import dataclass
from io import BytesIO
from math import lcm
import os
from pathlib import Path
import re
import struct
from threading import BoundedSemaphore, Lock

import numpy as np
import soundfile as sf

from ..safe_fs import directory_session, open_session_file, sha256_bytes
from .sample_engine import ALIASES, parse_sfz

INSTRUMENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
MAX_SFZ_BYTES = 64 << 10
MAX_SOURCE_BYTES = 12 << 20
MAX_REGIONS = 128
MAX_RATE = 96000
MAX_SECONDS = 8
MAX_PERIOD = 64
MAX_ROUND = 65535
_TAGS = {"control", "global", "group", "region"}
_FIELDS = frozenset("""default_path sample key lokey hikey pitch_keycenter lovel hivel seq_length
                          seq_position group off_by loop_mode loop_start loop_end""".split())
_TAG = re.compile(r"<([a-z]+)>")
_FIELD = re.compile(r'([a-z_][a-z0-9_]*)\s*=\s*("[^"\r\n<>]{1,199}"|[^\s"=<>]{1,199})(?=\s|$)')
_RESERVED = re.compile(r"(?i:con|prn|aux|nul|clock\$|com[1-9]|lpt[1-9])")


class UserRegionBusy(RuntimeError):
    """The application's sample audition budget is in use."""


@dataclass(frozen=True)
class Region:
    sample: str
    low_key: int
    high_key: int
    low_velocity: int
    high_velocity: int
    center: int
    seq_length: int
    seq_position: int
    loop: bool
    start: int
    end: int


@dataclass(frozen=True)
class Audition:
    wav: bytes
    rate: int
    frames: int
    center: int
    loop_start: int
    loop_end: int  # exclusive; (0,0) denotes one-shot playback


def _bounded_read(directory, leaf, cap):
    with open_session_file(directory, leaf, max_bytes=cap) as f:
        first = os.fstat(f.fileno())
        if first.st_nlink != 1 or not 0 < first.st_size <= cap:
            raise ValueError("Sample leaf is not an owned regular file")
        raw = f.read(first.st_size + 1)
        last = os.fstat(f.fileno())
        if len(raw) != first.st_size or (last.st_nlink, last.st_size, last.st_mtime_ns, last.st_ctime_ns) != (
                first.st_nlink, first.st_size, first.st_mtime_ns, first.st_ctime_ns):
            raise ValueError("Sample changed during read")
        return raw


def _safe_sample_name(value):
    parts = value.split("/")
    if not 1 <= len(parts) <= 5:
        raise ValueError("Unsupported sample location")
    for part in parts:
        if (not 1 <= len(part) <= 100 or part.startswith(".") or part != part.strip()
                or part.endswith(".") or _RESERVED.fullmatch(part.split(".")[0].rstrip(" ."))
                or any(ord(c) < 32 or ord(c) == 127 or c in ':<>"|?*$' for c in part)):
            raise ValueError("Unsupported sample location")
    if Path(parts[-1]).suffix.lower() not in {".wav", ".flac"}:
        raise ValueError("Unsupported sample format")
    return value


def _parse(raw):
    text = re.sub(r"//[^\n]*", "", raw.decode("utf-8-sig"))
    if "\x00" in text or "$" in text or re.search(r"(?m)^\s*#", text):
        raise ValueError("Unsupported SFZ directive")
    chunks = _TAG.split(text)
    if chunks[0].strip() or not 0 < (len(chunks) - 1) // 2 <= MAX_REGIONS + 32:
        raise ValueError("Invalid SFZ layout")
    # Validate syntax before running the legacy matcher; don't silently discard opcodes.
    for tag, body in zip(chunks[1::2], chunks[2::2], strict=True):
        if tag not in _TAGS:
            raise ValueError("Unsupported SFZ block")
        cursor, seen = 0, set()
        for item in _FIELD.finditer(body):
            name = item.group(1)
            if body[cursor:item.start()].strip() or name not in _FIELDS or name in seen:
                raise ValueError("Invalid SFZ field")
            seen.add(name)
            cursor = item.end()
        if body[cursor:].strip() or ("default_path" in seen and tag != "control"):
            raise ValueError("Invalid SFZ field")
    rows = parse_sfz(text)
    if not 1 <= len(rows) <= MAX_REGIONS:
        raise ValueError("Invalid SFZ region count")
    result = []
    for r in rows:
        loop_mode = r["loop_mode"]
        start, end = r["loop_start"], r["loop_end"]
        if (not 0 <= r["lokey"] <= r["hikey"] <= 127
                or not 0 <= r["lovel"] <= r["hivel"] <= 127
                or not 1 <= r["seq_position"] <= r["seq_length"] <= 32
                or not 0 <= r["group"] <= 65535 or not 0 <= r["off_by"] <= 65535
                or not 0 <= start < MAX_RATE * MAX_SECONDS
                or not -1 <= end < MAX_RATE * MAX_SECONDS
                or loop_mode not in {"no_loop", "one_shot", "loop_sustain", "loop_continuous"}):
            raise ValueError("Invalid SFZ region")
        loop = loop_mode in {"loop_sustain", "loop_continuous"}
        if loop and end >= 0 and end - start < 8:
            raise ValueError("Invalid SFZ loop")
        result.append(Region(_safe_sample_name(r["sample"]), r["lokey"], r["hikey"],
                             r["lovel"], r["hivel"], r["pitch_keycenter"], r["seq_length"],
                             r["seq_position"], loop, start, end))
    return tuple(result)


def _decode(raw, suffix):
    if suffix == ".wav":
        if len(raw) < 44 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE" or int.from_bytes(
                raw[4:8], "little") + 8 != len(raw):
            raise ValueError("Invalid WAV envelope")
    elif not raw.startswith(b"fLaC"):
        raise ValueError("Invalid FLAC envelope")
    with sf.SoundFile(BytesIO(raw)) as audio:
        formats = {"WAV", "WAVEX"} if suffix == ".wav" else {"FLAC"}
        rate, frames = audio.samplerate, audio.frames
        if (audio.format not in formats or not 1 <= audio.channels <= 2
                or not 8000 <= rate <= MAX_RATE or not 8 <= frames <= rate * MAX_SECONDS):
            raise ValueError("Unsupported audition audio")
        data = audio.read(frames=frames, dtype="float32", always_2d=True)
        if data.shape != (frames, audio.channels) or not np.isfinite(data).all():
            raise ValueError("Invalid audition audio")
    mono = data.mean(axis=1, dtype=np.float64)
    # Emit a fixed PCM16 mono header so no original decoder metadata reaches the browser.
    pcm = np.rint(np.clip(mono, -1.0, 32767 / 32768) * 32768).astype("<i2").tobytes()
    size = len(pcm)
    wav = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", size + 36, b"WAVE", b"fmt ", 16,
                      1, 1, rate, rate * 2, 2, 16, b"data", size) + pcm
    return wav, rate, frames


class UserRegionRegistry:
    """One namespace per app; caches are immutable and keyed by verified content."""

    def __init__(self, root: Path):
        self._root = Path(os.path.abspath(root))
        self._identity = None
        self._lock = Lock()
        self._slots = BoundedSemaphore(2)
        self._sfz = OrderedDict()
        self._waves = OrderedDict()

    def _cached(self, target, key, make, limit):
        with self._lock:
            if key in target:
                target.move_to_end(key)
                return target[key]
        value = make()
        with self._lock:
            target[key] = value
            target.move_to_end(key)
            while len(target) > limit:
                target.popitem(last=False)
        return value

    def select(self, instrument: str, key: int, velocity: int, sequence: int):
        if (not INSTRUMENT_ID.fullmatch(instrument) or _RESERVED.fullmatch(instrument)
                or not 0 <= key <= 127 or not 1 <= velocity <= 127 or not 0 <= sequence <= MAX_ROUND):
            raise ValueError("Invalid audition selector")
        if not self._slots.acquire(blocking=False):
            raise UserRegionBusy()
        try:
            with self._lock:
                expected = self._identity
            with ExitStack() as scope:
                try:
                    samples = scope.enter_context(directory_session(self._root, expected=expected))
                except FileNotFoundError:
                    return 0, None
                with self._lock:
                    if self._identity is None:
                        self._identity = samples.identity
                    elif self._identity != samples.identity:
                        raise ValueError("Sample directory changed")
                try:
                    raw = _bounded_read(samples, instrument + ".sfz", MAX_SFZ_BYTES)
                except FileNotFoundError:
                    alias = ALIASES.get(instrument)
                    if not alias or alias == instrument:
                        return 0, None
                    try:
                        raw = _bounded_read(samples, alias + ".sfz", MAX_SFZ_BYTES)
                    except FileNotFoundError:
                        return 0, None
                rows = self._cached(self._sfz, sha256_bytes(raw), lambda: _parse(raw), 12)
                choices = [r for r in rows if r.low_key <= key <= r.high_key
                           and r.low_velocity <= velocity <= r.high_velocity]
                period = lcm(*(r.seq_length for r in choices))
                if period > MAX_PERIOD:
                    raise ValueError("Unsupported round-robin period")
                found = next((r for r in choices if sequence % r.seq_length + 1 == r.seq_position), None)
                if found is None:
                    return period, None
                raw = _bounded_read(samples, found.sample, MAX_SOURCE_BYTES)
                suffix = Path(found.sample).suffix.lower()
                audio_key = (sha256_bytes(raw), suffix)
                wav, rate, frames = self._cached(self._waves, audio_key, lambda: _decode(raw, suffix), 6)
                start, end = 0, 0
                if found.loop:
                    start, end = found.start, frames if found.end == -1 else found.end + 1
                    if not 0 <= start < end - 8 <= frames - 8:
                        raise ValueError("Loop exceeds audition audio")
                return period, Audition(wav, rate, frames, found.center, start, end)
        finally:
            self._slots.release()
