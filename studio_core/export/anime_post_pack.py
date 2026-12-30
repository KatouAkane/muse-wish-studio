"""Deterministic 48kHz anime post-audio separation stem packager (BV1fhWf6bELE law).

Produces cleanly separated NLE post-edit buses (bgm_master, sfx_bus, room_tone_48k,
and optional dialogue_dry) plus an optional musewish-beat-grid/2 sidecar and SHA-256 manifest.
"""
from __future__ import annotations

import hashlib
import io
import math
import re
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import butter, sosfilt

from ..anime_audio_cli import _dump, _output_path, _publish
from ..anime_loudness import pcm16
from ..safe_fs import directory_session, open_session_file
from .storyboard_grid import BEAT_GRID_V2_SCHEMA, build_beat_grid_v2, validate_beat_grid_v2

ANIME_POST_PACK_SCHEMA = "musewish-anime-post-pack/1"
SEPARATION_LAW = "BV1fhWf6bELE"
ROOM_TONE_RATE_HZ = 48000
ROOM_TONE_DBFS_MIN = -48.0
ROOM_TONE_DBFS_MAX = -38.0
ROOM_TONE_MIN_FADE_MS = 50.0
ROOM_TONE_MAX_FADE_MS = 500.0
_MIN_DURATION_SEC = 0.2
_MAX_DURATION_SEC = 300.0
_MAX_PACK_FRAMES = int(_MAX_DURATION_SEC * ROOM_TONE_RATE_HZ)
_MAX_WAV_BYTES = 4 * 2 * _MAX_PACK_FRAMES + (1 << 20)
_BURN_IN_SAMPLES = 4096
_RESERVED_WIN = re.compile(r"(?i:^(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\..*)?$)")


def _check_finite(value: Any, *, lo: float, hi: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid {name}")
    num = float(value)
    if not math.isfinite(num) or not lo <= num <= hi:
        raise ValueError(f"{name} must be within [{lo}, {hi}]")
    return num


def _check_win_path_parts(parts: tuple[str, ...]) -> None:
    for part in parts:
        cleaned = part.rstrip(" .")
        if _RESERVED_WIN.fullmatch(part) or (cleaned and _RESERVED_WIN.fullmatch(cleaned)):
            raise ValueError("Path cannot contain a Windows reserved device name")


def _safe_out_dir(out_dir: str | Path) -> Path:
    if not isinstance(out_dir, (str, Path)) or not str(out_dir).strip():
        raise ValueError("Provide a new external output directory")
    out = _output_path(str(out_dir))
    _check_win_path_parts(out.parts)
    return out


def _encode_pcm16_wav(samples: np.ndarray, sample_rate_hz: int = ROOM_TONE_RATE_HZ) -> bytes:
    if samples.ndim != 2 or samples.shape[1] not in (1, 2) or samples.dtype != np.dtype("<i2"):
        raise ValueError("Expected contiguous 1/2-channel little-endian PCM16 array")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((samples.shape[1], 2, sample_rate_hz, len(samples), "NONE", "not compressed"))
        wav.writeframes(np.ascontiguousarray(samples).tobytes())
    return buf.getvalue()


def _decode_48k_wav_stream(stream: Any, *, expected_rate: int = ROOM_TONE_RATE_HZ) -> np.ndarray:
    with wave.open(stream, "rb") as wav:
        rate = wav.getframerate()
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        n = wav.getnframes()
        if rate != expected_rate:
            raise ValueError(f"Expected {expected_rate} Hz WAV input, got {rate} Hz")
        if channels not in (1, 2) or width not in (2, 3, 4):
            raise ValueError("Expected uncompressed PCM16/24/32 mono or stereo WAV")
        if not 0 < n <= _MAX_PACK_FRAMES:
            raise ValueError("WAV frame count out of allowed pack bounds")
        raw = wav.readframes(n)
        if len(raw) != n * channels * width:
            raise ValueError("Truncated WAV payload")
    if width == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        v = b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16)
        v = (v ^ 0x800000) - 0x800000
    else:
        v = np.frombuffer(raw, dtype="<i2" if width == 2 else "<i4")
    audio = np.ascontiguousarray(v.reshape(n, channels).astype(np.float32) / float(1 << (8 * width - 1)))
    if channels == 1:
        audio = np.repeat(audio, 2, axis=1)
    return audio


def _load_48k_input(source: str | Path | bytes, *, input_root: str | Path | None,
                    expected_rate: int = ROOM_TONE_RATE_HZ) -> np.ndarray:
    if isinstance(source, (bytes, bytearray, memoryview)):
        raw = bytes(source)
        if not 44 < len(raw) <= _MAX_WAV_BYTES or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
            raise ValueError("Expected bounded RIFF/WAVE bytes")
        return _decode_48k_wav_stream(io.BytesIO(raw), expected_rate=expected_rate)
    if not isinstance(source, (str, Path)):
        raise ValueError("Audio bus input must be a WAV path or bytes")
    raw_str = str(source)
    if not raw_str or raw_str != raw_str.strip() or "\0" in raw_str or not raw_str.lower().endswith(".wav"):
        raise ValueError("Audio bus path must be a clean .wav file")
    if input_root is not None:
        rel_path = Path(raw_str)
        if rel_path.is_absolute() or rel_path.anchor or ":" in raw_str or ".." in rel_path.parts:
            raise ValueError("Use a clean relative .wav path inside input_root")
        _check_win_path_parts(rel_path.parts)
        with directory_session(input_root) as root:
            with open_session_file(root, raw_str, max_bytes=_MAX_WAV_BYTES) as fh:
                return _decode_48k_wav_stream(fh, expected_rate=expected_rate)
    path = Path(source)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Provide input_root for relative WAV paths")
    if ":" in path.name:
        raise ValueError("Unsafe WAV filename")
    _check_win_path_parts(path.parts)
    with directory_session(path.parent) as parent:
        with open_session_file(parent, path.name, max_bytes=_MAX_WAV_BYTES) as fh:
            return _decode_48k_wav_stream(fh, expected_rate=expected_rate)


def synthesize_room_tone_48k(
    duration_sec: float,
    *,
    sample_rate_hz: int = ROOM_TONE_RATE_HZ,
    level_dbfs: float = -43.0,
    seed: int = 42,
    fade_ms: float = 50.0,
    channels: int = 2,
    num_frames: int | None = None,
) -> np.ndarray:
    """Synthesize a deterministic, click-free, filtered 48kHz room-tone bed (PCM16 <i2).

    Prevents dead digital silence between NLE dialogue cuts while keeping edge samples
    strictly at zero via raised-cosine fade-in/fade-out (>= 50 ms).
    """
    if type(sample_rate_hz) is not int or sample_rate_hz != ROOM_TONE_RATE_HZ:
        raise ValueError("room_tone_48k requires sample_rate_hz == 48000")
    dur = _check_finite(duration_sec, lo=_MIN_DURATION_SEC, hi=_MAX_DURATION_SEC, name="duration_sec")
    target_dbfs = _check_finite(level_dbfs, lo=ROOM_TONE_DBFS_MIN, hi=ROOM_TONE_DBFS_MAX, name="level_dbfs")
    fade = _check_finite(fade_ms, lo=ROOM_TONE_MIN_FADE_MS, hi=ROOM_TONE_MAX_FADE_MS, name="fade_ms")
    if type(seed) is not int or not 0 <= seed < (1 << 63):
        raise ValueError("seed must be an integer in [0, 2^63)")
    if type(channels) is not int or channels not in (1, 2):
        raise ValueError("channels must be 1 or 2")

    if num_frames is not None:
        if type(num_frames) is not int or not round(_MIN_DURATION_SEC * sample_rate_hz) <= num_frames <= _MAX_PACK_FRAMES:
            raise ValueError("num_frames out of allowed bounds")
        n_frames = num_frames
    else:
        n_frames = round(dur * sample_rate_hz)
    fade_samples = round(sample_rate_hz * fade / 1000.0)
    min_plateau = round(sample_rate_hz * 0.050)
    if 2 * fade_samples + min_plateau > n_frames:
        raise ValueError("duration_sec too short for symmetric fade-in/fade-out plus steady room-tone plateau")

    rng = np.random.default_rng(seed)
    total = n_frames + _BURN_IN_SAMPLES
    center = rng.standard_normal(total)
    if channels == 2:
        side = rng.standard_normal(total)
        raw = np.column_stack((0.88 * center + 0.12 * side, 0.88 * center - 0.12 * side))
    else:
        raw = center[:, None]

    # Gentle studio room contour: 45 Hz HPF (no sub-rumble/DC), 2.4 kHz LPF + warm 320 Hz tilt.
    sos_hp = butter(2, 45.0, btype="highpass", fs=sample_rate_hz, output="sos")
    sos_lp = butter(2, 2400.0, btype="lowpass", fs=sample_rate_hz, output="sos")
    sos_warm = butter(1, 320.0, btype="lowpass", fs=sample_rate_hz, output="sos")

    shaped = sosfilt(sos_lp, sosfilt(sos_hp, raw, axis=0), axis=0)
    warm = sosfilt(sos_warm, shaped, axis=0)
    bed = (0.65 * warm + 0.35 * shaped)[_BURN_IN_SAMPLES:]
    bed -= np.mean(bed, axis=0, keepdims=True)

    # Calibrate on the full stationary un-faded bed to avoid short-interior variance blow-up.
    rms = float(np.sqrt(np.mean(bed ** 2)))
    target_rms = 10.0 ** (target_dbfs / 20.0)
    bed *= target_rms / max(rms, 1e-12)

    ceiling = min(0.08, target_rms * 4.5)
    bed = ceiling * np.tanh(bed / ceiling)
    rms_after = float(np.sqrt(np.mean(bed ** 2)))
    bed *= target_rms / max(rms_after, 1e-12)

    ramp = np.sin(np.linspace(0.0, np.pi / 2.0, fade_samples, dtype=np.float64)) ** 2
    bed[:fade_samples] *= ramp[:, None]
    bed[-fade_samples:] *= ramp[::-1, None]

    pcm = np.rint(np.clip(bed, -1.0, 32767.0 / 32768.0) * 32768.0).astype("<i2")
    pcm[0] = 0
    pcm[-1] = 0
    return np.ascontiguousarray(pcm)


def _measure_pcm16_levels(pcm: np.ndarray, fade_samples: int) -> tuple[float, float]:
    norm = pcm.astype(np.float64) / 32768.0
    interior = norm[fade_samples:len(norm) - fade_samples] if len(norm) > 2 * fade_samples else norm
    rms = float(np.sqrt(np.mean(interior ** 2)))
    peak = float(np.max(np.abs(norm)))
    rms_db = round(20.0 * math.log10(max(rms, 1e-12)), 2)
    peak_db = round(20.0 * math.log10(max(peak, 1e-12)), 2)
    return rms_db, peak_db


def _pad_to_frames(audio: np.ndarray, n_frames: int, label: str) -> np.ndarray:
    if len(audio) > n_frames:
        raise ValueError(f"{label} exceeds pack duration ({len(audio)} > {n_frames} frames)")
    if len(audio) == n_frames:
        return audio
    out = np.zeros((n_frames, 2), dtype=np.float32)
    out[:len(audio)] = audio
    return out


def export_anime_post_stem_pack(
    *,
    out_dir: str | Path,
    bgm_master: str | Path | bytes | None = None,
    dialogue_dry: str | Path | bytes | None = None,
    sfx_bus: str | Path | bytes | None = None,
    input_root: str | Path | None = None,
    duration_sec: float | None = None,
    room_tone_dbfs: float = -43.0,
    room_tone_seed: int = 42,
    room_tone_fade_ms: float = 50.0,
    beat_grid: dict[str, Any] | None = None,
    bpm: float | None = None,
    beats_per_bar: int = 4,
    section_boundaries_sec: list[float] | None = None,
    title: str = "",
    sample_rate_hz: int = ROOM_TONE_RATE_HZ,
) -> dict[str, Any]:
    """Package separated 48kHz anime post-edit buses + deterministic room tone + beat-grid v2."""
    if type(sample_rate_hz) is not int or sample_rate_hz != ROOM_TONE_RATE_HZ:
        raise ValueError("Anime post stem pack requires 48000 Hz sample clock")
    if bgm_master is None and duration_sec is None:
        raise ValueError("Provide bgm_master or duration_sec")
    if beat_grid is not None and bpm is not None:
        raise ValueError("Provide either beat_grid or bpm, not both")

    out = _safe_out_dir(out_dir)

    if bgm_master is not None:
        bgm_arr = _load_48k_input(bgm_master, input_root=input_root, expected_rate=sample_rate_hz)
        n_frames = len(bgm_arr)
        actual_dur = n_frames / float(sample_rate_hz)
        if not _MIN_DURATION_SEC <= actual_dur <= _MAX_DURATION_SEC:
            raise ValueError("bgm_master duration must be within [0.2, 300.0] seconds")
        if duration_sec is not None:
            req_dur = _check_finite(duration_sec, lo=_MIN_DURATION_SEC, hi=_MAX_DURATION_SEC, name="duration_sec")
            if abs(actual_dur - req_dur) > 0.02:
                raise ValueError("bgm_master duration does not match requested duration_sec")
        bgm_source = "staged_input"
    else:
        req_dur = _check_finite(duration_sec, lo=_MIN_DURATION_SEC, hi=_MAX_DURATION_SEC, name="duration_sec")
        n_frames = round(req_dur * sample_rate_hz)
        actual_dur = n_frames / float(sample_rate_hz)
        bgm_arr = np.zeros((n_frames, 2), dtype=np.float32)
        bgm_source = "synthesized_silence"

    if sfx_bus is not None:
        sfx_arr = _pad_to_frames(
            _load_48k_input(sfx_bus, input_root=input_root, expected_rate=sample_rate_hz),
            n_frames,
            "sfx_bus",
        )
        sfx_source = "staged_input"
    else:
        sfx_arr = np.zeros((n_frames, 2), dtype=np.float32)
        sfx_source = "synthesized_silence"

    dialogue_arr = None
    if dialogue_dry is not None:
        dialogue_arr = _pad_to_frames(
            _load_48k_input(dialogue_dry, input_root=input_root, expected_rate=sample_rate_hz),
            n_frames,
            "dialogue_dry",
        )

    room_tone_pcm = synthesize_room_tone_48k(
        actual_dur,
        sample_rate_hz=sample_rate_hz,
        level_dbfs=room_tone_dbfs,
        seed=room_tone_seed,
        fade_ms=room_tone_fade_ms,
        channels=2,
        num_frames=n_frames,
    )

    fade_samples = round(sample_rate_hz * float(room_tone_fade_ms) / 1000.0)
    measured_rms_db, peak_db = _measure_pcm16_levels(room_tone_pcm, fade_samples)

    grid_doc = None
    if beat_grid is not None:
        grid_doc = validate_beat_grid_v2(beat_grid, expected_sample_rate_hz=sample_rate_hz)
        if abs(float(grid_doc["duration_sec"]) - actual_dur) > 0.05:
            raise ValueError("beat_grid duration_sec does not match audio pack duration")
    elif bpm is not None:
        grid_doc = build_beat_grid_v2(
            bpm=bpm,
            duration_sec=actual_dur,
            sample_rate_hz=sample_rate_hz,
            beats_per_bar=beats_per_bar,
            section_boundaries_sec=section_boundaries_sec,
            title=title,
        )

    files: dict[str, bytes] = {}
    buses: dict[str, dict[str, Any]] = {}

    def _stage_bus(key: str, filename: str, pcm_arr: np.ndarray, source_kind: str) -> None:
        raw = _encode_pcm16_wav(pcm_arr, sample_rate_hz)
        files[filename] = raw
        buses[key] = {
            "file": filename,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "sample_frames": len(pcm_arr),
            "source": source_kind,
        }

    _stage_bus("bgm_master", "bgm_master.wav", pcm16(bgm_arr), bgm_source)
    _stage_bus("sfx_bus", "sfx_bus.wav", pcm16(sfx_arr), sfx_source)
    _stage_bus("room_tone_48k", "room_tone_48k.wav", room_tone_pcm, "synthesized_room_tone")
    if dialogue_arr is not None:
        _stage_bus("dialogue_dry", "dialogue_dry.wav", pcm16(dialogue_arr), "staged_input")

    grid_meta = None
    if grid_doc is not None:
        grid_bytes = _dump(grid_doc)
        files["beat_grid_storyboard.json"] = grid_bytes
        grid_meta = {
            "file": "beat_grid_storyboard.json",
            "schema_version": BEAT_GRID_V2_SCHEMA,
            "sha256": hashlib.sha256(grid_bytes).hexdigest(),
            "beat_count": len(grid_doc["beat_times_ms"]),
            "strong_cut_count": len(grid_doc["strong_cut_ms"]),
        }

    manifest: dict[str, Any] = {
        "schema_version": ANIME_POST_PACK_SCHEMA,
        "separation_law": SEPARATION_LAW,
        "sample_rate_hz": sample_rate_hz,
        "channels": 2,
        "sample_format": "s16le",
        "sample_frames": n_frames,
        "duration_sec": round(actual_dur, 6),
        "room_tone": {
            "file": "room_tone_48k.wav",
            "target_dbfs": float(room_tone_dbfs),
            "measured_rms_dbfs": measured_rms_db,
            "peak_dbfs": peak_db,
            "seed": room_tone_seed,
            "fade_ms": float(room_tone_fade_ms),
            "edge_zero_clicks": bool(
                not np.any(room_tone_pcm[0]) and not np.any(room_tone_pcm[-1])
            ),
        },
        "buses": buses,
    }
    if grid_meta is not None:
        manifest["beat_grid_storyboard"] = grid_meta

    files["anime_post_stem_manifest.json"] = _dump(manifest)
    _publish(out, files)
    return manifest
