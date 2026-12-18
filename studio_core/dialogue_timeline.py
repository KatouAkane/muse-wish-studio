"""Bounded, deterministic, sample-clock dialogue scene planning for G21."""
from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left
from dataclasses import dataclass
from typing import Mapping

import numpy as np

from .anime_timing import FPS

ROLE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
MIN_GAP_MS = 180
MAX_LINES = 256
MAX_ROLES = 8
_C_FIELDS = frozenset("schema_version fps duration_sec bpm beat_frames_24fps "
                      "section_markers recommended_cut_frames_24fps".split())
_SCRIPT_FIELDS = frozenset("schema_version bar_frames_24fps breath_frames_24fps lines".split())
_LINE_FIELDS = frozenset("line_id character_id wav earliest_frame_24fps latest_frame_24fps zh ja".split())
_SECTIONS = {"intro", "buildup", "drop_chorus", "bridge", "outro"}


@dataclass(frozen=True)
class Line:
    line_id: str
    character_id: str
    wav: str
    earliest_frame: int
    latest_frame: int
    zh: str
    ja: str


@dataclass(frozen=True)
class Script:
    lines: tuple[Line, ...]
    breath: tuple[int, ...]
    bar: tuple[int, ...]
    visible_cast: tuple[str, ...]


@dataclass(frozen=True)
class Cue:
    line: Line
    start: int
    end: int
    anchor: str


def _closed(obj: object, fields: frozenset | set, label: str) -> dict:
    if type(obj) is not dict or obj.keys() != fields:
        raise ValueError(f"Unexpected {label} fields")
    return obj


def _number(value: object, low: float, high: float) -> bool:
    # Direct range comparisons reject NaN and infinity without converting huge ints.
    return type(value) in (int, float) and low <= value <= high


def _frame(value: object, frames: int, label: str) -> int:
    if type(value) is not int or not 0 <= value < frames:
        raise ValueError(f"{label} must be an in-scene frame ordinal")
    return value


def _ordinals(value: object, frames: int, label: str) -> tuple[int, ...]:
    if type(value) is not list or len(value) > frames:
        raise ValueError(f"Invalid {label}")
    out = tuple(_frame(item, frames, label) for item in value)
    if any(a >= b for a, b in zip(out, out[1:])):
        raise ValueError(f"{label} must increase strictly")
    return out


def _id(value: object, label: str) -> str:
    if type(value) is not str or not ROLE_ID.fullmatch(value):
        raise ValueError(f"Invalid {label}")
    return value


def _wav(value: object) -> str:
    if (type(value) is not str or not 1 <= len(value) <= 256 or not value.lower().endswith(".wav")
            or any(ch in value for ch in "\\:\0")):
        raise ValueError("Use relative dialogue .wav input paths")
    parts = value.split("/")
    if len(parts) > 8 or any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in parts):
        raise ValueError("Use relative dialogue .wav input paths")
    if any(unicodedata.category(ch).startswith("C") for ch in value):
        raise ValueError("Invalid dialogue path character")
    return value


def caption_text(raw: object) -> str:
    if type(raw) is not str or len(raw) > 192 or any(unicodedata.category(c)[0] == "C" or unicodedata.category(c) in ("Zl", "Zp")
                                               for c in raw):
        raise ValueError("Use one printable subtitle line per language")
    value = unicodedata.normalize("NFC", raw.strip())
    # ASS literal syntax is made display-safe in dialogue_subtitles. Count
    # these characters as fullwidth here so that escaping cannot break the cap.
    wide_literals = "{}\\"
    width = sum(0 if unicodedata.category(c).startswith("M") else
                2 if c in wide_literals or unicodedata.east_asian_width(c) in "WFA" else 1
                for c in value)
    if not value or not 1 <= width <= 54:
        raise ValueError("Subtitle is empty or too wide; split the phrase into separate cues")
    return value


def picture_frames(samples: int, rate: int) -> int:
    if type(samples) is not int or samples <= 0 or type(rate) is not int or not 16000 <= rate <= 48000:
        raise ValueError("Invalid dialogue scene sample clock")
    return (samples * FPS + rate - 1) // rate


def parse_script(doc: object, frames: int) -> Script:
    has_cast = type(doc) is dict and "visible_cast" in doc
    data = _closed(doc, _SCRIPT_FIELDS | {"visible_cast"} if has_cast else _SCRIPT_FIELDS, "script")
    if (data["schema_version"] != "1.0" or type(data["lines"]) is not list
            or not int(not has_cast) <= len(data["lines"]) <= MAX_LINES):
        raise ValueError("Use a v1.0 dialogue script with up to 256 ordered lines; zero lines require visible_cast")
    seen, roles, lines = set(), {}, []
    for row in data["lines"]:
        row = _closed(row, _LINE_FIELDS, "line")
        line_id = _id(row["line_id"], "line_id")
        role = _id(row["character_id"], "character_id")
        if line_id.casefold() in seen or roles.setdefault(role.casefold(), role) != role:
            raise ValueError("Duplicate line ID or case-ambiguous character ID")
        seen.add(line_id.casefold())
        begin = _frame(row["earliest_frame_24fps"], frames, "earliest_frame_24fps")
        last = _frame(row["latest_frame_24fps"], frames, "latest_frame_24fps")
        if last < begin:
            raise ValueError("Reversed dialogue line window")
        lines.append(Line(line_id, role, _wav(row["wav"]), begin, last,
                          caption_text(row["zh"]), caption_text(row["ja"])))
    if len(roles) > MAX_ROLES:
        raise ValueError("Use at most eight dialogue characters per scene")
    if has_cast:
        raw_cast = data["visible_cast"]
        if type(raw_cast) is not list or not 1 <= len(raw_cast) <= MAX_ROLES:
            raise ValueError("visible_cast must specify 1–8 unique character IDs")
        cast = tuple(sorted(_id(role, "visible_cast character_id") for role in raw_cast))
        if len({role.casefold() for role in cast}) != len(cast):
            raise ValueError("Duplicate or case-ambiguous visible_cast character ID")
        if not set(roles.values()).issubset(cast):
            raise ValueError("Every cue speaker must be listed in visible_cast")
    else:
        cast = tuple(sorted(roles.values()))
    return Script(tuple(lines), _ordinals(data["breath_frames_24fps"], frames, "breath anchors"),
                  _ordinals(data["bar_frames_24fps"], frames, "bar anchors"), cast)


def parse_timing_grid(doc: object, samples: int, rate: int) -> tuple[tuple[int, ...], tuple[int, ...]]:
    frames = picture_frames(samples, rate)
    data = _closed(doc, _C_FIELDS, "timing grid")
    if (data["schema_version"] != "1.0" or type(data["fps"]) is not int or data["fps"] != FPS
            or not _number(data["bpm"], 20, 350)
            or not _number(data["duration_sec"], 0, samples / rate + 1e-6)
            or abs(data["duration_sec"] - samples / rate) > 1e-6):
        raise ValueError("Timing grid does not match 24 fps and the exact BGM clock")
    beats = _ordinals(data["beat_frames_24fps"], frames, "beat frames")
    cuts = _ordinals(data["recommended_cut_frames_24fps"], frames, "cut frames")
    if not beats or not cuts or cuts[0] != 0:
        raise ValueError("Timing grid has no beat or zero-origin cut anchors")
    markers = data["section_markers"]
    if type(markers) is not list or not 1 <= len(markers) <= frames:
        raise ValueError("Invalid timing section list")
    marks = []
    for marker in markers:
        marker = _closed(marker, {"label", "sec", "frame_24fps"}, "section")
        frame = _frame(marker["frame_24fps"], frames, "section frame")
        sec, label = marker["sec"], marker["label"]
        if (type(label) is not str or label not in _SECTIONS or not _number(sec, 0, samples / rate)
                or abs(sec * FPS - frame) > .500001 or (marks and frame <= marks[-1])):
            raise ValueError("Inconsistent timing section clock")
        if not marks and (frame, sec, label) != (0, 0, "intro"):
            raise ValueError("Timing sections must start with the zero-origin intro")
        marks.append(frame)
    return tuple(sorted(set(cuts).union(marks))), beats


def _frame_sample(frame: int, rate: int) -> int:
    # First sample at or after the exact rational picture-frame boundary.
    return (frame * rate + FPS - 1) // FPS


def minimum_gap_samples(rate: int) -> int:
    return (rate * MIN_GAP_MS + 999) // 1000


def plan(script: Script, anchors: tuple[tuple[int, ...], tuple[int, ...]],
         lengths: Mapping[str, int], samples: int, rate: int) -> tuple[Cue, ...]:
    """Prefer the first feasible supplied anchor without starving another cue."""
    picture_frames(samples, rate)
    gap = minimum_gap_samples(rate)
    begins, latest, durations = [], [], []
    for line in script.lines:
        n = lengths[line.wav]
        if type(n) is not int or not (rate + 99) // 100 <= n <= samples:
            raise ValueError(f"Invalid clip duration for {line.line_id}")
        begins.append(_frame_sample(line.earliest_frame, rate))
        latest.append(min(samples - n, _frame_sample(line.latest_frame, rate)))
        durations.append(n)
    # Find each cue's latest feasible start before choosing any optional anchor.
    # This preserves authored order but avoids a late bar causing avoidable failure.
    for i in range(len(latest) - 2, -1, -1):
        latest[i] = min(latest[i], latest[i + 1] - gap - durations[i])
    by_sample = {}
    for label, values in (("breath", script.breath), ("bar", script.bar),
                          ("phrase", anchors[0]), ("beat", anchors[1])):
        for frame in values:
            by_sample.setdefault(_frame_sample(frame, rate), label)
    chosen = tuple(sorted(by_sample))
    rows = []
    previous_end = -gap
    for line, begin, end_limit, length in zip(script.lines, begins, latest, durations, strict=True):
        lower = max(begin, previous_end + gap)
        if lower > end_limit:
            raise ValueError(f"No non-overlapping slot for {line.line_id} with a 180 ms gap")
        j = bisect_left(chosen, lower)
        start = chosen[j] if j < len(chosen) and chosen[j] <= end_limit else lower
        anchor = by_sample[start] if j < len(chosen) and start == chosen[j] else "window"
        previous_end = start + length
        rows.append(Cue(line, start, previous_end, anchor))
    return tuple(rows)


def align(cues: tuple[Cue, ...], clips: Mapping[str, np.ndarray], samples: int,
          role_float_budget: int, *, visible_cast: tuple[str, ...] | None = None) -> dict[str, np.ndarray]:
    """Each actor, even an entirely silent listener, gets its own stereo array."""
    speakers = {cue.line.character_id for cue in cues}
    roles = tuple(sorted(speakers)) if visible_cast is None else visible_cast
    if not roles or len(roles) > MAX_ROLES or len(set(roles)) != len(roles) or not speakers.issubset(roles):
        raise ValueError("Aligned dialogue cast does not cover all speakers")
    if samples * 2 * len(roles) > role_float_budget:
        raise ValueError("Aligned dialogue sample budget exceeded; split the episode into scenes")
    aligned = {role: np.zeros((samples, 2), dtype=np.float32) for role in roles}
    for cue in cues:
        clip = clips[cue.line.wav]
        if (clip.ndim != 2 or clip.shape not in ((cue.end - cue.start, 1), (cue.end - cue.start, 2))
                or not np.any(clip)):
            raise ValueError(f"Invalid or silent clip for {cue.line.line_id}")
        aligned[cue.line.character_id][cue.start:cue.end] = clip
    return aligned


def receipt(cues: tuple[Cue, ...], samples: int, rate: int) -> dict:
    return {"schema_version": "1.0", "fps": FPS, "sample_rate_hz": rate, "sample_frames": samples,
            "min_gap_samples": minimum_gap_samples(rate),
            "cues": [{"line_id": c.line.line_id, "character_id": c.line.character_id,
                      "start_sample": c.start, "end_sample": c.end, "anchor": c.anchor} for c in cues]}
