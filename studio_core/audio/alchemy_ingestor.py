"""Microphone Humming-to-MIDI Motif Ingestor (YIN `f0`) & Phase 2 Alchemy Probes (MIT Clean-Room).

Capabilities:
1. FFT-accelerated YIN fundamental frequency (`f0`) pitch tracker (De Cheveigné & Kawahara, 2002)
   with Cumulative Mean Normalized Difference Function (CMNDF) and parabolic lag interpolation.
2. Legato & staccato vocal hum note segmentation, scale/key detection, 16th-beat quantization,
   and direct conversion into `MusePattern` DSL + full 5-track `WishBlueprint`.
3. Non-invasive runtime environment & `.venv-gpu` probes for commercial-safe Phase 2 tools:
   - `Demucs v4` (`MIT` license — 4-stem source separation)
   - `BasicPitch` (`Apache-2.0` license — polyphonic audio-to-MIDI transcription)
"""

from __future__ import annotations

import importlib.util
import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf
from scipy import signal

from ..models import MAX_DYNAMIC_TRACKS, TrackMixSpec, WishBlueprint, quarter_beats_per_bar
from ..prosody_guard import snap_pitch_to_scale
from ..safe_fs import safe_open_read_binary
from ..style_learner import _detect_key_from_chroma, _estimate_bpm_from_audio
from ..wish_composer import compose_wish_blueprint, notes_to_musepattern


def yin_pitch_track(
    mono: np.ndarray,
    sr: int,
    fmin_hz: float = 75.0,
    fmax_hz: float = 880.0,
    frame_ms: float = 40.0,
    hop_ms: float = 10.0,
    yin_threshold: float = 0.15,
    rms_gate_db: float = -44.0,
) -> list[dict[str, float]]:
    """Extracts frame-by-frame `(time_s, f0_hz, midi_float, confidence, rms)` using YIN."""
    x = np.asarray(mono, dtype=np.float64).reshape(-1)
    if len(x) == 0:
        return []
    x = x - float(np.mean(x))

    w_len = max(64, int(round(sr * frame_ms * 0.001)))
    hop = max(16, int(round(sr * hop_ms * 0.001)))
    tau_min = max(2, int(sr / max(120.0, fmax_hz)))
    tau_max = max(tau_min + 4, int(sr / max(40.0, fmin_hz)))

    if len(x) < w_len + tau_max + 2:
        x = np.pad(x, (0, w_len + tau_max + 2 - len(x)))

    rms_floor = 10.0 ** (rms_gate_db / 20.0)
    ext_len = w_len + tau_max
    n_fft = 1 << (w_len + ext_len).bit_length()

    frames: list[dict[str, float]] = []
    taus = np.arange(1, tau_max + 1, dtype=np.float64)

    for start in range(0, len(x) - ext_len, hop):
        u = x[start : start + w_len]
        rms = float(math.sqrt(float(np.mean(u * u)) + 1e-16))
        t_sec = start / sr
        if rms < rms_floor:
            frames.append({"time_s": t_sec, "f0_hz": 0.0, "midi_float": 0.0, "confidence": 0.0, "rms": rms})
            continue

        v = x[start : start + ext_len]
        e0 = float(np.dot(u, u))
        csum = np.concatenate([[0.0], np.cumsum(v * v)])
        e_tau = csum[w_len : w_len + tau_max + 1] - csum[0 : tau_max + 1]

        spec_u = np.fft.rfft(u, n=n_fft)
        spec_v = np.fft.rfft(v, n=n_fft)
        r_tau = np.fft.irfft(np.conj(spec_u) * spec_v, n=n_fft)[: tau_max + 1]

        diff = np.maximum(0.0, e0 + e_tau - 2.0 * r_tau)
        running_sum = np.cumsum(diff[1:])
        cmndf = np.ones(tau_max + 1, dtype=np.float64)
        cmndf[1:] = np.where(running_sum > 1e-12, diff[1:] * taus / running_sum, 1.0)

        # YIN Step 4: absolute threshold search with local minimum walk
        chosen_tau = -1
        tau = tau_min
        while tau < tau_max:
            if cmndf[tau] < yin_threshold:
                while tau + 1 < tau_max and cmndf[tau + 1] < cmndf[tau]:
                    tau += 1
                chosen_tau = tau
                break
            tau += 1

        if chosen_tau < 0:
            sub = cmndf[tau_min : tau_max + 1]
            best_rel = int(np.argmin(sub))
            if float(sub[best_rel]) < 0.34:
                chosen_tau = tau_min + best_rel

        if chosen_tau <= 0:
            frames.append({"time_s": t_sec, "f0_hz": 0.0, "midi_float": 0.0, "confidence": 0.0, "rms": rms})
            continue

        # YIN Step 5: parabolic interpolation around `chosen_tau`
        frac_tau = float(chosen_tau)
        if 1 <= chosen_tau < tau_max:
            s0, s1, s2 = float(cmndf[chosen_tau - 1]), float(cmndf[chosen_tau]), float(cmndf[chosen_tau + 1])
            denom = 2.0 * (2.0 * s1 - s2 - s0)
            if abs(denom) > 1e-12:
                delta = float(np.clip((s2 - s0) / denom, -0.5, 0.5))
                frac_tau = chosen_tau + delta

        f0_hz = float(sr / max(1.0, frac_tau))
        if not (fmin_hz * 0.9 <= f0_hz <= fmax_hz * 1.08):
            frames.append({"time_s": t_sec, "f0_hz": 0.0, "midi_float": 0.0, "confidence": 0.0, "rms": rms})
            continue

        conf = float(np.clip(1.0 - cmndf[chosen_tau], 0.0, 1.0))
        midi_f = 69.0 + 12.0 * math.log2(f0_hz / 440.0)
        frames.append(
            {
                "time_s": round(t_sec, 4),
                "f0_hz": round(f0_hz, 3),
                "midi_float": round(midi_f, 3),
                "confidence": round(conf, 3),
                "rms": round(rms, 5),
            }
        )
    return frames


MAX_HUM_DURATION_SEC = 60.0
MAX_HUM_CHANNELS = 8
MAX_HUM_DECODED_SAMPLES = 6_000_000


def extract_hum_motif(
    audio_or_path: str | Path | np.ndarray,
    sample_rate: int | None = None,
    bpm: int | None = None,
    key_root: str | None = None,
    scale_mode: str | None = None,
    quantize_step_beats: float = 0.25,
    max_duration_sec: float = MAX_HUM_DURATION_SEC,
    time_sig: str = "4/4",
) -> dict[str, Any]:
    """Converts a hummed WAV file or buffer into quantized MIDI notes, intervals, and `MusePattern` DSL."""
    max_sec = max(2.0, min(120.0, float(max_duration_sec)))
    if isinstance(audio_or_path, (str, Path)):
        path = Path(audio_or_path)
        with safe_open_read_binary(path.parent, path.name) as audio, sf.SoundFile(audio, "r") as snd:
            sr = int(snd.samplerate)
            channels = int(snd.channels)
            if sr < 8000 or sr > 192000:
                raise ValueError(f"Unsupported hum audio sample rate: {sr} Hz.")
            if channels < 1 or channels > MAX_HUM_CHANNELS:
                raise ValueError(
                    f"Unsupported hum audio channel count: {channels} (maximum allowed is {MAX_HUM_CHANNELS})."
                )
            max_frames = min(int(sr * max_sec), max(1, MAX_HUM_DECODED_SAMPLES // channels))
            mono_chunks: list[np.ndarray] = []
            remaining = max_frames
            while remaining > 0:
                block = snd.read(frames=min(65536, remaining), dtype="float64", always_2d=True)
                if block.size == 0:
                    break
                mono_chunks.append(np.mean(block, axis=1).astype(np.float64))
                remaining -= int(block.shape[0])
        if not mono_chunks:
            raise ValueError("Hum audio file contains zero audio frames.")
        mono = np.concatenate(mono_chunks)
    else:
        arr = np.asarray(audio_or_path, dtype=np.float64)
        channels = int(arr.shape[1]) if arr.ndim > 1 else 1
        if channels < 1 or channels > MAX_HUM_CHANNELS:
            raise ValueError(
                f"Unsupported hum audio channel count: {channels} (maximum allowed is {MAX_HUM_CHANNELS})."
            )
        sr = int(sample_rate or 44100)
        max_frames = min(int(sr * max_sec), max(1, MAX_HUM_DECODED_SAMPLES // channels))
        if arr.shape[0] > max_frames:
            arr = arr[:max_frames]
        mono = np.mean(arr, axis=1) if arr.ndim > 1 else arr

    hop_ms = 10.0
    hop_s = hop_ms * 0.001
    frames = yin_pitch_track(mono, sr=sr, hop_ms=hop_ms)

    # Smooth isolated pitch glitches across voiced frames via 5-point median filter
    midi_vals = np.array([f["midi_float"] for f in frames], dtype=np.float64)
    voiced_mask = midi_vals > 0.0
    if np.sum(voiced_mask) >= 5:
        smoothed = signal.medfilt(midi_vals, kernel_size=5)
        midi_vals = np.where(voiced_mask, np.where(smoothed > 0.0, smoothed, midi_vals), 0.0)

    # Segment contiguous voiced contours into discrete notes (handling both detached & legato steps)
    raw_segments: list[tuple[int, int, list[float], list[float]]] = []
    cur_start = -1
    cur_pitches: list[float] = []
    cur_rms: list[float] = []
    step_confirm = 0

    for idx, m_val in enumerate(midi_vals):
        rms_v = frames[idx]["rms"]
        if m_val <= 0.0:
            if cur_start >= 0 and cur_pitches:
                raw_segments.append((cur_start, idx, cur_pitches, cur_rms))
            cur_start = -1
            cur_pitches = []
            cur_rms = []
            step_confirm = 0
            continue

        if cur_start < 0:
            cur_start = idx
            cur_pitches = [float(m_val)]
            cur_rms = [rms_v]
            step_confirm = 0
        else:
            running_med = float(np.median(cur_pitches))
            if abs(float(m_val) - running_med) >= 0.80:
                step_confirm += 1
                if step_confirm >= 3:
                    split_idx = idx - 2
                    if split_idx > cur_start and len(cur_pitches) > 2:
                        raw_segments.append((cur_start, split_idx, cur_pitches[:-2], cur_rms[:-2]))
                    cur_start = split_idx
                    cur_pitches = [ float(midi_vals[k]) for k in range(split_idx, idx + 1) if midi_vals[k] > 0 ]
                    cur_rms = [ frames[k]["rms"] for k in range(split_idx, idx + 1) ]
                    step_confirm = 0
                    continue
            else:
                step_confirm = 0
            cur_pitches.append(float(m_val))
            cur_rms.append(rms_v)

    if cur_start >= 0 and cur_pitches:
        raw_segments.append((cur_start, len(midi_vals), cur_pitches, cur_rms))

    # Filter micro-glitches (< 65 ms)
    min_frames = max(4, int(round(0.065 / hop_s)))
    valid_segments = [s for s in raw_segments if (s[1] - s[0]) >= min_frames and len(s[2]) >= 3]

    # Auto-detect key/scale from pitch-class histogram if not specified
    chroma = np.zeros(12, dtype=np.float64)
    for s0, s1, p_list, _ in valid_segments:
        med_p = int(round(float(np.median(p_list))))
        chroma[med_p % 12] += float(s1 - s0)

    det_key, det_mode, _ = _detect_key_from_chroma(chroma)
    active_key = key_root or det_key
    active_mode = scale_mode or det_mode
    active_bpm = int(bpm) if bpm else _estimate_bpm_from_audio(mono, sr)[0]

    beats_per_sec = active_bpm / 60.0
    q_grid = max(0.125, float(quantize_step_beats))
    first_onset_s = valid_segments[0][0] * hop_s if valid_segments else 0.0

    quantized_notes: list[dict[str, Any]] = []
    peak_rms_all = max((max(seg[3]) for seg in valid_segments), default=0.1) + 1e-9

    for s0, s1, p_list, r_list in valid_segments:
        rel_start_s = max(0.0, s0 * hop_s - first_onset_s)
        dur_s = max(0.08, (s1 - s0) * hop_s)
        q_beat = round((rel_start_s * beats_per_sec) / q_grid) * q_grid
        q_dur = max(q_grid, round((dur_s * beats_per_sec) / q_grid) * q_grid)

        raw_midi = int(round(float(np.median(p_list))))
        snapped_midi = snap_pitch_to_scale(max(48, min(84, raw_midi)), active_key, active_mode)
        rel_vel = float(np.mean(r_list)) / peak_rms_all
        velocity = int(np.clip(74 + rel_vel * 34, 60, 114))

        if quantized_notes and q_beat < quantized_notes[-1]["beat"] + 0.125:
            q_beat = round(quantized_notes[-1]["beat"] + quantized_notes[-1]["duration"], 3)

        quantized_notes.append(
            {
                "beat": round(float(q_beat), 3),
                "duration": round(float(q_dur), 3),
                "pitch": int(snapped_midi),
                "raw_pitch": int(raw_midi),
                "velocity": velocity,
            }
        )

    pitches = [n["pitch"] for n in quantized_notes]
    intervals = [pitches[i + 1] - pitches[i] for i in range(len(pitches) - 1)]
    est_bars = max(1, int(math.ceil(((quantized_notes[-1]["beat"] + quantized_notes[-1]["duration"]) / quarter_beats_per_bar(time_sig)))) if quantized_notes else 2)
    pattern_dsl = notes_to_musepattern(quantized_notes, key_root=active_key, scale_mode=active_mode, bars=est_bars, time_sig=time_sig)

    return {
        "bpm": active_bpm,
        "detected_key": active_key,
        "detected_scale": active_mode,
        "note_count": len(quantized_notes),
        "notes": quantized_notes,
        "motif_intervals": intervals,
        "pattern_dsl": pattern_dsl,
        "voiced_frame_count": int(np.sum(voiced_mask)),
    }


def _quantize_transcription(events: list[dict], bpm: int) -> list[dict]:
    notes = []
    for event in events[:4096]:
        try:
            start, end = float(event["start_sec"]), float(event["end_sec"])
            pitch, velocity = int(event["pitch"]), int(event["velocity"])
        except (TypeError, ValueError, OverflowError, KeyError):
            continue
        if not (0 <= start < end <= 90.1 and 0 <= pitch <= 127 and 1 <= velocity <= 127):
            continue
        beat = round(start * bpm / 15) / 4
        notes.append({"beat": beat, "duration": max(.25, round(end * bpm / 15) / 4 - beat),
                      "pitch": pitch, "velocity": velocity})
    return sorted(notes, key=lambda n: (n["beat"], n["pitch"]))


def _import_tracks(bp: WishBlueprint, tracks: dict[str, list[dict]]) -> list[str]:
    imported = []
    for key, label, instrument, role in (
        ("vocals", "转谱 · 主旋律", "intimate_folk", "lead_solo"),
        ("other", "转谱 · 伴奏", "warm_piano", "rhythm"),
        ("bass", "转谱 · 低音", "warm_upright_bass", "bass"),
    ):
        notes = tracks.get(key)
        if not notes or len(bp.tracks_mix) >= MAX_DYNAMIC_TRACKS:
            continue
        track = TrackMixSpec(f"take_{key}", label, instrument, gain_db=-7, role=role)
        bp.tracks_mix.append(track)
        imported.append(track.name)
        cursor = 0
        for section in bp.sections:
            boundary = cursor + section.bars * bp.beats_per_bar()
            section.track_notes[track.name] = [
                {**event, "beat": event["beat"] - cursor,
                 "duration": min(event["duration"], boundary - event["beat"])}
                for event in notes if cursor <= event["beat"] < boundary
            ]
            cursor = boundary
    return imported


def hum_to_blueprint(
    hum_wav_or_audio: str | Path | np.ndarray,
    wish_text: str = "根据哼唱动机编配温暖律动编曲",
    sample_rate: int | None = None,
    genre_pack_id: str | None = None,
    language_mode: str = "zh",
    vocal_gender: str = "female",
    packs_dir: str | None = None,
    *,
    transcribe: Callable[[Path], dict] | None = None,
    time_sig: str = "4/4",
) -> tuple[WishBlueprint, dict[str, Any]]:
    """End-to-end Hum-to-Song pipeline: extracts YIN motif and seeds `LEGO Pipeline` arrangement."""
    motif = extract_hum_motif(hum_wav_or_audio, sample_rate=sample_rate, time_sig=time_sig)
    tracks = {}
    if transcribe and isinstance(hum_wav_or_audio, (Path, str)) and Path(hum_wav_or_audio).suffix.lower() == ".wav":
        result = transcribe(Path(hum_wav_or_audio))
        if result.get("degraded") is False and isinstance(result.get("tracks"), dict):
            tracks = {
                k: _quantize_transcription(events, motif["bpm"])
                for k, events in result["tracks"].items() if k in ("vocals", "other", "bass") and isinstance(events, list)
            }
            melody = _quantize_transcription(result.get("notes", []), motif["bpm"])
            if melody:
                tracks["vocals"] = melody
                pitches = [event["pitch"] for event in melody]
                bars = math.ceil((melody[-1]["beat"] + melody[-1]["duration"]) / quarter_beats_per_bar(time_sig))
                pattern = notes_to_musepattern(melody, motif["detected_key"], motif["detected_scale"], bars, time_sig)
                motif.update(notes=melody, note_count=len(melody), pattern_dsl=pattern,
                             motif_intervals=[b - a for a, b in zip(pitches, pitches[1:])])
        if not any(tracks.values()):
            motif["degrade_reason"] = result.get("reason", "no_pitched_stems")
    bp = compose_wish_blueprint(
        wish_text=wish_text,
        genre_pack_id=genre_pack_id,
        language_mode=language_mode,
        vocal_gender=vocal_gender,
        bpm_override=motif["bpm"],
        key_override=motif["detected_key"],
        seed_motif_intervals=motif["motif_intervals"] or None,
        time_sig=time_sig,
        packs_dir=packs_dir,
    )
    motif["imported_tracks"] = _import_tracks(bp, tracks)
    motif["engine"] = "demucs_v4_basic_pitch_onnx" if motif["imported_tracks"] else "yin"
    bp.provenance["hum_alchemy"] = {
        "imported_tracks": motif["imported_tracks"],
        "engine": motif["engine"],
        "note_count": motif["note_count"],
        "detected_key": motif["detected_key"],
        "detected_scale": motif["detected_scale"],
        "motif_intervals": motif["motif_intervals"],
        "pattern_dsl": motif["pattern_dsl"],
    }
    return bp, motif


def probe_phase2_alchemy_tools(workspace_root: str | Path | None = None) -> dict[str, Any]:
    """Probes commercial-safe Phase 2 audio alchemy packages (`Demucs v4` MIT, `BasicPitch` Apache-2.0)."""
    from ..safe_fs import resolve_data_root

    root = Path(workspace_root) if workspace_root else resolve_data_root(Path(__file__).resolve().parent.parent.parent)
    gpu_venv_dir = Path(os.environ.get("MUSEWISH_GPU_VENV", str(resolve_data_root(root) / ".venv-gpu")))
    gpu_py = gpu_venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def _has_pkg_in_gpu_venv(mod_name: str) -> bool:
        if not gpu_py.exists():
            return False
        try:
            proc = subprocess.run(
                [str(gpu_py), "-c", f"import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('{mod_name}') else 1)"],
                capture_output=True,
                timeout=3.0,
                check=False,
            )
            return proc.returncode == 0
        except Exception:
            return False

    demucs_local = importlib.util.find_spec("demucs") is not None or shutil.which("demucs") is not None
    basic_pitch_local = importlib.util.find_spec("basic_pitch") is not None or shutil.which("basic-pitch") is not None

    demucs_gpu = _has_pkg_in_gpu_venv("demucs")
    basic_pitch_gpu = _has_pkg_in_gpu_venv("basic_pitch")

    return {
        "gpu_venv_path": str(gpu_venv_dir),
        "gpu_venv_exists": gpu_venv_dir.exists(),
        "tools": {
            "demucs_v4": {
                "name": "Demucs v4 Stem Separator",
                "license": "MIT",
                "commercial_safe": True,
                "available": bool(demucs_local or demucs_gpu),
                "runtime": "gpu_venv" if demucs_gpu else ("current_env" if demucs_local else "fallback_dsp"),
            },
            "basic_pitch": {
                "name": "Spotify BasicPitch Polyphonic Audio-to-MIDI",
                "license": "Apache-2.0",
                "commercial_safe": True,
                "available": bool(basic_pitch_local or basic_pitch_gpu),
                "runtime": "gpu_venv" if basic_pitch_gpu else ("current_env" if basic_pitch_local else "fallback_yin"),
            },
        },
    }
