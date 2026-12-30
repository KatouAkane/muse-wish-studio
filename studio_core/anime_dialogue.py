"""Side-chain dialogue integration: independent mouth tracks, linked stereo master."""
from __future__ import annotations

import math

import numpy as np

from .anime_loudness import master_dialogue
from .anime_timing import FPS

_MIN_SPEECH = .0025


def _rms_at(audio: np.ndarray, boundaries: np.ndarray) -> np.ndarray:
    power = np.einsum("ij,ij->i", audio, audio, dtype=np.float64) / audio.shape[1]
    acc = np.r_[0., np.cumsum(power)]
    return np.sqrt(np.maximum(0, np.diff(acc[boundaries]) / np.maximum(1, np.diff(boundaries))))


def _stereo(audio: np.ndarray) -> np.ndarray:
    return audio if audio.shape[1] == 2 else np.repeat(audio, 2, axis=1)


def _threshold(envelope: np.ndarray) -> float:
    active = envelope[envelope > _MIN_SPEECH]
    return max(_MIN_SPEECH, .065 * float(np.percentile(active, 85))) if len(active) else _MIN_SPEECH


def mouth_track(audio: np.ndarray, sample_rate: int, total_samples: int) -> list[str]:
    """Energy-driven visual proxy, not ASR or phoneme/vowel recognition."""
    frames = math.ceil(total_samples * FPS / sample_rate)
    boundaries = np.minimum(len(audio), (np.arange(frames + 1) * sample_rate + FPS - 1) // FPS)
    energy = _rms_at(audio, boundaries)
    threshold = _threshold(energy)
    active = energy > threshold
    if not np.any(active):
        return ["closed"] * frames
    wide = max(threshold * 2, .57 * float(np.percentile(energy[active], 85)))
    return np.where(active, np.where(energy >= wide, "open_a_o", "half_a_e"), "closed").tolist()


def duck_gain(bgm_samples: int, sample_rate: int, dialogue: list[np.ndarray], duck_db: float) -> np.ndarray:
    """Full-depth plateau plus smooth ~60ms attack and ~140ms release."""
    hop = max(1, round(.005 * sample_rate))
    n = math.ceil(bgm_samples / hop)
    presence = np.zeros(n, dtype=bool)
    for track in dialogue:
        boundaries = np.minimum(len(track), np.arange(n + 1) * hop)
        rms = _rms_at(track, boundaries)
        presence |= rms >= _threshold(rms)
    # Extend speech before the filter for a complete plateau on past/current
    # dialogue, then convolve the stepped mask with an eased attack/release.
    lookahead, hold = 12, 24
    padded = np.pad(presence, (hold, lookahead))
    extended = np.any(np.lib.stride_tricks.sliding_window_view(padded, hold + lookahead + 1), axis=-1)
    kernel = np.hanning(21)
    control = np.convolve(np.pad(extended, (10, 10)), kernel / kernel.sum(), mode="valid")
    # Interpolate between smoothed control-frame centers at the sample clock.
    gain_db = np.interp(np.arange(bgm_samples), np.arange(n) * hop + (hop - 1) / 2,
                        -duck_db * np.clip(control, 0., 1.))
    return (10 ** (gain_db / 20)).astype(np.float32)


def mix_dialogue(bgm: np.ndarray, dialogue: dict[str, np.ndarray], rate: int,
                 duck_db: float = 7.5) -> tuple[np.ndarray, dict]:
    """Stems begin at sample zero and may finish before the score, never after."""
    if not 6 <= duck_db <= 9:
        raise ValueError("Dialogue duck depth must lie in [6, 9] dB")
    if not dialogue or any(len(x) > len(bgm) for x in dialogue.values()):
        raise ValueError("Require at least one aligned dialogue stem, no longer than BGM")
    g = duck_gain(len(bgm), rate, list(dialogue.values()), duck_db)
    mix = _stereo(bgm) * g[:, None]
    tracks = {}
    for role, track in sorted(dialogue.items()):
        mix[:len(track)] += _stereo(track)
        tracks[role] = {"mouth_track_24fps": mouth_track(track, rate, len(bgm))}
    audio, lufs, true_peak = master_dialogue(mix, rate)
    return audio, {"schema_version": "1.0", "fps": FPS, "mixed_master_wav": "mixed_master.wav",
                   "integrated_lufs": lufs, "true_peak_dbtp": true_peak, "tracks": tracks,
                   "subtitles_ass": "dialogue.ass", "subtitles_vtt": "dialogue.vtt"}
