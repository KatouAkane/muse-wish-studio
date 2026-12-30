"""Deterministic offline reference timing on the sample clock, exported at 24 fps."""
from __future__ import annotations

import math

import numpy as np

FPS = 24


def frame24(seconds: float) -> int:
    """Round to the nearest frame; positive half ties advance."""
    return math.floor(seconds * FPS + .5)


def _hop_rms(audio: np.ndarray, hop: int) -> np.ndarray:
    n = len(audio) // hop
    x = audio[:n * hop].reshape(n, hop, audio.shape[1])
    return np.sqrt(np.einsum("ijk,ijk->i", x, x, dtype=np.float64) / (hop * audio.shape[1]))


def _local_maxima(values: np.ndarray, threshold: float, radius: int) -> np.ndarray:
    """Loudest-first nonmaximum suppression; equal candidates prefer earliest."""
    candidates = np.flatnonzero(
        (values >= threshold) & (values > np.r_[-np.inf, values[:-1]])
        & (values >= np.r_[values[1:], -np.inf])
    )
    chosen = []
    blocked = np.zeros(len(values), dtype=bool)
    for index in candidates[np.argsort(-values[candidates], kind="stable")]:
        if not blocked[index]:
            chosen.append(index)
            blocked[max(0, index - radius):index + radius + 1] = True
    return np.array(sorted(chosen), dtype=np.int64)


def _beat_clock(rms: np.ndarray, hop_sec: float) -> tuple[float, float]:
    # Rising-edge energy novelty uses ratios so loud choruses do not drown out
    # quieter but metronomically synchronized sections.
    eq = np.log(np.maximum(rms, max(float(rms.max()) * .015, 1e-6)))
    novelty = np.maximum(0., np.diff(eq, prepend=eq[0]))
    peaks = _local_maxima(novelty, max(.14, float(novelty.max()) * .07), round(.095 / hop_sec))
    if len(peaks) < 5:
        raise ValueError("Reference does not contain enough distinct beat onsets")
    times = peaks * hop_sec
    gaps = np.diff(times)
    weights = np.minimum(novelty[peaks], np.median(novelty[peaks]) * 2.5)
    lower = 60 / 220
    upper = 60 / 55
    # Candidate where local onsets support a global pulse. The nearest-lag score
    # breaks half-/double-tempo ties without pretending to know the downbeat.
    periods = sorted({round(float(d) / k / .0005) * .0005
                      for d in np.r_[gaps, times[2:] - times[:-2]]
                      for k in range(1, 5) if lower <= d / k <= upper})
    if not periods:
        raise ValueError("No supported tempo in the 55–220 BPM range")
    best = None
    for period in periods:
        cycle = np.exp(2j * np.pi * times / period)
        vector = np.dot(weights, cycle) / weights.sum()
        phase = float(np.angle(vector) * period / (2 * np.pi))
        near = np.abs(gaps - period) <= .045 * period
        scalar = float(abs(vector)) + .42 * float(near.mean())
        if best is None or scalar > best[0]:
            best = (scalar, period, phase)
    score, period, phase = best
    ticks = np.rint((times - phase) / period)
    keep = np.abs(times - (phase + ticks * period)) <= min(.045, period * .10)
    if score < .52 or keep.sum() < max(5, math.ceil(len(peaks) * .42)):
        raise ValueError("Tempo confidence is too low to publish a stable beat grid")
    # Refine the initially discrete estimate against all accepted onset samples.
    t = ticks[keep]
    x = times[keep]
    center = t - np.mean(t)
    slope = float(np.dot(center, x - np.mean(x)) / np.dot(center, center))
    if not lower <= slope <= upper:
        raise ValueError("Refined tempo lies outside the supported range")
    return 60 / slope, float(np.mean(x - slope * t) % slope)


def _section_markers(rms: np.ndarray, hop: int, sample_rate: int, frame_count: int) -> list[dict]:
    hop_sec = hop / sample_rate
    # A persistent energy jump needs both context and a sharp local edge.
    # Isolated kick/snare accents are strongly rejected by the two-sided medians.
    floor = max(1e-6, float(rms.max()) * .015)
    db = 20 * np.log10(np.maximum(rms, floor))
    width = max(3, round(.035 / hop_sec) | 1)
    pad = width // 2
    d = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(db, pad, mode="edge"), width), axis=-1)
    sharp = np.abs(np.diff(d, prepend=d[0]))
    candidates = _local_maxima(sharp, 1.8, round(.12 / hop_sec))
    context = round(.48 / hop_sec)
    exclusion = round(.05 / hop_sec)
    ranked = []
    for idx in candidates:
        if idx < context or len(d) - idx < context:
            continue
        before = float(np.median(d[idx-context:idx-exclusion]))
        after = float(np.median(d[idx+exclusion:idx+context]))
        edge = float(d[idx] - d[idx-1])
        if abs(after-before) >= 4.0 and (after-before) * edge > 0:
            ranked.append((abs(after-before), int(idx), before, after))
    picked = []
    for _, idx, before, after in sorted(ranked, key=lambda row: (-row[0], row[1])):
        if all(abs(idx - current[0]) * hop_sec >= .7 for current in picked):
            picked.append((idx, before, after))
    markers = [{"label": "intro", "sec": 0., "frame_24fps": 0}]
    last = len(picked) - 1
    for j, (idx, before, after) in enumerate(sorted(picked)):
        if after < before:
            label = "outro" if j == last else "bridge"
        elif any(later_idx > idx and later_after > after + 3 for later_idx, _, later_after in picked):
            label = "buildup"
        else:
            label = "drop_chorus"
        # Use the integer sample timestamp for half-up; retain full sample time
        # in the wire so verification cannot cross a half-frame on serialization.
        sample = idx * hop
        frame = (2 * sample * FPS + sample_rate) // (2 * sample_rate)
        if 0 < frame < frame_count and frame > markers[-1]["frame_24fps"]:
            markers.append({"label": label, "sec": sample / sample_rate, "frame_24fps": frame})
    return markers


def analyze_timing(audio: np.ndarray, sample_rate: int) -> dict:
    """Read a stereo/mono beat reference from memory; silence is rejected explicitly."""
    duration = len(audio) / sample_rate
    if duration < 3:
        raise ValueError("Timing reference must be at least three seconds")
    hop = max(1, round(sample_rate * .005))
    hop_sec = hop / sample_rate
    envelope = _hop_rms(audio, hop)
    if float(envelope.max()) < .001:
        raise ValueError("Timing reference is silent")
    bpm, phase = _beat_clock(envelope, hop_sec)
    period = 60 / bpm
    frame_count = math.ceil(len(audio) * FPS / sample_rate)
    if phase < .012 or period - phase < .012:
        phase = 0.
    grid = [frame24(phase + i * period) for i in range(math.ceil((duration - phase) / period))]
    beats = [i for i in grid if 0 <= i < frame_count]
    markers = _section_markers(envelope, hop, sample_rate, frame_count)
    cuts = sorted({0, *beats[::4], *(m["frame_24fps"] for m in markers)})
    return {"schema_version": "1.0", "fps": FPS, "duration_sec": round(duration, 6),
            "bpm": round(bpm, 6), "beat_frames_24fps": beats, "section_markers": markers,
            "recommended_cut_frames_24fps": cuts}
